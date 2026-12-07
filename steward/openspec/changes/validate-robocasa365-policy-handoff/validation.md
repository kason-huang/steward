# 验证记录

## 规格检查

`npx --yes @fission-ai/openspec@2.2.0 validate validate-robocasa365-policy-handoff --strict --no-interactive` 通过。OpenSpec 状态报告 4/4 规划产物齐全。

## 行为证据与待执行项

- 已从 Xiaomi 发布的 `target50` 结果核对候选任务、回合 seed 和参考成功率。这些属于上游结果。
- 4090-3 已准备主机工作目录 `/home/huawei/hqk/workspace/robocasa365-validation`，包含固定源码、权重副本、部分原版资产和原版基线采集脚本 `native_baseline.py`。脚本通过 Python 编译检查和帮助入口检查。
- 首次模型无关 reset 在资产未齐时失败，原版 rollout 和 Steward 配对仍待执行。已停止本次下载和启动流程，保留工作文件和日志。

## 4090-3 本轮执行

在宿主机上运行固定提交 RoboCasa365 `8471065f52d088a0070d310c0d6ed599d099089e`、robosuite `5ce6643f3092639d08f7b0f90ed1c6a84f50552c`、Xiaomi `0dd7aef8dc87296246aae812a1f59ccb708e5546` 和 MuJoCo 3.3.1。补齐并通过 SHA-256 核对 RoboCasa 资产 `1b92c3d02ca4354984fec961357db0bff7b32166` 的五个存档，并保留 NVIDIA 资产发布版本 `420a04af939c34873e6839a586b70844baf28aab` 的本地索引。权重发布版本为 `3a6d0293bfa90759d34a7fc48c2c62413cd7bcf4`，三个权重分片的本地 SHA-256 如下。

```text
5c9412f29facda098d5dcf1a58c06830edeeba7c0c59799480dd28b35c3fcc53
72884ec9b026794df9e3b5c1eb75341e503ae94f0e2555d1178157e3290b7f7d
5859c4408351a0b894c6175cf6f7a41e5e431637517a1d45587ad94f03d29cac
```

贴图 `textures.zip` 和对象 `aigen_objs.zip` 的归档 SHA-256 分别为 `ba3a4dcef96e199cbd601c7cdb7eb46077fb6672611b7ac74c25a191bf0be392` 和 `1f88792322ccce79f775e88482626c324c6e07d002adf23320a124b72764dd19`。

### 部署与查看

以下命令从 Steward 应用目录（包含本项目的 `pyproject.toml`）运行，使用已准备的固定版本源码、资产、权重、`.sim-venv` 和 `.model-venv`。混合轮还需要已安装的 DSH CLI 和本地 `.env` 中配置的模型凭据。两个进程的关系见[部署图](design.md#部署图)。

#### 1. 启动 Xiaomi 推理服务

在终端一运行并保持服务可用。下列 E 核编号来自验收主机，其他主机可按实际 CPU 拓扑调整。

```bash
robo_root=/home/huawei/hqk/workspace/robocasa365-validation
taskset -c 16-19 env MIBOT_SERVER_SEED=7 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  "$robo_root/.model-venv/bin/python" "$robo_root/Xiaomi-Robotics-1/deploy/server.py" \
  --model "$robo_root/checkpoint" --host 127.0.0.1 --port 19186
```

#### 2. 记录原版基线并运行混合对照

在终端二运行。下面以开柜门为例，`mktemp` 创建新验收目录。每个模型服务同一时间运行一个客户端。如需比较指定的随机流起点，在切换回合前按终端一的命令重启服务。

```bash
robo_root=/home/huawei/hqk/workspace/robocasa365-validation
set -a
source .env
set +a
export PYTHONPATH="$PWD/src:$robo_root/robocasa:$robo_root/robosuite:$robo_root/Xiaomi-Robotics-1"
export MUJOCO_GL=egl OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
mkdir -p var/steward/robocasa365
run=$(mktemp -d "$PWD/var/steward/robocasa365/verification.XXXXXX")
sim_python="$robo_root/.sim-venv/bin/python"
taskset -c 24-27 timeout 480 "$sim_python" -m steward.robocasa_baseline \
  --task OpenCabinet --checkpoint "$robo_root/checkpoint" --output "$run/native"
taskset -c 24-27 timeout 480 "$sim_python" -m steward.robocasa_online \
  --task OpenCabinet --reference "$run/native/OpenCabinet" --checkpoint "$robo_root/checkpoint" \
  --s2-dsh "$PWD/dsh/node_modules/.bin/dsh" --output "$run/hybrid"
```

仅验证在线策略透传时省略 `--s2-dsh` 并使用新输出目录。要复现已通过的剩菜导航交接轮，使用 `--task StoreLeftoversInBowl`、已记录的同回合基线 `--reference "$robo_root/runs/steward-StoreLeftoversInBowl/StoreLeftoversInBowl"`，添加 `--navigation-map config/robocasa365-leftovers-aisle.json`，并在按步骤 1 新启动的服务上添加 `--rng-warmup-requests 102`。预热期间仿真不步进。咖啡恢复试验使用 `--task PrepareCoffee` 和对应原版基线，添加 `--restart-policy-at 580`。

#### 3. 生成并打开独立验收页

继续在终端二运行。第一条命令采集重置画面并回放原版动作，第二条命令附加在线录像、评分和交接事件。打开 `$run/site/index.html`，或在 7500 端口空闲时启动静态服务后访问 `http://127.0.0.1:7500/`。

```bash
taskset -c 24-27 timeout 300 "$sim_python" -m steward.robocasa_preview \
  --task OpenCabinet --native-run "$run/native" --output "$run/preview"
"$sim_python" -m steward.robocasa_preview --existing-preview "$run/preview" \
  --include-run OpenCabinet "$run/hybrid" --output "$run/site"
"$sim_python" -m http.server 7500 --bind 127.0.0.1 --directory "$run/site"
```

### 本轮行为证据

- 原版 BF16 服务实际加载权重并监听 `127.0.0.1:19186`。推理进程实测显存 10,888 MiB，包含同机其他服务和并行仿真实验的整卡观测峰值为 20,405 MiB，见 `logs/model-process-gpu.csv` 与 `logs/dec04-gpu.csv`。柜门回合在补齐资产后以 417 步成功结束。Steward 初态匹配后回放同一轨迹，417 步后原版评分成功。
- 柜门预览两次 reset 的布局、风格、qpos/qvel、标定和 RGB 完全一致。验证入口用 14 维状态、三路 RGB 和原任务文本收到可解码的 `16 × 12` 动作块。Firefox 无头截图确认相机与推理结果可见。
- 原版洗碗机回合 seed 1058 的两次 rollout 分别以 742 步和 665 步通过评分。产物位于外部工作目录 `runs/ecore-LoadDishwasher/LoadDishwasher` 和 `runs/steward-LoadDishwasher/LoadDishwasher`，配对使用前者的记录动作。
- 原版剩菜回合 seed 1607 以 1543 步通过评分。两样食材均在碗中，冰箱层架承托碗。官方标注器把第 964–1335 步标为搬碗导航，底盘净位移 5.267 m，372 帧中 184 帧测到夹爪与碗的抓持接触。达到 0.65 m 筛选阈值，因此保留原候选。初始 qpos 指纹为 `d0fb1d88bcc9d1e88a003812537ebb2e69d64e411326f09ca9eefe0b21ecce89`，qvel 指纹为 `850ce2494df298339fbd7f00364bd4f0a34b5c448cacd77a91a9c2423894b311`。证据位于 `runs/steward-StoreLeftoversInBowl/StoreLeftoversInBowl/leftovers-observer.json`。
- 剩菜回合底盘实验从原版第 1050 步状态接管，保留原版平面底盘命令，启用底盘模式，手臂和躯干增量置零，维持闭爪，最后发送 40 步零底盘动作。底盘净位移 5.368 m，距原版终点 0.0041 m，末 9 个采样间隔的最高速度为 0.00000042 m/s。碗在停止后仍与底盘保持近似固定的相对位置，但原版双指抓持判据未通过，阶段无法给出持物交接回执。该回放没有调用 S2。脚本与逐帧证据分别位于 `logs/hold-probe.py` 和 `runs/steward-StoreLeftoversInBowl/hold-probe.json`。
- `.venv/bin/python -m pytest -q tests/test_robocasa_preview.py` 通过 2 项，覆盖初态不匹配和非有限动作在步进前被拒绝。

三任务组合预览 `var/steward/robocasa365/first-batch/index.html` 以退出码 0 结束。每个回合分别在两个新建原版实例中执行同 seed reset，布局、风格、任务文本、qpos/qvel 指纹、相机像素和标定比对一致，均为 PandaOmron 20 Hz。用三路 RGB 和 14 维状态请求真实权重，三个回合均解码出 `16 × 12` 动作块。独立的记录动作回放分别执行 417、1543、742 步，三个回合都得到与基线一致的原版成功评分。记录动作回放和单次真实推理检查均已通过，整轮在线策略透传、S2 规划和接管、回退及第二轮仍待验证。

本轮使用 OpenSpec 2.2.0 执行 `openspec validate validate-robocasa365-policy-handoff --strict --no-interactive`，通过。三个预览录像均通过 `ffprobe` 读取，分辨率为 768 × 256。预览由 `python -m http.server 7499 --bind 127.0.0.1` 提供本机访问。

## 在线迁移验证

`steward.robocasa_online` 从同 seed 的原版 episode 读三路 RGB 和 14 维状态，通过原版 processor 和历史采样调用 Xiaomi，再把完整动作块经原版转换器交给 20 Hz 仿真。PandaOmron 控制票据关联 episode、分段、控制权代次和观测步。阶段切换后重新采样历史。原版评分和逐帧标签保存在 Observer 侧。`--s2-dsh` 运行隔离的 DeepSeek Harness 规划会话，导航仅使用机器人定位及显式提供的静态地图。

- 在线透传首轮使用原版的持续随机流。柜门 418 步、洗碗机 684 步均通过原版评分。剩菜两轮均运行到 2550 步，Observer 确认碗进入冰箱，食材入碗未满足。两次失败保留为迁移证据。
- 柜门严格混合轮中，DeepSeek Harness 选择操作分段，Xiaomi 执行 416 步，10 步制动后停稳并交还，原版评分仍通过。产物在 `var/steward/robocasa365/hybrid-OpenCabinet`。
- 剩菜的独立 S2 导航试验使用布局 11、风格 47 的餐台通道静态测绘。真实 Harness 选择空爪接近，Steward A* 规划，PandaOmron 驱动 75 步、制动 4 步，净位移 0.163 m，目标误差 0.0245 m，末速 0 m/s。这次试验验收导航接近，完整 S1 操作仍以同回合在线结果计分。
- `.venv/bin/python -m pytest -q tests/test_robocasa_control.py tests/test_robocasa_preview.py` 通过 8 项，覆盖控制竞争、重复提交、跨模拟器及旧观测动作拒绝、动作块校验与 Observer 字段隔离。
- 洗碗机严格混合轮中，Xiaomi 执行 677 步，7 步制动后原版评分仍通过。把混合动作逐步回放给原版评分器，逐步判定一致。官方标注器在 `var/steward/robocasa365/hybrid-LoadDishwasher/phases-observer.json` 中识别出取杯、放杯、取碗、放碗、关门和完成，未报告阶段结构问题。严格轮未派发回退。

- 剩菜首个严格混合轮实测 S2 空爪导航 75 步并制动 4 步，在第 79 步把控制权交给 Xiaomi。原版标注的后续搬碗阶段由 Xiaomi 执行，底盘移动 5.321 m，402 个标注帧均检测到抓持。冰箱层架最终承托碗，鸡腿入碗条件未满足，原版评分失败。成功的导航交接和失败的任务结果分别保留。
- 剩菜随机流对照使用新启动的 BF16 服务和 `MIBOT_SERVER_SEED=7`。原版成功轨迹前的服务日志记录了 27、1、27 和 47 个请求，因此配对入口在同一服务连接中预热 102 个原版推理请求，预热期间不推进仿真。之后比较记录动作、机器人遥测和逐步评分，用于区分迁移偏差和原版策略随机性。
- 固定随机流的剩菜在线透传以 1543 步通过，与原版所有逐步评分一致。前 1344 步记录完全一致，首次差异出现在第 1345 步的新预测动作，动作执行前的记录仍一致。两条轨迹的最大底盘位置差为 0.146 mm，最大相对末端位置差为 3.157 mm。另用同一个原版轨迹采集观测，逐块对比原版和 Steward 投影，97 个输入块的三相机及状态历史哈希全部一致。证据在 `var/steward/robocasa365/controlled-paired-StoreLeftoversInBowl/input-parity.json`。这些结果将首个可见差异定位在在线推理交界，未发现动作转换或输入历史整理的差异，原版物理评分一致。
- 剩菜受控严格混合轮沿餐台通道朝鸡腿盘方向重新登记停靠位 `[-1.24, -2.01]`，保留首次混合的失败记录。S2 驱动 69 步、制动 4 步，移动 0.131 m，误差 0.0245 m，停稳后在第 73 步交给 S1。随后 Xiaomi 执行 1457 步，并独立完成持碗运输。其第 988–1358 步搬碗段移动 5.266 m，371 个标注帧均检测到抓持。最后两样食材均在碗中，冰箱层架承托碗，第 1540 步制动交还后原版判定仍成功。该轮未使用技能回退。产物位于 `var/steward/robocasa365/controlled-hybrid-StoreLeftoversInBowl`。
- 剩菜独立回退轮将策略预算设为 1 步以触发失败。Runtime 撤销策略控制，执行 4 步制动并重新读取机器人开爪状态。随后 Harness 选择经显式地图批准的空爪导航技能，执行 69 步，制动 4 步后到位，误差为 0.0245 m。该轮验收了回退派发与到位，原版餐食任务仍未完成。证据位于 `var/steward/robocasa365/controlled-fallback-StoreLeftoversInBowl`。

## 第二轮长程验证

`PrepareCoffee` seed 1208、布局 45、风格 44。原版 BF16 与 Steward 分别以新启动的 `MIBOT_SERVER_SEED=7` 服务运行，原版以 828 步成功，Steward 的严格轮同样执行 828 步，随后制动 11 步后原版评分仍通过。官方标注识别出取杯、将杯放到出液口下、按启动键、完成，未报告结构问题。产物位于 `var/steward/robocasa365/coffee-native` 和 `var/steward/robocasa365/coffee-hybrid`。

中断试验使用 `--restart-policy-at 1`。第 1 步中断后丢弃旧动作，制动 4 步并请求 Harness 重新安排，S1 在第 5 步以新控制权和新观测恢复。该轮运行至 1800 个策略步，Observer 确认启动按钮始终未被接触，最终原版评分失败。证据位于 `var/steward/robocasa365/coffee-recovery`。

杯子放稳后的恢复轮使用 `--restart-policy-at 580`。第 580 步撤销原策略，制动 4 步后从第 584 步的机器人观测请求 S2 重排，并以新的控制权代次继续执行。该轮共执行 812 个策略步，按下启动键，最终制动并在第 826 步交还，原版评分通过。证据位于 `var/steward/robocasa365/coffee-recovery-after-placement`。第 1 步中断的失败录像和放杯后中断的成功录像分别保留。

## 交付复核

- 首批三项严格混合回合与第二轮正常咖啡回合均通过原版评分。独立回退确认导航技能到位，任务判据保持未完成。咖啡放杯后中断恢复通过最终评分。
- 固定权重版本的模型、processor 和配置 Python 文件与发布快照逐字节一致。验证针对已登记的任务、回合、仿真版本及 RNG 设置。
- `openspec validate validate-robocasa365-policy-handoff --strict --no-interactive` 通过。最终 `.venv/bin/python -m pytest -q tests/test_robocasa_control.py tests/test_robocasa_preview.py` 通过 10 项。Python 编译检查与 `git diff --check` 通过。
- 本机验收页 `http://127.0.0.1:7500/` 提供首批对照录像、控制权及评分，`/coffee-verified/` 提供第二轮成功恢复，`/coffee/` 保留早期中断的失败结果。

## 变基后重跑

在 `469f0150ec` 上使用固定版本的 RoboCasa365、原版评分器、真实 Xiaomi BF16 模型和 DeepSeek Harness 重跑正常交接。四个回合在 S1 停稳并交还控制权后均通过原版评分。

| 回合 | Seed | 策略步数 | 最终原版评分 |
| --- | --- | --- | --- |
| `OpenCabinet` | 257 | 418 | 通过 |
| `StoreLeftoversInBowl` | 1607 | 1458 | 通过 |
| `LoadDishwasher` | 1058 | 678 | 通过 |
| `PrepareCoffee` | 1208 | 828 | 通过 |

剩菜回合完成 S2 到 S1 的导航交接。Xiaomi 搬碗段净位移 5.266 m，371 帧均检测到抓持，两样食材留在碗中，冰箱层架最终承托碗。中断恢复和技能回退的结果见前述专项试验。

本机产物位于 `var/steward/robocasa365/rebase-469f0150ec.NE9vFr`，含重跑命令 `run.sh`、逐步轨迹和录像。Steward 本机验收页的 `/rebase-469f0150ec/` 和 `/rebase-469f0150ec/coffee/` 显示本轮结果。
