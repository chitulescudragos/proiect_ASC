"""Layer 2 — Adaptive Multi-Mode Bit/Entropy Container (`X86C` Compact Machine Code Codec).

Wraps the Layer-1 `X86C` MicroISA bytecode stream (`src/compact_isa.py`) in a zero-bloat
1-byte container header (`0xC8 | mode`) and deterministically selects the strictly smallest
representation per program across five pure-stdlib container modes:

- **Mode 0 (`raw`)**: Uncompressed Layer-1 MicroISA bytecode (0 framing bytes; wins on
  ultra-small programs such as `1.asm` where any entropy coder tree costs extra bits).
- **Mode 1 (`deflate-dict`)**: Raw RFC 1951 Deflate (`wbits=-15`, zero zlib/gzip/Adler32
  wrapper overhead!) pre-warmed with `STATIC_X86C_DICT`, a deterministic static dictionary
  containing common C/ASC format strings, Romanian/English diagnostic vocabulary, identifier
  stems, and canonical Layer-1 MicroISA multi-opcode byte idioms.
- **Mode 2 (`lzma2-raw`)**: Raw LZMA2 filter (`lzma.FORMAT_RAW`, zero `.xz` container bloat).
- **Mode 3 (`deflate-raw`)**: Raw RFC 1951 Deflate (`wbits=-15`) without static dictionary
  (wins when purely intra-file distance trees are narrower).
- **Mode 4 (`lzma1-raw`)**: Raw LZMA1 range-coded filter (`pb=0` byte-aligned posState,
  zero LZMA2 chunk control byte overhead).

Every `.x86c` file is 100% self-contained, deterministic, and losslessly decodable back to
its `Program` IR and AT&T Assembly source with zero external tools or sidecar files.
"""

from __future__ import annotations

from dataclasses import dataclass
import lzma
import zlib

from src.compact_isa import (
    decode_micro_isa,
    disassemble_micro_isa,
    encode_micro_isa,
)
from src.ir import Program
from src.parser import format_asm, parse_asm

# 1-byte X86C container header:
#   bits 7..3 = 0b11001 (0xC8: 4-bit 'C' magic 0xC + 1-bit format version v1)
#   bits 2..0 = container mode (0..4)
HEADER_MAGIC_MASK = 0xF8
HEADER_MAGIC_V1 = 0xC8

MODE_RAW = 0
MODE_DEFLATE_DICT = 1
MODE_LZMA2_RAW = 2
MODE_DEFLATE_RAW = 3
MODE_LZMA1_RAW = 4

MODE_NAMES: dict[int, str] = {
    MODE_RAW: "raw",
    MODE_DEFLATE_DICT: "deflate-dict",
    MODE_LZMA2_RAW: "lzma2-raw",
    MODE_DEFLATE_RAW: "deflate-raw",
    MODE_LZMA1_RAW: "lzma1-raw",
}

_LZMA2_FILTERS = [
    {
        "id": lzma.FILTER_LZMA2,
        "dict_size": 65536,
        "mode": lzma.MODE_NORMAL,
        "nice_len": 273,
        "mf": lzma.MF_BT4,
    }
]

_LZMA1_FILTERS = [
    {
        "id": lzma.FILTER_LZMA1,
        "dict_size": 65536,
        "lc": 3,
        "lp": 0,
        "pb": 0,
        "mode": lzma.MODE_NORMAL,
        "nice_len": 273,
        "mf": lzma.MF_BT4,
    }
]


# ============================================================================
# Deterministic Static Domain Dictionary for Mode 1 (RFC 1951 Raw Deflate)
# ============================================================================

_DOMAIN_IDENTIFIER_AND_TEXT_TOKENS: tuple[str, ...] = (
    # Common C / English / Romanian x86 identifier stems, prefixes & suffixes
    "_val", "acc_", "ptr_", "fmt_", "MAX_", "MIN_", "CELL_", "BYTES", "SIZE", "LEN",
    "loop_", "end_", "start_", "test_", "case_", "step_", "res_", "tmp_", "buf_", "arr_",
    "str_", "num_", "cnt_", "idx_", "err_", "msg_", "ret_", "arg_", "loc_", "var_",
    "func_", "proc_", "sub_", "add_", "mul_", "div_", "cmp_", "jmp_", "lbl_", "et_",
    "_ok", "_err", "_end", "_loop", "_exit", "_done", "_next", "_init", "_main", "_ptr",
    "lungime_", "sfarsit_", "suma_", "prin_", "fara_", "dupa_", "rand_", "zero_",
    "iesire_", "caz_", "baza", "aduna_", "scade_", "inmulteste_", "imparte_", "verifica_",
    "mai_mic", "cel_putin_egal", "probabilitati", "suma_minima", "suma_maxima",
    "nan_float", "eveniment", "numitor", "diagonala", "pune_minus", "aplica_semn",
    "dupa_semn", "fara_linie", "fara_popcnt", "prin_operatii", "prin_deplasari",
    "sfarsit_sus", "sfarsit_jos", "zero_factorial", "dupa_127", "rand_gata",
    "exponent", "patrat", "radical", "saisprezece", "elemente", "memorie",
    "insuficienta", "student", "limitare", "distanta", "fractie", "aparitii",
    "interschimba", "divizor", "coloana", "matrice", "vector", "contor",
    "implicit", "sfarsit", "dubleaza", "titlu", "eroare_", "rezultat_", "afisare_",
    # Common C printf/scanf format tokens & diagnostic prompt phrases (UTF-8)
    "0x%08x\n", "0x%06x\n", "%.6f", "%.7g\n", "%.8f\n", "%u.%09u\n",
    "%d %d %d\n", "%u -%u\n", "%hu", "%lld", "%llu\n", "%ld %ld",
    " = %d\n", " = %u\n", " = %ld\n", " = %lu\n", " = %lld\n", " = %g\n", " = %f\n",
    "[%d][%d] = %d\n", "(%d) = %d\n", "(%ld) = %ld\n",
    "suma = %d, diferenta = %d, produsul = %lld, catul = %d, restul = %d\n",
    "Suma = %lld, cât = %d, rest = %d\n",
    "div, mul = %u\nshr, shl = %u\n",
    "Maxim = %d, apariții = %u\n",
    "XCHG = %d %d\nFXCH = %g %g\n",
    "S = %u, E = %u, fractie = 0x%06x\n",
    "sqrtf(9) = %.6f, expf(1) = %.6f\n",
    "Distanta = %g, dupa limitare = %g\n",
    "Media = %g\n",
    "H = %g biti\n",
    "B(%d) = %d/%d\n",
    "B(%d) = %s/%s\n",
    "s = %ld, EAX = %ld, EBX = %ld\n",
    "s = %ld, s1 = %ld\n",
    "x = %ld, y = %ld\n",
    "z = %ld\n",
    "e = %u\n",
    "perfect(%ld) = %d\n",
    "Valoarea locala: %d\n",
    "Adresa de retur este cea a etichetei dupa_apel: %d\n",
    "Numarul de afisat este: %ld\n",
    "Numarul de afisat este: %d\n",
    "Suma numerelor %hu si %hu este %hu\n",
    "Numele studentului cu cea mai mare medie este %s\n",
    "Al %ld-lea termen din sirul lui Fibonacci este %lu.\n",
    "Orice întreg nenul divide 0.",
    "Introduceți un întreg între 0 și ",
    "Vectorul gol nu are medie.",
    "Factorialul nu încape în EAX.",
    "Sunt necesare cel puțin două elemente.",
    "Se cere un număr natural pe 32 de biți.",
    "Alegeți n între 0 și ",
    "Date invalide sau memorie insuficientă.",
    "Se cere -",
    "Se cere 0 <= k <= n <= ",
    "Se cere 0 <= n <= ",
    " <= x <= ",
    "Salut, ASC!",
    "Hello, world!\n",
)

# Canonical archetypal AT&T x86-32 MicroISA templates covering the full 32-bit x86 ISA
# (GP, ALU, 8/16-bit, shifts/bit-ops, SIB memory, branches, string ops, x87 FPU, SSE2,
# and common C/syscall prologues/epilogues) placed at the end of STATIC_X86C_DICT.
_CANONICAL_ASM_TEMPLATES: tuple[str, ...] = (
    # Archetype 7: Data alignment, .byte/.word/.long/.quad, 8/16-bit sign/zero-ext & xchg
    """.data
b: .byte 1, -1, 127
.balign 2
w: .word 15, -300
.balign 4
x: .long 0, -1, 127, 128
q: .quad 1
.bss
s: .space 1
.balign 2
t: .space 2
.balign 4
u: .space 4
.text
.globl main
main:
    pushal
    movb b, %al
    movsbl b, %eax
    movzbl b+1, %ebx
    movswl w, %ecx
    movzwl w+2, %edx
    movw $16, %ax
    addw $15, %ax
    subw w, %ax
    cmpw $10, %ax
    cmpb $0, b
    xchgl %eax, %ecx
    xchgl %edx, %eax
    xchgw %bx, %cx
    xchgb %bl, %bh
    popal
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
""",
    # Archetype 8: Shifts, rotates, bit scan, bit test, cpuid, mul/imul/div/idiv
    """.text
.globl main
main:
    pushl %ebx
    shll $1, %eax
    shll $4, %eax
    shll %cl, %eax
    shrl $1, %eax
    shrl $4, %eax
    shrl %cl, %eax
    sarl $1, %eax
    sarl %cl, %eax
    roll $1, %eax
    roll %cl, %eax
    rorl $1, %eax
    rorl %cl, %eax
    rcll $1, %eax
    rcrl $1, %eax
    bsfl %ebx, %edx
    bsrl %ebx, %esi
    popcntl %ebx, %edi
    btl $4, %ebx
    btsl $5, %ebx
    btrl $4, %ebx
    btcl $31, %ebx
    btl %edx, %ebx
    xorl %edx, %edx
    divl %ecx
    cltd
    idivl %ecx
    mull %ecx
    imull %ecx, %eax
    cpuid
    popl %ebx
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
""",
    # Archetype 9: SIB addressing modes, indirect call/jmp, string ops, setcc, cmovcc, loop
    """.section .rodata
.balign 4
table: .long gata, iesire
.text
.globl main
.hidden proc
proc:
    cld
    rep movsb
    rep stosl
    repe cmpsb
    repne scasb
    ret
main:
    movl (%esp), %eax
    movl 4(%esp), %ebx
    movl (%ebp), %ecx
    movl -4(%ebp), %edx
    movl -8(%ebp), %esi
    movl -12(%ebp), %edi
    movl (%eax,%edx), %esi
    movl 4(%eax,%edx,4), %edi
    movl v(,%eax,4), %edx
    leal -1(%ebx), %eax
    leal 4(%ebp,%ecx,4), %edx
    sete %al
    setne %bl
    setl %cl
    setg %dl
    cmove %ebx, %eax
    cmovne %ecx, %eax
    cmovl %edx, %eax
    cmovg %esi, %eax
    call *%edx
    call *(%ebx)
    jmp *table(,%ecx,4)
etloop:
    loop etloop
    jecxz gata
gata:
iesire:
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
""",
    # Archetype 10: x87 FPU & SSE/SSE2 arithmetic and conversions
    """.data
x: .float 1.0
y: .double 2.0
format: .asciz "%f\\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $16, %esp
    flds x
    fldl y
    fildl -4(%ebp)
    fadds x
    fmull y
    fsubp
    fdivp
    fsqrt
    fxch %st(1)
    fstps (%esp)
    fstpl 4(%esp)
    movss x, %xmm0
    movsd y, %xmm1
    xorps %xmm0, %xmm0
    xorpd %xmm1, %xmm1
    addss %xmm1, %xmm0
    subss %xmm1, %xmm0
    mulss %xmm1, %xmm0
    divss %xmm1, %xmm0
    sqrtss %xmm0, %xmm0
    addsd %xmm1, %xmm0
    subsd %xmm1, %xmm0
    mulsd %xmm1, %xmm0
    divsd %xmm1, %xmm0
    cvtss2sd %xmm0, %xmm1
    cvtsd2ss %xmm1, %xmm0
    cvtsi2ss %eax, %xmm0
    cvtsi2sd %eax, %xmm1
    cvttss2si %xmm0, %eax
    ucomiss %xmm1, %xmm0
    ucomisd %xmm1, %xmm0
    movd %eax, %xmm0
    movsd %xmm0, (%esp)
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    leave
    ret
""",
    # Archetype 1: Minimal Linux int $0x80 exit program & syscall write
    """.section .rodata
salut: .asciz "Hello, world!\\n"
.equ lungime, . - salut - 1
.data
x: .long 15
y: .long 7
.text
.globl main
main:
    movl $4, %eax
    movl $1, %ebx
    movl $salut, %ecx
    movl $lungime, %edx
    int $0x80
    movl x, %eax
    addl y, %eax
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
""",
    # Archetype 2: Rodata "%u\n" + printf + xorl %eax,%eax / ret
    """.data
n: .long 10
format: .asciz "%u\\n"
.text
.globl main
main:
    movl n, %eax
rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    xorl %eax, %eax
    ret
""",
    # Archetype 3: Rodata "%d\n" + stack frame + printf + leave/ret
    """.section .rodata
format: .asciz "%d\\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    xorl %eax, %eax
    leave
    ret
""",
    # Archetype 4: Interactive scanf + bounds validation + puts error + recursive function
    """.bss
n: .space 4
.section .rodata
citire: .asciz "%ld"
afisare: .asciz "%lu\\n"
eroare: .asciz "Se cere 0 <= n <= 12."
.text
.globl factorial, main
factorial:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    movl 8(%ebp), %eax
    movl 12(%ebp), %edx
    testl %eax, %eax
    jz gata
gata:
    popl %edi
    popl %esi
    popl %ebx
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    pushl $n
    pushl $citire
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne invalid
    cmpl $12, n
    ja invalid
    subl $4, %esp
    pushl n
    call factorial
    addl $8, %esp
    pushl %eax
    pushl $afisare
    call printf
    xorl %eax, %eax
    leave
    ret
invalid:
    subl $4, %esp
    pushl $eroare
    call puts
    movl $1, %eax
    leave
    ret
""",
    # Archetype 5: Callee-saved registers + scanf "%d" + puts invalid + popl epilogue
    """.section .rodata
citire: .asciz "%d"
afisare: .asciz "%u\\n"
mesaj: .asciz "Se cere un număr natural pe 32 de biți."
.bss
n: .space 4
.text
.globl main
main:
    pushl %ebx
    pushl %esi
    pushl %edi
    subl $8, %esp
    pushl $n
    pushl $citire
    call scanf
    addl $16, %esp
    cmpl $1, %eax
    jne invalid
    xorl %eax, %eax
    jmp gata
invalid:
    subl $12, %esp
    pushl $mesaj
    call puts
    addl $16, %esp
    movl $1, %eax
gata:
    popl %edi
    popl %esi
    popl %ebx
    ret
""",
)


def _build_static_x86c_dict() -> bytes:
    """Construct the deterministic <=32KB RFC 1951 static dictionary."""
    chunks: list[bytes] = []
    for tok in _DOMAIN_IDENTIFIER_AND_TEXT_TOKENS:
        chunks.append(tok.encode("utf-8"))
    for tpl in _CANONICAL_ASM_TEMPLATES:
        prog = parse_asm(tpl)
        chunks.append(encode_micro_isa(prog).micro_bytes)
    raw = b"".join(chunks)
    # RFC 1951 uses at most the last 32768 bytes of zdict
    return raw[-32768:]


STATIC_X86C_DICT: bytes = _build_static_x86c_dict()


# ============================================================================
# Public CompactResult & Layer-2 Codec Functions
# ============================================================================


@dataclass(frozen=True)
class CompactResult:
    """Detailed output and diagnostics of `encode_compact_with_stats`."""

    data: bytes
    raw_micro_isa_bytes: int
    final_bytes: int
    mode_name: str
    idioms_fused: int
    micro_disasm: str
    mode_id: int = MODE_RAW
    micro_bytes: bytes = b""


def _compress_deflate_raw(payload: bytes, zdict: bytes = b"") -> bytes:
    comp = zlib.compressobj(
        level=9,
        method=zlib.DEFLATED,
        wbits=-15,
        memLevel=9,
        strategy=zlib.Z_DEFAULT_STRATEGY,
        zdict=zdict,
    )
    return comp.compress(payload) + comp.flush()


def _decompress_deflate_raw(payload: bytes, zdict: bytes = b"") -> bytes:
    decomp = zlib.decompressobj(wbits=-15, zdict=zdict)
    out = decomp.decompress(payload) + decomp.flush()
    if decomp.unused_data:
        raise ValueError("Trailing unused bytes in X86C deflate stream")
    return out


def encode_compact_with_stats(prog: Program, include_disasm: bool = True) -> CompactResult:
    """Encode a `Program` IR into the compact `.x86c` format and return full statistics."""
    micro_res = encode_micro_isa(prog)
    micro_bytes = micro_res.micro_bytes

    candidates: list[tuple[int, bytes]] = [
        (MODE_RAW, micro_bytes),
        (MODE_DEFLATE_DICT, _compress_deflate_raw(micro_bytes, STATIC_X86C_DICT)),
        (MODE_DEFLATE_RAW, _compress_deflate_raw(micro_bytes)),
        (
            MODE_LZMA2_RAW,
            lzma.compress(micro_bytes, format=lzma.FORMAT_RAW, filters=_LZMA2_FILTERS),
        ),
        (
            MODE_LZMA1_RAW,
            lzma.compress(micro_bytes, format=lzma.FORMAT_RAW, filters=_LZMA1_FILTERS),
        ),
    ]

    # Deterministically pick strictly smallest byte payload (tie-breaking toward simpler mode id)
    best_mode, best_body = min(candidates, key=lambda item: (len(item[1]), item[0]))
    final_data = bytes([HEADER_MAGIC_V1 | best_mode]) + best_body
    disasm = disassemble_micro_isa(micro_bytes) if include_disasm else ""

    return CompactResult(
        data=final_data,
        raw_micro_isa_bytes=len(micro_bytes),
        final_bytes=len(final_data),
        mode_name=MODE_NAMES[best_mode],
        idioms_fused=micro_res.idioms_fused,
        micro_disasm=disasm,
        mode_id=best_mode,
        micro_bytes=micro_bytes,
    )


def encode_compact(prog: Program) -> bytes:
    """Encode a `Program` IR into self-contained `.x86c` compact machine-code bytes."""
    return encode_compact_with_stats(prog, include_disasm=False).data


def extract_micro_isa_bytes(data: bytes) -> tuple[bytes, int]:
    """Unpack the 1-byte `.x86c` container header and return `(micro_isa_bytes, mode_id)`."""
    if not data:
        raise ValueError("Empty .x86c data")
    hdr = data[0]
    if (hdr & HEADER_MAGIC_MASK) != HEADER_MAGIC_V1:
        raise ValueError(
            f"Invalid X86C v1 container header byte 0x{hdr:02x} "
            f"(expected high bits 0x{HEADER_MAGIC_V1:02x})"
        )
    mode = hdr & 0x07
    body = data[1:]

    if mode == MODE_RAW:
        return body, mode
    if mode == MODE_DEFLATE_DICT:
        return _decompress_deflate_raw(body, STATIC_X86C_DICT), mode
    if mode == MODE_DEFLATE_RAW:
        return _decompress_deflate_raw(body), mode
    if mode == MODE_LZMA2_RAW:
        return lzma.decompress(body, format=lzma.FORMAT_RAW, filters=_LZMA2_FILTERS), mode
    if mode == MODE_LZMA1_RAW:
        return lzma.decompress(body, format=lzma.FORMAT_RAW, filters=_LZMA1_FILTERS), mode
    raise ValueError(f"Unsupported X86C container mode {mode}")


def decode_compact(data: bytes) -> Program:
    """Losslessly decode `.x86c` compact machine-code bytes back into a `Program` IR."""
    micro_bytes, _ = extract_micro_isa_bytes(data)
    return decode_micro_isa(micro_bytes)


def encode_asm_to_compact(asm_text: str) -> bytes:
    """Parse AT&T x86-32 assembly source text and encode it directly into `.x86c` bytes."""
    prog = parse_asm(asm_text)
    return encode_compact(prog)


def decode_compact_to_asm(data: bytes) -> str:
    """Losslessly decode `.x86c` bytes back into deterministic AT&T x86-32 assembly text."""
    prog = decode_compact(data)
    return format_asm(prog)
