# rlvr-audit：同一 task 内 RLVR 收益异质性的真实 LLM 审计

研究问题：在 Countdown 这个 task 内，GRPO 模型相对 base 模型的单题成功率改善 Δ(X)=q(X)−p(X) 在题与题之间差多少（W = Var Δ(X)）；在有限生成预算下，把预算分给更多题目还是更多重复，如何影响对 W 的估计。

**交接说明（结果、文件清单、复现步骤）：[docs/HANDOFF.md](docs/HANDOFF.md)。** 两个实验都已在 NYU Torch 上跑完：实验 1 是 Qwen3-4B-Base 对其 GRPO 模型，实验 2 是 DeepSeek-R1-Distill-Qwen-1.5B 对 DeepScaleR-1.5B-Preview。在集群上运行 `bash scripts/15_publish_results.sh`，会把两个实验的结果（不含原始输出）提交到仓库的 `results/` 并推送到 GitHub，本地 `git pull` 就能拿到；`bash scripts/14_handoff.sh` 则在集群上把代码和结果打成一个 zip。进展日志见 [STATUS.md](STATUS.md)。

## 1. 安装（在集群上，只做一次）

```bash
# Slurm 账户：NYU Torch 上每个作业都要 --account。查自己的账户名，写进 ~/.bashrc 后所有 sbatch 自动带上
my_slurm_accounts
echo 'export SBATCH_ACCOUNT=torch_pr_XXX_XXXXX' >> ~/.bashrc && source ~/.bashrc

cd 587-Final
sbatch scripts/00_setup_env.sh        # 在计算节点上建环境（约 30–60 分钟），日志在 logs/rlvr_setup_<作业号>.out
```

不要在登录节点上装：vLLM 会下载数 GB 的 CUDA 包，登录节点会直接把进程杀掉。Python 用 uv 装的独立 CPython 3.12（自带 C 头文件 `Python.h`）：集群系统自带的 python3 常缺这个头文件，reasoning-gym 的依赖 pycosat 只能从源码编译，vLLM 运行时 Triton 也要现场编译，都离不开它。环境建在 `$SCRATCH/rlvr-audit-venv`，模型权重放在 `$SCRATCH/hf_cache`，pip/uv 缓存和 uv 的 Python 也放在 `$SCRATCH` 下，因为 home 的空间和文件数配额都很小（Torch 上是 50 GB / 3 万个文件）。想换位置就在提交前设置 `VENV_DIR`、`HF_HOME`。安装作业最后会打印 `nvidia-smi`、torch 的 CUDA 版本和 `cuda available`，并跑一遍测试；`cuda available: True` 才说明驱动支持这版 torch。

需要 Python ≥ 3.10、一张 ≥ 24 GB 显存的 GPU（4B 模型 bf16，两模型顺序加载）。Transformers fallback：把 `00_setup_env.sh` 里的 `.[vllm,test]` 改成 `.[hf,test]`，并把配置里的 `engine.backend` 改成 `transformers`（逐条生成，慢很多）。

## 2. 一键运行（HPC）

`scripts/` 下每个阶段一个 `.sh`，`run_all.sh` 是总控。所有脚本都在项目根目录（`587-Final`）里运行或提交，日志写在 `logs/`。

```bash
sbatch --constraint=h200 scripts/02_pilot.sh        # pilot（几分钟的 GPU）
# 阅读 artifacts/pilot/<pool>_review.md；python -m rlvr_audit compare-verifiers ... 选 verifier
MAX_NEW_TOKENS=4096 bash scripts/03_freeze.sh      # 登录节点，几秒钟
bash scripts/run_all.sh h200                       # 登录节点运行，不要 sbatch；或 l40s
squeue -u $USER                                    # 看作业；最新日志：ls -t logs/rlvr_collect_*.out | head -1
```

`run_all.sh` 先在登录节点检查环境和冻结配置，然后提交一条“采集链”：

- 每一节是一个 29 分钟的 GPU 作业（`04_collect.sh`），带 `--comment="preemption=yes;requeue=true"`。这样作业也能排进 Torch 的可抢占分区，可用的 GPU 多、排队短；Torch 不会在作业运行的前 30 分钟内抢占或取消它，所以 29 分钟的作业实际上不会被打断。
- 每节生成到第 22 分钟就不再开新的一批（一批 256 条，约 2–3 分钟），干净退出，然后自己提交下一节，从断点继续。全部生成完后，最后一节自动提交一个只用 CPU 的作业（`05_analysis.sh`）：判分 → reference 分析 → 回放和对照 → 图和报告。
- GPU 作业里只做生成：Torch 会自动取消 GPU 利用率低的作业（H200 低于 60%、L40S 低于 50%）。
- 达到物理预算上限时，自动改做 partial（描述性）分析；某一节毫无进展或出错时，链条停下并在日志里说明，修好后再运行一次 `run_all.sh` 就从断点继续。
- 全部正式生成必须用同一种 GPU：第一次运行时选的型号记在 `artifacts/collection_gpu_type.txt`，之后换型号会被拒绝（`FORCE_GPU_CHANGE=1` 可以强制）。
- 作业被强行杀掉时，正在生成的那一批没写进记录；它的成本按上限（请求数 × `max_new_tokens`）记入账本，保证预算上限仍然成立。
- 卡死守卫：每段在第 28 分钟一定结束（`timeout`）。每段每分钟记一次 GPU 利用率和显存到 `logs/gpu_util_<作业号>.csv`，结束时在日志里打印平均利用率和峰值显存。
- vLLM、Triton、TorchInductor、XDG 缓存都放在 `$SCRATCH` 下（`scripts/env.sh`），避免 home 的文件数配额被撑爆。

单独重跑某个分析阶段：`sbatch scripts/06_score.sh`、`07_analyze_reference.sh`、`08_replay.sh`、`09_report.sh`（都只用 CPU；实验 2 在前面加 `EXP=deepscaler`）。

正式数据跑完之后补做失败原因分析：`sbatch scripts/10_failure_modes.sh`（只用 CPU，约几分钟）。结果在 `artifacts/failure_modes.md`、`artifacts/failure_examples.md`，并写进报告第 4c 节。新的完整流程（`05_analysis.sh`）已经包含这一步。

冻结这一步刻意保留为人工步骤：规范要求先抽查输出、确认 verifier 和截断规则，再冻结。

### 实验 2：DeepScaleR 模型对

实验 1 的 base（Qwen3-4B-Base）几乎全错，“提升”约等于 RLVR 自己的正确率。实验 2 换一对 base 本身能做对一部分题的模型，其余设计不变：

- base：`deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B`；RLVR：`agentica-org/DeepScaleR-1.5B-Preview`（在上面这个 base 上做 GRPO，模型卡写明 base_model，preflight 会核对）。
- 与实验 1 完全相同：task、master seed 和各题池的 seed block，所以正式 audit / reference 题目一模一样，两对模型可以逐题配对比较；题池大小、深度、回放与对照设计、估计方法。
- 预先改动的四处（理由写在 `configs/deepscaler_countdown.yaml` 开头）：
  - 输入用 DeepSeek-R1 的对话格式（`deepseek_r1_shared_bos`：开头写明 BOS，以 `<think>\n` 结尾），答案写在 `\boxed{}` 里，这是两个模型训练时用的格式。实验 1 有约 30% 解出来的答案因为最后一行格式不对被判错。
  - 这串文本按原样编码（`prompt.add_special_tokens: false`），再把 token id 交给 vLLM。原因：preflight 查到 base 仓库的 tokenizer 不自动加 BOS，DeepScaleR 的会加，让它们各自加就会给两个模型不同的输入。
  - 解码用 temperature 0.6、top_p 0.95，即 DeepSeek 对 R1 系列的建议设置，也是 DeepScaleR 评测时用的设置。
  - 推理链很长：pilot 用 16384 个新 token，冻结时根据 pilot 测得的长度选上限。
  - verifier 用 `countdown-boxed-v5`：读最后的 `\boxed{}`，`\frac{A}{B}` 当作除法，允许开头写“目标 =”；框里只有目标数字时（如 `\boxed{39}`，数学题里框结果的习惯），改读 `</think>` 之后答案部分里最后一个用对了全部数字的完整式子，照常判对错。这一条是看了 pilot 才加的：第 1、2 轮 RLVR 的“数字用错”分别有 84%、100% 是只框了目标数。
- 所有文件分开：冻结配置是 `configs/frozen_deepscaler.yaml`，数据和报告在 `artifacts_deepscaler/`，实验 1 的文件不会被碰到。
- 每个脚本前面加 `EXP=deepscaler`，sbatch 会把它带进作业和后续的采集链：

```bash
EXP=deepscaler sbatch scripts/01_preflight.sh                     # CPU：核对模型、lineage、两个 tokenizer（停止符、BOS、同一输入的 token）
EXP=deepscaler sbatch --constraint=h200 scripts/02_pilot.sh       # GPU 不到 29 分钟：24 题 × 8 次 × 2 个模型
EXP=deepscaler bash scripts/11_compare_verifiers.sh               # 登录节点，几秒：各 verifier 版本在 pilot 上的结果
EXP=deepscaler bash scripts/12_pilot_diagnose.sh                  # 登录节点，几秒：截断、框里写了什么、别处是否写过正确式子
EXP=deepscaler PILOT_ROUND=2 PILOT_MAX_NEW_TOKENS=32768 sbatch --constraint=h200 scripts/02_pilot.sh   # 截断多时：新题上试更大的上限
# 阅读 artifacts_deepscaler/pilot/pilot_review.md 和 pilot_summary.json（截断率、长度分位数）
EXP=deepscaler MAX_NEW_TOKENS=32768 bash scripts/03_freeze.sh     # 上限必须是 pilot 试过的：4096 / 8192 / 16384 / 32768
EXP=deepscaler LANES=4 bash scripts/run_all.sh h200               # 4 张 GPU 并行采集 → 自动分析、报告
EXP=deepscaler bash scripts/13_status.sh                          # 随时看进度、作业、已用预算
```

输出更长，每节采集链在第 18 分钟就不再开新的一批（实验 1 是第 22 分钟），硬上限仍是 28 分钟。

**4 卡并行（`LANES=4`）**：4 条采集链同时跑，各占一张 GPU，各负责一个“题池 × 模型”（audit-base、audit-rlvr、reference-base、reference-rlvr）。每条链只写自己的生成文件和自己的预算账本 `physical_costs_<lane>.json`，预算上限按 4 本账加起来算（别的链正在跑的那一批按最坏情况计入）。manifest 的写入加了锁。最后跑完的那条链提交分析作业，用 mkdir 锁保证只提交一次。总 GPU 小时数和单卡相同，墙钟时间约为四分之一。不加 `LANES=4` 就是原来的单卡单链。

各阶段对应的 CLI：

```bash
python -m rlvr_audit preflight --config configs/countdown_default.yaml
python -m rlvr_audit pilot --config configs/countdown_default.yaml [--round 2 --max-new-tokens 8192]
python -m rlvr_audit freeze --config configs/countdown_default.yaml --max-new-tokens 4096 --reviewed
python -m rlvr_audit collect --config configs/frozen.yaml --pool audit --resume
python -m rlvr_audit collect --config configs/frozen.yaml --pool reference --resume
python -m rlvr_audit score --config configs/frozen.yaml
python -m rlvr_audit analyze-reference --config configs/frozen.yaml
python -m rlvr_audit replay --config configs/frozen.yaml
python -m rlvr_audit report --config configs/frozen.yaml
```

退出码：0 正常；2 配置/冻结/数据完整性错误；3 达到物理预算上限（进度已保存，采集链会自动转入标记为 partial 的描述性分析）；4 本作业的时间用完、还有剩余工作（采集链会提交下一节）。

Torch 上作业怎么写、资源怎么配、踩过哪些坑，整理在 [docs/TORCH_HPC_PLAYBOOK.md](docs/TORCH_HPC_PLAYBOOK.md)，以后的项目可以直接照用。

## 3. 阶段与纪律

| 阶段 | 做什么 | 强制检查 |
|---|---|---|
| preflight | GPU、依赖、Hub 可达性、模型 SHA、lineage（model card `base_model` 与 README 关键词）、tokenizer 文件 blob 是否一致、生成器版本与源码 hash、题目种子区间、预算、各预算下各设计的可行性、β 表、tail 区间分辨极限 | 不做任何推理 |
| pilot | 24 题 × 8 次 × 2 模型；输出准确率、截断率、失败原因、长度分位数、吞吐、`max_new_tokens` 建议，写 `pilot_review.md` | 计入物理预算；最多一次题型难度调整（第 3 轮）；额外轮次使用新题 |
| freeze | 写 `configs/frozen.yaml`（钉死模型/tokenizer SHA、stop token id、`max_new_tokens`、verifier 版本、生成器信息、预算投影）和 `artifacts/manifest.json`；此时才生成正式 audit/reference 题目 | 需要 `--reviewed`；pilot 投影超上限时需要 `--acknowledge-budget-risk`；不覆盖已有冻结文件 |
| collect | 逐模型生成；原始输出先落盘（追加写 + fsync）再记账；按相同 request_id 和 seed 重试；失败记为缺失；`--deadline-epoch` 到点后不再开新批（退出码 4） | 校验 freeze hash、题目文件 hash、引擎版本一致；每块请求按最坏情况（全部写满 `max_new_tokens`）预留 token，中途被杀的那批按上限记账，因此上限不会被突破 |
| score | 版本化 verifier 判分，写 `scores_<version>.parquet` 与 `scores.parquet` | 不修改原始记录；失败请求的 `correct` 为空，从不记为答错 |
| analyze-reference | reference 池全部生成：μ̂、naive、噪声修正、Ŵ_count、Ŵ_pair、题目级 bootstrap 区间、Hoeffding 区间；另给 audit 全库描述值；按“3 个数 / 4 个数”把 W 拆成组间与组内两部分（`decomposition.py`） | 标注 approximate；不把参考点估计当真值 |
| replay | 200 次受限访问回放（uniform n=4/8/16/32、multidepth 32/8/4 及其 tail 区间）+ 两个 same-checkpoint 控制 | 设计一次性提交 record_id 与深度后才拿到结果；同一回放内题目与生成记录不复用；reference 池不可访问 |
| failure-modes | 每个模型的失败原因占比（截断 / 格式 / 违规 / 值错）、每种结果对题目的依赖程度（ICC）、失败输出里是否在别处写过正确式子、按“数字个数 × 生成器参考解用到的运算”拆分 W（`failure_modes.py`） | 只读判分结果和原始输出，不做推理 |
| report | 四组图 + `report.md` | mock 数据或 partial 运行会在图和报告上加水印 |

## 4. 估计对象（与代码对应）

- `estimators.w_count`：Ŵ_count = 样本方差(d_i) − mean(v̂_i)，v̂_i = q̂(1−q̂)/(n_R−1) + p̂(1−p̂)/(n_B−1)。population W 的无偏估计，允许各题深度不同，结果不截断。
- `estimators.w_fixed_panel`：固定题表版本（分母 m，修正 (1−1/m)·mean v̂），字段名全部以 `fixed_panel_` 开头。
- `decomposition.decompose_w`：全方差公式 W = Σ_g π_g W_g（组内）+ Σ_g π_g(μ_g − μ)²（组间）。组间项减去 Σ_g π_g(1 − π_g) s²_g/m_g，去掉组均值抽样误差带来的正偏差，在组大小给定时无偏（测试里用精确枚举验证）；区间为题目层面的 bootstrap。
- `failure_modes.question_dependence`：某种结果（如“截断”）在第 i 题上的发生率 r_i；单次 rollout 的指示变量方差为 E[r](1−E[r])，其中由题目解释的部分为 τ² = Var(r_i)，ICC = τ²/(E[r](1−E[r]))。τ² 用 样本方差(r̂_i) − mean(r̂_i(1−r̂_i)/(n_i−1)) 无偏估计（测试里用精确枚举验证），分母用 r̄(1−r̄) + 样本方差(r̂_i)/m 无偏估计；ICC 取两者之比，区间为题目层面的 bootstrap。
- `estimators.pair_products`：U = A·B/2，A、B 为两个不重叠 rollout 半区上的对比估计。一个 pair 的成本是 4n 次生成。
- `tail_bounds.tail_interval`：每个 scale 用 Clopper–Pearson（α/J），β_j(h)=min(1, 2exp(−n_j h²/2))，构造单调包络并逐段精确积分；只返回区间，不返回点估计。
- 测试里用精确有理数枚举验证 E[Ŵ_count]=W 与 E[U]=W。

## 5. 实现中的固定选择（冻结前可改，冻结后不可改）

- 输入格式 `chatml_shared`：由本项目代码拼出同一个 ChatML 字符串（`<|im_start|>user … <|im_end|>\n<|im_start|>assistant\n`），两模型收到逐字节相同的输入；两侧 tokenizer 自带的 chat template 都不使用。可改为 `plain`。
- 停止规则：`<|im_end|>`、`<|endoftext|>`、`<|im_start|>` 按各自 tokenizer 解析成 id，要求两侧 id 相同、且各自 EOS 在集合内；另有停止串 `\nUse each of the following numbers`（模型开始自编新题时停止，pilot 第 1 轮里 base 有 78/192 次这样跑到长度上限；输出开头原样抄题时不触发）。vLLM 用 `generation_config="vllm"`，Transformers 用全新的 `GenerationConfig`，两种后端都忽略模型仓库里的默认采样参数。`top_k=-1` 在 vLLM 中换成当前版本的“关闭”取值，在 Transformers 中换成 0。
- Verifier（`verifier.version` 选择，代码里四个版本都保留，同一批原始输出可以用任一版本重判）：
  - `countdown-strict-v1`：最后一个非空行必须原样是 `FINAL: 表达式`。
  - `countdown-strict-v2`：去掉这一行的展示性包装再判：Markdown 加粗/代码标记（`**FINAL:**`、反引号）、包住整个表达式的 `$…$`、`\(…\)`、`\[…\]`、`\boxed{…}`，`\times`/`\cdot`/`\div`/`\left`/`\right`，末尾句号，末尾的 `= 整数`（写出的数必须等于 target）。
  - `countdown-strict-v3`（默认，推荐）：v2 再加两条：数学定界符可以不成对；完整表达式后面跟一个不含数字和 `+ - * / ( ) =` 的词时忽略这个词（`top_p=1.0` 采样偶尔在行尾多抽一个随机词，如 `FINAL: 62 - 22 + 34 rubble`、`22振`；紧贴式子的尾巴必须以非 ASCII 字符开头，所以 `3j` 仍判非法）。
  - `countdown-boxed-v3`：strict-v3 再加：最后一行没有 `FINAL` 时，接受结尾处（最后一行或结尾的 `\[ … \]` 块）的 `\boxed{表达式}`。这偏离了规范“最后一行必须是 FINAL”的要求，作为冻结前的备选。
  - 所有版本：表达式本身只接受整数、括号和二元 + − × ÷，不接受一元负号、浮点、`1_000`/十六进制；截断一律判错。v2、v3 都是看了 pilot 输出后、在任何正式数据之前定的，两个模型完全相同，报告里要写明。冻结前用 `python -m rlvr_audit compare-verifiers --config configs/countdown_default.yaml --pool pilot_r3` 并排比较各版本在 pilot 上的结果（只读文件，不推理）。
- 题目难度：3–4 个数（1–100），target 1–100。这是规范允许的唯一一次难度调整；pilot 第 1 轮用 4–6 个数、target 1–1000 时，按 v2 判分 base 2/192、RLVR 29/192，6 个数两个模型都接近 0。
- 生成器：reasoning-gym 0.1.25 的 Countdown，题目 `idx` 的种子是 `dataset_seed + idx`。每个池占一个宽 10⁶ 的种子块（pilot 1，pilot_r2 2，pilot_r3 3，audit 10，reference 20），preflight 检查区间不重叠。约 2.3%–2.4% 的生成器参考解以一元负号开头（sympy 打印方式）；代码把它们精确改写为不含一元负号的等价式，并用严格 verifier 复核每一题都可解。
- 请求 seed：`sha256(master_seed | pool | record_id | model_revision | rollout_index)`，与 Python 进程无关。

## 6. 产物

```text
artifacts/
  preflight/preflight.{json,md}
  pilot/{pilot_summary.json, pilot_review.md, pilot_log.json, model_specs.json}
  manifest.json            # 冻结 hash、模型 SHA、生成器、decode、题目文件 hash、每次 collect 的引擎指纹与实际 engine 参数
  questions.jsonl, questions/<pool>.jsonl
  generations/<pool>/<role>.jsonl   # 原始输出，追加写
  scores.parquet, scores_<verifier_version>.parquet
  physical_costs.json      # 物理调用、失败尝试、输出 token、墙钟时间；按 run 分账
  reference_summary.json
  replay_results.parquet, control_results.parquet, replay_consumption.parquet
  figures/fig{1..5}_*.{png,pdf}
  report.md
```

## 7. 测试

```bash
python -m pytest -q        # 141 个测试，约 15 秒
```

覆盖 verifier 边界与注入、估计器手算表与精确枚举、预算与隔离、tail bound 边界与积分因子、resume 不重复生成/计分、失败请求不算答错、控制组两臂不共享生成记录。`tests/test_pipeline_smoke.py` 用仅限测试的 mock 后端在临时目录里把全部 CLI 阶段跑一遍；mock 需要环境变量 `RLVR_AUDIT_ALLOW_MOCK=1`，其输出带 `backend: mock` 标记，报告会打上醒目水印。
