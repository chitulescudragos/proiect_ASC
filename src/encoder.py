"""Pure-Python 32-bit x86 (IA-32 / AT&T) Multi-Pass Machine Code Encoder.

Assembles `Program` IR into `EncodedProgram` with iterative branch relaxation,
section/symbol tracking, `.equ`/`=` `.`-relative expression evaluation, ModR/M+SIB
addressing, x87 FPU, SSE/SSE2, and GNU `as --32` byte-exact relocations.

Uses ONLY Python 3 standard library — zero external packages, zero subprocess calls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import struct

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
from src.x86_tables import (
    ALU_OPS,
    BIT_TEST_OPS,
    FIXED_ZERO_OP_INSNS,
    GRP3_UNARY_OPS,
    LOOP_REL8_OPS,
    MOVX_OPS,
    PREFIX_BYTES,
    SCALE_BITS,
    SEG_PREFIX,
    SHIFT_OPS,
    SSE_BIDIR_MOVES,
    SSE_R32M32_TO_XMM_OPS,
    SSE_RM_TO_XMM_OPS,
    SSE_XMM_TO_R32_OPS,
    X87_ARITH_REG_OPS,
    X87_MEM_OPS,
    X87_SINGLE_ST_OPS,
    gas_code_align_padding,
    gp_reg_size,
    normalize_reg_name,
    parse_cmovcc,
    parse_jcc,
    parse_setcc,
    reg_info,
)

# ELF32 i386 relocation type codes
R_386_32 = 1
R_386_PC32 = 2

CANONICAL_SECTIONS = (".text", ".data", ".bss", ".rodata")

_GP_UNSIZED_ROOTS: frozenset[str] = frozenset(
    set(ALU_OPS)
    | set(SHIFT_OPS)
    | set(GRP3_UNARY_OPS)
    | set(BIT_TEST_OPS)
    | {
        "mov",
        "lea",
        "xchg",
        "test",
        "inc",
        "dec",
        "push",
        "pop",
        "bsf",
        "bsr",
        "popcnt",
        "shld",
        "shrd",
        "xadd",
        "cmpxchg",
        "bswap",
    }
)


class EncodeError(ValueError):
    """Raised when an assembly statement or instruction cannot be encoded."""


# ---------------------------------------------------------------------------
# Output Data Structures
# ---------------------------------------------------------------------------


@dataclass
class RelocationEntry:
    """Single ELF32 REL relocation record (in-place addend stored in target section)."""

    section: str
    offset: int
    r_type: int  # R_386_32 (1) or R_386_PC32 (2)
    symbol: str
    is_section_sym: bool = False
    addend: int = 0

    @property
    def type_name(self) -> str:
        if self.r_type == R_386_32:
            return "R_386_32"
        if self.r_type == R_386_PC32:
            return "R_386_PC32"
        return f"R_386_{self.r_type}"


@dataclass
class SymbolEntry:
    """Resolved symbol table entry for ELF32 `.symtab` generation."""

    name: str
    section: str | None  # ".text"/".data"/".bss"/".rodata", "*ABS*", or None (UND)
    value: int = 0
    size: int = 0
    binding: str = "LOCAL"  # "LOCAL" | "GLOBAL" | "WEAK"
    visibility: str = "DEFAULT"  # "DEFAULT" | "HIDDEN"
    sym_type: str = "NOTYPE"  # "NOTYPE" | "FUNC" | "OBJECT"


@dataclass
class ListingItem:
    """Human-readable hex listing row for `EncodedProgram.to_hex_listing()`."""

    section: str
    offset: int
    raw_bytes: bytes
    text: str
    is_label: bool = False
    relocs: list[RelocationEntry] = field(default_factory=list)


@dataclass
class EncodedProgram:
    """Complete assembled 32-bit x86 program across all sections with symbols & relocations."""

    sections: dict[str, bytes]
    bss_size: int = 0
    section_aligns: dict[str, int] = field(default_factory=dict)
    symbols: list[SymbolEntry] = field(default_factory=list)
    relocations: list[RelocationEntry] = field(default_factory=list)
    listing_items: list[ListingItem] = field(default_factory=list)

    def text_bytes(self) -> bytes:
        """Return raw `.text` machine code bytes."""
        return self.sections.get(".text", b"")

    def all_section_bytes(self) -> dict[str, bytes]:
        """Return mapping of initialized section names to raw byte payloads."""
        out = {
            ".text": self.sections.get(".text", b""),
            ".data": self.sections.get(".data", b""),
            ".rodata": self.sections.get(".rodata", b""),
        }
        for k, v in self.sections.items():
            if k not in out and k != ".bss":
                out[k] = v
        return out

    def _normalized_reloc_key(self) -> list[tuple[str, int, int, str]]:
        return sorted((r.section, r.offset, r.r_type, r.symbol) for r in self.relocations)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, EncodedProgram):
            return NotImplemented
        return (
            self.all_section_bytes() == other.all_section_bytes()
            and self.bss_size == other.bss_size
            and self._normalized_reloc_key() == other._normalized_reloc_key()
        )

    def to_hex_listing(self) -> str:
        """Format an `objdump -dr`-style hexadecimal machine code & data listing."""
        lines: list[str] = ["file format elf32-i386", ""]

        by_sec: dict[str, list[ListingItem]] = {}
        for item in self.listing_items:
            by_sec.setdefault(item.section, []).append(item)

        # 1. Code section (.text)
        text_data = self.sections.get(".text", b"")
        if text_data or ".text" in by_sec:
            lines.append("Disassembly of section .text:")
            items = by_sec.get(".text", [])
            has_any_label = any(it.is_label for it in items)
            if not has_any_label and text_data:
                lines.append("\n00000000 <.text>:")
            for it in items:
                if it.is_label:
                    lines.append(f"\n{it.offset:08x} <{it.text}>:")
                    continue
                b = it.raw_bytes
                if not b:
                    continue
                first_chunk = b[:7]
                hex_col = " ".join(f"{x:02x}" for x in first_chunk)
                lines.append(f"  {it.offset:2x}:\t{hex_col:<21s}\t{it.text}")
                pos = 7
                while pos < len(b):
                    chunk = b[pos : pos + 7]
                    hex_col = " ".join(f"{x:02x}" for x in chunk)
                    lines.append(f"  {it.offset + pos:2x}:\t{hex_col}")
                    pos += 7
                for rel in it.relocs:
                    lines.append(f"\t\t\t{rel.offset:x}: {rel.type_name}\t{rel.symbol}")
            lines.append("")

        # 2. Data / Rodata sections
        for sec_name in (".data", ".rodata"):
            blob = self.sections.get(sec_name, b"")
            sec_rels = [r for r in self.relocations if r.section == sec_name]
            if not blob and not sec_rels:
                continue
            lines.append(f"Contents of section {sec_name} ({len(blob)} bytes):")
            for off in range(0, len(blob), 16):
                chunk = blob[off : off + 16]
                groups = [chunk[i : i + 4].hex() for i in range(0, len(chunk), 4)]
                while len(groups) < 4:
                    groups.append("        ")
                ascii_col = "".join(chr(c) if 32 <= c < 127 else "." for c in chunk)
                lines.append(f" {off:04x} {' '.join(f'{g:<8s}' for g in groups)}  {ascii_col}")
            for rel in sec_rels:
                lines.append(f"  reloc {rel.offset:04x}: {rel.type_name}\t{rel.symbol}")
            lines.append("")

        # 3. BSS summary
        if self.bss_size > 0:
            lines.append(f"Section .bss: {self.bss_size} bytes (SHT_NOBITS)")
            lines.append("")

        return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Section-Aware Affine Expression Evaluator
# ---------------------------------------------------------------------------


@dataclass
class _AsmVal:
    """Affine value `const + sum(coeff * sym)` before final section cancellation."""

    const: int
    terms: dict[str, int] = field(default_factory=dict)


def _c_div(a: int, b: int) -> int:
    if b == 0:
        raise EncodeError("Division by zero in assembly expression")
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def _c_mod(a: int, b: int) -> int:
    if b == 0:
        raise EncodeError("Modulo by zero in assembly expression")
    return a - _c_div(a, b) * b


def _to_signed(val: int, size_bytes: int) -> int:
    bits = size_bytes * 8
    mask = (1 << bits) - 1
    u = val & mask
    sign_bit = 1 << (bits - 1)
    return u - (1 << bits) if (u & sign_bit) else u


def _fits_imm8s(val: int, size_bytes: int) -> bool:
    s = _to_signed(val, size_bytes)
    return -128 <= s <= 127


def _pack_imm(val: int, size_bytes: int) -> bytes:
    if size_bytes == 1:
        return bytes([val & 0xFF])
    if size_bytes == 2:
        return struct.pack("<H", val & 0xFFFF)
    if size_bytes == 4:
        return struct.pack("<I", val & 0xFFFFFFFF)
    if size_bytes == 8:
        return struct.pack("<Q", val & 0xFFFFFFFFFFFFFFFF)
    raise EncodeError(f"Unsupported immediate width: {size_bytes}")


def _format_operand_for_listing(op: Operand) -> str:
    if isinstance(op, RegOp):
        return f"%{normalize_reg_name(op.name)}"
    if isinstance(op, ImmOp):
        return f"${_format_expr_brief(op.expr)}"
    if isinstance(op, MemOp):
        seg = f"%{normalize_reg_name(op.seg)}:" if op.seg else ""
        disp = _format_expr_brief(op.disp) if op.disp is not None else ""
        if op.base is None and op.index is None:
            return f"{seg}{disp or '0'}"
        b = f"%{normalize_reg_name(op.base)}" if op.base else ""
        if op.index is None:
            return f"{seg}{disp}({b})"
        idx = f"%{normalize_reg_name(op.index)}"
        if op.scale == 1:
            return f"{seg}{disp}({b},{idx})"
        return f"{seg}{disp}({b},{idx},{op.scale})"
    if isinstance(op, IndirectOp):
        return f"*{_format_operand_for_listing(op.target)}"
    if isinstance(op, LabelTargetOp):
        return _format_expr_brief(op.expr)
    return repr(op)


def _format_expr_brief(expr: Expr | None) -> str:
    if expr is None:
        return ""
    if isinstance(expr, IntLit):
        return hex(expr.value) if abs(expr.value) >= 16 else str(expr.value)
    if isinstance(expr, FloatLit):
        return expr.raw or str(expr.value)
    if isinstance(expr, SymRef):
        return expr.name
    if isinstance(expr, UnaryOp):
        return f"({expr.op}{_format_expr_brief(expr.operand)})"
    if isinstance(expr, BinOp):
        return f"({_format_expr_brief(expr.left)}{expr.op}{_format_expr_brief(expr.right)})"
    return str(expr)


# ---------------------------------------------------------------------------
# Assembler Core (Iterative Branch & Forward-Symbol Relaxation)
# ---------------------------------------------------------------------------


class _Assembler:
    def __init__(self, program: Program) -> None:
        self.program = program

        # Pass 0: collect symbol binding / visibility / type declarations and defined names
        self.global_syms: set[str] = set()
        self.weak_syms: set[str] = set()
        self.forced_local_syms: set[str] = set()
        self.hidden_syms: set[str] = set()
        self.sym_types: dict[str, str] = {}
        self.defined_labels: set[str] = set()
        self.defined_equs: set[str] = set()
        self.symbol_order: list[str] = []
        self._seen_sym_order: set[str] = set()

        for st in program.statements:
            if isinstance(st, LabelDef):
                self.defined_labels.add(st.name)
                self._note_symbol(st.name)
            elif isinstance(st, EquDir):
                self.defined_equs.add(st.name)
                self._note_symbol(st.name)
            elif isinstance(st, GlobalDir):
                self.global_syms.add(st.symbol)
                self._note_symbol(st.symbol)
            elif isinstance(st, VisibilityDir):
                d = st.directive.lower()
                if d == ".hidden":
                    for a in st.args:
                        self.hidden_syms.add(a)
                        self._note_symbol(a)
                elif d == ".weak":
                    for a in st.args:
                        self.weak_syms.add(a)
                        self._note_symbol(a)
                elif d == ".local":
                    for a in st.args:
                        self.forced_local_syms.add(a)
                        self._note_symbol(a)
                elif d in (".globl", ".global"):
                    for a in st.args:
                        self.global_syms.add(a)
                        self._note_symbol(a)
                elif d == ".type" and len(st.args) >= 2:
                    sname = st.args[0]
                    tattr = st.args[1].lstrip("@%").lower()
                    if "func" in tattr:
                        self.sym_types[sname] = "FUNC"
                    elif "object" in tattr:
                        self.sym_types[sname] = "OBJECT"

        # Branch relaxation state: stmt_index -> True if relaxed to 32-bit displacement
        self.branch_is_long: dict[int, bool] = {}

        # Converged symbol locations across passes
        self.prev_label_locs: dict[str, tuple[str, int]] = {}
        self.prev_equ_vals: dict[str, _AsmVal] = {}

    def _note_symbol(self, name: str) -> None:
        if name != "." and name not in self._seen_sym_order:
            self._seen_sym_order.add(name)
            self.symbol_order.append(name)

    def _binding_of(self, name: str) -> str:
        if name in self.forced_local_syms:
            return "LOCAL"
        if name in self.weak_syms:
            return "WEAK"
        if name in self.global_syms:
            return "GLOBAL"
        return "LOCAL"

    def _is_global_or_weak(self, name: str) -> bool:
        return self._binding_of(name) in ("GLOBAL", "WEAK")

    # ------------------------------------------------------------------
    # Expression evaluation with same-section symbol cancellation
    # ------------------------------------------------------------------

    def _lookup_sym_loc(
        self,
        name: str,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
    ) -> tuple[str, int] | None:
        if name == ".":
            return (cur_sec, cur_off)
        if name in live_labels:
            return live_labels[name]
        if name in self.prev_label_locs:
            return self.prev_label_locs[name]
        return None

    def _cancel_same_section_terms(
        self,
        val: _AsmVal,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
    ) -> _AsmVal:
        """Cancel pairs/groups of symbols belonging to the same defined section."""
        if not val.terms:
            return val

        # Group defined terms by section
        by_sec: dict[str, list[tuple[str, int, int]]] = {}
        unknown_terms: dict[str, int] = {}
        for sym, coeff in val.terms.items():
            if coeff == 0:
                continue
            loc = self._lookup_sym_loc(sym, cur_sec, cur_off, live_labels)
            if loc is None:
                unknown_terms[sym] = coeff
            else:
                by_sec.setdefault(loc[0], []).append((sym, coeff, loc[1]))

        new_const = val.const
        new_terms: dict[str, int] = dict(unknown_terms)

        for _sec, entries in by_sec.items():
            net_weight = sum(c for _s, c, _o in entries)
            if net_weight == 0:
                # Complete cancellation inside this section (e.g. `. - s` or `end - start`)!
                for _s, c, off in entries:
                    new_const += c * off
            elif net_weight == 1 and len(entries) > 1:
                # E.g. `sym_keep + (end - start)` in same section: keep one +1 symbol, fold rest
                kept_sym: str | None = None
                for s, c, off in entries:
                    if kept_sym is None and c > 0 and s != ".":
                        kept_sym = s
                        if c > 1:
                            new_const += (c - 1) * off
                    elif kept_sym is None and c > 0:
                        kept_sym = s
                        if c > 1:
                            new_const += (c - 1) * off
                    else:
                        new_const += c * off
                if kept_sym is not None:
                    new_terms[kept_sym] = 1
                else:
                    for s, c, _o in entries:
                        new_terms[s] = c
            else:
                for s, c, _o in entries:
                    new_terms[s] = c

        return _AsmVal(const=new_const, terms=new_terms)

    def _eval_expr_val(
        self,
        expr: Expr,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved_equ_zero: bool,
    ) -> _AsmVal:
        if isinstance(expr, IntLit):
            return _AsmVal(const=expr.value)
        if isinstance(expr, FloatLit):
            raise EncodeError(f"Unexpected floating-point literal in integer expression: {expr!r}")
        if isinstance(expr, SymRef):
            name = expr.name
            if name in live_equs:
                v = live_equs[name]
                return _AsmVal(const=v.const, terms=dict(v.terms))
            if name in self.prev_equ_vals:
                v = self.prev_equ_vals[name]
                return _AsmVal(const=v.const, terms=dict(v.terms))
            if allow_unresolved_equ_zero and name in self.defined_equs and name not in self.defined_labels:
                return _AsmVal(const=0)
            return _AsmVal(const=0, terms={name: 1})
        if isinstance(expr, UnaryOp):
            inner = self._cancel_same_section_terms(
                self._eval_expr_val(expr.operand, cur_sec, cur_off, live_labels, live_equs, allow_unresolved_equ_zero),
                cur_sec,
                cur_off,
                live_labels,
            )
            if not inner.terms:
                if expr.op == "+":
                    return _AsmVal(const=+inner.const)
                if expr.op == "-":
                    return _AsmVal(const=-inner.const)
                if expr.op == "~":
                    return _AsmVal(const=~inner.const)
                if expr.op == "!":
                    return _AsmVal(const=0 if inner.const else 1)
                raise EncodeError(f"Unsupported unary op {expr.op!r}")
            if expr.op == "+":
                return inner
            if expr.op == "-":
                return self._cancel_same_section_terms(
                    _AsmVal(const=-inner.const, terms={k: -v for k, v in inner.terms.items()}),
                    cur_sec,
                    cur_off,
                    live_labels,
                )
            raise EncodeError(f"Cannot apply unary {expr.op!r} to relocatable symbol {inner.terms!r}")
        if isinstance(expr, BinOp):
            lv = self._cancel_same_section_terms(
                self._eval_expr_val(expr.left, cur_sec, cur_off, live_labels, live_equs, allow_unresolved_equ_zero),
                cur_sec,
                cur_off,
                live_labels,
            )
            rv = self._cancel_same_section_terms(
                self._eval_expr_val(expr.right, cur_sec, cur_off, live_labels, live_equs, allow_unresolved_equ_zero),
                cur_sec,
                cur_off,
                live_labels,
            )
            if not lv.terms and not rv.terms:
                a, b = lv.const, rv.const
                op = expr.op
                if op == "+":
                    return _AsmVal(const=a + b)
                if op == "-":
                    return _AsmVal(const=a - b)
                if op == "*":
                    return _AsmVal(const=a * b)
                if op == "/":
                    return _AsmVal(const=_c_div(a, b))
                if op == "%":
                    return _AsmVal(const=_c_mod(a, b))
                if op == "<<":
                    return _AsmVal(const=a << b)
                if op == ">>":
                    return _AsmVal(const=a >> b)
                if op == "&":
                    return _AsmVal(const=a & b)
                if op == "|":
                    return _AsmVal(const=a | b)
                if op == "^":
                    return _AsmVal(const=a ^ b)
                if op == "==":
                    return _AsmVal(const=-1 if a == b else 0)
                if op == "!=":
                    return _AsmVal(const=-1 if a != b else 0)
                if op == "<":
                    return _AsmVal(const=-1 if a < b else 0)
                if op == "<=":
                    return _AsmVal(const=-1 if a <= b else 0)
                if op == ">":
                    return _AsmVal(const=-1 if a > b else 0)
                if op == ">=":
                    return _AsmVal(const=-1 if a >= b else 0)
                raise EncodeError(f"Unsupported binary op {op!r}")

            if expr.op == "+":
                merged: dict[str, int] = dict(lv.terms)
                for k, c in rv.terms.items():
                    nc = merged.get(k, 0) + c
                    if nc == 0:
                        merged.pop(k, None)
                    else:
                        merged[k] = nc
                return self._cancel_same_section_terms(
                    _AsmVal(const=lv.const + rv.const, terms=merged),
                    cur_sec,
                    cur_off,
                    live_labels,
                )
            if expr.op == "-":
                merged = dict(lv.terms)
                for k, c in rv.terms.items():
                    nc = merged.get(k, 0) - c
                    if nc == 0:
                        merged.pop(k, None)
                    else:
                        merged[k] = nc
                return self._cancel_same_section_terms(
                    _AsmVal(const=lv.const - rv.const, terms=merged),
                    cur_sec,
                    cur_off,
                    live_labels,
                )
            if expr.op == "*":
                if not rv.terms:
                    if rv.const == 0:
                        return _AsmVal(const=0)
                    return self._cancel_same_section_terms(
                        _AsmVal(
                            const=lv.const * rv.const,
                            terms={k: v * rv.const for k, v in lv.terms.items()},
                        ),
                        cur_sec,
                        cur_off,
                        live_labels,
                    )
                if not lv.terms:
                    if lv.const == 0:
                        return _AsmVal(const=0)
                    return self._cancel_same_section_terms(
                        _AsmVal(
                            const=lv.const * rv.const,
                            terms={k: v * lv.const for k, v in rv.terms.items()},
                        ),
                        cur_sec,
                        cur_off,
                        live_labels,
                    )
            if allow_unresolved_equ_zero:
                return _AsmVal(const=0)
            raise EncodeError(f"Non-linear relocatable expression {expr!r}")
        raise EncodeError(f"Unknown expression node: {expr!r}")

    def _eval_const_int(
        self,
        expr: Expr,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved: bool,
    ) -> int:
        v = self._cancel_same_section_terms(
            self._eval_expr_val(expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved),
            cur_sec,
            cur_off,
            live_labels,
        )
        if v.terms:
            if allow_unresolved:
                return v.const
            raise EncodeError(f"Expected constant expression, got unresolved symbols {v.terms!r} in {expr!r}")
        return v.const

    def _eval_float(
        self,
        expr: Expr,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved: bool,
    ) -> float:
        if isinstance(expr, FloatLit):
            return float(expr.value)
        if isinstance(expr, UnaryOp) and expr.op in ("+", "-"):
            sub = self._eval_float(expr.operand, cur_sec, cur_off, live_labels, live_equs, allow_unresolved)
            return -sub if expr.op == "-" else +sub
        return float(self._eval_const_int(expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved))

    def _resolve_abs_expr(
        self,
        expr: Expr,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved: bool,
    ) -> tuple[int, str | None, bool]:
        """Resolve `expr` for an absolute value/immediate/displacement.

        Returns `(in_place_int, reloc_symbol_or_None, is_section_sym)`:
          - Pure constant `C` -> `(C, None, False)`
          - Local label `L` defined in `sec` at `off` + `A` -> `(off + A, sec, True)`
          - Global/weak/undefined symbol `S` + `A` -> `(A, S, False)`
        """
        v = self._cancel_same_section_terms(
            self._eval_expr_val(expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved),
            cur_sec,
            cur_off,
            live_labels,
        )
        if not v.terms:
            return (v.const, None, False)
        if len(v.terms) != 1:
            if allow_unresolved:
                return (v.const, None, False)
            raise EncodeError(f"Cannot emit single ELF32 relocation for multi-symbol expression {expr!r}")
        sym_name, coeff = next(iter(v.terms.items()))
        if coeff != 1:
            if allow_unresolved:
                return (v.const, None, False)
            raise EncodeError(f"Unsupported symbol multiplier {coeff} for {sym_name!r} in {expr!r}")

        if sym_name == ".":
            return (cur_off + v.const, cur_sec, True)

        self._note_symbol(sym_name)
        loc = self._lookup_sym_loc(sym_name, cur_sec, cur_off, live_labels)
        if loc is not None and not self._is_global_or_weak(sym_name):
            # Local defined symbol -> R_386_32 against section symbol with addend = sym.offset + A
            return (loc[1] + v.const, loc[0], True)
        # Global, weak, or undefined external symbol -> R_386_32 against named symbol with addend = A
        if loc is None and sym_name in self.defined_labels and allow_unresolved:
            # Forward local label during Pass 1 sizing: still takes a 32-bit relocatable slot!
            return (v.const, sym_name, False)
        return (v.const, sym_name, False)

    def _resolve_target_sym(
        self,
        expr: Expr,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved: bool,
    ) -> tuple[str | None, int]:
        """Resolve branch/call target expression to `(sym_name | None, int_addend)`."""
        v = self._cancel_same_section_terms(
            self._eval_expr_val(expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved),
            cur_sec,
            cur_off,
            live_labels,
        )
        if not v.terms:
            return (None, v.const)
        if len(v.terms) == 1:
            sname, coeff = next(iter(v.terms.items()))
            if coeff == 1:
                if sname != ".":
                    self._note_symbol(sname)
                return (sname, v.const)
        if allow_unresolved:
            return ("__unresolved__", 0)
        raise EncodeError(f"Unsupported branch/call target expression: {expr!r}")

    # ------------------------------------------------------------------
    # ModR/M + SIB Addressing Mode Encoder
    # ------------------------------------------------------------------

    def _encode_rm(
        self,
        reg_field: int,
        rm_op: Operand,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved: bool,
    ) -> tuple[bytes, bytes, tuple[int, str, bool] | None]:
        """Encode `rm_op` with `reg_field` (0..7).

        Returns `(seg_prefix_bytes, modrm_sib_disp_bytes, disp_reloc)` where
        `disp_reloc` is `(offset_within_modrm_bytes, target_symbol, is_section_sym)`.
        """
        if isinstance(rm_op, RegOp):
            _, rcode = reg_info(rm_op.name)
            modrm = (0b11 << 6) | ((reg_field & 7) << 3) | (rcode & 7)
            return (b"", bytes([modrm]), None)

        if not isinstance(rm_op, MemOp):
            raise EncodeError(f"Expected register or memory r/m operand, got {rm_op!r}")

        seg_bytes = b""
        if rm_op.seg:
            sname = normalize_reg_name(rm_op.seg)
            if sname not in SEG_PREFIX:
                raise EncodeError(f"Unknown segment register {rm_op.seg!r}")
            seg_bytes = bytes([SEG_PREFIX[sname]])

        base_name = normalize_reg_name(rm_op.base) if rm_op.base else None
        index_name = normalize_reg_name(rm_op.index) if rm_op.index else None
        scale = rm_op.scale if rm_op.scale is not None else 1
        if scale not in SCALE_BITS:
            raise EncodeError(f"Invalid SIB scale {scale!r} (must be 1, 2, 4, or 8)")
        ss = SCALE_BITS[scale]

        if index_name == "esp":
            raise EncodeError("%esp cannot be used as a SIB index register")

        if rm_op.disp is None:
            disp_val = 0
            reloc_info: tuple[str, bool] | None = None
        else:
            disp_val, rsym, r_is_sec = self._resolve_abs_expr(
                rm_op.disp, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            reloc_info = (rsym, r_is_sec) if rsym is not None else None

        # 1. Direct disp32 without base or index
        if base_name is None and index_name is None:
            modrm = (0b00 << 6) | ((reg_field & 7) << 3) | 0b101
            out = bytes([modrm]) + struct.pack("<I", disp_val & 0xFFFFFFFF)
            rel = (1, reloc_info[0], reloc_info[1]) if reloc_info else None
            return (seg_bytes, out, rel)

        # 2. SIB index-only `disp(,%index,scale)` -> mod=00, rm=100, base=101 + disp32
        if base_name is None and index_name is not None:
            rcls, idx_code = reg_info(index_name)
            if rcls != "r32":
                raise EncodeError(f"32-bit SIB index must be 32-bit GP register, got {rm_op.index!r}")
            modrm = (0b00 << 6) | ((reg_field & 7) << 3) | 0b100
            sib = (ss << 6) | ((idx_code & 7) << 3) | 0b101
            out = bytes([modrm, sib]) + struct.pack("<I", disp_val & 0xFFFFFFFF)
            rel = (2, reloc_info[0], reloc_info[1]) if reloc_info else None
            return (seg_bytes, out, rel)

        # 3. Base register present (with or without index)
        assert base_name is not None
        bcls, base_code = reg_info(base_name)
        if bcls != "r32":
            raise EncodeError(f"32-bit base register expected, got {rm_op.base!r}")

        sdisp = _to_signed(disp_val, 4)
        if reloc_info is not None:
            mod = 0b10
        elif sdisp == 0 and base_code != 5:  # %ebp requires disp8=0
            mod = 0b00
        elif -128 <= sdisp <= 127:
            mod = 0b01
        else:
            mod = 0b10

        need_sib = (index_name is not None) or (base_code == 4)  # %esp requires SIB
        if need_sib:
            if index_name is None:
                idx_code = 4
                sib_ss = 0
            else:
                icls, idx_code = reg_info(index_name)
                if icls != "r32":
                    raise EncodeError(f"32-bit SIB index expected, got {rm_op.index!r}")
                sib_ss = ss
            modrm = (mod << 6) | ((reg_field & 7) << 3) | 0b100
            sib = (sib_ss << 6) | ((idx_code & 7) << 3) | (base_code & 7)
            hdr = bytes([modrm, sib])
        else:
            modrm = (mod << 6) | ((reg_field & 7) << 3) | (base_code & 7)
            hdr = bytes([modrm])

        if mod == 0b00:
            return (seg_bytes, hdr, None)
        if mod == 0b01:
            return (seg_bytes, hdr + bytes([sdisp & 0xFF]), None)
        rel = (len(hdr), reloc_info[0], reloc_info[1]) if reloc_info else None
        return (seg_bytes, hdr + struct.pack("<I", disp_val & 0xFFFFFFFF), rel)

    # ------------------------------------------------------------------
    # Single Instruction Encoder
    # ------------------------------------------------------------------

    def _split_gp_mnemonic(self, mnem: str, ops: list[Operand]) -> tuple[str, int | None]:
        """Split a GP mnemonic into `(root, explicit_size_bytes | None)` safely."""
        if mnem in _GP_UNSIZED_ROOTS:
            return (mnem, None)
        if len(mnem) > 1 and mnem[-1] in ("b", "w", "l") and mnem[:-1] in _GP_UNSIZED_ROOTS:
            sz = 1 if mnem[-1] == "b" else (2 if mnem[-1] == "w" else 4)
            return (mnem[:-1], sz)
        return (mnem, None)

    def _infer_gp_size(
        self,
        explicit_sz: int | None,
        ops: list[Operand],
        default_sz: int | None = None,
        skip_first_if_cl: bool = False,
    ) -> int:
        if explicit_sz is not None:
            return explicit_sz
        check_ops = ops[1:] if (skip_first_if_cl and len(ops) >= 2) else ops
        for op in check_ops:
            if isinstance(op, RegOp):
                rcls, _ = reg_info(op.name)
                sz = gp_reg_size(rcls)
                if sz is not None:
                    return sz
        if default_sz is not None:
            return default_sz
        raise EncodeError(f"Ambiguous operand size for operands {ops!r}")

    def _encode_instruction(
        self,
        stmt_idx: int,
        insn: Instruction,
        cur_sec: str,
        cur_off: int,
        live_labels: dict[str, tuple[str, int]],
        live_equs: dict[str, _AsmVal],
        allow_unresolved: bool,
    ) -> tuple[bytes, list[RelocationEntry], bool]:
        """Encode one `Instruction`.

        Returns `(encoded_bytes, relocations, branch_promoted_to_long)`.
        """
        mnem = insn.mnemonic.strip().lower()
        ops = insn.operands

        # 0. Explicit instruction prefixes (`rep`, `repe`, `repne`, `lock`, `data16`, ...)
        ext_prefixes = bytearray()
        for p in insn.prefixes:
            pl = p.strip().lower()
            if pl not in PREFIX_BYTES:
                raise EncodeError(f"Unknown instruction prefix {p!r}")
            ext_prefixes.append(PREFIX_BYTES[pl])

        # Standalone prefix written as a 0-operand instruction (e.g. `rep`)
        if not ops and mnem in PREFIX_BYTES:
            ext_prefixes.append(PREFIX_BYTES[mnem])
            return (bytes(ext_prefixes), [], False)

        def finish(
            body: bytes,
            seg_pref: bytes = b"",
            opsize_16: bool = False,
            mandatory_pref: bytes = b"",
            relocs: list[tuple[int, int, str, bool]] | None = None,
        ) -> tuple[bytes, list[RelocationEntry], bool]:
            # Prefix ordering matching GNU as: [ext_prefixes (rep/lock)] + [seg_pref] + [0x66] + [mandatory_pref] + body
            p16 = b"\x66" if (opsize_16 and 0x66 not in ext_prefixes) else b""
            header = bytes(ext_prefixes) + seg_pref + p16 + mandatory_pref
            total = header + body
            out_rels: list[RelocationEntry] = []
            if relocs:
                for body_rel_off, r_type, r_sym, r_is_sec in relocs:
                    abs_off = cur_off + len(header) + body_rel_off
                    addend_val, = struct.unpack_from("<i", total, len(header) + body_rel_off)
                    out_rels.append(
                        RelocationEntry(
                            section=cur_sec,
                            offset=abs_off,
                            r_type=r_type,
                            symbol=r_sym,
                            is_section_sym=r_is_sec,
                            addend=addend_val,
                        )
                    )
            return (total, out_rels, False)

        # 1. Zero-operand fixed instructions (note: `movsd` with 2 operands is SSE2, handled below!)
        if not ops and mnem in FIXED_ZERO_OP_INSNS:
            return finish(FIXED_ZERO_OP_INSNS[mnem])

        # Special 0-op `int3`
        if not ops and mnem == "int3":
            return finish(b"\xCC")

        # `ret $imm16` / `retl $imm16` / `retw $imm16`
        if mnem in ("ret", "retl", "retw") and len(ops) == 1 and isinstance(ops[0], ImmOp):
            imm_val = self._eval_const_int(ops[0].expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved)
            return finish(b"\xC2" + _pack_imm(imm_val, 2), opsize_16=(mnem == "retw"))

        # `int $imm8` (`int $3` -> `0xCC`, else `0xCD ib`)
        if mnem == "int" and len(ops) == 1 and isinstance(ops[0], ImmOp):
            imm_val = self._eval_const_int(ops[0].expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved)
            if (imm_val & 0xFF) == 3 and imm_val == 3:
                return finish(b"\xCC")
            return finish(bytes([0xCD, imm_val & 0xFF]))

        # 2. Control flow: `jmp`, `jcc`, `loop*`/`jecxz`, `call`
        jcc_code = parse_jcc(mnem)
        if mnem in ("jmp", "jmpl") or jcc_code is not None:
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand, got {ops!r}")
            op0 = ops[0]
            # Indirect `jmp *op` (only valid for unconditional jmp)
            if isinstance(op0, IndirectOp):
                if jcc_code is not None:
                    raise EncodeError(f"Conditional jump {mnem} cannot be indirect")
                seg_p, rm_b, drel = self._encode_rm(
                    4, op0.target, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(b"\xFF" + rm_b, seg_pref=seg_p, relocs=rels)

            target_expr = op0.expr if isinstance(op0, (LabelTargetOp, ImmOp)) else (
                op0.disp if isinstance(op0, MemOp) and op0.base is None and op0.index is None and op0.disp is not None else None
            )
            if target_expr is None:
                raise EncodeError(f"Unsupported branch target operand {op0!r}")

            tsym, tadd = self._resolve_target_sym(
                target_expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            tloc = self._lookup_sym_loc(tsym, cur_sec, cur_off, live_labels) if tsym else (cur_sec, 0)

            # Undefined symbol or cross-section symbol -> MUST be 32-bit PC-relative with R_386_PC32
            external_or_cross = False
            if tsym is not None:
                if tsym not in self.defined_labels and tsym != ".":
                    external_or_cross = True
                elif tloc is not None and tloc[0] != cur_sec:
                    external_or_cross = True

            is_long = self.branch_is_long.get(stmt_idx, False) or external_or_cross

            if not is_long:
                # Optimistic short branch: 2 bytes (+ prefixes).
                # Do NOT promote mid-pass against stale `prev_label_locs`: record
                # this candidate and check reachability after the pass finishes so
                # `cur_off` and `target_off` always come from the same layout pass.
                short_len = len(ext_prefixes) + 2
                opc = 0xEB if jcc_code is None else (0x70 + jcc_code)
                if tloc is not None and tloc[0] == cur_sec:
                    target_off = (tloc[1] if tsym else 0) + tadd
                    rel = target_off - (cur_off + short_len)
                    if -128 <= rel <= 127:
                        return (bytes(ext_prefixes) + bytes([opc, rel & 0xFF]), [], False)
                return (bytes(ext_prefixes) + bytes([opc, 0]), [], (stmt_idx, cur_sec, cur_off, short_len, tsym, tadd))

            if external_or_cross:
                self.branch_is_long[stmt_idx] = True

            # Long branch: `E9 rel32` (5 bytes) or `0F 8x rel32` (6 bytes)
            hdr_bytes = b"\xE9" if jcc_code is None else bytes([0x0F, 0x80 + jcc_code])
            insn_len = len(ext_prefixes) + len(hdr_bytes) + 4

            if not external_or_cross and tloc is not None and tloc[0] == cur_sec:
                # Intra-section defined target (GNU `as` resolves `jmp`/`jcc` even to `.globl` symbols!)
                target_off = (tloc[1] if tsym else 0) + tadd
                rel32 = target_off - (cur_off + insn_len)
                return (bytes(ext_prefixes) + hdr_bytes + struct.pack("<i", rel32), [], False)

            if not external_or_cross and allow_unresolved:
                return (bytes(ext_prefixes) + hdr_bytes + b"\x00\x00\x00\x00", [], False)

            # Emit R_386_PC32 relocation
            assert tsym is not None
            if tloc is not None and not self._is_global_or_weak(tsym):
                # Cross-section local symbol
                addend_in_place = tloc[1] + tadd - 4
                rsym_name, r_is_sec = tloc[0], True
            else:
                addend_in_place = tadd - 4
                rsym_name, r_is_sec = tsym, False

            rel_off = cur_off + len(ext_prefixes) + len(hdr_bytes)
            rel_entry = RelocationEntry(
                section=cur_sec,
                offset=rel_off,
                r_type=R_386_PC32,
                symbol=rsym_name,
                is_section_sym=r_is_sec,
                addend=addend_in_place,
            )
            return (
                bytes(ext_prefixes) + hdr_bytes + struct.pack("<i", addend_in_place),
                [rel_entry],
                False,
            )

        if mnem in LOOP_REL8_OPS:
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 target operand")
            op0 = ops[0]
            target_expr = op0.expr if isinstance(op0, (LabelTargetOp, ImmOp)) else (
                op0.disp if isinstance(op0, MemOp) and op0.disp is not None else None
            )
            if target_expr is None:
                raise EncodeError(f"Invalid {mnem} target {op0!r}")
            addr16 = b"\x67" if mnem == "jcxz" else b""
            opc = LOOP_REL8_OPS[mnem]
            insn_len = len(ext_prefixes) + len(addr16) + 2
            tsym, tadd = self._resolve_target_sym(
                target_expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            tloc = self._lookup_sym_loc(tsym, cur_sec, cur_off, live_labels) if tsym else (cur_sec, 0)
            if tloc is None or tloc[0] != cur_sec:
                if allow_unresolved:
                    return (bytes(ext_prefixes) + addr16 + bytes([opc, 0]), [], False)
                raise EncodeError(f"{mnem} target {tsym!r} must be in the same section")
            target_off = (tloc[1] if tsym else 0) + tadd
            rel = target_off - (cur_off + insn_len)
            if not allow_unresolved and not (-128 <= rel <= 127):
                raise EncodeError(f"{mnem} displacement {rel} out of 8-bit range [-128, 127]")
            return (bytes(ext_prefixes) + addr16 + bytes([opc, rel & 0xFF]), [], False)

        if mnem in ("call", "calll", "callw"):
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand, got {ops!r}")
            op0 = ops[0]
            is16 = mnem == "callw"
            if isinstance(op0, IndirectOp):
                seg_p, rm_b, drel = self._encode_rm(
                    2, op0.target, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(b"\xFF" + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

            target_expr = op0.expr if isinstance(op0, (LabelTargetOp, ImmOp)) else (
                op0.disp if isinstance(op0, MemOp) and op0.base is None and op0.index is None and op0.disp is not None else None
            )
            if target_expr is None:
                raise EncodeError(f"Unsupported call target {op0!r}")

            tsym, tadd = self._resolve_target_sym(
                target_expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            tloc = self._lookup_sym_loc(tsym, cur_sec, cur_off, live_labels) if tsym else (cur_sec, 0)

            # GNU `as --32` rule for `call`:
            # Local symbol in SAME section -> direct PC-relative offset, NO relocation.
            # Global/weak symbol (even in same section and even `.hidden`!), cross-section, or undefined -> R_386_PC32!
            is_local_same_sec = (
                (tsym is None)
                or (
                    tsym == "."
                )
                or (
                    tsym in self.defined_labels
                    and not self._is_global_or_weak(tsym)
                    and (tloc is None or tloc[0] == cur_sec)
                )
            )
            if is_local_same_sec:
                if tloc is None and allow_unresolved:
                    return finish(b"\xE8\x00\x00\x00\x00", opsize_16=is16)
                assert tloc is not None
                p16_len = 1 if (is16 and 0x66 not in ext_prefixes) else 0
                insn_len = len(ext_prefixes) + p16_len + 5
                target_off = (tloc[1] if tsym else 0) + tadd
                rel32 = target_off - (cur_off + insn_len)
                return finish(b"\xE8" + struct.pack("<i", rel32), opsize_16=is16)

            assert tsym is not None
            if tloc is not None and not self._is_global_or_weak(tsym):
                addend_in_place = tloc[1] + tadd - 4
                rsym_name, r_is_sec = tloc[0], True
            else:
                addend_in_place = tadd - 4
                rsym_name, r_is_sec = tsym, False
            return finish(
                b"\xE8" + struct.pack("<i", addend_in_place),
                opsize_16=is16,
                relocs=[(1, R_386_PC32, rsym_name, r_is_sec)],
            )

        # 3. `setcc` (`0F 90+cc /0`)
        setcc_code = parse_setcc(mnem)
        if setcc_code is not None:
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand")
            if isinstance(ops[0], RegOp) and reg_info(ops[0].name)[0] != "r8":
                raise EncodeError(f"{mnem} requires an 8-bit register or memory operand")
            seg_p, rm_b, drel = self._encode_rm(
                0, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([0x0F, 0x90 + setcc_code]) + rm_b, seg_pref=seg_p, relocs=rels)

        # 4. `cmovcc` (`[66] 0F 40+cc /r`)
        cmov_info = parse_cmovcc(mnem)
        if cmov_info is not None:
            cc_code, exp_sz = cmov_info
            if len(ops) != 2 or not isinstance(ops[1], RegOp):
                raise EncodeError(f"{mnem} expects `r/m, %reg`")
            sz = self._infer_gp_size(exp_sz, [ops[1]])
            if sz not in (2, 4):
                raise EncodeError(f"{mnem} supports only 16-bit or 32-bit operands")
            _, dst_code = reg_info(ops[1].name)
            seg_p, rm_b, drel = self._encode_rm(
                dst_code, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(
                bytes([0x0F, 0x40 + cc_code]) + rm_b,
                seg_pref=seg_p,
                opsize_16=(sz == 2),
                relocs=rels,
            )

        # 5. `movzbl`/`movzwl`/`movzbw`/`movsbl`/`movswl`/`movsbw` (+ `movzx`/`movsx`)
        if mnem in MOVX_OPS or mnem in ("movzx", "movsx"):
            if len(ops) != 2 or not isinstance(ops[1], RegOp):
                raise EncodeError(f"{mnem} expects `src_rm, %dst_reg`")
            dst_cls, dst_code = reg_info(ops[1].name)
            dst_sz_actual = gp_reg_size(dst_cls)
            if mnem in MOVX_OPS:
                opc2, _src_sz, dst_sz = MOVX_OPS[mnem]
            else:
                if dst_sz_actual not in (2, 4) or not isinstance(ops[0], RegOp):
                    raise EncodeError(f"{mnem} without size suffix requires two register operands")
                src_sz = gp_reg_size(reg_info(ops[0].name)[0])
                dst_sz = dst_sz_actual
                if src_sz == 1:
                    opc2 = 0xB6 if mnem == "movzx" else 0xBE
                elif src_sz == 2 and dst_sz == 4:
                    opc2 = 0xB7 if mnem == "movzx" else 0xBF
                else:
                    raise EncodeError(f"Invalid operand sizes for {mnem}")
            seg_p, rm_b, drel = self._encode_rm(
                dst_code, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(
                bytes([0x0F, opc2]) + rm_b,
                seg_pref=seg_p,
                opsize_16=(dst_sz == 2),
                relocs=rels,
            )

        # 6. x87 FPU instructions
        if mnem in X87_MEM_OPS and len(ops) == 1 and isinstance(ops[0], MemOp):
            esc, ext = X87_MEM_OPS[mnem]
            seg_p, rm_b, drel = self._encode_rm(
                ext, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([esc]) + rm_b, seg_pref=seg_p, relocs=rels)

        if mnem in X87_SINGLE_ST_OPS:
            esc, base_b, def_idx = X87_SINGLE_ST_OPS[mnem]
            if len(ops) == 0 and def_idx is not None:
                return finish(bytes([esc, base_b + def_idx]))
            if len(ops) == 1 and isinstance(ops[0], RegOp) and reg_info(ops[0].name)[0] == "st":
                _, idx = reg_info(ops[0].name)
                return finish(bytes([esc, base_b + idx]))
            if (
                len(ops) == 2
                and isinstance(ops[0], RegOp)
                and isinstance(ops[1], RegOp)
                and reg_info(ops[0].name)[0] == "st"
                and reg_info(ops[1].name)[0] == "st"
            ):
                _, i0 = reg_info(ops[0].name)
                _, i1 = reg_info(ops[1].name)
                idx = i0 if i1 == 0 else i1
                return finish(bytes([esc, base_b + idx]))

        if mnem in ("faddp", "fmulp", "fsubp", "fsubrp", "fdivp", "fdivrp"):
            _, _, de_base = X87_ARITH_REG_OPS[mnem[:-1]]
            if len(ops) == 0:
                return finish(bytes([0xDE, de_base + 1]))
            if len(ops) == 1 and isinstance(ops[0], RegOp):
                _, idx = reg_info(ops[0].name)
                return finish(bytes([0xDE, de_base + idx]))
            if len(ops) == 2 and isinstance(ops[0], RegOp) and isinstance(ops[1], RegOp):
                _, i0 = reg_info(ops[0].name)
                _, i1 = reg_info(ops[1].name)
                if i0 != 0:
                    raise EncodeError(f"{mnem} first operand must be %st(0), got {ops[0]!r}")
                return finish(bytes([0xDE, de_base + i1]))

        if mnem in X87_ARITH_REG_OPS:
            d8_b, dc_b, de_b = X87_ARITH_REG_OPS[mnem]
            if len(ops) == 0:
                return finish(bytes([0xDE, de_b + 1]))
            if len(ops) == 1 and isinstance(ops[0], MemOp):
                # Unsized memory float defaults to 32-bit float (`fadds` etc.) in GAS
                esc, ext = X87_MEM_OPS[mnem + "s"]
                seg_p, rm_b, drel = self._encode_rm(
                    ext, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([esc]) + rm_b, seg_pref=seg_p, relocs=rels)
            if len(ops) == 1 and isinstance(ops[0], RegOp):
                _, idx = reg_info(ops[0].name)
                return finish(bytes([0xD8, d8_b + idx]))
            if len(ops) == 2 and isinstance(ops[0], RegOp) and isinstance(ops[1], RegOp):
                _, i0 = reg_info(ops[0].name)
                _, i1 = reg_info(ops[1].name)
                if i1 == 0:
                    return finish(bytes([0xD8, d8_b + i0]))
                if i0 == 0:
                    return finish(bytes([0xDC, dc_b + i1]))
                raise EncodeError(f"{mnem} requires one operand to be %st(0)")

        # 7. SSE / SSE2 / MMX instructions
        if mnem in SSE_BIDIR_MOVES and len(ops) == 2:
            mpref, load_op, store_op = SSE_BIDIR_MOVES[mnem]
            src, dst = ops[0], ops[1]
            if isinstance(dst, RegOp) and reg_info(dst.name)[0] == "xmm":
                _, dst_code = reg_info(dst.name)
                if isinstance(src, RegOp) and reg_info(src.name)[0] == "xmm":
                    _, src_code = reg_info(src.name)
                    modrm = 0xC0 | (dst_code << 3) | src_code
                    return finish(bytes([0x0F, load_op, modrm]), mandatory_pref=mpref)
                seg_p, rm_b, drel = self._encode_rm(
                    dst_code, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, load_op]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)
            if isinstance(src, RegOp) and reg_info(src.name)[0] == "xmm" and isinstance(dst, MemOp):
                _, src_code = reg_info(src.name)
                seg_p, rm_b, drel = self._encode_rm(
                    src_code, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, store_op]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)
            raise EncodeError(f"Invalid operands for {mnem}: {ops!r}")

        if mnem == "movq" and len(ops) == 2:
            src, dst = ops[0], ops[1]
            if isinstance(dst, RegOp) and reg_info(dst.name)[0] == "xmm":
                _, dst_code = reg_info(dst.name)
                if isinstance(src, RegOp) and reg_info(src.name)[0] == "xmm":
                    _, src_code = reg_info(src.name)
                    return finish(bytes([0x0F, 0x7E, 0xC0 | (dst_code << 3) | src_code]), mandatory_pref=b"\xF3")
                seg_p, rm_b, drel = self._encode_rm(
                    dst_code, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, 0x7E]) + rm_b, seg_pref=seg_p, mandatory_pref=b"\xF3", relocs=rels)
            if isinstance(src, RegOp) and reg_info(src.name)[0] == "xmm" and isinstance(dst, MemOp):
                _, src_code = reg_info(src.name)
                seg_p, rm_b, drel = self._encode_rm(
                    src_code, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, 0xD6]) + rm_b, seg_pref=seg_p, mandatory_pref=b"\x66", relocs=rels)

        if mnem in ("movd", "movdl") and len(ops) == 2:
            src, dst = ops[0], ops[1]
            # r/m32 -> %xmm / %mm (0F 6E)
            if isinstance(dst, RegOp) and reg_info(dst.name)[0] in ("xmm", "mm"):
                dcls, dcode = reg_info(dst.name)
                mpref = b"\x66" if dcls == "xmm" else b""
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, 0x6E]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)
            # %xmm / %mm -> r/m32 (0F 7E)
            if isinstance(src, RegOp) and reg_info(src.name)[0] in ("xmm", "mm"):
                scls, scode = reg_info(src.name)
                mpref = b"\x66" if scls == "xmm" else b""
                seg_p, rm_b, drel = self._encode_rm(
                    scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, 0x7E]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)
            raise EncodeError(f"Invalid operands for {mnem}: {ops!r}")

        if mnem in SSE_RM_TO_XMM_OPS and len(ops) == 2:
            mpref, opc2 = SSE_RM_TO_XMM_OPS[mnem]
            src, dst = ops[0], ops[1]
            if not isinstance(dst, RegOp) or reg_info(dst.name)[0] != "xmm":
                raise EncodeError(f"{mnem} destination must be an %xmm register, got {dst!r}")
            _, dst_code = reg_info(dst.name)
            if isinstance(src, RegOp) and reg_info(src.name)[0] == "xmm":
                _, src_code = reg_info(src.name)
                modrm = 0xC0 | (dst_code << 3) | src_code
                return finish(bytes([0x0F, opc2, modrm]), mandatory_pref=mpref)
            seg_p, rm_b, drel = self._encode_rm(
                dst_code, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([0x0F, opc2]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)

        if mnem in SSE_R32M32_TO_XMM_OPS and len(ops) == 2:
            mpref, opc2 = SSE_R32M32_TO_XMM_OPS[mnem]
            src, dst = ops[0], ops[1]
            if not isinstance(dst, RegOp) or reg_info(dst.name)[0] != "xmm":
                raise EncodeError(f"{mnem} destination must be %xmm, got {dst!r}")
            _, dst_code = reg_info(dst.name)
            seg_p, rm_b, drel = self._encode_rm(
                dst_code, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([0x0F, opc2]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)

        if mnem in SSE_XMM_TO_R32_OPS and len(ops) == 2:
            mpref, opc2 = SSE_XMM_TO_R32_OPS[mnem]
            src, dst = ops[0], ops[1]
            if not isinstance(dst, RegOp) or reg_info(dst.name)[0] != "r32":
                raise EncodeError(f"{mnem} destination must be 32-bit GP register, got {dst!r}")
            _, dst_code = reg_info(dst.name)
            if isinstance(src, RegOp) and reg_info(src.name)[0] == "xmm":
                _, src_code = reg_info(src.name)
                return finish(bytes([0x0F, opc2, 0xC0 | (dst_code << 3) | src_code]), mandatory_pref=mpref)
            seg_p, rm_b, drel = self._encode_rm(
                dst_code, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([0x0F, opc2]) + rm_b, seg_pref=seg_p, mandatory_pref=mpref, relocs=rels)

        # 8. General-purpose instructions (split root & optional b/w/l suffix)
        root, exp_sz = self._split_gp_mnemonic(mnem, ops)

        # 8a. `mov`
        if root == "mov":
            if len(ops) != 2:
                raise EncodeError(f"{mnem} expects 2 operands")
            src, dst = ops[0], ops[1]
            sz = self._infer_gp_size(exp_sz, ops)
            is16 = sz == 2

            # `%al/%ax/%eax` <-> displacement-only `moffs32` (`A0..A3`)
            if (
                isinstance(src, MemOp)
                and src.base is None
                and src.index is None
                and src.disp is not None
                and isinstance(dst, RegOp)
                and reg_info(dst.name)[1] == 0
                and gp_reg_size(reg_info(dst.name)[0]) == sz
            ):
                seg_p = bytes([SEG_PREFIX[normalize_reg_name(src.seg)]]) if src.seg else b""
                dval, rsym, rsec = self._resolve_abs_expr(
                    src.disp, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0xA0 if sz == 1 else 0xA1
                rels = [(1, R_386_32, rsym, rsec)] if rsym else None
                return finish(bytes([opc]) + _pack_imm(dval, 4), seg_pref=seg_p, opsize_16=is16, relocs=rels)

            if (
                isinstance(dst, MemOp)
                and dst.base is None
                and dst.index is None
                and dst.disp is not None
                and isinstance(src, RegOp)
                and reg_info(src.name)[1] == 0
                and gp_reg_size(reg_info(src.name)[0]) == sz
            ):
                seg_p = bytes([SEG_PREFIX[normalize_reg_name(dst.seg)]]) if dst.seg else b""
                dval, rsym, rsec = self._resolve_abs_expr(
                    dst.disp, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0xA2 if sz == 1 else 0xA3
                rels = [(1, R_386_32, rsym, rsec)] if rsym else None
                return finish(bytes([opc]) + _pack_imm(dval, 4), seg_pref=seg_p, opsize_16=is16, relocs=rels)

            # `$imm, %reg` (`B0+r ib` / `[66] B8+r iw/id`)
            if isinstance(src, ImmOp) and isinstance(dst, RegOp):
                _, rcode = reg_info(dst.name)
                ival, rsym, rsec = self._resolve_abs_expr(
                    src.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                if rsym and sz != 4:
                    raise EncodeError(f"32-bit relocatable immediate requires 32-bit destination in {mnem}")
                opc = (0xB0 + rcode) if sz == 1 else (0xB8 + rcode)
                rels = [(1, R_386_32, rsym, rsec)] if rsym else None
                return finish(bytes([opc]) + _pack_imm(ival, sz), opsize_16=is16, relocs=rels)

            # `$imm, mem` (`C6 /0 ib` / `[66] C7 /0 iw/id`)
            if isinstance(src, ImmOp) and isinstance(dst, MemOp):
                seg_p, rm_b, drel = self._encode_rm(
                    0, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                ival, rsym, rsec = self._resolve_abs_expr(
                    src.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0xC6 if sz == 1 else 0xC7
                rels_list: list[tuple[int, int, str, bool]] = []
                if drel:
                    rels_list.append((1 + drel[0], R_386_32, drel[1], drel[2]))
                if rsym:
                    if sz != 4:
                        raise EncodeError(f"32-bit relocatable immediate requires movl in {mnem}")
                    rels_list.append((1 + len(rm_b), R_386_32, rsym, rsec))
                return finish(
                    bytes([opc]) + rm_b + _pack_imm(ival, sz),
                    seg_pref=seg_p,
                    opsize_16=is16,
                    relocs=rels_list or None,
                )

            # `%reg, r/m` (`88/89 /r`) — GNU `as` also uses this when BOTH are registers!
            if isinstance(src, RegOp):
                scls, scode = reg_info(src.name)
                if scls == "seg":
                    seg_p, rm_b, drel = self._encode_rm(
                        scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                    )
                    rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                    return finish(b"\x8C" + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)
                if isinstance(dst, RegOp) and reg_info(dst.name)[0] == "seg":
                    _, seg_code = reg_info(dst.name)
                    seg_p, rm_b, _ = self._encode_rm(
                        seg_code, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                    )
                    return finish(b"\x8E" + rm_b, seg_pref=seg_p)
                seg_p, rm_b, drel = self._encode_rm(
                    scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0x88 if sz == 1 else 0x89
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

            # `mem, %reg` (`8A/8B /r`)
            if isinstance(src, MemOp) and isinstance(dst, RegOp):
                dcls, dcode = reg_info(dst.name)
                if dcls == "seg":
                    seg_p, rm_b, drel = self._encode_rm(
                        dcode, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                    )
                    rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                    return finish(b"\x8E" + rm_b, seg_pref=seg_p, relocs=rels)
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0x8A if sz == 1 else 0x8B
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

            raise EncodeError(f"Unsupported mov operand combination: {ops!r}")

        # 8b. `lea` (`[66] 8D /r`)
        if root == "lea":
            if len(ops) != 2 or not isinstance(ops[0], MemOp) or not isinstance(ops[1], RegOp):
                raise EncodeError(f"{mnem} expects `mem, %reg`")
            sz = self._infer_gp_size(exp_sz, [ops[1]])
            if sz not in (2, 4):
                raise EncodeError(f"{mnem} requires 16-bit or 32-bit destination register")
            _, dcode = reg_info(ops[1].name)
            seg_p, rm_b, drel = self._encode_rm(
                dcode, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(b"\x8D" + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)

        # 8c. `push` / `pop`
        if root == "push":
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand")
            op0 = ops[0]
            sz = self._infer_gp_size(exp_sz, ops, default_sz=4)
            if sz not in (2, 4):
                raise EncodeError(f"{mnem} supports 16-bit or 32-bit operands")
            is16 = sz == 2
            if isinstance(op0, RegOp):
                rcls, rcode = reg_info(op0.name)
                if rcls == "seg":
                    seg_push = {0: b"\x06", 1: b"\x0E", 2: b"\x16", 3: b"\x1E", 4: b"\x0F\xA0", 5: b"\x0F\xA8"}
                    return finish(seg_push[rcode], opsize_16=is16)
                return finish(bytes([0x50 + rcode]), opsize_16=is16)
            if isinstance(op0, ImmOp):
                ival, rsym, rsec = self._resolve_abs_expr(
                    op0.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                if rsym is None and _fits_imm8s(ival, sz):
                    return finish(bytes([0x6A, _to_signed(ival, sz) & 0xFF]), opsize_16=is16)
                if rsym and sz != 4:
                    raise EncodeError("Relocatable push immediate requires 32-bit pushl")
                rels = [(1, R_386_32, rsym, rsec)] if rsym else None
                return finish(b"\x68" + _pack_imm(ival, sz), opsize_16=is16, relocs=rels)
            if isinstance(op0, MemOp):
                seg_p, rm_b, drel = self._encode_rm(
                    6, op0, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(b"\xFF" + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)
            raise EncodeError(f"Unsupported push operand {op0!r}")

        if root == "pop":
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand")
            op0 = ops[0]
            sz = self._infer_gp_size(exp_sz, ops, default_sz=4)
            if sz not in (2, 4):
                raise EncodeError(f"{mnem} supports 16-bit or 32-bit operands")
            is16 = sz == 2
            if isinstance(op0, RegOp):
                rcls, rcode = reg_info(op0.name)
                if rcls == "seg":
                    seg_pop = {0: b"\x07", 2: b"\x17", 3: b"\x1F", 4: b"\x0F\xA1", 5: b"\x0F\xA9"}
                    return finish(seg_pop[rcode], opsize_16=is16)
                return finish(bytes([0x58 + rcode]), opsize_16=is16)
            if isinstance(op0, MemOp):
                seg_p, rm_b, drel = self._encode_rm(
                    0, op0, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(b"\x8F" + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)
            raise EncodeError(f"Unsupported pop operand {op0!r}")

        # 8d. `xchg`
        if root == "xchg":
            if len(ops) != 2:
                raise EncodeError(f"{mnem} expects 2 operands")
            sz = self._infer_gp_size(exp_sz, ops)
            is16 = sz == 2
            src, dst = ops[0], ops[1]
            # Short 1-byte `90+r` form when both are 16/32-bit registers and either is %ax/%eax
            if sz in (2, 4) and isinstance(src, RegOp) and isinstance(dst, RegOp):
                _, c0 = reg_info(src.name)
                _, c1 = reg_info(dst.name)
                if c0 == 0:
                    return finish(bytes([0x90 + c1]), opsize_16=is16)
                if c1 == 0:
                    return finish(bytes([0x90 + c0]), opsize_16=is16)
            opc = 0x86 if sz == 1 else 0x87
            if isinstance(src, RegOp):
                _, scode = reg_info(src.name)
                seg_p, rm_b, drel = self._encode_rm(
                    scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
            elif isinstance(dst, RegOp):
                _, dcode = reg_info(dst.name)
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
            else:
                raise EncodeError(f"{mnem} cannot exchange two memory operands")
            rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

        # 8e. Standard ALU (`add, or, adc, sbb, and, sub, xor, cmp`)
        if root in ALU_OPS:
            if len(ops) != 2:
                raise EncodeError(f"{mnem} expects 2 operands")
            alu_idx = ALU_OPS[root]
            base_opc = alu_idx * 8
            sz = self._infer_gp_size(exp_sz, ops)
            is16 = sz == 2
            src, dst = ops[0], ops[1]

            if isinstance(src, ImmOp):
                ival, rsym, rsec = self._resolve_abs_expr(
                    src.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                # 16/32-bit sign-extended imm8 (`83 /idx ib`) — GNU `as` prefers this EVEN for `%ax`/`%eax`!
                if sz in (2, 4) and rsym is None and _fits_imm8s(ival, sz):
                    seg_p, rm_b, drel = self._encode_rm(
                        alu_idx, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                    )
                    rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                    imm_b = bytes([_to_signed(ival, sz) & 0xFF])
                    return finish(b"\x83" + rm_b + imm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

                # Accumulator short encoding (`04 ib` for `%al`, `[66] 05 iw/id` for `%ax`/`%eax`)
                if isinstance(dst, RegOp) and reg_info(dst.name)[1] == 0:
                    if rsym and sz != 4:
                        raise EncodeError(f"Relocatable immediate requires 32-bit {root}l")
                    opc = (base_opc + 4) if sz == 1 else (base_opc + 5)
                    rels = [(1, R_386_32, rsym, rsec)] if rsym else None
                    return finish(bytes([opc]) + _pack_imm(ival, sz), opsize_16=is16, relocs=rels)

                # General `80 /idx ib` (8-bit) or `[66] 81 /idx iw/id` (16/32-bit)
                seg_p, rm_b, drel = self._encode_rm(
                    alu_idx, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0x80 if sz == 1 else 0x81
                rels_list = []
                if drel:
                    rels_list.append((1 + drel[0], R_386_32, drel[1], drel[2]))
                if rsym:
                    if sz != 4:
                        raise EncodeError(f"Relocatable immediate requires 32-bit {root}l")
                    rels_list.append((1 + len(rm_b), R_386_32, rsym, rsec))
                return finish(
                    bytes([opc]) + rm_b + _pack_imm(ival, sz),
                    seg_pref=seg_p,
                    opsize_16=is16,
                    relocs=rels_list or None,
                )

            # `%reg, r/m` (`base+0` / `base+1`) — GNU `as` always chooses this for `%reg, %reg`!
            if isinstance(src, RegOp):
                _, scode = reg_info(src.name)
                seg_p, rm_b, drel = self._encode_rm(
                    scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = (base_opc + 0) if sz == 1 else (base_opc + 1)
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

            # `mem, %reg` (`base+2` / `base+3`)
            if isinstance(src, MemOp) and isinstance(dst, RegOp):
                _, dcode = reg_info(dst.name)
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = (base_opc + 2) if sz == 1 else (base_opc + 3)
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

            raise EncodeError(f"Unsupported ALU operands for {mnem}: {ops!r}")

        # 8f. `test` (note: NO imm8s sign-extended encoding exists in x86!)
        if root == "test":
            if len(ops) != 2:
                raise EncodeError(f"{mnem} expects 2 operands")
            sz = self._infer_gp_size(exp_sz, ops)
            is16 = sz == 2
            src, dst = ops[0], ops[1]

            if isinstance(src, ImmOp):
                ival, rsym, rsec = self._resolve_abs_expr(
                    src.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                if isinstance(dst, RegOp) and reg_info(dst.name)[1] == 0:
                    opc = 0xA8 if sz == 1 else 0xA9
                    rels = [(1, R_386_32, rsym, rsec)] if rsym else None
                    return finish(bytes([opc]) + _pack_imm(ival, sz), opsize_16=is16, relocs=rels)
                seg_p, rm_b, drel = self._encode_rm(
                    0, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc = 0xF6 if sz == 1 else 0xF7
                rels_list = []
                if drel:
                    rels_list.append((1 + drel[0], R_386_32, drel[1], drel[2]))
                if rsym:
                    rels_list.append((1 + len(rm_b), R_386_32, rsym, rsec))
                return finish(
                    bytes([opc]) + rm_b + _pack_imm(ival, sz),
                    seg_pref=seg_p,
                    opsize_16=is16,
                    relocs=rels_list or None,
                )

            opc = 0x84 if sz == 1 else 0x85
            if isinstance(src, RegOp):
                _, scode = reg_info(src.name)
                seg_p, rm_b, drel = self._encode_rm(
                    scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
            elif isinstance(dst, RegOp):
                _, dcode = reg_info(dst.name)
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, src, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
            else:
                raise EncodeError(f"{mnem} cannot test two memory operands")
            rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

        # 8g. `inc` / `dec` (`[66] 40+r` / `48+r` for 16/32-bit reg, `FE/FF` for 8-bit or mem)
        if root in ("inc", "dec"):
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand")
            sz = self._infer_gp_size(exp_sz, ops)
            is16 = sz == 2
            is_dec = root == "dec"
            if sz in (2, 4) and isinstance(ops[0], RegOp):
                _, rcode = reg_info(ops[0].name)
                base = 0x48 if is_dec else 0x40
                return finish(bytes([base + rcode]), opsize_16=is16)
            ext = 1 if is_dec else 0
            opc = 0xFE if sz == 1 else 0xFF
            seg_p, rm_b, drel = self._encode_rm(
                ext, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

        # 8h. `imul` (1-op, 2-op `r/m, %reg`, 2-op `$imm, %reg`, and 3-op `$imm, r/m, %reg`)
        if root == "imul":
            if len(ops) == 1:
                sz = self._infer_gp_size(exp_sz, ops)
                opc = 0xF6 if sz == 1 else 0xF7
                seg_p, rm_b, drel = self._encode_rm(
                    5, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)

            if len(ops) == 2 and not isinstance(ops[0], ImmOp):
                if not isinstance(ops[1], RegOp):
                    raise EncodeError(f"2-operand {mnem} destination must be a register")
                sz = self._infer_gp_size(exp_sz, [ops[1]])
                if sz not in (2, 4):
                    raise EncodeError(f"2-operand {mnem} supports 16/32-bit registers")
                _, dcode = reg_info(ops[1].name)
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(b"\x0F\xAF" + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)

            if len(ops) in (2, 3) and isinstance(ops[0], ImmOp):
                imm_op = ops[0]
                src_rm = ops[1] if len(ops) == 3 else ops[1]
                dst_reg = ops[2] if len(ops) == 3 else ops[1]
                if not isinstance(dst_reg, RegOp):
                    raise EncodeError(f"{mnem} immediate form destination must be a register")
                sz = self._infer_gp_size(exp_sz, [dst_reg])
                if sz not in (2, 4):
                    raise EncodeError(f"{mnem} immediate form supports 16/32-bit registers")
                is16 = sz == 2
                _, dcode = reg_info(dst_reg.name)
                seg_p, rm_b, drel = self._encode_rm(
                    dcode, src_rm, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                ival, rsym, rsec = self._resolve_abs_expr(
                    imm_op.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                if rsym is None and _fits_imm8s(ival, sz):
                    rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                    return finish(
                        b"\x6B" + rm_b + bytes([_to_signed(ival, sz) & 0xFF]),
                        seg_pref=seg_p,
                        opsize_16=is16,
                        relocs=rels,
                    )
                rels_list = []
                if drel:
                    rels_list.append((1 + drel[0], R_386_32, drel[1], drel[2]))
                if rsym:
                    if sz != 4:
                        raise EncodeError(f"Relocatable immediate requires 32-bit imull")
                    rels_list.append((1 + len(rm_b), R_386_32, rsym, rsec))
                return finish(
                    b"\x69" + rm_b + _pack_imm(ival, sz),
                    seg_pref=seg_p,
                    opsize_16=is16,
                    relocs=rels_list or None,
                )

            raise EncodeError(f"Unsupported imul operands: {ops!r}")

        # 8i. Group 3 unary ops (`not, neg, mul, div, idiv`)
        if root in GRP3_UNARY_OPS:
            if len(ops) != 1:
                raise EncodeError(f"{mnem} expects 1 operand")
            sz = self._infer_gp_size(exp_sz, ops)
            ext = GRP3_UNARY_OPS[root]
            opc = 0xF6 if sz == 1 else 0xF7
            seg_p, rm_b, drel = self._encode_rm(
                ext, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)

        # 8j. Shifts & rotates (`rol, ror, rcl, rcr, shl, sal, shr, sar`)
        if root in SHIFT_OPS:
            ext = SHIFT_OPS[root]
            if len(ops) == 1:
                # Implicit shift by 1 (`shll %eax` -> `D1 /4`)
                sz = self._infer_gp_size(exp_sz, ops)
                opc = 0xD0 if sz == 1 else 0xD1
                seg_p, rm_b, drel = self._encode_rm(
                    ext, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)

            if len(ops) == 2:
                cnt_op, dst_op = ops[0], ops[1]
                sz = self._infer_gp_size(exp_sz, ops, skip_first_if_cl=True)
                is16 = sz == 2
                seg_p, rm_b, drel = self._encode_rm(
                    ext, dst_op, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(1 + drel[0], R_386_32, drel[1], drel[2])] if drel else None

                if isinstance(cnt_op, RegOp) and normalize_reg_name(cnt_op.name) == "cl":
                    opc = 0xD2 if sz == 1 else 0xD3
                    return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)

                if isinstance(cnt_op, ImmOp):
                    cval = self._eval_const_int(
                        cnt_op.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                    )
                    if cval == 1:
                        opc = 0xD0 if sz == 1 else 0xD1
                        return finish(bytes([opc]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)
                    opc = 0xC0 if sz == 1 else 0xC1
                    return finish(
                        bytes([opc]) + rm_b + bytes([cval & 0xFF]),
                        seg_pref=seg_p,
                        opsize_16=is16,
                        relocs=rels,
                    )
            raise EncodeError(f"Unsupported shift/rotate operands for {mnem}: {ops!r}")

        # 8k. Bit scan & popcnt (`bsf`, `bsr`, `popcnt`)
        if root in ("bsf", "bsr", "popcnt"):
            if len(ops) != 2 or not isinstance(ops[1], RegOp):
                raise EncodeError(f"{mnem} expects `r/m, %reg`")
            sz = self._infer_gp_size(exp_sz, [ops[1]])
            if sz not in (2, 4):
                raise EncodeError(f"{mnem} supports 16/32-bit operands")
            _, dcode = reg_info(ops[1].name)
            seg_p, rm_b, drel = self._encode_rm(
                dcode, ops[0], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            opc2 = 0xBC if root == "bsf" else (0xBD if root == "bsr" else 0xB8)
            mpref = b"\xF3" if root == "popcnt" else b""
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(
                bytes([0x0F, opc2]) + rm_b,
                seg_pref=seg_p,
                opsize_16=(sz == 2),
                mandatory_pref=mpref,
                relocs=rels,
            )

        # 8l. Bit test (`bt, bts, btr, btc`)
        if root in BIT_TEST_OPS:
            if len(ops) != 2:
                raise EncodeError(f"{mnem} expects 2 operands")
            reg_opc2, imm_ext = BIT_TEST_OPS[root]
            sz = self._infer_gp_size(exp_sz, ops)
            if sz not in (2, 4):
                raise EncodeError(f"{mnem} supports 16/32-bit operands")
            is16 = sz == 2
            src, dst = ops[0], ops[1]
            if isinstance(src, RegOp):
                _, scode = reg_info(src.name)
                seg_p, rm_b, drel = self._encode_rm(
                    scode, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(bytes([0x0F, reg_opc2]) + rm_b, seg_pref=seg_p, opsize_16=is16, relocs=rels)
            if isinstance(src, ImmOp):
                ival = self._eval_const_int(
                    src.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                seg_p, rm_b, drel = self._encode_rm(
                    imm_ext, dst, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
                return finish(
                    b"\x0F\xBA" + rm_b + bytes([ival & 0xFF]),
                    seg_pref=seg_p,
                    opsize_16=is16,
                    relocs=rels,
                )
            raise EncodeError(f"Unsupported {mnem} operands: {ops!r}")

        # 8m. Extra GP instructions (`bswap`, `shld`, `shrd`, `xadd`, `cmpxchg`)
        if root == "bswap" and len(ops) == 1 and isinstance(ops[0], RegOp):
            _, rcode = reg_info(ops[0].name)
            return finish(bytes([0x0F, 0xC8 + rcode]))

        if root in ("shld", "shrd") and len(ops) in (2, 3):
            is_shrd = root == "shrd"
            if len(ops) == 2:
                src_reg, dst_rm = ops[0], ops[1]
                cnt_op: Operand = RegOp("cl")
            else:
                cnt_op, src_reg, dst_rm = ops[0], ops[1], ops[2]
            if not isinstance(src_reg, RegOp):
                raise EncodeError(f"{mnem} source register expected")
            sz = self._infer_gp_size(exp_sz, [src_reg])
            _, scode = reg_info(src_reg.name)
            seg_p, rm_b, drel = self._encode_rm(
                scode, dst_rm, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            if isinstance(cnt_op, RegOp) and normalize_reg_name(cnt_op.name) == "cl":
                opc2 = 0xAD if is_shrd else 0xA5
                return finish(bytes([0x0F, opc2]) + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)
            if isinstance(cnt_op, ImmOp):
                cval = self._eval_const_int(
                    cnt_op.expr, cur_sec, cur_off, live_labels, live_equs, allow_unresolved
                )
                opc2 = 0xAC if is_shrd else 0xA4
                return finish(
                    bytes([0x0F, opc2]) + rm_b + bytes([cval & 0xFF]),
                    seg_pref=seg_p,
                    opsize_16=(sz == 2),
                    relocs=rels,
                )

        if root in ("xadd", "cmpxchg") and len(ops) == 2 and isinstance(ops[0], RegOp):
            sz = self._infer_gp_size(exp_sz, ops)
            _, scode = reg_info(ops[0].name)
            seg_p, rm_b, drel = self._encode_rm(
                scode, ops[1], cur_sec, cur_off, live_labels, live_equs, allow_unresolved
            )
            base2 = 0xC0 if root == "xadd" else 0xB0
            opc2 = base2 if sz == 1 else (base2 + 1)
            rels = [(2 + drel[0], R_386_32, drel[1], drel[2])] if drel else None
            return finish(bytes([0x0F, opc2]) + rm_b, seg_pref=seg_p, opsize_16=(sz == 2), relocs=rels)

        raise EncodeError(f"Unsupported instruction or operand form at line {insn.line_no}: {mnem} {ops!r}")

    # ------------------------------------------------------------------
    # Full Layout Pass (Sizing / Iterative Relaxation / Final Emission)
    # ------------------------------------------------------------------

    def _run_pass(
        self,
        allow_unresolved: bool,
        build_listing: bool,
    ) -> tuple[
        dict[str, bytearray],
        int,
        dict[str, int],
        dict[str, tuple[str, int]],
        dict[str, _AsmVal],
        list[RelocationEntry],
        list[ListingItem],
        bool,
    ]:
        sec_bufs: dict[str, bytearray] = {
            ".text": bytearray(),
            ".data": bytearray(),
            ".rodata": bytearray(),
        }
        sec_offs: dict[str, int] = {s: 0 for s in CANONICAL_SECTIONS}
        sec_aligns: dict[str, int] = {s: 1 for s in CANONICAL_SECTIONS}

        cur_sec = ".text"
        live_labels: dict[str, tuple[str, int]] = {}
        live_equs: dict[str, _AsmVal] = {}
        relocations: list[RelocationEntry] = []
        listing: list[ListingItem] = []
        any_promoted = False
        short_branches: list[tuple[int, str, int, int, str | None, int]] = []

        for stmt_idx, st in enumerate(self.program.statements):
            if isinstance(st, SectionDir):
                cur_sec = st.name
                sec_offs.setdefault(cur_sec, 0)
                sec_aligns.setdefault(cur_sec, 1)
                if cur_sec != ".bss":
                    sec_bufs.setdefault(cur_sec, bytearray())

            elif isinstance(st, LabelDef):
                live_labels[st.name] = (cur_sec, sec_offs[cur_sec])
                if build_listing:
                    listing.append(
                        ListingItem(
                            section=cur_sec,
                            offset=sec_offs[cur_sec],
                            raw_bytes=b"",
                            text=st.name,
                            is_label=True,
                        )
                    )

            elif isinstance(st, EquDir):
                val = self._cancel_same_section_terms(
                    self._eval_expr_val(st.expr, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved),
                    cur_sec,
                    sec_offs[cur_sec],
                    live_labels,
                )
                live_equs[st.name] = val

            elif isinstance(st, (GlobalDir, VisibilityDir)):
                continue

            elif isinstance(st, AlignDir):
                raw_align = self._eval_const_int(
                    st.align, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                )
                d = st.directive.lower()
                if d == ".p2align":
                    align_bytes = 1 << raw_align if raw_align >= 0 else 1
                else:
                    # On ELF i386, both `.balign N` and `.align N` specify byte alignment `N`
                    align_bytes = raw_align if raw_align > 0 else 1

                if align_bytes > 1:
                    if align_bytes > sec_aligns[cur_sec]:
                        sec_aligns[cur_sec] = align_bytes
                    rem = sec_offs[cur_sec] % align_bytes
                    pad_len = (align_bytes - rem) % align_bytes
                    if pad_len > 0:
                        if cur_sec == ".bss":
                            sec_offs[cur_sec] += pad_len
                        else:
                            if st.fill is not None:
                                fbyte = self._eval_const_int(
                                    st.fill, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                                ) & 0xFF
                                pad_bytes = bytes([fbyte]) * pad_len
                            elif cur_sec == ".text":
                                pad_bytes = gas_code_align_padding(pad_len)
                            else:
                                pad_bytes = b"\x00" * pad_len
                            start_off = sec_offs[cur_sec]
                            sec_bufs[cur_sec].extend(pad_bytes)
                            sec_offs[cur_sec] += pad_len
                            if build_listing and cur_sec == ".text":
                                listing.append(
                                    ListingItem(
                                        section=cur_sec,
                                        offset=start_off,
                                        raw_bytes=pad_bytes,
                                        text=f"{st.directive} {align_bytes}",
                                    )
                                )

            elif isinstance(st, SpaceDir):
                sz = self._eval_const_int(
                    st.size, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                )
                if sz < 0:
                    raise EncodeError(f"Negative {st.directive} size {sz} at line {st.line_no}")
                fval = 0
                if st.fill is not None:
                    fval = self._eval_const_int(
                        st.fill, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                    ) & 0xFF
                if cur_sec == ".bss":
                    if fval != 0 and sz > 0 and not allow_unresolved:
                        raise EncodeError(f"Non-zero fill in .bss at line {st.line_no}")
                    sec_offs[cur_sec] += sz
                else:
                    chunk = bytes([fval]) * sz
                    start_off = sec_offs[cur_sec]
                    sec_bufs[cur_sec].extend(chunk)
                    sec_offs[cur_sec] += sz
                    if build_listing and cur_sec == ".text" and sz > 0:
                        listing.append(
                            ListingItem(
                                section=cur_sec,
                                offset=start_off,
                                raw_bytes=chunk,
                                text=f"{st.directive} {sz}",
                            )
                        )

            elif isinstance(st, DataDir):
                if cur_sec == ".bss":
                    raise EncodeError(f"Initialized data directive {st.directive} not allowed in .bss")
                d = st.directive.lower()
                buf = sec_bufs[cur_sec]
                if d in (".ascii", ".asciz", ".string"):
                    add_nul = d in (".asciz", ".string")
                    for item in st.items:
                        if not isinstance(item, (bytes, bytearray)):
                            raise EncodeError(f"Expected bytes payload in {st.directive}, got {item!r}")
                        buf.extend(item)
                        sec_offs[cur_sec] += len(item)
                        if add_nul:
                            buf.append(0)
                            sec_offs[cur_sec] += 1
                elif d in (".float", ".single"):
                    for item in st.items:
                        assert isinstance(item, Expr)
                        fv = self._eval_float(
                            item, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                        )
                        buf.extend(struct.pack("<f", fv))
                        sec_offs[cur_sec] += 4
                elif d == ".double":
                    for item in st.items:
                        assert isinstance(item, Expr)
                        fv = self._eval_float(
                            item, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                        )
                        buf.extend(struct.pack("<d", fv))
                        sec_offs[cur_sec] += 8
                elif d in (".byte", ".word", ".short", ".long", ".int", ".quad"):
                    width = 1 if d == ".byte" else (2 if d in (".word", ".short") else (4 if d in (".long", ".int") else 8))
                    for item in st.items:
                        assert isinstance(item, Expr)
                        ival, rsym, rsec = self._resolve_abs_expr(
                            item, cur_sec, sec_offs[cur_sec], live_labels, live_equs, allow_unresolved
                        )
                        if rsym is not None:
                            if width != 4:
                                raise EncodeError(f"ELF32 relocation only supported on 4-byte .long/.int, not {d}")
                            relocations.append(
                                RelocationEntry(
                                    section=cur_sec,
                                    offset=sec_offs[cur_sec],
                                    r_type=R_386_32,
                                    symbol=rsym,
                                    is_section_sym=rsec,
                                    addend=_to_signed(ival, 4),
                                )
                            )
                        buf.extend(_pack_imm(ival, width))
                        sec_offs[cur_sec] += width
                else:
                    raise EncodeError(f"Unsupported data directive {st.directive!r}")

            elif isinstance(st, Instruction):
                if cur_sec == ".bss":
                    raise EncodeError(f"Instruction {st.mnemonic!r} cannot be emitted inside .bss")
                start_off = sec_offs[cur_sec]
                ibytes, irels, promoted = self._encode_instruction(
                    stmt_idx,
                    st,
                    cur_sec,
                    start_off,
                    live_labels,
                    live_equs,
                    allow_unresolved,
                )
                if isinstance(promoted, tuple):
                    short_branches.append(promoted)
                elif promoted:
                    any_promoted = True
                sec_bufs[cur_sec].extend(ibytes)
                sec_offs[cur_sec] += len(ibytes)
                relocations.extend(irels)
                if build_listing:
                    pref_str = (" ".join(st.prefixes) + " ") if st.prefixes else ""
                    ops_str = ", ".join(_format_operand_for_listing(o) for o in st.operands)
                    asm_txt = f"{pref_str}{st.mnemonic}" + (f" {ops_str}" if ops_str else "")
                    listing.append(
                        ListingItem(
                            section=cur_sec,
                            offset=start_off,
                            raw_bytes=ibytes,
                            text=asm_txt,
                            relocs=irels,
                        )
                    )
            else:
                raise EncodeError(f"Unknown IR Statement node: {st!r}")

        # Evaluate short-branch reachability only after the entire pass finishes,
        # so `b_off` and `live_labels` always reflect the exact same layout pass.
        for b_idx, b_sec, b_off, b_len, b_sym, b_add in short_branches:
            if b_sym is None:
                target_off = b_add
            else:
                bloc = self._lookup_sym_loc(b_sym, b_sec, b_off, live_labels)
                if bloc is None or bloc[0] != b_sec:
                    continue
                target_off = bloc[1] + b_add
            rel = target_off - (b_off + b_len)
            if not (-128 <= rel <= 127):
                self.branch_is_long[b_idx] = True
                any_promoted = True

        return (
            sec_bufs,
            sec_offs.get(".bss", 0),
            sec_aligns,
            live_labels,
            live_equs,
            relocations,
            listing,
            any_promoted,
        )

    def assemble(self) -> EncodedProgram:
        # Pass 1: initial discovery pass (tolerating forward references)
        _, _, _, labels1, equs1, _, _, _ = self._run_pass(allow_unresolved=True, build_listing=False)
        self.prev_label_locs = labels1
        self.prev_equ_vals = equs1

        # Iterative relaxation loop until branch lengths, label offsets, and `.equ` values converge
        max_iters = len(self.program.statements) + 8
        for _ in range(max_iters):
            old_branches = dict(self.branch_is_long)
            _, _, _, new_labels, new_equs, _, _, promoted = self._run_pass(
                allow_unresolved=False, build_listing=False
            )
            converged = (
                not promoted
                and self.branch_is_long == old_branches
                and new_labels == self.prev_label_locs
                and new_equs == self.prev_equ_vals
            )
            self.prev_label_locs = new_labels
            self.prev_equ_vals = new_equs
            if converged:
                break
        else:
            raise EncodeError("Assembler branch relaxation failed to converge")

        # Final emission pass with exact stabilized offsets and listing generation
        sec_bufs, bss_size, sec_aligns, final_labels, final_equs, relocs, listing, _ = self._run_pass(
            allow_unresolved=False, build_listing=True
        )

        # Build resolved symbol table (preserving source encounter order)
        symbols: list[SymbolEntry] = []
        for sname in self.symbol_order:
            vis = "HIDDEN" if sname in self.hidden_syms else "DEFAULT"
            bind = self._binding_of(sname)
            stype = self.sym_types.get(sname, "NOTYPE")

            if sname in final_labels:
                sec_name, off = final_labels[sname]
                symbols.append(
                    SymbolEntry(
                        name=sname,
                        section=sec_name,
                        value=off,
                        binding=bind,
                        visibility=vis,
                        sym_type=stype,
                    )
                )
            elif sname in final_equs:
                ev = final_equs[sname]
                if not ev.terms:
                    symbols.append(
                        SymbolEntry(
                            name=sname,
                            section="*ABS*",
                            value=ev.const & 0xFFFFFFFF,
                            binding=bind,
                            visibility=vis,
                            sym_type=stype,
                        )
                    )
                elif len(ev.terms) == 1:
                    target_s, coeff = next(iter(ev.terms.items()))
                    if coeff == 1 and target_s in final_labels:
                        tsec, toff = final_labels[target_s]
                        symbols.append(
                            SymbolEntry(
                                name=sname,
                                section=tsec,
                                value=toff + ev.const,
                                binding=bind,
                                visibility=vis,
                                sym_type=stype,
                            )
                        )
            else:
                # Undefined external symbol (e.g. `printf`, `scanf`, `puts`, ...)
                ext_bind = "WEAK" if sname in self.weak_syms else "GLOBAL"
                symbols.append(
                    SymbolEntry(
                        name=sname,
                        section=None,
                        value=0,
                        binding=ext_bind,
                        visibility=vis,
                        sym_type=stype,
                    )
                )

        sections_bytes = {k: bytes(v) for k, v in sec_bufs.items()}
        return EncodedProgram(
            sections=sections_bytes,
            bss_size=bss_size,
            section_aligns=sec_aligns,
            symbols=symbols,
            relocations=relocs,
            listing_items=listing,
        )


def encode_program(prog: Program) -> EncodedProgram:
    """Assemble an AT&T x86-32 `Program` IR into an `EncodedProgram`."""
    return _Assembler(prog).assemble()
