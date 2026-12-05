# 交付状态（2026-12-05 更新：两个实验都已完成）

## 进展

- 集群（NYU Torch，NVIDIA L40S）上环境已装好：torch 2.14+cu130，vLLM 0.34.0，测试全部通过。
- pilot 第 1 轮（4–6 个数，target 1–1000，verifier v1）：base 1/192、RLVR 0/192。原因有三：RLVR 把答案写成 `**FINAL:**`，被严格的 v1 判为缺失；base 常把题目抄一遍再自编新题、跑到长度上限；题目对两个模型都偏难。
- 据此在冻结前做了三处改动（两模型完全相同）：verifier v2、停止串、难度降到 3–4 个数 / target ≤ 100。
- pilot 第 3 轮（3–4 个数，target ≤ 100，verifier v2）：RLVR 72/192（37.5%；3 个数 45%，4 个数 28%），base 1/192；截断 RLVR 4.2%、base 15.6%（base 的截断输出里没有一条写过正确答案）；平均输出 RLVR 1,453、base 758 token，预算够用。
- RLVR 剩下的失败里有 56 条在别处写过正确式子，两类原因：行尾多一个随机词（`top_p=1.0` 采样所致），以及用 `\boxed{}` 代替 `FINAL:`。据此加了 `countdown-strict-v3`（默认）和备选 `countdown-boxed-v3`，冻结前用 `compare-verifiers` 比较后选定。
- `compare-verifiers` 结果：RLVR 在 strict-v3 下 49.0%（3 个数 59.6%，4 个数 36.4%），boxed-v3 下 56.2%；base 0.5%。差距未到 10 个百分点，保留 strict-v3。
- 提交方式改为 Torch 上的“采集链”：29 分钟、可进可抢占分区的 GPU 作业接力生成，完成后自动提交 CPU 分析作业（见 README 第 2 节）。用假的 `sbatch` 在本地完整测过链条：多节接力、断点续跑、换 GPU 型号的保护、完成后的分析。
- 参照 empire-ai benchmark 补了卡死守卫（`timeout`，第 28 分钟硬停止）、GPU 利用率采样、缓存全部移到 scratch；经验整理成 `docs/TORCH_HPC_PLAYBOOK.md`。
- 正式运行完成（H200，full pools，4,109 万输出 token，生成约 1.3 GPU 小时）：mean gain 0.42，W_count 0.033 [0.024, 0.041]（approximate_substantial），每题采 8 次在各预算下最稳，多深度不如 n=8，tail 区间与 Hoeffding 区间全部 unresolved，同模型对照修正后 W ≈ 0。
- 报告修复：第 8 节对照表按 bank 去重，RLVR 对照的回放行不再丢失。新增第 4b 节与图 5：按数字个数分解 W。
- 分解结果：reference 池中题目大小（3 / 4 个数）解释 W 的 38% [26%, 50%]，audit 池 35%；4 个数的题组内差异约为 3 个数的 4 倍。
- 新增 `failure-modes`（`scripts/10_failure_modes.sh`，只用 CPU）：失败原因占比、各结果的 ICC、失败输出里别处是否写过正确式子、按生成器参考解的运算类型拆分 W。
- 失败原因结果：RLVR 失败以格式为主（约 37% 的采样），且不挑题（ICC ≈ 0）；3 个数的题里一半以上失败输出写过正确式子。“先解出来、再写对格式”的两步模型（格式这一关约 70%，各题相同）几乎完全解释了严格判分下的 ICC。按参考解的运算类型拆分只多解释几个百分点。
- 实验 2（DeepSeek-R1-Distill-Qwen-1.5B 对 DeepScaleR-1.5B-Preview）的代码已就绪：`configs/deepscaler_countdown.yaml`、`EXP=deepscaler` 开关、DeepSeek 输入格式、`countdown-boxed-v4`、preflight 的 tokenizer 核对。preflight 已在 Torch 上跑过：lineage 核对通过（模型卡 base_model 与 README 关键词都对上）；查出 base 的 tokenizer 不自动加 BOS、DeepScaleR 的会加，于是改为在输入文本里写明 BOS、按原样编码后把 token id 交给 vLLM。重跑 preflight 全部通过（两个模型输入 token 完全一致）。
- 实验 2 pilot 第 1 轮（上限 16384）：base 正确率 41%（3 个数 63%、4 个数 25%），RLVR 49%（78%、29%）；截断率 base 46%、RLVR 33%，平均输出 10.7k / 7.9k token；在没截断的输出里两者正确率都约 74%。
- 第 2 轮 pilot（上限 32768，8 道新题）：截断率 base 30%、RLVR 3%；在上限内写完的输出里正确率 base 91%、RLVR 89%。base 被截断的输出 42% 之前已经写过正确式子。诊断：RLVR 的“数字用错”几乎都是 `\boxed{目标数}`。决定：上限 32768，判分 `countdown-boxed-v5`。
- 为此新增：候选上限 32768（第 2 轮 pilot 在新题上测）、token 上限提到 7 亿、`pilot-diagnose`（`scripts/12_pilot_diagnose.sh`）、4 卡并行采集（`LANES=4`）、`collect-status` 与 `scripts/13_status.sh`。

# 最初交付时的状态：implementation-only

## 未运行的部分与原因

真实 LLM 推理一次也没有运行，因此本项目目前没有任何真实实验结果。开发环境的情况：

- 没有 GPU，也没有安装 vLLM / torch；
- 网络代理拒绝访问 huggingface.co，因此无法下载权重，也无法核对两个模型仓库的 commit SHA、model card lineage 和 tokenizer 文件；
- 用户本机的 Linux 工作区因磁盘剩余空间不足无法启动（需要最多 17 GB），代码是在云端工作区写好后复制到本文件夹的。

规范第 2.1 节要求运行前重新核对 `Thinking-Space/Qwen3-4B-Base-GRPO` 的 lineage 并记录 SHA。这一步由 `preflight` 在有网络的机器上自动完成，结果写进 `artifacts/preflight/preflight.md`。

## 已通过的检查

- 76 个单元测试 / 端到端测试全部通过（现为 172 个）（Python 3.13，numpy 2.5，pandas 3.0，scipy 1.18，reasoning-gym 0.1.25）。
- 用两个不同种子各生成 20,000 道 Countdown 题：每一道的生成器参考解都能在严格语法下复核为正确（2.3%–2.4% 需要把一元负号精确改写掉）。
- 估计器无偏性：Ŵ_count（含各题深度不同的情形）与配对乘积 U 的期望，用精确有理数枚举逐项等于 W。
- mock 后端下完整跑通两遍 `scripts/run_all.sh`（第一遍停在人工冻结点，第二遍到图和报告），并在默认规模（33,152 条记录）下跑通 replay：20 次回放约 6 秒，200 次预计约 1 分钟。

## preflight 在拿到任何数据之前已经确定的事实

这些结论只依赖配置，与模型输出无关（详见 `python -m rlvr_audit preflight` 的输出）：

1. **tail-based 区间在默认设计下无法给出任何 certified 标签。** 深度 [32, 8, 4] 配阈值 [0.10, 0.20, 0.40] 时，β_j(h) 只有在 h ≥ 0.32（n=32）或 h ≥ 0.64（n=8、4）时才小于 1，此时所有 a_j − h 都小于 0，下包络恒为 0，所以 W_L 恒为 0，`certified_substantial` 不可达；即使 pair 数无穷，W_U 最小也只能到 0.162，远高于 ε²/4 = 0.0025，`certified_small` 同样不可达。ε 取 0.05、0.15、0.20 时结论相同。按规范第 8 节，这一点在此记录，不为它追加算力。
2. **Hoeffding 配对区间同样过宽。** 预算 2048 时半宽最小为 0.48（uniform n=4，128 对），而两个阈值之间只差 0.0075。
3. **multidepth 在 B=256 不可行**（n=32 那一层 M_j=0），B ≥ 512 可行；B=512/1024/2048 时分别有 64/112/64 次生成未使用。
4. **输出 token 上限可能先于生成次数上限触发。** 50,000,000 token ÷ 33,152 次计划生成 ≈ 每次平均 1,508 个输出 token。若 pilot 测得的平均长度更长，`freeze` 会拒绝冻结，除非加 `--acknowledge-budget-risk`（届时只能做 partial 描述性分析）或改用更小的 `max_new_tokens`。

因此第一版真实实验的有效产出主要是：W 的点估计与近似（bootstrap）区间、噪声修正的大小、不同深度安排下估计的离散程度对比，以及 same-checkpoint 控制。

## 需要的资源

- 1 张 ≥ 24 GB 显存的 NVIDIA GPU（A100/H100/L40S/A6000 均可），CUDA 与 vLLM 兼容；
- 约 20 GB 磁盘放两个模型的权重，另需约 200–500 MB 放原始输出；
- 能访问 huggingface.co（或预先把两个模型下载到 `HF_HOME`）；
- 生成耗时取决于输出长度：按平均 1,200 token、vLLM 约 2,000 token/s 估算约 5–6 GPU 小时，以 pilot 实测为准。

## 下一条执行命令

在集群上、项目根目录里（README 第 1 节先设置好 `SBATCH_ACCOUNT`）：

```bash
sbatch scripts/00_setup_env.sh   # 建环境，在计算节点上跑
sbatch scripts/run_all.sh        # 环境建好后
```
- 实验 2 正式采集完成（4 线并行，实际同时只能用 2 张 H200，3.84 亿 token，12.9 GPU 小时；有一批 256 条因硬停止中断，按最坏情况记账后重跑）。结果：base 59%、RLVR 79%，平均提升 0.209，W = 0.0175 [0.0108, 0.0250]；题目大小几乎不解释差异；约七成提升来自“写完并交出答案”；最优采样深度 n* ≈ σ²/W ≈ 16，与回放一致。汇总见 `docs/HANDOFF.md`。
- 收尾：清理未用的 import；新增 `handoff` 命令和 `scripts/14_handoff.sh`（代码取 git HEAD，加上两个实验的结果，原始输出只列清单和 sha256）；更新 README、操作手册。测试 172 个全部通过。
