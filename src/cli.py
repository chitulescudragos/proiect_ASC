"""Command-line interface for the x86-32 AT&T Standard & Compact (`X86C`) Assembler/Codec.

Usage examples:
    python3 -m src.cli encode-std tests/asm/1.asm -o out.bin --elf out.o --hex out.hex
    python3 -m src.cli encode-compact tests/asm/1.asm -o out.x86c --disasm
    python3 -m src.cli decode-compact out.x86c -o decoded.asm
    python3 -m src.cli verify tests/asm
    python3 -m src.cli benchmark tests/asm
    python3 -m src.cli build-all --input tests/asm --zip assembly_to_machine_code.zip --out out
    python3 -m src.cli ui --port 8000
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile


def _natural_sort_key(path: Path) -> tuple[int, int | str, str]:
    stem = path.stem
    if stem.isdigit():
        return (0, int(stem), path.name)
    m = re.match(r"^([A-Za-z_]+)(\d+)$", stem)
    if m:
        return (1, int(m.group(2)), m.group(1))
    return (2, stem, path.name)


def _collect_asm_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(target.glob("*.asm"), key=_natural_sort_key)
    raise FileNotFoundError(f"Input path not found: {target}")


def _count_instructions(prog: object) -> int:
    from src.ir import Instruction

    stmts = getattr(prog, "statements", [])
    return sum(1 for st in stmts if isinstance(st, Instruction))


def _standard_payload_bytes(encoded: object) -> int:
    sec_map = encoded.all_section_bytes()
    total = 0
    for sec_name in (".text", ".data", ".rodata"):
        total += len(sec_map.get(sec_name, b""))
    for sec_name, data in sec_map.items():
        if sec_name not in (".text", ".data", ".rodata", ".bss"):
            total += len(data)
    return total


@dataclass
class ElfSnapshot:
    sections: dict[str, bytes]
    bss_size: int
    relocs: dict[str, list[tuple[int, int, str]]]


def parse_elf32_relocatable(elf_bytes: bytes) -> ElfSnapshot:
    """Pure-Python ELF32 ET_REL parser extracting sections, .bss size, and relocations."""
    if len(elf_bytes) < 52 or elf_bytes[:4] != b"\x7fELF":
        raise ValueError("Invalid ELF32 header")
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

    shdrs: list[tuple[int, int, int, int, int, int, int, int, int, int]] = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        shdrs.append(struct.unpack_from("<IIIIIIIIII", elf_bytes, off))

    def _cstr(buf: bytes, idx: int) -> str:
        end = buf.find(b"\x00", idx)
        if end < 0:
            end = len(buf)
        return buf[idx:end].decode("utf-8", errors="replace")

    shstr_off = shdrs[e_shstrndx][4]
    shstr_sz = shdrs[e_shstrndx][5]
    shstrtab = elf_bytes[shstr_off : shstr_off + shstr_sz]

    sec_names: list[str] = []
    sections: dict[str, bytes] = {}
    bss_size = 0

    symtab_idx: int | None = None
    for idx, sh in enumerate(shdrs):
        sh_name, sh_type, _flags, _addr, sh_offset, sh_size, sh_link, _info, _align, _entsz = sh
        name = _cstr(shstrtab, sh_name)
        sec_names.append(name)
        if sh_type == 2:  # SHT_SYMTAB
            symtab_idx = idx
        if name == ".bss":
            bss_size = sh_size
        elif sh_type == 8:  # SHT_NOBITS
            pass
        elif name in (".text", ".data", ".rodata"):
            sections[name] = elf_bytes[sh_offset : sh_offset + sh_size]

    symbols: list[tuple[str, int, int]] = []
    if symtab_idx is not None:
        sym_sh = shdrs[symtab_idx]
        sym_off, sym_sz, str_idx, entsz = sym_sh[4], sym_sh[5], sym_sh[6], sym_sh[9] or 16
        str_sh = shdrs[str_idx]
        strtab = elf_bytes[str_sh[4] : str_sh[4] + str_sh[5]]
        for pos in range(0, sym_sz, entsz):
            st_name, _st_val, _st_sz, st_info, _st_other, st_shndx = struct.unpack_from(
                "<IIIBBH", elf_bytes, sym_off + pos
            )
            sname = _cstr(strtab, st_name)
            stt = st_info & 0xF
            if stt == 3 and 0 <= st_shndx < len(sec_names):  # STT_SECTION
                sname = sec_names[st_shndx]
            symbols.append((sname, stt, st_shndx))

    relocs: dict[str, list[tuple[int, int, str]]] = {}
    for sh, name in zip(shdrs, sec_names):
        sh_type, sh_offset, sh_size, _sh_link, sh_info, entsz = (
            sh[1],
            sh[4],
            sh[5],
            sh[6],
            sh[7],
            sh[9] or 8,
        )
        if sh_type != 9:  # SHT_REL
            continue
        target_sec = sec_names[sh_info] if 0 <= sh_info < len(sec_names) else name[4:]
        entries: list[tuple[int, int, str]] = []
        for pos in range(0, sh_size, entsz):
            r_offset, r_info = struct.unpack_from("<II", elf_bytes, sh_offset + pos)
            r_type = r_info & 0xFF
            r_sym = r_info >> 8
            sym_name = symbols[r_sym][0] if 0 <= r_sym < len(symbols) else f"?{r_sym}"
            entries.append((r_offset, r_type, sym_name))
        entries.sort()
        if entries:
            relocs[target_sec] = entries

    for k in (".text", ".data", ".rodata"):
        sections.setdefault(k, b"")
    return ElfSnapshot(sections=sections, bss_size=bss_size, relocs=relocs)


def compare_elf_snapshots(ours: ElfSnapshot, ref: ElfSnapshot) -> list[str]:
    """Return list of human-readable differences between two ELF32 snapshots (empty if exact match)."""
    diffs: list[str] = []
    for sec in (".text", ".data", ".rodata"):
        b_ours = ours.sections.get(sec, b"")
        b_ref = ref.sections.get(sec, b"")
        if b_ours != b_ref:
            first_diff = next(
                (i for i in range(min(len(b_ours), len(b_ref))) if b_ours[i] != b_ref[i]),
                min(len(b_ours), len(b_ref)),
            )
            diffs.append(
                f"{sec} mismatch (ours={len(b_ours)}B vs gas={len(b_ref)}B, first diff at +0x{first_diff:x}: "
                f"ours={b_ours[first_diff:first_diff+8].hex()} vs gas={b_ref[first_diff:first_diff+8].hex()})"
            )
    if ours.bss_size != ref.bss_size:
        diffs.append(f".bss size mismatch (ours={ours.bss_size} vs gas={ref.bss_size})")
    all_rel_secs = sorted(set(ours.relocs) | set(ref.relocs))
    for rsec in all_rel_secs:
        r_ours = ours.relocs.get(rsec, [])
        r_ref = ref.relocs.get(rsec, [])
        if r_ours != r_ref:
            diffs.append(f"relocs[{rsec}] mismatch (ours={r_ours} vs gas={r_ref})")
    return diffs


def _extract_compact_stats(
    prog: object,
    include_disasm: bool = False,
    preserve_labels: bool = False,
) -> tuple[bytes, int, str, int, str]:
    """Call compact codec and normalize stats across CompactResult attributes."""
    from src import compact_codec

    if hasattr(compact_codec, "encode_compact_with_stats"):
        try:
            res = compact_codec.encode_compact_with_stats(
                prog,
                include_disasm=include_disasm,
                preserve_labels=preserve_labels,
            )
        except TypeError:
            try:
                res = compact_codec.encode_compact_with_stats(prog, include_disasm=include_disasm)
            except TypeError:
                res = compact_codec.encode_compact_with_stats(prog)
        if isinstance(res, (bytes, bytearray)):
            data = bytes(res)
            return data, len(data), "auto", 0, ""
        # Extract payload bytes or re-call encode_compact if CompactResult stores int byte counts
        data_attr = getattr(res, "data", None) or getattr(res, "payload", None) or getattr(res, "compact_bytes", None)
        if isinstance(data_attr, (bytes, bytearray)):
            data = bytes(data_attr)
        elif isinstance(getattr(res, "final_bytes", None), (bytes, bytearray)):
            data = bytes(res.final_bytes)
        else:
            data = compact_codec.encode_compact(prog)

        raw_micro = getattr(res, "raw_micro_isa_bytes", len(data))
        if isinstance(raw_micro, (bytes, bytearray)):
            raw_micro_len = len(raw_micro)
        else:
            raw_micro_len = int(raw_micro)

        mode_name = str(getattr(res, "mode_name", getattr(res, "mode", "auto")))
        idioms = int(getattr(res, "idioms_fused", 0))
        disasm = str(getattr(res, "micro_disasm", ""))
        return data, raw_micro_len, mode_name, idioms, disasm

    data = compact_codec.encode_compact(prog)
    return data, len(data), "auto", 0, ""


def _decode_compact_asm(data: bytes) -> str:
    from src import compact_codec
    from src.parser import format_asm

    if hasattr(compact_codec, "decode_compact_to_asm"):
        return compact_codec.decode_compact_to_asm(data)
    prog = compact_codec.decode_compact(data)
    return format_asm(prog)


def cmd_encode_std(args: argparse.Namespace) -> int:
    from src.elf32 import to_elf32_object
    from src.encoder import encode_program
    from src.parser import parse_asm_file

    in_path = Path(args.input)
    prog = parse_asm_file(in_path)
    encoded = encode_program(prog)

    wrote_any = False
    if args.output:
        out_bin = Path(args.output)
        out_bin.parent.mkdir(parents=True, exist_ok=True)
        out_bin.write_bytes(encoded.text_bytes())
        wrote_any = True
    if args.elf:
        out_elf = Path(args.elf)
        out_elf.parent.mkdir(parents=True, exist_ok=True)
        out_elf.write_bytes(to_elf32_object(encoded))
        wrote_any = True
    if args.hex:
        out_hex = Path(args.hex)
        out_hex.parent.mkdir(parents=True, exist_ok=True)
        out_hex.write_text(encoded.to_hex_listing(), encoding="utf-8")
        wrote_any = True

    if not wrote_any:
        sys.stdout.write(encoded.to_hex_listing())
        if not encoded.to_hex_listing().endswith("\n"):
            sys.stdout.write("\n")
    else:
        print(
            f"[encode-std] {in_path.name}: .text={len(encoded.text_bytes())}B, "
            f"total_std={_standard_payload_bytes(encoded)}B"
        )
    return 0


def cmd_encode_compact(args: argparse.Namespace) -> int:
    from src.encoder import encode_program
    from src.parser import parse_asm_file

    in_path = Path(args.input)
    asm_bytes = in_path.read_bytes()
    prog = parse_asm_file(in_path)
    encoded_std = encode_program(prog)
    std_len = _standard_payload_bytes(encoded_std)

    data, raw_micro_len, mode_name, idioms, disasm = _extract_compact_stats(
        prog,
        include_disasm=bool(args.disasm),
        preserve_labels=bool(getattr(args, "preserve_labels", False)),
    )

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)

    ratio_std = (std_len / len(data)) if len(data) else 0.0
    ratio_asm = (len(asm_bytes) / len(data)) if len(data) else 0.0
    print(
        f"[encode-compact] {in_path.name}: asm={len(asm_bytes)}B -> std={std_len}B -> "
        f"micro_isa={raw_micro_len}B -> x86c={len(data)}B "
        f"(mode={mode_name}, idioms={idioms}, std/x86c={ratio_std:.2f}x, asm/x86c={ratio_asm:.2f}x)"
    )

    if args.disasm:
        if not disasm:
            from src import compact_isa

            if hasattr(compact_isa, "disassemble_micro_isa"):
                try:
                    disasm = compact_isa.disassemble_micro_isa(data)
                except Exception:
                    disasm = "<micro-ISA disassembly unavailable on compressed stream>"
        print("\n--- X86C MicroISA Disassembly ---")
        print(disasm.rstrip())
    return 0


def cmd_decode_compact(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    data = in_path.read_bytes()
    asm_text = _decode_compact_asm(data)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(asm_text, encoding="utf-8")
        print(f"[decode-compact] {in_path.name} ({len(data)}B) -> {out_path} ({len(asm_text.encode('utf-8'))}B)")
    else:
        sys.stdout.write(asm_text)
        if not asm_text.endswith("\n"):
            sys.stdout.write("\n")
    return 0


def verify_single_file(asm_path: Path, gas_bin: str | None) -> tuple[bool, list[str]]:
    from src.elf32 import to_elf32_object
    from src.encoder import encode_program
    from src.parser import parse_asm, parse_asm_file

    errors: list[str] = []
    try:
        prog = parse_asm_file(asm_path)
        enc_orig = encode_program(prog)
        elf_orig = to_elf32_object(enc_orig)
        snap_orig = parse_elf32_relocatable(elf_orig)
    except Exception as exc:
        return False, [f"standard encode failed: {exc}"]

    if gas_bin:
        with tempfile.TemporaryDirectory() as tmpdir:
            ref_obj = Path(tmpdir) / "gas_ref.o"
            proc = subprocess.run(
                [gas_bin, "--32", str(asm_path), "-o", str(ref_obj)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                errors.append(f"GNU as --32 failed: {proc.stderr.strip()}")
            else:
                snap_gas = parse_elf32_relocatable(ref_obj.read_bytes())
                diffs = compare_elf_snapshots(snap_orig, snap_gas)
                for d in diffs:
                    errors.append(f"vs GNU as --32: {d}")

    try:
        compact_bytes, *_ = _extract_compact_stats(prog)
        decoded_asm = _decode_compact_asm(compact_bytes)
        prog_rt = parse_asm(decoded_asm, source_path=str(asm_path))
        enc_rt = encode_program(prog_rt)
        elf_rt = to_elf32_object(enc_rt)
        snap_rt = parse_elf32_relocatable(elf_rt)
        rt_diffs = compare_elf_snapshots(snap_rt, snap_orig)
        for d in rt_diffs:
            errors.append(f"compact round-trip mismatch: {d}")
    except Exception as exc:
        errors.append(f"compact round-trip exception: {exc}")

    return len(errors) == 0, errors


def cmd_verify(args: argparse.Namespace) -> int:
    target = Path(args.target)
    files = _collect_asm_files(target)
    if not files:
        print(f"[verify] No .asm files found in {target}", file=sys.stderr)
        return 1

    gas_bin = shutil.which("as")
    gas_note = f"GNU as --32 ({gas_bin})" if gas_bin else "GNU as unavailable (round-trip only)"
    print(f"[verify] Checking {len(files)} file(s) from {target} [{gas_note}]...")

    passed = 0
    failed_items: list[tuple[Path, list[str]]] = []
    for f in files:
        ok, errs = verify_single_file(f, gas_bin)
        if ok:
            passed += 1
        else:
            failed_items.append((f, errs))
            print(f"  [FAIL] {f.name}:")
            for e in errs:
                print(f"         - {e}")

    print(f"[verify] Result: {passed}/{len(files)} passed byte-exact & lossless round-trip verification.")
    return 0 if not failed_items else 1


def generate_benchmark_markdown(files: list[Path], title_dir: str = "tests/asm") -> tuple[str, bool]:
    """Run benchmark across `files` and return `(markdown_report, all_roundtrip_ok)`."""
    from src.elf32 import to_elf32_object
    from src.encoder import encode_program
    from src.parser import parse_asm, parse_asm_file

    rows: list[dict[str, object]] = []
    tot_asm = 0
    tot_elf = 0
    tot_text = 0
    tot_std = 0
    tot_micro = 0
    tot_x86c = 0
    tot_insns = 0
    tot_idioms = 0
    mode_counts: dict[str, int] = {}
    all_ok = True

    for f in files:
        asm_bytes = f.read_bytes()
        prog = parse_asm_file(f)
        insns = _count_instructions(prog)
        enc = encode_program(prog)
        elf_bytes = to_elf32_object(enc)
        text_len = len(enc.text_bytes())
        std_len = _standard_payload_bytes(enc)

        x86c_bytes, micro_len, mode_name, idioms, _ = _extract_compact_stats(prog)
        x86c_len = len(x86c_bytes)

        # Verify lossless round-trip
        decoded_asm = _decode_compact_asm(x86c_bytes)
        enc_rt = encode_program(parse_asm(decoded_asm, source_path=str(f)))
        snap_orig = parse_elf32_relocatable(elf_bytes)
        snap_rt = parse_elf32_relocatable(to_elf32_object(enc_rt))
        rt_ok = len(compare_elf_snapshots(snap_rt, snap_orig)) == 0
        if not rt_ok:
            all_ok = False

        tot_asm += len(asm_bytes)
        tot_elf += len(elf_bytes)
        tot_text += text_len
        tot_std += std_len
        tot_micro += micro_len
        tot_x86c += x86c_len
        tot_insns += insns
        tot_idioms += idioms
        mode_counts[mode_name] = mode_counts.get(mode_name, 0) + 1

        rows.append(
            {
                "name": f.name,
                "insns": insns,
                "asm": len(asm_bytes),
                "elf": len(elf_bytes),
                "text": text_len,
                "std": std_len,
                "micro": micro_len,
                "x86c": x86c_len,
                "mode": mode_name,
                "idioms": idioms,
                "std_ratio": (std_len / x86c_len) if x86c_len else 0.0,
                "asm_ratio": (len(asm_bytes) / x86c_len) if x86c_len else 0.0,
                "bpi": (x86c_len * 8.0 / insns) if insns else 0.0,
                "ok": rt_ok,
            }
        )

    std_vs_x86c = (tot_std / tot_x86c) if tot_x86c else 0.0
    text_vs_x86c = (tot_text / tot_x86c) if tot_x86c else 0.0
    asm_vs_x86c = (tot_asm / tot_x86c) if tot_x86c else 0.0
    elf_vs_x86c = (tot_elf / tot_x86c) if tot_x86c else 0.0
    std_savings_pct = (1.0 - (tot_x86c / tot_std)) * 100.0 if tot_std else 0.0
    asm_savings_pct = (1.0 - (tot_x86c / tot_asm)) * 100.0 if tot_asm else 0.0
    avg_bpi_std = (tot_text * 8.0 / tot_insns) if tot_insns else 0.0
    avg_bpi_x86c = (tot_x86c * 8.0 / tot_insns) if tot_insns else 0.0
    modes_str = ", ".join(f"`{k}`: {v}" for k, v in sorted(mode_counts.items()))

    lines: list[str] = [
        f"# X86C Storage-Efficiency Benchmark Report (`{title_dir}`)",
        "",
        "## Aggregate Summary",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Programs evaluated | **{len(files)}** |",
        f"| Lossless round-trip verified (`std == decode(encode)` ) | **{sum(1 for r in rows if r['ok'])} / {len(files)}** |",
        f"| Total x86-32 instructions | **{tot_insns:,}** |",
        f"| Total AT&T `.asm` source size | **{tot_asm:,} B** |",
        f"| Total ELF32 relocatable `.o` size | **{tot_elf:,} B** |",
        f"| Total standard `.text` machine code | **{tot_text:,} B** |",
        f"| Total standard payload (`.text + .data + .rodata`) | **{tot_std:,} B** |",
        f"| Total Layer-1 raw MicroISA bytecode | **{tot_micro:,} B** |",
        f"| **Total compact `.x86c` size** | **{tot_x86c:,} B** |",
        f"| **Compression ratio (`Standard Payload / .x86c`)** | **{std_vs_x86c:.3f}x** ({std_savings_pct:+.2f}% reduction) |",
        f"| **Compression ratio (`.text / .x86c`)** | **{text_vs_x86c:.3f}x** |",
        f"| **Compression ratio (`AT&T .asm / .x86c`)** | **{asm_vs_x86c:.3f}x** ({asm_savings_pct:+.2f}% reduction) |",
        f"| **Compression ratio (`ELF32 .o / .x86c`)** | **{elf_vs_x86c:.3f}x** |",
        f"| Bits per instruction (standard `.text` vs `.x86c` full program) | **{avg_bpi_std:.2f} b/insn** vs **{avg_bpi_x86c:.2f} b/insn** |",
        f"| Macro-op idioms fused | **{tot_idioms:,}** |",
        f"| Winning Layer-2 container modes | {modes_str} |",
        "",
        "## Per-Program Breakdown",
        "",
        "| File | Insns | `.asm` (B) | ELF `.o` (B) | Std `.text` (B) | Std Total (B) | MicroISA (B) | `.x86c` (B) | Mode | `Std/x86c` | `ASM/x86c` | Bits/Insn | Round-Trip |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | :---: |",
    ]
    for r in rows:
        status = "PASS" if r["ok"] else "FAIL"
        lines.append(
            f"| `{r['name']}` | {r['insns']} | {r['asm']} | {r['elf']} | {r['text']} | "
            f"{r['std']} | {r['micro']} | **{r['x86c']}** | `{r['mode']}` | "
            f"{r['std_ratio']:.2f}x | {r['asm_ratio']:.2f}x | {r['bpi']:.1f} | {status} |"
        )
    lines.append(
        f"| **TOTAL** | **{tot_insns}** | **{tot_asm}** | **{tot_elf}** | **{tot_text}** | "
        f"**{tot_std}** | **{tot_micro}** | **{tot_x86c}** | — | "
        f"**{std_vs_x86c:.2f}x** | **{asm_vs_x86c:.2f}x** | **{avg_bpi_x86c:.1f}** | "
        f"**{'PASS' if all_ok else 'FAIL'}** |"
    )
    lines.append("")
    return "\n".join(lines), all_ok


def cmd_benchmark(args: argparse.Namespace) -> int:
    target = Path(args.dir)
    files = _collect_asm_files(target)
    if not files:
        print(f"[benchmark] No .asm files found in {target}", file=sys.stderr)
        return 1
    report, all_ok = generate_benchmark_markdown(files, title_dir=str(target))
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"[benchmark] Wrote report to {out_path}")
    else:
        print(report)
    return 0 if all_ok else 1


def cmd_build_all(args: argparse.Namespace) -> int:
    from src.elf32 import to_elf32_object
    from src.encoder import encode_program
    from src.parser import parse_asm_file

    in_dir = Path(args.input)
    zip_path = Path(args.zip)
    out_root = Path(args.out)

    temp_extract_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if in_dir.exists() and any(in_dir.glob("*.asm")):
            source_dir = in_dir
            title_dir = str(in_dir)
        elif zip_path.exists():
            temp_extract_dir = tempfile.TemporaryDirectory()
            extract_root = Path(temp_extract_dir.name)
            with zipfile.ZipFile(zip_path, "r") as zf:
                for member in zf.infolist():
                    if member.filename.endswith(".asm") and not member.is_dir():
                        dest = extract_root / Path(member.filename).name
                        dest.write_bytes(zf.read(member))
            source_dir = extract_root
            title_dir = str(zip_path)
        else:
            print(f"[build-all] Neither input dir '{in_dir}' nor zip '{zip_path}' found.", file=sys.stderr)
            return 1

        files = _collect_asm_files(source_dir)
        std_dir = out_root / "standard"
        cmp_dir = out_root / "compact"
        dec_dir = out_root / "decoded"
        std_dir.mkdir(parents=True, exist_ok=True)
        cmp_dir.mkdir(parents=True, exist_ok=True)
        dec_dir.mkdir(parents=True, exist_ok=True)

        for f in files:
            stem = f.stem
            prog = parse_asm_file(f)
            encoded = encode_program(prog)

            (std_dir / f"{stem}.bin").write_bytes(encoded.text_bytes())
            (std_dir / f"{stem}.hex").write_text(encoded.to_hex_listing(), encoding="utf-8")
            (std_dir / f"{stem}.o").write_bytes(to_elf32_object(encoded))

            x86c_bytes, *_ = _extract_compact_stats(prog)
            (cmp_dir / f"{stem}.x86c").write_bytes(x86c_bytes)

            decoded_asm = _decode_compact_asm(x86c_bytes)
            (dec_dir / f"{stem}.asm").write_text(decoded_asm, encoding="utf-8")

        report_md, all_ok = generate_benchmark_markdown(files, title_dir=title_dir)
        report_path = out_root / "benchmark_report.md"
        report_path.write_text(report_md, encoding="utf-8")

        print(
            f"[build-all] Built {len(files)} programs into '{out_root}/' "
            f"(standard: .bin/.hex/.o, compact: .x86c, decoded: .asm, report: {report_path})."
        )
        return 0 if all_ok else 1
    finally:
        if temp_extract_dir is not None:
            temp_extract_dir.cleanup()


def cmd_ui(args: argparse.Namespace) -> int:
    from src.web_ui import run_server

    return int(
        run_server(
            host=args.host,
            port=args.port,
            open_browser=not bool(args.no_browser),
        )
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m src.cli",
        description="AT&T x86-32 Standard Machine Code Assembler & Storage-Efficient X86C Codec",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_std = sub.add_parser("encode-std", help="Assemble AT&T x86-32 source to standard machine code / ELF32")
    p_std.add_argument("input", help="Input .asm file")
    p_std.add_argument("-o", "--output", help="Output raw .text binary (.bin)")
    p_std.add_argument("--elf", help="Output 32-bit ELF relocatable object (.o)")
    p_std.add_argument("--hex", help="Output objdump-style hexadecimal listing (.hex)")
    p_std.set_defaults(func=cmd_encode_std)

    p_cmp = sub.add_parser("encode-compact", help="Encode AT&T x86-32 source to compact .x86c format")
    p_cmp.add_argument("input", help="Input .asm file")
    p_cmp.add_argument("-o", "--output", help="Output compact .x86c file")
    p_cmp.add_argument("--disasm", action="store_true", help="Print Layer-1 MicroISA disassembly")
    p_cmp.add_argument(
        "--preserve-labels",
        action="store_true",
        help="Preserve original local label names instead of canonical L0..Ln IDs",
    )
    p_cmp.set_defaults(func=cmd_encode_compact)

    p_dec = sub.add_parser("decode-compact", help="Decode compact .x86c file back to AT&T x86-32 assembly")
    p_dec.add_argument("input", help="Input .x86c file")
    p_dec.add_argument("-o", "--output", help="Output decoded .asm file (stdout if omitted)")
    p_dec.set_defaults(func=cmd_decode_compact)

    p_ver = sub.add_parser("verify", help="Verify byte-exact match vs GNU as --32 and lossless X86C round-trip")
    p_ver.add_argument("target", nargs="?", default="tests/asm", help="Directory or .asm file (default: tests/asm)")
    p_ver.set_defaults(func=cmd_verify)

    p_ben = sub.add_parser("benchmark", help="Run storage-efficiency benchmark across a directory of .asm files")
    p_ben.add_argument("dir", nargs="?", default="tests/asm", help="Directory of .asm files (default: tests/asm)")
    p_ben.add_argument("-o", "--output", help="Optional Markdown file to save benchmark report")
    p_ben.set_defaults(func=cmd_benchmark)

    p_bld = sub.add_parser("build-all", help="Build standard, compact, decoded outputs and benchmark report")
    p_bld.add_argument("--input", default="tests/asm", help="Input directory of .asm files (default: tests/asm)")
    p_bld.add_argument(
        "--zip",
        default="assembly_to_machine_code.zip",
        help="Fallback zip archive of .asm files (default: assembly_to_machine_code.zip)",
    )
    p_bld.add_argument("--out", default="out", help="Output directory (default: out)")
    p_bld.set_defaults(func=cmd_build_all)

    p_ui = sub.add_parser("ui", help="Launch local offline Romanian Web UI for encoding, decoding & exploring")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind host address (default: 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=8000, help="Bind TCP port (default: 8000)")
    p_ui.add_argument("--no-browser", action="store_true", help="Start server without auto-opening browser")
    p_ui.set_defaults(func=cmd_ui)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
