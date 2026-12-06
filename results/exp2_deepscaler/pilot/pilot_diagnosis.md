# Pilot diagnosis

| model | questions | n | correct | truncated | number_mismatch | other | acc. among finished |
|---|---|---:|---:|---:|---:|---:|---:|
| rlvr | all | 192 | 49% | 33% | 17% | 1% | 73% |
| rlvr | 3 numbers | 80 | 78% | 6% | 15% | 1% | 83% |
| rlvr | 4 numbers | 112 | 29% | 53% | 18% | 1% | 60% |
| base | all | 192 | 41% | 46% | 11% | 3% | 75% |
| base | 3 numbers | 80 | 62% | 25% | 6% | 6% | 83% |
| base | 4 numbers | 112 | 25% | 61% | 14% | 0% | 64% |

## Truncated outputs

| model | truncated | reached </think> (cut in the answer) | looping at the end | correct expression already written |
|---|---:|---:|---:|---:|
| rlvr | 64 | 0% | 83% | 8% |
| base | 88 | 0% | 85% | 36% |

## number_mismatch: what was in the box

| model | n | target value alone | another number alone | an expression | correct expression in the answer section | ...anywhere |
|---|---:|---:|---:|---:|---:|---:|
| rlvr | 32 | 84% | 3% | 12% | 53% | 75% |
| base | 21 | 62% | 0% | 38% | 52% | 76% |

Examples:
- rlvr: numbers [55, 52, 76], target 79: box `79`; correct expression in the answer section: True
- rlvr: numbers [46, 94, 64, 48], target 64: box `64`; correct expression in the answer section: False
- rlvr: numbers [36, 36, 35, 72], target 34: box `34`; correct expression in the answer section: False
- rlvr: numbers [40, 80, 42, 40], target 39: box `39`; correct expression in the answer section: False
- rlvr: numbers [40, 80, 42, 40], target 39: box `39`; correct expression in the answer section: True
- rlvr: numbers [40, 80, 42, 40], target 39: box `39`; correct expression in the answer section: False
- base: numbers [55, 52, 76], target 79: box `79`; correct expression in the answer section: True
- base: numbers [46, 94, 64, 48], target 64: box `64`; correct expression in the answer section: True
- base: numbers [46, 94, 64, 48], target 64: box `64`; correct expression in the answer section: True
- base: numbers [36, 36, 35, 72], target 34: box `\frac{36}{36} + (35 - \frac{72}{36})`; correct expression in the answer section: False
- base: numbers [36, 36, 35, 72], target 34: box `35 - \frac{36}{72/2} = 34`; correct expression in the answer section: False
- base: numbers [36, 36, 35, 72], target 34: box `34`; correct expression in the answer section: False

## Output length (tokens, median)

| model | correct | finished, not correct | truncated (= cap) |
|---|---:|---:|---:|
| rlvr | 3196 | 4161 | 16384 |
| base | 5432 | 6073 | 16384 |
