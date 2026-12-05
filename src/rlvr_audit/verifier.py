r"""Strict binary verifier for Countdown answers (two frozen versions).

countdown-strict-v1:
  1. Only the last non-empty line is inspected; it must match ``FINAL: <expression>``
     (case-sensitive, no markup).
  2. The glyphs U+00D7 (x), U+00F7 (/) and U+2212 (minus) are mapped to * / -.
     No other normalisation is applied.
countdown-strict-v2 (default; chosen from pilot round 1, before any formal data):
  same as v1, except that presentation wrappers on the FINAL line are removed first:
  markdown emphasis/code around the label or the whole expression (``**FINAL:**``,
  ```expr```), math delimiters around the whole expression ($..$, \(..\), \[..\],
  \boxed{..}), LaTeX operator names \times \cdot \div \left \right, a trailing
  period and a trailing ``= <integer>`` (a stated value must equal the target, otherwise
  the answer is wrong_value). The expression itself is judged exactly as in v1
  (e.g. ``2**3`` inside the expression is still an illegal power).
countdown-strict-v3 (chosen from pilot round 3, before any formal data): v2 plus
  - a math delimiter may be unmatched (e.g. ``**FINAL:** \((72 + 22) - 49``);
  - a complete expression followed by a trailing word that contains no digit and none of
    ``+ - * / ( ) =`` is accepted without that word (sampling at top_p=1.0 occasionally
    appends one random token, e.g. ``FINAL: 62 - 22 + 34 rubble``).
countdown-boxed-v3: strict-v3 plus, when the last line has no FINAL label, an answer written as
  ``\boxed{...}`` in the last line or in the display block (``\[ ... \]`` / ``$$ ... $$``) that
  ends the output. This departs from the "FINAL on the last line" instruction and is offered
  as an alternative to be chosen before freezing.
countdown-boxed-v4 (experiment 2, whose prompt asks for the answer in \boxed{}): boxed-v3 plus
  - \frac{A}{B}, \dfrac{A}{B}, \tfrac{A}{B} read as (A)/(B);
  - a leading ``<integer> =`` (e.g. ``\boxed{39 = (59 - 58) + 38}``) is a stated value, handled like a
    trailing ``= <integer>``: it must equal the target, otherwise the answer is wrong_value.
countdown-boxed-v5 (experiment 2, chosen on pilot data before the freeze): boxed-v4 plus
  - a box that holds only the target value (``\boxed{39}``, the math habit of boxing the result) is
    read as pointing to the answer section, i.e. the text after the last ``</think>``: the LAST
    complete expression there that uses exactly the given numbers (not an operand of a longer
    expression) is taken as the answer and checked as usual. No such expression, or no
    ``</think>``: number_mismatch as before. Pilot: 84% (round 1) and 100% (round 2) of RLVR
    number_mismatch answers were a boxed target value.
Rules common to all versions:
  3. The expression is parsed with ``ast`` (never ``eval``). Allowed nodes: decimal
     integer literals, parentheses, binary + - * /. Unary minus is rejected unless
     ``allow_unary`` is set (it is not, in the frozen experiment).
  4. The multiset of integer literals must equal the multiset of given numbers.
  5. Evaluation uses exact rationals; division by zero fails; the value must equal
     the target exactly.
  6. A truncated output (finish_reason == "length") is a failure regardless of content.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from dataclasses import asdict, dataclass
from fractions import Fraction
from typing import Optional

VERIFIER_VERSION = "countdown-strict-v3"
SUPPORTED_VERSIONS = ("countdown-strict-v1", "countdown-strict-v2", "countdown-strict-v3", "countdown-boxed-v3",
                      "countdown-boxed-v4", "countdown-boxed-v5")
_V3_FAMILY = ("countdown-strict-v3", "countdown-boxed-v3", "countdown-boxed-v4", "countdown-boxed-v5")
_BOXED_VERSIONS = ("countdown-boxed-v3", "countdown-boxed-v4", "countdown-boxed-v5")
_V4_FAMILY = ("countdown-boxed-v4", "countdown-boxed-v5")
MAX_EXPR_CHARS = 512

FAILURE_REASONS = (
    "truncated",
    "missing_final",
    "format_error",
    "illegal_ast",
    "number_mismatch",
    "division_by_zero",
    "wrong_value",
)

_FINAL_RE = re.compile(r"^FINAL:[ \t]*(.*?)[ \t]*$")
_FINAL_RE_V2 = re.compile(r"^[*_`\s]*FINAL[*_`\s]*:(.*)$")
_LATEX_OPS = (("\\times", "*"), ("\\cdot", "*"), ("\\div", "/"), ("\\left", ""), ("\\right", ""))
_MATH_DELIMS = (("$$", "$$"), ("$", "$"), ("\\(", "\\)"), ("\\[", "\\]"))
_BOXED_RE = re.compile(r"^\\boxed\{(.*)\}$", re.S)
_TRAILING_EQ_RE = re.compile(r"\s*=\s*([0-9]+)\s*$")
_LEADING_EQ_RE = re.compile(r"^\s*([0-9]+)\s*=\s*")
_FRAC_RE = re.compile(r"\\[dt]?frac\s*\{")
_UNICODE_OPS = {"×": "*", "÷": "/", "−": "-"}
_INT_LITERAL_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_BINOPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}


@dataclass(frozen=True)
class VerifyResult:
    correct: int
    failure_reason: Optional[str]
    failure_detail: Optional[str]
    extracted_expression: Optional[str]
    value: Optional[str]

    def as_dict(self) -> dict:
        return asdict(self)


class _Reject(Exception):
    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


def last_nonempty_line(text: str) -> Optional[str]:
    for line in reversed(text.splitlines()):
        if line.strip():
            return line.strip()
    return None


def _check_version(version: str) -> None:
    if version not in SUPPORTED_VERSIONS:
        raise ValueError(f"unknown verifier version {version!r}; supported: {SUPPORTED_VERSIONS}")


_EXPR_PREFIX_RE = re.compile(r"^[0-9+\-*/() \t]*")
_JUNK_FORBIDDEN = set("+-*/()=")
_TEXT_FINAL_RE = re.compile(r"\\text\{\s*FINAL\s*:?\s*\}|^\s*FINAL\s*:", re.S)


def _final_region(text: str) -> str:
    """Last non-empty line, or the whole display block if the last line closes one."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""
    last = lines[-1]
    if last in ("\\]", "$$"):
        opener = "\\[" if last == "\\]" else "$$"
        for j in range(len(lines) - 2, max(-1, len(lines) - 10), -1):
            if lines[j].startswith(opener):
                return " ".join(lines[j:])
    return last


def _last_boxed(region: str) -> Optional[str]:
    i = region.rfind("\\boxed{")
    if i < 0:
        return None
    depth, start = 0, i + len("\\boxed{")
    for k in range(start, len(region)):
        if region[k] == "{":
            depth += 1
        elif region[k] == "}":
            if depth == 0:
                return _TEXT_FINAL_RE.sub("", region[start:k]).strip()
            depth -= 1
    return None


def extract_final(text: str, version: str = VERIFIER_VERSION) -> tuple[Optional[str], Optional[str]]:
    """Return (expression, None) or (None, failure_reason)."""
    _check_version(version)
    line = last_nonempty_line(text or "")
    if line is None:
        return None, "missing_final"
    m = (_FINAL_RE if version == "countdown-strict-v1" else _FINAL_RE_V2).match(line)
    if m is not None:
        return m.group(1), None
    if version in _BOXED_VERSIONS:
        boxed = _last_boxed(_final_region(text))
        if boxed is not None:
            return boxed, None
    return None, "missing_final"


def _strip_wrappers_v2(expr: str, unmatched_delims: bool = False) -> tuple[str, list[int]]:
    """Remove presentation wrappers; return the bare expression and any stated '= n' values."""
    claims: list[int] = []
    for src, dst in _LATEX_OPS:
        expr = expr.replace(src, dst)
    while True:
        old = expr
        expr = expr.strip().strip("*_`").strip()
        expr = expr.rstrip(".").strip()
        for a, b in _MATH_DELIMS:
            if unmatched_delims:
                if expr.startswith(a):
                    expr = expr[len(a):]
                    break
                if expr.endswith(b):
                    expr = expr[:len(expr) - len(b)]
                    break
            elif len(expr) >= len(a) + len(b) and expr.startswith(a) and expr.endswith(b):
                expr = expr[len(a):len(expr) - len(b)]
                break
        m = _BOXED_RE.match(expr)
        if m:
            expr = m.group(1)
        m = _TRAILING_EQ_RE.search(expr)
        if m:
            claims.append(int(m.group(1)))
            expr = expr[:m.start()]
        if expr == old:  # every step only removes characters, so this terminates
            return expr, claims


def _closing_brace(text: str, start: int) -> Optional[int]:
    """Index of the '}' that closes a group whose content starts at `start`."""
    depth = 0
    for k in range(start, len(text)):
        if text[k] == "{":
            depth += 1
        elif text[k] == "}":
            if depth == 0:
                return k
            depth -= 1
    return None


def _frac_to_division(expr: str) -> str:
    """\\frac{A}{B} (also \\dfrac, \\tfrac, nested) -> (A)/(B). Malformed input is left as it is."""
    for _ in range(64):
        m = _FRAC_RE.search(expr)
        if m is None:
            return expr
        a_end = _closing_brace(expr, m.end())
        if a_end is None:
            return expr
        k = a_end + 1
        while k < len(expr) and expr[k].isspace():
            k += 1
        if k >= len(expr) or expr[k] != "{":
            return expr
        b_end = _closing_brace(expr, k + 1)
        if b_end is None:
            return expr
        expr = f"{expr[:m.start()]}({expr[m.end():a_end]})/({expr[k + 1:b_end]}){expr[b_end + 1:]}"
    return expr


def _normalize(expr: str, version: str) -> tuple[str, list[int]]:
    _check_version(version)
    for src, dst in _UNICODE_OPS.items():
        expr = expr.replace(src, dst)
    claims: list[int] = []
    if version in _V4_FAMILY:
        expr = _frac_to_division(expr)
    if version == "countdown-strict-v2":
        expr, claims = _strip_wrappers_v2(expr)
    elif version in _V3_FAMILY:
        expr, claims = _strip_wrappers_v2(expr, unmatched_delims=True)
        trimmed = _drop_trailing_word(expr)
        if trimmed != expr:
            expr, more = _strip_wrappers_v2(trimmed, unmatched_delims=True)
            claims += more
        if version in _V4_FAMILY:
            m = _LEADING_EQ_RE.match(expr)
            if m:
                claims.append(int(m.group(1)))
                expr, more = _strip_wrappers_v2(expr[m.end():], unmatched_delims=True)
                claims += more
    return expr.strip(), claims


def _drop_trailing_word(expr: str) -> str:
    """'62 - 22 + 34 rubble' -> '62 - 22 + 34'. The dropped part may not contain a digit or any
    of + - * / ( ) =, and the kept part must contain a digit. A part glued to the expression
    without a space must start with a non-ASCII character ('22振' yes; '3j', '(25).real' no)."""
    prefix = _EXPR_PREFIX_RE.match(expr).group(0)
    rest = expr[len(prefix):]
    if not rest.strip() or not any(ch.isdigit() for ch in prefix):
        return expr
    if not prefix[-1:].isspace() and rest[0].isascii():
        return expr
    if any(ch.isdigit() for ch in rest) or (set(rest) & _JUNK_FORBIDDEN):
        return expr
    return prefix.strip()


def normalize_expression(expr: str, version: str = VERIFIER_VERSION) -> str:
    return _normalize(expr, version)[0]


def parse_expression(expr: str, allow_unary: bool = False) -> tuple[ast.Expression, list[int]]:
    """Parse and validate; returns (tree, integer literals in source order). Raises _Reject."""
    if not expr:
        raise _Reject("format_error", "empty expression")
    if len(expr) > MAX_EXPR_CHARS:
        raise _Reject("format_error", f"expression longer than {MAX_EXPR_CHARS} chars")
    try:
        tree = ast.parse(expr, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise _Reject("format_error", f"unparseable: {type(exc).__name__}") from None

    literals: list[int] = []
    stack: list[ast.AST] = [tree.body]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.BinOp):
            if type(node.op) not in _BINOPS:
                raise _Reject("illegal_ast", f"operator {type(node.op).__name__}")
            stack.append(node.right)
            stack.append(node.left)
        elif isinstance(node, ast.UnaryOp):
            if allow_unary and isinstance(node.op, ast.USub):
                stack.append(node.operand)
            else:
                raise _Reject("illegal_ast", f"unary {type(node.op).__name__}")
        elif isinstance(node, ast.Constant):
            if type(node.value) is not int:  # excludes bool, float, complex, str, bytes, None
                raise _Reject("illegal_ast", f"literal of type {type(node.value).__name__}")
            segment = ast.get_source_segment(expr, node)
            if segment is None or not _INT_LITERAL_RE.match(segment):
                raise _Reject("illegal_ast", f"non-decimal integer literal {segment!r}")
            literals.append(node.value)
        else:
            raise _Reject("illegal_ast", f"node {type(node).__name__}")
    # literals were collected in a DFS that visits left before right
    return tree, literals


def evaluate_exact(node: ast.AST) -> Fraction:
    if isinstance(node, ast.Expression):
        return evaluate_exact(node.body)
    if isinstance(node, ast.Constant):
        return Fraction(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -evaluate_exact(node.operand)
    if isinstance(node, ast.BinOp):
        left = evaluate_exact(node.left)
        right = evaluate_exact(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ZeroDivisionError
            return left / right
    raise _Reject("illegal_ast", f"node {type(node).__name__}")  # unreachable after parse


def _multiset_detail(used: list[int], given: list[int]) -> str:
    cu, cg = Counter(used), Counter(given)
    missing = sorted((cg - cu).elements())
    extra = sorted((cu - cg).elements())
    return f"missing={missing} extra={extra}"


# ----------------------------------------------------------------------------- expressions in free text
_SCAN_REPLACEMENTS = (("\\(", " "), ("\\)", " "), ("\\[", " "), ("\\]", " "), ("\\left", " "),
                      ("\\right", " "), ("\\times", "*"), ("\\cdot", "*"), ("\\div", "/"),
                      ("\u00d7", "*"), ("\u00f7", "/"), ("\u2212", "-"), ("$", " "), ("{", " "),
                      ("}", " "))
_RUN_RE = re.compile(r"[0-9+\-*/() \t]+")
_INT_RUN_RE = re.compile(r"[0-9]+")
_SCAN_OPS = set("+-*/")
_BARE_INT_RE = re.compile(r"^\s*\(?\s*([0-9]+)\s*\)?\s*$")


def _balance_parens(c: str) -> str:
    c = c.strip()
    while c.startswith("(") and c.count("(") > c.count(")"):
        c = c[1:].lstrip()
    while c.endswith(")") and c.count(")") > c.count("("):
        c = c[:-1].rstrip()
    return c


def _neighbour_char(s: str, i: int, step: int) -> str:
    while 0 <= i < len(s) and s[i] in " \t":
        i += step
    return s[i] if 0 <= i < len(s) else ""


def expression_candidates(text: Optional[str], numbers: list[int], allow_unary: bool = False,
                          latex_frac: bool = False) -> list[tuple[str, ast.AST]]:
    """Every complete expression in free text, in order of appearance, that parses under the
    strict rules and uses exactly `numbers`, and is not an operand of a longer expression on the
    same line. Returns (expression, parse tree) pairs; values are not checked here."""
    norm = _frac_to_division(text or "") if latex_frac else (text or "")
    for a, b in _SCAN_REPLACEMENTS:
        norm = norm.replace(a, b)
    want = Counter(int(x) for x in numbers)
    k = len(numbers)
    out: list[tuple[str, ast.AST]] = []
    parsed: dict[str, Optional[ast.AST]] = {}
    for run in _RUN_RE.finditer(norm):
        s_ = run.group(0)
        ints = list(_INT_RUN_RE.finditer(s_))
        for a in range(len(ints) - k + 1):
            win = ints[a:a + k]
            if Counter(int(m.group(0)) for m in win) != want:
                continue
            lo = win[0].start()
            while lo > 0 and s_[lo - 1] in "( \t":
                lo -= 1
            hi = win[-1].end()
            while hi < len(s_) and s_[hi] in ") \t":
                hi += 1
            prev, nxt = _neighbour_char(s_, lo - 1, -1), _neighbour_char(s_, hi, 1)
            if prev in _SCAN_OPS or nxt in _SCAN_OPS or nxt.isdigit():
                continue
            cand = _balance_parens(s_[lo:hi])
            if not cand:
                continue
            if cand not in parsed:
                try:
                    tree, lits = parse_expression(cand, allow_unary=allow_unary)
                    parsed[cand] = tree if Counter(lits) == want else None
                except _Reject:
                    parsed[cand] = None
            if parsed[cand] is not None:
                out.append((cand, parsed[cand]))
    return out


def _answer_section(text: str) -> Optional[str]:
    k = text.rfind("</think>")
    return text[k + len("</think>"):] if k >= 0 else None


def verify(raw_output: Optional[str], numbers: list[int], target: int, truncated: bool,
           allow_unary: bool = False, version: str = VERIFIER_VERSION) -> VerifyResult:
    expr, reason = extract_final(raw_output or "", version)
    if truncated:
        return VerifyResult(0, "truncated", "finish_reason=length", expr, None)
    if expr is None:
        return VerifyResult(0, reason, "last non-empty line is not 'FINAL: <expression>'", None, None)
    if version == "countdown-boxed-v5":
        m = _BARE_INT_RE.match(_normalize(expr, version)[0])
        answer = _answer_section(raw_output or "")
        if m and int(m.group(1)) == int(target) and answer is not None:
            cands = expression_candidates(answer, numbers, allow_unary, latex_frac=True)
            if cands:
                expr = cands[-1][0]       # the last complete expression in the answer section
    normalized, claims = _normalize(expr, version)
    try:
        tree, literals = parse_expression(normalized, allow_unary=allow_unary)
    except _Reject as rej:
        return VerifyResult(0, rej.reason, rej.detail, expr, None)
    if Counter(literals) != Counter(int(x) for x in numbers):
        return VerifyResult(0, "number_mismatch", _multiset_detail(literals, list(numbers)), expr, None)
    try:
        value = evaluate_exact(tree)
    except ZeroDivisionError:
        return VerifyResult(0, "division_by_zero", "division by zero", expr, None)
    if value != Fraction(int(target)):
        return VerifyResult(0, "wrong_value", f"value={value} target={target}", expr, str(value))
    bad_claims = [c for c in claims if c != int(target)]
    if bad_claims:
        return VerifyResult(0, "wrong_value", f"stated '= {bad_claims[0]}' but target={target}", expr, str(value))
    return VerifyResult(1, None, None, expr, str(value))


# ----------------------------------------------------------------------------- generator solutions
# reasoning-gym prints its reference solution with sympy, which sometimes emits a
# leading unary minus (e.g. "-11 + 57*(100 + 21)/(11*11)"). Such a solution is still
# a valid witness after an exact algebraic rewrite that removes every unary minus.
# This is used only to check that each question is solvable under the strict rules.
class _Unrewritable(Exception):
    pass


@dataclass
class _Num:
    value: int


@dataclass
class _Sum:
    pos: list
    neg: list


@dataclass
class _Prod:
    num: list
    den: list


def _terms(t):
    return (list(t.pos), list(t.neg)) if isinstance(t, _Sum) else ([t], [])


def _factors(t):
    return (list(t.num), list(t.den)) if isinstance(t, _Prod) else ([t], [])


def _make_sum(pos: list, neg: list):
    if pos:
        return _Sum(pos, neg)
    for i, term in enumerate(neg):
        flipped = _negate(term)
        if flipped is not None:
            return _Sum([flipped], neg[:i] + neg[i + 1:])
    raise _Unrewritable("sum without a positive term")


def _negate(t):
    """Unary-free tree whose value is -value(t), or None."""
    if isinstance(t, _Num):
        return None
    if isinstance(t, _Sum):
        if t.neg:
            return _Sum(list(t.neg), list(t.pos))
        for i, term in enumerate(t.pos):
            flipped = _negate(term)
            if flipped is not None:
                return _Sum([flipped], t.pos[:i] + t.pos[i + 1:])
        return None
    if isinstance(t, _Prod):
        for i, f in enumerate(t.num):
            nf = _negate(f)
            if nf is not None:
                return _Prod(t.num[:i] + [nf] + t.num[i + 1:], list(t.den))
        for i, f in enumerate(t.den):
            nf = _negate(f)
            if nf is not None:
                return _Prod(list(t.num), t.den[:i] + [nf] + t.den[i + 1:])
        return None
    raise TypeError(t)


def _signed_terms(sign: int, t) -> tuple[list, list]:
    pos, neg = _terms(t)
    return (pos, neg) if sign > 0 else (neg, pos)


def _build(node) -> tuple[int, object]:
    """Return (sign, tree) with value(node) == sign * value(tree) and tree unary-free."""
    if isinstance(node, ast.Expression):
        return _build(node.body)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return 1, _Num(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        s, t = _build(node.operand)
        return -s, t
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        ls, lt = _build(node.left)
        rs, rt = _build(node.right)
        if isinstance(node.op, ast.Sub):
            rs = -rs
        lp, ln = _signed_terms(ls, lt)
        rp, rn = _signed_terms(rs, rt)
        pos, neg = lp + rp, ln + rn
        if pos:
            return 1, (pos[0] if len(pos) == 1 and not neg else _Sum(pos, neg))
        try:  # all terms negative: absorb the sign into one term if possible
            return 1, _make_sum([], neg)
        except _Unrewritable:
            return -1, (neg[0] if len(neg) == 1 else _Sum(neg, []))
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div)):
        ls, lt = _build(node.left)
        rs, rt = _build(node.right)
        ln_, ld = _factors(lt)
        rn_, rd = _factors(rt)
        if isinstance(node.op, ast.Mult):
            return ls * rs, _Prod(ln_ + rn_, ld + rd)
        return ls * rs, _Prod(ln_ + rd, ld + rn_)
    raise _Unrewritable(f"unsupported node {type(node).__name__}")


def _build_positive(node):
    sign, tree = _build(node)
    if sign > 0:
        return tree
    flipped = _negate(tree)
    if flipped is None:
        raise _Unrewritable("cannot absorb overall sign")
    return flipped


def _fmt(t, as_factor: bool = False) -> str:
    if isinstance(t, _Num):
        return str(t.value)
    if isinstance(t, _Sum):
        s = " + ".join(_fmt(p) for p in t.pos) + "".join(" - " + _fmt(n) for n in t.neg)
        return f"({s})" if as_factor else s
    if isinstance(t, _Prod):
        return " * ".join(_fmt(f, True) for f in t.num) + "".join(" / " + _fmt(f, True) for f in t.den)
    raise TypeError(t)


def rewrite_without_unary(expr: str) -> Optional[str]:
    """Exact rewrite of an expression into the strict grammar, or None if impossible."""
    try:
        tree, _ = parse_expression(normalize_expression(expr, "countdown-strict-v1"), allow_unary=True)
        return _fmt(_build_positive(tree))
    except (_Reject, _Unrewritable):
        return None


def check_generator_solution(solution: str, numbers: list[int], target: int) -> dict:
    # the witness must pass the strictest version, so it is valid under every version
    strict = verify(f"FINAL: {solution}", numbers, target, truncated=False, version="countdown-strict-v1")
    rewritten = solution if strict.correct else rewrite_without_unary(solution)
    rewritten_ok = False
    if rewritten is not None:
        rewritten_ok = bool(verify(f"FINAL: {rewritten}", numbers, target, truncated=False,
                                   version="countdown-strict-v1").correct)
    return {
        "strict_ok": bool(strict.correct),
        "strict_failure": strict.failure_reason,
        "witness_expression": rewritten,
        "witness_ok": rewritten_ok,
    }
