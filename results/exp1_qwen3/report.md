# RLVR within-task heterogeneity audit: report

Generated 2026-12-04T05:15:59+00:00 from frozen config hash `b24948b839d6eaf8...`.

## 0. Status

- Analysis mode: **full pools**.
- Reference completeness: {'pool': 'reference', 'records_planned': 128, 'records_complete': 128, 'complete_prefix_length': 128, 'partial_mode': False, 'missing_requests': 0}

## 1. Setup

- base: `Qwen/Qwen3-4B-Base` @ `906bfd4b4dc7f14ee4320094d8b41684abff8539` (tokenizer `906bfd4b4dc7f14ee4320094d8b41684abff8539`)
- rlvr: `Thinking-Space/Qwen3-4B-Base-GRPO` @ `1f3b2966edfb75f2f98a00617588c1f748088422` (tokenizer `1f3b2966edfb75f2f98a00617588c1f748088422`)
- Task: reasoning-gym countdown {'name': 'countdown', 'min_numbers': 3, 'max_numbers': 4, 'min_value': 1, 'max_value': 100, 'min_target': 1, 'max_target': 100, 'operators': ['+', '-', '*', '/'], 'shuffle': True}
- Prompt format: `chatml_shared`; decode: {'temperature': 0.7, 'top_p': 1.0, 'top_k': -1, 'min_p': 0.0, 'repetition_penalty': 1.0, 'frequency_penalty': 0.0, 'presence_penalty': 0.0, 'max_new_tokens': 4096, 'samples_per_request': 1, 'stop_strings': ['\nUse each of the following numbers'], 'stop_token_strings': ['<|im_end|>', '<|endoftext|>', '<|im_start|>'], 'skip_special_tokens': True, 'do_sample': True}
- Verifier: `countdown-strict-v3`; stop token ids [151645, 151643, 151644]
- Pools: audit {'questions': 256, 'depth_per_model': 32, 'seed_block': 10}, reference {'questions': 128, 'depth_per_model': 64, 'seed_block': 20}

## 2. Costs

| run | physical calls | successful | failed attempts | output tokens | wall time (h) |
|---|---:|---:|---:|---:|---:|
| pilot/pilot/base | 192 | 192 | 0 | 313,464 | 0.01 |
| pilot/pilot/rlvr | 192 | 192 | 0 | 443,542 | 0.01 |
| pilot/pilot_r3/base | 192 | 192 | 0 | 145,515 | 0.03 |
| pilot/pilot_r3/rlvr | 192 | 192 | 0 | 278,997 | 0.03 |
| formal/audit/base | 8192 | 8192 | 0 | 7,594,683 | 0.29 |
| formal/audit/rlvr | 8192 | 8192 | 0 | 12,206,928 | 0.31 |
| formal/reference/base | 8192 | 8192 | 0 | 7,289,421 | 0.28 |
| formal/reference/rlvr | 8192 | 8192 | 0 | 12,818,778 | 0.32 |
| **total** | 33536 | 33536 | 0 | 41,091,328 | 1.28 |

Logical cost of one replay (what a single deployment of that design would consume):

| design | budget | generations used | unused | output tokens (median) |
|---|---:|---:|---:|---:|
| uniform_n4 | 256 | 256 | 0 | 308,434 |
| uniform_n4 | 512 | 512 | 0 | 620,230 |
| uniform_n4 | 1024 | 1024 | 0 | 1,244,583 |
| uniform_n4 | 2048 | 2048 | 0 | 2,483,376 |
| uniform_n8 | 256 | 256 | 0 | 310,658 |
| uniform_n8 | 512 | 512 | 0 | 619,731 |
| uniform_n8 | 1024 | 1024 | 0 | 1,238,924 |
| uniform_n8 | 2048 | 2048 | 0 | 2,489,727 |
| uniform_n16 | 256 | 256 | 0 | 307,825 |
| uniform_n16 | 512 | 512 | 0 | 621,674 |
| uniform_n16 | 1024 | 1024 | 0 | 1,239,891 |
| uniform_n16 | 2048 | 2048 | 0 | 2,470,607 |
| uniform_n32 | 256 | 256 | 0 | 307,492 |
| uniform_n32 | 512 | 512 | 0 | 611,554 |
| uniform_n32 | 1024 | 1024 | 0 | 1,240,947 |
| uniform_n32 | 2048 | 2048 | 0 | 2,470,708 |
| multidepth | 512 | 448 | 64 | 544,503 |
| multidepth | 1024 | 912 | 112 | 1,113,021 |
| multidepth | 2048 | 1984 | 64 | 2,399,757 |

The bank's collection cost and a hypothetical single-design deployment cost are different things.

## 3. Mean gain and heterogeneity on this task (reference pool)

- mean gain mu_hat = 0.4214
- W_count = 0.03273 (sqrt for display: 0.181 in success-probability units); question-level bootstrap interval [0.02436, 0.04107] (approximate) -> label `approximate_substantial`; sensitivity labels {'0.05': 'approximate_substantial', '0.15': 'approximate_substantial', '0.2': 'unresolved'}
- paired check W_pair = 0.02841; approximate interval [0.01778, 0.04059]; finite-sample conservative (Hoeffding) interval [0.0000, 0.7075] -> `unresolved`
- fixed-panel variant (variance over these 128 drawn questions only, a different target): 0.03248


## 4. How much does ignoring rollout noise overstate heterogeneity?

- naive variance of d_i = 0.03615; noise correction = 0.00342 (at 64 rollouts per model).
- ratio naive / W_count = 1.10.
- audit bank, all 256 questions x 32 (descriptive): naive 0.04128, correction 0.00686, W_count 0.03442. Shallower depth means a larger correction.

## 4b. Where does the heterogeneity come from? (3 vs 4 numbers)

Law of total variance: W = between + within, with between = sum_g pi_g (mu_g - mu)^2 (corrected for the sampling error of the group means) and within = sum_g pi_g W_g (each W_g noise-corrected). Intervals are question-level bootstrap percentiles (approximate).

| pool | group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---|---:|---:|---:|---|---|
| reference (64 rollouts) | 3 numbers | 58 | 0.011 | 0.555 | 0.544 [0.515, 0.571] | 0.0082 [0.0025, 0.0141] |
| reference (64 rollouts) | 4 numbers | 70 | 0.005 | 0.325 | 0.320 [0.275, 0.360] | 0.0304 [0.0220, 0.0380] |
| audit_full_bank (32 rollouts) | 3 numbers | 131 | 0.010 | 0.564 | 0.554 [0.526, 0.578] | 0.0180 [0.0112, 0.0250] |
| audit_full_bank (32 rollouts) | 4 numbers | 125 | 0.005 | 0.339 | 0.334 [0.304, 0.366] | 0.0271 [0.0206, 0.0334] |

| pool | total W | between groups [CI] | within groups [CI] | between + within | between share [CI] |
|---|---:|---|---|---:|---|
| reference | 0.0327 | 0.0123 [0.0075, 0.0188] | 0.0204 [0.0147, 0.0254] | 0.0326 | 38% [26%, 50%] |
| audit_full_bank | 0.0344 | 0.0119 [0.0076, 0.0167] | 0.0224 [0.0173, 0.0272] | 0.0344 | 35% [24%, 46%] |

The number count is fixed by the generator before any model sees a question, so the between part is heterogeneity explained by a property of the question itself; the within part is what remains among questions of the same size.

## 4c. Why does each model fail? (failure modes)

Outcomes come from the frozen verifier: truncated = hit the token cap; form = no parseable FINAL line; rules = parseable but breaks a rule (wrong numbers, illegal syntax, division by zero); wrong_value = legal expression with the wrong value. Shares are of all rollouts.

### reference pool (128 questions x 64 rollouts per model)

| model | questions | correct | truncated | form | rules | wrong value | median tokens (correct / failed) |
|---|---|---:|---:|---:|---:|---:|---|
| rlvr | all | 43% | 7% | 37% | 6% | 7% | 844 / 1821 |
| rlvr | 3 numbers | 56% | 4% | 35% | 3% | 3% | 777 / 1127 |
| rlvr | 4 numbers | 32% | 10% | 39% | 8% | 11% | 943 / 2084 |
| base | all | 1% | 18% | 79% | 2% | 1% | 368 / 86 |
| base | 3 numbers | 1% | 15% | 82% | 2% | 1% | 314 / 83 |
| base | 4 numbers | 1% | 21% | 76% | 2% | 1% | 495 / 87 |

Correct expression elsewhere in a failed output (complete, exact numbers, equals the target):

| model | questions | strict acc. | acc. counting these | share of failures | ...of truncated | ...of form | ...of rules | ...of wrong value |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| rlvr | all | 43% | 61% | 31% | 7% (n=589) | 47% (n=3008) | 4% (n=465) | 1% (n=613) |
| rlvr | 3 numbers | 56% | 80% | 55% | 18% (n=130) | 68% (n=1282) | 9% (n=129) | 3% (n=110) |
| rlvr | 4 numbers | 32% | 45% | 19% | 4% (n=459) | 31% (n=1726) | 2% (n=336) | 1% (n=503) |
| base | all | 1% | 3% | 2% | 2% (n=1479) | 2% (n=6432) | 4% (n=128) | 1% (n=88) |
| base | 3 numbers | 1% | 4% | 3% | 2% (n=545) | 3% (n=3035) | 5% (n=57) | 3% (n=33) |
| base | 4 numbers | 1% | 2% | 1% | 1% (n=934) | 1% (n=3397) | 3% (n=71) | 0% (n=55) |

Question dependence (RLVR). rate = share of rollouts with this outcome; ICC = share of a single rollout's variance explained by which question it is (1 = the question decides, 0 = same rate on every question); solved_anywhere = correct, or a correct expression appears elsewhere in the output; 95% bootstrap interval, approximate.

| questions | outcome | rate | ICC [CI] |
|---|---|---:|---|
| all | correct | 43% | 0.14 [0.10, 0.18] |
| all | truncated | 7% | 0.05 [0.03, 0.07] |
| all | form | 37% | 0.02 [0.01, 0.03] |
| all | rules | 6% | 0.04 [0.02, 0.06] |
| all | wrong_value | 7% | 0.06 [0.05, 0.08] |
| all | solved_anywhere | 61% | 0.31 [0.25, 0.38] |
| 3 numbers | correct | 56% | 0.04 [0.01, 0.06] |
| 3 numbers | truncated | 4% | 0.02 [0.01, 0.03] |
| 3 numbers | form | 35% | 0.00 [-0.01, 0.01] |
| 3 numbers | rules | 3% | 0.01 [0.00, 0.02] |
| 3 numbers | wrong_value | 3% | 0.03 [0.01, 0.04] |
| 3 numbers | solved_anywhere | 80% | 0.14 [0.08, 0.21] |
| 4 numbers | correct | 32% | 0.14 [0.10, 0.19] |
| 4 numbers | truncated | 10% | 0.04 [0.02, 0.05] |
| 4 numbers | form | 39% | 0.03 [0.01, 0.04] |
| 4 numbers | rules | 8% | 0.04 [0.01, 0.07] |
| 4 numbers | wrong_value | 11% | 0.04 [0.03, 0.06] |
| 4 numbers | solved_anywhere | 45% | 0.25 [0.18, 0.31] |

W split by number count x operators in the generator's solution:

| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---:|---:|---:|---|---|
| 3 numbers, uses * or / | 7 | 0.018 | 0.605 | 0.587 [0.544, 0.632] | -0.0004 [-0.0037, 0.0028] |
| 3 numbers, only + and - | 51 | 0.010 | 0.548 | 0.538 [0.505, 0.568] | 0.0092 [0.0030, 0.0159] |
| 4 numbers, uses * or / | 15 | 0.000 | 0.163 | 0.163 [0.068, 0.273] | 0.0388 [0.0107, 0.0628] |
| 4 numbers, only + and - | 55 | 0.007 | 0.369 | 0.363 [0.324, 0.403] | 0.0201 [0.0129, 0.0269] |

Total W 0.0327 = between 0.0158 + within 0.0168; between share 48% [32%, 66%].

Finer operator split:

(not computed: every group needs at least 2 questions)

### audit pool (256 questions x 32 rollouts per model)

| model | questions | correct | truncated | form | rules | wrong value | median tokens (correct / failed) |
|---|---|---:|---:|---:|---:|---:|---|
| rlvr | all | 45% | 6% | 37% | 5% | 6% | 822 / 1721 |
| rlvr | 3 numbers | 56% | 4% | 34% | 3% | 3% | 760 / 1103 |
| rlvr | 4 numbers | 34% | 9% | 40% | 7% | 10% | 957 / 1997 |
| base | all | 1% | 19% | 78% | 2% | 1% | 349 / 86 |
| base | 3 numbers | 1% | 18% | 79% | 2% | 1% | 314 / 83 |
| base | 4 numbers | 0% | 20% | 76% | 2% | 1% | 375 / 87 |

Correct expression elsewhere in a failed output (complete, exact numbers, equals the target):

| model | questions | strict acc. | acc. counting these | share of failures | ...of truncated | ...of form | ...of rules | ...of wrong value |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| rlvr | all | 45% | 64% | 33% | 9% (n=515) | 47% (n=3024) | 4% (n=421) | 1% (n=512) |
| rlvr | 3 numbers | 56% | 79% | 52% | 18% (n=164) | 65% (n=1408) | 7% (n=144) | 0% (n=112) |
| rlvr | 4 numbers | 34% | 48% | 21% | 5% (n=351) | 32% (n=1616) | 3% (n=277) | 1% (n=400) |
| base | all | 1% | 3% | 3% | 2% (n=1556) | 3% (n=6358) | 4% (n=144) | 3% (n=73) |
| base | 3 numbers | 1% | 5% | 4% | 3% (n=743) | 4% (n=3305) | 5% (n=74) | 7% (n=28) |
| base | 4 numbers | 0% | 2% | 1% | 0% (n=813) | 1% (n=3053) | 3% (n=70) | 0% (n=45) |

Question dependence (RLVR). rate = share of rollouts with this outcome; ICC = share of a single rollout's variance explained by which question it is (1 = the question decides, 0 = same rate on every question); solved_anywhere = correct, or a correct expression appears elsewhere in the output; 95% bootstrap interval, approximate.

| questions | outcome | rate | ICC [CI] |
|---|---|---:|---|
| all | correct | 45% | 0.15 [0.12, 0.17] |
| all | truncated | 6% | 0.03 [0.02, 0.05] |
| all | form | 37% | 0.03 [0.02, 0.05] |
| all | rules | 5% | 0.05 [0.03, 0.08] |
| all | wrong_value | 6% | 0.05 [0.04, 0.06] |
| all | solved_anywhere | 64% | 0.29 [0.25, 0.33] |
| 3 numbers | correct | 56% | 0.08 [0.05, 0.11] |
| 3 numbers | truncated | 4% | 0.03 [0.01, 0.05] |
| 3 numbers | form | 34% | 0.02 [0.01, 0.03] |
| 3 numbers | rules | 3% | 0.04 [0.02, 0.07] |
| 3 numbers | wrong_value | 3% | 0.04 [0.02, 0.06] |
| 3 numbers | solved_anywhere | 79% | 0.21 [0.15, 0.27] |
| 4 numbers | correct | 34% | 0.13 [0.10, 0.16] |
| 4 numbers | truncated | 9% | 0.02 [0.01, 0.04] |
| 4 numbers | form | 40% | 0.04 [0.02, 0.06] |
| 4 numbers | rules | 7% | 0.05 [0.02, 0.08] |
| 4 numbers | wrong_value | 10% | 0.02 [0.01, 0.04] |
| 4 numbers | solved_anywhere | 48% | 0.20 [0.16, 0.25] |

W split by number count x operators in the generator's solution:

| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---:|---:|---:|---|---|
| 3 numbers, uses * or / | 23 | 0.016 | 0.476 | 0.459 [0.387, 0.519] | 0.0196 [0.0060, 0.0324] |
| 3 numbers, only + and - | 108 | 0.009 | 0.583 | 0.574 [0.546, 0.603] | 0.0156 [0.0075, 0.0233] |
| 4 numbers, uses * or / | 28 | 0.006 | 0.300 | 0.295 [0.220, 0.375] | 0.0379 [0.0197, 0.0536] |
| 4 numbers, only + and - | 97 | 0.005 | 0.350 | 0.346 [0.310, 0.382] | 0.0238 [0.0169, 0.0295] |

Total W 0.0344 = between 0.0129 + within 0.0215; between share 37% [28%, 50%].

Finer operator split:

| group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |
|---|---:|---:|---:|---|---|
| 3 numbers, uses * (no /) | 7 | 0.000 | 0.339 | 0.339 [0.234, 0.469] | 0.0173 [-0.0043, 0.0398] |
| 3 numbers, only + and - | 108 | 0.009 | 0.583 | 0.574 [0.544, 0.601] | 0.0156 [0.0077, 0.0237] |
| 3 numbers, uses / | 16 | 0.023 | 0.535 | 0.512 [0.440, 0.576] | 0.0126 [-0.0035, 0.0293] |
| 4 numbers, uses * (no /) | 8 | 0.000 | 0.148 | 0.148 [0.055, 0.250] | 0.0188 [0.0010, 0.0325] |
| 4 numbers, only + and - | 97 | 0.005 | 0.350 | 0.346 [0.312, 0.381] | 0.0238 [0.0173, 0.0298] |
| 4 numbers, uses / | 20 | 0.008 | 0.361 | 0.353 [0.263, 0.440] | 0.0346 [0.0118, 0.0546] |

Total W 0.0344 = between 0.0142 + within 0.0201; between share 41% [31%, 55%].

The witness is one known solution produced by the generator; a question can have others.
Details: `failure_modes.md`; example outputs: `failure_examples.md`.

## 5. Questions vs. depth at equal budget (conditional replay variability)

200 replays reuse ONE audit bank; the spreads below describe variability conditional on that bank, not independent experiments. Deviations are measured from the reference ESTIMATE, not from the true W.

| budget | design | questions | depth(s) | median W_count | 10%-90% | median W_pair | median abs. dev. from ref. estimate |
|---:|---|---:|---|---:|---|---:|---:|
| 256 | uniform_n4 | 32 | [4] | 0.03518 | [0.00682, 0.06361] | 0.03906 | 0.01494 |
| 256 | uniform_n8 | 16 | [8] | 0.03464 | [0.01070, 0.05973] | 0.03516 | 0.01285 |
| 256 | uniform_n16 | 8 | [16] | 0.03304 | [0.00846, 0.05967] | 0.02930 | 0.01403 |
| 256 | uniform_n32 | 4 | [32] | 0.02935 | [0.00303, 0.07298] | 0.02441 | 0.01962 |
| 512 | uniform_n4 | 64 | [4] | 0.03573 | [0.01527, 0.05332] | 0.03516 | 0.01063 |
| 512 | uniform_n8 | 32 | [8] | 0.03538 | [0.01824, 0.05382] | 0.03516 | 0.00926 |
| 512 | uniform_n16 | 16 | [16] | 0.03573 | [0.01593, 0.05365] | 0.03125 | 0.01048 |
| 512 | uniform_n32 | 8 | [32] | 0.03130 | [0.01271, 0.05600] | 0.02661 | 0.01150 |
| 512 | multidepth | 32 | [32, 8, 4] | 0.03466 | [0.00886, 0.06116] | 0.03027 | 0.01348 |
| 1024 | uniform_n4 | 128 | [4] | 0.03386 | [0.02136, 0.04789] | 0.03320 | 0.00738 |
| 1024 | uniform_n8 | 64 | [8] | 0.03335 | [0.02233, 0.04700] | 0.03320 | 0.00603 |
| 1024 | uniform_n16 | 32 | [16] | 0.03423 | [0.02216, 0.04789] | 0.03174 | 0.00631 |
| 1024 | uniform_n32 | 16 | [32] | 0.03378 | [0.02020, 0.05192] | 0.03210 | 0.00867 |
| 1024 | multidepth | 66 | [32, 8, 4] | 0.03328 | [0.01726, 0.05155] | 0.03303 | 0.00853 |
| 2048 | uniform_n4 | 256 | [4] | 0.03368 | [0.02537, 0.04374] | 0.03418 | 0.00493 |
| 2048 | uniform_n8 | 128 | [8] | 0.03445 | [0.02619, 0.04203] | 0.03345 | 0.00447 |
| 2048 | uniform_n16 | 64 | [16] | 0.03490 | [0.02636, 0.04292] | 0.03259 | 0.00498 |
| 2048 | uniform_n32 | 32 | [32] | 0.03520 | [0.02412, 0.04482] | 0.03247 | 0.00582 |
| 2048 | multidepth | 136 | [32, 8, 4] | 0.03397 | [0.02499, 0.04486] | 0.03429 | 0.00528 |

Infeasible (pre-registered, not run): multidepth @ 256: scale 0 (n=32) gets M_j = 0 at budget 256

## 6. Multidepth vs. uniform (primary baseline `uniform_n8`)

| budget | P(multidepth closer to ref. estimate than primary) | median abs.dev. multidepth | primary | best-in-hindsight uniform (diagnostic) |
|---:|---:|---:|---:|---|
| 512 | 0.39 | 0.01348 | 0.00926 | uniform_n8 |
| 1024 | 0.36 | 0.00853 | 0.00603 | uniform_n8 |
| 2048 | 0.41 | 0.00528 | 0.00447 | uniform_n8 |

At every feasible budget the gap between the designs' median deviations is smaller than the half-width of the reference interval (0.00835); against this reference the designs cannot be ranked.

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
| 512 | conservative_pair_interval | uniform_n4 | 0.9955 | {'unresolved': 1.0} | 0 |
| 512 | conservative_pair_interval | uniform_n8 | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | multidepth | 0.9787 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n16 | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n32 | 1.0000 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n4 | 0.7123 | {'unresolved': 1.0} | 0 |
| 1024 | conservative_pair_interval | uniform_n8 | 0.9935 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | multidepth | 0.6931 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n16 | 0.9929 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n32 | 1.0000 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n4 | 0.5143 | {'unresolved': 1.0} | 0 |
| 2048 | conservative_pair_interval | uniform_n8 | 0.7125 | {'unresolved': 1.0} | 0 |

With the pre-registered depths [32, 8, 4] and h-grid, even infinitely many pairs could not push the tail interval's upper end below 0.1623 or its lower end above 0.0000 (thresholds: 0.0025 and 0.01). Where a label is unreachable, the limit comes from the noise bound beta_j(h) at these depths, not from the budget.

## 8. Same-checkpoint control (true W = 0)

Two disjoint random halves (16 + 16) of one model's 32 audit rollouts per question act as the two arms. Only designs with depth <= 16 are possible; the multidepth variant here is control-only ([16, 8, 4]), not the main design. Replays share one bank, so this is not an independent type-I error experiment, and it checks only W = 0, not the whole tolerant null.

| bank | design | budget | median naive var. | median W_count | share labelled substantial |
|---|---|---:|---:|---:|---:|
| control_base | multidepth_control_16_8_4 | 256 | 0.00221 | 0.00000 | 0.000 |
| control_base | multidepth_control_16_8_4 | 512 | 0.00232 | 0.00000 | 0.000 |
| control_base | multidepth_control_16_8_4 | 1024 | 0.00269 | 0.00001 | 0.000 |
| control_base | multidepth_control_16_8_4 | 2048 | 0.00266 | 0.00001 | 0.000 |
| control_base | uniform_n16 | 256 | 0.00049 | 0.00000 | 0.000 |
| control_base | uniform_n16 | 512 | 0.00076 | 0.00000 | 0.000 |
| control_base | uniform_n16 | 1024 | 0.00088 | 0.00001 | 0.000 |
| control_base | uniform_n16 | 2048 | 0.00092 | 0.00001 | 0.000 |
| control_base | uniform_n4 | 256 | 0.00378 | 0.00000 | 0.000 |
| control_base | uniform_n4 | 512 | 0.00372 | 0.00002 | 0.000 |
| control_base | uniform_n4 | 1024 | 0.00344 | 0.00001 | 0.000 |
| control_base | uniform_n4 | 2048 | 0.00367 | 0.00000 | 0.000 |
| control_base | uniform_n8 | 256 | 0.00098 | 0.00000 | 0.000 |
| control_base | uniform_n8 | 512 | 0.00150 | 0.00002 | 0.000 |
| control_base | uniform_n8 | 1024 | 0.00173 | 0.00002 | 0.000 |
| control_base | uniform_n8 | 2048 | 0.00182 | 0.00001 | 0.000 |
| control_rlvr | multidepth_control_16_8_4 | 256 | 0.07698 | -0.00669 | 0.020 |
| control_rlvr | multidepth_control_16_8_4 | 512 | 0.07801 | -0.00301 | 0.014 |
| control_rlvr | multidepth_control_16_8_4 | 1024 | 0.07983 | -0.00089 | 0.004 |
| control_rlvr | multidepth_control_16_8_4 | 2048 | 0.07741 | -0.00223 | 0.001 |
| control_rlvr | uniform_n16 | 256 | 0.02089 | -0.00625 | 0.003 |
| control_rlvr | uniform_n16 | 512 | 0.02290 | -0.00360 | 0.002 |
| control_rlvr | uniform_n16 | 1024 | 0.02458 | -0.00213 | 0.002 |
| control_rlvr | uniform_n16 | 2048 | 0.02538 | -0.00137 | 0.000 |
| control_rlvr | uniform_n4 | 256 | 0.10175 | -0.00185 | 0.022 |
| control_rlvr | uniform_n4 | 512 | 0.10568 | -0.00163 | 0.012 |
| control_rlvr | uniform_n4 | 1024 | 0.10528 | -0.00133 | 0.002 |
| control_rlvr | uniform_n4 | 2048 | 0.10452 | -0.00154 | 0.000 |
| control_rlvr | uniform_n8 | 256 | 0.04733 | -0.00720 | 0.012 |
| control_rlvr | uniform_n8 | 512 | 0.05153 | -0.00211 | 0.005 |
| control_rlvr | uniform_n8 | 1024 | 0.05058 | -0.00190 | 0.005 |
| control_rlvr | uniform_n8 | 2048 | 0.05144 | -0.00158 | 0.003 |
| control_base | full bank (all questions, 16 vs 16) | - | 0.00093 | 0.00001 | approximate_small |
| control_rlvr | full bank (all questions, 16 vs 16) | - | 0.02542 | -0.00112 | unresolved |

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
