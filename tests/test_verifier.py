import pytest

from rlvr_audit.verifier import check_generator_solution, rewrite_without_unary, verify

NUMS = [25, 3, 7, 50]
TARGET = 25 * 3 + 50 - 7  # 118


def v(text, numbers=NUMS, target=TARGET, truncated=False, **kw):
    return verify(text, numbers, target, truncated, **kw)


def test_correct_expression_with_reasoning():
    r = v("Let me think.\n25*3 = 75\n\nFINAL: 25*3 + 50 - 7\n\n")
    assert r.correct == 1 and r.failure_reason is None and r.value == "118"


def test_unicode_operator_glyphs_are_normalised():
    assert v("FINAL: 25×3 + 50 − 7").correct == 1
    assert verify("FINAL: 50÷25*3 + 7", NUMS, 13, False).correct == 1


def test_duplicate_numbers_must_match_multiplicity():
    nums = [5, 5, 2, 1]
    assert verify("FINAL: 5*5 - 2 - 1", nums, 22, False).correct == 1
    r = verify("FINAL: 5*2 - 1", nums, 9, False)  # one 5 missing
    assert r.failure_reason == "number_mismatch" and "missing=[5]" in r.failure_detail
    r = verify("FINAL: 5*5*5 - 2 - 1", nums, 122, False)  # extra 5
    assert r.failure_reason == "number_mismatch"


def test_missing_and_extra_numbers():
    assert v("FINAL: 25*3 + 50").failure_reason == "number_mismatch"
    assert v("FINAL: 25*3 + 50 - 7 + 1 - 1").failure_reason == "number_mismatch"


def test_division_by_zero():
    r = verify("FINAL: 5/(3-3) + 1", [5, 3, 3, 1], 1, False)
    assert r.failure_reason == "division_by_zero"


def test_exact_rational_arithmetic():
    # 1/3*3 == 1 exactly; float arithmetic would also pass here, but 7/3 must not equal 2
    assert verify("FINAL: 1/3*3 + 4", [1, 3, 3, 4], 5, False).correct == 1
    assert verify("FINAL: 7/3", [7, 3], 2, False).failure_reason == "wrong_value"


@pytest.mark.parametrize("expr", ["2.5*2", "25*3 + 50 - 7.0", "25*3 + 50 - 7.", "1e2", "3j"])
def test_floats_and_non_integer_literals_rejected(expr):
    assert v(f"FINAL: {expr}").failure_reason == "illegal_ast"


@pytest.mark.parametrize("expr", [
    "__import__('os').system('echo hi')", "x + 1", "abs(-3)", "(25).real", "'25'", "True + 1",
    "2**3", "25 // 3", "25 % 3", "25 ^ 3", "[25, 3]", "0x19 + 3", "1_0 + 3", "-25 + 3*50 + 7",
])
def test_code_injection_and_illegal_nodes(expr):
    r = v(f"FINAL: {expr}")
    assert r.correct == 0 and r.failure_reason in {"illegal_ast", "format_error"}


def test_unary_minus_rejected_by_default_but_configurable():
    assert v("FINAL: -7 + 25*3 + 50").failure_reason == "illegal_ast"
    assert v("FINAL: -7 + 25*3 + 50", allow_unary=True).correct == 1


def test_truncated_output_always_fails_even_with_correct_line():
    r = v("FINAL: 25*3 + 50 - 7", truncated=True)
    assert r.correct == 0 and r.failure_reason == "truncated"


@pytest.mark.parametrize("text", [
    "", "   \n\n", "The answer is 25*3 + 50 - 7", "FINAL: 25*3 + 50 - 7\nHope this helps!",
    "final: 25*3 + 50 - 7", "**FINAL:** 25*3 + 50 - 7",
])
def test_missing_final(text):
    assert v(text).failure_reason == "missing_final"


@pytest.mark.parametrize("text", ["FINAL:", "FINAL: 25*3 + 50 - 7 = 118", "FINAL: (25*3 + 50 - 7",
                                  "FINAL: 25*3 + 50 - 7;"])
def test_format_errors(text):
    assert v(text).failure_reason == "format_error"


def test_only_last_nonempty_line_counts():
    # an earlier correct FINAL line does not rescue a wrong last one
    r = v("FINAL: 25*3 + 50 - 7\nFINAL: 25 + 3 + 50 + 7")
    assert r.failure_reason == "wrong_value"


def test_overlong_and_deeply_nested_inputs_fail_safely():
    assert v("FINAL: " + "(" * 300 + "1" + ")" * 300).failure_reason == "format_error"
    assert v("FINAL: " + "+".join(["1"] * 400)).failure_reason == "format_error"


def test_generator_solution_rewrite():
    for expr, nums, tgt in [("-11 + 57*(100 + 21)/(11*11)", [11, 57, 100, 21, 11, 11], 46),
                            ("2*(-81 + (82 + 92)/2)", [2, 81, 82, 92, 2], 12),
                            ("-88 - 20 + (86*50 + 80)/20", [88, 20, 86, 50, 80, 20], 111)]:
        res = check_generator_solution(expr, nums, tgt)
        assert not res["strict_ok"] and res["witness_ok"], res
    assert rewrite_without_unary("-(3-10)*2") == "(10 - 3) * 2"


def test_generator_solutions_valid_on_real_generator():
    from rlvr_audit.questions import generate_pool
    from rlvr_audit.common import load_config
    import pathlib
    cfg = load_config(pathlib.Path(__file__).parents[1] / "configs" / "countdown_default.yaml")
    rows = generate_pool(cfg, "pilot")  # raises if any solution is not a strict-grammar witness
    assert len(rows) == 24
    for r in rows:
        assert verify(f"FINAL: {r['solution_check']['witness_expression']}", r["numbers"], r["target"], False).correct
        assert 4 <= len(r["numbers"]) <= 6 and 1 <= r["target"] <= 1000
