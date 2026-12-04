"""Experiment 2 (DeepScaleR pair): config, prompt format, frozen-file naming, identical questions."""
from pathlib import Path

import yaml

from rlvr_audit.cli import _frozen_path
from rlvr_audit.common import Paths, load_config
from rlvr_audit.prompting import (DS_ASSISTANT, DS_BOS, DS_EOS, DS_USER, INPUT_FORMATS, bos_problem,
                                  render_prompt, serialize_input)
from rlvr_audit.questions import generate_pool
from rlvr_audit.verifier import SUPPORTED_VERSIONS

ROOT = Path(__file__).resolve().parents[1]
EXP1 = ROOT / "configs" / "countdown_default.yaml"
EXP2 = ROOT / "configs" / "deepscaler_countdown.yaml"


def test_deepseek_tokens_are_exact():
    assert DS_USER == "<｜User｜>" and DS_ASSISTANT == "<｜Assistant｜>"
    assert DS_BOS == "<｜begin▁of▁sentence｜>"
    assert DS_EOS == "<｜end▁of▁sentence｜>"
    cfg = load_config(EXP2)
    assert cfg["generation"]["stop_token_strings"] == [DS_EOS, DS_USER]


def test_serialization_of_experiment_1_is_unchanged():
    text = "Use each of the following numbers exactly once to make the target.\nNumbers: 1, 2\nTarget: 3"
    old = INPUT_FORMATS["chatml_shared"].format(prompt=text)
    assert serialize_input(text, "chatml_shared") == old


def test_experiment_2_prompt():
    cfg = load_config(EXP2)
    p = render_prompt(cfg["prompt"]["template"], [38, 59, 58], 39)
    assert "Numbers: 38, 59, 58" in p and "Target: 39" in p and p.endswith("within \\boxed{}.")
    s = serialize_input(p, cfg["prompt"]["format"])
    assert s == DS_USER + p + DS_ASSISTANT + "<think>\n" and DS_BOS not in s
    assert serialize_input(p, "deepseek_r1_shared_bos").startswith(DS_BOS + DS_USER)


def test_bos_rules():
    assert bos_problem("chatml_shared", False) is None and bos_problem("chatml_shared", True) is None
    assert bos_problem("deepseek_r1_shared", True) is None
    assert "deepseek_r1_shared_bos" in bos_problem("deepseek_r1_shared", False)
    assert bos_problem("deepseek_r1_shared_bos", False) is None
    assert "use format deepseek_r1_shared" in bos_problem("deepseek_r1_shared_bos", True)
    assert bos_problem("deepseek_r1_shared", None) is None


def test_experiments_keep_separate_files():
    c1, c2 = load_config(EXP1), load_config(EXP2)
    assert _frozen_path(EXP1, c1).name == "frozen.yaml"
    assert _frozen_path(EXP2, c2).name == "frozen_deepscaler.yaml"
    assert Paths(c1, root=ROOT).root != Paths(c2, root=ROOT).root
    assert c2["verifier"]["version"] in SUPPORTED_VERSIONS
    assert c2["generation"]["max_new_tokens_initial"] in c2["generation"]["max_new_tokens_candidates"]


def test_formal_questions_are_identical_across_experiments():
    c1, c2 = load_config(EXP1), load_config(EXP2)
    assert c1["task"] == c2["task"] and c1["experiment"]["master_seed"] == c2["experiment"]["master_seed"]
    for pool in ("audit", "reference"):
        assert c1["pools"][pool] == c2["pools"][pool]
        q1 = generate_pool(c1, pool, 16)
        q2 = generate_pool(c2, pool, 16)
        assert [(q["record_id"], q["numbers"], q["target"]) for q in q1] == \
               [(q["record_id"], q["numbers"], q["target"]) for q in q2]


def test_only_the_planned_blocks_differ():
    a = yaml.safe_load(EXP1.read_text())
    b = yaml.safe_load(EXP2.read_text())
    for key in ("task", "pools", "replay", "multiscale", "control"):
        assert a[key] == b[key], key
