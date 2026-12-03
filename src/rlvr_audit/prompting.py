"""Prompt rendering and model-input serialisation.

Both models receive the *same* serialised string. The ChatML-style wrapper is built
here as plain text; neither tokenizer's own chat template is used, so the two models
cannot silently receive different inputs.
"""
from __future__ import annotations

from .common import sha256_text

INPUT_FORMATS = {
    "chatml_shared": "<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n",
    "plain": "{prompt}\n\n",
}


def render_prompt(template: str, numbers: list[int], target: int) -> str:
    return template.format(numbers=", ".join(str(int(x)) for x in numbers), target=int(target))


def serialize_input(prompt_text: str, fmt: str) -> str:
    if fmt not in INPUT_FORMATS:
        raise ValueError(f"unknown prompt format {fmt!r}; choose one of {sorted(INPUT_FORMATS)}")
    return INPUT_FORMATS[fmt].format(prompt=prompt_text)


def input_hash(model_input: str) -> str:
    return sha256_text(model_input)
