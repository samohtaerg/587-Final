# Failure modes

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
