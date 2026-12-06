# rlvr-audit

Reinforcement learning with verifiable rewards (RLVR) makes a model better at a task on average. This
repository measures how unevenly that improvement is spread over the questions of one task, and how
to spend a fixed budget of model generations to measure it well.

## The quantity

Take one question $i$ from the task. Let $p_i$ be the probability that the base model answers it
correctly in one sampled attempt, and $q_i$ the same probability for the RLVR model. The gain on
question $i$ is

$$\Delta_i = q_i - p_i .$$

The target is the variance of the gain across questions drawn from the task generator:

$$W = \operatorname{Var}(\Delta_i) .$$

Its square root $\sqrt{W}$ is the standard deviation of the gain. If RLVR raised every question by the
same 20 points, $W$ would be $0$. If it turned some questions from hopeless to easy and left the rest
alone, $W$ would be large. We call $W$ substantial when $W > \varepsilon^2$ and small when
$W < \varepsilon^2/4$, with $\varepsilon = 0.10$: the gain's standard deviation is above 10 points or
below 5 points.

**Estimating $W$.** Each model answers each of $m$ questions $n$ times. Let $\hat p_i$ and $\hat q_i$
be the fractions of correct answers and $d_i = \hat q_i - \hat p_i$ the observed gain. The spread of
the $d_i$ overstates $W$, because each $d_i$ also carries sampling noise. The estimator subtracts an
unbiased estimate of that noise:

$$\widehat{W} = s_d^2 - \frac{1}{m}\sum_{i=1}^{m} \hat v_i,
\qquad
s_d^2 = \frac{1}{m-1}\sum_{i=1}^{m}\left(d_i - \bar d\right)^2,
\qquad
\hat v_i = \frac{\hat p_i(1-\hat p_i)}{n-1} + \frac{\hat q_i(1-\hat q_i)}{n-1},$$

where $\bar d$ is the mean of the $d_i$. Write $v_i = \operatorname{Var}(d_i \mid p_i, q_i)$ for the
noise variance of $d_i$. Then $\mathbb{E}[s_d^2] = W + \mathbb{E}[v_i]$ and
$\mathbb{E}[\hat v_i \mid p_i, q_i] = v_i$, so $\widehat{W}$ is unbiased. It is reported unclipped and
can be negative. Intervals come from a question-level bootstrap (approximate) and from Hoeffding and
multiscale tail bounds (valid in finite samples).

**Spending a budget.** With a budget of $B$ generations and $n$ rollouts per model, a design covers
$m = B/(2n)$ questions: more rollouts per question buy less noise per question and fewer questions.
The variance of $\widehat{W}$ is roughly proportional to $n\,(W + \sigma^2/n)^2$, where
$\sigma^2 = \mathbb{E}\left[p_i(1-p_i) + q_i(1-q_i)\right]$ is the noise variance of the gain from one
rollout per model. It is smallest at

$$n^\ast = \frac{\sigma^2}{W} .$$

## Experiments

Both model pairs answer the same Countdown questions from
[reasoning-gym](https://github.com/open-thought/reasoning-gym): combine 3 or 4 integers from 1 to 100
with $+$, $-$, $\times$, $\div$, each number exactly once, to reach a target from 1 to 100. Each pair
answers two pools of questions:

- the **reference pool**, 128 questions with 64 rollouts per model, gives the main estimate of $W$;
- the **audit pool**, 256 questions with 32 rollouts per model, is the bank for replays. A replay draws
  a smaller design from the bank ($m$ questions, $n$ rollouts per model, budget $B$) and estimates $W$
  from it; 200 replays per design show how well each design does.

| | Experiment 1 | Experiment 2 |
|---|---|---|
| base model | `Qwen/Qwen3-4B-Base` | `deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B` |
| RLVR model | `Thinking-Space/Qwen3-4B-Base-GRPO` | `agentica-org/DeepScaleR-1.5B-Preview` |
| answer format | last line `FINAL: <expression>` | `\boxed{<expression>}` after reasoning in `<think>` |
| sampling | temperature 0.7, top-p 1.0, up to 4,096 tokens | temperature 0.6, top-p 0.95, up to 32,768 tokens |
| config | `configs/countdown_default.yaml` | `configs/deepscaler_countdown.yaml` |
| compute | 41 M output tokens, 1.3 H200-hours | 384 M output tokens, 12.9 H200-hours |

## Results

| | Experiment 1 | Experiment 2 |
|---|---:|---:|
| base accuracy | 0.8% | 58.5% |
| RLVR accuracy | 42.9% | 79.4% |
| mean gain $\bar d$ | 0.421 | 0.209 |
| $\widehat{W}$, reference pool [95% bootstrap] | 0.0327 [0.0244, 0.0411] | 0.0174 [0.0108, 0.0250] |
| $\sqrt{\widehat{W}}$ | 0.18 | 0.13 |
| $\widehat{W}$, audit pool | 0.0344 | 0.0138 |
| $\sigma^2$ and $n^\ast$ | 0.22 and 7 | 0.27 and 16 |
| best $n$ in replays | 8 | 16 |

1. **The gains are uneven.** The gain's standard deviation across questions is 18 points against a
   mean gain of 42 points in experiment 1, and 13 points against 21 points in experiment 2. In both,
   the bootstrap interval lies above $\varepsilon^2 = 0.01$.
2. **The noise correction matters.** Without it, the spread of the $d_i$ overstates $W$ by 10% and 24%,
   even with 64 rollouts per model. When both arms are halves of one model's rollouts, so that
   $W = 0$, the corrected estimate centers on 0 and at most about 2% of replays call $W$ substantial.
3. **The best design can be computed in advance.** The replays favor $n = 8$ and $n = 16$ rollouts per
   model, next to $n^\ast \approx 7$ and $16$.
4. **Finite-sample bounds are too wide at these budgets.** The Hoeffding and multiscale tail intervals
   reach no conclusion; the bootstrap intervals do.
5. **The sources differ between the pairs.** In experiment 1, whether a question has 3 or 4 numbers
   explains 38% of $W$ (95% interval 26% to 50%), and about 30% of the RLVR model's solved answers fail
   the answer format, at a similar rate on every question, which shrinks $W$. In experiment 2 the
   number count explains about 1%. There the strict verifier puts the RLVR model 21 points ahead, but
   if a correct expression anywhere in the output counts, the lead is 6 points (82% against 76%). Most
   of the gain is the RLVR model stopping with a boxed answer; the base model often writes a correct
   expression and keeps going until the token limit.

Each experiment's full report is `results/<experiment>/report.md`.

## Reproducing

The steps below go from seconds to GPU-hours.

### 1. Install and test (CPU, seconds)

```bash
git clone https://github.com/samohtaerg/587-Final.git
cd 587-Final
pip install -e ".[test]"
python -m pytest -q          # 173 tests, including both pipelines end to end with a mock model
```

### 2. Recompute the analysis from the released scores (CPU, minutes)

`results/<experiment>/scores.parquet` records whether each rollout was correct. From it, one command
recomputes the estimates, the replays, the figures and the report for both experiments, and checks
that the estimates and replays match the released files:

```bash
bash scripts/16_reanalyze.sh
```

The output goes to `reanalysis/`. The failure analysis in point 5 also reads the raw outputs, which
`results/<experiment>/RAW_DATA.tsv` lists with their sha256.

### 3. Re-run the experiments (GPU, Slurm)

The scripts run on a Slurm cluster with one GPU per job. The reported runs used NVIDIA H200 GPUs with
Python 3.12, PyTorch 2.14, vLLM 0.34 and transformers 5.22. Run every command from the repository root.

```bash
# once
echo 'export SBATCH_ACCOUNT=<your_slurm_account>' >> ~/.bashrc && source ~/.bashrc
sbatch scripts/00_setup_env.sh          # builds the environment in $SCRATCH and runs the tests

# experiment 1
sbatch scripts/01_preflight.sh
sbatch --constraint=h200 scripts/02_pilot.sh
MAX_NEW_TOKENS=4096 bash scripts/03_freeze.sh
bash scripts/run_all.sh h200

# experiment 2
EXP=deepscaler sbatch scripts/01_preflight.sh
EXP=deepscaler PILOT_MAX_NEW_TOKENS=32768 sbatch --constraint=h200 scripts/02_pilot.sh
EXP=deepscaler MAX_NEW_TOKENS=32768 bash scripts/03_freeze.sh
EXP=deepscaler LANES=4 bash scripts/run_all.sh h200

# progress at any time
bash scripts/13_status.sh               # EXP=deepscaler for experiment 2
```

- `01_preflight.sh` checks the GPU, the packages, the models, their tokenizers and the budget.
- `02_pilot.sh` runs 24 questions, so you can read sample outputs in `artifacts/pilot/` first.
- `03_freeze.sh` writes the frozen config and draws the formal questions; every later step checks
  the config against it.
- `run_all.sh` submits a chain of 29-minute GPU jobs that resume one another until collection is done,
  then one CPU job that scores, analyzes and writes the report to `artifacts/`
  (`artifacts_deepscaler/` for experiment 2). `LANES=4` collects on four GPUs at once.

Without Slurm, the same steps run from the command line:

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

The configs pin the model commits, and every request has a fixed seed. Generated text can still
change with the GPU type and library versions, so a new run reproduces the statistics up to sampling
noise.

## Released results

`results/exp1_qwen3/` and `results/exp2_deepscaler/` hold everything except the raw generations:

| file | content |
|---|---|
| `report.md`, `figures/` | the report and its figures |
| `frozen_config.yaml`, `manifest.json` | the exact configuration, model commits, package versions and runs |
| `questions/` | every question with the generator's solution |
| `scores.parquet` | one row per rollout: correct or not, failure reason, output length |
| `reference_summary.json` | the estimates and intervals on the reference pool |
| `replay_results.parquet`, `control_results.parquet` | replays and same-model controls |
| `replay_consumption.parquet` | which questions and rollouts each replay drew |
| `failure_modes.md`, `failure_examples.md` | why each model fails, with example outputs |
| `pilot/` | pilot summaries and sample outputs |
| `RAW_DATA.tsv` | size, line count and sha256 of each raw generation file |

The replays depend only on seeds, so the two experiments' replays draw the same questions and rollout
indices and can be compared one by one.

## Code

```text
src/rlvr_audit/
  questions.py      question pools from the reasoning-gym generator
  prompting.py      one input string, identical for both models
  generation.py     vLLM and Transformers backends; resumable collection with a budget ledger
  verifier.py       strict answer checking (parsed with ast, exact fractions)
  estimators.py     the estimator of W, bootstrap and Hoeffding intervals
  tail_bounds.py    multiscale tail interval for W
  decomposition.py  W split into between-group and within-group parts
  replay.py         budgeted replays on the audit bank
  failure_modes.py  why answers fail, and how much that depends on the question
  reporting.py      figures and report
  cli.py            the commands above
configs/            one config per experiment
scripts/            one Slurm script per stage; run_all.sh runs the chain
tests/              unit tests and end-to-end runs with a mock model
docs/TORCH_HPC_PLAYBOOK.md   notes on running jobs on NYU Torch (in Chinese)
```
