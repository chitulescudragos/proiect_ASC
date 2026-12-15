"""Storage-Efficiency & Lossless Round-Trip Benchmark for `X86C` Compact Machine Code.

Evaluates all `.asm` programs in a target directory (e.g. `tests/asm` or
`tests/synthetic_hidden`) across every representation tier:
  1. Original AT&T `.asm` source size (bytes)
  2. Standard 32-bit ELF relocatable object `.o` size (bytes, via `src/elf32.py`)
  3. Standard x86-32 machine code payload (`.text + .data + .rodata`, via `src/encoder.py`)
  4. Layer-1 raw `X86C` MicroISA bytecode size (bytes, via `src/compact_isa.py`)
  5. Final Layer-2 `.x86c` compact file size (bytes, via `src/compact_codec.py`)

Also verifies 100% deterministic lossless round-trip on every file at THREE levels:
  - `encode_program(decode_compact(encode_compact(orig_prog))) == encode_program(orig_prog)`
    (exact byte-for-byte machine code, `.bss` size, and ELF32 relocation match)
  - `encode_program(parse_asm(decode_compact_to_asm(x86c_bytes))) == encode_program(orig_prog)`
    (full end-to-end textual AT&T re-assembly match)
  - `decode_compact(encode_compact(orig_prog, preserve_labels=True)) == orig_prog`
    (exact AST/IR equality when label-preserving mode is requested)

Uses ONLY the Python 3 standard library (zero external packages, zero subprocesses).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sys

from src.compact_codec import (
    decode_compact,
    decode_compact_to_asm,
    encode_compact,
    encode_compact_with_stats,
)
from src.elf32 import to_elf32_object
from src.encoder import EncodedProgram, encode_program
from src.ir import Instruction, Program
from src.parser import parse_asm, parse_asm_file


def _natural_sort_key(path: Path) -> tuple[int, int | str, str]:
    stem = path.stem
    if stem.isdigit():
        return (0, int(stem), path.name)
    m = re.match(r"^([A-Za-z_]+)(\d+)$", stem)
    if m:
        return (1, int(m.group(2)), m.group(1))
    return (2, stem, path.name)


def _count_instructions(prog: Program) -> int:
    return sum(1 for st in prog.statements if isinstance(st, Instruction))


def _standard_payload_bytes(encoded: EncodedProgram) -> int:
    sec_map = encoded.all_section_bytes()
    total = 0
    for sec in (".text", ".data", ".rodata"):
        total += len(sec_map.get(sec, b""))
    for sec, data in sec_map.items():
        if sec not in (".text", ".data", ".rodata", ".bss"):
            total += len(data)
    return total


@dataclass(frozen=True)
class FileBenchmarkRow:
    """Per-file storage-efficiency and lossless verification metrics."""

    name: str
    instructions: int
    asm_bytes: int
    elf_bytes: int
    std_text_bytes: int
    std_total_bytes: int
    micro_isa_bytes: int
    x86c_bytes: int
    mode_name: str
    idioms_fused: int
    std_over_x86c: float
    asm_over_x86c: float
    elf_over_x86c: float
    bits_per_insn_std: float
    bits_per_insn_x86c: float
    roundtrip_ok: bool


@dataclass(frozen=True)
class BenchmarkSummary:
    """Aggregate benchmark report across a corpus of `.asm` files."""

    directory: str
    files: tuple[FileBenchmarkRow, ...]
    total_instructions: int
    total_asm_bytes: int
    total_elf_bytes: int
    total_std_text_bytes: int
    total_std_bytes: int
    total_micro_isa_bytes: int
    total_x86c_bytes: int
    total_idioms_fused: int
    mode_counts: dict[str, int]
    std_over_x86c: float
    text_over_x86c: float
    asm_over_x86c: float
    elf_over_x86c: float
    bits_per_insn_std: float
    bits_per_insn_x86c: float
    all_roundtrip_ok: bool


def benchmark_file(path: str | Path) -> FileBenchmarkRow:
    """Measure storage sizes and verify lossless round-trip on a single `.asm` file."""
    asm_path = Path(path)
    asm_raw = asm_path.read_bytes()
    orig_prog = parse_asm_file(asm_path)
    insns = _count_instructions(orig_prog)

    enc_orig = encode_program(orig_prog)
    elf_orig = to_elf32_object(enc_orig)
    text_len = len(enc_orig.text_bytes())
    std_len = _standard_payload_bytes(enc_orig)

    cmp_res = encode_compact_with_stats(orig_prog, include_disasm=False)
    x86c_bytes = cmp_res.data
    x86c_len = cmp_res.final_bytes

    # Triple-level lossless round-trip check:
    #   1) Canonical default mode: direct IR -> standard machine code + relocs equality
    #   2) Canonical default mode: decoded AT&T ASM text -> re-parsed IR -> standard machine code equality
    #   3) Label-preserving mode (`preserve_labels=True`): exact AST/IR equality
    dec_prog = decode_compact(x86c_bytes)
    enc_dec_ir = encode_program(dec_prog)
    dec_asm_text = decode_compact_to_asm(x86c_bytes)
    reparsed_prog = parse_asm(dec_asm_text, source_path=str(asm_path))
    enc_dec_asm = encode_program(reparsed_prog)
    dec_preserve = decode_compact(encode_compact(orig_prog, preserve_labels=True))

    roundtrip_ok = (
        (enc_dec_ir == enc_orig)
        and (enc_dec_asm == enc_orig)
        and (dec_preserve == orig_prog)
    )

    return FileBenchmarkRow(
        name=asm_path.name,
        instructions=insns,
        asm_bytes=len(asm_raw),
        elf_bytes=len(elf_orig),
        std_text_bytes=text_len,
        std_total_bytes=std_len,
        micro_isa_bytes=cmp_res.raw_micro_isa_bytes,
        x86c_bytes=x86c_len,
        mode_name=cmp_res.mode_name,
        idioms_fused=cmp_res.idioms_fused,
        std_over_x86c=(std_len / x86c_len) if x86c_len else 0.0,
        asm_over_x86c=(len(asm_raw) / x86c_len) if x86c_len else 0.0,
        elf_over_x86c=(len(elf_orig) / x86c_len) if x86c_len else 0.0,
        bits_per_insn_std=(text_len * 8.0 / insns) if insns else 0.0,
        bits_per_insn_x86c=(x86c_len * 8.0 / insns) if insns else 0.0,
        roundtrip_ok=roundtrip_ok,
    )


def run_benchmark(directory: str | Path = "tests/asm") -> BenchmarkSummary:
    """Run the full benchmark across all `.asm` files in `directory` (or a single file)."""
    target = Path(directory)
    if target.is_file():
        paths = [target]
    elif target.is_dir():
        paths = sorted(target.glob("*.asm"), key=_natural_sort_key)
    else:
        raise FileNotFoundError(f"Benchmark target not found: {target}")

    if not paths:
        raise ValueError(f"No .asm files found in {target}")

    rows = [benchmark_file(p) for p in paths]
    tot_insns = sum(r.instructions for r in rows)
    tot_asm = sum(r.asm_bytes for r in rows)
    tot_elf = sum(r.elf_bytes for r in rows)
    tot_text = sum(r.std_text_bytes for r in rows)
    tot_std = sum(r.std_total_bytes for r in rows)
    tot_micro = sum(r.micro_isa_bytes for r in rows)
    tot_x86c = sum(r.x86c_bytes for r in rows)
    tot_idioms = sum(r.idioms_fused for r in rows)

    mode_counts: dict[str, int] = {}
    for r in rows:
        mode_counts[r.mode_name] = mode_counts.get(r.mode_name, 0) + 1

    return BenchmarkSummary(
        directory=str(target),
        files=tuple(rows),
        total_instructions=tot_insns,
        total_asm_bytes=tot_asm,
        total_elf_bytes=tot_elf,
        total_std_text_bytes=tot_text,
        total_std_bytes=tot_std,
        total_micro_isa_bytes=tot_micro,
        total_x86c_bytes=tot_x86c,
        total_idioms_fused=tot_idioms,
        mode_counts=mode_counts,
        std_over_x86c=(tot_std / tot_x86c) if tot_x86c else 0.0,
        text_over_x86c=(tot_text / tot_x86c) if tot_x86c else 0.0,
        asm_over_x86c=(tot_asm / tot_x86c) if tot_x86c else 0.0,
        elf_over_x86c=(tot_elf / tot_x86c) if tot_x86c else 0.0,
        bits_per_insn_std=(tot_text * 8.0 / tot_insns) if tot_insns else 0.0,
        bits_per_insn_x86c=(tot_x86c * 8.0 / tot_insns) if tot_insns else 0.0,
        all_roundtrip_ok=all(r.roundtrip_ok for r in rows),
    )


def format_benchmark_markdown(summary: BenchmarkSummary) -> str:
    """Format a `BenchmarkSummary` as a clean GitHub-Flavored Markdown report."""
    passed = sum(1 for r in summary.files if r.roundtrip_ok)
    n_files = len(summary.files)
    std_red = (1.0 - summary.total_x86c_bytes / summary.total_std_bytes) * 100.0 if summary.total_std_bytes else 0.0
    asm_red = (1.0 - summary.total_x86c_bytes / summary.total_asm_bytes) * 100.0 if summary.total_asm_bytes else 0.0
    elf_red = (1.0 - summary.total_x86c_bytes / summary.total_elf_bytes) * 100.0 if summary.total_elf_bytes else 0.0
    modes_s = ", ".join(f"`{k}`: {v}" for k, v in sorted(summary.mode_counts.items()))

    lines: list[str] = [
        f"# X86C Storage-Efficiency Benchmark (`{summary.directory}`)",
        "",
        "## Aggregate Summary",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Programs evaluated | **{n_files}** |",
        f"| Lossless round-trip (`IR` + `Machine Code` + `ASM`) | **{passed} / {n_files}** |",
        f"| Total x86-32 instructions | **{summary.total_instructions:,}** |",
        f"| Total AT&T `.asm` source bytes | **{summary.total_asm_bytes:,} B** |",
        f"| Total ELF32 `.o` relocatable object bytes | **{summary.total_elf_bytes:,} B** |",
        f"| Total standard `.text` machine-code bytes | **{summary.total_std_text_bytes:,} B** |",
        f"| Total standard payload (`.text + .data + .rodata`) | **{summary.total_std_bytes:,} B** |",
        f"| Total Layer-1 raw `X86C` MicroISA bytes | **{summary.total_micro_isa_bytes:,} B** |",
        f"| **Total final `.x86c` compact bytes** | **{summary.total_x86c_bytes:,} B** |",
        f"| **Ratio `Std Payload / .x86c`** | **{summary.std_over_x86c:.3f}x** ({std_red:+.2f}% smaller) |",
        f"| **Ratio `Std .text / .x86c`** | **{summary.text_over_x86c:.3f}x** |",
        f"| **Ratio `AT&T .asm / .x86c`** | **{summary.asm_over_x86c:.3f}x** ({asm_red:+.2f}% smaller) |",
        f"| **Ratio `ELF32 .o / .x86c`** | **{summary.elf_over_x86c:.3f}x** ({elf_red:+.2f}% smaller) |",
        f"| Bits / instruction (`Std .text` vs `.x86c` full program) | **{summary.bits_per_insn_std:.2f}** vs **{summary.bits_per_insn_x86c:.2f} bits/insn** |",
        f"| Macro-op idioms fused | **{summary.total_idioms_fused:,}** |",
        f"| Winning Layer-2 modes | {modes_s} |",
        "",
        "## Per-File Results",
        "",
        "| File | Insns | `.asm` (B) | ELF `.o` (B) | Std `.text` (B) | Std Total (B) | MicroISA (B) | `.x86c` (B) | Mode | `Std/x86c` | `ASM/x86c` | Bits/Insn | Round-Trip |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | :---: |",
    ]
    for r in summary.files:
        ok_s = "PASS" if r.roundtrip_ok else "FAIL"
        lines.append(
            f"| `{r.name}` | {r.instructions} | {r.asm_bytes} | {r.elf_bytes} | "
            f"{r.std_text_bytes} | {r.std_total_bytes} | {r.micro_isa_bytes} | "
            f"**{r.x86c_bytes}** | `{r.mode_name}` | {r.std_over_x86c:.2f}x | "
            f"{r.asm_over_x86c:.2f}x | {r.bits_per_insn_x86c:.1f} | {ok_s} |"
        )
    lines.append(
        f"| **TOTAL** | **{summary.total_instructions}** | **{summary.total_asm_bytes}** | "
        f"**{summary.total_elf_bytes}** | **{summary.total_std_text_bytes}** | "
        f"**{summary.total_std_bytes}** | **{summary.total_micro_isa_bytes}** | "
        f"**{summary.total_x86c_bytes}** | — | **{summary.std_over_x86c:.2f}x** | "
        f"**{summary.asm_over_x86c:.2f}x** | **{summary.bits_per_insn_x86c:.1f}** | "
        f"**{'PASS' if summary.all_roundtrip_ok else 'FAIL'}** |"
    )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m src.benchmark",
        description="Run storage-efficiency & lossless round-trip benchmark for X86C",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default="tests/asm",
        help="Directory of .asm files or single .asm file (default: tests/asm)",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Optional output path for Markdown benchmark report",
    )
    args = parser.parse_args(argv)

    summary = run_benchmark(args.target)
    report = format_benchmark_markdown(summary)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(report, encoding="utf-8")
        print(f"[benchmark] Saved report to {out_p}")
    else:
        sys.stdout.write(report)
    return 0 if summary.all_roundtrip_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
