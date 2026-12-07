# Design

## Context

S2（Ego Agent 与 Ego Harness）负责选执行方和核验子目标。Ego Runtime 负责观测、控制权和执行。InternVLA 是独立的推理服务，输入当前分段指令和机器人观测，输出一批底盘及关节动作。World Host 在仿真侧独立评分。

当前已实现 G1 RAB 观测、动作执行和独立客户端，固定输出服务已跑通 MuJoCo。本文拟新增混合 Session、`policy_run` 工具、Runtime 分段作业及其续轮事件。`/infer` 采用现有脚本使用的 RAB HTTP 契约。真实权重、分段交接和端到端任务结果均待验收。 [现有客户端](../../../scripts/run_rab_g1_policy.py) · [已有验证](../add-rab-g1-action-stream/validation.md)

## Goals / Non-Goals

首期面向 MuJoCo 的 AgiBot G1，在同一任务中组合导航、学习策略和抓放技能，保存可复查的交接证据。原有代码模式继续作为默认入口。模型训练、真机和多机器人协同留待后续。

## Decisions

### 1. 部署拓扑和进程生命周期

下图采用单台仿真主机、一个 G1 实例的默认端口。模型服务可同机运行，也可部署到独立 GPU 主机。带“新增”的组件属于本变更。

```mermaid
flowchart TB
    U["操作员浏览器 · Console"]
    subgraph Sim["Steward 仿真主机（例如 4090-3）"]
        subgraph Host["StewardHost · 常驻 Python 进程"]
            W["WCA :7400 / HarnessChat"]
            R["G1 机器人端口 :7410"]
            M["WorldSim / MuJoCo"]
            A["StockTrayAssessment · 世界侧评分"]
        end
        H["Ego Harness · Node.js / DSH，每轮启动"]
        subgraph Ego["每个 G1 实例的 Ego Runtime · 常驻 Python 子进程"]
            E["Ego API :7420"]
            J["新增 · Policy Job 与 RAB 适配器"]
            S["导航与抓放技能 / S0 / RobotLink"]
        end
    end
    subgraph GPU["推理部署单元 · 独立 Python 环境与 GPU"]
        P["InternVLA 服务 · 回环 :8765/infer"]
        C["本地 checkpoint、VLM、归一化统计与控制 schema"]
    end
    L["S2 基础模型服务 · 按 Ego profile 配置"]
    H <-->|"模型请求和工具决策"| L
    U -->|"HTTP 任务、状态、停止"| W
    W -->|"按轮启动并恢复 Session"| H
    H -->|"HTTP 工具调用"| E
    W -->|"轮询 Ego 事件 / 停止任务"| E
    E --> J
    E --> S
    J -->|"读取同步观测、提交已验证动作"| S
    S -->|"机器人端口 HTTP"| R
    R <--> M
    M -->|"世界侧物理证据"| A
    A -->|"父任务达标"| W
    J <-->|"HTTP JSON，同机回环或经隧道"| P
    C --> P
```

`HarnessChat` 按轮启动 Harness；父任务与 Policy Job 的寿命跨越模型回合。Session 绑定策略配置 ID 和版本。Runtime 解析服务地址、超时与动作预算，GPU 进程加载权重、VLM 和统计文件。世界侧评分保存在评估端。异机部署时，把 GPU 主机的回环服务转发到 Runtime 可访问的本地地址。 [Steward 进程与端口](../../../self/docs/steward-architecture.md) · [上游 HTTP 监听实现](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/model_examples/internvla/http.py)

### 2. S2 的执行选择与 Session 绑定

Console 创建机器人会话时可选 `code` 或 `hybrid`。缺省和旧会话使用 `code`。续聊沿用该 Session 的模式与策略配置；切换时先停稳并创建新 Session。混合 profile 沿用既有 PTC `run_code` 和按会话注册的工具，新增下节的策略入口。`tools:sdk`、真实执行绑定和 Console 目录来自同一注册结果。保护复查沿用只读权限。

| 子任务的完成条件 | S2 的首选执行方式 | 木托盘补货示例 |
| --- | --- | --- |
| 到达一个地点或操作停靠位 | 用现有 `ego_predict` 预测 `navigate`，持收据调用 `skill_run`。导航遇阻先观察并重规划。 | 从房间另一侧绕开家具，停到货架前。 |
| 抓、运、放需要底盘与上身配合 | 优先调用 InternVLA。独立的跨区绕障路段可拆出交给导航。 | 一边调整站位一边从货架取罐。 |
| 在工位完成纯操作 | 优先调用 InternVLA；确认能力不适用、可恢复失败或段预算内未达标后，才考虑已有操作技能。 | 放罐后重新观察；若仍持有且托盘可达，才考虑 `place`。 |

以上优先级是 Steward 的设计选择。RAB 公开了代码控制与学习策略动态组合的评测，InternVLA 的输出含底盘速度及关节目标。 [RAB 混合执行](https://arxiv.org/html/2610.34649#S3.SS2) · [Steward 导航规格](../../specs/ego-navigation/spec.md)

### 3. 接口一：S2 委派一个策略分段（拟新增）

S2 在 PTC 程序内调用工具。以木托盘任务中的抓取段为例：

```typescript
const job = await tools.policy_run({
  segmentId: "shelf-pick-1",
  instruction: "在货架前抓稳指定罐子，使罐子离开货架。"
})
```

| 调用边界 | 输入 | 返回与责任 |
| --- | --- | --- |
| PTC → Ego Harness：`policy_run({segmentId, instruction})` | 父任务内唯一的分段标识、可核验的分段指令。 | 返回下述作业快照。配置、地址、权重、预算和运动身份由宿主绑定。 |
| Harness → Ego API：拟增 `POST /ego/policy/run` | 工具参数，以及宿主从当前回合注入的 `sessionId, taskId, owner, intentRevision`。Runtime 将其与已注册的 Session、Ego 实例、Episode、配置和活动权限核对。 | 接受后立即返回作业快照。同任务、同分段、同参数重试返回原作业。同键不同参数或已有其他运动持有者时返回冲突。 |
| Harness / Console 后端 → Ego API：拟增 `GET /ego/policy/status?job=<jobId>` | 在当前 Session 和任务作用域内查询作业。PTC 对应只读工具 `policy_status({jobId})`。 | 返回最新快照；重复查询不推进动作。作业不存在或作用域不匹配时不给出作业内容。 |
| Console → WCA：已有 `POST /console/chat/stop` | 选中的机器人任务。 | 停止整个父任务及活动分段。Runtime 新增分段收尾逻辑，普通分段交还控制时须保留父任务的后续执行资格。 |

拟定作业快照如下。最终快照还包含 `reason` 和最后一次获确认的观测／执行步；这些信息供 S2 决定下一步。

```json
{"jobId":"pj-17","taskId":"t-42","segmentId":"shelf-pick-1","state":"running","batches":0,"executedFrames":0}
```

作业从 `running` 经 `stopping` 收尾，确认停稳后进入 `returned`、`failed` 或 `cancelled`。正常达到分段复查边界时返回 `returned`，只表示可以由 S2 核验。若停稳超时或状态未知，控制保持锁定并通知 Console 复查。准入阶段返回配置不兼容、缺少权限或控制冲突。已接受的作业通过快照报告后续结果。

| 典型作业结果（拟定） | S2 的下一步 |
| --- | --- |
| `returned / review-boundary` | 读新观测核验目标；有剩余预算时可继续一个新段。 |
| `failed / inference-timeout` 或 `invalid-prediction` | 记录推理故障；确认停稳和当前物体状态，评估重试或技能回退。 |
| `cancelled / operator-stop`、`protection` 或 `episode-changed` | 终止原任务的运动派发，复查终态与停止原因。 |

[Ego 现有路由](../../../src/steward/ego/server.py) · [Harness 工具注册](../../../dsh/packages/dsh-tool-ego/src/index.ts)

### 4. 接口二：Runtime 调用策略适配器与 GPU 服务

Runtime 持有分段和运动所有权。每次请求绑定一个新观测；模型只负责从该观测生成动作。真实适配器和固定输出测试适配器共用下列内部调用契约。

```text
infer(contract, observation, instruction, public_context, timeout_s)
    -> prediction bound to (episode_id, step), with physical actions[N][22]
```

Runtime 负责执行块裁切、派发前复核、预算和回执。InternVLA 适配器负责以 RAB codec 构造公开观测、调用模型和校验其响应身份与动作表示。下表是固定提交中的实际 HTTP 协议，独立于上节拟新增的 Steward API。

| 方向 | 字段及语义 |
| --- | --- |
| 请求 | `POST /infer`，JSON 顶层为 `{schema, contract, observation}`。`schema = robotagentbench.internvla.infer.v1`。contract 来自本体，校验 G1 profile、20 Hz、动作与相机顺序、单位和关节限位。 |
| 观测 | 通过上游 `public_observation` 白名单编码。包括 `episode_id, step, time_s, image_step`、`images.head/left/right`（同一时刻的 base64 PNG）、具名实测关节、底盘位姿与状态，以及 `instruction, context`。当前分段指令进入模型的 `task`，公开上下文进入 `language_memory`。导航地图不参与此模型的预测。 |
| 张量 | 头部原图 1280×800、腕部各 848×480；模型侧缩放并补边到 224×224。由实测关节中选出 20 个控制关节，再拼接底盘世界 X、Y 与连续 yaw，得到 23 维状态。模型预测 `[1,50,32]`，服务端取前 22 列并按 G1 统计反归一化一次。 |
| 成功响应 | HTTP 200，顶层为 `{schema, episode_id, step, action_order, control_hz, representation, normalized, navigation_consumed, actions}`。`schema = robotagentbench.internvla.actions.v1`，`control_hz = 20`，`representation = physical_absolute_joint20_base_velocity2`，两个布尔值均为 `false`。真实模型返回 50×22 个物理量；输出不含任务完成标志。 |
| 动作列 | 每行依 `contract.action_order` 为 20 个绝对关节目标、底盘前进速度（m/s）和转向角速度（rad/s）。升降关节以米计，其余关节和外夹爪以弧度计。 |
| 异常 | 服务拒绝推理返回 HTTP 422。连接失败、超时、非有限数、响应身份错配或动作顺序不符均结束该批并记录原因。失效批次丢弃；若已有动作且结果未知，先停稳、读新观测再决策。 |

首期复用 `run_rab_g1_policy.py` 已使用的 strict HTTP codec。上游将 `serve/bridge` 归为实验参考接口，其发布时真实模型联通测试使用另一套 `configure/run` 流程。Steward 采用的 HTTP 路径需要用同一 checkpoint 单独验证。 [RAB codec](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/model_examples/internvla/codec.py) · [模型侧处理](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/model_examples/internvla/policy.py) · [上游接口状态](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/model_examples/internvla/STRICT_CANDIDATE.md)

### 5. 接口三：一个推理批次如何变成 G1 动作

现有脚本通过 `GET /ego/rab/contract` 读取契约，`GET /ego/rab/observation` 获取空闲动作边界的观测，通过 `POST /ego/body/command` 派发。混合模式把这条路径移入 Runtime 作业，复用底层观测和动作校验，并在推理等待期和两批之间保留分段所有权。

1. 从同一观测保留 `episode_id, step, time_s, previous_base`。请求模型后，先核对回复的身份、动作通道和单位。执行帧数取模型输出、配置执行块和分段剩余帧预算的最小值。
2. 用同一观测的 `previous_base` 初始化固定版本 RAB 的 `model_action_projection.v1`，对待执行前缀应用上游完整投影。关节目标按当前本体提供的上下限截断，底盘沿用其死区、互斥、限速和加速度规则。报告记录被调整的通道、原值、应用值和原因。投影后的整个前缀仍通过 strict codec 和 Runtime 原有动作校验。沿用现有 RAB 命令结构 `rabActions: {episode_id, expected_step, time_s, actions}`。`expected_step` 取自原观测，`time_s` 取自同帧仿真时钟。派发前在锁内复核 Episode、步号、仿真时间、意图版本、作业所有权及运动世代。
3. 以 20 Hz 执行，每帧占 50 ms 仿真时间。`--freeze-idle` 在批次间等待推理。确认回执中的 `frames, step, time_s` 后再累计进度并取新观测。一次回复的 50 帧是预测长度；首期执行块长度由配置和实测确定。 [执行脚本](../../../scripts/run_rab_g1_policy.py) · [Runtime 批次派发](../../../src/steward/ego/runtime.py) · [G1 动作限位](../../../src/steward/rab_g1.py)

### 6. 木托盘补货的时序与控制交接

```mermaid
sequenceDiagram
    actor U as 操作员
    participant W as WCA / HarnessChat
    participant H as S2 / Ego Harness
    participant E as Ego Runtime
    participant P as InternVLA
    participant G as G1 / MuJoCo
    U->>W: 提交混合任务
    W->>H: 启动回合，绑定 Session 和父任务
    H->>E: ego_predict(navigate)，skill_run(收据)
    E->>G: 导航至货架并停稳
    E-->>H: 导航回执和新观测
    H->>E: policy_run(分段 ID，抓取指令)
    E-->>H: 返回 jobId，Runtime 持有分段控制权
    Note over H,E: 发起回合可退出，作业跨回合运行
    loop 达到分段复查边界前
        E->>G: 读同步三相机、关节与底盘
        G-->>E: 观测及 Episode、步号、仿真时间
        E->>P: POST /infer
        P-->>E: 同 Episode、同一步的物理动作
        E->>G: 复核运动世代，执行合法前缀
        G-->>E: 确认实际帧数和结束步号
    end
    E->>G: 收尾并确认停稳
    E-->>W: 作业终态事件（按游标读取）
    W->>H: 同一 Session 续轮
    H->>E: 查 jobId，读取停稳后的公开观测
    alt 已抓稳并离架
        H->>E: 规划到茶几的导航或下一操作段
    else 策略未达标且允许恢复
        H->>E: 核验当前状态，重新预测并调用适用技能
    end
```

作业按宿主设置的执行帧／批次数在复查边界交还，墙钟、推理和父任务分别有上限。只有新观测能支持“抓稳”或“放入托盘”等结论。若需继续，S2 创建新分段。父任务在预算耗尽、人工取消、保护或世界侧达标等条件下可先行终止。

```mermaid
sequenceDiagram
    participant W as Console / WCA
    participant E as Ego Runtime
    participant P as InternVLA
    participant G as G1 / MuJoCo
    E->>P: 为活动分段请求推理
    W->>E: 人工停止父任务
    E->>E: 撤销分段令牌，取消后续派发
    E->>G: 停止活动批次并确认停稳
    P-->>E: 返回旧分段动作
    E->>E: 身份或世代已失效，丢弃结果
    G-->>E: 确认已停稳
    E-->>W: 更新终态与停止原因
```

Runtime 在共享派发锁内处理策略、S1 与外部 S0 的竞争，锁仅用于检查、取得和撤销控制；跨网络推理期间由作业身份保留独占权。撤销后，即使结果先于停稳回执到达也不能发动作。父任务取消、保护、重置、切换本体和宿主关闭走停止链路；软分段收尾独立于会结束父任务的停止操作。重启后依据记录将未确认作业标为中断，待核实控制状态后才能开始新运行。

拟新增 `policy-finished` 事件和对应的 `HarnessChat` 分支。正常交还触发 S2 核验，保护事件按现有只读复查处理。按任务、Session、Episode、意图版本和作业 ID 关联事件，以终态作业 ID 去重；对重复轮询或暂时断连，先读作业快照再决定是否唤起同一 Session。 [现有任务事件与续轮](../../../src/steward/world/chat.py)

### 7. 模型部署配置与运行证据

| 配置归属 | 首期所需内容 |
| --- | --- |
| Steward Runtime | `policyId` 与版本、适配器类型、完整 `/infer` URL、推理超时、每批执行帧数、分段及父任务预算。启动前检查 `agibot-g1`、三相机、20 Hz、冻结空闲时钟以及实际可用的 RAB 控制能力。 |
| 模型服务 | RobotAgentBench `fa207f52d8da139f591f9dc590eb002c58f72383`，InternVLA-A-series `e6fc904f9edbfb14532e97095fc2372202517f76`，InternVLA-A1.5-RAB 权重 `c158066761879f59224a9f939c237b6f9ac3e687`。模型配置含 checkpoint、配套 VLM、控制 schema、`stats.json` 的 `G1_omnipicker` 项、文件哈希和 GPU 设备。 |

在独立模型环境中先用 `template` 生成配置，填入本地文件后用 `verify` 校验，最后由 `serve` 加载权重。以下是部署入口：

```sh
python -m robotagentbench.model_examples.internvla template > internvla.json
# 填入本地模型文件、校验值及部署参数后执行
python -m robotagentbench.model_examples.internvla verify --config internvla.json
python -m robotagentbench.model_examples.internvla serve --config internvla.json --port 8765
```

Runtime 记录 Session、父任务、分段、意图版本、模型版本、推理耗时、观测身份、输出／执行帧数、执行方式及回退原因。Console 展示公开进度和终态。World Host 的 `StockTrayAssessment` 跟踪持有离架、释放和最终托盘支撑，记录部分进度与物理评分；世界真值和评分仅供评估与报告使用。 [木托盘评估](../../../src/steward/world/stock_wooden_tray.py) · [模型发行](https://huggingface.co/AetherLabs-AI/InternVLA-A1.5-RAB/tree/c158066761879f59224a9f939c237b6f9ac3e687)

### 8. Console 启停与复查

1. 启动 G1 时使用 `--freeze-idle --no-dispatch-task`，并在 Ego Runtime 的环境中设置 `STEWARD_POLICY_CONFIG`。选择机器人标签页，在「新会话」旁选代码策略或已配置的混合策略，点击「新会话」后提交任务。
2. 工具目录在本轮 Harness 上报前显示待确认。混合会话上报后显示分段启动、状态查询与导航和操作工具。保护复查保留状态查询，移除运动工具。活动任务停止并确认停稳后方可切换模式。
3. 执行中从对话状态区查看当前策略、作业状态和已执行帧数。即使 Harness 回合已经结束，仍可按「停止」取消父任务。随后查看停止原因与实际运动状态，确认停稳。
4. 启动日志中的 `runDir` 指向证据目录。`ego-*/policy-jobs.jsonl` 记录分段参数与批次。`stock-tray-<taskId>.json` 记录任务物理评分、初态标识及关联的策略记录。Console 对话可复查导航、观测和回退技能调用。

## Risks / Trade-offs

模型的相机、接触分布和动作可能与仿真有效范围有偏差。先验证一次真实回复和一个合法前缀，单独报告协议错误、物理失败和部分进度。推理时延用墙钟、运动执行用仿真时钟分别计量；真实部署记录峰值显存与端到端延迟。

## Migration Plan

1. **接口验收**。固定输出适配器覆盖有效批次、过期观测、错误单位、非法通道、超时和中途取消。验证零派发或实际已确认的帧数，检查分段重试和重复事件只产生一个作业／续轮。
2. **混合编排验收**。独立 G1 实例验证导航到位、策略优先的移动操作与纯操作；构造一次策略未达标，确认停稳后才交给技能。人工停止与保护用例检查迟到回复被丢弃、父任务不会自行恢复。
3. **GPU 与任务验收**。用上述 HTTP 服务和真实权重完成单批联通，再从 Console 运行 `phase0-stock-wooden-tray`，与同初态代码模式使用同一评分。分别记录首个合法动作、策略段进展、是否回退、预算终止和物理评分。撤回混合配置前先停稳作业，保留报告。

## Open Questions

用真实权重测定执行块长度、分段复查预算和可接受的推理延迟，并记录导航交接到操作段时的距离及视角对成功率的影响。
