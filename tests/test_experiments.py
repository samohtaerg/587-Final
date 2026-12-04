"""Experiment 2 (DeepScaleR pair): config, prompt format, frozen-file naming, identical questions."""
from pathlib import Path

import pytest
import yaml

from rlvr_audit.cli import _frozen_path
from rlvr_audit.common import ConfigError, Paths, load_config
from rlvr_audit.prompting import (DS_ASSISTANT, DS_BOS, DS_EOS, DS_USER, INPUT_FORMATS, add_special_tokens,
                                  bos_problem, input_ids_problem, render_prompt, serialize_input)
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
    assert s == DS_BOS + DS_USER + p + DS_ASSISTANT + "<think>\n"
    assert serialize_input(p, "deepseek_r1_shared") == s[len(DS_BOS):]
    assert add_special_tokens(cfg) is False and add_special_tokens(load_config(EXP1)) is True


class FakeTok:
    """Splits the special DeepSeek tokens out as single ids; optionally adds BOS like a HF tokenizer."""
    SPECIAL = {DS_BOS: 151646, DS_EOS: 151643, DS_USER: 151644, DS_ASSISTANT: 151645, "<think>": 151648}
    bos_token_id, eos_token_id, unk_token_id = 151646, 151643, None

    def __init__(self, adds_bos):
        self.adds_bos = adds_bos

    def encode(self, text, add_special_tokens=True):
        ids, i = [], 0
        while i < len(text):
            for tokstr, tid in self.SPECIAL.items():
                if text.startswith(tokstr, i):
                    ids.append(tid)
                    i += len(tokstr)
                    break
            else:
                ids.append(ord(text[i]))
                i += 1
        return ([self.bos_token_id] if (add_special_tokens and self.adds_bos) else []) + ids

    def convert_tokens_to_ids(self, s):
        return self.SPECIAL.get(s)


def _backend(cfg):
    from rlvr_audit.generation import VLLMBackend
    return VLLMBackend(cfg)


def test_explicit_bos_gives_both_tokenizers_the_same_input():
    cfg = load_config(EXP2)
    text = serialize_input("Numbers: 1, 2", cfg["prompt"]["format"])
    ids = {a: FakeTok(a).encode(text, add_special_tokens=False) for a in (True, False)}
    assert ids[True] == ids[False] and ids[True][:2] == [151646, 151644]
    for adds in (True, False):                       # both tokenizer behaviours pass the load check
        b = _backend(cfg)
        b._resolve_stop_ids(FakeTok(adds))
        b._check_bos(FakeTok(adds), adds_special_tokens=add_special_tokens(cfg))
    # letting a BOS-adding tokenizer add its own BOS to this format would double it
    b = _backend(cfg)
    with pytest.raises(ConfigError):
        b._check_bos(FakeTok(True), adds_special_tokens=True)


def test_input_ids_problem():
    assert input_ids_problem("chatml_shared", [5, 6], 1) is None
    assert input_ids_problem("deepseek_r1_shared_bos", [1, 5], 1) is None
    assert "does not start" in input_ids_problem("deepseek_r1_shared_bos", [5, 1], 1)
    assert "two BOS" in input_ids_problem("deepseek_r1_shared_bos", [1, 1, 5], 1)


def test_vllm_backend_passes_token_ids_when_special_tokens_are_off():
    cfg = load_config(EXP2)
    b = _backend(cfg)
    b.tok, b.add_special, b.stop_token_ids = FakeTok(True), False, [151643]
    seen = {}

    class Out:
        def __init__(self, ids):
            self.prompt_token_ids = ids
            self.outputs = [type("C", (), {"text": "\\boxed{3}", "token_ids": [1, 2], "finish_reason": "stop",
                                           "stop_reason": None})()]

    class FakeLLM:
        def generate(self, prompts, params, use_tqdm=False):
            seen["prompts"] = prompts
            return [Out(p["prompt_token_ids"]) for p in prompts]

    b.llm = FakeLLM()
    b._sampling_params = lambda seed: None
    req = type("R", (), {"model_input": serialize_input("hi", cfg["prompt"]["format"]), "seed": 1,
                         "request_id": "r1"})()
    res = b.generate([req])
    assert seen["prompts"][0]["prompt_token_ids"][:2] == [151646, 151644]   # one BOS, then <｜User｜>
    assert res[0].input_tokens == len(seen["prompts"][0]["prompt_token_ids"])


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
