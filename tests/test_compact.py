"""Lossless round-trip, determinism, MicroISA disassembly, and efficiency tests (`src/compact_*.py`, `src/cli.py`)."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zlib

from src.cli import _standard_payload_bytes, compare_elf_snapshots, main as cli_main, parse_elf32_relocatable
from src.compact_codec import (
    HEADER_MAGIC_V1,
    HEADER_MAGIC_V2,
    HEADER_MAGIC_V3,
    MODE_V2_DEFLATE,
    MODE_V2_RAW,
    decode_compact,
    decode_compact_to_asm,
    decode_v2_range,
    decode_v3_range,
    decode_v4_range,
    encode_asm_to_compact,
    encode_compact,
    encode_compact_with_stats,
    encode_v2_range,
    encode_v3_range,
    encode_v4_range,
    profile_compact_bits,
)
from src.compact_isa import canonicalize_program, decode_micro_isa, disassemble_micro_isa, encode_micro_isa
from src.elf32 import to_elf32_object
from src.encoder import encode_program
from src.parser import parse_asm, parse_asm_file

ROOT_DIR = Path(__file__).resolve().parent.parent
OFFICIAL_ASM_DIR = ROOT_DIR / "tests" / "asm"
SYNTHETIC_ASM_DIR = ROOT_DIR / "tests" / "synthetic_hidden"
EDGE_CASES_DIR = ROOT_DIR / "edge_cases"
GAS_BIN = shutil.which("as")


class TestCompactCodec(unittest.TestCase):
    def test_all_90_official_programs_lossless_round_trip(self) -> None:
        files = sorted(OFFICIAL_ASM_DIR.glob("*.asm"))
        self.assertEqual(len(files), 90)

        total_asm = 0
        total_std = 0
        total_x86c = 0

        for path in files:
            with self.subTest(file=path.name):
                asm_raw = path.read_bytes()
                prog_orig = parse_asm_file(path)
                enc_orig = encode_program(prog_orig)
                snap_orig = parse_elf32_relocatable(to_elf32_object(enc_orig))

                compact_bytes = encode_compact(prog_orig)
                self.assertGreater(len(compact_bytes), 0)
                # Determinism check
                self.assertEqual(compact_bytes, encode_compact(prog_orig))

                # Direct IR round-trip -> 100% byte-for-byte machine code & ELF32 equivalence
                prog_ir_rt = decode_compact(compact_bytes)
                enc_ir_rt = encode_program(prog_ir_rt)
                self.assertEqual(enc_ir_rt, enc_orig, f"EncodedProgram mismatch on {path.name}")
                snap_ir_rt = parse_elf32_relocatable(to_elf32_object(enc_ir_rt))
                self.assertEqual(
                    compare_elf_snapshots(snap_ir_rt, snap_orig),
                    [],
                    f"Direct IR decode ELF mismatch on {path.name}",
                )

                # Decoded ASM text -> parse -> 100% byte-for-byte machine code & ELF32 equivalence
                decoded_asm = decode_compact_to_asm(compact_bytes)
                prog_txt_rt = parse_asm(decoded_asm, source_path=str(path))
                enc_txt_rt = encode_program(prog_txt_rt)
                self.assertEqual(enc_txt_rt, enc_orig, f"Decoded ASM EncodedProgram mismatch on {path.name}")
                snap_txt_rt = parse_elf32_relocatable(to_elf32_object(enc_txt_rt))
                self.assertEqual(
                    compare_elf_snapshots(snap_txt_rt, snap_orig),
                    [],
                    f"Decoded ASM text round-trip ELF mismatch on {path.name}",
                )

                total_asm += len(asm_raw)
                total_std += _standard_payload_bytes(enc_orig)
                total_x86c += len(compact_bytes)

        self.assertLess(
            total_x86c,
            total_std,
            f"Aggregate .x86c ({total_x86c}B) must be smaller than standard machine code ({total_std}B)",
        )
        self.assertLess(
            total_x86c,
            total_asm,
            f"Aggregate .x86c ({total_x86c}B) must be smaller than AT&T .asm source ({total_asm}B)",
        )

    @unittest.skipUnless(GAS_BIN, "GNU as required for external decoded ASM verification")
    def test_decoded_asm_matches_original_under_gnu_as_across_106_programs(self) -> None:
        assert GAS_BIN is not None
        all_files = sorted(OFFICIAL_ASM_DIR.glob("*.asm")) + sorted(SYNTHETIC_ASM_DIR.glob("h*.asm"))
        self.assertEqual(len(all_files), 106)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for path in all_files:
                with self.subTest(file=path.name):
                    prog_orig = parse_asm_file(path)
                    decoded_asm = decode_compact_to_asm(encode_compact(prog_orig))
                    dec_s = tmp / "decoded.s"
                    orig_o = tmp / "orig.o"
                    dec_o = tmp / "dec.o"
                    dec_s.write_text(decoded_asm, encoding="utf-8")
                    r1 = subprocess.run([GAS_BIN, "--32", str(path), "-o", str(orig_o)], capture_output=True, text=True)
                    r2 = subprocess.run([GAS_BIN, "--32", str(dec_s), "-o", str(dec_o)], capture_output=True, text=True)
                    self.assertEqual(r1.returncode, 0, r1.stderr)
                    self.assertEqual(r2.returncode, 0, f"GAS failed on decoded {path.name}:\n{r2.stderr}")
                    diffs = compare_elf_snapshots(
                        parse_elf32_relocatable(dec_o.read_bytes()),
                        parse_elf32_relocatable(orig_o.read_bytes()),
                    )
                    self.assertEqual(diffs, [], f"GAS ELF mismatch after X86C decode on {path.name}: {diffs}")

    def test_preserve_labels_option_when_supported(self) -> None:
        sig = inspect.signature(encode_compact)
        if "preserve_labels" not in sig.parameters:
            return
        for path in [OFFICIAL_ASM_DIR / "10.asm", OFFICIAL_ASM_DIR / "105.asm", SYNTHETIC_ASM_DIR / "h16.asm"]:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                cbytes = encode_compact(prog, preserve_labels=True)
                dec_prog = decode_compact(cbytes)
                self.assertEqual(encode_program(dec_prog), encode_program(prog))
                dec_asm = decode_compact_to_asm(cbytes)
                for lbl in ("rezultat", "gata", "iesire_dp"):
                    if lbl in path.read_text(encoding="utf-8"):
                        self.assertIn(lbl, dec_asm)

    def test_layer1_micro_isa_direct_round_trip_and_disassembly(self) -> None:
        for path in [OFFICIAL_ASM_DIR / "1.asm", OFFICIAL_ASM_DIR / "100.asm", SYNTHETIC_ASM_DIR / "h16.asm"]:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                res = encode_micro_isa(prog)
                micro_bytes = getattr(res, "micro_bytes", res[0] if isinstance(res, tuple) else res)
                self.assertIsInstance(micro_bytes, bytes)
                dec_prog = decode_micro_isa(micro_bytes)
                self.assertEqual(encode_program(dec_prog), encode_program(prog))
                dis = disassemble_micro_isa(micro_bytes)
                self.assertIn("X86C", dis)

    def test_stats_and_string_helpers(self) -> None:
        prog = parse_asm_file(OFFICIAL_ASM_DIR / "105.asm")
        stats = encode_compact_with_stats(prog)
        self.assertTrue(hasattr(stats, "micro_disasm"))
        self.assertGreater(len(str(stats.micro_disasm).strip()), 0)

        asm_text = (OFFICIAL_ASM_DIR / "1.asm").read_text(encoding="utf-8")
        cbytes = encode_asm_to_compact(asm_text)
        rt_asm = decode_compact_to_asm(cbytes)
        self.assertEqual(
            encode_program(parse_asm(asm_text)).text_bytes(),
            encode_program(parse_asm(rt_asm)).text_bytes(),
        )

    def test_cli_end_to_end_subcommands(self) -> None:
        sample = OFFICIAL_ASM_DIR / "10.asm"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            bin_p = tmp / "10.bin"
            elf_p = tmp / "10.o"
            hex_p = tmp / "10.hex"
            x86c_p = tmp / "10.x86c"
            dec_p = tmp / "10_decoded.asm"

            self.assertEqual(
                cli_main(["encode-std", str(sample), "-o", str(bin_p), "--elf", str(elf_p), "--hex", str(hex_p)]),
                0,
            )
            self.assertTrue(bin_p.exists() and bin_p.stat().st_size > 0)
            self.assertTrue(elf_p.exists() and elf_p.read_bytes()[:4] == b"\x7fELF")
            self.assertTrue(hex_p.exists() and hex_p.stat().st_size > 0)

            self.assertEqual(cli_main(["encode-compact", str(sample), "-o", str(x86c_p), "--disasm"]), 0)
            self.assertTrue(x86c_p.exists() and x86c_p.stat().st_size > 0)

            self.assertEqual(cli_main(["decode-compact", str(x86c_p), "-o", str(dec_p)]), 0)
            self.assertTrue(dec_p.exists() and dec_p.stat().st_size > 0)

            self.assertEqual(cli_main(["verify", str(dec_p)]), 0)

    def test_v3_decoding_and_v1_v2_v3_backwards_compatibility(self) -> None:
        for path in [OFFICIAL_ASM_DIR / "1.asm", OFFICIAL_ASM_DIR / "10.asm", SYNTHETIC_ASM_DIR / "h16.asm"]:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                canon = canonicalize_program(prog)
                enc_orig = encode_program(prog)

                # Direct v4 range stream (3-bit 0b111 leading tag) + decode_compact
                v4_bytes, _ = encode_v4_range(canon)
                self.assertEqual(v4_bytes[0] & 0xE0, 0xE0)
                self.assertEqual(encode_program(decode_v4_range(v4_bytes)), enc_orig)
                self.assertEqual(encode_program(decode_compact(v4_bytes)), enc_orig)

                # Direct v3 range stream (2-bit 0b10 leading tag) + decode_compact
                v3_bytes, _ = encode_v3_range(canon)
                self.assertEqual(v3_bytes[0] & 0xC0, 0x80)
                self.assertEqual(encode_program(decode_v3_range(v3_bytes)), enc_orig)
                self.assertEqual(encode_program(decode_compact(v3_bytes)), enc_orig)

                # Explicit HEADER_MAGIC_V3 wrapped v3 payload
                v3_wrapped = bytes([HEADER_MAGIC_V3]) + v3_bytes
                self.assertEqual(encode_program(decode_compact(v3_wrapped)), enc_orig)

                # Direct v2 range stream (1-bit 0 leading tag) + decode_compact
                v2_bytes, _ = encode_v2_range(canon)
                self.assertEqual(v2_bytes[0] & 0x80, 0)
                self.assertEqual(encode_program(decode_v2_range(v2_bytes)), enc_orig)
                self.assertEqual(encode_program(decode_compact(v2_bytes)), enc_orig)

                # Backwards-compatible v1 raw container (HEADER_MAGIC_V1 | 0) & v2 raw/deflate containers
                micro_bytes = encode_micro_isa(canon).micro_bytes
                v1_raw = bytes([HEADER_MAGIC_V1 | 0]) + micro_bytes
                v2_raw = bytes([HEADER_MAGIC_V2 | MODE_V2_RAW]) + micro_bytes
                comp = zlib.compressobj(level=9, method=zlib.DEFLATED, wbits=-15)
                v2_deflate = bytes([HEADER_MAGIC_V2 | MODE_V2_DEFLATE]) + comp.compress(micro_bytes) + comp.flush()

                self.assertEqual(encode_program(decode_compact(v1_raw)), enc_orig)
                self.assertEqual(encode_program(decode_compact(v2_raw)), enc_orig)
                self.assertEqual(encode_program(decode_compact(v2_deflate)), enc_orig)

    def test_v3_anti_regression_across_all_106_programs(self) -> None:
        official = sorted(OFFICIAL_ASM_DIR.glob("*.asm"))
        hidden = sorted(SYNTHETIC_ASM_DIR.glob("h*.asm"))
        self.assertEqual((len(official), len(hidden)), (90, 16))

        tot_official = 0
        tot_hidden = 0
        for is_hidden, group in ((False, official), (True, hidden)):
            for path in group:
                with self.subTest(file=path.name):
                    prog = parse_asm_file(path)
                    final_bytes = encode_compact(prog)
                    v2_bytes, _ = encode_v2_range(canonicalize_program(prog))
                    self.assertLessEqual(
                        len(final_bytes),
                        len(v2_bytes),
                        f"v3 regression on {path.name}: final={len(final_bytes)}B > v2={len(v2_bytes)}B",
                    )
                    if is_hidden:
                        tot_hidden += len(final_bytes)
                    else:
                        tot_official += len(final_bytes)

        self.assertLessEqual(tot_official, 3800)
        self.assertLessEqual(tot_hidden, 1072)

    def test_v4_anti_regression_and_edge_cases_byte_exact(self) -> None:
        official = sorted(OFFICIAL_ASM_DIR.glob("*.asm"))
        hidden = sorted(SYNTHETIC_ASM_DIR.glob("h*.asm"))
        edges = sorted(EDGE_CASES_DIR.glob("*.asm"))
        self.assertEqual(len(edges), 20)

        for path in official + hidden + edges:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                enc_orig = encode_program(prog)
                canon = canonicalize_program(prog)
                final_bytes = encode_compact(prog)
                v3_bytes, _ = encode_v3_range(canon)
                self.assertLessEqual(
                    len(final_bytes),
                    len(v3_bytes),
                    f"v4 regression on {path.name}: final={len(final_bytes)}B > v3={len(v3_bytes)}B",
                )
                self.assertEqual(encode_program(decode_compact(final_bytes)), enc_orig)

        if GAS_BIN is not None:
            with tempfile.TemporaryDirectory(prefix="asc_edge_") as tmp:
                tmp_dir = Path(tmp)
                for path in edges:
                    with self.subTest(gas=path.name):
                        gas_o = tmp_dir / f"{path.stem}.o"
                        proc = subprocess.run([GAS_BIN, "--32", str(path), "-o", str(gas_o)], capture_output=True, text=True)
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        our_o = to_elf32_object(encode_program(parse_asm_file(path)))
                        diffs = compare_elf_snapshots(parse_elf32_relocatable(our_o), parse_elf32_relocatable(gas_o.read_bytes()))
                        self.assertEqual(diffs, [], f"{path.name}: {diffs}")

    def test_profile_compact_bits_schema_and_invariants(self) -> None:
        categories = (
            "text_ops",
            "rodata_strings",
            "data_bss",
            "immediates",
            "registers",
            "memory_stack",
            "symbols_branches",
            "header_flush",
        )
        for path in [OFFICIAL_ASM_DIR / "1.asm", OFFICIAL_ASM_DIR / "10.asm", OFFICIAL_ASM_DIR / "69.asm", SYNTHETIC_ASM_DIR / "h16.asm"]:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                prof = profile_compact_bits(prog)
                # Must be strictly JSON-serializable
                serialized = json.dumps(prof)
                self.assertGreater(len(serialized), 50)

                total_bytes = int(prof["total_bytes"])
                total_bits = int(prof["total_bits"])
                self.assertEqual(total_bytes, len(encode_compact(prog)))
                self.assertEqual(total_bits, total_bytes * 8)
                self.assertLessEqual(total_bytes, int(prof["v2_bytes"]))
                self.assertLessEqual(total_bytes, int(prof["v3_bytes"]))
                self.assertIn("v4_bytes", prof)

                bits_sum = 0.0
                for cat in categories:
                    self.assertIn(cat, prof)
                    entry = prof[cat]
                    self.assertGreaterEqual(float(entry["bits"]), 0.0)
                    self.assertGreaterEqual(float(entry["bytes"]), 0.0)
                    self.assertGreaterEqual(float(entry["pct"]), 0.0)
                    bits_sum += float(entry["bits"])
                self.assertAlmostEqual(bits_sum, float(total_bits), delta=0.5)

                # Also verify preserve_labels=True profiling works cleanly
                prof_pl = profile_compact_bits(prog, preserve_labels=True)
                self.assertEqual(int(prof_pl["total_bytes"]), len(encode_compact(prog, preserve_labels=True)))


if __name__ == "__main__":
    unittest.main()
