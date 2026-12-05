"""Why does a model fail on a question?  Follow-up analysis of the formal banks.

Reads the scored formal pools (reference, audit), the question pools and the raw outputs.
Runs no inference and changes no stored data.

1. Outcome shares.  Every rollout has one outcome from the frozen verifier (correct or a
   failure reason). Failure reasons are grouped as
     truncated   : hit the max_new_tokens cap (finish_reason == "length")
     form        : missing_final, format_error (no parseable FINAL line)
     rules       : illegal_ast, number_mismatch, division_by_zero (parseable, breaks a rule)
     wrong_value : a legal expression with the wrong value
2. Question dependence of each outcome.  For outcome c let r_i = P(outcome c | question i).
   One rollout's indicator Y has Var(Y) = rbar (1 - rbar); the part explained by the question
   is tau^2 = Var(r_i).  ICC_c = tau^2 / (rbar (1 - rbar)) equals 1 when the question decides
   the outcome and 0 when every question has the same rate.  Both parts are estimated without
   bias: tau^2 by var(r_hat_i, ddof=1) - mean(r_hat_i (1 - r_hat_i) / (n_i - 1)), and
   rbar (1 - rbar) by r_bar (1 - r_bar) + var(r_hat_i, ddof=1) / m; ICC is their ratio, with
   question-level bootstrap percentile intervals (approximate).
3. A correct expression elsewhere in the output.  For each failed rollout the whole text is
   scanned for a complete expression that uses exactly the given numbers, follows the
   verifier's parsing rules and equals the target, and that is not an operand of a longer
   expression on the same line.  This counts failures that had a valid answer at some point.
4. Operator class of the generator's own solution (the witness).  W is decomposed by
   (number count x operators in the witness).  The witness is one known route to the target;
   a question can have other solutions.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from fractions import Fraction
from typing import Optional

import numpy as np
import pandas as pd

from .decomposition import decompose_w
from .verifier import _Reject, evaluate_exact, parse_expression

FORMAL_POOLS = ("reference", "audit")
ROLES = ("rlvr", "base")
OUTCOMES = ("correct", "truncated", "form", "rules", "wrong_value")
FAILURE_GROUPS = OUTCOMES[1:]
REASON_GROUP = {"truncated": "truncated", "missing_final": "form", "format_error": "form",
                "illegal_ast": "rules", "number_mismatch": "rules", "division_by_zero": "rules",
                "wrong_value": "wrong_value"}
OP2_LABELS = {"+-": "only + and -", "*/": "uses * or /"}
OP3_LABELS = {"+-": "only + and -", "*": "uses * (no /)", "/": "uses /"}

# ----------------------------------------------------------------------------- expression scan
_TEXT_REPLACEMENTS = (("\\(", " "), ("\\)", " "), ("\\[", " "), ("\\]", " "), ("\\left", " "),
                      ("\\right", " "), ("\\times", "*"), ("\\cdot", "*"), ("\\div", "/"),
                      ("×", "*"), ("÷", "/"), ("−", "-"), ("$", " "), ("{", " "),
                      ("}", " "))
_RUN_RE = re.compile(r"[0-9+\-*/() \t]+")
_INT_RE = re.compile(r"[0-9]+")
_OPS = set("+-*/")


def _balance(c: str) -> str:
    c = c.strip()
    while c.startswith("(") and c.count("(") > c.count(")"):
        c = c[1:].lstrip()
    while c.endswith(")") and c.count(")") > c.count("("):
        c = c[:-1].rstrip()
    return c


def _neighbour(s: str, i: int, step: int) -> str:
    while 0 <= i < len(s) and s[i] in " \t":
        i += step
    return s[i] if 0 <= i < len(s) else ""


def find_correct_expression(text: Optional[str], numbers: list[int], target: int,
                            allow_unary: bool = False) -> Optional[str]:
    """First complete expression in `text` that uses exactly `numbers` and equals `target`."""
    norm = text or ""
    for a, b in _TEXT_REPLACEMENTS:
        norm = norm.replace(a, b)
    want = Counter(int(x) for x in numbers)
    k, tgt = len(numbers), Fraction(int(target))
    seen: set[str] = set()
    for run in _RUN_RE.finditer(norm):
        s = run.group(0)
        ints = list(_INT_RE.finditer(s))
        for a in range(len(ints) - k + 1):
            win = ints[a:a + k]
            if Counter(int(m.group(0)) for m in win) != want:
                continue
            lo = win[0].start()
            while lo > 0 and s[lo - 1] in "( \t":
                lo -= 1
            hi = win[-1].end()
            while hi < len(s) and s[hi] in ") \t":
                hi += 1
            prev, nxt = _neighbour(s, lo - 1, -1), _neighbour(s, hi, 1)
            if prev in _OPS or nxt in _OPS or nxt.isdigit():
                continue  # an operand of a longer expression
            cand = _balance(s[lo:hi])
            if not cand or cand in seen:
                continue
            seen.add(cand)
            try:
                tree, lits = parse_expression(cand, allow_unary=allow_unary)
            except _Reject:
                continue
            if Counter(lits) != want:
                continue
            try:
                val = evaluate_exact(tree)
            except ZeroDivisionError:
                continue
            if val == tgt:
                return cand
    return None


# ----------------------------------------------------------------------------- question features
def operator_class(expr: Optional[str], three_way: bool = False) -> str:
    e = expr or ""
    if "/" in e:
        return "/" if three_way else "*/"
    if "*" in e:
        return "*" if three_way else "*/"
    return "+-"


# ----------------------------------------------------------------------------- statistics
def question_dependence(k, n, replicates: int = 1000, alpha: float = 0.05,
                        rng: np.random.Generator | None = None) -> dict:
    """rate, tau^2 (noise-corrected between-question variance) and ICC = tau^2 / Var(one rollout)."""
    k, n = np.asarray(k, dtype=float), np.asarray(n, dtype=float)
    if len(k) < 2 or np.any(n < 2):
        return {"m": int(len(k)), "rate": None, "tau2": None, "icc": None, "icc_ci": None}

    def est(kk, nn):
        r = kk / nn
        rbar = float(r.mean())
        s2 = float(r.var(ddof=1))
        tau2 = s2 - float(np.mean(r * (1 - r) / (nn - 1)))
        den = rbar * (1 - rbar) + s2 / len(r)   # unbiased for Var(Y) = E[r](1 - E[r])
        return rbar, tau2, (tau2 / den if den > 0 else math.nan)

    rbar, tau2, icc = est(k, n)
    rng = rng or np.random.default_rng(0)
    boots = []
    for _ in range(int(replicates)):
        sel = rng.integers(0, len(k), size=len(k))
        b = est(k[sel], n[sel])[2]
        if not math.isnan(b):
            boots.append(b)
    ci = None
    if len(boots) >= 10:
        lo, hi = np.quantile(boots, [alpha / 2, 1 - alpha / 2])
        ci = [float(lo), float(hi)]
    return {"m": int(len(k)), "rate": rbar, "tau2": tau2,
            "icc": None if math.isnan(icc) else float(icc), "icc_ci": ci}


def _subsets(df: pd.DataFrame):
    yield "all", df
    for nn in sorted(df["n_numbers"].unique()):
        yield int(nn), df[df["n_numbers"] == nn]


def _outcome_rows(df: pd.DataFrame) -> list[dict]:
    rows = []
    for role in ROLES:
        d_role = df[df["model_role"] == role]
        for label, d in _subsets(d_role):
            if not len(d):
                continue
            ok = d["outcome"] == "correct"
            rows.append({
                "role": role, "n_numbers": label, "rollouts": int(len(d)),
                "shares": {o: float((d["outcome"] == o).mean()) for o in OUTCOMES},
                "reasons": {r: float(v) for r, v in d["reason"].value_counts(normalize=True).items()},
                "median_tokens_correct": float(d.loc[ok, "output_tokens"].median()) if ok.any() else None,
                "median_tokens_failed": float(d.loc[~ok, "output_tokens"].median()) if (~ok).any() else None,
            })
    return rows


def _dependence_rows(df: pd.DataFrame, replicates: int, alpha: float, seed: int) -> list[dict]:
    rows = []
    rng = np.random.default_rng(seed)
    for role in ROLES:
        d_role = df[df["model_role"] == role]
        for label, d in _subsets(d_role):
            if not len(d):
                continue
            n = d.groupby("record_id").size()
            for o in OUTCOMES + ("solved_anywhere",):
                hit = (d["outcome"] == o) if o != "solved_anywhere" else d["solved_anywhere"]
                k = hit.groupby(d["record_id"]).sum().reindex(n.index)
                res = question_dependence(k.values, n.values, replicates, alpha, rng)
                rows.append({"role": role, "n_numbers": label, "outcome": o, **res})
    return rows


def _found_rows(df: pd.DataFrame) -> list[dict]:
    rows = []
    for role in ROLES:
        d_role = df[df["model_role"] == role]
        for label, d in _subsets(d_role):
            if not len(d):
                continue
            fail = d[d["outcome"] != "correct"]
            by_group = {}
            for g in FAILURE_GROUPS:
                f = fail[fail["outcome"] == g]
                by_group[g] = {"failures": int(len(f)),
                               "found_share": float(f["found_elsewhere"].mean()) if len(f) else None}
            rows.append({
                "role": role, "n_numbers": label, "rollouts": int(len(d)),
                "strict_accuracy": float((d["outcome"] == "correct").mean()),
                "accuracy_counting_found": float(d["solved_anywhere"].mean()),
                "failures": int(len(fail)),
                "found_share_of_failures": float(fail["found_elsewhere"].mean()) if len(fail) else None,
                "by_failure_group": by_group,
            })
    return rows


def _decompose_by(df: pd.DataFrame, qinfo: pd.DataFrame, column: str, replicates: int, alpha: float,
                  seed: int) -> dict:
    counts = df.groupby(["record_id", "model_role"]).agg(k=("correct", "sum"), n=("correct", "size")).unstack()
    counts = counts.dropna()
    ids = counts.index
    kB, nB = counts[("k", "base")].values, counts[("n", "base")].values
    kR, nR = counts[("k", "rlvr")].values, counts[("n", "rlvr")].values
    info = qinfo.set_index("record_id").loc[ids]
    groups = [f"{int(a)}:{b}" for a, b in zip(info["n_numbers"], info[column])]
    res = decompose_w(kB, nB, kR, nR, groups, replicates, alpha, np.random.default_rng(seed))
    return {"attribute": f"n_numbers x {column}", **res}


def analyze_failure_modes(scores: pd.DataFrame, questions: dict[str, list[dict]],
                          raw_by_request: dict[str, str], allow_unary: bool = False,
                          replicates: int = 1000, alpha: float = 0.05, seed: int = 0,
                          examples_per_cell: int = 3) -> tuple[dict, list[dict]]:
    """Returns (results by pool, example failures). `questions` maps pool -> question rows."""
    out: dict = {}
    examples: list[dict] = []
    for pi, pool in enumerate(FORMAL_POOLS):
        qs = {q["record_id"]: q for q in questions.get(pool, [])}
        d = scores[(scores["pool"] == pool) & (scores["status"] == "ok")].copy()
        if not len(d) or not qs:
            continue
        d = d[d["record_id"].isin(qs)]
        d["n_numbers"] = d["record_id"].map(lambda r: len(qs[r]["numbers"]))
        d["reason"] = d["failure_reason"].fillna("correct")
        d["outcome"] = d["reason"].map(lambda r: "correct" if r == "correct" else REASON_GROUP.get(r, "form"))
        found = []
        for rid, rec_id, outcome in zip(d["request_id"], d["record_id"], d["outcome"]):
            if outcome == "correct":
                found.append(None)
                continue
            q = qs[rec_id]
            found.append(find_correct_expression(raw_by_request.get(rid), q["numbers"], q["target"], allow_unary))
        d["found_expression"] = found
        d["found_elsewhere"] = d["found_expression"].notna() & (d["outcome"] != "correct")
        d["solved_anywhere"] = (d["outcome"] == "correct") | d["found_elsewhere"]

        qinfo = pd.DataFrame([{
            "record_id": r, "n_numbers": len(q["numbers"]),
            "op2": operator_class((q.get("solution_check") or {}).get("witness_expression") or q.get("generator_solution")),
            "op3": operator_class((q.get("solution_check") or {}).get("witness_expression") or q.get("generator_solution"),
                                  three_way=True)} for r, q in qs.items()])
        out[pool] = {
            "n_questions": int(d["record_id"].nunique()),
            "depth": int(d.groupby(["record_id", "model_role"]).size().max()),
            "outcomes": _outcome_rows(d),
            "question_dependence": _dependence_rows(d, replicates, alpha, seed + 10 * pi),
            "found_elsewhere": _found_rows(d),
            "decomposition_by_operator": _decompose_by(d, qinfo, "op2", replicates, alpha, seed + 10 * pi + 1),
            "decomposition_by_operator_3way": _decompose_by(d, qinfo, "op3", replicates, alpha, seed + 10 * pi + 2),
            "questions_by_operator": qinfo.groupby(["n_numbers", "op3"]).size().rename("m").reset_index()
                                          .to_dict(orient="records"),
        }
        if pool == "reference":
            fails = d[(d["model_role"] == "rlvr") & (d["outcome"] != "correct")]
            for (nn, reason), g in fails.groupby(["n_numbers", "reason"]):
                one_per_question = g.sort_values("request_id").drop_duplicates("record_id")
                for _, row in one_per_question.head(examples_per_cell).iterrows():
                    q = qs[row["record_id"]]
                    examples.append({"pool": pool, "role": "rlvr", "n_numbers": int(nn), "reason": reason,
                                     "record_id": row["record_id"], "numbers": list(q["numbers"]),
                                     "target": q["target"], "output_tokens": row["output_tokens"],
                                     "found_expression": row["found_expression"],
                                     "output_tail": (raw_by_request.get(row["request_id"]) or "")[-800:]})
    return out, examples


# ----------------------------------------------------------------------------- markdown
def _pct(x) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.0%}"


def _f(x, nd=3) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}"


def _ci(ci, nd=2) -> str:
    return f"[{ci[0]:.{nd}f}, {ci[1]:.{nd}f}]" if ci else ""


def _nn(label) -> str:
    return "all" if label == "all" else f"{label} numbers"


def render_markdown(res: dict, heading: str = "## 4c. Why does each model fail? (failure modes)") -> list[str]:
    L = [heading, "",
         "Outcomes come from the frozen verifier: truncated = hit the token cap; form = no parseable FINAL "
         "line; rules = parseable but breaks a rule (wrong numbers, illegal syntax, division by zero); "
         "wrong_value = legal expression with the wrong value. Shares are of all rollouts.", ""]
    for pool, r in res.items():
        L += [f"### {pool} pool ({r['n_questions']} questions x {r['depth']} rollouts per model)", "",
              "| model | questions | correct | truncated | form | rules | wrong value | median tokens (correct / failed) |",
              "|---|---|---:|---:|---:|---:|---:|---|"]
        for row in r["outcomes"]:
            s = row["shares"]
            L.append(f"| {row['role']} | {_nn(row['n_numbers'])} | {_pct(s['correct'])} | {_pct(s['truncated'])} | "
                     f"{_pct(s['form'])} | {_pct(s['rules'])} | {_pct(s['wrong_value'])} | "
                     f"{_f(row['median_tokens_correct'], 0)} / {_f(row['median_tokens_failed'], 0)} |")
        L += ["", "Correct expression elsewhere in a failed output (complete, exact numbers, equals the target):", "",
              "| model | questions | strict acc. | acc. counting these | share of failures | "
              "...of truncated | ...of form | ...of rules | ...of wrong value |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
        for row in r["found_elsewhere"]:
            b = row["by_failure_group"]
            L.append(f"| {row['role']} | {_nn(row['n_numbers'])} | {_pct(row['strict_accuracy'])} | "
                     f"{_pct(row['accuracy_counting_found'])} | {_pct(row['found_share_of_failures'])} | " +
                     " | ".join(f"{_pct(b[g]['found_share'])} (n={b[g]['failures']})" for g in FAILURE_GROUPS) + " |")
        L += ["", "Question dependence (RLVR). rate = share of rollouts with this outcome; ICC = share of a single "
              "rollout's variance explained by which question it is (1 = the question decides, 0 = same rate on "
              "every question); solved_anywhere = correct, or a correct expression appears elsewhere in the output; "
              "95% bootstrap interval, approximate.", "",
              "| questions | outcome | rate | ICC [CI] |", "|---|---|---:|---|"]
        for row in r["question_dependence"]:
            if row["role"] != "rlvr" or row["rate"] is None or row["rate"] < 0.005:
                continue
            L.append(f"| {_nn(row['n_numbers'])} | {row['outcome']} | {_pct(row['rate'])} | "
                     f"{_f(row['icc'], 2)} {_ci(row['icc_ci'])} |")
        for key, labels, title in (("decomposition_by_operator", OP2_LABELS,
                                    "W split by number count x operators in the generator's solution"),
                                   ("decomposition_by_operator_3way", OP3_LABELS, "Finer operator split")):
            dec = r[key]
            L += ["", f"{title}:", ""]
            if not dec.get("valid"):
                L.append(f"(not computed: {dec.get('reason')})")
                continue
            L += ["| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |",
                  "|---|---:|---:|---:|---|---|"]
            for g in dec["groups"]:
                nn, op = str(g["group"]).split(":", 1)
                L.append(f"| {nn} numbers, {labels.get(op, op)} | {g['m']} | {_f(g['base_accuracy'])} | "
                         f"{_f(g['rlvr_accuracy'])} | {_f(g['mean_gain'])} {_ci(g['mean_gain_ci'], 3)} | "
                         f"{_f(g['w_within'], 4)} {_ci(g['w_within_ci'], 4)} |")
            sci = dec["share_between_ci"]
            L.append(f"\nTotal W {_f(dec['w_total'], 4)} = between {_f(dec['between'], 4)} + within "
                     f"{_f(dec['within'], 4)}; between share {_pct(dec['share_between'])} "
                     + (f"[{sci[0]:.0%}, {sci[1]:.0%}]" if sci else "") + ".")
        L.append("")
    L.append("The witness is one known solution produced by the generator; a question can have others.")
    return L


def render_examples(examples: list[dict]) -> list[str]:
    L = ["# Example RLVR failures (reference pool, last 800 characters of each output)", ""]
    for e in examples:
        L += [f"## {e['n_numbers']} numbers, {e['reason']}: {e['record_id']}", "",
              f"numbers {e['numbers']}, target {e['target']}, output tokens {e['output_tokens']}, "
              f"correct expression elsewhere: {e['found_expression'] or 'none'}", "", "```text",
              e["output_tail"].replace("```", "'''"), "```", ""]
    return L


# ----------------------------------------------------------------------------- pilot diagnosis
_INT_ONLY_RE = re.compile(r"^\s*\(?\s*([0-9]+)\s*\)?\s*$")


def _looping(text: str, tail: int = 200, min_repeats: int = 3) -> bool:
    """The last `tail` characters occur at least `min_repeats` times in the output (a repetition loop)."""
    t = (text or "").rstrip()
    if len(t) < tail * min_repeats:
        return False
    return t.count(t[-tail:]) >= min_repeats


def _answer_section(text: str) -> str:
    t = text or ""
    k = t.rfind("</think>")
    return t[k + len("</think>"):] if k >= 0 else ""


def diagnose_pilot(scores: pd.DataFrame, rows: list[dict], raw_by_request: dict[str, str],
                   allow_unary: bool = False, examples: int = 6) -> list[str]:
    """Pilot-only look at why outputs fail: truncation (inside the reasoning or in the answer, looping
    or not), what a number_mismatch answer contains (often the target value alone), and whether a
    correct expression was written elsewhere. Reads pilot data only; changes nothing."""
    qs = {q["record_id"]: q for q in rows}
    d = scores[(scores["status"] == "ok") & scores["record_id"].isin(qs)].copy()
    d["n_numbers"] = d["record_id"].map(lambda r: len(qs[r]["numbers"]))
    d["reason"] = d["failure_reason"].fillna("correct")
    d["text"] = d["request_id"].map(lambda r: raw_by_request.get(r, ""))
    L = ["# Pilot diagnosis", ""]
    L += ["| model | questions | n | correct | truncated | number_mismatch | other | acc. among finished |",
          "|---|---|---:|---:|---:|---:|---:|---:|"]
    for role in ROLES:
        for label, g in _subsets(d[d["model_role"] == role]):
            if not len(g):
                continue
            fin = g[g["reason"] != "truncated"]
            other = 1 - g["reason"].isin(["correct", "truncated", "number_mismatch"]).mean()
            L.append(f"| {role} | {_nn(label)} | {len(g)} | {_pct((g['reason'] == 'correct').mean())} | "
                     f"{_pct((g['reason'] == 'truncated').mean())} | {_pct((g['reason'] == 'number_mismatch').mean())} | "
                     f"{_pct(other)} | {_pct((fin['reason'] == 'correct').mean() if len(fin) else None)} |")
    L += ["", "## Truncated outputs", "",
          "| model | truncated | reached </think> (cut in the answer) | looping at the end | correct expression already written |",
          "|---|---:|---:|---:|---:|"]
    for role in ROLES:
        t = d[(d["model_role"] == role) & (d["reason"] == "truncated")]
        if not len(t):
            continue
        found = [find_correct_expression(x, qs[r]["numbers"], qs[r]["target"], allow_unary) is not None
                 for x, r in zip(t["text"], t["record_id"])]
        L.append(f"| {role} | {len(t)} | {_pct(t['text'].str.contains('</think>', regex=False).mean())} | "
                 f"{_pct(t['text'].map(_looping).mean())} | {_pct(float(np.mean(found)))} |")
    L += ["", "## number_mismatch: what was in the box", "",
          "| model | n | target value alone | another number alone | an expression | correct expression in the answer section | ...anywhere |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    ex_lines = []
    for role in ROLES:
        m = d[(d["model_role"] == role) & (d["reason"] == "number_mismatch")]
        if not len(m):
            continue
        kinds, in_answer, anywhere = [], [], []
        for _, row in m.iterrows():
            q = qs[row["record_id"]]
            e = str(row.get("extracted_expression") or "")
            mm = _INT_ONLY_RE.match(e)
            kinds.append("target" if mm and int(mm.group(1)) == int(q["target"]) else "number" if mm else "expr")
            in_answer.append(find_correct_expression(_answer_section(row["text"]), q["numbers"], q["target"],
                                                     allow_unary) is not None)
            anywhere.append(find_correct_expression(row["text"], q["numbers"], q["target"], allow_unary) is not None)
            if len(ex_lines) < 2 * examples and sum(1 for x in ex_lines if x.startswith(f"- {role}")) < examples:
                ex_lines.append(f"- {role}: numbers {q['numbers']}, target {q['target']}: box `{e[:80]}`; "
                                f"correct expression in the answer section: {in_answer[-1]}")
        k = pd.Series(kinds)
        L.append(f"| {role} | {len(m)} | {_pct((k == 'target').mean())} | {_pct((k == 'number').mean())} | "
                 f"{_pct((k == 'expr').mean())} | {_pct(float(np.mean(in_answer)))} | {_pct(float(np.mean(anywhere)))} |")
    L += ["", "Examples:", *ex_lines, "", "## Output length (tokens, median)", "",
          "| model | correct | finished, not correct | truncated (= cap) |", "|---|---:|---:|---:|"]
    for role in ROLES:
        g = d[d["model_role"] == role]
        med = lambda x: _f(float(x.median()), 0) if len(x) else "n/a"  # noqa: E731
        L.append(f"| {role} | {med(g.loc[g['reason'] == 'correct', 'output_tokens'])} | "
                 f"{med(g.loc[~g['reason'].isin(['correct', 'truncated']), 'output_tokens'])} | "
                 f"{med(g.loc[g['reason'] == 'truncated', 'output_tokens'])} |")
    return L
