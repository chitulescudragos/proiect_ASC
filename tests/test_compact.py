"""Lossless round-trip, determinism, MicroISA disassembly, and efficiency tests (`src/compact_*.py`, `src/cli.py`)."""

from __future__ import annotations

import inspect
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from src.cli import _standard_payload_bytes, compare_elf_snapshots, main as cli_main, parse_elf32_relocatable
from src.compact_codec import (
    decode_compact,
    decode_compact_to_asm,
    encode_asm_to_compact,
    encode_compact,
    encode_compact_with_stats,
)
from src.compact_isa import decode_micro_isa, disassemble_micro_isa, encode_micro_isa
from src.elf32 import to_elf32_object
from src.encoder import encode_program
from src.parser import parse_asm, parse_asm_file

ROOT_DIR = Path(__file__).resolve().parent.parent
OFFICIAL_ASM_DIR = ROOT_DIR / "tests" / "asm"
SYNTHETIC_ASM_DIR = ROOT_DIR / "tests" / "synthetic_hidden"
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


if __name__ == "__main__":
    unittest.main()
