"""Unit and integration tests for AT&T x86-32 Parser and IR (`src/ir.py`, `src/parser.py`)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from src.cli import compare_elf_snapshots, parse_elf32_relocatable
from src.ir import (
    AlignDir,
    BinOp,
    DataDir,
    EquDir,
    GlobalDir,
    ImmOp,
    IndirectOp,
    Instruction,
    IntLit,
    LabelDef,
    LabelTargetOp,
    MemOp,
    RegOp,
    SectionDir,
    SpaceDir,
    SymRef,
    VisibilityDir,
)
from src.parser import format_asm, parse_asm, parse_asm_file

ROOT_DIR = Path(__file__).resolve().parent.parent
OFFICIAL_ASM_DIR = ROOT_DIR / "tests" / "asm"
SYNTHETIC_ASM_DIR = ROOT_DIR / "tests" / "synthetic_hidden"


class TestParserAndIR(unittest.TestCase):
    def test_parse_all_90_official_programs(self) -> None:
        files = sorted(OFFICIAL_ASM_DIR.glob("*.asm"))
        self.assertEqual(len(files), 90, "Expected 90 official .asm programs")
        for path in files:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                self.assertGreater(len(prog.statements), 0)
                formatted = format_asm(prog)
                reparsed = parse_asm(formatted, source_path=str(path))
                reformatted = format_asm(reparsed)
                self.assertEqual(formatted, reformatted, f"format_asm not idempotent on {path.name}")

    def test_parse_all_16_synthetic_hidden_programs(self) -> None:
        files = sorted(SYNTHETIC_ASM_DIR.glob("h*.asm"))
        self.assertEqual(len(files), 16, "Expected 16 synthetic hidden .asm programs")
        for path in files:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                self.assertGreater(len(prog.statements), 0)
                formatted = format_asm(prog)
                reparsed = parse_asm(formatted, source_path=str(path))
                self.assertEqual(formatted, format_asm(reparsed))

    def test_comments_semicolons_and_hashes_in_strings(self) -> None:
        src = """
        /* Multi-line
           block comment */
        .section .rodata
        msg: .asciz "Hash # and semi ; inside UTF-8: ăîșț\\n"
        .text
        main:
            pushl %ebp; movl %esp, %ebp # trailing comment
            movb $';', %al; leave; ret
        """
        prog = parse_asm(src)
        data_dirs = [s for s in prog.statements if isinstance(s, DataDir)]
        self.assertEqual(len(data_dirs), 1)
        self.assertEqual(data_dirs[0].directive, ".asciz")
        raw_bytes = data_dirs[0].items[0]
        self.assertIsInstance(raw_bytes, bytes)
        self.assertIn(b"Hash # and semi ; inside UTF-8: ", raw_bytes)
        self.assertFalse(raw_bytes.endswith(b"\x00"), ".asciz items must not store duplicate trailing NUL")

        insns = [s for s in prog.statements if isinstance(s, Instruction)]
        self.assertEqual([i.mnemonic for i in insns], ["pushl", "movl", "movb", "leave", "ret"])

    def test_char_literals_and_expressions(self) -> None:
        src = """
        .equ OCTETI, 4 * 12
        .data
        v: .long 1, 2, 3, 4
        n = (. - v) / 4
        .text
        main:
            addb $'+', %al
            cmpb $'\\n', %cl
            testl $(1 << 23), %ecx
            movl OCTETI(%edi,%edx,4), %eax
            cmpl $0, v+OCTETI-4
        """
        prog = parse_asm(src)
        equs = [s for s in prog.statements if isinstance(s, EquDir)]
        self.assertEqual([e.name for e in equs], ["OCTETI", "n"])

        insns = [s for s in prog.statements if isinstance(s, Instruction)]
        self.assertEqual(len(insns), 5)
        self.assertIsInstance(insns[0].operands[0], ImmOp)
        self.assertEqual(insns[0].operands[0].expr, IntLit(ord("+")))
        self.assertEqual(insns[1].operands[0].expr, IntLit(10))
        self.assertIsInstance(insns[2].operands[0].expr, BinOp)
        mem = insns[3].operands[0]
        self.assertIsInstance(mem, MemOp)
        self.assertEqual((mem.base, mem.index, mem.scale), ("edi", "edx", 4))
        self.assertEqual(mem.disp, SymRef("OCTETI"))

    def test_operands_registers_fpu_sse_indirect_and_prefixes(self) -> None:
        src = """
        .text
        .globl main, helper
        .hidden helper
        main:
            fxch
            fxch %st(1)
            fsubp %st, %st(1)
            movsd (%esi), %xmm0
            rep movsb
            repe scasl
            call *%eax
            jmp *table(,%ecx,4)
            je helper
        """
        prog = parse_asm(src)
        globals_ = [s for s in prog.statements if isinstance(s, GlobalDir)]
        self.assertEqual([g.symbol for g in globals_], ["main", "helper"])
        vis = [s for s in prog.statements if isinstance(s, VisibilityDir)]
        self.assertEqual(len(vis), 1)
        self.assertEqual(vis[0].directive, ".hidden")

        insns = [s for s in prog.statements if isinstance(s, Instruction)]
        # Bare %st should normalize to st(0)
        self.assertEqual(insns[2].operands[0], RegOp("st(0)"))
        self.assertEqual(insns[2].operands[1], RegOp("st(1)"))
        self.assertEqual(insns[3].operands[1], RegOp("xmm0"))
        self.assertEqual((insns[4].prefixes, insns[4].mnemonic), (["rep"], "movsb"))
        self.assertEqual((insns[5].prefixes, insns[5].mnemonic), (["repe"], "scasl"))
        self.assertIsInstance(insns[6].operands[0], IndirectOp)
        self.assertIsInstance(insns[7].operands[0], IndirectOp)
        self.assertIsInstance(insns[8].operands[0], LabelTargetOp)

    def test_directives_sections_space_and_align(self) -> None:
        src = """
        .section .rodata
        .balign 4
        a: .byte 1
        .bss
        buf: .space 16 * 4
        .text
        L1:
            nop
        """
        prog = parse_asm(src)
        secs = [s for s in prog.statements if isinstance(s, SectionDir)]
        self.assertEqual([s.name for s in secs], [".rodata", ".bss", ".text"])
        self.assertTrue(any(isinstance(s, AlignDir) for s in prog.statements))
        self.assertTrue(any(isinstance(s, SpaceDir) for s in prog.statements))
        self.assertTrue(any(isinstance(s, LabelDef) and s.name == "L1" for s in prog.statements))

    @unittest.skipUnless(shutil.which("as"), "GNU as required for format_asm binary equivalence")
    def test_format_asm_preserves_exact_gnu_as_machine_code_on_all_106_programs(self) -> None:
        gas_bin = shutil.which("as")
        assert gas_bin is not None
        all_files = sorted(OFFICIAL_ASM_DIR.glob("*.asm")) + sorted(SYNTHETIC_ASM_DIR.glob("h*.asm"))
        self.assertEqual(len(all_files), 106)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for path in all_files:
                with self.subTest(file=path.name):
                    fmt_src = tmp / "formatted.s"
                    orig_o = tmp / "orig.o"
                    fmt_o = tmp / "fmt.o"
                    fmt_src.write_text(format_asm(parse_asm_file(path)), encoding="utf-8")
                    r1 = subprocess.run([gas_bin, "--32", str(path), "-o", str(orig_o)], capture_output=True, text=True)
                    r2 = subprocess.run([gas_bin, "--32", str(fmt_src), "-o", str(fmt_o)], capture_output=True, text=True)
                    self.assertEqual(r1.returncode, 0, r1.stderr)
                    self.assertEqual(r2.returncode, 0, r2.stderr)
                    diffs = compare_elf_snapshots(
                        parse_elf32_relocatable(fmt_o.read_bytes()),
                        parse_elf32_relocatable(orig_o.read_bytes()),
                    )
                    self.assertEqual(diffs, [], f"format_asm changed GNU as output on {path.name}: {diffs}")


if __name__ == "__main__":
    unittest.main()
