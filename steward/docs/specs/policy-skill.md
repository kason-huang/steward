# Steward 通用 Policy 技能设计文档

## 1. 设计目的

用户说「走到指定的橱柜前，打开两扇柜门，再回到出发点」时，Steward 需要把一次任务交给不同的执行器。已有的 `navigate` 能规划底盘路径，开门时的靠近、抓握和拉动则需要机械臂与底盘配合。S2 要能在同一轮任务里调用这两种能力，看到开门的实际结果，并在策略停止后重新接管机器人。

[PR #69](https://github.com/hengliao1972/steward/pull/69) 已接入 RoboCasa365 厨房、PandaOmron 的 12 维 S0 控制和 14 维本体状态。当前 `PandaOmronEgoRuntime` 对外提供导航技能，Robot Port 的 PandaOmron 控制入口只接受 `base`。本设计把学习策略作为一项通用技能交给 S2，沿用已有的 Ego 任务管理和 Robot Port，补齐原始观测、动作下发和控制权交接。

**第一版仅在 `PandaOmronEgoRuntime` 中启用 Policy。** Policy Runtime 是可复用的执行模块，由各构型的 Ego Runtime 显式接入。其他机器人构型保持原有的工具、技能和控制行为，无需配置或启动 Policy Server。

第一版在 `steward-910C` 上用独立 Python 环境部署 [Xiaomi-Robotics-1-RoboCasa365](https://huggingface.co/XiaomiRobotics/Xiaomi-Robotics-1-RoboCasa365)，完成昇腾推理适配。工具统一用 `policy_*` 命名，方便后续接入其他 VLA 或 WAM。第一版只接入小米模型，采用步进仿真，暂不引入实时仿真、异步动作预测、独立完成检测模型和事件驱动监督。

本文为 2026-12-18 的初版评审稿，以 `hqk-dev` 分支为设计基线。字段名、示例数值和首个验收场景供评审，实际运行结果以验收记录为准。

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

以开柜门后返航为例。图中 `par` 的两条分支同时运行。上半部分是 S2 的监督循环，下半部分是 Policy Runtime 的执行循环。**一次等待可以跨过多个动作批次，也可以在首批动作返回前就结束。**

```mermaid
sequenceDiagram
    participant S as S2
    participant E as Ego 技能接口
    participant R as Policy Runtime
    participant P as Policy Server
    participant W as World / Robot Port

    S->>E: ego_predict(navigate) → skill_run(回执)
    E->>W: 逐步提交 base
    E-->>S: 已到达柜前
    S->>E: policy_list()
    E-->>S: 默认策略与可用策略
    S->>E: policy_execute(开门指令)
    E->>E: 检查权限与运动互斥
    E->>R: 选择策略并检查构型兼容性
    R->>W: observation()
    W-->>R: 初始观测 O0
    R->>P: reset(会话、策略、指令)
    P-->>R: ready
    R-->>E: 启动后台任务
    E-->>S: job_id，running

    par S2 按真实时间监督
        loop 任务运行中且 S2 选择继续监督
            S->>E: policy_wait(job_id, timeout=5)
            E->>R: 等待任务结束，最多 5 个真实秒
            opt 5 秒到期且任务仍在运行
                R-->>E: running，已执行步数
                E-->>S: 进度及最新相机画面
                S->>S: 判断是否完成、继续等待或干预
            end
            Note over S,R: 任务若先结束，立即返回终态并退出监督循环
        end
        opt 任务仍在执行且 S2 决定接管
            S->>E: policy_stop(job_id)
            E->>R: 标记 stopping，禁止提交下一步
        end
    and Policy Runtime 同步推理并逐步控制
        loop 未取消且仍有步数预算
            R->>P: infer(首次 O0，之后发上一批新观测)
            Note over R,W: 等待推理时，freeze_idle 保持仿真时间不变
            P->>P: 历史采样、预处理、推理、动作反归一化
            alt 推理期间收到停止请求
                R->>R: 退出等待，丢弃迟到结果
                Note over P: NPU 可自然完成计算
            else 当前会话收到有效结果
                P-->>R: Action Chunk，16 × 12
                loop 逐步执行，遇到取消或步数上限即退出
                    R->>R: 核对任务身份与取消信号
                    R->>W: command(action, episode, stamp)
                    W-->>R: 本步完成，仿真推进 50 ms
                    R->>W: observation()
                    W-->>R: 三路 RGB 和本体状态
                    R->>R: 按顺序缓存本步观测
                end
            end
        end
    end

    alt 已确认没有在途动作且旧任务不能再下发
        R->>R: 丢弃剩余动作，释放运动控制权
        R-->>E: 任务终态与原因
        E-->>S: 等待或停止调用返回终态和画面
        S->>E: ego_observe() 和 ego_state() 复核现场
        S->>E: 确认完成后重新预测回程并执行 navigate
        E->>W: 逐步提交 base
    else 控制步响应丢失，执行结果未知
        R-->>E: 停止未确认，保留运动互斥
        E-->>S: 禁止接管或重发增量动作
    end
```

**两种超时的后果不同。** `policy_wait` 到时只唤回当前 S2 会话，Policy 继续执行，无需续期。单次 `infer` 超时会使任务失败。若 `policy_stop` 返回 `stopping`，S2 继续用 `policy_wait` 或 `policy_status` 确认交接结果。已结束的任务无需再次停止。

## 3. 核心数据结构

机器人构型（Embodiment）声明能提供的观测和能执行的动作。每个 Policy 声明自己需要的能力。两者在任务启动前匹配，通用执行器只按匹配结果收发数据。

```text
PolicySpec
  id                  # 策略标识，配置指定默认项
  embodiment          # 支持的机器人构型
  cameras             # 必需的相机及图像规格
  state_space         # 状态字段顺序、单位和参考系
  action_space        # 动作语义、维度、控制频率

Observation
  episode, stamp      # 当前场景实例和仿真时间
  images              # 相机 ID → uint8[H, W, 3]，RGB
  state               # float32[D]，由构型定义

PolicyJob
  job_id, episode, policy, instruction
  state, reason       # running / stopping / stopped / failed 及原因
  executed_steps, max_steps, inference_count
  elapsed_wall_s, elapsed_sim_s
```

一次 `policy_execute` 对应一个 Job 和一个独立推理会话。即使在同一场景重试相同指令，也从新观测开始。模型权重可以常驻，历史帧和未执行动作只属于原任务。

第一版的 `robocasa-panda-omron` 使用以下定义。动作区间按从零开始、右端不包含的下标表示。

| 数据 | PandaOmron 定义 |
|---|---|
| 图像 | `robot0_agentview_left`、`robot0_agentview_right`、`robot0_eye_in_hand`，每路 256 × 256 RGB |
| 状态 | 相对底盘的末端位置 3、相对旋转向量 3、双指关节位置 2、底盘位置 3、底盘旋转向量 3，共 14 维 |
| 动作 | `[0:3]` 末端位置增量，`[3:6]` 旋转增量，`[6]` 夹爪，`[7:10]` 底盘平移和偏航，`[10]` 躯干升降，`[11]` 控制模式 |
| 动作序列 | 服务端返回可直接交给 S0 的 `float32[T, 12]`，小米参考配置每次取前 16 步执行，频率为仿真时间 20 Hz |

## 4. 接口定义

S2 通过 Ego 工具管理任务。五个工具沿用 `dsh-tool-ego`、`dsh-ego`、`dsh-ego-runtime-client` 到 Ego 服务的调用路径。Ego 对 World 使用现有 Robot Port，对推理服务使用独立的 PolicyClient。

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
* `policy_execute` 异步启动任务，返回 Job ID。省略策略时使用配置的默认项，显式指定的策略不可用时直接报错。省略步数时使用配置中的有限上限。
* `policy_status` 立即返回进度。步数按 World 已确认执行的动作计数。
* `policy_wait` 最多等待 `timeout` 个真实秒。任务提前结束则立即返回。等待超时只结束这次工具调用。
* `policy_stop` 只停止指定任务。重复停止已结束的任务返回原结果，旧 ID 不得影响当前任务。

例如，S2 调用 `policy_wait("job-7", timeout=5)` 后可能收到以下结果。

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

S2 需要另取最新的视觉证据判断门是否打开。已有的 `ego_observe` 返回感知信息，视觉判断还需要让 S2 能查看当前 PandaOmron 相机画面及采集时刻。等待返回值、动作数量和任务停止状态都不能证明开门成功。

### 4.2 Robot Port

在现有机器人端口增加独立的 `observation()`，供 Policy Runtime 调用。已有的 `sensors()` 和 `proprioception()` 保持原有用途。World 在同一物理状态下采集请求的原始图像和本体状态，返回同一组 `episode` 和 `stamp`。腕部相机随手臂运动，采集时使用该步的相机姿态。

```python
obs = link.observation(cameras=spec.cameras, state=True)
link.command({
    "episode": obs["episode"],
    "stamp": obs["stamp"],
    "action": actions[0],
})
```

PandaOmron 的 `command` 每次只接受 `base` 或 `action` 其中之一。导航沿用 `base`，通用 `action` 由当前构型解析，PandaOmron 调用 `WorldSim.step_pandaomron()`。每步使用该步之前的最新时间戳，不能把第一帧的时间戳复用到整个批次。场景或时间戳不匹配时，World 拒绝该命令，Ego 丢弃剩余动作。其他构型的 Robot Port 保留各自的命令格式和校验规则。

### 4.3 Policy Server

PolicyClient 通过 WebSocket 长连接发送 MessagePack 二进制消息。服务端在独立 Python 环境中加载模型、处理器和动作归一化统计量，负责历史采样、预处理、推理和动作反归一化。Ego 无需加载模型依赖，也不再次缩放动作。

小米参考环境使用 CUDA 和 FlashAttention 2。昇腾适配集中在服务端，逐项核对模型自定义代码里的设备选择、张量类型和注意力算子，在 910C 上验证可用实现。验收时记录权重版本、运行环境和实际使用的算子，便于区分模型差异与设备适配问题。

```text
reset(session_id, policy, instruction)                 → ready
infer(session_id, request_id, observations=[O0])       → actions
infer(session_id, request_id, observations=[O1…O16])   → actions
close(session_id)                                      → closed
```

`O0` 是启动时的观测，`Oi` 是第 i 个动作执行后的观测。Steward 只临时缓存本批新帧，按时间顺序一次发送。服务端根据[小米官方评测代码](https://github.com/XiaomiRobotics/Xiaomi-Robotics-1/blob/main/eval_robocasa365/entry.py)维护最近 7 帧，以 2 步为间隔取 4 帧。首次推理重复使用 `O0` 补齐，执行 16 步后取 `O10`、`O12`、`O14`、`O16`。图像和状态共用采样下标。

小米适配器按[参考配置](https://github.com/XiaomiRobotics/Xiaomi-Robotics-1/blob/main/eval_robocasa365/README.md)以 0.95 的比例中心裁剪图像后缩放回原尺寸，将 14 维状态补零至 60 维，并从模型输出提取 S0 所需的 12 维动作。

数组携带数据类型、形状和连续字节。16 步三路原始 RGB 图像合计 9 MiB，通信两端的消息上限还要容纳状态和元数据。响应携带原会话和请求标识，只有当前任务正在等待的响应可以进入动作队列。

## 5. 格式与失败边界

**启动前。** Ego 服务先检查当前 Ego Runtime 是否启用 Policy。未启用时，即使直接请求 `policy_execute`，也不得创建任务、连接推理服务或下发动作。已启用时，Ego 检查控制权限、运动任务互斥、服务可用性和构型兼容性。动作维度相同也要核对字段含义、参考系和控制频率。缺少相机、策略不匹配或机器人忙时，返回具体原因，不下发动作。导航保留原回执检查，新增的 `policy_execute` 纳入 Ego 的运动安全检查。

**执行中。** 每批动作在下发前校验维度、长度和有限值。余下预算小于一批时只执行剩余步数，到达上限以 `max_steps_reached` 停止。服务断开、推理请求超时或数据无效时终止任务并报告失败。推理请求超时使用独立的真实时间限制，与 `policy_wait` 的监督周期分开配置。

**交还控制权。** Ego 在每步提交前检查任务身份与取消信号。收到停止请求时进入 `stopping`，禁止新动作并丢弃未执行的队列。已经发出的控制步允许完成。例如第 6 步执行中收到停止请求，第 7 步就不能发出。若 NPU 仍在推理，Ego 立即停止等待，允许计算自然结束，迟到结果不得更新新会话或驱动机器人。全局停止、场景重置和 Ego 退出也要使旧任务失效。

只有在确认没有在途动作、旧任务也不能再发命令后，Ego 才报告已停止并允许下一技能接管。若控制请求失联导致执行结果未知，保留控制权互斥并报告停止未确认，禁止盲目重发增量动作。S2 在交接后重新观察，避免把思考前的画面当作最终状态。

## 6. 一致性与测试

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

## 7. 变更历史

| 日期 | 变更原因和内容 |
|---|---|
| 2026-12-18 | 初版评审稿，定义 S2 调度通用 Policy 与导航技能的流程、小米模型昇腾接入、控制权交接和三层验收标准 |
| 2026-12-18 | 明确第一版仅在 `PandaOmronEgoRuntime` 中启用 Policy，补充工具可见性、服务端检查和构型隔离回归测试 |
| 2026-12-18 | 增加 S2 调度、Policy 推理、等待唤醒和控制权交接的时序图 |
