# NYU Torch 上跑 GPU 作业的手册

来源有三处：
- **587-Final**（rlvr-audit）项目在 Torch 上实际踩过的坑；
- **empire-ai benchmark**（`hpc-benchmark/`）的作业写法，它的 H200 作业排队都很短；
- **NYU HPC 官方文档**（链接在第 8 节）。

标注约定：「文档」= 官方文档写明的规则；「实测」= 我们在 Torch 上遇到过的；「估算」= 推算出来的数，用之前请先核对。

---

## 0. 一页速查

```bash
# 一次性设置
my_slurm_accounts                                              # 例：torch_pr_651_general
echo 'export SBATCH_ACCOUNT=torch_pr_651_general' >> ~/.bashrc && source ~/.bashrc
myquota                                                        # home / scratch 的空间和文件数

# 提交
sbatch --constraint=h200 job.sh                                # 或 l40s；也可写 'h200|l40s'
squeue -u $USER                                                # PD 排队，R 运行
sacct -u $USER -S today --format=JobID,JobName%20,State,ExitCode,Elapsed,NodeList
tail -f $(ls -t logs/*.out | head -1)                          # 最新日志
scancel <jobid>

# 运行中的作业：看 GPU
srun --jobid=<jobid> --overlap nvidia-smi
```

提交前的清单：
- [ ] 账户：`echo $SBATCH_ACCOUNT` 的输出是真实账户名，不是占位符。
- [ ] 当前目录：`pwd` 在项目根目录。作业内用 `SLURM_SUBMIT_DIR` 定位项目。
- [ ] 日志目录：`logs/` 已经存在，Slurm 不会自己建。
- [ ] 代码：集群上 `git pull` 显示拉到了新提交（`Already up to date` 说明你还没 push）。
- [ ] 环境：在登录节点上 `import` 一遍关键包，免得排队排完才发现缺包。
- [ ] GPU 作业：只做 GPU 的活，29 分钟以内，带 `preemption=yes`。
- [ ] 卡型：一个实验只用一种 GPU。
- [ ] 并行：同一份工作拆成几条互不写同一个文件的线；最后跑完的那条线负责提交下游作业，用锁保证只提交一次。

---

## 1. Torch 的规则（文档）

| 项目 | 规则 | 对我们意味着什么 |
|---|---|---|
| 账户 | 每个作业都要 `--account`；`my_slurm_accounts` 列出可用账户 | 写进 `SBATCH_ACCOUNT`，所有 `sbatch` 自动带上 |
| GPU | 29 张 H200，68 张 L40S；用 `--gres=gpu:N --constraint='h200'` 选型号，`'h200\|l40s'` 表示任选其一；不要手动指定分区（可抢占分区除外） | 型号在提交时传，不写死在脚本里 |
| GPU 配额 | 每人同一时刻最多占用 24 张 GPU（只对运行时间 < 48 小时的作业） | `--time` 不要正好写 48:00:00 |
| 可抢占 | 加 `#SBATCH --comment="preemption=yes;requeue=true"`，作业可以同时排普通分区和可抢占分区；运行满 30 分钟后才可能被抢占，前 30 分钟不会被取消 | **29 分钟作业 + preemption=yes**：可用的 GPU 多、排队短，又不会被打断 |
| 只用可抢占分区 | `--comment="preemption=yes;preemption_partitions_only=yes;requeue=true"`，资源上限可能更宽 | 一次要很多卡时考虑 |
| 低利用率取消 | GPU 利用率过低的作业会被自动取消，「执行会非常严格」。取消线：H200 60%、L40S 50%、H100 60%、A100 50%（警告线高 15–20 个点）。文档没写怎么计算、按什么时间窗 | GPU 作业里不要有长时间的 CPU 步骤、`sleep`、等待 |
| 存储 | home 50 GB / 3 万个文件；scratch 5 TB / 500 万个文件（`myquota` 可查） | 环境、模型、各种缓存都放 scratch |
| 登录节点 | 大型安装会被杀（实测：`pip install vllm` 被 Killed，SSH 也断了） | 安装在作业里做；登录节点只做几秒钟的轻活 |

H200 和 L40S 怎么选：
- 文档说 H200 目前超额预订；但 benchmark 的 9 卡 H200 作业排队很短（实测），关键在 29 分钟加 `preemption=yes`。
- 推理受显存带宽限制，H200 通常快好几倍（估算）。
- **同一个实验从头到尾只用一种卡**：不同卡的数值有细微差别，中途换卡会把两种卡的数据混在一起。

---

## 2. 环境（一次性，作为作业来装）

照抄 `scripts/00_setup_env.sh` 和 `scripts/env.sh` 的做法。

1. **在作业里装，不在登录节点装。** `sbatch scripts/00_setup_env.sh`。作业申请 1 张 GPU，最后顺便检查驱动是否支持这版 torch（`torch.cuda.is_available()`）。
2. **用 uv 装的 Python，不用系统 Python。** 系统 `python3` 常常缺 `Python.h`。缺了它，凡是要编译 C 扩展的包都装不上（实测：`pycosat`），vLLM/Triton 运行时现场编译 kernel 也会失败。uv 下载的 CPython 自带头文件：
   ```bash
   python3 -m venv $SCRATCH/uv-bootstrap && $SCRATCH/uv-bootstrap/bin/pip install uv
   UV=$SCRATCH/uv-bootstrap/bin/uv
   UV_PYTHON_INSTALL_DIR=$SCRATCH/uv_python $UV python install 3.12
   $UV venv --clear --python 3.12 --python-preference only-managed $SCRATCH/<project>-venv
   source $SCRATCH/<project>-venv/bin/activate && $UV pip install -e ".[...]"
   ```
3. **所有缓存都指到 scratch。** 不然会写进 home，撑爆 3 万个文件的配额：
   ```bash
   export HF_HOME=$SCRATCH/hf_cache  PIP_CACHE_DIR=$SCRATCH/pip_cache  UV_CACHE_DIR=$SCRATCH/uv_cache
   export XDG_CACHE_HOME=$SCRATCH/xdg_cache  VLLM_CACHE_ROOT=$SCRATCH/vllm_cache
   export TRITON_CACHE_DIR=$SCRATCH/triton_cache  TORCHINDUCTOR_CACHE_DIR=$SCRATCH/inductor_cache
   export TMPDIR=$SCRATCH/tmp      # 只在安装时设；pip 解压几 GB 的 wheel
   ```
   不想留 pip 缓存时用 `pip install --no-cache-dir`（benchmark 的做法）。
4. **装完立即核对**：`nvidia-smi` 表头的 `CUDA Version` 要 ≥ `torch.version.cuda`，否则 `cuda available: False`。实测：torch 2.14 用 cu130，L40S 节点驱动支持。
5. **登录节点上的冒烟测试**：用 CPU 和极小的配置把整条流程跑一遍（benchmark 的 `smoke_test.sh`；我们这里是 mock 后端的 `pytest`），通过了再提交 GPU 作业。

---

## 3. 作业设计原则

### 3.1 短作业，加可抢占
- `#SBATCH --time=00:29:00` 加 `#SBATCH --comment="preemption=yes;requeue=true"`。
- 工作量大于 29 分钟时，切成能续跑的单元，用多段作业接力（3.4）。

### 3.2 每个工作单元都能续跑
- 结果**追加写**（JSONL），一个单元一行，写完立刻 `flush` 加 `fsync`。
- 开跑前先读已有结果，**跳过已完成的单元**（benchmark 的 `--skip-done`；我们按 `request_id` 判断）。重交同一条命令就等于续跑。
- 失败记为“缺失”，不能当成“错误结果”。
- 结果里记下 GPU 型号、节点、作业号、`SLURM_RESTART_COUNT`。

### 3.3 三道时间闸
| 闸 | benchmark | 587-Final | 作用 |
|---|---|---|---|
| 停止开新工作 | 第 25 分钟 | 第 22 分钟（一批生成约 2–3 分钟） | 留出时间干净收尾 |
| 硬停止 | 第 28 分钟 | 第 28 分钟 | 不让作业撞上 29 分钟的墙 |
| 单个单元卡死守卫 | `timeout --signal=TERM --kill-after=20 <剩余秒数> cmd` | 同左，套在每次 `collect` 外面 | GPU 卡死不干活会触发低利用率取消 |

被 `timeout` 杀掉的单元没有写出结果。如果有成本上限，开始之前先在账本里登记“进行中”；下次启动发现残留，就按上限记账（587-Final 的 `CostLedger.begin_chunk`）。

### 3.4 多段怎么串
| 方式 | 适合 | 写法 |
|---|---|---|
| 互相独立的多个作业 | 单元之间不共享状态（benchmark：5 个单卡扫描加 1 个 4 卡作业同时提交） | 一个 `submit_all.sh` 里循环 `sbatch --parsable` |
| 自我接力的链 | 共享状态（同一本账、同一个结果文件），必须顺序跑（587-Final） | 每段结束时：还有活就 `sbatch` 自己，做完就提交下一阶段 |
| 依赖 | 阶段之间固定的先后顺序 | `sbatch --dependency=afterok:<jobid> next.sh` |

在作业里再 `sbatch` 时，要清掉当前作业的 `SLURM_*` 变量，不然会漏进新作业：
```bash
submit_clean() { ( for v in $(compgen -e | grep '^SLURM_' || true); do unset "$v"; done; sbatch --parsable "$@" ); }
```
链上还要有两道保险：段数上限（例如 40 段）；某段一点进展都没有就停链，不要无限重交。

### 3.5 GPU 作业只做 GPU 的活
- 判分、统计、回放、画图都放进单独的 CPU 作业（不申请 `--gres`），由最后一段 GPU 作业提交。
- GPU 作业里不要有 `sleep`、轮询，也不要等别的作业。
- 每次新起一个进程，加载模型、编译都会让 GPU 闲一会儿：尽量一个进程里连续干活，少换模型。
- 后台每分钟采样一次利用率，事后能看出离取消线有多远：
  ```bash
  nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,memory.total \
             --format=csv,noheader,nounits -l 60 > logs/gpu_util_${SLURM_JOB_ID}.csv &
  SAMPLER=$!; trap 'kill $SAMPLER 2>/dev/null || true' EXIT
  ```

### 3.6 账户、型号在提交时传
- 脚本里不写 `--account`、`--constraint`、`--partition`。账户来自 `SBATCH_ACCOUNT`，型号来自 `sbatch --constraint=...`。
- 作业开头检查：`[ -n "$SLURM_JOB_ACCOUNT" ] || exit 2`（benchmark）。
- 第一次运行时记下选的卡型，之后换卡要显式确认（587-Final：`artifacts/collection_gpu_type.txt`）。

### 3.7 日志
- `#SBATCH --output=logs/%x_%j.out` 和 `#SBATCH --open-mode=append`（作业被重排队后接着往同一个文件写）。
- `logs/` 要在提交前就存在：在仓库里放一个 `logs/.gitkeep`。
- 作业开头打印：日期、主机名、作业号、重启次数、`nvidia-smi`、Python/torch/CUDA 版本。

---

## 4. 资源怎么配

### 4.1 CPU 和内存（benchmark 的配法）
| GPU 数 | `--cpus-per-task` | `--mem` |
|---|---|---|
| 1 | 8 | 48G |
| 4 | 32 | 128G |
| 8（整节点） | 64 | 按比例 |
| 0（CPU 分析作业） | 4 | 16G |

一张卡配 8 个 CPU，数据加载、分词、vLLM 的调度都够用。

### 4.2 GPU 显存：先估算，再实测，爆显存也算数据
- **估算**（benchmark 的 `estimate_memory.py`）：数清楚峰值时有哪些张量还活着。注意 bf16 autocast 不一定省显存：softmax 的结果保留成 float32，还多存一份 bf16 副本。估算误差按 ±25% 看。
- **实测**：每个配置运行前 `torch.cuda.reset_peak_memory_stats()`，运行后记录 `max_memory_allocated` 和 `max_memory_reserved`，以及显卡总显存。
- **爆显存当数据**：batch 按 1、2、4、8、16 往上加，第一次爆显存就停，记成 `oom`，不记成 `error`；两档之间差得多时再补测中间值。
- **多卡**：先跑卡数最多的配置，让所有卡从一开始就忙着；用 `torchrun --standalone` 避免两个作业抢同一个端口。

### 4.3 vLLM 推理的显存（估算）
显存 ≈ 权重 + KV cache + 少量开销；vLLM 会按 `gpu_memory_utilization` 把剩下的显存都预留给 KV cache。

```text
每个 token 的 KV = 2 × 层数 × KV 头数 × 头维度 × 字节数
Qwen3-4B (36 层, 8 个 KV 头, 头维度 128, bf16):  2×36×8×128×2 ≈ 144 KiB / token
L40S 48 GB × 0.9 − 约 10 GB  ≈ 31 GB  →  约 21 万 token  →  平均每条 1.5k token 时约 140 条并发
H200 141 GB × 0.9 − 约 10 GB ≈ 117 GB →  约 79 万 token  →  约 500 条并发
```

- 启动日志里有一行 `Maximum concurrency for N tokens per request: X`，以它为准核对上面的估算。
- 在 H200 上，`max_num_seqs=256` 加每批 256 条，用不满 KV cache。下一个实验可以试 512（预计吞吐会高一些，没测过）。**这些引擎参数属于冻结配置**，正在跑的实验不要改。
- 4B 模型单卡就放得下，多卡只在“把生成拆成几份并行”时有用。并行的前提是各份不写同一个共享状态。

---

## 5. 监控和排错

| 想知道 | 命令 |
|---|---|
| 作业状态 | `squeue -u $USER`；看已经结束的：`sacct -u $USER -S today --format=JobID,JobName%20,State,ExitCode,Elapsed` |
| 为什么还在排队 | `squeue -u $USER -o "%.10i %.20j %.8T %.20R"`（看 REASON 一栏） |
| 有哪些卡型/特征 | `sinfo -o "%f" \| sort -u` |
| 作业的完整设置 | `scontrol show job <jobid>` |
| 运行中的 GPU | `srun --jobid=<jobid> --overlap nvidia-smi` |
| 磁盘配额 | `myquota` |
| 最新日志 | `tail -n 40 $(ls -t logs/*.out \| head -1)` |

---

## 6. 我们踩过的坑

| 症状 | 原因 | 解决 |
|---|---|---|
| `pip install` 打印 `Killed`，SSH 断开 | 登录节点限制资源 | 安装放进作业：`sbatch scripts/00_setup_env.sh` |
| `fatal error: Python.h: No such file or directory`（pycosat） | 系统 Python 没装开发头文件 | uv 装的 Python（第 2 节） |
| `Invalid account or account/partition combination` | `.bashrc` 里存的是占位符 `torch_pr_XXX_XXXXX` | `my_slurm_accounts` 查真名，替换掉那一行 |
| `sacct` 里没有作业，`logs/` 是空的 | 从来没提交成功（账户错，或者在别的目录提交） | 在项目根目录 `sbatch`，看它打印的是不是 `Submitted batch job N` |
| 没有日志文件，作业瞬间失败 | `--output=logs/...` 而 `logs/` 不存在 | 仓库里放 `logs/.gitkeep` |
| `--config: command not found` | 粘贴多行命令时 `\` 换行断了 | 写成一行 |
| `tail: option used in invalid context -- 3` | `tail -30` 后面跟了多个文件 | `tail -n 30 <file>` |
| 脚本一开头就无声退出 | `set -euo pipefail` 下，`cat 不存在的文件 \| wc -l` 返回失败 | 统计前先判断文件在不在，或者末尾加 `\|\| true` |
| 集群上 `git pull` 显示 `Already up to date`，跑的却是旧代码 | Windows 上没 push；或者文件没写进本地仓库 | 本地 `git status`/`git log`，集群上 `grep` 一个新改动确认 |
| 在作业里 `sbatch` 出现奇怪的错误 | 当前作业的 `SLURM_*` 变量漏进新作业 | `submit_clean`（3.4） |
| home 配额满了 | venv、HF、pip、vLLM/Triton 缓存写在 home | 第 2 节第 3 条 |
| 有被低利用率取消的风险 | GPU 作业里在跑 CPU 分析，或者在 `sleep` | 3.5 |
| 一半作业 `PENDING (QOSMaxGRESPerUser)` | QoS 限制每人同时占用的 GPU 数（实验 2 时我们看到 H200 同时只能跑 2 张） | 不用处理，有卡空出来就自动开始；按“最慢的那条线”估墙钟时间。查上限：`sacctmgr -nP show qos <QoS名> format=Name,MaxTRESPU` |
| 多条并行链写同一个账本或 manifest，记录丢失 | 多个进程同时“读—改—写”同一个文件 | 每条线写自己的文件，读的时候汇总；必须共用的文件用 `mkdir` 锁（在网络文件系统上也是原子操作） |
| 长输出的一批还没跑完，就被第 28 分钟的硬停止截断 | 32k token 的输出，一批要 5–7 分钟 | 按输出长度调整“第几分钟起不再开新的一批”（实验 2 用 18 分钟） |
| 两个模型的输入 token 差一个 | 两个仓库的 tokenizer 一个自动加 BOS、一个不加 | 把 BOS 写进输入文本、按原样编码；preflight 只加载 tokenizer、不加载权重，就能查出来 |
| `scp` 报 `REMOTE HOST IDENTIFICATION HAS CHANGED` | 登录入口换了机器，`known_hosts` 里还是旧密钥 | 删掉 `known_hosts` 里 `login.torch.hpc.nyu.edu` 的旧记录；重新连接时在已登录的终端里用 `ssh-keyscan` 核对指纹 |

---

## 7. 模板

### 7.1 `scripts/env.sh`（每个作业脚本都 `source` 它）
```bash
#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$PROJECT_ROOT/scripts/env.sh" ] || { echo "ERROR: submit from the project root" >&2; exit 2; }
cd "$PROJECT_ROOT"
STORE="${SCRATCH:-$PROJECT_ROOT}"
export VENV_DIR="${VENV_DIR:-$STORE/<project>-venv}"
export HF_HOME="$STORE/hf_cache" PIP_CACHE_DIR="$STORE/pip_cache" XDG_CACHE_HOME="$STORE/xdg_cache"
export VLLM_CACHE_ROOT="$STORE/vllm_cache" TRITON_CACHE_DIR="$STORE/triton_cache" TORCHINDUCTOR_CACHE_DIR="$STORE/inductor_cache"
mkdir -p "$HF_HOME" "$PIP_CACHE_DIR" "$XDG_CACHE_HOME" "$VLLM_CACHE_ROOT" "$TRITON_CACHE_DIR" "$TORCHINDUCTOR_CACHE_DIR" logs
[ -f "$VENV_DIR/bin/activate" ] && source "$VENV_DIR/bin/activate"
export PYTHONUNBUFFERED=1
```

### 7.2 GPU 作业：一段接力
```bash
#!/usr/bin/env bash
#SBATCH --job-name=<proj>_gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=00:29:00
#SBATCH --comment="preemption=yes;requeue=true"
#SBATCH --open-mode=append
#SBATCH --output=logs/%x_%j.out
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
source "$ROOT/scripts/env.sh"
[ -n "${SLURM_JOB_ACCOUNT:-}" ] || { echo "ERROR: no account" >&2; exit 2; }
START=$(date +%s); STOP_LAUNCH=$((START + 1320)); HARD_STOP=$((START + 1680))
LINK=${CHAIN_LINK:-1}; MAXLINKS=${CHAIN_MAX:-40}
echo "== $(date '+%F %T') link $LINK host $(hostname) job $SLURM_JOB_ID restart ${SLURM_RESTART_COUNT:-0}"
nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits \
    -l 60 > "logs/gpu_util_${SLURM_JOB_ID}.csv" 2>/dev/null & SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null || true' EXIT

BEFORE=$(<统计已完成单元数>)
LEFT=$(( HARD_STOP - $(date +%s) ))
set +e
timeout --signal=TERM --kill-after=30 "$LEFT" python -m <proj> run --stop-launch-epoch "$STOP_LAUNCH"
rc=$?            # 0 全部做完；4 时间到还有活；124/137 被硬停止
set -e
[ "$rc" -eq 124 ] || [ "$rc" -eq 137 ] && rc=4
AFTER=$(<统计已完成单元数>)

submit_clean() { ( for v in $(compgen -e | grep '^SLURM_' || true); do unset "$v"; done; sbatch --parsable "$@" ); }
case "$rc" in
  0) submit_clean scripts/<cpu_analysis>.sh ;;
  4) [ "$AFTER" -gt "$BEFORE" ] || { echo "no progress; chain stopped" >&2; exit 5; }
     [ "$LINK" -lt "$MAXLINKS" ] || { echo "chain limit" >&2; exit 4; }
     submit_clean --constraint="$GPU_TYPE" --export=ALL,CHAIN_LINK=$((LINK + 1)) "$0" ;;
  *) echo "failed ($rc); chain stopped" >&2; exit "$rc" ;;
esac
```
（在作业里 `$0` 是 Slurm 保存的那份脚本副本，路径不固定；所以 587-Final 写的是 `scripts/04_collect.sh`。）

### 7.3 CPU 作业
```bash
#!/usr/bin/env bash
#SBATCH --job-name=<proj>_cpu
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --open-mode=append
#SBATCH --output=logs/%x_%j.out
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
source "$ROOT/scripts/env.sh"
python -m <proj> analyze && python -m <proj> report
```

### 7.4 登录节点上的总控（`bash scripts/run_all.sh h200`，不要 sbatch 它）
```bash
#!/usr/bin/env bash
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/scripts/env.sh"
GPU="${1:-h200}"
[ -z "${SLURM_JOB_ID:-}" ] || { echo "run on a login node" >&2; exit 2; }
[ -n "${SBATCH_ACCOUNT:-}" ] || { echo "set SBATCH_ACCOUNT" >&2; exit 2; }
python -c "import <proj>, torch" || exit 2                          # 先查环境，再排队
squeue -u "$USER" -h -o "%j" | grep -qx "<proj>_gpu" && { echo "already running"; exit 0; }
export GPU_TYPE="$GPU" CHAIN_LINK=1
sbatch --parsable --constraint="$GPU" scripts/<gpu_link>.sh
```

---

## 8. 官方文档

- 提交作业（账户、`--gres`/`--constraint`、GPU 配额、可抢占、低利用率取消）：https://services.rt.nyu.edu/docs/hpc/submitting_jobs/slurm_submitting_jobs/
- Torch 硬件（29 张 H200、68 张 L40S）：https://services.rt.nyu.edu/docs/hpc/spec_sheet/
- `myquota`、`my_slurm_accounts`、存储配额：https://services.rt.nyu.edu/docs/hpc/tools_and_software/utils/
- 新用户指南（H200 超额预订等通知）：https://sites.google.com/nyu.edu/nyu-hpc/hpc-systems/torch/torch-new-user-guide
- Conda/pip 环境（在计算节点上装）：https://services.rt.nyu.edu/docs/hpc/tools_and_software/conda_environments/

规则会变，用之前在文档里核对一次第 1 节的数字。
