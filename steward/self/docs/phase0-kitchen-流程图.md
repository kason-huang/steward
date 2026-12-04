# phase0-kitchen 时序图与流程图

`phase0-kitchen` 的任务是把料理台上的杯子搬到餐桌。本文沿用 [phase0-chores 流程说明](phase0-chores-流程图.html) 的分步结构，解释初态、两个执行入口、四种感知配置、抓取放置和验收。图表示当前代码的执行关系，不代表一次实际运行已成功。

这里的“四个感知阶段”指代码中四个可选级别：`phase0`、`phase0-misnamed`、`phase1`、`phase1-sam`。一次任务选择其中一种，不需要按顺序跑完四种；它们也不是 Phase 0、1、2、3。四种配置最终都形成 Ego State，供同一套预测和技能执行使用。

- [任务、初态与成功条件](#任务初态与成功条件)
- [两个执行入口与职责](#两个执行入口与职责)
- [四个感知阶段总览](#四个感知阶段总览)
- [四种感知配置的详细流程](#四种感知配置的详细流程)
- [完整任务的六个环节](#完整任务的六个环节)
- [失败、等待和取消](#失败等待和取消)
- [世界验收与四阶段对比](#世界验收与四阶段对比)
- [代码与验证入口](#代码与验证入口)

## 任务、初态与成功条件

### 原始任务

> 把杯子放到桌上。

任务来自 `KITCHEN_TASK` 和 `build_default_kitchen()` 保存的场景任务。原任务没有要求搬碗、排列餐具、打开抽屉或循环执行。这些属于其他场景。

| 世界初始对象 | 初态与本任务作用 |
|---|---|
| `w:cup-1` | 杯子在 `w:counter-1` 料理台上，搬运目标 |
| `w:table-1` | 餐桌，目标支撑面 |
| `w:bowl-1` | 碗在料理台上，可能影响可达空间，不是搬运目标 |
| `w:plate-1` | 盘子在餐桌上，放置规划需要考虑已有物体 |
| `w:cabinet-1` | 带抽屉的柜子，此任务无须开抽屉 |
| `w:robot-1` | Steward Bot，从厨房内起始位姿开始观察与运动 |

以上 `w:` ID 是世界构建和验收使用的身份。机器人通过传感器建立 `e:` 跟踪对象；它不应从此表直接取得真实目标坐标来执行动作。

```mermaid
flowchart LR
    A[料理台 counter] -->|初始支撑| C[杯子 cup]
    A -->|初始支撑| B[碗 bowl]
    T[餐桌 table] -->|初始支撑| P[盘子 plate]
    R[机器人] --> O[观察 / 预测 / 抓取 / 搬运]
    C --> O
    O -->|目标结果| D[杯子由餐桌直接支撑]
```

成功有两个视角：机器人在 Ego State 中确认杯子支撑关系变成桌面；世界侧独立确认真实 `supported-by` 关系为 `w:cup-1 → w:table-1`。模型说“完成”、技能 `succeeded` 或一张看起来正确的图片，都不单独等于真值验收通过。

[本地源码：steward/src/steward/authoring/service.py:277](../../steward/src/steward/authoring/service.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/authoring/service.py#L277-L297)

[本地源码：steward/src/steward/authoring/service.py:763](../../steward/src/steward/authoring/service.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/authoring/service.py#L763-L778)

## 两个执行入口与职责

| 入口 | 谁决定下一步 | 执行与检查 |
|---|---|---|
| 控制台 / `up` 的场景任务下发 | Ego Harness 中的模型 | 读状态、观察、预测、运行工具，根据反馈继续；实际策略看会话记录 |
| 专用 `demo` 的 `cup_to_table()` | `mission.py` 的普通 Python 程序 | 环顾、找杯子和桌子、抓取、放置、检查 Ego 支撑关系；CLI 再验世界关系 |

```mermaid
flowchart TD
    A[场景任务：把杯子放到桌上] --> B{编排入口}
    B -->|模型| C[HarnessChat / DSH ego profile]
    C --> D[ego_state / ego_predict / skill_run 等工具]
    B -->|固定脚本| E[cmd_demo / cup_to_table]
    E --> F[mission 帮助函数]
    D --> G[Ego HTTP API]
    F --> G
    G --> H[EgoRuntime / ESim / SkillExecutor]
    H --> I[机器人运动]
    I --> J[传感器与 Ego State 更新]
    J --> D
    J --> F
    I --> K[世界侧独立观察和验收]
```

组件分工：WorldSim 负责物理与传感器数据；ER 负责机器人自身估计、对象跟踪、几何与类别融合；ESim 负责用 Ego State 预测具体动作及风险；技能执行器负责将收据中的计划执行为运动。上层模型或脚本负责选择目标和下一步。Observer 与 World State 检查负责独立评价。

## 四个感知阶段总览

### 四种配置改变什么

| 可选级别 | World 交给机器人 | 谁分割 / 谁识别 | 主要测试难点 |
|---|---|---|---|
| `phase0` | 带噪类别、包围盒、相机相对位姿和自身传感器 | World 提供模拟检测，ER 关联与融合 | 状态估计、规划、物理执行 |
| `phase0-misnamed` | 同上，但类别经配置重命名 | World 修改检测名称；模型可观察、查询、标注来处理语义混淆 | 任务用词与检测名称不同 |
| `phase1` | RGB、深度、匿名实例掩码、自身传感器 | World 提供匿名分割；ER 从几何、颜色、尺寸等估计类别 | 几何反投影、分类、多视角融合 |
| `phase1-sam` | RGB、深度、自身传感器；无 World 实例掩码 | 机器人调用 SAM 3.1 分割，ER 融合语义与几何先验 | 分割漏检、名称误判、服务延迟和小物体 |

`phase1` 的匿名掩码是模拟器提供的分割辅助：它不带世界实体身份，也不直接给出 cup/table 标签；但它仍减轻了机器人分割图像的工作。`phase1-sam` 把这部分工作也交回机器人侧。后者的环境仍然是仿真 RGB-D，不等于现实传感器部署。

```mermaid
flowchart TD
    W[同一厨房物理场景] --> P0[phase0：模拟检测]
    W --> PM[phase0-misnamed：检测名称映射]
    W --> P1[phase1：RGB-D + 匿名实例掩码]
    W --> PS[phase1-sam：RGB-D 无掩码]
    P0 --> EI[Estimator.update]
    PM --> EI
    P1 --> ER[几何反投影 / 类别估计 / 多视角融合]
    PS --> SAM[机器人 SAM 分割 / 标签与掩码]
    SAM --> ER
    EI --> ES[Ego State]
    ER --> ES
    ES --> PLAN[同一预测收据和技能执行链]
```

### 默认选择与运行时切换

Host 的选择顺序为显式 `phase` 或运行时固定选择、场景声明、fallback。`phase0-kitchen` 场景没有声明 `phase`；普通 CLI 的 fallback 是 `LATEST_PHASE = phase1`，而直接使用 `StewardHost` 的构造默认 fallback 是 `DEFAULT_PHASE = phase0`。因此场景名里的 `phase0` 不能作为本次感知配置的证据。

控制台感知选择对应 `POST /wca/phase` 的 `level`；当前级别从 `GET /wca/phase` 返回。切换改变下一批传感器数据，机器人按帧中的 `imaging` 和 `masks` 自动选择分支。切换会固定后续场景加载采用的级别。

```mermaid
sequenceDiagram
    participant U as 操作员
    participant H as StewardHost
    participant W as WorldSim
    participant R as EgoRuntime
    U->>H: 选择某个 level
    H->>H: 验证级别与名称映射
    H->>W: 更新 mode / masks / misnames
    W-->>R: 下一批传感器帧
    R->>R: 按 imaging 和 masks 选择处理分支
    alt 内部感知模式变化
        R->>R: 丢弃非手持物体轨迹，重新感知
    else phase0 与 misnamed 之间切换
        R->>R: 仍是 detections 模式，不走模式变化的清空分支
    end
```

模式变化时运行时保留手持物体和正在运行的技能；这不保证动作中途切换后旧收据仍适合当前观察。做四阶段公平比较时，应各自重置到相同初态、选择级别后等待感知建立，再开始任务。

[本地源码：steward/src/steward/phases.py:14](../../steward/src/steward/phases.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/phases.py#L14-L41)

[本地源码：steward/src/steward/world/server.py:161](../../steward/src/steward/world/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/server.py#L161-L174)

[本地源码：steward/src/steward/world/server.py:206](../../steward/src/steward/world/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/server.py#L206-L229)

## 四种感知配置的详细流程

### 1. phase0：理想检测，仍有噪声与可见性限制

WorldSim 对视场和遮挡通过的对象生成检测；位置、朝向、尺寸带噪，透明物体还可能漏检。检测位姿相对机器人相机，并不附上 `w:` 实体身份。ER 用自身里程计、关节和相机模型把检测变换到估计坐标系，关联已有 `e:` 轨迹并融合。

```mermaid
sequenceDiagram
    participant W as WorldSim
    participant C as 可见性与噪声模型
    participant R as EgoRuntime
    participant E as Estimator
    W->>C: 当前相机与场景物体
    C->>C: 视场 / 遮挡 / 检测噪声
    C-->>R: detections + odometry + joints + gripper
    R->>E: update(frame)
    E->>E: 相机位姿变换 / 轨迹关联 / 融合
    E-->>R: Ego State 对象、支撑、类别与不确定度
```

```mermaid
flowchart LR
    A[可见物体] --> B[模拟检测与噪声]
    B --> C[相机相对观测]
    C --> D[ER 坐标变换]
    D --> E[轨迹关联与估计]
    E --> F[杯子 / 桌面候选]
```

该级别适合隔离验证规划与物理执行；成功不能用来证明 RGB-D 分类或 SAM 召回率。

### 2. phase0-misnamed：几何相同，名称可能不同

生成理想检测时，`misnames` 把真实类别映射为报告名称。当前默认配置包括 `table → dinner table`、`box → picture`；厨房没有 box 时，后者不会凭空新增盒子。缺少必要映射配置的切换会被拒绝。

```mermaid
sequenceDiagram
    participant W as WorldSim
    participant M as misnames 配置
    participant R as ER / Ego State
    participant A as 上层编排者
    W->>W: 生成可见对象的带噪几何
    W->>M: 查询类别报告名称
    M-->>W: 例如 table 改为 dinner table
    W-->>R: 带映射类别的 detections
    R-->>A: 当前实际报告的对象与概率
    A->>A: 判断任务用词与观察是否一致
    opt 模型选择继续核实
        A->>R: 查询 / 观察 / annotate
    end
```

```mermaid
flowchart TD
    A[理想检测] --> B[类别名称映射]
    B --> C[Ego 跟踪与状态]
    C --> D{编排者找到 cup 和 table?}
    D -->|找到| E[继续预测与执行]
    D -->|未找到| F[模型可核实或标注；固定脚本可失败]
```

`cup_to_table` 只按 `categories` 中的 cup/table 概率寻找目标，没有自动把任意别名翻译回 table 的流程。因此不能保证默认名称混淆下固定脚本也会完成；模型具备工具选择空间，也不表示它必然纠正成功。

### 3. phase1：匿名掩码帮分割，机器人自己估计类别

RGB-D 帧含 RGB、深度、匿名实例掩码、相机参数和自身传感器头。掩码编号逐帧打乱，不可当成 `w:` ID 或稳定 Ego ID。ER 按掩码区域反投影点云，估计包围盒、颜色和透明深度缺失特征；形状分类、跨帧关联和多视角积累构成对象状态。

```mermaid
sequenceDiagram
    participant W as WorldSim
    participant R as EgoRuntime
    participant P as perception.segments
    participant E as Estimator
    W-->>R: imaging=rgbd / masks=true
    R->>W: 获取各相机 RGB-D
    W-->>R: rgb / depth / 匿名 mask / header
    R->>P: 解码并反投影每个区域
    P-->>E: 点云 / 颜色 / 缺失深度比例
    E->>E: 几何与类别估计、轨迹关联、多视角融合
    E-->>R: Ego State
```

```mermaid
flowchart LR
    A[RGB-D + 匿名 mask] --> B[有效深度筛选]
    B --> C[相机模型反投影]
    C --> D[估计位置 / 尺寸 / 颜色]
    D --> E[形状分类和跨帧融合]
    E --> F[Ego 对象与支撑关系]
```

杯子、碗和盘子是否认对，主要取决于感知与分类链；模型读取错误类别后盲目执行不会自动使几何正确。模型可通过靠近、换视角和复查获取更好的证据。

### 4. phase1-sam：机器人侧分割与语义几何融合

World 不发送实例掩码。ER 按关键帧策略取图，由配置的 Segmenter 调用 SAM 3.1；全图词汇分割后，对桌面等支撑区域执行小物体裁剪放大分割。还可通过配置启用深度几何补漏，随后清理区域、生成 mask 和标签概率。

```mermaid
sequenceDiagram
    participant W as WorldSim
    participant R as EgoRuntime
    participant S as Segmenter / SAM 3.1
    participant E as Estimator
    W-->>R: imaging=rgbd / masks=false
    R->>R: 关键帧与相机选择
    R->>W: 获取 RGB 与深度
    par 分割语义区域
        R->>S: RGB 全图词汇分割与裁剪分割
        S-->>R: 区域及类别得分
    and 深度几何分析
        R->>R: 清除机器人身体区域 / 计算深度簇
    end
    R->>R: 配置允许时补漏 / 区域清理
    alt 分割成功
        R->>E: RGB-D + mask + labels
        E->>E: 几何反投影、语义与形状融合、跟踪
    else 无分割器或服务失败
        R->>R: 记录告警和失败，本帧只更新自身状态
    end
```

```mermaid
flowchart TD
    A[RGB-D 无 World mask] --> B{需要关键帧?}
    B -->|否| C[更新自身状态，等待后续关键帧]
    B -->|是| D[机器人 SAM 全图与裁剪分割]
    D --> E{分割成功?}
    E -->|是| F[语义 mask + 几何补漏和清理]
    F --> G[语义概率与形状先验融合]
    G --> H[跨视角跟踪 / Ego State]
    E -->|否| I[告警 / 本帧不融合新物体]
```

SAM 返回的词汇是语义证据，不能单独提供完整三维坐标。ER 仍依赖深度、相机标定、自身运动估计和几何先验。缓存命中、关键帧选择和远程服务响应会影响墙钟时间；慢帧不等于 CPU 正持续计算同一个动作。

还有一条兼容入口：WorldSim 支持 `STEWARD_SEGMENTER_URL` 对应的世界侧 RealSegmenter；若部署启用它，RGB-D 掩码来源可能不同于上表默认渲染路径，应先核对环境。它与 `phase1-sam` 的机器人侧 Segmenter 不应混为一谈。

[本地源码：steward/src/steward/world/sim.py:1008](../../steward/src/steward/world/sim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/sim.py#L1008-L1052)

[本地源码：steward/src/steward/world/sim.py:1094](../../steward/src/steward/world/sim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/sim.py#L1094-L1133)

[本地源码：steward/src/steward/ego/runtime.py:393](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L393-L444)

[本地源码：steward/src/steward/ego/runtime.py:613](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L613-L658)

## 完整任务的六个环节

### 1. 启动场景并选定感知级别

Host 加载 kitchen 场景和机器人模型，解析所选感知级别，创建 WorldSim；机器人 Runtime 通过机器人端口读传感器，再提供 Ego API。模型入口还需要 DSH 配置，固定 demo 直接执行 Python 任务。

```mermaid
sequenceDiagram
    participant C as CLI / 操作员
    participant H as StewardHost
    participant W as WorldSim
    participant R as Ego Runtime
    C->>H: 场景 + 可选 phase
    H->>H: 显式选择 / 场景声明 / fallback
    H->>W: 构建厨房和感知参数
    C->>R: 启动感知线程与 Ego API
    R->>W: 持续读取机器人传感器
    C->>C: 模型任务入口或固定 demo 入口
```

```mermaid
flowchart LR
    A[场景定义] --> B[Host 解析 phase]
    B --> C[World 与机器人传感器端口]
    C --> D[ER 感知线程 / Ego API]
    D --> E[开始任务]
```

### 2. 环顾并找到杯子和桌子

脚本 `cup_to_table` 先 `_explore`，再从摘要中分别 `_find(cup)`、`_find(table)`。候选要求存在概率至少 0.5、指定类别概率至少 0.25；按类别概率优先、位置不确定度其次选择。任一缺失则任务失败。模型入口可根据工具结果自行决定继续环顾、靠近或查询。

```mermaid
sequenceDiagram
    participant A as 脚本或模型
    participant R as ER
    participant X as 执行器
    A->>R: explore / 观察
    R->>X: look_around
    X-->>R: 新视角和传感器反馈
    A->>R: 读取 Ego 摘要
    R-->>A: 对象、类别概率、位置、不确定度、支撑
    A->>A: 选择杯子和桌面
```

```mermaid
flowchart TD
    A[环顾建立观察] --> B[Ego 摘要]
    B --> C{杯子和桌子都找到?}
    C -->|是| D[为抓取预测]
    C -->|否：脚本| E[MissionFailed]
    C -->|否：模型| F[可继续查询或观察，策略由模型决定]
```

### 3. 预测抓取，必要时先靠近观察

脚本先尝试从约 0.9 米处靠近杯子；随后 `_safe_receipt` 请求 pick 预测。ESim 以 Ego State 检查目标、路径、机械臂可达性和风险。安全收据才能进入执行；未知 ID 可尝试刷新，不安全时可能先靠近观察，再次预测。

```mermaid
sequenceDiagram
    participant A as mission / 模型工具
    participant R as EgoRuntime
    participant E as ESim
    A->>R: predict pick(target=e:...)
    R->>E: 当前 Ego State + 参数
    E-->>R: feasible / risk / plan / issues
    R-->>A: receipt + withinRiskLimit
    alt 预测不安全但可再观察
        A->>R: 导航靠近 / 更新观察 / 再预测
    else 存在可移动阻挡
        R-->>A: blockers 与不可行原因
    end
```

```mermaid
flowchart TD
    A[选中杯子] --> B[靠近观察]
    B --> C[pick 预测]
    C --> D{收据在风险限内?}
    D -->|是| E[运行抓取]
    D -->|否| F[刷新 ID / 观察 / 再预测]
    F --> G{仍不可行或超风险?}
    G -->|是| H[报告失败]
    G -->|否| E
```

### 4. 执行抓取并等待技能结果

`/skill/run` 使用收据 ID，而不是直接传目标世界坐标。Runtime 再检查控制权、收据是否已用、是否过期、可行性和风险；执行器按收据计划导航、操作机械臂和夹爪。`wait_job` 直到终态或等待预算结束；只有作业 `succeeded` 才让脚本 `_run` 正常返回。

```mermaid
sequenceDiagram
    participant A as 编排者
    participant R as Runtime
    participant X as SkillExecutor
    participant W as 机器人 / 物理世界
    A->>R: skill/run(receipt ID)
    R->>R: 再检查收据和控制权
    R->>X: start pick
    X->>W: 导航 / 对齐 / 手臂 / 夹爪
    W-->>X: 编码器、夹爪及动作反馈
    A->>R: skill/wait(job)
    R-->>A: succeeded / failed / stopped / running
```

```mermaid
flowchart LR
    A[有效收据] --> B[创建 pick 作业]
    B --> C[执行运动和夹持]
    C --> D[等待终态]
    D --> E{已 succeeded?}
    E -->|是| F[继续 place 预测]
    E -->|否| G[脚本失败或模型处理反馈]
```

### 5. 预测桌面空位、放下杯子并复查

在抓取后，ESim 根据最新 Ego State 为 `place(on=table)` 规划落点与路径；桌面上的盘子影响可用区域。执行器按预测计划搬运和释放。脚本等待 1 秒世界时间，再读摘要，要求同一杯子 ID 的 `on` 等于目标桌子 ID，否则即使 place 作业报告成功也抛失败。

```mermaid
sequenceDiagram
    participant A as mission._move
    participant R as Runtime / ESim
    participant X as 执行器
    A->>R: predict place(on=table Ego ID)
    R-->>A: 桌面落点、路径、风险收据
    A->>R: run(receipt)
    R->>X: 按计划放置
    X-->>A: 等待结果 succeeded
    A->>R: 等待世界时间后读取摘要
    R-->>A: 杯子的 on 关系
    A->>A: 检查是否指向目标桌子
```

```mermaid
flowchart TD
    A[抓取成功] --> B[预测桌面可用落点]
    B --> C[place 执行 / 等待]
    C --> D[感知稳定后读摘要]
    D --> E{同一杯子 ID 的 on 为桌子?}
    E -->|是| F[cup_to_table 返回]
    E -->|否| G[MissionFailed：丢失或支撑不符]
```

这是 kitchen 的 `mission._move`，和 chores 的 `chores._move` 不是同一个函数。后者带抓取重试及 `_landed` 重关联；前者放置后按原杯子 ID 核对，重编号可能造成脚本判失败。

### 6. 世界侧独立核对并结束

固定 demo 在任务线程结束后读真实世界关系，输出 `missionCompleted`、`groundTruthCupOnTable`、墙钟时间、仿真时间、日志、Observer 报告等。仅当任务正常返回且真值杯子在桌上时退出码为 0。模型任务会话结束本身不自动等于执行了这一份 demo 验收逻辑。

```mermaid
sequenceDiagram
    participant M as 任务线程
    participant C as cmd_demo
    participant W as World State
    M-->>C: result 或 MissionFailed
    C->>W: 读取真实 supported-by 关系
    W-->>C: cup-1 是否被 table-1 支撑
    C->>C: 汇总日志 / Observer / 时间
    C-->>C: 两项都成功才返回 0
```

```mermaid
flowchart TD
    A[任务结束] --> B[missionCompleted]
    A --> C[groundTruthCupOnTable]
    B --> D{两者都为真?}
    C --> D
    D -->|是| E[demo 退出 0]
    D -->|否| F[demo 退出 1]
```

## 失败、等待和取消

| 现象 | 主要定位 | 当前脚本行为 |
|---|---|---|
| 找不到杯子或桌子 | 感知配置、类别概率、可见性、分割服务 | `cup_to_table` 抛失败，不执行 chores 的循环搜索恢复 |
| 预测不可行或风险过高 | ESim、目标位置不确定度、路径和机械臂 | 帮助函数可尝试靠近观察；失败继续向上抛 |
| 收据过期或用过 | Runtime 执行检查 | 拒绝运行，需要重新预测 |
| 抓取失败、停下或等待结束仍 running | 作业状态、`wait_job` | `_run` 把非 succeeded 转为失败 |
| place 成功但摘要没看到同一杯子在桌上 | 轨迹重编号、感知更新或物理未落稳 | `_move` 仍判失败 |
| SAM 失败或未配置 | Runtime segmentation 统计及告警 | 本帧只更新自身，不制造新的物体观测 |

`wait_job` 同时参考墙钟和世界时间：两个预算都用完才判超时；世界时钟长时间不动还有停滞保护。一次 `/skill/wait` 结束只是返回状态；此等待函数没有自动发送 `/skill/stop`，所以客户端超时、请求取消和物理技能停止是不同事件。

与 chores 不同，`cup_to_table` 没有 `rounds`、阶段活锁计数、自动清障搬运、`escape` 或 `waiting-operator` 的完整恢复循环。模型可以根据工具反馈制定恢复方案，具体有没有执行要读对应 Session。

## 世界验收与四阶段对比

### 哪些证据各自回答什么

| 证据 | 可以说明 | 不能单独说明 |
|---|---|---|
| 所选 phase、帧的 imaging/masks、Runtime mode | 实际采用的感知分支 | 感知一定准确 |
| Ego 中 cup/table 的类别、位置和支撑 | 机器人当前怎样理解场景 | 世界真值相同 |
| receipt feasible / risk | 当前预测是否可接受 | 动作已成功 |
| 作业 succeeded | 技能执行报告成功 | 杯子最终处于目标支撑 |
| 世界 cup→table 关系 | 目标真实支撑已建立 | 整套感知在更多场景均有效 |
| Observer 位置误差、匹配与 leaks | 该运行的估计误差及观测记录检查 | 独自证明所有信息都无泄漏或模型策略最优 |

### 四阶段应该怎样比较

四种配置应从相同场景初态分别开始，固定机器人、随机种子、速度和任务入口，并记录服务配置。不要先在理想感知下把杯子搬到桌上，再切 SAM 把“杯子已在桌上”当作 SAM 完成搬运。

建议记录：杯子与桌子的发现率、识别错误数、位置误差、World 真值任务成功率、预测失败和技能失败次数、墙钟与仿真耗时。SAM 还记录分割调用、缓存、漏检及服务失败。掩码召回率需要将感知区域与独立标注或世界投影匹配；单个任务成功率不等于分割召回率。本文件没有执行四配置实验，也不提供未经实测的优劣排名。

## 代码与验证入口

| 主题 | 文件 |
|---|---|
| 场景、原任务与初态 | [authoring/service.py](../../steward/src/steward/authoring/service.py) |
| 四配置与默认级别 | [phases.py](../../steward/src/steward/phases.py) |
| 配置选择、切换、任务下发 | [world/server.py](../../steward/src/steward/world/server.py) |
| 传感器与匿名掩码生成 | [world/sim.py](../../steward/src/steward/world/sim.py) |
| 感知分支与收据运行 | [ego/runtime.py](../../steward/src/steward/ego/runtime.py) |
| 反投影、分类、估计与分割 | [perception.py](../../steward/src/steward/ego/perception.py)、[classify.py](../../steward/src/steward/ego/classify.py)、[estimator.py](../../steward/src/steward/ego/estimator.py)、[segmenter.py](../../steward/src/steward/ego/segmenter.py) |
| 搬运脚本与等待 | [mission.py](../../steward/src/steward/mission.py) |
| 动作预测与执行 | [esim.py](../../steward/src/steward/ego/esim.py)、[skills.py](../../steward/src/steward/ego/skills.py) |
| 模型入口与工具 | [world/chat.py](../../steward/src/steward/world/chat.py)、[dsh-tool-ego](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) |
| demo 真值验收 | [cli.py](../../steward/src/steward/cli.py) |
| 感知配置与语义词汇 | [misnames.toml](../../steward/config/misnames.toml)、[segmentation.toml](../../steward/config/segmentation.toml) |
| 现有测试 | [test_e2e.py](../../steward/tests/test_e2e.py)、[test_phase.py](../../steward/tests/test_phase.py)、[test_mission.py](../../steward/tests/test_mission.py) |

进一步按函数阅读，见 [phase0-kitchen 代码走读](phase0-kitchen-代码走读.html)。
