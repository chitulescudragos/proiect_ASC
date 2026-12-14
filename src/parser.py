"""Pure-Python AT&T 32-bit x86 Assembly Parser and Formatter.

Provides:
    - ``parse_asm(text: str, source_path: str | None = None) -> Program``
    - ``parse_asm_file(path: str | Path) -> Program``
    - ``format_asm(program: Program) -> str``
"""

from __future__ import annotations

from pathlib import Path
import re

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


class ParseError(ValueError):
    """Raised when invalid AT&T x86-32 assembly syntax is encountered."""

    def __init__(
        self, message: str, line_no: int = 0, source_path: str | None = None
    ) -> None:
        loc = f"{source_path}:{line_no}" if source_path and line_no else (
            f"line {line_no}" if line_no else (source_path or "<asm>")
        )
        super().__init__(f"{loc}: {message}")
        self.line_no = line_no
        self.source_path = source_path


# ============================================================================
# Constants & Classification Tables
# ============================================================================

PREFIX_KEYWORDS: frozenset[str] = frozenset(
    {"rep", "repe", "repz", "repne", "repnz", "lock", "data16", "addr16"}
)

BRANCH_CALL_MNEMONICS: frozenset[str] = frozenset(
    {
        "call",
        "lcall",
        "jmp",
        "ljmp",
        "loop",
        "loope",
        "loopz",
        "loopne",
        "loopnz",
        "loopw",
        "loopl",
        "jecxz",
        "jcxz",
        "jo",
        "jno",
        "jb",
        "jnae",
        "jc",
        "jnb",
        "jae",
        "jnc",
        "jz",
        "je",
        "jnz",
        "jne",
        "jbe",
        "jna",
        "jnbe",
        "ja",
        "js",
        "jns",
        "jp",
        "jpe",
        "jnp",
        "jpo",
        "jl",
        "jnge",
        "jnl",
        "jge",
        "jle",
        "jng",
        "jnle",
        "jg",
    }
)

INT_DATA_DIRECTIVES: frozenset[str] = frozenset(
    {".byte", ".word", ".short", ".hword", ".value", ".long", ".int", ".quad"}
)

FLOAT_DATA_DIRECTIVES: frozenset[str] = frozenset({".float", ".single", ".double"})

STRING_DATA_DIRECTIVES: frozenset[str] = frozenset({".ascii", ".asciz", ".string"})

SPACE_DIRECTIVES: frozenset[str] = frozenset({".space", ".skip", ".zero"})

ALIGN_DIRECTIVES: frozenset[str] = frozenset(
    {".balign", ".align", ".p2align", ".balignw", ".balignl"}
)

VISIBILITY_DIRECTIVES: frozenset[str] = frozenset(
    {
        ".hidden",
        ".type",
        ".size",
        ".weak",
        ".local",
        ".extern",
        ".internal",
        ".protected",
        ".ident",
        ".file",
    }
)

SEGMENT_REGS: frozenset[str] = frozenset({"cs", "ds", "es", "fs", "gs", "ss"})

_LABEL_PREFIX_RE = re.compile(r"^([A-Za-z_.$][A-Za-z0-9_.$]*|[0-9]+)\s*:(.*)$")
_EQU_ASSIGN_RE = re.compile(r"^([A-Za-z_.$][A-Za-z0-9_.$]*)\s*=(?!=)\s*(.+)$")
_FPU_ST_RE = re.compile(r"^%st(?:\s*\(\s*([0-7])\s*\))?$", re.IGNORECASE)
_PLAIN_REG_RE = re.compile(r"^%([A-Za-z][A-Za-z0-9]*)$")
_SEG_PREFIX_RE = re.compile(r"^%([cdefgsCDEFGS][sS])\s*:\s*(.+)$")
_FLOAT_TOKEN_RE = re.compile(
    r"^[+-]?(?:(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+|inf|infinity|nan)$",
    re.IGNORECASE,
)
_INT_TOKEN_RE = re.compile(r"^[+-]?(?:0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|\d+)$")


# ============================================================================
# Character-Level Comment Stripper & Statement Splitter
# ============================================================================


def _scan_char_literal_end(text: str, start: int) -> int:
    """Given ``text[start] == "'"``, return the index just past the char literal.

    Handles both closed C-style char literals (``'+'``, ``'\\n'``, ``'\\''``, ``'\\x41'``,
    ``'\\101'``) and classic AT&T unclosed single-char constants (``'A``).
    """
    n = len(text)
    if start + 1 >= n or text[start + 1] == "\n":
        return start + 1

    if text[start + 1] == "\\":
        i = start + 2
        if i >= n or text[i] == "\n":
            return i
        ch = text[i]
        if ch in ("x", "X"):
            i += 1
            while i < n and text[i] in "0123456789abcdefABCDEF":
                i += 1
        elif ch in "01234567":
            cnt = 0
            while i < n and cnt < 3 and text[i] in "01234567":
                i += 1
                cnt += 1
        else:
            i += 1
        if i < n and text[i] == "'":
            return i + 1
        return i

    # Non-escaped character after "'"
    if start + 2 < n and text[start + 2] == "'":
        return start + 3
    return start + 2


def _split_statements(
    text: str, source_path: str | None = None
) -> list[tuple[int, str]]:
    """Strip ``/* ... */``, ``# ...``, and ``// ...`` comments and split on ``\\n`` / ``;``.

    Preserves ``#``, ``;``, ``/*``, and escapes inside ``"..."`` strings and ``'...'``
    character literals. Tracks 1-based line numbers accurately.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n")

    stmts: list[tuple[int, str]] = []
    buf: list[str] = []
    line_no = 1
    stmt_line = 1
    i = 0
    n = len(text)

    def flush() -> None:
        raw = "".join(buf).strip()
        buf.clear()
        if raw:
            stmts.append((stmt_line, raw))

    while i < n:
        ch = text[i]

        # Block comment /* ... */
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end < 0:
                raise ParseError("Unterminated /* block comment", line_no, source_path)
            line_no += text.count("\n", i + 2, end)
            if buf and not buf[-1].isspace():
                buf.append(" ")
            i = end + 2
            continue

        # Line comment # ... or // ...
        if ch == "#" or (ch == "/" and i + 1 < n and text[i + 1] == "/"):
            nl = text.find("\n", i)
            if nl < 0:
                break
            i = nl
            continue

        # Double-quoted string literal "..."
        if ch == '"':
            if not buf:
                stmt_line = line_no
            buf.append(ch)
            i += 1
            while i < n:
                c = text[i]
                buf.append(c)
                if c == "\\":
                    i += 1
                    if i < n:
                        if text[i] == "\n":
                            line_no += 1
                        buf.append(text[i])
                        i += 1
                    continue
                if c == "\n":
                    line_no += 1
                if c == '"':
                    i += 1
                    break
                i += 1
            else:
                raise ParseError("Unterminated string literal", stmt_line, source_path)
            continue

        # Single-quoted character literal '...' or 'c
        if ch == "'":
            if not buf:
                stmt_line = line_no
            end = _scan_char_literal_end(text, i)
            buf.append(text[i:end])
            i = end
            continue

        # Statement terminators
        if ch == ";":
            flush()
            stmt_line = line_no
            i += 1
            continue

        if ch == "\n":
            flush()
            line_no += 1
            stmt_line = line_no
            i += 1
            continue

        if not buf and not ch.isspace():
            stmt_line = line_no
        if not ch.isspace() or buf:
            buf.append(ch)
        i += 1

    flush()
    return stmts


def _split_top_level_commas(
    s: str, line_no: int = 0, source_path: str | None = None
) -> list[str]:
    """Split ``s`` on top-level commas outside parentheses and quoted literals."""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    i = 0
    n = len(s)

    while i < n:
        ch = s[i]
        if ch == '"':
            cur.append(ch)
            i += 1
            while i < n:
                c = s[i]
                cur.append(c)
                if c == "\\" and i + 1 < n:
                    cur.append(s[i + 1])
                    i += 2
                    continue
                i += 1
                if c == '"':
                    break
            continue
        if ch == "'":
            end = _scan_char_literal_end(s, i)
            cur.append(s[i:end])
            i = end
            continue
        if ch == "(":
            depth += 1
            cur.append(ch)
            i += 1
            continue
        if ch == ")":
            depth -= 1
            if depth < 0:
                raise ParseError(f"Unmatched ')' in {s!r}", line_no, source_path)
            cur.append(ch)
            i += 1
            continue
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur.clear()
            i += 1
            continue
        cur.append(ch)
        i += 1

    if depth != 0:
        raise ParseError(f"Unclosed '(' in {s!r}", line_no, source_path)
    parts.append("".join(cur).strip())
    return parts


# ============================================================================
# String & Character Escape Decoding
# ============================================================================

_SIMPLE_ESCAPES: dict[str, int] = {
    "n": 0x0A,
    "t": 0x09,
    "r": 0x0D,
    "b": 0x08,
    "f": 0x0C,
    "v": 0x0B,
    "\\": 0x5C,
    '"': 0x22,
    "'": 0x27,
}


def _decode_char_literal(
    lit: str, line_no: int = 0, source_path: str | None = None
) -> int:
    """Decode a character literal token (e.g. ``'+'``, ``'\\n'``, ``'\\0'``, ``'A``) to an int."""
    if not lit.startswith("'") or len(lit) < 2:
        raise ParseError(f"Invalid character literal: {lit!r}", line_no, source_path)

    body = lit[1:-1] if (len(lit) >= 3 and lit.endswith("'")) else lit[1:]
    if not body:
        raise ParseError(f"Empty character literal: {lit!r}", line_no, source_path)

    if body[0] != "\\":
        raw = body.encode("utf-8")
        if len(raw) == 1:
            return raw[0]
        return ord(body[0])

    if len(body) < 2:
        raise ParseError(f"Incomplete escape in char literal: {lit!r}", line_no, source_path)

    esc = body[1]
    if esc in _SIMPLE_ESCAPES:
        return _SIMPLE_ESCAPES[esc]
    if esc in ("x", "X"):
        hex_digits = body[2:]
        if not hex_digits:
            raise ParseError(f"Empty \\x escape in char literal: {lit!r}", line_no, source_path)
        return int(hex_digits, 16) & 0xFF
    if esc in "01234567":
        oct_digits = body[1:4]
        return int(oct_digits, 8) & 0xFF
    return ord(esc)


def _parse_string_literals(
    arg_str: str, line_no: int = 0, source_path: str | None = None
) -> list[bytes]:
    """Parse one or more double-quoted C/GAS strings into raw UTF-8 ``bytes`` objects."""
    items: list[bytes] = []
    i = 0
    n = len(arg_str)

    while i < n:
        while i < n and (arg_str[i].isspace() or arg_str[i] == ","):
            i += 1
        if i >= n:
            break
        if arg_str[i] != '"':
            raise ParseError(
                f"Expected quoted string literal, got {arg_str[i:]!r}",
                line_no,
                source_path,
            )
        i += 1  # skip opening '"'
        out = bytearray()
        closed = False
        while i < n:
            ch = arg_str[i]
            if ch == '"':
                i += 1
                closed = True
                break
            if ch != "\\":
                out.extend(ch.encode("utf-8"))
                i += 1
                continue
            # Escape sequence
            i += 1
            if i >= n:
                raise ParseError("Trailing backslash in string", line_no, source_path)
            esc = arg_str[i]
            if esc in _SIMPLE_ESCAPES:
                out.append(_SIMPLE_ESCAPES[esc])
                i += 1
            elif esc in ("x", "X"):
                i += 1
                start_hex = i
                while i < n and arg_str[i] in "0123456789abcdefABCDEF":
                    i += 1
                if i == start_hex:
                    out.append(ord(esc))
                else:
                    out.append(int(arg_str[start_hex:i], 16) & 0xFF)
            elif esc in "01234567":
                start_oct = i
                cnt = 0
                while i < n and cnt < 3 and arg_str[i] in "01234567":
                    i += 1
                    cnt += 1
                out.append(int(arg_str[start_oct:i], 8) & 0xFF)
            else:
                out.extend(esc.encode("utf-8"))
                i += 1
        if not closed:
            raise ParseError("Unterminated string literal", line_no, source_path)
        items.append(bytes(out))

    if not items:
        raise ParseError("String directive requires at least one string", line_no, source_path)
    return items


# ============================================================================
# Expression Tokenizer & Recursive-Descent Parser (GNU as Precedence)
# ============================================================================


def _parse_int_token(tok: str, line_no: int = 0, source_path: str | None = None) -> int:
    low = tok.lower()
    if low.startswith("0x"):
        return int(low, 16)
    if low.startswith("0b"):
        return int(low, 2)
    if low.startswith("0o"):
        return int(low, 8)
    if len(tok) > 1 and tok[0] == "0" and tok.isdigit():
        if all(c in "01234567" for c in tok):
            return int(tok, 8)
        raise ParseError(f"Invalid octal constant: {tok!r}", line_no, source_path)
    return int(tok, 10)


def _tokenize_expr(
    s: str, line_no: int = 0, source_path: str | None = None
) -> list[tuple[str, str | int]]:
    """Tokenize an assembly expression into ``(kind, value)`` pairs."""
    tokens: list[tuple[str, str | int]] = []
    i = 0
    n = len(s)

    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue

        # Multi-character operators
        if i + 1 < n:
            two = s[i : i + 2]
            if two in ("<<", ">>", "==", "!=", "<=", ">="):
                tokens.append(("OP", two))
                i += 2
                continue

        if ch in "+-*/%&|^~!()<>":
            tokens.append(("PAREN" if ch in "()" else "OP", ch))
            i += 1
            continue

        # Character literal
        if ch == "'":
            end = _scan_char_literal_end(s, i)
            val = _decode_char_literal(s[i:end], line_no, source_path)
            tokens.append(("INT", val))
            i = end
            continue

        # Integer literal (hex, binary, octal, decimal)
        if ch.isdigit():
            start = i
            if ch == "0" and i + 1 < n and s[i + 1] in "xXbBoO":
                i += 2
                while i < n and (s[i].isalnum() or s[i] == "_"):
                    i += 1
            else:
                while i < n and s[i].isdigit():
                    i += 1
            raw_num = s[start:i].replace("_", "")
            tokens.append(("INT", _parse_int_token(raw_num, line_no, source_path)))
            continue

        # Identifier or "." location counter
        if ch.isalpha() or ch in "_.$":
            start = i
            i += 1
            while i < n and (s[i].isalnum() or s[i] in "_.$"):
                i += 1
            tokens.append(("SYM", s[start:i]))
            continue

        raise ParseError(
            f"Unexpected character {ch!r} in expression {s!r}", line_no, source_path
        )

    return tokens


class _ExprParser:
    """Recursive-descent expression parser matching GNU ``as`` operator precedence."""

    def __init__(
        self,
        tokens: list[tuple[str, str | int]],
        raw_text: str,
        line_no: int = 0,
        source_path: str | None = None,
    ) -> None:
        self.tokens = tokens
        self.pos = 0
        self.raw_text = raw_text
        self.line_no = line_no
        self.source_path = source_path

    def peek(self) -> tuple[str, str | int] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self) -> tuple[str, str | int]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> Expr:
        if not self.tokens:
            raise ParseError("Empty expression", self.line_no, self.source_path)
        node = self._parse_comparison()
        if self.pos < len(self.tokens):
            extra = self.tokens[self.pos][1]
            raise ParseError(
                f"Unexpected token {extra!r} in expression {self.raw_text!r}",
                self.line_no,
                self.source_path,
            )
        return node

    def _parse_comparison(self) -> Expr:
        node = self._parse_additive()
        while True:
            tok = self.peek()
            if tok is not None and tok[0] == "OP" and tok[1] in ("==", "!=", "<", "<=", ">", ">="):
                op = str(self.consume()[1])
                node = BinOp(op, node, self._parse_additive())
            else:
                break
        return node

    def _parse_additive(self) -> Expr:
        node = self._parse_bitwise()
        while True:
            tok = self.peek()
            if tok is not None and tok[0] == "OP" and tok[1] in ("+", "-"):
                op = str(self.consume()[1])
                node = BinOp(op, node, self._parse_bitwise())
            else:
                break
        return node

    def _parse_bitwise(self) -> Expr:
        node = self._parse_multiplicative()
        while True:
            tok = self.peek()
            if tok is not None and tok[0] == "OP" and tok[1] in ("|", "&", "^"):
                op = str(self.consume()[1])
                node = BinOp(op, node, self._parse_multiplicative())
            else:
                break
        return node

    def _parse_multiplicative(self) -> Expr:
        node = self._parse_unary()
        while True:
            tok = self.peek()
            if tok is not None and tok[0] == "OP" and tok[1] in ("*", "/", "%", "<<", ">>"):
                op = str(self.consume()[1])
                node = BinOp(op, node, self._parse_unary())
            else:
                break
        return node

    def _parse_unary(self) -> Expr:
        tok = self.peek()
        if tok is not None and tok[0] == "OP" and tok[1] in ("+", "-", "~", "!"):
            op = str(self.consume()[1])
            operand = self._parse_unary()
            if op == "-" and isinstance(operand, IntLit):
                return IntLit(-operand.value)
            if op == "+" and isinstance(operand, IntLit):
                return operand
            return UnaryOp(op, operand)
        return self._parse_primary()

    def _parse_primary(self) -> Expr:
        tok = self.peek()
        if tok is None:
            raise ParseError(
                f"Unexpected end of expression {self.raw_text!r}",
                self.line_no,
                self.source_path,
            )
        kind, val = self.consume()
        if kind == "INT":
            return IntLit(int(val))
        if kind == "SYM":
            return SymRef(str(val))
        if kind == "PAREN" and val == "(":
            inner = self._parse_comparison()
            closing = self.peek()
            if closing is None or closing != ("PAREN", ")"):
                raise ParseError(
                    f"Missing ')' in expression {self.raw_text!r}",
                    self.line_no,
                    self.source_path,
                )
            self.consume()
            return inner
        raise ParseError(
            f"Unexpected token {val!r} in expression {self.raw_text!r}",
            self.line_no,
            self.source_path,
        )


def parse_expr(
    text: str, line_no: int = 0, source_path: str | None = None
) -> Expr:
    """Parse an AT&T assembly constant/symbol expression into an ``Expr`` AST."""
    s = text.strip()
    if not s:
        raise ParseError("Expected expression", line_no, source_path)
    tokens = _tokenize_expr(s, line_no, source_path)
    return _ExprParser(tokens, s, line_no, source_path).parse()


def _parse_float_item(
    text: str, line_no: int = 0, source_path: str | None = None
) -> Expr:
    """Parse an item inside ``.float`` / ``.single`` / ``.double``."""
    s = text.strip()
    if not s:
        raise ParseError("Empty float directive item", line_no, source_path)
    # Strip optional leading 0f / 0d GAS float prefix if present
    raw = s
    if len(s) > 2 and s[:2].lower() in ("0f", "0d", "0e"):
        s = s[2:]
    if _FLOAT_TOKEN_RE.match(s) or _INT_TOKEN_RE.match(s):
        if _INT_TOKEN_RE.match(s) and s.lower().startswith(("0x", "-0x", "+0x", "0b", "-0b", "+0b")):
            sign = -1 if s.startswith("-") else 1
            unsigned = s.lstrip("+-")
            val = float(sign * _parse_int_token(unsigned, line_no, source_path))
            return FloatLit(val, repr(val))
        return FloatLit(float(s), raw)
    return parse_expr(raw, line_no, source_path)


# ============================================================================
# Operand Parsing
# ============================================================================


def _try_parse_reg(op_str: str) -> RegOp | None:
    """Try parsing ``op_str`` as a ``RegOp`` (normalizing ``%st`` -> ``st(0)``)."""
    m_st = _FPU_ST_RE.match(op_str)
    if m_st:
        idx = m_st.group(1) or "0"
        return RegOp(f"st({idx})")
    m_reg = _PLAIN_REG_RE.match(op_str)
    if m_reg:
        return RegOp(m_reg.group(1).lower())
    return None


def _find_matching_open_paren(s: str, close_idx: int) -> int:
    """Find the index of ``(`` matching ``s[close_idx] == ')'``."""
    depth = 0
    for j in range(close_idx, -1, -1):
        if s[j] == ")":
            depth += 1
        elif s[j] == "(":
            depth -= 1
            if depth == 0:
                return j
    return -1


def _parse_mem_operand(
    op_str: str, line_no: int = 0, source_path: str | None = None
) -> MemOp:
    """Parse an AT&T memory operand ``[%seg:]disp(%base, %index, scale)`` or bare ``disp``."""
    s = op_str.strip()
    seg: str | None = None

    m_seg = _SEG_PREFIX_RE.match(s)
    if m_seg:
        seg = m_seg.group(1).lower()
        s = m_seg.group(2).strip()

    if s.endswith(")"):
        open_idx = _find_matching_open_paren(s, len(s) - 1)
        if open_idx < 0:
            raise ParseError(f"Unmatched ')' in operand {op_str!r}", line_no, source_path)
        inside = s[open_idx + 1 : -1].strip()
        slots = _split_top_level_commas(inside, line_no, source_path)
        is_reg_group = (len(slots) >= 2) or (
            len(slots) == 1 and slots[0].startswith("%")
        )
        if is_reg_group:
            disp_part = s[:open_idx].strip()
            disp = parse_expr(disp_part, line_no, source_path) if disp_part else None

            if len(slots) > 3:
                raise ParseError(
                    f"Too many SIB components in memory operand {op_str!r}",
                    line_no,
                    source_path,
                )

            base: str | None = None
            index: str | None = None
            scale = 1

            if slots[0]:
                b_reg = _try_parse_reg(slots[0])
                if b_reg is None:
                    raise ParseError(
                        f"Invalid base register {slots[0]!r} in {op_str!r}",
                        line_no,
                        source_path,
                    )
                base = b_reg.name

            if len(slots) >= 2 and slots[1]:
                i_reg = _try_parse_reg(slots[1])
                if i_reg is None:
                    raise ParseError(
                        f"Invalid index register {slots[1]!r} in {op_str!r}",
                        line_no,
                        source_path,
                    )
                index = i_reg.name

            if len(slots) == 3 and slots[2]:
                scale_expr = parse_expr(slots[2], line_no, source_path)
                if not isinstance(scale_expr, IntLit) or scale_expr.value not in (1, 2, 4, 8):
                    raise ParseError(
                        f"Invalid SIB scale {slots[2]!r} in {op_str!r}",
                        line_no,
                        source_path,
                    )
                scale = scale_expr.value

            return MemOp(disp=disp, base=base, index=index, scale=scale, seg=seg)

    disp = parse_expr(s, line_no, source_path)
    return MemOp(disp=disp, base=None, index=None, scale=1, seg=seg)


def parse_operand(
    op_str: str,
    mnemonic: str = "",
    line_no: int = 0,
    source_path: str | None = None,
) -> Operand:
    """Parse a single AT&T instruction operand given its enclosing ``mnemonic``."""
    s = op_str.strip()
    if not s:
        raise ParseError("Empty instruction operand", line_no, source_path)

    # Indirect jump/call target: *%reg or *mem
    if s.startswith("*"):
        inner_str = s[1:].strip()
        if not inner_str:
            raise ParseError("Empty indirect target '*'", line_no, source_path)
        reg = _try_parse_reg(inner_str)
        if reg is not None:
            return IndirectOp(reg)
        return IndirectOp(_parse_mem_operand(inner_str, line_no, source_path))

    # Immediate: $expr
    if s.startswith("$"):
        imm_body = s[1:].strip()
        return ImmOp(parse_expr(imm_body, line_no, source_path))

    # Register: %reg / %st / %st(i)
    reg = _try_parse_reg(s)
    if reg is not None:
        return reg

    # Direct branch/call target
    if mnemonic.lower() in BRANCH_CALL_MNEMONICS:
        # Note: indirect targets always start with '*' (handled above); if no '%reg'
        # memory addressing is present, this is a direct LabelTargetOp.
        if "%" not in s:
            return LabelTargetOp(parse_expr(s, line_no, source_path))

    return _parse_mem_operand(s, line_no, source_path)


# ============================================================================
# Directive & Statement Parsing
# ============================================================================


def _normalize_section_name(sec_token: str) -> str:
    tok = sec_token.strip().strip('"')
    if tok == ".text" or tok.startswith(".text."):
        return ".text"
    if tok == ".data" or tok.startswith(".data."):
        return ".data"
    if tok == ".bss" or tok.startswith(".bss."):
        return ".bss"
    if tok == ".rodata" or tok.startswith(".rodata."):
        return ".rodata"
    return tok


def _split_mnemonic_and_rest(stmt: str) -> tuple[str, str]:
    m = re.match(r"^(\S+)(?:\s+(.*))?$", stmt)
    assert m is not None
    return m.group(1), (m.group(2) or "").strip()


def _parse_directive(
    directive: str,
    rest: str,
    raw_stmt: str,
    line_no: int,
    source_path: str | None,
) -> list[Statement]:
    low = directive.lower()

    # Section directives
    if low in (".text", ".data", ".bss", ".rodata"):
        raw = ".section .rodata" if low == ".rodata" else raw_stmt
        return [SectionDir(name=low, raw=raw, line_no=line_no)]

    if low == ".section":
        if not rest:
            raise ParseError(".section requires a section name", line_no, source_path)
        parts = _split_top_level_commas(rest, line_no, source_path)
        first_tok = parts[0].split()[0] if parts[0] else ""
        norm = _normalize_section_name(first_tok)
        return [SectionDir(name=norm, raw=raw_stmt, line_no=line_no)]

    # Global symbol exports (.globl a, b, c)
    if low in (".globl", ".global"):
        if not rest:
            raise ParseError(f"{directive} requires symbol name(s)", line_no, source_path)
        syms = [p.strip() for p in _split_top_level_commas(rest, line_no, source_path) if p.strip()]
        if not syms:
            raise ParseError(f"{directive} requires symbol name(s)", line_no, source_path)
        return [GlobalDir(symbol=sym, directive=low, line_no=line_no) for sym in syms]

    # Constant assignment (.equ NAME, expr / .set NAME, expr / .equiv NAME, expr)
    if low in (".equ", ".set", ".equiv"):
        parts = _split_top_level_commas(rest, line_no, source_path)
        if len(parts) != 2 or not parts[0]:
            raise ParseError(
                f"{directive} expects 'NAME, expr', got {rest!r}", line_no, source_path
            )
        return [
            EquDir(
                name=parts[0].strip(),
                expr=parse_expr(parts[1], line_no, source_path),
                syntax=low,
                line_no=line_no,
            )
        ]

    # String data directives (.ascii, .asciz, .string)
    if low in STRING_DATA_DIRECTIVES:
        str_items: list[Expr | bytes] = list(
            _parse_string_literals(rest, line_no, source_path)
        )
        return [DataDir(directive=low, items=str_items, line_no=line_no)]

    # Integer data directives (.byte, .word/.short, .long/.int, .quad)
    if low in INT_DATA_DIRECTIVES:
        if not rest:
            raise ParseError(f"{directive} requires at least one value", line_no, source_path)
        raw_items = _split_top_level_commas(rest, line_no, source_path)
        expr_items: list[Expr | bytes] = [
            parse_expr(it, line_no, source_path) for it in raw_items
        ]
        return [DataDir(directive=low, items=expr_items, line_no=line_no)]

    # Floating-point data directives (.float/.single, .double)
    if low in FLOAT_DATA_DIRECTIVES:
        if not rest:
            raise ParseError(f"{directive} requires at least one value", line_no, source_path)
        raw_items = _split_top_level_commas(rest, line_no, source_path)
        flt_items: list[Expr | bytes] = [
            _parse_float_item(it, line_no, source_path) for it in raw_items
        ]
        return [DataDir(directive=low, items=flt_items, line_no=line_no)]

    # Space / zero reservation (.space, .skip, .zero)
    if low in SPACE_DIRECTIVES:
        parts = _split_top_level_commas(rest, line_no, source_path)
        if not parts or not parts[0]:
            raise ParseError(f"{directive} requires size expression", line_no, source_path)
        if len(parts) > 2:
            raise ParseError(f"Too many arguments for {directive}: {rest!r}", line_no, source_path)
        size_expr = parse_expr(parts[0], line_no, source_path)
        fill_expr = (
            parse_expr(parts[1], line_no, source_path)
            if len(parts) == 2 and parts[1]
            else None
        )
        return [SpaceDir(directive=low, size=size_expr, fill=fill_expr, line_no=line_no)]

    # Alignment (.balign, .align, .p2align)
    if low in ALIGN_DIRECTIVES:
        parts = _split_top_level_commas(rest, line_no, source_path)
        if not parts or not parts[0]:
            raise ParseError(f"{directive} requires alignment value", line_no, source_path)
        align_expr = parse_expr(parts[0], line_no, source_path)
        fill_expr = (
            parse_expr(parts[1], line_no, source_path)
            if len(parts) >= 2 and parts[1]
            else None
        )
        return [AlignDir(directive=low, align=align_expr, fill=fill_expr, line_no=line_no)]

    # Visibility & metadata directives (.hidden, .type, .size, .weak, .local, .extern, .cfi_*)
    if low in VISIBILITY_DIRECTIVES or low.startswith(".cfi_"):
        if not rest:
            args: list[str] = []
        elif "," in rest:
            args = [a.strip() for a in _split_top_level_commas(rest, line_no, source_path) if a.strip()]
        else:
            args = [rest] if rest.startswith('"') else rest.split()
        return [VisibilityDir(directive=low, args=args, line_no=line_no)]

    raise ParseError(f"Unsupported directive {directive!r}", line_no, source_path)


def parse_asm(text: str, source_path: str | None = None) -> Program:
    """Parse AT&T 32-bit x86 assembly source text into a ``Program`` IR."""
    raw_stmts = _split_statements(text, source_path)
    statements: list[Statement] = []
    pending_prefixes: list[tuple[str, int]] = []

    def flush_pending_prefixes() -> None:
        nonlocal pending_prefixes
        for pref, pline in pending_prefixes:
            statements.append(Instruction(mnemonic=pref, operands=[], prefixes=[], line_no=pline))
        pending_prefixes = []

    for line_no, cur in raw_stmts:
        # Extract any leading label definitions (e.g. `L1: L2: movl ...` or `fmt: .asciz "..."`)
        while True:
            m_lbl = _LABEL_PREFIX_RE.match(cur)
            if not m_lbl:
                break
            flush_pending_prefixes()
            statements.append(LabelDef(name=m_lbl.group(1), line_no=line_no))
            cur = m_lbl.group(2).strip()
            if not cur:
                break

        if not cur:
            continue

        # Direct assignment syntax: `NAME = expr` (e.g. `n = (. - v) / 4`)
        m_equ = _EQU_ASSIGN_RE.match(cur)
        if m_equ:
            flush_pending_prefixes()
            statements.append(
                EquDir(
                    name=m_equ.group(1),
                    expr=parse_expr(m_equ.group(2), line_no, source_path),
                    syntax="=",
                    line_no=line_no,
                )
            )
            continue

        # Assembler directive: `.directive ...`
        if cur.startswith("."):
            flush_pending_prefixes()
            head, rest = _split_mnemonic_and_rest(cur)
            statements.extend(_parse_directive(head, rest, cur, line_no, source_path))
            continue

        # Instruction (with optional inline or standalone prefixes like `rep movsb`)
        inline_prefixes: list[str] = [p for p, _ in pending_prefixes]
        pending_prefixes = []

        rem = cur
        while rem:
            head, tail = _split_mnemonic_and_rest(rem)
            if head.lower() in PREFIX_KEYWORDS:
                inline_prefixes.append(head.lower())
                rem = tail
            else:
                break

        if not rem:
            # Standalone prefix statement (e.g. `rep` followed by `movsb` on next line/stmt)
            pending_prefixes = [(p, line_no) for p in inline_prefixes]
            continue

        mnem_raw, ops_str = _split_mnemonic_and_rest(rem)
        mnemonic = mnem_raw.lower()
        operands: list[Operand] = []
        if ops_str:
            raw_ops = _split_top_level_commas(ops_str, line_no, source_path)
            operands = [
                parse_operand(op, mnemonic=mnemonic, line_no=line_no, source_path=source_path)
                for op in raw_ops
            ]

        statements.append(
            Instruction(
                mnemonic=mnemonic,
                operands=operands,
                prefixes=inline_prefixes,
                line_no=line_no,
            )
        )

    flush_pending_prefixes()
    return Program(statements=statements, source_path=source_path)


def parse_asm_file(path: str | Path) -> Program:
    """Read an AT&T x86-32 ``.asm`` file as UTF-8 and parse it into a ``Program`` IR."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    return parse_asm(text, source_path=str(p))


# ============================================================================
# Deterministic AT&T Assembly Serializer (format_asm)
# ============================================================================

_BINOP_PRECEDENCE: dict[str, int] = {
    "==": 1,
    "!=": 1,
    "<": 1,
    "<=": 1,
    ">": 1,
    ">=": 1,
    "+": 2,
    "-": 2,
    "|": 3,
    "&": 3,
    "^": 3,
    "*": 4,
    "/": 4,
    "%": 4,
    "<<": 4,
    ">>": 4,
}

_BITWISE_OR_SHIFT_OPS: frozenset[str] = frozenset({"|", "&", "^", "<<", ">>"})


def _needs_parens(child: Expr, parent: BinOp, is_right: bool) -> bool:
    if not isinstance(child, BinOp):
        return False
    p_prec = _BINOP_PRECEDENCE.get(parent.op, 0)
    c_prec = _BINOP_PRECEDENCE.get(child.op, 0)
    if c_prec < p_prec:
        return True
    if is_right and c_prec == p_prec:
        return True
    # Extra clarity when mixing bitwise/shift ops with arithmetic ops
    if (parent.op in _BITWISE_OR_SHIFT_OPS or child.op in _BITWISE_OR_SHIFT_OPS) and (
        parent.op != child.op
    ):
        return True
    return False


def format_expr(expr: Expr) -> str:
    """Serialize an ``Expr`` back to valid, unambiguous AT&T assembly syntax."""
    if isinstance(expr, IntLit):
        return str(expr.value)
    if isinstance(expr, FloatLit):
        return expr.raw if expr.raw else repr(expr.value)
    if isinstance(expr, SymRef):
        return expr.name
    if isinstance(expr, UnaryOp):
        inner = format_expr(expr.operand)
        if isinstance(expr.operand, (BinOp, UnaryOp)) or (
            expr.op in ("+", "-") and inner.startswith(("+", "-"))
        ):
            return f"{expr.op}({inner})"
        return f"{expr.op}{inner}"
    if isinstance(expr, BinOp):
        l_str = format_expr(expr.left)
        r_str = format_expr(expr.right)
        if _needs_parens(expr.left, expr, is_right=False):
            l_str = f"({l_str})"
        if _needs_parens(expr.right, expr, is_right=True):
            r_str = f"({r_str})"
        return f"{l_str} {expr.op} {r_str}"
    raise TypeError(f"Unsupported Expr node: {expr!r}")


def _escape_bytes_for_gas(data: bytes) -> str:
    """Encode raw ``bytes`` as a valid GNU ``as`` double-quoted string literal.

    Preserves printable UTF-8 text (such as Romanian diacritics) and uses standard
    escapes (``\\n``, ``\\t``, ``\\r``, ``\\b``, ``\\f``, ``\\\\``, ``\\"``) plus
    unambiguous 3-digit octal escapes (``\\NNN``) for arbitrary binary/NUL bytes.
    """
    parts: list[str] = ['"']
    # Decode valid UTF-8 runs while preserving raw undecodable bytes via surrogateescape
    decoded = data.decode("utf-8", errors="surrogateescape")
    for ch in decoded:
        code = ord(ch)
        if 0xDC80 <= code <= 0xDCFF:
            # Raw non-UTF8 byte
            parts.append(f"\\{code & 0xFF:03o}")
        elif ch == "\\":
            parts.append("\\\\")
        elif ch == '"':
            parts.append('\\"')
        elif ch == "\n":
            parts.append("\\n")
        elif ch == "\t":
            parts.append("\\t")
        elif ch == "\r":
            parts.append("\\r")
        elif ch == "\b":
            parts.append("\\b")
        elif ch == "\f":
            parts.append("\\f")
        elif code < 0x20 or code == 0x7F:
            parts.append(f"\\{code:03o}")
        elif ch.isprintable():
            parts.append(ch)
        else:
            for b in ch.encode("utf-8"):
                parts.append(f"\\{b:03o}")
    parts.append('"')
    return "".join(parts)


def format_operand(op: Operand) -> str:
    """Serialize an ``Operand`` to AT&T x86-32 syntax."""
    if isinstance(op, RegOp):
        return f"%{op.name}"
    if isinstance(op, ImmOp):
        if isinstance(op.expr, BinOp):
            return f"$({format_expr(op.expr)})"
        return f"${format_expr(op.expr)}"
    if isinstance(op, LabelTargetOp):
        return format_expr(op.expr)
    if isinstance(op, IndirectOp):
        return f"*{format_operand(op.target)}"
    if isinstance(op, MemOp):
        seg_prefix = f"%{op.seg}:" if op.seg else ""
        if op.base is None and op.index is None:
            disp_str = format_expr(op.disp) if op.disp is not None else "0"
            return f"{seg_prefix}{disp_str}"

        if op.disp is None:
            disp_str = ""
        elif isinstance(op.disp, BinOp) and op.disp.op not in ("+", "-"):
            disp_str = f"({format_expr(op.disp)})"
        else:
            disp_str = format_expr(op.disp)

        base_str = f"%{op.base}" if op.base is not None else ""
        if op.index is None:
            return f"{seg_prefix}{disp_str}({base_str})"
        if op.base is not None and op.scale == 1:
            return f"{seg_prefix}{disp_str}({base_str}, %{op.index})"
        return f"{seg_prefix}{disp_str}({base_str}, %{op.index}, {op.scale})"
    raise TypeError(f"Unsupported Operand node: {op!r}")


def format_asm(program: Program) -> str:
    """Deterministically serialize a ``Program`` IR to valid AT&T x86-32 assembly text."""
    lines: list[str] = []

    for stmt in program.statements:
        if isinstance(stmt, SectionDir):
            if stmt.raw and stmt.raw != ".rodata":
                lines.append(stmt.raw)
            elif stmt.name in (".text", ".data", ".bss"):
                lines.append(stmt.name)
            else:
                lines.append(f".section {stmt.name}")

        elif isinstance(stmt, LabelDef):
            lines.append(f"{stmt.name}:")

        elif isinstance(stmt, GlobalDir):
            lines.append(f"{stmt.directive} {stmt.symbol}")

        elif isinstance(stmt, VisibilityDir):
            if stmt.args:
                lines.append(f"{stmt.directive} {', '.join(stmt.args)}")
            else:
                lines.append(stmt.directive)

        elif isinstance(stmt, EquDir):
            expr_s = format_expr(stmt.expr)
            if stmt.syntax == "=":
                lines.append(f"{stmt.name} = {expr_s}")
            else:
                lines.append(f"{stmt.syntax} {stmt.name}, {expr_s}")

        elif isinstance(stmt, DataDir):
            formatted_items: list[str] = []
            for item in stmt.items:
                if isinstance(item, (bytes, bytearray)):
                    formatted_items.append(_escape_bytes_for_gas(bytes(item)))
                else:
                    formatted_items.append(format_expr(item))
            lines.append(f"    {stmt.directive} {', '.join(formatted_items)}")

        elif isinstance(stmt, SpaceDir):
            if stmt.fill is not None:
                lines.append(
                    f"    {stmt.directive} {format_expr(stmt.size)}, {format_expr(stmt.fill)}"
                )
            else:
                lines.append(f"    {stmt.directive} {format_expr(stmt.size)}")

        elif isinstance(stmt, AlignDir):
            if stmt.fill is not None:
                lines.append(
                    f"    {stmt.directive} {format_expr(stmt.align)}, {format_expr(stmt.fill)}"
                )
            else:
                lines.append(f"    {stmt.directive} {format_expr(stmt.align)}")

        elif isinstance(stmt, Instruction):
            prefix_part = f"{' '.join(stmt.prefixes)} " if stmt.prefixes else ""
            if stmt.operands:
                ops_part = ", ".join(format_operand(op) for op in stmt.operands)
                lines.append(f"    {prefix_part}{stmt.mnemonic} {ops_part}")
            else:
                lines.append(f"    {prefix_part}{stmt.mnemonic}")

        else:
            raise TypeError(f"Unsupported Statement node: {stmt!r}")

    return "\n".join(lines) + ("\n" if lines else "")
