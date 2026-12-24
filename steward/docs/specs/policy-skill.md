# Steward 通用 Policy 技能设计文档

## 1. 设计目的

用户说「走到指定的橱柜前，打开两扇柜门，再回到出发点」时，Steward 需要把一次任务交给不同的执行器。已有的 `navigate` 能规划底盘路径，开门时的靠近、抓握和拉动则需要机械臂与底盘配合。S2 要能在同一轮任务里调用这两种能力，看到开门的实际结果，并在策略停止后重新接管机器人。

[PR #69](https://github.com/hengliao1972/steward/pull/69) 已接入 RoboCasa365 厨房、PandaOmron 的 12 维 S0 控制和 14 维本体状态。接入 Policy 前，`PandaOmronEgoRuntime` 对外提供导航技能，Robot Port 的 PandaOmron 控制入口只接受 `base`。现在，Steward 把学习策略作为一项通用技能交给 S2，沿用已有的 Ego 任务管理和 Robot Port，补齐原始观测、动作下发和控制权交接。

**第一版仅在 `PandaOmronEgoRuntime` 中启用 Policy。** Policy Runtime 是可复用的执行模块，由各构型的 Ego Runtime 显式接入。其他机器人构型保持原有的工具、技能和控制行为，无需配置或启动 Policy Server。

第一版在 `steward-910C` 上用独立 Python 环境部署 [Xiaomi-Robotics-1-RoboCasa365](https://huggingface.co/XiaomiRobotics/Xiaomi-Robotics-1-RoboCasa365)，完成昇腾推理适配。工具统一用 `policy_*` 命名，方便后续接入其他 VLA 或 WAM。第一版只接入小米模型，采用步进仿真，暂不引入实时仿真、异步动作预测、独立完成检测模型和事件驱动监督。

本文说明已实现的接口和控制流程。第 6 节分别列出验收标准与本次实测结果。

## 2. 设计逻辑

**S2 怎样在策略连续操作时观察机器人，又能在需要导航时拿回控制权？**

S2 负责选择技能、判断完成和重新规划。Ego 为同一台机器人维护一个运动任务，导航和 Policy 互斥，读观测不占用运动控制权。长距离移动交给 `navigate`，操作期间 Policy 独占完整动作空间，可以自主调整底盘和躯干。Policy Server 只返回动作序列，向 World 发送控制命令的权限始终留在 Ego。

```mermaid
flowchart TB
    S["S2 · Ego Harness"] -->|规划导航| N["navigate"]
    S -->|启动、等待、停止| P["Policy Runtime"]
    P -->|任务状态| S
    N -->|base| C["Ego 运动任务互斥"]
    P -->|逐步提交 action| C
    C -->|Robot Port| W["World · PandaOmron S0"]
    W -->|原始图像和本体状态| P
    W -->|经 Ego 返回最新观测| S
    P -->|指令和观测批次| M["Policy Server · 昇腾 NPU"]
    M -->|Action Chunk| P
```

**S2 异步监督。** S2 调用 `policy_execute` 取得任务 ID，再用 `policy_wait` 等待。工具在任务终止或真实时间超时后返回，当前 Agent 会话随即继续。S2 读取最新观测，决定继续等待、停止、重试或改用其他技能。等待和思考期间 Policy 都能继续运行，无需 S2 续期。若 S2 不再调用等待工具，系统不会自动发起新的模型回合，最大控制步数仍然生效。

**Policy 同步推理。** Policy Runtime 请求一批动作（Action Chunk），按顺序执行并收集每一步之后的观测，再请求下一批。仿真采用 `step` 模式，沿用 `freeze_idle`。没有其他推进请求时，等待 NPU 推理不会推进物理世界。每个 PandaOmron 控制步推进 50 ms 仿真时间，16 步共 0.8 秒。S2 等待的 5 个真实秒可能跨过多个动作批次，也可能短于一次推理。

以开柜门为例，S2 先记录起点并根据观测选择可达位置，通过 `ego_predict` 为 `navigate` 生成回执，再调用 `skill_run`。到位后，S2 把「打开这两扇柜门」交给 Policy。如果只打开了一扇，S2 可以继续观察，也可以停止后换一条更具体的指令重试。确认两扇门都打开后，S2 停止 Policy，复核现场，从机器人此刻的位置重新规划回程。这个顺序由 S2 依据现场决定，运行时不内置开柜门脚本。

### 2.1 S2 调度与 Policy 执行时序

**Ego Runtime 决定这台机器人能用哪些技能，S2 根据任务和现场选择下一步。** 例如，PandaOmron 离柜子较远时，S2 先选 `navigate`。到柜前后，S2 选择 `policy_execute` 开门。该构型不提供吸附式 `pick`，因此 S2 不会在它和 Policy 之间二选一。

```mermaid
sequenceDiagram
    participant S as S2
    participant E as Ego Runtime
    participant R as Policy Runtime
    participant P as Policy Server
    participant B as 机器人

    E-->>S: 当前构型可用的技能和工具
    S->>E: 选择 navigate，预测路径后执行
    E->>B: 控制底盘驶向柜前
    E-->>S: 已到达柜前

    S->>E: policy_list 查看可用策略
    E-->>S: 已注册策略、默认项和可用性
    S->>E: 选择 policy_execute 打开两扇柜门
    E->>R: 检查运动互斥和模型规格
    R->>B: 获取初始观测
    R->>P: reset 创建推理会话
    P-->>R: ready
    R-->>E: 启动执行线程，返回任务 ID
    E-->>S: 已启动，返回任务 ID

    par Policy 持续操作
        loop 每批动作
            B-->>R: 相机画面和机器人状态
            R->>P: 请求下一批动作
            P-->>R: 返回动作序列
            R->>B: 逐步执行
        end
    and S2 监督进度
        loop 等待至任务结束或决定停止
            S->>E: policy_wait 等待进度
            E-->>S: 任务状态及可用的相机画面
            S->>S: 判断是否继续等待
        end
        opt 需要提前停止
            S->>E: policy_stop
            E->>R: 请求取消
            R-->>E: 当前任务状态
            E-->>S: 返回状态并尝试附带画面
        end
    end
    loop 状态为 stopping
        S->>E: policy_status 查询终态
        E-->>S: 当前状态
    end
    alt 控制步结果未知
        E-->>S: 停止未确认，禁止新运动
    else 已确认释放控制权
        S->>E: ego_observe 复核现场
        alt 目标未完成且可安全重试
            S->>E: 重新选择技能或创建新的策略任务
        else 已完成且需要返回
            S->>E: 重新预测并执行 navigate
            E->>B: 控制底盘返回起点
        end
    end
```

**选技能和选模型是两步。** S2 选择 Policy 后，可以用 `policy_list` 查看可用模型，在 `policy_execute` 中指定策略。省略策略名时，Policy Runtime 使用配置的默认策略。

**等待期间，机器人继续操作。** S2 指定等待秒数，例如 5 秒。等待超时或任务提前结束后，工具再请求画面。若策略仍在运行，S2 可以继续等待。

## 3. 模型注册与数据结构

### 3.1 注册与选模

[PandaOmronEgoRuntime](../../src/steward/ego/pandaomron.py) 初始化时调用 [load_policies](../../src/steward/policy/registry.py) 读取一次 [policies.toml](../../config/policies.toml)。修改注册表后需要重启 Ego。模型权重、预处理和设备适配由[小米服务示例](../../examples/policy_server/xiaomi_robotics/README.md)管理，注册表只描述服务地址和接口约定。

| 配置 | 生效规则 |
|---|---|
| `STEWARD_POLICY_CONFIG` | 指定注册表路径。未设置时使用随包提供的配置。 |
| `STEWARD_DEFAULT_POLICY` | 优先于 TOML 的 `default`。两者都未指定时选第一项。 |
| `STEWARD_POLICY_URL` | 只覆盖选定的默认策略地址。随包示例为 `ws://127.0.0.1:18086`。 |
| `STEWARD_POLICY_MAX_STEPS` | 默认 600，既是省略 `max_steps` 时的步数，也是单次任务上限。 |
| `STEWARD_POLICY_TIMEOUT` | 单次推理响应等待上限，默认 60 秒，与 S2 等待时间分开。 |

接入兼容服务时，按[接入说明](../../examples/policy_server/README.md)添加一个 `[[policies]]` 表，确保服务返回的模型 ID 与配置一致。注册表为空、ID 重复或默认项不存在都会导致加载失败。显式选模失败时不会自动换用默认模型。

### 3.2 配置映射与任务状态

[执行器](../../src/steward/policy/runtime.py)把模型要求与机器人独立声明的 `Space` 比较。相机顺序、状态和动作标识、维度、频率及构型必须全部一致。状态和动作标识约定了字段含义，执行器无法从数值自动验证模型内部的单位或参考系。

| 结构 | 字段与用途 |
|---|---|
| `Policy` | `name` 来自 `id`，`steps` 来自 `action_chunk_size`，另含 `description`、`url` 和 `space`。 |
| `Space` | `body / cameras / state / action / dimensions / hz` 分别来自 `embodiment / cameras / state_space / action_space / action_dimensions / control_hz`。 |
| 观测字典 | `episode`、`stamp`、按相机 ID 索引的 RGB 图像与本体状态。 |
| `Job` | 保存任务标识、模型、指令、执行进度和取消信号。对外由 `status()` 返回第 4.1 节的状态字段。 |

一次 `policy_execute` 对应一个 Job 和一个独立推理会话。即使在同一场景重试相同指令，也从新观测开始。模型权重可以常驻，历史帧和未执行动作只属于原任务。

第一版的 `robocasa-panda-omron` 使用以下定义。动作区间按从零开始、右端不包含的下标表示。

| 数据 | PandaOmron 定义 |
|---|---|
| 图像 | `robot0_agentview_left`、`robot0_agentview_right`、`robot0_eye_in_hand`，每路 256 × 256 RGB |
| 状态 | 相对底盘的末端位置 3、相对旋转向量 3、双指关节位置 2、底盘位置 3、底盘旋转向量 3，共 14 维 |
| 动作 | `[0:3]` 末端位置增量，`[3:6]` 旋转增量，`[6]` 夹爪，`[7:10]` 底盘平移和偏航，`[10]` 躯干升降，`[11]` 控制模式 |
| 动作序列 | 服务端返回可直接交给 S0 的 `float32[T, 12]`，小米参考配置每次取前 16 步执行，频率为仿真时间 20 Hz |

## 4. 接口定义

S2 通过 Ego 工具管理任务。五个工具沿用 `dsh-tool-ego`、`dsh-ego`、`dsh-ego-runtime-client` 到 Ego 服务的调用路径。Ego 对 World 使用现有 Robot Port，对推理服务使用[WebSocket 客户端函数](../../src/steward/policy/runtime.py)。

### 4.1 S2 工具

S2 的可用工具由当前 Ego Runtime 声明的能力决定。第一版只有 PandaOmron 向 S2 提供以下五个工具。`ego_predict` 在该构型下仅提供 `navigate`，不列出吸附式 `pick` 和 `place`。需要抓取时，S2 可调用兼容的 Policy 控制原生夹爪。若策略不可用，S2 获取失败原因并重新规划，不回退到吸附式抓取。

```python
policy_list()
policy_execute(instruction, policy=None, max_steps=None)
policy_status(job_id)
policy_wait(job_id, timeout)
policy_stop(job_id)
```

* `policy_list` 返回已注册策略的标识、能力描述、支持的构型、默认项和当前可用性。不可用时给出原因。
* `policy_execute` 先采集初始观测、连接服务并完成 `reset` 握手，再启动后台线程并返回含 `job_id` 的任务状态。启动失败时直接报错。
* `policy_status` 立即返回进度。步数按 World 已确认执行的动作计数。
* `policy_wait` 最多等待 `timeout` 个真实秒。任务提前结束则立即返回。等待超时只结束这次工具调用。
* `policy_stop` 针对指定任务发出取消请求，再调用 `policy_wait(job_id, 3)`。返回 `stopping` 时继续查询，不能启动新运动。重复停止已结束的任务返回原结果。

例如，以下为 `policy_wait` 返回的任务状态部分，省略了工具层附带的画面。

```json
{
  "job_id": "job-7",
  "episode": 3,
  "policy": "xiaomi-robotics-1-robocasa365",
  "instruction": "Open both cabinet doors.",
  "state": "running",
  "reason": null,
  "executed_steps": 48,
  "max_steps": 400,
  "inference_count": 3,
  "elapsed_wall_s": 5.2,
  "elapsed_sim_s": 2.4
}
```

[S2 工具层](../../dsh/packages/dsh-tool-ego/src/policy.ts)在 `policy_wait`、`policy_stop` 和 `ego_observe` 返回时另取三路相机拼图，附加 `view`（时间戳、场景和相机顺序）及 `cameraImage`。取图失败时保留原结果并附加 `imageUnavailable`。`policy_status` 只返回进度。画面可能晚于状态快照，任务停止或步数达到上限均不能证明开门成功。

### 4.2 Robot Port

在现有机器人端口增加独立的 `observation()`，供 Policy Runtime 调用。已有的 `sensors()` 和 `proprioception()` 保持原有用途。World 在同一物理状态下采集请求的原始图像和本体状态，返回同一组 `episode` 和 `stamp`。腕部相机随手臂运动，采集时使用该步的相机姿态。

```python
obs = link.observation(cameras=list(spec.space.cameras), state=True)
link.command({
    "episode": obs["episode"],
    "stamp": obs["stamp"],
    "action": actions[0].tolist(),
})
```

PandaOmron 的 `command` 每次只接受 `base` 或 `action` 其中之一。导航沿用 `base`，通用 `action` 由当前构型解析，PandaOmron 调用 `WorldSim.step_pandaomron()`。每步使用该步之前的最新时间戳，不能把第一帧的时间戳复用到整个批次。场景或时间戳不匹配时，World 拒绝该命令，Ego 丢弃剩余动作。其他构型的 Robot Port 保留各自的命令格式和校验规则。

### 4.3 Policy Server

Ego 通过 WebSocket 长连接发送 MessagePack 二进制消息。服务端在独立 Python 环境中加载模型、处理器和动作归一化统计量，负责历史采样、预处理、推理和动作反归一化。Ego 无需加载模型依赖，也不再次缩放动作。

小米参考环境使用 CUDA 和 FlashAttention 2。昇腾适配集中在服务端，逐项核对模型自定义代码里的设备选择、张量类型和注意力算子，在 910C 上验证可用实现。验收时记录权重版本、运行环境和实际使用的算子，便于区分模型差异与设备适配问题。

```text
info()                                                → policy, ready
reset(session_id, policy, instruction)                 → session_id, ready
infer(session_id, request_id, observations=[O0])       → actions
infer(session_id, request_id, observations=[O1…O16])   → actions
close(session_id)                                      → closed
```

上述协议中的操作名对应消息字段 `op`。`policy_list` 在单独连接上用 `info` 探测模型 ID 和就绪状态，不预留设备。执行连接从 `reset` 开始，正常达到步数上限时发送 `close`。取消或异常时连接可以直接关闭。小米服务同时只执行一次推理，繁忙时返回 `NPU busy`。

`O0` 是启动时的观测，`Oi` 是第 i 个动作执行后的观测。Steward 只临时缓存本批新帧，按时间顺序一次发送。服务端根据[小米官方评测代码](https://github.com/XiaomiRobotics/Xiaomi-Robotics-1/blob/main/eval_robocasa365/entry.py)维护最近 7 帧，以 2 步为间隔取 4 帧。首次推理重复使用 `O0` 补齐，执行 16 步后取 `O10`、`O12`、`O14`、`O16`。图像和状态共用采样下标。

小米适配器按[参考配置](https://github.com/XiaomiRobotics/Xiaomi-Robotics-1/blob/main/eval_robocasa365/README.md)以 0.95 的比例中心裁剪图像后缩放回原尺寸，将 14 维状态补零至 60 维，并从模型输出提取 S0 所需的 12 维动作。

数组携带数据类型、形状和连续字节。16 步三路原始 RGB 图像合计 9 MiB，[消息上限](../../src/steward/policy/wire.py)为 16 MiB，包含状态和元数据。响应携带原会话和请求标识，只有当前任务正在等待的响应可以进入动作队列。

## 5. 格式与失败边界

**启动前。** Ego 服务先检查当前 Ego Runtime 是否启用 Policy。未启用时，即使直接请求 `policy_execute`，也不得创建任务、连接推理服务或下发动作。已启用时，Ego 检查控制权限、运动任务互斥、服务可用性和构型兼容性。动作维度相同也要核对字段含义、参考系和控制频率。缺少相机、策略不匹配或机器人忙时，返回具体原因，不下发动作。导航保留原回执检查，新增的 `policy_execute` 纳入 Ego 的运动安全检查。

**执行中。** 每批动作在下发前要求形状严格等于 `(spec.steps, space.dimensions)`、类型为 `float32` 且所有值有限。余下预算小于一批时只执行剩余步数，到达上限以 `max_steps_reached` 停止。服务断开、推理请求超时或数据无效时终止任务并报告失败。推理请求超时使用独立的真实时间限制，与 `policy_wait` 的监督周期分开配置。

**交还控制权。** Ego 在每步提交前检查任务身份与取消信号。收到停止请求时进入 `stopping`，禁止新动作并丢弃未执行的队列。已经发出的控制步允许完成。例如第 6 步执行中收到停止请求，第 7 步就不能发出。若 NPU 仍在推理，Ego 立即停止等待，允许计算自然结束，迟到结果不得更新新会话或驱动机器人。全局停止、场景重置和 Ego 退出也要使旧任务失效。

**终态与控制权。** `stopped` 表示已取消或达到步数上限，`failed` 表示执行异常。如果控制响应丢失或服务端错误导致执行结果未知，任务会进入 `failed`，同时执行器置位 `unconfirmed`，继续阻止导航和策略启动。此时应核实机器人状态并重建 Ego，禁止重发结果未知的增量动作。正常交接后，S2 重新观察并获取新的导航回执。

## 6. 一致性与测试

### 6.1 验收标准

第一版按三个层次验收。建议先用仓库已注册的 `robocasa365-open-cabinet`（`OpenCabinet`，种子 257）验证开门，再用同一厨房验证导航与操作的切换。

| 层次 | 验收方法 | 通过条件 |
|---|---|---|
| 1. 昇腾推理 | 用真实三路图像和本体状态，在 910C 独立服务中运行小米模型 | 核对相机顺序、图像方向、历史采样和动作反归一化，得到足够执行 16 步的有限 12 维动作，记录推理耗时 |
| 2. Policy 独立闭环 | 不调用 S2，给 Policy 下发单个操作指令，在 Steward 中逐步执行 | 实际完成操作，独立评测端用 RoboCasa 原生成功判据验证该次执行 |
| 3. S2 混合调度 | 只给自然语言任务，让 S2 自行选择导航、策略、观察和停止时机 | 实际完成去程、开门和回程，调用记录能还原 S2 的判断，控制权交接后无旧动作执行 |

评测端单独记录真值。内置厨房的 `cabinet_goal` 检查两扇柜门各自的开启幅度，RoboCasa 的 `env._check_success()` 位于独立 Benchmark 路径。第二层需要让原生判据读取与本次执行一致的场景和状态。仅有本地检查或另一轮独立回放的成功结果时，原生验收仍待验证。成功标志不得进入 Policy 输入、S2 观测或在线停止逻辑。

**构型隔离回归。** 在 PandaOmron 上确认 S2 能调用 `navigate` 和五个 `policy_*` 工具，直接请求吸附式 `pick` 时被拒绝。再切换到原本支持吸附式抓取的构型，确认 S2 看不到 `policy_*`，直接请求 Policy 无法启动任务，且在未运行 Policy Server 时仍能按原有流程完成 `pick` 和 `place`。

其余回归测试覆盖默认和显式选模、构型不匹配、同帧观测、旧时间戳、导航与 Policy 并发争用、等待超时后继续执行、批次中途停止、推理迟到、场景重置和最大步数截断。尤其要验证停止旧任务后立即启动导航时，旧推理响应不会改变机器人状态。

每次验收保留执行视频、技能调用记录和逐次推理耗时。视频覆盖导航与操作，记录用场景、种子、任务 ID、控制步和时间戳关联画面、工具调用与推理请求，区分服务端推理耗时和客户端往返耗时。第一版以完成实际任务为准，不要求跑完整个 Benchmark 或复现官方成功率。

### 6.2 本次开柜门实测

在 910C 上使用 Xiaomi Robotics 1、`robocasa365-open-cabinet`、`phase0`、纹理外观及 `freeze_idle`。指令为 `Open the cabinet doors.`。[内置判据](../../src/steward/authoring/imported_kitchens.py)要求目标柜左右门分别达到各自行程的 90%。

| 阶段 | 观测结果 |
|---|---|
| 默认配置 | 运行 192 步后，感知监测器报告虚假物体并暂停仿真。S0 拒绝继续执行，任务失败。 |
| 重置场景后重新下发 | 仅本轮仿真使用 `--no-pause-on-perception-fault`，仍记录告警。S2 在 258 步、17 次推理后停止并报告完成，但 `cabinet-doors-open` 仍为 `pending`。 |
| 从当前位置直接续跑 | 测试者绕过 S2 新建策略任务，执行 241 步、16 次推理后依据内置判据停止。停止后复查，`unedited-world` 和 `cabinet-doors-open` 均为 `met`。 |

本次验证了模型推理和动作下发。续跑使用了场景真值来决定停止时机，只能用于诊断。未在同次执行中验证 RoboCasa 原生判据，也未完成 S2 自主去程、开门和回程的整体验收。

## 7. 变更历史

| 日期 | 变更原因和内容 |
|---|---|
| 2026-12-18 | 初版评审稿，定义 S2 调度通用 Policy 与导航技能的流程、小米模型昇腾接入、控制权交接和三层验收标准 |
| 2026-12-18 | 明确第一版仅在 `PandaOmronEgoRuntime` 中启用 Policy，补充工具可见性、服务端检查和构型隔离回归测试 |
| 2026-12-18 | 用开柜门示例简化时序图，突出 S2 监督与 Policy 执行的并行关系 |
| 2026-12-18 | 在时序图中加入 Ego Runtime，说明构型如何限定可用技能，以及 S2 如何选择导航、操作和具体策略 |
| 2026-12-21 | 对齐配置注册、工具返回、服务协议和停止语义，记录双柜门实测与验收边界 |
