"""Byte-for-byte GNU `as --32` Verification Harness for `src/encoder.py` & `src/elf32.py`.

Assembles `.asm` files with both our pure-Python x86-32 encoder (`encode_program` ->
`to_elf32_object`) and GNU `as --32`, parses both ELF32 relocatable `.o` binaries in
pure Python, and verifies 100% byte-for-byte identity across `.text`, `.data`, `.rodata`,
`.bss` size, and `.rel.*` relocation entries (including in-place addends).

Note: `subprocess` invocation of GNU `as --32` is strictly isolated to this verification
harness (`src/encoder.py`, `src/x86_tables.py`, and `src/elf32.py` never invoke external
tools or libraries).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

from src.elf32 import to_elf32_object
from src.encoder import encode_program
from src.parser import parse_asm_file


@dataclass
class ElfSectionView:
    """Extracted sections, `.bss` size, and relocations from an ELF32 `ET_REL` object."""

    sections: dict[str, bytes]
    bss_size: int
    relocs: dict[str, list[tuple[int, int, str, int]]]


@dataclass
class FileVerificationResult:
    """Byte-exact verification outcome for a single `.asm` program."""

    path: Path
    ok: bool
    text_bytes: int = 0
    data_bytes: int = 0
    rodata_bytes: int = 0
    bss_bytes: int = 0
    reloc_count: int = 0
    elf_bytes: int = 0
    diffs: list[str] = field(default_factory=list)


@dataclass
class SuiteVerificationSummary:
    """Aggregate verification results across a directory or list of `.asm` files."""

    results: list[FileVerificationResult]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.ok)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def total_text_bytes(self) -> int:
        return sum(r.text_bytes for r in self.results)

    @property
    def total_data_bytes(self) -> int:
        return sum(r.data_bytes for r in self.results)

    @property
    def total_rodata_bytes(self) -> int:
        return sum(r.rodata_bytes for r in self.results)

    @property
    def total_payload_bytes(self) -> int:
        return self.total_text_bytes + self.total_data_bytes + self.total_rodata_bytes

    @property
    def total_bss_bytes(self) -> int:
        return sum(r.bss_bytes for r in self.results)

    @property
    def total_relocs(self) -> int:
        return sum(r.reloc_count for r in self.results)

    @property
    def total_elf_bytes(self) -> int:
        return sum(r.elf_bytes for r in self.results)


def _natural_key(path: Path) -> tuple[int, int | str, str]:
    stem = path.stem
    if stem.isdigit():
        return (0, int(stem), path.name)
    m = re.match(r"^([A-Za-z_]+)(\d+)$", stem)
    if m:
        return (1, int(m.group(2)), m.group(1))
    return (2, stem, path.name)


def extract_elf32_view(elf_bytes: bytes) -> ElfSectionView:
    """Parse an ELF32 `ET_REL` object in pure Python for exact byte & relocation comparison."""
    if len(elf_bytes) < 52 or elf_bytes[:4] != b"\x7fELF":
        raise ValueError("Not a valid ELF32 binary")

    (
        _e_type,
        _e_machine,
        _e_version,
        _e_entry,
        _e_phoff,
        e_shoff,
        _e_flags,
        _e_ehsize,
        _e_phentsize,
        _e_phnum,
        e_shentsize,
        e_shnum,
        e_shstrndx,
    ) = struct.unpack_from("<HHIIIIIHHHHHH", elf_bytes, 16)

    shdrs = [
        struct.unpack_from("<10I", elf_bytes, e_shoff + i * e_shentsize)
        for i in range(e_shnum)
    ]

    def read_cstr(blob: bytes, idx: int) -> str:
        end = blob.find(b"\x00", idx)
        if end < 0:
            end = len(blob)
        return blob[idx:end].decode("utf-8", errors="replace")

    shstr_off, shstr_sz = shdrs[e_shstrndx][4], shdrs[e_shstrndx][5]
    shstrtab = elf_bytes[shstr_off : shstr_off + shstr_sz]

    sec_names: list[str] = []
    sections: dict[str, bytes] = {".text": b"", ".data": b"", ".rodata": b""}
    bss_size = 0
    symtab_idx: int | None = None

    for idx, sh in enumerate(shdrs):
        sh_name, sh_type, _flags, _addr, sh_off, sh_sz, _link, _info, _align, _entsz = sh
        sname = read_cstr(shstrtab, sh_name)
        sec_names.append(sname)
        if sh_type == 2:  # SHT_SYMTAB
            symtab_idx = idx
        if sname == ".bss":
            bss_size = sh_sz
        elif sh_type != 8 and sname in (".text", ".data", ".rodata"):
            sections[sname] = elf_bytes[sh_off : sh_off + sh_sz]

    sym_names: list[str] = []
    if symtab_idx is not None:
        sym_sh = shdrs[symtab_idx]
        sym_off, sym_sz, str_idx, entsz = sym_sh[4], sym_sh[5], sym_sh[6], sym_sh[9] or 16
        str_sh = shdrs[str_idx]
        strtab = elf_bytes[str_sh[4] : str_sh[4] + str_sh[5]]
        for pos in range(0, sym_sz, entsz):
            st_name, _val, _sz, st_info, _other, st_shndx = struct.unpack_from(
                "<IIIBBH", elf_bytes, sym_off + pos
            )
            nm = read_cstr(strtab, st_name)
            if (st_info & 0xF) == 3 and 0 <= st_shndx < len(sec_names):  # STT_SECTION
                nm = sec_names[st_shndx]
            sym_names.append(nm)

    relocs: dict[str, list[tuple[int, int, str, int]]] = {}
    for sh, sname in zip(shdrs, sec_names):
        sh_type, sh_off, sh_sz, _link, sh_info, entsz = sh[1], sh[4], sh[5], sh[6], sh[7], sh[9] or 8
        if sh_type != 9:  # SHT_REL
            continue
        target_sec = sec_names[sh_info] if 0 <= sh_info < len(sec_names) else sname[4:]
        target_blob = sections.get(target_sec, b"")
        entries: list[tuple[int, int, str, int]] = []
        for pos in range(0, sh_sz, entsz):
            r_off, r_info = struct.unpack_from("<II", elf_bytes, sh_off + pos)
            r_type = r_info & 0xFF
            r_sym = r_info >> 8
            sym_nm = sym_names[r_sym] if 0 <= r_sym < len(sym_names) else f"?{r_sym}"
            addend = (
                struct.unpack_from("<i", target_blob, r_off)[0]
                if r_off + 4 <= len(target_blob)
                else 0
            )
            entries.append((r_off, r_type, sym_nm, addend))
        entries.sort()
        if entries:
            relocs[target_sec] = entries

    return ElfSectionView(sections=sections, bss_size=bss_size, relocs=relocs)


def compare_elf32_views(ours: ElfSectionView, gas: ElfSectionView) -> list[str]:
    """Compare two `ElfSectionView` snapshots byte-for-byte."""
    diffs: list[str] = []
    for sec in (".text", ".data", ".rodata"):
        b_ours = ours.sections.get(sec, b"")
        b_gas = gas.sections.get(sec, b"")
        if b_ours != b_gas:
            idx = next(
                (i for i in range(min(len(b_ours), len(b_gas))) if b_ours[i] != b_gas[i]),
                min(len(b_ours), len(b_gas)),
            )
            diffs.append(
                f"{sec} mismatch: ours={len(b_ours)}B vs gas={len(b_gas)}B "
                f"(first diff at +0x{idx:x}: ours={b_ours[idx:idx+12].hex()} vs gas={b_gas[idx:idx+12].hex()})"
            )

    if ours.bss_size != gas.bss_size:
        diffs.append(f".bss size mismatch: ours={ours.bss_size} vs gas={gas.bss_size}")

    for rsec in sorted(set(ours.relocs) | set(gas.relocs)):
        ro = ours.relocs.get(rsec, [])
        rg = gas.relocs.get(rsec, [])
        if ro != rg:
            diffs.append(f"relocations[{rsec}] mismatch:\n    ours={ro}\n    gas ={rg}")

    return diffs


def verify_asm_file_against_gas(asm_path: str | Path, gas_bin: str = "as") -> FileVerificationResult:
    """Assemble `asm_path` with our encoder and GNU `as --32`, comparing byte-for-byte."""
    path = Path(asm_path)
    try:
        prog = parse_asm_file(path)
        encoded = encode_program(prog)
        ours_elf = to_elf32_object(encoded)
        ours_view = extract_elf32_view(ours_elf)
    except Exception as exc:
        return FileVerificationResult(path=path, ok=False, diffs=[f"Encoder exception: {exc}"])

    with tempfile.TemporaryDirectory() as tmpdir:
        gas_obj = Path(tmpdir) / "gas.o"
        proc = subprocess.run(
            [gas_bin, "--32", str(path), "-o", str(gas_obj)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return FileVerificationResult(
                path=path,
                ok=False,
                diffs=[f"GNU as --32 failed: {proc.stderr.strip()}"],
            )
        gas_view = extract_elf32_view(gas_obj.read_bytes())

    diffs = compare_elf32_views(ours_view, gas_view)
    rel_cnt = sum(len(v) for v in ours_view.relocs.values())
    return FileVerificationResult(
        path=path,
        ok=(len(diffs) == 0),
        text_bytes=len(ours_view.sections[".text"]),
        data_bytes=len(ours_view.sections[".data"]),
        rodata_bytes=len(ours_view.sections[".rodata"]),
        bss_bytes=ours_view.bss_size,
        reloc_count=rel_cnt,
        elf_bytes=len(ours_elf),
        diffs=diffs,
    )


def verify_paths_against_gas(paths: list[Path], gas_bin: str = "as") -> SuiteVerificationSummary:
    """Run byte-for-byte GNU `as --32` verification across a list of files/directories."""
    asm_files: list[Path] = []
    for p in paths:
        if p.is_file():
            asm_files.append(p)
        elif p.is_dir():
            asm_files.extend(sorted(p.glob("*.asm"), key=_natural_key))
        else:
            raise FileNotFoundError(f"Path not found: {p}")

    results = [verify_asm_file_against_gas(f, gas_bin=gas_bin) for f in asm_files]
    return SuiteVerificationSummary(results=results)


def verify_directory_against_gas(directory: str | Path, gas_bin: str = "as") -> SuiteVerificationSummary:
    """Run byte-for-byte GNU `as --32` verification across all `*.asm` files in `directory`."""
    return verify_paths_against_gas([Path(directory)], gas_bin=gas_bin)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m src.verify_gas",
        description="Verify pure-Python x86-32 encoder byte-for-byte against GNU `as --32`.",
    )
    parser.add_argument(
        "targets",
        nargs="*",
        default=["tests/asm"],
        help="Directories or .asm files to verify (default: tests/asm)",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Only print failures and final summary line",
    )
    args = parser.parse_args(argv)

    gas_bin = shutil.which("as")
    if not gas_bin:
        print("ERROR: GNU `as` not found on PATH.", file=sys.stderr)
        return 2

    target_paths = [Path(t) for t in args.targets]
    summary = verify_paths_against_gas(target_paths, gas_bin=gas_bin)

    for res in summary.results:
        if res.ok:
            if not args.quiet:
                print(
                    f"  [PASS] {res.path.name:<10s} "
                    f".text={res.text_bytes:4d}B  .data={res.data_bytes:4d}B  "
                    f".rodata={res.rodata_bytes:4d}B  .bss={res.bss_bytes:5d}B  "
                    f"relocs={res.reloc_count:2d}"
                )
        else:
            print(f"  [FAIL] {res.path}:")
            for d in res.diffs:
                print(f"         {d}")

    print(
        f"\n[verify_gas] {summary.passed}/{summary.total} programs matched GNU `as --32` 100% byte-for-byte!\n"
        f"             Totals: .text={summary.total_text_bytes:,}B, .data={summary.total_data_bytes:,}B, "
        f".rodata={summary.total_rodata_bytes:,}B (payload={summary.total_payload_bytes:,}B), "
        f".bss={summary.total_bss_bytes:,}B, relocs={summary.total_relocs:,}, ELF={summary.total_elf_bytes:,}B"
    )
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
