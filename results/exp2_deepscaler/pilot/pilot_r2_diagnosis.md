# Pilot diagnosis

| model | questions | n | correct | truncated | number_mismatch | other | acc. among finished |
|---|---|---:|---:|---:|---:|---:|---:|
| rlvr | all | 64 | 86% | 3% | 11% | 0% | 89% |
| rlvr | 3 numbers | 48 | 90% | 0% | 10% | 0% | 90% |
| rlvr | 4 numbers | 16 | 75% | 12% | 12% | 0% | 86% |
| base | all | 64 | 64% | 30% | 6% | 0% | 91% |
| base | 3 numbers | 48 | 77% | 17% | 6% | 0% | 92% |
| base | 4 numbers | 16 | 25% | 69% | 6% | 0% | 80% |

## Truncated outputs

| model | truncated | reached </think> (cut in the answer) | looping at the end | correct expression already written |
|---|---:|---:|---:|---:|
| rlvr | 2 | 0% | 100% | 0% |
| base | 19 | 5% | 47% | 42% |

## number_mismatch: what was in the box

| model | n | target value alone | another number alone | an expression | correct expression in the answer section | ...anywhere |
|---|---:|---:|---:|---:|---:|---:|
| rlvr | 7 | 100% | 0% | 0% | 86% | 86% |
| base | 4 | 75% | 0% | 25% | 75% | 75% |

Examples:
- rlvr: numbers [86, 50, 10, 30], target 4: box `4`; correct expression in the answer section: True
- rlvr: numbers [86, 50, 10, 30], target 4: box `4`; correct expression in the answer section: True
- rlvr: numbers [55, 20, 71], target 4: box `4`; correct expression in the answer section: True
- rlvr: numbers [55, 20, 71], target 4: box `4`; correct expression in the answer section: False
- rlvr: numbers [55, 20, 71], target 4: box `4`; correct expression in the answer section: True
- rlvr: numbers [76, 60, 61], target 77: box `77`; correct expression in the answer section: True
- base: numbers [86, 50, 10, 30], target 4: box `(86 - 50)/(10 - (30 / 30))`; correct expression in the answer section: False
- base: numbers [55, 20, 71], target 4: box `4`; correct expression in the answer section: True
- base: numbers [76, 60, 61], target 77: box `77`; correct expression in the answer section: True
- base: numbers [86, 27, 28], target 31: box `31`; correct expression in the answer section: True

## Output length (tokens, median)

| model | correct | finished, not correct | truncated (= cap) |
|---|---:|---:|---:|
| rlvr | 2853 | 3475 | 32768 |
| base | 5078 | 6643 | 32768 |
