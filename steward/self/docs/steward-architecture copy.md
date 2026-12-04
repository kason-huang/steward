# Steward 架构解读

Steward 是一个具身机器人实验平台。机器人根据自身传感器观测维护局部估计并执行任务，世界与实验侧掌握仿真真值，用于编排场景并独立分析感知、规划与执行。本文从核心术语和模块职责讲到 Harness 插件、代码化策略和原型边界，并用搬杯、建场、在线编辑与家务循环说明实际调用。 [系统设计原文](../../steward.md) · [概览与阅读指南](Steward-概览与阅读指南.md)

- [1. 信息隔离与闭环总览](#1-信息隔离与闭环总览)
  - [核心术语与关系](#核心术语与关系)
- [2. 系统模块与通信拓扑](#2-系统模块与通信拓扑)
  - [默认部署与进程分布](#默认部署与进程分布)
  - [各部件如何启动](#各部件如何启动)
  - [三个端口与 Observer 数据流](#三个端口与-observer-数据流)
  - [跨机器仿真与实体机器人](#跨机器仿真与实体机器人)
  - [机器人侧模块](#机器人侧模块)
  - [具身任务闭环的设计职责](#具身任务闭环的设计职责)
  - [世界与实验侧模块](#世界与实验侧模块)
  - [Steward 仿真主链的关键类](#steward-仿真主链的关键类)
- [3. 软件架构与 Harness 插件组装](#3-软件架构与-harness-插件组装)
  - [DSH 的 Profile 与工具插件](#dsh-的-profile-与工具插件)
  - [DSH 的 Agent、Session、Tool 和 Skill](#dsh-的-agentsessiontool-和-skill)
  - [Steward 工具与 HTTP 客户端](#steward-工具与-http-客户端)
  - [仿真 Console 的会话启动与临时 patch](#仿真-console-的会话启动与临时-patch)
    - [「把杯子放到桌上」对象图](#把杯子放到桌上对象图)
- [4. 代码化策略与能力迭代](#4-代码化策略与能力迭代)
- [5. 仿真运行案例](#5-仿真运行案例)
  - [把杯子放到桌上](#把杯子放到桌上)
  - [World Harness 建一个新厨房](#world-harness-建一个新厨房)
  - [机器人没看见杯子被挪走](#机器人没看见杯子被挪走)
  - [phase0-chores 家务循环](#phase0-chores-家务循环)
- [6. 原型进展与演进边界](#6-原型进展与演进边界)
- [7. 继续阅读](#7-继续阅读)

## 1. 信息隔离与闭环总览

### 核心术语与关系

**EA（Ego Agent）是在 EH（Ego Harness）内推进任务的智能体，DSH Session 保存它的对话与工具事件。EH 经 Ego API 调用独立的 ER（Ego Runtime）。** WH（World Harness）经 WCA 编排实验。世界仿真器 WSim 提供仿真真值 GT，ER 根据机器人自身观测维护自我态 ES，Observer 从世界侧对比两者。术语图和搬杯、建场、在线编辑案例以仿真基线 `b0af02e596` 为参照。 [设计术语表](../../steward.md#21-steward-领域术语) · [实现与验证记录](../../steward.md#13-implementation-progress)

![Steward 仿真架构简图，EA 位于 EH 内，ER 从 WSim 接收传感器数据，Observer 读取 GT 与 ES](assets/steward-ego-world-overview.png)

### 感知与执行闭环

![Steward 架构总览：Ego 智能体通过工具接口调用机器人运行时，由传感器观测和动作执行形成闭环；世界侧独立编排和评估。](assets/steward-agent-runtime-overview.png)

上图从左到右展示机器人理解任务、调用工具、预测并执行动作的决策闭环，下方展示独立于机器人回路的世界编排与评估。右侧机器人与厨房是概念插画而非控制台实拍；图中模块按职责划分，不代表每个方框各自对应一个操作系统进程。

| 图中区域 | 核心职责与读图要点 |
| --- | --- |
| **① Ego Agent · 机器人智能体** | EA 在 Ego Harness 中理解操作员任务，围绕观察、推理、行动与核验反复推进。顶部对话框是任务指令，`System instructions` 提供系统指令与行为约束，`Skill library` 提供技能说明和可复用能力程序。 |
| **② Tool interface · 工具接口** | Steward 的 DSH 插件经 HTTP `Ego API` 访问机器人运行时。图中列出观察、预测、执行三类代表工具：`ego_observe`、`ego_state`、`ego_inspect` 读取观测与状态估计，`ego_predict` 请求动作预测，`skill_run`、`skill_status`、`body_stop` 负责执行、查进度与急停。完整工具集还包含 `ego_query`、`ego_explore`、`ego_match_face`、`ego_annotate`、`ego_forget`、`report_problem` 等，当前 `ego` profile 统一在 `run_code` 中编排调用。 |
| **③ Ego Runtime · 机器人运行时** | 感知链路融合 RGB-D 与本体观测并维护 `Ego-State`（`ES`），即机器人对周围物体、位姿、关系与不确定度的局部记忆；`ESim` 基于 `ES` 检查几何可达性、碰撞阻挡与风险并签发**预测收据（Prediction Receipt）**；`SkillExecutor` 复核收据与风险上限后驱动动作执行。当前 `ESim` 采用几何规划与概率/启发式风险评分，尚不包含接触动力学 rollout 或学习型世界模型。 |
| **④ World simulation · 世界仿真** | MuJoCo `WorldSim` 推进物理状态（`World State`），渲染机器人双相机观测与带噪本体传感数据，并接收底盘、机械臂与夹爪指令。动作改变环境后产生新观测，继续回流更新 `ES`。 |
| **World orchestration & evaluation · 世界编排与评估** | `World Harness` 经 `WCA`（World Control API）编排资产、场景与运行期扰动；`Observer` 对照 `World State` 真值与 `ES` 遥测计算感知与定位指标。任务是否真正达成还由世界侧任务评分器独立核验（见第 2 节）。 |

图中的三组连线对应三条职责严格分离的通道：

- **智能体—运行时调用（灰色箭头）**：概括 `Ego Harness` 经工具接口调用感知、预测与执行的依赖关系。它不是刚性单步流水线——并非每次观察都立即触发动作，智能体可根据观测结果或失败原因继续补看、清障或重规划。
- **物理传感—执行闭环（上方蓝色虚线 + 绿色 Actions）**：经每台机器人的专用端口形成“传感器观测 → 更新 `ES` → 预测签发收据 → 执行动作 → 新观测”闭环，与底部绿色 `WCA` 世界控制通道相互独立。
- **单向评估与真值隔离（下方两条蓝色虚线）**：`ES` 遥测与 `World State` 真值单向送入 `Observer` 和任务评分器。两者虽共用同一套 `SceneState` 数据结构，但分别采用各自的坐标系与实体前缀（机器人侧自建 `e:` 轨迹，世界侧使用 `w:` 实体；`ES` 中若出现 `w:` 即判定为信息泄漏）。世界真值仅供实验管理与评估，不会作为正确位置或类别回填给机器人。 [场景数据模型](../../steward.md#42-统一场景数据模型ws-与-es)

## 2. 系统模块与通信拓扑

第 1 节的概念图聚焦单次动作闭环；下面的拓扑图补齐控制台、`StewardHost`、资产场景构建与任务评分器在实际系统中的连接关系。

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
        Goals["任务评分器 / 阶段核对"]
    end

    Sim -->|"相机与本体观测（机器人专用端口）"| ER
    Skills -->|"底盘 / 手臂 / 夹爪指令"| Sim
    ER -->|"ES 单向遥测与视图帧"| Host
    Host -->|"ES 快照"| Observer
    Sim -->|"世界真值 GT"| Observer
    Sim -->|"世界真值 GT"| Goals
    Observer -->|"感知指标与严重偏差告警"| Host
    Goals -->|"目标进度与真值验收"| Host
```

### 默认部署与进程分布

默认 `steward up` 将世界侧和机器人侧部署在同一台仿真主机上。**Observer 与 WSim（MuJoCo）同属 `StewardHost` 的 Python 主进程。** `steward up` 为每台已注册的仿真机器人启动独立的 Python 子进程，其中运行 Ego Runtime、Ego API 和 Ego State 视图渲染。[启动入口](../../steward/src/steward/cli.py#L426) · [Ego 子进程](../../steward/src/steward/cli.py#L263) · [Observer 初始化](../../steward/src/steward/world/server.py#L114)

![Steward 默认单机部署。Console 前端运行在浏览器中，两个 Harness 各用独立的 Node.js 进程，Observer 与 WSim 同属世界侧 Python 主进程。](assets/steward-up-deployment-v2.png)

```mermaid
flowchart TB
    subgraph LOCAL["同一台仿真主机 · steward up"]
        subgraph WEB["本机浏览器 · 进程由浏览器管理"]
            UI["Steward Console 前端<br/>浏览器标签页"]
        end
        subgraph WNODE["独立 Node.js 进程 · 按轮次启动"]
            WH["World Harness<br/>world-task"]
        end
        subgraph ENODE["独立 Node.js 进程 · 按轮次启动"]
            EH["Ego Harness<br/>ego"]
        end
        subgraph HOST["Python 主进程 · StewardHost"]
            WCA["WCA · HTTP 7400<br/>Console 后端、场景与资产管理"]
            SIM["WSim · MuJoCo<br/>世界真值 GT、传感器渲染"]
            PORT["机器人端口 · HTTP 7410"]
            OBS["Observer<br/>对比 GT 和 Ego State"]
        end
        subgraph ROBOT["Python 子进程 · 每个已注册机器人一个"]
            API["Ego API · HTTP 7420"]
            ER["Ego Runtime<br/>感知、Ego State、ESim、技能执行"]
        end
    end

    subgraph REMOTE["外部推理服务"]
        LLM["DeepSeek 模型 API"]
        SAM["SAM 3.1"]
        NVS["NovelAnything / RGB-D 视频生成"]
    end

    UI -->|"/console"| WCA
    WH -->|"世界管理"| WCA
    EH -->|"观察、预测、技能"| API
    API --> ER
    SIM --- PORT
    PORT -->|"传感器数据"| ER
    ER -->|"动作命令、ES 遥测"| PORT
    SIM -->|"同进程读取 GT"| OBS
    PORT -->|"投递 ES 快照"| OBS
    OBS -->|"评估指标"| WCA
    WH -.-> LLM
    EH -.-> LLM
    ER -. "phase1-sam" .-> SAM
    EH -. "按需调用技能" .-> NVS

    classDef observer stroke-width:3px,font-weight:bold
    class OBS observer
```

每轮 Console 对话由 `StewardHost` 启动对应的 Harness 进程。World Harness 和 Ego Harness 各用独立的 Node.js 进程。Console 前端在浏览器标签页中运行，浏览器负责分配页面进程。Console 后端直接由 `StewardHost` 的 WCA 服务提供。[Harness 启动](../../steward/src/steward/world/chat.py#L524) · [Console 路由](../../steward/src/steward/world/server.py#L436)

### 各部件如何启动

默认启动顺序是先创建世界及机器人端口，再拉起 Ego Runtime 并登记其 Ego API，随后启动 WCA、世界视图和物理步进，最后派发场景任务。[启动总入口](../../steward/src/steward/cli.py#L426)

| 部件 | 谁启动、何时启动 |
| --- | --- |
| **StewardHost** | 操作员从终端运行 `steward up`，或从桌面启动器选择场景。Python CLI 在主进程内创建 `StewardHost`。[CLI 入口](../../steward/src/steward/cli.py#L96) · [桌面启动器](../../steward/scripts/launch-desktop.sh#L115) |
| **资产与场景管理、WSim、机器人端口** | `StewardHost` 初始化资产和场景服务。加载场景时创建 MuJoCo `WorldSim`，并让每台仿真机器人的端口开始接收请求。物理步进在 `StewardHost.start()` 时启动。[场景加载](../../steward/src/steward/world/server.py#L161) · [开始步进](../../steward/src/steward/world/server.py#L339) |
| **Observer** | `StewardHost` 构造时在进程内创建 Observer。机器人端口每次收到 ES 遥测时调用 Observer 进行评估。[初始化](../../steward/src/steward/world/server.py#L114) · [遥测入口](../../steward/src/steward/world/server.py#L656) |
| **Ego Runtime、Ego API** | `steward up` 通过 `EgoSupervisor` 为每台已注册的机器人拉起 Python 子进程，并传入世界侧机器人端口地址。子进程初始化感知、状态估计、ESim 和技能执行，启动 Ego State 渲染，再启动 Ego API 监听。[拉起子进程](../../steward/src/steward/cli.py#L386) · [Runtime 与 API 入口](../../steward/src/steward/cli.py#L186) |
| **WCA、Console** | Ego API 登记后，`StewardHost.start()` 启动 WCA 监听和世界视图渲染。用户打开 `/console` 时，浏览器加载并运行 Console 前端。桌面启动器会等待 WCA 和 Ego API 就绪后打开页面。[WCA 启动](../../steward/src/steward/world/server.py#L339) · [Console 路由](../../steward/src/steward/world/server.py#L436) · [打开浏览器](../../steward/scripts/launch-desktop.sh#L124) |
| **World Harness** | 操作员在 Console 提交世界编辑请求时，`StewardHost` 内的 `HarnessChat` 启动本轮 `dsh --profile world-task`。启动后，World Harness 经 WCA 调用 `StewardHost` 执行世界操作。也可用 `world` profile 独立运行浏览器界面，默认端口为 `3091`。[WCA 配置](../../steward/src/steward/world/chat.py#L308) · [子进程启动](../../steward/src/steward/world/chat.py#L524) · [独立网页入口](../../steward/scripts/run-world.sh#L16) |
| **Ego Harness** | `steward up` 默认在世界启动后派发场景任务，也可从 Console 提交机器人任务。`HarnessChat` 先通过 Ego API 取得控制权，再启动本轮 `dsh --profile ego`。两套 Harness 使用独立的 profile 和会话目录。[任务派发](../../steward/src/steward/world/server.py#L299) · [启动与接管](../../steward/src/steward/world/chat.py#L524) |
| **DeepSeek API、SAM 3.1、NovelAnything、RGB-D 视频生成** | 这些服务独立部署。`steward up` 启动的是本地调用方。两套 Harness 在模型推理时调用语言模型 API，Ego Runtime 在 `phase1-sam` 下调用 SAM 3.1，Ego Harness 通过可选技能调用新视角或视频生成服务。[分割配置](../../steward/config/segmentation.toml#L1) · [远程服务清单](../../steward/config/perception-services.toml) · [技能安装](../../steward/scripts/setup-dsh-profiles.sh#L25) |

### 三个端口与 Observer 数据流

| 默认端口 | 监听进程 | 调用方与用途 |
| --- | --- | --- |
| `7400` · WCA | `StewardHost` | World Harness 管理资产、场景与仿真。浏览器访问 `http://127.0.0.1:7400/console` 获取页面、画面和指标。 |
| `7410` · 机器人端口 | `StewardHost` | Ego Runtime 通过 `GET /sensors/*` 获取仿真相机和本体数据，通过 `POST /command` 让 WSim 执行动作，通过 `POST /telemetry` 上报 ES。 |
| `7420` · Ego API | Ego Runtime 所在的 Python 子进程 | Ego Harness 请求观察、预测和技能执行。Console 后端也通过此接口转发 Ego State 画面。 |

`7410` 和 `7420` 是第一台机器人的默认端口，后续机器人分配空闲端口。从一次技能调用看，Ego Harness 经 `7420` 请求技能，Ego Runtime 再经世界侧的 `7410` 读传感器和发送仿真动作。World Harness 的工具则访问 `7400`。[端口配置](../../steward/src/steward/cli.py#L985) · [机器人端口路由](../../steward/src/steward/world/server.py#L656) · [Ego 画面转发](../../steward/src/steward/world/server.py#L558)

Observer 由机器人端口的遥测处理器在世界进程内调用，从 WSim 取 GT 并与 ES 比较。遥测响应只确认接收，评估指标经 WCA 提供给 Console 和报告接口，明细写入本机的 `steward/var/steward/runs/<时间戳>/observer.jsonl`。[遥测入口](../../steward/src/steward/world/server.py#L656) · [对比逻辑](../../steward/src/steward/observer/observer.py#L55) · [报告接口](../../steward/src/steward/world/server.py#L466) · [日志写入](../../steward/src/steward/observer/observer.py#L154)

### 跨机器仿真与实体机器人

**跨机器仿真。** 分开启动 `steward world` 和 `steward ego` 时，Observer 跟随 `world`，Ego Runtime 跟随 `ego`。Console 发起的 Harness 仍由 `world` 所在机器拉起。`ego --robot-url` 指向世界侧的机器人端口，`world --ego-api` 指向机器人侧的 Ego API。内置 HTTP 服务绑定 `127.0.0.1`，跨机器连接需要端口转发等额外配置。[独立启动入口](../../steward.md#134-运行命令) · [CLI 参数](../../steward/src/steward/cli.py#L1008) · [监听地址](../../steward/src/steward/net.py#L77)

**实体机器人是 Phase 5 的设计。** 真机由硬件抽象层（Real HAL）接手仿真机器人端口 `7410` 承担的传感和控制功能，连接真实相机、编码器及电机控制器。Ego API 继续承担 Ego Harness 与 Ego Runtime 之间的调用职责。真机运行拓扑由机器人侧模块组成，外部评估可另接动作捕捉系统，将近似 GT 提供给 Observer。当前 `steward cobot` 运行的是 MuJoCo 孪生。[实体部署设计](../../steward.md#62-进程与部署拓扑) · [Sim2Real 替换表](../../steward.md#610-sim2real-替换表) · [Cobot 启动入口](../../steward/src/steward/cli.py#L562)

![Steward 真机迁移设计。青色表示任务闭环，紫色表示从机器人本体直接回到机载控制器的反馈。](assets/steward-embodied-agent-modules-real-robot.png)

青色箭头表示从感知、状态估计、任务规划到动作预测和技能执行的任务闭环。紫色箭头表示关节编码器反馈和底盘状态直接送到机载控制器，用于跟踪轨迹和修正偏差。即使上层在等待模型推理或下一帧感知，机载控制仍按自己的时钟运行。[真机部署的分层职责与时序](Steward-概览与阅读指南.md#31-部署时的三层职责与时序约束)

### 机器人侧模块

| 模块 | 主要职责 | 核心实现入口 |
| --- | --- | --- |
| **EA · Ego Agent，机器人智能体** | EH 内的智能体会话。根据操作员任务和工具结果拆解步骤、编写或复用策略程序，并调整后续行动。Console 可以用同一 Session ID 续接多个对话回合。 | [HarnessChat](../../steward/src/steward/world/chat.py#L524) |
| **EH · Ego Harness，机器人侧 Harness** | 用 `ego` profile 为 EA 提供模型调用、会话持久化、工具注册、执行守卫和反思。 | [dsh-bundle-ego](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [dsh-tool-ego](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) |
| **ER · Ego Runtime，机器人运行时** | 轮询传感器观测，完成反投影、分类、多帧关联、场景角色推断与外观记忆，维护 ES 和技能作业。EH 和固定任务脚本都可调用 ER 的 Ego API。 | [runtime.py](../../steward/src/steward/ego/runtime.py) · [Ego API](../../steward/src/steward/ego/server.py) |
| **ES · Ego-State，自我态** | ER 维护的局部估计，包括机器人位姿、已观测物体、类别和关系。估计可能过时、缺项或有误差。EA 可以查摘要，ER 用它规划，Observer 接收其遥测快照。 | [estimator.py](../../steward/src/steward/ego/estimator.py) |
| **ESim · Ego-Simulation，自我仿真** | 在当前 ES 上执行二维路径规划、停靠足迹与关节可达性检查、碰撞阻挡（`blockers`）分析及风险评分，生成一次性预测收据。 | [esim.py](../../steward/src/steward/ego/esim.py) |
| **SkillExecutor · 技能执行** | 核验收据有效性后启动技能 `Job`，落实导航、抓取、放置（含翻面与朝向）、倾倒、环顾、开关抽屉与紧固等动作，监控受阻停滞并支持随时急停。 | [skills.py](../../steward/src/steward/ego/skills.py) · [cobot_skills.py](../../steward/src/steward/ego/cobot_skills.py) |
| **RobotLink 与 Robot Port** | RobotLink 是 ER 侧客户端。Robot Port 是 StewardHost 给该机器人开的仿真接口，用于读取传感器和时钟、发送执行器指令、上报 ES 遥测。 | [RobotLink](../../steward/src/steward/ego/runtime.py#L171) · [机器人端口与 Observer](#三个端口与-observer-数据流) |

Ego 系统是一个机器人的感知、任务推理、预测和执行整体。在 S2／S1／S0 的分工里，S2 是 EA 的任务推理与程序编排，S1 是抓取和导航等技能执行，S0 是底层控制器根据反馈跟踪控制目标。ER 负责 S1，并提供感知、状态估计与动作预测。仿真执行器指令最终由 WSim 应用。 [分层控制与时间尺度](../../steward.md#44-分层控制与时间尺度)

### 具身任务闭环的设计职责

具身系统需要跟踪任务进度、根据环境变化调整计划，并在失败后恢复。Ego Runtime 提供观测和执行反馈，Ego Harness 结合目标判断何时继续、补充观测或重规划。下表列出设计职责与当前实现的覆盖范围。

| 设计职责 | 模块分工 | 当前覆盖与缺口 |
| --- | --- | --- |
| **跟踪任务进度** | 技能执行器报告动作状态，Ego Harness 或任务程序用最新观测核实哪些子目标已经达成。 | 已能查询技能状态，任务程序可以逐步自查。跨任务通用的进度记录和基于观测的子目标核验仍待补齐。 |
| **根据环境变化调整计划** | 感知和状态估计更新 ES，Ego Harness 判断后续步骤的前提是否仍然满足，必要时重新观测、预测并调整计划。 | 任务程序可以主动观察、读取 ES 并调整后续调用。执行中的关键变化如何及时通知 Ego Harness 并触发重规划，仍需完善。 |
| **从失败中恢复** | 执行层在安全范围内处理局部偏差。需要更换策略时，Ego Harness 根据失败反馈和新观测决定从哪里恢复。 | 已支持失败反思、程序重试和部分场景的自救。跨技能的停止确认、控制权交接和基于已核验进度的续做仍待完善。 |

机器人依据自身观测核实进度，世界侧评分器独立评估任务结果。有关后续设计与验证，见[任务进度与完成判据](系统探索的关键问题.md#系统怎样维护对世界和任务进度的认识)和[分层交互与接管](系统探索的关键问题.md#s2s1s0-如何交互)。

### 世界与实验侧模块

| 模块 | 主要职责 | 核心实现入口 |
| --- | --- | --- |
| **Console · 控制台** | 同步展示 `World State` 与 `Ego State` 双三维视图、双路机器人相机、计划卡片、感知误差曲线与任务对话，支持暂停、倍速、重置、切换 Scenario 与运行期切换感知 Phase。 | [console.py](../../steward/src/steward/world/console.py) · [console.html](../../steward/src/steward/world/console.html) |
| **WH · World Harness，世界侧 Harness** | 按自然语言检索或生成资产、编排场景，经 WCA 编辑运行中的世界、读真值与评估报告。 | [dsh-bundle-world](../../steward/dsh/packages/dsh-bundle-world/cordis.patch.yml) · [dsh-tool-world](../../steward/dsh/packages/dsh-tool-world/src/index.ts) |
| **StewardHost · 世界与实验管理** | 提供 `WCA`、控制台路由、每机器人专用传感/控制端口及聊天桥，管理 Episode 生命周期、时钟租约、告警与任务派发。 | [server.py](../../steward/src/steward/world/server.py) · [chat.py](../../steward/src/steward/world/chat.py) |
| **Authoring · 场景与资产** | 生成、物理校验并发布家具、器皿、拼图与机器人资产，按摆放或容器关系组装成带初态、任务与目标规则的 Scenario。 | [service.py](../../steward/src/steward/authoring/service.py) |
| **WSim · World Simulator，世界仿真器** | 以固定步长推进 MuJoCo 物理与接触，处理执行器命令及运行期在线编辑（`/wca/edit`）。 | [sim.py](../../steward/src/steward/world/sim.py) |
| **WS · World State、GT · Ground Truth** | WS 表示仿真世界实际状态，是世界侧对照、评分所用的 GT。 | [WS 与 ES](../../steward.md#41-ws-与-es-的关系) |
| **Sensor Renderer · 传感器渲染** | 按感知级别和视角生成仿真相机数据，供 ER 经机器人端口读取。数据可以是 RGB-D 或匿名实例掩码。Phase 0 的理想检测也经机器人端口提供。 | [传感器渲染](../../steward/src/steward/world/sensor_cameras.py) |
| **Observer · 感知评估** | 关联 `ES` 与 `World State`，统计召回率、误检、位置/尺寸误差、类别准确率与 NEES，并监测大尺度幽灵物体或机器人落入估计体内部等严重感知故障。 | [observer.py](../../steward/src/steward/observer/observer.py) |
| **任务评分器 / 阶段核对** | 依据世界真值独立判定任务是否达标，例如杯子落桌、拼图块两两相对位姿（`relative-poses`）、螺钉紧固或家务三阶段核对。 | [goals.py](../../steward/src/steward/world/goals.py) · [chores_check.py](../../steward/src/steward/world/chores_check.py) |

`Observer` 评估“机器人认得、记得准不准”，任务评分器评估“事情做成没有”；两者结果只服务于控制台展示与离线分析，不反向输入机器人。

**Asset** 是可复用的仿真资产模板，例如杯子。**Scene** 把杯子、桌子和机器人摆到具体位置。**Scenario** 在场景上定义实验配置，可附任务和验收目标。**Episode** 是加载该 Scenario 后实际跑的一轮。**Tick** 是 WSim 推进物理的一步。 [资产与实验术语](../../steward.md#21-steward-领域术语)

### 共用基础设施与外部服务

| 模块 | 主要职责 |
| --- | --- |
| **DeepSeek Harness** | 为 `Ego Harness` 与 `World Harness` 提供统一的模型适配、Agent Loop、PTC 代码执行（`run_code`）、持久化会话日志与插件扩展机制。 |
| **外部模型服务** | 提供主任务推理大模型，以及按需启用的关键帧开放词汇分割（SAM 3.1）和资产/视觉生成等远程模型能力。 |

### Steward 仿真主链的关键类

以下类图以仿真基线 `b0af02e596` 为准。菱形表示类持有并管理的对象，普通箭头表示引用，虚线箭头表示调用或数据依赖。第 3 节接着展示 DSH 与 Steward 的 TypeScript 工具层。

#### 世界侧与 Episode 生命周期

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

`StewardHost` 经 `AuthoringService` 取得场景并在加载 Episode 时替换 `WorldSim`。`SensorCameras` 与 `Observer` 通过回调读取当前仿真实例，机器人端口收到 ES 遥测后交给 `Observer.ingest()`。任务目标由世界侧 `goals.evaluate()` 独立评分。 [StewardHost](../../steward/src/steward/world/server.py#L83) · [AuthoringService](../../steward/src/steward/authoring/service.py#L39) · [Observer](../../steward/src/steward/observer/observer.py#L39) · [目标评分](../../steward/src/steward/world/goals.py)

`steward up` 把 Episode 切换回调接到 `EgoSupervisor`，由它管理已登记构型的 Ego Runtime 子进程。`HarnessChat` 负责启动单轮 DSH 进程，并在 Python `_Agent` 记录中保留 profile 和 DSH session ID。 [EgoSupervisor](../../steward/src/steward/cli.py#L321) · [HarnessChat](../../steward/src/steward/world/chat.py#L298) · [仿真 Console 的会话启动与临时 patch](#仿真-console-的会话启动与临时-patch)

#### 机器人运行时与技能作业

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

`RobotLink` 通过 HTTP 向世界侧机器人端口读取传感器、发送动作和上报 ES。`EgoEstimator` 维护物体轨迹并生成估计场景，`Esim` 据此预测动作。`EgoRuntime.run()` 检查控制权并校验、消费预测收据后，交给 `SkillExecutor` 启动 `Job`。执行器经运行时提供的回调，将动作通过 `Arm` 转换后交给 `RobotLink`。仿真 Cobot 使用 `PiperArm`。 [RobotLink](../../steward/src/steward/ego/runtime.py#L171) · [EgoRuntime](../../steward/src/steward/ego/runtime.py#L312) · [Esim](../../steward/src/steward/ego/esim.py#L161) · [SkillExecutor](../../steward/src/steward/ego/skills.py#L199) · [PiperArm](../../steward/src/steward/ego/cobot_arm.py#L122)

#### WS 与 ES 的场景数据模型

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

`Entity.body` 取 `RigidTree` 或 `Deformable`。`WorldSim` 导出 `mode="world"` 的世界态 WS，`EgoEstimator.to_scene()` 根据机器人观测构造 `mode="ego"` 的自我态 ES，供 `Esim` 预测。两者分别维护自己的 `SceneState` 数据，`Observer` 在世界侧对齐后比较。 [SceneState](../../steward/src/steward/scene/schema.py#L377) · [WS 导出](../../steward/src/steward/world/sim.py#L939) · [ES 构造](../../steward/src/steward/ego/estimator.py#L5785)

## 3. 软件架构与 Harness 插件组装

![Steward 系统架构，单机器人视角](steward-architecture-v2.png)

上图从软件依赖与运行边界展示单机器人部署结构（虚线表示基于上游公开扩展点的插件组装依赖，实线表示运行期进程间通信）：

- **零侵入复用上游基础设施**：Steward 不分叉修改 DeepSeek Harness 的 `agent-loop`，而是通过 `Bundle / Profile / Patch` 组装出独立的 Cordis 插件树（构建脚本生成机器人侧 `ego` profile，以及世界侧 `world` 与控制台对话使用的 `world-task` profile）。两边共用模型适配、Agent Loop 与会话日志等上游通用插件，依靠挂载不同的业务工具插件与安全约束划分权限。 [软件架构设计](../../steward.md#61-需要几个-harness-实例)
- **两套 Harness 的严格工具边界**：`WH` 挂载 `@steward/dsh-world` 与世界工具插件，经 `WCA` 操作资产、场景与仿真；`EH` 挂载 `@steward/dsh-ego`、机器人工具、持久能力库（`@steward/dsh-tool-ego-capabilities`）、失败反思（`@steward/dsh-ego-reflection`）与安全守卫（`@steward/dsh-robot-safety`），同时显式禁用继承自 `dsh-base` 的 shell、文件、网页、工作流与后台任务工具，确保机器人只能通过 `ctx.ego` 感知和行动。
- **工具与 HTTP 调用**。EA 生成 `run_code` 程序，程序调用 Ego 工具，工具经 `ctx.ego` 的 HTTP 客户端请求 ER。WH 的世界工具经 `ctx.world` 的客户端请求 WCA（World Control API）。 [Ego 客户端](../../steward/dsh/packages/dsh-ego-runtime-client/src/index.ts) · [世界客户端](../../steward/dsh/packages/dsh-world-client/src/index.ts)
- **慢速推理与实时运行时的进程解耦**：本机 Harness 管理会话并调用模型服务。固定步长物理仿真由 `WSim` 负责，高频感知融合、收据二次校验、运动插补与急停保护由独立的 Python `Ego Runtime` 子进程负责。[部署与进程分布](#默认部署与进程分布) · [真机连接](#跨机器仿真与实体机器人)

### DSH 的 Profile 与工具插件

**DSH 用 profile、bundle 和 patch 组装应用，Cordis 加载插件并接线服务，Node.js 根据 npm 包的 `exports` 解析模块。** Steward 在这些通用机制上实现了 `ego` profile、`ctx.ego` 服务和机器人工具。在仿真 `ego` profile 中，`dsh-bundle-ego` 的 provider 行加载 `dsh-ego-runtime-client`，工具行加载 `dsh-tool-ego`。两者通过 `ctx.ego` 协作。 [DSH 的 Profile 与 bundle](../../docs/architecture.md#profiles-and-bundles) · [仿真 Ego bundle](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml)

| 概念 | 归属 | Steward 的仿真实例 |
| --- | --- | --- |
| **Profile** | DSH 启动配置 | `--profile ego` 选择机器人专用的 profile，它声明要加载的 bundles。 |
| **Package 与模块入口** | npm 包管理和 Node.js 模块解析 | `@steward/dsh-tool-ego` 是一个包。`package.json` 的 `exports` 把包名或包子路径映射到运行时模块。 |
| **Bundle** | DSH 的配置打包格式 | `@steward/dsh-bundle-ego` 是带 `dsh.bundle.patch` 声明的 npm 包。它的 `cordis.patch.yml` 提供 provider、工具和守卫等插件配置。 |
| **Patch 与插件行** | DSH 叠加 patch，Cordis 加载插件 | 行的 `id` 标识配置，`name` 指向模块，`config` 传给插件。仿真 Console 按 `steward-ego-runtime` 找到已有行，配置本轮 ER 地址和控制者。 |
| **服务定义与 provider** | Cordis 服务机制 | `dsh-ego` 定义 `EgoService` 和 `ctx.ego`。`dsh-ego-runtime-client` 提供 `EgoRuntimeClient` 实例，实现对仿真 ER 的 HTTP 调用。 |
| **插件与工具注册** | Cordis 加载插件，DSH 管理模型工具 | `dsh-tool-ego` 的 `apply(ctx)` 向 `ctx.tools` 注册 `ego_predict`、`skill_run` 等工具。每个工具定义模型可见的名称、参数和执行函数。 |

`dsh` 是命令入口。启动时，`loadProfile()` 把 `package.json` 的 `dsh.profile.bundles` 解析成 `Profile.layers`。每个 `ProfileLayer` 对应一个已解析的 bundle，其 `dsh.bundle.patch` 指向该包提供的配置文件。DSH 按层叠加 `PatchOptions`，得到交给 Cordis 的 `EntryOptions`。启动函数 `boot()` 组装 Cordis `Context`，Loader 根据生效的插件配置加载模块。图中的类型以 Steward 锁定的 DSH `0.2.1-rc.3` 为准，省略了与这条调用链无关的字段。 [Steward 的 DSH 版本](../../steward/dsh/package.json#L17) · [Manifest 声明](../../packages/util/package-manifest/src/types.ts#L70) · [Profile 解析](../../packages/boot/app-boot/src/profile.ts#L74) · [DSH 启动](../../packages/boot/app-boot/src/index.ts#L1201)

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

同一份配置可以让 Loader 加载不同职责的模块。以仿真为例，`dsh-ego-runtime-client` 导出继承 `EgoService` 的 `EgoRuntimeClient`，它经 HTTP 调用 ER。`dsh-tool-ego` 导出的 `apply(ctx)` 使用 `ctx.ego`，并把工具注册到 `ctx.tools`。 [Cordis Entry](../../vendor/loader/src/config/entry.ts#L10) · [工具包导出](../../steward/dsh/packages/dsh-tool-ego/package.json) · [工具注册](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L477) · [EgoService](../../steward/dsh/packages/dsh-ego/src/index.ts#L272) · [EgoRuntimeClient](../../steward/dsh/packages/dsh-ego-runtime-client/src/index.ts#L29)

### DSH 的 Agent、Session、Tool 和 Skill

**Agent 推进任务，Session 保存对话和工具事件，工具和技能的目录由当前进程中的服务提供。** 在 Console 使用的 headless 入口中，runner 经 `ctx.agents` 创建或恢复 Agent。默认的 `AgentLoop` 作为工厂创建 `ReactLoopAgent`，后者持有本轮驱动的 `Session`。`SessionStore` 管理进程内加载的 Session，`SessionPersistence` 提供持久存储。Console 每轮会启动新 DSH 进程，续聊通过 Session ID 恢复历史，并按这一轮的配置重新注册工具。 [Agent 与工厂](../../docs/subsystems/core.md#creation-and-ownership) · [Session 与持久化](../../docs/subsystems/session.md)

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

图中 `ToolRuntime` 是 Steward 锁定版里 `ctx.tools` 的实现类，当前仓库的 DSH 源码在同一服务位置使用 `ToolsService` 这个名称。`skillTool` 是 DSH 的 `skill` 工具实例，它通过 `ctx.skills` 读取技能正文。使用文件型 provider 时，正文来自 `SKILL.md`，读出的内容供 Agent 决策。 [当前 DSH 工具服务](../../packages/core/tools/src/index.ts#L99) · [DSH skill 工具](../../packages/skill/tool-skill/src/index.ts#L80) · [SkillRegistry](../../packages/skill/skill/src/index.ts#L356) · [文件型技能 provider](../../packages/skill/skill-filesystem/src/index.ts#L149)

| 容易混淆的名称 | 对应对象与职责 |
| --- | --- |
| **DSH Skill** | `SkillDefinition`，包含供 Agent 阅读的说明和元数据，例如一份工作流程。 |
| **DSH Tool** | `ToolDefinition`，包含工具参数与可执行函数。比如 `ego_predict` 会向 ER 请求预测。 |
| **Steward 的程序能力** | `Capability`，能力库保存的编排代码，可被 `run_code` 复用。 |
| **Steward 的机器人技能** | `EgoSkill` 表示 `pick`、`place`、`navigate` 等动作名，由 Python ER 的 `SkillExecutor` 执行。 `skill_run` 是启动这类技能作业的 DSH 工具。 |

搬杯任务如果配有 `SKILL.md`，EA 可以先用 `skill` 工具读取操作说明，再经 `run_code` 调用 `ego_predict` 和 `skill_run`。ER 的 `SkillExecutor` 执行最后的抓放动作。 [机器人工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [EgoSkill](../../steward/dsh/packages/dsh-ego/src/index.ts#L38) · [Capability](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts#L70) · [SkillExecutor](../../steward/src/steward/ego/skills.py#L199)

### Steward 工具与 HTTP 客户端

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

`dsh-tool-ego` 与 `dsh-tool-world` 的插件入口把 Cordis 服务传给各自的工具工厂函数，再把返回的工具定义注册到 `ctx.tools`。以搬杯为例，`ego_predict` 经 `EgoRuntimeClient` 获取预测收据，`skill_run` 再提交收据 ID，Ego API 把 Python `Job` 的数据以 JSON 返回，对应 TypeScript 的 `SkillJob`。 [机器人工具注册](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L478) · [世界工具注册](../../steward/dsh/packages/dsh-tool-world/src/index.ts#L267) · [EgoService](../../steward/dsh/packages/dsh-ego/src/index.ts#L272) · [WorldService](../../steward/dsh/packages/dsh-world/src/index.ts#L54) · [EgoRuntimeClient](../../steward/dsh/packages/dsh-ego-runtime-client/src/index.ts#L29) · [WorldApiClient](../../steward/dsh/packages/dsh-world-client/src/index.ts#L23)

### 仿真 Console 的会话启动与临时 patch

**`ego` profile 决定 EA 有哪些工具，临时 `--patch` 决定本轮工具要连哪个仿真 ER。** 安装时，`setup-dsh-profiles.sh` 默认以 `headless` 为模板在机器人自己的 DSH home 创建 `ego` profile，并安装 `dsh-bundle-ego`。这个 bundle 声明了 `ctx.ego` 的 HTTP provider、机器人工具和守卫，并把工具调用配置为 PTC。启动 DSH 时依次应用 profile 的 bundles、profile patch、home patch 和命令行 `--patch`。最后一层按插件行 ID 覆盖配置。 [安装脚本](../../steward/scripts/setup-dsh-profiles.sh#L15) · [Ego bundle](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml) · [DSH 配置层](../../docs/architecture.md#profiles-and-bundles)

![仿真 Console 会话启动流程。StewardHost 分别用临时 patch 传连接配置，用标准输入传任务，DSH 经 Ego API 调用仿真 ER。](assets/steward-sim-console-patch-flow.png)

1. **接受操作员消息。** 操作员在机器人对话发出“把杯子放到桌上”，浏览器发 `POST /console/chat`，请求里的 `agent: "robot"` 选中机器人会话。StewardHost 交给 `HarnessChat.send()` 检查目标、配置和忙碌状态。接受后立即返回消息 ID，后台线程开始处理本轮。 [Console 提交入口](../../steward/src/steward/world/console.html#L1055) · [后端路由](../../steward/src/steward/world/server.py#L488) · [回合准入](../../steward/src/steward/world/chat.py#L359)
2. **生成配置并申请控制权。** `HarnessChat._run()` 用 `tempfile.mkstemp()` 创建一个形如 `steward-robot-xxxx.yml` 的文件，把 `agent.patch()` 返回的 YAML 写进去。机器人 patch 从当前 `config.ego_api` 取 ER 地址，控制者用固定标识 `operator`。随后 Host 通过 ER 的 `POST /ego/control` 请求 `acquire`。取得控制权后才启动 DSH。 [机器人 patch 与控制钩子](../../steward/src/steward/world/chat.py#L312) · [控制接口调用](../../steward/src/steward/world/chat.py#L452) · [临时文件与子进程](../../steward/src/steward/world/chat.py#L524)
3. **启动 DSH 并传入任务。** Host 在机器人自己的工作目录里启动 `dsh --profile ego --patch <临时文件> --json -`，并把进程的 `DSH_HOME` 指向该机器人。末尾的 `-` 表示任务从标准输入读取。首轮输入包含机器人说明、能力库摘要和任务文本。续聊时，Host 用 `--session-id` 接续已有会话并发送新任务。 [DSH 启动与标准输入](../../steward/src/steward/world/chat.py#L524)
4. **调用 ER 并回显。** `ego` profile 中已有的工具使用 patch 里的连接地址。以搬杯为例，EA 通过 `run_code` 调用 `ego_predict`、`skill_run`，仿真 ER 负责预测和执行。HarnessChat 从 DSH 的 JSON 输出取出 Session ID、模型文本和工具事件。Console 轮询 `GET /console/chat` 展示进度和结果。 [Ego 工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [JSON 事件处理](../../steward/src/steward/world/chat.py#L639) · [Console 轮询](../../steward/src/steward/world/console.html#L1043)
5. **收尾与续聊。** 回合退出后，Host 在 `finally` 删除临时文件，对已取得的控制权调用 `release`，并清理忙碌状态。下一条消息会生成新的 patch 和 DSH 子进程，可通过已记录的 Session ID 延续原对话。 [回合清理](../../steward/src/steward/world/chat.py#L591)

在使用默认 ER 端口时，第 2 步写出的机器人 patch 内容如下。它的 `id` 对应 bundle 中已有的 provider 行。DSH 用这两个字段替换该行的 `config`，`timeoutMs` 等未指定字段取 provider schema 的默认值。 [配置生成](../../steward/src/steward/world/chat.py#L312) · [Ego 客户端配置](../../steward/dsh/packages/dsh-ego-runtime-client/src/index.ts#L30)

```yaml
- id: steward-ego-runtime
  config:
    endpoint: 'http://127.0.0.1:7420'
    owner: operator
```

Console 的**世界对话**也走同一个 `HarnessChat._run()`。请求选中 `agent: "world"` 时，Host 启动 `world-task` profile，临时 patch 只给 `steward-world-api` 设置当前 WCA 地址。世界对话没有机器人控制权的获取和释放钩子。手动使用 `scripts/run-ego.sh` 时，脚本直接从机器人自己的 DSH home 启动 `ego`；本节的临时文件生成和清理由 Console 的回合启动器负责。 [世界对话配置](../../steward/src/steward/world/chat.py#L307) · [手动启动脚本](../../steward/scripts/run-ego.sh)

流程图由内置 Image Gen 生成。 [生成提示词](assets/steward-sim-console-patch-flow.prompt.txt)

#### 「把杯子放到桌上」对象图

以单机仿真的 `phase0-kitchen` 为例，操作员在 Console 给 `robot-1` 发出「把杯子放到桌上」。抓杯的 `pick` 和放杯的 `place` 共用一条执行链，图中的收据和作业以 `pick` 为例。能力分支演示怎样把整个搬杯程序保存下来供后续任务复用。

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 28, "rankSpacing": 30, "wrappingWidth": 260, "subGraphTitleMargin": {"top": 6, "bottom": 12}}}}%%
flowchart TB
    console["console : Steward Console<br/>消息 = 把杯子放到桌上"]
    host["host : StewardHost<br/>WCA / Console HTTP :7400"]
    chat["chat : HarnessChat<br/>机器人对话记录保存 Session ID"]
    worldSim["sim : WorldSim<br/>phase0-kitchen 的当前 Episode"]
    worldHarness["World Harness · 独立世界对话<br/>world-task · 经 WCA 编排世界"]
    profile["ego : Profile<br/>bundle = dsh-bundle-ego"]
    patch["patch : 临时 YAML<br/>id = steward-ego-runtime<br/>endpoint = http://127.0.0.1:7420<br/>owner = operator"]

    subgraph dshProcess[" "]
        harness["harness : Ego Harness<br/>本轮 Node.js 进程"]
        agent["agent : Ego Agent"]
        session["session : DSH Session<br/>保存消息与工具事件"]
        program["program : PTC 任务程序<br/>在 run_code 中编排机器人工具"]
        client["egoClient : EgoRuntimeClient"]
        harness -->|"运行"| agent
        agent -->|"使用"| session
        agent -->|"提交 run_code"| program
        program -->|"ego_predict / skill_run"| client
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
    motion["pick · 机器人运动技能<br/>运行抓取逻辑"]
    job["job : Job<br/>skill = pick · 本次执行状态"]
    worldState["ws : World State<br/>真值实体 w:cup-1 · w:table-1"]
    observer["observer : Observer<br/>在世界侧比较感知误差"]

    console -->|"POST /console/chat<br/>agent = robot"| host
    host -->|"持有 · 转交消息"| chat
    host -->|"持有"| worldSim
    chat -->|"取得控制权后启动 dsh<br/>stdin 传任务"| harness
    chat -->|"生成"| patch
    chat -.->|"收到 agent = world 时启动"| worldHarness
    profile -.->|"--profile ego<br/>装载工具与客户端"| harness
    patch -.->|"--patch · 覆盖客户端配置"| client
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

`HarnessChat` 通过 Ego API 获取并在本轮结束后释放控制权。下一条机器人消息启动新的 Harness 进程，通过已保存的 `--session-id` 恢复同一 Session。`SkillExecutor` 与 ESim 都由 Ego Runtime 持有，执行器通过 RobotLink 把动作送到世界侧。 [会话与控制权](../../steward/src/steward/world/chat.py#L524) · [运行时与执行器](../../steward/src/steward/ego/runtime.py#L312)

`pick` 和 `place` 是机器人运动技能。`skill_run` 是提交预测收据、启动技能作业的 DSH 工具。若配置了相关 **DSH Skill**，Agent 可以用 `skill` 工具读取操作说明。若能力库已有适用的 **capability**，任务程序可以用 `capability_get` 取回代码，在 `run_code` 中复用。 [运动技能执行](../../steward/src/steward/ego/skills.py#L352) · [DSH 技能与工具](#dsh-的-agentsessiontool-和-skill) · [程序能力](#4-代码化策略与能力迭代)

`move_cup_to_table` 是示例名称。能力库按名称保存当前记录。同名保存时，代码变化才递增版本并重置状态与运行统计。能力库用取回该能力的 `run_code` 结果计分，程序无错误结束记为成功。搬杯是否完成，仍需用新观测核对。 [版本更新](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts#L159) · [复用计分](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts#L281)

内置 `phase0-kitchen` 提供任务文本。对杯子是否由桌面支撑的独立真值验收由 `steward demo` 和端到端测试执行。Console 对话中的机器人可用新观测自查，Observer 则用遥测评估感知。 [厨房场景定义](../../steward/src/steward/authoring/service.py#L787) · [搬杯验收](../../steward/tests/test_e2e.py#L15)

## 4. 代码化策略与能力迭代

在模型驱动模式下，`Ego Harness` 将工具调用配置为 PTC（Programmatic Tool Calling，`mode: ptc`）：LLM 不必每移动一步都经历一次大模型往返，而是通过 `run_code` 编写或取回一段 TypeScript 程序（Code as Policies，CaP），在本地连续完成条件分支、循环观测、预测核验与多步动作编排，每次嵌套工具调用仍经过同一安全守卫与预测收据检查。 [代码化策略说明](steward-code-as-policy.md)

![Steward：能力分层与技能迭代](steward-capability-layers-and-skill-iteration.png)

### 三层能力结构（对应图左）

| 层次 | 载体与存放位置 | 职责边界 |
| --- | --- | --- |
| **LLM 当次任务程序** | `run_code` 内执行的 TypeScript 代码（同一运行期内存环境可暂存变量与辅助函数） | 面向当前指令组织观测查询、目标筛选、参数计算、循环调用与结果自查；可直接调用底层工具，也可组合已保存的 `capability`。 |
| **可复用 capability** | 机器人私有目录 `DSH_HOME/steward-capabilities/*.json` | 经 `capability_save` 持久化、跨会话与跨场景由 `capability_list` / `capability_get` 取回的程序：通用单步或局部操作存为 `skill`，多能力串联的任务流程存为 `recipe`。保存时禁止硬编码 `e:123` 等当次实体 ID，具体对象与坐标须由参数传入。 |
| **内置工具与底层运行时模块** | `dsh-tool-ego` 插件与 Python `EgoRuntime` | 提供 `ego_observe`、`ego_predict`、`skill_run` 等原子接口，以及反投影、分割、卡尔曼/体素融合、几何规划、`pick` / `place` / `navigate` 等底层实现；部分感知子模块在运行时内部自动工作，不直接暴露为 LLM 工具。 |

广义上三层都属于机器人能力；但在代码与工具命名中，`capability` 专指能力库里保存的可执行程序，既不同于 Python `SkillExecutor` 的底层运动技能，也不同于 DeepSeek Harness 中以 Markdown 编写的说明型 `SKILL.md`。

### 从执行反馈到版本演进（对应图右与图底）

1. **任务内反思与显式落库分开**：程序在 `run_code` 中运行后（① → ②），结合工具返回与更新后的 `ES` 暴露失败原因（③）；`@steward/dsh-ego-reflection` 触发反思并指导模型修改当前程序重试（④ → ⑤）。**任务内反思不会自动改写能力库**；只有模型确认做法有效并主动调用 `capability_save` 时才写入能力库（⑥），且代码变更会使 `version + 1`、状态重置为 `candidate` 并清空旧版统计。
2. **版本晋升与淘汰规则**：能力库按运行账本（`CapabilityRunLedger`）统计使用结果——默认在两个不同统计 run 中无错结束晋升为 `verified`，连续失败三次标记为 `deprecated`（模型也可调用 `capability_delete` 附原因归档至 `forgotten/`）。
3. **验证强度的边界（对比 ASPIRE）**：Steward 与 ASPIRE 共享“写程序 → 执行 → 反馈反思 → 修订积累”的外循环范式，但当前能力库自动计分主要依据取用该能力的 `run_code` 是否无报错退出，且不强制要求跨不同场景复现，因此 **`verified` 仅代表运行统计状态，不等于物理目标已达成或跨场景泛化已证实**。物理成败仍需程序结合新观测自查，并由实验侧真值评分器与留出场景评测独立确认。 [能力库实现](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

## 5. 仿真运行案例

### 把杯子放到桌上

![杯子搬运示例，EA 理解任务，ER 建立 ES 并执行，EA 和世界侧各自核验](assets/steward-ego-world-cup-example.png)

1. 操作员下达“把杯子放到桌上”。EH 管理对话，EA 根据任务和工具结果选择下一步。启用自动派发时，StewardHost 也可以在加载 Scenario 后递交这句话。
2. ER 从机器人视角获取观测，将杯子和桌子的估计写入 ES。目标暂时不可见时，EA 可以查已知物体或调用环顾技能。
3. 对抓取和放置等需要预测的技能，编排程序先调用 `ego_predict`，再把预测收据交给 `skill_run`。ER 校验后运行技能，经 Robot Port 让动作作用于仿真世界。
4. EA 用新观测判断搬运结果。脚本版 `steward demo` 复用 Ego API，并检查 WS 中杯子是否由桌面支撑，可以单独检验感知和动作链路。 [厨房任务代码走读](phase0-kitchen-代码走读.md) · [脚本版验收](../../steward/src/steward/cli.py#L486)

### World Harness 建一个新厨房

在 `llm-kitchen` 验收中，WH 按文字描述构建并验证房间、操作台和小餐桌，复用已有杯、碗、盘和机器人资产。它经 WCA 调用 `asset_create`、`scene_compose` 和 `scenario_save` 来建场和保存实验配置。加载后，操作员或启用自动派发的 StewardHost 可以把搬杯任务交给 EH。 [模型驱动验收记录](../../steward.md#135-已验证) · [世界工具](../../steward/dsh/packages/dsh-tool-world/src/index.ts)

### 机器人没看见杯子被挪走

实验员可以让 WH 用 `world_edit` 挪动未被夹持的杯子。WS 会记录新位置，视线受挡时 ES 可能仍保存旧位置。ER 获得新观测后更新估计，Observer 可比较前后的 ES 与 GT，判断机器人何时发现变化。现有工具支持人工发起的移动、增删。按物理条件自动注入扰动的触发器是设计中的后续能力。 [世界编辑接口](../../steward/dsh/packages/dsh-tool-world/src/index.ts) · [设计与实现差异](../../steward.md#136-与设计的偏差)

### phase0-chores 家务循环

`phase0-chores` 是 `steward up` 默认加载的多阶段厨房场景；场景名仅选定厨房初态与任务描述，感知级别（`phase0`、`phase0-misnamed`、`phase1`、`phase1-sam`）通过 `--phase` 或控制台顶栏独立配置。以 `phase0`（理想感知）为例，`WSim` 按相机视野与遮挡生成带距离噪声的类别和有向包围盒（不含 `w:` 真值 ID，关闭抽屉内的物品不可见，透明高脚杯每帧仅有固定检出概率），`Ego Runtime` 据此融合维护 `ES`。 [场景定义](../../steward/src/steward/authoring/service.py) · [感知级别配置](../../steward/src/steward/phases.py)

#### 一轮家务的三阶段闭环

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

以第 ③ 阶段**双抽屉对调**为例：初始状态下餐边柜抽屉装有玩具熊与手枪模型，柜子抽屉装有玩具飞机、药瓶与香水瓶。抽屉关闭时内部物品被遮挡，机器人必须先导航停靠并拉开两只抽屉、重新感知抽屉内露出的轨迹，再因单只抽屉伸出空间放不下两边全部物品，先将餐边柜抽屉物品暂放到餐边柜台面，把柜子抽屉物品移入餐边柜抽屉，最后将暂存物品移入柜子抽屉并关好两只抽屉。阶段结束后，`chores_check` 读取交换前后的 `World State` 核对两只抽屉的内容集合与闭合状态。 [家务步骤实现](../../steward/src/steward/chores.py) · [阶段真值核对](../../steward/src/steward/world/chores_check.py)

在持续循环模式（`--rounds 0`）下，遇到可移动障碍物挡路（`ESim` 返回 `blockers` 与靠墙停放点 `parkAt`）时，流程先搬开障碍再重试；若同一阶段连续因同类原因失败或整轮三阶段均失败，则判定为活锁，先由规则诊断器（`diagnosis.py`）汇总机器人侧失败证据，执行后撤与多观察点环顾自救；自救后仍无进展则发出红色告警并等待操作员确认。 [自我诊断](../../steward/src/steward/diagnosis.py) · [家务流程图解](phase0-chores-流程图.md)

#### 时序对照：确定性脚本编排 vs 模型驱动执行

同一场景既可由不依赖大模型的 Python 脚本 `steward chores` 编排，也可交给 `Ego Harness` 由大模型驱动；两者共用 `Ego API`、预测收据与 `Ego Runtime` 技能执行，通过 `/ego/control` 独占控制锁避免同时下发动作（运行脚本连接到 `steward up` 时需加 `--no-dispatch-task`，防止主机自动向 `EH` 派发场景任务）。 [CLI 入口](../../steward/src/steward/cli.py)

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
        Host->>WH: 启动或续接 world-task 会话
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
        Host->>EH: 开启或续接 ego 会话，获取独占控制权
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

阅读实验与运行记录时，需要将三类信号分开核对：**模型的完成汇报**（来自 `EH` 对自身观测的判断）、**技能的执行结果**（来自 `SkillExecutor` 对本体动作是否受阻或到位的判断）以及**世界侧真值验收**（来自 `chores_check` 或 `goals.py` 对 `World State` 的独立核查）。三者一致才能确认任务既按预期执行、又在物理世界中真正达标。

## 6. 原型进展与演进边界

对照[系统设计第 13 节的实现记录](../../steward.md#13-implementation-progress)，当前代码已落地的能力与后续路线图边界如下：

| 维度 | 当前已实现机制 | 已知限制与后续演进目标 |
| --- | --- | --- |
| **感知分级与双相机** | 支持 `phase0`（带噪检测）、`phase0-misnamed`（类别混淆，验证反思）、`phase1`（RGB-D + 匿名实例掩码 + 形状/颜色先验）与 `phase1-sam`（RGB-D + 关键帧 SAM 3.1 分割）运行期热切换。移动本体 `steward-bot` 已由早期单头部相机（环顾基线中 `phase1` 召回率 1.00、`phase1-sam` 0.71 且重复运行有波动）升级为**头部高分远距相机 + 俯视广角近距相机**，配合支撑面放大裁剪显著改善了桌边近距盲区与小物体召回。 | `phase1` 的几何/颜色先验与场景角色规则仍带部署环境先验；`phase1-sam` 在等待远程分割期间会续租暂停仿真时钟（[§13.7.7](../../steward.md#1377-sam-31-接入phase1-sam)），而真实物理世界不会等待推理完成。SAM 3D 几何补全与实机异步延迟处理仍在推进。 |
| **本体与动作技能** | 已注册移动操作机器人 `steward-bot` 与双臂桌面平台 `cobot-magic` 两类本体（[§13.2](../../steward.md#132-已实现功能)），覆盖导航、抓放、翻面、倾倒、开关抽屉及拼图/螺钉装配等场景。 | 仿真抓取与抽屉拉动仍采用捕获附着、滑轨 PD 驱动等原型简化；复杂接触对齐、抗滑移控制与局部操作模型（S1）接入属于后续重点。 |
| **内部预测（ESim）与扰动** | `ESim` 提供基于 `ES` 的平面路径规划、停靠与转身空间检查、可移动阻挡识别及启发式风险评分；世界侧支持 `/wca/edit` 在线移动、增删实体。 | 完整的接触动力学推演、信念采样验证与带合理性策略守卫的自动物理扰动触发器（Phase 2，[§4.3](../../steward.md#43-esim自我仿真)、[§6.13](../../steward.md#613-交互式动态扰动)）尚未开始。 |
| **长时监督、多机与实机** | 支持会话级任务反思、能力库程序跨任务复用、活锁自我诊断与控制台人工接管。 | 执行中细粒度进度上浮与中断交接、长时复杂任务（Phase 3，[§6.8](../../steward.md#68-长时任务以准备一顿晚餐为例)）、多机器人显式通信（Phase 4）及实体机器人 HAL 部署校准（Phase 5）仍在路线图上。 |

## 7. 继续阅读

- [Steward 概览与阅读指南](Steward-概览与阅读指南.md)：按研究定位、真机与数字孪生、五类记忆及实验设计串联全部文档。
- [Steward 逻辑链](steward-逻辑链.md)：快速梳理“为什么做、S2/S1/S0 怎样运行、下一步怎样演进”的核心主线。
- [机器人代码走读](steward-code-walkthrough.md)：从 CLI 启动、感知更新、预测收据到技能落地的源码级追踪路径。
- [代码化策略与能力积累](steward-code-as-policy.md)：详解 `ctx.ego`、`run_code` 与 `steward-capabilities` 的持久化及计分细节。
- [感知与定位说明](steward-perception-models-and-object-localization.md)：对比四种感知配置、三维反投影定位与多帧轨迹融合。
- [phase0-kitchen 流程图](phase0-kitchen-流程图.md) · [phase0-chores 流程图](phase0-chores-流程图.md) · [puzzle-greatwall 流程图](puzzle-greatwall-流程图.md)：分别以单步搬杯、多阶段循环家务与跨任务拼图复用拆解完整调用链。
- 核心术语简图和杯子搬运图由内置 Image Gen 生成。 [生成提示词](assets/steward-ego-world-glossary.prompt.txt)
