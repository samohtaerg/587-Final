#!/usr/bin/env bash
# One-time: create .venv and install the package with vLLM and test extras.
# On a cluster, load a Python >= 3.10 / CUDA module first if your site requires it.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[vllm,test]"
# Transformers fallback instead of vLLM:  pip install -e ".[hf,test]"  and set engine.backend: transformers
python -m pytest -q
