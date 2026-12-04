# Steward 架构解读

Steward 把具身任务的决策、机器人执行和世界侧评估串成一条可追踪的链路。机器人根据自身观测行动，实验侧保留世界真值，可以独立查验发生了什么。本文先建立概念，再沿 Console 发出的一次搬杯任务追踪对象、进程、配置和动作。部署、源码类图和其他实验案例放在后面供查阅。 [系统设计原文](../../../steward.md) · [概览与阅读指南](Steward-概览与阅读指南.md)

## 目录

- [1. 核心概念与信息隔离](#1-核心概念与信息隔离)
  - [Steward 领域模型](#steward-领域模型)
- [2. 从 Console 发起一轮搬杯任务](#2-从-console-发起一轮搬杯任务)
  - [搬杯对象图](#把杯子放到桌上对象图)
  - [会话启动与临时 patch](#仿真-console-的会话启动与临时-patch)
  - [观测、动作与结果核验](#从观测到动作和结果核验)
  - [四种感知级别下的 Ego State 对象图](#四种感知级别下的-ego-state-对象图)
- [3. 部署与通信](#3-部署与通信)
- [4. 代码结构与 Harness 插件](#4-代码结构与-harness-插件)
  - [仿真主链的关键类](#steward-仿真主链的关键类)
  - [DSH 的 Profile 与工具插件](#dsh-的-profile-与工具插件)
  - [技能可见性与执行权限](#技能可见性与执行权限)
  - [共享机器人工具与本体适配](#共享机器人工具与本体适配)
  - [代码化策略与能力迭代](#代码化策略与能力迭代)
- [5. 仿真运行案例](#5-仿真运行案例)
- [6. 原型进展与演进边界](#6-原型进展与演进边界)
- [7. 继续阅读](#7-继续阅读)

## 1. 核心概念与信息隔离

理解 Steward 要先分清谁决定下一步、谁执行动作、谁掌握世界真值。默认仿真中，这些职责分布在机器人侧和世界侧。

### 核心术语与关系

| 概念 | 职责 |
| --- | --- |
| **EA · Ego Agent** | 在 EH 中理解操作员任务、选择工具、编排动作，并根据新观测核验结果。 |
| **EH · Ego Harness** | 运行 EA 的 DeepSeek Harness，提供模型调用、工具和守卫。DSH **Session** 保存消息与工具事件，供后续轮次恢复。 |
| **ER · Ego Runtime** | 机器人运行时。它融合相机与本体观测，构建自我态，并处理预测和技能执行。EH 通过 **Ego API** 请求这些能力。 |
| **ES · Ego State** | 机器人对自己和周围世界的局部估计。已见物体的位置可能有误差，遮挡也可能使估计过时。 |
| **ESim · Ego Simulation** | ER 内部的动作预测模块。它根据 ES 检查可达性、阻挡与风险，并生成预测收据。 |
| **WSim · WorldSim** | 推进 MuJoCo 物理、生成传感器观测、应用底盘和机械臂等动作指令。它导出的 **World State（WS）** 是世界侧使用的仿真真值（GT）。 |
| **StewardHost 与 World Harness** | Host 管理仿真、控制台与任务派发。World Harness 接受世界编排指令，经 **WCA（World Control API）** 建场或编辑运行中的世界。 |
| **Observer** | 在世界侧对齐 ES 与真值，计算感知误差。实验是否达标，由各场景的目标规则或实验验收逻辑另行核对。 |

![Steward 仿真概念图，Ego Agent 运行于 Ego Harness，Ego Runtime 接收机器人观测并提供已部署的可执行技能，Observer 在世界侧对比自我态和真值。](assets/steward-ego-world-overview.png)

### 观测、真值与实验配置

机器人从专用端口收到传感器观测，并用 `e:` 标识自己的物体轨迹。世界侧用 `w:` 标识仿真实体。两侧共用 `SceneState` 表达场景，数据来源各自独立。Observer 在世界侧接收 ES 遥测，读取真值并做关联。 [场景数据模型](#ws-与-es-的场景数据模型) · [Observer 实现](../../src/steward/observer/observer.py#L72)

**Asset** 是可复用的模板，例如杯子。**Scene** 给杯子、桌子和机器人安排初始位置。**Scenario** 选择场景和机器人，提供任务文本，并可声明验收目标。**Episode** 是加载 Scenario 后的一次仿真运行。 [实验术语](../../../steward.md#21-steward-领域术语) · [场景记录](../../src/steward/authoring/service.py#L234)

### Steward 领域模型

每台参与任务的机器人有一个独立的 Ego Runtime 实例。Runtime 管这台机器人的观测、Ego State、控制权和执行作业。Ego Harness 为选中的机器人运行 Agent，并把任务请求送到对应的 Runtime。一个 DSH Session 可以跨回合继续，同一台机器人的多个回合可以使用同一个 Runtime。 [系统设计的实例划分](../../../steward.md#61-需要几个-harness-实例) · [Console 会话启动](#仿真-console-的会话启动与临时-patch)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 28, "rankSpacing": 34, "wrappingWidth": 245}}}%%
flowchart TB
    scene["Scene · 场景初态"]
    wh["World Harness · 世界编排"]
    scenario["Scenario · 实验定义"]
    episode["Episode · 一次仿真实验"]
    sim["WorldSim · 仿真物理与机器人端口"]
    ws["World State · 仿真真值"]
    observer["Observer · 感知评估"]

    robot["Robot · 仿真或真实机器人"]
    runtime["Ego Runtime · 每台机器人独立<br/>状态、控制权与作业"]
    skills["该 Runtime 的技能范围<br/>本体、后端与已部署技能"]
    real["真机执行侧<br/>Motion 与本机驱动"]

    harness["Ego Harness · 机器人会话与工具"]
    agent["Ego Agent · 决策与任务编排"]
    session["DSH Session · 跨回合消息与工具事件"]
    capability["Capability · 版本化任务程序"]

    scene -->|"提供初态"| scenario
    wh -->|"经 WCA 编排"| scenario
    scenario -->|"可运行多次"| episode
    episode -->|"运行物理仿真"| sim
    episode -->|"可包含多台仿真机器人"| robot
    wh -.->|"经 WCA 编辑"| sim
    sim -->|"导出"| ws

    robot -->|"每台一个实例"| runtime
    runtime <-->|"仿真观测与动作"| sim
    runtime <-->|"真机动作与设备反馈"| real
    runtime -->|"按任务需要融合观测"| es
    runtime -->|"提供可执行技能"| skills
    ws -->|"真值"| observer
    es -->|"仿真 ES 遥测"| observer

    harness -->|"运行"| agent
    harness -->|"请求选中机器人的 Runtime"| runtime
    harness -.->|"按本轮配置暴露部分技能"| skills
    agent -->|"读写"| session
    agent -.->|"可保存或复用"| capability

    subgraph execution["机器人状态与作业"]
        direction TB
        es["Ego State · 局部状态估计"]
        esim["ESim · 动作预测"]
        receipt["Prediction Receipt · 预测收据"]
        job["Skill Job · 一次技能执行"]
        es -->|"提供预测输入"| esim
        esim -->|"生成"| receipt
        receipt -->|"仿真执行前校验"| job
    end

    classDef world fill:#eef5ff,stroke:#47769d,color:#172b45
    classDef robotSide fill:#edf8f1,stroke:#508068,color:#19382c
    classDef task fill:#f3effb,stroke:#8065a0,color:#332442
    class scene,wh,scenario,episode,sim,ws,observer world
    class robot,runtime,es,esim,receipt,job,skills,real robotSide
    class harness,agent,session,capability task
```

#### 不同机器人如何部署 Runtime

下面用两台仿真机器人和一台 AgileX 真机说明实例与实现的关系。仿真构型可以共用状态估计、动作预测和作业执行逻辑。每个实例加载各自的本体模型、传感器和机械臂适配，使用自己的坐标、关节及可达范围，并连接 WorldSim 中对应的机器人。真机的 ER 接入真实观测，向这台机器人的 Motion 服务提交动作。Motion 在设备侧仲裁控制权、检查设备约束、调用驱动，并把执行反馈交回 Runtime。 [仿真侧架构](../../../steward.md#69-ego-runtime-内部架构) · [真机侧架构与实际接入](steward-real-robot-architecture.md)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 25, "rankSpacing": 32, "wrappingWidth": 215, "subGraphTitleMargin": {"top": 8, "bottom": 12}}}}%%
flowchart TB
    subgraph hardware["真机 · AgileX 部署示例"]
        direction TB
        r["AgileX 机器人<br/>此机的传感器与执行器"]
        er["Ego Runtime C<br/>C 的观测、状态与作业"]
        motion["这台机器人的 Motion 服务<br/>控制仲裁与动作检查<br/>Console：导航、升降、停止"]
        drivers["这台机器人的设备驱动<br/>底盘、升降等"]
        r -->|"真实观测"| er
        er <-->|"动作请求与执行反馈"| motion
        motion <-->|"控制指令与设备反馈"| drivers
    end

    subgraph simulation["仿真 · 两台机器人"]
        direction TB
        a["steward-bot<br/>平面伸缩臂"]
        b["cobot-magic<br/>PiperArm"]
        ar["Ego Runtime A<br/>A 的 Ego State 与作业"]
        br["Ego Runtime B<br/>B 的 Ego State 与作业"]
        ac["WorldSim · A 的机器人端口"]
        bc["WorldSim · B 的机器人端口"]
        shared["同一套仿真 Runtime 实现<br/>共用感知、预测和作业逻辑<br/>搬杯：导航、抓取、放置"]
        a -->|"按本体配置"| ar
        b -->|"按本体配置"| br
        ar -.->|"复用"| shared
        br -.->|"复用"| shared
        ar <-->|"观测与动作"| ac
        br <-->|"观测与动作"| bc
    end

    classDef world fill:#eef5ff,stroke:#47769d,color:#172b45
    classDef robotSide fill:#edf8f1,stroke:#508068,color:#19382c
    class ac,bc world
    class a,b,ar,br,shared,r,er,motion,drivers robotSide
```

**Runtime 能执行哪些技能。** 按本机已部署的技能实现、所需传感器和执行器、设备适配及现场验证结果确定。仿真搬杯可以组合导航 `navigate`、抓取 `pick` 和放置 `place`。文档记录的 AgileX Console Motion 接入可用来导航、升降和停止。要在这台真机上做同一搬杯任务，还需具备可用的杯子定位、机械臂和夹爪链路，并验证抓取和放置策略适用于这台设备及工位。即便技能已部署，每次动作仍要按当前观测、可达范围和控制状态决定能否启动。 [仿真搬杯](#把杯子放到桌上对象图) · [AgileX Motion 工具示例](steward-real-robot-architecture.md#真机-console-的-profile-与-motion-插件)

**Agent 本轮看得到哪些技能。** Ego Harness 结合当前本体声明、任务模式、部署条件和会话权限生成工具定义。默认 Ego PTC 会话的首个模型请求通过 `tools:sdk` 说明哪些接口可在 `run_code` 中调用，以及 `ego_predict.skill` 接受哪些值。S2 还可以用 `ego_capabilities` 查询当前本体和会话约束。 [技能可见性与执行权限](#技能可见性与执行权限)

## 2. 从 Console 发起一轮搬杯任务

本例在单机仿真中选择 `phase0-kitchen`，用 `--no-dispatch-task` 关闭预设任务的自动派发。操作员在 Console 的机器人对话向 `robot-1` 发出「把杯子放到桌上」。接下来沿这条请求追踪对象、动作与核验结果。

### 把杯子放到桌上

这轮从 `HarnessChat` 启动 Ego Harness 开始。Agent 先确认杯子和桌子的位置，再用任务程序编排抓取与放置。Runtime 将技能动作交给仿真，Agent 结合动作后的新观测判断结果。模型可根据观测选择补看、重试或调整计划。

#### 「把杯子放到桌上」对象图

沿实线从 Console 读到 `pick` 作业和 WorldSim。虚线标出启动配置、独立的世界对话入口和可选的能力保存。抓取 `pick` 与放置 `place` 共用同一套预测和执行接口，图中的收据和作业以抓取为例。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 28, "rankSpacing": 30, "wrappingWidth": 260, "subGraphTitleMargin": {"top": 6, "bottom": 12}}}}%%
flowchart TB
    console["console : Steward Console<br/>消息 = 把杯子放到桌上"]
    host["host : StewardHost<br/>WCA / Console HTTP :7400"]
    chat["chat : HarnessChat"]
    robotChat["robotChat : Console 对话记录<br/>_Agent · profile = ego · DSH_HOME<br/>当前 session_id"]
    worldSim["sim : WorldSim<br/>phase0-kitchen 的当前 Episode"]
    worldHarness["World Harness · 独立世界对话<br/>world-task · 经 WCA 编排世界"]
    profile["ego : Profile<br/>bundle = dsh-bundle-ego"]
    patch["turnPatch : 每轮临时 YAML<br/>id = steward-ego-runtime<br/>endpoint = http://127.0.0.1:7420<br/>owner = operator"]
    session["session : DSH Session（可续接）<br/>持久化消息与工具事件"]

    subgraph dshProcess[" "]
        harness["harness : Ego Harness<br/>每轮新启动的 Node.js 进程"]
        agent["agent : Ego Agent"]
        program["program : PTC 任务程序<br/>在 run_code 中编排机器人工具"]
        tools["egoTools : 机器人工具集<br/>dsh-bundle-ego 装载 dsh-tool-ego"]
        client["egoClient : EgoRuntimeClient"]
        harness -->|"运行"| agent
        agent -->|"提交 run_code"| program
        program -->|"ego_predict / skill_run"| tools
        tools -->|"调用 ctx.ego"| client
    end

    subgraph capabilityLifecycle["可选 · 搬杯程序的复用与迭代"]
        capability["move_cup_to_table : Capability<br/>layer = recipe · version = 1<br/>status = candidate"]
        reuse["后续任务的 run_code<br/>按名称取当前代码，传入本次参数"]
        revision["同名 Capability 的新版本<br/>version + 1 · candidate<br/>重新累计运行统计"]
        validation["当前版本的状态 · 默认阈值<br/>两个不同 run 无错误 → verified<br/>连续三次失败 → deprecated"]
        capability -->|"capability_get"| reuse
        reuse -->|"按 run_code 结果计分"| validation
        reuse -->|"修改代码后 capability_save"| revision
        revision -->|"后续任务取用新版"| reuse
    end

    runtime["runtime : Ego Runtime<br/>robot-1 · 已运行的 Python 子进程"]
    egoState["es : Ego State<br/>根据观测估计杯子与桌子"]
    egoSim["esim : Ego-Simulation（ESim）"]
    receipt["receipt : PredictionReceipt<br/>skill = pick · 动作计划与风险"]
    executor["executor : SkillExecutor"]
    motion["pick · Runtime 内置运动技能<br/>SkillExecutor 的抓取实现"]
    job["job : Job<br/>skill = pick · 本次执行状态"]
    worldState["ws : World State<br/>真值实体 w:cup-1 · w:table-1"]
    observer["observer : Observer<br/>在世界侧比较感知误差"]

    console -->|"POST /console/chat<br/>agent = robot"| host
    host -->|"持有 · 转交消息"| chat
    host -->|"持有"| worldSim
    chat -->|"持有"| robotChat
    chat -->|"_run() 取得控制权后<br/>用 subprocess.Popen() 启动 dsh<br/>stdin 传任务"| harness
    chat -->|"这轮生成，结束后删除"| patch
    chat -.->|"收到 agent = world 时启动"| worldHarness
    robotChat -.->|"续聊按保存的 ID<br/>传入 --session-id"| session
    agent -->|"使用本轮新建或恢复的会话"| session
    profile -.->|"--profile ego · 每轮启动参数<br/>选择工具与客户端配置"| harness
    patch -.->|"--patch · 设置地址与控制者"| client
    program -.->|"自查后用 capability_save<br/>保存带参数的编排代码"| capability
    client -->|"HTTP Ego API :7420<br/>观察 / 预测 / 执行"| runtime
    runtime <-->|"经 RobotLink · :7410<br/>交换观测与动作指令"| worldSim
    runtime -->|"由 EgoEstimator 构建"| egoState
    egoState -->|"作为预测输入"| egoSim
    egoSim -->|"生成 · Runtime 保存"| receipt
    receipt -->|"Runtime 校验并消费后交给"| executor
    executor -->|"按技能名执行"| motion
    executor -->|"创建并更新"| job
    worldSim -->|"导出真值快照"| worldState
    worldState --> observer
    egoState -->|"上报 ES 遥测"| observer
    receipt ~~~ capability
```

### 仿真 Console 的会话启动与临时 patch

1. **接收消息。** 浏览器向 `POST /console/chat` 发送 `agent: "robot"` 和消息文本。WCA 把请求交给 `HarnessChat`。通过配置与忙碌检查后，后端立即返回接收结果，随后在后台执行。 [提交路由](../../src/steward/world/server.py#L488) · [回合准入](../../src/steward/world/chat.py#L359)
2. **连接当前机器人。** `HarnessChat` 从当前机器人实例取 Ego API 地址，普通任务通过 `/ego/control` 为 `operator` 取得控制权。保护事件触发的复查回合以 `readOnly: true` 启动。 [回合与保护复查](../../src/steward/world/chat.py#L1006)
3. **加载工具，传入任务。** 后端在机器人的工作目录启动 `dsh --profile ego --patch <临时 YAML> --json -`。Profile 选择插件，临时 patch 带入本轮连接和会话设置，标准输入传入任务。首条消息可以附带已保存的能力摘要。工具插件根据生效的会话条件注册工具。 [回合启动](../../src/steward/world/chat.py#L1023) · [工具注册](../../dsh/packages/dsh-tool-ego/src/index.ts#L649)
4. **回显并续聊。** `HarnessChat` 读取 DSH 的 JSON 事件，Console 轮询 `GET /console/chat` 显示消息与工具调用。本轮退出后，后端删除 patch、释放控制权并清除忙碌状态。已有 Session ID 随下一次启动传给 `--session-id`。 [事件回显](../../src/steward/world/chat.py#L639) · [回合清理](../../src/steward/world/chat.py#L591)

使用默认端口时，临时 YAML 如下。`id` 指向 Ego bundle 里的客户端配置行。命令行 patch 按这个 ID 替换整段 `config`，其余字段由客户端 schema 补默认值。 [Ego bundle](../../dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [客户端 schema](../../dsh/packages/dsh-ego-runtime-client/src/index.ts#L30)

```yaml
- id: steward-ego-runtime
  config:
    endpoint: 'http://127.0.0.1:7420'
    owner: operator
```

**哪个「技能」从哪里来。** 仿真 Console 为每条消息生成一个临时 patch，写入当前 Ego API 地址和 `owner: operator`。`ego` profile 通过 bundle 装载客户端和工具。通用 `--patch` 可以插入插件或技能来源，具体效果取决于文件里的配置。 [仿真 patch 生成](../../src/steward/world/chat.py#L313) · [仿真与真机配置对照](steward-dsh-config-loading.md)

| 相关名称 | 来源与用途 |
| --- | --- |
| `pick`、`place` 运动技能 | Python Ego Runtime 内置的 `SkillExecutor` 实现。运行时根据收据中的技能名执行抓取或放置。 [运动实现](../../src/steward/ego/skills.py#L352) |
| `ego_predict`、`skill_run` 工具 | `dsh-tool-ego` 按当前会话条件注册预测和执行入口，经 `ctx.ego` 请求当前 Ego API。默认 Ego PTC 从 `run_code` 程序内部调用这些接口。 [技能可见性与执行权限](#技能可见性与执行权限) |
| DSH Skill（例如 `SKILL.md`） | 由已装载的技能 provider 提供操作说明。例如 NovelAnything bundle 注册自己的 `skills/` 目录。Agent 需要时可用 `skill` 工具读说明。 [技能目录配置](../../dsh/packages/dsh-bundle-novelanything/cordis.patch.yml#L12) |
| 已保存的 capability | 来自机器人 `DSH_HOME/steward-capabilities/`。任务程序通过 `capability_get` 按名称取回代码，在 `run_code` 中复用。 [能力库配置](../../dsh/packages/dsh-bundle-ego/cordis.patch.yml#L30) · [取回代码](../../dsh/packages/dsh-tool-ego-capabilities/src/index.ts#L375) |

**同一会话可以跨多次启动。** `HarnessChat` 的机器人对话记录保存 Session ID。首条消息创建 DSH Session，续聊用 `--session-id` 恢复它。「新会话」清除记录中的 ID，让下一条消息创建新 Session。 [回合参数](../../src/steward/world/chat.py#L524) · [新会话](../../src/steward/world/chat.py#L379)

每轮都有新的 Harness 进程和临时 patch 文件。即使续用同一 Session ID，本体、模式或权限发生变化时，本轮仍按新条件注册工具。Console 使用 Session ID 和回合 ID 关联会话上报。 [回合启动](../../src/steward/world/chat.py#L1023) · [上报接收](../../src/steward/world/chat.py#L1171)

世界对话同样经 `HarnessChat` 启动一轮 DSH。选中 `agent: "world"` 时使用 `world-task` profile，patch 指向 WCA。直接运行 `scripts/run-ego.sh` 则由当前终端启动 `ego` 并接收其输出。 [世界对话配置](../../src/steward/world/chat.py#L307) · [命令行入口](../../scripts/run-ego.sh)

### 从观测到动作和结果核验

1. **找到杯子和桌子。** Runtime 读取相机和本体观测，更新 Ego State。Agent 可查询已知物体，或在信息不足时请求新观测。
2. **预测并执行抓放。** Agent 把这一组工具调用写在 `run_code` 的 TypeScript 程序里。每次抓取或放置先用 `ego_predict` 拿收据，再把收据 ID 交给 `skill_run`。Runtime 校验控制权和收据，消费收据后由 `SkillExecutor` 创建本次 `Job`。
3. **取得反馈。** 执行器经 RobotLink 发送动作指令，WorldSim 推进物理并生成新观测。Agent 根据技能作业结果和新观测决定继续、自查、重试或调整计划。 [Ego API](../../src/steward/ego/server.py#L133) · [预测](../../src/steward/ego/runtime.py#L1711) · [执行](../../src/steward/ego/runtime.py#L2142)

| 哪类信号 | 能回答的问题 |
| --- | --- |
| **Job 状态** | 这次抓取或放置执行到了哪里，是否结束？ |
| **Ego State 与 Agent 自查** | 机器人根据新观测，是否判断杯子已经放到桌上？ |
| **Observer 指标** | 机器人的估计和世界真值相差多少？ |
| **世界真值验收** | 脚本版 `steward demo` 和端到端测试检查 `World State` 中杯子是否由桌面支撑。内置厨房 Scenario 本身提供任务文本，控制台的结构化目标进度需要 Scenario 声明 `goal`。 |

真值查验与模型反馈可以对照阅读。实际模型任务采用的步骤，以该轮 Session 的工具记录为准。 [厨房任务代码走读](phase0-kitchen-代码走读.md) · [脚本真值验收](../../src/steward/cli.py#L486) · [结构化目标入口](../../src/steward/world/server.py#L234)

### 四种感知级别下的 Ego State 对象图

还是「把杯子放到桌上」。图的四条入口代表四种可选的感知配置，每次运行选其中一种。WorldSim 经机器人端口提供观测，Ego Runtime 在后台更新杯子和桌子的估计。Agent 的 `run_code` 使用同一套 Ego 工具读取估计、选目标和执行。 [四种感知配置](../../src/steward/phases.py#L14) · [Runtime 感知分流](../../src/steward/ego/runtime.py#L411)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 22, "rankSpacing": 30, "wrappingWidth": 220}}}%%
flowchart TB
    p0["phase0<br/>可见物体的带噪类别、相对位姿和包围盒"]
    p0m["phase0-misnamed<br/>同一检测流程，按配置改名<br/>例如 table → dinner table"]
    p1["phase1<br/>RGB、模拟深度和匿名实例掩码"]
    p1s["phase1-sam<br/>RGB 和模拟深度"]
    det["detections : 检测帧<br/>将相机相对位姿变换到机器人地图坐标"]
    sam["segmenter : SAM 3.1<br/>产生掩码和类别分数"]
    rgbd["frame : 带掩码的 RGB-D 帧<br/>深度反投影，测量几何并估计类别"]
    est["estimator : EgoEstimator<br/>跨相机、跨帧关联与融合"]
    tracks["cup / table : Track<br/>各自的 e: ID、类别概率、位姿与不确定度、最后观测时间"]
    body["selfFrame : 本体观测<br/>里程计、关节、夹爪"]
    es["es : SceneState（ego）<br/>机器人实体、物体估计、支撑与附着关系"]
    state["state : ego_state 摘要<br/>self、objects、currentSkill、感知状态"]
    program["program : run_code<br/>读取候选，必要时环顾后再查"]
    receipt["receipt : PredictionReceipt<br/>对选定目标预测 pick 或 place"]
    job["job : Job<br/>执行通过校验的收据，等待作业结果"]
    check["after : 放置后的 ego_state 摘要<br/>检查杯子 on、lastSeenAgoS 和 self.holding"]

    p0 --> det
    p0m --> det
    p1 --> rgbd
    p1s -->|"关键帧 RGB"| sam
    p1s -->|"模拟深度"| rgbd
    sam -->|"掩码与类别分数"| rgbd
    det --> est
    rgbd --> est
    est -->|"创建或更新"| tracks
    tracks --> es
    body -->|"读取快照时叠加可用的本体状态"| es
    es -->|"投影成工具输出"| state
    state --> program
    program -->|"ego_predict · 传入杯子或桌子的 e: ID"| receipt
    receipt -->|"skill_run · 传入收据 ID"| job
    job -->|"动作后的观测继续融合，再读状态"| check
```

**刷新与读取。** 后台感知循环按仿真时钟采样。带检测的模式融合带噪观测，RGB-D 模式根据掩码内深度恢复三维几何。SAM 分支在没有新关键帧或分割失败时可以只更新本体信息，物体估计仍可能停留在上次观测。读取 ES 时，Runtime 合入可用的较新本体状态，持在手里的杯子可随夹爪位姿推算。 [后台循环](../../src/steward/ego/runtime.py#L779) · [本体更新](../../src/steward/ego/estimator.py#L655) · [SceneState 快照](../../src/steward/ego/estimator.py#L5785)

**工具看到的信息。** `tools.ego_state({})` 读取的是 Runtime 从 `SceneState` 生成的摘要。下面是搬杯程序常用的字段。 [摘要实现](../../src/steward/ego/runtime.py#L1032)

| 数据 | 搬杯时可读到的信息 |
| --- | --- |
| `self` | 地图位置 `x`、`y`，朝向 `yawDeg`，关节 `joints`，以及当前持物 `holding`。 |
| `objects[]` | 已感知物体的 `id`、类别与置信度、场景角色、位置与尺寸、位置不确定度、存在置信度和 `lastSeenAgoS`。`on` 表示估计的支撑物 ID。 |
| 运行状态 | `t`、`version`、`currentSkill`、`perception`、最近移除的轨迹 `dropped` 和 `runtimeError`。机器人侧分割模式还提供 `segmentation` 统计。 |

**程序怎样选择下一步。** `ego_query` 可以按类别或角色找候选。视角不足时，程序可用 `ego_explore` 改变视野后再读 `ego_state`。`ego_observe` 返回当前相机的即时检测，轨迹融合仍由后台循环负责。作业结束后，Agent 可结合 `on`、`holding` 和观测时间判断是否需要再看一次。 [查询与即时观察](../../dsh/packages/dsh-tool-ego/src/index.ts#L55) · [环顾工具](../../dsh/packages/dsh-tool-ego/src/index.ts#L164)

Agent 可以把这些工具串在同一次 `run_code` 中，也可以根据上一段的结果再提交一段程序。一次 `phase0` 厨房运行中，第 11 次调用用 `ego_predict` 为杯子 `e:10` 和桌子 `e:3` 拿到收据 `rcpt-4`。第 12 次用 `skill_run` 等待放置完成，再用 `ego_state` 读到 `holding: null` 和杯子的 `on: "e:3"`。这些 `e:` ID 属于该次运行。这次运行的报告位于运行记录目录的 `benchmarks/steward-bot-phase0-all/runs/steward-bot-kitchen-phase0-s0-r2/a1/report.md`。

### 让搬杯程序跨任务复用

Agent 可以把「找杯子 → 抓取 → 放置 → 自查」整理成接受参数的程序，显式保存为 `recipe`。后续任务按名称取出代码，用本次观测所得的物体和目标参数运行。图中的 `move_cup_to_table` 是示例名称，同名代码更新和验证规则见[代码化策略与能力迭代](#代码化策略与能力迭代)。

<details>
<summary>补充插图：会话启动与搬杯核验</summary>

![Console 会话启动与临时 patch 的生成。](assets/steward-sim-console-patch-flow.png)

![搬杯示例：Ego Agent 根据自身观测核验，世界侧可通过真值独立检查结果。](assets/steward-ego-world-cup-example.png)

[会话启动插图提示词](assets/steward-sim-console-patch-flow.prompt.txt) · [概念图与搬杯插图提示词](assets/steward-ego-world-glossary.prompt.txt)

</details>

## 3. 部署与通信

对象图描述了一轮任务用到了哪些对象。部署图接着回答这些对象分别在哪个进程里，以及它们通过什么地址通信。

### 默认部署与进程分布

默认 `steward up` 在一台主机上运行。世界侧的 WCA、WorldSim 和 Observer 同属 `StewardHost` 的 Python 主进程。每台已注册的机器人有独立的 Python 子进程运行 Ego Runtime、Ego API 与 ES 视图渲染。Console 在浏览器运行，机器人和世界对话分别按轮启动独立的 Node.js Harness 进程。 [启动入口](../../src/steward/cli.py#L426) · [Harness 启动](../../src/steward/world/chat.py#L524)

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34, "subGraphTitleMargin": {"top": 6, "bottom": 14}}}}%%
flowchart TB
    UI["浏览器 · Steward Console"]
    WH["Node.js · World Harness<br/>world-task · 每轮世界对话"]
    EH["Node.js · Ego Harness<br/>ego · 每轮机器人对话"]

    subgraph HOST["Python 主进程 · StewardHost"]
        WCA["WCA :7400"]
        WORLD["WorldSim 与 Observer"]
        PORT["机器人端口 :7410"]
        WCA --- WORLD --- PORT
    end

    subgraph ROBOT["Python 子进程 · 每台已注册机器人"]
        API["Ego API :7420"]
        ER["Ego Runtime"]
        API --> ER
    end

    UI -->|"页面、对话、指标"| WCA
    WH -->|"编排世界"| WCA
    EH -->|"观察、预测、执行"| API
    PORT <-->|"观测、动作、遥测"| ER
```

<details>
<summary>补充插图：默认单机部署</summary>

![同一台主机上的浏览器、两套 Harness、StewardHost 与机器人运行时。](assets/steward-up-deployment-v2.png)

</details>

### 各部件如何启动

1. `StewardHost` 加载 Scenario，创建 WorldSim 并打开机器人端口。
2. `EgoSupervisor` 给机器人启动 Runtime 子进程，传入对应的机器人端口地址，再向 Host 登记子进程的 Ego API。
3. Host 启动 WCA、世界视图和物理步进。浏览器可打开 `/console`。
4. 启用自动派发时，Host 把场景预设任务交给机器人对话。配置 `--no-dispatch-task` 时，可由操作员手动下发。加载或重置 Episode 时，Host 按配置切换世界、管理 Runtime 并处理后续派发。 [总入口](../../src/steward/cli.py#L426) · [场景任务](../../src/steward/world/server.py#L299)

独立 World Harness 浏览器入口使用 `world` profile，默认端口 `3091`。DeepSeek、SAM 3.1 与新视角生成等服务独立部署，Harness 或 Runtime 根据配置连接。 [世界侧启动脚本](../../scripts/run-world.sh#L16) · [感知服务配置](../../config/perception-services.toml)

### 三个端口与 Observer 数据流

| 默认端口 | 谁监听 | 谁调用及用途 |
| --- | --- | --- |
| **7400 · WCA** | StewardHost | 浏览器读取 Console 页面和数据，World Harness 调用世界管理接口。 |
| **7410 · 机器人端口** | StewardHost | Ego Runtime 通过 `/sensors/*` 读取观测，通过 `/command` 发送动作，通过 `/telemetry` 上报 ES。 |
| **7420 · Ego API** | Ego Runtime 所在的子进程 | Ego Harness 请求观察、预测和执行，Console 后端也通过它转发 ES 视图。 |

`7410` 和 `7420` 是第一台机器人的默认端口。Observer 在世界进程收到遥测时读取真值并比较，遥测接口返回接收确认。评估指标通过 WCA 供 Console 和报告使用，明细写入运行目录的 `observer.jsonl`。 [端口配置](../../src/steward/cli.py#L985) · [机器人端口](../../src/steward/world/server.py#L628) · [评估写入](../../src/steward/observer/observer.py#L154)

### 跨机器仿真与实体机器人

**跨机器仿真。** 拆开运行 `steward world` 和 `steward ego` 时，Observer 随世界进程运行，Console 发起的 Harness 仍由世界侧启动。`ego --robot-url` 指向世界侧的机器人端口，`world --ego-api` 指向机器人侧服务。内置 HTTP 监听回环地址，跨机器连接需安排端口转发。 [独立启动](../../../steward.md#134-运行命令) · [HTTP 监听](../../src/steward/net.py#L77)

**实体部署设计。** 真实传感器和执行器由硬件抽象层接入，EH 继续经 Ego API 调用 ER。机载控制器按自己的时钟处理编码器和底盘反馈。外部评估可另接动作捕捉等设备取得近似真值。当前仓库里的 `steward cobot` 运行 MuJoCo 孪生。 [真机架构](steward-real-robot-architecture.md) · [Sim2Real 替换表](../../../steward.md#610-sim2real-替换表)

<details>
<summary>补充插图：实体机器人分层</summary>

![真机迁移设计。青色线为任务闭环，紫色线为机载控制器的直接反馈。](assets/steward-embodied-agent-modules-real-robot.png)

</details>

## 4. 代码结构与 Harness 插件

源码按两条路径组织。Python 负责推进世界、融合观测和执行动作。TypeScript 插件把机器人工具与世界工具分别接入 DeepSeek Harness。阅读时可以先定位负责的模块，再展开类图查对象关系。

### 机器人侧模块

| 要追踪的环节 | 从哪里读代码 |
| --- | --- |
| **观测与自我态** | `RobotLink` 从机器人端口读取观测。`EgoEstimator` 关联多帧物体轨迹并构建 ES。 [RobotLink](../../src/steward/ego/runtime.py#L171) · [状态估计](../../src/steward/ego/estimator.py) |
| **预测与技能** | `EgoRuntime` 持有 `Esim` 和 `SkillExecutor`。Runtime 保存并校验收据，执行器维护技能 `Job`，经本体模型与 RobotLink 发送动作。 [Runtime](../../src/steward/ego/runtime.py#L312) · [预测](../../src/steward/ego/esim.py) · [执行器](../../src/steward/ego/skills.py#L199) |
| **仿真机器人接入** | Ego API 把 HTTP 请求交给 Runtime。`EgoSupervisor` 按 Scenario 中注册的本体管理 Runtime 子进程。 [Ego API](../../src/steward/ego/server.py) · [EgoSupervisor](../../src/steward/cli.py#L321) |

按 S2／S1／S0 的分工，S2 是 Agent 的任务推理与程序编排，S1 是导航和抓放等技能执行，S0 是底层控制器根据反馈跟踪目标。Ego Runtime 提供 S1 以及感知和预测，仿真指令由 WorldSim 应用。 [分层控制与时间尺度](../../../steward.md#44-分层控制与时间尺度)

Ego Harness 的工具接口向模型暴露 S1 技能和当前会话获准的 S0 接口。分层执行时，S2 通过 Ego API 调用技能，S1 的 `SkillExecutor` 运行技能 Job 并向 S0 下发控制目标。S2 也可经 Ego API 直接调用获准的 S0 接口。两条路径均由 S0 的本体控制环跟踪目标。 [技能可见性与执行权限](#技能可见性与执行权限)

![Steward Ego 侧架构图，展示 Harness 工具接口、S1 技能执行、S2 直调 S0 的路径，以及 S0 本体控制。](assets/steward-ego-architecture.png)

图 · Steward Ego 侧架构（MuJoCo 仿真部署），参考 Grid Robotics《Envisioning Agentic Robotics》第 7 页 Figure 3。 [可编辑 SVG](assets/steward-ego-architecture.svg)

### 世界与实验侧模块

| 要追踪的环节 | 从哪里读代码 |
| --- | --- |
| **实验生命周期** | `StewardHost` 加载 Scenario，管理 Episode、时钟、WCA 和机器人端口。它持有 `HarnessChat`，并用浏览器 Console 展示双视图、计划、对话和指标。 [Host](../../src/steward/world/server.py) · [对话](../../src/steward/world/chat.py) · [Console](../../src/steward/world/console.py) |
| **资产、仿真与传感器** | `AuthoringService` 校验资产并组装 Scenario。`WorldSim` 推进物理和处理编辑，`SensorCameras` 生成仿真相机观测。 [场景与资产](../../src/steward/authoring/service.py) · [仿真](../../src/steward/world/sim.py) · [传感器](../../src/steward/world/sensor_cameras.py) |
| **感知评估与任务核对** | `Observer` 对齐 ES 与真值，统计召回、误检、位置与尺寸误差等指标，并可报告严重感知偏差。`goals.evaluate()` 和 `chores_check` 各自核对适用的任务目标。 [Observer](../../src/steward/observer/observer.py) · [场景目标](../../src/steward/world/goals.py) · [家务核对](../../src/steward/world/chores_check.py) |

### Steward 仿真主链的关键类

以下是源码层的类图。菱形表示持有与管理，普通箭头表示引用，虚线表示调用或数据依赖。

#### 世界侧与 Episode 生命周期

`StewardHost` 调用 `AuthoringService` 取得场景，加载 Episode 时更换 `WorldSim`。相机和 Observer 通过回调读取当前仿真。`HarnessChat` 为机器人和世界各维护一条对话记录，记录 profile 和 Session ID。 [场景加载](../../src/steward/world/server.py#L161) · [对话记录](../../src/steward/world/chat.py#L298)

<details>
<summary>展开世界侧类图</summary>

```mermaid
classDiagram
    direction LR
    class StewardHost {
        +load_episode(name)
    }
    class WorldSim {
        +world_state()
        +sensors(robot_id)
        +command(robot_id, cmd)
    }
    class Observer {
        +ingest(robot_id, ego)
        +report()
    }
    StewardHost *-- "0..1" WorldSim : 当前 Episode
    StewardHost *-- AuthoringService
    AuthoringService *-- AssetLibrary
    StewardHost *-- SensorCameras
    SensorCameras ..> WorldSim : 读取当前仿真
    StewardHost *-- Observer
    Observer ..> WorldSim : 读取真值
    StewardHost *-- HarnessChat
    HarnessChat *-- "0..*" _Agent : Console 会话状态
    StewardHost *-- "1..*" JsonServer : WCA 与各机器人端口
    EgoSupervisor ..> StewardHost : Episode 切换回调
    EgoSupervisor *-- "0..*" _EgoProcess : 按机器人管理子进程
```

</details>

#### 机器人运行时与技能作业

`EgoEstimator` 维护物体轨迹。ESim 根据估计生成计划，Runtime 校验并消费收据，`SkillExecutor` 启动对应 Job。两者使用同一个机械臂模型，仿真 Cobot 选用 `PiperArm`。 [运行时](../../src/steward/ego/runtime.py#L312) · [执行入口](../../src/steward/ego/runtime.py#L2142) · [PiperArm](../../src/steward/ego/cobot_arm.py#L122)

<details>
<summary>展开机器人运行时类图</summary>

```mermaid
classDiagram
    direction LR
    class EgoRuntime {
        +observe()
        +predict(skill, params)
        +run(receipt_id, owner)
    }
    class RobotLink {
        +sensors()
        +command(cmd)
        +telemetry(scene)
    }
    class SkillExecutor {
        +start(skill, receipt) Job
        +stop()
    }
    EgoRuntime --> RobotLink : 机器人端口客户端
    EgoRuntime *-- EgoEstimator
    EgoEstimator *-- "0..*" Track : 物体估计轨迹
    EgoRuntime --> "0..1" Segmenter : 可选分割
    EgoRuntime *-- Esim : 几何预测
    Esim --> Arm : 机械臂模型
    EgoRuntime --> Arm : 与 Esim 共用
    Arm <|-- PiperArm
    EgoRuntime *-- SkillExecutor
    SkillExecutor *-- "0..*" Job
    SkillExecutor --> RobotLink : 仿真时钟
```

</details>

#### WS 与 ES 的场景数据模型

`WorldSim` 导出 `mode="world"` 的 WS，`EgoEstimator.to_scene()` 构建 `mode="ego"` 的 ES。`SceneState` 用实体、关系和空间层表达场景，`Est` 可以为类别、位姿等变量携带不确定度及观测元数据。 [SceneState](../../src/steward/scene/schema.py#L377) · [WS 导出](../../src/steward/world/sim.py#L939) · [ES 构建](../../src/steward/ego/estimator.py#L5785)

<details>
<summary>展开场景数据类图</summary>

```mermaid
classDiagram
    direction LR
    class SceneState {
        mode
        version
        stamp
        self_id
    }
    class Est {
        value
        unc
        t
        src
    }
    SceneState *-- "0..*" Entity : entities
    SceneState *-- "0..*" Relation : relations
    SceneState *-- SpatialLayers : layers
    Entity --> RigidTree : body 的刚体分支
    Entity --> Deformable : body 的可变形分支
    Entity --> Est : 类别、位姿与状态变量
    RigidTree *-- "0..*" Link : links
    RigidTree *-- "0..*" Joint : joints
    Joint --> Est : 类型、原点与关节状态
```

</details>

### DSH 的 Profile 与工具插件

Profile 声明要装载的 bundles。Bundle 是带配置声明的 npm 包，例如 `dsh-bundle-ego`。其 patch 列出 Cordis 要加载的服务、工具和守卫。配置按 bundle、profile patch、home patch、命令行 patch 的顺序叠加，由 Cordis 用最终配置加载插件。 [配置层说明](../../../docs/architecture.md#profiles-and-bundles) · [Steward 的配置加载走读](steward-dsh-config-loading.md)

`ego` 装载机器人 bundle。世界侧的 `world-task` 和 `world` 装载世界 bundle。两侧复用 DSH 的模型适配、Agent Loop 和会话机制。Ego bundle 禁用继承来的通用 shell、文件和网页等工具，并装载机器人收据守卫、失败反思与能力库。 [安装脚本](../../scripts/setup-dsh-profiles.sh) · [Ego bundle](../../dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [世界 bundle](../../dsh/packages/dsh-bundle-world/cordis.patch.yml)

<details>
<summary>展开 Profile 与 Cordis 加载类图</summary>

图中的 DSH 类型以 Steward 锁定的 `0.2.1-rc.3` 为准。加载器将 bundle 和各层 patch 合成为 `EntryOptions`，再按 npm 模块入口装载插件。 [依赖版本](../../dsh/package.json#L17) · [Profile 解析](../../../packages/boot/app-boot/src/profile.ts#L74)

```mermaid
classDiagram
    direction TB
    class DshProfileManifest {
        <<interface>>
        bundles
    }
    class DshBundleManifest {
        <<interface>>
        patch
    }
    class Profile {
        <<interface>>
        name
        layers
        patches
    }
    class ProfileLayer {
        <<interface>>
        packageName
        patchPaths
        patches
    }
    class PatchOptions {
        <<interface>>
        id
        insert
        config
    }
    class EntryOptions {
        <<interface>>
        id
        name
        config
    }
    class Context
    class Loader
    class Entry

    DshProfileManifest ..> Profile : loadProfile 解析
    DshBundleManifest ..> ProfileLayer : 解析已安装的 bundle
    Profile --> "0..*" ProfileLayer : layers
    Profile --> "0..*" PatchOptions : profile patch
    ProfileLayer --> "0..*" PatchOptions : bundle patch
    PatchOptions ..> EntryOptions : 按层合并，生成生效配置
    Context --> Loader : Cordis 插件加载服务
    Loader --> "0..*" Entry : 加载插件节点
    Entry --> EntryOptions : options
    Entry --> Context : 插件作用域
```

</details>

### DSH 的 Agent、Session、Tool 和 Skill

headless 入口经 `ctx.agents` 创建或恢复 Agent。Agent 驱动本轮任务，Session 持久化消息和工具事件。续聊按 ID 恢复 Session，每轮进程按 profile 和当前会话条件重新注册工具。 [Agent 与工厂](../../../docs/subsystems/core.md#creation-and-ownership) · [会话与持久化](../../../docs/subsystems/session.md)

| 概念 | 搬杯时的用途 |
| --- | --- |
| **DSH Skill** | Agent 可用 `skill` 工具读取操作说明，例如已配置的 `SKILL.md`。 |
| **DSH Tool** | 有参数与执行函数。比如 `ego_predict` 请求预测，`skill_run` 提交收据并启动作业。 |
| **机器人运动技能** | `pick`、`place`、`navigate` 等，由 Ego Runtime 的执行器落实。 |
| **Capability** | 能力库存放的可复用编排代码，可作为单个 `skill` 或组合式 `recipe` 保存。 |

<details>
<summary>展开 Agent、Session、Tool 与 Skill 类图</summary>

锁定版用 `ToolRuntime` 实现 `ctx.tools`。当前仓库的 DSH 源码在这个服务位置使用 `ToolsService`。`skill` 工具通过 `ctx.skills` 读取供 Agent 决策的说明。 [工具服务](../../../packages/core/tools/src/index.ts#L99) · [技能工具](../../../packages/skill/tool-skill/src/index.ts) · [技能注册表](../../../packages/skill/skill/src/index.ts)

```mermaid
classDiagram
    direction TB
    class AgentRegistry {
        create()
        resume()
    }
    class AgentFactory {
        <<interface>>
    }
    class AgentLoop
    class Agent {
        <<interface>>
        id
        session
    }
    class ReactLoopAgent
    class SessionStore
    class Session
    class SessionEvent {
        <<type>>
    }
    class ToolRuntime {
        register(tool)
        schemas()
    }
    class ToolDefinition {
        <<interface>>
        name
        parameters
        execute()
    }
    class skillTool {
        <<object>>
    }
    class SkillRegistry
    class SkillProvider {
        <<interface>>
    }
    class FileSystemSkillProvider
    class SkillDefinition {
        <<interface>>
        name
        content
    }

    AgentRegistry --> AgentFactory : 委托创建与恢复
    AgentLoop ..|> AgentFactory
    AgentLoop ..> ReactLoopAgent : 创建或恢复
    ReactLoopAgent ..|> Agent
    Agent --> Session : session
    SessionStore --> Session : 管理已加载会话
    Session --> "0..*" SessionEvent : 保留追加事件
    ReactLoopAgent ..> ToolRuntime : 经工具调度执行
    ToolRuntime --> "0..*" ToolDefinition : 管理注册工具
    skillTool ..> ToolDefinition : skill 工具实例
    skillTool ..> SkillRegistry : 按名读取说明
    SkillRegistry --> "0..*" SkillProvider : 查询已注册的来源
    FileSystemSkillProvider ..|> SkillProvider
    SkillRegistry --> SkillDefinition : 返回技能正文和元数据
```

</details>

### Steward 工具与 HTTP 客户端

`dsh-tool-ego` 注册的机器人工具调用 `ctx.ego`，由 `EgoRuntimeClient` 发出 Ego API 请求。世界工具调用 `ctx.world`，由世界客户端请求 WCA。以 `skill_run` 为例，Ego API 将 Python `Job` 转成 JSON，TypeScript 侧用 `SkillJob` 表达返回值。 [机器人工具](../../dsh/packages/dsh-tool-ego/src/index.ts#L417) · [Ego 客户端](../../dsh/packages/dsh-ego-runtime-client/src/index.ts) · [世界客户端](../../dsh/packages/dsh-world-client/src/index.ts)

<details>
<summary>展开 Steward 工具与客户端类图</summary>

```mermaid
classDiagram
    direction LR
    class egoTools {
        <<function>>
    }
    class worldTools {
        <<function>>
    }
    class ToolDefinition {
        <<interface>>
    }
    class EgoService {
        <<abstract>>
    }
    class WorldService {
        <<abstract>>
    }
    class PredictionReceipt {
        <<interface>>
    }
    class SkillJob {
        <<interface>>
    }
    egoTools ..> ToolDefinition : 返回机器人工具定义
    worldTools ..> ToolDefinition : 返回世界工具定义
    egoTools ..> EgoService : 通过 ctx.ego 注入
    worldTools ..> WorldService : 通过 ctx.world 注入
    EgoService <|-- EgoRuntimeClient
    WorldService <|-- WorldApiClient
    EgoService ..> PredictionReceipt : 预测结果
    EgoService ..> SkillJob : 执行与查询结果
    EgoRuntimeClient ..> EgoRuntime : HTTP Ego API
    WorldApiClient ..> StewardHost : HTTP WCA
```

</details>

### 技能可见性与执行权限

以 G1 的 `pick` 为例。Ego Runtime 通过 `GET /ego/control` 报告当前本体支持的技能、直控和读取接口。Ego 工具插件加载时读取这份声明，将本体的技能集合与当前任务模式的预测枚举求交集，并按已加载的工具提供方、部署条件、profile 开关及会话权限筛选入口。如果交集包含 `pick`，插件把它放进 `ego_predict.skill` 的参数枚举。有效能力声明的交集为空时，预测和新技能执行入口都不注册，作业查询还可按路由独立开放。 [Ego API 能力描述](../../src/steward/ego/server.py#L39) · [工具筛选和注册](../../dsh/packages/dsh-tool-ego/src/index.ts#L40)

**图 · 一轮会话的工具目录如何生成**

```mermaid
flowchart TB
    runtime["Ego Runtime<br/>本体技能、S0 接口、作业查询"]
    launch["Ego profile 与临时 patch<br/>工具提供方、任务模式、部署条件、会话权限"]
    register["Ego 工具插件<br/>取 S1 技能交集，筛选并注册工具"]
    scope["Harness<br/>当前 Agent 作用域的工具定义"]
    request["默认 PTC 模型请求<br/>顶层 run_code，系统提示 tools:sdk"]
    execute["run_code 运行时<br/>通过本轮工具绑定派发"]
    report["steward_tool_catalog<br/>会话与回合 ID、分组、预测选项、权限"]
    console["Console<br/>展示同一会话的工具目录"]
    runtime -->|GET /ego/control| register
    launch --> register
    register --> scope
    scope --> request
    scope --> execute
    scope --> report
    report --> console
```

默认 Ego PTC 的模型请求只在顶层公开 `run_code`。同一请求的系统提示把本轮工具写成 `tools:sdk` 的 TypeScript 声明，S2 在首次调用前就能看到 `tools.ego_predict` 的参数及 `pick` 等选项，并在程序内使用这些绑定。在 PTC 模式把 `ego_state` 当作顶层函数会得到 `UNKNOWN_TOOL`；native 模式则通过请求的顶层工具 schema 提供可调用接口。 [工具可见性规格](../../openspec/changes/unify-ego-harness-tool-registration/specs/ego-tool-visibility/spec.md#requirement-按当前机器人会话提供任务目录)

Console 的工具目录来自同一 Agent 作用域。上报器在 `agent/request` 读取 `ctx.tools.schemas(agent)`，经 `steward_tool_catalog` 上报工具分组、调用方式、预测枚举和只读标记。后端按会话与回合校验，屏蔽迟到的旧轮上报。收到上报前显示本体预览，收到后按当前会话区分已开放、未开放与已确认空目录。一级栏目依次为「感知与核验」「S1 技能」「S2 能力库」「S0 直控」。能力库程序另按会话显示读取权限和已识别的运动限制。 [会话目录上报](../../dsh/packages/dsh-ego-runtime-client/src/session-tools.ts) · [Console 接收](../../src/steward/world/chat.py#L1171) · [能力库详情](../../openspec/changes/unify-ego-harness-tool-registration/design.md#console-的-s2-能力库)

**图 · 普通会话与保护复查中的抓取**

```mermaid
sequenceDiagram
    participant M as S2 模型
    participant P as run_code 程序
    participant H as Harness 工具分派
    participant R as Ego Runtime
    alt 普通会话开放预测与执行
        H-->>M: SDK 声明 ego_predict 与 skill_run
        M->>P: 提交一段 run_code 程序
        P->>H: tools.ego_predict，skill 为 pick
        H->>R: 预测当前观测中的抓取目标
        R-->>H: 返回预测与收据
        H-->>P: 交回预测结果
        opt 程序依据结果提交收据
            P->>H: tools.skill_run
            H->>H: 校验收据与风险
            H->>R: 策略放行后提交执行
            R->>R: 复核收据与控制权
            R-->>H: 返回作业结果或拒绝原因
            H-->>P: 交回执行结果
        end
    else 保护复查回合
        H-->>M: SDK 保留获准的读取与预测，撤下运动入口
        M->>P: 提交观察程序，或复用已取回的能力
        opt 旧程序尝试调用撤下的运动接口
            P->>H: tools.skill_run
            H-->>P: 本轮没有该绑定，调用无法下发
        end
    end
```

保护复查可以保留 `ego_state`、`ego_observe`、`skill_status` 和获准的 S0 状态读取，有预测选项时也可保留 `ego_predict`。复查移除 `ego_explore`、`skill_run`、`body_stop` 和 S0 运动绑定。普通会话中的 `skill_run` 即使可见，仍须提交有效收据并通过执行时的控制权校验。 [复查与执行限制](../../openspec/changes/unify-ego-harness-tool-registration/specs/ego-tool-visibility/spec.md#requirement-s1-按能力提供预测选项和执行入口)

### 共享机器人工具与本体适配

图 3 的原则是让多种环境共享工具和调用语义，由适配器转换各环境的原生命令。Steward 在 XLeRobot 与固定底座 PiPER 上共用 S0 末端位姿请求和反馈。能力描述声明两种本体支持的运动形式和已知约束，适配器根据当前本体模型检查目标是否可达。 [Yuan 等人，§2.2 图 3](https://arxiv.org/pdf/2611.01560v2#page=6)

```mermaid
flowchart LR
    S2["S2 · 查询能力并编排任务"] --> API["ctx.ego / Ego API"]
    API --> S1["S1 · 校验预测收据并执行技能"]
    API --> S0["S0 · 校验直调权限并确认到位"]
    S1 --> SkillRobot["SkillRobot · 观测与原子命令"]
    S0 --> Adapter["BodyControl · 位姿求解与实测反馈"]
    Adapter --> XLe["XLeRobotS0 · 平面 TCP"]
    Adapter --> PiPER["PiperS0 · 六轴 TCP"]
    XLe --> Port["RobotLink / 机器人端口"]
    PiPER --> Port
    SkillRobot --> Port
```

| 要追踪的环节 | 接口与职责 |
| --- | --- |
| **S2 能力发现** | Ego API 的 `capabilities` 提供本体、机械臂、相机、技能、S0 接口及 TCP 约束。`ego_capabilities` 供 S2 查询会话中的有效描述。 [技能可见性与执行权限](#技能可见性与执行权限) |
| **S0 统一请求与反馈** | `body_set_pose` 接收底座坐标系下的 `position: [x, y, z]`（米，前／左／上）和 `orientation: [w, x, y, z]`（单位四元数，末端坐标系转到底座坐标系）。Runtime 校验任务控制权和运动状态，收到编码器到位确认后返回 `state: reached`、实测 `pose`、时间戳和夹爪状态。当前末端位姿可从 `ego_gripper_pose.tcp_pose` 读取。家具附近的抓放与避障由 S1 负责。 [S0 实现](../../src/steward/ego/runtime.py#L3654) · [位姿格式与迁移](../../../docs/upgrade-guide/v0.2.2-alpha.2/steward-s0-tcp-pose/guide.zh.md) |
| **本体适配器** | XLeRobot 和固定底座 PiPER 使用相同的 TCP 请求与反馈格式，各自检查可达范围。PiPER 的原生关节调试需开启 `allowDirectS0`。G1 支持双臂选择与共用升降柱，`body_execute_rab_actions` 还要求仿真按需推进（`--freeze-idle`），且物理步长能整分 50 ms。调用时需携带同次观测的 Episode、步号和时间。 [XLeRobot 适配器](../../src/steward/ego/xlerobot_arm.py) · [PiPER 适配器](../../src/steward/ego/piper_motion.py) · [S0 开放条件](../../openspec/changes/unify-ego-harness-tool-registration/specs/ego-tool-visibility/spec.md#requirement-本体直控按构型和稳定部署条件开放) |

**预测与执行交接。** S2 用 `ego_predict` 请求导航或抓放计划，再交给 `skill_run` 执行。以 XLeRobot 放置为例，规划阶段为底盘停靠误差保留余量。底盘停稳后的实测位置若超出收据验证范围，S1 停止下探、保持夹持，返回 `dock-outside-receipt`、`measuredBasePose` 和 `releaseExecuted: false`。S2 刷新观测后重新规划。放置后的落点由 `ego_verify_placement` 根据释放后的新观测独立核验。 [S1 运动策略](../../src/steward/ego/xlerobot_arm.py#L189) · [执行失败反馈](../../src/steward/ego/skills.py#L738) · [落点核验](../../src/steward/ego/verification.py)

两种本体的统一 S0 接口已在 MuJoCo 验证。切换到真机时，验收目标是保留同一段 S2 程序的调用语义，替换设备侧适配并验证坐标标定、控制反馈及停止行为。 [真机侧架构](steward-real-robot-architecture.md#从仿真换到真机)

### 代码化策略与能力迭代

PTC（Programmatic Tool Calling）让 Agent 把观察、条件判断、预测、执行与自查编排进同一段 `run_code` 程序。程序可在一次模型调用之后连续发出多个工具调用，嵌套工具仍要经过各自的守卫。 [代码化策略走读](steward-code-as-policy.md) · [Ego 收据守卫](../../dsh/packages/dsh-robot-safety/src/index.ts)

1. **本轮编排。** Agent 可用 `capability_list` 查目录、用 `capability_get` 按名称取回代码，再向程序传入本轮工具绑定和当前观测得到的参数。保存与读取程序不增加顶层工具、SDK 函数或 S1 选项。保护复查能读取程序时，受限的子调用仍由本轮作用域拦截。 [能力复用规格](../../openspec/changes/unify-ego-harness-tool-registration/specs/ego-tool-visibility/spec.md#requirement-s2-可发现复用并改进自己保存的-capability)
2. **显式保存。** `capability_save` 将可复用代码写到机器人自己的 `DSH_HOME/steward-capabilities/`。保存的程序通过参数接收对象和位置。同名保存时，代码变化才增加版本、重置为 `candidate`，并重新开始本版本的运行统计。
3. **复用计分。** 取回代码的 `run_code` 无错误结束记一次成功。默认在两个不同 run 中成功标为 `verified`，连续三次失败标为 `deprecated`。`capability_delete` 可将记录连同原因移到 `forgotten/`。世界里的任务结果仍由观测或实验真值核对。 [保存与计分实现](../../dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

<details>
<summary>补充插图：运行拓扑、插件组装与能力迭代</summary>

```mermaid
flowchart TB
    User["操作员"] --> Console["Console 控制台"]
    Console -->|"任务对话 / 场景与时钟控制"| Host["StewardHost 世界与实验管理"]
    Host -->|"派发或转发机器人任务"| EH["Ego Harness 机器人智能体"]
    Host -->|"转发世界编排指令"| WH["World Harness 世界智能体"]

    subgraph Robot["机器人侧（仅见传感器与 ES）"]
        EH -->|"Ego API"| ER["Ego Runtime 机器人运行时"]
        ER --> ESim["ESim 动作预测与收据"]
        ER --> Skills["SkillExecutor 技能执行"]
    end

    subgraph World["世界与实验侧（持有世界真值 GT）"]
        WH -->|"WCA"| Host
        Host --> Authoring["Authoring 资产与场景构建"]
        Host --> Sim["WorldSim 物理仿真"]
        Observer["Observer 感知评估"]
        Goals["场景目标进度（如已声明）"]
    end

    Sim -->|"相机与本体观测（机器人专用端口）"| ER
    Skills -->|"底盘 / 手臂 / 夹爪指令"| Sim
    ER -->|"ES 单向遥测与视图帧"| Host
    Host -->|"ES 快照"| Observer
    Sim -->|"世界真值 GT"| Observer
    Sim -->|"世界真值 GT"| Goals
    Observer -->|"感知指标与严重偏差告警"| Host
    Goals -->|"目标进度"| Host
```

![Ego Agent、Ego Runtime 和 WorldSim 的感知与动作闭环。](assets/steward-agent-runtime-overview.png)

![Steward 架构实现图](steward-architecture.png)

![单机器人视角下的 Steward 插件与进程关系。](../imagegen/steward-architecture-v2.png)

![Steward 程序能力分层与版本迭代。](steward-capability-layers-and-skill-iteration.png)

</details>

## 5. 仿真运行案例

搬杯展示了单次任务如何闭环。下面三个案例分别看世界怎样建立、运行中的变化如何被机器人发现，以及同一套工具如何支撑多阶段任务。

### World Harness 建一个新厨房

在 `llm-kitchen` 验收中，操作员描述房间和家具布局，World Harness 复用杯、碗、盘和机器人资产，并通过 `asset_create`、`scene_compose` 和 `scenario_save` 建场。加载 Scenario 后，可沿前面的 Console 路径把任务交给 Ego Harness。 [验收记录](../../../steward.md#135-已验证) · [世界工具实现](../../dsh/packages/dsh-tool-world/src/index.ts)

### 机器人没看见杯子被挪走

实验员可让 World Harness 经 `world_edit` 移动未被夹持的杯子。World State 立刻反映新位置，视线受挡时 ES 仍可能保留旧估计。Ego Runtime 获得新观测后更新轨迹，Observer 可以比较前后的感知误差。 [世界编辑接口](../../dsh/packages/dsh-tool-world/src/index.ts) · [Observer 实现](../../src/steward/observer/observer.py)

### phase0-chores 家务循环

`steward up` 默认加载 `phase0-chores`。每轮包括餐桌排列、餐边柜整理与双抽屉对调。感知 Phase 单独选择，`phase0` 使用遵循可见范围和遮挡的带噪检测。 [场景定义](../../src/steward/authoring/service.py) · [感知配置](../../src/steward/phases.py)

同一厨房可交给 `steward chores` 脚本，或交给 Ego Harness 编排。两者使用同一套 Ego API、收据和技能执行。脚本连接到常驻仿真时，用 `--no-dispatch-task` 启动 `steward up`，让脚本承担任务编排。 [运行命令](../../../steward.md#134-运行命令) · [家务代码](../../src/steward/chores.py)

脚本会在每个阶段结束后用 `chores_check` 核对真值。例如双抽屉对调需要确认两边物品集合交换且抽屉关好。循环模式可在遇到可移动阻挡时清障重试，反复失败时先自我诊断，再按结果继续或告警。 [阶段核对](../../src/steward/world/chores_check.py) · [自我诊断](../../src/steward/diagnosis.py) · [家务流程图解](phase0-chores-流程图.md)

<details>
<summary>展开三阶段流程与两种编排方式的时序</summary>

```mermaid
%%{init: {"theme": "default", "themeVariables": {"background": "#ffffff"}, "themeCSS": "& { background-color: #ffffff; }"}}%%
flowchart TB
    Start["加载 phase0-chores 场景"] --> World["WorldSim 启动厨房仿真"]
    World --> Explore["启动家务循环 · 机器人环顾建图"]
    Explore --> A

    subgraph Task["家务编排 · 每轮三个阶段"]
        direction LR
        A["① 餐桌排列：五件餐具按占地从小到大排成一排"]
        B["② 餐边柜整理：三碗由大到小套叠，两杯并排置于一侧"]
        C["③ 双抽屉对调：借台面暂存交换两抽屉物品并关好"]
        A --> B --> C
        C -->|"下一轮（基于当前现场继续）"| A
    end

    subgraph Ego["机器人侧 · Ego Runtime"]
        direction LR
        ES["融合观测更新 ES 与场景角色"]
        Predict["ESim 预测可达性、阻挡与风险"]
        Execute["核验收据后执行技能 Job"]
        Predict --> Execute
    end

    World -->|"相机观测与本体状态"| ES
    ES -->|"Ego API · 状态摘要"| Task
    Task -->|"Ego API · 预测并提交收据"| Predict
    Execute -->|"底盘 / 手臂 / 夹爪指令"| World
    Task -->|"发布轮次、阶段、微观步骤与诊断"| Console["控制台 · 计划卡片与双视图"]
    Task -->|"阶段完成后触发核对"| Check["阶段真值核对 chores_check"]
    World -->|"World State 真值"| Check
```

```mermaid
%%{init: {"theme": "default", "themeVariables": {"background": "#ffffff"}, "themeCSS": "& { background-color: #ffffff; }"}}%%
sequenceDiagram
    actor User as 操作员
    participant UI as Console 控制台
    participant Host as StewardHost / WCA
    participant WH as WH · world-task
    participant LLM as 大语言模型服务
    participant Sim as WorldSim
    participant ER as Ego Runtime
    participant EH as EH · ego
    participant CLI as steward chores 脚本

    User->>Host: 启动并加载场景（如 phase0-chores）
    Host->>Sim: 编译场景并推进物理时钟
    opt 可选：自然语言修改或构建场景
        User->>UI: 输入世界编辑指令
        UI->>Host: 转发世界对话
        Host->>WH: 启动本轮 world-task 进程，新建或恢复 Session
        WH->>LLM: 发送指令与世界工具定义
        LLM-->>WH: 返回世界工具调用（如 world_edit）
        WH->>Host: 经 WCA 修改场景（不通知机器人）
        Host->>Sim: 应用实体移动 / 新增 / 删除
    end

    Sim-->>ER: 传感器观测（按所选 Phase 提供检测或 RGB-D）
    ER->>ER: 融合观测更新 ES

    alt 入口 A：确定性家务脚本（--no-dispatch-task）
        User->>CLI: 运行 steward chores
        CLI->>ER: 经 Ego API 请求环顾（/ego/explore）
        loop 餐桌排列 → 餐边柜整理 → 双抽屉对调
            loop 阶段内各项动作
                CLI->>ER: 查询 ES 摘要并请求 ego_predict
                ER-->>CLI: 返回风险评估、阻挡信息与预测收据
                CLI->>ER: 风险可接受时提交收据执行（/skill/run）
                ER->>Sim: 下发执行器指令
                Sim-->>ER: 返回新观测并更新 ES
            end
            CLI->>Host: 阶段结束后读取 /wca/scene 真值
            Host-->>CLI: 返回 World State 供 chores_check 核对
        end
    else 入口 B：Ego Harness 模型驱动（主机自动派发或控制台下发）
        Host->>ER: 通过 Ego API 取得机器人控制权
        Host->>EH: 启动本轮 ego 进程，新建或恢复 Session
        loop 观察、编程编排与验证
            EH->>LLM: 发送任务、会话上下文与 PTC 工具说明
            LLM-->>EH: 返回 run_code（组合观测、预测、执行与能力库）
            EH->>ER: 经 Ego API 查询状态、申请收据并执行技能
            opt 执行通过校验的收据
                ER->>Sim: 下发执行器指令
                Sim-->>ER: 返回新观测并更新 ES
            end
            ER-->>EH: 返回观测与技能结果，必要时触发失败反思
        end
    end

    loop 控制台独立刷新
        UI->>Host: 请求状态、评估指标与双视图帧
        Host->>ER: 转发机器人 ES 视图帧请求
        ER-->>Host: 返回机器人侧渲染的 ES 帧与计划状态
        Host-->>UI: 返回 World State 帧、ES 帧、Observer 与目标进度
    end
```

</details>

## 6. 原型进展与演进边界

当前仿真已经连接任务推理、观测与执行。理解实验结果时，要结合所选感知级别、本体和世界侧验收方式。 [实现记录](../../../steward.md#13-implementation-progress)

| 维度 | 当前机制与限制 |
| --- | --- |
| **感知** | 支持 `phase0`（带噪检测）、`phase0-misnamed`（类别混淆）、`phase1`（RGB-D 与匿名掩码）和 `phase1-sam`（RGB-D 与 SAM 3.1 关键帧分割）。移动本体有头部和近距广角相机。远程分割等待期间，系统可以暂停仿真时钟。 [感知与定位说明](steward-perception-models-and-object-localization.md) · [SAM 接入](../../../steward.md#1377-sam-31-接入phase1-sam) |
| **本体与动作** | 仿真注册表包含 AgiBot G1、`steward-bot`、`cobot-magic`、`agilex-usd`、固定底座 PiPER 和 XLeRobot。工具注册、默认 PTC 请求与 Console 会话目录已有验证。真实模型在 G1 搬杯与原版招待场景中的完整物理任务结果仍待验收。 [本体注册表](../../src/steward/embodiments.py) · [工具注册与任务验收](../../openspec/changes/unify-ego-harness-tool-registration/validation.md#真实模型与物理结果) |
| **预测与扰动** | ESim 使用几何规划和启发式风险评分。当前世界编辑支持操作员发起的移动、增删。接触动力学推演和自动触发扰动属于后续设计。 [ESim 设计](../../../steward.md#43-esim自我仿真) · [动态扰动设计](../../../steward.md#613-交互式动态扰动) |
| **长时任务、多机与实机** | 已有任务反思、能力复用、部分场景自救和控制台接管。通用的子目标进度、状态变化触发重规划和中断后续做仍待补齐。多机器人通信与实体部署见路线图。 [任务进度与完成判据](系统探索的关键问题.md#系统怎样维护对世界和任务进度的认识) · [路线图](../../../steward.md#11-分阶段路线图) |

## 7. 继续阅读

- [Steward 概览与阅读指南](Steward-概览与阅读指南.md)串联研究定位、真机与数字孪生、记忆和实验设计。
- [Steward 逻辑链](steward-逻辑链.md)概括 S2／S1／S0 分工及后续方向。
- [机器人代码走读](steward-code-walkthrough.md)追踪 CLI、感知、预测收据与动作落地。
- [代码化策略与能力积累](steward-code-as-policy.md)展开 `run_code`、`ctx.ego` 和能力库计分。
- [感知与定位说明](steward-perception-models-and-object-localization.md)介绍四种感知配置、反投影和轨迹融合。
- [搬杯](phase0-kitchen-流程图.md)、[家务](phase0-chores-流程图.md)和[拼图](puzzle-greatwall-流程图.md)流程图分别展示单次任务、多阶段循环与跨任务复用。
