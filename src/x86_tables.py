"""32-bit x86 (IA-32 / i386) register, prefix, condition-code, and opcode tables.

100% pure Python 3 standard library — no external packages or subprocesses.
All encodings match GNU `as --32` (AT&T syntax) byte-for-byte.
"""

from __future__ import annotations

import struct

# ---------------------------------------------------------------------------
# Register tables (AT&T lowercase names without leading '%')
# ---------------------------------------------------------------------------

REG8: dict[str, int] = {
    "al": 0,
    "cl": 1,
    "dl": 2,
    "bl": 3,
    "ah": 4,
    "ch": 5,
    "dh": 6,
    "bh": 7,
}

REG16: dict[str, int] = {
    "ax": 0,
    "cx": 1,
    "dx": 2,
    "bx": 3,
    "sp": 4,
    "bp": 5,
    "si": 6,
    "di": 7,
}

REG32: dict[str, int] = {
    "eax": 0,
    "ecx": 1,
    "edx": 2,
    "ebx": 3,
    "esp": 4,
    "ebp": 5,
    "esi": 6,
    "edi": 7,
}

REG_XMM: dict[str, int] = {f"xmm{i}": i for i in range(8)}
REG_MM: dict[str, int] = {f"mm{i}": i for i in range(8)}
REG_ST: dict[str, int] = {"st": 0, **{f"st({i})": i for i in range(8)}}

SEG_PREFIX: dict[str, int] = {
    "es": 0x26,
    "cs": 0x2E,
    "ss": 0x36,
    "ds": 0x3E,
    "fs": 0x64,
    "gs": 0x65,
}

SEG_REG_CODE: dict[str, int] = {
    "es": 0,
    "cs": 1,
    "ss": 2,
    "ds": 3,
    "fs": 4,
    "gs": 5,
}

PREFIX_BYTES: dict[str, int] = {
    "rep": 0xF3,
    "repe": 0xF3,
    "repz": 0xF3,
    "repne": 0xF2,
    "repnz": 0xF2,
    "lock": 0xF0,
    "data16": 0x66,
    "addr16": 0x67,
    "cs": 0x2E,
    "ds": 0x3E,
    "es": 0x26,
    "fs": 0x64,
    "gs": 0x65,
    "ss": 0x36,
}

SCALE_BITS: dict[int, int] = {
    1: 0,
    2: 1,
    4: 2,
    8: 3,
}


def normalize_reg_name(name: str) -> str:
    """Normalize an AT&T register name (strip '%' and whitespace, lowercase)."""
    s = name.strip().lower()
    if s.startswith("%"):
        s = s[1:]
    s = s.replace(" ", "")
    if s == "st":
        return "st(0)"
    return s


def reg_info(name: str) -> tuple[str, int]:
    """Return `(reg_class, code)` for a register name.

    `reg_class` is one of `'r8'`, `'r16'`, `'r32'`, `'xmm'`, `'mm'`, `'st'`, `'seg'`.
    Raises `ValueError` for unknown registers.
    """
    r = normalize_reg_name(name)
    if r in REG32:
        return ("r32", REG32[r])
    if r in REG8:
        return ("r8", REG8[r])
    if r in REG16:
        return ("r16", REG16[r])
    if r in REG_XMM:
        return ("xmm", REG_XMM[r])
    if r in REG_MM:
        return ("mm", REG_MM[r])
    if r in REG_ST:
        return ("st", REG_ST[r])
    if r in SEG_REG_CODE:
        return ("seg", SEG_REG_CODE[r])
    raise ValueError(f"Unknown x86-32 register: {name!r}")


def gp_reg_size(reg_class: str) -> int | None:
    """Return operand width in bytes (1, 2, or 4) for GP register classes."""
    if reg_class == "r8":
        return 1
    if reg_class == "r16":
        return 2
    if reg_class == "r32":
        return 4
    return None


# ---------------------------------------------------------------------------
# Condition codes (Jcc: 70+cc / 0F 80+cc, SETcc: 0F 90+cc, CMOVcc: 0F 40+cc)
# ---------------------------------------------------------------------------

CC_CODES: dict[str, int] = {
    "o": 0x0,
    "no": 0x1,
    "b": 0x2,
    "c": 0x2,
    "nae": 0x2,
    "ae": 0x3,
    "nb": 0x3,
    "nc": 0x3,
    "e": 0x4,
    "z": 0x4,
    "ne": 0x5,
    "nz": 0x5,
    "be": 0x6,
    "na": 0x6,
    "a": 0x7,
    "nbe": 0x7,
    "s": 0x8,
    "ns": 0x9,
    "p": 0xA,
    "pe": 0xA,
    "np": 0xB,
    "po": 0xB,
    "l": 0xC,
    "nge": 0xC,
    "ge": 0xD,
    "nl": 0xD,
    "le": 0xE,
    "ng": 0xE,
    "g": 0xF,
    "nle": 0xF,
}


def parse_jcc(mnemonic: str) -> int | None:
    """If `mnemonic` is a conditional jump `j<cc>`, return condition code 0..15."""
    if len(mnemonic) >= 2 and mnemonic[0] == "j":
        return CC_CODES.get(mnemonic[1:])
    return None


def parse_setcc(mnemonic: str) -> int | None:
    """If `mnemonic` is `set<cc>` (or `set<cc>b`), return condition code 0..15."""
    if not mnemonic.startswith("set") or len(mnemonic) < 4:
        return None
    body = mnemonic[3:]
    if body in CC_CODES:
        return CC_CODES[body]
    if body.endswith("b") and body[:-1] in CC_CODES:
        return CC_CODES[body[:-1]]
    return None


def parse_cmovcc(mnemonic: str) -> tuple[int, int | None] | None:
    """If `mnemonic` is `cmov<cc>[w|l]`, return `(cc_code, explicit_size_bytes | None)`."""
    if not mnemonic.startswith("cmov") or len(mnemonic) < 5:
        return None
    body = mnemonic[4:]
    if body in CC_CODES:
        return (CC_CODES[body], None)
    if len(body) >= 2 and body[-1] in ("w", "l") and body[:-1] in CC_CODES:
        sz = 2 if body[-1] == "w" else 4
        return (CC_CODES[body[:-1]], sz)
    return None


# ---------------------------------------------------------------------------
# Standard GP ALU, Shift/Rotate, Unary Group 3, and Bit-Test tables
# ---------------------------------------------------------------------------

# Base index 0..7 -> primary opcodes:
#   base = idx * 8
#   r8, r/m8     : base + 0
#   r16/32, r/m  : base + 1
#   r/m8, r8     : base + 2
#   r/m, r16/32  : base + 3
#   imm8, %al    : base + 4
#   imm16/32, %ax/%eax : base + 5
#   Grp1 imm -> r/m: 0x80 /idx (8-bit), 0x81 /idx (16/32-bit), 0x83 /idx (imm8s -> 16/32-bit)
ALU_OPS: dict[str, int] = {
    "add": 0,
    "or": 1,
    "adc": 2,
    "sbb": 3,
    "and": 4,
    "sub": 5,
    "xor": 6,
    "cmp": 7,
}

# Shift/rotate ModR/M reg field (D0/D1 by 1, D2/D3 by %cl, C0/C1 by imm8)
SHIFT_OPS: dict[str, int] = {
    "rol": 0,
    "ror": 1,
    "rcl": 2,
    "rcr": 3,
    "shl": 4,
    "sal": 4,
    "shr": 5,
    "sar": 7,
}

# Group 3 (F6 /ext for 8-bit, F7 /ext for 16/32-bit) single-operand instructions
GRP3_UNARY_OPS: dict[str, int] = {
    "not": 2,
    "neg": 3,
    "mul": 4,
    "imul": 5,
    "div": 6,
    "idiv": 7,
}

# Bit test instructions: (reg_opcode_0F_xx, imm_ext_for_0F_BA)
BIT_TEST_OPS: dict[str, tuple[int, int]] = {
    "bt": (0xA3, 4),
    "bts": (0xAB, 5),
    "btr": (0xB3, 6),
    "btc": (0xBB, 7),
}

# Short-displacement loop/jecxz instructions (always 8-bit signed rel8)
LOOP_REL8_OPS: dict[str, int] = {
    "loopne": 0xE0,
    "loopnz": 0xE0,
    "loope": 0xE1,
    "loopz": 0xE1,
    "loop": 0xE2,
    "jecxz": 0xE3,
    "jcxz": 0xE3,  # Note: jcxz adds 0x67 address-size prefix in 32-bit mode
}

# Zero-extend / sign-extend moves: mnemonic -> (opcode_after_0F, src_size, dst_size)
MOVX_OPS: dict[str, tuple[int, int, int]] = {
    "movzbw": (0xB6, 1, 2),
    "movzbl": (0xB6, 1, 4),
    "movzwl": (0xB7, 2, 4),
    "movsbw": (0xBE, 1, 2),
    "movsbl": (0xBE, 1, 4),
    "movswl": (0xBF, 2, 4),
    # Unambiguous AT&T aliases sometimes written `movzx` / `movsx` are inferred by operand sizes
}

# Zero-operand fixed byte encodings (note: `movsd` and `cmpsd` with 0 operands are string ops!)
FIXED_ZERO_OP_INSNS: dict[str, bytes] = {
    "nop": b"\x90",
    "ret": b"\xC3",
    "retl": b"\xC3",
    "retw": b"\x66\xC3",
    "lret": b"\xCB",
    "lretl": b"\xCB",
    "iret": b"\xCF",
    "iretl": b"\xCF",
    "leave": b"\xC9",
    "leavel": b"\xC9",
    "pusha": b"\x60",
    "pushal": b"\x60",
    "pushaw": b"\x66\x60",
    "popa": b"\x61",
    "popal": b"\x61",
    "popaw": b"\x66\x61",
    "pushf": b"\x9C",
    "pushfl": b"\x9C",
    "pushfw": b"\x66\x9C",
    "popf": b"\x9D",
    "popfl": b"\x9D",
    "popfw": b"\x66\x9D",
    "clc": b"\xF8",
    "stc": b"\xF9",
    "cli": b"\xFA",
    "sti": b"\xFB",
    "cld": b"\xFC",
    "std": b"\xFD",
    "cmc": b"\xF5",
    "sahf": b"\x9E",
    "lahf": b"\x9F",
    "cbtw": b"\x66\x98",
    "cbw": b"\x66\x98",
    "cwtl": b"\x98",
    "cwde": b"\x98",
    "cwtd": b"\x66\x99",
    "cwd": b"\x66\x99",
    "cltd": b"\x99",
    "cdq": b"\x99",
    "cpuid": b"\x0F\xA2",
    "rdtsc": b"\x0F\x31",
    "ud2": b"\x0F\x0B",
    "hlt": b"\xF4",
    "pause": b"\xF3\x90",
    "sysenter": b"\x0F\x34",
    "sysexit": b"\x0F\x35",
    "xlat": b"\xD7",
    "xlatb": b"\xD7",
    "daa": b"\x27",
    "das": b"\x2F",
    "aaa": b"\x37",
    "aas": b"\x3F",
    "into": b"\xCE",
    # String operations (0-operand forms)
    "movsb": b"\xA4",
    "movsw": b"\x66\xA5",
    "movsl": b"\xA5",
    "movsd": b"\xA5",
    "cmpsb": b"\xA6",
    "cmpsw": b"\x66\xA7",
    "cmpsl": b"\xA7",
    "cmpsd": b"\xA7",
    "stosb": b"\xAA",
    "stosw": b"\x66\xAB",
    "stosl": b"\xAB",
    "stosd": b"\xAB",
    "lodsb": b"\xAC",
    "lodsw": b"\x66\xAD",
    "lodsl": b"\xAD",
    "lodsd": b"\xAD",
    "scasb": b"\xAE",
    "scasw": b"\x66\xAF",
    "scasl": b"\xAF",
    "scasd": b"\xAF",
    # x87 zero-operand fixed instructions
    "fld1": b"\xD9\xE8",
    "fldl2t": b"\xD9\xE9",
    "fldl2e": b"\xD9\xEA",
    "fldpi": b"\xD9\xEB",
    "fldlg2": b"\xD9\xEC",
    "fldln2": b"\xD9\xED",
    "fldz": b"\xD9\xEE",
    "fchs": b"\xD9\xE0",
    "fabs": b"\xD9\xE1",
    "ftst": b"\xD9\xE4",
    "fxam": b"\xD9\xE5",
    "f2xm1": b"\xD9\xF0",
    "fyl2x": b"\xD9\xF1",
    "fptan": b"\xD9\xF2",
    "fpatan": b"\xD9\xF3",
    "fxtract": b"\xD9\xF4",
    "fprem1": b"\xD9\xF5",
    "fdecstp": b"\xD9\xF6",
    "fincstp": b"\xD9\xF7",
    "fprem": b"\xD9\xF8",
    "fyl2xp1": b"\xD9\xF9",
    "fsqrt": b"\xD9\xFA",
    "fsincos": b"\xD9\xFB",
    "frndint": b"\xD9\xFC",
    "fscale": b"\xD9\xFD",
    "fsin": b"\xD9\xFE",
    "fcos": b"\xD9\xFF",
    "fnop": b"\xD9\xD0",
    "fwait": b"\x9B",
    "wait": b"\x9B",
    "fninit": b"\xDB\xE3",
    "finit": b"\x9B\xDB\xE3",
    "fnclex": b"\xDB\xE2",
    "fclex": b"\x9B\xDB\xE2",
    "fcompp": b"\xDE\xD9",
    "fucompp": b"\xDA\xE9",
}


# ---------------------------------------------------------------------------
# x87 FPU memory & register tables (matching GNU `as --32` AT&T semantics)
# ---------------------------------------------------------------------------

# 1-operand memory x87 instructions -> (escape_opcode, modrm_reg_ext)
X87_MEM_OPS: dict[str, tuple[int, int]] = {
    # Real loads / stores
    "flds": (0xD9, 0),
    "fsts": (0xD9, 2),
    "fstps": (0xD9, 3),
    "fldenv": (0xD9, 4),
    "fldcw": (0xD9, 5),
    "fnstenv": (0xD9, 6),
    "fnstcw": (0xD9, 7),
    "fldl": (0xDD, 0),
    "fisttpq": (0xDD, 1),
    "fisttpll": (0xDD, 1),
    "fstl": (0xDD, 2),
    "fstpl": (0xDD, 3),
    "frstor": (0xDD, 4),
    "fnsave": (0xDD, 6),
    "fnstsw": (0xDD, 7),
    "fldt": (0xDB, 5),
    "fstpt": (0xDB, 7),
    # Integer loads / stores
    "fildl": (0xDB, 0),
    "fisttpl": (0xDB, 1),
    "fistl": (0xDB, 2),
    "fistpl": (0xDB, 3),
    "filds": (0xDF, 0),
    "fisttps": (0xDF, 1),
    "fists": (0xDF, 2),
    "fistps": (0xDF, 3),
    "fildq": (0xDF, 5),
    "fildll": (0xDF, 5),
    "fistpq": (0xDF, 7),
    "fistpll": (0xDF, 7),
    # Float32 arithmetic
    "fadds": (0xD8, 0),
    "fmuls": (0xD8, 1),
    "fcoms": (0xD8, 2),
    "fcomps": (0xD8, 3),
    "fsubs": (0xD8, 4),
    "fsubrs": (0xD8, 5),
    "fdivs": (0xD8, 6),
    "fdivrs": (0xD8, 7),
    # Float64 arithmetic
    "faddl": (0xDC, 0),
    "fmull": (0xDC, 1),
    "fcoml": (0xDC, 2),
    "fcompl": (0xDC, 3),
    "fsubl": (0xDC, 4),
    "fsubrl": (0xDC, 5),
    "fdivl": (0xDC, 6),
    "fdivrl": (0xDC, 7),
    # Int32 arithmetic
    "fiaddl": (0xDA, 0),
    "fimull": (0xDA, 1),
    "ficoml": (0xDA, 2),
    "ficompl": (0xDA, 3),
    "fisubl": (0xDA, 4),
    "fisubrl": (0xDA, 5),
    "fidivl": (0xDA, 6),
    "fidivrl": (0xDA, 7),
    # Int16 arithmetic
    "fiadds": (0xDE, 0),
    "fimuls": (0xDE, 1),
    "ficoms": (0xDE, 2),
    "ficomps": (0xDE, 3),
    "fisubs": (0xDE, 4),
    "fisubrs": (0xDE, 5),
    "fidivs": (0xDE, 6),
    "fidivrs": (0xDE, 7),
}

# x87 binary register arithmetic matching GNU `as --32` AT&T encoding:
# Each entry maps base mnemonic -> (d8_base_st_i_to_st0, dc_base_st0_to_st_i, de_pop_base)
# Note: GNU `as` AT&T intentionally encodes `fsub %st,%st(i)` as `DC E0+i` and `fsubp` as `DE E0+i`!
X87_ARITH_REG_OPS: dict[str, tuple[int, int, int]] = {
    "fadd": (0xC0, 0xC0, 0xC0),
    "fmul": (0xC8, 0xC8, 0xC8),
    "fsub": (0xE0, 0xE0, 0xE0),
    "fsubr": (0xE8, 0xE8, 0xE8),
    "fdiv": (0xF0, 0xF0, 0xF0),
    "fdivr": (0xF8, 0xF8, 0xF8),
}

# Single-%st(i) (or optional `%st(i), %st(0)`) x87 register operations:
# mnemonic -> (esc_byte, base_modrm, default_idx_if_zero_operands | None)
X87_SINGLE_ST_OPS: dict[str, tuple[int, int, int | None]] = {
    "fld": (0xD9, 0xC0, None),
    "fxch": (0xD9, 0xC8, 1),
    "fst": (0xDD, 0xD0, None),
    "fstp": (0xDD, 0xD8, None),
    "ffree": (0xDD, 0xC0, None),
    "fcom": (0xD8, 0xD0, 1),
    "fcomp": (0xD8, 0xD8, 1),
    "fucom": (0xDD, 0xE0, 1),
    "fucomp": (0xDD, 0xE8, 1),
    "fucomi": (0xDB, 0xE8, 1),
    "fcomi": (0xDB, 0xF0, 1),
    "fucomip": (0xDF, 0xE8, 1),
    "fcomip": (0xDF, 0xF0, 1),
    "fcmovb": (0xDA, 0xC0, None),
    "fcmove": (0xDA, 0xC8, None),
    "fcmovbe": (0xDA, 0xD0, None),
    "fcmovu": (0xDA, 0xD8, None),
    "fcmovnb": (0xDB, 0xC0, None),
    "fcmovne": (0xDB, 0xC8, None),
    "fcmovnbe": (0xDB, 0xD0, None),
    "fcmovnu": (0xDB, 0xD8, None),
}


# ---------------------------------------------------------------------------
# SSE / SSE2 / MMX tables
# ---------------------------------------------------------------------------

# Bidirectional XMM load/store moves: mnemonic -> (mandatory_prefix, load_op_0F, store_op_0F)
# Note: for `xmm_src, xmm_dst`, GNU `as` always uses `load_op_0F` with `reg=dst, rm=src`!
SSE_BIDIR_MOVES: dict[str, tuple[bytes, int, int]] = {
    "movups": (b"", 0x10, 0x11),
    "movupd": (b"\x66", 0x10, 0x11),
    "movss": (b"\xF3", 0x10, 0x11),
    "movsd": (b"\xF2", 0x10, 0x11),
    "movlps": (b"", 0x12, 0x13),
    "movlpd": (b"\x66", 0x12, 0x13),
    "movhps": (b"", 0x16, 0x17),
    "movhpd": (b"\x66", 0x16, 0x17),
    "movaps": (b"", 0x28, 0x29),
    "movapd": (b"\x66", 0x28, 0x29),
    "movdqa": (b"\x66", 0x6F, 0x7F),
    "movdqu": (b"\xF3", 0x6F, 0x7F),
}

# Standard 2-operand `xmm/mem, xmm` instructions -> (mandatory_prefix, opcode_after_0F)
SSE_RM_TO_XMM_OPS: dict[str, tuple[bytes, int]] = {
    "sqrtps": (b"", 0x51),
    "sqrtpd": (b"\x66", 0x51),
    "sqrtss": (b"\xF3", 0x51),
    "sqrtsd": (b"\xF2", 0x51),
    "rsqrtps": (b"", 0x52),
    "rsqrtss": (b"\xF3", 0x52),
    "rcpps": (b"", 0x53),
    "rcpss": (b"\xF3", 0x53),
    "andps": (b"", 0x54),
    "andpd": (b"\x66", 0x54),
    "andnps": (b"", 0x55),
    "andnpd": (b"\x66", 0x55),
    "orps": (b"", 0x56),
    "orpd": (b"\x66", 0x56),
    "xorps": (b"", 0x57),
    "xorpd": (b"\x66", 0x57),
    "addps": (b"", 0x58),
    "addpd": (b"\x66", 0x58),
    "addss": (b"\xF3", 0x58),
    "addsd": (b"\xF2", 0x58),
    "mulps": (b"", 0x59),
    "mulpd": (b"\x66", 0x59),
    "mulss": (b"\xF3", 0x59),
    "mulsd": (b"\xF2", 0x59),
    "cvtps2pd": (b"", 0x5A),
    "cvtpd2ps": (b"\x66", 0x5A),
    "cvtss2sd": (b"\xF3", 0x5A),
    "cvtsd2ss": (b"\xF2", 0x5A),
    "cvtdq2ps": (b"", 0x5B),
    "cvtps2dq": (b"\x66", 0x5B),
    "cvttps2dq": (b"\xF3", 0x5B),
    "subps": (b"", 0x5C),
    "subpd": (b"\x66", 0x5C),
    "subss": (b"\xF3", 0x5C),
    "subsd": (b"\xF2", 0x5C),
    "minps": (b"", 0x5D),
    "minpd": (b"\x66", 0x5D),
    "minss": (b"\xF3", 0x5D),
    "minsd": (b"\xF2", 0x5D),
    "divps": (b"", 0x5E),
    "divpd": (b"\x66", 0x5E),
    "divss": (b"\xF3", 0x5E),
    "divsd": (b"\xF2", 0x5E),
    "maxps": (b"", 0x5F),
    "maxpd": (b"\x66", 0x5F),
    "maxss": (b"\xF3", 0x5F),
    "maxsd": (b"\xF2", 0x5F),
    "ucomiss": (b"", 0x2E),
    "ucomisd": (b"\x66", 0x2E),
    "comiss": (b"", 0x2F),
    "comisd": (b"\x66", 0x2F),
    "unpcklps": (b"", 0x14),
    "unpcklpd": (b"\x66", 0x14),
    "unpckhps": (b"", 0x15),
    "unpckhpd": (b"\x66", 0x15),
    "movlhps": (b"", 0x16),
    "movhlps": (b"", 0x12),
    # SSE2 packed integer ops on XMM
    "pcmpeqb": (b"\x66", 0x74),
    "pcmpeqw": (b"\x66", 0x75),
    "pcmpeqd": (b"\x66", 0x76),
    "pand": (b"\x66", 0xDB),
    "pandn": (b"\x66", 0xDF),
    "por": (b"\x66", 0xEB),
    "pxor": (b"\x66", 0xEF),
    "psubb": (b"\x66", 0xF8),
    "psubw": (b"\x66", 0xF9),
    "psubd": (b"\x66", 0xFA),
    "psubq": (b"\x66", 0xFB),
    "paddb": (b"\x66", 0xFC),
    "paddw": (b"\x66", 0xFD),
    "paddd": (b"\x66", 0xFE),
    "paddq": (b"\x66", 0xD4),
}

# GP r32/m32 -> XMM scalar conversions
SSE_R32M32_TO_XMM_OPS: dict[str, tuple[bytes, int]] = {
    "cvtsi2ss": (b"\xF3", 0x2A),
    "cvtsi2ssl": (b"\xF3", 0x2A),
    "cvtsi2sd": (b"\xF2", 0x2A),
    "cvtsi2sdl": (b"\xF2", 0x2A),
}

# XMM/m32/m64 -> GP r32 scalar conversions
SSE_XMM_TO_R32_OPS: dict[str, tuple[bytes, int]] = {
    "cvttss2si": (b"\xF3", 0x2C),
    "cvttss2sil": (b"\xF3", 0x2C),
    "cvttsd2si": (b"\xF2", 0x2C),
    "cvttsd2sil": (b"\xF2", 0x2C),
    "cvtss2si": (b"\xF3", 0x2D),
    "cvtss2sil": (b"\xF3", 0x2D),
    "cvtsd2si": (b"\xF2", 0x2D),
    "cvtsd2sil": (b"\xF2", 0x2D),
}


# ---------------------------------------------------------------------------
# GNU `as --32` exact `.text` multi-byte NOP padding (`i386_align_code`)
# ---------------------------------------------------------------------------

_GAS_NOP_32: dict[int, bytes] = {
    0: b"",
    1: b"\x90",
    2: b"\x66\x90",
    3: b"\x8D\x76\x00",
    4: b"\x8D\x74\x26\x00",
    5: b"\x2E\x8D\x74\x26\x00",
    6: b"\x8D\xB6\x00\x00\x00\x00",
    7: b"\x8D\xB4\x26\x00\x00\x00\x00",
    8: b"\x2E\x8D\xB4\x26\x00\x00\x00\x00",
}


def _raw_gas_nops(n: int) -> bytes:
    if n <= 0:
        return b""
    rem = n % 8
    cnt8 = n // 8
    return _GAS_NOP_32[rem] + (_GAS_NOP_32[8] * cnt8)


def gas_code_align_padding(n: int) -> bytes:
    """Return the exact `n`-byte padding sequence GNU `as --32` emits in `.text`."""
    if n <= 0:
        return b""
    if n <= 23:
        return _raw_gas_nops(n)
    if n <= 129:
        return bytes([0xEB, n - 2]) + _raw_gas_nops(n - 2)
    return b"\xE9" + struct.pack("<i", n - 5) + _raw_gas_nops(n - 5)
