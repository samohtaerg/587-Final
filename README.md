# rlvr-audit

Code and results for an audit of **within-task heterogeneity of RLVR gains**: on the Countdown task
from [reasoning-gym](https://github.com/open-thought/reasoning-gym), how much does the improvement of
a GRPO-trained model over its base model vary from question to question, and how should a fixed
generation budget be split between more questions and more rollouts per question to measure it?

For question *i*, let p_i and q_i be the probabilities that one sampled answer of the base model and of
the RLVR model is correct, and Δ_i = q_i − p_i the gain. The target is

&nbsp;&nbsp;&nbsp;&nbsp;**W = Var(Δ)** across questions drawn from the task generator.

With n rollouts per question and model, the observed gain d_i = q̂_i − p̂_i carries sampling noise. The
main estimator removes it:

&nbsp;&nbsp;&nbsp;&nbsp;Ŵ_count = sample variance of d_i − mean of v̂_i,&nbsp;&nbsp;&nbsp;&nbsp;v̂_i = q̂_i(1−q̂_i)/(n−1) + p̂_i(1−p̂_i)/(n−1),

which is unbiased for W (checked by exact enumeration in the tests) and is reported unclipped.
Intervals: question-level bootstrap (approximate), Hoeffding and a multiscale tail bound (finite-sample).
Labels use ε = 0.10: W < ε²/4 is "small", W > ε² is "substantial".

## Experiments

Both experiments use the same generator settings and seeds, so they evaluate the same questions:
an *audit* pool (256 questions × 32 rollouts per model) for budgeted replays and a *reference* pool
(128 questions × 64 rollouts per model) for the main estimate.

| | Experiment 1 (`EXP=qwen3`) | Experiment 2 (`EXP=deepscaler`) |
|---|---|---|
| base model | `Qwen/Qwen3-4B-Base` | `deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B` |
| RLVR model | `Thinking-Space/Qwen3-4B-Base-GRPO` | `agentica-org/DeepScaleR-1.5B-Preview` |
| prompt | ChatML turn, answer on a final `FINAL: <expr>` line | DeepSeek-R1 turn with `<think>`, answer in `\boxed{}` |
| decoding | T = 0.7, top_p = 1.0, ≤ 4,096 new tokens | T = 0.6, top_p = 0.95, ≤ 32,768 new tokens |
| verifier | `countdown-strict-v3` | `countdown-boxed-v5` |
| config | `configs/countdown_default.yaml` | `configs/deepscaler_countdown.yaml` |
| compute | 41 M output tokens, 1.3 H200-hours | 384 M output tokens, 12.9 H200-hours |

Task: 3–4 integers in [1, 100], target in [1, 100], operators + − × ÷, each number used exactly once.

## Results (reference pool)

| | Experiment 1 | Experiment 2 |
|---|---:|---:|
| base accuracy | 0.8% | 58.5% |
| RLVR accuracy | 42.9% | 79.4% |
| mean gain | 0.421 | 0.209 |
| Ŵ_count [95% bootstrap] | 0.0327 [0.0244, 0.0411] | 0.0174 [0.0108, 0.0250] |
| Ŵ_pair (split-half) | 0.0284 | 0.0142 |
| label (ε = 0.10) | substantial (approximate) | substantial (approximate) |
| naive variance / Ŵ_count | 1.10 | 1.24 |
| share of W between 3- and 4-number questions | 38% [26%, 50%] | 1% [−1%, 7%] |
| Ŵ_count on the audit pool | 0.0344 | 0.0138 |

Further findings, with details in `results/<experiment>/report.md`:

- In budgeted replays the best uniform depth is n = 8 (experiment 1) and n = 16 (experiment 2),
  close to n\* = σ²/W ≈ 7 and ≈ 16, where σ² is the single-rollout noise variance.
- In same-checkpoint controls (true W = 0) the noise-corrected estimates center on 0, and at most about
  2% of replays are labelled substantial.
- The finite-sample intervals (Hoeffding, multiscale tail bound) are inconclusive at these budgets.
- Experiment 1: about 30% of the RLVR model's solved answers fail the answer format, at a nearly constant
  rate across questions, which scales W down.
- Experiment 2: counting a correct expression anywhere in the output, the base model reaches 76% and
  the RLVR model 82%, so about 70% of the strict gain comes from delivering the answer (many base
  outputs run to the token cap after writing a correct expression). Details in `failure_modes.md`.

## Repository layout

```text
src/rlvr_audit/        package (CLI: python -m rlvr_audit <command>)
  questions.py           question pools from the reasoning-gym generator (disjoint seed blocks)
  prompting.py           prompt formats, identical input string for both models
  generation.py          vLLM / Transformers backends, resumable collection with a cost ledger
  verifier.py            versioned strict verifier (ast-based, exact rationals)
  scoring.py             scores raw generations with a verifier version
  estimators.py          W_count, W_pair, bootstrap, Hoeffding
  tail_bounds.py         multiscale Clopper-Pearson tail interval for W
  decomposition.py       W = within-group + between-group (bias-corrected)
  allocation.py          budget allocation of the designs
  replay.py              budgeted replays with restricted access to one collected bank
  failure_modes.py       failure categories, question dependence (ICC), W split by operators
  reporting.py           figures and report.md
  handoff.py             exports results without raw outputs
  cli.py                 all commands
configs/               one config per experiment (frozen configs are written next to them)
scripts/               one Slurm script per stage, run_all.sh as the master script
results/               released results of both experiments (no raw generations)
tests/                 unit tests and an end-to-end test with a mock backend
docs/TORCH_HPC_PLAYBOOK.md   notes on running GPU jobs on NYU Torch (in Chinese)
```

## Installation

Python ≥ 3.10. For the analysis and the tests:

```bash
git clone https://github.com/samohtaerg/587-Final.git
cd 587-Final
pip install -e ".[test]"
python -m pytest -q          # 173 tests, about 20 s, no GPU
```

For generation, add vLLM (`pip install -e ".[vllm,test]"`) or the Transformers backend
(`pip install -e ".[hf,test]"` and `engine.backend: transformers` in the config). The reported
runs used Python 3.12, torch 2.14 (CUDA 13.0), vLLM 0.34 and transformers 5.22 on one NVIDIA H200
per job; `results/<experiment>/manifest.json` records the exact package versions.

## Reproducing the analysis from the released scores (CPU, minutes)

`results/<experiment>/scores.parquet` holds the verifier outcome of every rollout. From it,
`scripts/16_reanalyze.sh` recomputes the reference estimates, the 200 budgeted replays, the
same-checkpoint controls, the figures and the report for both experiments, then checks that
`reference_summary.json` and `replay_results.parquet` match the released files:

```bash
bash scripts/16_reanalyze.sh
# reanalysis/exp1_qwen3/artifacts/report.md, reanalysis/exp2_deepscaler/artifacts_deepscaler/report.md
```

The failure-mode analysis (`failure-modes`) also searches the raw outputs; those are listed with size,
line count and sha256 in `results/<experiment>/RAW_DATA.tsv`.

## Reproducing the experiments (GPU, Slurm)

The scripts target a Slurm cluster (tested on NYU Torch). Run them from the repository root; logs go
to `logs/`. Put `EXP=deepscaler` in front of a command for experiment 2; the default is experiment 1.

### Cluster setup (once)

```bash
echo 'export SBATCH_ACCOUNT=<your_slurm_account>' >> ~/.bashrc && source ~/.bashrc
sbatch scripts/00_setup_env.sh     # builds the environment on a compute node (30-60 min)
```

`00_setup_env.sh` installs a self-contained Python 3.12 with uv, creates the virtual environment in
`$SCRATCH/rlvr-audit-venv`, uses `$SCRATCH/hf_cache` for model weights, and ends with a CUDA check and
the test suite. Set `VENV_DIR` or `HF_HOME` to change the locations.

### Experiment 1

```bash
sbatch scripts/01_preflight.sh                     # environment, Hub access, lineage, tokenizers, seeds, budget (no inference)
sbatch --constraint=h200 scripts/02_pilot.sh       # pilot: 24 questions x 8 rollouts x 2 models
# read artifacts/pilot/pilot_review.md and pilot_summary.json
MAX_NEW_TOKENS=4096 bash scripts/03_freeze.sh      # writes configs/frozen.yaml and the formal question pools
bash scripts/run_all.sh h200                       # on a login node: collection chain, then analysis and report
bash scripts/13_status.sh                          # progress, queued jobs, spent budget
```

### Experiment 2

```bash
EXP=deepscaler sbatch scripts/01_preflight.sh
EXP=deepscaler PILOT_MAX_NEW_TOKENS=32768 sbatch --constraint=h200 scripts/02_pilot.sh
EXP=deepscaler MAX_NEW_TOKENS=32768 bash scripts/03_freeze.sh   # writes configs/frozen_deepscaler.yaml
EXP=deepscaler LANES=4 bash scripts/run_all.sh h200             # four GPUs in parallel
EXP=deepscaler bash scripts/13_status.sh
```

`03_freeze.sh` accepts a `MAX_NEW_TOKENS` value that a pilot round has used. Before the freeze,
`scripts/11_compare_verifiers.sh` re-scores the pilot with every verifier version and
`scripts/12_pilot_diagnose.sh` summarizes truncation and answer placement.

### What `run_all.sh` does

It checks the environment and the frozen config on the login node, then submits a chain of
29-minute GPU jobs (`04_collect.sh`). Each job generates until its time budget, writes every chunk of
256 requests to disk before updating the cost ledger, and submits the next job, which resumes where
the previous one stopped. With `LANES=4` four chains run in parallel, one per (pool, model) pair, with
budget caps applied to their combined ledgers. When collection is complete, a CPU job
(`05_analysis.sh`) runs scoring, the reference analysis, replays and controls, failure modes, figures
and the report. Single stages can be re-run with `06_score.sh` to `10_failure_modes.sh`.
`15_publish_results.sh` exports the results without raw outputs into `results/` and pushes them.

Per-request seeds are fixed (`sha256(master_seed | pool | record_id | model_revision | rollout_index)`)
and the model revisions are pinned in the configs. vLLM output can still vary with the GPU type and
library versions, so a new collection reproduces the statistics of the released one at the level of
sampling noise.

### Without Slurm

The same stages through the CLI, from the repository root:

```bash
python -m rlvr_audit preflight         --config configs/countdown_default.yaml
python -m rlvr_audit pilot             --config configs/countdown_default.yaml
python -m rlvr_audit freeze            --config configs/countdown_default.yaml --max-new-tokens 4096 --reviewed
python -m rlvr_audit collect           --config configs/frozen.yaml --pool audit --resume
python -m rlvr_audit collect           --config configs/frozen.yaml --pool reference --resume
python -m rlvr_audit score             --config configs/frozen.yaml
python -m rlvr_audit analyze-reference --config configs/frozen.yaml
python -m rlvr_audit replay            --config configs/frozen.yaml
python -m rlvr_audit failure-modes     --config configs/frozen.yaml
python -m rlvr_audit report            --config configs/frozen.yaml
```

Exit codes: 0 done; 2 configuration or data-integrity error; 3 physical budget cap reached (progress
is saved; the analysis then runs in descriptive mode); 4 time budget of the job used with work left.

## Released results

Each `results/<experiment>/` folder (`exp1_qwen3`, `exp2_deepscaler`) contains:

| file | content |
|---|---|
| `report.md`, `figures/` | report and figures |
| `frozen_config.yaml` | the frozen configuration that produced all formal data |
| `manifest.json` | model and tokenizer commits, generator, decoding, engine fingerprints, collection runs |
| `questions.jsonl`, `questions/` | all questions with the generator's reference solution |
| `scores.parquet`, `scores_<verifier>.parquet` | per-rollout outcome, failure reason and output length |
| `reference_summary.json` | estimates, intervals and decompositions on the reference pool |
| `replay_results.parquet`, `replay_consumption.parquet` | budgeted replays and the rollouts each replay drew |
| `control_results.parquet` | same-checkpoint controls |
| `failure_modes.{json,md}`, `failure_examples.md` | failure analysis with example outputs |
| `physical_costs*.json` | generations, tokens and wall time actually spent |
| `pilot/` | pilot summaries, reviews and diagnoses |
| `RAW_DATA.tsv` | the raw generation files with size, line count and sha256 |

Replay draws depend only on seeds and designs, so the two experiments' replays use the same questions
and rollout indices (their `replay_consumption.parquet` files are identical) and can be compared
replay by replay.

## Tests

```bash
python -m pytest -q
```

The tests cover verifier edge cases, estimator values against hand calculations and exact enumeration,
budget accounting and replay isolation, tail-bound integration, resume behaviour, and an end-to-end run
of every CLI stage for both experiments with a mock backend (`RLVR_AUDIT_ALLOW_MOCK=1`, set by the tests).
