import itertools
import math

import numpy as np
import pandas as pd
from scipy.stats import binom

from rlvr_audit.failure_modes import (analyze_failure_modes, find_correct_expression, operator_class,
                                      question_dependence, render_examples, render_markdown)

NUMS, TARGET = [25, 75, 2], 200


def test_finds_expression_written_mid_text():
    text = "Let me try.\n(25 + 75) * 2 = 200, good.\nFINAL: 25 + 75 * 2"
    assert find_correct_expression(text, NUMS, TARGET) == "(25 + 75) * 2"


def test_latex_and_unicode_forms():
    assert find_correct_expression(r"so \[ (25 + 75) \times 2 \]", NUMS, TARGET) == "(25 + 75) * 2"
    assert find_correct_expression("answer: (75 + 25) × 2.", NUMS, TARGET) == "(75 + 25) * 2"
    assert find_correct_expression(r"\boxed{2 \cdot (25 + 75)}", NUMS, TARGET) == "2 * (25 + 75)"


def test_unbalanced_leading_paren_is_trimmed():
    assert find_correct_expression("Thus ((25 + 75) * 2 is it", NUMS, TARGET) == "(25 + 75) * 2"


def test_rejects_operands_of_longer_expressions_and_wrong_answers():
    assert find_correct_expression("(25 + 75) * 2 - 1 = 199", NUMS, TARGET) is None
    assert find_correct_expression("1 + (25 + 75) * 2", NUMS, TARGET) is None
    assert find_correct_expression("25 + 75 + 2 = 102", NUMS, TARGET) is None
    assert find_correct_expression("25 + 25 + 75 * 2", NUMS, TARGET) is None   # reuses a number
    assert find_correct_expression("25 + 75 = 100\n100 * 2 = 200", NUMS, TARGET) is None  # steps only
    assert find_correct_expression("-3 + 5", [3, 5], 2) is None                # unary minus
    assert find_correct_expression("", NUMS, TARGET) is None
    assert find_correct_expression(None, NUMS, TARGET) is None


def test_operator_class():
    assert operator_class("25 + 75 - 2") == "+-"
    assert operator_class("(25 + 75) * 2") == "*/"
    assert operator_class("(25 + 75) * 2", three_way=True) == "*"
    assert operator_class("75 / 25 * 2", three_way=True) == "/"


def test_tau2_is_unbiased_by_exact_enumeration():
    # fixed question rates and unequal depths: E[tau2_hat] equals the variance of the rates (ddof=1)
    r, n = np.array([0.2, 0.7, 0.45]), np.array([3, 4, 5])
    expect = 0.0
    for ks in itertools.product(*(range(int(m) + 1) for m in n)):
        prob = np.prod([binom.pmf(k, m, p) for k, m, p in zip(ks, n, r)])
        rh = np.array(ks) / n
        expect += prob * (rh.var(ddof=1) - np.mean(rh * (1 - rh) / (n - 1)))
    assert math.isclose(expect, r.var(ddof=1), abs_tol=1e-12)


def test_icc_extremes():
    rng = np.random.default_rng(1)
    # every question decides its outcome: ICC = 1
    k = np.array([0, 16, 0, 16, 16, 0, 0, 16])
    res = question_dependence(k, np.full(8, 16), replicates=50, rng=rng)
    assert math.isclose(res["icc"], 1.0, rel_tol=1e-9)
    # same coin for every question: ICC near 0
    k = rng.binomial(64, 0.5, size=400)
    res = question_dependence(k, np.full(400, 64), replicates=50, rng=rng)
    assert abs(res["icc"]) < 0.02


def _synthetic():
    qs = []
    # groups (size:operators): 3:+- twice, 4:*/ twice; three-way: 3:+- twice, 4:* once, 4:/ once
    for i, (nums, tgt, wit) in enumerate([([25, 75, 2], 102, "25 + 75 + 2"), ([3, 5, 7], 15, "3 + 5 + 7"),
                                         ([1, 2, 3, 4], 24, "1*2*3*4"), ([2, 3, 4, 6], 36, "6/2*3*4")]):
        qs.append({"record_id": f"reference-{i}", "numbers": nums, "target": tgt,
                   "solution_check": {"witness_expression": wit}})
    rows, raw = [], {}
    texts = {
        "correct": lambda q: (None, f"ok\nFINAL: {q['solution_check']['witness_expression']}"),
        "truncated": lambda q: ("truncated", f"try {q['solution_check']['witness_expression']} then " + "x " * 50),
        "missing_final": lambda q: ("missing_final", "I give up"),
        "wrong_value": lambda q: ("wrong_value", "FINAL: 1 + 1"),
    }
    order = ["correct", "truncated", "missing_final", "wrong_value"]
    for q in qs:
        for role in ("base", "rlvr"):
            for j in range(4):
                kind = order[j] if role == "rlvr" else ("missing_final" if j else "wrong_value")
                reason, text = texts[kind](q)
                rid = f"{q['record_id']}-{role}-{j}"
                raw[rid] = text
                rows.append({"request_id": rid, "pool": "reference", "record_id": q["record_id"],
                             "model_role": role, "rollout_index": j, "status": "ok", "output_tokens": 100 + j,
                             "correct": 1.0 if reason is None else 0.0, "failure_reason": reason})
    return pd.DataFrame(rows), {"reference": qs}, raw


def test_analysis_on_synthetic_bank():
    scores, qs, raw = _synthetic()
    res, examples = analyze_failure_modes(scores, qs, raw, replicates=20)
    r = res["reference"]
    rl_all = next(x for x in r["outcomes"] if x["role"] == "rlvr" and x["n_numbers"] == "all")
    assert math.isclose(sum(rl_all["shares"].values()), 1.0)
    assert rl_all["shares"] == {"correct": 0.25, "truncated": 0.25, "form": 0.25, "rules": 0.0, "wrong_value": 0.25}
    found = next(x for x in r["found_elsewhere"] if x["role"] == "rlvr" and x["n_numbers"] == "all")
    assert found["by_failure_group"]["truncated"]["found_share"] == 1.0   # the witness was written before the cap
    assert found["by_failure_group"]["form"]["found_share"] == 0.0
    assert math.isclose(found["accuracy_counting_found"], 0.5)
    assert r["decomposition_by_operator"]["valid"]          # 2 questions per (size, operator) group
    assert not r["decomposition_by_operator_3way"]["valid"]  # some 3-way groups have one question
    md = "\n".join(render_markdown(res))
    assert "| rlvr | all | 25% | 25% | 25% | 0% | 25% |" in md
    assert "not computed" in md
    assert examples and "## 3 numbers" in "\n".join(render_examples(examples))


def test_pilot_diagnosis_reads_boxes_and_loops():
    from rlvr_audit.failure_modes import _looping, diagnose_pilot
    loop = "think " + "Wait, let me try 38 + 59 again. " * 40
    assert _looping(loop) and not _looping("short answer")
    q = {"record_id": "pilot-0", "numbers": [38, 59, 58], "target": 39}
    rows = [{"request_id": "a", "pool": "pilot", "record_id": "pilot-0", "model_role": "rlvr", "status": "ok",
             "output_tokens": 900, "correct": 0.0, "failure_reason": "number_mismatch", "extracted_expression": "39"},
            {"request_id": "b", "pool": "pilot", "record_id": "pilot-0", "model_role": "rlvr", "status": "ok",
             "output_tokens": 16384, "correct": 0.0, "failure_reason": "truncated", "extracted_expression": None},
            {"request_id": "c", "pool": "pilot", "record_id": "pilot-0", "model_role": "rlvr", "status": "ok",
             "output_tokens": 700, "correct": 1.0, "failure_reason": None, "extracted_expression": "(59 - 58) + 38"}]
    raw = {"a": "<think>ok</think>\nSo (59 - 58) + 38 = 39.\n\\boxed{39}", "b": loop,
           "c": "</think>\n\\boxed{(59 - 58) + 38}"}
    md = "\n".join(diagnose_pilot(pd.DataFrame(rows), [q], raw))
    assert "| rlvr | 1 | 100% | 0% | 0% | 100% | 100% |" in md      # boxed the target; expression in the answer
    assert "| rlvr | 1 | 0% | 100% | 0% |" in md                       # truncated inside the reasoning, looping
