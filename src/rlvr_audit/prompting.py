"""Prompt rendering and model-input serialisation.

Both models receive the *same* serialised string. Each wrapper is built here as plain text;
neither tokenizer's own chat template is used, so the two models cannot silently receive
different inputs.

Formats
  chatml_shared           Qwen-style ChatML turn (experiment 1: Qwen3-4B-Base vs its GRPO model).
  deepseek_r1_shared      DeepSeek-R1 turn, ending with "<think>\n" as DeepSeek recommends for the
                          R1 family. No BOS in the string: the tokenizer must add it.
  deepseek_r1_shared_bos  the same with an explicit BOS (experiment 2: R1-Distill-Qwen-1.5B vs
                          DeepScaleR-1.5B). Used with prompt.add_special_tokens: false, so that the string
                          is encoded as written: the two repos' tokenizers disagree on adding BOS
                          (preflight on Torch: the base's does not, DeepScaleR's does).
  plain                   the raw prompt text followed by a blank line.

prompt.add_special_tokens (default true): whether the tokenizer may add its own special tokens
(BOS) when encoding the serialised string. false = the string is the whole input.
"""
from __future__ import annotations

from typing import Optional

from .common import sha256_text

_BAR, _SP = "｜", "▁"          # the full-width bar and the "lower one eighth block" in DeepSeek tokens
DS_BOS = f"<{_BAR}begin{_SP}of{_SP}sentence{_BAR}>"
DS_EOS = f"<{_BAR}end{_SP}of{_SP}sentence{_BAR}>"
DS_USER = f"<{_BAR}User{_BAR}>"
DS_ASSISTANT = f"<{_BAR}Assistant{_BAR}>"

INPUT_FORMATS = {
    "chatml_shared": "<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n",
    "deepseek_r1_shared": DS_USER + "{prompt}" + DS_ASSISTANT + "<think>\n",
    "deepseek_r1_shared_bos": DS_BOS + DS_USER + "{prompt}" + DS_ASSISTANT + "<think>\n",
    "plain": "{prompt}\n\n",
}

# Whether the tokenizer itself must add a BOS token (True), must not add one (False, the string
# already has it), or either is fine (None).
TOKENIZER_ADDS_BOS = {"chatml_shared": None, "plain": None,
                      "deepseek_r1_shared": True, "deepseek_r1_shared_bos": False}


# Formats whose encoded input must start with exactly one BOS token.
STARTS_WITH_ONE_BOS = {"deepseek_r1_shared", "deepseek_r1_shared_bos"}


def add_special_tokens(cfg: dict) -> bool:
    return bool(cfg["prompt"].get("add_special_tokens", True))


def render_prompt(template: str, numbers: list[int], target: int) -> str:
    return template.format(numbers=", ".join(str(int(x)) for x in numbers), target=int(target))


def serialize_input(prompt_text: str, fmt: str) -> str:
    if fmt not in INPUT_FORMATS:
        raise ValueError(f"unknown prompt format {fmt!r}; choose one of {sorted(INPUT_FORMATS)}")
    return INPUT_FORMATS[fmt].replace("{prompt}", prompt_text)


def bos_problem(fmt: str, tokenizer_adds_bos: Optional[bool]) -> Optional[str]:
    """None if the tokenizer's BOS behaviour fits the format, else a message saying what to change."""
    want = TOKENIZER_ADDS_BOS.get(fmt)
    if want is None or tokenizer_adds_bos is None or want == tokenizer_adds_bos:
        return None
    if want:
        return (f"prompt format {fmt} relies on the tokenizer adding BOS, but this tokenizer does not; "
                f"use format {fmt}_bos")
    base = fmt[:-4] if fmt.endswith("_bos") else fmt
    return (f"prompt format {fmt} already contains BOS and this tokenizer adds another one; "
            f"use format {base}")


def input_ids_problem(fmt: str, ids: list[int], bos_id: Optional[int]) -> Optional[str]:
    """None if the encoded input has the BOS layout the format needs, else what is wrong."""
    if fmt not in STARTS_WITH_ONE_BOS or bos_id is None:
        return None
    if not ids or ids[0] != bos_id:
        return f"encoded input of format {fmt} does not start with BOS (first ids {list(ids[:3])})"
    if len(ids) > 1 and ids[1] == bos_id:
        return f"encoded input of format {fmt} starts with two BOS tokens"
    return None


def input_hash(model_input: str) -> str:
    return sha256_text(model_input)
