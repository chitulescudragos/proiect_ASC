"""Layer 1 — Custom x86-32 Storage-Efficient MicroISA (`X86C` Bytecode).

This module defines an authentic, human-inspectable, 100% lossless compact machine-code
architecture tailored to 32-bit AT&T x86 programs. It compresses both standard machine
code and full program metadata (symbols, labels, relocations, sections, constants, and
data/rodata/bss directives) into a dense byte-aligned bytecode stream:

1. **Static Built-in Symbol & Format Dictionaries (0-byte header overhead)**:
   - 192 pre-populated identifiers (`.` location counter, standard ELF sections,
     libc/math/syscall functions, 1-letter C/ASM identifiers, and common lab labels).
   - 48 pre-populated C `printf`/`scanf` format strings and short literal tokens.
   - Deduplicated lexicographically sorted **front-coded** per-program custom symbol table
     for any non-static identifiers (`(prefix_4b << 4) | suffix_4b` 1-byte header).

2. **256-Opcode Byte-Aligned X86C MicroISA (`0x00 .. 0xFF`)**:
   - `0x00..0x3F`: 1-byte `MOV_RR(src3, dst3)` (`movl %src, %dst` in 1 byte vs 2 in x86).
   - `0x40..0xCF`: 1-byte and 2-byte typed micro-opcodes with embedded 3-bit GP register
     fields (`PUSH_REG`, `POP_REG`, `ZERO_REG`, `INC_REG`, `DEC_REG`, `MOV_IMM_REG`,
     `MOV_1_REG`, `MOV_0_REG`, `MOV_IMMSYM_REG`, `MOV_SYM_REG`, `MOV_REG_SYM`,
     `MOV_EBP_LOAD`, `MOV_EBP_STORE`, `MOV_ESP_LOAD`, `MOV_ESP_STORE`, `ADD_IMM_REG`,
     `SUB_IMM_REG`, `CMP_IMM_REG`).
   - `0xD0..0xE5`: Macro-op / idiom fusion opcodes replacing 2 to 5 standard statements
     with 1 compact MicroISA instruction (`PROLOGUE_FRAME`, `PROLOGUE_CALLEE`,
     `EPILOGUE_LEAVE_RET`, `EPILOGUE_ZERO_LEAVE_RET`, `EPILOGUE_ZERO_RET`,
     `EPILOGUE_CALLEE_RET`, `SYSCALL_EXIT0`, `SYSCALL_EXIT_IMM0`, `SYSCALL_WRITE_STDOUT`,
     `CALL_CLEANUP`, `PUSH_FMT_PRINTF_CLEANUP`, `PUSH2_SCANF_CLEANUP`, `TEST_SELF_JCC`,
     `DEC_JNZ`, `CMP_IMM_REG_JCC`, `CMP_RR_JCC`, `CMP_JCC`, `TEXT_GLOBL_MAIN`,
     `TEXT_GLOBL_MAIN_FRAME`, `LABEL_ASCIZ`, `LABEL_LONG1`, `LABEL_SPACE`).
   - `0xE6..0xF9`: High-frequency single micro-opcodes and compact directives
     (`ADD_SP_WORDS`, `PUSH_IMM_SYM`, `PUSH_MEM_SYM`, `PUSH_IMM_INT`, `CALL_SYM`,
     `JMP_DELTA`, `JCC_DELTA`, `ALU_RR`, `RET`, `LEAVE`, `INT80`, `CLTD`,
     `SEC_TEXT`, `SEC_DATA`, `SEC_BSS`, `SEC_RODATA`, `LABEL_DEF`, `GLOBL_SYM`,
     `EQU_CONST`, `DATA_LONGS`).
   - `0xFA..0xFF`: Complete lossless general fallbacks encoding arbitrary x86-32
     mnemonics, instruction prefixes, SIB/segment memory operands, indirect targets,
     Polish-notation expressions, float literals, and all assembler directives.

Uses ONLY the Python 3 standard library.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.ir import (
    AlignDir,
    BinOp,
    DataDir,
    EquDir,
    Expr,
    FloatLit,
    GlobalDir,
    ImmOp,
    IndirectOp,
    Instruction,
    IntLit,
    LabelDef,
    LabelTargetOp,
    MemOp,
    Operand,
    Program,
    RegOp,
    SectionDir,
    SpaceDir,
    Statement,
    SymRef,
    UnaryOp,
    VisibilityDir,
)

MICRO_ISA_VERSION = 1

# ============================================================================
# 1. Static Built-in Tables (Registers, Condition Codes, Symbols, Strings, Mnemonics)
# ============================================================================

REG32_NAMES: tuple[str, ...] = ("eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi")
REG32_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(REG32_NAMES)}

ALL_REG_NAMES: tuple[str, ...] = (
    # 0..7: 32-bit GP
    "eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi",
    # 8..15: 16-bit GP
    "ax", "cx", "dx", "bx", "sp", "bp", "si", "di",
    # 16..23: 8-bit GP
    "al", "cl", "dl", "bl", "ah", "ch", "dh", "bh",
    # 24..31: SSE XMM
    "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7",
    # 32..39: x87 FPU stack
    "st(0)", "st(1)", "st(2)", "st(3)", "st(4)", "st(5)", "st(6)", "st(7)",
    # 40..47: MMX
    "mm0", "mm1", "mm2", "mm3", "mm4", "mm5", "mm6", "mm7",
    # 48..53: Segment registers
    "cs", "ds", "es", "fs", "gs", "ss",
    # 54: Bare st alias fallback
    "st",
)
ALL_REG_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(ALL_REG_NAMES)}

# All 30 exact AT&T conditional jump spellings (indices 0..29 fit in 5 bits!)
# Preserving each exact spelling guarantees 100% textual + IR losslessness (e.g. je vs jz).
JCC_SPELLINGS: tuple[str, ...] = (
    "je", "jz", "jne", "jnz",
    "ja", "jnbe", "jae", "jnb", "jnc",
    "jb", "jnae", "jc", "jbe", "jna",
    "jg", "jnle", "jge", "jnl",
    "jl", "jnge", "jle", "jng",
    "js", "jns", "jo", "jno",
    "jp", "jpe", "jnp", "jpo",
)
JCC_TO_CC5: dict[str, int] = {name: idx for idx, name in enumerate(JCC_SPELLINGS)}

# Extended relative-branch table for standalone OP_JCC_DELTA (includes loop/jecxz at 30..35)
REL_BRANCH_SPELLINGS: tuple[str, ...] = JCC_SPELLINGS + (
    "loop", "loope", "loopz", "loopne", "loopnz", "jecxz",
)
REL_BRANCH_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(REL_BRANCH_SPELLINGS)}

ALU_RR_MNEMONICS: tuple[str, ...] = ("addl", "subl", "andl", "cmpl")
ALU_RR_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(ALU_RR_MNEMONICS)}

SHIFT32_MNEMONICS: tuple[str, ...] = (
    "shll", "shrl", "sarl", "sall", "roll", "rorl", "rcll", "rcrl",
)
SHIFT32_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(SHIFT32_MNEMONICS)}

XMM_NAMES: tuple[str, ...] = (
    "xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7",
)
XMM_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(XMM_NAMES)}

INT_DATA_DIRS: tuple[str, ...] = (".byte", ".word", ".short", ".quad")
INT_DATA_DIR_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(INT_DATA_DIRS)}

# Exactly 192 built-in static symbols (encoded in 1 byte: 0x00 .. 0xBF)
STATIC_SYMBOLS: tuple[str, ...] = (
    # Location counter & canonical sections (5)
    ".", ".text", ".data", ".bss", ".rodata",
    # Standard libc / syscall / math symbols (55)
    "main", "printf", "scanf", "puts", "putchar", "getchar", "fgets", "fputs",
    "fopen", "fclose", "fscanf", "fprintf", "fflush", "stdin", "stdout", "stderr",
    "exit", "atoi", "atol", "strtol", "malloc", "calloc", "realloc", "free",
    "strlen", "strcmp", "strncmp", "strcpy", "strncpy", "strcat", "strchr", "strstr",
    "memcpy", "memset", "qsort", "rand", "srand",
    "time", "clock", "abs", "sqrt", "sqrtf", "exp", "expf", "log",
    "logf", "log2", "log2f", "pow", "powf", "sin", "cos",
    "number", "et_exit", "cifra",
    # Single-letter variables / constants (38)
    "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m",
    "n", "o", "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z",
    "A", "B", "C", "D", "E", "F", "M", "N", "S", "X", "Y", "Z",
    # Common x86 lab & C identifiers / labels (94)
    "format", "rezultat", "invalid", "gata", "citire", "afisare", "afiseaza", "eroare",
    "mesaj", "lungime", "scrie", "aduna", "iesire", "urmatorul", "urmator", "etloop",
    "etexit", "citeste", "incearca", "compara", "numar", "OCTETI", "BLOCURI", "LIM",
    "termen", "termeni", "tabel", "factorial", "fibonacci", "prim", "neprim", "primul",
    "da", "nu", "semn", "negativ", "pozitiv", "zero", "unu", "doi",
    "saisprezece", "depasire", "sari_spatii", "avanseaza", "imparte", "inmulteste",
    "diferenta", "prod", "cat", "rest", "sum", "suma", "dif", "medie",
    "maxim", "minim", "max", "min", "len", "nr", "rez", "ok",
    "str", "sir", "linie", "destinatie", "sursa", "capacitate", "latura", "proc",
    "iteratie", "pas", "euclid", "simplifica", "modul", "rand_gata", "bit", "cifre",
    "perfect", "logResult", "entropy", "copie", "salut", "litere", "unitati", "mare",
    "mic", "table", "parcurge", "pereche", "dupa_apel", "proc1", "incepe_afisarea", "idx",
)
assert len(STATIC_SYMBOLS) == 192 and len(set(STATIC_SYMBOLS)) == 192
STATIC_SYM_TO_ID: dict[str, int] = {sym: idx for idx, sym in enumerate(STATIC_SYMBOLS)}

# 48 common C format strings and short literal byte blobs (0x00 .. 0x2F in bytes_blob)
STATIC_STRINGS: tuple[bytes, ...] = (
    b"%u\n", b"%d\n", b"%ld", b"%ld\n", b"%lu\n", b"0x%08x\n", b"%lld", b"%llu\n",
    b"%d", b"%u", b"%ld %ld", b"%d %d\n", b"%d %d", b"%ld ", b"%d ", b"%s\n",
    b"%s", b"%c", b"%c\n", b"%f\n", b"%lf\n", b"%lf", b"%f", b"%g\n",
    b"%.7g\n", b"%.8f\n", b"%.6f\n", b"%x\n", b"%lld\n", b"%lu", b"%hu\n", b"%d%c",
    b"%d %d %d\n", b" %ld", b"\n", b"", b"Hello, world!\n", b"String", b"PRIM", b"NEPRIM",
    b"DA", b"NU", b"PASS\n", b"FAIL\n", b"negativ", b"zero", b"pozitiv", b"%u.%09u\n",
)
assert len(STATIC_STRINGS) == 48 and len(set(STATIC_STRINGS)) == 48
STATIC_STR_TO_ID: dict[bytes, int] = {blob: idx for idx, blob in enumerate(STATIC_STRINGS)}

# Standard x86-32 AT&T mnemonics (0 .. <255; 0xFF escapes arbitrary mnemonic strings)
STATIC_MNEMONICS: tuple[str, ...] = (
    # Data movement
    "movl", "movw", "movb", "movzbl", "movzwl", "movzbw", "movsbl", "movswl", "movsbw",
    "pushl", "pushw", "pushal", "pusha", "popl", "popw", "popal", "popa",
    "leal", "leaw", "xchgl", "xchgw", "xchgb",
    # Integer ALU
    "addl", "addw", "addb", "subl", "subw", "subb",
    "adcl", "adcw", "adcb", "sbbl", "sbbw", "sbbb",
    "andl", "andw", "andb", "orl", "orw", "orb", "xorl", "xorw", "xorb",
    "cmpl", "cmpw", "cmpb", "testl", "testw", "testb",
    "incl", "incw", "incb", "decl", "decw", "decb",
    "negl", "negw", "negb", "notl", "notw", "notb",
    # Multiply / divide / sign-extend
    "mull", "mulw", "mulb", "imull", "imulw", "imulb",
    "divl", "divw", "divb", "idivl", "idivw", "idivb",
    "cltd", "cdq", "cwtl", "cwde", "cbtw", "cbw",
    # Shifts / rotates / bit ops
    "shll", "shlw", "shlb", "shrl", "shrw", "shrb",
    "sarl", "sarw", "sarb", "sall", "salw", "salb",
    "roll", "rolw", "rolb", "rorl", "rorw", "rorb",
    "rcll", "rclw", "rclb", "rcrl", "rcrw", "rcrb",
    "bsfl", "bsfw", "bsrl", "bsrw", "popcntl", "popcntw",
    "btl", "btsl", "btrl", "btcl",
    # Control flow & system
    "call", "jmp", "ret", "leave", "int", "nop", "cpuid",
    "clc", "stc", "cld", "std",
    "loop", "loope", "loopz", "loopne", "loopnz", "jecxz",
    # Conditional jumps (30)
    "je", "jz", "jne", "jnz", "ja", "jnbe", "jae", "jnb", "jnc",
    "jb", "jnae", "jc", "jbe", "jna", "jg", "jnle", "jge", "jnl",
    "jl", "jnge", "jle", "jng", "js", "jns", "jo", "jno",
    "jp", "jpe", "jnp", "jpo",
    # setcc (18 common + aliases)
    "sete", "setz", "setne", "setnz", "seta", "setae", "setnc", "setb", "setc", "setbe",
    "setg", "setge", "setl", "setle", "sets", "setns", "seto", "setno", "setp", "setnp",
    # cmovcc (16)
    "cmove", "cmovz", "cmovne", "cmovnz", "cmova", "cmovae", "cmovb", "cmovbe",
    "cmovg", "cmovge", "cmovl", "cmovle", "cmovs", "cmovns", "cmovo", "cmovno",
    # String operations
    "movsb", "movsw", "movsl", "stosb", "stosw", "stosl",
    "lodsb", "lodsw", "lodsl", "scasb", "scasw", "scasl", "cmpsb", "cmpsw", "cmpsl",
    # x87 FPU
    "flds", "fldl", "fstps", "fstpl", "fsts", "fstl",
    "fildl", "filds", "fildq", "fistl", "fistpl", "fistps", "fistpq",
    "fxch", "fldz", "fld1", "fldpi",
    "fadd", "fadds", "faddl", "faddp", "fiaddl",
    "fsub", "fsubs", "fsubl", "fsubp", "fsubrs", "fsubrl", "fsubrp",
    "fmul", "fmuls", "fmull", "fmulp",
    "fdiv", "fdivs", "fdivl", "fdivp", "fdivrs", "fdivrl", "fdivrp",
    "fsqrt", "fabs", "fchs", "fucomip", "fcomip", "fucomp", "fucom", "fnstsw",
    # SSE / SSE2
    "movss", "movsd", "movaps", "movups", "movapd", "movupd", "movd", "movq",
    "addss", "addsd", "subss", "subsd", "mulss", "mulsd", "divss", "divsd",
    "sqrtss", "sqrtsd", "minss", "minsd", "maxss", "maxsd",
    "ucomiss", "ucomisd", "comiss", "comisd",
    "xorps", "xorpd", "andps", "andpd", "orps", "orpd",
    "cvtss2sd", "cvtsd2ss", "cvtsi2ss", "cvtsi2sd",
    "cvttss2si", "cvttsd2si", "cvtss2si", "cvtsd2si",
)
assert len(STATIC_MNEMONICS) <= 508 and len(set(STATIC_MNEMONICS)) == len(STATIC_MNEMONICS)
STATIC_MNEM_TO_ID: dict[str, int] = {m: idx for idx, m in enumerate(STATIC_MNEMONICS)}

DATA_DIRECTIVES: tuple[str, ...] = (
    ".byte", ".word", ".short", ".long", ".int", ".quad",
    ".float", ".single", ".double", ".ascii", ".asciz", ".string",
)
DATA_DIR_TO_ID: dict[str, int] = {d: idx for idx, d in enumerate(DATA_DIRECTIVES)}

SPACE_ALIGN_DIRECTIVES: tuple[str, ...] = (
    ".space", ".skip", ".zero", ".balign", ".align", ".p2align",
)
SPACE_ALIGN_TO_ID: dict[str, int] = {d: idx for idx, d in enumerate(SPACE_ALIGN_DIRECTIVES)}

VISIBILITY_DIRECTIVES: tuple[str, ...] = (
    ".hidden", ".type", ".size", ".weak", ".local", ".extern",
)
VISIBILITY_TO_ID: dict[str, int] = {d: idx for idx, d in enumerate(VISIBILITY_DIRECTIVES)}

PREFIX_NAMES: tuple[str, ...] = ("rep", "repe", "repz", "repne", "repnz", "lock")
PREFIX_TO_ID: dict[str, int] = {p: idx for idx, p in enumerate(PREFIX_NAMES)}

UNARY_OPS: tuple[str, ...] = ("+", "-", "~", "!")
UNARY_OP_TO_ID: dict[str, int] = {op: idx for idx, op in enumerate(UNARY_OPS)}

BINARY_OPS: tuple[str, ...] = (
    "+", "-", "*", "/", "%", "<<", ">>", "&", "|", "^",
    "==", "!=", "<", "<=", ">", ">=",
)
BINARY_OP_TO_ID: dict[str, int] = {op: idx for idx, op in enumerate(BINARY_OPS)}

SCALE_TO_BITS: dict[int, int] = {1: 0, 2: 1, 4: 2, 8: 3}
BITS_TO_SCALE: dict[int, int] = {0: 1, 1: 2, 2: 4, 3: 8}

# ============================================================================
# 2. MicroISA 256-Entry Opcode Definitions (0x00 .. 0xFF)
# ============================================================================

OP_MOV_RR_BASE = 0x00          # 0x00..0x3F off-diagonal (56): movl %src3, %dst3 (src3 != dst3)
# 8 diagonal slots (src3 == dst3) repurposed as high-value domain micro-opcodes:
OP_INSN_0OP = 0x00             # [0x00][mnem] -> any 0-operand instruction (2B!)
OP_INSN_2OP_RR = 0x09          # [0x09][mnem][(r0<<3)|r1] -> any 2-op reg32,reg32 insn (3B!)
OP_INSN_2OP_XMM_RR = 0x12      # [0x12][mnem][(x0<<3)|x1] -> any 2-op xmm,xmm insn (3B!)
OP_INSN_2OP_IMM_REG = 0x1B     # [0x1B][mnem][reg][svarint] -> any 2-op $int,%any_reg insn (4B!)
OP_SHIFT_1_REG = 0x24          # [0x24][(sh3<<3)|reg3] -> shll/shrl/sarl/roll/... $1, %reg3 (2B!)
OP_SHIFT_CL_REG = 0x2D         # [0x2D][(sh3<<3)|reg3] -> shll/shrl/sarl/roll/... %cl, %reg3 (2B!)
OP_MOV_IMM_SYM = 0x36          # [0x36][sym_id][svarint] -> movl $int, sym (3B!)
OP_DATA_INTS = 0x3F            # [0x3F][(kind2<<6)|cnt6][svarint*cnt] -> .byte/.word/.short/.quad ints
_DIAGONAL_MOV_OPS = frozenset((0x00, 0x09, 0x12, 0x1B, 0x24, 0x2D, 0x36, 0x3F))
OP_PUSH_REG_BASE = 0x40        # 0x40..0x47 (8):  pushl %reg3
OP_POP_REG_BASE = 0x48         # 0x48..0x4F (8):  popl %reg3
OP_ZERO_REG_BASE = 0x50        # 0x50..0x57 (8):  xorl %reg3, %reg3
OP_INC_REG_BASE = 0x58         # 0x58..0x5F (8):  incl %reg3
OP_DEC_REG_BASE = 0x60         # 0x60..0x67 (8):  decl %reg3
OP_MOV_IMM_REG_BASE = 0x68     # 0x68..0x6F (8):  movl $int, %reg3
OP_MOV_1_REG_BASE = 0x70       # 0x70..0x77 (8):  movl $1, %reg3
OP_MOV_0_REG_BASE = 0x78       # 0x78..0x7F (8):  movl $0, %reg3
OP_MOV_IMMSYM_REG_BASE = 0x80  # 0x80..0x87 (8):  movl $sym, %reg3
OP_MOV_SYM_REG_BASE = 0x88     # 0x88..0x8F (8):  movl sym, %reg3
OP_MOV_REG_SYM_BASE = 0x90     # 0x90..0x97 (8):  movl %reg3, sym
OP_MOV_EBP_LOAD_BASE = 0x98    # 0x98..0x9F (8):  movl (k*4)(%ebp), %reg3
OP_MOV_EBP_STORE_BASE = 0xA0   # 0xA0..0xA7 (8):  movl %reg3, (k*4)(%ebp)
OP_MOV_ESP_LOAD_BASE = 0xA8    # 0xA8..0xAF (8):  movl (k*4)(%esp), %reg3
OP_MOV_ESP_STORE_BASE = 0xB0   # 0xB0..0xB7 (8):  movl %reg3, (k*4)(%esp)
OP_ADD_IMM_REG_BASE = 0xB8     # 0xB8..0xBF (8):  addl $int, %reg3
OP_SUB_IMM_REG_BASE = 0xC0     # 0xC0..0xC7 (8):  subl $int, %reg3
OP_CMP_IMM_REG_BASE = 0xC8     # 0xC8..0xCF (8):  cmpl $int, %reg3

# Macro-Op / Idiom Fusion Opcodes (0xD0..0xE5)
OP_PROLOGUE_FRAME = 0xD0             # pushl %ebp; movl %esp, %ebp
OP_PROLOGUE_CALLEE = 0xD1            # pushl %ebx; pushl %esi; pushl %edi
OP_EPILOGUE_LEAVE_RET = 0xD2         # leave; ret
OP_EPILOGUE_ZERO_LEAVE_RET = 0xD3    # xorl %eax, %eax; leave; ret
OP_EPILOGUE_ZERO_RET = 0xD4          # xorl %eax, %eax; ret
OP_EPILOGUE_CALLEE_RET = 0xD5        # popl %edi; popl %esi; popl %ebx; ret
OP_SYSCALL_EXIT0 = 0xD6              # movl $1, %eax; xorl %ebx, %ebx; int $0x80
OP_SYSCALL_EXIT_IMM0 = 0xD7          # movl $1, %eax; movl $0, %ebx; int $0x80
OP_SYSCALL_WRITE_STDOUT = 0xD8       # movl $4, %eax; movl $1, %ebx
OP_CALL_CLEANUP = 0xD9               # call sym; addl $(words*4), %esp
OP_PUSH_FMT_PRINTF_CLEANUP = 0xDA    # pushl $fmt; call printf; addl $(words*4), %esp
OP_PUSH2_SCANF_CLEANUP = 0xDB        # pushl $var; pushl $fmt; call scanf; addl $(words*4), %esp
OP_TEST_SELF_JCC = 0xDC              # testl %reg3, %reg3; jcc rel_stmt_delta
OP_DEC_JNZ = 0xDD                    # decl %reg3; jnz/jne rel_stmt_delta
OP_CMP_IMM_REG_JCC = 0xDE            # cmpl $imm, %reg3; jcc rel_stmt_delta
OP_CMP_RR_JCC = 0xDF                 # cmpl %src3, %dst3; jcc rel_stmt_delta
OP_CMP_JCC = 0xE0                    # cmpl op1, op2; jcc rel_stmt_delta
OP_TEXT_GLOBL_MAIN = 0xE1            # .text; .globl main; main:
OP_TEXT_GLOBL_MAIN_FRAME = 0xE2      # .text; .globl main; main:; pushl %ebp; movl %esp, %ebp
OP_LABEL_ASCIZ = 0xE3                # sym: .asciz "..."
OP_LABEL_LONG1 = 0xE4                # sym: .long int_val
OP_LABEL_SPACE = 0xE5                # sym: .space uint_val

# High-Frequency Typed Single Micro-Opcodes & Directives (0xE6..0xF9)
OP_ADD_SP_WORDS = 0xE6               # addl/subl $(k*4), %esp
OP_PUSH_IMM_SYM = 0xE7               # pushl $sym
OP_PUSH_MEM_SYM = 0xE8               # pushl sym
OP_PUSH_IMM_INT = 0xE9               # pushl $int
OP_CALL_SYM = 0xEA                   # call sym
OP_JMP_DELTA = 0xEB                  # jmp rel_stmt_delta
OP_JCC_DELTA = 0xEC                  # jcc/loop/jecxz rel_stmt_delta
OP_ALU_RR = 0xED                     # addl/subl/andl/cmpl %src3, %dst3
OP_RET = 0xEE                        # ret
OP_LEAVE = 0xEF                      # leave
OP_INT80 = 0xF0                      # int $0x80
OP_CLTD = 0xF1                       # cltd
OP_SEC_TEXT = 0xF2                   # .text
OP_SEC_DATA = 0xF3                   # .data
OP_SEC_BSS = 0xF4                    # .bss
OP_SEC_RODATA = 0xF5                 # .section .rodata
OP_LABEL_DEF = 0xF6                  # sym:
OP_GLOBL_SYM = 0xF7                  # .globl sym
OP_EQU_CONST = 0xF8                  # .equ sym, expr
OP_DATA_LONGS = 0xF9                 # .long int1, int2, ...

# General Lossless Fallbacks (0xFA..0xFF)
OP_INSN_1OP = 0xFA                   # 1-operand prefix-free instruction
OP_DIR_DATA_GEN = 0xFB
OP_DIR_SPACE_ALIGN = 0xFC
OP_DIR_SYM_MISC = 0xFD               # includes general SectionDir (subtag 0x20)
OP_INSN_2OP = 0xFE                   # 2-operand prefix-free instruction
OP_INSN_VAR = 0xFF                   # 0/3+-operand or prefixed instruction


@dataclass(frozen=True)
class MicroEncodeResult:
    """Result of Layer-1 MicroISA encoding."""

    micro_bytes: bytes
    idioms_fused: int
    custom_symbols: tuple[str, ...]
    micro_op_count: int


# ============================================================================
# 3. Low-Level Binary Primitives (LEB128, Arbitrary-Precision ZigZag, Front-Coding)
# ============================================================================


def _write_uvarint(buf: bytearray, val: int) -> None:
    if val < 0:
        raise ValueError(f"uvarint expects non-negative int, got {val}")
    while val >= 0x80:
        buf.append((val & 0x7F) | 0x80)
        val >>= 7
    buf.append(val)


def _read_uvarint(data: bytes | memoryview, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    n = len(data)
    while True:
        if pos >= n:
            raise ValueError("Truncated uvarint in MicroISA stream")
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            return result, pos
        shift += 7


def _zigzag_encode(val: int) -> int:
    return (val << 1) if val >= 0 else ((-val) << 1) - 1


def _zigzag_decode(zz: int) -> int:
    return (zz >> 1) if (zz & 1) == 0 else -((zz >> 1) + 1)


def _write_svarint(buf: bytearray, val: int) -> None:
    _write_uvarint(buf, _zigzag_encode(val))


def _read_svarint(data: bytes | memoryview, pos: int) -> tuple[int, int]:
    zz, pos = _read_uvarint(data, pos)
    return _zigzag_decode(zz), pos


def _write_raw_str(buf: bytearray, s: str) -> None:
    raw = s.encode("utf-8")
    _write_uvarint(buf, len(raw))
    buf.extend(raw)


def _read_raw_str(data: bytes | memoryview, pos: int) -> tuple[str, int]:
    length, pos = _read_uvarint(data, pos)
    end = pos + length
    if end > len(data):
        raise ValueError("Truncated UTF-8 string in MicroISA stream")
    return bytes(data[pos:end]).decode("utf-8"), end


def _write_bytes_blob(buf: bytearray, blob: bytes) -> None:
    """Encode a bytes literal using STATIC_STRINGS (1 byte) or inline length + raw bytes."""
    static_id = STATIC_STR_TO_ID.get(blob)
    if static_id is not None:
        buf.append(static_id)  # 0x00 .. 0x2F
        return
    length = len(blob)
    if length <= 206:
        buf.append(0x30 + length)  # 0x30 .. 0xFE
    else:
        buf.append(0xFF)
        _write_uvarint(buf, length - 207)
    buf.extend(blob)


def _read_bytes_blob(data: bytes | memoryview, pos: int) -> tuple[bytes, int]:
    if pos >= len(data):
        raise ValueError("Truncated bytes blob in MicroISA stream")
    tag = data[pos]
    pos += 1
    if tag < 0x30:
        return STATIC_STRINGS[tag], pos
    if tag < 0xFF:
        length = tag - 0x30
    else:
        extra, pos = _read_uvarint(data, pos)
        length = 207 + extra
    end = pos + length
    if end > len(data):
        raise ValueError("Truncated bytes blob payload in MicroISA stream")
    return bytes(data[pos:end]), end


def _encode_custom_symtab(buf: bytearray, custom_symbols: list[str]) -> None:
    """Write lexicographically sorted front-coded custom symbol table."""
    _write_uvarint(buf, len(custom_symbols))
    prev = b""
    for sym in custom_symbols:
        cur = sym.encode("utf-8")
        common = 0
        limit = min(len(prev), len(cur))
        while common < limit and prev[common] == cur[common]:
            common += 1
        suffix = cur[common:]
        p_nib = common if common < 15 else 15
        s_nib = len(suffix) if len(suffix) < 15 else 15
        buf.append((p_nib << 4) | s_nib)
        if p_nib == 15:
            _write_uvarint(buf, common - 15)
        if s_nib == 15:
            _write_uvarint(buf, len(suffix) - 15)
        buf.extend(suffix)
        prev = cur


def _decode_custom_symtab(data: bytes | memoryview, pos: int) -> tuple[list[str], int]:
    count, pos = _read_uvarint(data, pos)
    symbols: list[str] = []
    prev = b""
    for _ in range(count):
        if pos >= len(data):
            raise ValueError("Truncated custom symbol table header")
        hdr = data[pos]
        pos += 1
        p_nib = (hdr >> 4) & 0x0F
        s_nib = hdr & 0x0F
        if p_nib == 15:
            extra_p, pos = _read_uvarint(data, pos)
            prefix_len = 15 + extra_p
        else:
            prefix_len = p_nib
        if s_nib == 15:
            extra_s, pos = _read_uvarint(data, pos)
            suffix_len = 15 + extra_s
        else:
            suffix_len = s_nib
        if prefix_len > len(prev) or pos + suffix_len > len(data):
            raise ValueError("Invalid front-coded symbol entry in MicroISA header")
        cur = prev[:prefix_len] + bytes(data[pos : pos + suffix_len])
        pos += suffix_len
        symbols.append(cur.decode("utf-8"))
        prev = cur
    return symbols, pos


class _SymCodec:
    """1-byte unified symbol index codec (0..191 static, 192..254 custom 0..62, 255 escape)."""

    def __init__(self, custom_symbols: list[str]) -> None:
        self.custom_symbols = custom_symbols
        self.custom_to_idx = {sym: idx for idx, sym in enumerate(custom_symbols)}

    def write(self, buf: bytearray, sym: str) -> None:
        sid = STATIC_SYM_TO_ID.get(sym)
        if sid is not None:
            buf.append(sid)
            return
        cidx = self.custom_to_idx[sym]
        if cidx < 63:
            buf.append(192 + cidx)
        else:
            buf.append(0xFF)
            _write_uvarint(buf, cidx - 63)

    def read(self, data: bytes | memoryview, pos: int) -> tuple[str, int]:
        if pos >= len(data):
            raise ValueError("Truncated sym_id in MicroISA stream")
        b = data[pos]
        pos += 1
        if b < 192:
            return STATIC_SYMBOLS[b], pos
        if b < 0xFF:
            cidx = b - 192
        else:
            extra, pos = _read_uvarint(data, pos)
            cidx = 63 + extra
        if cidx >= len(self.custom_symbols):
            raise ValueError(f"Custom symbol index {cidx} out of bounds ({len(self.custom_symbols)})")
        return self.custom_symbols[cidx], pos


# ============================================================================
# 4. Polish-Notation Expression, Register & General Operand Serialization
# ============================================================================

# Expression tags:
#   0x00: IntLit(svarint)
#   0x01: SymRef(sym_id)
#   0x02: FloatLit(raw_str)
#   0x10..0x13: UnaryOp(UNARY_OPS[tag - 0x10], operand)
#   0x1F: UnaryOp(arbitrary_str, operand)
#   0x20..0x2F: BinOp(BINARY_OPS[tag - 0x20], left, right)
#   0x3F: BinOp(arbitrary_str, left, right)


def _write_expr(buf: bytearray, expr: Expr, syms: _SymCodec) -> None:
    if isinstance(expr, IntLit):
        buf.append(0x00)
        _write_svarint(buf, expr.value)
    elif isinstance(expr, SymRef):
        buf.append(0x01)
        syms.write(buf, expr.name)
    elif isinstance(expr, FloatLit):
        buf.append(0x02)
        _write_raw_str(buf, expr.raw)
    elif isinstance(expr, UnaryOp):
        uid = UNARY_OP_TO_ID.get(expr.op)
        if uid is not None:
            buf.append(0x10 + uid)
        else:
            buf.append(0x1F)
            _write_raw_str(buf, expr.op)
        _write_expr(buf, expr.operand, syms)
    elif isinstance(expr, BinOp):
        if (
            expr.op in ("+", "-")
            and isinstance(expr.left, SymRef)
            and isinstance(expr.right, IntLit)
        ):
            buf.append(0x03 if expr.op == "+" else 0x04)
            syms.write(buf, expr.left.name)
            _write_svarint(buf, expr.right.value)
            return
        bid = BINARY_OP_TO_ID.get(expr.op)
        if bid is not None:
            buf.append(0x20 + bid)
        else:
            buf.append(0x3F)
            _write_raw_str(buf, expr.op)
        _write_expr(buf, expr.left, syms)
        _write_expr(buf, expr.right, syms)
    else:
        raise TypeError(f"Unsupported Expr node: {expr!r}")


def _read_expr(data: bytes | memoryview, pos: int, syms: _SymCodec) -> tuple[Expr, int]:
    if pos >= len(data):
        raise ValueError("Truncated Expr in MicroISA stream")
    tag = data[pos]
    pos += 1
    if tag == 0x00:
        val, pos = _read_svarint(data, pos)
        return IntLit(val), pos
    if tag == 0x01:
        name, pos = syms.read(data, pos)
        return SymRef(name), pos
    if tag == 0x02:
        raw, pos = _read_raw_str(data, pos)
        return FloatLit(float(raw), raw), pos
    if tag in (0x03, 0x04):
        sname, pos = syms.read(data, pos)
        val, pos = _read_svarint(data, pos)
        return BinOp("+" if tag == 0x03 else "-", SymRef(sname), IntLit(val)), pos
    if 0x10 <= tag <= 0x13:
        op = UNARY_OPS[tag - 0x10]
        inner, pos = _read_expr(data, pos, syms)
        return UnaryOp(op, inner), pos
    if tag == 0x1F:
        op, pos = _read_raw_str(data, pos)
        inner, pos = _read_expr(data, pos, syms)
        return UnaryOp(op, inner), pos
    if 0x20 <= tag <= 0x2F:
        op = BINARY_OPS[tag - 0x20]
        left, pos = _read_expr(data, pos, syms)
        right, pos = _read_expr(data, pos, syms)
        return BinOp(op, left, right), pos
    if tag == 0x3F:
        op, pos = _read_raw_str(data, pos)
        left, pos = _read_expr(data, pos, syms)
        right, pos = _read_expr(data, pos, syms)
        return BinOp(op, left, right), pos
    raise ValueError(f"Invalid Expr tag 0x{tag:02x} in MicroISA stream")


def _write_reg(buf: bytearray, name: str) -> None:
    rid = ALL_REG_TO_ID.get(name)
    if rid is not None:
        buf.append(rid)
    else:
        buf.append(0xFF)
        _write_raw_str(buf, name)


def _read_reg(data: bytes | memoryview, pos: int) -> tuple[str, int]:
    if pos >= len(data):
        raise ValueError("Truncated register id in MicroISA stream")
    b = data[pos]
    pos += 1
    if b < len(ALL_REG_NAMES):
        return ALL_REG_NAMES[b], pos
    if b == 0xFF:
        return _read_raw_str(data, pos)
    raise ValueError(f"Invalid register id 0x{b:02x}")


# Operand tags:
#   0x00..0x36: RegOp(ALL_REG_NAMES[tag]) directly in 1 SINGLE BYTE!
#   0x3F:       RegOp(escaped_name)
#   0x40:       ImmOp(IntLit(svarint))
#   0x41:       ImmOp(SymRef(sym_id))
#   0x42:       ImmOp(general_expr)
#   0x43:       LabelTargetOp(SymRef(sym_id))
#   0x44:       LabelTargetOp(general_expr)
#   0x45:       IndirectOp(target_operand)
#   0x46:       MemOp bare symbol: disp=SymRef(sym_id), base=None, index=None, scale=1, seg=None
#   0x47:       MemOp simple base: disp=None, base=reg3, index=None, scale=1, seg=None (next byte = reg)
#   0x48:       MemOp int disp + base: disp=IntLit(svarint), base=reg, index=None, scale=1, seg=None
#   0x50..0x7F: MemOp general with flags byte:
#               flags_5b = (has_disp_int<<0) | (has_disp_expr<<1) | (has_base<<2) | (has_index<<3) | (has_seg<<4)
#               Wait: pack full MemOp descriptor cleanly under tag 0x4F + 1 descriptor byte!


def _write_operand(buf: bytearray, op: Operand, syms: _SymCodec) -> None:
    if isinstance(op, RegOp):
        rid = ALL_REG_TO_ID.get(op.name)
        if rid is not None:
            buf.append(rid)  # 0x00 .. 0x36 (1 byte total!)
        else:
            buf.append(0x3F)
            _write_raw_str(buf, op.name)
        return

    if isinstance(op, ImmOp):
        if isinstance(op.expr, IntLit):
            buf.append(0x40)
            _write_svarint(buf, op.expr.value)
        elif isinstance(op.expr, SymRef):
            buf.append(0x41)
            syms.write(buf, op.expr.name)
        else:
            buf.append(0x42)
            _write_expr(buf, op.expr, syms)
        return

    if isinstance(op, LabelTargetOp):
        if isinstance(op.expr, SymRef):
            buf.append(0x43)
            syms.write(buf, op.expr.name)
        else:
            buf.append(0x44)
            _write_expr(buf, op.expr, syms)
        return

    if isinstance(op, IndirectOp):
        buf.append(0x45)
        _write_operand(buf, op.target, syms)
        return

    if isinstance(op, MemOp):
        # Fast compact sub-cases for common memory operands
        if op.seg is None:
            if op.index is None and op.scale == 1:
                if op.base is None and isinstance(op.disp, SymRef):
                    buf.append(0x46)
                    syms.write(buf, op.disp.name)
                    return
                if (
                    op.base is None
                    and isinstance(op.disp, BinOp)
                    and op.disp.op in ("+", "-")
                    and isinstance(op.disp.left, SymRef)
                    and isinstance(op.disp.right, IntLit)
                ):
                    buf.append(0x4D if op.disp.op == "+" else 0x4E)
                    syms.write(buf, op.disp.left.name)
                    _write_svarint(buf, op.disp.right.value)
                    return
                if op.base is not None and op.disp is None:
                    buf.append(0x47)
                    _write_reg(buf, op.base)
                    return
                if op.base is not None and isinstance(op.disp, IntLit):
                    buf.append(0x48)
                    _write_reg(buf, op.base)
                    _write_svarint(buf, op.disp.value)
                    return
                if op.base is not None and isinstance(op.disp, SymRef):
                    buf.append(0x49)
                    _write_reg(buf, op.base)
                    syms.write(buf, op.disp.name)
                    return
            if op.base is None and op.index is not None and op.scale == 4 and isinstance(op.disp, SymRef):
                buf.append(0x4A)
                _write_reg(buf, op.index)
                syms.write(buf, op.disp.name)
                return
            if (
                op.base in REG32_TO_ID
                and op.index in REG32_TO_ID
                and op.scale in SCALE_TO_BITS
            ):
                sib_b = (
                    (SCALE_TO_BITS[op.scale] << 6)
                    | (REG32_TO_ID[op.base] << 3)
                    | REG32_TO_ID[op.index]
                )
                if op.disp is None:
                    buf.append(0x4B)
                    buf.append(sib_b)
                    return
                if isinstance(op.disp, IntLit):
                    buf.append(0x4C)
                    buf.append(sib_b)
                    _write_svarint(buf, op.disp.value)
                    return

        # General MemOp: tag 0x4F + descriptor byte:
        # bits 0..1: disp_kind (0=None, 1=IntLit, 2=SymRef, 3=General Expr)
        # bit 2: has_base
        # bit 3: has_index
        # bits 4..5: scale_code (1->0, 2->1, 4->2, 8->3; if non-standard scale, bit 6 set)
        # bit 6: non_std_scale
        # bit 7: has_seg
        buf.append(0x4F)
        if op.disp is None:
            disp_kind = 0
        elif isinstance(op.disp, IntLit):
            disp_kind = 1
        elif isinstance(op.disp, SymRef):
            disp_kind = 2
        else:
            disp_kind = 3

        scale_bits = SCALE_TO_BITS.get(op.scale)
        non_std_scale = 1 if scale_bits is None else 0
        desc = (
            disp_kind
            | ((1 if op.base is not None else 0) << 2)
            | ((1 if op.index is not None else 0) << 3)
            | ((0 if scale_bits is None else scale_bits) << 4)
            | (non_std_scale << 6)
            | ((1 if op.seg is not None else 0) << 7)
        )
        buf.append(desc)
        if disp_kind == 1:
            assert isinstance(op.disp, IntLit)
            _write_svarint(buf, op.disp.value)
        elif disp_kind == 2:
            assert isinstance(op.disp, SymRef)
            syms.write(buf, op.disp.name)
        elif disp_kind == 3:
            assert op.disp is not None
            _write_expr(buf, op.disp, syms)
        if op.base is not None:
            _write_reg(buf, op.base)
        if op.index is not None:
            _write_reg(buf, op.index)
        if non_std_scale:
            _write_svarint(buf, op.scale)
        if op.seg is not None:
            _write_reg(buf, op.seg)
        return

    raise TypeError(f"Unsupported Operand node: {op!r}")


def _read_operand(data: bytes | memoryview, pos: int, syms: _SymCodec) -> tuple[Operand, int]:
    if pos >= len(data):
        raise ValueError("Truncated Operand in MicroISA stream")
    tag = data[pos]
    pos += 1
    if tag < len(ALL_REG_NAMES):
        return RegOp(ALL_REG_NAMES[tag]), pos
    if tag == 0x3F:
        rname, pos = _read_raw_str(data, pos)
        return RegOp(rname), pos
    if tag == 0x40:
        val, pos = _read_svarint(data, pos)
        return ImmOp(IntLit(val)), pos
    if tag == 0x41:
        sname, pos = syms.read(data, pos)
        return ImmOp(SymRef(sname)), pos
    if tag == 0x42:
        expr, pos = _read_expr(data, pos, syms)
        return ImmOp(expr), pos
    if tag == 0x43:
        sname, pos = syms.read(data, pos)
        return LabelTargetOp(SymRef(sname)), pos
    if tag == 0x44:
        expr, pos = _read_expr(data, pos, syms)
        return LabelTargetOp(expr), pos
    if tag == 0x45:
        target, pos = _read_operand(data, pos, syms)
        return IndirectOp(target), pos
    if tag == 0x46:
        sname, pos = syms.read(data, pos)
        return MemOp(disp=SymRef(sname)), pos
    if tag in (0x4D, 0x4E):
        sname, pos = syms.read(data, pos)
        val, pos = _read_svarint(data, pos)
        return MemOp(disp=BinOp("+" if tag == 0x4D else "-", SymRef(sname), IntLit(val))), pos
    if tag == 0x47:
        base, pos = _read_reg(data, pos)
        return MemOp(disp=None, base=base), pos
    if tag == 0x48:
        base, pos = _read_reg(data, pos)
        val, pos = _read_svarint(data, pos)
        return MemOp(disp=IntLit(val), base=base), pos
    if tag == 0x49:
        base, pos = _read_reg(data, pos)
        sname, pos = syms.read(data, pos)
        return MemOp(disp=SymRef(sname), base=base), pos
    if tag == 0x4A:
        index, pos = _read_reg(data, pos)
        sname, pos = syms.read(data, pos)
        return MemOp(disp=SymRef(sname), base=None, index=index, scale=4), pos
    if tag == 0x4B:
        sib_b = data[pos]
        pos += 1
        scale = BITS_TO_SCALE[(sib_b >> 6) & 0x03]
        base = REG32_NAMES[(sib_b >> 3) & 0x07]
        index = REG32_NAMES[sib_b & 0x07]
        return MemOp(disp=None, base=base, index=index, scale=scale), pos
    if tag == 0x4C:
        sib_b = data[pos]
        pos += 1
        scale = BITS_TO_SCALE[(sib_b >> 6) & 0x03]
        base = REG32_NAMES[(sib_b >> 3) & 0x07]
        index = REG32_NAMES[sib_b & 0x07]
        val, pos = _read_svarint(data, pos)
        return MemOp(disp=IntLit(val), base=base, index=index, scale=scale), pos
    if tag == 0x4F:
        if pos >= len(data):
            raise ValueError("Truncated general MemOp descriptor")
        desc = data[pos]
        pos += 1
        disp_kind = desc & 0x03
        has_base = bool(desc & 0x04)
        has_index = bool(desc & 0x08)
        scale_bits = (desc >> 4) & 0x03
        non_std_scale = bool(desc & 0x40)
        has_seg = bool(desc & 0x80)

        disp: Expr | None = None
        if disp_kind == 1:
            v, pos = _read_svarint(data, pos)
            disp = IntLit(v)
        elif disp_kind == 2:
            s, pos = syms.read(data, pos)
            disp = SymRef(s)
        elif disp_kind == 3:
            disp, pos = _read_expr(data, pos, syms)

        base = None
        if has_base:
            base, pos = _read_reg(data, pos)
        index = None
        if has_index:
            index, pos = _read_reg(data, pos)
        if non_std_scale:
            scale, pos = _read_svarint(data, pos)
        else:
            scale = BITS_TO_SCALE[scale_bits]
        seg = None
        if has_seg:
            seg, pos = _read_reg(data, pos)
        return MemOp(disp=disp, base=base, index=index, scale=scale, seg=seg), pos

    raise ValueError(f"Invalid Operand tag 0x{tag:02x} in MicroISA stream")


def _write_mnemonic(buf: bytearray, mnem: str) -> None:
    mid = STATIC_MNEM_TO_ID.get(mnem)
    if mid is not None:
        if mid < 254:
            buf.append(mid)
        else:
            buf.append(0xFE)
            buf.append(mid - 254)
    else:
        buf.append(0xFF)
        _write_raw_str(buf, mnem)


def _read_mnemonic(data: bytes | memoryview, pos: int) -> tuple[str, int]:
    if pos >= len(data):
        raise ValueError("Truncated mnemonic in MicroISA stream")
    b = data[pos]
    pos += 1
    if b < 254:
        return STATIC_MNEMONICS[b], pos
    if b == 0xFE:
        if pos >= len(data):
            raise ValueError("Truncated extended mnemonic id in MicroISA stream")
        ext = 254 + data[pos]
        pos += 1
        if ext >= len(STATIC_MNEMONICS):
            raise ValueError(f"Extended mnemonic id {ext} out of range")
        return STATIC_MNEMONICS[ext], pos
    if b == 0xFF:
        return _read_raw_str(data, pos)
    raise ValueError(f"Invalid mnemonic id 0x{b:02x}")


# ============================================================================
# 5. AST Symbol Collector & Pattern Helpers
# ============================================================================


def _collect_expr_syms(expr: Expr, out: set[str]) -> None:
    if isinstance(expr, SymRef):
        if expr.name not in STATIC_SYM_TO_ID:
            out.add(expr.name)
    elif isinstance(expr, UnaryOp):
        _collect_expr_syms(expr.operand, out)
    elif isinstance(expr, BinOp):
        _collect_expr_syms(expr.left, out)
        _collect_expr_syms(expr.right, out)


def _collect_operand_syms(op: Operand, out: set[str]) -> None:
    if isinstance(op, (ImmOp, LabelTargetOp)):
        _collect_expr_syms(op.expr, out)
    elif isinstance(op, MemOp):
        if op.disp is not None:
            _collect_expr_syms(op.disp, out)
    elif isinstance(op, IndirectOp):
        _collect_operand_syms(op.target, out)


def _collect_custom_symbols(prog: Program) -> list[str]:
    custom: set[str] = set()

    def _add(sym: str) -> None:
        if sym not in STATIC_SYM_TO_ID:
            custom.add(sym)

    for st in prog.statements:
        if isinstance(st, LabelDef):
            _add(st.name)
        elif isinstance(st, GlobalDir):
            _add(st.symbol)
        elif isinstance(st, VisibilityDir):
            for arg in st.args:
                _add(arg)
        elif isinstance(st, EquDir):
            _add(st.name)
            _collect_expr_syms(st.expr, custom)
        elif isinstance(st, DataDir):
            for item in st.items:
                if isinstance(item, Expr):
                    _collect_expr_syms(item, custom)
        elif isinstance(st, SpaceDir):
            _collect_expr_syms(st.size, custom)
            if st.fill is not None:
                _collect_expr_syms(st.fill, custom)
        elif isinstance(st, AlignDir):
            _collect_expr_syms(st.align, custom)
            if st.fill is not None:
                _collect_expr_syms(st.fill, custom)
        elif isinstance(st, Instruction):
            for op in st.operands:
                _collect_operand_syms(op, custom)

    return sorted(custom)


def _build_unique_label_map(stmts: list[Statement]) -> dict[str, int]:
    """Map label names defined exactly once in `stmts` to their statement index."""
    counts: dict[str, int] = {}
    positions: dict[str, int] = {}
    for idx, st in enumerate(stmts):
        if isinstance(st, LabelDef):
            counts[st.name] = counts.get(st.name, 0) + 1
            positions[st.name] = idx
    return {name: positions[name] for name, c in counts.items() if c == 1}


def _reg3(op: Operand) -> int | None:
    if isinstance(op, RegOp):
        return REG32_TO_ID.get(op.name)
    return None


def _imm_int(op: Operand) -> int | None:
    if isinstance(op, ImmOp) and isinstance(op.expr, IntLit):
        return op.expr.value
    return None


def _imm_sym(op: Operand) -> str | None:
    if isinstance(op, ImmOp) and isinstance(op.expr, SymRef):
        return op.expr.name
    return None


def _mem_sym(op: Operand) -> str | None:
    if (
        isinstance(op, MemOp)
        and isinstance(op.disp, SymRef)
        and op.base is None
        and op.index is None
        and op.scale == 1
        and op.seg is None
    ):
        return op.disp.name
    return None


def _ebp_swords(op: Operand) -> int | None:
    if (
        isinstance(op, MemOp)
        and op.base == "ebp"
        and op.index is None
        and op.scale == 1
        and op.seg is None
    ):
        if op.disp is None:
            return 0
        if isinstance(op.disp, IntLit) and op.disp.value != 0 and (op.disp.value % 4 == 0):
            return op.disp.value // 4
    return None


def _esp_uwords(op: Operand) -> int | None:
    if (
        isinstance(op, MemOp)
        and op.base == "esp"
        and op.index is None
        and op.scale == 1
        and op.seg is None
    ):
        if op.disp is None:
            return 0
        if isinstance(op.disp, IntLit) and op.disp.value > 0 and (op.disp.value % 4 == 0):
            return op.disp.value // 4
    return None


def _is_plain_insn(st: Statement, mnem: str | None = None, n_ops: int | None = None) -> bool:
    if not isinstance(st, Instruction) or st.prefixes:
        return False
    if mnem is not None and st.mnemonic != mnem:
        return False
    if n_ops is not None and len(st.operands) != n_ops:
        return False
    return True


def _is_push_reg(st: Statement, reg_name: str) -> bool:
    return (
        _is_plain_insn(st, "pushl", 1)
        and isinstance(st, Instruction)
        and isinstance(st.operands[0], RegOp)
        and st.operands[0].name == reg_name
    )


def _is_pop_reg(st: Statement, reg_name: str) -> bool:
    return (
        _is_plain_insn(st, "popl", 1)
        and isinstance(st, Instruction)
        and isinstance(st.operands[0], RegOp)
        and st.operands[0].name == reg_name
    )


def _is_mov_rr(st: Statement, src: str, dst: str) -> bool:
    return (
        _is_plain_insn(st, "movl", 2)
        and isinstance(st, Instruction)
        and isinstance(st.operands[0], RegOp)
        and st.operands[0].name == src
        and isinstance(st.operands[1], RegOp)
        and st.operands[1].name == dst
    )


def _is_mov_imm_reg(st: Statement, val: int, dst: str) -> bool:
    return (
        _is_plain_insn(st, "movl", 2)
        and isinstance(st, Instruction)
        and _imm_int(st.operands[0]) == val
        and isinstance(st.operands[1], RegOp)
        and st.operands[1].name == dst
    )


def _is_zero_reg_named(st: Statement, reg_name: str) -> bool:
    return (
        _is_plain_insn(st, "xorl", 2)
        and isinstance(st, Instruction)
        and isinstance(st.operands[0], RegOp)
        and st.operands[0].name == reg_name
        and isinstance(st.operands[1], RegOp)
        and st.operands[1].name == reg_name
    )


def _is_int80(st: Statement) -> bool:
    return (
        _is_plain_insn(st, "int", 1)
        and isinstance(st, Instruction)
        and _imm_int(st.operands[0]) == 0x80
    )


def _add_esp_pos_words(st: Statement) -> int | None:
    if not _is_plain_insn(st, "addl", 2) or not isinstance(st, Instruction):
        return None
    imm = _imm_int(st.operands[0])
    if (
        imm is not None
        and imm > 0
        and (imm % 4 == 0)
        and isinstance(st.operands[1], RegOp)
        and st.operands[1].name == "esp"
    ):
        return imm // 4
    return None


def _call_sym_name(st: Statement) -> str | None:
    if not _is_plain_insn(st, "call", 1) or not isinstance(st, Instruction):
        return None
    op = st.operands[0]
    if isinstance(op, LabelTargetOp) and isinstance(op.expr, SymRef):
        return op.expr.name
    return None


def _branch_delta(st: Statement, base_idx: int, unique_labels: dict[str, int]) -> int | None:
    assert isinstance(st, Instruction)
    if len(st.operands) != 1:
        return None
    op = st.operands[0]
    if isinstance(op, LabelTargetOp) and isinstance(op.expr, SymRef):
        t_idx = unique_labels.get(op.expr.name)
        if t_idx is not None:
            return t_idx - base_idx
    return None


# ============================================================================
# 6. Layer-1 MicroISA Encoder (`Program -> MicroEncodeResult`)
# ============================================================================


def encode_micro_isa(prog: Program) -> MicroEncodeResult:
    """Encode a parsed `Program` IR into Layer-1 X86C MicroISA bytecode."""
    stmts = prog.statements
    n = len(stmts)
    custom_symbols = _collect_custom_symbols(prog)
    syms = _SymCodec(custom_symbols)
    unique_labels = _build_unique_label_map(stmts)

    buf = bytearray()
    _encode_custom_symtab(buf, custom_symbols)

    idioms_fused = 0
    micro_ops = 0
    i = 0

    while i < n:
        st = stmts[i]
        rem = n - i

        # ------------------------------------------------------------------
        # A. Multi-statement Section / Label / Data Macro-Ops
        # ------------------------------------------------------------------
        if (
            rem >= 3
            and isinstance(st, SectionDir)
            and st.name == ".text"
            and st.raw in ("", ".text")
            and isinstance(stmts[i + 1], GlobalDir)
            and stmts[i + 1].symbol == "main"
            and stmts[i + 1].directive == ".globl"
            and isinstance(stmts[i + 2], LabelDef)
            and stmts[i + 2].name == "main"
        ):
            if rem >= 5 and _is_push_reg(stmts[i + 3], "ebp") and _is_mov_rr(stmts[i + 4], "esp", "ebp"):
                buf.append(OP_TEXT_GLOBL_MAIN_FRAME)
                idioms_fused += 1
                micro_ops += 1
                i += 5
                continue
            buf.append(OP_TEXT_GLOBL_MAIN)
            idioms_fused += 1
            micro_ops += 1
            i += 3
            continue

        if isinstance(st, LabelDef) and rem >= 2:
            nxt = stmts[i + 1]
            if (
                isinstance(nxt, DataDir)
                and nxt.directive == ".asciz"
                and len(nxt.items) == 1
                and isinstance(nxt.items[0], bytes)
            ):
                buf.append(OP_LABEL_ASCIZ)
                syms.write(buf, st.name)
                _write_bytes_blob(buf, nxt.items[0])
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue
            if (
                isinstance(nxt, DataDir)
                and nxt.directive == ".long"
                and len(nxt.items) == 1
                and isinstance(nxt.items[0], IntLit)
            ):
                buf.append(OP_LABEL_LONG1)
                syms.write(buf, st.name)
                _write_svarint(buf, nxt.items[0].value)
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue
            if (
                isinstance(nxt, SpaceDir)
                and nxt.directive == ".space"
                and nxt.fill is None
                and isinstance(nxt.size, IntLit)
                and nxt.size.value >= 0
            ):
                buf.append(OP_LABEL_SPACE)
                syms.write(buf, st.name)
                _write_uvarint(buf, nxt.size.value)
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue

        # ------------------------------------------------------------------
        # B. Multi-Instruction Macro-Op / Idiom Fusions
        # ------------------------------------------------------------------
        # 4-instruction idioms
        if rem >= 4:
            if (
                _is_pop_reg(st, "edi")
                and _is_pop_reg(stmts[i + 1], "esi")
                and _is_pop_reg(stmts[i + 2], "ebx")
                and _is_plain_insn(stmts[i + 3], "ret", 0)
            ):
                buf.append(OP_EPILOGUE_CALLEE_RET)
                idioms_fused += 1
                micro_ops += 1
                i += 4
                continue

            if (
                _is_plain_insn(st, "pushl", 1)
                and isinstance(st, Instruction)
                and _imm_sym(st.operands[0]) is not None
                and _is_plain_insn(stmts[i + 1], "pushl", 1)
                and isinstance(stmts[i + 1], Instruction)
                and _imm_sym(stmts[i + 1].operands[0]) is not None
                and _call_sym_name(stmts[i + 2]) == "scanf"
            ):
                words = _add_esp_pos_words(stmts[i + 3])
                if words is not None:
                    var_sym = _imm_sym(st.operands[0])
                    fmt_sym = _imm_sym(stmts[i + 1].operands[0])
                    assert var_sym is not None and fmt_sym is not None
                    buf.append(OP_PUSH2_SCANF_CLEANUP)
                    syms.write(buf, var_sym)
                    syms.write(buf, fmt_sym)
                    _write_uvarint(buf, words)
                    idioms_fused += 1
                    micro_ops += 1
                    i += 4
                    continue

        # 3-instruction idioms
        if rem >= 3:
            if (
                _is_push_reg(st, "ebx")
                and _is_push_reg(stmts[i + 1], "esi")
                and _is_push_reg(stmts[i + 2], "edi")
            ):
                buf.append(OP_PROLOGUE_CALLEE)
                idioms_fused += 1
                micro_ops += 1
                i += 3
                continue

            if (
                _is_zero_reg_named(st, "eax")
                and _is_plain_insn(stmts[i + 1], "leave", 0)
                and _is_plain_insn(stmts[i + 2], "ret", 0)
            ):
                buf.append(OP_EPILOGUE_ZERO_LEAVE_RET)
                idioms_fused += 1
                micro_ops += 1
                i += 3
                continue

            if _is_mov_imm_reg(st, 1, "eax") and _is_int80(stmts[i + 2]):
                if _is_zero_reg_named(stmts[i + 1], "ebx"):
                    buf.append(OP_SYSCALL_EXIT0)
                    idioms_fused += 1
                    micro_ops += 1
                    i += 3
                    continue
                if _is_mov_imm_reg(stmts[i + 1], 0, "ebx"):
                    buf.append(OP_SYSCALL_EXIT_IMM0)
                    idioms_fused += 1
                    micro_ops += 1
                    i += 3
                    continue

            if (
                _is_plain_insn(st, "pushl", 1)
                and isinstance(st, Instruction)
                and _imm_sym(st.operands[0]) is not None
                and _call_sym_name(stmts[i + 1]) == "printf"
            ):
                words = _add_esp_pos_words(stmts[i + 2])
                if words is not None:
                    fmt_sym = _imm_sym(st.operands[0])
                    assert fmt_sym is not None
                    buf.append(OP_PUSH_FMT_PRINTF_CLEANUP)
                    syms.write(buf, fmt_sym)
                    _write_uvarint(buf, words)
                    idioms_fused += 1
                    micro_ops += 1
                    i += 3
                    continue

        # 2-instruction idioms
        if rem >= 2:
            s1 = stmts[i + 1]
            if _is_push_reg(st, "ebp") and _is_mov_rr(s1, "esp", "ebp"):
                buf.append(OP_PROLOGUE_FRAME)
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue

            if _is_plain_insn(st, "leave", 0) and _is_plain_insn(s1, "ret", 0):
                buf.append(OP_EPILOGUE_LEAVE_RET)
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue

            if _is_zero_reg_named(st, "eax") and _is_plain_insn(s1, "ret", 0):
                buf.append(OP_EPILOGUE_ZERO_RET)
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue

            if _is_mov_imm_reg(st, 4, "eax") and _is_mov_imm_reg(s1, 1, "ebx"):
                buf.append(OP_SYSCALL_WRITE_STDOUT)
                idioms_fused += 1
                micro_ops += 1
                i += 2
                continue

            callee = _call_sym_name(st)
            if callee is not None:
                words = _add_esp_pos_words(s1)
                if words is not None:
                    buf.append(OP_CALL_CLEANUP)
                    syms.write(buf, callee)
                    _write_uvarint(buf, words)
                    idioms_fused += 1
                    micro_ops += 1
                    i += 2
                    continue

            # Compare / Test / Dec + conditional branch idioms
            if (
                isinstance(s1, Instruction)
                and not s1.prefixes
                and s1.mnemonic in JCC_TO_CC5
            ):
                delta = _branch_delta(s1, i, unique_labels)
                if delta is not None and isinstance(st, Instruction) and not st.prefixes:
                    cc5 = JCC_TO_CC5[s1.mnemonic]
                    # testl %r, %r; jcc target
                    if st.mnemonic == "testl" and len(st.operands) == 2:
                        r_a = _reg3(st.operands[0])
                        r_b = _reg3(st.operands[1])
                        if r_a is not None and r_a == r_b:
                            buf.append(OP_TEST_SELF_JCC)
                            buf.append((cc5 << 3) | r_a)
                            _write_svarint(buf, delta)
                            idioms_fused += 1
                            micro_ops += 1
                            i += 2
                            continue

                    # decl %r; jnz/jne target
                    if st.mnemonic == "decl" and len(st.operands) == 1 and s1.mnemonic in ("jnz", "jne"):
                        r_d = _reg3(st.operands[0])
                        if r_d is not None:
                            is_jne = 1 if s1.mnemonic == "jne" else 0
                            buf.append(OP_DEC_JNZ)
                            buf.append((is_jne << 3) | r_d)
                            _write_svarint(buf, delta)
                            idioms_fused += 1
                            micro_ops += 1
                            i += 2
                            continue

                    # cmpl op1, op2; jcc target
                    if st.mnemonic == "cmpl" and len(st.operands) == 2:
                        imm0 = _imm_int(st.operands[0])
                        r0 = _reg3(st.operands[0])
                        r1 = _reg3(st.operands[1])
                        if imm0 is not None and r1 is not None:
                            buf.append(OP_CMP_IMM_REG_JCC)
                            buf.append((cc5 << 3) | r1)
                            _write_svarint(buf, imm0)
                            _write_svarint(buf, delta)
                            idioms_fused += 1
                            micro_ops += 1
                            i += 2
                            continue
                        if r0 is not None and r1 is not None:
                            buf.append(OP_CMP_RR_JCC)
                            buf.append(cc5)
                            buf.append((r0 << 3) | r1)
                            _write_svarint(buf, delta)
                            idioms_fused += 1
                            micro_ops += 1
                            i += 2
                            continue
                        buf.append(OP_CMP_JCC)
                        buf.append(cc5)
                        _write_operand(buf, st.operands[0], syms)
                        _write_operand(buf, st.operands[1], syms)
                        _write_svarint(buf, delta)
                        idioms_fused += 1
                        micro_ops += 1
                        i += 2
                        continue

        # ------------------------------------------------------------------
        # C. Single Instruction Micro-Opcodes
        # ------------------------------------------------------------------
        if isinstance(st, Instruction):
            micro_ops += 1
            if not st.prefixes:
                mn = st.mnemonic
                ops = st.operands
                nops = len(ops)

                if nops == 0:
                    if mn == "ret":
                        buf.append(OP_RET)
                        i += 1
                        continue
                    if mn == "leave":
                        buf.append(OP_LEAVE)
                        i += 1
                        continue
                    if mn == "cltd":
                        buf.append(OP_CLTD)
                        i += 1
                        continue

                elif nops == 1:
                    op0 = ops[0]
                    r0 = _reg3(op0)
                    if mn == "pushl":
                        if r0 is not None:
                            buf.append(OP_PUSH_REG_BASE + r0)
                            i += 1
                            continue
                        isym = _imm_sym(op0)
                        if isym is not None:
                            buf.append(OP_PUSH_IMM_SYM)
                            syms.write(buf, isym)
                            i += 1
                            continue
                        msym = _mem_sym(op0)
                        if msym is not None:
                            buf.append(OP_PUSH_MEM_SYM)
                            syms.write(buf, msym)
                            i += 1
                            continue
                        iint = _imm_int(op0)
                        if iint is not None:
                            buf.append(OP_PUSH_IMM_INT)
                            _write_svarint(buf, iint)
                            i += 1
                            continue

                    elif mn == "popl" and r0 is not None:
                        buf.append(OP_POP_REG_BASE + r0)
                        i += 1
                        continue

                    elif mn == "incl" and r0 is not None:
                        buf.append(OP_INC_REG_BASE + r0)
                        i += 1
                        continue

                    elif mn == "decl" and r0 is not None:
                        buf.append(OP_DEC_REG_BASE + r0)
                        i += 1
                        continue

                    elif mn == "int" and _imm_int(op0) == 0x80:
                        buf.append(OP_INT80)
                        i += 1
                        continue

                    elif mn == "call":
                        csym = _call_sym_name(st)
                        if csym is not None:
                            buf.append(OP_CALL_SYM)
                            syms.write(buf, csym)
                            i += 1
                            continue

                    elif mn == "jmp":
                        delta = _branch_delta(st, i, unique_labels)
                        if delta is not None:
                            buf.append(OP_JMP_DELTA)
                            _write_svarint(buf, delta)
                            i += 1
                            continue

                    elif mn in REL_BRANCH_TO_ID:
                        delta = _branch_delta(st, i, unique_labels)
                        if delta is not None:
                            buf.append(OP_JCC_DELTA)
                            buf.append(REL_BRANCH_TO_ID[mn])
                            _write_svarint(buf, delta)
                            i += 1
                            continue

                elif nops == 2:
                    op0, op1 = ops[0], ops[1]
                    r0 = _reg3(op0)
                    r1 = _reg3(op1)

                    if mn == "xorl" and r0 is not None and r0 == r1:
                        buf.append(OP_ZERO_REG_BASE + r0)
                        idioms_fused += 1
                        i += 1
                        continue

                    if mn == "movl":
                        if r0 is not None and r1 is not None and r0 != r1:
                            buf.append(OP_MOV_RR_BASE + ((r0 << 3) | r1))
                            i += 1
                            continue
                        iint_m = _imm_int(op0)
                        msym_dst = _mem_sym(op1)
                        if iint_m is not None and msym_dst is not None:
                            buf.append(OP_MOV_IMM_SYM)
                            syms.write(buf, msym_dst)
                            _write_svarint(buf, iint_m)
                            i += 1
                            continue
                        if r1 is not None:
                            iint = _imm_int(op0)
                            if iint is not None:
                                if iint == 0:
                                    buf.append(OP_MOV_0_REG_BASE + r1)
                                elif iint == 1:
                                    buf.append(OP_MOV_1_REG_BASE + r1)
                                else:
                                    buf.append(OP_MOV_IMM_REG_BASE + r1)
                                    _write_svarint(buf, iint)
                                i += 1
                                continue
                            isym = _imm_sym(op0)
                            if isym is not None:
                                buf.append(OP_MOV_IMMSYM_REG_BASE + r1)
                                syms.write(buf, isym)
                                i += 1
                                continue
                            msym = _mem_sym(op0)
                            if msym is not None:
                                buf.append(OP_MOV_SYM_REG_BASE + r1)
                                syms.write(buf, msym)
                                i += 1
                                continue
                            ebp_w = _ebp_swords(op0)
                            if ebp_w is not None:
                                buf.append(OP_MOV_EBP_LOAD_BASE + r1)
                                _write_svarint(buf, ebp_w)
                                i += 1
                                continue
                            esp_w = _esp_uwords(op0)
                            if esp_w is not None:
                                buf.append(OP_MOV_ESP_LOAD_BASE + r1)
                                _write_uvarint(buf, esp_w)
                                i += 1
                                continue

                        if r0 is not None:
                            msym1 = _mem_sym(op1)
                            if msym1 is not None:
                                buf.append(OP_MOV_REG_SYM_BASE + r0)
                                syms.write(buf, msym1)
                                i += 1
                                continue
                            ebp_w1 = _ebp_swords(op1)
                            if ebp_w1 is not None:
                                buf.append(OP_MOV_EBP_STORE_BASE + r0)
                                _write_svarint(buf, ebp_w1)
                                i += 1
                                continue
                            esp_w1 = _esp_uwords(op1)
                            if esp_w1 is not None:
                                buf.append(OP_MOV_ESP_STORE_BASE + r0)
                                _write_uvarint(buf, esp_w1)
                                i += 1
                                continue

                    # Stack pointer word adjustments: addl/subl $(k*4), %esp (k > 0)
                    if mn in ("addl", "subl") and r1 == 4:  # esp
                        iint = _imm_int(op0)
                        if iint is not None and iint > 0 and (iint % 4 == 0):
                            swords = (iint // 4) if mn == "addl" else -(iint // 4)
                            buf.append(OP_ADD_SP_WORDS)
                            _write_svarint(buf, swords)
                            i += 1
                            continue

                    if mn == "addl" and r1 is not None:
                        iint = _imm_int(op0)
                        if iint is not None:
                            buf.append(OP_ADD_IMM_REG_BASE + r1)
                            _write_svarint(buf, iint)
                            i += 1
                            continue

                    if mn == "subl" and r1 is not None:
                        iint = _imm_int(op0)
                        if iint is not None:
                            buf.append(OP_SUB_IMM_REG_BASE + r1)
                            _write_svarint(buf, iint)
                            i += 1
                            continue

                    if mn == "cmpl" and r1 is not None:
                        iint = _imm_int(op0)
                        if iint is not None:
                            buf.append(OP_CMP_IMM_REG_BASE + r1)
                            _write_svarint(buf, iint)
                            i += 1
                            continue

                    if mn in ALU_RR_TO_ID and r0 is not None and r1 is not None:
                        alu_id = ALU_RR_TO_ID[mn]
                        buf.append(OP_ALU_RR)
                        buf.append((alu_id << 6) | (r0 << 3) | r1)
                        i += 1
                        continue

                    if mn in SHIFT32_TO_ID and r1 is not None:
                        sh_id = SHIFT32_TO_ID[mn]
                        if _imm_int(op0) == 1:
                            buf.append(OP_SHIFT_1_REG)
                            buf.append((sh_id << 3) | r1)
                            i += 1
                            continue
                        if isinstance(op0, RegOp) and op0.name == "cl":
                            buf.append(OP_SHIFT_CL_REG)
                            buf.append((sh_id << 3) | r1)
                            i += 1
                            continue

                    if r0 is not None and r1 is not None:
                        buf.append(OP_INSN_2OP_RR)
                        _write_mnemonic(buf, mn)
                        buf.append((r0 << 3) | r1)
                        i += 1
                        continue

                    if (
                        isinstance(op0, RegOp)
                        and op0.name in XMM_TO_ID
                        and isinstance(op1, RegOp)
                        and op1.name in XMM_TO_ID
                    ):
                        buf.append(OP_INSN_2OP_XMM_RR)
                        _write_mnemonic(buf, mn)
                        buf.append((XMM_TO_ID[op0.name] << 3) | XMM_TO_ID[op1.name])
                        i += 1
                        continue

                    iint_any = _imm_int(op0)
                    if iint_any is not None and isinstance(op1, RegOp) and op1.name in ALL_REG_TO_ID:
                        buf.append(OP_INSN_2OP_IMM_REG)
                        _write_mnemonic(buf, mn)
                        buf.append(ALL_REG_TO_ID[op1.name])
                        _write_svarint(buf, iint_any)
                        i += 1
                        continue

                # General prefix-free Instruction fallback
                if nops == 0:
                    buf.append(OP_INSN_0OP)
                    _write_mnemonic(buf, mn)
                elif nops == 1:
                    buf.append(OP_INSN_1OP)
                    _write_mnemonic(buf, mn)
                    _write_operand(buf, ops[0], syms)
                elif nops == 2:
                    buf.append(OP_INSN_2OP)
                    _write_mnemonic(buf, mn)
                    _write_operand(buf, ops[0], syms)
                    _write_operand(buf, ops[1], syms)
                else:
                    buf.append(OP_INSN_VAR)
                    _write_mnemonic(buf, mn)
                    buf.append(0x00)  # no prefixes
                    _write_uvarint(buf, nops)
                    for op in ops:
                        _write_operand(buf, op, syms)
                i += 1
                continue

            # General Instruction WITH prefixes fallback
            buf.append(OP_INSN_VAR)
            _write_mnemonic(buf, st.mnemonic)
            _write_uvarint(buf, len(st.prefixes))
            for pfx in st.prefixes:
                pid = PREFIX_TO_ID.get(pfx)
                if pid is not None:
                    buf.append(pid)
                else:
                    buf.append(0xFF)
                    _write_raw_str(buf, pfx)
            _write_uvarint(buf, len(st.operands))
            for op in st.operands:
                _write_operand(buf, op, syms)
            i += 1
            continue

        # ------------------------------------------------------------------
        # D. Single Directive Micro-Opcodes & General Directive Fallbacks
        # ------------------------------------------------------------------
        micro_ops += 1

        if isinstance(st, SectionDir):
            if st.name == ".text" and st.raw in ("", ".text"):
                buf.append(OP_SEC_TEXT)
            elif st.name == ".data" and st.raw in ("", ".data"):
                buf.append(OP_SEC_DATA)
            elif st.name == ".bss" and st.raw in ("", ".bss"):
                buf.append(OP_SEC_BSS)
            elif st.name == ".rodata" and st.raw in ("", ".section .rodata"):
                buf.append(OP_SEC_RODATA)
            else:
                buf.append(OP_DIR_SYM_MISC)
                buf.append(0x20)
                _write_raw_str(buf, st.name)
                _write_raw_str(buf, st.raw)
            i += 1
            continue

        if isinstance(st, LabelDef):
            buf.append(OP_LABEL_DEF)
            syms.write(buf, st.name)
            i += 1
            continue

        if isinstance(st, GlobalDir):
            if st.directive == ".globl":
                buf.append(OP_GLOBL_SYM)
                syms.write(buf, st.symbol)
            else:
                buf.append(OP_DIR_SYM_MISC)
                buf.append(0x00)  # subtag 0 = GlobalDir
                _write_raw_str(buf, st.directive)
                syms.write(buf, st.symbol)
            i += 1
            continue

        if isinstance(st, EquDir):
            if st.syntax == ".equ":
                buf.append(OP_EQU_CONST)
                syms.write(buf, st.name)
                _write_expr(buf, st.expr, syms)
            else:
                buf.append(OP_DIR_SYM_MISC)
                if st.syntax == "=":
                    buf.append(0x01)
                elif st.syntax == ".set":
                    buf.append(0x02)
                else:
                    buf.append(0x03)
                    _write_raw_str(buf, st.syntax)
                syms.write(buf, st.name)
                _write_expr(buf, st.expr, syms)
            i += 1
            continue

        if isinstance(st, VisibilityDir):
            buf.append(OP_DIR_SYM_MISC)
            vid = VISIBILITY_TO_ID.get(st.directive)
            if vid is not None:
                buf.append(0x10 + vid)
            else:
                buf.append(0x1F)
                _write_raw_str(buf, st.directive)
            _write_uvarint(buf, len(st.args))
            for arg in st.args:
                syms.write(buf, arg)
            i += 1
            continue

        if isinstance(st, DataDir):
            if st.directive == ".long" and st.items and all(isinstance(x, IntLit) for x in st.items):
                buf.append(OP_DATA_LONGS)
                _write_uvarint(buf, len(st.items))
                for item in st.items:
                    assert isinstance(item, IntLit)
                    _write_svarint(buf, item.value)
                i += 1
                continue

            if (
                st.directive in INT_DATA_DIR_TO_ID
                and 1 <= len(st.items) <= 63
                and all(isinstance(x, IntLit) for x in st.items)
            ):
                buf.append(OP_DATA_INTS)
                buf.append((INT_DATA_DIR_TO_ID[st.directive] << 6) | len(st.items))
                for item in st.items:
                    assert isinstance(item, IntLit)
                    _write_svarint(buf, item.value)
                i += 1
                continue

            buf.append(OP_DIR_DATA_GEN)
            did = DATA_DIR_TO_ID.get(st.directive)
            if did is not None:
                buf.append(did)
            else:
                buf.append(0xFF)
                _write_raw_str(buf, st.directive)
            _write_uvarint(buf, len(st.items))
            for item in st.items:
                if isinstance(item, bytes):
                    buf.append(0x01)
                    _write_bytes_blob(buf, item)
                else:
                    buf.append(0x00)
                    _write_expr(buf, item, syms)
            i += 1
            continue

        if isinstance(st, (SpaceDir, AlignDir)):
            buf.append(OP_DIR_SPACE_ALIGN)
            is_align = 1 if isinstance(st, AlignDir) else 0
            main_expr = st.align if isinstance(st, AlignDir) else st.size
            has_fill = 1 if st.fill is not None else 0
            said = SPACE_ALIGN_TO_ID.get(st.directive)
            if said is not None:
                # bits 0..2: said (0..5), bit 3: is_align, bit 4: has_fill
                buf.append(said | (is_align << 3) | (has_fill << 4))
            else:
                buf.append(0x80 | (is_align << 3) | (has_fill << 4))
                _write_raw_str(buf, st.directive)
            _write_expr(buf, main_expr, syms)
            if st.fill is not None:
                _write_expr(buf, st.fill, syms)
            i += 1
            continue

        raise TypeError(f"Unsupported Statement node in MicroISA encoder: {st!r}")

    return MicroEncodeResult(
        micro_bytes=bytes(buf),
        idioms_fused=idioms_fused,
        custom_symbols=tuple(custom_symbols),
        micro_op_count=micro_ops,
    )


# ============================================================================
# 7. Layer-1 MicroISA Decoder & Human-Readable Disassembler
# ============================================================================


@dataclass
class _DeferredBranchTarget(Operand):
    """Internal placeholder resolved after Pass 1 of MicroISA decoding."""

    target_stmt_idx: int


def _fmt_expr_short(expr: Expr) -> str:
    if isinstance(expr, IntLit):
        return str(expr.value)
    if isinstance(expr, FloatLit):
        return expr.raw
    if isinstance(expr, SymRef):
        return expr.name
    if isinstance(expr, UnaryOp):
        return f"({expr.op}{_fmt_expr_short(expr.operand)})"
    if isinstance(expr, BinOp):
        return f"({_fmt_expr_short(expr.left)} {expr.op} {_fmt_expr_short(expr.right)})"
    return repr(expr)


def _fmt_op_short(op: Operand) -> str:
    if isinstance(op, RegOp):
        return f"%{op.name}"
    if isinstance(op, ImmOp):
        return f"${_fmt_expr_short(op.expr)}"
    if isinstance(op, LabelTargetOp):
        return _fmt_expr_short(op.expr)
    if isinstance(op, _DeferredBranchTarget):
        return f"@stmt[{op.target_stmt_idx}]"
    if isinstance(op, IndirectOp):
        return f"*{_fmt_op_short(op.target)}"
    if isinstance(op, MemOp):
        seg = f"%{op.seg}:" if op.seg else ""
        disp = _fmt_expr_short(op.disp) if op.disp is not None else ""
        if op.base is None and op.index is None:
            return f"{seg}{disp}"
        b = f"%{op.base}" if op.base else ""
        if op.index is None:
            return f"{seg}{disp}({b})"
        idx = f"%{op.index}"
        if op.scale == 1:
            return f"{seg}{disp}({b},{idx})"
        return f"{seg}{disp}({b},{idx},{op.scale})"
    return repr(op)


def _decode_stream(
    micro_bytes: bytes, build_disasm: bool = False
) -> tuple[Program, list[tuple[int, str, list[int]]]]:
    """Shared deterministic core for `decode_micro_isa` and `disassemble_micro_isa`."""
    view = memoryview(micro_bytes)
    n = len(view)
    custom_symbols, pos = _decode_custom_symtab(view, 0)
    syms = _SymCodec(custom_symbols)

    stmts: list[Statement] = []
    # (byte_offset, text_template, deferred_target_stmt_indices)
    trace: list[tuple[int, str, list[int]]] = []

    while pos < n:
        op_off = pos
        op = view[pos]
        pos += 1
        cur_idx = len(stmts)

        # 0x00..0x3F: 8 diagonal domain micro-opcodes + 56 off-diagonal MOV_RR
        if op in _DIAGONAL_MOV_OPS:
            if op == OP_INSN_0OP:
                mnem, pos = _read_mnemonic(view, pos)
                stmts.append(Instruction(mnem, []))
                if build_disasm:
                    trace.append((op_off, f"INSN_0OP        {mnem}", []))
            elif op == OP_INSN_2OP_RR:
                mnem, pos = _read_mnemonic(view, pos)
                rb = view[pos]
                pos += 1
                r0 = REG32_NAMES[(rb >> 3) & 0x07]
                r1 = REG32_NAMES[rb & 0x07]
                stmts.append(Instruction(mnem, [RegOp(r0), RegOp(r1)]))
                if build_disasm:
                    trace.append((op_off, f"INSN_2OP_RR     {mnem} %{r0}, %{r1}", []))
            elif op == OP_INSN_2OP_XMM_RR:
                mnem, pos = _read_mnemonic(view, pos)
                xb = view[pos]
                pos += 1
                x0 = XMM_NAMES[(xb >> 3) & 0x07]
                x1 = XMM_NAMES[xb & 0x07]
                stmts.append(Instruction(mnem, [RegOp(x0), RegOp(x1)]))
                if build_disasm:
                    trace.append((op_off, f"INSN_XMM_RR     {mnem} %{x0}, %{x1}", []))
            elif op == OP_INSN_2OP_IMM_REG:
                mnem, pos = _read_mnemonic(view, pos)
                rname, pos = _read_reg(view, pos)
                val, pos = _read_svarint(view, pos)
                stmts.append(Instruction(mnem, [ImmOp(IntLit(val)), RegOp(rname)]))
                if build_disasm:
                    trace.append((op_off, f"INSN_IMM_REG    {mnem} ${val}, %{rname}", []))
            elif op == OP_SHIFT_1_REG:
                sb = view[pos]
                pos += 1
                mnem = SHIFT32_MNEMONICS[(sb >> 3) & 0x07]
                reg = REG32_NAMES[sb & 0x07]
                stmts.append(Instruction(mnem, [ImmOp(IntLit(1)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"SHIFT_1_REG     {mnem} $1, %{reg}", []))
            elif op == OP_SHIFT_CL_REG:
                sb = view[pos]
                pos += 1
                mnem = SHIFT32_MNEMONICS[(sb >> 3) & 0x07]
                reg = REG32_NAMES[sb & 0x07]
                stmts.append(Instruction(mnem, [RegOp("cl"), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"SHIFT_CL_REG    {mnem} %cl, %{reg}", []))
            elif op == OP_MOV_IMM_SYM:
                sname, pos = syms.read(view, pos)
                val, pos = _read_svarint(view, pos)
                stmts.append(Instruction("movl", [ImmOp(IntLit(val)), MemOp(disp=SymRef(sname))]))
                if build_disasm:
                    trace.append((op_off, f"MOV_IMM_SYM     ${val}, {sname}", []))
            elif op == OP_DATA_INTS:
                hdr_b = view[pos]
                pos += 1
                directive = INT_DATA_DIRS[(hdr_b >> 6) & 0x03]
                cnt = hdr_b & 0x3F
                vals_i: list[Expr | bytes] = []
                for _ in range(cnt):
                    v, pos = _read_svarint(view, pos)
                    vals_i.append(IntLit(v))
                stmts.append(DataDir(directive, vals_i))
                if build_disasm:
                    joined_i = ", ".join(str(x.value) for x in vals_i if isinstance(x, IntLit))
                    trace.append((op_off, f"DATA_INTS       {directive} {joined_i}", []))
            continue

        if op < 0x40:
            src = REG32_NAMES[(op >> 3) & 0x07]
            dst = REG32_NAMES[op & 0x07]
            stmts.append(Instruction("movl", [RegOp(src), RegOp(dst)]))
            if build_disasm:
                trace.append((op_off, f"MOV_RR          %{src}, %{dst}", []))
            continue

        # 0x40..0xCF: 8-way register-embedded opcodes
        if op < 0xD0:
            reg = REG32_NAMES[op & 0x07]
            grp = op & 0xF8

            if grp == OP_PUSH_REG_BASE:
                stmts.append(Instruction("pushl", [RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"PUSH_REG        %{reg}", []))
            elif grp == OP_POP_REG_BASE:
                stmts.append(Instruction("popl", [RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"POP_REG         %{reg}", []))
            elif grp == OP_ZERO_REG_BASE:
                stmts.append(Instruction("xorl", [RegOp(reg), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"ZERO_REG        %{reg}", []))
            elif grp == OP_INC_REG_BASE:
                stmts.append(Instruction("incl", [RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"INC_REG         %{reg}", []))
            elif grp == OP_DEC_REG_BASE:
                stmts.append(Instruction("decl", [RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"DEC_REG         %{reg}", []))
            elif grp == OP_MOV_IMM_REG_BASE:
                val, pos = _read_svarint(view, pos)
                stmts.append(Instruction("movl", [ImmOp(IntLit(val)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"MOV_IMM_REG     ${val}, %{reg}", []))
            elif grp == OP_MOV_1_REG_BASE:
                stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"MOV_1_REG       %{reg}", []))
            elif grp == OP_MOV_0_REG_BASE:
                stmts.append(Instruction("movl", [ImmOp(IntLit(0)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"MOV_0_REG       %{reg}", []))
            elif grp == OP_MOV_IMMSYM_REG_BASE:
                sname, pos = syms.read(view, pos)
                stmts.append(Instruction("movl", [ImmOp(SymRef(sname)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"MOV_IMMSYM_REG  ${sname}, %{reg}", []))
            elif grp == OP_MOV_SYM_REG_BASE:
                sname, pos = syms.read(view, pos)
                stmts.append(Instruction("movl", [MemOp(disp=SymRef(sname)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"MOV_SYM_REG     {sname}, %{reg}", []))
            elif grp == OP_MOV_REG_SYM_BASE:
                sname, pos = syms.read(view, pos)
                stmts.append(Instruction("movl", [RegOp(reg), MemOp(disp=SymRef(sname))]))
                if build_disasm:
                    trace.append((op_off, f"MOV_REG_SYM     %{reg}, {sname}", []))
            elif grp == OP_MOV_EBP_LOAD_BASE:
                sw, pos = _read_svarint(view, pos)
                disp = None if sw == 0 else IntLit(sw * 4)
                stmts.append(Instruction("movl", [MemOp(disp=disp, base="ebp"), RegOp(reg)]))
                if build_disasm:
                    off_s = "" if sw == 0 else str(sw * 4)
                    trace.append((op_off, f"MOV_EBP_LOAD    {off_s}(%ebp), %{reg}", []))
            elif grp == OP_MOV_EBP_STORE_BASE:
                sw, pos = _read_svarint(view, pos)
                disp = None if sw == 0 else IntLit(sw * 4)
                stmts.append(Instruction("movl", [RegOp(reg), MemOp(disp=disp, base="ebp")]))
                if build_disasm:
                    off_s = "" if sw == 0 else str(sw * 4)
                    trace.append((op_off, f"MOV_EBP_STORE   %{reg}, {off_s}(%ebp)", []))
            elif grp == OP_MOV_ESP_LOAD_BASE:
                uw, pos = _read_uvarint(view, pos)
                disp = None if uw == 0 else IntLit(uw * 4)
                stmts.append(Instruction("movl", [MemOp(disp=disp, base="esp"), RegOp(reg)]))
                if build_disasm:
                    off_s = "" if uw == 0 else str(uw * 4)
                    trace.append((op_off, f"MOV_ESP_LOAD    {off_s}(%esp), %{reg}", []))
            elif grp == OP_MOV_ESP_STORE_BASE:
                uw, pos = _read_uvarint(view, pos)
                disp = None if uw == 0 else IntLit(uw * 4)
                stmts.append(Instruction("movl", [RegOp(reg), MemOp(disp=disp, base="esp")]))
                if build_disasm:
                    off_s = "" if uw == 0 else str(uw * 4)
                    trace.append((op_off, f"MOV_ESP_STORE   %{reg}, {off_s}(%esp)", []))
            elif grp == OP_ADD_IMM_REG_BASE:
                val, pos = _read_svarint(view, pos)
                stmts.append(Instruction("addl", [ImmOp(IntLit(val)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"ADD_IMM_REG     ${val}, %{reg}", []))
            elif grp == OP_SUB_IMM_REG_BASE:
                val, pos = _read_svarint(view, pos)
                stmts.append(Instruction("subl", [ImmOp(IntLit(val)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"SUB_IMM_REG     ${val}, %{reg}", []))
            elif grp == OP_CMP_IMM_REG_BASE:
                val, pos = _read_svarint(view, pos)
                stmts.append(Instruction("cmpl", [ImmOp(IntLit(val)), RegOp(reg)]))
                if build_disasm:
                    trace.append((op_off, f"CMP_IMM_REG     ${val}, %{reg}", []))
            continue

        # Macro-Op Idioms (0xD0..0xE5)
        if op == OP_PROLOGUE_FRAME:
            stmts.append(Instruction("pushl", [RegOp("ebp")]))
            stmts.append(Instruction("movl", [RegOp("esp"), RegOp("ebp")]))
            if build_disasm:
                trace.append((op_off, "PROLOGUE_FRAME                  ; pushl %ebp; movl %esp, %ebp", []))
        elif op == OP_PROLOGUE_CALLEE:
            stmts.append(Instruction("pushl", [RegOp("ebx")]))
            stmts.append(Instruction("pushl", [RegOp("esi")]))
            stmts.append(Instruction("pushl", [RegOp("edi")]))
            if build_disasm:
                trace.append((op_off, "PROLOGUE_CALLEE                 ; pushl %ebx/%esi/%edi", []))
        elif op == OP_EPILOGUE_LEAVE_RET:
            stmts.append(Instruction("leave", []))
            stmts.append(Instruction("ret", []))
            if build_disasm:
                trace.append((op_off, "EPILOGUE_LEAVE_RET              ; leave; ret", []))
        elif op == OP_EPILOGUE_ZERO_LEAVE_RET:
            stmts.append(Instruction("xorl", [RegOp("eax"), RegOp("eax")]))
            stmts.append(Instruction("leave", []))
            stmts.append(Instruction("ret", []))
            if build_disasm:
                trace.append((op_off, "EPILOGUE_ZERO_LEAVE_RET         ; xorl %eax,%eax; leave; ret", []))
        elif op == OP_EPILOGUE_ZERO_RET:
            stmts.append(Instruction("xorl", [RegOp("eax"), RegOp("eax")]))
            stmts.append(Instruction("ret", []))
            if build_disasm:
                trace.append((op_off, "EPILOGUE_ZERO_RET               ; xorl %eax,%eax; ret", []))
        elif op == OP_EPILOGUE_CALLEE_RET:
            stmts.append(Instruction("popl", [RegOp("edi")]))
            stmts.append(Instruction("popl", [RegOp("esi")]))
            stmts.append(Instruction("popl", [RegOp("ebx")]))
            stmts.append(Instruction("ret", []))
            if build_disasm:
                trace.append((op_off, "EPILOGUE_CALLEE_RET             ; popl %edi/%esi/%ebx; ret", []))
        elif op == OP_SYSCALL_EXIT0:
            stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("eax")]))
            stmts.append(Instruction("xorl", [RegOp("ebx"), RegOp("ebx")]))
            stmts.append(Instruction("int", [ImmOp(IntLit(0x80))]))
            if build_disasm:
                trace.append((op_off, "SYSCALL_EXIT0                   ; movl $1,%eax; xorl %ebx,%ebx; int $0x80", []))
        elif op == OP_SYSCALL_EXIT_IMM0:
            stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("eax")]))
            stmts.append(Instruction("movl", [ImmOp(IntLit(0)), RegOp("ebx")]))
            stmts.append(Instruction("int", [ImmOp(IntLit(0x80))]))
            if build_disasm:
                trace.append((op_off, "SYSCALL_EXIT_IMM0               ; movl $1,%eax; movl $0,%ebx; int $0x80", []))
        elif op == OP_SYSCALL_WRITE_STDOUT:
            stmts.append(Instruction("movl", [ImmOp(IntLit(4)), RegOp("eax")]))
            stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("ebx")]))
            if build_disasm:
                trace.append((op_off, "SYSCALL_WRITE_STDOUT            ; movl $4,%eax; movl $1,%ebx", []))
        elif op == OP_CALL_CLEANUP:
            callee, pos = syms.read(view, pos)
            words, pos = _read_uvarint(view, pos)
            stmts.append(Instruction("call", [LabelTargetOp(SymRef(callee))]))
            stmts.append(Instruction("addl", [ImmOp(IntLit(words * 4)), RegOp("esp")]))
            if build_disasm:
                trace.append((op_off, f"CALL_CLEANUP    {callee}, words={words} (+{words * 4} %esp)", []))
        elif op == OP_PUSH_FMT_PRINTF_CLEANUP:
            fmt_sym, pos = syms.read(view, pos)
            words, pos = _read_uvarint(view, pos)
            stmts.append(Instruction("pushl", [ImmOp(SymRef(fmt_sym))]))
            stmts.append(Instruction("call", [LabelTargetOp(SymRef("printf"))]))
            stmts.append(Instruction("addl", [ImmOp(IntLit(words * 4)), RegOp("esp")]))
            if build_disasm:
                trace.append((op_off, f"PRINTF_CLEANUP  ${fmt_sym}, words={words}", []))
        elif op == OP_PUSH2_SCANF_CLEANUP:
            var_sym, pos = syms.read(view, pos)
            fmt_sym, pos = _read_uvarint_or_sym(syms, view, pos)
            words, pos = _read_uvarint(view, pos)
            stmts.append(Instruction("pushl", [ImmOp(SymRef(var_sym))]))
            stmts.append(Instruction("pushl", [ImmOp(SymRef(fmt_sym))]))
            stmts.append(Instruction("call", [LabelTargetOp(SymRef("scanf"))]))
            stmts.append(Instruction("addl", [ImmOp(IntLit(words * 4)), RegOp("esp")]))
            if build_disasm:
                trace.append((op_off, f"SCANF_CLEANUP   ${var_sym}, ${fmt_sym}, words={words}", []))
        elif op == OP_TEST_SELF_JCC:
            packed = view[pos]
            pos += 1
            cc_name = JCC_SPELLINGS[(packed >> 3) & 0x1F]
            reg = REG32_NAMES[packed & 0x07]
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction("testl", [RegOp(reg), RegOp(reg)]))
            stmts.append(Instruction(cc_name, [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append((op_off, f"TEST_SELF_JCC   %{reg}, {cc_name} {{0}} (delta={delta:+d})", [t_idx]))
        elif op == OP_DEC_JNZ:
            packed = view[pos]
            pos += 1
            cc_name = "jne" if (packed & 0x08) else "jnz"
            reg = REG32_NAMES[packed & 0x07]
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction("decl", [RegOp(reg)]))
            stmts.append(Instruction(cc_name, [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append((op_off, f"DEC_JNZ         %{reg}, {cc_name} {{0}} (delta={delta:+d})", [t_idx]))
        elif op == OP_CMP_IMM_REG_JCC:
            packed = view[pos]
            pos += 1
            cc_name = JCC_SPELLINGS[(packed >> 3) & 0x1F]
            reg = REG32_NAMES[packed & 0x07]
            imm_val, pos = _read_svarint(view, pos)
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction("cmpl", [ImmOp(IntLit(imm_val)), RegOp(reg)]))
            stmts.append(Instruction(cc_name, [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append((op_off, f"CMP_IMM_JCC     ${imm_val}, %{reg}, {cc_name} {{0}} (delta={delta:+d})", [t_idx]))
        elif op == OP_CMP_RR_JCC:
            cc_name = JCC_SPELLINGS[view[pos]]
            regs_b = view[pos + 1]
            pos += 2
            r0 = REG32_NAMES[(regs_b >> 3) & 0x07]
            r1 = REG32_NAMES[regs_b & 0x07]
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction("cmpl", [RegOp(r0), RegOp(r1)]))
            stmts.append(Instruction(cc_name, [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append((op_off, f"CMP_RR_JCC      %{r0}, %{r1}, {cc_name} {{0}} (delta={delta:+d})", [t_idx]))
        elif op == OP_CMP_JCC:
            cc_name = JCC_SPELLINGS[view[pos]]
            pos += 1
            op1, pos = _read_operand(view, pos, syms)
            op2, pos = _read_operand(view, pos, syms)
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction("cmpl", [op1, op2]))
            stmts.append(Instruction(cc_name, [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append(
                    (
                        op_off,
                        f"CMP_JCC         {_fmt_op_short(op1)}, {_fmt_op_short(op2)}, {cc_name} {{0}} (delta={delta:+d})",
                        [t_idx],
                    )
                )
        elif op == OP_TEXT_GLOBL_MAIN:
            stmts.append(SectionDir(".text", ".text"))
            stmts.append(GlobalDir("main", ".globl"))
            stmts.append(LabelDef("main"))
            if build_disasm:
                trace.append((op_off, "TEXT_GLOBL_MAIN                 ; .text / .globl main / main:", []))
        elif op == OP_TEXT_GLOBL_MAIN_FRAME:
            stmts.append(SectionDir(".text", ".text"))
            stmts.append(GlobalDir("main", ".globl"))
            stmts.append(LabelDef("main"))
            stmts.append(Instruction("pushl", [RegOp("ebp")]))
            stmts.append(Instruction("movl", [RegOp("esp"), RegOp("ebp")]))
            if build_disasm:
                trace.append((op_off, "TEXT_GLOBL_MAIN_FRAME           ; .text / .globl main / main: + frame", []))
        elif op == OP_LABEL_ASCIZ:
            sname, pos = syms.read(view, pos)
            blob, pos = _read_bytes_blob(view, pos)
            stmts.append(LabelDef(sname))
            stmts.append(DataDir(".asciz", [blob]))
            if build_disasm:
                preview = blob.decode("utf-8", errors="replace").encode("unicode_escape").decode("ascii")
                trace.append((op_off, f'LABEL_ASCIZ     {sname}: "{preview}"', []))
        elif op == OP_LABEL_LONG1:
            sname, pos = syms.read(view, pos)
            val, pos = _read_svarint(view, pos)
            stmts.append(LabelDef(sname))
            stmts.append(DataDir(".long", [IntLit(val)]))
            if build_disasm:
                trace.append((op_off, f"LABEL_LONG1     {sname}: .long {val}", []))
        elif op == OP_LABEL_SPACE:
            sname, pos = syms.read(view, pos)
            sz, pos = _read_uvarint(view, pos)
            stmts.append(LabelDef(sname))
            stmts.append(SpaceDir(".space", IntLit(sz), None))
            if build_disasm:
                trace.append((op_off, f"LABEL_SPACE     {sname}: .space {sz}", []))

        # High-frequency single micro-opcodes (0xE6..0xF9)
        elif op == OP_ADD_SP_WORDS:
            swords, pos = _read_svarint(view, pos)
            if swords >= 0:
                stmts.append(Instruction("addl", [ImmOp(IntLit(swords * 4)), RegOp("esp")]))
            else:
                stmts.append(Instruction("subl", [ImmOp(IntLit((-swords) * 4)), RegOp("esp")]))
            if build_disasm:
                trace.append((op_off, f"ADD_SP_WORDS    {swords:+d} ({swords * 4:+d}B %esp)", []))
        elif op == OP_PUSH_IMM_SYM:
            sname, pos = syms.read(view, pos)
            stmts.append(Instruction("pushl", [ImmOp(SymRef(sname))]))
            if build_disasm:
                trace.append((op_off, f"PUSH_IMM_SYM    ${sname}", []))
        elif op == OP_PUSH_MEM_SYM:
            sname, pos = syms.read(view, pos)
            stmts.append(Instruction("pushl", [MemOp(disp=SymRef(sname))]))
            if build_disasm:
                trace.append((op_off, f"PUSH_MEM_SYM    {sname}", []))
        elif op == OP_PUSH_IMM_INT:
            val, pos = _read_svarint(view, pos)
            stmts.append(Instruction("pushl", [ImmOp(IntLit(val))]))
            if build_disasm:
                trace.append((op_off, f"PUSH_IMM_INT    ${val}", []))
        elif op == OP_CALL_SYM:
            sname, pos = syms.read(view, pos)
            stmts.append(Instruction("call", [LabelTargetOp(SymRef(sname))]))
            if build_disasm:
                trace.append((op_off, f"CALL_SYM        {sname}", []))
        elif op == OP_JMP_DELTA:
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction("jmp", [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append((op_off, f"JMP_DELTA       {{0}} (delta={delta:+d})", [t_idx]))
        elif op == OP_JCC_DELTA:
            br_id = view[pos]
            pos += 1
            mnem = REL_BRANCH_SPELLINGS[br_id]
            delta, pos = _read_svarint(view, pos)
            t_idx = cur_idx + delta
            stmts.append(Instruction(mnem, [_DeferredBranchTarget(t_idx)]))
            if build_disasm:
                trace.append((op_off, f"JCC_DELTA       {mnem} {{0}} (delta={delta:+d})", [t_idx]))
        elif op == OP_ALU_RR:
            packed = view[pos]
            pos += 1
            mnem = ALU_RR_MNEMONICS[(packed >> 6) & 0x03]
            r0 = REG32_NAMES[(packed >> 3) & 0x07]
            r1 = REG32_NAMES[packed & 0x07]
            stmts.append(Instruction(mnem, [RegOp(r0), RegOp(r1)]))
            if build_disasm:
                trace.append((op_off, f"ALU_RR          {mnem} %{r0}, %{r1}", []))
        elif op == OP_RET:
            stmts.append(Instruction("ret", []))
            if build_disasm:
                trace.append((op_off, "RET", []))
        elif op == OP_LEAVE:
            stmts.append(Instruction("leave", []))
            if build_disasm:
                trace.append((op_off, "LEAVE", []))
        elif op == OP_INT80:
            stmts.append(Instruction("int", [ImmOp(IntLit(0x80))]))
            if build_disasm:
                trace.append((op_off, "INT80                           ; int $0x80", []))
        elif op == OP_CLTD:
            stmts.append(Instruction("cltd", []))
            if build_disasm:
                trace.append((op_off, "CLTD", []))
        elif op == OP_SEC_TEXT:
            stmts.append(SectionDir(".text", ".text"))
            if build_disasm:
                trace.append((op_off, "SEC_TEXT                        ; .text", []))
        elif op == OP_SEC_DATA:
            stmts.append(SectionDir(".data", ".data"))
            if build_disasm:
                trace.append((op_off, "SEC_DATA                        ; .data", []))
        elif op == OP_SEC_BSS:
            stmts.append(SectionDir(".bss", ".bss"))
            if build_disasm:
                trace.append((op_off, "SEC_BSS                         ; .bss", []))
        elif op == OP_SEC_RODATA:
            stmts.append(SectionDir(".rodata", ".section .rodata"))
            if build_disasm:
                trace.append((op_off, "SEC_RODATA                      ; .section .rodata", []))
        elif op == OP_LABEL_DEF:
            sname, pos = syms.read(view, pos)
            stmts.append(LabelDef(sname))
            if build_disasm:
                trace.append((op_off, f"LABEL_DEF       {sname}:", []))
        elif op == OP_GLOBL_SYM:
            sname, pos = syms.read(view, pos)
            stmts.append(GlobalDir(sname, ".globl"))
            if build_disasm:
                trace.append((op_off, f"GLOBL_SYM       .globl {sname}", []))
        elif op == OP_EQU_CONST:
            sname, pos = syms.read(view, pos)
            expr, pos = _read_expr(view, pos, syms)
            stmts.append(EquDir(sname, expr, ".equ"))
            if build_disasm:
                trace.append((op_off, f"EQU_CONST       .equ {sname}, {_fmt_expr_short(expr)}", []))
        elif op == OP_DATA_LONGS:
            cnt, pos = _read_uvarint(view, pos)
            vals: list[Expr | bytes] = []
            for _ in range(cnt):
                v, pos = _read_svarint(view, pos)
                vals.append(IntLit(v))
            stmts.append(DataDir(".long", vals))
            if build_disasm:
                joined = ", ".join(str(x.value) for x in vals if isinstance(x, IntLit))
                trace.append((op_off, f"DATA_LONGS      .long {joined}", []))

        # General Lossless Fallbacks (0xFA..0xFF)
        elif op == OP_INSN_1OP:
            mnem, pos = _read_mnemonic(view, pos)
            o0, pos = _read_operand(view, pos, syms)
            stmts.append(Instruction(mnem, [o0]))
            if build_disasm:
                trace.append((op_off, f"INSN_1OP        {mnem} {_fmt_op_short(o0)}", []))
        elif op == OP_DIR_DATA_GEN:
            dtag = view[pos]
            pos += 1
            if dtag < len(DATA_DIRECTIVES):
                directive = DATA_DIRECTIVES[dtag]
            elif dtag == 0xFF:
                directive, pos = _read_raw_str(view, pos)
            else:
                raise ValueError(f"Invalid DataDir tag 0x{dtag:02x}")
            cnt, pos = _read_uvarint(view, pos)
            items: list[Expr | bytes] = []
            for _ in range(cnt):
                kind = view[pos]
                pos += 1
                if kind == 0x01:
                    b_item, pos = _read_bytes_blob(view, pos)
                    items.append(b_item)
                else:
                    e_item, pos = _read_expr(view, pos, syms)
                    items.append(e_item)
            stmts.append(DataDir(directive, items))
            if build_disasm:
                trace.append((op_off, f"DIR_DATA        {directive} ({cnt} item(s))", []))
        elif op == OP_DIR_SPACE_ALIGN:
            hdr = view[pos]
            pos += 1
            is_align = bool(hdr & 0x08)
            has_fill = bool(hdr & 0x10)
            if hdr & 0x80:
                directive, pos = _read_raw_str(view, pos)
            else:
                directive = SPACE_ALIGN_DIRECTIVES[hdr & 0x07]
            main_expr, pos = _read_expr(view, pos, syms)
            fill_expr: Expr | None = None
            if has_fill:
                fill_expr, pos = _read_expr(view, pos, syms)
            if is_align:
                stmts.append(AlignDir(directive, main_expr, fill_expr))
            else:
                stmts.append(SpaceDir(directive, main_expr, fill_expr))
            if build_disasm:
                trace.append((op_off, f"DIR_SPACE_ALIGN {directive} {_fmt_expr_short(main_expr)}", []))
        elif op == OP_DIR_SYM_MISC:
            sub = view[pos]
            pos += 1
            if sub == 0x00:
                directive, pos = _read_raw_str(view, pos)
                sname, pos = syms.read(view, pos)
                stmts.append(GlobalDir(sname, directive))
                if build_disasm:
                    trace.append((op_off, f"DIR_GLOBAL      {directive} {sname}", []))
            elif sub in (0x01, 0x02, 0x03):
                if sub == 0x01:
                    syntax = "="
                elif sub == 0x02:
                    syntax = ".set"
                else:
                    syntax, pos = _read_raw_str(view, pos)
                sname, pos = syms.read(view, pos)
                expr, pos = _read_expr(view, pos, syms)
                stmts.append(EquDir(sname, expr, syntax))
                if build_disasm:
                    trace.append((op_off, f"DIR_EQU         {sname} ({syntax}) {_fmt_expr_short(expr)}", []))
            elif 0x10 <= sub <= 0x1F:
                if sub == 0x1F:
                    directive, pos = _read_raw_str(view, pos)
                else:
                    directive = VISIBILITY_DIRECTIVES[sub - 0x10]
                acnt, pos = _read_uvarint(view, pos)
                args: list[str] = []
                for _ in range(acnt):
                    a, pos = syms.read(view, pos)
                    args.append(a)
                stmts.append(VisibilityDir(directive, args))
                if build_disasm:
                    trace.append((op_off, f"DIR_VISIBILITY  {directive} {', '.join(args)}", []))
            elif sub == 0x20:
                name, pos = _read_raw_str(view, pos)
                raw, pos = _read_raw_str(view, pos)
                stmts.append(SectionDir(name, raw))
                if build_disasm:
                    trace.append((op_off, f"DIR_SECTION     {raw or name}", []))
            else:
                raise ValueError(f"Invalid OP_DIR_SYM_MISC subtag 0x{sub:02x}")
        elif op == OP_INSN_2OP:
            mnem, pos = _read_mnemonic(view, pos)
            o0, pos = _read_operand(view, pos, syms)
            o1, pos = _read_operand(view, pos, syms)
            stmts.append(Instruction(mnem, [o0, o1]))
            if build_disasm:
                trace.append(
                    (op_off, f"INSN_2OP        {mnem} {_fmt_op_short(o0)}, {_fmt_op_short(o1)}", [])
                )
        elif op == OP_INSN_VAR:
            mnem, pos = _read_mnemonic(view, pos)
            pcnt, pos = _read_uvarint(view, pos)
            pfxs: list[str] = []
            for _ in range(pcnt):
                pb = view[pos]
                pos += 1
                if pb < len(PREFIX_NAMES):
                    pfxs.append(PREFIX_NAMES[pb])
                elif pb == 0xFF:
                    ps, pos = _read_raw_str(view, pos)
                    pfxs.append(ps)
                else:
                    raise ValueError(f"Invalid prefix id 0x{pb:02x}")
            ocnt, pos = _read_uvarint(view, pos)
            ops_list: list[Operand] = []
            for _ in range(ocnt):
                o, pos = _read_operand(view, pos, syms)
                ops_list.append(o)
            stmts.append(Instruction(mnem, ops_list, pfxs))
            if build_disasm:
                pfx_s = (" ".join(pfxs) + " ") if pfxs else ""
                ops_s = ", ".join(_fmt_op_short(o) for o in ops_list)
                trace.append((op_off, f"INSN_VAR        {pfx_s}{mnem} {ops_s}".rstrip(), []))
        else:
            raise ValueError(f"Unhandled MicroISA opcode 0x{op:02x}")

    # Pass 2: Resolve PC-relative statement deltas back to exact LabelDef symbol names
    for st in stmts:
        if isinstance(st, Instruction) and st.operands:
            for idx, op_item in enumerate(st.operands):
                if isinstance(op_item, _DeferredBranchTarget):
                    t_idx = op_item.target_stmt_idx
                    if not (0 <= t_idx < len(stmts)) or not isinstance(stmts[t_idx], LabelDef):
                        raise ValueError(
                            f"Invalid MicroISA branch target statement index {t_idx} "
                            f"(resolved to {stmts[t_idx]!r} instead of LabelDef)"
                        )
                    lbl_stmt = stmts[t_idx]
                    assert isinstance(lbl_stmt, LabelDef)
                    st.operands[idx] = LabelTargetOp(SymRef(lbl_stmt.name))

    return Program(statements=stmts), trace


def _read_uvarint_or_sym(
    syms: _SymCodec, data: bytes | memoryview, pos: int
) -> tuple[str, int]:
    return syms.read(data, pos)


def decode_micro_isa(micro_bytes: bytes) -> Program:
    """Decode raw Layer-1 X86C MicroISA bytecode losslessly back into a `Program` IR."""
    prog, _ = _decode_stream(micro_bytes, build_disasm=False)
    return prog


def disassemble_micro_isa(micro_bytes: bytes) -> str:
    """Render a human-readable disassembly of a Layer-1 X86C MicroISA bytecode stream."""
    view = memoryview(micro_bytes)
    custom_symbols, hdr_len = _decode_custom_symtab(view, 0)
    prog, trace = _decode_stream(micro_bytes, build_disasm=True)

    sym_preview = ", ".join(f'c{idx}="{s}"' for idx, s in enumerate(custom_symbols))
    lines: list[str] = [
        f"; X86C MicroISA v{MICRO_ISA_VERSION} — {len(micro_bytes)}B total "
        f"(symtab={hdr_len}B, code={len(micro_bytes) - hdr_len}B, "
        f"micro_ops={len(trace)}, x86_stmts={len(prog.statements)})",
        f"; Custom symbols ({len(custom_symbols)}): [{sym_preview}]",
    ]
    for off, tmpl, deferred_indices in trace:
        if deferred_indices:
            resolved_names = []
            for tidx in deferred_indices:
                st = prog.statements[tidx]
                resolved_names.append(st.name if isinstance(st, LabelDef) else f"stmt#{tidx}")
            text = tmpl.format(*resolved_names)
        else:
            text = tmpl
        lines.append(f"  {off:04x}: {text}")
    return "\n".join(lines) + "\n"


# ============================================================================
# 8. Canonical Machine-Code Normalization (X86C v2 Default Mode)
# ============================================================================
#
# Standard x86-32 machine code & ELF32 objects do not store local label names or
# `.equ`/`=` macro identifiers: local data/rodata/bss references become section-
# relative relocations (`STT_SECTION`), local `.text` branches become PC-relative
# displacements, and `.equ` expressions fold into immediates.
#
# `canonicalize_program(prog)` transforms any `Program` into a minimal canonical
# form that produces **100.0% byte-for-byte identical** standard machine code,
# `.bss` size, ELF32 relocations, and global/hidden/external symbol bindings
# under BOTH `src/encoder.py` and GNU `as --32`:
#   1. Preserves 100% of `.globl`, `.weak`, `.hidden`, `.type`, `.size`,
#      `.extern`, and undefined external symbols (e.g. `main`, `printf`, `scanf`)
#      verbatim.
#   2. Folds all single-definition `.equ`/`.set`/`=` constants and constant
#      expressions (including `.`-relative sizes like `lungime = . - s - 1` and
#      `N = (. - v) / 4`) via `_Assembler` convergence.
#   3. Canonicalizes equivalent instruction/directive/prefix aliases (`jz`->`je`,
#      `jnz`->`jne`, `sall`->`shll`, `.int`->`.long`, `.single`->`.float`, ...).
#   4. Drops unreferenced local labels & folded `.equ` directives, groups
#      statements into canonical section order (`.rodata`, `.data`, `.bss`,
#      `.text`), merges adjacent same-offset local labels, and coalesces
#      contiguous data/space directives.
#   5. Renames remaining referenced local labels sequentially to `L0, L1, ...`.

import re as _re
import struct as _struct

# Purely universal C / POSIX / libm external & entry symbols (zero sample-specific overfitting)
UNIVERSAL_LIBC_SYMS: tuple[str, ...] = (
    "main", "printf", "scanf", "puts", "putchar", "getchar", "fgets", "fputs",
    "fopen", "fclose", "fscanf", "fprintf", "fflush", "stdin", "stdout", "stderr",
    "exit", "_exit", "atoi", "atol", "strtol", "strtoul", "malloc", "calloc",
    "realloc", "free", "strlen", "strcmp", "strncmp", "strcpy", "strncpy", "strcat",
    "strchr", "strstr", "memcpy", "memmove", "memset", "memcmp", "qsort", "bsearch",
    "rand", "srand", "time", "clock", "abs", "labs", "sqrt", "sqrtf",
    "exp", "expf", "log", "logf", "log2", "log2f", "pow", "powf",
    "sin", "sinf", "cos", "cosf", "fabs", "fabsf", "floor", "ceil",
    "sprintf", "snprintf", "sscanf", "read", "write", "open", "close", "mmap",
)
UNIVERSAL_LIBC_TO_ID: dict[str, int] = {s: i for i, s in enumerate(UNIVERSAL_LIBC_SYMS)}

# Purely universal C printf/scanf format strings (zero Romanian / sample-specific phrases)
UNIVERSAL_C_FORMATS: tuple[bytes, ...] = (
    b"%u\n", b"%d\n", b"%ld", b"%ld\n", b"%lu\n", b"0x%08x\n", b"%lld", b"%llu\n",
    b"%d", b"%u", b"%ld %ld", b"%d %d\n", b"%d %d", b"%ld ", b"%d ", b"%s\n",
    b"%s", b"%c", b"%c\n", b"%f\n", b"%g\n", b"%lf\n", b"%lf", b"%f",
    b"%x\n", b"%lld\n", b"%lu", b"%d%c", b"%d %d %d\n", b" %ld", b"\n", b"",
)
UNIVERSAL_FMT_TO_ID: dict[bytes, int] = {b: i for i, b in enumerate(UNIVERSAL_C_FORMATS)}

CANON_JCC_16: tuple[str, ...] = (
    "je", "jne", "jb", "jae", "jbe", "ja", "jl", "jge",
    "jle", "jg", "js", "jns", "jo", "jno", "jp", "jnp",
)
CANON_JCC_TO_CC4: dict[str, int] = {m: i for i, m in enumerate(CANON_JCC_16)}

CANON_SETCC_16: tuple[str, ...] = (
    "sete", "setne", "setb", "setae", "setbe", "seta", "setl", "setge",
    "setle", "setg", "sets", "setns", "seto", "setno", "setp", "setnp",
)
CANON_SETCC_TO_CC4: dict[str, int] = {m: i for i, m in enumerate(CANON_SETCC_16)}

CANON_CMOVCC_16: tuple[str, ...] = (
    "cmove", "cmovne", "cmovb", "cmovae", "cmovbe", "cmova", "cmovl", "cmovge",
    "cmovle", "cmovg", "cmovs", "cmovns", "cmovo", "cmovno", "cmovp", "cmovnp",
)
CANON_CMOVCC_TO_CC4: dict[str, int] = {m: i for i, m in enumerate(CANON_CMOVCC_16)}

_MNEM_CANON_MAP: dict[str, str] = {
    "jz": "je", "jnz": "jne", "jnae": "jb", "jc": "jb", "jnb": "jae", "jnc": "jae",
    "jna": "jbe", "jnbe": "ja", "jnge": "jl", "jnl": "jge", "jng": "jle", "jnle": "jg",
    "jpe": "jp", "jpo": "jnp", "loopz": "loope", "loopnz": "loopne",
    "setz": "sete", "setnz": "setne", "setnae": "setb", "setc": "setb",
    "setnb": "setae", "setnc": "setae", "setna": "setbe", "setnbe": "seta",
    "setnge": "setl", "setnl": "setge", "setng": "setle", "setnle": "setg",
    "setpe": "setp", "setpo": "setnp",
    "cmovz": "cmove", "cmovnz": "cmovne", "cmovnae": "cmovb", "cmovc": "cmovb",
    "cmovnb": "cmovae", "cmovnc": "cmovae", "cmovna": "cmovbe", "cmovnbe": "cmova",
    "cmovnge": "cmovl", "cmovnl": "cmovge", "cmovng": "cmovle", "cmovnle": "cmovg",
    "cmovpe": "cmovp", "cmovpo": "cmovnp",
    "salb": "shlb", "salw": "shlw", "sall": "shll", "sal": "shl",
    "cdq": "cltd", "cwde": "cwtl", "cbw": "cbtw",
}
_PFX_CANON_MAP: dict[str, str] = {"repz": "repe", "repnz": "repne"}
_DATA_CANON_MAP: dict[str, str] = {
    ".int": ".long", ".short": ".word", ".single": ".float", ".string": ".asciz",
}
_SPACE_CANON_MAP: dict[str, str] = {".skip": ".space", ".zero": ".space"}
_COALESCE_DATA_DIRS = frozenset((".byte", ".word", ".long", ".quad", ".float", ".double"))


def _walk_expr_names(expr: Expr | None, out: set[str]) -> None:
    if expr is None:
        return
    if isinstance(expr, SymRef):
        out.add(expr.name)
    elif isinstance(expr, UnaryOp):
        _walk_expr_names(expr.operand, out)
    elif isinstance(expr, BinOp):
        _walk_expr_names(expr.left, out)
        _walk_expr_names(expr.right, out)


def _walk_op_names(op: Operand, out: set[str]) -> None:
    if isinstance(op, (ImmOp, LabelTargetOp)):
        _walk_expr_names(op.expr, out)
    elif isinstance(op, MemOp):
        _walk_expr_names(op.disp, out)
    elif isinstance(op, IndirectOp):
        _walk_op_names(op.target, out)


def _walk_stmt_refs(st: Statement, out: set[str]) -> None:
    if isinstance(st, Instruction):
        for o in st.operands:
            _walk_op_names(o, out)
    elif isinstance(st, DataDir):
        for it in st.items:
            if isinstance(it, Expr):
                _walk_expr_names(it, out)
    elif isinstance(st, SpaceDir):
        _walk_expr_names(st.size, out)
        _walk_expr_names(st.fill, out)
    elif isinstance(st, AlignDir):
        _walk_expr_names(st.align, out)
        _walk_expr_names(st.fill, out)
    elif isinstance(st, EquDir):
        _walk_expr_names(st.expr, out)
    elif isinstance(st, GlobalDir):
        out.add(st.symbol)
    elif isinstance(st, VisibilityDir):
        out.update(st.args)


def _remap_expr_names(expr: Expr | None, fn) -> Expr | None:
    if expr is None:
        return None
    if isinstance(expr, SymRef):
        return SymRef(fn(expr.name))
    if isinstance(expr, UnaryOp):
        return UnaryOp(expr.op, _remap_expr_names(expr.operand, fn))
    if isinstance(expr, BinOp):
        return BinOp(expr.op, _remap_expr_names(expr.left, fn), _remap_expr_names(expr.right, fn))
    return expr


def _remap_op(op: Operand, efn) -> Operand:
    if isinstance(op, ImmOp):
        return ImmOp(efn(op.expr))
    if isinstance(op, LabelTargetOp):
        return LabelTargetOp(efn(op.expr))
    if isinstance(op, MemOp):
        return MemOp(
            disp=efn(op.disp) if op.disp is not None else None,
            base=op.base,
            index=op.index,
            scale=op.scale,
            seg=op.seg,
        )
    if isinstance(op, IndirectOp):
        return IndirectOp(_remap_op(op.target, efn))
    return op


def _shortest_exact_float_raw(val: float, is_single: bool) -> str:
    if val != val or val in (float("inf"), float("-inf")):
        return repr(val)
    if not is_single:
        return repr(val)
    target = _struct.pack("<f", val)
    for prec in range(1, 18):
        s = f"{val:.{prec}g}"
        try:
            if _struct.pack("<f", float(s)) == target:
                return s
        except (OverflowError, ValueError):
            break
    return repr(val)


def _canon_float_expr(expr: Expr | None, is_single: bool) -> Expr | None:
    if isinstance(expr, FloatLit):
        raw = _shortest_exact_float_raw(expr.value, is_single)
        return FloatLit(float(raw), raw)
    if isinstance(expr, UnaryOp):
        return UnaryOp(expr.op, _canon_float_expr(expr.operand, is_single))
    return expr


def canonicalize_program(prog: Program) -> Program:
    """Normalize `prog` into a minimal canonical machine-code-identical `Program`."""
    stmts = list(prog.statements)

    # 1. Converge section layout & `.equ` constants via `_Assembler`
    asm = None
    final_labels: dict[str, tuple[str, int]] = {}
    final_equs: dict[str, object] = {}
    try:
        from src.encoder import _Assembler

        asm = _Assembler(prog)
        asm.assemble()
        final_labels = asm.prev_label_locs
        final_equs = asm.prev_equ_vals
    except Exception:
        asm = None

    # 2. Identify preserved symbols (globals, hidden/visibility, undefined externals)
    defined_labels: set[str] = set()
    equ_def_counts: dict[str, int] = {}
    preserved: set[str] = set()
    for st in stmts:
        if isinstance(st, LabelDef):
            defined_labels.add(st.name)
        elif isinstance(st, EquDir):
            equ_def_counts[st.name] = equ_def_counts.get(st.name, 0) + 1
        elif isinstance(st, GlobalDir):
            preserved.add(st.symbol)
        elif isinstance(st, VisibilityDir):
            preserved.update(st.args)

    multi_equs = {k for k, c in equ_def_counts.items() if c > 1}

    def _has_dot_or_multi(e: Expr) -> bool:
        if isinstance(e, SymRef):
            return e.name == "." or e.name in multi_equs
        if isinstance(e, UnaryOp):
            return _has_dot_or_multi(e.operand)
        if isinstance(e, BinOp):
            return _has_dot_or_multi(e.left) or _has_dot_or_multi(e.right)
        return False

    def _fold_expr(e: Expr | None) -> Expr | None:
        if e is None or asm is None or isinstance(e, (IntLit, FloatLit)):
            return e
        if _has_dot_or_multi(e):
            return e
        try:
            v = asm._cancel_same_section_terms(
                asm._eval_expr_val(e, ".text", 0, final_labels, final_equs, False),
                ".text",
                0,
                final_labels,
            )
        except Exception:
            return e
        terms = {k: c for k, c in v.terms.items() if c != 0}
        if not terms:
            return IntLit(v.const)
        if len(terms) == 1:
            sym, coeff = next(iter(terms.items()))
            if coeff == 1 and sym != ".":
                if v.const == 0:
                    return SymRef(sym)
                if v.const > 0:
                    return BinOp("+", SymRef(sym), IntLit(v.const))
                return BinOp("-", SymRef(sym), IntLit(-v.const))
        return e

    # 3. Fold expressions, canonicalize aliases, drop non-preserved single-def EquDirs
    folded: list[Statement] = []
    for st in stmts:
        if isinstance(st, EquDir):
            if st.name not in preserved and equ_def_counts.get(st.name, 0) == 1 and asm is not None:
                continue
            folded.append(st)
        elif isinstance(st, Instruction):
            mn = _MNEM_CANON_MAP.get(st.mnemonic, st.mnemonic)
            pfxs = [_PFX_CANON_MAP.get(p, p) for p in st.prefixes]
            ops = [_remap_op(o, _fold_expr) for o in st.operands]
            folded.append(Instruction(mn, ops, pfxs))
        elif isinstance(st, DataDir):
            d = _DATA_CANON_MAP.get(st.directive, st.directive)
            items: list[Expr | bytes] = []
            for it in st.items:
                if isinstance(it, bytes):
                    items.append(it)
                else:
                    fe = _fold_expr(it)
                    if d in (".float", ".double"):
                        fe = _canon_float_expr(fe, d == ".float")
                    assert fe is not None
                    items.append(fe)
            folded.append(DataDir(d, items))
        elif isinstance(st, SpaceDir):
            d = _SPACE_CANON_MAP.get(st.directive, st.directive)
            sz = _fold_expr(st.size)
            fl = _fold_expr(st.fill) if st.fill is not None else None
            if isinstance(fl, IntLit) and fl.value == 0:
                fl = None
            assert sz is not None
            folded.append(SpaceDir(d, sz, fl))
        elif isinstance(st, AlignDir):
            al = _fold_expr(st.align)
            assert al is not None
            fl = _fold_expr(st.fill) if st.fill is not None else None
            folded.append(AlignDir(st.directive, al, fl))
        elif isinstance(st, GlobalDir):
            d = ".globl" if st.directive in (".globl", ".global") else st.directive
            folded.append(GlobalDir(st.symbol, d))
        else:
            folded.append(st)

    # 4. Collect live referenced symbols & undefined externals
    ref_syms: set[str] = set()
    for st in folded:
        if not isinstance(st, (LabelDef, GlobalDir, VisibilityDir)):
            _walk_stmt_refs(st, ref_syms)

    # If any dropped EquDir symbol is still referenced (e.g., inside a `.` expression), re-keep it
    missing_equs = {s for s in ref_syms if s in equ_def_counts and s not in defined_labels}
    if missing_equs:
        # Fallback: rebuild without dropping those equs
        rebuilt: list[Statement] = []
        for st in stmts:
            if isinstance(st, EquDir) and st.name in missing_equs:
                rebuilt.append(st)
        folded = rebuilt + folded
        for st in rebuilt:
            _walk_stmt_refs(st, ref_syms)

    for s in ref_syms:
        if s != "." and s not in defined_labels and s not in equ_def_counts:
            preserved.add(s)

    # 5. Drop unreferenced local labels and group statements into canonical section buckets
    meta_stmts: list[Statement] = []
    sec_buckets: dict[str, list[Statement]] = {
        ".rodata": [],
        ".data": [],
        ".bss": [],
        ".text": [],
    }
    other_sec_stmts: list[Statement] = []
    cur_sec = ".text"
    for st in folded:
        if isinstance(st, LabelDef) and st.name not in preserved and st.name not in ref_syms:
            continue
        if isinstance(st, SectionDir):
            cur_sec = st.name
            if cur_sec not in sec_buckets:
                other_sec_stmts.append(st)
        elif isinstance(st, (GlobalDir, VisibilityDir)):
            meta_stmts.append(st)
        else:
            if cur_sec in sec_buckets:
                sec_buckets[cur_sec].append(st)
            else:
                other_sec_stmts.append(st)

    # 6. Merge adjacent local labels at the same offset & coalesce contiguous data/space
    alias_map: dict[str, str] = {}
    for sname, bucket in sec_buckets.items():
        deduped: list[Statement] = []
        active_local: str | None = None
        for st in bucket:
            if isinstance(st, LabelDef):
                if st.name not in preserved:
                    if active_local is not None:
                        alias_map[st.name] = active_local
                        continue
                    active_local = st.name
                else:
                    active_local = None
                deduped.append(st)
            else:
                active_local = None
                deduped.append(st)

        coalesced: list[Statement] = []
        for st in deduped:
            if (
                coalesced
                and isinstance(st, DataDir)
                and st.directive in _COALESCE_DATA_DIRS
                and isinstance(coalesced[-1], DataDir)
                and coalesced[-1].directive == st.directive
            ):
                coalesced[-1] = DataDir(st.directive, list(coalesced[-1].items) + list(st.items))
            elif (
                coalesced
                and isinstance(st, SpaceDir)
                and st.directive == ".space"
                and st.fill is None
                and isinstance(st.size, IntLit)
                and isinstance(coalesced[-1], SpaceDir)
                and coalesced[-1].directive == ".space"
                and coalesced[-1].fill is None
                and isinstance(coalesced[-1].size, IntLit)
            ):
                coalesced[-1] = SpaceDir(
                    ".space", IntLit(coalesced[-1].size.value + st.size.value), None
                )
            else:
                coalesced.append(st)
        sec_buckets[sname] = coalesced

    # 7. Assemble ordered program & rename local definitions sequentially to L0, L1, ...
    ordered: list[Statement] = list(meta_stmts)
    for sname in (".rodata", ".data", ".bss", ".text"):
        b = sec_buckets[sname]
        if not b:
            continue
        raw = ".section .rodata" if sname == ".rodata" else sname
        ordered.append(SectionDir(sname, raw))
        ordered.extend(b)
    ordered.extend(other_sec_stmts)

    # Pick non-colliding local prefix (default "L")
    prefix = "L"
    for cand in ("L", "_L", "L_", "__L"):
        pat = _re.compile(_re.escape(cand) + r"[0-9]+$")
        if not any(pat.match(s) for s in preserved):
            prefix = cand
            break

    rename_map: dict[str, str] = {}
    next_id = 0
    for st in ordered:
        if isinstance(st, (LabelDef, EquDir)) and st.name not in preserved and st.name not in rename_map:
            rename_map[st.name] = f"{prefix}{next_id}"
            next_id += 1
    for old_s, target_s in alias_map.items():
        rename_map[old_s] = rename_map.get(target_s, target_s)

    def _rn(name: str) -> str:
        return rename_map.get(name, name)

    def _ren_e(e: Expr | None) -> Expr | None:
        return _remap_expr_names(e, _rn)

    final_stmts: list[Statement] = []
    for st in ordered:
        if isinstance(st, LabelDef):
            final_stmts.append(LabelDef(_rn(st.name)))
        elif isinstance(st, EquDir):
            ne = _ren_e(st.expr)
            assert ne is not None
            final_stmts.append(EquDir(_rn(st.name), ne, st.syntax))
        elif isinstance(st, Instruction):
            final_stmts.append(Instruction(st.mnemonic, [_remap_op(o, _ren_e) for o in st.operands], list(st.prefixes)))
        elif isinstance(st, DataDir):
            final_stmts.append(
                DataDir(st.directive, [it if isinstance(it, bytes) else _ren_e(it) for it in st.items])
            )
        elif isinstance(st, SpaceDir):
            nsz = _ren_e(st.size)
            assert nsz is not None
            final_stmts.append(SpaceDir(st.directive, nsz, _ren_e(st.fill) if st.fill is not None else None))
        elif isinstance(st, AlignDir):
            nal = _ren_e(st.align)
            assert nal is not None
            final_stmts.append(AlignDir(st.directive, nal, _ren_e(st.fill) if st.fill is not None else None))
        else:
            final_stmts.append(st)

    return Program(statements=final_stmts, source_path=prog.source_path)
