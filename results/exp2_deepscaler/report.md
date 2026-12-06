# RLVR within-task heterogeneity audit: report

Generated 2026-12-05T17:02:10+00:00 from frozen config hash `5f592fdecb10e4e9...`.

## 0. Status

- Analysis mode: **full pools**.
- Reference completeness: {'pool': 'reference', 'records_planned': 128, 'records_complete': 128, 'complete_prefix_length': 128, 'partial_mode': False, 'missing_requests': 0}

## 1. Setup

- base: `deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B` @ `ad9f0ae0864d7fbcd1cd905e3c6c5b069cc8b562` (tokenizer `ad9f0ae0864d7fbcd1cd905e3c6c5b069cc8b562`)
- rlvr: `agentica-org/DeepScaleR-1.5B-Preview` @ `e3f524ce413a296b4d388e7560dd5c82c1c56725` (tokenizer `e3f524ce413a296b4d388e7560dd5c82c1c56725`)
- Task: reasoning-gym countdown {'name': 'countdown', 'min_numbers': 3, 'max_numbers': 4, 'min_value': 1, 'max_value': 100, 'min_target': 1, 'max_target': 100, 'operators': ['+', '-', '*', '/'], 'shuffle': True}
- Prompt format: `deepseek_r1_shared_bos`; decode: {'temperature': 0.6, 'top_p': 0.95, 'top_k': -1, 'min_p': 0.0, 'repetition_penalty': 1.0, 'frequency_penalty': 0.0, 'presence_penalty': 0.0, 'max_new_tokens': 32768, 'samples_per_request': 1, 'stop_strings': [], 'stop_token_strings': ['<｜end▁of▁sentence｜>', '<｜User｜>'], 'skip_special_tokens': True, 'do_sample': True}
- Verifier: `countdown-boxed-v5`; stop token ids [151643, 151644]
- Pools: audit {'questions': 256, 'depth_per_model': 32, 'seed_block': 10}, reference {'questions': 128, 'depth_per_model': 64, 'seed_block': 20}

## 2. Costs

| run | physical calls | successful | failed attempts | output tokens | wall time (h) |
|---|---:|---:|---:|---:|---:|
| pilot/pilot/base | 192 | 192 | 0 | 2,054,015 | 0.04 |
| pilot/pilot/rlvr | 192 | 192 | 0 | 1,518,911 | 0.03 |
| pilot/pilot_r2/base | 64 | 64 | 0 | 866,423 | 0.05 |
| pilot/pilot_r2/rlvr | 64 | 64 | 0 | 260,680 | 0.02 |
| formal/audit/base | 8192 | 8192 | 0 | 121,089,676 | 4.09 |
| formal/audit/rlvr | 8192 | 8192 | 0 | 63,287,344 | 2.14 |
| formal/reference/base | 8192 | 8192 | 0 | 126,646,244 | 4.23 |
| formal/reference/rlvr | 8192 | 8192 | 0 | 68,505,540 | 2.30 |
| **total** | 33536 | 33280 | 0 | 384,228,833 | 12.89 |

Logical cost of one replay (what a single deployment of that design would consume):

| design | budget | generations used | unused | output tokens (median) |
|---|---:|---:|---:|---:|
| uniform_n4 | 256 | 256 | 0 | 2,906,499 |
| uniform_n4 | 512 | 512 | 0 | 5,826,414 |
| uniform_n4 | 1024 | 1024 | 0 | 11,633,838 |
| uniform_n4 | 2048 | 2048 | 0 | 23,120,827 |
| uniform_n8 | 256 | 256 | 0 | 2,872,810 |
| uniform_n8 | 512 | 512 | 0 | 5,782,151 |
| uniform_n8 | 1024 | 1024 | 0 | 11,571,805 |
| uniform_n8 | 2048 | 2048 | 0 | 23,273,785 |
| uniform_n16 | 256 | 256 | 0 | 2,858,336 |
| uniform_n16 | 512 | 512 | 0 | 5,752,932 |
| uniform_n16 | 1024 | 1024 | 0 | 11,563,780 |
| uniform_n16 | 2048 | 2048 | 0 | 23,048,711 |
| uniform_n32 | 256 | 256 | 0 | 2,885,645 |
| uniform_n32 | 512 | 512 | 0 | 5,663,625 |
| uniform_n32 | 1024 | 1024 | 0 | 11,528,969 |
| uniform_n32 | 2048 | 2048 | 0 | 23,120,382 |
| multidepth | 512 | 448 | 64 | 5,005,878 |
| multidepth | 1024 | 912 | 112 | 10,304,777 |
| multidepth | 2048 | 1984 | 64 | 22,367,201 |

The bank's collection cost and a hypothetical single-design deployment cost are different things.

## 3. Mean gain and heterogeneity on this task (reference pool)

- mean gain mu_hat = 0.2087
- W_count = 0.01745 (sqrt for display: 0.132 in success-probability units); question-level bootstrap interval [0.01081, 0.02497] (approximate) -> label `approximate_substantial`; sensitivity labels {'0.05': 'approximate_substantial', '0.15': 'unresolved', '0.2': 'unresolved'}
- paired check W_pair = 0.01418; approximate interval [0.00875, 0.01999]; finite-sample conservative (Hoeffding) interval [0.0000, 0.6932] -> `unresolved`
- fixed-panel variant (variance over these 128 drawn questions only, a different target): 0.01731


## 4. How much does ignoring rollout noise overstate heterogeneity?

- naive variance of d_i = 0.02171; noise correction = 0.00426 (at 64 rollouts per model).
- ratio naive / W_count = 1.24.
- audit bank, all 256 questions x 32 (descriptive): naive 0.02298, correction 0.00914, W_count 0.01384. Shallower depth means a larger correction.

## 4b. Where does the heterogeneity come from? (3 vs 4 numbers)

Law of total variance: W = between + within, with between = sum_g pi_g (mu_g - mu)^2 (corrected for the sampling error of the group means) and within = sum_g pi_g W_g (each W_g noise-corrected). Intervals are question-level bootstrap percentiles (approximate).

| pool | group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---|---:|---:|---:|---|---|
| reference (64 rollouts) | 3 numbers | 58 | 0.719 | 0.946 | 0.228 [0.194, 0.266] | 0.0171 [0.0095, 0.0250] |
| reference (64 rollouts) | 4 numbers | 70 | 0.475 | 0.668 | 0.193 [0.159, 0.226] | 0.0175 [0.0076, 0.0293] |
| audit_full_bank (32 rollouts) | 3 numbers | 131 | 0.696 | 0.897 | 0.201 [0.174, 0.227] | 0.0146 [0.0068, 0.0233] |
| audit_full_bank (32 rollouts) | 4 numbers | 125 | 0.505 | 0.719 | 0.213 [0.185, 0.238] | 0.0132 [0.0078, 0.0186] |

| pool | total W | between groups [CI] | within groups [CI] | between + within | between share [CI] |
|---|---:|---|---|---:|---|
| reference | 0.0174 | 0.0001 [-0.0002, 0.0016] | 0.0173 [0.0107, 0.0244] | 0.0174 | 1% [-1%, 7%] |
| audit_full_bank | 0.0138 | -0.0001 [-0.0001, 0.0005] | 0.0139 [0.0090, 0.0188] | 0.0138 | -0% [-1%, 4%] |

The number count is fixed by the generator before any model sees a question, so the between part is heterogeneity explained by a property of the question itself; the within part is what remains among questions of the same size.

## 4c. Why does each model fail? (failure modes)

Outcomes come from the frozen verifier: truncated = hit the token cap; form = no parseable FINAL line; rules = parseable but breaks a rule (wrong numbers, illegal syntax, division by zero); wrong_value = legal expression with the wrong value. Shares are of all rollouts.

### reference pool (128 questions x 64 rollouts per model)

| model | questions | correct | truncated | form | rules | wrong value | median tokens (correct / failed) |
|---|---|---:|---:|---:|---:|---:|---|
| rlvr | all | 79% | 13% | 0% | 7% | 1% | 3245 / 32768 |
| rlvr | 3 numbers | 95% | 3% | 0% | 2% | 0% | 3120 / 32584 |
| rlvr | 4 numbers | 67% | 21% | 1% | 10% | 1% | 3365 / 32768 |
| base | all | 59% | 35% | 1% | 5% | 0% | 5116 / 32768 |
| base | 3 numbers | 72% | 24% | 1% | 3% | 0% | 4964 / 32768 |
| base | 4 numbers | 47% | 45% | 1% | 6% | 1% | 5320 / 32768 |

Correct expression elsewhere in a failed output (complete, exact numbers, equals the target):

| model | questions | strict acc. | acc. counting these | share of failures | ...of truncated | ...of form | ...of rules | ...of wrong value |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| rlvr | all | 79% | 82% | 13% | 9% (n=1040) | 37% (n=38) | 17% (n=552) | 14% (n=58) |
| rlvr | 3 numbers | 95% | 97% | 42% | 41% (n=95) | 71% (n=7) | 40% (n=89) | 50% (n=8) |
| rlvr | 4 numbers | 67% | 70% | 9% | 6% (n=945) | 29% (n=31) | 13% (n=463) | 8% (n=50) |
| base | all | 59% | 76% | 42% | 41% (n=2889) | 81% (n=81) | 38% (n=394) | 53% (n=34) |
| base | 3 numbers | 72% | 92% | 72% | 73% (n=880) | 90% (n=31) | 59% (n=122) | 73% (n=11) |
| base | 4 numbers | 47% | 62% | 28% | 27% (n=2009) | 76% (n=50) | 28% (n=272) | 43% (n=23) |

Question dependence (RLVR). rate = share of rollouts with this outcome; ICC = share of a single rollout's variance explained by which question it is (1 = the question decides, 0 = same rate on every question); solved_anywhere = correct, or a correct expression appears elsewhere in the output; 95% bootstrap interval, approximate.

| questions | outcome | rate | ICC [CI] |
|---|---|---:|---|
| all | correct | 79% | 0.46 [0.37, 0.53] |
| all | truncated | 13% | 0.30 [0.23, 0.36] |
| all | rules | 7% | 0.14 [0.10, 0.18] |
| all | wrong_value | 1% | 0.04 [0.01, 0.06] |
| all | solved_anywhere | 82% | 0.50 [0.40, 0.58] |
| 3 numbers | correct | 95% | 0.10 [0.06, 0.13] |
| 3 numbers | truncated | 3% | 0.06 [0.03, 0.09] |
| 3 numbers | rules | 2% | 0.05 [0.02, 0.08] |
| 3 numbers | solved_anywhere | 97% | 0.07 [0.04, 0.10] |
| 4 numbers | correct | 67% | 0.44 [0.35, 0.52] |
| 4 numbers | truncated | 21% | 0.26 [0.20, 0.33] |
| 4 numbers | form | 1% | 0.00 [-0.00, 0.00] |
| 4 numbers | rules | 10% | 0.14 [0.09, 0.18] |
| 4 numbers | wrong_value | 1% | 0.04 [0.01, 0.06] |
| 4 numbers | solved_anywhere | 70% | 0.47 [0.37, 0.54] |

W split by number count x operators in the generator's solution:

| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---:|---:|---:|---|---|
| 3 numbers, uses * or / | 7 | 0.589 | 0.908 | 0.319 [0.156, 0.461] | 0.0356 [0.0019, 0.0614] |
| 3 numbers, only + and - | 51 | 0.737 | 0.952 | 0.215 [0.181, 0.252] | 0.0140 [0.0065, 0.0225] |
| 4 numbers, uses * or / | 15 | 0.277 | 0.317 | 0.040 [-0.063, 0.144] | 0.0335 [0.0077, 0.0602] |
| 4 numbers, only + and - | 55 | 0.528 | 0.763 | 0.235 [0.210, 0.261] | 0.0054 [0.0014, 0.0090] |

Total W 0.0174 = between 0.0036 + within 0.0138; between share 21% [5%, 45%].

Finer operator split:

(not computed: every group needs at least 2 questions)

### audit pool (256 questions x 32 rollouts per model)

| model | questions | correct | truncated | form | rules | wrong value | median tokens (correct / failed) |
|---|---|---:|---:|---:|---:|---:|---|
| rlvr | all | 81% | 11% | 1% | 7% | 1% | 3269 / 32768 |
| rlvr | 3 numbers | 90% | 5% | 0% | 4% | 0% | 3190 / 32768 |
| rlvr | 4 numbers | 72% | 17% | 1% | 10% | 1% | 3392 / 32768 |
| base | all | 60% | 33% | 1% | 5% | 0% | 5085 / 32768 |
| base | 3 numbers | 70% | 24% | 1% | 4% | 0% | 4930 / 32768 |
| base | 4 numbers | 51% | 41% | 1% | 7% | 0% | 5308 / 32768 |

Correct expression elsewhere in a failed output (complete, exact numbers, equals the target):

| model | questions | strict acc. | acc. counting these | share of failures | ...of truncated | ...of form | ...of rules | ...of wrong value |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| rlvr | all | 81% | 83% | 13% | 8% (n=897) | 40% (n=45) | 17% (n=565) | 19% (n=48) |
| rlvr | 3 numbers | 90% | 92% | 23% | 17% (n=224) | 63% (n=19) | 27% (n=168) | 21% (n=19) |
| rlvr | 4 numbers | 72% | 74% | 9% | 5% (n=673) | 23% (n=26) | 13% (n=397) | 17% (n=29) |
| base | all | 60% | 77% | 43% | 41% (n=2679) | 84% (n=105) | 41% (n=435) | 44% (n=32) |
| base | 3 numbers | 70% | 90% | 66% | 67% (n=1024) | 90% (n=60) | 55% (n=173) | 44% (n=16) |
| base | 4 numbers | 51% | 64% | 28% | 26% (n=1655) | 76% (n=45) | 32% (n=262) | 44% (n=16) |

Question dependence (RLVR). rate = share of rollouts with this outcome; ICC = share of a single rollout's variance explained by which question it is (1 = the question decides, 0 = same rate on every question); solved_anywhere = correct, or a correct expression appears elsewhere in the output; 95% bootstrap interval, approximate.

| questions | outcome | rate | ICC [CI] |
|---|---|---:|---|
| all | correct | 81% | 0.36 [0.29, 0.43] |
| all | truncated | 11% | 0.22 [0.16, 0.27] |
| all | form | 1% | 0.00 [-0.00, 0.01] |
| all | rules | 7% | 0.15 [0.10, 0.19] |
| all | wrong_value | 1% | 0.03 [0.01, 0.05] |
| all | solved_anywhere | 83% | 0.39 [0.32, 0.47] |
| 3 numbers | correct | 90% | 0.23 [0.17, 0.29] |
| 3 numbers | truncated | 5% | 0.15 [0.08, 0.23] |
| 3 numbers | rules | 4% | 0.13 [0.06, 0.19] |
| 3 numbers | solved_anywhere | 92% | 0.26 [0.18, 0.33] |
| 4 numbers | correct | 72% | 0.37 [0.28, 0.46] |
| 4 numbers | truncated | 17% | 0.21 [0.14, 0.27] |
| 4 numbers | form | 1% | -0.00 [-0.01, 0.01] |
| 4 numbers | rules | 10% | 0.14 [0.09, 0.20] |
| 4 numbers | wrong_value | 1% | 0.02 [0.01, 0.03] |
| 4 numbers | solved_anywhere | 74% | 0.40 [0.30, 0.48] |

W split by number count x operators in the generator's solution:

| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---:|---:|---:|---|---|
| 3 numbers, uses * or / | 23 | 0.596 | 0.740 | 0.144 [0.036, 0.240] | 0.0443 [0.0152, 0.0794] |
| 3 numbers, only + and - | 108 | 0.718 | 0.931 | 0.213 [0.191, 0.236] | 0.0078 [0.0020, 0.0151] |
| 4 numbers, uses * or / | 28 | 0.411 | 0.550 | 0.140 [0.083, 0.200] | 0.0185 [0.0071, 0.0287] |
| 4 numbers, only + and - | 97 | 0.533 | 0.767 | 0.235 [0.205, 0.264] | 0.0099 [0.0048, 0.0153] |

Total W 0.0138 = between 0.0008 + within 0.0130; between share 6% [-1%, 23%].

Finer operator split:

| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---:|---:|---:|---|---|
| 3 numbers, uses * (no /) | 7 | 0.375 | 0.518 | 0.143 [-0.031, 0.376] | 0.0633 [-0.0137, 0.1450] |
| 3 numbers, only + and - | 108 | 0.718 | 0.931 | 0.213 [0.191, 0.237] | 0.0078 [0.0019, 0.0152] |
| 3 numbers, uses / | 16 | 0.693 | 0.838 | 0.145 [0.040, 0.255] | 0.0405 [0.0104, 0.0654] |
| 4 numbers, uses * (no /) | 8 | 0.227 | 0.297 | 0.070 [-0.031, 0.184] | 0.0185 [-0.0055, 0.0368] |
| 4 numbers, only + and - | 97 | 0.533 | 0.767 | 0.235 [0.207, 0.262] | 0.0099 [0.0047, 0.0148] |
| 4 numbers, uses / | 20 | 0.484 | 0.652 | 0.167 [0.102, 0.243] | 0.0171 [0.0033, 0.0322] |

Total W 0.0138 = between 0.0006 + within 0.0132; between share 4% [-2%, 25%].

The witness is one known solution produced by the generator; a question can have others.
Details: `failure_modes.md`; example outputs: `failure_examples.md`.

## 5. Questions vs. depth at equal budget (conditional replay variability)

200 replays reuse ONE audit bank; the spreads below describe variability conditional on that bank, not independent experiments. Deviations are measured from the reference ESTIMATE, not from the true W.

| budget | design | questions | depth(s) | median W_count | 10%-90% | median W_pair | median abs. dev. from ref. estimate |
|---:|---|---:|---|---:|---|---:|---:|
| 256 | uniform_n4 | 32 | [4] | 0.01088 | [-0.01545, 0.04647] | 0.01562 | 0.01642 |
| 256 | uniform_n8 | 16 | [8] | 0.01006 | [-0.00846, 0.04209] | 0.01367 | 0.01475 |
| 256 | uniform_n16 | 8 | [16] | 0.00950 | [-0.00827, 0.04108] | 0.01172 | 0.01445 |
| 256 | uniform_n32 | 4 | [32] | 0.00660 | [-0.00722, 0.03872] | 0.00586 | 0.01661 |
| 512 | uniform_n4 | 64 | [4] | 0.01132 | [-0.00354, 0.04067] | 0.01172 | 0.01298 |
| 512 | uniform_n8 | 32 | [8] | 0.01307 | [-0.00182, 0.03267] | 0.01367 | 0.01084 |
| 512 | uniform_n16 | 16 | [16] | 0.01110 | [-0.00084, 0.03170] | 0.01074 | 0.01047 |
| 512 | uniform_n32 | 8 | [32] | 0.00993 | [-0.00175, 0.03423] | 0.00732 | 0.01135 |
| 512 | multidepth | 32 | [32, 8, 4] | 0.00925 | [-0.00928, 0.04042] | 0.01294 | 0.01595 |
| 1024 | uniform_n4 | 128 | [4] | 0.01468 | [-0.00021, 0.02923] | 0.01367 | 0.00760 |
| 1024 | uniform_n8 | 64 | [8] | 0.01336 | [0.00346, 0.02765] | 0.01367 | 0.00710 |
| 1024 | uniform_n16 | 32 | [16] | 0.01330 | [0.00328, 0.02507] | 0.01147 | 0.00707 |
| 1024 | uniform_n32 | 16 | [32] | 0.01300 | [0.00240, 0.02756] | 0.01123 | 0.00837 |
| 1024 | multidepth | 66 | [32, 8, 4] | 0.01288 | [-0.00330, 0.03657] | 0.01382 | 0.00941 |
| 2048 | uniform_n4 | 256 | [4] | 0.01455 | [0.00402, 0.02541] | 0.01562 | 0.00613 |
| 2048 | uniform_n8 | 128 | [8] | 0.01411 | [0.00687, 0.02318] | 0.01465 | 0.00489 |
| 2048 | uniform_n16 | 64 | [16] | 0.01375 | [0.00674, 0.02154] | 0.01245 | 0.00461 |
| 2048 | uniform_n32 | 32 | [32] | 0.01374 | [0.00590, 0.02052] | 0.01257 | 0.00455 |
| 2048 | multidepth | 136 | [32, 8, 4] | 0.01431 | [0.00326, 0.02635] | 0.01285 | 0.00647 |

Infeasible (pre-registered, not run): multidepth @ 256: scale 0 (n=32) gets M_j = 0 at budget 256

## 6. Multidepth vs. uniform (primary baseline `uniform_n8`)

| budget | P(multidepth closer to ref. estimate than primary) | median abs.dev. multidepth | primary | best-in-hindsight uniform (diagnostic) |
|---:|---:|---:|---:|---|
| 512 | 0.30 | 0.01595 | 0.01084 | uniform_n16 |
| 1024 | 0.36 | 0.00941 | 0.00710 | uniform_n16 |
| 2048 | 0.38 | 0.00647 | 0.00489 | uniform_n32 |

At every feasible budget the gap between the designs' median deviations is smaller than the half-width of the reference interval (0.00708); against this reference the designs cannot be ranked.

## 7. Is the conservative tail audit usable at these budgets?

| budget | method | design | median width | label distribution | inconsistent flags |
|---:|---|---|---:|---|---:|
| 512 | tail_multiscale | multidepth | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | tail_multiscale | multidepth | 1.0000 | {'unresolved': 1.0} | 0 |
| 2048 | tail_multiscale | multidepth | 1.0000 | {'unresolved': 1.0} | 0 |
| 256 | conservative_pair_interval | uniform_n16 | 1.0000 | {'unresolved': 1.0} | 0 |
| 256 | conservative_pair_interval | uniform_n32 | 1.0000 | {'unresolved': 1.0} | 0 |
| 256 | conservative_pair_interval | uniform_n4 | 1.0000 | {'unresolved': 1.0} | 0 |
| 256 | conservative_pair_interval | uniform_n8 | 1.0000 | {'unresolved': 1.0} | 0 |
| 512 | conservative_pair_interval | multidepth | 1.0000 | {'unresolved': 1.0} | 0 |
| 512 | conservative_pair_interval | uniform_n16 | 1.0000 | {'unresolved': 1.0} | 0 |
| 512 | conservative_pair_interval | uniform_n32 | 1.0000 | {'unresolved': 1.0} | 0 |
| 512 | conservative_pair_interval | uniform_n4 | 0.9720 | {'unresolved': 1.0} | 0 |
| 512 | conservative_pair_interval | uniform_n8 | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | multidepth | 0.9595 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n16 | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n32 | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n4 | 0.6927 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n8 | 0.9740 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | multidepth | 0.6716 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n16 | 0.9728 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n32 | 1.0000 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n4 | 0.4958 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n8 | 0.6937 | {'unresolved': 1.0} | 0 |

With the pre-registered depths [32, 8, 4] and h-grid, even infinitely many pairs could not push the tail interval's upper end below 0.1623 or its lower end above 0.0000 (thresholds: 0.0025 and 0.01). Where a label is unreachable, the limit comes from the noise bound beta_j(h) at these depths, not from the budget.

## 8. Same-checkpoint control (true W = 0)

Two disjoint random halves (16 + 16) of one model's 32 audit rollouts per question act as the two arms. Only designs with depth <= 16 are possible; the multidepth variant here is control-only ([16, 8, 4]), not the main design. Replays share one bank, so this is not an independent type-I error experiment, and it checks only W = 0, not the whole tolerant null.

| bank | design | budget | median naive var. | median W_count | share labelled substantial |
|---|---|---:|---:|---:|---:|
| control_base | multidepth_control_16_8_4 | 256 | 0.07036 | -0.00413 | 0.014 |
| control_base | multidepth_control_16_8_4 | 512 | 0.07157 | -0.00277 | 0.005 |
| control_base | multidepth_control_16_8_4 | 1024 | 0.07196 | -0.00167 | 0.006 |
| control_base | multidepth_control_16_8_4 | 2048 | 0.07030 | -0.00354 | 0.003 |
| control_base | uniform_n16 | 256 | 0.02204 | -0.00200 | 0.008 |
| control_base | uniform_n16 | 512 | 0.02196 | -0.00220 | 0.000 |
| control_base | uniform_n16 | 1024 | 0.02242 | -0.00226 | 0.000 |
| control_base | uniform_n16 | 2048 | 0.02283 | -0.00163 | 0.000 |
| control_base | uniform_n4 | 256 | 0.09614 | -0.00185 | 0.007 |
| control_base | uniform_n4 | 512 | 0.09578 | -0.00143 | 0.005 |
| control_base | uniform_n4 | 1024 | 0.09468 | -0.00308 | 0.002 |
| control_base | uniform_n4 | 2048 | 0.09466 | -0.00282 | 0.003 |
| control_base | uniform_n8 | 256 | 0.04655 | -0.00421 | 0.005 |
| control_base | uniform_n8 | 512 | 0.04667 | -0.00212 | 0.003 |
| control_base | uniform_n8 | 1024 | 0.04720 | -0.00162 | 0.000 |
| control_base | uniform_n8 | 2048 | 0.04629 | -0.00226 | 0.000 |
| control_rlvr | multidepth_control_16_8_4 | 256 | 0.03143 | -0.00464 | 0.007 |
| control_rlvr | multidepth_control_16_8_4 | 512 | 0.03362 | -0.00437 | 0.003 |
| control_rlvr | multidepth_control_16_8_4 | 1024 | 0.03538 | -0.00242 | 0.003 |
| control_rlvr | multidepth_control_16_8_4 | 2048 | 0.03545 | -0.00225 | 0.000 |
| control_rlvr | uniform_n16 | 256 | 0.00865 | -0.00230 | 0.000 |
| control_rlvr | uniform_n16 | 512 | 0.00989 | -0.00215 | 0.000 |
| control_rlvr | uniform_n16 | 1024 | 0.01036 | -0.00201 | 0.000 |
| control_rlvr | uniform_n16 | 2048 | 0.01076 | -0.00135 | 0.000 |
| control_rlvr | uniform_n4 | 256 | 0.04332 | -0.00561 | 0.002 |
| control_rlvr | uniform_n4 | 512 | 0.04539 | -0.00389 | 0.003 |
| control_rlvr | uniform_n4 | 1024 | 0.04733 | -0.00270 | 0.002 |
| control_rlvr | uniform_n4 | 2048 | 0.04752 | -0.00173 | 0.000 |
| control_rlvr | uniform_n8 | 256 | 0.02025 | -0.00372 | 0.002 |
| control_rlvr | uniform_n8 | 512 | 0.02185 | -0.00271 | 0.002 |
| control_rlvr | uniform_n8 | 1024 | 0.02244 | -0.00224 | 0.000 |
| control_rlvr | uniform_n8 | 2048 | 0.02296 | -0.00207 | 0.000 |
| control_base | full bank (all questions, 16 vs 16) | - | 0.02263 | -0.00169 | approximate_small |
| control_rlvr | full bank (all questions, 16 vs 16) | - | 0.01115 | -0.00118 | approximate_small |

## 9. Figures

![fig1_gain_heterogeneity](figures/fig1_gain_heterogeneity.png)
![fig5_where_heterogeneity_comes_from](figures/fig5_where_heterogeneity_comes_from.png)
![fig2_equal_budget](figures/fig2_equal_budget.png)
![fig3_intervals](figures/fig3_intervals.png)
![fig4_same_checkpoint_control](figures/fig4_same_checkpoint_control.png)

## 10. Scope of these conclusions

- One model pair (one base checkpoint and one GRPO checkpoint), one task family, one fixed generation protocol; a single checkpoint comparison does not isolate the effect of the training algorithm or data.
- The reference pool gives estimates with their own error; it is not ground truth.
- All replays reuse the same audit bank.
- The candidate minimax rates for single-depth vs. multi-depth designs are not verified here; the finite-budget multiscale procedure does not inherit them.
- Transfer to other task distributions (including negative transfer) is not studied; W > 0 can occur even when every question improves.
