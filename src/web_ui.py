"""Zero-dependency Romanian Web UI & JSON API for Proiectul 0x00 — Cod mașină x86 (`X86C v3`).

Uses ONLY the Python 3 standard library (`http.server`, `json`, `base64`,
`urllib.parse`, `pathlib`, `argparse`, `webbrowser`, `threading`, etc.).
Zero external packages, zero subprocess calls, zero external CDN links
(100% self-contained & offline-ready).

Usage:
    python3 -m src.web_ui [--host 127.0.0.1] [--port 8000] [--no-browser]
"""

from __future__ import annotations

import argparse
import base64
import binascii
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import lzma
from pathlib import Path
import re
import struct
import threading
import urllib.parse
import webbrowser
import zlib

from src.benchmark import BenchmarkSummary, run_benchmark
from src.compact_codec import (
    HEADER_MAGIC_MASK,
    HEADER_MAGIC_V1,
    HEADER_MAGIC_V2,
    HEADER_MAGIC_V3,
    V2_MODE_NAMES,
    decode_compact,
    decode_compact_to_asm,
    encode_compact_with_stats,
    profile_compact_bits,
)
from src.elf32 import to_elf32_object
from src.encoder import EncodeError, EncodedProgram, encode_program
from src.ir import Instruction, Program
from src.parser import ParseError, parse_asm

ROOT_DIR = Path(__file__).resolve().parent.parent
OFFICIAL_ASM_DIR = (ROOT_DIR / "tests" / "asm").resolve()
HIDDEN_ASM_DIR = (ROOT_DIR / "tests" / "synthetic_hidden").resolve()
ALLOWED_SAMPLE_DIRS: tuple[tuple[str, Path], ...] = (
    ("official", OFFICIAL_ASM_DIR),
    ("hidden", HIDDEN_ASM_DIR),
)

MAX_REQUEST_BYTES = 10 * 1024 * 1024  # 10 MiB safety limit

_BENCHMARK_LOCK = threading.Lock()
_BENCHMARK_CACHE: dict[str, object] | None = None


# ============================================================================
# Helper Functions
# ============================================================================


def _natural_sort_key(path: Path) -> tuple[int, int | str, str]:
    stem = path.stem
    if stem.isdigit():
        return (0, int(stem), path.name)
    match = re.match(r"^([A-Za-z_]+)(\d+)$", stem)
    if match:
        return (1, int(match.group(2)), match.group(1))
    return (2, stem, path.name)


def _count_instructions(prog: Program) -> int:
    return sum(1 for st in prog.statements if isinstance(st, Instruction))


def _standard_section_sizes(encoded: EncodedProgram) -> tuple[int, int, int, int]:
    sec_map = encoded.all_section_bytes()
    text_b = len(sec_map.get(".text", b""))
    data_b = len(sec_map.get(".data", b""))
    rodata_b = len(sec_map.get(".rodata", b""))
    total_b = sum(len(v) for v in sec_map.values())
    return text_b, data_b, rodata_b, total_b


def format_hex_dump(data: bytes, bytes_per_line: int = 16) -> str:
    """Format raw bytes as a classic offset + hex + ASCII dump."""
    if not data:
        return "(gol — 0 octeți)\n"
    lines: list[str] = []
    for off in range(0, len(data), bytes_per_line):
        chunk = data[off : off + bytes_per_line]
        left = " ".join(f"{b:02x}" for b in chunk[:8])
        right = " ".join(f"{b:02x}" for b in chunk[8:])
        hex_part = f"{left:<23s}  {right:<23s}" if bytes_per_line == 16 else " ".join(f"{b:02x}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{off:06x}  {hex_part}  |{ascii_part}|")
    return "\n".join(lines) + "\n"


def detect_x86c_mode(data: bytes) -> str:
    """Inspect the first byte of an `.x86c` stream and return its human-readable mode."""
    if not data:
        return "gol"
    hdr = data[0]
    if (hdr & 0x80) == 0:
        return "range-v2"
    if (hdr & 0xC0) == 0x80:
        return "range-v3"
    if (hdr & 0xE0) == 0xE0:
        return "range-v4"
    magic = hdr & HEADER_MAGIC_MASK
    mode = hdr & 0x07
    if magic == HEADER_MAGIC_V3:
        return "range-v3" if mode == 0 else f"v3-mode-{mode}"
    if magic == HEADER_MAGIC_V2:
        return V2_MODE_NAMES.get(mode, f"v2-mode-{mode}")
    if magic == HEADER_MAGIC_V1:
        return f"v1-mode-{mode}"
    return f"necunoscut (0x{hdr:02x})"


def _sanitize_filename(name: str | None, fallback: str = "program.asm") -> str:
    if not name or not isinstance(name, str):
        return fallback
    cleaned = Path(name.replace("\\", "/")).name.strip()
    return cleaned or fallback


def _resolve_safe_sample_path(rel_path: str) -> Path:
    """Strictly validate that `rel_path` refers to an `.asm` file inside allowed sample directories.

    Raises `PermissionError` for path traversal / outside-directory attempts and
    `FileNotFoundError` when an otherwise safe path does not exist.
    """
    if not rel_path or not isinstance(rel_path, str):
        raise ValueError("Parametrul 'path' lipsește.")
    if "\x00" in rel_path or "\\" in rel_path:
        raise PermissionError("Cale invalidă sau neautorizată.")

    raw_path = Path(rel_path)
    if raw_path.is_absolute() or ".." in raw_path.parts:
        raise PermissionError("Acces interzis în afara directoarelor de exemple autorizate.")

    candidate = (ROOT_DIR / raw_path).resolve()
    allowed = any(candidate.is_relative_to(base) for _, base in ALLOWED_SAMPLE_DIRS)
    if not allowed:
        raise PermissionError("Acces interzis în afara directoarelor tests/asm și tests/synthetic_hidden.")
    if candidate.suffix.lower() != ".asm":
        raise PermissionError("Sunt permise doar fișiere cu extensia .asm.")
    if not candidate.is_file():
        raise FileNotFoundError(f"Fișierul exemplu nu există: {rel_path}")
    return candidate


def list_samples_payload() -> dict[str, object]:
    """Return JSON payload listing all official (90) and hidden (16) `.asm` sample files."""
    official: list[dict[str, object]] = []
    hidden: list[dict[str, object]] = []

    if OFFICIAL_ASM_DIR.is_dir():
        for p in sorted(OFFICIAL_ASM_DIR.glob("*.asm"), key=_natural_sort_key):
            official.append(
                {
                    "name": p.name,
                    "path": f"tests/asm/{p.name}",
                    "size": p.stat().st_size,
                    "group": "official",
                }
            )

    if HIDDEN_ASM_DIR.is_dir():
        for p in sorted(HIDDEN_ASM_DIR.glob("*.asm"), key=_natural_sort_key):
            hidden.append(
                {
                    "name": p.name,
                    "path": f"tests/synthetic_hidden/{p.name}",
                    "size": p.stat().st_size,
                    "group": "hidden",
                }
            )

    return {
        "official": official,
        "hidden": hidden,
        "samples": official + hidden,
        "total": len(official) + len(hidden),
    }


def read_sample_payload(rel_path: str) -> dict[str, object]:
    """Safely read a sample `.asm` file and return its JSON representation."""
    resolved = _resolve_safe_sample_path(rel_path)
    text = resolved.read_text(encoding="utf-8")
    rel_posix = resolved.relative_to(ROOT_DIR).as_posix()
    return {
        "path": rel_posix,
        "filename": resolved.name,
        "asm_text": text,
        "size": len(text.encode("utf-8")),
    }


def _format_ro_parse_error(exc: ParseError) -> str:
    msg = str(exc)
    if ": " in msg:
        _, detail = msg.split(": ", 1)
    else:
        detail = msg
    if exc.line_no and exc.line_no > 0:
        return f"Eroare de sintaxă la linia {exc.line_no}: {detail}"
    return f"Eroare de sintaxă AT&T Assembly: {detail}"


def encode_api_payload(body: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Process `POST /api/encode` request body and return `(http_status, payload)`."""
    if not isinstance(body, dict):
        return int(HTTPStatus.BAD_REQUEST), {"error": "Cererea trebuie să fie un obiect JSON valid."}

    asm_text = body.get("asm_text")
    if not isinstance(asm_text, str):
        return int(HTTPStatus.BAD_REQUEST), {"error": "Câmpul 'asm_text' lipsește sau nu este text."}

    filename = _sanitize_filename(body.get("filename") if isinstance(body.get("filename"), str) else None, "program.asm")
    preserve_labels = bool(body.get("preserve_labels", False))

    try:
        prog = parse_asm(asm_text, source_path=filename)
    except ParseError as exc:
        return int(HTTPStatus.BAD_REQUEST), {
            "error": _format_ro_parse_error(exc),
            "line_no": exc.line_no,
        }
    except Exception as exc:
        return int(HTTPStatus.BAD_REQUEST), {
            "error": f"Eroare la parsarea fișierului .asm: {exc}",
            "line_no": 0,
        }

    try:
        enc = encode_program(prog)
        elf_raw = to_elf32_object(enc)
        cmp_res = encode_compact_with_stats(prog, include_disasm=True, preserve_labels=preserve_labels)
        bit_breakdown = profile_compact_bits(prog, preserve_labels=preserve_labels)
    except EncodeError as exc:
        return int(HTTPStatus.BAD_REQUEST), {
            "error": f"Eroare la asamblarea codului mașină x86: {exc}",
            "line_no": 0,
        }
    except Exception as exc:
        return int(HTTPStatus.BAD_REQUEST), {
            "error": f"Eroare la codificarea compactă X86C: {exc}",
            "line_no": 0,
        }

    # Live lossless round-trip verification
    try:
        dec_prog = decode_compact(cmp_res.data)
        decoded_asm = decode_compact_to_asm(cmp_res.data)
        enc_dec_ir = encode_program(dec_prog)
        enc_dec_asm = encode_program(parse_asm(decoded_asm, source_path=filename))
        roundtrip_ok = (enc_dec_ir == enc) and (enc_dec_asm == enc)
        if preserve_labels:
            roundtrip_ok = roundtrip_ok and (dec_prog == prog)
    except Exception:
        decoded_asm = ""
        roundtrip_ok = False

    asm_bytes = len(asm_text.encode("utf-8"))
    std_text_bytes, std_data_bytes, std_rodata_bytes, std_total_bytes = _standard_section_sizes(enc)
    elf_bytes = len(elf_raw)
    x86c_bytes = cmp_res.final_bytes
    instructions = _count_instructions(prog)

    std_over_x86c = round(std_total_bytes / x86c_bytes, 4) if x86c_bytes else 0.0
    asm_over_x86c = round(asm_bytes / x86c_bytes, 4) if x86c_bytes else 0.0
    elf_over_x86c = round(elf_bytes / x86c_bytes, 4) if x86c_bytes else 0.0
    savings_vs_std_pct = round((1.0 - x86c_bytes / std_total_bytes) * 100.0, 2) if std_total_bytes else 0.0
    savings_vs_asm_pct = round((1.0 - x86c_bytes / asm_bytes) * 100.0, 2) if asm_bytes else 0.0
    bits_per_insn_std = round(std_text_bytes * 8.0 / instructions, 2) if instructions else 0.0
    bits_per_insn_x86c = round(x86c_bytes * 8.0 / instructions, 2) if instructions else 0.0

    return int(HTTPStatus.OK), {
        "filename": filename,
        "preserve_labels": preserve_labels,
        "asm_bytes": asm_bytes,
        "std_text_bytes": std_text_bytes,
        "std_data_bytes": std_data_bytes,
        "std_rodata_bytes": std_rodata_bytes,
        "std_bss_bytes": enc.bss_size,
        "std_total_bytes": std_total_bytes,
        "elf_bytes": elf_bytes,
        "micro_isa_bytes": cmp_res.raw_micro_isa_bytes,
        "x86c_bytes": x86c_bytes,
        "instructions": instructions,
        "mode_name": cmp_res.mode_name,
        "idioms_fused": cmp_res.idioms_fused,
        "std_over_x86c": std_over_x86c,
        "asm_over_x86c": asm_over_x86c,
        "elf_over_x86c": elf_over_x86c,
        "savings_vs_std_pct": savings_vs_std_pct,
        "savings_vs_asm_pct": savings_vs_asm_pct,
        "bits_per_insn_std": bits_per_insn_std,
        "bits_per_insn_x86c": bits_per_insn_x86c,
        "roundtrip_ok": roundtrip_ok,
        "x86c_b64": base64.b64encode(cmp_res.data).decode("ascii"),
        "std_bin_b64": base64.b64encode(enc.text_bytes()).decode("ascii"),
        "elf_b64": base64.b64encode(elf_raw).decode("ascii"),
        "std_hex_listing": enc.to_hex_listing(),
        "x86c_hex_dump": format_hex_dump(cmp_res.data),
        "micro_disasm": cmp_res.micro_disasm,
        "decoded_asm": decoded_asm,
        "bit_breakdown": bit_breakdown,
        "error": None,
    }


def decode_api_payload(body: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Process `POST /api/decode` request body and return `(http_status, payload)`."""
    if not isinstance(body, dict):
        return int(HTTPStatus.BAD_REQUEST), {"error": "Cererea trebuie să fie un obiect JSON valid."}

    x86c_b64 = body.get("x86c_b64")
    if not isinstance(x86c_b64, str) or not x86c_b64.strip():
        return int(HTTPStatus.BAD_REQUEST), {"error": "Lipsește conținutul fișierului .x86c (câmpul 'x86c_b64')."}

    filename = _sanitize_filename(body.get("filename") if isinstance(body.get("filename"), str) else None, "program.x86c")

    try:
        x86c_raw = base64.b64decode(x86c_b64.strip(), validate=True)
    except (binascii.Error, ValueError):
        return int(HTTPStatus.BAD_REQUEST), {"error": "Datele Base64 pentru fișierul .x86c sunt invalide."}

    if not x86c_raw:
        return int(HTTPStatus.BAD_REQUEST), {"error": "Fișierul .x86c este gol (0 octeți)."}

    try:
        dec_prog = decode_compact(x86c_raw)
        decoded_asm = decode_compact_to_asm(x86c_raw)
        enc_dec = encode_program(dec_prog)
        elf_dec = to_elf32_object(enc_dec)
    except (
        ValueError,
        zlib.error,
        lzma.LZMAError,
        IndexError,
        KeyError,
        struct.error,
        AssertionError,
        OverflowError,
        EncodeError,
    ) as exc:
        return int(HTTPStatus.BAD_REQUEST), {
            "error": f"Fișier .x86c invalid sau corupt (nu poate fi decodat): {exc}",
        }
    except Exception as exc:
        return int(HTTPStatus.BAD_REQUEST), {
            "error": f"Eroare neașteptată la decodarea .x86c: {exc}",
        }

    orig_text = body.get("original_asm_text")
    matches_original: bool | None = None
    original_error: str | None = None
    if isinstance(orig_text, str) and orig_text.strip():
        try:
            orig_prog = parse_asm(orig_text)
            enc_orig = encode_program(orig_prog)
            enc_reparsed = encode_program(parse_asm(decoded_asm))
            matches_original = (enc_orig == enc_dec) and (enc_orig == enc_reparsed)
        except ParseError as exc:
            matches_original = False
            original_error = _format_ro_parse_error(exc)
        except Exception as exc:
            matches_original = False
            original_error = f"Eroare la verificarea sursei originale: {exc}"

    std_text_bytes, std_data_bytes, std_rodata_bytes, std_total_bytes = _standard_section_sizes(enc_dec)
    instructions = _count_instructions(dec_prog)

    return int(HTTPStatus.OK), {
        "filename": filename,
        "x86c_bytes": len(x86c_raw),
        "mode_name": detect_x86c_mode(x86c_raw),
        "instructions": instructions,
        "decoded_asm": decoded_asm,
        "std_hex_listing": enc_dec.to_hex_listing(),
        "x86c_hex_dump": format_hex_dump(x86c_raw),
        "std_text_bytes": std_text_bytes,
        "std_data_bytes": std_data_bytes,
        "std_rodata_bytes": std_rodata_bytes,
        "std_bss_bytes": enc_dec.bss_size,
        "std_total_bytes": std_total_bytes,
        "elf_bytes": len(elf_dec),
        "std_bin_b64": base64.b64encode(enc_dec.text_bytes()).decode("ascii"),
        "elf_b64": base64.b64encode(elf_dec).decode("ascii"),
        "matches_original": matches_original,
        "original_error": original_error,
        "error": None,
    }


def _serialize_benchmark(summary: BenchmarkSummary) -> dict[str, object]:
    savings_pct = (
        round((1.0 - summary.total_x86c_bytes / summary.total_std_bytes) * 100.0, 2)
        if summary.total_std_bytes
        else 0.0
    )
    files_list = []
    for row in summary.files:
        row_sav = (
            round((1.0 - row.x86c_bytes / row.std_total_bytes) * 100.0, 2)
            if row.std_total_bytes
            else 0.0
        )
        files_list.append(
            {
                "name": row.name,
                "path": f"tests/asm/{row.name}",
                "instructions": row.instructions,
                "asm_bytes": row.asm_bytes,
                "elf_bytes": row.elf_bytes,
                "std_text_bytes": row.std_text_bytes,
                "std_total_bytes": row.std_total_bytes,
                "micro_isa_bytes": row.micro_isa_bytes,
                "x86c_bytes": row.x86c_bytes,
                "mode_name": row.mode_name,
                "idioms_fused": row.idioms_fused,
                "std_over_x86c": round(row.std_over_x86c, 4),
                "asm_over_x86c": round(row.asm_over_x86c, 4),
                "elf_over_x86c": round(row.elf_over_x86c, 4),
                "bits_per_insn_std": round(row.bits_per_insn_std, 2),
                "bits_per_insn_x86c": round(row.bits_per_insn_x86c, 2),
                "savings_vs_std_pct": row_sav,
                "roundtrip_ok": row.roundtrip_ok,
            }
        )

    return {
        "summary": {
            "directory": "tests/asm",
            "total_files": len(summary.files),
            "total_instructions": summary.total_instructions,
            "total_asm_bytes": summary.total_asm_bytes,
            "total_elf_bytes": summary.total_elf_bytes,
            "total_std_text_bytes": summary.total_std_text_bytes,
            "total_std_bytes": summary.total_std_bytes,
            "total_micro_isa_bytes": summary.total_micro_isa_bytes,
            "total_x86c_bytes": summary.total_x86c_bytes,
            "total_idioms_fused": summary.total_idioms_fused,
            "mode_counts": dict(summary.mode_counts),
            "std_over_x86c": round(summary.std_over_x86c, 4),
            "text_over_x86c": round(summary.text_over_x86c, 4),
            "asm_over_x86c": round(summary.asm_over_x86c, 4),
            "elf_over_x86c": round(summary.elf_over_x86c, 4),
            "bits_per_insn_std": round(summary.bits_per_insn_std, 2),
            "bits_per_insn_x86c": round(summary.bits_per_insn_x86c, 2),
            "savings_vs_std_pct": savings_pct,
            "all_roundtrip_ok": summary.all_roundtrip_ok,
        },
        "files": files_list,
    }


def get_benchmark_payload(force_refresh: bool = False) -> dict[str, object]:
    """Return cached benchmark summary + per-file rows on `tests/asm`."""
    global _BENCHMARK_CACHE
    with _BENCHMARK_LOCK:
        if _BENCHMARK_CACHE is None or force_refresh:
            summary = run_benchmark(OFFICIAL_ASM_DIR)
            _BENCHMARK_CACHE = _serialize_benchmark(summary)
        return _BENCHMARK_CACHE


# ============================================================================
# Self-Contained Offline Romanian HTML / CSS / JS Frontend
# ============================================================================

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="ro">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Proiectul 0x00 — Cod mașină x86 (X86C v3)</title>
  <style>
    :root {
      --bg: #f4f6fb;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --border: #e2e8f0;
      --border-strong: #cbd5e1;
      --text: #0f172a;
      --text-muted: #475569;
      --text-soft: #64748b;
      --accent: #2563eb;
      --accent-hover: #1d4ed8;
      --accent-soft: #eff6ff;
      --accent-border: #bfdbfe;
      --success: #059669;
      --success-bg: #ecfdf5;
      --success-border: #a7f3d0;
      --danger: #dc2626;
      --danger-bg: #fef2f2;
      --danger-border: #fecaca;
      --info: #0284c7;
      --info-bg: #f0f9ff;
      --info-border: #bae6fd;
      --code-bg: #0f172a;
      --code-text: #e2e8f0;
      --shadow: 0 1px 3px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04);
      --radius: 12px;
      --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    }

    [data-theme="dark"] {
      --bg: #0b1120;
      --surface: #111827;
      --surface-alt: #1e293b;
      --border: #1f2937;
      --border-strong: #334155;
      --text: #f1f5f9;
      --text-muted: #cbd5e1;
      --text-soft: #94a3b8;
      --accent: #3b82f6;
      --accent-hover: #60a5fa;
      --accent-soft: rgba(59, 130, 246, 0.14);
      --accent-border: rgba(59, 130, 246, 0.35);
      --success: #34d399;
      --success-bg: rgba(16, 185, 129, 0.14);
      --success-border: rgba(16, 185, 129, 0.35);
      --danger: #f87171;
      --danger-bg: rgba(239, 68, 68, 0.14);
      --danger-border: rgba(239, 68, 68, 0.35);
      --info: #38bdf8;
      --info-bg: rgba(14, 165, 233, 0.14);
      --info-border: rgba(14, 165, 233, 0.35);
      --code-bg: #070b14;
      --code-text: #e2e8f0;
      --shadow: 0 2px 6px rgba(0, 0, 0, 0.35);
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-sans);
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    .container {
      max-width: 1180px;
      margin: 0 auto;
      padding: 20px 18px 48px;
    }

    header.app-header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      margin-bottom: 18px;
    }

    .brand h1 {
      margin: 0;
      font-size: 1.45rem;
      font-weight: 750;
      letter-spacing: -0.02em;
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }

    .brand p {
      margin: 4px 0 0;
      color: var(--text-muted);
      font-size: 0.92rem;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.76rem;
      font-weight: 600;
      border: 1px solid var(--accent-border);
      background: var(--accent-soft);
      color: var(--accent);
      white-space: nowrap;
    }

    .badge-success {
      border-color: var(--success-border);
      background: var(--success-bg);
      color: var(--success);
    }

    .badge-danger {
      border-color: var(--danger-border);
      background: var(--danger-bg);
      color: var(--danger);
    }

    .badge-info {
      border-color: var(--info-border);
      background: var(--info-bg);
      color: var(--info);
    }

    .badge-neutral {
      border-color: var(--border-strong);
      background: var(--surface-alt);
      color: var(--text-muted);
    }

    .header-actions {
      display: flex;
      align-items: center;
      gap: 8px;
    }

    /* Navigation Tabs */
    .tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      background: var(--surface);
      padding: 6px;
      border-radius: var(--radius);
      border: 1px solid var(--border);
      box-shadow: var(--shadow);
      margin-bottom: 18px;
    }

    .tab-btn {
      flex: 1 1 210px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-muted);
      font-family: inherit;
      font-size: 0.93rem;
      font-weight: 600;
      padding: 10px 14px;
      border-radius: 8px;
      cursor: pointer;
      transition: all 0.15s ease;
      text-align: center;
    }

    .tab-btn:hover {
      background: var(--surface-alt);
      color: var(--text);
    }

    .tab-btn.active {
      background: var(--accent);
      color: #ffffff;
      box-shadow: 0 1px 3px rgba(37, 99, 235, 0.35);
    }

    .tab-panel { display: none; }
    .tab-panel.active { display: block; }

    /* Cards & Layout */
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      box-shadow: var(--shadow);
      margin-bottom: 16px;
    }

    .card-title {
      margin: 0 0 12px;
      font-size: 1.03rem;
      font-weight: 700;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }

    .controls-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
      margin-bottom: 14px;
    }

    @media (max-width: 780px) {
      .controls-grid { grid-template-columns: 1fr; }
    }

    .dropzone {
      border: 2px dashed var(--border-strong);
      border-radius: 10px;
      padding: 16px;
      background: var(--surface-alt);
      text-align: center;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 6px;
      min-height: 98px;
    }

    .dropzone:hover, .dropzone.drag-over {
      border-color: var(--accent);
      background: var(--accent-soft);
    }

    .dropzone strong { font-size: 0.94rem; }
    .dropzone small { color: var(--text-soft); font-size: 0.82rem; }

    .sample-box {
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
      background: var(--surface-alt);
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 8px;
    }

    label.field-label {
      font-size: 0.84rem;
      font-weight: 600;
      color: var(--text-muted);
      display: block;
    }

    select, input[type="text"], input[type="search"] {
      width: 100%;
      padding: 9px 11px;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--text);
      font-family: inherit;
      font-size: 0.9rem;
    }

    textarea.code-editor {
      width: 100%;
      min-height: 230px;
      padding: 13px 14px;
      border-radius: 10px;
      border: 1px solid var(--border-strong);
      background: var(--code-bg);
      color: var(--code-text);
      font-family: var(--font-mono);
      font-size: 0.86rem;
      line-height: 1.5;
      resize: vertical;
      tab-size: 4;
    }

    textarea.code-editor-sm {
      min-height: 130px;
    }

    .editor-meta {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
      margin: 6px 0 12px;
      font-size: 0.83rem;
      color: var(--text-soft);
    }

    .action-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }

    .btn-group {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }

    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 9px 15px;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--text);
      font-family: inherit;
      font-size: 0.89rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.14s ease;
    }

    .btn:hover:not(:disabled) {
      background: var(--surface-alt);
      border-color: var(--accent);
    }

    .btn:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }

    .btn-primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }

    .btn-primary:hover:not(:disabled) {
      background: var(--accent-hover);
      border-color: var(--accent-hover);
    }

    .btn-accent-soft {
      background: var(--accent-soft);
      border-color: var(--accent-border);
      color: var(--accent);
    }

    .btn-accent-soft:hover:not(:disabled) {
      background: var(--accent);
      color: #ffffff;
    }

    .btn-sm {
      padding: 6px 11px;
      font-size: 0.82rem;
    }

    .checkbox-label {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 0.88rem;
      color: var(--text-muted);
      cursor: pointer;
      user-select: none;
    }

    .checkbox-label input {
      width: 16px;
      height: 16px;
      accent-color: var(--accent);
    }

    /* Alerts */
    .alert {
      padding: 12px 14px;
      border-radius: 10px;
      border: 1px solid var(--border);
      font-size: 0.9rem;
      margin-bottom: 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
    }

    .alert-danger {
      background: var(--danger-bg);
      border-color: var(--danger-border);
      color: var(--danger);
      font-weight: 600;
    }

    .alert-success {
      background: var(--success-bg);
      border-color: var(--success-border);
      color: var(--success);
      font-weight: 600;
    }

    .alert-info {
      background: var(--info-bg);
      border-color: var(--info-border);
      color: var(--info);
      font-weight: 500;
    }

    .hidden { display: none !important; }

    /* Metric Cards */
    .metrics-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }

    @media (max-width: 900px) {
      .metrics-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }

    @media (max-width: 520px) {
      .metrics-grid { grid-template-columns: 1fr; }
    }

    .metric-card {
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 13px 14px;
    }

    .metric-card.highlight {
      background: var(--accent-soft);
      border-color: var(--accent-border);
    }

    .metric-label {
      font-size: 0.79rem;
      font-weight: 600;
      color: var(--text-soft);
      text-transform: uppercase;
      letter-spacing: 0.03em;
    }

    .metric-value {
      font-size: 1.32rem;
      font-weight: 750;
      margin: 4px 0 2px;
      color: var(--text);
    }

    .metric-card.highlight .metric-value {
      color: var(--accent);
    }

    .metric-sub {
      font-size: 0.82rem;
      color: var(--text-muted);
    }

    /* Comparison Bars */
    .bar-chart {
      display: flex;
      flex-direction: column;
      gap: 10px;
      margin-bottom: 16px;
      padding: 14px;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
    }

    .bar-row {
      display: grid;
      grid-template-columns: 155px 1fr 175px;
      align-items: center;
      gap: 10px;
      font-size: 0.85rem;
    }

    @media (max-width: 680px) {
      .bar-row {
        grid-template-columns: 1fr;
        gap: 4px;
      }
    }

    .bar-track {
      height: 14px;
      border-radius: 999px;
      background: var(--border);
      overflow: hidden;
    }

    .bar-fill {
      height: 100%;
      border-radius: 999px;
      transition: width 0.3s ease;
      min-width: 4px;
    }

    .bar-fill-asm { background: #94a3b8; }
    .bar-fill-std { background: #f59e0b; }
    .bar-fill-x86c { background: var(--success); }

    .bar-val {
      text-align: right;
      font-family: var(--font-mono);
      font-size: 0.81rem;
      color: var(--text-muted);
    }

    /* Sub-tabs & Code Viewer */
    .subtabs {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      border-bottom: 1px solid var(--border);
      padding-bottom: 10px;
      margin-bottom: 12px;
      align-items: center;
      justify-content: space-between;
    }

    .subtab-buttons {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }

    .subtab-btn {
      padding: 6px 12px;
      border-radius: 7px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text-muted);
      font-family: inherit;
      font-size: 0.84rem;
      font-weight: 600;
      cursor: pointer;
    }

    .subtab-btn.active {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }

    pre.code-view {
      margin: 0;
      padding: 14px;
      border-radius: 10px;
      background: var(--code-bg);
      color: var(--code-text);
      font-family: var(--font-mono);
      font-size: 0.82rem;
      line-height: 1.5;
      overflow-x: auto;
      max-height: 430px;
      overflow-y: auto;
      white-space: pre;
    }

    .split-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
    }

    @media (max-width: 900px) {
      .split-grid { grid-template-columns: 1fr; }
    }

    /* Table for Explorer */
    .table-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 12px;
    }

    .table-toolbar .search-wrap {
      flex: 1 1 240px;
      max-width: 360px;
    }

    .table-toolbar .sort-wrap {
      flex: 0 1 240px;
    }

    .table-wrap {
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: 10px;
      max-height: 540px;
      overflow-y: auto;
    }

    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.85rem;
    }

    th, td {
      padding: 9px 11px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      white-space: nowrap;
    }

    th {
      position: sticky;
      top: 0;
      background: var(--surface-alt);
      color: var(--text-muted);
      font-weight: 700;
      font-size: 0.79rem;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      z-index: 2;
    }

    tbody tr:hover {
      background: var(--surface-alt);
    }

    td.num, th.num {
      text-align: right;
      font-variant-numeric: tabular-nums;
    }

    .mini-bar {
      display: inline-block;
      width: 52px;
      height: 7px;
      background: var(--border);
      border-radius: 999px;
      overflow: hidden;
      vertical-align: middle;
      margin-left: 6px;
    }

    .mini-bar > span {
      display: block;
      height: 100%;
      background: var(--success);
      border-radius: 999px;
    }

    .toast {
      position: fixed;
      right: 18px;
      bottom: 18px;
      background: var(--text);
      color: var(--bg);
      padding: 10px 15px;
      border-radius: 9px;
      font-size: 0.86rem;
      font-weight: 600;
      box-shadow: 0 8px 20px rgba(0, 0, 0, 0.25);
      opacity: 0;
      transform: translateY(10px);
      pointer-events: none;
      transition: opacity 0.2s, transform 0.2s;
      z-index: 99;
    }

    .toast.show {
      opacity: 1;
      transform: translateY(0);
    }

    details.optional-ref {
      margin-top: 10px;
      margin-bottom: 12px;
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 10px 12px;
      background: var(--surface-alt);
    }

    details.optional-ref summary {
      cursor: pointer;
      font-size: 0.86rem;
      font-weight: 600;
      color: var(--text-muted);
    }

    /* Bit Breakdown Panel */
    .stacked-bar {
      display: flex;
      width: 100%;
      height: 20px;
      border-radius: 999px;
      overflow: hidden;
      background: var(--border);
      margin-bottom: 14px;
      box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.08);
    }

    .stacked-seg {
      height: 100%;
      transition: width 0.25s ease, filter 0.15s ease;
      min-width: 2px;
    }

    .stacked-seg:hover {
      filter: brightness(1.12);
    }

    .bit-legend-wrap {
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: 9px;
    }

    .bit-legend-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.83rem;
    }

    .bit-legend-table th,
    .bit-legend-table td {
      padding: 6px 10px;
      border-bottom: 1px solid var(--border);
    }

    .bit-legend-table tr:last-child td {
      border-bottom: none;
    }

    .bit-legend-table tr.bb-total-row td {
      background: var(--surface-alt);
      font-weight: 700;
    }

    .swatch {
      display: inline-block;
      width: 10px;
      height: 10px;
      border-radius: 3px;
      margin-right: 8px;
      vertical-align: middle;
      flex-shrink: 0;
    }
  </style>
</head>
<body>
  <div class="container">
    <header class="app-header">
      <div class="brand">
        <h1>
          Proiectul 0x00 — Cod mașină x86
          <span class="badge">X86C v3 · 100% Python Stdlib · Offline</span>
        </h1>
        <p>Asamblor x86-32 (AT&amp;T) și codificare compactă fără pierderi (<code>.x86c</code>) cu verificare live byte-cu-byte.</p>
      </div>
      <div class="header-actions">
        <button id="theme-toggle" class="btn btn-sm" type="button" title="Schimbă tema">🌙 Mod întunecat</button>
      </div>
    </header>

    <nav class="tabs" role="tablist">
      <button class="tab-btn active" data-tab="encode" role="tab" aria-selected="true">
        1. Codare (.asm → Standard + .x86c)
      </button>
      <button class="tab-btn" data-tab="decode" role="tab" aria-selected="false">
        2. Decodare (.x86c → .asm + Verificare)
      </button>
      <button class="tab-btn" data-tab="explorer" role="tab" aria-selected="false">
        3. Explorator 90 Programe (Benchmark)
      </button>
    </nav>

    <!-- ================================================================ -->
    <!-- TAB 1: CODARE -->
    <!-- ================================================================ -->
    <section id="tab-encode" class="tab-panel active">
      <div class="card">
        <div class="card-title">
          <span>Intrare AT&amp;T Assembly (<code>.asm</code>)</span>
          <span id="enc-active-file" class="badge badge-neutral">Fișier: program.asm</span>
        </div>

        <div class="controls-grid">
          <div id="asm-dropzone" class="dropzone" tabindex="0" role="button" aria-label="Încarcă fișier .asm">
            <strong>📂 Trage un fișier <code>.asm</code> aici sau dă click</strong>
            <small>Acceptă <code>.asm</code>, <code>.s</code>, <code>.txt</code> · procesare locală instant</small>
            <input id="asm-file-input" type="file" accept=".asm,.s,.txt" class="hidden" />
          </div>

          <div class="sample-box">
            <label class="field-label" for="sample-select">Sau alege rapid din exemplele incluse (90 oficiale + 16 ascunse):</label>
            <select id="sample-select">
              <option value="">— Se încarcă lista de exemple... —</option>
            </select>
            <small style="color: var(--text-soft); font-size: 0.8rem;">Selectarea unui exemplu încarcă automat sursa și rulează codificarea.</small>
          </div>
        </div>

        <label class="field-label" for="asm-editor" style="margin-bottom: 6px;">Editor cod AT&amp;T x86-32 (poți edita liber · <code>Ctrl+Enter</code> codifică):</label>
        <textarea id="asm-editor" class="code-editor" spellcheck="false" placeholder=".text&#10;.global main&#10;main:&#10;    xorl %eax, %eax&#10;    ret"></textarea>

        <div class="editor-meta">
          <span id="asm-editor-stats">0 linii · 0 octeți (0 biți)</span>
          <div class="btn-group">
            <button id="btn-clear-asm" class="btn btn-sm" type="button">Golește editorul</button>
          </div>
        </div>

        <div class="action-row">
          <label class="checkbox-label" title="Păstrează exact numele etichetelor locale și directivele .equ din sursă (fișier .x86c ușor mai mare)">
            <input id="preserve-labels-cb" type="checkbox" />
            <span>Păstrează numele etichetelor locale (<code>--preserve-labels</code>)</span>
          </label>
          <button id="btn-encode" class="btn btn-primary" type="button">⚡ Codifică</button>
        </div>
      </div>

      <div id="encode-error" class="alert alert-danger hidden"></div>

      <div id="encode-results" class="hidden">
        <div id="encode-status-banner" class="alert alert-success">
          <div id="encode-status-left"></div>
          <div id="encode-status-badges" class="btn-group"></div>
        </div>

        <div class="metrics-grid">
          <div class="metric-card">
            <div class="metric-label">Sursă AT&amp;T (.asm)</div>
            <div id="m-asm-bytes" class="metric-value">—</div>
            <div id="m-asm-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Standard Total</div>
            <div id="m-std-bytes" class="metric-value">—</div>
            <div id="m-std-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card highlight">
            <div class="metric-label">Compact .x86c</div>
            <div id="m-x86c-bytes" class="metric-value">—</div>
            <div id="m-x86c-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Compresie &amp; Economie</div>
            <div id="m-ratio" class="metric-value">—</div>
            <div id="m-savings" class="metric-sub">—</div>
          </div>
        </div>

        <div class="bar-chart">
          <div class="bar-row">
            <strong>Sursă .asm</strong>
            <div class="bar-track"><div id="bar-asm" class="bar-fill bar-fill-asm" style="width: 100%"></div></div>
            <div id="bar-asm-val" class="bar-val">—</div>
          </div>
          <div class="bar-row">
            <strong>Standard Total</strong>
            <div class="bar-track"><div id="bar-std" class="bar-fill bar-fill-std" style="width: 50%"></div></div>
            <div id="bar-std-val" class="bar-val">—</div>
          </div>
          <div class="bar-row">
            <strong>Compact .x86c</strong>
            <div class="bar-track"><div id="bar-x86c" class="bar-fill bar-fill-x86c" style="width: 20%"></div></div>
            <div id="bar-x86c-val" class="bar-val">—</div>
          </div>
        </div>

        <div id="bit-breakdown-card" class="card hidden">
          <div class="card-title">
            <span>Defalcare pe biți (<code>.x86c</code>)</span>
            <div class="btn-group">
              <span id="bb-v2v3-badge" class="badge badge-success hidden"></span>
              <span id="bb-total-badge" class="badge badge-neutral"></span>
            </div>
          </div>
          <div id="bb-stacked-bar" class="stacked-bar" role="img" aria-label="Distribuția biților pe categorii"></div>
          <div class="bit-legend-wrap">
            <table class="bit-legend-table">
              <thead>
                <tr>
                  <th>Categorie</th>
                  <th class="num">Biți</th>
                  <th class="num">Octeți</th>
                  <th class="num">Procent</th>
                </tr>
              </thead>
              <tbody id="bb-legend-tbody"></tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="action-row" style="margin-bottom: 14px;">
            <div class="btn-group">
              <button id="btn-dl-x86c" class="btn btn-primary btn-sm" type="button">⬇ Descarcă .x86c</button>
              <button id="btn-dl-elf" class="btn btn-sm" type="button">⬇ Descarcă .o (ELF32)</button>
              <button id="btn-dl-bin" class="btn btn-sm" type="button">⬇ Descarcă .bin</button>
            </div>
            <button id="btn-send-to-decoder" class="btn btn-accent-soft btn-sm" type="button">
              Trimite .x86c la Decoder →
            </button>
          </div>

          <div class="subtabs">
            <div class="subtab-buttons">
              <button class="subtab-btn active" data-subtab="std-hex" type="button">Cod Mașină Standard (Hex)</button>
              <button class="subtab-btn" data-subtab="x86c-hex" type="button">Hex Binar .x86c</button>
              <button class="subtab-btn" data-subtab="dec-asm" type="button">Cod .asm Decodat</button>
            </div>
            <button id="btn-copy-enc-view" class="btn btn-sm" type="button">📋 Copiază</button>
          </div>

          <pre id="enc-code-output" class="code-view"></pre>
        </div>
      </div>
    </section>

    <!-- ================================================================ -->
    <!-- TAB 2: DECODARE -->
    <!-- ================================================================ -->
    <section id="tab-decode" class="tab-panel">
      <div class="card">
        <div class="card-title">
          <span>Decodare fișier compact (<code>.x86c</code>) → AT&amp;T <code>.asm</code></span>
          <span id="dec-active-file" class="badge badge-neutral">Niciun fișier .x86c încărcat</span>
        </div>

        <div id="x86c-dropzone" class="dropzone" tabindex="0" role="button" aria-label="Încarcă fișier .x86c">
          <strong>📦 Trage orice fișier <code>.x86c</code> aici sau dă click (ex. din <code>out/compact/</code>)</strong>
          <small>Acceptă <code>.x86c</code> sau <code>.bin</code> · poți folosi și butonul „Trimite .x86c la Decoder →” din Tab 1</small>
          <input id="x86c-file-input" type="file" accept=".x86c,.bin" class="hidden" />
        </div>

        <details id="orig-ref-details" class="optional-ref">
          <summary>Referință .asm originală (opțional — pentru verificare live byte-cu-byte)</summary>
          <div style="margin-top: 8px;">
            <textarea id="dec-original-asm" class="code-editor code-editor-sm" spellcheck="false" placeholder="Opțional: lipește codul .asm original aici pentru a verifica dacă fișierul .x86c decodat produce exact același cod mașină x86."></textarea>
            <div style="margin-top: 6px; text-align: right;">
              <button id="btn-clear-orig-ref" class="btn btn-sm" type="button">Șterge referința</button>
            </div>
          </div>
        </details>

        <div class="action-row">
          <span id="dec-input-info" style="font-size: 0.85rem; color: var(--text-soft);">Încarcă un fișier <code>.x86c</code> pentru a începe.</span>
          <button id="btn-decode" class="btn btn-primary" type="button" disabled>🔓 Decodează .x86c</button>
        </div>
      </div>

      <div id="decode-error" class="alert alert-danger hidden"></div>

      <div id="decode-results" class="hidden">
        <div id="decode-verify-banner" class="alert alert-info"></div>

        <div class="metrics-grid">
          <div class="metric-card highlight">
            <div class="metric-label">Intrare .x86c</div>
            <div id="d-x86c-bytes" class="metric-value">—</div>
            <div id="d-x86c-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Standard Re-asamblat</div>
            <div id="d-std-bytes" class="metric-value">—</div>
            <div id="d-std-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Obiect ELF32 (.o)</div>
            <div id="d-elf-bytes" class="metric-value">—</div>
            <div id="d-elf-sub" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Detalii Container</div>
            <div id="d-mode" class="metric-value">—</div>
            <div id="d-insns" class="metric-sub">—</div>
          </div>
        </div>

        <div class="split-grid">
          <div class="card" style="margin-bottom: 0;">
            <div class="card-title">
              <span>Cod AT&amp;T <code>.asm</code> reconstruit</span>
              <div class="btn-group">
                <button id="btn-copy-dec-asm" class="btn btn-sm" type="button">📋 Copiază</button>
                <button id="btn-dl-dec-asm" class="btn btn-primary btn-sm" type="button">⬇ Descarcă .asm</button>
              </div>
            </div>
            <pre id="dec-asm-output" class="code-view"></pre>
          </div>

          <div class="card" style="margin-bottom: 0;">
            <div class="card-title">
              <span>Cod Mașină Standard re-asamblat (Hex)</span>
              <div class="btn-group">
                <button id="btn-copy-dec-hex" class="btn btn-sm" type="button">📋 Copiază</button>
                <button id="btn-dl-dec-elf" class="btn btn-sm" type="button">⬇ Descarcă .o</button>
                <button id="btn-dl-dec-bin" class="btn btn-sm" type="button">⬇ Descarcă .bin</button>
              </div>
            </div>
            <pre id="dec-hex-output" class="code-view"></pre>
          </div>
        </div>
      </div>
    </section>

    <!-- ================================================================ -->
    <!-- TAB 3: EXPLORATOR 90 PROGRAME (BENCHMARK) -->
    <!-- ================================================================ -->
    <section id="tab-explorer" class="tab-panel">
      <div id="bench-loading" class="alert alert-info hidden">
        ⏳ Se calculează benchmark-ul pe cele 90 de programe oficiale (inclusiv verificarea round-trip 100% lossless)...
      </div>
      <div id="bench-error" class="alert alert-danger hidden"></div>

      <div id="bench-content" class="hidden">
        <div class="metrics-grid">
          <div class="metric-card">
            <div class="metric-label">Total Standard (90 prog.)</div>
            <div id="b-std-total" class="metric-value">—</div>
            <div id="b-std-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card highlight">
            <div class="metric-label">Total Compact .x86c</div>
            <div id="b-x86c-total" class="metric-value">—</div>
            <div id="b-x86c-bits" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Raport Global &amp; Economie</div>
            <div id="b-ratio" class="metric-value">—</div>
            <div id="b-bpi" class="metric-sub">—</div>
          </div>
          <div class="metric-card">
            <div class="metric-label">Verificare Lossless</div>
            <div id="b-pass" class="metric-value">—</div>
            <div id="b-insns" class="metric-sub">—</div>
          </div>
        </div>

        <div class="card">
          <div class="table-toolbar">
            <div class="search-wrap">
              <input id="bench-filter" type="search" placeholder="🔎 Filtrează după nume fișier sau mod (ex. 10.asm, range-v2)..." />
            </div>
            <div class="sort-wrap">
              <select id="bench-sort">
                <option value="default">Sortare: Ordine numerică</option>
                <option value="ratio-desc">Sortare: Cel mai mare raport</option>
                <option value="bpi-asc">Sortare: Cei mai puțini biți/instr</option>
                <option value="std-desc">Sortare: Standard Total (desc)</option>
                <option value="x86c-desc">Sortare: Compact .x86c (desc)</option>
              </select>
            </div>
            <button id="btn-bench-refresh" class="btn btn-sm" type="button">🔄 Reîmprospătează</button>
          </div>

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Fișier</th>
                  <th class="num">Instr.</th>
                  <th class="num">Std Total (B / biți)</th>
                  <th class="num">Compact .x86c (B / biți)</th>
                  <th class="num">Raport</th>
                  <th class="num">Biți / instr</th>
                  <th>Mod</th>
                  <th>Round-Trip</th>
                  <th>Acțiune</th>
                </tr>
              </thead>
              <tbody id="bench-tbody"></tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  </div>

  <div id="toast" class="toast"></div>

  <script>
    (function () {
      "use strict";

      const state = {
        activeTab: "encode",
        encodeFilename: "program.asm",
        encodeSubtab: "std-hex",
        encodeResult: null,
        decodeFilename: "",
        decodeX86cB64: "",
        decodeX86cSize: 0,
        decodeResult: null,
        benchmarkData: null,
      };

      const $ = (id) => document.getElementById(id);

      // ----- Theme Toggle -----
      function applyTheme(theme) {
        document.documentElement.setAttribute("data-theme", theme);
        $("theme-toggle").textContent = theme === "dark" ? "☀️ Mod luminos" : "🌙 Mod întunecat";
      }
      const savedTheme = (() => {
        try { return localStorage.getItem("x86c_theme"); } catch (_) { return null; }
      })();
      applyTheme(savedTheme || "light");
      $("theme-toggle").addEventListener("click", () => {
        const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
        applyTheme(next);
        try { localStorage.setItem("x86c_theme", next); } catch (_) {}
      });

      // ----- Toast -----
      let toastTimer = null;
      function showToast(msg) {
        const el = $("toast");
        el.textContent = msg;
        el.classList.add("show");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => el.classList.remove("show"), 2300);
      }

      // ----- Formatting Helpers -----
      function fmtInt(n) {
        return Number(n || 0).toLocaleString("ro-RO");
      }

      function fmtBytesBits(b) {
        return `${fmtInt(b)} B (${fmtInt(b * 8)} biți)`;
      }

      function stripExt(name) {
        const idx = name.lastIndexOf(".");
        return idx > 0 ? name.slice(0, idx) : name;
      }

      function b64ToBlob(b64, mime = "application/octet-stream") {
        const bin = atob(b64);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        return new Blob([bytes], { type: mime });
      }

      function arrayBufferToB64(buf) {
        const bytes = new Uint8Array(buf);
        let bin = "";
        const chunk = 0x8000;
        for (let i = 0; i < bytes.length; i += chunk) {
          bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
        }
        return btoa(bin);
      }

      function downloadBlob(blob, filename) {
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }

      async function copyText(text) {
        try {
          await navigator.clipboard.writeText(text);
          showToast("Copiat în clipboard!");
        } catch (_) {
          const ta = document.createElement("textarea");
          ta.value = text;
          document.body.appendChild(ta);
          ta.select();
          document.execCommand("copy");
          ta.remove();
          showToast("Copiat în clipboard!");
        }
      }

      // ----- Tab Switching -----
      function switchTab(tabName) {
        state.activeTab = tabName;
        document.querySelectorAll(".tab-btn").forEach((btn) => {
          const isAct = btn.dataset.tab === tabName;
          btn.classList.toggle("active", isAct);
          btn.setAttribute("aria-selected", isAct ? "true" : "false");
        });
        document.querySelectorAll(".tab-panel").forEach((p) => {
          p.classList.toggle("active", p.id === `tab-${tabName}`);
        });
        if (tabName === "explorer" && !state.benchmarkData) {
          loadBenchmark(false);
        }
      }

      document.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => switchTab(btn.dataset.tab));
      });

      // ----- Editor live stats -----
      function updateEditorMeta() {
        const text = $("asm-editor").value;
        const lines = text ? text.split(/\r?\n/).length : 0;
        const bytes = new TextEncoder().encode(text).length;
        $("asm-editor-stats").textContent = `${fmtInt(lines)} linii · ${fmtBytesBits(bytes)}`;
      }
      $("asm-editor").addEventListener("input", updateEditorMeta);
      $("asm-editor").addEventListener("keydown", (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
          e.preventDefault();
          runEncode();
        }
      });

      $("btn-clear-asm").addEventListener("click", () => {
        $("asm-editor").value = "";
        state.encodeFilename = "program.asm";
        $("enc-active-file").textContent = "Fișier: program.asm";
        $("sample-select").value = "";
        updateEditorMeta();
      });

      // ----- Drag & Drop Helper -----
      function wireDropzone(zoneEl, inputEl, onFile) {
        zoneEl.addEventListener("click", () => inputEl.click());
        zoneEl.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputEl.click();
          }
        });
        ["dragenter", "dragover"].forEach((ev) => {
          zoneEl.addEventListener(ev, (e) => {
            e.preventDefault();
            zoneEl.classList.add("drag-over");
          });
        });
        ["dragleave", "drop"].forEach((ev) => {
          zoneEl.addEventListener(ev, (e) => {
            e.preventDefault();
            zoneEl.classList.remove("drag-over");
          });
        });
        zoneEl.addEventListener("drop", (e) => {
          const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
          if (file) onFile(file);
        });
        inputEl.addEventListener("change", () => {
          const file = inputEl.files && inputEl.files[0];
          if (file) onFile(file);
          inputEl.value = "";
        });
      }

      wireDropzone($("asm-dropzone"), $("asm-file-input"), (file) => {
        const reader = new FileReader();
        reader.onload = () => {
          state.encodeFilename = file.name || "program.asm";
          $("enc-active-file").textContent = `Fișier: ${state.encodeFilename}`;
          $("sample-select").value = "";
          $("asm-editor").value = String(reader.result || "");
          updateEditorMeta();
          runEncode();
        };
        reader.readAsText(file, "utf-8");
      });

      wireDropzone($("x86c-dropzone"), $("x86c-file-input"), (file) => {
        const reader = new FileReader();
        reader.onload = () => {
          const b64 = arrayBufferToB64(reader.result);
          setDecoderInput(file.name || "program.x86c", b64, file.size, "");
          runDecode();
        };
        reader.readAsArrayBuffer(file);
      });

      // ----- Load Sample List & Single Sample -----
      async function loadSamplesList() {
        try {
          const res = await fetch("/api/samples");
          const data = await res.json();
          const sel = $("sample-select");
          sel.innerHTML = '<option value="">— Alege un program exemplu —</option>';

          if (data.official && data.official.length) {
            const og = document.createElement("optgroup");
            og.label = `Programe oficiale (${data.official.length}) — tests/asm/`;
            data.official.forEach((s) => {
              const opt = document.createElement("option");
              opt.value = s.path;
              opt.textContent = `${s.name} (${fmtInt(s.size)} B)`;
              og.appendChild(opt);
            });
            sel.appendChild(og);
          }

          if (data.hidden && data.hidden.length) {
            const og2 = document.createElement("optgroup");
            og2.label = `Programe ascunse (${data.hidden.length}) — tests/synthetic_hidden/`;
            data.hidden.forEach((s) => {
              const opt = document.createElement("option");
              opt.value = s.path;
              opt.textContent = `${s.name} (${fmtInt(s.size)} B)`;
              og2.appendChild(opt);
            });
            sel.appendChild(og2);
          }

          // Load 1.asm automatically on startup for immediate first impression
          if (data.official && data.official.length) {
            sel.value = data.official[0].path;
            await loadSample(data.official[0].path, true);
          }
        } catch (err) {
          $("sample-select").innerHTML = '<option value="">Eroare la încărcarea exemplelor</option>';
        }
      }

      async function loadSample(path, autoEncode = true) {
        if (!path) return;
        try {
          const res = await fetch(`/api/sample?path=${encodeURIComponent(path)}`);
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || "Nu s-a putut citi exemplul.");
          state.encodeFilename = data.filename;
          $("enc-active-file").textContent = `Fișier: ${data.filename}`;
          $("asm-editor").value = data.asm_text;
          $("sample-select").value = path;
          updateEditorMeta();
          if (autoEncode) await runEncode();
        } catch (err) {
          showEncodeError(err.message);
        }
      }

      $("sample-select").addEventListener("change", (e) => {
        if (e.target.value) loadSample(e.target.value, true);
      });

      // ----- Encode Action -----
      function showEncodeError(msg) {
        const el = $("encode-error");
        el.textContent = `⚠️ ${msg}`;
        el.classList.remove("hidden");
      }

      const BIT_CATEGORIES = [
        { key: "text_ops", label: "Opcode-uri .text", color: "#2563eb" },
        { key: "rodata_strings", label: "Șiruri .rodata", color: "#059669" },
        { key: "data_bss", label: "Date & .bss", color: "#d97706" },
        { key: "immediates", label: "Constante imediate", color: "#7c3aed" },
        { key: "registers", label: "Registre", color: "#0891b2" },
        { key: "memory_stack", label: "Memorie & stivă", color: "#db2777" },
        { key: "symbols_branches", label: "Simboluri & salturi", color: "#4f46e5" },
        { key: "header_flush", label: "Antet & flush", color: "#64748b" },
      ];

      function renderBitBreakdown(bb) {
        const card = $("bit-breakdown-card");
        if (!bb || typeof bb !== "object") {
          card.classList.add("hidden");
          return;
        }
        card.classList.remove("hidden");

        const totalBits = Number(bb.total_bits || 0);
        const totalBytes = Number(bb.total_bytes || 0);
        $("bb-total-badge").textContent = `Total: ${fmtInt(totalBits)} biți (${fmtInt(totalBytes)} B) · ${bb.mode_name || ""}`;

        const v2v3 = $("bb-v2v3-badge");
        if (typeof bb.v2_bytes === "number" && typeof bb.v3_bytes === "number") {
          const diff = bb.v3_bytes - bb.v2_bytes;
          if (diff < 0) {
            v2v3.className = "badge badge-success";
            v2v3.textContent = `v3 vs v2: ${bb.v3_bytes} B vs ${bb.v2_bytes} B (${diff} B)`;
          } else if (diff === 0) {
            v2v3.className = "badge badge-neutral";
            v2v3.textContent = `v3 vs v2: egal (${bb.v3_bytes} B)`;
          } else {
            v2v3.className = "badge badge-info";
            v2v3.textContent = `v2 ales anti-regresie: ${bb.v2_bytes} B (v3: ${bb.v3_bytes} B)`;
          }
          v2v3.classList.remove("hidden");
        } else {
          v2v3.classList.add("hidden");
        }

        const bar = $("bb-stacked-bar");
        const tbody = $("bb-legend-tbody");
        bar.innerHTML = "";
        tbody.innerHTML = "";

        const frag = document.createDocumentFragment();
        BIT_CATEGORIES.forEach((cat) => {
          const entry = bb[cat.key] || { bits: 0, bytes: 0, pct: 0 };
          const bits = Number(entry.bits || 0);
          const bytes = Number(entry.bytes || 0);
          const pct = Number(entry.pct || 0);

          if (pct > 0) {
            const seg = document.createElement("div");
            seg.className = "stacked-seg";
            seg.style.width = `${pct}%`;
            seg.style.background = cat.color;
            seg.title = `${cat.label}: ${bits.toFixed(2)} biți (${bytes.toFixed(2)} B · ${pct.toFixed(2)}%)`;
            bar.appendChild(seg);
          }

          const tr = document.createElement("tr");
          const tdName = document.createElement("td");
          const sw = document.createElement("span");
          sw.className = "swatch";
          sw.style.background = cat.color;
          tdName.appendChild(sw);
          tdName.appendChild(document.createTextNode(cat.label));

          const tdBits = document.createElement("td");
          tdBits.className = "num";
          tdBits.textContent = `${bits.toFixed(2)} b`;

          const tdBytes = document.createElement("td");
          tdBytes.className = "num";
          tdBytes.textContent = `${bytes.toFixed(2)} B`;

          const tdPct = document.createElement("td");
          tdPct.className = "num";
          tdPct.textContent = `${pct.toFixed(2)}%`;

          tr.appendChild(tdName);
          tr.appendChild(tdBits);
          tr.appendChild(tdBytes);
          tr.appendChild(tdPct);
          frag.appendChild(tr);
        });

        const totalRow = document.createElement("tr");
        totalRow.className = "bb-total-row";
        totalRow.innerHTML = `
          <td>Total (.x86c)</td>
          <td class="num">${totalBits.toFixed(2)} b</td>
          <td class="num">${totalBytes.toFixed(2)} B</td>
          <td class="num">100.00%</td>
        `;
        frag.appendChild(totalRow);
        tbody.appendChild(frag);
      }

      function renderEncodeSubtab() {
        const r = state.encodeResult;
        if (!r) return;
        document.querySelectorAll(".subtab-btn").forEach((b) => {
          b.classList.toggle("active", b.dataset.subtab === state.encodeSubtab);
        });
        if (state.encodeSubtab === "std-hex") {
          $("enc-code-output").textContent = r.std_hex_listing || "";
        } else if (state.encodeSubtab === "x86c-hex") {
          $("enc-code-output").textContent = r.x86c_hex_dump || "";
        } else {
          $("enc-code-output").textContent = r.decoded_asm || "";
        }
      }

      document.querySelectorAll(".subtab-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.encodeSubtab = btn.dataset.subtab;
          renderEncodeSubtab();
        });
      });

      async function runEncode() {
        const btn = $("btn-encode");
        btn.disabled = true;
        btn.textContent = "⏳ Se codifică...";
        $("encode-error").classList.add("hidden");

        try {
          const res = await fetch("/api/encode", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              filename: state.encodeFilename,
              asm_text: $("asm-editor").value,
              preserve_labels: $("preserve-labels-cb").checked,
            }),
          });
          const data = await res.json();
          if (!res.ok || data.error) {
            $("encode-results").classList.add("hidden");
            showEncodeError(data.error || "Eroare la codificare.");
            return;
          }

          state.encodeResult = data;
          $("encode-results").classList.remove("hidden");

          // Status banner
          const banner = $("encode-status-banner");
          banner.className = `alert ${data.roundtrip_ok ? "alert-success" : "alert-danger"}`;
          $("encode-status-left").textContent = data.roundtrip_ok
            ? "✓ Round-Trip 100% Lossless PASS — Codul decodat reproduce exact codul mașină standard!"
            : "✗ Atenție: Verificarea Round-Trip nu a confirmat potrivirea exactă.";

          $("encode-status-badges").innerHTML = [
            `<span class="badge">Mod: ${data.mode_name}</span>`,
            `<span class="badge badge-neutral">Instrucțiuni: ${fmtInt(data.instructions)}</span>`,
            `<span class="badge badge-neutral">Idiomuri fuzionate: ${fmtInt(data.idioms_fused)}</span>`,
            `<span class="badge badge-neutral">ELF32 .o: ${fmtInt(data.elf_bytes)} B</span>`,
          ].join("");

          // Metric cards (bytes + bits)
          $("m-asm-bytes").textContent = `${fmtInt(data.asm_bytes)} B`;
          $("m-asm-bits").textContent = `${fmtInt(data.asm_bytes * 8)} biți`;

          $("m-std-bytes").textContent = `${fmtInt(data.std_total_bytes)} B`;
          $("m-std-bits").textContent =
            `${fmtInt(data.std_total_bytes * 8)} biți (.text ${data.std_text_bytes} · .data ${data.std_data_bytes} · .rodata ${data.std_rodata_bytes})`;

          $("m-x86c-bytes").textContent = `${fmtInt(data.x86c_bytes)} B`;
          $("m-x86c-bits").textContent =
            `${fmtInt(data.x86c_bytes * 8)} biți (${data.bits_per_insn_x86c.toFixed(1)} vs ${data.bits_per_insn_std.toFixed(1)} biți/instr)`;

          $("m-ratio").textContent = `${data.std_over_x86c.toFixed(2)}× vs Std`;
          $("m-savings").textContent =
            `Economie ${data.savings_vs_std_pct.toFixed(1)}% · ${data.asm_over_x86c.toFixed(2)}× vs .asm`;

          // Comparison bars
          const maxB = Math.max(data.asm_bytes, data.std_total_bytes, data.x86c_bytes, 1);
          $("bar-asm").style.width = `${Math.max(2, (data.asm_bytes / maxB) * 100)}%`;
          $("bar-std").style.width = `${Math.max(2, (data.std_total_bytes / maxB) * 100)}%`;
          $("bar-x86c").style.width = `${Math.max(2, (data.x86c_bytes / maxB) * 100)}%`;
          $("bar-asm-val").textContent = fmtBytesBits(data.asm_bytes);
          $("bar-std-val").textContent = fmtBytesBits(data.std_total_bytes);
          $("bar-x86c-val").textContent = fmtBytesBits(data.x86c_bytes);

          renderBitBreakdown(data.bit_breakdown);
          renderEncodeSubtab();
        } catch (err) {
          showEncodeError(`Conexiune eșuată cu serverul local: ${err.message}`);
        } finally {
          btn.disabled = false;
          btn.textContent = "⚡ Codifică";
        }
      }

      $("btn-encode").addEventListener("click", runEncode);
      $("preserve-labels-cb").addEventListener("change", () => {
        if ($("asm-editor").value.trim()) runEncode();
      });

      $("btn-dl-x86c").addEventListener("click", () => {
        if (!state.encodeResult) return;
        const base = stripExt(state.encodeResult.filename);
        downloadBlob(b64ToBlob(state.encodeResult.x86c_b64), `${base}.x86c`);
      });

      $("btn-dl-elf").addEventListener("click", () => {
        if (!state.encodeResult) return;
        const base = stripExt(state.encodeResult.filename);
        downloadBlob(b64ToBlob(state.encodeResult.elf_b64), `${base}.o`);
      });

      $("btn-dl-bin").addEventListener("click", () => {
        if (!state.encodeResult) return;
        const base = stripExt(state.encodeResult.filename);
        downloadBlob(b64ToBlob(state.encodeResult.std_bin_b64), `${base}.bin`);
      });

      $("btn-copy-enc-view").addEventListener("click", () => {
        copyText($("enc-code-output").textContent || "");
      });

      $("btn-send-to-decoder").addEventListener("click", () => {
        if (!state.encodeResult) return;
        const base = stripExt(state.encodeResult.filename);
        setDecoderInput(
          `${base}.x86c`,
          state.encodeResult.x86c_b64,
          state.encodeResult.x86c_bytes,
          $("asm-editor").value
        );
        switchTab("decode");
        showToast("Fișierul .x86c și referința originală au fost preîncărcate în Decoder!");
      });

      // ----- Decoder Tab -----
      function setDecoderInput(filename, b64, byteLen, origAsm) {
        state.decodeFilename = filename;
        state.decodeX86cB64 = b64;
        state.decodeX86cSize = byteLen;
        $("dec-active-file").textContent = `Fișier: ${filename} (${fmtBytesBits(byteLen)})`;
        $("dec-input-info").textContent = origAsm
          ? `Pregătit: ${filename} (${fmtBytesBits(byteLen)}) + referință .asm originală atașată.`
          : `Pregătit: ${filename} (${fmtBytesBits(byteLen)}).`;
        $("dec-original-asm").value = origAsm || "";
        $("btn-decode").disabled = !b64;
        $("decode-error").classList.add("hidden");
      }

      $("btn-clear-orig-ref").addEventListener("click", () => {
        $("dec-original-asm").value = "";
        showToast("Referința originală a fost ștearsă.");
      });

      async function runDecode() {
        if (!state.decodeX86cB64) return;
        const btn = $("btn-decode");
        btn.disabled = true;
        btn.textContent = "⏳ Se decodează...";
        $("decode-error").classList.add("hidden");

        try {
          const res = await fetch("/api/decode", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              filename: state.decodeFilename || "program.x86c",
              x86c_b64: state.decodeX86cB64,
              original_asm_text: $("dec-original-asm").value,
            }),
          });
          const data = await res.json();
          if (!res.ok || data.error) {
            $("decode-results").classList.add("hidden");
            $("decode-error").textContent = `⚠️ ${data.error || "Eroare la decodare."}`;
            $("decode-error").classList.remove("hidden");
            return;
          }

          state.decodeResult = data;
          $("decode-results").classList.remove("hidden");

          const vb = $("decode-verify-banner");
          if (data.matches_original === true) {
            vb.className = "alert alert-success";
            vb.textContent = "✓ Verificare Byte-cu-Byte PASS — Codul mașină standard re-asamblat din .x86c este 100% identic cu sursa originală!";
          } else if (data.matches_original === false) {
            vb.className = "alert alert-danger";
            vb.textContent = data.original_error
              ? `✗ Verificarea nu a reușit: ${data.original_error}`
              : "✗ Diferență detectată între codul mașină decodat și sursa .asm de referință.";
          } else {
            vb.className = "alert alert-info";
            vb.textContent = "ℹ️ Decodare completă fără erori. Adaugă opțional sursa .asm originală mai sus pentru verificare byte-cu-byte.";
          }

          $("d-x86c-bytes").textContent = `${fmtInt(data.x86c_bytes)} B`;
          $("d-x86c-bits").textContent = `${fmtInt(data.x86c_bytes * 8)} biți`;
          $("d-std-bytes").textContent = `${fmtInt(data.std_total_bytes)} B`;
          $("d-std-bits").textContent = `${fmtInt(data.std_total_bytes * 8)} biți (.text ${data.std_text_bytes} B)`;
          $("d-elf-bytes").textContent = `${fmtInt(data.elf_bytes)} B`;
          $("d-elf-sub").textContent = `${fmtInt(data.elf_bytes * 8)} biți`;
          $("d-mode").textContent = data.mode_name;
          $("d-insns").textContent = `${fmtInt(data.instructions)} instrucțiuni`;

          $("dec-asm-output").textContent = data.decoded_asm || "";
          $("dec-hex-output").textContent = data.std_hex_listing || "";
        } catch (err) {
          $("decode-error").textContent = `⚠️ Eroare de rețea: ${err.message}`;
          $("decode-error").classList.remove("hidden");
        } finally {
          btn.disabled = false;
          btn.textContent = "🔓 Decodează .x86c";
        }
      }

      $("btn-decode").addEventListener("click", runDecode);
      $("btn-copy-dec-asm").addEventListener("click", () => copyText($("dec-asm-output").textContent || ""));
      $("btn-copy-dec-hex").addEventListener("click", () => copyText($("dec-hex-output").textContent || ""));

      $("btn-dl-dec-asm").addEventListener("click", () => {
        if (!state.decodeResult) return;
        const base = stripExt(state.decodeResult.filename);
        const blob = new Blob([state.decodeResult.decoded_asm], { type: "text/plain;charset=utf-8" });
        downloadBlob(blob, `${base}_decoded.asm`);
      });

      $("btn-dl-dec-elf").addEventListener("click", () => {
        if (!state.decodeResult) return;
        const base = stripExt(state.decodeResult.filename);
        downloadBlob(b64ToBlob(state.decodeResult.elf_b64), `${base}.o`);
      });

      $("btn-dl-dec-bin").addEventListener("click", () => {
        if (!state.decodeResult) return;
        const base = stripExt(state.decodeResult.filename);
        downloadBlob(b64ToBlob(state.decodeResult.std_bin_b64), `${base}.bin`);
      });

      // ----- Explorer / Benchmark Tab -----
      async function loadBenchmark(forceRefresh = false) {
        $("bench-loading").classList.remove("hidden");
        $("bench-error").classList.add("hidden");
        try {
          const url = forceRefresh ? "/api/benchmark?refresh=1" : "/api/benchmark";
          const res = await fetch(url);
          const data = await res.json();
          if (!res.ok || data.error) throw new Error(data.error || "Eroare la calcularea benchmark-ului.");
          state.benchmarkData = data;
          renderBenchmarkSummary(data.summary);
          renderBenchmarkTable();
          $("bench-content").classList.remove("hidden");
        } catch (err) {
          $("bench-error").textContent = `⚠️ ${err.message}`;
          $("bench-error").classList.remove("hidden");
        } finally {
          $("bench-loading").classList.add("hidden");
        }
      }

      function renderBenchmarkSummary(s) {
        $("b-std-total").textContent = `${fmtInt(s.total_std_bytes)} B`;
        $("b-std-bits").textContent = `${fmtInt(s.total_std_bytes * 8)} biți (.text ${fmtInt(s.total_std_text_bytes)} B)`;

        $("b-x86c-total").textContent = `${fmtInt(s.total_x86c_bytes)} B`;
        $("b-x86c-bits").textContent = `${fmtInt(s.total_x86c_bytes * 8)} biți (economie ${s.savings_vs_std_pct.toFixed(1)}%)`;

        $("b-ratio").textContent = `${s.std_over_x86c.toFixed(2)}× vs Std`;
        $("b-bpi").textContent = `${s.bits_per_insn_x86c.toFixed(2)} vs ${s.bits_per_insn_std.toFixed(2)} biți/instr`;

        $("b-pass").textContent = s.all_roundtrip_ok ? `${s.total_files}/${s.total_files} PASS` : "EȘUAT";
        $("b-insns").textContent = `${fmtInt(s.total_instructions)} instrucțiuni · ${fmtInt(s.total_idioms_fused)} idiomuri`;
      }

      function renderBenchmarkTable() {
        if (!state.benchmarkData) return;
        const q = ($("bench-filter").value || "").trim().toLowerCase();
        const sortMode = $("bench-sort").value;

        let rows = state.benchmarkData.files.slice();
        if (q) {
          rows = rows.filter((r) => r.name.toLowerCase().includes(q) || r.mode_name.toLowerCase().includes(q));
        }

        if (sortMode === "ratio-desc") rows.sort((a, b) => b.std_over_x86c - a.std_over_x86c);
        else if (sortMode === "bpi-asc") rows.sort((a, b) => a.bits_per_insn_x86c - b.bits_per_insn_x86c);
        else if (sortMode === "std-desc") rows.sort((a, b) => b.std_total_bytes - a.std_total_bytes);
        else if (sortMode === "x86c-desc") rows.sort((a, b) => b.x86c_bytes - a.x86c_bytes);

        const tbody = $("bench-tbody");
        tbody.innerHTML = "";
        const frag = document.createDocumentFragment();

        rows.forEach((r) => {
          const tr = document.createElement("tr");
          const barPct = Math.max(5, Math.min(100, Math.round(r.savings_vs_std_pct)));
          tr.innerHTML = `
            <td><strong>${r.name}</strong></td>
            <td class="num">${fmtInt(r.instructions)}</td>
            <td class="num">${fmtInt(r.std_total_bytes)} B / ${fmtInt(r.std_total_bytes * 8)} b</td>
            <td class="num"><strong>${fmtInt(r.x86c_bytes)} B</strong> / ${fmtInt(r.x86c_bytes * 8)} b</td>
            <td class="num">
              <strong>${r.std_over_x86c.toFixed(2)}×</strong>
              <span class="mini-bar" title="Economie ${r.savings_vs_std_pct.toFixed(1)}%"><span style="width:${barPct}%"></span></span>
            </td>
            <td class="num">${r.bits_per_insn_x86c.toFixed(1)} <span style="color:var(--text-soft)">(${r.bits_per_insn_std.toFixed(1)})</span></td>
            <td><span class="badge badge-neutral">${r.mode_name}</span></td>
            <td><span class="badge ${r.roundtrip_ok ? "badge-success" : "badge-danger"}">${r.roundtrip_ok ? "PASS" : "FAIL"}</span></td>
            <td><button class="btn btn-accent-soft btn-sm open-sample-btn" data-path="${r.path}" type="button">Deschide</button></td>
          `;
          frag.appendChild(tr);
        });

        tbody.appendChild(frag);
      }

      $("bench-tbody").addEventListener("click", (e) => {
        const btn = e.target.closest(".open-sample-btn");
        if (!btn) return;
        const path = btn.dataset.path;
        switchTab("encode");
        loadSample(path, true);
        showToast(`Încărcat ${path}`);
      });

      $("bench-filter").addEventListener("input", renderBenchmarkTable);
      $("bench-sort").addEventListener("change", renderBenchmarkTable);
      $("btn-bench-refresh").addEventListener("click", () => loadBenchmark(true));

      // Init
      loadSamplesList();
    })();
  </script>
</body>
</html>
"""


# ============================================================================
# HTTP Request Handler & ThreadingHTTPServer
# ============================================================================


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[BaseHTTPRequestHandler], quiet: bool = False):
        self.quiet = quiet
        super().__init__(server_address, handler_cls)


class X86CWebHandler(BaseHTTPRequestHandler):
    """HTTP handler serving the offline Romanian UI and JSON API endpoints."""

    server: _ReusableThreadingHTTPServer

    def log_message(self, format: str, *args: object) -> None:
        if getattr(self.server, "quiet", False):
            return
        super().log_message(format, *args)

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, raw, "application/json; charset=utf-8")

    def _read_json_body(self) -> tuple[dict[str, object] | None, tuple[int, dict[str, object]] | None]:
        raw_len = self.headers.get("Content-Length", "")
        try:
            length = int(raw_len) if raw_len else 0
        except ValueError:
            return None, (int(HTTPStatus.BAD_REQUEST), {"error": "Antet Content-Length invalid."})

        if length < 0 or length > MAX_REQUEST_BYTES:
            return None, (
                int(HTTPStatus.REQUEST_ENTITY_TOO_LARGE),
                {"error": "Dimensiunea cererii depășește limita admisă (10 MiB)."},
            )

        raw = self.rfile.read(length) if length > 0 else b""
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, (int(HTTPStatus.BAD_REQUEST), {"error": f"Corp JSON invalid: {exc}"})

        if not isinstance(parsed, dict):
            return None, (int(HTTPStatus.BAD_REQUEST), {"error": "Corpul JSON trebuie să fie un obiect."})
        return parsed, None

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if route in ("/", "/index.html"):
            self._send_bytes(int(HTTPStatus.OK), INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return

        if route == "/api/samples":
            self._send_json(int(HTTPStatus.OK), list_samples_payload())
            return

        if route == "/api/sample":
            rel_list = query.get("path") or []
            rel_path = rel_list[0] if rel_list else ""
            try:
                payload = read_sample_payload(rel_path)
            except PermissionError as exc:
                self._send_json(int(HTTPStatus.FORBIDDEN), {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(int(HTTPStatus.BAD_REQUEST), {"error": str(exc)})
                return
            except FileNotFoundError as exc:
                self._send_json(int(HTTPStatus.NOT_FOUND), {"error": str(exc)})
                return
            self._send_json(int(HTTPStatus.OK), payload)
            return

        if route == "/api/benchmark":
            refresh_vals = query.get("refresh") or []
            force = bool(refresh_vals and refresh_vals[0] in ("1", "true", "yes"))
            try:
                payload = get_benchmark_payload(force_refresh=force)
            except Exception as exc:
                self._send_json(int(HTTPStatus.INTERNAL_SERVER_ERROR), {"error": f"Eroare benchmark: {exc}"})
                return
            self._send_json(int(HTTPStatus.OK), payload)
            return

        self._send_json(int(HTTPStatus.NOT_FOUND), {"error": f"Ruta nu a fost găsită: {route}"})

    def do_POST(self) -> None:
        route = urllib.parse.urlsplit(self.path).path

        if route == "/api/encode":
            body, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            assert body is not None
            status, payload = encode_api_payload(body)
            self._send_json(status, payload)
            return

        if route == "/api/decode":
            body, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            assert body is not None
            status, payload = decode_api_payload(body)
            self._send_json(status, payload)
            return

        self._send_json(int(HTTPStatus.NOT_FOUND), {"error": f"Ruta POST nu a fost găsită: {route}"})


def create_server(host: str = "127.0.0.1", port: int = 8000, quiet: bool = False) -> _ReusableThreadingHTTPServer:
    """Create and return a configured `ThreadingHTTPServer` instance (useful for embedding/testing)."""
    return _ReusableThreadingHTTPServer((host, port), X86CWebHandler, quiet=quiet)


def run_server(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> int:
    """Start the local Romanian Web UI server and block until interrupted (Ctrl+C)."""
    server = create_server(host=host, port=port, quiet=False)
    bound_host, bound_port = server.server_address[:2]
    url = f"http://{bound_host}:{bound_port}/"
    print(f"[X86C Web UI] Interfața web rulează la: {url}")
    print("[X86C Web UI] Apasă Ctrl+C pentru oprire.")

    timer: threading.Timer | None = None
    if open_browser:
        timer = threading.Timer(0.4, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[X86C Web UI] Server oprit.")
    finally:
        if timer is not None:
            timer.cancel()
        server.server_close()
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m src.web_ui",
        description="Interfață web locală (zero dependențe) pentru Proiectul 0x00 — Cod mașină x86 (X86C v3).",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Adresa de ascultare (implicit: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Portul HTTP (implicit: 8000)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Nu deschide automat browserul la pornirea serverului",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    return run_server(host=args.host, port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
