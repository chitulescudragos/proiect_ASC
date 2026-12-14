"""Shared Intermediate Representation (IR) for 32-bit x86 AT&T Assembly.

This module defines the AST/IR contract shared across the parser, standard x86-32
machine-code encoder, ELF32 writer, compact MicroISA codec, and verification suite.
Uses only the Python 3 standard library.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

# ============================================================================
# 1. Expressions
# ============================================================================


class Expr:
    """Base class for assembly constant and symbol expressions."""


@dataclass(frozen=True)
class IntLit(Expr):
    """Integer literal (including decoded character constants)."""

    value: int


@dataclass(frozen=True)
class FloatLit(Expr):
    """Floating-point literal used in .float / .single / .double directives."""

    value: float
    raw: str = ""

    def __post_init__(self) -> None:
        if not self.raw:
            object.__setattr__(self, "raw", repr(self.value))


@dataclass(frozen=True)
class SymRef(Expr):
    """Symbol reference. Note: ``"."`` denotes the current section location counter."""

    name: str


@dataclass(frozen=True)
class UnaryOp(Expr):
    """Unary arithmetic/bitwise operation (``+``, ``-``, ``~``, ``!``)."""

    op: str
    operand: Expr


@dataclass(frozen=True)
class BinOp(Expr):
    """Binary arithmetic/bitwise operation (``+``, ``-``, ``*``, ``/``, ``%``, ``<<``, ``>>``, ``&``, ``|``, ``^``)."""

    op: str
    left: Expr
    right: Expr


# ============================================================================
# Expression Evaluation Helpers
# ============================================================================

SymEnv = Mapping[str, int | None] | Callable[[str], int | None] | None


def _lookup_sym(name: str, env: SymEnv) -> int | None:
    """Look up a symbol's integer value in either a dict/mapping or callable resolver."""
    if env is None:
        return None
    if callable(env):
        return env(name)
    return env.get(name)


def _c_div(a: int, b: int) -> int:
    """Integer division truncating toward zero, matching C and GNU ``as`` semantics."""
    if b == 0:
        raise ZeroDivisionError("division by zero in assembly expression")
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def _c_mod(a: int, b: int) -> int:
    """Integer remainder matching C and GNU ``as`` truncation-toward-zero division."""
    if b == 0:
        raise ZeroDivisionError("modulo by zero in assembly expression")
    return a - _c_div(a, b) * b


def _apply_unary(op: str, val: int) -> int:
    if op == "+":
        return +val
    if op == "-":
        return -val
    if op == "~":
        return ~val
    if op == "!":
        return 0 if val else 1
    raise ValueError(f"Unsupported unary operator: {op!r}")


def _apply_binary(op: str, left: int, right: int) -> int:
    if op == "+":
        return left + right
    if op == "-":
        return left - right
    if op == "*":
        return left * right
    if op == "/":
        return _c_div(left, right)
    if op == "%":
        return _c_mod(left, right)
    if op == "<<":
        if right < 0:
            raise ValueError(f"Negative shift count: {right}")
        return left << right
    if op == ">>":
        if right < 0:
            raise ValueError(f"Negative shift count: {right}")
        return left >> right
    if op == "&":
        return left & right
    if op == "|":
        return left | right
    if op == "^":
        return left ^ right
    if op == "==":
        return -1 if left == right else 0
    if op == "!=":
        return -1 if left != right else 0
    if op == "<":
        return -1 if left < right else 0
    if op == "<=":
        return -1 if left <= right else 0
    if op == ">":
        return -1 if left > right else 0
    if op == ">=":
        return -1 if left >= right else 0
    raise ValueError(f"Unsupported binary operator: {op!r}")


def _eval_linear(
    expr: Expr, env: SymEnv
) -> dict[str, int] | None:
    """Represent ``expr`` as ``{"": const, sym1: coeff1, ...}`` if possible.

    This handles constant arithmetic as well as linear symbol cancellation like
    ``(sym + 8) - sym`` or ``(. - v) / 4`` when ``.`` and ``v`` resolve via ``env``.
    Returns ``None`` if a non-linear operation is applied to unresolved symbols
    or if a ``FloatLit`` is encountered.
    """
    if isinstance(expr, IntLit):
        return {"": expr.value}
    if isinstance(expr, FloatLit):
        return None
    if isinstance(expr, SymRef):
        resolved = _lookup_sym(expr.name, env)
        if resolved is not None:
            return {"": int(resolved)}
        return {"": 0, expr.name: 1}
    if isinstance(expr, UnaryOp):
        inner = _eval_linear(expr.operand, env)
        if inner is None:
            return None
        syms = {k: v for k, v in inner.items() if k != "" and v != 0}
        if not syms:
            return {"": _apply_unary(expr.op, inner.get("", 0))}
        if expr.op == "+":
            return inner
        if expr.op == "-":
            return {k: -v for k, v in inner.items()}
        return None
    if isinstance(expr, BinOp):
        left = _eval_linear(expr.left, env)
        right = _eval_linear(expr.right, env)
        if left is None or right is None:
            return None
        lsyms = {k: v for k, v in left.items() if k != "" and v != 0}
        rsyms = {k: v for k, v in right.items() if k != "" and v != 0}
        if not lsyms and not rsyms:
            return {"": _apply_binary(expr.op, left.get("", 0), right.get("", 0))}
        if expr.op == "+":
            out: dict[str, int] = {"": left.get("", 0) + right.get("", 0)}
            for k in set(lsyms) | set(rsyms):
                c = lsyms.get(k, 0) + rsyms.get(k, 0)
                if c != 0:
                    out[k] = c
            return out
        if expr.op == "-":
            out = {"": left.get("", 0) - right.get("", 0)}
            for k in set(lsyms) | set(rsyms):
                c = lsyms.get(k, 0) - rsyms.get(k, 0)
                if c != 0:
                    out[k] = c
            return out
        if expr.op == "*":
            if not rsyms:
                factor = right.get("", 0)
                if factor == 0:
                    return {"": 0}
                return {k: v * factor for k, v in left.items()}
            if not lsyms:
                factor = left.get("", 0)
                if factor == 0:
                    return {"": 0}
                return {k: v * factor for k, v in right.items()}
        return None
    raise TypeError(f"Unknown Expr node: {expr!r}")


def try_eval_int(expr: Expr, env: SymEnv = None) -> int | None:
    """Evaluate ``expr`` to a pure integer if all referenced symbols resolve.

    Returns ``None`` if any unresolvable symbol (or ``FloatLit``) remains.
    Division ``/`` and modulo ``%`` use C / GNU ``as`` integer truncation toward zero.
    """
    lin = _eval_linear(expr, env)
    if lin is None:
        return None
    for k, v in lin.items():
        if k != "" and v != 0:
            return None
    return lin.get("", 0)


def resolve_sym_plus_addend(expr: Expr, env: SymEnv = None) -> tuple[str | None, int]:
    """Reduce ``expr`` to ``(symbol_name_or_None, integer_addend)``.

    Examples:
        - ``42`` -> ``(None, 42)``
        - ``(. - v) / 4`` (with ``.`` and ``v`` in ``env``) -> ``(None, count)``
        - ``prod + 4`` (with ``prod`` unresolved) -> ``("prod", 4)``

    Raises ``ValueError`` if ``expr`` cannot be reduced to a constant or a single
    positive ``symbol + addend`` form.
    """
    lin = _eval_linear(expr, env)
    if lin is None:
        raise ValueError(f"Expression cannot be reduced to sym + addend: {expr!r}")
    addend = lin.get("", 0)
    syms = [(k, v) for k, v in lin.items() if k != "" and v != 0]
    if not syms:
        return (None, addend)
    if len(syms) == 1 and syms[0][1] == 1:
        return (syms[0][0], addend)
    raise ValueError(
        f"Expression resolves to unsupported symbol combination {syms!r} + {addend}: {expr!r}"
    )


def eval_expr(
    expr: Expr, sym_resolver: SymEnv = None
) -> tuple[int, str | None, int]:
    """Evaluate ``expr`` into ``(value, reloc_symbol, addend)``.

    - When ``expr`` evaluates to a pure constant ``C``: returns ``(C, None, 0)``.
    - When ``expr`` reduces to ``sym + A`` (with ``sym`` unresolved by ``sym_resolver``):
      returns ``(A, sym, A)`` (matching ELF32 REL in-place addend semantics).
    """
    sym, addend = resolve_sym_plus_addend(expr, sym_resolver)
    if sym is None:
        return (addend, None, 0)
    return (addend, sym, addend)


# ============================================================================
# 2. Operands
# ============================================================================


class Operand:
    """Base class for AT&T x86-32 instruction operands."""


@dataclass
class RegOp(Operand):
    """Register operand, lowercase without leading ``%`` (e.g. ``"eax"``, ``"st(0)"``, ``"xmm0"``)."""

    name: str


@dataclass
class ImmOp(Operand):
    """Immediate operand ``$expr``."""

    expr: Expr


@dataclass
class MemOp(Operand):
    """Memory operand ``[%seg:]disp(%base, %index, scale)`` or direct memory ``disp``."""

    disp: Expr | None = None
    base: str | None = None
    index: str | None = None
    scale: int = 1
    seg: str | None = None


@dataclass
class IndirectOp(Operand):
    """Indirect branch/call operand ``*%reg`` or ``*mem``."""

    target: Operand


@dataclass
class LabelTargetOp(Operand):
    """Direct branch/call target expression (e.g. ``jmp iesire``, ``call printf``)."""

    expr: Expr


# ============================================================================
# 3. Statements & Program
# ============================================================================


class Statement:
    """Base class for all top-level assembly statements (directives, labels, instructions)."""

    line_no: int = 0


@dataclass
class SectionDir(Statement):
    """Section switch directive normalized to ``".text"``, ``".data"``, ``".bss"``, ``".rodata"``."""

    name: str
    raw: str = field(default="", compare=False)
    line_no: int = field(default=0, compare=False)


@dataclass
class LabelDef(Statement):
    """Label definition ``name:``."""

    name: str
    line_no: int = field(default=0, compare=False)


@dataclass
class GlobalDir(Statement):
    """Global symbol export ``.globl symbol`` / ``.global symbol``."""

    symbol: str
    directive: str = ".globl"
    line_no: int = field(default=0, compare=False)


@dataclass
class VisibilityDir(Statement):
    """Symbol visibility/metadata directive (``.hidden``, ``.type``, ``.size``, ``.weak``, ``.local``, ``.extern``)."""

    directive: str
    args: list[str] = field(default_factory=list)
    line_no: int = field(default=0, compare=False)


@dataclass
class EquDir(Statement):
    """Constant/symbol assignment via ``.equ NAME, expr``, ``.set NAME, expr``, or ``NAME = expr``."""

    name: str
    expr: Expr
    syntax: str = ".equ"
    line_no: int = field(default=0, compare=False)


@dataclass
class DataDir(Statement):
    """Initialized data emission directive.

    Supported directives:
        - Integer: ``.byte``, ``.word``/``.short``, ``.long``/``.int``, ``.quad``
        - Floating-point: ``.float``/``.single``, ``.double``
        - String: ``.ascii``, ``.asciz``/``.string``

    IMPORTANT NUL-TERMINATION CONVENTION:
        For ``.ascii``, ``.asciz``, and ``.string``, each string argument is decoded
        into a raw ``bytes`` object in ``items`` (UTF-8 preserved, C escapes decoded)
        **WITHOUT** appending a trailing ``\\x00`` inside ``items``.
        ``directive in (".asciz", ".string")`` (canonicalized or preserved as ``".asciz"``/``".string"``)
        is the sole indicator that a trailing NUL byte ``\\x00`` follows each ``bytes`` item.
        This guarantees neither ``format_asm`` nor ``encoder`` ever emits a double-NUL.
    """

    directive: str
    items: list[Expr | bytes] = field(default_factory=list)
    line_no: int = field(default=0, compare=False)


@dataclass
class SpaceDir(Statement):
    """Uninitialized/zero-filled reservation directive (``.space``, ``.skip``, ``.zero``)."""

    directive: str
    size: Expr
    fill: Expr | None = None
    line_no: int = field(default=0, compare=False)


@dataclass
class AlignDir(Statement):
    """Alignment directive (``.balign``, ``.align``, ``.p2align``)."""

    directive: str
    align: Expr
    fill: Expr | None = None
    line_no: int = field(default=0, compare=False)


@dataclass
class Instruction(Statement):
    """AT&T x86-32 machine instruction with operands in source-to-destination order."""

    mnemonic: str
    operands: list[Operand] = field(default_factory=list)
    prefixes: list[str] = field(default_factory=list)
    line_no: int = field(default=0, compare=False)


@dataclass
class Program:
    """Parsed AT&T x86-32 assembly program."""

    statements: list[Statement] = field(default_factory=list)
    source_path: str | None = field(default=None, compare=False)
