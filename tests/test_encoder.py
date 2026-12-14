"""Byte-exact GNU `as --32` verification and real OS ELF32 execution tests (`src/encoder.py`, `src/elf32.py`)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from src.cli import compare_elf_snapshots, parse_elf32_relocatable
from src.elf32 import to_elf32_object
from src.encoder import encode_program
from src.parser import parse_asm, parse_asm_file

ROOT_DIR = Path(__file__).resolve().parent.parent
OFFICIAL_ASM_DIR = ROOT_DIR / "tests" / "asm"
GAS_BIN = shutil.which("as")
LD_BIN = shutil.which("ld")
GCC_BIN = shutil.which("gcc")


def _gas_assemble_text(asm_text: str) -> bytes:
    assert GAS_BIN is not None
    with tempfile.TemporaryDirectory() as tmpdir:
        src_p = Path(tmpdir) / "snippet.s"
        obj_p = Path(tmpdir) / "snippet.o"
        src_p.write_text(asm_text + "\n", encoding="utf-8")
        proc = subprocess.run([GAS_BIN, "--32", str(src_p), "-o", str(obj_p)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise AssertionError(f"GNU as --32 failed:\n{proc.stderr}")
        return obj_p.read_bytes()


class TestStandardEncoderAndELF32(unittest.TestCase):
    @unittest.skipUnless(GAS_BIN, "GNU as required for byte-for-byte verification")
    def test_all_90_official_programs_match_gnu_as_byte_for_byte(self) -> None:
        files = sorted(OFFICIAL_ASM_DIR.glob("*.asm"))
        self.assertEqual(len(files), 90)
        for path in files:
            with self.subTest(file=path.name):
                prog = parse_asm_file(path)
                enc = encode_program(prog)
                ours_elf = to_elf32_object(enc)
                ours_snap = parse_elf32_relocatable(ours_elf)

                with tempfile.TemporaryDirectory() as tmpdir:
                    ref_obj = Path(tmpdir) / "ref.o"
                    proc = subprocess.run(
                        [GAS_BIN, "--32", str(path), "-o", str(ref_obj)],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    gas_snap = parse_elf32_relocatable(ref_obj.read_bytes())

                diffs = compare_elf_snapshots(ours_snap, gas_snap)
                self.assertEqual(diffs, [], f"{path.name} differed from GNU as --32: {diffs}")

    @unittest.skipUnless(GAS_BIN, "GNU as required")
    def test_specific_x86_32_encoding_corner_cases(self) -> None:
        snippets = [
            # moffs32 vs non-accumulator and SIB/ModRM special registers (%esp, %ebp, disp32 index-only)
            """
            .data
            g: .long 42
            .text
            movl g, %eax
            movl %eax, g
            movl g, %ecx
            movl (%esp), %eax
            movl 4(%esp), %eax
            movl (%ebp), %eax
            movl -4(%ebp), %eax
            movl (,%ecx,4), %eax
            """,
            # imm8s vs accumulator imm32 + xchg %eax short form + 1/2/3-op imull
            """
            .text
            addl $5, %eax
            addl $500, %eax
            cmpl $-128, %eax
            cmpl $128, %eax
            xchgl %eax, %edx
            xchgl %ecx, %eax
            xchgl %ebx, %edx
            imull %ecx
            imull %ecx, %edx
            imull $12, %ecx, %edx
            imull $1000, %ecx, %edx
            """,
            # Shifts ($1, $imm8, %cl) and 16-bit 0x66 prefix operations
            """
            .text
            shll $1, %eax
            shll $5, %eax
            shll %cl, %eax
            movw $0x1234, %ax
            addw $7, %bx
            cbtw
            cwtl
            cltd
            """,
        ]
        for idx, snippet in enumerate(snippets):
            with self.subTest(snippet=idx):
                enc = encode_program(parse_asm(snippet))
                ours_snap = parse_elf32_relocatable(to_elf32_object(enc))
                gas_snap = parse_elf32_relocatable(_gas_assemble_text(snippet))
                self.assertEqual(compare_elf_snapshots(ours_snap, gas_snap), [])

    def test_hex_listing_non_empty(self) -> None:
        prog = parse_asm_file(OFFICIAL_ASM_DIR / "1.asm")
        enc = encode_program(prog)
        listing = enc.to_hex_listing()
        self.assertIsInstance(listing, str)
        self.assertGreater(len(listing.strip()), 20)

    @unittest.skipUnless(LD_BIN, "ld required for 32-bit syscall binary execution")
    def test_elf32_links_and_executes_syscall_program_with_ld(self) -> None:
        for fname in ("1.asm", "8.asm"):
            with self.subTest(file=fname), tempfile.TemporaryDirectory() as tmpdir:
                obj_path = Path(tmpdir) / "ours.o"
                bin_path = Path(tmpdir) / "ours_bin"
                enc = encode_program(parse_asm_file(OFFICIAL_ASM_DIR / fname))
                obj_path.write_bytes(to_elf32_object(enc))

                link = subprocess.run(
                    [LD_BIN, "-m", "elf_i386", "-e", "main", str(obj_path), "-o", str(bin_path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(link.returncode, 0, f"ld failed on {fname}: {link.stderr}")
                run = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=5)
                self.assertEqual(run.returncode, 0)
                if fname == "8.asm":
                    self.assertEqual(run.stdout, "Hello, world!\n")

    @unittest.skipUnless(GCC_BIN and GAS_BIN, "gcc -m32 and GNU as required for libc execution test")
    def test_elf32_links_and_executes_libc_programs_with_gcc_m32(self) -> None:
        probe = subprocess.run(
            [GCC_BIN, "-m32", "-x", "c", "-", "-o", "/dev/null"],
            input="int main(void){return 0;}\n",
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0:
            self.skipTest("32-bit libc development files not available for gcc -m32")

        for fname in ("10.asm", "71.asm", "73.asm", "92.asm"):
            asm_path = OFFICIAL_ASM_DIR / fname
            with self.subTest(file=fname), tempfile.TemporaryDirectory() as tmpdir:
                ours_o = Path(tmpdir) / "ours.o"
                gas_o = Path(tmpdir) / "gas.o"
                ours_bin = Path(tmpdir) / "ours_bin"
                gas_bin = Path(tmpdir) / "gas_bin"

                ours_o.write_bytes(to_elf32_object(encode_program(parse_asm_file(asm_path))))
                subprocess.run([GAS_BIN, "--32", str(asm_path), "-o", str(gas_o)], check=True)

                r1 = subprocess.run(
                    [GCC_BIN, "-m32", "-no-pie", str(ours_o), "-o", str(ours_bin)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r1.returncode, 0, f"gcc -m32 failed linking our ELF32 for {fname}: {r1.stderr}")
                subprocess.run([GCC_BIN, "-m32", "-no-pie", str(gas_o), "-o", str(gas_bin)], check=True)

                out_ours = subprocess.run([str(ours_bin)], capture_output=True, text=True, timeout=5)
                out_gas = subprocess.run([str(gas_bin)], capture_output=True, text=True, timeout=5)
                self.assertEqual(out_ours.returncode, out_gas.returncode)
                self.assertEqual(out_ours.stdout, out_gas.stdout)
                self.assertGreater(len(out_ours.stdout), 0)


if __name__ == "__main__":
    unittest.main()
