"""Layer 2 — `X86C v2` Bit-Level Context-Modeled Range Coder & Adaptive Container.

Encodes AT&T x86-32 `Program` IR into an ultra-compact, self-contained, 100%
deterministic `.x86c` binary stream with zero external libraries and zero sidecar
files. Uses ONLY the Python 3 standard library.

Architecture (`X86C v2`):
  1. **Canonical Machine-Code Normalization** (default `preserve_labels=False`):
     - Preserves 100% of `.globl`, `.weak`, `.hidden`, `.type`, `.size`, `.extern`,
       and undefined external symbol names verbatim.
     - Folds `.equ`/`.set`/`=` constants and constant expressions via `_Assembler`.
     - Drops unreferenced local labels, merges identical-offset local labels,
       coalesces contiguous data/space directives, canonicalizes equivalent
       instruction/directive aliases, and assigns canonical local IDs `L0, L1, ...`.
     - Guarantees 100.0% byte-for-byte identical standard machine code, `.bss` size,
       and ELF32 relocations under both `src/encoder.py` and GNU `as --32`.
     - Optional `preserve_labels=True` keeps every source label and `.equ` verbatim.

  2. **Integer-Only 32-bit Bit-Level Arithmetic / Range Coder**:
     - Zero per-file Huffman tree header, 1-bit Mode-0 prefix tag, and ~0.5-byte
       average EOF flush overhead.
     - Principled, domain-general adaptive multi-context probability models (NO
       sample-specific memorized phrases):
       * Two-level Order-1 Markov `.text` opcode model (20 hot opcodes + escape to
         shared adaptive extended-ISA table for FPU/SSE/shifts/bitops/8-16-bit)
       * Macro-op idiom fusion (`PROLOGUE_FRAME`, `PROLOGUE_CALLEE`, `LEAVE_RET`,
         `ZERO_EAX_*`, `CALLEE_RET`, `EXIT0`/`EXIT_IMM0`, `WRITE_STDOUT`,
         `ZERO_REG`, `PUSH_CALL_CLEANUP`, `CALL_CLEANUP`, `TEST_SELF_JCC`,
         `CMP_IMM_REG_JCC`, `CMP_RR_JCC`, `DEC_JNE`)
       * Opcode-conditioned operand-form models (`movl`, `pushl`, `alu`, `imul`, ...)
       * MRU + skewed register models (2-slot GP32 recency cache + `src != dst`
         exclusion on `movl`, separate base/index/GP8/GP16/XMM/ST models)
       * Word-aligned (`/4`) stack-slot coding for `(%ebp)` / `(%esp)`
       * Adaptive per-program symbol frequency models (data locals & externals)
       * Compact relative `.text` code-label delta coding for branches (`-1, 0, +1`)
       * Smart signed-int coding (small-int table, `±2^k`, `±(2^k-1)`, 4-slot MRU
         constant cache, exponent-bucket mantissa, and delta-coded `.data` arrays)
       * IEEE-754 trailing-zero-trimmed float/double coding
       * General Order-1 linguistic/C-format character model (vowel/consonant/`%`/
         space/digit/UTF-8 2-byte continuation + compact intra-file LZ matching)

  3. **Compact Self-Describing Container Format**:
     - Byte 0 MSB `0` (`0x00..0x7F`): **Mode 0 (`range-v2`)** — 1-bit tag + stream!
     - Byte 0 MSB `1` (`0xD1..0xD6`): **Modes 1–6** (`deflate-v2`, `lzma1-v2`,
       `raw-v2`, and `preserve-*` modes for `preserve_labels=True`).
     - Byte 0 `0xC8..0xCF`: backwards-compatible `X86C v1` decoding.
"""

from __future__ import annotations

from dataclasses import dataclass
import lzma
import math
import struct
import zlib

from src.compact_isa import (
    ALL_REG_NAMES,
    ALL_REG_TO_ID,
    BINARY_OPS,
    BINARY_OP_TO_ID,
    BITS_TO_SCALE,
    CANON_CMOVCC_16,
    CANON_CMOVCC_TO_CC4,
    CANON_JCC_16,
    CANON_JCC_TO_CC4,
    CANON_SETCC_16,
    CANON_SETCC_TO_CC4,
    DATA_DIRECTIVES,
    DATA_DIR_TO_ID,
    PREFIX_NAMES,
    PREFIX_TO_ID,
    REG32_NAMES,
    REG32_TO_ID,
    SCALE_TO_BITS,
    STATIC_MNEMONICS,
    STATIC_MNEM_TO_ID,
    UNARY_OPS,
    UNARY_OP_TO_ID,
    UNIVERSAL_C_FORMATS,
    UNIVERSAL_FMT_TO_ID,
    UNIVERSAL_LIBC_SYMS,
    UNIVERSAL_LIBC_TO_ID,
    VISIBILITY_DIRECTIVES,
    VISIBILITY_TO_ID,
    XMM_NAMES,
    XMM_TO_ID,
    canonicalize_program,
    decode_micro_isa,
    disassemble_micro_isa,
    encode_micro_isa,
)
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
from src.parser import format_asm, parse_asm

# ============================================================================
# 1. Container Header Constants
# ============================================================================

HEADER_MAGIC_MASK = 0xF8
HEADER_MAGIC_V1 = 0xC8
HEADER_MAGIC_V2 = 0xD0
HEADER_MAGIC_V3 = 0xD8
HEADER_MAGIC_V4 = 0xE0

MODE_V2_RANGE = 0
MODE_V2_DEFLATE = 1
MODE_V2_LZMA1 = 2
MODE_V2_RAW = 3
MODE_V2_PRESERVE_DEFLATE = 4
MODE_V2_PRESERVE_LZMA1 = 5
MODE_V2_PRESERVE_RAW = 6
MODE_V3_RANGE = 7
MODE_V4_RANGE = 8

V2_MODE_NAMES: dict[int, str] = {
    MODE_V2_RANGE: "range-v2",
    MODE_V2_DEFLATE: "deflate-v2",
    MODE_V2_LZMA1: "lzma1-v2",
    MODE_V2_RAW: "raw-v2",
    MODE_V2_PRESERVE_DEFLATE: "preserve-deflate",
    MODE_V2_PRESERVE_LZMA1: "preserve-lzma1",
    MODE_V2_PRESERVE_RAW: "preserve-raw",
    MODE_V3_RANGE: "range-v3",
    MODE_V4_RANGE: "range-v4",
}

# Bit-profiling category indices for `profile_compact_bits`
_PROF_HEADER = 0
_PROF_RODATA = 1
_PROF_DATA_BSS = 2
_PROF_TEXT_OPS = 3
_PROF_REGS = 4
_PROF_IMMS = 5
_PROF_MEM_STACK = 6
_PROF_SYMS_BRANCH = 7
_PROF_NUM_CATS = 8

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

_LZMA2_FILTERS = [
    {
        "id": lzma.FILTER_LZMA2,
        "dict_size": 65536,
        "mode": lzma.MODE_NORMAL,
        "nice_len": 273,
        "mf": lzma.MF_BT4,
    }
]

# ============================================================================
# 2. Pure-Python 32-bit Integer Bit-Level Arithmetic / Range Coder
# ============================================================================

_PREC = 32
_FULL = 1 << _PREC
_HALF = 1 << (_PREC - 1)
_Q1 = 1 << (_PREC - 2)
_Q3 = 3 << (_PREC - 2)
_MASK = _FULL - 1


class ArithEncoder:
    """Exact 32-bit integer bit-level arithmetic encoder (~0.5B average EOF flush)."""

    __slots__ = ("low", "high", "pending", "_buf", "_cur_byte", "_bit_cnt", "tracker", "cat")

    def __init__(
        self,
        leading_zero_bit: bool = False,
        leading_bits: tuple[int, ...] = (),
        tracker: list[float] | None = None,
    ) -> None:
        self.low = 0
        self.high = _MASK
        self.pending = 0
        self._buf = bytearray()
        self._cur_byte = 0
        self._bit_cnt = 0
        self.tracker = tracker
        self.cat = 0
        if leading_zero_bit:
            self._put_bit(0)
        for b in leading_bits:
            self._put_bit(b)

    def _put_bit(self, bit: int) -> None:
        self._cur_byte = (self._cur_byte << 1) | bit
        self._bit_cnt += 1
        if self._bit_cnt == 8:
            self._buf.append(self._cur_byte)
            self._cur_byte = 0
            self._bit_cnt = 0

    def _emit_with_pending(self, bit: int) -> None:
        self._put_bit(bit)
        inv = bit ^ 1
        p = self.pending
        if p:
            for _ in range(p):
                self._put_bit(inv)
            self.pending = 0

    def encode_freq(self, cum_lo: int, cum_hi: int, total: int) -> None:
        if self.tracker is not None:
            self.tracker[self.cat] += -math.log2((cum_hi - cum_lo) / total)
        rng = self.high - self.low + 1
        self.high = self.low + (rng * cum_hi) // total - 1
        self.low = self.low + (rng * cum_lo) // total
        while True:
            if self.high < _HALF:
                self._emit_with_pending(0)
            elif self.low >= _HALF:
                self._emit_with_pending(1)
                self.low -= _HALF
                self.high -= _HALF
            elif self.low >= _Q1 and self.high < _Q3:
                self.pending += 1
                self.low -= _Q1
                self.high -= _Q1
            else:
                break
            self.low = (self.low << 1) & _MASK
            self.high = ((self.high << 1) | 1) & _MASK

    def encode_uniform(self, val: int, count: int) -> None:
        if count <= 1:
            return
        self.encode_freq(val, val + 1, count)

    def encode_bits(self, val: int, nbits: int) -> None:
        for shift in range(nbits - 1, -1, -1):
            b = (val >> shift) & 1
            self.encode_freq(b, b + 1, 2)

    def finish(self) -> bytes:
        # Loop invariant on exit: low < _HALF <= high.
        # Because ArithDecoder zero-pads past EOF, 0 (when low==0 and pending==0)
        # or 1 followed by `pending` zeros (= _HALF after pending E3 shifts) is
        # guaranteed strictly inside [low, high] with minimal bit/byte termination!
        if self.low > 0 or self.pending > 0:
            self._emit_with_pending(1)
        if self._bit_cnt:
            self._buf.append(self._cur_byte << (8 - self._bit_cnt))
            self._cur_byte = 0
            self._bit_cnt = 0
        while len(self._buf) > 1 and self._buf[-1] == 0:
            self._buf.pop()
        if not self._buf:
            self._buf.append(0)
        return bytes(self._buf)


class ArithDecoder:
    """Exact 32-bit integer bit-level arithmetic decoder matching `ArithEncoder`."""

    __slots__ = ("low", "high", "code", "_data", "_nbytes", "_byte_pos", "_cur_byte", "_bits_left")

    def __init__(
        self,
        data: bytes,
        skip_leading_bit: bool = False,
        skip_leading_bits: int = 0,
    ) -> None:
        self._data = data
        self._nbytes = len(data)
        self._byte_pos = 0
        self._cur_byte = 0
        self._bits_left = 0
        n_skip = skip_leading_bits + (1 if skip_leading_bit else 0)
        for _ in range(n_skip):
            _ = self._get_bit()
        self.low = 0
        self.high = _MASK
        c = 0
        for _ in range(_PREC):
            c = (c << 1) | self._get_bit()
        self.code = c

    def _get_bit(self) -> int:
        if self._bits_left == 0:
            if self._byte_pos < self._nbytes:
                self._cur_byte = self._data[self._byte_pos]
                self._byte_pos += 1
            else:
                self._cur_byte = 0
            self._bits_left = 8
        self._bits_left -= 1
        return (self._cur_byte >> self._bits_left) & 1

    def get_target(self, total: int) -> int:
        rng = self.high - self.low + 1
        return ((self.code - self.low + 1) * total - 1) // rng

    def consume_freq(self, cum_lo: int, cum_hi: int, total: int) -> None:
        rng = self.high - self.low + 1
        self.high = self.low + (rng * cum_hi) // total - 1
        self.low = self.low + (rng * cum_lo) // total
        while True:
            if self.high < _HALF:
                pass
            elif self.low >= _HALF:
                self.code -= _HALF
                self.low -= _HALF
                self.high -= _HALF
            elif self.low >= _Q1 and self.high < _Q3:
                self.code -= _Q1
                self.low -= _Q1
                self.high -= _Q1
            else:
                break
            self.low = (self.low << 1) & _MASK
            self.high = ((self.high << 1) | 1) & _MASK
            self.code = ((self.code << 1) | self._get_bit()) & _MASK

    def decode_uniform(self, count: int) -> int:
        if count <= 1:
            return 0
        v = self.get_target(count)
        self.consume_freq(v, v + 1, count)
        return v

    def decode_bits(self, nbits: int) -> int:
        val = 0
        for _ in range(nbits):
            b = self.get_target(2)
            self.consume_freq(b, b + 1, 2)
            val = (val << 1) | b
        return val


class BitModel:
    """Fast 2-symbol adaptive probability model."""

    __slots__ = ("f0", "f1", "step", "max_tot")

    def __init__(self, p0: int = 1, p1: int = 1, step: int = 2, max_tot: int = 2048) -> None:
        self.f0 = p0
        self.f1 = p1
        self.step = step
        self.max_tot = max_tot

    def encode(self, enc: ArithEncoder, bit: int) -> None:
        tot = self.f0 + self.f1
        if bit:
            enc.encode_freq(self.f0, tot, tot)
            self.f1 += self.step
        else:
            enc.encode_freq(0, self.f0, tot)
            self.f0 += self.step
        if self.f0 + self.f1 >= self.max_tot:
            self.f0 = (self.f0 + 1) >> 1
            self.f1 = (self.f1 + 1) >> 1

    def decode(self, dec: ArithDecoder) -> int:
        tot = self.f0 + self.f1
        t = dec.get_target(tot)
        if t < self.f0:
            dec.consume_freq(0, self.f0, tot)
            self.f0 += self.step
            bit = 0
        else:
            dec.consume_freq(self.f0, tot, tot)
            self.f1 += self.step
            bit = 1
        if self.f0 + self.f1 >= self.max_tot:
            self.f0 = (self.f0 + 1) >> 1
            self.f1 = (self.f1 + 1) >> 1
        return bit


class AdaptiveModel:
    """Adaptive multi-symbol frequency model with optional exclusion masking."""

    __slots__ = ("freq", "total", "step", "max_tot")

    def __init__(
        self,
        n_syms: int,
        priors: tuple[int, ...] | list[int] | None = None,
        step: int = 4,
        max_tot: int = 4096,
    ) -> None:
        if priors is not None:
            assert len(priors) == n_syms
            self.freq = list(priors)
        else:
            self.freq = [1] * n_syms
        self.total = sum(self.freq)
        self.step = step
        self.max_tot = max_tot

    def _bump(self, sym: int) -> None:
        self.freq[sym] += self.step
        self.total += self.step
        if self.total >= self.max_tot:
            f = self.freq
            tot = 0
            for i in range(len(f)):
                v = (f[i] + 1) >> 1
                f[i] = v
                tot += v
            self.total = tot

    def encode(self, enc: ArithEncoder, sym: int) -> None:
        f = self.freq
        cum = 0
        for i in range(sym):
            cum += f[i]
        enc.encode_freq(cum, cum + f[sym], self.total)
        self._bump(sym)

    def decode(self, dec: ArithDecoder) -> int:
        t = dec.get_target(self.total)
        f = self.freq
        cum = 0
        for sym, w in enumerate(f):
            nxt = cum + w
            if t < nxt:
                dec.consume_freq(cum, nxt, self.total)
                self._bump(sym)
                return sym
            cum = nxt
        raise ValueError("AdaptiveModel decode target out of range")

    def encode_excl(self, enc: ArithEncoder, sym: int, excl_mask: int) -> None:
        """Encode `sym` excluding any symbol `i` with `(excl_mask >> i) & 1`."""
        f = self.freq
        cum = 0
        tot = 0
        for i, w in enumerate(f):
            if (excl_mask >> i) & 1:
                continue
            if i < sym:
                cum += w
            tot += w
        enc.encode_freq(cum, cum + f[sym], tot)
        self._bump(sym)

    def decode_excl(self, dec: ArithDecoder, excl_mask: int) -> int:
        f = self.freq
        tot = 0
        for i, w in enumerate(f):
            if not ((excl_mask >> i) & 1):
                tot += w
        t = dec.get_target(tot)
        cum = 0
        for sym, w in enumerate(f):
            if (excl_mask >> sym) & 1:
                continue
            nxt = cum + w
            if t < nxt:
                dec.consume_freq(cum, nxt, tot)
                self._bump(sym)
                return sym
            cum = nxt
        raise ValueError("AdaptiveModel decode_excl target out of range")


class BlendedOpcodeModel:
    """Hierarchical Order-1 Markov + per-file global adaptive opcode model.

    Blends each context's transition counts with a shared per-file global
    frequency table so even tiny 15-40 instruction programs adapt immediately
    to their opcode mix while retaining sharp Order-1 transition priors.
    """

    __slots__ = ("ctx_freq", "ctx_tot", "glob_freq", "glob_tot", "c_step", "g_step", "max_tot")

    def __init__(
        self,
        ctx_priors: list[list[int]],
        c_step: int = 4,
        g_step: int = 5,
        max_tot: int = 4096,
    ) -> None:
        self.ctx_freq = [list(p) for p in ctx_priors]
        self.ctx_tot = [sum(p) for p in ctx_priors]
        self.glob_freq = [0] * len(ctx_priors[0])
        self.glob_tot = 0
        self.c_step = c_step
        self.g_step = g_step
        self.max_tot = max_tot

    def _bump(self, ctx: int, sym: int) -> None:
        cf = self.ctx_freq[ctx]
        cf[sym] += self.c_step
        self.ctx_tot[ctx] += self.c_step
        if self.ctx_tot[ctx] >= self.max_tot:
            tot = 0
            for i in range(len(cf)):
                v = (cf[i] + 1) >> 1
                cf[i] = v
                tot += v
            self.ctx_tot[ctx] = tot
        gf = self.glob_freq
        gf[sym] += self.g_step
        self.glob_tot += self.g_step
        if self.glob_tot >= self.max_tot:
            tot = 0
            for i in range(len(gf)):
                v = gf[i] >> 1
                gf[i] = v
                tot += v
            self.glob_tot = tot

    def encode(self, enc: ArithEncoder, ctx: int, sym: int) -> None:
        cf = self.ctx_freq[ctx]
        gf = self.glob_freq
        tot = self.ctx_tot[ctx] + self.glob_tot
        cum = 0
        for i in range(sym):
            cum += cf[i] + gf[i]
        w = cf[sym] + gf[sym]
        enc.encode_freq(cum, cum + w, tot)
        self._bump(ctx, sym)

    def decode(self, dec: ArithDecoder, ctx: int) -> int:
        cf = self.ctx_freq[ctx]
        gf = self.glob_freq
        tot = self.ctx_tot[ctx] + self.glob_tot
        t = dec.get_target(tot)
        cum = 0
        for sym in range(len(cf)):
            nxt = cum + cf[sym] + gf[sym]
            if t < nxt:
                dec.consume_freq(cum, nxt, tot)
                self._bump(ctx, sym)
                return sym
            cum = nxt
        raise ValueError("BlendedOpcodeModel decode target out of range")


class BlendedCharModel:
    """Blended Order-1 exact-byte + 7-class coarse + global adaptive string model.

    Uses zero sample-specific phrases: combines universal Latin/C-format coarse
    transition priors with within-file exact previous-byte bigram adaptation and
    global character frequency adaptation.
    """

    __slots__ = ("coarse", "coarse_tot", "glob", "glob_tot", "bigrams", "b_step", "g_step")

    def __init__(self, coarse_priors: list[list[int]], b_step: int = 8, g_step: int = 3) -> None:
        self.coarse = [list(p) for p in coarse_priors]
        self.coarse_tot = [sum(p) for p in coarse_priors]
        self.glob = [0] * len(coarse_priors[0])
        self.glob_tot = 0
        self.bigrams: dict[int, tuple[list[int], int]] = {}
        self.b_step = b_step
        self.g_step = g_step

    def _bump(self, prev_b: int, sym: int) -> None:
        gf = self.glob
        gf[sym] += self.g_step
        self.glob_tot += self.g_step
        entry = self.bigrams.get(prev_b)
        if entry is None:
            bf = [0] * len(gf)
            bf[sym] = self.b_step
            self.bigrams[prev_b] = (bf, self.b_step)
        else:
            bf, bt = entry
            bf[sym] += self.b_step
            self.bigrams[prev_b] = (bf, bt + self.b_step)

    def encode(self, enc: ArithEncoder, pctx: int, prev_b: int, sym: int) -> None:
        cf = self.coarse[pctx]
        gf = self.glob
        entry = self.bigrams.get(prev_b)
        if entry is None:
            tot = self.coarse_tot[pctx] + self.glob_tot
            cum = 0
            for i in range(sym):
                cum += cf[i] + gf[i]
            w = cf[sym] + gf[sym]
        else:
            bf, bt = entry
            tot = self.coarse_tot[pctx] + self.glob_tot + bt
            cum = 0
            for i in range(sym):
                cum += cf[i] + gf[i] + bf[i]
            w = cf[sym] + gf[sym] + bf[sym]
        enc.encode_freq(cum, cum + w, tot)
        self._bump(prev_b, sym)

    def decode(self, dec: ArithDecoder, pctx: int, prev_b: int) -> int:
        cf = self.coarse[pctx]
        gf = self.glob
        entry = self.bigrams.get(prev_b)
        if entry is None:
            tot = self.coarse_tot[pctx] + self.glob_tot
            t = dec.get_target(tot)
            cum = 0
            for sym in range(len(cf)):
                nxt = cum + cf[sym] + gf[sym]
                if t < nxt:
                    dec.consume_freq(cum, nxt, tot)
                    self._bump(prev_b, sym)
                    return sym
                cum = nxt
        else:
            bf, bt = entry
            tot = self.coarse_tot[pctx] + self.glob_tot + bt
            t = dec.get_target(tot)
            cum = 0
            for sym in range(len(cf)):
                nxt = cum + cf[sym] + gf[sym] + bf[sym]
                if t < nxt:
                    dec.consume_freq(cum, nxt, tot)
                    self._bump(prev_b, sym)
                    return sym
                cum = nxt
        raise ValueError("BlendedCharModel decode target out of range")


# ============================================================================
# 3. X86C v2 Two-Level Semantic Opcode & Operand Alphabets
# ============================================================================

# Level-1 Hot Opcodes (23 symbols: 0..21 hot + 22 ESC_EXT)
V2_END_TEXT = 0
V2_LOCAL_LABEL = 1
V2_M_PROLOGUE_FRAME = 2       # pushl %ebp; movl %esp, %ebp
V2_M_LEAVE_RET = 3            # leave; ret
V2_M_ZERO_EAX_LEAVE_RET = 4   # xorl %eax, %eax; leave; ret
V2_M_ZERO_EAX_RET = 5         # xorl %eax, %eax; ret
V2_M_EXIT0 = 6                # movl $1, %eax; xorl %ebx, %ebx; int $0x80
V2_M_EXIT_IMM0 = 7            # movl $1, %eax; movl $0, %ebx; int $0x80
V2_M_ZERO_REG = 8             # xorl %r, %r
V2_M_PUSH_CALL_CLEANUP = 9    # pushl $sym; call tgt; addl $(w*4), %esp
V2_M_CALL_CLEANUP = 10        # call tgt; addl $(w*4), %esp
V2_M_TEST_SELF_JCC = 11       # testl %r, %r; jcc tgt
V2_M_CMP_JCC = 12             # cmpl op1, op2; jcc tgt
V2_MOVL = 13
V2_PUSHL = 14
V2_POPL = 15
V2_ALU_L = 16                 # addl, subl, cmpl, andl, orl, xorl, adcl, sbbl
V2_ADD_SP = 17                # addl/subl $(w*4), %esp
V2_UNARY_L = 18               # incl, decl, negl, notl, mull, divl, idivl
V2_CALL = 19
V2_JMP = 20
V2_JCC = 21
V2_ESC_EXT = 22               # Escape to Level-2 Extended ISA table
V2_NUM_HOT_OPS = 23

# Level-2 Extended ISA Opcodes (21 symbols, behind V2_ESC_EXT)
V2X_NAMED_LABEL = 0
V2X_M_PROLOGUE_CALLEE = 1     # pushl %ebx; pushl %esi; pushl %edi
V2X_M_CALLEE_RET = 2          # popl %edi; popl %esi; popl %ebx; ret
V2X_M_WRITE_STDOUT = 3        # movl $4, %eax; movl $1, %ebx
V2X_M_DEC_JNE = 4             # decl %r; jne tgt
V2X_TESTL = 5
V2X_IMULL = 6
V2X_SHIFT_L = 7
V2X_BITOP_L = 8
V2X_LEAL = 9
V2X_XCHG = 10
V2X_MOVX = 11
V2X_GP8_16 = 12
V2X_LOOP = 13
V2X_SETCC = 14
V2X_CMOVCC = 15
V2X_ZERO_OP = 16
V2X_FPU = 17
V2X_SSE = 18
V2X_ALIGN = 19
V2X_GEN_INSN = 20
V2X_INSN_LZ = 21              # Instruction-stream LZ77 backreference (2..17 instructions)
V2_NUM_EXT_OPS = 22

# 10 coarse Markov context states (lean enough to adapt even on 15-insn functions!)
_CTX_START = 0
_CTX_LABEL = 1
_CTX_MOV = 2
_CTX_PUSH = 3
_CTX_POP = 4
_CTX_CMP_TEST = 5
_CTX_ALU = 6
_CTX_CALL = 7
_CTX_BRANCH = 8
_CTX_EXT = 9
_NUM_OP_CTXS = 10

_HOT_TO_CTX: tuple[int, ...] = (
    _CTX_EXT,       # 0 END
    _CTX_LABEL,     # 1 LOCAL_LABEL
    _CTX_ALU,       # 2 M_PROLOGUE_FRAME
    _CTX_BRANCH,    # 3 M_LEAVE_RET
    _CTX_BRANCH,    # 4 M_ZERO_EAX_LEAVE_RET
    _CTX_BRANCH,    # 5 M_ZERO_EAX_RET
    _CTX_BRANCH,    # 6 M_EXIT0
    _CTX_BRANCH,    # 7 M_EXIT_IMM0
    _CTX_MOV,       # 8 M_ZERO_REG
    _CTX_CALL,      # 9 M_PUSH_CALL_CLEANUP
    _CTX_CALL,      # 10 M_CALL_CLEANUP
    _CTX_BRANCH,    # 11 M_TEST_SELF_JCC
    _CTX_BRANCH,    # 12 M_CMP_JCC
    _CTX_MOV,       # 13 MOVL
    _CTX_PUSH,      # 14 PUSHL
    _CTX_POP,       # 15 POPL
    _CTX_ALU,       # 16 ALU_L (cmpl overrides to _CTX_CMP_TEST)
    _CTX_PUSH,      # 17 ADD_SP (often precedes pushl sequence or follows call)
    _CTX_ALU,       # 18 UNARY_L
    _CTX_CALL,      # 19 CALL
    _CTX_BRANCH,    # 20 JMP
    _CTX_BRANCH,    # 21 JCC
    _CTX_EXT,       # 22 ESC_EXT
)

V2_ALU_OPS: tuple[str, ...] = ("addl", "subl", "cmpl", "andl", "orl", "xorl", "adcl", "sbbl")
V2_ALU_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_ALU_OPS)}

V2_UNARY_OPS: tuple[str, ...] = ("incl", "decl", "negl", "notl", "mull", "divl", "idivl")
V2_UNARY_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_UNARY_OPS)}

V2_SHIFT_OPS: tuple[str, ...] = ("shll", "shrl", "sarl", "roll", "rorl", "rcll", "rcrl")
V2_SHIFT_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_SHIFT_OPS)}

V2_BIT_OPS: tuple[str, ...] = ("bsfl", "bsrl", "popcntl", "btl", "btsl", "btrl", "btcl")
V2_BIT_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_BIT_OPS)}

V2_MOVX_OPS: tuple[str, ...] = ("movzbl", "movzwl", "movzbw", "movsbl", "movswl", "movsbw")
V2_MOVX_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_MOVX_OPS)}

V2_LOOP_OPS: tuple[str, ...] = ("loop", "loope", "loopne", "jecxz")
V2_LOOP_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_LOOP_OPS)}

V2_GP8_16_OPS: tuple[str, ...] = (
    "movb", "movw", "addb", "addw", "subb", "subw", "cmpb", "cmpw",
    "testb", "testw", "andb", "andw", "orb", "orw", "xorb", "xorw",
    "incb", "incw", "decb", "decw", "negb", "negw", "notb", "notw",
    "pushw", "popw", "shlb", "shlw", "shrb", "shrw", "sarb", "sarw",
)
V2_GP8_16_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_GP8_16_OPS)}

V2_ZERO_OPS: tuple[str, ...] = (
    "ret", "leave", "int80", "cltd", "nop", "pushal", "popal", "cpuid",
    "clc", "stc", "cld", "std", "cwtl", "cbtw",
    "movsb", "movsw", "movsl", "stosb", "stosw", "stosl",
    "lodsb", "lodsw", "lodsl", "scasb", "scasw", "scasl",
    "cmpsb", "cmpsw", "cmpsl",
)
V2_ZERO_OP_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_ZERO_OPS)}

V2_FPU_OPS: tuple[str, ...] = (
    "flds", "fldl", "fstps", "fstpl", "fsts", "fstl",
    "fildl", "filds", "fildq", "fistl", "fistpl",
    "fxch", "fldz", "fld1", "fldpi",
    "fadd", "fadds", "faddl", "faddp",
    "fsub", "fsubs", "fsubl", "fsubp", "fsubrs", "fsubrl", "fsubrp",
    "fmul", "fmuls", "fmull", "fmulp",
    "fdiv", "fdivs", "fdivl", "fdivp", "fdivrs", "fdivrl", "fdivrp",
    "fsqrt", "fabs", "fchs", "fucomip", "fcomip", "fucomp", "fucom",
)
V2_FPU_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_FPU_OPS)}

V2_SSE_OPS: tuple[str, ...] = (
    "movss", "movsd", "movaps", "movups", "movapd", "movupd", "movd", "movq",
    "addss", "addsd", "subss", "subsd", "mulss", "mulsd", "divss", "divsd",
    "sqrtss", "sqrtsd", "minss", "minsd", "maxss", "maxsd",
    "ucomiss", "ucomisd", "comiss", "comisd",
    "xorps", "xorpd", "andps", "andpd", "orps", "orpd",
    "cvtss2sd", "cvtsd2ss", "cvtsi2ss", "cvtsi2sd",
    "cvttss2si", "cvttsd2si", "cvtss2si", "cvtsd2si",
)
V2_SSE_TO_ID: dict[str, int] = {m: i for i, m in enumerate(V2_SSE_OPS)}

REG8_NAMES: tuple[str, ...] = ("al", "cl", "dl", "bl", "ah", "ch", "dh", "bh")
REG8_TO_ID: dict[str, int] = {r: i for i, r in enumerate(REG8_NAMES)}

REG16_NAMES: tuple[str, ...] = ("ax", "cx", "dx", "bx", "sp", "bp", "si", "di")
REG16_TO_ID: dict[str, int] = {r: i for i, r in enumerate(REG16_NAMES)}

ST_NAMES: tuple[str, ...] = ("st(0)", "st(1)", "st(2)", "st(3)", "st(4)", "st(5)", "st(6)", "st(7)")
ST_TO_ID: dict[str, int] = {r: i for i, r in enumerate(ST_NAMES)}

# Data/Rodata/BSS item tags (local label fused via 1-bit flag on each item!)
SEC_END = 0
SEC_ASCIZ = 1
SEC_ASCII = 2
SEC_LONGS = 3
SEC_WORDS = 4
SEC_BYTES = 5
SEC_QUADS = 6
SEC_FLOATS = 7
SEC_DOUBLES = 8
SEC_SPACE = 9
SEC_ALIGN = 10
SEC_GEN_DATA = 11
SEC_EQU = 12
SEC_BARE_LABEL = 13  # Rare: named label or trailing label without following data item
SEC_NUM_TAGS = 14

# Exact small-integer direct lookup table (12 most universal x86 constants)
_SMALL_INTS: tuple[int, ...] = (0, 1, -1, 2, -2, 3, 4, -4, 8, 10, 12, 16)
_SMALL_INT_TO_ID: dict[int, int] = {v: i for i, v in enumerate(_SMALL_INTS)}
_SINT_CLS_POW2 = 12
_SINT_CLS_POW2M1 = 13
_SINT_CLS_MRU = 14
_SINT_CLS_BL_BASE = 15  # 15..22 -> bit_length 3..10
_SINT_CLS_WIDE = 23
_SINT_NUM_CLS = 24

# Tight dedicated tables for branch deltas, stack word slots, and small array/space counts
_DELTA_SMALL: tuple[int, ...] = (0, -1, 1, 2, -2, 3, -3)
_DELTA_SMALL_TO_ID: dict[int, int] = {v: i for i, v in enumerate(_DELTA_SMALL)}

_STACK_SMALL: tuple[int, ...] = (0, 1, 2, 3, 4, -1, -2, -3, -4, 5, 6)
_STACK_SMALL_TO_ID: dict[int, int] = {v: i for i, v in enumerate(_STACK_SMALL)}
_STACK_NEG_MASK = (1 << 5) | (1 << 6) | (1 << 7) | (1 << 8)
_STACK_NONPOS_MASK = _STACK_NEG_MASK | 1

# General ASCII / UTF-8 unified Order-1 string alphabet (50 direct chars + 1 ESC_RARE)
_STR_LOWER = b"earitnsulcodmpbgvfzhjkqxwy"
_STR_UPPER = b"AEIOURSTNLCMDPBGFHVWXYZJKQ"
_STR_UNIFIED = b" " + _STR_LOWER + b"\n%.,:=-0123456789()/<>_"  # len = 50
_STR_UNIFIED_IDX = {b: i for i, b in enumerate(_STR_UNIFIED)}
_STR_ESC_RARE = len(_STR_UNIFIED)  # 50
_STR_UPPER_IDX = {b: i for i, b in enumerate(_STR_UPPER)}
_STR_VOWELS = frozenset(b"aeiouAEIOU")
_STR_DIGITS = frozenset(b"0123456789")
_STR_PCT_FOLLOW = b"dulsfgxc0.h%p"
_STR_PCT_IDX = {b: i for i, b in enumerate(_STR_PCT_FOLLOW)}
_STR_ID_CHARS = b"abcdefghijklmnopqrstuvwxyz_0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ.$@"
_STR_ID_IDX = {b: i for i, b in enumerate(_STR_ID_CHARS)}


# ============================================================================
# 4. Shared Context Bank & MRU State Trackers
# ============================================================================


class _V2ContextBank:
    """Deterministic multi-context adaptive probability models for `X86C v2`."""

    def __init__(self) -> None:
        # Header & section structure
        self.bit_std_main = BitModel(p0=1, p1=8, step=2)
        self.n_ext_syms = AdaptiveModel(6, priors=[10, 14, 6, 4, 2, 1], step=2)  # 0..4, 5=escape
        self.sec_mask = AdaptiveModel(8, priors=[6, 4, 14, 12, 14, 6, 4, 2], step=2)
        self.bit_has_text = BitModel(1, 32)
        self.bit_has_other = BitModel(32, 1)
        self.bit_is_libc_sym = BitModel(1, 10, step=2)
        libc_hot = {
            "main": 24, "printf": 48, "scanf": 32, "puts": 20,
            "putchar": 6, "getchar": 6, "fgets": 4, "fflush": 4,
            "stdin": 3, "stdout": 2, "malloc": 4, "calloc": 4,
            "free": 4, "exit": 4, "strlen": 3, "strcmp": 3,
            "sqrtf": 2, "logf": 2, "expf": 2, "log2f": 2,
        }
        self.libc_sym = AdaptiveModel(
            len(UNIVERSAL_LIBC_SYMS),
            priors=[libc_hot.get(s, 1) for s in UNIVERSAL_LIBC_SYMS],
            step=4,
        )
        self.vis_dir = AdaptiveModel(len(VISIBILITY_DIRECTIVES) + 1)

        # Fused local-label bit before data/rodata/bss items (almost always 1!)
        self.bit_item_has_lbl = [
            BitModel(1, 10, step=2),  # rodata
            BitModel(1, 8, step=2),   # data
            BitModel(1, 8, step=2),   # bss
        ]
        self.sec_tag_rodata = AdaptiveModel(
            SEC_NUM_TAGS, priors=[24, 60, 6, 4, 1, 1, 1, 4, 4, 1, 4, 1, 1, 1], step=8
        )
        self.sec_tag_data = AdaptiveModel(
            SEC_NUM_TAGS, priors=[24, 18, 4, 48, 6, 6, 2, 12, 6, 6, 8, 1, 1, 1], step=8
        )
        self.sec_tag_bss = AdaptiveModel(
            SEC_NUM_TAGS, priors=[24, 1, 1, 1, 1, 1, 1, 1, 1, 64, 8, 1, 1, 1], step=8
        )

        # Level-1 Blended Hierarchical Order-1 Markov hot opcode model (23 syms)
        # Non-rare priors scaled 2x so context-rare ops (weight 1) waste <4% mass.
        hot_base = [
            1,   # 0 END_TEXT
            10,  # 1 LOCAL_LABEL
            1,   # 2 M_PROLOGUE_FRAME
            1,   # 3 M_LEAVE_RET
            1,   # 4 M_ZERO_EAX_LEAVE_RET
            1,   # 5 M_ZERO_EAX_RET
            1,   # 6 M_EXIT0
            1,   # 7 M_EXIT_IMM0
            6,   # 8 M_ZERO_REG
            4,   # 9 M_PUSH_CALL_CLEANUP
            4,   # 10 M_CALL_CLEANUP
            4,   # 11 M_TEST_SELF_JCC
            8,   # 12 M_CMP_JCC
            28,  # 13 MOVL
            16,  # 14 PUSHL
            4,   # 15 POPL
            14,  # 16 ALU_L
            6,   # 17 ADD_SP
            6,   # 18 UNARY_L
            4,   # 19 CALL
            4,   # 20 JMP
            4,   # 21 JCC
            12,  # 22 ESC_EXT
        ]
        ctx_priors: list[list[int]] = []
        for ctx in range(_NUM_OP_CTXS):
            pr = list(hot_base)
            if ctx == _CTX_START:
                pr[V2_M_PROLOGUE_FRAME] = 36
                pr[V2_MOVL] = 36
                pr[V2_M_ZERO_REG] = 16
                pr[V2_PUSHL] = 20
                pr[V2_ADD_SP] = 12
                pr[V2_LOCAL_LABEL] = 4
                pr[V2_ESC_EXT] = 20
            elif ctx == _CTX_LABEL:
                pr[V2_MOVL] = 36
                pr[V2_M_PROLOGUE_FRAME] = 16
                pr[V2_PUSHL] = 20
                pr[V2_ALU_L] = 16
                pr[V2_M_CMP_JCC] = 16
                pr[V2_UNARY_L] = 12
                pr[V2_POPL] = 12
                pr[V2_ADD_SP] = 10
                pr[V2_M_EXIT_IMM0] = 14
                pr[V2_M_EXIT0] = 14
                pr[V2_M_LEAVE_RET] = 14
                pr[V2_M_ZERO_EAX_LEAVE_RET] = 14
                pr[V2_LOCAL_LABEL] = 4
                pr[V2_ESC_EXT] = 16
            elif ctx == _CTX_MOV:
                pr[V2_MOVL] = 48
                pr[V2_PUSHL] = 24
                pr[V2_ALU_L] = 24
                pr[V2_M_CMP_JCC] = 20
                pr[V2_M_TEST_SELF_JCC] = 12
                pr[V2_M_PUSH_CALL_CLEANUP] = 16
                pr[V2_UNARY_L] = 12
                pr[V2_LOCAL_LABEL] = 14
                pr[V2_ESC_EXT] = 20
            elif ctx == _CTX_PUSH:
                pr[V2_PUSHL] = 52
                pr[V2_M_PUSH_CALL_CLEANUP] = 40
                pr[V2_M_CALL_CLEANUP] = 30
                pr[V2_CALL] = 22
                pr[V2_MOVL] = 12
                pr[V2_LOCAL_LABEL] = 4
                pr[V2_ESC_EXT] = 12
            elif ctx == _CTX_POP:
                pr[V2_POPL] = 40
                pr[V2_M_LEAVE_RET] = 22
                pr[V2_M_ZERO_EAX_RET] = 22
                pr[V2_ESC_EXT] = 22
                pr[V2_MOVL] = 12
            elif ctx == _CTX_CMP_TEST:
                pr[V2_JCC] = 76
                pr[V2_ESC_EXT] = 28
                pr[V2_MOVL] = 8
                pr[V2_LOCAL_LABEL] = 2
            elif ctx == _CTX_ALU:
                pr[V2_MOVL] = 32
                pr[V2_ALU_L] = 28
                pr[V2_M_CMP_JCC] = 24
                pr[V2_UNARY_L] = 16
                pr[V2_PUSHL] = 16
                pr[V2_JCC] = 12
                pr[V2_M_TEST_SELF_JCC] = 12
                pr[V2_LOCAL_LABEL] = 16
                pr[V2_ESC_EXT] = 20
            elif ctx == _CTX_CALL:
                pr[V2_MOVL] = 32
                pr[V2_ADD_SP] = 28
                pr[V2_M_ZERO_EAX_LEAVE_RET] = 22
                pr[V2_M_ZERO_EAX_RET] = 22
                pr[V2_M_CMP_JCC] = 20
                pr[V2_M_TEST_SELF_JCC] = 16
                pr[V2_PUSHL] = 20
                pr[V2_M_PUSH_CALL_CLEANUP] = 20
                pr[V2_M_EXIT0] = 18
                pr[V2_M_EXIT_IMM0] = 18
                pr[V2_M_LEAVE_RET] = 18
                pr[V2_LOCAL_LABEL] = 14
                pr[V2_ESC_EXT] = 16
            elif ctx == _CTX_BRANCH:
                pr[V2_LOCAL_LABEL] = 48
                pr[V2_END_TEXT] = 40
                pr[V2_MOVL] = 24
                pr[V2_PUSHL] = 12
                pr[V2_ESC_EXT] = 20
            elif ctx == _CTX_EXT:
                pr[V2_ESC_EXT] = 56
                pr[V2_MOVL] = 24
                pr[V2_JCC] = 20
                pr[V2_LOCAL_LABEL] = 16
                pr[V2_ALU_L] = 16
                pr[V2_PUSHL] = 12
                pr[V2_POPL] = 12
                pr[V2_END_TEXT] = 14
            ctx_priors.append(pr)
        self.op_model = BlendedOpcodeModel(ctx_priors, c_step=10, g_step=5)

        # Level-2 shared adaptive extended-ISA opcode table (adapts in 1-2 insns per file!)
        self.ext_op = AdaptiveModel(
            V2_NUM_EXT_OPS,
            priors=[4, 2, 2, 2, 3, 2, 4, 5, 3, 5, 3, 4, 5, 4, 3, 3, 10, 6, 6, 1, 1, 5],
            step=8,
        )
        self.insn_lz_len = AdaptiveModel(
            16, priors=[14, 10, 8, 6, 4, 3, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1], step=3
        )
        self.bit_insn_lz_near = BitModel(1, 3, step=2)

        # Opcode-conditioned operand-form models
        self.movl_form = AdaptiveModel(
            13, priors=[10, 14, 10, 8, 6, 6, 3, 3, 3, 3, 6, 4, 2], step=5
        )
        self.push_form = AdaptiveModel(6, priors=[16, 10, 6, 3, 3, 3], step=5)
        self.pop_form = BitModel(10, 1)
        self.alu_op = AdaptiveModel(len(V2_ALU_OPS), priors=[14, 10, 10, 4, 3, 3, 2, 2], step=5)
        self.alu_form = AdaptiveModel(8, priors=[16, 10, 5, 4, 3, 4, 3, 2], step=5)
        self.cmp_jcc_form = AdaptiveModel(5, priors=[12, 8, 8, 6, 4], step=5)  # imm,r; r,r; imm,sym; sym,r; op,op
        self.test_form = AdaptiveModel(3, priors=[6, 4, 2], step=4)
        self.unary_op = AdaptiveModel(len(V2_UNARY_OPS), priors=[10, 6, 3, 2, 3, 6, 2], step=4)
        self.unary_is_mem = BitModel(8, 2)
        self.imul_form = AdaptiveModel(6, priors=[2, 3, 4, 3, 3, 2], step=4)
        self.shift_op = AdaptiveModel(len(V2_SHIFT_OPS), priors=[5, 6, 2, 2, 2, 1, 1], step=5)
        self.shift_cnt_form = AdaptiveModel(3, priors=[5, 3, 5], step=4)
        self.shift_is_mem = BitModel(10, 1)
        self.bit_op = AdaptiveModel(len(V2_BIT_OPS), step=4)
        self.bit_form = AdaptiveModel(3, priors=[5, 5, 2], step=4)
        self.xchg_size = AdaptiveModel(3, priors=[6, 2, 2], step=4)
        self.xchg_is_mem = BitModel(10, 1)
        self.movx_op = AdaptiveModel(len(V2_MOVX_OPS), priors=[5, 3, 1, 3, 3, 1], step=4)
        self.movx_src_is_mem = BitModel(3, 6)
        gp8_hot = {"movb": 10, "movw": 6, "addb": 5, "subb": 4, "cmpb": 8, "cmpw": 4, "testb": 3, "andb": 3, "orb": 3, "xorb": 3, "incb": 3, "decb": 3}
        self.gp8_16_op = AdaptiveModel(
            len(V2_GP8_16_OPS), priors=[gp8_hot.get(m, 1) for m in V2_GP8_16_OPS], step=5
        )
        self.gp8_16_form = AdaptiveModel(5, priors=[6, 6, 5, 3, 2], step=4)
        self.call_form = AdaptiveModel(3, priors=[14, 4, 1], step=4)
        self.jmp_form = BitModel(16, 1)
        self.cc4 = AdaptiveModel(16, priors=[22, 26, 8, 6, 8, 12, 8, 8, 8, 6, 4, 4, 1, 1, 1, 1], step=6)
        self.loop_op = AdaptiveModel(len(V2_LOOP_OPS), priors=[8, 2, 2, 3], step=4)
        self.setcc_is_mem = BitModel(10, 1)
        self.cmov_is_mem = BitModel(8, 2)
        self.zero_op = AdaptiveModel(
            len(V2_ZERO_OPS),
            priors=[12, 3, 5, 3, 3, 2, 2, 2, 2, 1, 3, 1, 2, 1] + [2] * (len(V2_ZERO_OPS) - 14),
            step=4,
        )
        self.rep_pfx = AdaptiveModel(4, priors=[14, 3, 2, 2], step=3)
        fpu_hot = {"flds": 8, "fldl": 6, "fstps": 8, "fstpl": 8, "fildl": 5, "fistpl": 4, "fxch": 3, "fldz": 4, "fld1": 4, "faddp": 5, "fsubp": 4, "fmulp": 5, "fdivp": 4, "fadds": 3, "faddl": 3, "fmuls": 3, "fmull": 3, "fsqrt": 3, "fcomip": 3, "fucomip": 3}
        self.fpu_op = AdaptiveModel(
            len(V2_FPU_OPS), priors=[fpu_hot.get(m, 1) for m in V2_FPU_OPS], step=5
        )
        self.fpu_form = AdaptiveModel(5, priors=[6, 10, 3, 2, 2], step=4)
        sse_hot = {"movss": 10, "movsd": 10, "addss": 5, "addsd": 5, "subss": 4, "subsd": 4, "mulss": 5, "mulsd": 5, "divss": 4, "divsd": 4, "sqrtss": 3, "sqrtsd": 3, "ucomiss": 6, "ucomisd": 6, "xorps": 5, "xorpd": 5, "cvtss2sd": 5, "cvtsd2ss": 5, "cvtsi2ss": 5, "cvtsi2sd": 4, "cvttss2si": 4, "cvttsd2si": 3}
        self.sse_op = AdaptiveModel(
            len(V2_SSE_OPS), priors=[sse_hot.get(m, 1) for m in V2_SSE_OPS], step=5
        )
        self.sse_form = AdaptiveModel(6, priors=[10, 8, 6, 3, 3, 2], step=4)

        # 1-slot dataflow producer recency for src + ABI-skewed GP32 register models
        self.bit_reg_same_src = BitModel(2, 2, step=2)
        self.reg32_src = AdaptiveModel(8, priors=[22, 10, 10, 8, 1, 1, 9, 8], step=6)
        self.reg32_dst = AdaptiveModel(8, priors=[24, 10, 10, 8, 1, 1, 9, 8], step=6)
        self.reg32_zero = AdaptiveModel(8, priors=[16, 6, 16, 6, 1, 1, 6, 6], step=4)
        self.reg32_cnt = AdaptiveModel(8, priors=[6, 14, 4, 10, 1, 1, 10, 10], step=4)
        self.reg32_pop = AdaptiveModel(8, priors=[6, 4, 4, 10, 1, 8, 10, 10], step=4)
        self.reg32_base = AdaptiveModel(8, priors=[8, 3, 4, 6, 12, 14, 6, 6], step=4)
        self.reg32_idx = AdaptiveModel(8, priors=[6, 6, 6, 4, 1, 1, 6, 6], step=4)
        self.reg8 = AdaptiveModel(8, priors=[8, 5, 4, 4, 2, 1, 1, 1], step=3)
        self.reg16 = AdaptiveModel(8, priors=[8, 4, 4, 4, 1, 1, 2, 2], step=3)
        self.reg_xmm = AdaptiveModel(8, priors=[12, 8, 3, 2, 1, 1, 1, 1], step=4)
        self.reg_st = AdaptiveModel(8, priors=[5, 6, 2, 1, 1, 1, 1, 1], step=3)
        self.scale_bits = AdaptiveModel(4, priors=[3, 2, 10, 2], step=4)
        self.last_reg32: int = 0  # eax

        # Memory operand shape model
        self.mem_shape = AdaptiveModel(9, priors=[10, 3, 8, 10, 6, 4, 4, 3, 2], step=4)
        self.mem_has_seg = BitModel(32, 1)

        # Tight dedicated models for branch deltas (8), stack word slots (12), small lengths (8)
        self.delta_small = AdaptiveModel(8, priors=[14, 14, 14, 6, 5, 3, 2, 2], step=5)
        self.stack_small = AdaptiveModel(12, priors=[8, 10, 12, 8, 6, 6, 6, 4, 4, 3, 3, 4], step=5)
        self.arr_len = AdaptiveModel(8, priors=[18, 6, 4, 4, 3, 3, 2, 4], step=4)       # 1..7, 8=esc
        self.space_words = AdaptiveModel(8, priors=[20, 6, 3, 4, 2, 2, 2, 6], step=4)   # 1..7, 8=esc

        # Smart signed-int models (24 classes: 12 exact small + pow2(k>=6) + pow2m1(k>=6) + mru + bl2..9 + wide)
        imm_p = [26, 26, 6, 8, 2, 5, 12, 2, 10, 6, 4, 5, 3, 3, 8, 8, 10, 8, 5, 3, 3, 2, 1, 4]
        dat_p = [20, 18, 6, 8, 2, 6, 10, 2, 8, 6, 4, 5, 3, 3, 5, 8, 10, 8, 5, 4, 4, 3, 2, 6]
        self.sint_imm = AdaptiveModel(_SINT_NUM_CLS, priors=imm_p, step=6)
        self.sint_data = AdaptiveModel(_SINT_NUM_CLS, priors=dat_p, step=6)
        # Skewed exponent models for k in 6..31 (26 values) and wide bit-length bl in 10..32 (23 values)
        p2_p = [6, 6, 8, 4, 6, 2, 4, 2, 2, 4, 6, 2, 1, 1, 2, 1, 1, 1, 4, 1, 1, 1, 1, 1, 2, 6]
        self.pow2_k = AdaptiveModel(26, priors=p2_p, step=3)
        self.pow2m1_k = AdaptiveModel(26, priors=p2_p, step=3)
        self.wide_bl = AdaptiveModel(
            23,
            priors=[6, 5, 5, 4, 4, 4, 4, 3, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 5, 5],
            step=3,
        )
        self.int_mru: list[int] = []  # up to 12 recent non-trivial integers
        self.int_mru_idx = AdaptiveModel(12, priors=[10, 6, 4, 3, 2, 2, 2, 1, 1, 1, 1, 1], step=3)
        self.bit_sign = BitModel(6, 1, step=2)
        self.bit_stack_align4 = BitModel(1, 14, step=2)
        self.bit_space_align4 = BitModel(1, 10, step=2)
        self.bit_data_is_sym = BitModel(16, 1, step=2)
        self.bit_data_use_delta = BitModel(3, 2, step=2)
        self.bit_sym_has_addend = BitModel(24, 1, step=2)

        # Symbol space selector + dynamic adaptive per-file symbol tables
        self.sym_space = AdaptiveModel(3, priors=[28, 3, 1], step=4)
        self.data_sym_model: AdaptiveModel | None = None
        self.pres_sym_model: AdaptiveModel | None = None
        self.call_sym_model: AdaptiveModel | None = None

        # Float trailing-zero prefix count
        self.f32_nz = AdaptiveModel(5, priors=[4, 3, 6, 3, 6], step=2)
        self.f64_nz = AdaptiveModel(9, priors=[4, 2, 6, 3, 2, 2, 2, 2, 6], step=2)

        # General Unified 51-Symbol Blended Order-1 String / UTF-8 Model (7 coarse + exact bigrams)
        self.bit_str_is_cfmt = BitModel(3, 4, step=2)
        self.cfmt_id = AdaptiveModel(
            len(UNIVERSAL_C_FORMATS),
            priors=[10, 8, 6, 5, 4, 5, 4, 4, 5, 3] + [2] * (len(UNIVERSAL_C_FORMATS) - 10),
            step=4,
        )
        # Compact string/identifier length (0..14 direct, 15 = escape to sint_data)
        self.str_len = AdaptiveModel(
            16, priors=[1, 3, 4, 6, 6, 5, 6, 5, 5, 4, 4, 3, 3, 3, 3, 14], step=3
        )
        # Unified char coarse priors (7 contexts, 3x letter/space scale vs rare post-letter digits/brackets):
        # [space] + [26 lower "earitnsulcodmpbgvfzhjkqxwy"] + [\n % . , : = -] + [0..9] + [( ) / < > _] + [ESC_RARE]
        p_sp = [2] + [6, 9, 9, 6, 6, 9, 9, 6, 6, 9, 6, 9, 9, 9, 6, 5, 5, 5, 3, 2, 1, 1, 1, 1, 1, 1] + [2, 20, 2, 2, 2, 12, 5] + [4, 4, 4, 4, 2, 2, 2, 2, 2, 2] + [2, 1, 1, 1, 1, 1] + [14]
        p_vw = [28] + [4, 4, 18, 6, 18, 18, 15, 6, 15, 12, 3, 12, 12, 6, 5, 5, 4, 5, 4, 2, 1, 1, 1, 1, 1, 1] + [8, 2, 8, 8, 5, 3, 3] + [1] * 10 + [1, 2, 1, 1, 1, 1] + [4]
        p_cn = [24] + [28, 24, 12, 24, 6, 5, 5, 16, 9, 5, 16, 3, 3, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 2] + [10, 2, 8, 8, 5, 3, 3] + [1] * 10 + [1, 2, 1, 1, 1, 1] + [4]
        p_dg = [14] + [2] * 26 + [10, 2, 10, 6, 2, 2, 2] + [14, 12, 12, 9, 9, 6, 6, 6, 6, 6] + [1, 4, 1, 1, 1, 1] + [2]
        p_pn = [28] + [8, 8, 6, 6, 5, 6, 6, 5, 5, 6, 5, 6, 5, 6, 3, 3, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1] + [12, 18, 2, 2, 2, 6, 3] + [4, 4, 4, 4, 2, 2, 2, 2, 2, 2] + [2, 2, 1, 2, 2, 1] + [14]
        p_st = [1] + [5, 5, 5, 4, 4, 5, 5, 3, 4, 5, 4, 5, 5, 5, 3, 3, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1] + [3, 28, 1, 1, 1, 1, 1] + [2] * 10 + [1] * 6 + [64]
        p_eq = [72] + [4] * 14 + [2] * 12 + [6, 16, 1, 1, 1, 1, 4] + [4, 4, 4, 2, 2, 2, 2, 2, 2, 2] + [1] * 6 + [6]
        self.str_char_model = BlendedCharModel([p_sp, p_vw, p_cn, p_dg, p_pn, p_st, p_eq], b_step=12, g_step=5)
        self.str_pct_is_common = BitModel(1, 14, step=2)
        self.str_pct_next = AdaptiveModel(
            len(_STR_PCT_FOLLOW), priors=[10, 8, 10, 6, 4, 4, 3, 3, 3, 3, 2, 2, 1], step=4
        )
        # Rare char sub-kind behind ESC_RARE: 0=upper(A-Z), 1=utf8_2b, 2=raw_byte
        self.str_rare_kind = AdaptiveModel(3, priors=[12, 5, 3], step=3)
        up_hot = {ord(c): w for c, w in (
            ("S", 8), ("A", 6), ("C", 6), ("D", 6), ("E", 6), ("M", 6), ("N", 6),
            ("P", 6), ("R", 6), ("T", 6), ("I", 5), ("F", 5), ("B", 5), ("L", 4),
            ("O", 4), ("V", 4), ("X", 4), ("G", 3), ("H", 3), ("U", 3),
        )}
        self.str_upper = AdaptiveModel(26, priors=[up_hot.get(b, 1) for b in _STR_UPPER], step=3)
        self.utf8_lead = AdaptiveModel(14, priors=[1, 8, 6, 3, 1, 1, 8, 1, 1, 1, 1, 1, 1, 1], step=4)
        self.utf8_cont = AdaptiveModel(64, step=4)
        self.str_lz_flag = BitModel(16, 1, step=2)
        self.bit_lz_near = BitModel(1, 4, step=2)
        self.str_lz_len = AdaptiveModel(16, priors=[12, 10, 8, 6, 5, 4, 3, 3, 2, 2, 1, 1, 1, 1, 1, 2], step=3)
        id_hot = {ord(c): w for c, w in (
            ("e", 10), ("a", 9), ("i", 9), ("r", 9), ("t", 9), ("n", 9), ("s", 8),
            ("o", 8), ("u", 7), ("c", 7), ("l", 7), ("d", 7), ("p", 6), ("m", 6),
            ("f", 5), ("g", 4), ("b", 4), ("h", 4), ("v", 4), ("y", 3), ("w", 3),
            ("x", 3), ("_", 7), ("0", 2), ("1", 2), ("2", 2),
        )}
        self.id_char = AdaptiveModel(
            len(_STR_ID_CHARS), priors=[id_hot.get(b, 1) for b in _STR_ID_CHARS], step=5
        )

        # General fallback models
        self.gen_mnem = AdaptiveModel(len(STATIC_MNEMONICS) + 1, step=3)
        self.gen_op_tag = AdaptiveModel(6, priors=[10, 6, 8, 2, 2, 1])
        self.gen_reg = AdaptiveModel(len(ALL_REG_NAMES) + 1, step=3)
        self.expr_tag = AdaptiveModel(5, priors=[8, 6, 1, 2, 4])
        self.unary_expr_op = AdaptiveModel(len(UNARY_OPS) + 1)
        self.binary_expr_op = AdaptiveModel(len(BINARY_OPS) + 1)
        self.align_dir = AdaptiveModel(3, priors=[8, 3, 2])
        self.bit_has_fill = BitModel(16, 1)


# ============================================================================
# 5. Primitive Bit-Level Sub-Coders (MRU Regs, Smart Ints, Order-1 Strings)
# ============================================================================


def _enc_reg32_mru(
    enc: ArithEncoder, cb: _V2ContextBank, reg: int, is_dst: bool, exclude_reg: int = -1
) -> None:
    if is_dst:
        if exclude_reg >= 0:
            cb.reg32_dst.encode_excl(enc, reg, 1 << exclude_reg)
        else:
            cb.reg32_dst.encode(enc, reg)
        cb.last_reg32 = reg
        return
    last = cb.last_reg32
    if last != exclude_reg:
        if reg == last:
            cb.bit_reg_same_src.encode(enc, 1)
            return
        cb.bit_reg_same_src.encode(enc, 0)
        mask = (1 << last) | ((1 << exclude_reg) if exclude_reg >= 0 else 0)
        cb.reg32_src.encode_excl(enc, reg, mask)
    else:
        mask = (1 << exclude_reg) if exclude_reg >= 0 else 0
        cb.reg32_src.encode_excl(enc, reg, mask)


def _dec_reg32_mru(
    dec: ArithDecoder, cb: _V2ContextBank, is_dst: bool, exclude_reg: int = -1
) -> int:
    if is_dst:
        if exclude_reg >= 0:
            reg = cb.reg32_dst.decode_excl(dec, 1 << exclude_reg)
        else:
            reg = cb.reg32_dst.decode(dec)
        cb.last_reg32 = reg
        return reg
    last = cb.last_reg32
    if last != exclude_reg:
        if cb.bit_reg_same_src.decode(dec):
            return last
        mask = (1 << last) | ((1 << exclude_reg) if exclude_reg >= 0 else 0)
        return cb.reg32_src.decode_excl(dec, mask)
    mask = (1 << exclude_reg) if exclude_reg >= 0 else 0
    return cb.reg32_src.decode_excl(dec, mask)


def _enc_delta(enc: ArithEncoder, cb: _V2ContextBank, delta: int) -> None:
    did = _DELTA_SMALL_TO_ID.get(delta)
    if did is not None:
        cb.delta_small.encode(enc, did)
    else:
        cb.delta_small.encode(enc, 7)
        _enc_sint(enc, cb.sint_imm, cb, delta, use_mru=False)


def _dec_delta(dec: ArithDecoder, cb: _V2ContextBank) -> int:
    did = cb.delta_small.decode(dec)
    if did < 7:
        return _DELTA_SMALL[did]
    return _dec_sint(dec, cb.sint_imm, cb, use_mru=False)


def _enc_stack_w(enc: ArithEncoder, cb: _V2ContextBank, w: int, excl_mask: int = 0) -> None:
    sid = _STACK_SMALL_TO_ID.get(w)
    if sid is not None and not ((excl_mask >> sid) & 1):
        if excl_mask:
            cb.stack_small.encode_excl(enc, sid, excl_mask)
        else:
            cb.stack_small.encode(enc, sid)
    else:
        if excl_mask:
            cb.stack_small.encode_excl(enc, 11, excl_mask)
        else:
            cb.stack_small.encode(enc, 11)
        _enc_sint(enc, cb.sint_imm, cb, w, use_mru=False)


def _dec_stack_w(dec: ArithDecoder, cb: _V2ContextBank, excl_mask: int = 0) -> int:
    sid = cb.stack_small.decode_excl(dec, excl_mask) if excl_mask else cb.stack_small.decode(dec)
    if sid < 11:
        return _STACK_SMALL[sid]
    return _dec_sint(dec, cb.sint_imm, cb, use_mru=False)


def _enc_pos_small(enc: ArithEncoder, model: AdaptiveModel, cb: _V2ContextBank, val: int) -> None:
    if 1 <= val <= 7:
        model.encode(enc, val - 1)
    else:
        model.encode(enc, 7)
        _enc_sint(enc, cb.sint_data, cb, val, use_mru=False)


def _dec_pos_small(dec: ArithDecoder, model: AdaptiveModel, cb: _V2ContextBank) -> int:
    c = model.decode(dec)
    if c < 7:
        return c + 1
    return _dec_sint(dec, cb.sint_data, cb, use_mru=False)


def _touch_int_mru(cb: _V2ContextBank, val: int) -> None:
    mru = cb.int_mru
    if val in mru:
        mru.remove(val)
    mru.insert(0, val)
    if len(mru) > 12:
        mru.pop()


def _enc_sint(
    enc: ArithEncoder,
    model: AdaptiveModel,
    cb: _V2ContextBank,
    val: int,
    use_mru: bool = True,
) -> None:
    sid = _SMALL_INT_TO_ID.get(val)
    if sid is not None:
        model.encode(enc, sid)
        return
    if use_mru and val in cb.int_mru:
        model.encode(enc, _SINT_CLS_MRU)
        mlen = len(cb.int_mru)
        idx = cb.int_mru.index(val)
        if mlen > 1:
            mask = (~((1 << mlen) - 1)) & 0xFFF
            cb.int_mru_idx.encode_excl(enc, idx, mask)
        _touch_int_mru(cb, val)
        return

    neg = 1 if val < 0 else 0
    mag = -val if neg else val
    # Exact ±2^k (k in 6..31, e.g. 64, 128, 256, 1024, 0x80000000, -2147483648)
    if (mag & (mag - 1)) == 0:
        k = mag.bit_length() - 1
        if 6 <= k <= 31:
            model.encode(enc, _SINT_CLS_POW2)
            cb.bit_sign.encode(enc, neg)
            cb.pow2_k.encode(enc, k - 6)
            if use_mru:
                _touch_int_mru(cb, val)
            return
    # Exact ±(2^k - 1) (k in 6..31, e.g. 63, 127, 255, 65535, 0x7fffffff)
    mag_p1 = mag + 1
    if (mag_p1 & (mag_p1 - 1)) == 0:
        k = mag_p1.bit_length() - 1
        if 6 <= k <= 31:
            model.encode(enc, _SINT_CLS_POW2M1)
            cb.bit_sign.encode(enc, neg)
            cb.pow2m1_k.encode(enc, k - 6)
            if use_mru:
                _touch_int_mru(cb, val)
            return

    bl = mag.bit_length()  # >= 2 (since 0, ±1 already handled)
    if 2 <= bl <= 9:
        model.encode(enc, _SINT_CLS_BL_BASE + (bl - 2))
        cb.bit_sign.encode(enc, neg)
        rem_bits = bl - 1
        enc.encode_bits(mag - (1 << rem_bits), rem_bits)
    else:
        model.encode(enc, _SINT_CLS_WIDE)
        cb.bit_sign.encode(enc, neg)
        if bl <= 32:
            enc.encode_freq(0, 7, 8)
            cb.wide_bl.encode(enc, bl - 10)
        else:
            enc.encode_freq(7, 8, 8)
            rem_l = bl - 33
            while rem_l >= 15:
                enc.encode_bits(15, 4)
                rem_l -= 15
            enc.encode_bits(rem_l, 4)
        rem_bits = bl - 1
        enc.encode_bits(mag - (1 << rem_bits), rem_bits)
    if use_mru and bl >= 4:
        _touch_int_mru(cb, val)


def _dec_sint(
    dec: ArithDecoder,
    model: AdaptiveModel,
    cb: _V2ContextBank,
    use_mru: bool = True,
) -> int:
    cls = model.decode(dec)
    if cls < 12:
        return _SMALL_INTS[cls]
    if cls == _SINT_CLS_MRU:
        mlen = len(cb.int_mru)
        if mlen > 1:
            mask = (~((1 << mlen) - 1)) & 0xFFF
            idx = cb.int_mru_idx.decode_excl(dec, mask)
        else:
            idx = 0
        val = cb.int_mru[idx]
        _touch_int_mru(cb, val)
        return val
    neg = cb.bit_sign.decode(dec)
    if cls == _SINT_CLS_POW2:
        k = 6 + cb.pow2_k.decode(dec)
        mag = 1 << k
        val = -mag if neg else mag
        if use_mru:
            _touch_int_mru(cb, val)
        return val
    if cls == _SINT_CLS_POW2M1:
        k = 6 + cb.pow2m1_k.decode(dec)
        mag = (1 << k) - 1
        val = -mag if neg else mag
        if use_mru:
            _touch_int_mru(cb, val)
        return val
    if cls < _SINT_CLS_WIDE:
        bl = 2 + (cls - _SINT_CLS_BL_BASE)
    else:
        t = dec.get_target(8)
        if t < 7:
            dec.consume_freq(0, 7, 8)
            bl = 10 + cb.wide_bl.decode(dec)
        else:
            dec.consume_freq(7, 8, 8)
            bl = 33
            while True:
                chunk = dec.decode_bits(4)
                bl += chunk
                if chunk < 15:
                    break
    rem_bits = bl - 1
    mag = (1 << rem_bits) + dec.decode_bits(rem_bits)
    val = -mag if neg else mag
    if use_mru and bl >= 4:
        _touch_int_mru(cb, val)
    return val


def _enc_id_str(enc: ArithEncoder, cb: _V2ContextBank, s: str) -> None:
    raw = s.encode("utf-8")
    n = len(raw)
    if n < 15:
        cb.str_len.encode(enc, n)
    else:
        cb.str_len.encode(enc, 15)
        _enc_sint(enc, cb.sint_data, cb, n - 15, use_mru=False)
    for b in raw:
        idx = _STR_ID_IDX.get(b)
        if idx is not None:
            enc.encode_freq(0, 31, 32)
            cb.id_char.encode(enc, idx)
        else:
            enc.encode_freq(31, 32, 32)
            enc.encode_bits(b, 8)


def _dec_id_str(dec: ArithDecoder, cb: _V2ContextBank) -> str:
    lc = cb.str_len.decode(dec)
    length = lc if lc < 15 else (15 + _dec_sint(dec, cb.sint_data, cb, use_mru=False))
    out = bytearray()
    for _ in range(length):
        t = dec.get_target(32)
        if t < 31:
            dec.consume_freq(0, 31, 32)
            out.append(_STR_ID_CHARS[cb.id_char.decode(dec)])
        else:
            dec.consume_freq(31, 32, 32)
            out.append(dec.decode_bits(8))
    return out.decode("utf-8")


def _prev_str_ctx(b: int) -> int:
    if b < 0 or b == 0x0A:
        return 5  # start of string or start of line
    if b in (0x20, 0x09):
        return 0  # after space / tab
    if b in (0x2C, 0x3A, 0x3D):  # ',', ':', '=' -> space strongly follows!
        return 6
    if b in _STR_VOWELS:
        return 1  # after vowel
    if (0x61 <= b <= 0x7A) or (0x41 <= b <= 0x5A):
        return 2  # after consonant
    if b in _STR_DIGITS:
        return 3  # after digit
    return 4      # after punct


def _enc_raw_bytes_model(
    enc: ArithEncoder, cb: _V2ContextBank, blob: bytes, str_history: bytearray
) -> None:
    """Unified 51-symbol Order-1 ASCII/UTF-8 character model + 3-byte intra-file LZ."""
    n = len(blob)
    if n < 15:
        cb.str_len.encode(enc, n)
    else:
        cb.str_len.encode(enc, 15)
        _enc_sint(enc, cb.sint_data, cb, n - 15, use_mru=False)
    prev_b = -1
    i = 0
    while i < n:
        hlen = len(str_history)
        if hlen >= 4 and n - i >= 3:
            best_len = 0
            best_dist = 0
            win_start = max(0, hlen - 256)
            pat3 = blob[i : i + 3]
            pos = str_history.find(pat3, win_start)
            while pos != -1:
                mlen = 3
                max_m = min(18, n - i)
                while mlen < max_m and pos + mlen < hlen and str_history[pos + mlen] == blob[i + mlen]:
                    mlen += 1
                dist = hlen - pos
                if mlen > best_len or (mlen == best_len and dist < best_dist):
                    best_len = mlen
                    best_dist = dist
                pos = str_history.find(pat3, pos + 1)

            if best_len >= 3:
                cb.str_lz_flag.encode(enc, 1)
                win_sz = min(hlen, 256)
                if win_sz <= 32:
                    enc.encode_uniform(best_dist - 1, win_sz)
                elif best_dist <= 32:
                    cb.bit_lz_near.encode(enc, 1)
                    enc.encode_uniform(best_dist - 1, 32)
                else:
                    cb.bit_lz_near.encode(enc, 0)
                    enc.encode_uniform(best_dist - 33, win_sz - 32)
                cb.str_lz_len.encode(enc, best_len - 3)
                str_history.extend(blob[i : i + best_len])
                prev_b = blob[i + best_len - 1]
                i += best_len
                continue
            cb.str_lz_flag.encode(enc, 0)

        b = blob[i]
        if prev_b == 0x25:  # '%'
            pidx = _STR_PCT_IDX.get(b)
            if pidx is not None:
                cb.str_pct_is_common.encode(enc, 1)
                cb.str_pct_next.encode(enc, pidx)
                str_history.append(b)
                prev_b = b
                i += 1
                continue
            cb.str_pct_is_common.encode(enc, 0)

        pctx = _prev_str_ctx(prev_b)
        uidx = _STR_UNIFIED_IDX.get(b)
        if uidx is not None:
            cb.str_char_model.encode(enc, pctx, prev_b, uidx)
            str_history.append(b)
            prev_b = b
            i += 1
        else:
            cb.str_char_model.encode(enc, pctx, prev_b, _STR_ESC_RARE)
            up_idx = _STR_UPPER_IDX.get(b)
            if up_idx is not None:
                cb.str_rare_kind.encode(enc, 0)
                cb.str_upper.encode(enc, up_idx)
                str_history.append(b)
                prev_b = b
                i += 1
            elif 0xC2 <= b <= 0xCF and i + 1 < n and 0x80 <= blob[i + 1] <= 0xBF:
                cb.str_rare_kind.encode(enc, 1)
                cb.utf8_lead.encode(enc, b - 0xC2)
                cb.utf8_cont.encode(enc, blob[i + 1] - 0x80)
                str_history.append(b)
                str_history.append(blob[i + 1])
                prev_b = 0x61
                i += 2
            else:
                cb.str_rare_kind.encode(enc, 2)
                enc.encode_bits(b, 8)
                str_history.append(b)
                prev_b = b
                i += 1


def _dec_raw_bytes_model(
    dec: ArithDecoder, cb: _V2ContextBank, str_history: bytearray
) -> bytes:
    lc = cb.str_len.decode(dec)
    n = lc if lc < 15 else (15 + _dec_sint(dec, cb.sint_data, cb, use_mru=False))
    out = bytearray()
    prev_b = -1
    while len(out) < n:
        hlen = len(str_history)
        if hlen >= 4 and n - len(out) >= 3:
            if cb.str_lz_flag.decode(dec):
                win_sz = min(hlen, 256)
                if win_sz <= 32:
                    dist = dec.decode_uniform(win_sz) + 1
                elif cb.bit_lz_near.decode(dec):
                    dist = dec.decode_uniform(32) + 1
                else:
                    dist = dec.decode_uniform(win_sz - 32) + 33
                mlen = cb.str_lz_len.decode(dec) + 3
                start = hlen - dist
                chunk = bytes(str_history[start : start + mlen])
                out.extend(chunk)
                str_history.extend(chunk)
                prev_b = chunk[-1]
                continue

        if prev_b == 0x25 and cb.str_pct_is_common.decode(dec):
            b = _STR_PCT_FOLLOW[cb.str_pct_next.decode(dec)]
            out.append(b)
            str_history.append(b)
            prev_b = b
            continue

        pctx = _prev_str_ctx(prev_b)
        sym = cb.str_char_model.decode(dec, pctx, prev_b)
        if sym < _STR_ESC_RARE:
            b = _STR_UNIFIED[sym]
            out.append(b)
            str_history.append(b)
            prev_b = b
        else:
            rk = cb.str_rare_kind.decode(dec)
            if rk == 0:
                b = _STR_UPPER[cb.str_upper.decode(dec)]
                out.append(b)
                str_history.append(b)
                prev_b = b
            elif rk == 1:
                b0 = 0xC2 + cb.utf8_lead.decode(dec)
                b1 = 0x80 + cb.utf8_cont.decode(dec)
                out.append(b0)
                out.append(b1)
                str_history.append(b0)
                str_history.append(b1)
                prev_b = 0x61
            else:
                b = dec.decode_bits(8)
                out.append(b)
                str_history.append(b)
                prev_b = b
    return bytes(out)


def _enc_string_blob(
    enc: ArithEncoder, cb: _V2ContextBank, blob: bytes, str_history: bytearray
) -> None:
    fid = UNIVERSAL_FMT_TO_ID.get(blob)
    if fid is not None:
        cb.bit_str_is_cfmt.encode(enc, 1)
        cb.cfmt_id.encode(enc, fid)
    else:
        cb.bit_str_is_cfmt.encode(enc, 0)
        _enc_raw_bytes_model(enc, cb, blob, str_history)


def _dec_string_blob(
    dec: ArithDecoder, cb: _V2ContextBank, str_history: bytearray
) -> bytes:
    if cb.bit_str_is_cfmt.decode(dec):
        return UNIVERSAL_C_FORMATS[cb.cfmt_id.decode(dec)]
    return _dec_raw_bytes_model(dec, cb, str_history)


def _enc_ieee_float(enc: ArithEncoder, cb: _V2ContextBank, val: float, is_single: bool) -> None:
    raw = struct.pack(">f" if is_single else ">d", val)
    nz = len(raw)
    while nz > 0 and raw[nz - 1] == 0:
        nz -= 1
    if is_single:
        cb.f32_nz.encode(enc, nz)
    else:
        cb.f64_nz.encode(enc, nz)
    for b in raw[:nz]:
        enc.encode_bits(b, 8)


def _dec_ieee_float(dec: ArithDecoder, cb: _V2ContextBank, is_single: bool) -> FloatLit:
    width = 4 if is_single else 8
    nz = cb.f32_nz.decode(dec) if is_single else cb.f64_nz.decode(dec)
    buf = bytearray(width)
    for i in range(nz):
        buf[i] = dec.decode_bits(8)
    val = struct.unpack(">f" if is_single else ">d", bytes(buf))[0]
    raw_s = repr(val)
    return FloatLit(float(raw_s), raw_s)


# ============================================================================
# 6. Symbol Pool, Memory & AST Helpers
# ============================================================================


@dataclass
class _DeferredCodeTarget(Operand):
    code_lbl_idx: int


def _split_sym_addend(expr: Expr) -> tuple[str, int] | None:
    if isinstance(expr, SymRef):
        return (expr.name, 0)
    if (
        isinstance(expr, BinOp)
        and expr.op in ("+", "-")
        and isinstance(expr.left, SymRef)
        and isinstance(expr.right, IntLit)
    ):
        return (expr.left.name, expr.right.value if expr.op == "+" else -expr.right.value)
    return None


def _make_sym_addend(name: str, addend: int) -> Expr:
    if addend == 0:
        return SymRef(name)
    if addend > 0:
        return BinOp("+", SymRef(name), IntLit(addend))
    return BinOp("-", SymRef(name), IntLit(-addend))


def _is_plain(st: Statement, mn: str | None = None, nops: int | None = None) -> bool:
    if not isinstance(st, Instruction) or st.prefixes:
        return False
    if mn is not None and st.mnemonic != mn:
        return False
    if nops is not None and len(st.operands) != nops:
        return False
    return True


def _reg32_id(op: Operand) -> int | None:
    return REG32_TO_ID.get(op.name) if isinstance(op, RegOp) else None


def _imm_int_val(op: Operand) -> int | None:
    return op.expr.value if isinstance(op, ImmOp) and isinstance(op.expr, IntLit) else None


def _ebp_slot(op: Operand) -> int | None:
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


def _esp_slot(op: Operand) -> int | None:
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


def _is_bare_sym_mem(op: Operand) -> tuple[str, int] | None:
    if (
        isinstance(op, MemOp)
        and op.base is None
        and op.index is None
        and op.scale == 1
        and op.seg is None
        and op.disp is not None
    ):
        return _split_sym_addend(op.disp)
    return None


def _enc_data_sym_idx(enc: ArithEncoder, cb: _V2ContextBank, idx: int, n_syms: int) -> None:
    if n_syms <= 1:
        return
    assert cb.data_sym_model is not None
    # X86C v4: predictive sequential `.rodata` cursor disabled for non-rodata streams
    # when `last_data_sym` locality (`data_sym_step`) already predicts `last + 1`.
    step_mod: AdaptiveModel | None = getattr(cb, "data_sym_step", None)
    if step_mod is not None and n_syms >= 3:
        last: int = getattr(cb, "last_data_sym", -1)
        if last >= 0:
            can_p1 = last + 1 < n_syms
            can_m1 = last - 1 >= 0
            covered = 1 + (1 if can_p1 else 0) + (1 if can_m1 else 0)
            can_oth = n_syms > covered
            smask = (0 if can_p1 else 2) | (0 if can_m1 else 4) | (0 if can_oth else 8)
            if idx == last:
                step_mod.encode_excl(enc, 0, smask)
            elif can_p1 and idx == last + 1:
                step_mod.encode_excl(enc, 1, smask)
            elif can_m1 and idx == last - 1:
                step_mod.encode_excl(enc, 2, smask)
            else:
                step_mod.encode_excl(enc, 3, smask)
                if n_syms - covered > 1:
                    emask = (1 << last) | ((1 << (last + 1)) if can_p1 else 0) | ((1 << (last - 1)) if can_m1 else 0)
                    cb.data_sym_model.encode_excl(enc, idx, emask)
            cb.last_data_sym = idx  # type: ignore[attr-defined]
            return
        cb.data_sym_model.encode(enc, idx)
        cb.last_data_sym = idx  # type: ignore[attr-defined]
        return
    cb.data_sym_model.encode(enc, idx)


def _dec_data_sym_idx(dec: ArithDecoder, cb: _V2ContextBank, n_syms: int) -> int:
    if n_syms <= 1:
        return 0
    assert cb.data_sym_model is not None
    # X86C v4: predictive sequential `.rodata` cursor (mirrors encoder)
    step_mod: AdaptiveModel | None = getattr(cb, "data_sym_step", None)
    if step_mod is not None and n_syms >= 3:
        last: int = getattr(cb, "last_data_sym", -1)
        if last >= 0:
            can_p1 = last + 1 < n_syms
            can_m1 = last - 1 >= 0
            covered = 1 + (1 if can_p1 else 0) + (1 if can_m1 else 0)
            can_oth = n_syms > covered
            smask = (0 if can_p1 else 2) | (0 if can_m1 else 4) | (0 if can_oth else 8)
            st = step_mod.decode_excl(dec, smask)
            if st == 0:
                idx = last
            elif st == 1:
                idx = last + 1
            elif st == 2:
                idx = last - 1
            else:
                emask = (1 << last) | ((1 << (last + 1)) if can_p1 else 0) | ((1 << (last - 1)) if can_m1 else 0)
                if n_syms - covered == 1:
                    idx = 0
                    for cand in range(n_syms):
                        if not ((emask >> cand) & 1):
                            idx = cand
                            break
                else:
                    idx = cb.data_sym_model.decode_excl(dec, emask)
            cb.last_data_sym = idx  # type: ignore[attr-defined]
            return idx
        idx = cb.data_sym_model.decode(dec)
        cb.last_data_sym = idx  # type: ignore[attr-defined]
        return idx
    return cb.data_sym_model.decode(dec)


def _enc_pres_sym_idx(enc: ArithEncoder, cb: _V2ContextBank, idx: int, n_syms: int, is_call: bool = False) -> None:
    if n_syms <= 1:
        return
    m = cb.call_sym_model if is_call else cb.pres_sym_model
    assert m is not None
    m.encode(enc, idx)


def _dec_pres_sym_idx(dec: ArithDecoder, cb: _V2ContextBank, n_syms: int, is_call: bool = False) -> int:
    if n_syms <= 1:
        return 0
    m = cb.call_sym_model if is_call else cb.pres_sym_model
    assert m is not None
    return m.decode(dec)


def _enc_sym_ref(
    enc: ArithEncoder,
    cb: _V2ContextBank,
    name: str,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    in_text: bool,
) -> None:
    if in_text:
        mask = (1 if not data_locals else 0) | (2 if not preserved_syms else 0)
        if name in data_locals:
            if mask != 6:
                cb.sym_space.encode_excl(enc, 0, mask)
            _enc_data_sym_idx(enc, cb, data_locals.index(name), len(data_locals))
            return
        if name in preserved_syms:
            if mask != 5:
                cb.sym_space.encode_excl(enc, 1, mask)
            _enc_pres_sym_idx(enc, cb, preserved_syms.index(name), len(preserved_syms))
            return
        if mask != 3:
            cb.sym_space.encode_excl(enc, 2, mask)
        if name.startswith(local_prefix) and name[len(local_prefix) :].isdigit():
            enc.encode_freq(0, 15, 16)
            _enc_sint(enc, cb.sint_data, cb, int(name[len(local_prefix) :]), use_mru=False)
        else:
            enc.encode_freq(15, 16, 16)
            _enc_id_str(enc, cb, name)
        return

    if name in preserved_syms:
        enc.encode_freq(0, 1, 2)
        _enc_pres_sym_idx(enc, cb, preserved_syms.index(name), len(preserved_syms))
    else:
        enc.encode_freq(1, 2, 2)
        if name.startswith(local_prefix) and name[len(local_prefix) :].isdigit():
            enc.encode_freq(0, 15, 16)
            _enc_sint(enc, cb.sint_data, cb, int(name[len(local_prefix) :]), use_mru=False)
        else:
            enc.encode_freq(15, 16, 16)
            _enc_id_str(enc, cb, name)


def _dec_sym_ref(
    dec: ArithDecoder,
    cb: _V2ContextBank,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    in_text: bool,
) -> str:
    if in_text:
        mask = (1 if not data_locals else 0) | (2 if not preserved_syms else 0)
        sp = 2 if mask == 3 else cb.sym_space.decode_excl(dec, mask)
        if sp == 0:
            return data_locals[_dec_data_sym_idx(dec, cb, len(data_locals))]
        if sp == 1:
            return preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms))]
        t = dec.get_target(16)
        if t < 15:
            dec.consume_freq(0, 15, 16)
            return f"{local_prefix}{_dec_sint(dec, cb.sint_data, cb, use_mru=False)}"
        dec.consume_freq(15, 16, 16)
        return _dec_id_str(dec, cb)

    if dec.decode_uniform(2) == 0:
        return preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms))]
    t = dec.get_target(16)
    if t < 15:
        dec.consume_freq(0, 15, 16)
        return f"{local_prefix}{_dec_sint(dec, cb.sint_data, cb, use_mru=False)}"
    dec.consume_freq(15, 16, 16)
    return _dec_id_str(dec, cb)


def _enc_sym_addend(
    enc: ArithEncoder,
    cb: _V2ContextBank,
    name: str,
    addend: int,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    in_text: bool,
) -> None:
    _enc_sym_ref(enc, cb, name, data_locals, preserved_syms, local_prefix, in_text)
    if addend == 0:
        cb.bit_sym_has_addend.encode(enc, 0)
    else:
        cb.bit_sym_has_addend.encode(enc, 1)
        _enc_sint(enc, cb.sint_imm, cb, addend)


def _dec_sym_addend(
    dec: ArithDecoder,
    cb: _V2ContextBank,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    in_text: bool,
) -> Expr:
    name = _dec_sym_ref(dec, cb, data_locals, preserved_syms, local_prefix, in_text)
    if cb.bit_sym_has_addend.decode(dec):
        add = _dec_sint(dec, cb.sint_imm, cb)
        return _make_sym_addend(name, add)
    return SymRef(name)


def _enc_expr_v2(
    enc: ArithEncoder,
    cb: _V2ContextBank,
    expr: Expr,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    in_text: bool,
) -> None:
    if isinstance(expr, IntLit):
        cb.expr_tag.encode(enc, 0)
        _enc_sint(enc, cb.sint_imm, cb, expr.value)
    elif isinstance(expr, SymRef):
        cb.expr_tag.encode(enc, 1)
        _enc_sym_ref(enc, cb, expr.name, data_locals, preserved_syms, local_prefix, in_text)
    elif isinstance(expr, FloatLit):
        cb.expr_tag.encode(enc, 2)
        _enc_id_str(enc, cb, expr.raw)
    elif isinstance(expr, UnaryOp):
        cb.expr_tag.encode(enc, 3)
        uid = UNARY_OP_TO_ID.get(expr.op)
        if uid is not None:
            cb.unary_expr_op.encode(enc, uid)
        else:
            cb.unary_expr_op.encode(enc, len(UNARY_OPS))
            _enc_id_str(enc, cb, expr.op)
        _enc_expr_v2(enc, cb, expr.operand, data_locals, preserved_syms, local_prefix, in_text)
    elif isinstance(expr, BinOp):
        cb.expr_tag.encode(enc, 4)
        bid = BINARY_OP_TO_ID.get(expr.op)
        if bid is not None:
            cb.binary_expr_op.encode(enc, bid)
        else:
            cb.binary_expr_op.encode(enc, len(BINARY_OPS))
            _enc_id_str(enc, cb, expr.op)
        _enc_expr_v2(enc, cb, expr.left, data_locals, preserved_syms, local_prefix, in_text)
        _enc_expr_v2(enc, cb, expr.right, data_locals, preserved_syms, local_prefix, in_text)
    else:
        raise TypeError(f"Unsupported Expr: {expr!r}")


def _dec_expr_v2(
    dec: ArithDecoder,
    cb: _V2ContextBank,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    in_text: bool,
) -> Expr:
    tag = cb.expr_tag.decode(dec)
    if tag == 0:
        return IntLit(_dec_sint(dec, cb.sint_imm, cb))
    if tag == 1:
        return SymRef(_dec_sym_ref(dec, cb, data_locals, preserved_syms, local_prefix, in_text))
    if tag == 2:
        raw = _dec_id_str(dec, cb)
        return FloatLit(float(raw), raw)
    if tag == 3:
        uid = cb.unary_expr_op.decode(dec)
        op = UNARY_OPS[uid] if uid < len(UNARY_OPS) else _dec_id_str(dec, cb)
        return UnaryOp(op, _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, in_text))
    bid = cb.binary_expr_op.decode(dec)
    op = BINARY_OPS[bid] if bid < len(BINARY_OPS) else _dec_id_str(dec, cb)
    left = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, in_text)
    right = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, in_text)
    return BinOp(op, left, right)


def _enc_mem_v2(
    enc: ArithEncoder,
    cb: _V2ContextBank,
    op: MemOp,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
) -> None:
    if op.seg is None:
        sa = _split_sym_addend(op.disp) if op.disp is not None else None
        if op.base is None and op.index is None and op.scale == 1 and sa is not None:
            if sa[1] == 0:
                cb.mem_shape.encode(enc, 0)
                _enc_sym_ref(enc, cb, sa[0], data_locals, preserved_syms, local_prefix, True)
            else:
                cb.mem_shape.encode(enc, 1)
                _enc_sym_ref(enc, cb, sa[0], data_locals, preserved_syms, local_prefix, True)
                _enc_sint(enc, cb.sint_imm, cb, sa[1])
            return
        if op.base in REG32_TO_ID and op.index is None and op.scale == 1:
            if op.disp is None:
                cb.mem_shape.encode(enc, 2)
                cb.reg32_base.encode(enc, REG32_TO_ID[op.base])
                return
            if isinstance(op.disp, IntLit):
                cb.mem_shape.encode(enc, 3)
                cb.reg32_base.encode(enc, REG32_TO_ID[op.base])
                if op.base in ("ebp", "esp") and (op.disp.value % 4 == 0):
                    cb.bit_stack_align4.encode(enc, 1)
                    _enc_stack_w(enc, cb, op.disp.value // 4)
                else:
                    if op.base in ("ebp", "esp"):
                        cb.bit_stack_align4.encode(enc, 0)
                    _enc_sint(enc, cb.sint_imm, cb, op.disp.value)
                return
            if sa is not None and sa[1] == 0:
                cb.mem_shape.encode(enc, 7)
                cb.reg32_base.encode(enc, REG32_TO_ID[op.base])
                _enc_sym_ref(enc, cb, sa[0], data_locals, preserved_syms, local_prefix, True)
                return
        if op.base is None and op.index in REG32_TO_ID and op.scale == 4 and sa is not None:
            cb.mem_shape.encode(enc, 4)
            cb.reg32_idx.encode(enc, REG32_TO_ID[op.index])
            _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)
            return
        if op.base in REG32_TO_ID and op.index in REG32_TO_ID and op.scale in SCALE_TO_BITS:
            if op.disp is None:
                cb.mem_shape.encode(enc, 5)
                cb.reg32_base.encode(enc, REG32_TO_ID[op.base])
                cb.reg32_idx.encode(enc, REG32_TO_ID[op.index])
                cb.scale_bits.encode(enc, SCALE_TO_BITS[op.scale])
                return
            if isinstance(op.disp, IntLit):
                cb.mem_shape.encode(enc, 6)
                cb.reg32_base.encode(enc, REG32_TO_ID[op.base])
                cb.reg32_idx.encode(enc, REG32_TO_ID[op.index])
                cb.scale_bits.encode(enc, SCALE_TO_BITS[op.scale])
                _enc_sint(enc, cb.sint_imm, cb, op.disp.value)
                return

    cb.mem_shape.encode(enc, 8)
    enc.encode_uniform(1 if op.disp is not None else 0, 2)
    if op.disp is not None:
        _enc_expr_v2(enc, cb, op.disp, data_locals, preserved_syms, local_prefix, True)
    enc.encode_uniform(1 if op.base is not None else 0, 2)
    if op.base is not None:
        _enc_gen_reg(enc, cb, op.base)
    enc.encode_uniform(1 if op.index is not None else 0, 2)
    if op.index is not None:
        _enc_gen_reg(enc, cb, op.index)
    if op.scale in SCALE_TO_BITS:
        enc.encode_uniform(0, 2)
        cb.scale_bits.encode(enc, SCALE_TO_BITS[op.scale])
    else:
        enc.encode_uniform(1, 2)
        _enc_sint(enc, cb.sint_imm, cb, op.scale)
    cb.mem_has_seg.encode(enc, 1 if op.seg is not None else 0)
    if op.seg is not None:
        _enc_gen_reg(enc, cb, op.seg)


def _dec_mem_v2(
    dec: ArithDecoder,
    cb: _V2ContextBank,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
) -> MemOp:
    shape = cb.mem_shape.decode(dec)
    if shape == 0:
        s = _dec_sym_ref(dec, cb, data_locals, preserved_syms, local_prefix, True)
        return MemOp(disp=SymRef(s))
    if shape == 1:
        s = _dec_sym_ref(dec, cb, data_locals, preserved_syms, local_prefix, True)
        add = _dec_sint(dec, cb.sint_imm, cb)
        return MemOp(disp=_make_sym_addend(s, add))
    if shape == 2:
        b = REG32_NAMES[cb.reg32_base.decode(dec)]
        return MemOp(disp=None, base=b)
    if shape == 3:
        b = REG32_NAMES[cb.reg32_base.decode(dec)]
        if b in ("ebp", "esp") and cb.bit_stack_align4.decode(dec):
            val = _dec_stack_w(dec, cb) * 4
        else:
            val = _dec_sint(dec, cb.sint_imm, cb)
        return MemOp(disp=IntLit(val), base=b)
    if shape == 4:
        idx = REG32_NAMES[cb.reg32_idx.decode(dec)]
        disp = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
        return MemOp(disp=disp, base=None, index=idx, scale=4)
    if shape == 5:
        b = REG32_NAMES[cb.reg32_base.decode(dec)]
        idx = REG32_NAMES[cb.reg32_idx.decode(dec)]
        sc = BITS_TO_SCALE[cb.scale_bits.decode(dec)]
        return MemOp(disp=None, base=b, index=idx, scale=sc)
    if shape == 6:
        b = REG32_NAMES[cb.reg32_base.decode(dec)]
        idx = REG32_NAMES[cb.reg32_idx.decode(dec)]
        sc = BITS_TO_SCALE[cb.scale_bits.decode(dec)]
        val = _dec_sint(dec, cb.sint_imm, cb)
        return MemOp(disp=IntLit(val), base=b, index=idx, scale=sc)
    if shape == 7:
        b = REG32_NAMES[cb.reg32_base.decode(dec)]
        s = _dec_sym_ref(dec, cb, data_locals, preserved_syms, local_prefix, True)
        return MemOp(disp=SymRef(s), base=b)

    disp = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True) if dec.decode_uniform(2) else None
    base = _dec_gen_reg(dec, cb) if dec.decode_uniform(2) else None
    index = _dec_gen_reg(dec, cb) if dec.decode_uniform(2) else None
    scale = BITS_TO_SCALE[cb.scale_bits.decode(dec)] if dec.decode_uniform(2) == 0 else _dec_sint(dec, cb.sint_imm, cb)
    seg = _dec_gen_reg(dec, cb) if cb.mem_has_seg.decode(dec) else None
    return MemOp(disp=disp, base=base, index=index, scale=scale, seg=seg)


def _enc_gen_reg(enc: ArithEncoder, cb: _V2ContextBank, name: str) -> None:
    rid = ALL_REG_TO_ID.get(name)
    if rid is not None:
        cb.gen_reg.encode(enc, rid)
    else:
        cb.gen_reg.encode(enc, len(ALL_REG_NAMES))
        _enc_id_str(enc, cb, name)


def _dec_gen_reg(dec: ArithDecoder, cb: _V2ContextBank) -> str:
    rid = cb.gen_reg.decode(dec)
    if rid < len(ALL_REG_NAMES):
        return ALL_REG_NAMES[rid]
    return _dec_id_str(dec, cb)


def _enc_gen_op(
    enc: ArithEncoder,
    cb: _V2ContextBank,
    op: Operand,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
) -> None:
    if isinstance(op, RegOp):
        cb.gen_op_tag.encode(enc, 0)
        _enc_gen_reg(enc, cb, op.name)
    elif isinstance(op, ImmOp):
        cb.gen_op_tag.encode(enc, 1)
        _enc_expr_v2(enc, cb, op.expr, data_locals, preserved_syms, local_prefix, True)
    elif isinstance(op, MemOp):
        cb.gen_op_tag.encode(enc, 2)
        _enc_mem_v2(enc, cb, op, data_locals, preserved_syms, local_prefix)
    elif isinstance(op, LabelTargetOp):
        cb.gen_op_tag.encode(enc, 3)
        _enc_expr_v2(enc, cb, op.expr, data_locals, preserved_syms, local_prefix, True)
    elif isinstance(op, IndirectOp):
        cb.gen_op_tag.encode(enc, 4)
        _enc_gen_op(enc, cb, op.target, data_locals, preserved_syms, local_prefix)
    else:
        raise TypeError(f"Unsupported Operand: {op!r}")


def _dec_gen_op(
    dec: ArithDecoder,
    cb: _V2ContextBank,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
) -> Operand:
    tag = cb.gen_op_tag.decode(dec)
    if tag == 0:
        return RegOp(_dec_gen_reg(dec, cb))
    if tag == 1:
        return ImmOp(_dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True))
    if tag == 2:
        return _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
    if tag == 3:
        return LabelTargetOp(_dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True))
    if tag == 4:
        return IndirectOp(_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix))
    raise ValueError(f"Invalid general operand tag {tag}")


def _enc_preserved_name(enc: ArithEncoder, cb: _V2ContextBank, name: str, used_libc_mask: int) -> int:
    lid = UNIVERSAL_LIBC_TO_ID.get(name)
    if lid is not None and not ((used_libc_mask >> lid) & 1):
        cb.bit_is_libc_sym.encode(enc, 1)
        cb.libc_sym.encode_excl(enc, lid, used_libc_mask)
        return used_libc_mask | (1 << lid)
    cb.bit_is_libc_sym.encode(enc, 0)
    _enc_id_str(enc, cb, name)
    return used_libc_mask


def _dec_preserved_name(dec: ArithDecoder, cb: _V2ContextBank, used_libc_mask: int) -> tuple[str, int]:
    if cb.bit_is_libc_sym.decode(dec):
        lid = cb.libc_sym.decode_excl(dec, used_libc_mask)
        return UNIVERSAL_LIBC_SYMS[lid], used_libc_mask | (1 << lid)
    return _dec_id_str(dec, cb), used_libc_mask


def _init_pres_sym_models(cb: _V2ContextBank, preserved_syms: list[str]) -> None:
    n = len(preserved_syms)
    if n <= 1:
        return
    # Prior: in `call`, libc functions (printf/scanf/puts) are far more likely than `main`!
    call_priors = [
        (1 if s == "main" else (10 if s in ("printf", "scanf", "puts") else 4))
        for s in preserved_syms
    ]
    cb.pres_sym_model = AdaptiveModel(n, step=4)
    cb.call_sym_model = AdaptiveModel(n, priors=call_priors, step=6)


# ============================================================================
# 7. X86C v2 Range-Coded Canonical Encoder & Decoder
# ============================================================================


def _detect_local_prefix(preserved: set[str]) -> str:
    for cand in ("L", "_L", "L_", "__L"):
        if not any(s.startswith(cand) and s[len(cand) :].isdigit() for s in preserved):
            return cand
    return "L"


def _split_program_sections(
    prog: Program,
) -> tuple[list[Statement], dict[str, list[Statement]], list[Statement]]:
    meta: list[Statement] = []
    secs: dict[str, list[Statement]] = {".rodata": [], ".data": [], ".bss": [], ".text": []}
    other: list[Statement] = []
    cur = ".text"
    for st in prog.statements:
        if isinstance(st, SectionDir):
            cur = st.name
            if cur not in secs:
                other.append(st)
        elif isinstance(st, (GlobalDir, VisibilityDir)):
            meta.append(st)
        else:
            if cur in secs:
                secs[cur].append(st)
            else:
                other.append(st)
    return meta, secs, other


def _collect_all_refs_and_defs(prog: Program) -> tuple[set[str], set[str], set[str]]:
    defs: set[str] = set()
    preserved: set[str] = set()
    refs: set[str] = set()

    def _e(expr: Expr | None) -> None:
        if expr is None:
            return
        if isinstance(expr, SymRef):
            refs.add(expr.name)
        elif isinstance(expr, UnaryOp):
            _e(expr.operand)
        elif isinstance(expr, BinOp):
            _e(expr.left)
            _e(expr.right)

    def _o(op: Operand) -> None:
        if isinstance(op, (ImmOp, LabelTargetOp)):
            _e(op.expr)
        elif isinstance(op, MemOp):
            _e(op.disp)
        elif isinstance(op, IndirectOp):
            _o(op.target)

    for st in prog.statements:
        if isinstance(st, (LabelDef, EquDir)):
            defs.add(st.name)
            if isinstance(st, EquDir):
                _e(st.expr)
        elif isinstance(st, GlobalDir):
            preserved.add(st.symbol)
        elif isinstance(st, VisibilityDir):
            preserved.update(st.args)
        elif isinstance(st, Instruction):
            for o in st.operands:
                _o(o)
        elif isinstance(st, DataDir):
            for it in st.items:
                if isinstance(it, Expr):
                    _e(it)
        elif isinstance(st, SpaceDir):
            _e(st.size)
            _e(st.fill)
        elif isinstance(st, AlignDir):
            _e(st.align)
            _e(st.fill)

    for r in refs:
        if r != "." and r not in defs:
            preserved.add(r)
    return defs, preserved, refs


def _enc_non_text_section(
    enc: ArithEncoder,
    cb: _V2ContextBank,
    sec_idx: int,
    stmts: list[Statement],
    data_locals: list[str],
    preserved_syms: list[str],
    preserved_set: set[str],
    local_prefix: str,
    next_local_id: list[int],
    str_history: bytearray,
) -> None:
    tag_model = (cb.sec_tag_rodata, cb.sec_tag_data, cb.sec_tag_bss)[sec_idx]
    lbl_bit = cb.bit_item_has_lbl[sec_idx]

    i = 0
    n = len(stmts)
    while i < n:
        st = stmts[i]
        # Fuse leading sequential local label into 1-bit flag on the following item!
        has_fused_lbl = False
        if (
            isinstance(st, LabelDef)
            and st.name == f"{local_prefix}{next_local_id[0]}"
            and st.name not in preserved_set
            and i + 1 < n
            and not isinstance(stmts[i + 1], LabelDef)
        ):
            has_fused_lbl = True
            data_locals.append(st.name)
            next_local_id[0] += 1
            st = stmts[i + 1]
            i += 2
        else:
            i += 1

        if isinstance(st, LabelDef):
            tag_model.encode(enc, SEC_BARE_LABEL)
            expected_local = f"{local_prefix}{next_local_id[0]}"
            if st.name == expected_local and st.name not in preserved_set:
                enc.encode_uniform(0, 3)
                data_locals.append(st.name)
                next_local_id[0] += 1
            elif st.name in preserved_syms:
                enc.encode_uniform(1, 3)
                _enc_pres_sym_idx(enc, cb, preserved_syms.index(st.name), len(preserved_syms))
                data_locals.append(st.name)
            else:
                enc.encode_uniform(2, 3)
                _enc_id_str(enc, cb, st.name)
                data_locals.append(st.name)
            continue

        if isinstance(st, DataDir):
            d = st.directive
            if d in (".asciz", ".ascii") and len(st.items) == 1 and isinstance(st.items[0], bytes):
                tag_model.encode(enc, SEC_ASCIZ if d == ".asciz" else SEC_ASCII)
                lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
                _enc_string_blob(enc, cb, st.items[0], str_history)
                continue
            if d in (".long", ".word", ".byte", ".quad") and st.items and all(
                isinstance(it, IntLit) or (isinstance(it, Expr) and _split_sym_addend(it) is not None)
                for it in st.items
            ):
                t_id = (
                    SEC_LONGS if d == ".long"
                    else (SEC_WORDS if d == ".word" else (SEC_BYTES if d == ".byte" else SEC_QUADS))
                )
                tag_model.encode(enc, t_id)
                lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
                _enc_pos_small(enc, cb.arr_len, cb, len(st.items))
                all_ints = all(isinstance(it, IntLit) for it in st.items)
                if all_ints and len(st.items) >= 2:
                    vals = [it.value for it in st.items if isinstance(it, IntLit)]
                    deltas = [vals[0]] + [vals[k] - vals[k - 1] for k in range(1, len(vals))]
                    use_delta = sum(abs(x).bit_length() for x in deltas) < sum(abs(x).bit_length() for x in vals)
                    cb.bit_data_is_sym.encode(enc, 0)
                    cb.bit_data_use_delta.encode(enc, 1 if use_delta else 0)
                    for v in (deltas if use_delta else vals):
                        _enc_sint(enc, cb.sint_data, cb, v)
                else:
                    if len(st.items) >= 2:
                        cb.bit_data_is_sym.encode(enc, 1)
                    for it in st.items:
                        if isinstance(it, IntLit):
                            cb.bit_data_is_sym.encode(enc, 0)
                            _enc_sint(enc, cb.sint_data, cb, it.value)
                        else:
                            assert isinstance(it, Expr)
                            sa = _split_sym_addend(it)
                            assert sa is not None
                            cb.bit_data_is_sym.encode(enc, 1)
                            _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, False)
                continue
            if d in (".float", ".double") and st.items and all(
                isinstance(it, (FloatLit, IntLit)) for it in st.items
            ):
                is_s = d == ".float"
                tag_model.encode(enc, SEC_FLOATS if is_s else SEC_DOUBLES)
                lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
                _enc_pos_small(enc, cb.arr_len, cb, len(st.items))
                for it in st.items:
                    fv = float(it.value) if isinstance(it, (FloatLit, IntLit)) else 0.0
                    _enc_ieee_float(enc, cb, fv, is_s)
                continue

            tag_model.encode(enc, SEC_GEN_DATA)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            did = DATA_DIR_TO_ID.get(d)
            if did is not None:
                enc.encode_uniform(did, len(DATA_DIRECTIVES) + 1)
            else:
                enc.encode_uniform(len(DATA_DIRECTIVES), len(DATA_DIRECTIVES) + 1)
                _enc_id_str(enc, cb, d)
            _enc_pos_small(enc, cb.arr_len, cb, len(st.items))
            for it in st.items:
                if isinstance(it, bytes):
                    enc.encode_uniform(1, 2)
                    _enc_string_blob(enc, cb, it, str_history)
                else:
                    enc.encode_uniform(0, 2)
                    _enc_expr_v2(enc, cb, it, data_locals, preserved_syms, local_prefix, False)
            continue

        if isinstance(st, SpaceDir):
            tag_model.encode(enc, SEC_SPACE)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            if st.directive == ".space" and st.fill is None and isinstance(st.size, IntLit) and st.size.value >= 0:
                enc.encode_freq(0, 31, 32)
                if st.size.value % 4 == 0:
                    cb.bit_space_align4.encode(enc, 1)
                    _enc_pos_small(enc, cb.space_words, cb, st.size.value // 4)
                else:
                    cb.bit_space_align4.encode(enc, 0)
                    _enc_sint(enc, cb.sint_data, cb, st.size.value, use_mru=False)
            else:
                enc.encode_freq(31, 32, 32)
                _enc_id_str(enc, cb, st.directive)
                _enc_expr_v2(enc, cb, st.size, data_locals, preserved_syms, local_prefix, False)
                cb.bit_has_fill.encode(enc, 1 if st.fill is not None else 0)
                if st.fill is not None:
                    _enc_expr_v2(enc, cb, st.fill, data_locals, preserved_syms, local_prefix, False)
            continue

        if isinstance(st, AlignDir):
            tag_model.encode(enc, SEC_ALIGN)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            aid = 0 if st.directive == ".balign" else (1 if st.directive == ".align" else 2)
            cb.align_dir.encode(enc, aid)
            _enc_expr_v2(enc, cb, st.align, data_locals, preserved_syms, local_prefix, False)
            cb.bit_has_fill.encode(enc, 1 if st.fill is not None else 0)
            if st.fill is not None:
                _enc_expr_v2(enc, cb, st.fill, data_locals, preserved_syms, local_prefix, False)
            continue

        if isinstance(st, EquDir):
            tag_model.encode(enc, SEC_EQU)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            _enc_id_str(enc, cb, st.name)
            _enc_id_str(enc, cb, st.syntax)
            _enc_expr_v2(enc, cb, st.expr, data_locals, preserved_syms, local_prefix, False)
            continue

        raise TypeError(f"Unexpected statement in section {sec_idx}: {st!r}")

    tag_model.encode(enc, SEC_END)


def _dec_non_text_section(
    dec: ArithDecoder,
    cb: _V2ContextBank,
    sec_idx: int,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    next_local_id: list[int],
    str_history: bytearray,
) -> list[Statement]:
    tag_model = (cb.sec_tag_rodata, cb.sec_tag_data, cb.sec_tag_bss)[sec_idx]
    lbl_bit = cb.bit_item_has_lbl[sec_idx]
    out: list[Statement] = []

    while True:
        tag = tag_model.decode(dec)
        if tag == SEC_END:
            break
        if tag == SEC_BARE_LABEL:
            kind = dec.decode_uniform(3)
            if kind == 0:
                nm = f"{local_prefix}{next_local_id[0]}"
                next_local_id[0] += 1
            elif kind == 1:
                nm = preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms))]
            else:
                nm = _dec_id_str(dec, cb)
            data_locals.append(nm)
            out.append(LabelDef(nm))
            continue

        if lbl_bit.decode(dec):
            nm = f"{local_prefix}{next_local_id[0]}"
            next_local_id[0] += 1
            data_locals.append(nm)
            out.append(LabelDef(nm))

        if tag in (SEC_ASCIZ, SEC_ASCII):
            blob = _dec_string_blob(dec, cb, str_history)
            out.append(DataDir(".asciz" if tag == SEC_ASCIZ else ".ascii", [blob]))
        elif tag in (SEC_LONGS, SEC_WORDS, SEC_BYTES, SEC_QUADS):
            d = (
                ".long" if tag == SEC_LONGS
                else (".word" if tag == SEC_WORDS else (".byte" if tag == SEC_BYTES else ".quad"))
            )
            cnt = _dec_pos_small(dec, cb.arr_len, cb)
            items: list[Expr | bytes] = []
            if cnt >= 2 and cb.bit_data_is_sym.decode(dec) == 0:
                use_delta = cb.bit_data_use_delta.decode(dec)
                acc = 0
                for k in range(cnt):
                    v = _dec_sint(dec, cb.sint_data, cb)
                    if use_delta:
                        acc = v if k == 0 else (acc + v)
                        items.append(IntLit(acc))
                    else:
                        items.append(IntLit(v))
            else:
                for _ in range(cnt):
                    if cb.bit_data_is_sym.decode(dec) == 0:
                        items.append(IntLit(_dec_sint(dec, cb.sint_data, cb)))
                    else:
                        items.append(_dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, False))
            out.append(DataDir(d, items))
        elif tag in (SEC_FLOATS, SEC_DOUBLES):
            is_s = tag == SEC_FLOATS
            cnt = _dec_pos_small(dec, cb.arr_len, cb)
            out.append(DataDir(".float" if is_s else ".double", [_dec_ieee_float(dec, cb, is_s) for _ in range(cnt)]))
        elif tag == SEC_SPACE:
            t_sp = dec.get_target(32)
            if t_sp < 31:
                dec.consume_freq(0, 31, 32)
                if cb.bit_space_align4.decode(dec):
                    sz = _dec_pos_small(dec, cb.space_words, cb) * 4
                else:
                    sz = _dec_sint(dec, cb.sint_data, cb, use_mru=False)
                out.append(SpaceDir(".space", IntLit(sz), None))
            else:
                dec.consume_freq(31, 32, 32)
                d = _dec_id_str(dec, cb)
                sze = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False)
                fl = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False) if cb.bit_has_fill.decode(dec) else None
                out.append(SpaceDir(d, sze, fl))
        elif tag == SEC_ALIGN:
            aid = cb.align_dir.decode(dec)
            d = (".balign", ".align", ".p2align")[aid]
            al = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False)
            fl = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False) if cb.bit_has_fill.decode(dec) else None
            out.append(AlignDir(d, al, fl))
        elif tag == SEC_GEN_DATA:
            did = dec.decode_uniform(len(DATA_DIRECTIVES) + 1)
            d = DATA_DIRECTIVES[did] if did < len(DATA_DIRECTIVES) else _dec_id_str(dec, cb)
            cnt = _dec_pos_small(dec, cb.arr_len, cb)
            gitems: list[Expr | bytes] = []
            for _ in range(cnt):
                if dec.decode_uniform(2):
                    gitems.append(_dec_string_blob(dec, cb, str_history))
                else:
                    gitems.append(_dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False))
            out.append(DataDir(d, gitems))
        elif tag == SEC_EQU:
            nm = _dec_id_str(dec, cb)
            syn = _dec_id_str(dec, cb)
            ex = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False)
            out.append(EquDir(nm, ex, syn))
        else:
            raise ValueError(f"Invalid section tag {tag}")
    return out


def encode_v2_range(prog: Program) -> tuple[bytes, int]:
    """Encode a canonicalized `Program` with the X86C v2 bit-level context-modeled range coder.

    Emits a leading `0` bit as MSB of byte 0 (`0x00..0x7F`) so Mode 0 needs ZERO extra
    container header bytes! Returns `(complete_x86c_bytes, idioms_fused)`.
    """
    enc = ArithEncoder(leading_zero_bit=True)
    cb = _V2ContextBank()

    meta, secs, other = _split_program_sections(prog)
    _defs, preserved_set, _refs = _collect_all_refs_and_defs(prog)
    local_prefix = _detect_local_prefix(preserved_set)
    preserved_syms = sorted(preserved_set)

    text_stmts = secs[".text"]
    is_std_main = (
        len(meta) == 1
        and isinstance(meta[0], GlobalDir)
        and meta[0].symbol == "main"
        and meta[0].directive == ".globl"
        and len(text_stmts) > 0
        and isinstance(text_stmts[0], LabelDef)
        and text_stmts[0].name == "main"
    )
    cb.bit_std_main.encode(enc, 1 if is_std_main else 0)

    pfx_idx = ("L", "_L", "L_", "__L").index(local_prefix)
    if pfx_idx == 0:
        enc.encode_freq(0, 63, 64)
    else:
        enc.encode_freq(63, 64, 64)
        enc.encode_uniform(pfx_idx - 1, 3)

    extra_preserved = [s for s in preserved_syms if not (is_std_main and s == "main")]
    n_ext = len(extra_preserved)
    if n_ext < 5:
        cb.n_ext_syms.encode(enc, n_ext)
    else:
        cb.n_ext_syms.encode(enc, 5)
        _enc_sint(enc, cb.sint_data, cb, n_ext - 5, use_mru=False)
    used_libc_mask = 1 if is_std_main else 0
    for s in extra_preserved:
        used_libc_mask = _enc_preserved_name(enc, cb, s, used_libc_mask)

    _init_pres_sym_models(cb, preserved_syms)

    if not is_std_main:
        _enc_sint(enc, cb.sint_data, cb, len(meta), use_mru=False)
        for m in meta:
            if isinstance(m, GlobalDir):
                enc.encode_freq(0, 7, 8)
                enc.encode_uniform(preserved_syms.index(m.symbol), len(preserved_syms))
                enc.encode_freq(0, 31, 32) if m.directive == ".globl" else (
                    enc.encode_freq(31, 32, 32),
                    _enc_id_str(enc, cb, m.directive),
                )
            elif isinstance(m, VisibilityDir):
                enc.encode_freq(7, 8, 8)
                vid = VISIBILITY_TO_ID.get(m.directive)
                if vid is not None:
                    cb.vis_dir.encode(enc, vid)
                else:
                    cb.vis_dir.encode(enc, len(VISIBILITY_DIRECTIVES))
                    _enc_id_str(enc, cb, m.directive)
                _enc_sint(enc, cb.sint_data, cb, len(m.args), use_mru=False)
                for a in m.args:
                    enc.encode_uniform(preserved_syms.index(a), len(preserved_syms))

    smask = (4 if secs[".rodata"] else 0) | (2 if secs[".data"] else 0) | (1 if secs[".bss"] else 0)
    cb.sec_mask.encode(enc, smask)
    cb.bit_has_text.encode(enc, 1 if secs[".text"] else 0)
    cb.bit_has_other.encode(enc, 1 if other else 0)

    data_locals: list[str] = []
    next_local_id = [0]
    str_history = bytearray()
    for idx, sname in enumerate((".rodata", ".data", ".bss")):
        if secs[sname]:
            _enc_non_text_section(
                enc, cb, idx, secs[sname],
                data_locals, preserved_syms, preserved_set, local_prefix, next_local_id, str_history,
            )

    if len(data_locals) > 1:
        cb.data_sym_model = AdaptiveModel(len(data_locals), step=5)

    idioms_fused = 0
    if text_stmts:
        code_lbl_counts: dict[str, int] = {}
        code_lbl_idx: dict[str, int] = {}
        c_ord = 0
        for st in text_stmts:
            if isinstance(st, LabelDef):
                code_lbl_counts[st.name] = code_lbl_counts.get(st.name, 0) + 1
                code_lbl_idx[st.name] = c_ord
                c_ord += 1
        unique_code_lbls = {k: code_lbl_idx[k] for k, c in code_lbl_counts.items() if c == 1}

        seen_code_lbls = 1 if is_std_main else 0
        i = 1 if is_std_main else 0
        n = len(text_stmts)
        prev_ctx = _CTX_START

        def _code_delta(op: Operand) -> int | None:
            if isinstance(op, LabelTargetOp) and isinstance(op.expr, SymRef):
                t = unique_code_lbls.get(op.expr.name)
                if t is not None:
                    return t - seen_code_lbls
            return None

        def _emit_hot(op_id: int, next_ctx: int | None = None) -> None:
            nonlocal prev_ctx
            cb.op_model.encode(enc, prev_ctx, op_id)
            prev_ctx = _HOT_TO_CTX[op_id] if next_ctx is None else next_ctx

        def _emit_ext(ext_id: int, next_ctx: int = _CTX_EXT) -> None:
            nonlocal prev_ctx
            cb.op_model.encode(enc, prev_ctx, V2_ESC_EXT)
            cb.ext_op.encode(enc, ext_id)
            prev_ctx = next_ctx

        def _add_esp_words(st: Statement) -> int | None:
            if _is_plain(st, "addl", 2) and isinstance(st, Instruction):
                iv = _imm_int_val(st.operands[0])
                if iv is not None and iv > 0 and (iv % 4 == 0) and _reg32_id(st.operands[1]) == 4:
                    return iv // 4
            return None

        def _find_insn_lz(pos: int, min_len: int) -> tuple[int, int]:
            """Find longest non-overlapping Instruction-only match of length >= min_len."""
            if pos < min_len or n - pos < min_len or not isinstance(text_stmts[pos], Instruction):
                return (0, 0)
            best_l = 0
            best_d0 = 0
            max_m = min(17, n - pos)
            first = text_stmts[pos]
            lo_j = max(0, pos - max_m - 63)
            for j in range(pos - min_len, lo_j - 1, -1):
                if text_stmts[j] != first:
                    continue
                ml = 1
                lim = min(max_m, pos - j)
                while ml < lim and isinstance(text_stmts[j + ml], Instruction) and text_stmts[j + ml] == text_stmts[pos + ml]:
                    ml += 1
                if ml >= min_len:
                    d0 = (pos - ml) - j
                    if d0 < 64 and (ml > best_l or (ml == best_l and d0 < best_d0)):
                        best_l = ml
                        best_d0 = d0
            return (best_l, best_d0)

        def _emit_insn_lz(mlen: int, d0: int, pos: int) -> None:
            _emit_ext(V2X_INSN_LZ, _CTX_EXT)
            cb.insn_lz_len.encode(enc, mlen - 2)
            max_d0 = min(pos - mlen + 1, 64)
            if max_d0 <= 16:
                enc.encode_uniform(d0, max_d0)
            elif d0 < 16:
                cb.bit_insn_lz_near.encode(enc, 1)
                enc.encode_uniform(d0, 16)
            else:
                cb.bit_insn_lz_near.encode(enc, 0)
                enc.encode_uniform(d0 - 16, max_d0 - 16)

        while i < n:
            st = text_stmts[i]
            rem = n - i

            # ---- Long (3+ insn) instruction-stream LZ backreference ----
            if rem >= 3 and i >= 3:
                lz_l, lz_d0 = _find_insn_lz(i, 3)
                if lz_l >= 3:
                    _emit_insn_lz(lz_l, lz_d0, i)
                    idioms_fused += 1
                    i += lz_l
                    continue

            # ---- Multi-instruction macro-op idioms ----
            if rem >= 4:
                s1, s2, s3 = text_stmts[i + 1], text_stmts[i + 2], text_stmts[i + 3]
                if (
                    _is_plain(st, "popl", 1) and _reg32_id(st.operands[0]) == 7
                    and _is_plain(s1, "popl", 1) and _reg32_id(s1.operands[0]) == 6
                    and _is_plain(s2, "popl", 1) and _reg32_id(s2.operands[0]) == 3
                    and _is_plain(s3, "ret", 0)
                ):
                    _emit_ext(V2X_M_CALLEE_RET, _CTX_BRANCH)
                    idioms_fused += 1
                    i += 4
                    continue

            if rem >= 3:
                s1, s2 = text_stmts[i + 1], text_stmts[i + 2]
                if (
                    _is_plain(st, "pushl", 1) and _reg32_id(st.operands[0]) == 3
                    and _is_plain(s1, "pushl", 1) and _reg32_id(s1.operands[0]) == 6
                    and _is_plain(s2, "pushl", 1) and _reg32_id(s2.operands[0]) == 7
                ):
                    _emit_ext(V2X_M_PROLOGUE_CALLEE, _CTX_ALU)
                    idioms_fused += 1
                    i += 3
                    continue
                if (
                    _is_plain(st, "xorl", 2) and _reg32_id(st.operands[0]) == 0 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s1, "leave", 0)
                    and _is_plain(s2, "ret", 0)
                ):
                    _emit_hot(V2_M_ZERO_EAX_LEAVE_RET)
                    idioms_fused += 1
                    i += 3
                    continue
                if (
                    _is_plain(st, "movl", 2) and _imm_int_val(st.operands[0]) == 1 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s2, "int", 1) and _imm_int_val(s2.operands[0]) == 0x80
                ):
                    if _is_plain(s1, "xorl", 2) and _reg32_id(s1.operands[0]) == 3 and _reg32_id(s1.operands[1]) == 3:
                        _emit_hot(V2_M_EXIT0)
                        idioms_fused += 1
                        i += 3
                        continue
                    if _is_plain(s1, "movl", 2) and _imm_int_val(s1.operands[0]) == 0 and _reg32_id(s1.operands[1]) == 3:
                        _emit_hot(V2_M_EXIT_IMM0)
                        idioms_fused += 1
                        i += 3
                        continue

            if rem >= 2:
                s1 = text_stmts[i + 1]
                # pushl $sym; call fn [; addl $(w*4), %esp] (universal C cdecl call pattern!)
                if (
                    _is_plain(st, "pushl", 1) and isinstance(st, Instruction)
                    and isinstance(st.operands[0], ImmOp)
                    and _split_sym_addend(st.operands[0].expr) is not None
                    and _is_plain(s1, "call", 1) and isinstance(s1, Instruction)
                    and isinstance(s1.operands[0], LabelTargetOp) and isinstance(s1.operands[0].expr, SymRef)
                ):
                    cname = s1.operands[0].expr.name
                    if cname in preserved_syms or cname in unique_code_lbls:
                        w_opt = _add_esp_words(text_stmts[i + 2]) if rem >= 3 else None
                        w = w_opt if w_opt is not None else 0
                        sa = _split_sym_addend(st.operands[0].expr)
                        assert sa is not None
                        _emit_hot(V2_M_PUSH_CALL_CLEANUP)
                        _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)
                        if cname in preserved_syms:
                            cb.call_form.encode_excl(enc, 0, 4)
                            _enc_pres_sym_idx(enc, cb, preserved_syms.index(cname), len(preserved_syms), is_call=True)
                        else:
                            cb.call_form.encode_excl(enc, 1, 4)
                            _enc_delta(enc, cb, unique_code_lbls[cname] - seen_code_lbls)
                        _enc_stack_w(enc, cb, w, _STACK_NEG_MASK)
                        idioms_fused += 1
                        i += 3 if w > 0 else 2
                        continue
                if (
                    _is_plain(st, "pushl", 1) and _reg32_id(st.operands[0]) == 5
                    and _is_plain(s1, "movl", 2) and _reg32_id(s1.operands[0]) == 4 and _reg32_id(s1.operands[1]) == 5
                ):
                    _emit_hot(V2_M_PROLOGUE_FRAME)
                    idioms_fused += 1
                    i += 2
                    continue
                if _is_plain(st, "leave", 0) and _is_plain(s1, "ret", 0):
                    _emit_hot(V2_M_LEAVE_RET)
                    idioms_fused += 1
                    i += 2
                    continue
                if (
                    _is_plain(st, "xorl", 2) and _reg32_id(st.operands[0]) == 0 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s1, "ret", 0)
                ):
                    _emit_hot(V2_M_ZERO_EAX_RET)
                    idioms_fused += 1
                    i += 2
                    continue
                if (
                    _is_plain(st, "movl", 2) and _imm_int_val(st.operands[0]) == 4 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s1, "movl", 2) and _imm_int_val(s1.operands[0]) == 1 and _reg32_id(s1.operands[1]) == 3
                ):
                    _emit_ext(V2X_M_WRITE_STDOUT, _CTX_MOV)
                    idioms_fused += 1
                    i += 2
                    continue
                if _is_plain(st, "call", 1) and isinstance(st, Instruction):
                    w = _add_esp_words(s1)
                    if w is not None and isinstance(st.operands[0], LabelTargetOp) and isinstance(st.operands[0].expr, SymRef):
                        cname = st.operands[0].expr.name
                        if cname in preserved_syms or cname in unique_code_lbls:
                            _emit_hot(V2_M_CALL_CLEANUP)
                            if cname in preserved_syms:
                                cb.call_form.encode_excl(enc, 0, 4)
                                _enc_pres_sym_idx(enc, cb, preserved_syms.index(cname), len(preserved_syms), is_call=True)
                            else:
                                cb.call_form.encode_excl(enc, 1, 4)
                                _enc_delta(enc, cb, unique_code_lbls[cname] - seen_code_lbls)
                            _enc_stack_w(enc, cb, w, _STACK_NONPOS_MASK)
                            idioms_fused += 1
                            i += 2
                            continue
                if (
                    isinstance(s1, Instruction)
                    and not s1.prefixes
                    and s1.mnemonic in CANON_JCC_TO_CC4
                    and len(s1.operands) == 1
                ):
                    delta = _code_delta(s1.operands[0])
                    if delta is not None:
                        if (
                            _is_plain(st, "testl", 2) and isinstance(st, Instruction)
                            and _reg32_id(st.operands[0]) is not None
                            and _reg32_id(st.operands[0]) == _reg32_id(st.operands[1])
                        ):
                            _emit_hot(V2_M_TEST_SELF_JCC)
                            r = _reg32_id(st.operands[0])
                            assert r is not None
                            _enc_reg32_mru(enc, cb, r, is_dst=False)
                            cb.cc4.encode(enc, CANON_JCC_TO_CC4[s1.mnemonic])
                            _enc_delta(enc, cb, delta)
                            idioms_fused += 1
                            i += 2
                            continue
                        if (
                            _is_plain(st, "decl", 1) and isinstance(st, Instruction)
                            and _reg32_id(st.operands[0]) is not None
                            and s1.mnemonic == "jne"
                        ):
                            _emit_ext(V2X_M_DEC_JNE, _CTX_BRANCH)
                            r = _reg32_id(st.operands[0])
                            assert r is not None
                            _enc_reg32_mru(enc, cb, r, is_dst=True)
                            _enc_delta(enc, cb, delta)
                            idioms_fused += 1
                            i += 2
                            continue
                        if _is_plain(st, "cmpl", 2) and isinstance(st, Instruction):
                            c0, c1 = st.operands
                            cr0, cr1 = _reg32_id(c0), _reg32_id(c1)
                            civ0 = _imm_int_val(c0)
                            bsm0, bsm1 = _is_bare_sym_mem(c0), _is_bare_sym_mem(c1)
                            _emit_hot(V2_M_CMP_JCC)
                            if civ0 is not None and cr1 is not None:
                                cb.cmp_jcc_form.encode(enc, 0)
                                _enc_reg32_mru(enc, cb, cr1, is_dst=False)
                                _enc_sint(enc, cb.sint_imm, cb, civ0)
                            elif cr0 is not None and cr1 is not None:
                                cb.cmp_jcc_form.encode(enc, 1)
                                _enc_reg32_mru(enc, cb, cr0, is_dst=False)
                                _enc_reg32_mru(enc, cb, cr1, is_dst=False)
                            elif civ0 is not None and bsm1 is not None:
                                cb.cmp_jcc_form.encode(enc, 2)
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)
                                _enc_sint(enc, cb.sint_imm, cb, civ0)
                            elif bsm0 is not None and cr1 is not None:
                                cb.cmp_jcc_form.encode(enc, 3)
                                _enc_sym_addend(enc, cb, bsm0[0], bsm0[1], data_locals, preserved_syms, local_prefix, True)
                                _enc_reg32_mru(enc, cb, cr1, is_dst=False)
                            else:
                                cb.cmp_jcc_form.encode(enc, 4)
                                _enc_gen_op(enc, cb, c0, data_locals, preserved_syms, local_prefix)
                                _enc_gen_op(enc, cb, c1, data_locals, preserved_syms, local_prefix)
                            cb.cc4.encode(enc, CANON_JCC_TO_CC4[s1.mnemonic])
                            _enc_delta(enc, cb, delta)
                            idioms_fused += 1
                            i += 2
                            continue

            # ---- 2-instruction LZ backreference (after macros so 1-op macros win) ----
            if rem >= 2 and i >= 2:
                lz_l, lz_d0 = _find_insn_lz(i, 2)
                if lz_l >= 2:
                    _emit_insn_lz(lz_l, lz_d0, i)
                    idioms_fused += 1
                    i += lz_l
                    continue

            # ---- Labels & Align ----
            if isinstance(st, LabelDef):
                seen_code_lbls += 1
                expected_local = f"{local_prefix}{next_local_id[0]}"
                if st.name == expected_local and st.name not in preserved_set:
                    _emit_hot(V2_LOCAL_LABEL)
                    next_local_id[0] += 1
                else:
                    _emit_ext(V2X_NAMED_LABEL, _CTX_LABEL)
                    if st.name in preserved_syms:
                        enc.encode_freq(0, 31, 32)
                        enc.encode_uniform(preserved_syms.index(st.name), len(preserved_syms))
                    else:
                        enc.encode_freq(31, 32, 32)
                        _enc_id_str(enc, cb, st.name)
                i += 1
                continue

            if isinstance(st, AlignDir):
                _emit_ext(V2X_ALIGN, _CTX_EXT)
                aid = 0 if st.directive == ".balign" else (1 if st.directive == ".align" else 2)
                cb.align_dir.encode(enc, aid)
                _enc_expr_v2(enc, cb, st.align, data_locals, preserved_syms, local_prefix, True)
                cb.bit_has_fill.encode(enc, 1 if st.fill is not None else 0)
                if st.fill is not None:
                    _enc_expr_v2(enc, cb, st.fill, data_locals, preserved_syms, local_prefix, True)
                i += 1
                continue

            # ---- Single Typed Instructions ----
            if isinstance(st, Instruction):
                mn = st.mnemonic
                ops = st.operands
                nops = len(ops)

                if nops == 0 and mn in V2_ZERO_OP_TO_ID and (
                    not st.prefixes or (len(st.prefixes) == 1 and st.prefixes[0] in ("rep", "repe", "repne"))
                ):
                    _emit_ext(V2X_ZERO_OP, _CTX_BRANCH if mn == "ret" else _CTX_EXT)
                    cb.zero_op.encode(enc, V2_ZERO_OP_TO_ID[mn])
                    pfx_code = 0 if not st.prefixes else (1 if st.prefixes[0] == "rep" else (2 if st.prefixes[0] == "repe" else 3))
                    cb.rep_pfx.encode(enc, pfx_code)
                    i += 1
                    continue

                if not st.prefixes:
                    if mn == "int" and nops == 1 and _imm_int_val(ops[0]) == 0x80:
                        _emit_ext(V2X_ZERO_OP, _CTX_EXT)
                        cb.zero_op.encode(enc, V2_ZERO_OP_TO_ID["int80"])
                        cb.rep_pfx.encode(enc, 0)
                        i += 1
                        continue

                    if mn == "xorl" and nops == 2:
                        r0, r1 = _reg32_id(ops[0]), _reg32_id(ops[1])
                        if r0 is not None and r0 == r1:
                            _emit_hot(V2_M_ZERO_REG)
                            cb.reg32_zero.encode(enc, r0)
                            cb.last_reg32 = r0
                            idioms_fused += 1
                            i += 1
                            continue

                    if mn == "movl" and nops == 2:
                        op0, op1 = ops
                        r0, r1 = _reg32_id(op0), _reg32_id(op1)
                        iv0 = _imm_int_val(op0)
                        if r0 is not None and r1 is not None and r0 != r1:
                            _emit_hot(V2_MOVL)
                            cb.movl_form.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True, exclude_reg=r0)
                            i += 1
                            continue
                        if r1 is not None:
                            if iv0 is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 1)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue
                            bsm = _is_bare_sym_mem(op0)
                            if bsm is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 2)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)
                                i += 1
                                continue
                            if isinstance(op0, ImmOp):
                                sa = _split_sym_addend(op0.expr)
                                if sa is not None:
                                    _emit_hot(V2_MOVL)
                                    cb.movl_form.encode(enc, 3)
                                    _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                    _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)
                                    i += 1
                                    continue
                            ebps = _ebp_slot(op0)
                            if ebps is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 5)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_stack_w(enc, cb, ebps)
                                i += 1
                                continue
                            esps = _esp_slot(op0)
                            if esps is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 7)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_stack_w(enc, cb, esps, _STACK_NEG_MASK)
                                i += 1
                                continue
                            if isinstance(op0, MemOp):
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 10)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        if r0 is not None:
                            bsm1 = _is_bare_sym_mem(op1)
                            if bsm1 is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 4)
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)
                                i += 1
                                continue
                            ebps1 = _ebp_slot(op1)
                            if ebps1 is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 6)
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)
                                _enc_stack_w(enc, cb, ebps1)
                                i += 1
                                continue
                            esps1 = _esp_slot(op1)
                            if esps1 is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 8)
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)
                                _enc_stack_w(enc, cb, esps1, _STACK_NEG_MASK)
                                i += 1
                                continue
                            if isinstance(op1, MemOp):
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 11)
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)
                                _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        if iv0 is not None:
                            bsm1 = _is_bare_sym_mem(op1)
                            if bsm1 is not None:
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 9)
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue
                            if isinstance(op1, MemOp):
                                _emit_hot(V2_MOVL)
                                cb.movl_form.encode(enc, 12)
                                _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue

                    if mn == "pushl" and nops == 1:
                        op0 = ops[0]
                        r0 = _reg32_id(op0)
                        if r0 is not None:
                            _emit_hot(V2_PUSHL)
                            cb.push_form.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            i += 1
                            continue
                        if isinstance(op0, ImmOp):
                            sa = _split_sym_addend(op0.expr)
                            if sa is not None:
                                _emit_hot(V2_PUSHL)
                                cb.push_form.encode(enc, 1)
                                _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)
                                i += 1
                                continue
                            iv0 = _imm_int_val(op0)
                            if iv0 is not None:
                                _emit_hot(V2_PUSHL)
                                cb.push_form.encode(enc, 3)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue
                        bsm = _is_bare_sym_mem(op0)
                        if bsm is not None:
                            _emit_hot(V2_PUSHL)
                            cb.push_form.encode(enc, 2)
                            _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)
                            i += 1
                            continue
                        ebps = _ebp_slot(op0)
                        if ebps is not None:
                            _emit_hot(V2_PUSHL)
                            cb.push_form.encode(enc, 4)
                            _enc_stack_w(enc, cb, ebps)
                            i += 1
                            continue
                        if isinstance(op0, MemOp):
                            _emit_hot(V2_PUSHL)
                            cb.push_form.encode(enc, 5)
                            _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn == "popl" and nops == 1:
                        op0 = ops[0]
                        r0 = _reg32_id(op0)
                        if r0 is not None:
                            _emit_hot(V2_POPL)
                            cb.pop_form.encode(enc, 0)
                            cb.reg32_pop.encode(enc, r0)
                            cb.last_reg32 = r0
                            i += 1
                            continue
                        if isinstance(op0, MemOp):
                            _emit_hot(V2_POPL)
                            cb.pop_form.encode(enc, 1)
                            _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn in ("addl", "subl") and nops == 2:
                        r1_sp = _reg32_id(ops[1])
                        iv0_sp = _imm_int_val(ops[0])
                        if r1_sp == 4 and iv0_sp is not None and iv0_sp > 0 and (iv0_sp % 4 == 0):
                            _emit_hot(V2_ADD_SP)
                            w_sp = (iv0_sp // 4) if mn == "addl" else -(iv0_sp // 4)
                            _enc_stack_w(enc, cb, w_sp, 1)
                            i += 1
                            continue

                    if mn in V2_ALU_TO_ID and nops == 2:
                        op0, op1 = ops
                        r0, r1 = _reg32_id(op0), _reg32_id(op1)
                        iv0 = _imm_int_val(op0)
                        alu_id = V2_ALU_TO_ID[mn]
                        nxt_c = _CTX_CMP_TEST if mn == "cmpl" else _CTX_ALU
                        if iv0 is not None and r1 is not None:
                            _emit_hot(V2_ALU_L, nxt_c)
                            cb.alu_op.encode(enc, alu_id)
                            cb.alu_form.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            if r1 == 4 and mn in ("addl", "subl") and (iv0 % 4 == 0):
                                cb.bit_stack_align4.encode(enc, 1)
                                _enc_stack_w(enc, cb, iv0 // 4)
                            else:
                                if r1 == 4 and mn in ("addl", "subl"):
                                    cb.bit_stack_align4.encode(enc, 0)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                            i += 1
                            continue
                        if r0 is not None and r1 is not None:
                            _emit_hot(V2_ALU_L, nxt_c)
                            cb.alu_op.encode(enc, alu_id)
                            cb.alu_form.encode(enc, 1)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue
                        if r1 is not None:
                            bsm = _is_bare_sym_mem(op0)
                            if bsm is not None:
                                _emit_hot(V2_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 2)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)
                                i += 1
                                continue
                            ebps = _ebp_slot(op0)
                            if ebps is not None:
                                _emit_hot(V2_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 4)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_stack_w(enc, cb, ebps)
                                i += 1
                                continue
                            if isinstance(op0, MemOp):
                                _emit_hot(V2_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 5)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        if iv0 is not None:
                            bsm1 = _is_bare_sym_mem(op1)
                            if bsm1 is not None:
                                _emit_hot(V2_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 3)
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue
                            if isinstance(op1, MemOp):
                                _emit_hot(V2_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 7)
                                _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue
                        if r0 is not None and isinstance(op1, MemOp):
                            _emit_hot(V2_ALU_L, nxt_c)
                            cb.alu_op.encode(enc, alu_id)
                            cb.alu_form.encode(enc, 6)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn == "testl" and nops == 2:
                        r0, r1 = _reg32_id(ops[0]), _reg32_id(ops[1])
                        iv0 = _imm_int_val(ops[0])
                        if r0 is not None and r1 is not None:
                            _emit_ext(V2X_TESTL, _CTX_CMP_TEST)
                            cb.test_form.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            _enc_reg32_mru(enc, cb, r1, is_dst=False)
                            i += 1
                            continue
                        if iv0 is not None and r1 is not None:
                            _emit_ext(V2X_TESTL, _CTX_CMP_TEST)
                            cb.test_form.encode(enc, 1)
                            _enc_reg32_mru(enc, cb, r1, is_dst=False)
                            _enc_sint(enc, cb.sint_imm, cb, iv0)
                            i += 1
                            continue

                    if mn in V2_UNARY_TO_ID and nops == 1:
                        r0 = _reg32_id(ops[0])
                        if r0 is not None:
                            _emit_hot(V2_UNARY_L)
                            cb.unary_op.encode(enc, V2_UNARY_TO_ID[mn])
                            cb.unary_is_mem.encode(enc, 0)
                            cb.reg32_cnt.encode(enc, r0)
                            cb.last_reg32 = r0
                            i += 1
                            continue
                        if isinstance(ops[0], MemOp):
                            _emit_hot(V2_UNARY_L)
                            cb.unary_op.encode(enc, V2_UNARY_TO_ID[mn])
                            cb.unary_is_mem.encode(enc, 1)
                            _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn == "imull":
                        if nops == 1 and _reg32_id(ops[0]) is not None:
                            _emit_ext(V2X_IMULL, _CTX_ALU)
                            cb.imul_form.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, _reg32_id(ops[0]), is_dst=False)  # type: ignore[arg-type]
                            i += 1
                            continue
                        if nops == 1 and isinstance(ops[0], MemOp):
                            _emit_ext(V2X_IMULL, _CTX_ALU)
                            cb.imul_form.encode(enc, 1)
                            _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue
                        if nops == 2 and _reg32_id(ops[1]) is not None:
                            r1 = _reg32_id(ops[1])
                            assert r1 is not None
                            if _reg32_id(ops[0]) is not None:
                                _emit_ext(V2X_IMULL, _CTX_ALU)
                                cb.imul_form.encode(enc, 2)
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[0]), is_dst=False)  # type: ignore[arg-type]
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                i += 1
                                continue
                            if isinstance(ops[0], MemOp):
                                _emit_ext(V2X_IMULL, _CTX_ALU)
                                cb.imul_form.encode(enc, 3)
                                _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                                i += 1
                                continue
                        if nops == 3 and _imm_int_val(ops[0]) is not None and _reg32_id(ops[2]) is not None:
                            iv0 = _imm_int_val(ops[0])
                            r2 = _reg32_id(ops[2])
                            assert iv0 is not None and r2 is not None
                            if _reg32_id(ops[1]) is not None:
                                _emit_ext(V2X_IMULL, _CTX_ALU)
                                cb.imul_form.encode(enc, 4)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=False)  # type: ignore[arg-type]
                                _enc_reg32_mru(enc, cb, r2, is_dst=True)
                                i += 1
                                continue
                            if isinstance(ops[1], MemOp):
                                _emit_ext(V2X_IMULL, _CTX_ALU)
                                cb.imul_form.encode(enc, 5)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                _enc_mem_v2(enc, cb, ops[1], data_locals, preserved_syms, local_prefix)
                                _enc_reg32_mru(enc, cb, r2, is_dst=True)
                                i += 1
                                continue

                    if mn in V2_SHIFT_TO_ID and nops == 2:
                        r1 = _reg32_id(ops[1])
                        is_mem = isinstance(ops[1], MemOp)
                        iv0 = _imm_int_val(ops[0])
                        is_cl = isinstance(ops[0], RegOp) and ops[0].name == "cl"
                        if (r1 is not None or is_mem) and (iv0 is not None or is_cl):
                            _emit_ext(V2X_SHIFT_L, _CTX_EXT)
                            cb.shift_op.encode(enc, V2_SHIFT_TO_ID[mn])
                            if is_cl:
                                cb.shift_cnt_form.encode(enc, 1)
                            elif iv0 == 1:
                                cb.shift_cnt_form.encode(enc, 0)
                            else:
                                assert iv0 is not None
                                cb.shift_cnt_form.encode(enc, 2)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                            if r1 is not None:
                                cb.shift_is_mem.encode(enc, 0)
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            else:
                                assert isinstance(ops[1], MemOp)
                                cb.shift_is_mem.encode(enc, 1)
                                _enc_mem_v2(enc, cb, ops[1], data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn in V2_BIT_TO_ID and nops == 2:
                        r0, r1 = _reg32_id(ops[0]), _reg32_id(ops[1])
                        iv0 = _imm_int_val(ops[0])
                        if r0 is not None and r1 is not None:
                            _emit_ext(V2X_BITOP_L, _CTX_EXT)
                            cb.bit_op.encode(enc, V2_BIT_TO_ID[mn])
                            cb.bit_form.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue
                        if iv0 is not None and r1 is not None:
                            _emit_ext(V2X_BITOP_L, _CTX_EXT)
                            cb.bit_op.encode(enc, V2_BIT_TO_ID[mn])
                            cb.bit_form.encode(enc, 1)
                            _enc_sint(enc, cb.sint_imm, cb, iv0)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue

                    if mn == "leal" and nops == 2 and isinstance(ops[0], MemOp) and _reg32_id(ops[1]) is not None:
                        _emit_ext(V2X_LEAL, _CTX_MOV)
                        _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                        _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=True)  # type: ignore[arg-type]
                        i += 1
                        continue

                    if mn in ("xchgl", "xchgw", "xchgb") and nops == 2:
                        if mn == "xchgl" and _reg32_id(ops[0]) is not None and _reg32_id(ops[1]) is not None:
                            _emit_ext(V2X_XCHG, _CTX_EXT)
                            cb.xchg_size.encode(enc, 0)
                            cb.xchg_is_mem.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, _reg32_id(ops[0]), is_dst=False)  # type: ignore[arg-type]
                            _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=True)   # type: ignore[arg-type]
                            i += 1
                            continue
                        if (
                            mn == "xchgw"
                            and isinstance(ops[0], RegOp) and ops[0].name in REG16_TO_ID
                            and isinstance(ops[1], RegOp) and ops[1].name in REG16_TO_ID
                        ):
                            _emit_ext(V2X_XCHG, _CTX_EXT)
                            cb.xchg_size.encode(enc, 1)
                            cb.xchg_is_mem.encode(enc, 0)
                            cb.reg16.encode(enc, REG16_TO_ID[ops[0].name])
                            cb.reg16.encode(enc, REG16_TO_ID[ops[1].name])
                            i += 1
                            continue
                        if (
                            mn == "xchgb"
                            and isinstance(ops[0], RegOp) and ops[0].name in REG8_TO_ID
                            and isinstance(ops[1], RegOp) and ops[1].name in REG8_TO_ID
                        ):
                            _emit_ext(V2X_XCHG, _CTX_EXT)
                            cb.xchg_size.encode(enc, 2)
                            cb.xchg_is_mem.encode(enc, 0)
                            cb.reg8.encode(enc, REG8_TO_ID[ops[0].name])
                            cb.reg8.encode(enc, REG8_TO_ID[ops[1].name])
                            i += 1
                            continue

                    if mn in V2_MOVX_TO_ID and nops == 2 and isinstance(ops[1], RegOp):
                        dst_ok = (ops[1].name in REG16_TO_ID) if mn.endswith("w") else (ops[1].name in REG32_TO_ID)
                        if dst_ok and (
                            isinstance(ops[0], MemOp)
                            or (isinstance(ops[0], RegOp) and ops[0].name in (REG8_TO_ID if mn[4] == "b" else REG16_TO_ID))
                        ):
                            _emit_ext(V2X_MOVX, _CTX_EXT)
                            cb.movx_op.encode(enc, V2_MOVX_TO_ID[mn])
                            if isinstance(ops[0], MemOp):
                                cb.movx_src_is_mem.encode(enc, 1)
                                _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            else:
                                assert isinstance(ops[0], RegOp)
                                cb.movx_src_is_mem.encode(enc, 0)
                                if mn[4] == "b":
                                    cb.reg8.encode(enc, REG8_TO_ID[ops[0].name])
                                else:
                                    cb.reg16.encode(enc, REG16_TO_ID[ops[0].name])
                            if mn.endswith("w"):
                                cb.reg16.encode(enc, REG16_TO_ID[ops[1].name])
                            else:
                                _enc_reg32_mru(enc, cb, REG32_TO_ID[ops[1].name], is_dst=True)
                            i += 1
                            continue

                    if mn in V2_GP8_16_TO_ID:
                        is_w = mn.endswith("w")
                        rmap = REG16_TO_ID if is_w else REG8_TO_ID
                        rmod = cb.reg16 if is_w else cb.reg8
                        nxt_c = _CTX_CMP_TEST if mn.startswith(("cmp", "test")) else _CTX_EXT
                        if nops == 1:
                            op0 = ops[0]
                            if isinstance(op0, RegOp) and op0.name in rmap:
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 0)
                                rmod.encode(enc, rmap[op0.name])
                                i += 1
                                continue
                            iv0 = _imm_int_val(op0)
                            if iv0 is not None:
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 1)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                i += 1
                                continue
                            if isinstance(op0, MemOp):
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 2)
                                _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        elif nops == 2:
                            op0, op1 = ops
                            r0_s = rmap.get(op0.name) if isinstance(op0, RegOp) else None
                            r1_s = rmap.get(op1.name) if isinstance(op1, RegOp) else None
                            iv0 = _imm_int_val(op0)
                            if r0_s is not None and r1_s is not None:
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 0)
                                rmod.encode(enc, r0_s)
                                rmod.encode(enc, r1_s)
                                i += 1
                                continue
                            if iv0 is not None and r1_s is not None:
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 1)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                rmod.encode(enc, r1_s)
                                i += 1
                                continue
                            if isinstance(op0, MemOp) and r1_s is not None:
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 2)
                                _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                rmod.encode(enc, r1_s)
                                i += 1
                                continue
                            if r0_s is not None and isinstance(op1, MemOp):
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 3)
                                rmod.encode(enc, r0_s)
                                _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                            if iv0 is not None and isinstance(op1, MemOp):
                                _emit_ext(V2X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 4)
                                _enc_sint(enc, cb.sint_imm, cb, iv0)
                                _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue

                    if mn == "call" and nops == 1:
                        op0 = ops[0]
                        if isinstance(op0, LabelTargetOp) and isinstance(op0.expr, SymRef):
                            cname = op0.expr.name
                            if cname in preserved_syms:
                                _emit_hot(V2_CALL)
                                cb.call_form.encode(enc, 0)
                                _enc_pres_sym_idx(enc, cb, preserved_syms.index(cname), len(preserved_syms), is_call=True)
                                i += 1
                                continue
                            if cname in unique_code_lbls:
                                _emit_hot(V2_CALL)
                                cb.call_form.encode(enc, 1)
                                _enc_delta(enc, cb, unique_code_lbls[cname] - seen_code_lbls)
                                i += 1
                                continue
                        if isinstance(op0, IndirectOp):
                            _emit_hot(V2_CALL)
                            cb.call_form.encode(enc, 2)
                            _enc_gen_op(enc, cb, op0.target, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn == "jmp" and nops == 1:
                        op0 = ops[0]
                        delta = _code_delta(op0)
                        if delta is not None:
                            _emit_hot(V2_JMP)
                            cb.jmp_form.encode(enc, 0)
                            _enc_delta(enc, cb, delta)
                            i += 1
                            continue
                        if isinstance(op0, IndirectOp):
                            _emit_hot(V2_JMP)
                            cb.jmp_form.encode(enc, 1)
                            _enc_gen_op(enc, cb, op0.target, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn in CANON_JCC_TO_CC4 and nops == 1:
                        delta = _code_delta(ops[0])
                        if delta is not None:
                            _emit_hot(V2_JCC)
                            cb.cc4.encode(enc, CANON_JCC_TO_CC4[mn])
                            _enc_delta(enc, cb, delta)
                            i += 1
                            continue

                    if mn in V2_LOOP_TO_ID and nops == 1:
                        delta = _code_delta(ops[0])
                        if delta is not None:
                            _emit_ext(V2X_LOOP, _CTX_BRANCH)
                            cb.loop_op.encode(enc, V2_LOOP_TO_ID[mn])
                            _enc_delta(enc, cb, delta)
                            i += 1
                            continue

                    if mn in CANON_SETCC_TO_CC4 and nops == 1:
                        op0 = ops[0]
                        if isinstance(op0, RegOp) and op0.name in REG8_TO_ID:
                            _emit_ext(V2X_SETCC, _CTX_EXT)
                            cb.cc4.encode(enc, CANON_SETCC_TO_CC4[mn])
                            cb.setcc_is_mem.encode(enc, 0)
                            cb.reg8.encode(enc, REG8_TO_ID[op0.name])
                            i += 1
                            continue
                        if isinstance(op0, MemOp):
                            _emit_ext(V2X_SETCC, _CTX_EXT)
                            cb.cc4.encode(enc, CANON_SETCC_TO_CC4[mn])
                            cb.setcc_is_mem.encode(enc, 1)
                            _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn in CANON_CMOVCC_TO_CC4 and nops == 2 and _reg32_id(ops[1]) is not None:
                        r1 = _reg32_id(ops[1])
                        assert r1 is not None
                        if _reg32_id(ops[0]) is not None:
                            _emit_ext(V2X_CMOVCC, _CTX_EXT)
                            cb.cc4.encode(enc, CANON_CMOVCC_TO_CC4[mn])
                            cb.cmov_is_mem.encode(enc, 0)
                            _enc_reg32_mru(enc, cb, _reg32_id(ops[0]), is_dst=False)  # type: ignore[arg-type]
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue
                        if isinstance(ops[0], MemOp):
                            _emit_ext(V2X_CMOVCC, _CTX_EXT)
                            cb.cc4.encode(enc, CANON_CMOVCC_TO_CC4[mn])
                            cb.cmov_is_mem.encode(enc, 1)
                            _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue

                    if mn in V2_FPU_TO_ID:
                        if nops == 0:
                            _emit_ext(V2X_FPU, _CTX_EXT)
                            cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                            cb.fpu_form.encode(enc, 0)
                            i += 1
                            continue
                        if nops == 1 and isinstance(ops[0], MemOp):
                            _emit_ext(V2X_FPU, _CTX_EXT)
                            cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                            cb.fpu_form.encode(enc, 1)
                            _enc_mem_v2(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue
                        if nops == 1 and isinstance(ops[0], RegOp) and ops[0].name in ST_TO_ID:
                            _emit_ext(V2X_FPU, _CTX_EXT)
                            cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                            cb.fpu_form.encode(enc, 2)
                            cb.reg_st.encode(enc, ST_TO_ID[ops[0].name])
                            i += 1
                            continue
                        if (
                            nops == 2
                            and isinstance(ops[0], RegOp) and ops[0].name in ST_TO_ID
                            and isinstance(ops[1], RegOp) and ops[1].name in ST_TO_ID
                        ):
                            if ops[1].name == "st(0)":
                                _emit_ext(V2X_FPU, _CTX_EXT)
                                cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                                cb.fpu_form.encode(enc, 3)
                                cb.reg_st.encode(enc, ST_TO_ID[ops[0].name])
                                i += 1
                                continue
                            if ops[0].name == "st(0)":
                                _emit_ext(V2X_FPU, _CTX_EXT)
                                cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                                cb.fpu_form.encode(enc, 4)
                                cb.reg_st.encode(enc, ST_TO_ID[ops[1].name])
                                i += 1
                                continue

                    if mn in V2_SSE_TO_ID and nops == 2:
                        op0, op1 = ops
                        x0 = XMM_TO_ID.get(op0.name) if isinstance(op0, RegOp) else None
                        x1 = XMM_TO_ID.get(op1.name) if isinstance(op1, RegOp) else None
                        r0, r1 = _reg32_id(op0), _reg32_id(op1)
                        nxt_c = _CTX_CMP_TEST if mn in ("ucomiss", "ucomisd", "comiss", "comisd") else _CTX_EXT
                        if x0 is not None and x1 is not None:
                            _emit_ext(V2X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 0)
                            cb.reg_xmm.encode(enc, x0)
                            cb.reg_xmm.encode(enc, x1)
                            i += 1
                            continue
                        if isinstance(op0, MemOp) and x1 is not None:
                            _emit_ext(V2X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 1)
                            _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            cb.reg_xmm.encode(enc, x1)
                            i += 1
                            continue
                        if x0 is not None and isinstance(op1, MemOp):
                            _emit_ext(V2X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 2)
                            cb.reg_xmm.encode(enc, x0)
                            _enc_mem_v2(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue
                        if r0 is not None and x1 is not None:
                            _emit_ext(V2X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 3)
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)
                            cb.reg_xmm.encode(enc, x1)
                            i += 1
                            continue
                        if x0 is not None and r1 is not None:
                            _emit_ext(V2X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 4)
                            cb.reg_xmm.encode(enc, x0)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue
                        if isinstance(op0, MemOp) and r1 is not None:
                            _emit_ext(V2X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 5)
                            _enc_mem_v2(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)
                            i += 1
                            continue

                # Universal fallback instruction
                _emit_ext(V2X_GEN_INSN, _CTX_EXT)
                mid = STATIC_MNEM_TO_ID.get(mn)
                if mid is not None:
                    cb.gen_mnem.encode(enc, mid)
                else:
                    cb.gen_mnem.encode(enc, len(STATIC_MNEMONICS))
                    _enc_id_str(enc, cb, mn)
                _enc_sint(enc, cb.sint_data, cb, len(st.prefixes), use_mru=False)
                for pfx in st.prefixes:
                    pid = PREFIX_TO_ID.get(pfx)
                    if pid is not None:
                        enc.encode_uniform(pid, len(PREFIX_NAMES) + 1)
                    else:
                        enc.encode_uniform(len(PREFIX_NAMES), len(PREFIX_NAMES) + 1)
                        _enc_id_str(enc, cb, pfx)
                _enc_sint(enc, cb.sint_data, cb, nops, use_mru=False)
                for op in ops:
                    _enc_gen_op(enc, cb, op, data_locals, preserved_syms, local_prefix)
                i += 1
                continue

            raise TypeError(f"Unsupported statement in .text: {st!r}")

        _emit_hot(V2_END_TEXT)

    if other:
        other_bytes = encode_micro_isa(Program(statements=other)).micro_bytes
        _enc_sint(enc, cb.sint_data, cb, len(other_bytes), use_mru=False)
        for b in other_bytes:
            enc.encode_bits(b, 8)

    return enc.finish(), idioms_fused


def decode_v2_range(data: bytes) -> Program:
    """Decode a Mode-0 `X86C v2` range-coded `.x86c` buffer back into a `Program` IR."""
    dec = ArithDecoder(data, skip_leading_bit=True)
    cb = _V2ContextBank()

    is_std_main = bool(cb.bit_std_main.decode(dec))
    t_pfx = dec.get_target(64)
    if t_pfx < 63:
        dec.consume_freq(0, 63, 64)
        local_prefix = "L"
    else:
        dec.consume_freq(63, 64, 64)
        local_prefix = ("_L", "L_", "__L")[dec.decode_uniform(3)]

    n_ext_raw = cb.n_ext_syms.decode(dec)
    n_extra = n_ext_raw if n_ext_raw < 5 else (5 + _dec_sint(dec, cb.sint_data, cb, use_mru=False))
    used_libc_mask = 1 if is_std_main else 0
    extra_preserved: list[str] = []
    for _ in range(n_extra):
        nm, used_libc_mask = _dec_preserved_name(dec, cb, used_libc_mask)
        extra_preserved.append(nm)
    preserved_syms = sorted(set(extra_preserved) | ({"main"} if is_std_main else set()))
    _init_pres_sym_models(cb, preserved_syms)

    meta: list[Statement] = []
    if is_std_main:
        meta.append(GlobalDir("main", ".globl"))
    else:
        n_meta = _dec_sint(dec, cb.sint_data, cb, use_mru=False)
        for _ in range(n_meta):
            t_m = dec.get_target(8)
            if t_m < 7:
                dec.consume_freq(0, 7, 8)
                sym = preserved_syms[dec.decode_uniform(len(preserved_syms))]
                t_d = dec.get_target(32)
                if t_d < 31:
                    dec.consume_freq(0, 31, 32)
                    d = ".globl"
                else:
                    dec.consume_freq(31, 32, 32)
                    d = _dec_id_str(dec, cb)
                meta.append(GlobalDir(sym, d))
            else:
                dec.consume_freq(7, 8, 8)
                vid = cb.vis_dir.decode(dec)
                d = VISIBILITY_DIRECTIVES[vid] if vid < len(VISIBILITY_DIRECTIVES) else _dec_id_str(dec, cb)
                acnt = _dec_sint(dec, cb.sint_data, cb, use_mru=False)
                args = [preserved_syms[dec.decode_uniform(len(preserved_syms))] for _ in range(acnt)]
                meta.append(VisibilityDir(d, args))

    smask = cb.sec_mask.decode(dec)
    has_sec = [bool(smask & 4), bool(smask & 2), bool(smask & 1), bool(cb.bit_has_text.decode(dec))]
    has_other = bool(cb.bit_has_other.decode(dec))

    stmts: list[Statement] = list(meta)
    data_locals: list[str] = []
    next_local_id = [0]
    str_history = bytearray()

    for idx, sname in enumerate((".rodata", ".data", ".bss")):
        if has_sec[idx]:
            raw = ".section .rodata" if sname == ".rodata" else sname
            stmts.append(SectionDir(sname, raw))
            stmts.extend(
                _dec_non_text_section(
                    dec, cb, idx, data_locals, preserved_syms, local_prefix, next_local_id, str_history
                )
            )

    if len(data_locals) > 1:
        cb.data_sym_model = AdaptiveModel(len(data_locals), step=5)

    if has_sec[3]:
        stmts.append(SectionDir(".text", ".text"))
        text_stmts: list[Statement] = []
        code_lbl_names: list[str] = []
        if is_std_main:
            text_stmts.append(LabelDef("main"))
            code_lbl_names.append("main")

        prev_ctx = _CTX_START

        while True:
            op = cb.op_model.decode(dec, prev_ctx)
            if op == V2_END_TEXT:
                break
            next_ctx = _HOT_TO_CTX[op]
            seen_code_lbls = len(code_lbl_names)

            if op == V2_LOCAL_LABEL:
                nm = f"{local_prefix}{next_local_id[0]}"
                next_local_id[0] += 1
                text_stmts.append(LabelDef(nm))
                code_lbl_names.append(nm)
            elif op == V2_M_PROLOGUE_FRAME:
                text_stmts.append(Instruction("pushl", [RegOp("ebp")]))
                text_stmts.append(Instruction("movl", [RegOp("esp"), RegOp("ebp")]))
            elif op == V2_M_LEAVE_RET:
                text_stmts.append(Instruction("leave", []))
                text_stmts.append(Instruction("ret", []))
            elif op == V2_M_ZERO_EAX_LEAVE_RET:
                text_stmts.append(Instruction("xorl", [RegOp("eax"), RegOp("eax")]))
                text_stmts.append(Instruction("leave", []))
                text_stmts.append(Instruction("ret", []))
            elif op == V2_M_ZERO_EAX_RET:
                text_stmts.append(Instruction("xorl", [RegOp("eax"), RegOp("eax")]))
                text_stmts.append(Instruction("ret", []))
            elif op == V2_M_EXIT0:
                text_stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("eax")]))
                text_stmts.append(Instruction("xorl", [RegOp("ebx"), RegOp("ebx")]))
                text_stmts.append(Instruction("int", [ImmOp(IntLit(0x80))]))
            elif op == V2_M_EXIT_IMM0:
                text_stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("eax")]))
                text_stmts.append(Instruction("movl", [ImmOp(IntLit(0)), RegOp("ebx")]))
                text_stmts.append(Instruction("int", [ImmOp(IntLit(0x80))]))
            elif op == V2_M_ZERO_REG:
                r_id = cb.reg32_zero.decode(dec)
                cb.last_reg32 = r_id
                r = REG32_NAMES[r_id]
                text_stmts.append(Instruction("xorl", [RegOp(r), RegOp(r)]))
            elif op == V2_M_PUSH_CALL_CLEANUP:
                ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                cf = cb.call_form.decode_excl(dec, 4)
                if cf == 0:
                    tgt: Operand = LabelTargetOp(SymRef(preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), is_call=True)]))
                else:
                    delta = _dec_delta(dec, cb)
                    tgt = _DeferredCodeTarget(seen_code_lbls + delta)
                w = _dec_stack_w(dec, cb, _STACK_NEG_MASK)
                text_stmts.append(Instruction("pushl", [ImmOp(ex)]))
                text_stmts.append(Instruction("call", [tgt]))
                if w > 0:
                    text_stmts.append(Instruction("addl", [ImmOp(IntLit(w * 4)), RegOp("esp")]))
            elif op == V2_M_CALL_CLEANUP:
                cf = cb.call_form.decode_excl(dec, 4)
                if cf == 0:
                    tgt = LabelTargetOp(SymRef(preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), is_call=True)]))
                else:
                    delta = _dec_delta(dec, cb)
                    tgt = _DeferredCodeTarget(seen_code_lbls + delta)
                w = _dec_stack_w(dec, cb, _STACK_NONPOS_MASK)
                text_stmts.append(Instruction("call", [tgt]))
                text_stmts.append(Instruction("addl", [ImmOp(IntLit(w * 4)), RegOp("esp")]))
            elif op == V2_M_TEST_SELF_JCC:
                r = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                cc = CANON_JCC_16[cb.cc4.decode(dec)]
                delta = _dec_delta(dec, cb)
                text_stmts.append(Instruction("testl", [RegOp(r), RegOp(r)]))
                text_stmts.append(Instruction(cc, [_DeferredCodeTarget(seen_code_lbls + delta)]))
            elif op == V2_M_CMP_JCC:
                cf = cb.cmp_jcc_form.decode(dec)
                if cf == 0:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    c0_op: Operand = ImmOp(IntLit(iv))
                    c1_op: Operand = RegOp(r1)
                elif cf == 1:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    c0_op, c1_op = RegOp(r0), RegOp(r1)
                elif cf == 2:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    c0_op, c1_op = ImmOp(IntLit(iv)), MemOp(disp=ex)
                elif cf == 3:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    c0_op, c1_op = MemOp(disp=ex), RegOp(r1)
                else:
                    c0_op = _dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix)
                    c1_op = _dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix)
                cc = CANON_JCC_16[cb.cc4.decode(dec)]
                delta = _dec_delta(dec, cb)
                text_stmts.append(Instruction("cmpl", [c0_op, c1_op]))
                text_stmts.append(Instruction(cc, [_DeferredCodeTarget(seen_code_lbls + delta)]))
            elif op == V2_MOVL:
                mf = cb.movl_form.decode(dec)
                if mf == 0:
                    r0_id = _dec_reg32_mru(dec, cb, is_dst=False)
                    r1_id = _dec_reg32_mru(dec, cb, is_dst=True, exclude_reg=r0_id)
                    text_stmts.append(Instruction("movl", [RegOp(REG32_NAMES[r0_id]), RegOp(REG32_NAMES[r1_id])]))
                elif mf == 1:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    text_stmts.append(Instruction("movl", [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif mf == 2:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    text_stmts.append(Instruction("movl", [MemOp(disp=ex), RegOp(r1)]))
                elif mf == 3:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    text_stmts.append(Instruction("movl", [ImmOp(ex), RegOp(r1)]))
                elif mf == 4:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    text_stmts.append(Instruction("movl", [RegOp(r0), MemOp(disp=ex)]))
                elif mf == 5:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    sw = _dec_stack_w(dec, cb)
                    text_stmts.append(Instruction("movl", [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp"), RegOp(r1)]))
                elif mf == 6:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    sw = _dec_stack_w(dec, cb)
                    text_stmts.append(Instruction("movl", [RegOp(r0), MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp")]))
                elif mf == 7:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    uw = _dec_stack_w(dec, cb, _STACK_NEG_MASK)
                    text_stmts.append(Instruction("movl", [MemOp(disp=None if uw == 0 else IntLit(uw * 4), base="esp"), RegOp(r1)]))
                elif mf == 8:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    uw = _dec_stack_w(dec, cb, _STACK_NEG_MASK)
                    text_stmts.append(Instruction("movl", [RegOp(r0), MemOp(disp=None if uw == 0 else IntLit(uw * 4), base="esp")]))
                elif mf == 9:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    text_stmts.append(Instruction("movl", [ImmOp(IntLit(iv)), MemOp(disp=ex)]))
                elif mf == 10:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    text_stmts.append(Instruction("movl", [m, RegOp(r1)]))
                elif mf == 11:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    text_stmts.append(Instruction("movl", [RegOp(r0), m]))
                else:
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    text_stmts.append(Instruction("movl", [ImmOp(IntLit(iv)), m]))
            elif op == V2_PUSHL:
                pf = cb.push_form.decode(dec)
                if pf == 0:
                    text_stmts.append(Instruction("pushl", [RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])]))
                elif pf == 1:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    text_stmts.append(Instruction("pushl", [ImmOp(ex)]))
                elif pf == 2:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    text_stmts.append(Instruction("pushl", [MemOp(disp=ex)]))
                elif pf == 3:
                    text_stmts.append(Instruction("pushl", [ImmOp(IntLit(_dec_sint(dec, cb.sint_imm, cb)))]))
                elif pf == 4:
                    sw = _dec_stack_w(dec, cb)
                    text_stmts.append(Instruction("pushl", [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp")]))
                else:
                    text_stmts.append(Instruction("pushl", [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
            elif op == V2_POPL:
                if cb.pop_form.decode(dec) == 0:
                    r_id = cb.reg32_pop.decode(dec)
                    cb.last_reg32 = r_id
                    text_stmts.append(Instruction("popl", [RegOp(REG32_NAMES[r_id])]))
                else:
                    text_stmts.append(Instruction("popl", [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
            elif op == V2_ADD_SP:
                w_sp = _dec_stack_w(dec, cb, 1)
                mn_sp = "addl" if w_sp >= 0 else "subl"
                text_stmts.append(Instruction(mn_sp, [ImmOp(IntLit(abs(w_sp) * 4)), RegOp("esp")]))
            elif op == V2_ALU_L:
                mn = V2_ALU_OPS[cb.alu_op.decode(dec)]
                af = cb.alu_form.decode(dec)
                next_ctx = _CTX_CMP_TEST if mn == "cmpl" else _CTX_ALU
                if af == 0:
                    r1_id = _dec_reg32_mru(dec, cb, is_dst=True)
                    r1 = REG32_NAMES[r1_id]
                    if r1_id == 4 and mn in ("addl", "subl") and cb.bit_stack_align4.decode(dec):
                        iv = _dec_stack_w(dec, cb) * 4
                    else:
                        iv = _dec_sint(dec, cb.sint_imm, cb)
                    text_stmts.append(Instruction(mn, [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif af == 1:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    text_stmts.append(Instruction(mn, [RegOp(r0), RegOp(r1)]))
                elif af == 2:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    text_stmts.append(Instruction(mn, [MemOp(disp=ex), RegOp(r1)]))
                elif af == 3:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    text_stmts.append(Instruction(mn, [ImmOp(IntLit(iv)), MemOp(disp=ex)]))
                elif af == 4:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    sw = _dec_stack_w(dec, cb)
                    text_stmts.append(Instruction(mn, [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp"), RegOp(r1)]))
                elif af == 5:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    text_stmts.append(Instruction(mn, [m, RegOp(r1)]))
                elif af == 6:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    text_stmts.append(Instruction(mn, [RegOp(r0), m]))
                else:
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    iv = _dec_sint(dec, cb.sint_imm, cb)
                    text_stmts.append(Instruction(mn, [ImmOp(IntLit(iv)), m]))
            elif op == V2_UNARY_L:
                mn = V2_UNARY_OPS[cb.unary_op.decode(dec)]
                if cb.unary_is_mem.decode(dec) == 0:
                    r_id = cb.reg32_cnt.decode(dec)
                    cb.last_reg32 = r_id
                    text_stmts.append(Instruction(mn, [RegOp(REG32_NAMES[r_id])]))
                else:
                    text_stmts.append(Instruction(mn, [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
            elif op == V2_CALL:
                cf = cb.call_form.decode(dec)
                if cf == 0:
                    text_stmts.append(Instruction("call", [LabelTargetOp(SymRef(preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), is_call=True)]))]))
                elif cf == 1:
                    delta = _dec_delta(dec, cb)
                    text_stmts.append(Instruction("call", [_DeferredCodeTarget(seen_code_lbls + delta)]))
                else:
                    text_stmts.append(Instruction("call", [IndirectOp(_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix))]))
            elif op == V2_JMP:
                jf = cb.jmp_form.decode(dec)
                if jf == 0:
                    delta = _dec_delta(dec, cb)
                    text_stmts.append(Instruction("jmp", [_DeferredCodeTarget(seen_code_lbls + delta)]))
                else:
                    text_stmts.append(Instruction("jmp", [IndirectOp(_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix))]))
            elif op == V2_JCC:
                cc = CANON_JCC_16[cb.cc4.decode(dec)]
                delta = _dec_delta(dec, cb)
                text_stmts.append(Instruction(cc, [_DeferredCodeTarget(seen_code_lbls + delta)]))
            elif op == V2_ESC_EXT:
                xop = cb.ext_op.decode(dec)
                next_ctx = _CTX_EXT
                if xop == V2X_NAMED_LABEL:
                    next_ctx = _CTX_LABEL
                    t_nl = dec.get_target(32)
                    if t_nl < 31:
                        dec.consume_freq(0, 31, 32)
                        nm = preserved_syms[dec.decode_uniform(len(preserved_syms))]
                    else:
                        dec.consume_freq(31, 32, 32)
                        nm = _dec_id_str(dec, cb)
                    text_stmts.append(LabelDef(nm))
                    code_lbl_names.append(nm)
                elif xop == V2X_M_PROLOGUE_CALLEE:
                    next_ctx = _CTX_ALU
                    text_stmts.append(Instruction("pushl", [RegOp("ebx")]))
                    text_stmts.append(Instruction("pushl", [RegOp("esi")]))
                    text_stmts.append(Instruction("pushl", [RegOp("edi")]))
                elif xop == V2X_M_CALLEE_RET:
                    next_ctx = _CTX_BRANCH
                    text_stmts.append(Instruction("popl", [RegOp("edi")]))
                    text_stmts.append(Instruction("popl", [RegOp("esi")]))
                    text_stmts.append(Instruction("popl", [RegOp("ebx")]))
                    text_stmts.append(Instruction("ret", []))
                elif xop == V2X_M_WRITE_STDOUT:
                    next_ctx = _CTX_MOV
                    text_stmts.append(Instruction("movl", [ImmOp(IntLit(4)), RegOp("eax")]))
                    text_stmts.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("ebx")]))
                elif xop == V2X_M_DEC_JNE:
                    next_ctx = _CTX_BRANCH
                    r = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    delta = _dec_delta(dec, cb)
                    text_stmts.append(Instruction("decl", [RegOp(r)]))
                    text_stmts.append(Instruction("jne", [_DeferredCodeTarget(seen_code_lbls + delta)]))
                elif xop == V2X_TESTL:
                    next_ctx = _CTX_CMP_TEST
                    tf = cb.test_form.decode(dec)
                    if tf == 0:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        text_stmts.append(Instruction("testl", [RegOp(r0), RegOp(r1)]))
                    else:
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        iv = _dec_sint(dec, cb.sint_imm, cb)
                        text_stmts.append(Instruction("testl", [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif xop == V2X_IMULL:
                    next_ctx = _CTX_ALU
                    imf = cb.imul_form.decode(dec)
                    if imf == 0:
                        text_stmts.append(Instruction("imull", [RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])]))
                    elif imf == 1:
                        text_stmts.append(Instruction("imull", [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
                    elif imf == 2:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction("imull", [RegOp(r0), RegOp(r1)]))
                    elif imf == 3:
                        m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction("imull", [m, RegOp(r1)]))
                    elif imf == 4:
                        iv = _dec_sint(dec, cb.sint_imm, cb)
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        r2 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction("imull", [ImmOp(IntLit(iv)), RegOp(r1), RegOp(r2)]))
                    else:
                        iv = _dec_sint(dec, cb.sint_imm, cb)
                        m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                        r2 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction("imull", [ImmOp(IntLit(iv)), m, RegOp(r2)]))
                elif xop == V2X_SHIFT_L:
                    mn = V2_SHIFT_OPS[cb.shift_op.decode(dec)]
                    cf = cb.shift_cnt_form.decode(dec)
                    cnt_op: Operand = (
                        ImmOp(IntLit(1)) if cf == 0
                        else (RegOp("cl") if cf == 1 else ImmOp(IntLit(_dec_sint(dec, cb.sint_imm, cb))))
                    )
                    dst_op: Operand = (
                        RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])
                        if cb.shift_is_mem.decode(dec) == 0
                        else _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    )
                    text_stmts.append(Instruction(mn, [cnt_op, dst_op]))
                elif xop == V2X_BITOP_L:
                    mn = V2_BIT_OPS[cb.bit_op.decode(dec)]
                    bf = cb.bit_form.decode(dec)
                    if bf == 0:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction(mn, [RegOp(r0), RegOp(r1)]))
                    else:
                        iv = _dec_sint(dec, cb.sint_imm, cb)
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction(mn, [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif xop == V2X_LEAL:
                    next_ctx = _CTX_MOV
                    m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                    text_stmts.append(Instruction("leal", [m, RegOp(r1)]))
                elif xop == V2X_XCHG:
                    sz = cb.xchg_size.decode(dec)
                    _ = cb.xchg_is_mem.decode(dec)
                    if sz == 0:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]
                        text_stmts.append(Instruction("xchgl", [RegOp(r0), RegOp(r1)]))
                    elif sz == 1:
                        text_stmts.append(Instruction("xchgw", [RegOp(REG16_NAMES[cb.reg16.decode(dec)]), RegOp(REG16_NAMES[cb.reg16.decode(dec)])]))
                    else:
                        text_stmts.append(Instruction("xchgb", [RegOp(REG8_NAMES[cb.reg8.decode(dec)]), RegOp(REG8_NAMES[cb.reg8.decode(dec)])]))
                elif xop == V2X_MOVX:
                    mn = V2_MOVX_OPS[cb.movx_op.decode(dec)]
                    if cb.movx_src_is_mem.decode(dec):
                        src_op: Operand = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    elif mn[4] == "b":
                        src_op = RegOp(REG8_NAMES[cb.reg8.decode(dec)])
                    else:
                        src_op = RegOp(REG16_NAMES[cb.reg16.decode(dec)])
                    dst_op = RegOp(REG16_NAMES[cb.reg16.decode(dec)]) if mn.endswith("w") else RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])
                    text_stmts.append(Instruction(mn, [src_op, dst_op]))
                elif xop == V2X_GP8_16:
                    mn = V2_GP8_16_OPS[cb.gp8_16_op.decode(dec)]
                    next_ctx = _CTX_CMP_TEST if mn.startswith(("cmp", "test")) else _CTX_EXT
                    is_w = mn.endswith("w")
                    rnames = REG16_NAMES if is_w else REG8_NAMES
                    rmod = cb.reg16 if is_w else cb.reg8
                    gf = cb.gp8_16_form.decode(dec)
                    is_1op = mn in ("incb", "incw", "decb", "decw", "negb", "negw", "notb", "notw", "pushw", "popw")
                    if is_1op:
                        if gf == 0:
                            text_stmts.append(Instruction(mn, [RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 1:
                            text_stmts.append(Instruction(mn, [ImmOp(IntLit(_dec_sint(dec, cb.sint_imm, cb)))]))
                        else:
                            text_stmts.append(Instruction(mn, [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
                    else:
                        if gf == 0:
                            text_stmts.append(Instruction(mn, [RegOp(rnames[rmod.decode(dec)]), RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 1:
                            iv = _dec_sint(dec, cb.sint_imm, cb)
                            text_stmts.append(Instruction(mn, [ImmOp(IntLit(iv)), RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 2:
                            m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                            text_stmts.append(Instruction(mn, [m, RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 3:
                            r0 = RegOp(rnames[rmod.decode(dec)])
                            m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                            text_stmts.append(Instruction(mn, [r0, m]))
                        else:
                            iv = _dec_sint(dec, cb.sint_imm, cb)
                            m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                            text_stmts.append(Instruction(mn, [ImmOp(IntLit(iv)), m]))
                elif xop == V2X_LOOP:
                    next_ctx = _CTX_BRANCH
                    mn = V2_LOOP_OPS[cb.loop_op.decode(dec)]
                    delta = _dec_delta(dec, cb)
                    text_stmts.append(Instruction(mn, [_DeferredCodeTarget(seen_code_lbls + delta)]))
                elif xop == V2X_SETCC:
                    mn = CANON_SETCC_16[cb.cc4.decode(dec)]
                    if cb.setcc_is_mem.decode(dec) == 0:
                        text_stmts.append(Instruction(mn, [RegOp(REG8_NAMES[cb.reg8.decode(dec)])]))
                    else:
                        text_stmts.append(Instruction(mn, [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
                elif xop == V2X_CMOVCC:
                    mn = CANON_CMOVCC_16[cb.cc4.decode(dec)]
                    if cb.cmov_is_mem.decode(dec) == 0:
                        s_op: Operand = RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])
                    else:
                        s_op = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                    d_op = RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])
                    text_stmts.append(Instruction(mn, [s_op, d_op]))
                elif xop == V2X_ZERO_OP:
                    zmn = V2_ZERO_OPS[cb.zero_op.decode(dec)]
                    next_ctx = _CTX_BRANCH if zmn == "ret" else _CTX_EXT
                    pc = cb.rep_pfx.decode(dec)
                    pfxs = [] if pc == 0 else [("rep", "repe", "repne")[pc - 1]]
                    if zmn == "int80":
                        text_stmts.append(Instruction("int", [ImmOp(IntLit(0x80))], pfxs))
                    else:
                        text_stmts.append(Instruction(zmn, [], pfxs))
                elif xop == V2X_FPU:
                    mn = V2_FPU_OPS[cb.fpu_op.decode(dec)]
                    ff = cb.fpu_form.decode(dec)
                    if ff == 0:
                        text_stmts.append(Instruction(mn, []))
                    elif ff == 1:
                        text_stmts.append(Instruction(mn, [_dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)]))
                    elif ff == 2:
                        text_stmts.append(Instruction(mn, [RegOp(ST_NAMES[cb.reg_st.decode(dec)])]))
                    elif ff == 3:
                        text_stmts.append(Instruction(mn, [RegOp(ST_NAMES[cb.reg_st.decode(dec)]), RegOp("st(0)")]))
                    else:
                        text_stmts.append(Instruction(mn, [RegOp("st(0)"), RegOp(ST_NAMES[cb.reg_st.decode(dec)])]))
                elif xop == V2X_SSE:
                    mn = V2_SSE_OPS[cb.sse_op.decode(dec)]
                    next_ctx = _CTX_CMP_TEST if mn in ("ucomiss", "ucomisd", "comiss", "comisd") else _CTX_EXT
                    sf = cb.sse_form.decode(dec)
                    if sf == 0:
                        text_stmts.append(Instruction(mn, [RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)]), RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])]))
                    elif sf == 1:
                        m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                        text_stmts.append(Instruction(mn, [m, RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])]))
                    elif sf == 2:
                        x0 = RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])
                        m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                        text_stmts.append(Instruction(mn, [x0, m]))
                    elif sf == 3:
                        r0 = RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])
                        text_stmts.append(Instruction(mn, [r0, RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])]))
                    elif sf == 4:
                        x0 = RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])
                        text_stmts.append(Instruction(mn, [x0, RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])]))
                    else:
                        m = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)
                        text_stmts.append(Instruction(mn, [m, RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])]))
                elif xop == V2X_ALIGN:
                    aid = cb.align_dir.decode(dec)
                    d = (".balign", ".align", ".p2align")[aid]
                    al = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True)
                    fl = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True) if cb.bit_has_fill.decode(dec) else None
                    text_stmts.append(AlignDir(d, al, fl))
                elif xop == V2X_GEN_INSN:
                    mid = cb.gen_mnem.decode(dec)
                    mn = STATIC_MNEMONICS[mid] if mid < len(STATIC_MNEMONICS) else _dec_id_str(dec, cb)
                    pcnt = _dec_sint(dec, cb.sint_data, cb, use_mru=False)
                    pfxs = []
                    for _ in range(pcnt):
                        pid = dec.decode_uniform(len(PREFIX_NAMES) + 1)
                        pfxs.append(PREFIX_NAMES[pid] if pid < len(PREFIX_NAMES) else _dec_id_str(dec, cb))
                    ocnt = _dec_sint(dec, cb.sint_data, cb, use_mru=False)
                    ops_list = [_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix) for _ in range(ocnt)]
                    text_stmts.append(Instruction(mn, ops_list, pfxs))
                elif xop == V2X_INSN_LZ:
                    mlen = cb.insn_lz_len.decode(dec) + 2
                    cur_pos = len(text_stmts)
                    max_d0 = min(cur_pos - mlen + 1, 64)
                    if max_d0 <= 16:
                        d0 = dec.decode_uniform(max_d0)
                    elif cb.bit_insn_lz_near.decode(dec):
                        d0 = dec.decode_uniform(16)
                    else:
                        d0 = dec.decode_uniform(max_d0 - 16) + 16
                    start = (cur_pos - mlen) - d0
                    for k in range(mlen):
                        src_st = text_stmts[start + k]
                        assert isinstance(src_st, Instruction)
                        text_stmts.append(Instruction(src_st.mnemonic, list(src_st.operands), list(src_st.prefixes)))
                else:
                    raise ValueError(f"Unknown V2 ext opcode {xop}")
            else:
                raise ValueError(f"Unknown V2 hot opcode {op}")

            prev_ctx = next_ctx

        for st in text_stmts:
            if isinstance(st, Instruction) and st.operands:
                for idx, op_item in enumerate(st.operands):
                    if isinstance(op_item, _DeferredCodeTarget):
                        st.operands[idx] = LabelTargetOp(SymRef(code_lbl_names[op_item.code_lbl_idx]))
        stmts.extend(text_stmts)

    if has_other:
        olen = _dec_sint(dec, cb.sint_data, cb, use_mru=False)
        obytes = bytes(dec.decode_bits(8) for _ in range(olen))
        stmts.extend(decode_micro_isa(obytes).statements)

    return Program(statements=stmts)


# ============================================================================
# 8. X86C v3 Engine (All 4 Compression Pillars + Bit-Level Profiler)
# ============================================================================
#
# Pillar 1: Zero-label intra-.text branch target coding (Target Reuse Pool +
#           signed item delta), `_CTX_EPILOGUE` context, promoted `V3_RET` and
#           `V3_M_DEC_JNE` hot opcodes, comparison-conditioned `cc4`, and
#           context-blended `movl_form`.
# Pillar 2: 16-class general Latin/Romanian/English phonotactic + C-syntax
#           Order-1 string model (ZERO memorized sample phrases), ISO C format
#           specifier tokenizer, compact 2-byte UTF-8 diacritics, and gated LZ.
# Pillar 3: Dataflow RAW register prediction (`last_dst_reg` reset on call/mul/
#           div/cltd), shadow LIFO `popl` stack, 5 role-specific `sint_imm`
#           models, and 4-mode `.data` array coding (Raw/Delta/Stride/RLE).
# Pillar 4: 3-way `hdr_main` entry-point flag (`std_main`/`has_globl_main`/
#           `general`) and 1-patch Parameterized Template Instruction LZ77.

# Level-1 Hot Opcodes for X86C v3 (24 symbols; V2_LOCAL_LABEL removed!)
V3_END_TEXT = 0
V3_RET = 1                    # Promoted standalone `ret`
V3_M_PROLOGUE_FRAME = 2       # pushl %ebp; movl %esp, %ebp
V3_M_LEAVE_RET = 3            # leave; ret
V3_M_ZERO_EAX_LEAVE_RET = 4   # xorl %eax, %eax; leave; ret
V3_M_ZERO_EAX_RET = 5         # xorl %eax, %eax; ret
V3_M_EXIT0 = 6                # movl $1, %eax; xorl %ebx, %ebx; int $0x80
V3_M_EXIT_IMM0 = 7            # movl $1, %eax; movl $0, %ebx; int $0x80
V3_M_ZERO_REG = 8             # xorl %r, %r
V3_M_PUSH_CALL_CLEANUP = 9    # pushl $sym; call tgt [; addl $(w*4), %esp]
V3_M_CALL_CLEANUP = 10        # call tgt; addl $(w*4), %esp
V3_M_TEST_SELF_JCC = 11       # testl %r, %r; jcc tgt
V3_M_CMP_JCC = 12             # cmpl a, b; jcc tgt
V3_M_DEC_JNE = 13             # Promoted `decl %r; jne tgt`
V3_MOVL = 14
V3_PUSHL = 15
V3_POPL = 16
V3_ALU_L = 17                 # addl, subl, cmpl, andl, orl, xorl, adcl, sbbl
V3_ADD_SP = 18                # addl/subl $(w*4), %esp
V3_UNARY_L = 19               # incl, decl, negl, notl, mull, divl, idivl
V3_CALL = 20
V3_JMP = 21
V3_JCC = 22
V3_ESC_EXT = 23               # Escape to Level-2 Extended ISA table
V3_NUM_HOT_OPS = 24

# Level-2 Extended ISA Opcodes for X86C v3 (23 symbols)
V3X_NAMED_LABEL = 0
V3X_PINNED_LOCAL = 1          # Only for address-taken .text local labels (<1%!)
V3X_M_PROLOGUE_CALLEE = 2     # pushl %ebx; pushl %esi; pushl %edi
V3X_M_CALLEE_RET = 3          # popl %edi; popl %esi; popl %ebx; ret
V3X_M_WRITE_STDOUT = 4        # movl $4, %eax; movl $1, %ebx
V3X_TESTL = 5
V3X_IMULL = 6
V3X_SHIFT_L = 7
V3X_BITOP_L = 8
V3X_LEAL = 9
V3X_XCHG = 10
V3X_MOVX = 11
V3X_GP8_16 = 12
V3X_LOOP = 13
V3X_SETCC = 14
V3X_CMOVCC = 15
V3X_ZERO_OP = 16
V3X_FPU = 17
V3X_SSE = 18
V3X_ALIGN = 19
V3X_GEN_INSN = 20
V3X_INSN_LZ = 21              # Exact instruction-stream LZ77 (2..17 insns)
V3X_INSN_TMPL_LZ = 22         # 1-patch parameterized template LZ77 (2..6 insns)
V3_NUM_EXT_OPS = 23
V4X_M_CALL_N_ARGS = 23        # v4 only (legacy alias)
V4_NUM_EXT_OPS = 24
V4_HOT_CALL_N_ARGS = 24       # v4 only: Hot Level-1 multi-arg CDECL call fusion!
V4_NUM_HOT_OPS = 25

# 16 crisp x86-32 semantic Markov contexts (zero fragmentation thanks to BlendedOpcodeModel!)
_V3_CTX_START = 0
_V3_CTX_LABEL = 1
_V3_CTX_PROLOGUE = 2
_V3_CTX_MOV = 3
_V3_CTX_PUSH = 4
_V3_CTX_POP = 5
_V3_CTX_CMP_TEST = 6
_V3_CTX_ALU = 7
_V3_CTX_ADD_SP = 8
_V3_CTX_CALL_RAW = 9
_V3_CTX_CALL_CLEAN = 10
_V3_CTX_BRANCH = 11
_V3_CTX_JMP = 12
_V3_CTX_EXT = 13
_V3_CTX_RET = 14
_V3_CTX_EXIT = 15
_V3_NUM_CTXS = 16

_V3_HOT_TO_CTX: tuple[int, ...] = (
    _V3_CTX_EXIT,       # 0 END_TEXT
    _V3_CTX_RET,        # 1 RET
    _V3_CTX_PROLOGUE,   # 2 M_PROLOGUE_FRAME
    _V3_CTX_RET,        # 3 M_LEAVE_RET
    _V3_CTX_RET,        # 4 M_ZERO_EAX_LEAVE_RET
    _V3_CTX_RET,        # 5 M_ZERO_EAX_RET
    _V3_CTX_EXIT,       # 6 M_EXIT0
    _V3_CTX_EXIT,       # 7 M_EXIT_IMM0
    _V3_CTX_MOV,        # 8 M_ZERO_REG
    _V3_CTX_CALL_CLEAN, # 9 M_PUSH_CALL_CLEANUP
    _V3_CTX_CALL_CLEAN, # 10 M_CALL_CLEANUP
    _V3_CTX_BRANCH,     # 11 M_TEST_SELF_JCC
    _V3_CTX_BRANCH,     # 12 M_CMP_JCC
    _V3_CTX_BRANCH,     # 13 M_DEC_JNE
    _V3_CTX_MOV,        # 14 MOVL
    _V3_CTX_PUSH,       # 15 PUSHL
    _V3_CTX_POP,        # 16 POPL
    _V3_CTX_ALU,        # 17 ALU_L
    _V3_CTX_ADD_SP,     # 18 ADD_SP
    _V3_CTX_ALU,        # 19 UNARY_L
    _V3_CTX_CALL_RAW,   # 20 CALL
    _V3_CTX_JMP,        # 21 JMP
    _V3_CTX_BRANCH,     # 22 JCC
    _V3_CTX_EXT,        # 23 ESC_EXT
)

# Map 16 opcode contexts -> 3 coarse `movl_form` contexts
_V3_CTX_TO_MOVL_GROUP: tuple[int, ...] = (
    0,  # START
    0,  # LABEL
    0,  # PROLOGUE
    1,  # MOV
    2,  # PUSH
    2,  # POP
    1,  # CMP_TEST
    1,  # ALU
    0,  # ADD_SP
    2,  # CALL_RAW -> save %eax!
    2,  # CALL_CLEAN -> save %eax!
    0,  # BRANCH
    0,  # JMP
    1,  # EXT
    0,  # RET
    0,  # EXIT
)

# Role indices for blended signed-int model
_SINT_ROLE_CMP = 0
_SINT_ROLE_ARITH = 1
_SINT_ROLE_MOV = 2
_SINT_ROLE_DISP = 3

# Branch kind indices for forward/backward prior conditioning
_BR_KIND_LOOP = 0  # decl; jne / loop -> ~95% backward
_BR_KIND_JCC = 1   # conditional branch -> ~70% forward
_BR_KIND_JMP = 2   # unconditional jmp -> ~50/50
_BR_KIND_CALL = 3  # local function call -> often backward (helper above main)

# Comparison-kind contexts for `cc4` conditioning
_CC_CTX_ZERO = 0     # testl %r,%r or cmpl $0, X (je/jne/jle/jg/js/jns)
_CC_CTX_IMM = 1      # cmpl $imm!=0, X
_CC_CTX_REGMEM = 2   # cmpl %r/%m, %r/%m
_CC_CTX_FLOAT = 3    # ucomis*/comis*/fcomi*/other (jb/ja/jbe/jae/je/jne)

# Standard ISO C printf/scanf format tokens (longest-first matching, ZERO sample words!)
_V3_FMT_TOKENS: tuple[bytes, ...] = (
    b"%lld", b"%llu", b"%ld", b"%lu", b"%lf",
    b"%d", b"%u", b"%s", b"%c", b"%f", b"%g", b"%x", b"%%",
)
_V3_FMT_ESC = len(_V3_FMT_TOKENS)  # 13 = literal '%'

# Standard 2-byte UTF-8 Romanian diacritics (comma-below + legacy cedilla) + escape
_V3_UTF8_DIACS: tuple[bytes, ...] = (
    b"\xc4\x83",  # ă
    b"\xc3\xa2",  # â
    b"\xc3\xae",  # î
    b"\xc8\x99",  # ș
    b"\xc8\x9b",  # ț
    b"\xc4\x82",  # Ă
    b"\xc3\x82",  # Â
    b"\xc3\x8e",  # Î
    b"\xc8\x98",  # Ș
    b"\xc8\x9a",  # Ț
    b"\xc5\x9f",  # ş (legacy cedilla)
    b"\xc5\xa3",  # ţ (legacy cedilla)
)
_V3_UTF8_DIAC_TO_ID: dict[bytes, int] = {b: i for i, b in enumerate(_V3_UTF8_DIACS)}
_V3_UTF8_DIAC_ESC = len(_V3_UTF8_DIACS)  # 12

# Dedicated small shift counts (1 is already handled by shift_cnt_form=0)
_V3_SHIFT_CNTS: tuple[int, ...] = (2, 3, 4, 5, 6, 7, 8, 12, 15, 16, 24, 31)
_V3_SHIFT_CNT_TO_ID: dict[int, int] = {v: i for i, v in enumerate(_V3_SHIFT_CNTS)}


# Pillar 2: Tiered PPM 30-symbol core string alphabet (eliminates 21 dead rare weights per row!)
_V3_CORE_CHARS = b" earitnsulcodmpbgvfzh\n%.,:=-"  # 28 core chars
_V3_CORE_IDX = {b: i for i, b in enumerate(_V3_CORE_CHARS)}
_V3_CORE_DIGIT = len(_V3_CORE_CHARS)        # 28 -> 10-sym digit sub-model
_V3_CORE_RARE = len(_V3_CORE_CHARS) + 1     # 29 -> rare_kind (upper / rare_lp / utf8 / raw)
_V3_CORE_SIZE = len(_V3_CORE_CHARS) + 2     # 30 symbols total!
_V3_RARE_LP = b"jkqxwy()/<>_[]!?'\"+*"       # 20 secondary ASCII lower/punct chars
_V3_RARE_LP_IDX = {b: i for i, b in enumerate(_V3_RARE_LP)}


class V3PPMCharModel:
    """Blended Order-2 trigram + Order-1 exact bigram + 32-ctx phonotactic + global 30-sym model."""

    __slots__ = ("coarse", "coarse_tot", "glob", "glob_tot", "bigrams", "trigrams", "b_step", "t_step", "g_step")

    def __init__(
        self,
        coarse_priors: list[list[int]],
        b_step: int = 8,
        t_step: int = 12,
        g_step: int = 3,
    ) -> None:
        self.coarse = [list(p) for p in coarse_priors]
        self.coarse_tot = [sum(p) for p in coarse_priors]
        self.glob = [0] * len(coarse_priors[0])
        self.glob_tot = 0
        self.bigrams: dict[int, tuple[list[int], int]] = {}
        self.trigrams: dict[tuple[int, int], tuple[list[int], int]] = {}
        self.b_step = b_step
        self.t_step = t_step
        self.g_step = g_step

    def _bump(self, prev2: int, prev1: int, sym: int) -> None:
        n = len(self.glob)
        self.glob[sym] += self.g_step
        self.glob_tot += self.g_step
        e1 = self.bigrams.get(prev1)
        if e1 is None:
            bf = [0] * n
            bf[sym] = self.b_step
            self.bigrams[prev1] = (bf, self.b_step)
        else:
            bf, bt = e1
            bf[sym] += self.b_step
            self.bigrams[prev1] = (bf, bt + self.b_step)
        if prev2 >= 0 and prev1 >= 0:
            key2 = (prev2, prev1)
            e2 = self.trigrams.get(key2)
            if e2 is None:
                tf = [0] * n
                tf[sym] = self.t_step
                self.trigrams[key2] = (tf, self.t_step)
            else:
                tf, tt = e2
                tf[sym] += self.t_step
                self.trigrams[key2] = (tf, tt + self.t_step)

    def encode(self, enc: ArithEncoder, pctx: int, prev2: int, prev1: int, sym: int) -> None:
        cf = self.coarse[pctx]
        gf = self.glob
        e1 = self.bigrams.get(prev1)
        e2 = self.trigrams.get((prev2, prev1)) if (prev2 >= 0 and prev1 >= 0) else None
        tot = self.coarse_tot[pctx] + self.glob_tot + (e1[1] if e1 else 0) + (e2[1] if e2 else 0)
        bf = e1[0] if e1 else None
        tf = e2[0] if e2 else None
        cum = 0
        for i in range(sym):
            w_i = cf[i] + gf[i]
            if bf is not None:
                w_i += bf[i]
            if tf is not None:
                w_i += tf[i]
            cum += w_i
        w = cf[sym] + gf[sym] + (bf[sym] if bf is not None else 0) + (tf[sym] if tf is not None else 0)
        enc.encode_freq(cum, cum + w, tot)
        self._bump(prev2, prev1, sym)

    def decode(self, dec: ArithDecoder, pctx: int, prev2: int, prev1: int) -> int:
        cf = self.coarse[pctx]
        gf = self.glob
        e1 = self.bigrams.get(prev1)
        e2 = self.trigrams.get((prev2, prev1)) if (prev2 >= 0 and prev1 >= 0) else None
        tot = self.coarse_tot[pctx] + self.glob_tot + (e1[1] if e1 else 0) + (e2[1] if e2 else 0)
        bf = e1[0] if e1 else None
        tf = e2[0] if e2 else None
        t = dec.get_target(tot)
        cum = 0
        for sym in range(len(cf)):
            w_i = cf[sym] + gf[sym]
            if bf is not None:
                w_i += bf[sym]
            if tf is not None:
                w_i += tf[sym]
            nxt = cum + w_i
            if t < nxt:
                dec.consume_freq(cum, nxt, tot)
                self._bump(prev2, prev1, sym)
                return sym
            cum = nxt
        raise ValueError("V3PPMCharModel decode target out of range")


def _build_v3_char_priors() -> list[list[int]]:
    """Build 32-context exact-letter (a..z) + punct universal phonotactic 30-sym priors.

    Alphabet (30 symbols): ' ' + 20 hot Latin letters + '\\n%.,:=-' + ESC_DIGIT + ESC_RARE.
    Lean row sums (~75-95) with zero wasted weight on digits/brackets inside words.
    ZERO memorized sample words.
    """
    def _mk(hot: str, med: str = "", low: str = "", extra: dict[int, int] | None = None) -> list[int]:
        row = [1] * _V3_CORE_SIZE
        for c in low:
            idx = _V3_CORE_IDX.get(ord(c))
            if idx is not None:
                row[idx] = 4
        for c in med:
            idx = _V3_CORE_IDX.get(ord(c))
            if idx is not None:
                row[idx] = 8
        for c in hot:
            idx = _V3_CORE_IDX.get(ord(c))
            if idx is not None:
                row[idx] = 14
        if extra:
            for ch, w in extra.items():
                if ch == -1:
                    row[_V3_CORE_RARE] = w
                elif ch == -2:
                    row[_V3_CORE_DIGIT] = w
                else:
                    idx = _V3_CORE_IDX.get(ch)
                    if idx is not None:
                        row[idx] = w
        return row

    sp_e = {ord(" "): 18, ord("\n"): 5, ord(","): 6, ord("."): 6, ord(":"): 3, -1: 4, -2: 1}
    letter_specs: list[list[int]] = [
        _mk("rntls", "cmid", "upvgb", {**sp_e, ord(" "): 20}),         # a
        _mk("aeiuo", "rl", "s", sp_e),                                 # b
        _mk("aeiuo", "hrl", "t", sp_e),                                # c
        _mk("aeiuo", "r", "l ", {**sp_e, ord(" "): 14}),               # d
        _mk("rnst", "lcai", "dmpv", {**sp_e, ord(" "): 22}),           # e
        _mk("aeiuo", "rl", "t", sp_e),                                 # f
        _mk("aeiuo", "rl", "n", sp_e),                                 # g
        _mk("aeiuo", "t", "r", sp_e),                                  # h
        _mk("ntslr", "ceam", "dpuv", {**sp_e, ord(" "): 16}),          # i
        _mk("aeiuo", "", "", sp_e),                                    # j
        _mk("aeiuo", "s", "n", sp_e),                                  # k
        _mk("aeiuo", "t ", "slm", {**sp_e, ord(" "): 18}),             # l
        _mk("aeiuo", "pb", " ", {**sp_e, ord(" "): 14}),               # m
        _mk("aeiuo", "tdcs", "g", {**sp_e, ord(" "): 18}),             # n
        _mk("rnstl", "umcd", "ipav", {**sp_e, ord(" "): 14}),          # o
        _mk("aeiuo", "rl", "ts", sp_e),                                # p
        _mk("u", "", "", {ord("u"): 40}),                              # q -> u!
        _mk("aeiuo", "tsnd", "cm", {**sp_e, ord(" "): 18}),            # r
        _mk("aeiuo", "tpc", "m", {**sp_e, ord(" "): 16}),              # s
        _mk("aeiuo", "rh", "s", {**sp_e, ord(" "): 16}),               # t
        _mk("lnrst", "mcip", "adeg", {**sp_e, ord(" "): 16}),          # u
        _mk("aeiuo", "", "r", sp_e),                                   # v
        _mk("aeiuo", "h", "nr", sp_e),                                 # w
        _mk("aeiuo", "ptc", " ", sp_e),                                # x
        _mk(" ", "aeou", "ts", {**sp_e, ord(" "): 20}),                # y
        _mk("aeiuo", "i", "", sp_e),                                   # z
    ]
    # 26: start of string / after '\n'
    p_st = _mk("", "acsmpdnretilfvbo", "ug", {ord("%"): 22, ord("\n"): 2, -2: 4, -1: 60})
    # 27: after ' ' / '\t'
    p_sp = _mk("", "acsdmpnrteiflvbo", "ug", {ord("%"): 18, ord("="): 12, ord("-"): 5, -2: 12, -1: 16})
    # 28: after digit '0'..'9'
    p_dg = _mk(" \n.", ",%-", "abcdef", {ord(" "): 14, ord("\n"): 10, ord("."): 10, -2: 64, -1: 8})
    # 29: after ',', ':', '='
    p_eq = _mk("", "%", "aeirtnsulc-", {ord(" "): 56, ord("%"): 14, ord("\n"): 6, -2: 10, -1: 6})
    # 30: after '.', ')', ']', '!', '?'
    p_cl = _mk(" \n", "=:%", "aeirtnsul", {ord(" "): 24, ord("\n"): 20, -2: 12, -1: 10})
    # 31: after format specifier (%d, %s, ...) or open punct '(', '[', '/', '-', '_'
    p_op = _mk("\n ", ",.-%", "aeirtnsulc", {ord("\n"): 24, ord(" "): 24, ord(","): 14, -2: 12, -1: 20})
    return letter_specs + [p_st, p_sp, p_dg, p_eq, p_cl, p_op]


_V3_CHAR_PRIORS: list[list[int]] = _build_v3_char_priors()


def _v3_prev_str_ctx(b: int) -> int:
    if 0x61 <= b <= 0x7A:
        return b - 0x61
    if 0x41 <= b <= 0x5A:
        return b - 0x41
    if b < 0 or b == 0x0A:
        return 26
    if b in (0x20, 0x09):
        return 27
    if 0x30 <= b <= 0x39:
        return 28
    if b in (0x2C, 0x3A, 0x3D):
        return 29
    if b in (0x2E, 0x29, 0x5D, 0x21, 0x3F):
        return 30
    return 31


@dataclass
class _DeferredItemTarget(Operand):
    """Temporary decoded target pointing to a statement index in v3 `.text` items."""

    item_idx: int


class _RoleSintAdapter:
    """Thin role view over a shared `BlendedOpcodeModel` for role-conditioned `sint_imm`."""

    __slots__ = ("blended", "role")

    def __init__(self, blended: BlendedOpcodeModel, role: int) -> None:
        self.blended = blended
        self.role = role

    def encode(self, enc: ArithEncoder, sym: int) -> None:
        self.blended.encode(enc, self.role, sym)

    def decode(self, dec: ArithDecoder) -> int:
        return self.blended.decode(dec, self.role)


class StickyAdaptiveModel:
    """AdaptiveModel with 1-slot recency repeat bit + exact exclusion fallback."""

    __slots__ = ("model", "bit_rep", "last")

    def __init__(self, model: AdaptiveModel, p0: int = 2, p1: int = 3) -> None:
        self.model = model
        self.bit_rep = BitModel(p0, p1, step=2)
        self.last = -1

    def encode(self, enc: ArithEncoder, sym: int) -> None:
        if self.last >= 0:
            if sym == self.last:
                self.bit_rep.encode(enc, 1)
                return
            self.bit_rep.encode(enc, 0)
            self.model.encode_excl(enc, sym, 1 << self.last)
        else:
            self.model.encode(enc, sym)
        self.last = sym

    def decode(self, dec: ArithDecoder) -> int:
        if self.last >= 0:
            if self.bit_rep.decode(dec):
                return self.last
            sym = self.model.decode_excl(dec, 1 << self.last)
        else:
            sym = self.model.decode(dec)
        self.last = sym
        return sym


class V4Order2OpcodeModel(BlendedOpcodeModel):
    """Order-2 sparse context + Order-1 Markov + Order-0 global opcode model for X86C v4."""

    __slots__ = ("ctx2_freq", "prev2", "c2_step")

    def __init__(
        self,
        ctx_priors: list[list[int]],
        c_step: int = 8,
        g_step: int = 4,
        c2_step: int = 12,
        max_tot: int = 4096,
    ) -> None:
        super().__init__(ctx_priors, c_step=c_step, g_step=g_step, max_tot=max_tot)
        self.ctx2_freq: dict[tuple[int, int], tuple[list[int], int]] = {}
        self.prev2: int = 0
        self.c2_step = c2_step

    def _bump2(self, p2: int, ctx: int, sym: int) -> None:
        key = (p2, ctx)
        n = len(self.glob_freq)
        entry = self.ctx2_freq.get(key)
        if entry is None:
            f2 = [0] * n
            f2[sym] = self.c2_step
            self.ctx2_freq[key] = (f2, self.c2_step)
        else:
            f2, t2 = entry
            f2[sym] += self.c2_step
            t2 += self.c2_step
            if t2 >= self.max_tot:
                nt = 0
                for i in range(n):
                    v = f2[i] >> 1
                    f2[i] = v
                    nt += v
                t2 = nt
            self.ctx2_freq[key] = (f2, t2)
        self.prev2 = ctx

    def encode(self, enc: ArithEncoder, ctx: int, sym: int) -> None:
        cf = self.ctx_freq[ctx]
        gf = self.glob_freq
        e2 = self.ctx2_freq.get((self.prev2, ctx))
        if e2 is None:
            tot = self.ctx_tot[ctx] + self.glob_tot
            cum = 0
            for i in range(sym):
                cum += cf[i] + gf[i]
            w = cf[sym] + gf[sym]
        else:
            f2, t2 = e2
            tot = self.ctx_tot[ctx] + self.glob_tot + t2
            cum = 0
            for i in range(sym):
                cum += cf[i] + gf[i] + f2[i]
            w = cf[sym] + gf[sym] + f2[sym]
        enc.encode_freq(cum, cum + w, tot)
        self._bump(ctx, sym)
        self._bump2(self.prev2, ctx, sym)

    def decode(self, dec: ArithDecoder, ctx: int) -> int:
        cf = self.ctx_freq[ctx]
        gf = self.glob_freq
        e2 = self.ctx2_freq.get((self.prev2, ctx))
        if e2 is None:
            tot = self.ctx_tot[ctx] + self.glob_tot
            t = dec.get_target(tot)
            cum = 0
            for sym in range(len(cf)):
                nxt = cum + cf[sym] + gf[sym]
                if t < nxt:
                    dec.consume_freq(cum, nxt, tot)
                    self._bump(ctx, sym)
                    self._bump2(self.prev2, ctx, sym)
                    return sym
                cum = nxt
        else:
            f2, t2 = e2
            tot = self.ctx_tot[ctx] + self.glob_tot + t2
            t = dec.get_target(tot)
            cum = 0
            for sym in range(len(cf)):
                nxt = cum + cf[sym] + gf[sym] + f2[sym]
                if t < nxt:
                    dec.consume_freq(cum, nxt, tot)
                    self._bump(ctx, sym)
                    self._bump2(self.prev2, ctx, sym)
                    return sym
                cum = nxt
        raise ValueError("V4Order2OpcodeModel decode target out of range")


class V4PPMCharModel(V3PPMCharModel):
    """Order-3 dynamic + Order-2 trigram + Order-1 bigram + phonotactic 30-sym string model."""

    __slots__ = ("quadgrams", "q_step", "prev3")

    def __init__(
        self,
        coarse_priors: list[list[int]],
        b_step: int = 8,
        t_step: int = 12,
        q_step: int = 16,
        g_step: int = 3,
    ) -> None:
        super().__init__(coarse_priors, b_step=b_step, t_step=t_step, g_step=g_step)
        self.quadgrams: dict[tuple[int, int, int], tuple[list[int], int]] = {}
        self.q_step = q_step
        self.prev3 = -1

    def _bump3(self, prev3: int, prev2: int, prev1: int, sym: int) -> None:
        if prev3 >= 0 and prev2 >= 0 and prev1 >= 0:
            key3 = (prev3, prev2, prev1)
            e3 = self.quadgrams.get(key3)
            if e3 is None:
                qf = [0] * len(self.glob)
                qf[sym] = self.q_step
                self.quadgrams[key3] = (qf, self.q_step)
            else:
                qf, qt = e3
                qf[sym] += self.q_step
                self.quadgrams[key3] = (qf, qt + self.q_step)

    def encode3(self, enc: ArithEncoder, pctx: int, prev3: int, prev2: int, prev1: int, sym: int) -> None:
        cf = self.coarse[pctx]
        gf = self.glob
        e1 = self.bigrams.get(prev1)
        e2 = self.trigrams.get((prev2, prev1)) if (prev2 >= 0 and prev1 >= 0) else None
        e3 = self.quadgrams.get((prev3, prev2, prev1)) if (prev3 >= 0 and prev2 >= 0 and prev1 >= 0) else None
        tot = (
            self.coarse_tot[pctx] + self.glob_tot
            + (e1[1] if e1 else 0) + (e2[1] if e2 else 0) + (e3[1] if e3 else 0)
        )
        bf = e1[0] if e1 else None
        tf = e2[0] if e2 else None
        qf = e3[0] if e3 else None
        cum = 0
        for i in range(sym):
            w_i = cf[i] + gf[i]
            if bf is not None:
                w_i += bf[i]
            if tf is not None:
                w_i += tf[i]
            if qf is not None:
                w_i += qf[i]
            cum += w_i
        w = (
            cf[sym] + gf[sym]
            + (bf[sym] if bf is not None else 0)
            + (tf[sym] if tf is not None else 0)
            + (qf[sym] if qf is not None else 0)
        )
        enc.encode_freq(cum, cum + w, tot)
        self._bump(prev2, prev1, sym)
        self._bump3(prev3, prev2, prev1, sym)

    def decode3(self, dec: ArithDecoder, pctx: int, prev3: int, prev2: int, prev1: int) -> int:
        cf = self.coarse[pctx]
        gf = self.glob
        e1 = self.bigrams.get(prev1)
        e2 = self.trigrams.get((prev2, prev1)) if (prev2 >= 0 and prev1 >= 0) else None
        e3 = self.quadgrams.get((prev3, prev2, prev1)) if (prev3 >= 0 and prev2 >= 0 and prev1 >= 0) else None
        tot = (
            self.coarse_tot[pctx] + self.glob_tot
            + (e1[1] if e1 else 0) + (e2[1] if e2 else 0) + (e3[1] if e3 else 0)
        )
        bf = e1[0] if e1 else None
        tf = e2[0] if e2 else None
        qf = e3[0] if e3 else None
        t = dec.get_target(tot)
        cum = 0
        for sym in range(len(cf)):
            w_i = cf[sym] + gf[sym]
            if bf is not None:
                w_i += bf[sym]
            if tf is not None:
                w_i += tf[sym]
            if qf is not None:
                w_i += qf[sym]
            nxt = cum + w_i
            if t < nxt:
                dec.consume_freq(cum, nxt, tot)
                self._bump(prev2, prev1, sym)
                self._bump3(prev3, prev2, prev1, sym)
                return sym
            cum = nxt
        raise ValueError("V4PPMCharModel decode3 target out of range")


class _V3ContextBank:
    """Deterministic multi-context adaptive probability models for `X86C v3` and `v4`."""

    def __init__(self, *, is_v4: bool = False) -> None:
        self.is_v4 = is_v4
        # v4-specific models (zero overhead when is_v4=False)
        self.bit_is_tiny = BitModel(16, 1, step=2)
        self.call_n_args = AdaptiveModel(7, priors=[26, 12, 6, 4, 2, 2, 1], step=4)  # N=2..8
        self.bit_mem_mru = BitModel(3, 1, step=2)
        self.mem_mru_idx = AdaptiveModel(6, priors=[10, 6, 4, 3, 2, 1], step=3)
        self.mem_mru: list[MemOp] = []
        self.bit_ro_seq = BitModel(2, 3, step=2)
        self.rodata_order: list[int] = []
        self.rodata_cursor: int = 0
        self.bit_arr_pow2 = BitModel(16, 1, step=2)
        self.last_base_reg: int = -1
        self.last_idx_reg: int = -1
        # Header & section structure (Pillar 4: 3-way hdr_main)
        self.hdr_main = AdaptiveModel(3, priors=[26, 6, 2], step=2)  # 0=std_main, 1=has_globl_main, 2=general
        self.n_ext_syms = AdaptiveModel(6, priors=[12, 16, 6, 4, 2, 1], step=2)
        self.sec_mask = AdaptiveModel(8, priors=[6, 4, 14, 12, 14, 6, 4, 2], step=2)
        self.bit_has_text = BitModel(1, 32)
        self.bit_has_other = BitModel(32, 1)
        self.bit_is_libc_sym = BitModel(1, 10, step=2)
        libc_hot = {
            "main": 24, "printf": 48, "scanf": 32, "puts": 20,
            "putchar": 6, "getchar": 6, "fgets": 4, "fflush": 4,
            "stdin": 3, "stdout": 2, "malloc": 4, "calloc": 4,
            "free": 4, "exit": 4, "strlen": 3, "strcmp": 3,
            "sqrtf": 2, "logf": 2, "expf": 2, "log2f": 2,
        }
        self.libc_sym = AdaptiveModel(
            len(UNIVERSAL_LIBC_SYMS),
            priors=[libc_hot.get(s, 1) for s in UNIVERSAL_LIBC_SYMS],
            step=4,
        )
        self.vis_dir = AdaptiveModel(len(VISIBILITY_DIRECTIVES) + 1)

        # Data/Rodata/BSS section models (Pillar 3: 4-mode array coding)
        self.bit_item_has_lbl = [
            BitModel(1, 10, step=2),  # rodata
            BitModel(1, 8, step=2),   # data
            BitModel(1, 8, step=2),   # bss
        ]
        self.sec_tag_rodata = AdaptiveModel(
            SEC_NUM_TAGS, priors=[24, 60, 6, 4, 1, 1, 1, 4, 4, 1, 4, 1, 1, 1], step=8
        )
        self.sec_tag_data = AdaptiveModel(
            SEC_NUM_TAGS, priors=[24, 18, 4, 48, 6, 6, 2, 12, 6, 6, 8, 1, 1, 1], step=8
        )
        self.sec_tag_bss = AdaptiveModel(
            SEC_NUM_TAGS, priors=[24, 1, 1, 1, 1, 1, 1, 1, 1, 64, 8, 1, 1, 1], step=8
        )
        self.arr_mode = AdaptiveModel(4, priors=[14, 8, 6, 4], step=3)  # 0=raw, 1=delta, 2=stride, 3=rle
        self.rle_run = AdaptiveModel(8, priors=[10, 12, 8, 6, 4, 3, 2, 4], step=3)  # 1..7, esc

        # Pillar 1: Level-1 Blended Hierarchical Order-1 Markov hot opcode model (24 syms x 16 ctxs)
        # Lean prior sums (~90-120) so within-file adaptation + crisp x86 transitions both win!
        hot_base = [
            1,   # 0 END_TEXT
            1,   # 1 RET
            1,   # 2 M_PROLOGUE_FRAME
            1,   # 3 M_LEAVE_RET
            1,   # 4 M_ZERO_EAX_LEAVE_RET
            1,   # 5 M_ZERO_EAX_RET
            1,   # 6 M_EXIT0
            1,   # 7 M_EXIT_IMM0
            3,   # 8 M_ZERO_REG
            2,   # 9 M_PUSH_CALL_CLEANUP
            2,   # 10 M_CALL_CLEANUP
            2,   # 11 M_TEST_SELF_JCC
            4,   # 12 M_CMP_JCC
            2,   # 13 M_DEC_JNE
            16,  # 14 MOVL
            8,   # 15 PUSHL
            2,   # 16 POPL
            8,   # 17 ALU_L
            3,   # 18 ADD_SP
            3,   # 19 UNARY_L
            2,   # 20 CALL
            2,   # 21 JMP
            2,   # 22 JCC
            6,   # 23 ESC_EXT
        ]
        ctx_priors: list[list[int]] = []
        for ctx in range(_V3_NUM_CTXS):
            pr = list(hot_base)
            if ctx == _V3_CTX_START:
                pr[V3_M_PROLOGUE_FRAME] = 26
                pr[V3_MOVL] = 22
                pr[V3_M_ZERO_REG] = 10
                pr[V3_PUSHL] = 12
                pr[V3_ADD_SP] = 8
                pr[V3_ESC_EXT] = 14
            elif ctx == _V3_CTX_LABEL:
                pr[V3_M_PROLOGUE_FRAME] = 24
                pr[V3_MOVL] = 22
                pr[V3_PUSHL] = 12
                pr[V3_ADD_SP] = 6
                pr[V3_ESC_EXT] = 10
            elif ctx == _V3_CTX_PROLOGUE:
                pr[V3_ADD_SP] = 24
                pr[V3_PUSHL] = 18
                pr[V3_MOVL] = 26
                pr[V3_M_ZERO_REG] = 10
                pr[V3_ESC_EXT] = 12
            elif ctx == _V3_CTX_MOV:
                pr[V3_MOVL] = 30
                pr[V3_PUSHL] = 16
                pr[V3_ALU_L] = 14
                pr[V3_M_CMP_JCC] = 12
                pr[V3_M_TEST_SELF_JCC] = 6
                pr[V3_M_PUSH_CALL_CLEANUP] = 10
                pr[V3_UNARY_L] = 6
                pr[V3_M_DEC_JNE] = 3
                pr[V3_M_LEAVE_RET] = 5
                pr[V3_RET] = 4
                pr[V3_ESC_EXT] = 12
            elif ctx == _V3_CTX_PUSH:
                pr[V3_PUSHL] = 36
                pr[V3_M_PUSH_CALL_CLEANUP] = 30
                pr[V3_M_CALL_CLEANUP] = 22
                pr[V3_CALL] = 14
                pr[V3_MOVL] = 8
                pr[V3_ESC_EXT] = 6
            elif ctx == _V3_CTX_POP:
                pr[V3_POPL] = 28
                pr[V3_RET] = 20
                pr[V3_M_LEAVE_RET] = 10
                pr[V3_M_ZERO_EAX_RET] = 12
                pr[V3_ESC_EXT] = 10
                pr[V3_MOVL] = 8
            elif ctx == _V3_CTX_CMP_TEST:
                pr[V3_JCC] = 64
                pr[V3_ESC_EXT] = 16
                pr[V3_MOVL] = 4
            elif ctx == _V3_CTX_ALU:
                pr[V3_MOVL] = 20
                pr[V3_ALU_L] = 18
                pr[V3_M_CMP_JCC] = 16
                pr[V3_UNARY_L] = 10
                pr[V3_PUSHL] = 10
                pr[V3_JCC] = 8
                pr[V3_M_TEST_SELF_JCC] = 6
                pr[V3_M_DEC_JNE] = 6
                pr[V3_M_LEAVE_RET] = 4
                pr[V3_RET] = 4
                pr[V3_ESC_EXT] = 12
            elif ctx == _V3_CTX_ADD_SP:
                pr[V3_PUSHL] = 22
                pr[V3_MOVL] = 22
                pr[V3_POPL] = 12
                pr[V3_M_PUSH_CALL_CLEANUP] = 12
                pr[V3_M_CMP_JCC] = 10
                pr[V3_M_ZERO_EAX_RET] = 10
                pr[V3_M_ZERO_EAX_LEAVE_RET] = 8
                pr[V3_M_LEAVE_RET] = 8
                pr[V3_ESC_EXT] = 10
            elif ctx == _V3_CTX_CALL_RAW:
                pr[V3_ADD_SP] = 28
                pr[V3_MOVL] = 20
                pr[V3_POPL] = 10
                pr[V3_M_CMP_JCC] = 12
                pr[V3_M_TEST_SELF_JCC] = 10
                pr[V3_M_ZERO_EAX_LEAVE_RET] = 10
                pr[V3_M_ZERO_EAX_RET] = 8
                pr[V3_M_LEAVE_RET] = 8
                pr[V3_ESC_EXT] = 10
            elif ctx == _V3_CTX_CALL_CLEAN:
                pr[V3_M_ZERO_EAX_LEAVE_RET] = 18
                pr[V3_M_ZERO_EAX_RET] = 18
                pr[V3_M_EXIT0] = 14
                pr[V3_M_EXIT_IMM0] = 14
                pr[V3_M_LEAVE_RET] = 14
                pr[V3_MOVL] = 18
                pr[V3_PUSHL] = 14
                pr[V3_M_PUSH_CALL_CLEANUP] = 14
                pr[V3_M_CMP_JCC] = 12
                pr[V3_M_TEST_SELF_JCC] = 8
                pr[V3_POPL] = 8
                pr[V3_ESC_EXT] = 10
            elif ctx == _V3_CTX_BRANCH:
                pr[V3_MOVL] = 24
                pr[V3_PUSHL] = 12
                pr[V3_ALU_L] = 12
                pr[V3_M_CMP_JCC] = 12
                pr[V3_M_ZERO_REG] = 8
                pr[V3_M_EXIT0] = 8
                pr[V3_M_EXIT_IMM0] = 8
                pr[V3_M_LEAVE_RET] = 8
                pr[V3_M_ZERO_EAX_LEAVE_RET] = 8
                pr[V3_M_ZERO_EAX_RET] = 6
                pr[V3_M_PUSH_CALL_CLEANUP] = 8
                pr[V3_UNARY_L] = 8
                pr[V3_POPL] = 6
                pr[V3_RET] = 5
                pr[V3_END_TEXT] = 6
                pr[V3_ESC_EXT] = 12
            elif ctx == _V3_CTX_JMP:
                pr[V3_MOVL] = 24
                pr[V3_PUSHL] = 12
                pr[V3_M_PUSH_CALL_CLEANUP] = 10
                pr[V3_M_EXIT0] = 12
                pr[V3_M_EXIT_IMM0] = 12
                pr[V3_M_LEAVE_RET] = 10
                pr[V3_M_ZERO_EAX_LEAVE_RET] = 10
                pr[V3_M_ZERO_EAX_RET] = 10
                pr[V3_M_CMP_JCC] = 10
                pr[V3_POPL] = 8
                pr[V3_RET] = 6
                pr[V3_END_TEXT] = 14
                pr[V3_ESC_EXT] = 12
            elif ctx == _V3_CTX_EXT:
                pr[V3_ESC_EXT] = 42
                pr[V3_MOVL] = 16
                pr[V3_JCC] = 14
                pr[V3_ALU_L] = 10
                pr[V3_PUSHL] = 8
                pr[V3_POPL] = 8
                pr[V3_RET] = 5
                pr[V3_END_TEXT] = 10
            elif ctx == _V3_CTX_RET:
                pr[V3_END_TEXT] = 96
                pr[V3_ESC_EXT] = 24      # Next global function label!
                pr[V3_M_PROLOGUE_FRAME] = 12
                pr[V3_MOVL] = 10
                pr[V3_PUSHL] = 6
            elif ctx == _V3_CTX_EXIT:
                pr[V3_END_TEXT] = 140
                pr[V3_ESC_EXT] = 8
                pr[V3_MOVL] = 6
            ctx_priors.append(pr)
        if is_v4:
            v4_ctx_priors = [list(p) + [6 if ctx in (_V3_CTX_PUSH, _V3_CTX_MOV, _V3_CTX_ALU, _V3_CTX_LABEL) else 2] for ctx, p in enumerate(ctx_priors)]
            self.op_model: BlendedOpcodeModel = V4Order2OpcodeModel(v4_ctx_priors, c_step=8, g_step=4, c2_step=12)
            self.ext_op = StickyAdaptiveModel(
                AdaptiveModel(
                    V3_NUM_EXT_OPS,
                    priors=[6, 1, 2, 2, 2, 3, 5, 6, 3, 6, 3, 5, 6, 4, 3, 3, 10, 6, 6, 1, 1, 5, 4],
                    step=8,
                ),
                p0=2,
                p1=3,
            )
        else:
            self.op_model = BlendedOpcodeModel(ctx_priors, c_step=8, g_step=4)
            # Level-2 shared extended-ISA opcode model (23 syms, sticky repeat!)
            self.ext_op = StickyAdaptiveModel(
                AdaptiveModel(
                    V3_NUM_EXT_OPS,
                    priors=[6, 1, 2, 2, 2, 3, 5, 6, 3, 6, 3, 5, 6, 4, 3, 3, 10, 6, 6, 1, 1, 5, 4],
                    step=8,
                ),
                p0=2,
                p1=3,
            )
        self.insn_lz_len = AdaptiveModel(
            16, priors=[14, 10, 8, 6, 4, 3, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1], step=3
        )
        self.bit_insn_lz_near = BitModel(1, 3, step=2)
        self.tmpl_lz_len = AdaptiveModel(5, priors=[12, 8, 5, 3, 2], step=3)  # 2..6 insns

        # Pillar 1: Context-blended `movl_form` (3 coarse prev_ctx groups + global)
        mf_p0 = [8, 20, 14, 12, 4, 10, 2, 4, 2, 4, 8, 2, 2]   # START/LABEL/BRANCH: loads/inits
        mf_p1 = [14, 16, 10, 8, 6, 8, 4, 4, 4, 3, 8, 6, 2]    # MOV/ALU/EXT: balanced
        mf_p2 = [16, 10, 6, 6, 14, 4, 8, 2, 6, 2, 4, 8, 2]    # CALL/PUSH/POP: stores from %eax!
        self.movl_form = BlendedOpcodeModel([mf_p0, mf_p1, mf_p2], c_step=6, g_step=5)

        self.push_form = StickyAdaptiveModel(
            AdaptiveModel(6, priors=[18, 12, 6, 3, 4, 3], step=5), p0=2, p1=3
        )
        self.pop_form = BitModel(12, 1)
        self.alu_op = StickyAdaptiveModel(
            AdaptiveModel(len(V2_ALU_OPS), priors=[14, 10, 10, 4, 3, 3, 2, 2], step=5), p0=2, p1=3
        )
        self.alu_form = StickyAdaptiveModel(
            AdaptiveModel(8, priors=[18, 10, 5, 4, 4, 4, 3, 2], step=5), p0=1, p1=3
        )
        self.cmp_jcc_form = AdaptiveModel(5, priors=[14, 8, 8, 6, 4], step=5)
        self.test_form = AdaptiveModel(3, priors=[6, 4, 2], step=4)
        self.unary_op = AdaptiveModel(len(V2_UNARY_OPS), priors=[12, 6, 3, 2, 3, 6, 2], step=4)
        self.unary_is_mem = BitModel(8, 2)
        self.imul_form = AdaptiveModel(6, priors=[2, 3, 4, 3, 3, 2], step=4)
        self.shift_op = AdaptiveModel(len(V2_SHIFT_OPS), priors=[5, 6, 2, 2, 2, 1, 1], step=5)
        self.shift_cnt_form = AdaptiveModel(3, priors=[5, 3, 5], step=4)
        self.shift_is_mem = BitModel(10, 1)
        self.bit_op = AdaptiveModel(len(V2_BIT_OPS), step=4)
        self.bit_form = AdaptiveModel(3, priors=[5, 5, 2], step=4)
        self.xchg_size = AdaptiveModel(3, priors=[6, 2, 2], step=4)
        self.xchg_is_mem = BitModel(10, 1)
        self.movx_op = AdaptiveModel(len(V2_MOVX_OPS), priors=[5, 3, 1, 3, 3, 1], step=4)
        self.movx_src_is_mem = BitModel(3, 6)
        gp8_hot = {"movb": 10, "movw": 6, "addb": 5, "subb": 4, "cmpb": 8, "cmpw": 4, "testb": 3, "andb": 3, "orb": 3, "xorb": 3, "incb": 3, "decb": 3}
        self.gp8_16_op = AdaptiveModel(
            len(V2_GP8_16_OPS), priors=[gp8_hot.get(m, 1) for m in V2_GP8_16_OPS], step=5
        )
        self.gp8_16_form = AdaptiveModel(5, priors=[6, 6, 5, 3, 2], step=4)
        self.call_form = AdaptiveModel(3, priors=[16, 4, 1], step=4)
        self.jmp_form = BitModel(16, 1)

        # Pillar 1: Comparison-kind conditioned `cc4` (4 contexts blended with global)
        # CANON_JCC_16: je,jne,jb,jae,jbe,ja,jl,jge,jle,jg,js,jns,jo,jno,jp,jnp
        cc_zero = [34, 34, 1, 1, 2, 2, 6, 6, 12, 10, 6, 6, 1, 1, 1, 1]
        cc_imm = [24, 24, 6, 6, 10, 12, 10, 10, 12, 10, 2, 2, 1, 1, 1, 1]
        cc_rm = [16, 18, 8, 8, 12, 12, 12, 12, 12, 10, 2, 2, 1, 1, 1, 1]
        cc_flt = [18, 18, 22, 14, 16, 22, 1, 1, 1, 1, 1, 1, 1, 1, 4, 2]
        self.cc4 = BlendedOpcodeModel([cc_zero, cc_imm, cc_rm, cc_flt], c_step=6, g_step=3)
        self.last_cmp_ctx: int = _CC_CTX_REGMEM

        self.loop_op = AdaptiveModel(len(V2_LOOP_OPS), priors=[8, 2, 2, 3], step=4)
        self.setcc_is_mem = BitModel(10, 1)
        self.cmov_is_mem = BitModel(8, 2)
        self.zero_op = AdaptiveModel(
            len(V2_ZERO_OPS),
            priors=[1, 4, 8, 6, 4, 2, 2, 2, 2, 1, 4, 1, 3, 1] + [2] * (len(V2_ZERO_OPS) - 14),
            step=4,
        )
        self.rep_pfx = AdaptiveModel(4, priors=[14, 3, 2, 2], step=3)
        fpu_hot = {"flds": 8, "fldl": 6, "fstps": 8, "fstpl": 8, "fildl": 5, "fistpl": 4, "fxch": 3, "fldz": 4, "fld1": 4, "faddp": 5, "fsubp": 4, "fmulp": 5, "fdivp": 4, "fadds": 3, "faddl": 3, "fmuls": 3, "fmull": 3, "fsqrt": 3, "fcomip": 3, "fucomip": 3}
        self.fpu_op = AdaptiveModel(
            len(V2_FPU_OPS), priors=[fpu_hot.get(m, 1) for m in V2_FPU_OPS], step=5
        )
        self.fpu_form = AdaptiveModel(5, priors=[6, 10, 3, 2, 2], step=4)
        sse_hot = {"movss": 10, "movsd": 10, "addss": 5, "addsd": 5, "subss": 4, "subsd": 4, "mulss": 5, "mulsd": 5, "divss": 4, "divsd": 4, "sqrtss": 3, "sqrtsd": 3, "ucomiss": 6, "ucomisd": 6, "xorps": 5, "xorpd": 5, "cvtss2sd": 5, "cvtsd2ss": 5, "cvtsi2ss": 5, "cvtsi2sd": 4, "cvttss2si": 4, "cvttsd2si": 3}
        self.sse_op = AdaptiveModel(
            len(V2_SSE_OPS), priors=[sse_hot.get(m, 1) for m in V2_SSE_OPS], step=5
        )
        self.sse_form = AdaptiveModel(6, priors=[10, 8, 6, 3, 3, 2], step=4)

        # Pillar 3: Dataflow RAW registers + Real-%esp Shadow LIFO push stack
        self.bit_reg_same_src = BitModel(4, 5, step=2)
        self.bit_reg_same_push = BitModel(2, 3, step=2)
        self.bit_pop_lifo = BitModel(1, 5, step=2)
        self.reg32_src = AdaptiveModel(8, priors=[22, 10, 10, 8, 1, 1, 9, 8], step=6)
        self.reg32_dst = AdaptiveModel(8, priors=[24, 10, 10, 8, 1, 1, 9, 8], step=6)
        self.reg32_push = AdaptiveModel(8, priors=[26, 8, 10, 10, 1, 2, 10, 10], step=6)
        self.reg32_zero = AdaptiveModel(8, priors=[16, 6, 16, 6, 1, 1, 6, 6], step=4)
        self.reg32_cnt = AdaptiveModel(8, priors=[6, 14, 4, 10, 1, 1, 10, 10], step=4)
        self.reg32_pop = AdaptiveModel(8, priors=[6, 4, 4, 10, 1, 8, 10, 10], step=4)
        self.reg32_base = AdaptiveModel(8, priors=[8, 3, 4, 6, 12, 16, 8, 8], step=4)
        self.reg32_idx = AdaptiveModel(8, priors=[6, 6, 6, 4, 1, 1, 6, 6], step=4)
        self.reg8 = AdaptiveModel(8, priors=[8, 5, 4, 4, 2, 1, 1, 1], step=3)
        self.reg16 = AdaptiveModel(8, priors=[8, 4, 4, 4, 1, 1, 2, 2], step=3)
        self.reg_xmm = AdaptiveModel(8, priors=[12, 8, 3, 2, 1, 1, 1, 1], step=4)
        self.reg_st = AdaptiveModel(8, priors=[5, 6, 2, 1, 1, 1, 1, 1], step=3)
        self.scale_bits = AdaptiveModel(4, priors=[3, 2, 10, 2], step=4)
        self.last_reg32: int = 0
        self.push_stack: list[int | None] = []

        # Memory operand shape model (sticky repeat: 44-59% consecutive shape hit rate!)
        self.mem_shape = StickyAdaptiveModel(
            AdaptiveModel(9, priors=[10, 3, 8, 10, 6, 4, 4, 3, 2], step=4), p0=2, p1=2
        )
        self.mem_has_seg = BitModel(32, 1)

        # Pillar 1: Branch Target Reuse Pool + branch-kind conditioned item-delta coder
        self.branch_targets: list[int] = []  # MRU list of up to 12 target item indices
        self.bit_br_reuse = BitModel(3, 2, step=2)
        self.br_reuse_idx = AdaptiveModel(12, priors=[14, 8, 5, 4, 3, 2, 2, 1, 1, 1, 1, 1], step=3)
        self.bit_delta_fwd = [
            BitModel(16, 1, step=2),  # 0: loop back-edge (decl;jne, loop)
            BitModel(2, 5, step=2),   # 1: jcc
            BitModel(3, 3, step=2),   # 2: jmp
            BitModel(4, 2, step=2),   # 3: local call
        ]
        self.delta_mag = AdaptiveModel(
            16, priors=[12, 14, 14, 12, 10, 9, 8, 7, 6, 5, 4, 4, 3, 3, 1, 8], step=4
        )  # 0..13 direct (fwd 1..14 / bwd -2..-15), 14=(0/-1), 15=esc

        self.stack_small = AdaptiveModel(12, priors=[8, 10, 12, 8, 6, 6, 6, 4, 4, 3, 3, 4], step=5)
        self.arr_len = AdaptiveModel(8, priors=[18, 6, 4, 4, 3, 3, 2, 4], step=4)
        self.space_words = AdaptiveModel(8, priors=[20, 6, 3, 4, 2, 2, 2, 6], step=4)

        # Pillar 3: Blended Role-Conditioned `sint_imm` (4 roles sharing per-file global adaptation!)
        # _SMALL_INTS = (0, 1, -1, 2, -2, 3, 4, -4, 8, 10, 12, 16)
        cmp_p = [36, 22, 6, 8, 2, 5, 6, 1, 6, 6, 3, 4, 2, 2, 8, 6, 8, 6, 4, 3, 3, 2, 1, 3]
        ari_p = [4, 26, 4, 10, 2, 6, 18, 2, 12, 8, 6, 8, 4, 4, 8, 8, 10, 8, 5, 3, 3, 2, 1, 4]
        mov_p = [24, 28, 6, 8, 2, 5, 10, 2, 8, 6, 4, 5, 3, 3, 8, 8, 10, 8, 5, 3, 3, 2, 1, 4]
        dsp_p = [10, 14, 4, 8, 4, 4, 20, 10, 14, 4, 6, 6, 2, 2, 6, 8, 8, 6, 4, 3, 2, 1, 1, 2]
        dat_p = [20, 18, 6, 8, 2, 6, 10, 2, 8, 6, 4, 5, 3, 3, 5, 8, 10, 8, 5, 4, 4, 3, 2, 6]
        self.sint_blended = BlendedOpcodeModel([cmp_p, ari_p, mov_p, dsp_p], c_step=4, g_step=4)
        self.sint_cmp = _RoleSintAdapter(self.sint_blended, _SINT_ROLE_CMP)
        self.sint_arith = _RoleSintAdapter(self.sint_blended, _SINT_ROLE_ARITH)
        self.sint_mov = _RoleSintAdapter(self.sint_blended, _SINT_ROLE_MOV)
        self.sint_disp = _RoleSintAdapter(self.sint_blended, _SINT_ROLE_DISP)
        self.sint_imm = self.sint_mov  # Default alias for shared helpers
        self.sint_data = AdaptiveModel(_SINT_NUM_CLS, priors=dat_p, step=6)
        self.shift_cnt_model = AdaptiveModel(
            len(_V3_SHIFT_CNTS) + 1, priors=[14, 8, 10, 4, 3, 3, 10, 3, 3, 8, 5, 5, 3], step=4
        )

        p2_p = [6, 6, 8, 4, 6, 2, 4, 2, 2, 4, 6, 2, 1, 1, 2, 1, 1, 1, 4, 1, 1, 1, 1, 1, 2, 6]
        self.pow2_k = AdaptiveModel(26, priors=p2_p, step=3)
        self.pow2m1_k = AdaptiveModel(26, priors=p2_p, step=3)
        self.wide_bl = AdaptiveModel(
            23,
            priors=[6, 5, 5, 4, 4, 4, 4, 3, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 5, 5],
            step=3,
        )
        self.int_mru: list[int] = []
        self.int_mru_idx = AdaptiveModel(12, priors=[10, 6, 4, 3, 2, 2, 2, 1, 1, 1, 1, 1], step=3)
        self.bit_sign = BitModel(6, 1, step=2)
        self.bit_stack_align4 = BitModel(1, 14, step=2)
        self.bit_space_align4 = BitModel(1, 10, step=2)
        self.bit_data_is_sym = BitModel(16, 1, step=2)
        self.bit_sym_has_addend = BitModel(24, 1, step=2)

        # Symbol space selector + dynamic adaptive per-file symbol tables + data-sym locality!
        self.sym_space = AdaptiveModel(3, priors=[28, 3, 1], step=4)
        self.data_sym_step = AdaptiveModel(4, priors=[10, 18, 10, 14], step=4)
        self.last_data_sym: int = -1
        self.data_sym_model: AdaptiveModel | None = None
        self.pres_sym_model: AdaptiveModel | None = None
        self.call_sym_model: AdaptiveModel | None = None

        # Exact bit-level IEEE-754 float/double models (sign + relative exponent + trimmed mantissa)
        self.bit_flt_is_zero = BitModel(5, 1, step=2)
        self.bit_flt_sign = BitModel(8, 1, step=2)
        # Relative exponent: 0, -1, 1, 2, -2, 3, -3, 4, -4, 5, 6, ESC
        self.flt_exp = AdaptiveModel(12, priors=[14, 10, 10, 8, 8, 6, 4, 4, 3, 3, 2, 6], step=3)
        # Mantissa active bit count: 0 (pow2!), 1 (1.5/3.0!), 2, 3, 4, 5=general(5..width)
        self.flt_mant_kind = AdaptiveModel(6, priors=[18, 10, 6, 4, 4, 12], step=3)

        # Pillar 2: Tiered 30-sym Order-2 PPM string model + ISO C format tokenizer + UTF-8 diacs
        self.bit_str_is_cfmt = BitModel(3, 4, step=2)
        self.cfmt_id = AdaptiveModel(
            len(UNIVERSAL_C_FORMATS),
            priors=[10, 8, 6, 5, 4, 5, 4, 4, 5, 3] + [2] * (len(UNIVERSAL_C_FORMATS) - 10),
            step=4,
        )
        self.str_len = AdaptiveModel(
            16, priors=[1, 3, 4, 6, 6, 5, 6, 5, 5, 4, 4, 3, 3, 3, 3, 14], step=3
        )
        self.str_char_model = V3PPMCharModel(_V3_CHAR_PRIORS, b_step=8, t_step=12, g_step=3)
        self.str_digit = AdaptiveModel(10, priors=[8, 6, 5, 4, 4, 4, 3, 3, 3, 3], step=3)
        self.fmt_tok = AdaptiveModel(
            len(_V3_FMT_TOKENS) + 1,
            priors=[8, 6, 8, 6, 4, 28, 16, 10, 6, 4, 6, 4, 2, 6],
            step=5,
        )
        # Rare sub-kind: 0=upper(A-Z), 1=rare_lower_punct(20), 2=utf8_2b, 3=raw_byte
        self.str_rare_kind = AdaptiveModel(4, priors=[16, 10, 6, 2], step=3)
        self.str_rare_lp = AdaptiveModel(
            len(_V3_RARE_LP),
            priors=[3, 3, 2, 5, 3, 4, 5, 5, 4, 3, 3, 4, 4, 4, 3, 3, 2, 2, 3, 2],
            step=3,
        )
        up_hot = {ord(c): w for c, w in (
            ("S", 8), ("A", 6), ("C", 6), ("D", 6), ("E", 6), ("M", 6), ("N", 6),
            ("P", 6), ("R", 6), ("T", 6), ("I", 5), ("F", 5), ("B", 5), ("L", 4),
            ("O", 4), ("V", 4), ("X", 4), ("G", 3), ("H", 3), ("U", 3),
        )}
        self.str_upper = AdaptiveModel(26, priors=[up_hot.get(b, 1) for b in _STR_UPPER], step=3)
        self.utf8_diac = AdaptiveModel(
            len(_V3_UTF8_DIACS) + 1,
            priors=[8, 6, 8, 8, 8, 2, 2, 3, 2, 2, 2, 2, 3],
            step=4,
        )
        self.utf8_lead = AdaptiveModel(14, priors=[1, 8, 6, 3, 1, 1, 8, 1, 1, 1, 1, 1, 1, 1], step=4)
        self.utf8_cont = AdaptiveModel(64, step=4)
        self.str_lz_flag = BitModel(16, 1, step=2)
        self.bit_lz_near = BitModel(1, 4, step=2)
        self.str_lz_len = AdaptiveModel(16, priors=[12, 10, 8, 6, 5, 4, 3, 3, 2, 2, 1, 1, 1, 1, 1, 2], step=3)
        if is_v4:
            self.str_char_model: V3PPMCharModel = V4PPMCharModel(
                _build_v3_char_priors(), b_step=8, t_step=12, q_step=16, g_step=3
            )
        id_hot = {ord(c): w for c, w in (
            ("e", 10), ("a", 9), ("i", 9), ("r", 9), ("t", 9), ("n", 9), ("s", 8),
            ("o", 8), ("u", 7), ("c", 7), ("l", 7), ("d", 7), ("p", 6), ("m", 6),
            ("f", 5), ("g", 4), ("b", 4), ("h", 4), ("v", 4), ("y", 3), ("w", 3),
            ("x", 3), ("_", 7), ("0", 2), ("1", 2), ("2", 2),
        )}
        self.id_char = AdaptiveModel(
            len(_STR_ID_CHARS), priors=[id_hot.get(b, 1) for b in _STR_ID_CHARS], step=5
        )

        # General fallback models
        self.gen_mnem = AdaptiveModel(len(STATIC_MNEMONICS) + 1, step=3)
        self.gen_op_tag = AdaptiveModel(6, priors=[10, 6, 8, 2, 2, 1])
        self.gen_reg = AdaptiveModel(len(ALL_REG_NAMES) + 1, step=3)
        self.expr_tag = AdaptiveModel(5, priors=[8, 6, 1, 2, 4])
        self.unary_expr_op = AdaptiveModel(len(UNARY_OPS) + 1)
        self.binary_expr_op = AdaptiveModel(len(BINARY_OPS) + 1)
        self.align_dir = AdaptiveModel(3, priors=[8, 3, 2])
        self.bit_has_fill = BitModel(16, 1)


def _v3_enc_reg32_push(enc: ArithEncoder, cb: _V3ContextBank, reg: int) -> None:
    enc.cat = _PROF_REGS
    last = cb.last_reg32
    if reg == last:
        cb.bit_reg_same_push.encode(enc, 1)
    else:
        cb.bit_reg_same_push.encode(enc, 0)
        cb.reg32_push.encode_excl(enc, reg, 1 << last)


def _v3_dec_reg32_push(dec: ArithDecoder, cb: _V3ContextBank) -> int:
    last = cb.last_reg32
    if cb.bit_reg_same_push.decode(dec):
        return last
    return cb.reg32_push.decode_excl(dec, 1 << last)


def _v3_touch_br_target(cb: _V3ContextBank, tgt_idx: int) -> None:
    bt = cb.branch_targets
    if tgt_idx in bt:
        bt.remove(tgt_idx)
    bt.insert(0, tgt_idx)
    if len(bt) > 12:
        bt.pop()


def _v3_enc_branch_target(
    enc: ArithEncoder,
    cb: _V3ContextBank,
    tgt_idx: int,
    cur_after: int,
    br_kind: int = _BR_KIND_JCC,
) -> None:
    enc.cat = _PROF_SYMS_BRANCH
    bt = cb.branch_targets
    if bt:
        if tgt_idx in bt:
            cb.bit_br_reuse.encode(enc, 1)
            mlen = len(bt)
            idx = bt.index(tgt_idx)
            if mlen > 1:
                mask = (~((1 << mlen) - 1)) & 0xFFF
                cb.br_reuse_idx.encode_excl(enc, idx, mask)
            _v3_touch_br_target(cb, tgt_idx)
            return
        cb.bit_br_reuse.encode(enc, 0)
    delta = tgt_idx - cur_after
    if delta >= 0:
        cb.bit_delta_fwd[br_kind].encode(enc, 1)
        if delta == 0:
            cb.delta_mag.encode(enc, 14)
        else:
            mag = delta - 1
            if mag < 14:
                cb.delta_mag.encode(enc, mag)
            else:
                cb.delta_mag.encode(enc, 15)
                _enc_sint(enc, cb.sint_disp, cb, mag - 14, use_mru=False)  # type: ignore[arg-type]
    else:
        cb.bit_delta_fwd[br_kind].encode(enc, 0)
        if delta == -1:
            cb.delta_mag.encode(enc, 14)
        else:
            mag = -delta - 2
            if mag < 14:
                cb.delta_mag.encode(enc, mag)
            else:
                cb.delta_mag.encode(enc, 15)
                _enc_sint(enc, cb.sint_disp, cb, mag - 14, use_mru=False)  # type: ignore[arg-type]
    _v3_touch_br_target(cb, tgt_idx)


def _v3_dec_branch_target(
    dec: ArithDecoder,
    cb: _V3ContextBank,
    cur_after: int,
    br_kind: int = _BR_KIND_JCC,
) -> int:
    bt = cb.branch_targets
    if bt and cb.bit_br_reuse.decode(dec):
        mlen = len(bt)
        if mlen > 1:
            mask = (~((1 << mlen) - 1)) & 0xFFF
            idx = cb.br_reuse_idx.decode_excl(dec, mask)
        else:
            idx = 0
        tgt_idx = bt[idx]
        _v3_touch_br_target(cb, tgt_idx)
        return tgt_idx
    is_fwd = cb.bit_delta_fwd[br_kind].decode(dec)
    mc = cb.delta_mag.decode(dec)
    if mc == 14:
        delta = 0 if is_fwd else -1
    else:
        mag = mc if mc < 14 else (14 + _dec_sint(dec, cb.sint_disp, cb, use_mru=False))  # type: ignore[arg-type]
        delta = (mag + 1) if is_fwd else -(mag + 2)
    tgt_idx = cur_after + delta
    _v3_touch_br_target(cb, tgt_idx)
    return tgt_idx


_V3_FLT_EXPS: tuple[int, ...] = (0, -1, 1, 2, -2, 3, -3, 4, -4, 5, 6)
_V3_FLT_EXP_TO_ID: dict[int, int] = {e: i for i, e in enumerate(_V3_FLT_EXPS)}


def _v3_enc_ieee_float(enc: ArithEncoder, cb: _V3ContextBank, val: float, is_single: bool) -> None:
    """Bit-exact IEEE-754 float/double coder using sign + biased-exponent + bit-trimmed mantissa."""
    if is_single:
        u = struct.unpack(">I", struct.pack(">f", val))[0]
        exp_bits, mant_bits, bias = 8, 23, 127
    else:
        u = struct.unpack(">Q", struct.pack(">d", val))[0]
        exp_bits, mant_bits, bias = 11, 52, 1023
    if u == 0:
        cb.bit_flt_is_zero.encode(enc, 1)
        return
    cb.bit_flt_is_zero.encode(enc, 0)
    sign = (u >> (exp_bits + mant_bits)) & 1
    exp = (u >> mant_bits) & ((1 << exp_bits) - 1)
    mant = u & ((1 << mant_bits) - 1)
    cb.bit_flt_sign.encode(enc, sign)
    eid = _V3_FLT_EXP_TO_ID.get(exp - bias)
    if eid is not None:
        cb.flt_exp.encode(enc, eid)
    else:
        cb.flt_exp.encode(enc, len(_V3_FLT_EXPS))
        enc.encode_bits(exp, exp_bits)
    if mant == 0:
        cb.flt_mant_kind.encode(enc, 0)
        return
    # Lowest 1-bit from LSB gives number of trailing zeros; MSB-side active length = mant_bits - tz
    tz = (mant & -mant).bit_length() - 1
    nz_bits = mant_bits - tz  # in 1..mant_bits; the bottom bit of the top `nz_bits` is ALWAYS 1!
    if nz_bits <= 4:
        cb.flt_mant_kind.encode(enc, nz_bits)
    else:
        cb.flt_mant_kind.encode(enc, 5)
        enc.encode_uniform(nz_bits - 5, mant_bits - 4)
    if nz_bits > 1:
        enc.encode_bits(mant >> (tz + 1), nz_bits - 1)


def _v3_dec_ieee_float(dec: ArithDecoder, cb: _V3ContextBank, is_single: bool) -> FloatLit:
    if is_single:
        exp_bits, mant_bits, bias = 8, 23, 127
    else:
        exp_bits, mant_bits, bias = 11, 52, 1023
    if cb.bit_flt_is_zero.decode(dec):
        val = 0.0
    else:
        sign = cb.bit_flt_sign.decode(dec)
        eid = cb.flt_exp.decode(dec)
        exp = (bias + _V3_FLT_EXPS[eid]) if eid < len(_V3_FLT_EXPS) else dec.decode_bits(exp_bits)
        mk = cb.flt_mant_kind.decode(dec)
        if mk == 0:
            mant = 0
        else:
            nz_bits = mk if mk <= 4 else (5 + dec.decode_uniform(mant_bits - 4))
            tz = mant_bits - nz_bits
            hi = dec.decode_bits(nz_bits - 1) if nz_bits > 1 else 0
            mant = ((hi << 1) | 1) << tz
        u = (sign << (exp_bits + mant_bits)) | (exp << mant_bits) | mant
        raw = struct.pack(">I" if is_single else ">Q", u)
        val = struct.unpack(">f" if is_single else ">d", raw)[0]
    raw_s = repr(val)
    return FloatLit(float(raw_s), raw_s)


def _v3_enc_raw_bytes_model(
    enc: ArithEncoder, cb: _V3ContextBank, blob: bytes, str_history: bytearray
) -> None:
    """Pillar 2: Tiered 30-sym Order-2 PPM model + ISO C format tokenizer + UTF-8 diacs + gated LZ."""
    n = len(blob)
    if n < 15:
        cb.str_len.encode(enc, n)
    else:
        cb.str_len.encode(enc, 15)
        _enc_sint(enc, cb.sint_data, cb, n - 15, use_mru=False)  # type: ignore[arg-type]
    prev3 = -1
    prev2 = -1
    prev1 = -1
    is_v4 = cb.is_v4
    i = 0
    while i < n:
        hlen = len(str_history)
        if hlen >= 8 and n - i >= 3:
            best_len = 0
            best_dist = 0
            win_start = max(0, hlen - 256)
            pat3 = blob[i : i + 3]
            pos = str_history.find(pat3, win_start)
            while pos != -1:
                mlen = 3
                max_m = min(18, n - i)
                while mlen < max_m and pos + mlen < hlen and str_history[pos + mlen] == blob[i + mlen]:
                    mlen += 1
                dist = hlen - pos
                if mlen > best_len or (mlen == best_len and dist < best_dist):
                    best_len = mlen
                    best_dist = dist
                pos = str_history.find(pat3, pos + 1)

            if best_len >= 3:
                cb.str_lz_flag.encode(enc, 1)
                win_sz = min(hlen, 256)
                if win_sz <= 32:
                    enc.encode_uniform(best_dist - 1, win_sz)
                elif best_dist <= 32:
                    cb.bit_lz_near.encode(enc, 1)
                    enc.encode_uniform(best_dist - 1, 32)
                else:
                    cb.bit_lz_near.encode(enc, 0)
                    enc.encode_uniform(best_dist - 33, win_sz - 32)
                cb.str_lz_len.encode(enc, best_len - 3)
                str_history.extend(blob[i : i + best_len])
                prev3 = blob[i + best_len - 3] if best_len >= 3 else prev1
                prev2 = blob[i + best_len - 2]
                prev1 = blob[i + best_len - 1]
                i += best_len
                continue
            cb.str_lz_flag.encode(enc, 0)

        b = blob[i]
        pctx = _v3_prev_str_ctx(prev1)
        cidx = _V3_CORE_IDX.get(b)
        if cidx is not None:
            if is_v4:
                cb.str_char_model.encode3(enc, pctx, prev3, prev2, prev1, cidx)  # type: ignore[attr-defined]
            else:
                cb.str_char_model.encode(enc, pctx, prev2, prev1, cidx)
            if b == 0x25:  # '%' -> tokenize standard ISO C printf/scanf specifier!
                matched_tid = _V3_FMT_ESC
                matched_tok = b"%"
                for tid, tok in enumerate(_V3_FMT_TOKENS):
                    if blob.startswith(tok, i):
                        matched_tid = tid
                        matched_tok = tok
                        break
                cb.fmt_tok.encode(enc, matched_tid)
                str_history.extend(matched_tok)
                if matched_tid < _V3_FMT_ESC:
                    prev3 = prev2
                    prev2 = prev1
                    prev1 = 0x1F
                    i += len(matched_tok)
                else:
                    prev3 = prev2
                    prev2 = prev1
                    prev1 = 0x25
                    i += 1
            else:
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
                i += 1
        elif 0x30 <= b <= 0x39:
            if is_v4:
                cb.str_char_model.encode3(enc, pctx, prev3, prev2, prev1, _V3_CORE_DIGIT)  # type: ignore[attr-defined]
            else:
                cb.str_char_model.encode(enc, pctx, prev2, prev1, _V3_CORE_DIGIT)
            cb.str_digit.encode(enc, b - 0x30)
            str_history.append(b)
            prev3 = prev2
            prev2 = prev1
            prev1 = b
            i += 1
        else:
            if is_v4:
                cb.str_char_model.encode3(enc, pctx, prev3, prev2, prev1, _V3_CORE_RARE)  # type: ignore[attr-defined]
            else:
                cb.str_char_model.encode(enc, pctx, prev2, prev1, _V3_CORE_RARE)
            up_idx = _STR_UPPER_IDX.get(b)
            if up_idx is not None:
                cb.str_rare_kind.encode(enc, 0)
                cb.str_upper.encode(enc, up_idx)
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
                i += 1
            elif b in _V3_RARE_LP_IDX:
                cb.str_rare_kind.encode(enc, 1)
                cb.str_rare_lp.encode(enc, _V3_RARE_LP_IDX[b])
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
                i += 1
            elif 0xC2 <= b <= 0xCF and i + 1 < n and 0x80 <= blob[i + 1] <= 0xBF:
                cb.str_rare_kind.encode(enc, 2)
                pair = blob[i : i + 2]
                did = _V3_UTF8_DIAC_TO_ID.get(pair)
                if did is not None:
                    cb.utf8_diac.encode(enc, did)
                else:
                    cb.utf8_diac.encode(enc, _V3_UTF8_DIAC_ESC)
                    cb.utf8_lead.encode(enc, b - 0xC2)
                    cb.utf8_cont.encode(enc, blob[i + 1] - 0x80)
                str_history.extend(pair)
                prev3 = prev2
                prev2 = prev1
                prev1 = 0x61
                i += 2
            else:
                cb.str_rare_kind.encode(enc, 3)
                enc.encode_bits(b, 8)
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
                i += 1


def _v3_dec_raw_bytes_model(
    dec: ArithDecoder, cb: _V3ContextBank, str_history: bytearray
) -> bytes:
    lc = cb.str_len.decode(dec)
    n = lc if lc < 15 else (15 + _dec_sint(dec, cb.sint_data, cb, use_mru=False))  # type: ignore[arg-type]
    out = bytearray()
    prev3 = -1
    prev2 = -1
    prev1 = -1
    is_v4 = cb.is_v4
    while len(out) < n:
        hlen = len(str_history)
        if hlen >= 8 and n - len(out) >= 3:
            if cb.str_lz_flag.decode(dec):
                win_sz = min(hlen, 256)
                if win_sz <= 32:
                    dist = dec.decode_uniform(win_sz) + 1
                elif cb.bit_lz_near.decode(dec):
                    dist = dec.decode_uniform(32) + 1
                else:
                    dist = dec.decode_uniform(win_sz - 32) + 33
                mlen = cb.str_lz_len.decode(dec) + 3
                start = hlen - dist
                chunk = bytes(str_history[start : start + mlen])
                out.extend(chunk)
                str_history.extend(chunk)
                prev3 = chunk[-3] if mlen >= 3 else prev1
                prev2 = chunk[-2]
                prev1 = chunk[-1]
                continue

        pctx = _v3_prev_str_ctx(prev1)
        if is_v4:
            sym = cb.str_char_model.decode3(dec, pctx, prev3, prev2, prev1)  # type: ignore[attr-defined]
        else:
            sym = cb.str_char_model.decode(dec, pctx, prev2, prev1)
        if sym < _V3_CORE_DIGIT:
            b = _V3_CORE_CHARS[sym]
            if b == 0x25:
                tid = cb.fmt_tok.decode(dec)
                if tid < _V3_FMT_ESC:
                    tok = _V3_FMT_TOKENS[tid]
                    out.extend(tok)
                    str_history.extend(tok)
                    prev3 = prev2
                    prev2 = prev1
                    prev1 = 0x1F
                else:
                    out.append(0x25)
                    str_history.append(0x25)
                    prev3 = prev2
                    prev2 = prev1
                    prev1 = 0x25
            else:
                out.append(b)
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
        elif sym == _V3_CORE_DIGIT:
            b = 0x30 + cb.str_digit.decode(dec)
            out.append(b)
            str_history.append(b)
            prev3 = prev2
            prev2 = prev1
            prev1 = b
        else:
            rk = cb.str_rare_kind.decode(dec)
            if rk == 0:
                b = _STR_UPPER[cb.str_upper.decode(dec)]
                out.append(b)
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
            elif rk == 1:
                b = _V3_RARE_LP[cb.str_rare_lp.decode(dec)]
                out.append(b)
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
            elif rk == 2:
                did = cb.utf8_diac.decode(dec)
                if did < _V3_UTF8_DIAC_ESC:
                    pair = _V3_UTF8_DIACS[did]
                    out.extend(pair)
                    str_history.extend(pair)
                else:
                    b0 = 0xC2 + cb.utf8_lead.decode(dec)
                    b1 = 0x80 + cb.utf8_cont.decode(dec)
                    out.append(b0)
                    out.append(b1)
                    str_history.append(b0)
                    str_history.append(b1)
                prev3 = prev2
                prev2 = prev1
                prev1 = 0x61
            else:
                b = dec.decode_bits(8)
                out.append(b)
                str_history.append(b)
                prev3 = prev2
                prev2 = prev1
                prev1 = b
    return bytes(out)


def _v3_enc_string_blob(
    enc: ArithEncoder, cb: _V3ContextBank, blob: bytes, str_history: bytearray
) -> None:
    fid = UNIVERSAL_FMT_TO_ID.get(blob)
    if fid is not None:
        cb.bit_str_is_cfmt.encode(enc, 1)
        cb.cfmt_id.encode(enc, fid)
    else:
        cb.bit_str_is_cfmt.encode(enc, 0)
        _v3_enc_raw_bytes_model(enc, cb, blob, str_history)


def _v3_dec_string_blob(
    dec: ArithDecoder, cb: _V3ContextBank, str_history: bytearray
) -> bytes:
    if cb.bit_str_is_cfmt.decode(dec):
        return UNIVERSAL_C_FORMATS[cb.cfmt_id.decode(dec)]
    return _v3_dec_raw_bytes_model(dec, cb, str_history)


def _v3_enc_non_text_section(
    enc: ArithEncoder,
    cb: _V3ContextBank,
    sec_idx: int,
    stmts: list[Statement],
    data_locals: list[str],
    preserved_syms: list[str],
    preserved_set: set[str],
    local_prefix: str,
    next_local_id: list[int],
    str_history: bytearray,
) -> None:
    tag_model = (cb.sec_tag_rodata, cb.sec_tag_data, cb.sec_tag_bss)[sec_idx]
    lbl_bit = cb.bit_item_has_lbl[sec_idx]
    sec_cat = _PROF_RODATA if sec_idx == 0 else _PROF_DATA_BSS
    enc.cat = sec_cat
    i = 0
    n = len(stmts)

    while i < n:
        st = stmts[i]
        has_fused_lbl = False
        if isinstance(st, LabelDef):
            expected_local = f"{local_prefix}{next_local_id[0]}"
            can_fuse = (
                st.name == expected_local
                and st.name not in preserved_set
                and i + 1 < n
                and not isinstance(stmts[i + 1], LabelDef)
            )
            if can_fuse:
                if cb.is_v4 and sec_idx == 0:
                    cb.rodata_order.append(len(data_locals))
                data_locals.append(st.name)
                next_local_id[0] += 1
                has_fused_lbl = True
                i += 1
                st = stmts[i]
            else:
                tag_model.encode(enc, SEC_BARE_LABEL)
                if st.name == expected_local and st.name not in preserved_set:
                    enc.encode_uniform(0, 3)
                    next_local_id[0] += 1
                elif st.name in preserved_syms:
                    enc.encode_uniform(1, 3)
                    _enc_pres_sym_idx(enc, cb, preserved_syms.index(st.name), len(preserved_syms))  # type: ignore[arg-type]
                else:
                    enc.encode_uniform(2, 3)
                    _enc_id_str(enc, cb, st.name)  # type: ignore[arg-type]
                if cb.is_v4 and sec_idx == 0:
                    cb.rodata_order.append(len(data_locals))
                data_locals.append(st.name)
                i += 1
                continue

        i += 1
        if isinstance(st, DataDir):
            d = st.directive
            if d in (".asciz", ".ascii") and len(st.items) == 1 and isinstance(st.items[0], bytes):
                enc.cat = _PROF_RODATA
                tag_model.encode(enc, SEC_ASCIZ if d == ".asciz" else SEC_ASCII)
                lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
                _v3_enc_string_blob(enc, cb, st.items[0], str_history)
                enc.cat = sec_cat
                continue
            if d in (".long", ".word", ".byte", ".quad") and st.items and all(
                isinstance(it, IntLit) or (isinstance(it, Expr) and _split_sym_addend(it) is not None)
                for it in st.items
            ):
                t_id = (
                    SEC_LONGS if d == ".long"
                    else (SEC_WORDS if d == ".word" else (SEC_BYTES if d == ".byte" else SEC_QUADS))
                )
                tag_model.encode(enc, t_id)
                lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
                _enc_pos_small(enc, cb.arr_len, cb, len(st.items))  # type: ignore[arg-type]
                all_ints = all(isinstance(it, IntLit) for it in st.items)
                if all_ints and len(st.items) >= 2:
                    vals = [it.value for it in st.items if isinstance(it, IntLit)]
                    cb.bit_data_is_sym.encode(enc, 0)
                    # Pillar 3: 4-mode array coding (0=raw, 1=delta, 2=const-stride, 3=RLE)
                    deltas = [vals[0]] + [vals[k] - vals[k - 1] for k in range(1, len(vals))]
                    is_const_stride = len(vals) >= 3 and all(d0 == deltas[1] for d0 in deltas[2:])
                    runs: list[tuple[int, int]] = []
                    for v in vals:
                        if runs and runs[-1][0] == v:
                            runs[-1] = (v, runs[-1][1] + 1)
                        else:
                            runs.append((v, 1))
                    if is_const_stride:
                        cb.arr_mode.encode(enc, 2)
                        _enc_sint(enc, cb.sint_data, cb, vals[0])  # type: ignore[arg-type]
                        _enc_sint(enc, cb.sint_data, cb, deltas[1])  # type: ignore[arg-type]
                    elif len(runs) * 2 < len(vals):
                        cb.arr_mode.encode(enc, 3)
                        for rv, rl in runs:
                            _enc_sint(enc, cb.sint_data, cb, rv)  # type: ignore[arg-type]
                            _enc_pos_small(enc, cb.rle_run, cb, rl)  # type: ignore[arg-type]
                    elif sum(abs(x).bit_length() for x in deltas) < sum(abs(x).bit_length() for x in vals):
                        cb.arr_mode.encode(enc, 1)
                        for v in deltas:
                            _enc_sint(enc, cb.sint_data, cb, v)  # type: ignore[arg-type]
                    else:
                        cb.arr_mode.encode(enc, 0)
                        if (
                            cb.is_v4
                            and len(vals) >= 3
                            and all(0 < v < (1 << 32) and (v & (v - 1)) == 0 for v in vals)
                        ):
                            cb.bit_arr_pow2.encode(enc, 1)
                            for v in vals:
                                enc.encode_bits(v.bit_length() - 1, 5)
                        else:
                            if cb.is_v4:
                                cb.bit_arr_pow2.encode(enc, 0)
                            for v in vals:
                                _enc_sint(enc, cb.sint_data, cb, v)  # type: ignore[arg-type]
                else:
                    if len(st.items) >= 2:
                        cb.bit_data_is_sym.encode(enc, 1)
                    for it in st.items:
                        if isinstance(it, IntLit):
                            cb.bit_data_is_sym.encode(enc, 0)
                            _enc_sint(enc, cb.sint_data, cb, it.value)  # type: ignore[arg-type]
                        else:
                            assert isinstance(it, Expr)
                            sa = _split_sym_addend(it)
                            assert sa is not None
                            cb.bit_data_is_sym.encode(enc, 1)
                            _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
                continue
            if d in (".float", ".double") and st.items and all(
                isinstance(it, (FloatLit, IntLit)) for it in st.items
            ):
                is_s = d == ".float"
                tag_model.encode(enc, SEC_FLOATS if is_s else SEC_DOUBLES)
                lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
                _enc_pos_small(enc, cb.arr_len, cb, len(st.items))  # type: ignore[arg-type]
                for it in st.items:
                    fv = float(it.value) if isinstance(it, (FloatLit, IntLit)) else 0.0
                    _v3_enc_ieee_float(enc, cb, fv, is_s)
                continue

            tag_model.encode(enc, SEC_GEN_DATA)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            did = DATA_DIR_TO_ID.get(d)
            if did is not None:
                enc.encode_uniform(did, len(DATA_DIRECTIVES) + 1)
            else:
                enc.encode_uniform(len(DATA_DIRECTIVES), len(DATA_DIRECTIVES) + 1)
                _enc_id_str(enc, cb, d)  # type: ignore[arg-type]
            _enc_pos_small(enc, cb.arr_len, cb, len(st.items))  # type: ignore[arg-type]
            for it in st.items:
                if isinstance(it, bytes):
                    enc.encode_uniform(1, 2)
                    _v3_enc_string_blob(enc, cb, it, str_history)
                else:
                    enc.encode_uniform(0, 2)
                    _enc_expr_v2(enc, cb, it, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            continue

        if isinstance(st, SpaceDir):
            tag_model.encode(enc, SEC_SPACE)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            if st.directive == ".space" and st.fill is None and isinstance(st.size, IntLit) and st.size.value >= 0:
                enc.encode_freq(0, 31, 32)
                if st.size.value % 4 == 0:
                    cb.bit_space_align4.encode(enc, 1)
                    _enc_pos_small(enc, cb.space_words, cb, st.size.value // 4)  # type: ignore[arg-type]
                else:
                    cb.bit_space_align4.encode(enc, 0)
                    _enc_sint(enc, cb.sint_data, cb, st.size.value, use_mru=False)  # type: ignore[arg-type]
            else:
                enc.encode_freq(31, 32, 32)
                _enc_id_str(enc, cb, st.directive)  # type: ignore[arg-type]
                _enc_expr_v2(enc, cb, st.size, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
                cb.bit_has_fill.encode(enc, 1 if st.fill is not None else 0)
                if st.fill is not None:
                    _enc_expr_v2(enc, cb, st.fill, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            continue

        if isinstance(st, AlignDir):
            tag_model.encode(enc, SEC_ALIGN)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            aid = 0 if st.directive == ".balign" else (1 if st.directive == ".align" else 2)
            cb.align_dir.encode(enc, aid)
            _enc_expr_v2(enc, cb, st.align, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            cb.bit_has_fill.encode(enc, 1 if st.fill is not None else 0)
            if st.fill is not None:
                _enc_expr_v2(enc, cb, st.fill, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            continue

        if isinstance(st, EquDir):
            tag_model.encode(enc, SEC_EQU)
            lbl_bit.encode(enc, 1 if has_fused_lbl else 0)
            _enc_id_str(enc, cb, st.name)  # type: ignore[arg-type]
            _enc_id_str(enc, cb, st.syntax)  # type: ignore[arg-type]
            _enc_expr_v2(enc, cb, st.expr, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            continue

        raise TypeError(f"Unexpected statement in v3 section {sec_idx}: {st!r}")

    tag_model.encode(enc, SEC_END)


def _v3_dec_non_text_section(
    dec: ArithDecoder,
    cb: _V3ContextBank,
    sec_idx: int,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
    next_local_id: list[int],
    str_history: bytearray,
) -> list[Statement]:
    tag_model = (cb.sec_tag_rodata, cb.sec_tag_data, cb.sec_tag_bss)[sec_idx]
    lbl_bit = cb.bit_item_has_lbl[sec_idx]
    out: list[Statement] = []

    while True:
        tag = tag_model.decode(dec)
        if tag == SEC_END:
            break
        if tag == SEC_BARE_LABEL:
            kind = dec.decode_uniform(3)
            if kind == 0:
                nm = f"{local_prefix}{next_local_id[0]}"
                next_local_id[0] += 1
            elif kind == 1:
                nm = preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms))]  # type: ignore[arg-type]
            else:
                nm = _dec_id_str(dec, cb)  # type: ignore[arg-type]
            if cb.is_v4 and sec_idx == 0:
                cb.rodata_order.append(len(data_locals))
            data_locals.append(nm)
            out.append(LabelDef(nm))
            continue

        if lbl_bit.decode(dec):
            nm = f"{local_prefix}{next_local_id[0]}"
            next_local_id[0] += 1
            if cb.is_v4 and sec_idx == 0:
                cb.rodata_order.append(len(data_locals))
            data_locals.append(nm)
            out.append(LabelDef(nm))

        if tag in (SEC_ASCIZ, SEC_ASCII):
            blob = _v3_dec_string_blob(dec, cb, str_history)
            out.append(DataDir(".asciz" if tag == SEC_ASCIZ else ".ascii", [blob]))
        elif tag in (SEC_LONGS, SEC_WORDS, SEC_BYTES, SEC_QUADS):
            d = (
                ".long" if tag == SEC_LONGS
                else (".word" if tag == SEC_WORDS else (".byte" if tag == SEC_BYTES else ".quad"))
            )
            cnt = _dec_pos_small(dec, cb.arr_len, cb)  # type: ignore[arg-type]
            items: list[Expr | bytes] = []
            if cnt >= 2 and cb.bit_data_is_sym.decode(dec) == 0:
                amode = cb.arr_mode.decode(dec)
                if amode == 0:
                    if cb.is_v4 and cb.bit_arr_pow2.decode(dec):
                        for _ in range(cnt):
                            items.append(IntLit(1 << dec.decode_bits(5)))
                    else:
                        for _ in range(cnt):
                            items.append(IntLit(_dec_sint(dec, cb.sint_data, cb)))  # type: ignore[arg-type]
                elif amode == 1:
                    acc = 0
                    for k in range(cnt):
                        v = _dec_sint(dec, cb.sint_data, cb)  # type: ignore[arg-type]
                        acc = v if k == 0 else (acc + v)
                        items.append(IntLit(acc))
                elif amode == 2:
                    v0 = _dec_sint(dec, cb.sint_data, cb)  # type: ignore[arg-type]
                    stride = _dec_sint(dec, cb.sint_data, cb)  # type: ignore[arg-type]
                    for k in range(cnt):
                        items.append(IntLit(v0 + k * stride))
                else:
                    emitted = 0
                    while emitted < cnt:
                        rv = _dec_sint(dec, cb.sint_data, cb)  # type: ignore[arg-type]
                        rl = _dec_pos_small(dec, cb.rle_run, cb)  # type: ignore[arg-type]
                        for _ in range(rl):
                            items.append(IntLit(rv))
                        emitted += rl
            else:
                for _ in range(cnt):
                    if cb.bit_data_is_sym.decode(dec) == 0:
                        items.append(IntLit(_dec_sint(dec, cb.sint_data, cb)))  # type: ignore[arg-type]
                    else:
                        items.append(_dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, False))  # type: ignore[arg-type]
            out.append(DataDir(d, items))
        elif tag in (SEC_FLOATS, SEC_DOUBLES):
            is_s = tag == SEC_FLOATS
            cnt = _dec_pos_small(dec, cb.arr_len, cb)  # type: ignore[arg-type]
            out.append(DataDir(".float" if is_s else ".double", [_v3_dec_ieee_float(dec, cb, is_s) for _ in range(cnt)]))
        elif tag == SEC_SPACE:
            t_sp = dec.get_target(32)
            if t_sp < 31:
                dec.consume_freq(0, 31, 32)
                if cb.bit_space_align4.decode(dec):
                    sz = _dec_pos_small(dec, cb.space_words, cb) * 4  # type: ignore[arg-type]
                else:
                    sz = _dec_sint(dec, cb.sint_data, cb, use_mru=False)  # type: ignore[arg-type]
                out.append(SpaceDir(".space", IntLit(sz), None))
            else:
                dec.consume_freq(31, 32, 32)
                d = _dec_id_str(dec, cb)  # type: ignore[arg-type]
                sze = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
                fl = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False) if cb.bit_has_fill.decode(dec) else None  # type: ignore[arg-type]
                out.append(SpaceDir(d, sze, fl))
        elif tag == SEC_ALIGN:
            aid = cb.align_dir.decode(dec)
            d = (".balign", ".align", ".p2align")[aid]
            al = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            fl = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False) if cb.bit_has_fill.decode(dec) else None  # type: ignore[arg-type]
            out.append(AlignDir(d, al, fl))
        elif tag == SEC_GEN_DATA:
            did = dec.decode_uniform(len(DATA_DIRECTIVES) + 1)
            d = DATA_DIRECTIVES[did] if did < len(DATA_DIRECTIVES) else _dec_id_str(dec, cb)  # type: ignore[arg-type]
            cnt = _dec_pos_small(dec, cb.arr_len, cb)  # type: ignore[arg-type]
            gitems: list[Expr | bytes] = []
            for _ in range(cnt):
                if dec.decode_uniform(2):
                    gitems.append(_v3_dec_string_blob(dec, cb, str_history))
                else:
                    gitems.append(_dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False))  # type: ignore[arg-type]
            out.append(DataDir(d, gitems))
        elif tag == SEC_EQU:
            nm = _dec_id_str(dec, cb)  # type: ignore[arg-type]
            syn = _dec_id_str(dec, cb)  # type: ignore[arg-type]
            ex = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, False)  # type: ignore[arg-type]
            out.append(EquDir(nm, ex, syn))
        else:
            raise ValueError(f"Unknown v3 section tag {tag}")

    return out


def _v3_stack_adj_esp(cb: _V3ContextBank, words: int) -> None:
    """Adjust shadow stack on `addl $(w*4), %esp` (words > 0) or `subl $(w*4), %esp` (words < 0)."""
    if words > 0:
        pop_n = min(words, len(cb.push_stack))
        if pop_n:
            del cb.push_stack[-pop_n:]
    elif words < 0:
        add_n = min(-words, 64)
        cb.push_stack.extend([None] * add_n)


def _v3_replay_stack_ops(cb: _V3ContextBank, insns: list[Instruction]) -> None:
    """Keep real-%esp shadow LIFO push_stack and last_reg32 in sync across LZ-copied instructions."""
    for st in insns:
        if st.prefixes:
            continue
        mn = st.mnemonic
        ops = st.operands
        if mn == "pushl" and len(ops) == 1:
            r = _reg32_id(ops[0])
            cb.push_stack.append(r)  # int reg or None for non-reg push
        elif mn == "popl" and len(ops) == 1:
            r = _reg32_id(ops[0])
            if cb.push_stack:
                cb.push_stack.pop()
            if r is not None:
                cb.last_reg32 = r
        elif mn in ("addl", "subl") and len(ops) == 2 and _reg32_id(ops[1]) == 4:
            iv = _imm_int_val(ops[0])
            if iv is not None and iv % 4 == 0:
                _v3_stack_adj_esp(cb, (iv // 4) if mn == "addl" else -(iv // 4))
        elif mn in ("leave", "ret"):
            cb.push_stack.clear()
        elif mn in ("call", "mull", "divl", "idivl", "cltd", "cwtl", "cbtw"):
            cb.last_reg32 = 0
        elif len(ops) == 2:
            r1 = _reg32_id(ops[1])
            if r1 is not None and mn not in ("cmpl", "testl"):
                cb.last_reg32 = r1
        elif len(ops) == 1 and mn in ("incl", "decl", "negl", "notl"):
            r0 = _reg32_id(ops[0])
            if r0 is not None:
                cb.last_reg32 = r0


def _v3_collect_addr_taken_text_labels(prog: Program, text_stmts: list[Statement]) -> set[str]:
    """Return `.text` labels whose address is taken outside direct branch/call LabelTargetOp."""
    text_lbl_counts: dict[str, int] = {}
    for st in text_stmts:
        if isinstance(st, LabelDef):
            text_lbl_counts[st.name] = text_lbl_counts.get(st.name, 0) + 1
    text_lbls = set(text_lbl_counts)
    pinned: set[str] = {k for k, c in text_lbl_counts.items() if c > 1}

    def _check_expr(expr: Expr | None) -> None:
        if expr is None:
            return
        if isinstance(expr, SymRef):
            if expr.name in text_lbls:
                pinned.add(expr.name)
        elif isinstance(expr, UnaryOp):
            _check_expr(expr.operand)
        elif isinstance(expr, BinOp):
            _check_expr(expr.left)
            _check_expr(expr.right)

    for st in prog.statements:
        if isinstance(st, Instruction):
            for op in st.operands:
                if isinstance(op, LabelTargetOp):
                    # Direct SymRef target of branch/call does NOT pin a local label;
                    # complex expressions (e.g. L1+4) DO pin it.
                    if not isinstance(op.expr, SymRef):
                        _check_expr(op.expr)
                elif isinstance(op, ImmOp):
                    _check_expr(op.expr)
                elif isinstance(op, MemOp):
                    _check_expr(op.disp)
                elif isinstance(op, IndirectOp):
                    inner = op.target
                    if isinstance(inner, MemOp):
                        _check_expr(inner.disp)
                    elif isinstance(inner, ImmOp):
                        _check_expr(inner.expr)
        elif isinstance(st, DataDir):
            for it in st.items:
                if isinstance(it, Expr):
                    _check_expr(it)
        elif isinstance(st, SpaceDir):
            _check_expr(st.size)
            _check_expr(st.fill)
        elif isinstance(st, AlignDir):
            _check_expr(st.align)
            _check_expr(st.fill)
        elif isinstance(st, EquDir):
            _check_expr(st.expr)
    return pinned


def _v3_patch_kind(op_a: Operand, op_b: Operand) -> int | None:
    """Return patch kind (0=reg32, 1=imm_int, 2=bare_sym_mem, 3=imm_sym) if ops differ cleanly."""
    if _reg32_id(op_a) is not None and _reg32_id(op_b) is not None:
        return 0
    if _imm_int_val(op_a) is not None and _imm_int_val(op_b) is not None:
        return 1
    if _is_bare_sym_mem(op_a) is not None and _is_bare_sym_mem(op_b) is not None:
        return 2
    if (
        isinstance(op_a, ImmOp) and _split_sym_addend(op_a.expr) is not None
        and isinstance(op_b, ImmOp) and _split_sym_addend(op_b.expr) is not None
    ):
        return 3
    return None


def _v3_enc_mem(
    enc: ArithEncoder,
    cb: _V3ContextBank,
    op: MemOp,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
) -> None:
    enc.cat = _PROF_MEM_STACK
    if cb.is_v4:
        if op.base in REG32_TO_ID:
            cb.last_base_reg = REG32_TO_ID[op.base]
        if op.index in REG32_TO_ID:
            cb.last_idx_reg = REG32_TO_ID[op.index]
        mru = cb.mem_mru
        if mru:
            try:
                pos = mru.index(op)
            except ValueError:
                pos = -1
            if pos >= 0:
                cb.bit_mem_mru.encode(enc, 1)
                if len(mru) == 1:
                    pass
                elif len(mru) < 6:
                    enc.encode_uniform(pos, len(mru))
                else:
                    cb.mem_mru_idx.encode(enc, pos)
                mru.pop(pos)
                mru.insert(0, op)
                return
            cb.bit_mem_mru.encode(enc, 0)
        mru.insert(0, op)
        if len(mru) > 6:
            mru.pop()
    prev_sint = cb.sint_imm
    cb.sint_imm = cb.sint_disp
    try:
        _enc_mem_v2(enc, cb, op, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
    finally:
        cb.sint_imm = prev_sint


def _v3_dec_mem(
    dec: ArithDecoder,
    cb: _V3ContextBank,
    data_locals: list[str],
    preserved_syms: list[str],
    local_prefix: str,
) -> MemOp:
    if cb.is_v4:
        mru = cb.mem_mru
        if mru and cb.bit_mem_mru.decode(dec):
            if len(mru) == 1:
                pos = 0
            elif len(mru) < 6:
                pos = dec.decode_uniform(len(mru))
            else:
                pos = cb.mem_mru_idx.decode(dec)
            op = mru.pop(pos)
            mru.insert(0, op)
            if op.base in REG32_TO_ID:
                cb.last_base_reg = REG32_TO_ID[op.base]
            if op.index in REG32_TO_ID:
                cb.last_idx_reg = REG32_TO_ID[op.index]
            return op
    prev_sint = cb.sint_imm
    cb.sint_imm = cb.sint_disp
    try:
        op = _dec_mem_v2(dec, cb, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
    finally:
        cb.sint_imm = prev_sint
    if cb.is_v4:
        mru = cb.mem_mru
        if op.base in REG32_TO_ID:
            cb.last_base_reg = REG32_TO_ID[op.base]
        if op.index in REG32_TO_ID:
            cb.last_idx_reg = REG32_TO_ID[op.index]
        mru.insert(0, op)
        if len(mru) > 6:
            mru.pop()
    return op


def encode_v3_range(
    prog: Program,
    *,
    tracker: list[float] | None = None,
    v4: bool = False,
) -> tuple[bytes, int]:
    """Encode canonicalized `Program` IR into `X86C v3` (or `v4`) bit-level range-coded bytes.

    - `v3` uses a 2-bit leading tag `10` (`0x80..0xBF` on Byte 0).
    - `v4` uses a 3-bit leading tag `111` (`0xE0..0xFF` on Byte 0).
    Both are zero-extra-header-byte and completely disjoint from `range-v2` (`0x00..0x7F`),
    `v1` (`0xC8..0xCF`), `v2` (`0xD0..0xD7`), and `HEADER_MAGIC_V3` (`0xD8..0xDF`).
    """
    enc = ArithEncoder(leading_bits=(1, 1, 1) if v4 else (1, 0), tracker=tracker)
    enc.cat = _PROF_HEADER
    cb = _V3ContextBank(is_v4=v4)

    meta, secs, other = _split_program_sections(prog)
    _defs, preserved_set, _refs = _collect_all_refs_and_defs(prog)
    local_prefix = _detect_local_prefix(preserved_set)
    preserved_syms = sorted(preserved_set)

    text_stmts = secs[".text"]
    is_std_main = (
        len(meta) == 1
        and isinstance(meta[0], GlobalDir)
        and meta[0].symbol == "main"
        and meta[0].directive == ".globl"
        and len(text_stmts) > 0
        and isinstance(text_stmts[0], LabelDef)
        and text_stmts[0].name == "main"
    )
    has_globl_main = (not is_std_main) and any(
        isinstance(m, GlobalDir) and m.symbol == "main" and m.directive == ".globl"
        for m in meta
    )
    hdr_main = 0 if is_std_main else (1 if has_globl_main else 2)
    omit_main_sym = hdr_main in (0, 1)
    extra_preserved = [s for s in preserved_syms if not (omit_main_sym and s == "main")]
    n_ext = len(extra_preserved)

    # X86C v4: "Tiny Direct" mode skips hdr_main, local_prefix, n_ext_syms, sec_mask & has_text/other!
    is_tiny = (
        v4
        and is_std_main
        and local_prefix == "L"
        and n_ext == 0
        and not secs[".rodata"]
        and not secs[".data"]
        and not secs[".bss"]
        and not other
        and len(text_stmts) <= 13
    )
    if v4:
        cb.bit_is_tiny.encode(enc, 1 if is_tiny else 0)

    if is_tiny:
        _init_pres_sym_models(cb, preserved_syms)  # type: ignore[arg-type]
    else:
        cb.hdr_main.encode(enc, hdr_main)

        pfx_idx = ("L", "_L", "L_", "__L").index(local_prefix)
        if pfx_idx == 0:
            enc.encode_freq(0, 63, 64)
        else:
            enc.encode_freq(63, 64, 64)
            enc.encode_uniform(pfx_idx - 1, 3)

        if n_ext < 5:
            cb.n_ext_syms.encode(enc, n_ext)
        else:
            cb.n_ext_syms.encode(enc, 5)
            _enc_sint(enc, cb.sint_data, cb, n_ext - 5, use_mru=False)  # type: ignore[arg-type]
        used_libc_mask = 1 if omit_main_sym else 0
        for s in extra_preserved:
            used_libc_mask = _enc_preserved_name(enc, cb, s, used_libc_mask)  # type: ignore[arg-type]

        _init_pres_sym_models(cb, preserved_syms)  # type: ignore[arg-type]

        if hdr_main != 0:
            rem_meta = (
                [m for m in meta if not (isinstance(m, GlobalDir) and m.symbol == "main" and m.directive == ".globl")]
                if hdr_main == 1
                else meta
            )
            _enc_sint(enc, cb.sint_data, cb, len(rem_meta), use_mru=False)  # type: ignore[arg-type]
            for m in rem_meta:
                if isinstance(m, GlobalDir):
                    enc.encode_freq(0, 7, 8)
                    enc.encode_uniform(preserved_syms.index(m.symbol), len(preserved_syms))
                    if m.directive == ".globl":
                        enc.encode_freq(0, 31, 32)
                    else:
                        enc.encode_freq(31, 32, 32)
                        _enc_id_str(enc, cb, m.directive)  # type: ignore[arg-type]
                elif isinstance(m, VisibilityDir):
                    enc.encode_freq(7, 8, 8)
                    vid = VISIBILITY_TO_ID.get(m.directive)
                    if vid is not None:
                        cb.vis_dir.encode(enc, vid)
                    else:
                        cb.vis_dir.encode(enc, len(VISIBILITY_DIRECTIVES))
                        _enc_id_str(enc, cb, m.directive)  # type: ignore[arg-type]
                    _enc_sint(enc, cb.sint_data, cb, len(m.args), use_mru=False)  # type: ignore[arg-type]
                    for a in m.args:
                        enc.encode_uniform(preserved_syms.index(a), len(preserved_syms))

        smask = (4 if secs[".rodata"] else 0) | (2 if secs[".data"] else 0) | (1 if secs[".bss"] else 0)
        cb.sec_mask.encode(enc, smask)
        cb.bit_has_text.encode(enc, 1 if secs[".text"] else 0)
        cb.bit_has_other.encode(enc, 1 if other else 0)

    data_locals: list[str] = []
    next_local_id = [0]
    str_history = bytearray()
    for idx, sname in enumerate((".rodata", ".data", ".bss")):
        if secs[sname]:
            _v3_enc_non_text_section(
                enc, cb, idx, secs[sname],
                data_locals, preserved_syms, preserved_set, local_prefix, next_local_id, str_history,
            )

    if len(data_locals) > 1:
        cb.data_sym_model = AdaptiveModel(len(data_locals), step=5)

    idioms_fused = 0
    if text_stmts:
        # Pillar 1: Strip pure intra-.text branch-target local labels!
        addr_taken_lbls = _v3_collect_addr_taken_text_labels(prog, text_stmts)
        pinned_lbls = preserved_set | addr_taken_lbls

        items: list[Statement] = []
        lbl_to_item_idx: dict[str, int] = {}
        for st in text_stmts:
            if isinstance(st, LabelDef):
                lbl_to_item_idx[st.name] = len(items)
                if st.name in pinned_lbls:
                    items.append(st)
            else:
                items.append(st)

        i = 1 if is_std_main else 0
        n = len(items)
        prev_ctx = _V3_CTX_START

        def _item_target(op: Operand) -> int | None:
            if isinstance(op, LabelTargetOp) and isinstance(op.expr, SymRef):
                return lbl_to_item_idx.get(op.expr.name)
            return None

        def _emit_hot(op_id: int, next_ctx: int | None = None) -> int:
            nonlocal prev_ctx
            enc.cat = _PROF_TEXT_OPS
            used_ctx = prev_ctx
            cb.op_model.encode(enc, prev_ctx, op_id)
            prev_ctx = _V3_HOT_TO_CTX[op_id] if next_ctx is None else next_ctx
            return used_ctx

        def _emit_ext(ext_id: int, next_ctx: int = _V3_CTX_EXT) -> None:
            nonlocal prev_ctx
            enc.cat = _PROF_TEXT_OPS
            cb.op_model.encode(enc, prev_ctx, V3_ESC_EXT)
            cb.ext_op.encode(enc, ext_id)
            prev_ctx = next_ctx

        def _add_esp_words(st: Statement) -> int | None:
            if _is_plain(st, "addl", 2) and isinstance(st, Instruction):
                iv = _imm_int_val(st.operands[0])
                if iv is not None and iv > 0 and (iv % 4 == 0) and _reg32_id(st.operands[1]) == 4:
                    return iv // 4
            return None

        def _find_exact_lz(pos: int, min_len: int) -> tuple[int, int]:
            if pos < min_len or n - pos < min_len or not isinstance(items[pos], Instruction):
                return (0, 0)
            best_l = 0
            best_d0 = 0
            max_m = min(17, n - pos)
            first = items[pos]
            lo_j = max(0, pos - max_m - 63)
            for j in range(pos - min_len, lo_j - 1, -1):
                if items[j] != first:
                    continue
                ml = 1
                lim = min(max_m, pos - j)
                while ml < lim and isinstance(items[j + ml], Instruction) and items[j + ml] == items[pos + ml]:
                    ml += 1
                if ml >= min_len:
                    d0 = (pos - ml) - j
                    if d0 < 64 and (ml > best_l or (ml == best_l and d0 < best_d0)):
                        best_l = ml
                        best_d0 = d0
            return (best_l, best_d0)

        def _find_tmpl_lz(pos: int, min_len: int) -> tuple[int, int, int, int, int, int] | None:
            """Find best 1-patch template match (mlen, d0, flat_pos, tot_ops, pk, po)."""
            if pos < min_len or n - pos < min_len or not isinstance(items[pos], Instruction):
                return None
            max_m = min(6, n - pos)
            best: tuple[int, int, int, int, int, int] | None = None
            lo_j = max(0, pos - max_m - 63)
            for j in range(pos - min_len, lo_j - 1, -1):
                s_j0 = items[j]
                s_p0 = items[pos]
                if (
                    not isinstance(s_j0, Instruction)
                    or not isinstance(s_p0, Instruction)
                    or s_j0.mnemonic != s_p0.mnemonic
                    or s_j0.prefixes != s_p0.prefixes
                    or len(s_j0.operands) != len(s_p0.operands)
                ):
                    continue
                lim = min(max_m, pos - j)
                diff_cnt = 0
                diff_k = -1
                diff_o = -1
                diff_flat = -1
                tot_ops = 0
                for ml in range(lim):
                    sj = items[j + ml]
                    sp = items[pos + ml]
                    if (
                        not isinstance(sj, Instruction)
                        or not isinstance(sp, Instruction)
                        or sj.mnemonic != sp.mnemonic
                        or sj.prefixes != sp.prefixes
                        or len(sj.operands) != len(sp.operands)
                    ):
                        break
                    ok_row = True
                    for oi, (oa, ob) in enumerate(zip(sj.operands, sp.operands)):
                        if oa != ob:
                            if diff_cnt > 0 or _v3_patch_kind(oa, ob) is None:
                                ok_row = False
                                break
                            diff_cnt = 1
                            diff_k = ml
                            diff_o = oi
                            diff_flat = tot_ops + oi
                    if not ok_row:
                        break
                    tot_ops += len(sj.operands)
                    cur_len = ml + 1
                    if cur_len >= min_len and diff_cnt == 1 and (cur_len >= 3 or tot_ops >= 4):
                        d0 = (pos - cur_len) - j
                        if d0 < 64:
                            if best is None or cur_len > best[0] or (cur_len == best[0] and d0 < best[1]):
                                best = (cur_len, d0, diff_flat, tot_ops, diff_k, diff_o)
            return best

        def _emit_exact_lz(mlen: int, d0: int, pos: int) -> None:
            _emit_ext(V3X_INSN_LZ, _V3_CTX_EXT)
            enc.cat = _PROF_TEXT_OPS
            cb.insn_lz_len.encode(enc, mlen - 2)
            max_d0 = min(pos - mlen + 1, 64)
            if max_d0 <= 16:
                enc.encode_uniform(d0, max_d0)
            elif d0 < 16:
                cb.bit_insn_lz_near.encode(enc, 1)
                enc.encode_uniform(d0, 16)
            else:
                cb.bit_insn_lz_near.encode(enc, 0)
                enc.encode_uniform(d0 - 16, max_d0 - 16)
            _v3_replay_stack_ops(cb, [st for st in items[pos : pos + mlen] if isinstance(st, Instruction)])

        def _emit_tmpl_lz(match: tuple[int, int, int, int, int, int], pos: int) -> None:
            mlen, d0, flat_pos, tot_ops, pk, po = match
            _emit_ext(V3X_INSN_TMPL_LZ, _V3_CTX_EXT)
            enc.cat = _PROF_TEXT_OPS
            cb.tmpl_lz_len.encode(enc, mlen - 2)
            max_d0 = min(pos - mlen + 1, 64)
            if max_d0 <= 16:
                enc.encode_uniform(d0, max_d0)
            elif d0 < 16:
                cb.bit_insn_lz_near.encode(enc, 1)
                enc.encode_uniform(d0, 16)
            else:
                cb.bit_insn_lz_near.encode(enc, 0)
                enc.encode_uniform(d0 - 16, max_d0 - 16)
            enc.encode_uniform(flat_pos, tot_ops)
            src_start = (pos - mlen) - d0
            src_st = items[src_start + pk]
            dst_st = items[pos + pk]
            assert isinstance(src_st, Instruction) and isinstance(dst_st, Instruction)
            oa = src_st.operands[po]
            ob = dst_st.operands[po]
            pkind = _v3_patch_kind(oa, ob)
            if pkind == 0:
                enc.cat = _PROF_REGS
                ra, rb = _reg32_id(oa), _reg32_id(ob)
                assert ra is not None and rb is not None
                cb.reg32_dst.encode_excl(enc, rb, 1 << ra)
            elif pkind == 1:
                enc.cat = _PROF_IMMS
                iv = _imm_int_val(ob)
                assert iv is not None
                _enc_sint(enc, cb.sint_mov, cb, iv)  # type: ignore[arg-type]
            elif pkind == 2:
                enc.cat = _PROF_SYMS_BRANCH
                bsm = _is_bare_sym_mem(ob)
                assert bsm is not None
                _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
            else:
                enc.cat = _PROF_SYMS_BRANCH
                assert isinstance(ob, ImmOp)
                sa = _split_sym_addend(ob.expr)
                assert sa is not None
                _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
            _v3_replay_stack_ops(cb, [st for st in items[pos : pos + mlen] if isinstance(st, Instruction)])

        while i < n:
            st = items[i]
            rem = n - i

            # ---- Long (3+ insn) exact LZ77 backreference ----
            if rem >= 3 and i >= 3:
                lz_l, lz_d0 = _find_exact_lz(i, 3)
                if lz_l >= 3:
                    _emit_exact_lz(lz_l, lz_d0, i)
                    idioms_fused += 1
                    i += lz_l
                    continue

            # ---- Long (3+ insn) 1-patch Template LZ77 ----
            if rem >= 3 and i >= 3:
                tm = _find_tmpl_lz(i, 3)
                if tm is not None:
                    _emit_tmpl_lz(tm, i)
                    idioms_fused += 1
                    i += tm[0]
                    continue

            # ---- X86C v4: Multi-arg CDECL call-block fusion (N pushl + call + addl $(4*N), %esp) ----
            if v4 and _is_plain(st, "pushl", 1):
                k = 0
                while k < 8 and i + k < n and _is_plain(items[i + k], "pushl", 1):
                    pk_op = items[i + k].operands[0]  # type: ignore[union-attr]
                    if (
                        _reg32_id(pk_op) is not None
                        or (isinstance(pk_op, ImmOp) and (_split_sym_addend(pk_op.expr) is not None or _imm_int_val(pk_op) is not None))
                        or _is_bare_sym_mem(pk_op) is not None
                        or _ebp_slot(pk_op) is not None
                        or isinstance(pk_op, MemOp)
                    ):
                        k += 1
                    else:
                        break
                if (
                    k >= 2
                    and i + k + 1 < n
                    and _is_plain(items[i + k], "call", 1)
                    and _add_esp_words(items[i + k + 1]) == k
                ):
                    call_op = items[i + k].operands[0]  # type: ignore[union-attr]
                    if (
                        isinstance(call_op, LabelTargetOp)
                        and isinstance(call_op.expr, SymRef)
                        and call_op.expr.name in preserved_syms
                    ):
                        _emit_hot(V4_HOT_CALL_N_ARGS, _V3_CTX_CALL_CLEAN)
                        cb.call_n_args.encode(enc, k - 2)
                        for p_off in range(k):
                            p_op = items[i + p_off].operands[0]  # type: ignore[union-attr]
                            enc.cat = _PROF_TEXT_OPS
                            pr0 = _reg32_id(p_op)
                            if pr0 is not None:
                                cb.push_form.encode(enc, 0)
                                _v3_enc_reg32_push(enc, cb, pr0)
                                cb.push_stack.append(pr0)
                            elif isinstance(p_op, ImmOp) and _split_sym_addend(p_op.expr) is not None:
                                sa = _split_sym_addend(p_op.expr)
                                assert sa is not None
                                cb.push_form.encode(enc, 1)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                cb.push_stack.append(None)
                            elif _is_bare_sym_mem(p_op) is not None:
                                bsm = _is_bare_sym_mem(p_op)
                                assert bsm is not None
                                cb.push_form.encode(enc, 2)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                cb.push_stack.append(None)
                            elif isinstance(p_op, ImmOp) and _imm_int_val(p_op) is not None:
                                iv0 = _imm_int_val(p_op)
                                assert iv0 is not None
                                cb.push_form.encode(enc, 3)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                cb.push_stack.append(None)
                            elif _ebp_slot(p_op) is not None:
                                ebps = _ebp_slot(p_op)
                                assert ebps is not None
                                cb.push_form.encode(enc, 4)
                                enc.cat = _PROF_MEM_STACK
                                _enc_stack_w(enc, cb, ebps)  # type: ignore[arg-type]
                                cb.push_stack.append(None)
                            else:
                                assert isinstance(p_op, MemOp)
                                cb.push_form.encode(enc, 5)
                                _v3_enc_mem(enc, cb, p_op, data_locals, preserved_syms, local_prefix)
                                cb.push_stack.append(None)
                        enc.cat = _PROF_SYMS_BRANCH
                        _enc_pres_sym_idx(enc, cb, preserved_syms.index(call_op.expr.name), len(preserved_syms), True)  # type: ignore[arg-type]
                        cb.last_reg32 = 0
                        _v3_stack_adj_esp(cb, k)
                        idioms_fused += 1
                        i += k + 2
                        continue

            # ---- Multi-instruction macro-op idioms ----
            if rem >= 4:
                s1, s2, s3 = items[i + 1], items[i + 2], items[i + 3]
                if (
                    _is_plain(st, "popl", 1) and _reg32_id(st.operands[0]) == 7
                    and _is_plain(s1, "popl", 1) and _reg32_id(s1.operands[0]) == 6
                    and _is_plain(s2, "popl", 1) and _reg32_id(s2.operands[0]) == 3
                    and _is_plain(s3, "ret", 0)
                ):
                    _emit_ext(V3X_M_CALLEE_RET, _V3_CTX_RET)
                    cb.push_stack.clear()
                    idioms_fused += 1
                    i += 4
                    continue

            if rem >= 3:
                s1, s2 = items[i + 1], items[i + 2]
                if (
                    _is_plain(st, "pushl", 1) and _reg32_id(st.operands[0]) == 3
                    and _is_plain(s1, "pushl", 1) and _reg32_id(s1.operands[0]) == 6
                    and _is_plain(s2, "pushl", 1) and _reg32_id(s2.operands[0]) == 7
                ):
                    _emit_ext(V3X_M_PROLOGUE_CALLEE, _V3_CTX_ALU)
                    cb.push_stack.extend((3, 6, 7))
                    idioms_fused += 1
                    i += 3
                    continue
                if (
                    _is_plain(st, "xorl", 2) and _reg32_id(st.operands[0]) == 0 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s1, "leave", 0)
                    and _is_plain(s2, "ret", 0)
                ):
                    _emit_hot(V3_M_ZERO_EAX_LEAVE_RET)
                    cb.push_stack.clear()
                    idioms_fused += 1
                    i += 3
                    continue
                if (
                    _is_plain(st, "movl", 2) and _imm_int_val(st.operands[0]) == 1 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s2, "int", 1) and _imm_int_val(s2.operands[0]) == 0x80
                ):
                    if _is_plain(s1, "xorl", 2) and _reg32_id(s1.operands[0]) == 3 and _reg32_id(s1.operands[1]) == 3:
                        _emit_hot(V3_M_EXIT0)
                        cb.push_stack.clear()
                        idioms_fused += 1
                        i += 3
                        continue
                    if _is_plain(s1, "movl", 2) and _imm_int_val(s1.operands[0]) == 0 and _reg32_id(s1.operands[1]) == 3:
                        _emit_hot(V3_M_EXIT_IMM0)
                        cb.push_stack.clear()
                        idioms_fused += 1
                        i += 3
                        continue

            if rem >= 2:
                s1 = items[i + 1]
                # pushl $sym; call fn [; addl $(w*4), %esp]
                if (
                    _is_plain(st, "pushl", 1) and isinstance(st, Instruction)
                    and isinstance(st.operands[0], ImmOp)
                    and _split_sym_addend(st.operands[0].expr) is not None
                    and _is_plain(s1, "call", 1) and isinstance(s1, Instruction)
                    and isinstance(s1.operands[0], LabelTargetOp) and isinstance(s1.operands[0].expr, SymRef)
                ):
                    cname = s1.operands[0].expr.name
                    if cname in preserved_syms or cname in lbl_to_item_idx:
                        w_opt = _add_esp_words(items[i + 2]) if rem >= 3 else None
                        w = w_opt if w_opt is not None else 0
                        consumed = 3 if w > 0 else 2
                        sa = _split_sym_addend(st.operands[0].expr)
                        assert sa is not None
                        _emit_hot(V3_M_PUSH_CALL_CLEANUP)
                        enc.cat = _PROF_SYMS_BRANCH
                        _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                        if cname in preserved_syms:
                            cb.call_form.encode_excl(enc, 0, 4)
                            _enc_pres_sym_idx(enc, cb, preserved_syms.index(cname), len(preserved_syms), is_call=True)  # type: ignore[arg-type]
                        else:
                            cb.call_form.encode_excl(enc, 1, 4)
                            _v3_enc_branch_target(enc, cb, lbl_to_item_idx[cname], i + 2, _BR_KIND_CALL)
                        enc.cat = _PROF_MEM_STACK
                        _enc_stack_w(enc, cb, w, _STACK_NEG_MASK)  # type: ignore[arg-type]
                        cb.push_stack.append(None)
                        _v3_stack_adj_esp(cb, w)
                        cb.last_reg32 = 0  # cdecl return value in %eax!
                        idioms_fused += 1
                        i += consumed
                        continue
                if (
                    _is_plain(st, "pushl", 1) and _reg32_id(st.operands[0]) == 5
                    and _is_plain(s1, "movl", 2) and _reg32_id(s1.operands[0]) == 4 and _reg32_id(s1.operands[1]) == 5
                ):
                    _emit_hot(V3_M_PROLOGUE_FRAME)
                    cb.push_stack.append(5)
                    idioms_fused += 1
                    i += 2
                    continue
                if _is_plain(st, "leave", 0) and _is_plain(s1, "ret", 0):
                    _emit_hot(V3_M_LEAVE_RET)
                    cb.push_stack.clear()
                    idioms_fused += 1
                    i += 2
                    continue
                if (
                    _is_plain(st, "xorl", 2) and _reg32_id(st.operands[0]) == 0 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s1, "ret", 0)
                ):
                    _emit_hot(V3_M_ZERO_EAX_RET)
                    cb.push_stack.clear()
                    idioms_fused += 1
                    i += 2
                    continue
                if (
                    _is_plain(st, "movl", 2) and _imm_int_val(st.operands[0]) == 4 and _reg32_id(st.operands[1]) == 0
                    and _is_plain(s1, "movl", 2) and _imm_int_val(s1.operands[0]) == 1 and _reg32_id(s1.operands[1]) == 3
                ):
                    _emit_ext(V3X_M_WRITE_STDOUT, _V3_CTX_MOV)
                    cb.last_reg32 = 3
                    idioms_fused += 1
                    i += 2
                    continue
                if _is_plain(st, "call", 1) and isinstance(st, Instruction):
                    w = _add_esp_words(s1)
                    if w is not None and isinstance(st.operands[0], LabelTargetOp) and isinstance(st.operands[0].expr, SymRef):
                        cname = st.operands[0].expr.name
                        if cname in preserved_syms or cname in lbl_to_item_idx:
                            _emit_hot(V3_M_CALL_CLEANUP)
                            enc.cat = _PROF_SYMS_BRANCH
                            if cname in preserved_syms:
                                cb.call_form.encode_excl(enc, 0, 4)
                                _enc_pres_sym_idx(enc, cb, preserved_syms.index(cname), len(preserved_syms), is_call=True)  # type: ignore[arg-type]
                            else:
                                cb.call_form.encode_excl(enc, 1, 4)
                                _v3_enc_branch_target(enc, cb, lbl_to_item_idx[cname], i + 2, _BR_KIND_CALL)
                            enc.cat = _PROF_MEM_STACK
                            _enc_stack_w(enc, cb, w, _STACK_NONPOS_MASK)  # type: ignore[arg-type]
                            _v3_stack_adj_esp(cb, w)
                            cb.last_reg32 = 0
                            idioms_fused += 1
                            i += 2
                            continue
                if (
                    isinstance(s1, Instruction)
                    and not s1.prefixes
                    and s1.mnemonic in CANON_JCC_TO_CC4
                    and len(s1.operands) == 1
                ):
                    tgt_idx = _item_target(s1.operands[0])
                    if tgt_idx is not None:
                        if (
                            _is_plain(st, "testl", 2) and isinstance(st, Instruction)
                            and _reg32_id(st.operands[0]) is not None
                            and _reg32_id(st.operands[0]) == _reg32_id(st.operands[1])
                        ):
                            _emit_hot(V3_M_TEST_SELF_JCC)
                            enc.cat = _PROF_REGS
                            r = _reg32_id(st.operands[0])
                            assert r is not None
                            _enc_reg32_mru(enc, cb, r, is_dst=False)  # type: ignore[arg-type]
                            enc.cat = _PROF_TEXT_OPS
                            cb.cc4.encode(enc, _CC_CTX_ZERO, CANON_JCC_TO_CC4[s1.mnemonic])
                            _v3_enc_branch_target(enc, cb, tgt_idx, i + 2)
                            idioms_fused += 1
                            i += 2
                            continue
                        if (
                            _is_plain(st, "decl", 1) and isinstance(st, Instruction)
                            and _reg32_id(st.operands[0]) is not None
                            and s1.mnemonic == "jne"
                        ):
                            _emit_hot(V3_M_DEC_JNE)
                            enc.cat = _PROF_REGS
                            r = _reg32_id(st.operands[0])
                            assert r is not None
                            cb.reg32_cnt.encode(enc, r)
                            cb.last_reg32 = r
                            _v3_enc_branch_target(enc, cb, tgt_idx, i + 2, _BR_KIND_LOOP)
                            idioms_fused += 1
                            i += 2
                            continue
                        if _is_plain(st, "cmpl", 2) and isinstance(st, Instruction):
                            c0, c1 = st.operands
                            cr0, cr1 = _reg32_id(c0), _reg32_id(c1)
                            civ0 = _imm_int_val(c0)
                            bsm0, bsm1 = _is_bare_sym_mem(c0), _is_bare_sym_mem(c1)
                            _emit_hot(V3_M_CMP_JCC)
                            if civ0 is not None and cr1 is not None:
                                enc.cat = _PROF_TEXT_OPS
                                cb.cmp_jcc_form.encode(enc, 0)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, cr1, is_dst=False)  # type: ignore[arg-type]
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_cmp, cb, civ0)  # type: ignore[arg-type]
                                c_ctx = _CC_CTX_ZERO if civ0 == 0 else _CC_CTX_IMM
                            elif cr0 is not None and cr1 is not None:
                                enc.cat = _PROF_TEXT_OPS
                                cb.cmp_jcc_form.encode(enc, 1)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, cr0, is_dst=False)  # type: ignore[arg-type]
                                _enc_reg32_mru(enc, cb, cr1, is_dst=False)  # type: ignore[arg-type]
                                c_ctx = _CC_CTX_REGMEM
                            elif civ0 is not None and bsm1 is not None:
                                enc.cat = _PROF_TEXT_OPS
                                cb.cmp_jcc_form.encode(enc, 2)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_cmp, cb, civ0)  # type: ignore[arg-type]
                                c_ctx = _CC_CTX_ZERO if civ0 == 0 else _CC_CTX_IMM
                            elif bsm0 is not None and cr1 is not None:
                                enc.cat = _PROF_TEXT_OPS
                                cb.cmp_jcc_form.encode(enc, 3)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm0[0], bsm0[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, cr1, is_dst=False)  # type: ignore[arg-type]
                                c_ctx = _CC_CTX_REGMEM
                            else:
                                enc.cat = _PROF_TEXT_OPS
                                cb.cmp_jcc_form.encode(enc, 4)
                                enc.cat = _PROF_MEM_STACK
                                _enc_gen_op(enc, cb, c0, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                                _enc_gen_op(enc, cb, c1, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                                c_ctx = _CC_CTX_ZERO if civ0 == 0 else (_CC_CTX_IMM if civ0 is not None else _CC_CTX_REGMEM)
                            enc.cat = _PROF_TEXT_OPS
                            cb.cc4.encode(enc, c_ctx, CANON_JCC_TO_CC4[s1.mnemonic])
                            _v3_enc_branch_target(enc, cb, tgt_idx, i + 2)
                            idioms_fused += 1
                            i += 2
                            continue

            # ---- 2-insn Exact LZ77 & 1-patch Template LZ77 (after 1-op macros!) ----
            if rem >= 2 and i >= 2:
                lz_l, lz_d0 = _find_exact_lz(i, 2)
                if lz_l >= 2:
                    _emit_exact_lz(lz_l, lz_d0, i)
                    idioms_fused += 1
                    i += lz_l
                    continue
                tm = _find_tmpl_lz(i, 2)
                if tm is not None:
                    _emit_tmpl_lz(tm, i)
                    idioms_fused += 1
                    i += tm[0]
                    continue

            # ---- Pinned Labels & Align ----
            if isinstance(st, LabelDef):
                cb.push_stack.clear()
                expected_local = f"{local_prefix}{next_local_id[0]}"
                if st.name == expected_local and st.name not in preserved_set:
                    _emit_ext(V3X_PINNED_LOCAL, _V3_CTX_LABEL)
                    next_local_id[0] += 1
                else:
                    _emit_ext(V3X_NAMED_LABEL, _V3_CTX_LABEL)
                    enc.cat = _PROF_SYMS_BRANCH
                    if st.name in preserved_syms:
                        enc.encode_freq(0, 31, 32)
                        enc.encode_uniform(preserved_syms.index(st.name), len(preserved_syms))
                    else:
                        enc.encode_freq(31, 32, 32)
                        _enc_id_str(enc, cb, st.name)  # type: ignore[arg-type]
                i += 1
                continue

            if isinstance(st, AlignDir):
                _emit_ext(V3X_ALIGN, _V3_CTX_EXT)
                enc.cat = _PROF_MEM_STACK
                aid = 0 if st.directive == ".balign" else (1 if st.directive == ".align" else 2)
                cb.align_dir.encode(enc, aid)
                _enc_expr_v2(enc, cb, st.align, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                cb.bit_has_fill.encode(enc, 1 if st.fill is not None else 0)
                if st.fill is not None:
                    _enc_expr_v2(enc, cb, st.fill, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                i += 1
                continue

            # ---- Single Typed Instructions ----
            if isinstance(st, Instruction):
                mn = st.mnemonic
                ops = st.operands
                nops = len(ops)

                if not st.prefixes and mn == "ret" and nops == 0:
                    _emit_hot(V3_RET)
                    cb.push_stack.clear()
                    i += 1
                    continue

                if nops == 0 and mn in V2_ZERO_OP_TO_ID and (
                    not st.prefixes or (len(st.prefixes) == 1 and st.prefixes[0] in ("rep", "repe", "repne"))
                ):
                    _emit_ext(V3X_ZERO_OP, _V3_CTX_RET if mn == "ret" else _V3_CTX_EXT)
                    enc.cat = _PROF_TEXT_OPS
                    cb.zero_op.encode(enc, V2_ZERO_OP_TO_ID[mn])
                    pfx_code = 0 if not st.prefixes else (1 if st.prefixes[0] == "rep" else (2 if st.prefixes[0] == "repe" else 3))
                    cb.rep_pfx.encode(enc, pfx_code)
                    if mn in ("cltd", "cwtl", "cbtw"):
                        cb.last_reg32 = 0
                    elif mn in ("leave", "ret"):
                        cb.push_stack.clear()
                    i += 1
                    continue

                if not st.prefixes:
                    if mn == "int" and nops == 1 and _imm_int_val(ops[0]) == 0x80:
                        _emit_ext(V3X_ZERO_OP, _V3_CTX_EXT)
                        enc.cat = _PROF_TEXT_OPS
                        cb.zero_op.encode(enc, V2_ZERO_OP_TO_ID["int80"])
                        cb.rep_pfx.encode(enc, 0)
                        cb.last_reg32 = 0
                        i += 1
                        continue

                    if mn == "xorl" and nops == 2:
                        r0, r1 = _reg32_id(ops[0]), _reg32_id(ops[1])
                        if r0 is not None and r0 == r1:
                            _emit_hot(V3_M_ZERO_REG)
                            enc.cat = _PROF_REGS
                            cb.reg32_zero.encode(enc, r0)
                            cb.last_reg32 = r0
                            idioms_fused += 1
                            i += 1
                            continue

                    if mn == "movl" and nops == 2:
                        op0, op1 = ops
                        r0, r1 = _reg32_id(op0), _reg32_id(op1)
                        iv0 = _imm_int_val(op0)
                        mgrp = _V3_CTX_TO_MOVL_GROUP[prev_ctx]
                        if r0 is not None and r1 is not None and r0 != r1:
                            _emit_hot(V3_MOVL)
                            cb.movl_form.encode(enc, mgrp, 0)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            _enc_reg32_mru(enc, cb, r1, is_dst=True, exclude_reg=r0)  # type: ignore[arg-type]
                            i += 1
                            continue
                        if r1 is not None:
                            if iv0 is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 1)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                i += 1
                                continue
                            bsm = _is_bare_sym_mem(op0)
                            if bsm is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 2)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op0, ImmOp):
                                sa = _split_sym_addend(op0.expr)
                                if sa is not None:
                                    _emit_hot(V3_MOVL)
                                    cb.movl_form.encode(enc, mgrp, 3)
                                    enc.cat = _PROF_REGS
                                    _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                                    enc.cat = _PROF_SYMS_BRANCH
                                    _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                    i += 1
                                    continue
                            ebps = _ebp_slot(op0)
                            if ebps is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 5)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                                enc.cat = _PROF_MEM_STACK
                                _enc_stack_w(enc, cb, ebps)  # type: ignore[arg-type]
                                i += 1
                                continue
                            esps = _esp_slot(op0)
                            if esps is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 7)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                                enc.cat = _PROF_MEM_STACK
                                _enc_stack_w(enc, cb, esps, _STACK_NEG_MASK)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op0, MemOp):
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 10)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                                _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        if r0 is not None:
                            bsm1 = _is_bare_sym_mem(op1)
                            if bsm1 is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 4)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                i += 1
                                continue
                            ebps1 = _ebp_slot(op1)
                            if ebps1 is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 6)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                                enc.cat = _PROF_MEM_STACK
                                _enc_stack_w(enc, cb, ebps1)  # type: ignore[arg-type]
                                i += 1
                                continue
                            esps1 = _esp_slot(op1)
                            if esps1 is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 8)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                                enc.cat = _PROF_MEM_STACK
                                _enc_stack_w(enc, cb, esps1, _STACK_NEG_MASK)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op1, MemOp):
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 11)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                                _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        if iv0 is not None:
                            bsm1 = _is_bare_sym_mem(op1)
                            if bsm1 is not None:
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 9)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op1, MemOp):
                                _emit_hot(V3_MOVL)
                                cb.movl_form.encode(enc, mgrp, 12)
                                _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                i += 1
                                continue

                    if mn == "pushl" and nops == 1:
                        op0 = ops[0]
                        r0 = _reg32_id(op0)
                        if r0 is not None:
                            _emit_hot(V3_PUSHL)
                            cb.push_form.encode(enc, 0)
                            _v3_enc_reg32_push(enc, cb, r0)
                            cb.push_stack.append(r0)
                            i += 1
                            continue
                        if isinstance(op0, ImmOp):
                            sa = _split_sym_addend(op0.expr)
                            if sa is not None:
                                _emit_hot(V3_PUSHL)
                                cb.push_form.encode(enc, 1)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, sa[0], sa[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                cb.push_stack.append(None)
                                i += 1
                                continue
                            iv0 = _imm_int_val(op0)
                            if iv0 is not None:
                                _emit_hot(V3_PUSHL)
                                cb.push_form.encode(enc, 3)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                cb.push_stack.append(None)
                                i += 1
                                continue
                        bsm = _is_bare_sym_mem(op0)
                        if bsm is not None:
                            _emit_hot(V3_PUSHL)
                            cb.push_form.encode(enc, 2)
                            enc.cat = _PROF_SYMS_BRANCH
                            _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                            cb.push_stack.append(None)
                            i += 1
                            continue
                        ebps = _ebp_slot(op0)
                        if ebps is not None:
                            _emit_hot(V3_PUSHL)
                            cb.push_form.encode(enc, 4)
                            enc.cat = _PROF_MEM_STACK
                            _enc_stack_w(enc, cb, ebps)  # type: ignore[arg-type]
                            cb.push_stack.append(None)
                            i += 1
                            continue
                        if isinstance(op0, MemOp):
                            _emit_hot(V3_PUSHL)
                            cb.push_form.encode(enc, 5)
                            _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            cb.push_stack.append(None)
                            i += 1
                            continue

                    if mn == "popl" and nops == 1:
                        op0 = ops[0]
                        r0 = _reg32_id(op0)
                        if r0 is not None:
                            _emit_hot(V3_POPL)
                            cb.pop_form.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            top = cb.push_stack.pop() if cb.push_stack else None
                            if top is not None:
                                if r0 == top:
                                    cb.bit_pop_lifo.encode(enc, 1)
                                else:
                                    cb.bit_pop_lifo.encode(enc, 0)
                                    cb.reg32_pop.encode_excl(enc, r0, 1 << top)
                            else:
                                cb.reg32_pop.encode(enc, r0)
                            cb.last_reg32 = r0
                            i += 1
                            continue
                        if isinstance(op0, MemOp):
                            _emit_hot(V3_POPL)
                            cb.pop_form.encode(enc, 1)
                            _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            if cb.push_stack:
                                cb.push_stack.pop()
                            i += 1
                            continue

                    if mn in ("addl", "subl") and nops == 2:
                        r1_sp = _reg32_id(ops[1])
                        iv0_sp = _imm_int_val(ops[0])
                        if r1_sp == 4 and iv0_sp is not None and iv0_sp > 0 and (iv0_sp % 4 == 0):
                            _emit_hot(V3_ADD_SP)
                            enc.cat = _PROF_MEM_STACK
                            w_sp = (iv0_sp // 4) if mn == "addl" else -(iv0_sp // 4)
                            _enc_stack_w(enc, cb, w_sp, 1)  # type: ignore[arg-type]
                            _v3_stack_adj_esp(cb, w_sp)
                            i += 1
                            continue

                    if mn in V2_ALU_TO_ID and nops == 2:
                        op0, op1 = ops
                        r0, r1 = _reg32_id(op0), _reg32_id(op1)
                        iv0 = _imm_int_val(op0)
                        alu_id = V2_ALU_TO_ID[mn]
                        is_cmp = mn == "cmpl"
                        nxt_c = _V3_CTX_CMP_TEST if is_cmp else _V3_CTX_ALU
                        s_mod = cb.sint_cmp if is_cmp else cb.sint_arith
                        if is_cmp:
                            cb.last_cmp_ctx = _CC_CTX_ZERO if iv0 == 0 else (_CC_CTX_IMM if iv0 is not None else _CC_CTX_REGMEM)
                        if iv0 is not None and r1 is not None:
                            _emit_hot(V3_ALU_L, nxt_c)
                            cb.alu_op.encode(enc, alu_id)
                            cb.alu_form.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r1, is_dst=(not is_cmp))  # type: ignore[arg-type]
                            if r1 == 4 and mn in ("addl", "subl") and (iv0 % 4 == 0):
                                enc.cat = _PROF_MEM_STACK
                                cb.bit_stack_align4.encode(enc, 1)
                                _enc_stack_w(enc, cb, iv0 // 4)  # type: ignore[arg-type]
                            else:
                                enc.cat = _PROF_IMMS
                                if r1 == 4 and mn in ("addl", "subl"):
                                    cb.bit_stack_align4.encode(enc, 0)
                                _enc_sint(enc, s_mod, cb, iv0)  # type: ignore[arg-type]
                            i += 1
                            continue
                        if r0 is not None and r1 is not None:
                            _emit_hot(V3_ALU_L, nxt_c)
                            cb.alu_op.encode(enc, alu_id)
                            cb.alu_form.encode(enc, 1)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            _enc_reg32_mru(enc, cb, r1, is_dst=(not is_cmp))  # type: ignore[arg-type]
                            i += 1
                            continue
                        if r1 is not None:
                            bsm = _is_bare_sym_mem(op0)
                            if bsm is not None:
                                _emit_hot(V3_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 2)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=(not is_cmp))  # type: ignore[arg-type]
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm[0], bsm[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                i += 1
                                continue
                            ebps = _ebp_slot(op0)
                            if ebps is not None:
                                _emit_hot(V3_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 4)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=(not is_cmp))  # type: ignore[arg-type]
                                enc.cat = _PROF_MEM_STACK
                                _enc_stack_w(enc, cb, ebps)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op0, MemOp):
                                _emit_hot(V3_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 5)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r1, is_dst=(not is_cmp))  # type: ignore[arg-type]
                                _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        if iv0 is not None:
                            bsm1 = _is_bare_sym_mem(op1)
                            if bsm1 is not None:
                                _emit_hot(V3_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 3)
                                enc.cat = _PROF_SYMS_BRANCH
                                _enc_sym_addend(enc, cb, bsm1[0], bsm1[1], data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, s_mod, cb, iv0)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op1, MemOp):
                                _emit_hot(V3_ALU_L, nxt_c)
                                cb.alu_op.encode(enc, alu_id)
                                cb.alu_form.encode(enc, 7)
                                _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, s_mod, cb, iv0)  # type: ignore[arg-type]
                                i += 1
                                continue
                        if r0 is not None and isinstance(op1, MemOp):
                            _emit_hot(V3_ALU_L, nxt_c)
                            cb.alu_op.encode(enc, alu_id)
                            cb.alu_form.encode(enc, 6)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn == "testl" and nops == 2:
                        r0, r1 = _reg32_id(ops[0]), _reg32_id(ops[1])
                        iv0 = _imm_int_val(ops[0])
                        if r0 is not None and r1 is not None:
                            _emit_ext(V3X_TESTL, _V3_CTX_CMP_TEST)
                            cb.test_form.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            _enc_reg32_mru(enc, cb, r1, is_dst=False)  # type: ignore[arg-type]
                            cb.last_cmp_ctx = _CC_CTX_ZERO
                            i += 1
                            continue
                        if iv0 is not None and r1 is not None:
                            _emit_ext(V3X_TESTL, _V3_CTX_CMP_TEST)
                            cb.test_form.encode(enc, 1)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r1, is_dst=False)  # type: ignore[arg-type]
                            enc.cat = _PROF_IMMS
                            _enc_sint(enc, cb.sint_arith, cb, iv0)  # type: ignore[arg-type]
                            cb.last_cmp_ctx = _CC_CTX_ZERO
                            i += 1
                            continue

                    if mn in V2_UNARY_TO_ID and nops == 1:
                        r0 = _reg32_id(ops[0])
                        if r0 is not None:
                            _emit_hot(V3_UNARY_L)
                            cb.unary_op.encode(enc, V2_UNARY_TO_ID[mn])
                            cb.unary_is_mem.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            cb.reg32_cnt.encode(enc, r0)
                            cb.last_reg32 = 0 if mn in ("mull", "divl", "idivl") else r0
                            i += 1
                            continue
                        if isinstance(ops[0], MemOp):
                            _emit_hot(V3_UNARY_L)
                            cb.unary_op.encode(enc, V2_UNARY_TO_ID[mn])
                            cb.unary_is_mem.encode(enc, 1)
                            _v3_enc_mem(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            if mn in ("mull", "divl", "idivl"):
                                cb.last_reg32 = 0
                            i += 1
                            continue

                    if mn == "imull":
                        if nops == 1 and _reg32_id(ops[0]) is not None:
                            _emit_ext(V3X_IMULL, _V3_CTX_ALU)
                            cb.imul_form.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, _reg32_id(ops[0]), is_dst=False)  # type: ignore[arg-type]
                            cb.last_reg32 = 0
                            i += 1
                            continue
                        if nops == 1 and isinstance(ops[0], MemOp):
                            _emit_ext(V3X_IMULL, _V3_CTX_ALU)
                            cb.imul_form.encode(enc, 1)
                            _v3_enc_mem(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            cb.last_reg32 = 0
                            i += 1
                            continue
                        if nops == 2 and _reg32_id(ops[1]) is not None:
                            if _reg32_id(ops[0]) is not None:
                                _emit_ext(V3X_IMULL, _V3_CTX_ALU)
                                cb.imul_form.encode(enc, 2)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[0]), is_dst=False)  # type: ignore[arg-type]
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=True)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(ops[0], MemOp):
                                _emit_ext(V3X_IMULL, _V3_CTX_ALU)
                                cb.imul_form.encode(enc, 3)
                                _v3_enc_mem(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=True)  # type: ignore[arg-type]
                                i += 1
                                continue
                        if nops == 3 and _imm_int_val(ops[0]) is not None and _reg32_id(ops[2]) is not None:
                            iv0 = _imm_int_val(ops[0])
                            assert iv0 is not None
                            if _reg32_id(ops[1]) is not None:
                                _emit_ext(V3X_IMULL, _V3_CTX_ALU)
                                cb.imul_form.encode(enc, 4)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_arith, cb, iv0)  # type: ignore[arg-type]
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=False)  # type: ignore[arg-type]
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[2]), is_dst=True)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(ops[1], MemOp):
                                _emit_ext(V3X_IMULL, _V3_CTX_ALU)
                                cb.imul_form.encode(enc, 5)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_arith, cb, iv0)  # type: ignore[arg-type]
                                _v3_enc_mem(enc, cb, ops[1], data_locals, preserved_syms, local_prefix)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, _reg32_id(ops[2]), is_dst=True)  # type: ignore[arg-type]
                                i += 1
                                continue

                    if mn in V2_SHIFT_TO_ID and nops == 2:
                        cnt_op, dst_op = ops
                        dst_r = _reg32_id(dst_op)
                        if dst_r is not None or isinstance(dst_op, MemOp):
                            civ = _imm_int_val(cnt_op)
                            is_cl = isinstance(cnt_op, RegOp) and cnt_op.name == "cl"
                            if civ is not None or is_cl:
                                _emit_ext(V3X_SHIFT_L, _V3_CTX_ALU)
                                cb.shift_op.encode(enc, V2_SHIFT_TO_ID[mn])
                                if civ == 1:
                                    cb.shift_cnt_form.encode(enc, 0)
                                elif is_cl:
                                    cb.shift_cnt_form.encode(enc, 1)
                                else:
                                    assert civ is not None
                                    cb.shift_cnt_form.encode(enc, 2)
                                    enc.cat = _PROF_IMMS
                                    scid = _V3_SHIFT_CNT_TO_ID.get(civ)
                                    if scid is not None:
                                        cb.shift_cnt_model.encode(enc, scid)
                                    else:
                                        cb.shift_cnt_model.encode(enc, len(_V3_SHIFT_CNTS))
                                        _enc_sint(enc, cb.sint_arith, cb, civ)  # type: ignore[arg-type]
                                enc.cat = _PROF_TEXT_OPS
                                if dst_r is not None:
                                    cb.shift_is_mem.encode(enc, 0)
                                    enc.cat = _PROF_REGS
                                    _enc_reg32_mru(enc, cb, dst_r, is_dst=True)  # type: ignore[arg-type]
                                else:
                                    assert isinstance(dst_op, MemOp)
                                    cb.shift_is_mem.encode(enc, 1)
                                    _v3_enc_mem(enc, cb, dst_op, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue

                    if mn in V2_BIT_TO_ID and nops == 2:
                        r0, r1 = _reg32_id(ops[0]), _reg32_id(ops[1])
                        iv0 = _imm_int_val(ops[0])
                        if r0 is not None and r1 is not None:
                            _emit_ext(V3X_BITOP_L, _V3_CTX_ALU)
                            cb.bit_op.encode(enc, V2_BIT_TO_ID[mn])
                            cb.bit_form.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                            i += 1
                            continue
                        if iv0 is not None and r1 is not None:
                            _emit_ext(V3X_BITOP_L, _V3_CTX_ALU)
                            cb.bit_op.encode(enc, V2_BIT_TO_ID[mn])
                            cb.bit_form.encode(enc, 1)
                            enc.cat = _PROF_IMMS
                            _enc_sint(enc, cb.sint_arith, cb, iv0)  # type: ignore[arg-type]
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                            i += 1
                            continue

                    if mn == "leal" and nops == 2 and isinstance(ops[0], MemOp) and _reg32_id(ops[1]) is not None:
                        _emit_ext(V3X_LEAL, _V3_CTX_MOV)
                        _v3_enc_mem(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                        enc.cat = _PROF_REGS
                        _enc_reg32_mru(enc, cb, _reg32_id(ops[1]), is_dst=True)  # type: ignore[arg-type]
                        i += 1
                        continue

                    if mn in ("xchgl", "xchgw", "xchgb") and nops == 2:
                        sz = 0 if mn == "xchgl" else (1 if mn == "xchgw" else 2)
                        rmap = REG32_TO_ID if sz == 0 else (REG16_TO_ID if sz == 1 else REG8_TO_ID)
                        if (
                            isinstance(ops[0], RegOp) and ops[0].name in rmap
                            and isinstance(ops[1], RegOp) and ops[1].name in rmap
                        ):
                            _emit_ext(V3X_XCHG, _V3_CTX_MOV)
                            cb.xchg_size.encode(enc, sz)
                            cb.xchg_is_mem.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            if sz == 0:
                                _enc_reg32_mru(enc, cb, rmap[ops[0].name], is_dst=False)  # type: ignore[arg-type]
                                _enc_reg32_mru(enc, cb, rmap[ops[1].name], is_dst=True)  # type: ignore[arg-type]
                            elif sz == 1:
                                cb.reg16.encode(enc, rmap[ops[0].name])
                                cb.reg16.encode(enc, rmap[ops[1].name])
                            else:
                                cb.reg8.encode(enc, rmap[ops[0].name])
                                cb.reg8.encode(enc, rmap[ops[1].name])
                            i += 1
                            continue

                    if mn in V2_MOVX_TO_ID and nops == 2:
                        op0, op1 = ops
                        dst_ok = (
                            (mn.endswith("w") and isinstance(op1, RegOp) and op1.name in REG16_TO_ID)
                            or (mn.endswith("l") and _reg32_id(op1) is not None)
                        )
                        src_is_mem = isinstance(op0, MemOp)
                        src_reg_ok = (
                            isinstance(op0, RegOp)
                            and ((mn[4] == "b" and op0.name in REG8_TO_ID) or (mn[4] == "w" and op0.name in REG16_TO_ID))
                        )
                        if dst_ok and (src_is_mem or src_reg_ok):
                            _emit_ext(V3X_MOVX, _V3_CTX_MOV)
                            cb.movx_op.encode(enc, V2_MOVX_TO_ID[mn])
                            cb.movx_src_is_mem.encode(enc, 1 if src_is_mem else 0)
                            if src_is_mem:
                                assert isinstance(op0, MemOp)
                                _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            else:
                                enc.cat = _PROF_REGS
                                assert isinstance(op0, RegOp)
                                if mn[4] == "b":
                                    cb.reg8.encode(enc, REG8_TO_ID[op0.name])
                                else:
                                    cb.reg16.encode(enc, REG16_TO_ID[op0.name])
                            enc.cat = _PROF_REGS
                            if mn.endswith("w"):
                                assert isinstance(op1, RegOp)
                                cb.reg16.encode(enc, REG16_TO_ID[op1.name])
                            else:
                                _enc_reg32_mru(enc, cb, _reg32_id(op1), is_dst=True)  # type: ignore[arg-type]
                            i += 1
                            continue

                    if mn in V2_GP8_16_TO_ID:
                        is_w = mn.endswith("w")
                        rmap = REG16_TO_ID if is_w else REG8_TO_ID
                        rmod = cb.reg16 if is_w else cb.reg8
                        is_cmp_gp = mn.startswith(("cmp", "test"))
                        nxt_c = _V3_CTX_CMP_TEST if is_cmp_gp else _V3_CTX_EXT
                        if nops == 1:
                            op0 = ops[0]
                            if isinstance(op0, RegOp) and op0.name in rmap:
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 0)
                                enc.cat = _PROF_REGS
                                rmod.encode(enc, rmap[op0.name])
                                i += 1
                                continue
                            iv0 = _imm_int_val(op0)
                            if iv0 is not None:
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 1)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                i += 1
                                continue
                            if isinstance(op0, MemOp):
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 2)
                                _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                        elif nops == 2:
                            op0, op1 = ops
                            r0_id = rmap.get(op0.name) if isinstance(op0, RegOp) else None
                            r1_id = rmap.get(op1.name) if isinstance(op1, RegOp) else None
                            iv0 = _imm_int_val(op0)
                            if is_cmp_gp:
                                cb.last_cmp_ctx = _CC_CTX_ZERO if iv0 == 0 else (_CC_CTX_IMM if iv0 is not None else _CC_CTX_REGMEM)
                            if r0_id is not None and r1_id is not None:
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 0)
                                enc.cat = _PROF_REGS
                                rmod.encode(enc, r0_id)
                                rmod.encode(enc, r1_id)
                                i += 1
                                continue
                            if iv0 is not None and r1_id is not None:
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 1)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_cmp if is_cmp_gp else cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                enc.cat = _PROF_REGS
                                rmod.encode(enc, r1_id)
                                i += 1
                                continue
                            if isinstance(op0, MemOp) and r1_id is not None:
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 2)
                                _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                                enc.cat = _PROF_REGS
                                rmod.encode(enc, r1_id)
                                i += 1
                                continue
                            if r0_id is not None and isinstance(op1, MemOp):
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 3)
                                enc.cat = _PROF_REGS
                                rmod.encode(enc, r0_id)
                                _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue
                            if iv0 is not None and isinstance(op1, MemOp):
                                _emit_ext(V3X_GP8_16, nxt_c)
                                cb.gp8_16_op.encode(enc, V2_GP8_16_TO_ID[mn])
                                cb.gp8_16_form.encode(enc, 4)
                                enc.cat = _PROF_IMMS
                                _enc_sint(enc, cb.sint_cmp if is_cmp_gp else cb.sint_mov, cb, iv0)  # type: ignore[arg-type]
                                _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                                i += 1
                                continue

                    if mn == "call" and nops == 1:
                        op0 = ops[0]
                        if isinstance(op0, LabelTargetOp) and isinstance(op0.expr, SymRef):
                            cname = op0.expr.name
                            if cname in preserved_syms:
                                _emit_hot(V3_CALL)
                                enc.cat = _PROF_SYMS_BRANCH
                                cb.call_form.encode(enc, 0)
                                _enc_pres_sym_idx(enc, cb, preserved_syms.index(cname), len(preserved_syms), is_call=True)  # type: ignore[arg-type]
                                cb.last_reg32 = 0
                                i += 1
                                continue
                            if cname in lbl_to_item_idx:
                                _emit_hot(V3_CALL)
                                enc.cat = _PROF_SYMS_BRANCH
                                cb.call_form.encode(enc, 1)
                                _v3_enc_branch_target(enc, cb, lbl_to_item_idx[cname], i + 1, _BR_KIND_CALL)
                                cb.last_reg32 = 0
                                i += 1
                                continue
                        if isinstance(op0, IndirectOp):
                            _emit_hot(V3_CALL)
                            enc.cat = _PROF_SYMS_BRANCH
                            cb.call_form.encode(enc, 2)
                            _enc_gen_op(enc, cb, op0.target, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                            cb.last_reg32 = 0
                            i += 1
                            continue

                    if mn == "jmp" and nops == 1:
                        op0 = ops[0]
                        tgt_idx = _item_target(op0)
                        if tgt_idx is not None:
                            _emit_hot(V3_JMP)
                            enc.cat = _PROF_SYMS_BRANCH
                            cb.jmp_form.encode(enc, 0)
                            _v3_enc_branch_target(enc, cb, tgt_idx, i + 1, _BR_KIND_JMP)
                            i += 1
                            continue
                        if isinstance(op0, IndirectOp):
                            _emit_hot(V3_JMP)
                            enc.cat = _PROF_SYMS_BRANCH
                            cb.jmp_form.encode(enc, 1)
                            _enc_gen_op(enc, cb, op0.target, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                            i += 1
                            continue

                    if mn in CANON_JCC_TO_CC4 and nops == 1:
                        tgt_idx = _item_target(ops[0])
                        if tgt_idx is not None:
                            _emit_hot(V3_JCC)
                            enc.cat = _PROF_TEXT_OPS
                            cb.cc4.encode(enc, cb.last_cmp_ctx, CANON_JCC_TO_CC4[mn])
                            _v3_enc_branch_target(enc, cb, tgt_idx, i + 1, _BR_KIND_JCC)
                            i += 1
                            continue

                    if mn in V2_LOOP_TO_ID and nops == 1:
                        tgt_idx = _item_target(ops[0])
                        if tgt_idx is not None:
                            _emit_ext(V3X_LOOP, _V3_CTX_BRANCH)
                            cb.loop_op.encode(enc, V2_LOOP_TO_ID[mn])
                            _v3_enc_branch_target(enc, cb, tgt_idx, i + 1, _BR_KIND_LOOP)
                            i += 1
                            continue

                    if mn in CANON_SETCC_TO_CC4 and nops == 1:
                        op0 = ops[0]
                        if isinstance(op0, RegOp) and op0.name in REG8_TO_ID:
                            _emit_ext(V3X_SETCC, _V3_CTX_EXT)
                            cb.cc4.encode(enc, cb.last_cmp_ctx, CANON_SETCC_TO_CC4[mn])
                            cb.setcc_is_mem.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            cb.reg8.encode(enc, REG8_TO_ID[op0.name])
                            i += 1
                            continue
                        if isinstance(op0, MemOp):
                            _emit_ext(V3X_SETCC, _V3_CTX_EXT)
                            cb.cc4.encode(enc, cb.last_cmp_ctx, CANON_SETCC_TO_CC4[mn])
                            cb.setcc_is_mem.encode(enc, 1)
                            _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue

                    if mn in CANON_CMOVCC_TO_CC4 and nops == 2 and _reg32_id(ops[1]) is not None:
                        r0 = _reg32_id(ops[0])
                        r1 = _reg32_id(ops[1])
                        assert r1 is not None
                        if r0 is not None or isinstance(ops[0], MemOp):
                            _emit_ext(V3X_CMOVCC, _V3_CTX_MOV)
                            cb.cc4.encode(enc, cb.last_cmp_ctx, CANON_CMOVCC_TO_CC4[mn])
                            if r0 is not None:
                                cb.cmov_is_mem.encode(enc, 0)
                                enc.cat = _PROF_REGS
                                _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            else:
                                assert isinstance(ops[0], MemOp)
                                cb.cmov_is_mem.encode(enc, 1)
                                _v3_enc_mem(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                            i += 1
                            continue

                    if mn in V2_FPU_TO_ID:
                        is_fcmp = mn in ("fcomip", "fucomip")
                        if is_fcmp:
                            cb.last_cmp_ctx = _CC_CTX_FLOAT
                        nxt_c = _V3_CTX_CMP_TEST if is_fcmp else _V3_CTX_EXT
                        if nops == 0:
                            _emit_ext(V3X_FPU, nxt_c)
                            cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                            cb.fpu_form.encode(enc, 0)
                            i += 1
                            continue
                        if nops == 1 and isinstance(ops[0], MemOp):
                            _emit_ext(V3X_FPU, nxt_c)
                            cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                            cb.fpu_form.encode(enc, 1)
                            _v3_enc_mem(enc, cb, ops[0], data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue
                        if nops == 1 and isinstance(ops[0], RegOp) and ops[0].name in ST_TO_ID:
                            _emit_ext(V3X_FPU, nxt_c)
                            cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                            cb.fpu_form.encode(enc, 2)
                            enc.cat = _PROF_REGS
                            cb.reg_st.encode(enc, ST_TO_ID[ops[0].name])
                            i += 1
                            continue
                        if (
                            nops == 2
                            and isinstance(ops[0], RegOp) and ops[0].name in ST_TO_ID
                            and isinstance(ops[1], RegOp) and ops[1].name in ST_TO_ID
                        ):
                            if ops[1].name == "st(0)":
                                _emit_ext(V3X_FPU, nxt_c)
                                cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                                cb.fpu_form.encode(enc, 3)
                                enc.cat = _PROF_REGS
                                cb.reg_st.encode(enc, ST_TO_ID[ops[0].name])
                                i += 1
                                continue
                            if ops[0].name == "st(0)":
                                _emit_ext(V3X_FPU, nxt_c)
                                cb.fpu_op.encode(enc, V2_FPU_TO_ID[mn])
                                cb.fpu_form.encode(enc, 4)
                                enc.cat = _PROF_REGS
                                cb.reg_st.encode(enc, ST_TO_ID[ops[1].name])
                                i += 1
                                continue

                    if mn in V2_SSE_TO_ID and nops == 2:
                        op0, op1 = ops
                        x0 = XMM_TO_ID.get(op0.name) if isinstance(op0, RegOp) else None
                        x1 = XMM_TO_ID.get(op1.name) if isinstance(op1, RegOp) else None
                        r0, r1 = _reg32_id(op0), _reg32_id(op1)
                        is_scmp = mn in ("ucomiss", "ucomisd", "comiss", "comisd")
                        if is_scmp:
                            cb.last_cmp_ctx = _CC_CTX_FLOAT
                        nxt_c = _V3_CTX_CMP_TEST if is_scmp else _V3_CTX_EXT
                        if x0 is not None and x1 is not None:
                            _emit_ext(V3X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 0)
                            enc.cat = _PROF_REGS
                            cb.reg_xmm.encode(enc, x0)
                            cb.reg_xmm.encode(enc, x1)
                            i += 1
                            continue
                        if isinstance(op0, MemOp) and x1 is not None:
                            _emit_ext(V3X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 1)
                            _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            enc.cat = _PROF_REGS
                            cb.reg_xmm.encode(enc, x1)
                            i += 1
                            continue
                        if x0 is not None and isinstance(op1, MemOp):
                            _emit_ext(V3X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 2)
                            enc.cat = _PROF_REGS
                            cb.reg_xmm.encode(enc, x0)
                            _v3_enc_mem(enc, cb, op1, data_locals, preserved_syms, local_prefix)
                            i += 1
                            continue
                        if r0 is not None and x1 is not None:
                            _emit_ext(V3X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 3)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r0, is_dst=False)  # type: ignore[arg-type]
                            cb.reg_xmm.encode(enc, x1)
                            i += 1
                            continue
                        if x0 is not None and r1 is not None:
                            _emit_ext(V3X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 4)
                            enc.cat = _PROF_REGS
                            cb.reg_xmm.encode(enc, x0)
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                            i += 1
                            continue
                        if isinstance(op0, MemOp) and r1 is not None:
                            _emit_ext(V3X_SSE, nxt_c)
                            cb.sse_op.encode(enc, V2_SSE_TO_ID[mn])
                            cb.sse_form.encode(enc, 5)
                            _v3_enc_mem(enc, cb, op0, data_locals, preserved_syms, local_prefix)
                            enc.cat = _PROF_REGS
                            _enc_reg32_mru(enc, cb, r1, is_dst=True)  # type: ignore[arg-type]
                            i += 1
                            continue

                # Universal fallback instruction
                _emit_ext(V3X_GEN_INSN, _V3_CTX_EXT)
                enc.cat = _PROF_TEXT_OPS
                mid = STATIC_MNEM_TO_ID.get(mn)
                if mid is not None:
                    cb.gen_mnem.encode(enc, mid)
                else:
                    cb.gen_mnem.encode(enc, len(STATIC_MNEMONICS))
                    _enc_id_str(enc, cb, mn)  # type: ignore[arg-type]
                _enc_sint(enc, cb.sint_data, cb, len(st.prefixes), use_mru=False)  # type: ignore[arg-type]
                for pfx in st.prefixes:
                    pid = PREFIX_TO_ID.get(pfx)
                    if pid is not None:
                        enc.encode_uniform(pid, len(PREFIX_NAMES) + 1)
                    else:
                        enc.encode_uniform(len(PREFIX_NAMES), len(PREFIX_NAMES) + 1)
                        _enc_id_str(enc, cb, pfx)  # type: ignore[arg-type]
                _enc_sint(enc, cb.sint_data, cb, nops, use_mru=False)  # type: ignore[arg-type]
                for op in ops:
                    _enc_gen_op(enc, cb, op, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                i += 1
                continue

            raise TypeError(f"Unexpected statement in v3 .text: {st!r}")

        _emit_hot(V3_END_TEXT)

    if other:
        enc.cat = _PROF_DATA_BSS
        obytes = encode_micro_isa(Program(statements=other)).micro_bytes
        _enc_sint(enc, cb.sint_data, cb, len(obytes), use_mru=False)  # type: ignore[arg-type]
        for b in obytes:
            enc.encode_bits(b, 8)

    return enc.finish(), idioms_fused


def decode_v3_range(data: bytes, *, skip_leading_bits: int = 2, v4: bool = False) -> Program:
    """Decode an `X86C v3` (or `v4`) range-coded `.x86c` buffer back into a `Program` IR."""
    dec = ArithDecoder(data, skip_leading_bits=skip_leading_bits)
    cb = _V3ContextBank(is_v4=v4)

    is_tiny = bool(cb.bit_is_tiny.decode(dec)) if v4 else False
    if is_tiny:
        hdr_main = 0
        is_std_main = True
        omit_main_sym = True
        local_prefix = "L"
        preserved_syms = ["main"]
        _init_pres_sym_models(cb, preserved_syms)  # type: ignore[arg-type]
        meta: list[Statement] = [GlobalDir("main", ".globl")]
        has_sec = [False, False, False, True]
        has_other = False
    else:
        hdr_main = cb.hdr_main.decode(dec)
        is_std_main = hdr_main == 0
        omit_main_sym = hdr_main in (0, 1)

        t_pfx = dec.get_target(64)
        if t_pfx < 63:
            dec.consume_freq(0, 63, 64)
            local_prefix = "L"
        else:
            dec.consume_freq(63, 64, 64)
            local_prefix = ("_L", "L_", "__L")[dec.decode_uniform(3)]

        n_ext_raw = cb.n_ext_syms.decode(dec)
        n_extra = n_ext_raw if n_ext_raw < 5 else (5 + _dec_sint(dec, cb.sint_data, cb, use_mru=False))  # type: ignore[arg-type]
        used_libc_mask = 1 if omit_main_sym else 0
        extra_preserved: list[str] = []
        for _ in range(n_extra):
            nm, used_libc_mask = _dec_preserved_name(dec, cb, used_libc_mask)  # type: ignore[arg-type]
            extra_preserved.append(nm)
        preserved_syms = sorted(set(extra_preserved) | ({"main"} if omit_main_sym else set()))
        _init_pres_sym_models(cb, preserved_syms)  # type: ignore[arg-type]

        meta = []
        if hdr_main == 0:
            meta.append(GlobalDir("main", ".globl"))
        else:
            if hdr_main == 1:
                meta.append(GlobalDir("main", ".globl"))
            n_meta = _dec_sint(dec, cb.sint_data, cb, use_mru=False)  # type: ignore[arg-type]
            for _ in range(n_meta):
                t_m = dec.get_target(8)
                if t_m < 7:
                    dec.consume_freq(0, 7, 8)
                    sym = preserved_syms[dec.decode_uniform(len(preserved_syms))]
                    t_d = dec.get_target(32)
                    if t_d < 31:
                        dec.consume_freq(0, 31, 32)
                        d = ".globl"
                    else:
                        dec.consume_freq(31, 32, 32)
                        d = _dec_id_str(dec, cb)  # type: ignore[arg-type]
                    meta.append(GlobalDir(sym, d))
                else:
                    dec.consume_freq(7, 8, 8)
                    vid = cb.vis_dir.decode(dec)
                    d = VISIBILITY_DIRECTIVES[vid] if vid < len(VISIBILITY_DIRECTIVES) else _dec_id_str(dec, cb)  # type: ignore[arg-type]
                    acnt = _dec_sint(dec, cb.sint_data, cb, use_mru=False)  # type: ignore[arg-type]
                    args = [preserved_syms[dec.decode_uniform(len(preserved_syms))] for _ in range(acnt)]
                    meta.append(VisibilityDir(d, args))

        smask = cb.sec_mask.decode(dec)
        has_sec = [bool(smask & 4), bool(smask & 2), bool(smask & 1), bool(cb.bit_has_text.decode(dec))]
        has_other = bool(cb.bit_has_other.decode(dec))

    stmts: list[Statement] = list(meta)
    data_locals: list[str] = []
    next_local_id = [0]
    str_history = bytearray()

    for idx, sname in enumerate((".rodata", ".data", ".bss")):
        if has_sec[idx]:
            raw = ".section .rodata" if sname == ".rodata" else sname
            stmts.append(SectionDir(sname, raw))
            stmts.extend(
                _v3_dec_non_text_section(
                    dec, cb, idx, data_locals, preserved_syms, local_prefix, next_local_id, str_history
                )
            )

    if len(data_locals) > 1:
        cb.data_sym_model = AdaptiveModel(len(data_locals), step=5)

    if has_sec[3]:
        stmts.append(SectionDir(".text", ".text"))
        items: list[Statement] = []
        if is_std_main:
            items.append(LabelDef("main"))

        prev_ctx = _V3_CTX_START

        while True:
            op = cb.op_model.decode(dec, prev_ctx)
            if op == V3_END_TEXT:
                break
            mgrp = _V3_CTX_TO_MOVL_GROUP[prev_ctx]
            next_ctx = _V3_CTX_CALL_CLEAN if (v4 and op == V4_HOT_CALL_N_ARGS) else _V3_HOT_TO_CTX[op]
            cur_i = len(items)

            if v4 and op == V4_HOT_CALL_N_ARGS:
                k = cb.call_n_args.decode(dec) + 2
                for _ in range(k):
                    pf = cb.push_form.decode(dec)
                    if pf == 0:
                        r_id = _v3_dec_reg32_push(dec, cb)
                        cb.push_stack.append(r_id)
                        items.append(Instruction("pushl", [RegOp(REG32_NAMES[r_id])]))
                    elif pf == 1:
                        ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                        cb.push_stack.append(None)
                        items.append(Instruction("pushl", [ImmOp(ex)]))
                    elif pf == 2:
                        ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                        cb.push_stack.append(None)
                        items.append(Instruction("pushl", [MemOp(disp=ex)]))
                    elif pf == 3:
                        cb.push_stack.append(None)
                        items.append(Instruction("pushl", [ImmOp(IntLit(_dec_sint(dec, cb.sint_mov, cb)))]))  # type: ignore[arg-type]
                    elif pf == 4:
                        sw = _dec_stack_w(dec, cb)  # type: ignore[arg-type]
                        cb.push_stack.append(None)
                        items.append(Instruction("pushl", [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp")]))
                    else:
                        cb.push_stack.append(None)
                        items.append(Instruction("pushl", [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
                tgt_nm = preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), True)]  # type: ignore[arg-type]
                items.append(Instruction("call", [LabelTargetOp(SymRef(tgt_nm))]))
                items.append(Instruction("addl", [ImmOp(IntLit(k * 4)), RegOp("esp")]))
                cb.last_reg32 = 0
                _v3_stack_adj_esp(cb, k)
            elif op == V3_RET:
                items.append(Instruction("ret", []))
                cb.push_stack.clear()
            elif op == V3_M_PROLOGUE_FRAME:
                items.append(Instruction("pushl", [RegOp("ebp")]))
                items.append(Instruction("movl", [RegOp("esp"), RegOp("ebp")]))
                cb.push_stack.append(5)
            elif op == V3_M_LEAVE_RET:
                items.append(Instruction("leave", []))
                items.append(Instruction("ret", []))
                cb.push_stack.clear()
            elif op == V3_M_ZERO_EAX_LEAVE_RET:
                items.append(Instruction("xorl", [RegOp("eax"), RegOp("eax")]))
                items.append(Instruction("leave", []))
                items.append(Instruction("ret", []))
                cb.push_stack.clear()
            elif op == V3_M_ZERO_EAX_RET:
                items.append(Instruction("xorl", [RegOp("eax"), RegOp("eax")]))
                items.append(Instruction("ret", []))
                cb.push_stack.clear()
            elif op == V3_M_EXIT0:
                items.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("eax")]))
                items.append(Instruction("xorl", [RegOp("ebx"), RegOp("ebx")]))
                items.append(Instruction("int", [ImmOp(IntLit(0x80))]))
                cb.push_stack.clear()
            elif op == V3_M_EXIT_IMM0:
                items.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("eax")]))
                items.append(Instruction("movl", [ImmOp(IntLit(0)), RegOp("ebx")]))
                items.append(Instruction("int", [ImmOp(IntLit(0x80))]))
                cb.push_stack.clear()
            elif op == V3_M_ZERO_REG:
                r_id = cb.reg32_zero.decode(dec)
                cb.last_reg32 = r_id
                r = REG32_NAMES[r_id]
                items.append(Instruction("xorl", [RegOp(r), RegOp(r)]))
            elif op == V3_M_PUSH_CALL_CLEANUP:
                ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                cf = cb.call_form.decode_excl(dec, 4)
                if cf == 0:
                    tgt: Operand = LabelTargetOp(SymRef(preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), is_call=True)]))  # type: ignore[arg-type]
                    w = _dec_stack_w(dec, cb, _STACK_NEG_MASK)  # type: ignore[arg-type]
                else:
                    # Relative to cur_i + 2 (index immediately after pushl; call)
                    tgt = _DeferredItemTarget(_v3_dec_branch_target(dec, cb, cur_i + 2, _BR_KIND_CALL))
                    w = _dec_stack_w(dec, cb, _STACK_NEG_MASK)  # type: ignore[arg-type]
                items.append(Instruction("pushl", [ImmOp(ex)]))
                items.append(Instruction("call", [tgt]))
                if w > 0:
                    items.append(Instruction("addl", [ImmOp(IntLit(w * 4)), RegOp("esp")]))
                cb.push_stack.append(None)
                _v3_stack_adj_esp(cb, w)
                cb.last_reg32 = 0
            elif op == V3_M_CALL_CLEANUP:
                cf = cb.call_form.decode_excl(dec, 4)
                if cf == 0:
                    tgt = LabelTargetOp(SymRef(preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), is_call=True)]))  # type: ignore[arg-type]
                else:
                    tgt = _DeferredItemTarget(_v3_dec_branch_target(dec, cb, cur_i + 2, _BR_KIND_CALL))
                w = _dec_stack_w(dec, cb, _STACK_NONPOS_MASK)  # type: ignore[arg-type]
                items.append(Instruction("call", [tgt]))
                items.append(Instruction("addl", [ImmOp(IntLit(w * 4)), RegOp("esp")]))
                _v3_stack_adj_esp(cb, w)
                cb.last_reg32 = 0
            elif op == V3_M_TEST_SELF_JCC:
                r = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                cc = CANON_JCC_16[cb.cc4.decode(dec, _CC_CTX_ZERO)]
                t_idx = _v3_dec_branch_target(dec, cb, cur_i + 2, _BR_KIND_JCC)
                items.append(Instruction("testl", [RegOp(r), RegOp(r)]))
                items.append(Instruction(cc, [_DeferredItemTarget(t_idx)]))
            elif op == V3_M_DEC_JNE:
                r_id = cb.reg32_cnt.decode(dec)
                cb.last_reg32 = r_id
                t_idx = _v3_dec_branch_target(dec, cb, cur_i + 2, _BR_KIND_LOOP)
                items.append(Instruction("decl", [RegOp(REG32_NAMES[r_id])]))
                items.append(Instruction("jne", [_DeferredItemTarget(t_idx)]))
            elif op == V3_M_CMP_JCC:
                cf = cb.cmp_jcc_form.decode(dec)
                if cf == 0:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    iv = _dec_sint(dec, cb.sint_cmp, cb)  # type: ignore[arg-type]
                    c0_op: Operand = ImmOp(IntLit(iv))
                    c1_op: Operand = RegOp(r1)
                    c_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                elif cf == 1:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    c0_op, c1_op = RegOp(r0), RegOp(r1)
                    c_ctx = _CC_CTX_REGMEM
                elif cf == 2:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    iv = _dec_sint(dec, cb.sint_cmp, cb)  # type: ignore[arg-type]
                    c0_op, c1_op = ImmOp(IntLit(iv)), MemOp(disp=ex)
                    c_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                elif cf == 3:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    c0_op, c1_op = MemOp(disp=ex), RegOp(r1)
                    c_ctx = _CC_CTX_REGMEM
                else:
                    c0_op = _dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                    c1_op = _dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix)  # type: ignore[arg-type]
                    civ0 = _imm_int_val(c0_op)
                    c_ctx = _CC_CTX_ZERO if civ0 == 0 else (_CC_CTX_IMM if civ0 is not None else _CC_CTX_REGMEM)
                cc = CANON_JCC_16[cb.cc4.decode(dec, c_ctx)]
                t_idx = _v3_dec_branch_target(dec, cb, cur_i + 2)
                items.append(Instruction("cmpl", [c0_op, c1_op]))
                items.append(Instruction(cc, [_DeferredItemTarget(t_idx)]))
            elif op == V3_MOVL:
                mf = cb.movl_form.decode(dec, mgrp)
                if mf == 0:
                    r0_id = _dec_reg32_mru(dec, cb, is_dst=False)  # type: ignore[arg-type]
                    r1_id = _dec_reg32_mru(dec, cb, is_dst=True, exclude_reg=r0_id)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [RegOp(REG32_NAMES[r0_id]), RegOp(REG32_NAMES[r1_id])]))
                elif mf == 1:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    iv = _dec_sint(dec, cb.sint_mov, cb)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif mf == 2:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [MemOp(disp=ex), RegOp(r1)]))
                elif mf == 3:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [ImmOp(ex), RegOp(r1)]))
                elif mf == 4:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [RegOp(r0), MemOp(disp=ex)]))
                elif mf == 5:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    sw = _dec_stack_w(dec, cb)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp"), RegOp(r1)]))
                elif mf == 6:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    sw = _dec_stack_w(dec, cb)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [RegOp(r0), MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp")]))
                elif mf == 7:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    uw = _dec_stack_w(dec, cb, _STACK_NEG_MASK)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [MemOp(disp=None if uw == 0 else IntLit(uw * 4), base="esp"), RegOp(r1)]))
                elif mf == 8:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    uw = _dec_stack_w(dec, cb, _STACK_NEG_MASK)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [RegOp(r0), MemOp(disp=None if uw == 0 else IntLit(uw * 4), base="esp")]))
                elif mf == 9:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    iv = _dec_sint(dec, cb.sint_mov, cb)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [ImmOp(IntLit(iv)), MemOp(disp=ex)]))
                elif mf == 10:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    items.append(Instruction("movl", [m, RegOp(r1)]))
                elif mf == 11:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    items.append(Instruction("movl", [RegOp(r0), m]))
                else:
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    iv = _dec_sint(dec, cb.sint_mov, cb)  # type: ignore[arg-type]
                    items.append(Instruction("movl", [ImmOp(IntLit(iv)), m]))
            elif op == V3_PUSHL:
                pf = cb.push_form.decode(dec)
                if pf == 0:
                    r_id = _v3_dec_reg32_push(dec, cb)
                    cb.push_stack.append(r_id)
                    items.append(Instruction("pushl", [RegOp(REG32_NAMES[r_id])]))
                elif pf == 1:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    cb.push_stack.append(None)
                    items.append(Instruction("pushl", [ImmOp(ex)]))
                elif pf == 2:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    cb.push_stack.append(None)
                    items.append(Instruction("pushl", [MemOp(disp=ex)]))
                elif pf == 3:
                    cb.push_stack.append(None)
                    items.append(Instruction("pushl", [ImmOp(IntLit(_dec_sint(dec, cb.sint_mov, cb)))]))  # type: ignore[arg-type]
                elif pf == 4:
                    sw = _dec_stack_w(dec, cb)  # type: ignore[arg-type]
                    cb.push_stack.append(None)
                    items.append(Instruction("pushl", [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp")]))
                else:
                    cb.push_stack.append(None)
                    items.append(Instruction("pushl", [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
            elif op == V3_POPL:
                if cb.pop_form.decode(dec) == 0:
                    top = cb.push_stack.pop() if cb.push_stack else None
                    if top is not None:
                        r_id = top if cb.bit_pop_lifo.decode(dec) else cb.reg32_pop.decode_excl(dec, 1 << top)
                    else:
                        r_id = cb.reg32_pop.decode(dec)
                    cb.last_reg32 = r_id
                    items.append(Instruction("popl", [RegOp(REG32_NAMES[r_id])]))
                else:
                    if cb.push_stack:
                        cb.push_stack.pop()
                    items.append(Instruction("popl", [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
            elif op == V3_ADD_SP:
                w_sp = _dec_stack_w(dec, cb, 1)  # type: ignore[arg-type]
                _v3_stack_adj_esp(cb, w_sp)
                mn_sp = "addl" if w_sp >= 0 else "subl"
                items.append(Instruction(mn_sp, [ImmOp(IntLit(abs(w_sp) * 4)), RegOp("esp")]))
            elif op == V3_ALU_L:
                mn = V2_ALU_OPS[cb.alu_op.decode(dec)]
                af = cb.alu_form.decode(dec)
                is_cmp = mn == "cmpl"
                next_ctx = _V3_CTX_CMP_TEST if is_cmp else _V3_CTX_ALU
                s_mod = cb.sint_cmp if is_cmp else cb.sint_arith
                if af == 0:
                    r1_id = _dec_reg32_mru(dec, cb, is_dst=(not is_cmp))  # type: ignore[arg-type]
                    r1 = REG32_NAMES[r1_id]
                    if r1_id == 4 and mn in ("addl", "subl") and cb.bit_stack_align4.decode(dec):
                        iv = _dec_stack_w(dec, cb) * 4  # type: ignore[arg-type]
                    else:
                        iv = _dec_sint(dec, s_mod, cb)  # type: ignore[arg-type]
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                    items.append(Instruction(mn, [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif af == 1:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=(not is_cmp))]  # type: ignore[arg-type]
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_REGMEM
                    items.append(Instruction(mn, [RegOp(r0), RegOp(r1)]))
                elif af == 2:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=(not is_cmp))]  # type: ignore[arg-type]
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_REGMEM
                    items.append(Instruction(mn, [MemOp(disp=ex), RegOp(r1)]))
                elif af == 3:
                    ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    iv = _dec_sint(dec, s_mod, cb)  # type: ignore[arg-type]
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                    items.append(Instruction(mn, [ImmOp(IntLit(iv)), MemOp(disp=ex)]))
                elif af == 4:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=(not is_cmp))]  # type: ignore[arg-type]
                    sw = _dec_stack_w(dec, cb)  # type: ignore[arg-type]
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_REGMEM
                    items.append(Instruction(mn, [MemOp(disp=None if sw == 0 else IntLit(sw * 4), base="ebp"), RegOp(r1)]))
                elif af == 5:
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=(not is_cmp))]  # type: ignore[arg-type]
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_REGMEM
                    items.append(Instruction(mn, [m, RegOp(r1)]))
                elif af == 6:
                    r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_REGMEM
                    items.append(Instruction(mn, [RegOp(r0), m]))
                else:
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    iv = _dec_sint(dec, s_mod, cb)  # type: ignore[arg-type]
                    if is_cmp:
                        cb.last_cmp_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                    items.append(Instruction(mn, [ImmOp(IntLit(iv)), m]))
            elif op == V3_UNARY_L:
                mn = V2_UNARY_OPS[cb.unary_op.decode(dec)]
                if cb.unary_is_mem.decode(dec) == 0:
                    r_id = cb.reg32_cnt.decode(dec)
                    cb.last_reg32 = 0 if mn in ("mull", "divl", "idivl") else r_id
                    items.append(Instruction(mn, [RegOp(REG32_NAMES[r_id])]))
                else:
                    if mn in ("mull", "divl", "idivl"):
                        cb.last_reg32 = 0
                    items.append(Instruction(mn, [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
            elif op == V3_CALL:
                cf = cb.call_form.decode(dec)
                if cf == 0:
                    items.append(Instruction("call", [LabelTargetOp(SymRef(preserved_syms[_dec_pres_sym_idx(dec, cb, len(preserved_syms), is_call=True)]))]))  # type: ignore[arg-type]
                elif cf == 1:
                    t_idx = _v3_dec_branch_target(dec, cb, cur_i + 1, _BR_KIND_CALL)
                    items.append(Instruction("call", [_DeferredItemTarget(t_idx)]))
                else:
                    items.append(Instruction("call", [IndirectOp(_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix))]))  # type: ignore[arg-type]
                cb.last_reg32 = 0
            elif op == V3_JMP:
                jf = cb.jmp_form.decode(dec)
                if jf == 0:
                    t_idx = _v3_dec_branch_target(dec, cb, cur_i + 1, _BR_KIND_JMP)
                    items.append(Instruction("jmp", [_DeferredItemTarget(t_idx)]))
                else:
                    items.append(Instruction("jmp", [IndirectOp(_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix))]))  # type: ignore[arg-type]
            elif op == V3_JCC:
                cc = CANON_JCC_16[cb.cc4.decode(dec, cb.last_cmp_ctx)]
                t_idx = _v3_dec_branch_target(dec, cb, cur_i + 1, _BR_KIND_JCC)
                items.append(Instruction(cc, [_DeferredItemTarget(t_idx)]))
            elif op == V3_ESC_EXT:
                xop = cb.ext_op.decode(dec)
                next_ctx = _V3_CTX_EXT
                if xop == V3X_NAMED_LABEL:
                    next_ctx = _V3_CTX_LABEL
                    cb.push_stack.clear()
                    t_nl = dec.get_target(32)
                    if t_nl < 31:
                        dec.consume_freq(0, 31, 32)
                        nm = preserved_syms[dec.decode_uniform(len(preserved_syms))]
                    else:
                        dec.consume_freq(31, 32, 32)
                        nm = _dec_id_str(dec, cb)  # type: ignore[arg-type]
                    items.append(LabelDef(nm))
                elif xop == V3X_PINNED_LOCAL:
                    next_ctx = _V3_CTX_LABEL
                    cb.push_stack.clear()
                    nm = f"{local_prefix}{next_local_id[0]}"
                    next_local_id[0] += 1
                    items.append(LabelDef(nm))
                elif xop == V3X_M_PROLOGUE_CALLEE:
                    next_ctx = _V3_CTX_ALU
                    items.append(Instruction("pushl", [RegOp("ebx")]))
                    items.append(Instruction("pushl", [RegOp("esi")]))
                    items.append(Instruction("pushl", [RegOp("edi")]))
                    cb.push_stack.extend((3, 6, 7))
                elif xop == V3X_M_CALLEE_RET:
                    next_ctx = _V3_CTX_RET
                    items.append(Instruction("popl", [RegOp("edi")]))
                    items.append(Instruction("popl", [RegOp("esi")]))
                    items.append(Instruction("popl", [RegOp("ebx")]))
                    items.append(Instruction("ret", []))
                    cb.push_stack.clear()
                elif xop == V3X_M_WRITE_STDOUT:
                    next_ctx = _V3_CTX_MOV
                    items.append(Instruction("movl", [ImmOp(IntLit(4)), RegOp("eax")]))
                    items.append(Instruction("movl", [ImmOp(IntLit(1)), RegOp("ebx")]))
                    cb.last_reg32 = 3
                elif xop == V3X_TESTL:
                    next_ctx = _V3_CTX_CMP_TEST
                    cb.last_cmp_ctx = _CC_CTX_ZERO
                    tf = cb.test_form.decode(dec)
                    if tf == 0:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        items.append(Instruction("testl", [RegOp(r0), RegOp(r1)]))
                    else:
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        iv = _dec_sint(dec, cb.sint_arith, cb)  # type: ignore[arg-type]
                        items.append(Instruction("testl", [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif xop == V3X_IMULL:
                    next_ctx = _V3_CTX_ALU
                    imf = cb.imul_form.decode(dec)
                    if imf == 0:
                        items.append(Instruction("imull", [RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])]))  # type: ignore[arg-type]
                        cb.last_reg32 = 0
                    elif imf == 1:
                        items.append(Instruction("imull", [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
                        cb.last_reg32 = 0
                    elif imf == 2:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction("imull", [RegOp(r0), RegOp(r1)]))
                    elif imf == 3:
                        m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction("imull", [m, RegOp(r1)]))
                    elif imf == 4:
                        iv = _dec_sint(dec, cb.sint_arith, cb)  # type: ignore[arg-type]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        r2 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction("imull", [ImmOp(IntLit(iv)), RegOp(r1), RegOp(r2)]))
                    else:
                        iv = _dec_sint(dec, cb.sint_arith, cb)  # type: ignore[arg-type]
                        m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                        r2 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction("imull", [ImmOp(IntLit(iv)), m, RegOp(r2)]))
                elif xop == V3X_SHIFT_L:
                    next_ctx = _V3_CTX_ALU
                    mn = V2_SHIFT_OPS[cb.shift_op.decode(dec)]
                    cf = cb.shift_cnt_form.decode(dec)
                    if cf == 0:
                        cnt_op: Operand = ImmOp(IntLit(1))
                    elif cf == 1:
                        cnt_op = RegOp("cl")
                    else:
                        scid = cb.shift_cnt_model.decode(dec)
                        civ = _V3_SHIFT_CNTS[scid] if scid < len(_V3_SHIFT_CNTS) else _dec_sint(dec, cb.sint_arith, cb)  # type: ignore[arg-type]
                        cnt_op = ImmOp(IntLit(civ))
                    dst_op: Operand = (
                        RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])  # type: ignore[arg-type]
                        if cb.shift_is_mem.decode(dec) == 0
                        else _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    )
                    items.append(Instruction(mn, [cnt_op, dst_op]))
                elif xop == V3X_BITOP_L:
                    next_ctx = _V3_CTX_ALU
                    mn = V2_BIT_OPS[cb.bit_op.decode(dec)]
                    bf = cb.bit_form.decode(dec)
                    if bf == 0:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction(mn, [RegOp(r0), RegOp(r1)]))
                    else:
                        iv = _dec_sint(dec, cb.sint_arith, cb)  # type: ignore[arg-type]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction(mn, [ImmOp(IntLit(iv)), RegOp(r1)]))
                elif xop == V3X_LEAL:
                    next_ctx = _V3_CTX_MOV
                    m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                    items.append(Instruction("leal", [m, RegOp(r1)]))
                elif xop == V3X_XCHG:
                    next_ctx = _V3_CTX_MOV
                    sz = cb.xchg_size.decode(dec)
                    _ = cb.xchg_is_mem.decode(dec)
                    if sz == 0:
                        r0 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)]  # type: ignore[arg-type]
                        r1 = REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)]  # type: ignore[arg-type]
                        items.append(Instruction("xchgl", [RegOp(r0), RegOp(r1)]))
                    elif sz == 1:
                        items.append(Instruction("xchgw", [RegOp(REG16_NAMES[cb.reg16.decode(dec)]), RegOp(REG16_NAMES[cb.reg16.decode(dec)])]))
                    else:
                        items.append(Instruction("xchgb", [RegOp(REG8_NAMES[cb.reg8.decode(dec)]), RegOp(REG8_NAMES[cb.reg8.decode(dec)])]))
                elif xop == V3X_MOVX:
                    next_ctx = _V3_CTX_MOV
                    mn = V2_MOVX_OPS[cb.movx_op.decode(dec)]
                    if cb.movx_src_is_mem.decode(dec):
                        src_op: Operand = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    elif mn[4] == "b":
                        src_op = RegOp(REG8_NAMES[cb.reg8.decode(dec)])
                    else:
                        src_op = RegOp(REG16_NAMES[cb.reg16.decode(dec)])
                    dst_op = RegOp(REG16_NAMES[cb.reg16.decode(dec)]) if mn.endswith("w") else RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])  # type: ignore[arg-type]
                    items.append(Instruction(mn, [src_op, dst_op]))
                elif xop == V3X_GP8_16:
                    mn = V2_GP8_16_OPS[cb.gp8_16_op.decode(dec)]
                    is_cmp_gp = mn.startswith(("cmp", "test"))
                    next_ctx = _V3_CTX_CMP_TEST if is_cmp_gp else _V3_CTX_EXT
                    is_w = mn.endswith("w")
                    rnames = REG16_NAMES if is_w else REG8_NAMES
                    rmod = cb.reg16 if is_w else cb.reg8
                    gf = cb.gp8_16_form.decode(dec)
                    is_1op = mn in ("incb", "incw", "decb", "decw", "negb", "negw", "notb", "notw", "pushw", "popw")
                    if is_1op:
                        if gf == 0:
                            items.append(Instruction(mn, [RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 1:
                            items.append(Instruction(mn, [ImmOp(IntLit(_dec_sint(dec, cb.sint_mov, cb)))]))  # type: ignore[arg-type]
                        else:
                            items.append(Instruction(mn, [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
                    else:
                        if gf == 0:
                            if is_cmp_gp:
                                cb.last_cmp_ctx = _CC_CTX_REGMEM
                            items.append(Instruction(mn, [RegOp(rnames[rmod.decode(dec)]), RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 1:
                            iv = _dec_sint(dec, cb.sint_cmp if is_cmp_gp else cb.sint_mov, cb)  # type: ignore[arg-type]
                            if is_cmp_gp:
                                cb.last_cmp_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                            items.append(Instruction(mn, [ImmOp(IntLit(iv)), RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 2:
                            if is_cmp_gp:
                                cb.last_cmp_ctx = _CC_CTX_REGMEM
                            m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                            items.append(Instruction(mn, [m, RegOp(rnames[rmod.decode(dec)])]))
                        elif gf == 3:
                            if is_cmp_gp:
                                cb.last_cmp_ctx = _CC_CTX_REGMEM
                            r0_op = RegOp(rnames[rmod.decode(dec)])
                            m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                            items.append(Instruction(mn, [r0_op, m]))
                        else:
                            iv = _dec_sint(dec, cb.sint_cmp if is_cmp_gp else cb.sint_mov, cb)  # type: ignore[arg-type]
                            if is_cmp_gp:
                                cb.last_cmp_ctx = _CC_CTX_ZERO if iv == 0 else _CC_CTX_IMM
                            m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                            items.append(Instruction(mn, [ImmOp(IntLit(iv)), m]))
                elif xop == V3X_LOOP:
                    next_ctx = _V3_CTX_BRANCH
                    mn = V2_LOOP_OPS[cb.loop_op.decode(dec)]
                    t_idx = _v3_dec_branch_target(dec, cb, cur_i + 1, _BR_KIND_LOOP)
                    items.append(Instruction(mn, [_DeferredItemTarget(t_idx)]))
                elif xop == V3X_SETCC:
                    mn = CANON_SETCC_16[cb.cc4.decode(dec, cb.last_cmp_ctx)]
                    if cb.setcc_is_mem.decode(dec) == 0:
                        items.append(Instruction(mn, [RegOp(REG8_NAMES[cb.reg8.decode(dec)])]))
                    else:
                        items.append(Instruction(mn, [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
                elif xop == V3X_CMOVCC:
                    next_ctx = _V3_CTX_MOV
                    mn = CANON_CMOVCC_16[cb.cc4.decode(dec, cb.last_cmp_ctx)]
                    if cb.cmov_is_mem.decode(dec) == 0:
                        s_op: Operand = RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])  # type: ignore[arg-type]
                    else:
                        s_op = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                    d_op = RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])  # type: ignore[arg-type]
                    items.append(Instruction(mn, [s_op, d_op]))
                elif xop == V3X_ZERO_OP:
                    zmn = V2_ZERO_OPS[cb.zero_op.decode(dec)]
                    next_ctx = _V3_CTX_RET if zmn == "ret" else _V3_CTX_EXT
                    pc = cb.rep_pfx.decode(dec)
                    pfxs = [] if pc == 0 else [("rep", "repe", "repne")[pc - 1]]
                    if zmn == "int80":
                        items.append(Instruction("int", [ImmOp(IntLit(0x80))], pfxs))
                        cb.last_reg32 = 0
                    else:
                        items.append(Instruction(zmn, [], pfxs))
                        if zmn in ("cltd", "cwtl", "cbtw"):
                            cb.last_reg32 = 0
                        elif zmn in ("leave", "ret"):
                            cb.push_stack.clear()
                elif xop == V3X_FPU:
                    mn = V2_FPU_OPS[cb.fpu_op.decode(dec)]
                    is_fcmp = mn in ("fcomip", "fucomip")
                    if is_fcmp:
                        cb.last_cmp_ctx = _CC_CTX_FLOAT
                    next_ctx = _V3_CTX_CMP_TEST if is_fcmp else _V3_CTX_EXT
                    ff = cb.fpu_form.decode(dec)
                    if ff == 0:
                        items.append(Instruction(mn, []))
                    elif ff == 1:
                        items.append(Instruction(mn, [_v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)]))
                    elif ff == 2:
                        items.append(Instruction(mn, [RegOp(ST_NAMES[cb.reg_st.decode(dec)])]))
                    elif ff == 3:
                        items.append(Instruction(mn, [RegOp(ST_NAMES[cb.reg_st.decode(dec)]), RegOp("st(0)")]))
                    else:
                        items.append(Instruction(mn, [RegOp("st(0)"), RegOp(ST_NAMES[cb.reg_st.decode(dec)])]))
                elif xop == V3X_SSE:
                    mn = V2_SSE_OPS[cb.sse_op.decode(dec)]
                    is_scmp = mn in ("ucomiss", "ucomisd", "comiss", "comisd")
                    if is_scmp:
                        cb.last_cmp_ctx = _CC_CTX_FLOAT
                    next_ctx = _V3_CTX_CMP_TEST if is_scmp else _V3_CTX_EXT
                    sf = cb.sse_form.decode(dec)
                    if sf == 0:
                        items.append(Instruction(mn, [RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)]), RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])]))
                    elif sf == 1:
                        m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                        items.append(Instruction(mn, [m, RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])]))
                    elif sf == 2:
                        x0 = RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])
                        m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                        items.append(Instruction(mn, [x0, m]))
                    elif sf == 3:
                        r0_op = RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=False)])  # type: ignore[arg-type]
                        items.append(Instruction(mn, [r0_op, RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])]))
                    elif sf == 4:
                        x0 = RegOp(XMM_NAMES[cb.reg_xmm.decode(dec)])
                        items.append(Instruction(mn, [x0, RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])]))  # type: ignore[arg-type]
                    else:
                        m = _v3_dec_mem(dec, cb, data_locals, preserved_syms, local_prefix)
                        items.append(Instruction(mn, [m, RegOp(REG32_NAMES[_dec_reg32_mru(dec, cb, is_dst=True)])]))  # type: ignore[arg-type]
                elif xop == V3X_ALIGN:
                    aid = cb.align_dir.decode(dec)
                    d = (".balign", ".align", ".p2align")[aid]
                    al = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                    fl = _dec_expr_v2(dec, cb, data_locals, preserved_syms, local_prefix, True) if cb.bit_has_fill.decode(dec) else None  # type: ignore[arg-type]
                    items.append(AlignDir(d, al, fl))
                elif xop == V3X_GEN_INSN:
                    mid = cb.gen_mnem.decode(dec)
                    mn = STATIC_MNEMONICS[mid] if mid < len(STATIC_MNEMONICS) else _dec_id_str(dec, cb)  # type: ignore[arg-type]
                    pcnt = _dec_sint(dec, cb.sint_data, cb, use_mru=False)  # type: ignore[arg-type]
                    pfxs = []
                    for _ in range(pcnt):
                        pid = dec.decode_uniform(len(PREFIX_NAMES) + 1)
                        pfxs.append(PREFIX_NAMES[pid] if pid < len(PREFIX_NAMES) else _dec_id_str(dec, cb))  # type: ignore[arg-type]
                    ocnt = _dec_sint(dec, cb.sint_data, cb, use_mru=False)  # type: ignore[arg-type]
                    ops_list = [_dec_gen_op(dec, cb, data_locals, preserved_syms, local_prefix) for _ in range(ocnt)]  # type: ignore[arg-type]
                    items.append(Instruction(mn, ops_list, pfxs))
                elif xop == V3X_INSN_LZ:
                    mlen = cb.insn_lz_len.decode(dec) + 2
                    max_d0 = min(cur_i - mlen + 1, 64)
                    if max_d0 <= 16:
                        d0 = dec.decode_uniform(max_d0)
                    elif cb.bit_insn_lz_near.decode(dec):
                        d0 = dec.decode_uniform(16)
                    else:
                        d0 = dec.decode_uniform(max_d0 - 16) + 16
                    start = (cur_i - mlen) - d0
                    copied: list[Instruction] = []
                    for k in range(mlen):
                        src_st = items[start + k]
                        assert isinstance(src_st, Instruction)
                        nst = Instruction(src_st.mnemonic, list(src_st.operands), list(src_st.prefixes))
                        items.append(nst)
                        copied.append(nst)
                    _v3_replay_stack_ops(cb, copied)
                elif xop == V3X_INSN_TMPL_LZ:
                    mlen = cb.tmpl_lz_len.decode(dec) + 2
                    max_d0 = min(cur_i - mlen + 1, 64)
                    if max_d0 <= 16:
                        d0 = dec.decode_uniform(max_d0)
                    elif cb.bit_insn_lz_near.decode(dec):
                        d0 = dec.decode_uniform(16)
                    else:
                        d0 = dec.decode_uniform(max_d0 - 16) + 16
                    start = (cur_i - mlen) - d0
                    copied = []
                    tot_ops = 0
                    for k in range(mlen):
                        src_st = items[start + k]
                        assert isinstance(src_st, Instruction)
                        nst = Instruction(src_st.mnemonic, list(src_st.operands), list(src_st.prefixes))
                        copied.append(nst)
                        tot_ops += len(nst.operands)
                    flat_pos = dec.decode_uniform(tot_ops)
                    acc_ops = 0
                    for nst in copied:
                        if flat_pos < acc_ops + len(nst.operands):
                            po = flat_pos - acc_ops
                            oa = nst.operands[po]
                            ra = _reg32_id(oa)
                            if ra is not None:
                                rb = cb.reg32_dst.decode_excl(dec, 1 << ra)
                                nst.operands[po] = RegOp(REG32_NAMES[rb])
                            elif _imm_int_val(oa) is not None:
                                nst.operands[po] = ImmOp(IntLit(_dec_sint(dec, cb.sint_mov, cb)))  # type: ignore[arg-type]
                            elif _is_bare_sym_mem(oa) is not None:
                                ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                nst.operands[po] = MemOp(disp=ex)
                            else:
                                ex = _dec_sym_addend(dec, cb, data_locals, preserved_syms, local_prefix, True)  # type: ignore[arg-type]
                                nst.operands[po] = ImmOp(ex)
                            break
                        acc_ops += len(nst.operands)
                    items.extend(copied)
                    _v3_replay_stack_ops(cb, copied)
                else:
                    raise ValueError(f"Unknown V3 ext opcode {xop}")
            else:
                raise ValueError(f"Unknown V3 hot opcode {op}")

            prev_ctx = next_ctx

        # Reconstruct synthetic local labels at every referenced branch target position!
        needed_pos: set[int] = set()
        for st in items:
            if isinstance(st, Instruction):
                for op_item in st.operands:
                    if isinstance(op_item, _DeferredItemTarget):
                        needed_pos.add(op_item.item_idx)

        pos_to_name: dict[int, str] = {}
        synth_pos: dict[int, str] = {}
        for pos in sorted(needed_pos):
            if pos < len(items) and isinstance(items[pos], LabelDef):
                pos_to_name[pos] = items[pos].name
            else:
                nm = f"{local_prefix}{next_local_id[0]}"
                next_local_id[0] += 1
                pos_to_name[pos] = nm
                synth_pos[pos] = nm

        for st in items:
            if isinstance(st, Instruction) and st.operands:
                for idx_o, op_item in enumerate(st.operands):
                    if isinstance(op_item, _DeferredItemTarget):
                        st.operands[idx_o] = LabelTargetOp(SymRef(pos_to_name[op_item.item_idx]))

        for idx_s, st in enumerate(items):
            if idx_s in synth_pos:
                stmts.append(LabelDef(synth_pos[idx_s]))
            stmts.append(st)
        if len(items) in synth_pos:
            stmts.append(LabelDef(synth_pos[len(items)]))

    if has_other:
        olen = _dec_sint(dec, cb.sint_data, cb, use_mru=False)  # type: ignore[arg-type]
        obytes = bytes(dec.decode_bits(8) for _ in range(olen))
        stmts.extend(decode_micro_isa(obytes).statements)

    return Program(statements=stmts)


def encode_v4_range(
    prog: Program,
    *,
    tracker: list[float] | None = None,
) -> tuple[bytes, int]:
    """Encode canonicalized `Program` IR into `X86C v4` bit-level range-coded bytes."""
    return encode_v3_range(prog, tracker=tracker, v4=True)


def decode_v4_range(data: bytes, *, skip_leading_bits: int = 3) -> Program:
    """Decode an `X86C v4` range-coded `.x86c` buffer back into a `Program` IR."""
    return decode_v3_range(data, skip_leading_bits=skip_leading_bits, v4=True)


# ============================================================================
# 8. Public CompactResult & Adaptive Multi-Mode Container API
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
    mode_id: int = MODE_V2_RANGE
    micro_bytes: bytes = b""


def _compress_deflate_raw(payload: bytes) -> bytes:
    comp = zlib.compressobj(level=9, method=zlib.DEFLATED, wbits=-15, memLevel=9)
    return comp.compress(payload) + comp.flush()


def _decompress_deflate_raw(payload: bytes) -> bytes:
    decomp = zlib.decompressobj(wbits=-15)
    out = decomp.decompress(payload) + decomp.flush()
    if decomp.unused_data:
        raise ValueError("Trailing unused bytes in X86C deflate stream")
    return out


def encode_compact_with_stats(
    prog: Program,
    include_disasm: bool = True,
    *,
    preserve_labels: bool = False,
) -> CompactResult:
    """Encode a `Program` IR into `.x86c` compact machine code and return full statistics."""
    if preserve_labels:
        micro_res = encode_micro_isa(prog)
        micro_bytes = micro_res.micro_bytes
        candidates: list[tuple[int, bytes]] = [
            (MODE_V2_PRESERVE_RAW, bytes([HEADER_MAGIC_V2 | MODE_V2_PRESERVE_RAW]) + micro_bytes),
            (
                MODE_V2_PRESERVE_DEFLATE,
                bytes([HEADER_MAGIC_V2 | MODE_V2_PRESERVE_DEFLATE]) + _compress_deflate_raw(micro_bytes),
            ),
            (
                MODE_V2_PRESERVE_LZMA1,
                bytes([HEADER_MAGIC_V2 | MODE_V2_PRESERVE_LZMA1])
                + lzma.compress(micro_bytes, format=lzma.FORMAT_RAW, filters=_LZMA1_FILTERS),
            ),
        ]
        best_mode, final_data = min(candidates, key=lambda item: (len(item[1]), item[0]))
        disasm = disassemble_micro_isa(micro_bytes) if include_disasm else ""
        return CompactResult(
            data=final_data,
            raw_micro_isa_bytes=len(micro_bytes),
            final_bytes=len(final_data),
            mode_name=V2_MODE_NAMES[best_mode],
            idioms_fused=micro_res.idioms_fused,
            micro_disasm=disasm,
            mode_id=best_mode,
            micro_bytes=micro_bytes,
        )

    # Default canonical X86C v3/v2 adaptive mode (100% machine-code lossless, anti-regression!)
    canon_prog = canonicalize_program(prog)
    micro_res = encode_micro_isa(canon_prog)
    micro_bytes = micro_res.micro_bytes

    # Mode 8 (range-v4): 3-bit leading tag `111` (0xE0..0xFF, zero extra header byte!)
    # Mode 7 (range-v3): 2-bit leading tag `10`  (0x80..0xBF, zero extra header byte!)
    # Mode 0 (range-v2): 1-bit leading tag `0`   (0x00..0x7F, zero extra header byte!)
    # Evaluating all three guarantees len(final) <= len(v3) <= len(v2) on 100% of files!
    range_v4_data, range_v4_idioms = encode_v4_range(canon_prog)
    range_v3_data, range_v3_idioms = encode_v3_range(canon_prog)
    range_v2_data, range_v2_idioms = encode_v2_range(canon_prog)
    candidates = [
        (MODE_V4_RANGE, range_v4_data),
        (MODE_V3_RANGE, range_v3_data),
        (MODE_V2_RANGE, range_v2_data),
        (MODE_V2_DEFLATE, bytes([HEADER_MAGIC_V2 | MODE_V2_DEFLATE]) + _compress_deflate_raw(micro_bytes)),
        (
            MODE_V2_LZMA1,
            bytes([HEADER_MAGIC_V2 | MODE_V2_LZMA1])
            + lzma.compress(micro_bytes, format=lzma.FORMAT_RAW, filters=_LZMA1_FILTERS),
        ),
        (MODE_V2_RAW, bytes([HEADER_MAGIC_V2 | MODE_V2_RAW]) + micro_bytes),
    ]
    # Tie-break prefers range-v4 over range-v3 over range-v2 on equal byte counts
    _mode_prio = {
        MODE_V4_RANGE: 0,
        MODE_V3_RANGE: 1,
        MODE_V2_RANGE: 2,
        MODE_V2_DEFLATE: 3,
        MODE_V2_LZMA1: 4,
        MODE_V2_RAW: 5,
    }
    best_mode, final_data = min(candidates, key=lambda item: (len(item[1]), _mode_prio.get(item[0], 9)))
    disasm = disassemble_micro_isa(micro_bytes) if include_disasm else ""

    if best_mode == MODE_V4_RANGE:
        fused = range_v4_idioms
    elif best_mode == MODE_V3_RANGE:
        fused = range_v3_idioms
    elif best_mode == MODE_V2_RANGE:
        fused = range_v2_idioms
    else:
        fused = micro_res.idioms_fused

    return CompactResult(
        data=final_data,
        raw_micro_isa_bytes=len(micro_bytes),
        final_bytes=len(final_data),
        mode_name=V2_MODE_NAMES[best_mode],
        idioms_fused=fused,
        micro_disasm=disasm,
        mode_id=best_mode,
        micro_bytes=micro_bytes,
    )


def encode_compact(prog: Program, *, preserve_labels: bool = False) -> bytes:
    """Encode a `Program` IR into self-contained `.x86c` compact machine-code bytes."""
    return encode_compact_with_stats(prog, include_disasm=False, preserve_labels=preserve_labels).data


def decode_compact(data: bytes) -> Program:
    """Losslessly decode `.x86c` compact machine-code bytes back into a `Program` IR."""
    if not data:
        raise ValueError("Empty .x86c data")
    hdr = data[0]

    # Fast 1-bit tag: MSB == 0 (0x00..0x7F) -> Mode 0 (range-v2)
    if (hdr & 0x80) == 0:
        return decode_v2_range(data)

    # Fast 2-bit tag: top 2 bits == 10 (0x80..0xBF) -> Mode 7 (range-v3)
    if (hdr & 0xC0) == 0x80:
        return decode_v3_range(data, skip_leading_bits=2)

    # Fast 3-bit tag: top 3 bits == 111 (0xE0..0xFF) -> Mode 8 (range-v4)
    if (hdr & 0xE0) == 0xE0:
        return decode_v4_range(data, skip_leading_bits=3)

    magic = hdr & HEADER_MAGIC_MASK
    mode = hdr & 0x07
    body = data[1:]

    if magic == HEADER_MAGIC_V3:
        if mode == 0:
            return decode_v3_range(body, skip_leading_bits=2)
        raise ValueError(f"Unsupported X86C v3 container mode {mode}")

    if magic == HEADER_MAGIC_V2:
        if mode in (MODE_V2_DEFLATE, MODE_V2_PRESERVE_DEFLATE):
            return decode_micro_isa(_decompress_deflate_raw(body))
        if mode in (MODE_V2_LZMA1, MODE_V2_PRESERVE_LZMA1):
            return decode_micro_isa(lzma.decompress(body, format=lzma.FORMAT_RAW, filters=_LZMA1_FILTERS))
        if mode in (MODE_V2_RAW, MODE_V2_PRESERVE_RAW):
            return decode_micro_isa(body)
        raise ValueError(f"Unsupported X86C v2 container mode {mode}")

    if magic == HEADER_MAGIC_V1:
        if mode == 0:
            return decode_micro_isa(body)
        if mode == 3:
            return decode_micro_isa(_decompress_deflate_raw(body))
        if mode == 2:
            return decode_micro_isa(lzma.decompress(body, format=lzma.FORMAT_RAW, filters=_LZMA2_FILTERS))
        if mode == 4:
            return decode_micro_isa(lzma.decompress(body, format=lzma.FORMAT_RAW, filters=_LZMA1_FILTERS))
        raise ValueError(f"Unsupported legacy X86C v1 mode {mode}")

    raise ValueError(f"Invalid X86C container header byte 0x{hdr:02x}")


def profile_compact_bits(prog: Program, *, preserve_labels: bool = False) -> dict[str, object]:
    """Return a JSON-serializable bit/byte breakdown of `X86C` encoding by category.

    Categories returned:
      - `text_ops`: `.text` hot/ext opcodes, operand-form tags, cc4, LZ tags
      - `rodata_strings`: `.rodata` & `.asciz`/`.ascii` string blobs
      - `data_bss`: `.data` numeric/float arrays, `.bss` `.space`, `.balign`
      - `immediates`: instruction immediate constants
      - `registers`: GP32/GP16/GP8/XMM/ST register & LIFO/RAW recency bits
      - `memory_stack`: memory addressing shapes, displacements, stack slots
      - `symbols_branches`: symbol indices, addends, and branch target deltas/reuse
      - `header_flush`: container prefix, section/symbol header, arithmetic EOF flush
    """
    res = encode_compact_with_stats(prog, include_disasm=False, preserve_labels=preserve_labels)
    total_bytes = res.final_bytes
    total_bits = total_bytes * 8

    canon_prog = canonicalize_program(prog)
    tracker_v4 = [0.0] * _PROF_NUM_CATS
    v4_data, _ = encode_v4_range(canon_prog, tracker=tracker_v4)
    tracker_v3 = [0.0] * _PROF_NUM_CATS
    v3_data, _ = encode_v3_range(canon_prog, tracker=tracker_v3)
    v2_data, _ = encode_v2_range(canon_prog)
    v4_bytes = len(v4_data)
    v3_bytes = len(v3_data)
    v2_bytes = len(v2_data)
    tracker = tracker_v4 if res.mode_id == MODE_V4_RANGE else tracker_v3

    # Scale tracked Shannon bits proportionally if a fallback/preserve mode won
    # or if arithmetic coder rounding causes tracked Shannon bits to exceed total_bits.
    tracked_sum = sum(tracker)
    if res.mode_id in (MODE_V4_RANGE, MODE_V3_RANGE) and tracked_sum <= float(total_bits):
        residual = float(total_bits) - tracked_sum
        cat_bits = {
            "text_ops": tracker[_PROF_TEXT_OPS],
            "rodata_strings": tracker[_PROF_RODATA],
            "data_bss": tracker[_PROF_DATA_BSS],
            "immediates": tracker[_PROF_IMMS],
            "registers": tracker[_PROF_REGS],
            "memory_stack": tracker[_PROF_MEM_STACK],
            "symbols_branches": tracker[_PROF_SYMS_BRANCH],
            "header_flush": tracker[_PROF_HEADER] + residual,
        }
    else:
        scale = (float(total_bits) / tracked_sum) if tracked_sum > 0.0 else 0.0
        cat_bits = {
            "text_ops": tracker[_PROF_TEXT_OPS] * scale,
            "rodata_strings": tracker[_PROF_RODATA] * scale,
            "data_bss": tracker[_PROF_DATA_BSS] * scale,
            "immediates": tracker[_PROF_IMMS] * scale,
            "registers": tracker[_PROF_REGS] * scale,
            "memory_stack": tracker[_PROF_MEM_STACK] * scale,
            "symbols_branches": tracker[_PROF_SYMS_BRANCH] * scale,
            "header_flush": tracker[_PROF_HEADER] * scale,
        }
        # Reconcile floating-point rounding residual into header_flush
        cat_bits["header_flush"] = max(0.0, float(total_bits) - sum(v for k, v in cat_bits.items() if k != "header_flush"))

    denom = float(total_bits) if total_bits > 0 else 1.0
    out: dict[str, object] = {}
    for k, b in cat_bits.items():
        out[k] = {
            "bits": round(b, 2),
            "bytes": round(b / 8.0, 2),
            "pct": round(b * 100.0 / denom, 2),
        }
    out["total_bytes"] = total_bytes
    out["total_bits"] = total_bits
    out["mode_name"] = res.mode_name
    out["v2_bytes"] = v2_bytes
    out["v3_bytes"] = v3_bytes
    out["v4_bytes"] = v4_bytes
    return out


def encode_asm_to_compact(asm_text: str, *, preserve_labels: bool = False) -> bytes:
    """Parse AT&T x86-32 assembly source text and encode it directly into `.x86c` bytes."""
    return encode_compact(parse_asm(asm_text), preserve_labels=preserve_labels)


def decode_compact_to_asm(data: bytes) -> str:
    """Losslessly decode `.x86c` bytes back into deterministic AT&T x86-32 assembly text."""
    return format_asm(decode_compact(data))
