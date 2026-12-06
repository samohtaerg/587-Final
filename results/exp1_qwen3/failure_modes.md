# Failure modes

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
