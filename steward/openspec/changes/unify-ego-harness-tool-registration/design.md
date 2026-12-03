# S2 完成机器人任务时的工具与注册条件

## 整体怎么实现

这套机制适用于所有通过 Ego Runtime 接入 Ego Harness 的机器人。每种机器人报告自己会什么，Harness 用同一套规则决定 S2 本轮能看到和调用什么。下面用 G1 把启动到调用的过程走一遍，再通过 XLeRobot、PiPER 和无直控适配器的构型验收不同能力声明。

### 先启动机器人，再启动 S2

1. **`steward up` 先把机器人放进仿真。** 例如选 `--scenario phase0-rab-host-guests-original --body agibot-g1`，World Host 读取会客场景的房间、物件和机器人初始位置，把 G1 的 MuJoCo 模型装进场景。G1 模型默认来自随项目提供的 `assets/agibot-g1/g1.zip`，也可用 `STEWARD_AGIBOT_G1_MJCF` 指定本地模型包。默认端口 `7410` 负责给机器人程序提供传感器数据、接收控制命令，`7400` 提供 Console。[场景装载](../../../src/steward/world/server.py) · [G1 模型来源](../../../src/steward/assets/agibot_g1.py)
2. **Steward 再为这台机器人启动 Ego Runtime。** `steward up` 依据本体登记表，给 G1 启动独立的 `steward ego` 进程。它连上 `7410`，确认接的是 G1，加载 G1 的机械臂和直控适配器，维护机器人自己看到的状态，并在 `7420` 提供 Ego API。这时即使还没发任务，也能用 `GET /ego/control` 查看能力。[启动进程](../../../src/steward/cli.py) · [本体登记表](../../../src/steward/embodiments.py) · [本体适配器](../../../src/steward/ego/bodies.py)
3. **发任务时，Console 用 `ego` profile 启动 S2。** Profile 是启动机器人助手时用的一套配置。Console 用 `dsh --profile ego` 启动这一轮助手，传入当前机器人的 Ego API 地址。保护复查还会传入只读设置。Profile 装上连接机器人的客户端、工具插件、运动安全检查和能力库，并把模型的调用方式设为 `run_code`。[启动与会话设置](../../../src/steward/world/chat.py) · [Ego profile 配置](../../../dsh/packages/dsh-bundle-ego/cordis.patch.yml)

### 能力和技能分别从哪里来

| 内容 | 来源 |
|---|---|
| 本体能力，例如有什么相机、机械臂和 S0 直控接口 | 相机和机械臂信息来自 Ego Runtime 当前使用的本体模型、估计器和适配器。Ego API 把它们与实际存在的接口合并，例如 G1 的 `AgiBotG1S0` 提供升降柱直控，再随 `GET /ego/control` 返回。 |
| 内置 S1 技能，例如 `navigate`、`pick`、`place` | 来自 Steward 的 Python 技能实现。Ego Runtime 启动时用当前本体和机械臂初始化规划器，再报告它支持的技能。比如 `pick` 的规划逻辑写在 `ego/esim.py`，规划时使用当前机械臂模型和现场观测。启用装配功能时，Runtime 也会使用装配的公开技能表。 |
| S2 保存的可复用程序 | 来自机器人 Harness home 下的 `steward-capabilities/`。S2 先在 `run_code` 里用已有工具完成一段操作，调用 `capability_save` 后，后续会话可用 `capability_get` 取回，再传入本轮的工具和参数。 |

G1 模型包解决的是“机器人有什么关节、夹爪和相机、怎样在 MuJoCo 里动”。Steward 的规划器解决的是“怎样用这个本体抓取”。Ego profile 再决定怎样把这些操作交给 S2 用。这三部分各自有明确的加载入口。[Ego 能力接口](../../../src/steward/ego/server.py) · [技能声明](../../../src/steward/ego/runtime.py) · [内置规划](../../../src/steward/ego/esim.py) · [S2 能力库](../../../dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

### S2 怎样从 System Prompt 知道可以调用什么

以 `pick` 为例，从机器人报告能力到 S2 发起调用，依次经过下面几步：

1. **机器人报告支持什么。** `GET /ego/control` 的 `capabilities.skills` 包含 `pick`，说明当前本体支持抓取。Ego 工具插件结合任务模式，把 `pick` 写成 `ego_predict` 的 `skill` 参数可选值，并把这份工具定义注册到 Harness。
2. **Harness 在发请求前生成两份信息。** 默认 `ego` profile 下，模型请求的顶层工具列表只公开 `run_code`。同一个请求的 **System Prompt** 里有一段叫 `tools:sdk` 的工具说明，由当前 agent 可见的工具定义生成，列出在程序里能调用的函数、参数和可选值。S2 在这里看见 `tools.ego_predict`，也在这里知道 `skill` 可以填 `pick`。
3. **S2 用说明写程序，Harness 接住实际调用。** S2 调用顶层的 `run_code`，在程序里写 `tools.ego_predict({ skill: "pick", target: 杯子ID })`。Harness 通过当前会话的工具绑定将它转发给 Ego Runtime。预测得到可用收据后，程序才调用 `tools.skill_run`，由执行端再检查收据与控制权。

进入保护复查后，下一次模型请求会按复查权限重新生成工具说明，有获准的预测选项时仍列出 `ego_predict`，同时移除 `skill_run`。实际执行也使用当前会话的权限，所以旧提示或旧程序里即使还写着 `skill_run`，也无法据此发出运动。

Console 另收一份会话工具摘要，方便人查看同一轮开放了什么。对 S2 自己保存的程序，System Prompt 说明怎样使用 `tools.capability_get`，新会话的任务输入里可以列出 `move_to_support` 这样的已保存程序名。S2 把程序名交给 `capability_get` 取回代码，再用这轮开放的工具执行。[已记录的 G1 请求](validation.md#s2-首次发现工具的历史会话证据) · [Console 上报](../../../dsh/packages/dsh-ego-runtime-client/src/session-tools.ts)

### 各部分怎样配合

| 部分 | 它做什么，结果交给谁 |
|---|---|
| 机器人的 Ego Runtime | 回答“这台机器人会什么”。例如 G1 支持抓取 `pick` 和升降柱直控。客户端在插件加载时用 `GET /ego/control` 取得当前模式、本体、技能和接口，再交给工具插件。 |
| Ego 工具插件 | 把机器人声明的能力变成模型能调用的工具，注册给 Harness。例如把 `pick` 放进 `ego_predict` 的 `skill` 选项，把升降柱控制注册为 `body_set_lift`。插件按模式、部署条件和会话权限决定哪些入口开放。 |
| Harness 与 S2 | Harness 从注册表取出这轮允许的工具，把名称和参数写进系统提示。S2 读到这份说明后，在 `run_code` 里通过 `tools.<工具名>` 调用。 |
| 运动安全检查与 Ego Runtime | 决定“这一次动作现在能否执行”。S2 预测后拿到收据；提交收据时，Harness 检查可行性、有效期和风险，机器人在实际启动前再次检查收据和控制权。 |
| Console | 从当前会话接收工具名、预测选项和只读状态，分别显示感知、S1 技能和 S0 直控，方便人核对 S2 这轮有哪些入口。未收到会话上报时显示本体预览。 |
| S2 能力库 | 让 S2 把多步操作保存成程序。以后可以按名称取回，再用本轮的工具和物体 ID 运行。Console 的「S2 能力库」显示已保存的程序及其状态。 |

**这些部分合起来有什么用？** 比如让 G1 把杯子放上桌。G1 报告会抓取，工具插件就能把 `pick` 写入预测工具说明。S2 在系统提示里看到它，从观测里找到杯子 ID，用这个 ID 预测抓取，取得有效收据后才发起运动。放到桌上以后，S2 再看一次观测确认杯子的支撑面。如果此时进入保护复查，S2 仍能看现场，获准时也能预测，但这轮清单会撤下执行入口，保存过的搬运程序也不能借此发出运动。换成“招待 Alex”，配置和权限相同就复用同一套工具，换的是当前物体、目的地和任务步骤。这样换任务不用重新配工具，换机器人或权限时，S2 和操作员都能按当前会话确认哪些操作可用。

**目前做到哪里。** 工具插件已实现普通会话和保护复查的筛选、空技能交集处理及 G1 动作流时序条件。离线回放已核对模型看到的工具、程序绑定与 Console 上报。实景任务结果独立验收。[实施任务](tasks.md) · [验证记录](validation.md)

## Context

Steward 当前锁定 DSH `0.2.1-rc.3`，`ego` profile 默认采用 PTC，即模型通过程序调用工具。下文的任务表使用工具简名。[Ego profile](../../../dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [依赖版本](../../../dsh/package.json)

### 模块图：工具目录从哪里来

实线表示 Harness 加载插件、注册工具、访问程序库和生成模型请求的路径。虚线表示供操作员查看的上报和库内摘要。Console 的「S1 技能」来自会话工具与预测选项，「S2 能力库」里的程序记录来自机器人自己的能力库。[工具注册](../../../dsh/packages/dsh-tool-ego/src/index.ts) · [会话上报](../../../dsh/packages/dsh-ego-runtime-client/src/session-tools.ts) · [Console 数据来源](../../../src/steward/world/chat.py)

```mermaid
flowchart TB
    profile["Ego profile<br/>插件与配置"]
    runtime["Ego Runtime<br/>GET /ego/control"]
    provider["Ego 工具插件"]
    library["能力库插件"]
    files[("机器人能力库<br/>steward-capabilities/")]
    scope["DSH 工具注册表<br/>当前 agent 作用域"]
    model["S2 模型请求"]
    report["会话目录上报<br/>steward_tool_catalog"]
    ui["Console 机器人工具栏"]

    profile -->|加载| provider
    profile -->|加载| library
    runtime -->|模式与本体能力| provider
    provider -->|具名工具及参数| scope
    library -->|四个能力库接口| scope
    library <-->|读写程序| files
    scope -->|顶层 run_code 与提示中的 SDK| model
    scope -.->|工具名及技能枚举| report
    report -.->|当前会话目录| ui
    files -.->|已保存程序摘要| ui
```

## Goals / Non-Goals

让 S2 和操作员按当前构型及会话查到可用工具，并区分“本会话开放”“需补充现场证据”和“当前不能运动”。能力差异由本体和工具提供方声明，注册、请求生成、执行检查和 Console 展示沿用同一条路径。任务名称负责描述目标，换任务时可复用已开放的工具。范围覆盖机器人感知、S1、S0 和 S2 能力库，配套服务见附录。

## Decisions

### S2 如何知道能调用什么

| 时点 | 谁决定 | S2 或操作员能看到什么 |
|---|---|---|
| Ego profile 加载 | YAML 选择工具插件和配置。Ego 插件读取任务模式与本体能力，向 Harness 注册具名工具和参数。 | 相同配置和权限下，两项任务复用同一套工具定义。换指令改变操作目标，注册条件见后文的工具表。 |
| Harness 组装模型请求 | DSH 取当前 agent 作用域内有效的工具定义。默认 PTC 把 `run_code` 作为唯一的顶层函数，把同一作用域的程序工具生成 TypeScript 声明，放进系统提示的 `tools:sdk` 段。 | S2 在第一次调用前就能读到 `tools.<工具名>` 的用途和参数类型，包括 `tools.ego_predict` 的 `skill` 可选值。若使用 native 模式，各工具改由模型请求的顶层工具 schema 提供。 |
| S2 发起调用 | 默认 PTC 下由 `run_code` 分派程序中的具名调用，执行端继续检查本次调用的前提。 | 例如调用 `run_code({description: "读取机器人感知到的物体", code: "console.log(await tools.ego_state({}))"})`。抓取时在程序中用 `tools.ego_predict({skill: "pick", target: 感知ID})` 预测，再将获准的收据交给 `tools.skill_run`。将 `ego_state` 直接当作 PTC 顶层函数会得到 `UNKNOWN_TOOL`。 |
| Console 显示目录 | 启用 Console 上报时，Steward 在 `agent/request` 读取 `ctx.tools.schemas(agent)`，通过 `steward_tool_catalog` 上报名称、预测枚举及只读标记，同一会话的相同报告会去重。 | 操作员可以核对上报结果。面板分组、本体预览和已保存程序均不授予调用权限。 |

保护复查生效后，下一次模型请求的 SDK 仍可列出 `ego_state` 和获准的预测选项，同时移除 `skill_run` 等运动绑定。即使先前对话或保存的程序里还有这个名字，调用也不得下发运动。普通会话里可见的 `skill_run` 仍可能因收据过期而被拒绝。本体能力查询可解释手臂、相机和控制限制，S2 在查询前已经能从请求中读到工具签名。[Ego 工具注册](../../../dsh/packages/dsh-tool-ego/src/index.ts) · [会话上报](../../../dsh/packages/dsh-ego-runtime-client/src/session-tools.ts)

#### 发现时序：G1 的 `pick` 怎样出现在 S2 面前

以当前普通 G1 会话为例。插件加载时读取模式和本体声明；随后 Harness 在组装每次模型请求时，取该 agent 当时可见的工具。S2 第一次看到 `pick` 的位置是系统提示里 `tools.ego_predict` 的 `skill` 参数类型。[本体能力读取与缓存](../../../dsh/packages/dsh-ego-runtime-client/src/index.ts) · [已记录的 G1 请求](validation.md#s2-首次发现工具的历史会话证据)

```mermaid
sequenceDiagram
    participant R as Ego Runtime
    participant P as Ego 工具插件
    participant H as DSH Harness
    participant M as S2 模型
    P->>R: 加载时读取<br/>GET /ego/control
    R-->>P: 模式 off<br/>本体 skills 含 pick
    P->>P: 筛选模式技能<br/>生成 skill 参数枚举
    alt 普通会话（现有路径）
        P->>H: 注册 ego_predict、skill_run
        H-->>M: 顶层仅 run_code<br/>SDK 含预测与执行绑定
    else 保护复查
        P->>H: 保留 ego_predict<br/>排除 skill_run
        H-->>M: 顶层仍为 run_code<br/>SDK 仅保留获准的绑定
    end
    Note over H,M: 作用域允许预测时，S2 从 tools:sdk 中<br/>读到 ego_predict.skill 的选项 pick
```

模式与本体技能交集为空时，会话撤下 `ego_predict` 和 `skill_run`，已支持的作业查询仍可用。进入保护复查时，若交集仍含 `pick`，下一次请求可以保留预测并移除执行绑定。[统一注册验收项 2.1、2.3](tasks.md#2-统一感知s1-与可选-s0-的注册)

### S2 如何迭代 capability

Ego profile 加载 `@steward/dsh-tool-ego-capabilities` 并取得 Harness 的 `tools` 服务后，插件注册 `capability_list`、`capability_get`、`capability_save` 和 `capability_delete`。S2 在当前作用域的 SDK 中发现这些入口。`ego_capabilities` 查询当前本体提供的手臂、相机和控制接口，`capability_list` 查询机器人库中保存的程序。每个程序有自己的库内名称，保存时工具注册表和 `ego_predict.skill` 枚举都保持原值。库中的 `skill` 表示可复用的程序操作，`recipe` 表示为一类任务组合这些操作的流程。[Ego profile](../../../dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [能力库插件](../../../dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

| 步骤 | S2 怎样做 |
|---|---|
| 发现与选择 | 在 Console 启动的机器人新会话首轮，任务输入附上该机器人默认能力库现有条目的名称、层级、状态和简述。后续可用 `capability_list` 查询最新记录和适用条件，用 `capability_get({name})` 取回参数说明及代码。首轮摘要来自文件，读取和执行权限由当前会话决定。 |
| 编写与保存 | 没有合适的程序时，S2 可先在 `run_code` 中组合当前工具，核对任务结果，再调用 `capability_save` 写入代码、参数、前提和预期结果。默认目录是机器人 Harness home 下的 `steward-capabilities/`，后续使用同一库的会话可以复用。 |
| 复用与改版 | S2 在 `run_code` 中将当前的 `tools` 和本次任务的 `args` 交给取回的程序。若发现不足，可修改、试跑并以同名保存。首次保存为 `candidate` v1；代码变化时版本递增并重新统计，代码相同时保留版本与运行记录。可用 `capability_delete` 写明淘汰原因，将条目移出活动目录。 |

例如在 `cup_to_table` 中，S2 可以把“根据当前感知 ID 抓取物体、放到指定支撑面、重新观察支撑关系”存为 `move_to_support`。到了 `host_guests`，用本轮识别出的雪碧和托盘作为参数。如果托盘上还要放奥利奥，可把落点偏移做成参数，试跑后保存 v2。这是待验收的复用例子，具体物体 ID、偏移和客人偏好来自本轮观测与指令。保护复查中，即使能取回 v1 或 v2，其中的运动调用仍须遵守当前会话权限。

#### 跨会话时序：S2 如何发现自己保存的程序

下面两个会话共用一份能力库。程序名 `move_to_support` 出现在新会话的任务输入摘要，库接口 `tools.capability_get` 出现在系统提示的 SDK。S2 用前者作为后者的参数，取回代码后再传入本轮工具和感知 ID。[首轮摘要](../../../src/steward/world/chat.py) · [程序取回与改版](../../../dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

```mermaid
sequenceDiagram
    participant A as S2（杯子上桌）
    participant L as 机器人能力库
    participant C as Console 会话服务
    participant B as S2（招待客人）
    A->>L: 在 run_code 中<br/>调用 capability_save
    L-->>A: move_to_support<br/>v1 候选
    C->>L: 新会话首轮读取程序摘要
    C-->>B: 任务输入含名称、类型、状态和简介
    B->>L: capability_get 指定 move_to_support
    L-->>B: v1 代码与参数说明
    Note over C,B: S2 在 run_code 中运行 v1<br/>传入本轮 tools 和 args
    opt 改进落点并试跑成功
        B->>L: capability_save，同名更新代码
        L-->>B: move_to_support，v2 候选
    end
```

插件按取回条目的外层 `run_code` 的结果计数，同一程序中重复取回一个名称只计一次。默认在两个不同运行标识中成功可升为 `verified`，连续失败三次可标为 `deprecated`，阈值可配置。仅取回条目而外层程序正常结束也可能计为成功。验收“确实复用了能力”须核对内部工具调用，验收“物体已经放好”还须核对放置后的观测与任务评分。[程序计数与版本](../../../dsh/packages/dsh-tool-ego-capabilities/src/index.ts) · [首轮摘要与 Console 目录](../../../src/steward/world/chat.py)

### Console 的 S2 能力库

「机器人工具」按「感知与核验」「S1 技能」「S2 能力库」「S0 直控」排列。能力库标题显示当前保存的程序数，每个程序占一行，摘要包含名称、类型（可复用操作或组合流程）、版本和库内状态。展开后可读用途、参数说明、前提、预期结果，以及从代码中识别到的工具和 S1 技能。旧记录缺少的版本或参数说明标为未知。栏底的「能力库接口」默认折叠，按会话上报列出已开放的 `capability_list`、`capability_get`、`capability_save` 和 `capability_delete`。

程序记录由机器人能力库提供，S2 能否取回代码取决于当前会话的 `capability_get`。等待上报时标明权限待确认；会话已上报且缺少该接口时，操作员仍可查看已知摘要。已开放读取但程序依赖受限运动接口时，显示「可读取 · 运动受限」。依赖摘要只覆盖能从代码中识别的调用，运行结果需另行核验。已确认库为空时显示 0 个程序。[会话与程序摘要](../../../src/steward/world/chat.py) · [Console](../../../src/steward/world/console.html)

### 两个任务如何使用同一组工具

下表把仓库中通过公共 Ego HTTP API 运行的参考策略映射到 S2 工具。它描述一条可复现的任务路径。运行中的模型可以根据观测增减步骤。[参考策略](../../../src/steward/mission.py) · [招待指令与家庭记忆](../../../src/steward/authoring/host_guests.py)

| 任务步骤 | `cup_to_table` | `host_guests` | S2 调用 |
|---|---|---|---|
| 确定目标 | 找杯子和桌子 | 任务文字提供家庭记忆：Alex 喜欢奥利奥和雪碧，用茶几上的木托盘招待，书放小边桌，其他库存留在架上 | `ego_explore` 环视，再用 `ego_state` 读物体及支撑面的机器人感知 ID。可用 `ego_query` 筛选、`ego_observe` 补充当前观测 |
| 接近以看清目标 | 抓取前可接近杯子 | 原版布局未看到托盘而已发现沙发时，可接近沙发，再次环视；每次搬运也可接近物体 | 按需用 `ego_predict` 选择 `navigate(x,y,yaw)`，可行时由 `skill_run` 执行，再读状态 |
| 抓取与放置 | `pick(target=杯子ID)`，再 `place(on=桌子ID)` | 参考顺序为奥利奥→托盘、雪碧→托盘、书→边桌；两份茶点选用各自的托盘放置偏移 | 每次抓取、放置分别调用 `ego_predict` 和 `skill_run`。`skill_run` 默认等待完成；异步执行时用 `skill_status(job)` 轮询至终态 |
| 核实结果 | 新的 `ego_state` 中杯子的 `on` 指向目标桌子 | 每次重新读取 `ego_state`，核对同一物体及支撑面；目标丢失时重新观测 | 需要更细证据且模式支持时，先 `ego_observe` 再用 `ego_verify_placement(job,entity,support)`。缺少放置后的观测时记录未知 |

这两条参考策略的共同入口是 `ego_explore`、`ego_state`、`ego_predict` 和 `skill_run`。S1 已控制底盘和机械臂，S2 可以直接使用整个抓放步骤。只有任务明确需要微调、单臂控制或执行外部动作序列时才选下文的 S0。模拟器独立评估杯子的支撑关系；招待任务还核对三个物体均已释放、两份茶点都在托盘内且由其支撑、书由小边桌支撑、干扰物仍在货架。S2 只用机器人感知证据。验收记录区分紧凑场景和原版 `phase0-rab-host-guests-original`。[招待任务评分](../../../src/steward/world/host_guests.py) · [原版迁移验收进度](../migrate-rab-host-guests/tasks.md)

### 感知与核验

以下各表列出会话可见性。共同注册前提是 Ego profile 加载 `@steward/dsh-tool-ego`，其 `tools`、`ego` 服务可用，当前 agent 的作用域允许该工具。`off` 指普通任务模式，`toy` 指装配模式。表中“复查”指运动保护期间的机器人会话。“可见”表示具有调用入口，当前是否有物体、放置作业或新图像取决于现场和参数。

| 工具 | 在两个任务中的作用 | 注册条件 | 普通会话 / 复查 |
|---|---|---|---|
| `ego_explore` | 主路径，转身发现目标 | off、toy 有此入口，当前本体支持 `look_around`；调用会移动底盘 | 可见 / 隐藏 |
| `ego_state` | 主路径，读感知 ID、持有状态及放置后的 `on` | off、toy 提供感知摘要 | 可见 / 可见 |
| `ego_query`、`ego_observe` | 可选，按类别查找或取一次当前观测 | off、toy 分别提供对象查询与观测接口 | 可见 / 可见 |
| `ego_capture_cameras`、`ego_camera_calibration` | 可选，检查相机图像和标定，拍照会写入本地证据 | off、toy 的相机入口，视图与参数依所连本体；G1 亦声明这些 S0 读取能力 | 可见 / 可见 |
| `ego_verify_placement` | 可选，按放置作业、物体与目标支撑面核验 | off 提供具名包装；调用时要求三项标识，可传目标偏移和容差 | 可见 / 可见 |
| `ego_capabilities` | 可选，查本体、手臂、相机和当前开放的 S0 | off、toy，运行时提供结构化能力描述 | 可见 / 可见 |

### S1 技能与执行入口

`navigate`、`pick`、`place` 是两个例子用到的预测选项。在 off 与 toy 中，可选值取**该模式的技能枚举与运行时声明的交集**。环视能力 `look_around` 有专门的 `ego_explore` 入口。支持其他厨房或装配技能的构型仍按其有效枚举提供选项；两项任务的名称不参与筛选。[技能与参数](../../../dsh/packages/dsh-tool-ego/src/index.ts) · [本体支持的技能](../../../src/steward/ego/runtime.py)

| 具名入口 | 注册和会话可见性 | 调用时的条件 |
|---|---|---|
| `ego_predict` | off、toy，存在有效预测选项时开放。普通会话与复查都可预测 | `navigate` 使用可达的位姿，`pick` 指定当前物体 ID，`place` 指定支撑面 ID 和可选偏移。每次预测产生自己的收据 |
| `skill_run` | off、toy，存在可执行 S1 技能且会话允许运动；复查隐藏 | 提交可行、未用、未过期且风险获准的收据，执行端复核控制权；默认等待完成，异步返回作业 ID |
| `skill_status` | off、toy，支持作业查询即可开放，普通会话和复查均可读取 | 提供已有作业 ID。复查或当前没有可预测的新技能时仍可查询已有作业 |

#### 执行时序：看见 `pick` 之后，什么条件下才会抓取

图中假定 S2 已从 Ego State 得到杯子的感知 ID，当前会话开放预测和执行。两次子调用可放在同一段 `run_code` 程序中。预测给出收据，真正启动抓取要经过 Harness 和 Ego Runtime 各自的检查。[收据策略](../../../dsh/packages/dsh-robot-safety/src/index.ts) · [Ego API 客户端](../../../dsh/packages/dsh-ego-runtime-client/src/index.ts)

```mermaid
sequenceDiagram
    participant M as S2 模型
    participant H as Harness / run_code
    participant R as Ego Runtime
    M->>H: 执行程序，先调用 tools.ego_predict
    H->>R: POST /ego/predict（pick，杯子感知 ID）
    R-->>H: 预测结果与收据 ID
    H->>H: 程序按预测结果<br/>决定是否调用 tools.skill_run
    opt 程序提交收据
        H->>R: GET /ego/receipt，复核收据与风险
        alt 收据过期、已用、不可行或风险超限
            H-->>M: 返回拒绝原因，不下发抓取
        else Harness 策略放行
            H->>R: POST /skill/run（收据 ID）
            R->>R: 复核收据与控制权
            R-->>H: 拒绝原因或技能作业
            opt 作业已启动且使用默认等待
                H->>R: POST /skill/wait
                R-->>H: 作业状态与结果
            end
            H-->>M: 程序输出，供 S2 继续观测核验
        end
    end
```

### S0 可选直控与反馈

普通模式选择 S0 微调时，可先用 `ego_gripper_pose` 读取工作臂位姿，按需用 `body_set_pose` 调整 TCP、用 `body_set_gripper` 开合，再用感知与编码器核验。G1 另可短距调整底盘、独立调整共用升降柱，或在运行外部策略时执行整批动作。两个参考策略均通过 S1 发起搬运，验收不要求逐条执行 S0。[本体适配器选择](../../../src/steward/ego/bodies.py) · [S0 能力声明](../../../src/steward/ego/server.py)

| 接口 | 注册条件和普通会话用途 | 运动保护复查 |
|---|---|---|
| `ego_gripper_pose` | off、toy 有读取入口；普通 G1 支持选择 `arm=left/right`，默认左臂 | 可读 |
| `ego_motion_status` | off 提供查询当前运动或停稳状态的包装 | 可读 |
| `body_set_pose`、`body_set_gripper` | off，G1、XLeRobot 或 `phyagent-piper` 适配器对相应接口声明 `control`。普通 G1 可指定左右臂，默认左臂 | 隐藏 |
| `body_move_base`、`body_set_lift` | off，当前 G1 分别声明 `control`。前者做底盘相对微调，后者给出共用升降柱的绝对行程 | 隐藏 |
| `body_set_joints` | off，PiPER 声明关节控制且 profile 显式设置 `allowDirectS0: true`，用于指定关节目标 | 隐藏 |
| `body_execute_rab_actions` | off，G1 声明动作流，要求 `--freeze-idle` 且 50 ms 是物理步长的整数倍。接受 22 维、20 Hz 的动作批次 | 隐藏 |
| `body_stop` | off、toy 有停止路由时开放，S2 可在普通会话请求停止。操作员的独立急停入口有自己的权限 | 隐藏 |

动作流调用还需同一次观测的 `episode_id`、`expected_step` 和 `time_s`。外部策略从 `/ego/rab/observation` 取得这些数据。该 HTTP 接口没有独立的 S2 工具名。各运动接口在执行时核验适用于该操作的所有权、任务版本、运动令牌及输入范围；作业忙碌或单次收据过期不会永久注销工具。[G1 动作流规格](../add-rab-g1-action-stream/specs/world-robot-access/spec.md) · [仿真时序检查](../../../src/steward/world/sim.py)

### 当前实现与拟议改动

1. **注册来源。** YAML 选择插件、端点和调试选项。Python 根据机器人路由与本体适配器返回 `/ego/control` 能力。TS 插件根据该描述、任务模式和会话读写权限生成工具及参数。提供方给工具定义标注任务分类，Harness 用当前作用域的注册项生成模型请求。
2. **缺失、为空与不可用。** 旧 Runtime 整体缺少能力字段时沿用 profile 的默认技能，只读会话照常移除运动入口。明确报告空集合时不提供预测或执行入口。非法描述报错。PiPER 调试缺省关闭，显式旧调试开关只保留原有 joints/gripper 兼容路径。G1 策略动作流需要明确报告时序就绪。
3. **S2 与 Console 对齐。** `steward_tool_catalog` 随当前机器人会话上报任务分类、调用方式和 `ego_predict` 的实际参数。Console 按会话和轮次接受报告，重置 Episode 或切换机器人时清空。有分类但缺少中文标签的工具显示原名。旧报告缺少的字段保留兼容读取，明确的空列表、预览与保护限制分别呈现。[会话上报](../../../dsh/packages/dsh-ego-runtime-client/src/session-tools.ts) · [机器人 Console](../../../src/steward/world/console.html)

## Risks / Trade-offs

参考脚本使用公共 Ego HTTP API，DSH 工具测试验证 S2 的程序绑定。二者分别留证。脚本到达终点、S1 作业返回成功，均需结合新的感知和独立物理结果判断任务是否完成。原版整屋从出生点开始的端到端验收仍是迁移清单中的待办。验收记录按布局分别保存成绩及受阻步骤。

## Migration Plan

先对两项任务及不同构型记录实际工具和技能选项，再修正提供方规则，最后调整 Console 使用的会话目录。保留公共工具名、技能参数与现有收据机制。文档说明升级后会隐藏哪些运动入口以及如何排查原因。

### 附录 · 配套入口

`report_problem` 可在任务受阻时向操作员报告，`reflect` 支持反思，`ego_rgb_recording_*` 用于录像，RGBD 与 NovelAnything 提供外部生成服务。Harness 的待办、目标、子代理及 MCP 管理由各自插件维护。这些入口依实际配置出现在完整会话目录中。
