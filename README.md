<a id="readme-top"></a>

<!-- PROJECT SHIELDS -->
[![Contributors][contributors-shield]][contributors-url]
[![Stargazers][stars-shield]][stars-url]
[![Issues][issues-shield]][issues-url]
[![Python][python-shield]][python-url]



<!-- PROJECT TITLE -->
<br />
<div align="center">

<h3 align="center">rlvr-audit</h3>

  <p align="center">
    How unevenly does reinforcement learning improve a model across the questions of one task?
    <br />
    <a href="results/"><strong>Read the results »</strong></a>
    <br />
    <br />
    <a href="results/exp1_qwen3/report.md">Experiment 1 report</a>
    &middot;
    <a href="results/exp2_deepscaler/report.md">Experiment 2 report</a>
    &middot;
    <a href="https://github.com/samohtaerg/587-Final/issues">Report Bug</a>
  </p>
</div>



<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
      <ul>
        <li><a href="#results">Results</a></li>
        <li><a href="#built-with">Built With</a></li>
      </ul>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
    <li>
      <a href="#usage">Usage</a>
      <ul>
        <li><a href="#recompute-the-analysis">Recompute the analysis</a></li>
        <li><a href="#re-run-the-experiments">Re-run the experiments</a></li>
        <li><a href="#released-results">Released results</a></li>
        <li><a href="#project-structure">Project structure</a></li>
      </ul>
    </li>
    <li><a href="#roadmap">Roadmap</a></li>
    <li><a href="#contact">Contact</a></li>
    <li><a href="#acknowledgments">Acknowledgments</a></li>
  </ol>
</details>



<!-- ABOUT THE PROJECT -->
## About The Project

[![Per-question gains and the estimate of W in experiment 2][product-screenshot]](results/exp2_deepscaler/report.md)

Reinforcement learning with verifiable rewards (RLVR) makes a language model better at a task on
average. This project asks how unevenly that improvement is spread over the questions of one task,
and how to spend a fixed budget of model generations to measure it.

For each question, the gain is the RLVR model's chance of answering it correctly minus the base
model's chance. The quantity we estimate, called W, is the variance of this gain across questions.
If RLVR raised every question by 20 points, W would be zero. If it made some questions easy and left
others untouched, W would be large. We call W substantial when the gain's standard deviation across
questions exceeds 10 points, and small when it stays below 5 points.

Three ideas carry the analysis:

* **Remove the noise.** The gain we observe on a question, from a few dozen attempts per model, mixes
  the true gain with sampling noise, so the spread of observed gains overstates W. The main estimator
  subtracts an unbiased estimate of that noise.
* **Split the budget well.** A fixed budget buys either many questions with few attempts each or few
  questions with many attempts. The best number of attempts per question is about the noise variance
  of the gain from a single attempt per model divided by W, which can be computed before spending the budget.
* **Check against a known answer.** Splitting one model's attempts into two halves gives a comparison
  whose true W is zero, which shows how often the method raises a false alarm.

Both experiments use the Countdown task from reasoning-gym: combine 3 or 4 integers from 1 to 100
with addition, subtraction, multiplication and division, each number exactly once, to reach a target
from 1 to 100. Each model pair answers two pools of questions. The **reference pool** (128 questions,
64 attempts per model) gives the main estimate. The **audit pool** (256 questions, 32 attempts per
model) is a bank for replays: each replay draws a smaller design from it under a fixed budget, and
200 replays per design show how well each design estimates W.

| | Experiment 1 | Experiment 2 |
|---|---|---|
| base model | [Qwen/Qwen3-4B-Base][qwen-base] | [deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B][r1-distill] |
| RLVR model | [Thinking-Space/Qwen3-4B-Base-GRPO][qwen-grpo] | [agentica-org/DeepScaleR-1.5B-Preview][deepscaler] |
| answer format | last line `FINAL: <expression>` | `\boxed{<expression>}` after reasoning in `<think>` |
| sampling | temperature 0.7, top-p 1.0, up to 4,096 tokens | temperature 0.6, top-p 0.95, up to 32,768 tokens |
| compute | 41 M output tokens, 1.3 H200-hours | 384 M output tokens, 12.9 H200-hours |

<p align="right">(<a href="#readme-top">back to top</a>)</p>



### Results

| | Experiment 1 | Experiment 2 |
|---|---:|---:|
| base accuracy | 0.8% | 58.5% |
| RLVR accuracy | 42.9% | 79.4% |
| mean gain | 42 points | 21 points |
| W, reference pool [95% bootstrap interval] | 0.0327 [0.0244, 0.0411] | 0.0174 [0.0108, 0.0250] |
| standard deviation of the gain | 18 points | 13 points |
| W, audit pool | 0.0344 | 0.0138 |
| best attempts per question: predicted / in replays | 7 / 8 | 16 / 16 |

* **The gains are uneven in both pairs.** The bootstrap interval for W lies above the "substantial"
  line (0.01) in both experiments.
* **Removing the noise matters.** Without the correction, the spread of observed gains overstates W
  by 10% and 24%, even with 64 attempts per model. In the split-half check, where the true W is zero,
  the corrected estimate centers on zero and at most about 2% of replays call W substantial.
* **The best design can be predicted.** The predicted number of attempts per question (7 and 16)
  matches the best design in the replays (8 and 16).
* **Finite-sample bounds are too wide at these budgets.** The Hoeffding and multiscale tail intervals
  reach no conclusion; the bootstrap intervals do.
* **The sources of unevenness differ.** In experiment 1, the number count (3 or 4) explains 38% of W,
  and about 30% of the RLVR model's solved answers fail the answer format at a similar rate on every
  question, which shrinks W. In experiment 2, the number count explains about 1%. There the RLVR model
  leads by 21 points under the strict verifier and by 6 points (82% against 76%) if a correct
  expression anywhere in the output counts: the base model often writes a correct expression and keeps
  going until the token limit, and the RLVR model stops with a boxed answer.

<p align="right">(<a href="#readme-top">back to top</a>)</p>



### Built With

* [![Python][Python-badge]][Python-site]
* [![PyTorch][PyTorch-badge]][PyTorch-site]
* [![vLLM][vLLM-badge]][vLLM-site]
* [![Hugging Face][HF-badge]][HF-site]
* [![pandas][pandas-badge]][pandas-site]
* [![reasoning-gym][rg-badge]][rg-site]

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- GETTING STARTED -->
## Getting Started

The analysis and the tests run on a laptop. New generations need a GPU cluster.

### Prerequisites

* Python 3.10 or newer
* For new generations: a Slurm cluster with one GPU per job (the reported runs used NVIDIA H200 GPUs
  with Python 3.12, PyTorch 2.14, vLLM 0.34 and transformers 5.22) and access to the Hugging Face Hub

### Installation

1. Clone the repo
   ```sh
   git clone https://github.com/samohtaerg/587-Final.git
   cd 587-Final
   ```
2. Install the package with the test dependencies
   ```sh
   pip install -e ".[test]"
   ```
3. Run the tests (173 tests, about 20 seconds, no GPU; they include both pipelines end to end with a
   mock model)
   ```sh
   python -m pytest -q
   ```
4. For new generations on a Slurm cluster, set your account and build the environment on a compute
   node (it installs vLLM, uses `$SCRATCH` for the environment and model weights, and runs the tests)
   ```sh
   echo 'export SBATCH_ACCOUNT=<your_slurm_account>' >> ~/.bashrc && source ~/.bashrc
   sbatch scripts/00_setup_env.sh
   ```

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- USAGE EXAMPLES -->
## Usage

### Recompute the analysis

`results/<experiment>/scores.parquet` records whether each attempt was correct. From it, one command
recomputes the estimates, the replays, the figures and the report for both experiments, then checks
that the estimates and replays match the released files. It runs on a CPU in a few minutes.

```sh
bash scripts/16_reanalyze.sh
```

The output goes to `reanalysis/`. The failure analysis also needs the raw outputs, which
`results/<experiment>/RAW_DATA.tsv` lists with their sha256.

### Re-run the experiments

Run every command from the repository root. Put `EXP=deepscaler` in front of a command for
experiment 2.

```sh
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
bash scripts/13_status.sh
```

* `01_preflight.sh` checks the GPU, the packages, the models, their tokenizers and the budget.
* `02_pilot.sh` runs 24 questions, so you can read sample outputs in `artifacts/pilot/` first.
* `03_freeze.sh` writes the frozen config and draws the formal questions; every later step checks
  the config against it.
* `run_all.sh` submits a chain of 29-minute GPU jobs that resume one another until collection is
  done, then one CPU job that scores, analyzes and writes the report to `artifacts/`
  (`artifacts_deepscaler/` for experiment 2). `LANES=4` collects on four GPUs at once.

Without Slurm, the same steps run from the command line:

```sh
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

### Released results

`results/exp1_qwen3/` and `results/exp2_deepscaler/` hold everything except the raw generations:

| file | content |
|---|---|
| `report.md`, `figures/` | the report and its figures |
| `frozen_config.yaml`, `manifest.json` | the exact configuration, model commits, package versions and runs |
| `questions/` | every question with the generator's solution |
| `scores.parquet` | one row per attempt: correct or not, failure reason, output length |
| `reference_summary.json` | the estimates and intervals on the reference pool |
| `replay_results.parquet`, `control_results.parquet` | replays and split-half checks |
| `replay_consumption.parquet` | which questions and attempts each replay drew |
| `failure_modes.md`, `failure_examples.md` | why each model fails, with example outputs |
| `pilot/` | pilot summaries and sample outputs |
| `RAW_DATA.tsv` | size, line count and sha256 of each raw generation file |

The replays depend only on seeds, so the two experiments' replays draw the same questions and
attempts and can be compared one by one.

### Project structure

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

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- ROADMAP -->
## Roadmap

- [x] Audit pipeline: question pools, generation, strict verifier, estimators, budgeted replays
- [x] Experiment 1: Qwen3-4B-Base against its GRPO model
- [x] Experiment 2: DeepSeek-R1-Distill-Qwen-1.5B against DeepScaleR-1.5B-Preview
- [x] Failure analysis: why each model fails, and how much that depends on the question
- [ ] Correlate the per-question gains of the two model pairs, which answered the same questions
- [ ] More tasks, and several checkpoints of one training run

See the [open issues](https://github.com/samohtaerg/587-Final/issues) for known problems.

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- CONTACT -->
## Contact

Aoran Chen - [@samohtaerg](https://github.com/samohtaerg)

Project Link: [https://github.com/samohtaerg/587-Final](https://github.com/samohtaerg/587-Final)

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

* [reasoning-gym](https://github.com/open-thought/reasoning-gym) for the Countdown generator
* [Qwen3-4B-Base][qwen-base], [Qwen3-4B-Base-GRPO][qwen-grpo], [DeepSeek-R1-Distill-Qwen-1.5B][r1-distill] and [DeepScaleR-1.5B-Preview][deepscaler]
* [vLLM](https://github.com/vllm-project/vllm)
* [NYU High Performance Computing](https://sites.google.com/nyu.edu/nyu-hpc) for the Torch cluster
* [Best-README-Template](https://github.com/othneildrew/Best-README-Template)

<p align="right">(<a href="#readme-top">back to top</a>)</p>



<!-- MARKDOWN LINKS & IMAGES -->
[contributors-shield]: https://img.shields.io/github/contributors/samohtaerg/587-Final.svg?style=for-the-badge
[contributors-url]: https://github.com/samohtaerg/587-Final/graphs/contributors
[stars-shield]: https://img.shields.io/github/stars/samohtaerg/587-Final.svg?style=for-the-badge
[stars-url]: https://github.com/samohtaerg/587-Final/stargazers
[issues-shield]: https://img.shields.io/github/issues/samohtaerg/587-Final.svg?style=for-the-badge
[issues-url]: https://github.com/samohtaerg/587-Final/issues
[python-shield]: https://img.shields.io/badge/python-3.10%2B-3776AB.svg?style=for-the-badge
[python-url]: https://www.python.org/
[product-screenshot]: results/exp2_deepscaler/figures/fig1_gain_heterogeneity.png
[qwen-base]: https://huggingface.co/Qwen/Qwen3-4B-Base
[qwen-grpo]: https://huggingface.co/Thinking-Space/Qwen3-4B-Base-GRPO
[r1-distill]: https://huggingface.co/deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B
[deepscaler]: https://huggingface.co/agentica-org/DeepScaleR-1.5B-Preview
[Python-badge]: https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white
[Python-site]: https://www.python.org/
[PyTorch-badge]: https://img.shields.io/badge/PyTorch-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white
[PyTorch-site]: https://pytorch.org/
[vLLM-badge]: https://img.shields.io/badge/vLLM-30A2FF?style=for-the-badge
[vLLM-site]: https://github.com/vllm-project/vllm
[HF-badge]: https://img.shields.io/badge/Hugging%20Face-FFD21E?style=for-the-badge&logo=huggingface&logoColor=black
[HF-site]: https://huggingface.co/
[pandas-badge]: https://img.shields.io/badge/pandas-150458?style=for-the-badge&logo=pandas&logoColor=white
[pandas-site]: https://pandas.pydata.org/
[rg-badge]: https://img.shields.io/badge/reasoning--gym-555555?style=for-the-badge
[rg-site]: https://github.com/open-thought/reasoning-gym
