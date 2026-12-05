import pytest

from rlvr_audit.verifier import check_generator_solution, rewrite_without_unary, verify

V1, V2, V3, VB = "countdown-strict-v1", "countdown-strict-v2", "countdown-strict-v3", "countdown-boxed-v3"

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


@pytest.mark.parametrize("expr", ["2.5*2", "25*3 + 50 - 7.0", "1e2", "3j"])
def test_floats_and_non_integer_literals_rejected(expr):
    assert v(f"FINAL: {expr}").failure_reason == "illegal_ast"


def test_trailing_period_is_float_in_v1_and_punctuation_in_v2():
    assert v("FINAL: 25*3 + 50 - 7.", version=V1).failure_reason == "illegal_ast"
    assert v("FINAL: 25*3 + 50 - 7.").correct == 1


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


@pytest.mark.parametrize("version", [V1, V2])
@pytest.mark.parametrize("text", [
    "", "   \n\n", "The answer is 25*3 + 50 - 7", "FINAL: 25*3 + 50 - 7\nHope this helps!",
    "final: 25*3 + 50 - 7", "Final answer: 25*3 + 50 - 7",
])
def test_missing_final(text, version):
    assert v(text, version=version).failure_reason == "missing_final"


@pytest.mark.parametrize("version", [V1, V2])
@pytest.mark.parametrize("text", ["FINAL:", "FINAL: (25*3 + 50 - 7", "FINAL: 25*3 + 50 - 7;", "**FINAL:** Not possible."])
def test_format_errors(text, version):
    assert v(text, version=version).failure_reason in {"format_error", "missing_final"}
    assert v(text, version=version).correct == 0


@pytest.mark.parametrize("text", [
    "**FINAL:** 25*3 + 50 - 7", "**FINAL**: 25*3 + 50 - 7", "FINAL: `25*3 + 50 - 7`", "FINAL: $25*3 + 50 - 7$",
    "**FINAL:** \\(25 \\times 3 + 50 - 7\\)", "FINAL: \\[ 25 \\cdot 3 + 50 - 7 \\]", "FINAL: \\boxed{25*3+50-7}",
    "FINAL: 25*3 + 50 - 7 = 118", "**FINAL:** `25*3 + 50 - 7` = 118.", "FINAL: \\left(25*3\\right) + 50 - 7",
])
@pytest.mark.parametrize("version", [V2, V3, VB])
def test_v2_accepts_presentation_wrappers_that_v1_rejects(text, version):
    assert v(text, version=version).correct == 1, v(text, version=version)
    assert v(text, version=V1).correct == 0


def test_v2_stated_value_must_equal_target():
    r = v("FINAL: 25*3 + 50 - 7 = 117")
    assert r.correct == 0 and r.failure_reason == "wrong_value" and "117" in r.failure_detail


def test_v2_does_not_strip_inside_the_expression():
    assert v("FINAL: 25**3 + 50 - 7").failure_reason == "illegal_ast"      # power stays illegal
    assert v("**FINAL:** 25*3 + 50 - 7 + \\frac{1}{1}").correct == 0          # LaTeX fractions unsupported
    with pytest.raises(ValueError):
        v("FINAL: 1", version="countdown-strict-v9")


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
        t = cfg["task"]
        assert t["min_numbers"] <= len(r["numbers"]) <= t["max_numbers"]
        assert t["min_target"] <= r["target"] <= t["max_target"]


# Real outputs from pilot round 3 (numbers, target, text, expected under strict-v3, expected under boxed-v3)
PILOT_R3 = [
    ([34, 22, 62], 74, "**FINAL: (34 + 62) - 22振**", 1, 1),
    ([34, 22, 62], 74, "**FINAL:** 34 + (62 - 22) Österreich", 1, 1),
    ([34, 22, 62], 74, "**FINAL:** 62 - 22 + 34 = 74\nSo:\n**FINAL:** 62 - 22 + 34 rubble", 1, 1),
    ([22, 49, 72], 45, "\\[\n(72 + 22) - 49 = 45\n\\]\n**FINAL:** \\((72 + 22) - 49", 1, 1),
    ([34, 22, 62], 74, "So, the final answer is:\n\\[\n\\boxed{34 + 62 - 22}\n\\]", 0, 1),
    ([34, 22, 62], 74, "\\[\n\\boxed{\\text{FINAL: } 62 - 22 + 34}\n\\]", 0, 1),
    ([34, 22, 62], 74, "\\[\n\\boxed{62 - 22 + 34}\n\\]\nThis solution uses all three numbers.", 0, 0),
    ([30, 60, 1, 51], 39, "\\[\n\\boxed{60 - (51 - 30)}\n\\]", 0, 0),   # leaves out the 1
    ([34, 22, 62], 74, "**Final Expression:**\n\\[ (62 - 22) + 34 \\]", 0, 0),
    ([64, 66, 92], 28, "FINAL: <expression>توزيعات", 0, 0),
    ([31, 38, 78], 85, "FINAL: <expression> diminish", 0, 0),
    ([22, 49, 72], 45, "Therefore\nFINAL: No solution found.", 0, 0),
    ([34, 22, 62], 74, "FINAL: 62 - 22 + 34 is not 75", 0, 0),
    ([34, 22, 62], 74, "FINAL: 62 - 22 + 34 (approximately)", 0, 0),
    ([2, 3, 70], 78, "FINAL: 2**3 + 70 rubble", 0, 0),
    ([3, 1], 4, "FINAL: 3j + 1", 0, 0),
]


@pytest.mark.parametrize("numbers,target,text,exp_v3,exp_boxed", PILOT_R3)
def test_v3_family_on_pilot_round3_outputs(numbers, target, text, exp_v3, exp_boxed):
    assert verify(text, numbers, target, False, version=V3).correct == exp_v3
    assert verify(text, numbers, target, False, version=VB).correct == exp_boxed
    assert verify(text, numbers, target, True, version=VB).correct == 0      # truncated always fails


# ----------------------------------------------------------------------------- countdown-boxed-v4
V4 = "countdown-boxed-v4"


def _v4(text, numbers, target, truncated=False):
    return verify(text, numbers, target, truncated, version=V4)


def test_v4_reads_an_r1_style_ending():
    text = ("<think>\nLet me try 59 - 58 = 1, then 1 + 38 = 39.\n</think>\n\n"
            "**Final Answer**\n\\[\n\\boxed{(59 - 58) + 38}\n\\]")
    assert _v4(text, [38, 59, 58], 39).correct == 1
    assert _v4("The answer is \\boxed{(59 - 58) + 38}.", [38, 59, 58], 39).correct == 1


def test_v4_frac_and_leading_target():
    assert _v4("\\boxed{\\frac{93}{3} + 32 + 1}", [93, 32, 1, 3], 64).correct == 1
    assert _v4("\\boxed{\\dfrac{\\frac{8}{2}}{2}}", [8, 2, 2], 2).correct == 1
    assert _v4("\\boxed{39 = (59 - 58) + 38}", [38, 59, 58], 39).correct == 1
    r = _v4("\\boxed{40 = (59 - 58) + 38}", [38, 59, 58], 39)
    assert r.correct == 0 and r.failure_reason == "wrong_value"
    # boxed-v3 keeps rejecting both forms
    assert verify("\\boxed{\\frac{93}{3} + 32 + 1}", [93, 32, 1, 3], 64, False, version="countdown-boxed-v3").correct == 0


def test_v4_keeps_the_strict_rules():
    assert _v4("\\boxed{(59 - 58) + 38}\nThis uses each number once.", [38, 59, 58], 39).failure_reason == "missing_final"
    assert _v4("\\boxed{(59 - 58) + 38}", [38, 59, 58], 39, truncated=True).failure_reason == "truncated"
    assert _v4("\\boxed{59 - 58 + 38 + 1}", [38, 59, 58], 39).failure_reason == "number_mismatch"
    assert _v4("\\boxed{-(58 - 59) + 38}", [38, 59, 58], 39).failure_reason == "illegal_ast"
    assert _v4("\\boxed{\\frac{93}{3 + 32 + 1}", [93, 32, 1, 3], 64).correct == 0     # unclosed
    assert _v4("FINAL: (59 - 58) + 38", [38, 59, 58], 39).correct == 1


# ----------------------------------------------------------------------------- countdown-boxed-v5
V5 = "countdown-boxed-v5"


def _v5(text, numbers, target, truncated=False):
    return verify(text, numbers, target, truncated, version=V5)


def test_v5_boxed_target_reads_the_answer_section():
    text = ("<think>\n59 - 58 = 1, 1 + 38 = 39.\n</think>\n\nThe expression is \\( (59 - 58) + 38 = 39 \\).\n\n"
            "**Final Answer**\n\\[\n\\boxed{39}\n\\]")
    r = _v5(text, [38, 59, 58], 39)
    assert r.correct == 1 and r.extracted_expression == "(59 - 58) + 38"
    assert _v4(text, [38, 59, 58], 39).failure_reason == "number_mismatch"     # v4 is unchanged


def test_v5_takes_the_last_expression_and_checks_it():
    # the last complete expression in the answer section decides, even if an earlier one was right
    text = ("<think>x</think>\nFirst (59 - 58) + 38, but finally 59 - 58 + 38 * 1 ... no: 58 - 59 + 38.\n"
            "\\boxed{39}")
    r = _v5(text, [38, 59, 58], 39)
    assert r.correct == 0 and r.failure_reason == "wrong_value" and r.extracted_expression == "58 - 59 + 38"
    # \\frac in the answer section
    text = "<think>x</think>\nSo \\( \\frac{93}{3} + 32 + 1 = 64 \\).\n\\boxed{64}"
    assert _v5(text, [93, 32, 1, 3], 64).correct == 1


def test_v5_keeps_number_mismatch_without_an_answer_section_or_expression():
    assert _v5("I think \\boxed{39}", [38, 59, 58], 39).failure_reason == "number_mismatch"        # no </think>
    assert _v5("<think>(59 - 58) + 38</think>\nDone.\n\\boxed{39}", [38, 59, 58], 39).failure_reason == \
        "number_mismatch"                                                                          # only in thinking
    assert _v5("<think>x</think>\n(59 - 58) + 38\n\\boxed{40}", [38, 59, 58], 39).failure_reason == \
        "number_mismatch"                                                                          # box is not the target
    assert _v5("<think>x</think>\n\\boxed{(59 - 58) + 38}", [38, 59, 58], 39).correct == 1          # v4 behaviour kept
