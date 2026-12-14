"""Verification of the 16 synthetic hidden edge-case programs and codebase purity audit."""

from __future__ import annotations

import ast
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from src.cli import compare_elf_snapshots, parse_elf32_relocatable
from src.compact_codec import decode_compact_to_asm, encode_compact
from src.elf32 import to_elf32_object
from src.encoder import encode_program
from src.parser import parse_asm, parse_asm_file

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
SYNTHETIC_ASM_DIR = ROOT_DIR / "tests" / "synthetic_hidden"
GAS_BIN = shutil.which("as")
LD_BIN = shutil.which("ld")
GCC_BIN = shutil.which("gcc")

FORBIDDEN_PACKAGES = {
    "keystone",
    "capstone",
    "pwn",
    "pwnlib",
    "pwntools",
    "unicorn",
    "angr",
    "iced_x86",
    "zydis",
    "zyan",
    "llvmlite",
    "llvm",
    "peachpy",
    "asmjit",
    "yasm",
    "nasm",
    "pyvex",
    "amoco",
    "miasm",
}

SUBPROCESS_ALLOWED_FILES = {"verify_gas.py", "cli.py"}


class TestHiddenEdgeCasesAndPurity(unittest.TestCase):
    @unittest.skipUnless(GAS_BIN, "GNU as required for byte-exact verification")
    def test_all_16_synthetic_hidden_programs_byte_exact_and_roundtrip(self) -> None:
        files = sorted(SYNTHETIC_ASM_DIR.glob("h*.asm"))
        self.assertEqual(len(files), 16, "Expected 16 synthetic hidden programs (h01..h16)")

        for path in files:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                enc_orig = encode_program(prog)
                elf_orig = to_elf32_object(enc_orig)
                snap_orig = parse_elf32_relocatable(elf_orig)

                with tempfile.TemporaryDirectory() as tmpdir:
                    ref_obj = Path(tmpdir) / "gas.o"
                    proc = subprocess.run(
                        [GAS_BIN, "--32", str(path), "-o", str(ref_obj)],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(proc.returncode, 0, f"GNU as failed on {path.name}: {proc.stderr}")
                    snap_gas = parse_elf32_relocatable(ref_obj.read_bytes())

                gas_diffs = compare_elf_snapshots(snap_orig, snap_gas)
                self.assertEqual(gas_diffs, [], f"{path.name} vs GNU as --32 mismatch: {gas_diffs}")

                # Lossless X86C compact round-trip
                x86c_bytes = encode_compact(prog)
                decoded_asm = decode_compact_to_asm(x86c_bytes)
                prog_rt = parse_asm(decoded_asm, source_path=str(path))
                snap_rt = parse_elf32_relocatable(to_elf32_object(encode_program(prog_rt)))
                rt_diffs = compare_elf_snapshots(snap_rt, snap_orig)
                self.assertEqual(rt_diffs, [], f"{path.name} compact round-trip mismatch: {rt_diffs}")

    @unittest.skipUnless(LD_BIN, "ld required")
    def test_synthetic_hidden_syscall_programs_execute_on_os(self) -> None:
        # h04 intentionally encodes (,%eax,4) raw disp32-less index addressing (address 0x4), so skip executing h04
        syscall_progs = [
            "h01.asm",
            "h02.asm",
            "h03.asm",
            "h05.asm",
            "h06.asm",
            "h07.asm",
            "h08.asm",
            "h09.asm",
            "h10.asm",
            "h11.asm",
            "h13.asm",
            "h14.asm",
            "h15.asm",
        ]
        for fname in syscall_progs:
            with self.subTest(file=fname), tempfile.TemporaryDirectory() as tmpdir:
                obj_p = Path(tmpdir) / "prog.o"
                bin_p = Path(tmpdir) / "prog_bin"
                obj_p.write_bytes(to_elf32_object(encode_program(parse_asm_file(SYNTHETIC_ASM_DIR / fname))))
                link = subprocess.run(
                    [LD_BIN, "-m", "elf_i386", "-e", "main", str(obj_p), "-o", str(bin_p)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(link.returncode, 0, f"ld failed on {fname}: {link.stderr}")
                run = subprocess.run([str(bin_p)], capture_output=True, text=True, timeout=5)
                self.assertEqual(run.returncode, 0, f"{fname} exited with {run.returncode}")

    @unittest.skipUnless(GCC_BIN and GAS_BIN, "gcc -m32 and GNU as required")
    def test_synthetic_hidden_libc_programs_execute_and_match_gas(self) -> None:
        probe = subprocess.run(
            [GCC_BIN, "-m32", "-x", "c", "-", "-o", "/dev/null"],
            input="int main(void){return 0;}\n",
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0:
            self.skipTest("32-bit libc development files unavailable")

        for fname in ("h12.asm", "h16.asm"):
            path = SYNTHETIC_ASM_DIR / fname
            with self.subTest(file=fname), tempfile.TemporaryDirectory() as tmpdir:
                ours_o = Path(tmpdir) / "ours.o"
                gas_o = Path(tmpdir) / "gas.o"
                ours_bin = Path(tmpdir) / "ours_bin"
                gas_bin = Path(tmpdir) / "gas_bin"

                ours_o.write_bytes(to_elf32_object(encode_program(parse_asm_file(path))))
                subprocess.run([GAS_BIN, "--32", str(path), "-o", str(gas_o)], check=True)
                subprocess.run([GCC_BIN, "-m32", "-no-pie", str(ours_o), "-o", str(ours_bin)], check=True)
                subprocess.run([GCC_BIN, "-m32", "-no-pie", str(gas_o), "-o", str(gas_bin)], check=True)

                r_ours = subprocess.run([str(ours_bin)], capture_output=True, text=True, timeout=5)
                r_gas = subprocess.run([str(gas_bin)], capture_output=True, text=True, timeout=5)
                self.assertEqual(r_ours.returncode, 0)
                self.assertEqual(r_ours.stdout, r_gas.stdout)

    @unittest.skipUnless(GAS_BIN, "GNU as required")
    def test_unseen_adversarial_directives_and_segment_overrides(self) -> None:
        adversarial = [
            """
            .set UNSEEN_K_77, (17 * 3) + 5
            .section .rodata
            .p2align 2
            unseen_msg_99: .string "Text UTF-8 nevăzut: șaptezeci și nouă \\x41\\t\\n"
            .data
            unseen_s_arr: .short -1, 0, 32767
            unseen_i_arr: .int 111, -222, UNSEEN_K_77
            .bss
            unseen_z_buf: .zero UNSEEN_K_77 * 2
            .text
            .global unseen_fn_entry
            unseen_fn_entry:
                pushl %ebp
                movl %esp, %ebp
                cld
                movl $unseen_i_arr, %esi
                movl $unseen_z_buf, %edi
                movl $3, %ecx
                rep
                movsl
                int $3
                leave
                ret $8
            """,
            """
            .data
            unseen_q_blob: .quad -1, 0x0123456789abcdef
            .text
            .globl main
            main:
                movl %gs:20, %eax
                movl unseen_q_blob+4, %edx
                movl unseen_q_blob-4, %ecx
                cmpl %edx, %eax
                je .L_unseen_target
                cmovne %edx, %eax
                setne %al
                movzbw %al, %ax
                movsbw %al, %cx
            .L_unseen_target:
                xorl %eax, %eax
                ret
            """,
        ]
        for idx, src in enumerate(adversarial):
            with self.subTest(case=idx), tempfile.TemporaryDirectory() as tmpdir:
                prog = parse_asm(src)
                ours_snap = parse_elf32_relocatable(to_elf32_object(encode_program(prog)))
                sp = Path(tmpdir) / "adv.s"
                op = Path(tmpdir) / "adv.o"
                sp.write_text(src + "\n", encoding="utf-8")
                proc = subprocess.run([GAS_BIN, "--32", str(sp), "-o", str(op)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                gas_snap = parse_elf32_relocatable(op.read_bytes())
                self.assertEqual(compare_elf_snapshots(ours_snap, gas_snap), [])

                x86c = encode_compact(prog)
                rt_snap = parse_elf32_relocatable(
                    to_elf32_object(encode_program(parse_asm(decode_compact_to_asm(x86c))))
                )
                self.assertEqual(compare_elf_snapshots(rt_snap, ours_snap), [])

    def test_src_purity_zero_forbidden_libraries_or_unauthorized_subprocess(self) -> None:
        py_files = sorted(SRC_DIR.glob("*.py"))
        self.assertGreaterEqual(len(py_files), 8, "Expected full src/ module suite")

        for py_path in py_files:
            with self.subTest(module=py_path.name):
                source = py_path.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(py_path))

                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0].lower()
                            self.assertNotIn(
                                top,
                                FORBIDDEN_PACKAGES,
                                f"Forbidden assembly library '{alias.name}' imported in {py_path.name}",
                            )
                            if py_path.name not in SUBPROCESS_ALLOWED_FILES:
                                self.assertNotEqual(
                                    top,
                                    "subprocess",
                                    f"Unauthorized subprocess import in core module {py_path.name}",
                                )
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        top = node.module.split(".")[0].lower()
                        self.assertNotIn(
                            top,
                            FORBIDDEN_PACKAGES,
                            f"Forbidden assembly library '{node.module}' imported in {py_path.name}",
                        )
                        if py_path.name not in SUBPROCESS_ALLOWED_FILES:
                            self.assertNotEqual(
                                top,
                                "subprocess",
                                f"Unauthorized subprocess import in core module {py_path.name}",
                            )
                    elif isinstance(node, ast.Attribute) and py_path.name not in SUBPROCESS_ALLOWED_FILES:
                        if isinstance(node.value, ast.Name) and node.value.id == "os":
                            self.assertNotIn(
                                node.attr,
                                {"system", "popen", "spawnl", "spawnlp", "spawnv", "spawnvp", "execv", "execvp"},
                                f"Unauthorized external process invocation os.{node.attr} in {py_path.name}",
                            )


if __name__ == "__main__":
    unittest.main()
