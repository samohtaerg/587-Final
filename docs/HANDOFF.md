# rlvr-audit 交接说明

CSE587 期末项目：在 reasoning-gym 的 Countdown 任务上，审计 RLVR（可验证奖励的强化学习，这里是 GRPO）带来的提升在题目之间有多不均匀。
需求文档是 `rlvr_heterogeneity_llm_coding_instructions.md`，放在交接包的根目录（没有放进公开的代码仓库）。

## 1. 要估计的量

- 对第 i 道题：p_i 是 base 模型单次采样答对的概率，q_i 是 RLVR 模型的，提升 Δ_i = q_i − p_i。
- **W = Var(Δ)**：提升在题目之间的方差。W = 0 表示 RLVR 在每道题上的提升都一样；W 越大越不均匀。
- 每题每个模型采样 n 次，得到观测提升 d_i = q̂_i − p̂_i。d_i 的样本方差里混着采样噪声，所以主估计量是
  **W_count = 样本方差(d_i) − 平均(v̂_i)**，其中 v̂_i = q̂_i(1−q̂_i)/(n−1) + p̂_i(1−p̂_i)/(n−1) 是第 i 题噪声方差的无偏估计。
  它对 W 无偏，测试里用精确枚举验证过；它可以小于 0，按规范不截断。
- 其他估计和区间：配对拆半估计 W_pair、题目层面的 bootstrap 区间（近似）、Hoeffding 区间和多尺度尾部界（有限样本保证）。
- 判定标签：主阈值 ε = 0.10，ε²/4 = 0.0025 以下算“小”，ε² = 0.01 以上算“有实质差异”。

## 2. 包里有什么

| 路径 | 内容 |
|---|---|
| `HANDOFF.md` | 本文件 |
| `rlvr_heterogeneity_llm_coding_instructions.md` | 需求文档（规范） |
| `MANIFEST.txt` | 打包时间、git commit、冻结配置的 sha256、包内每个文件的 sha256 |
| `code/` | 代码仓库在 git HEAD 时的全部文件（`git archive`） |
| `results/exp1_qwen3/` | 实验 1 的全部结果，不含原始输出 |
| `results/exp2_deepscaler/` | 实验 2 的全部结果，不含原始输出 |

每个 `results/<实验>/` 文件夹里：

| 文件 | 内容 |
|---|---|
| `report.md`、`figures/` | 正式报告和图（报告第 0–10 节） |
| `frozen_config.yaml` | 冻结的配置，正式数据全部由它产生 |
| `manifest.json` | 模型 commit、tokenizer、生成器、引擎指纹、每次采集的记录 |
| `questions/*.jsonl` | 全部题目（含生成器给的参考解） |
| `scores.parquet` | 每次采样的判分结果（对错、失败原因、输出长度） |
| `reference_summary.json` | 参考池上的主估计、区间、分解 |
| `replay_results.parquet`、`replay_consumption.parquet`、`control_results.parquet` | 预算回放和同模型对照；`replay_consumption` 记录每次回放抽了哪些题、哪几次采样 |
| `failure_modes.json/.md`、`failure_examples.md` | 失败原因分析和原始输出样例 |
| `physical_costs*.json` | 实际算力账本（实验 2 有 4 条并行线各一本） |
| `pilot/` | 冻结前的 pilot：摘要、输出抽查、诊断（论文方法部分解释设定时要用） |
| `RAW_DATA.tsv` | 原始输出的清单（几 KB）：每个文件在集群上的路径、大小、行数、sha256；原始输出本身不在包里 |

原始输出在集群上：`/home/ac10374/587-Final/artifacts/generations/`（实验 1）和 `.../artifacts_deepscaler/generations/`（实验 2）。

## 3. 两个实验

两个实验用同一个任务、同一批正式题目（种子相同，测试里核对过），所以可以逐题对比。回放的抽样只取决于种子和设计，所以两个实验的每次回放抽到的题目和采样编号也完全相同（两个 `replay_consumption.parquet` 逐字节一致），回放结果可以按次配对比较。

| | 实验 1 | 实验 2 |
|---|---|---|
| base | `Qwen/Qwen3-4B-Base` | `deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B` |
| RLVR | `Thinking-Space/Qwen3-4B-Base-GRPO` | `agentica-org/DeepScaleR-1.5B-Preview` |
| 输入格式 | ChatML，答案写在最后一行 `FINAL:` | DeepSeek-R1 对话格式（显式 BOS，以 `<think>` 开头），答案写在 `\boxed{}` |
| 解码 | temperature 0.7，top_p 1.0，最多 4096 token | temperature 0.6，top_p 0.95，最多 32768 token |
| 判分版本 | `countdown-strict-v3` | `countdown-boxed-v5` |
| 题池 | audit 256 题 × 32 次，reference 128 题 × 64 次，每个模型各一套 | 同左 |
| 冻结配置哈希 | `b24948b839d6eaf8…` | `5f592fdecb10e4e9…` |
| 算力 | 4100 万 token，1.3 GPU 小时 | 3.84 亿 token，12.9 GPU 小时（4 线并行） |

实验 2 的格式、长度和判分规则都是看了 pilot 才定的，理由写在 `configs/deepscaler_countdown.yaml` 开头：
- base 的 tokenizer 不自动加 BOS，DeepScaleR 的会加，所以把 BOS 写进输入文本、按原样编码；
- 16k 的上限下截断太多，所以用 32k；
- 模型常在 `\boxed{}` 里只写目标数，v5 规则对此改读 `</think>` 之后答案部分里的最后一个完整式子。

## 4. 主要结果（reference 池）

| | 实验 1 | 实验 2 |
|---|---:|---:|
| base 正确率 | 约 1% | 59% |
| RLVR 正确率 | 43% | 79% |
| 平均提升 | 0.421 | 0.209 |
| W_count [bootstrap 区间] | 0.0327 [0.0244, 0.0411] | 0.0175 [0.0108, 0.0250] |
| 标签（ε = 0.10） | 有实质差异（近似） | 有实质差异（近似） |
| W_pair | 0.0284 | 0.0142 |
| 不做噪声修正的估计 / W_count | 1.10 | 1.24 |
| 题目大小（3 / 4 个数）解释的比例 | 38% [26%, 50%] | 约 1% |
| RLVR 的 ICC（单次成败中由题目决定的比例） | 0.14 | 0.46 |
| RLVR 最主要的失败原因 | 格式不对 37% | 截断 13% |

audit 池的结果和 reference 池一致：实验 1 的 W 是 0.0344，实验 2 是 0.0138。

### 发现

1. **两对模型的提升在题目间都明显不均匀。** 两个实验的 W 区间下界都高于“有实质差异”的阈值。实验 2 的平均提升更小，但相对不均匀程度更高：提升的标准差与平均提升之比，实验 1 是 0.43，实验 2 是 0.63。
2. **实验 1：一个对每题都一样的格式损耗把 W 压小了。** RLVR 约有 30% 解出来的答案因为最后一行格式不对被判错，这个比例在各题上几乎相同（ICC ≈ 0）。
   - “先解出来、再写对格式”的两步模型（格式这一关约 70% 能过，记为 f）预测了严格判分下的 ICC，6 组数据全部对上；
   - 它也说明 W 被按 f² ≈ 0.5 缩小了。
   - 实验 1 的 base 几乎全错，所以它的 W 实际描述的是 RLVR 自己在各题上的成功率差异。
3. **实验 2：提升大约七成来自“把答案交出来”。** 把“输出里任何地方写过正确式子”也算作做出来，base 是 76%，RLVR 是 82%，只差 6 个百分点；严格判分下差 21 个百分点。
   - base 被截断的输出里，41% 之前已经写出过正确式子，只是停不下来，一直写到 32k 的上限。
   - 截断会挑题（ICC 0.22 到 0.30），所以它带来的差异属于题目本身。
4. **差异来自哪里，两对模型不一样。** 实验 1 里题目大小解释了约四成；实验 2 里几乎为 0。
   - 实验 2 按生成器参考解的运算分组：只用加减的题，提升整齐地落在 0.21 到 0.24；要用乘除的题，提升更小、更参差。
   - 两个池子方向一致，程度不同：组间占比 reference 21%、audit 6%。各组只有 7 到 28 道题，这一条算线索。
5. **最优采样深度可以事先算出：n\* ≈ σ²/W。** σ² 是单次采样的噪声方差，n 是每题每个模型的采样次数。
   - 预算固定时，估计误差近似正比于 n·(W + σ²/n)²，在 n\* = σ²/W 处最小。
   - 实验 1：σ² ≈ 0.22，n\* ≈ 7，回放中 n = 8 最好。实验 2：σ² ≈ 0.27，n\* ≈ 16，回放中 n = 16 最好、n = 32 接近。
   - 曲线在最优点附近很平，所以报告第 6 节说各设计“排不出先后”。多深度设计在两个实验里都不如统一深度。
6. **噪声修正是必要的，而且有效。**
   - 每题只采 4 次时，样本方差里约三分之二是采样噪声。
   - 同一模型自己跟自己比（真实 W = 0）的对照里，修正后的估计都在 0 附近，被误判为“有实质差异”的比例不超过约 2%。
7. **有有限样本保证的区间在这些预算下全部给不出结论。**
   - 以实验 1 为例，Hoeffding 区间要判定 W > 0.0025，需要约 3.2 万对题、至少约 26 万次生成。
   - 规范规定的多尺度尾部界，在深度 [32, 8, 4] 下即使预算无限也无法下结论。
   - 能给出结论的只有近似的 bootstrap 区间。

### 局限

- 只有两对模型、一个任务。每对模型只比较一个 checkpoint，所以分不清提升来自训练算法还是训练数据。
- 回放都复用同一个 audit 样本库，回放的波动是以这个样本库为条件的。
- reference 池的估计本身也有误差。
- “写过正确式子”的检测是下限：它只认完整式子，不认分步算式。
- 实验 2 的格式、长度和判分规则是看 pilot 定的。pilot 和正式题目不重叠，这些规则冻结后再没改过。

### 值得做的后续

两个实验用的是同一批题，可以估计两对模型的“题目真实提升”之间的相关系数：cov(d¹_i, d²_i) / √(W₁W₂)。两个实验的采样噪声相互独立，所以分子的协方差不需要做噪声修正。这回答的问题是：提升的不均匀是题目本身的属性，还是取决于具体哪对模型。

## 5. 复现

集群：NYU Torch（Slurm），账户 `torch_pr_651_general`，H200。环境用 uv 安装：Python 3.12，torch 2.14，vLLM 0.34。

```bash
sbatch scripts/00_setup_env.sh                                # 一次性：建环境、装依赖、跑测试
# 实验 1（默认 EXP=qwen3）
sbatch scripts/01_preflight.sh
sbatch --constraint=h200 scripts/02_pilot.sh
MAX_NEW_TOKENS=4096 bash scripts/03_freeze.sh
bash scripts/run_all.sh h200                                  # 采集链 → 自动分析和报告
# 实验 2
EXP=deepscaler sbatch scripts/01_preflight.sh
EXP=deepscaler sbatch --constraint=h200 scripts/02_pilot.sh
EXP=deepscaler PILOT_ROUND=2 PILOT_MAX_NEW_TOKENS=32768 sbatch --constraint=h200 scripts/02_pilot.sh
EXP=deepscaler MAX_NEW_TOKENS=32768 bash scripts/03_freeze.sh
EXP=deepscaler LANES=4 bash scripts/run_all.sh h200           # 4 张 GPU 并行
# 随时：进度、失败原因
EXP=deepscaler bash scripts/13_status.sh
EXP=deepscaler sbatch scripts/10_failure_modes.sh
# 结果回到本地：集群上把结果（不含原始输出）提交进仓库的 results/ 并推送，本地 git pull 即可
bash scripts/15_publish_results.sh
# 或者在集群上直接打一个 zip：bash scripts/14_handoff.sh
```

- 冻结配置已经存在时，pilot 和 freeze 会拒绝运行，防止覆盖正式设定。
- 只重跑分析：`sbatch scripts/05_analysis.sh`，或单独跑第 06–09 步。
- 本地测试：`pip install -e ".[test]"` 后运行 `pytest`。测试用 mock 后端跑通实验 1 和实验 2 的完整流程，不需要 GPU。
- 集群上的经验和踩过的坑整理在 `code/docs/TORCH_HPC_PLAYBOOK.md`。
- 代码结构和每个模块的说明见 `code/README.md`，进展日志见 `code/STATUS.md`。
