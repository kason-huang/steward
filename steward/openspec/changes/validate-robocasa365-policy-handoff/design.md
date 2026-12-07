# Design

## Context

现有会话已经定义混合模式与策略分段，仓库中的 InternVLA 执行通路绑定 G1 native22。RoboCasa365 的原版任务实例和 PandaOmron 控制器应由 RoboCasa365 保有，Steward 通过观测、控制和评估适配参与，避免重新建模引入场景差异。

## Goals / Non-Goals

**Goals**

- 在现有 RTX 4090 上串行复现原版回合，使用同一 checkpoint 对照 S2 导航和 S1 操作。
- 首批形成柜门接管、实际跨工位移动与在途抓持、洗碗机多步操作三类证据。

**Non-Goals**

- 首批范围为厨房内任务。跨门跨房间另行采用独立的住宅方案；`PrepareCoffee` 安排在第二轮。
- 首批基线是可复现的诊断样本。扩大样本和估计总体成功率由后续基准负责。

## Decisions

### 代码模块与职责

Steward 增加的是独立验证用的 Python 适配和执行模块。入口在 RoboCasa365 的独立 Python 环境内直接加载原版 Gym 回合。RoboCasa365 持有厨房、PandaOmron（Omron 移动底盘、Franka Panda 机械臂和夹爪）、原生控制器和成功判据。Steward 在同一个仿真实例上切换动作来源并采集证据。

| 模块 | 新增职责 |
| --- | --- |
| [`robocasa_baseline.py`](../../../src/steward/robocasa_baseline.py) | `RecordEpisode` 包装原版 Gym 环境，记录初态指纹、相机标定、逐步动作与原版评分，并把官方标注器的输出保存为 Observer 证据。 |
| [`robocasa_online.py`](../../../src/steward/robocasa_online.py) | 在线验证入口。核对初态和本体，按原版规则组装三路 RGB 与 14 维状态历史，调用 Xiaomi 原版客户端，校验动作块并用原版 `convert_action` 生成原生步进命令。编排透传、混合执行和恢复试验。 |
| [`robocasa_control.py`](../../../src/steward/robocasa_control.py) | `EpisodeControl` 管理验证进程内的独占控制。票据绑定回合、任务、分段、代次和步数，旧控制者的迟到动作在步进前被拒绝。 |
| [`robocasa_handoff.py`](../../../src/steward/robocasa_handoff.py) | 调用 DeepSeek Harness headless 会话确定执行方式，复用 Steward A* 网格规划器，通过 PandaOmron 原生底盘通道执行导航和制动，再出具到位回执。剩菜回合的空爪接近使用[经测绘的餐台通道地图](../../../config/robocasa365-leftovers-aisle.json)。 |
| [`robocasa_preview.py`](../../../src/steward/robocasa_preview.py) | 核对重复重置和原版动作回放，把相机图、录像、控制权事件和原版评分汇集到独立的静态验收页。 |

在线入口从原版环境读取机器人观测，Observer 的物理状态和逐帧标签只进入评分与证据文件。已验证的剩菜回合由 S2 执行空爪接近，S1 接管后负责持碗运输和放置。实时命令走上述独立入口，主 Console 暂无 RoboCasa365 场景、相机流和任务入口。

### 部署图

下图对应本机 4090 验收。原版仿真与 Steward 验证 Runtime 在同一个 Python 进程中，Xiaomi BF16 推理服务在独立进程中。浏览器读取生成的静态验收材料。[运行命令](validation.md#部署与查看)

```mermaid
flowchart LR
    subgraph Host["本机 4090 验收主机"]
        subgraph Sim[".sim-venv · Python 验证进程"]
            World["RoboCasa365 Gym + MuJoCo<br/>厨房、PandaOmron、20 Hz 步进、评分器"]
            Runner["Steward 独立验证 Runtime<br/>回合包装、控制权、导航和动作适配"]
            Observer["Observer<br/>原版评分、逐帧标注"]
            World -->|"三路 RGB、机器人状态、任务文本"| Runner
            Runner -->|"校验后的 PandaOmron 原生动作"| World
            World -->|"原版评分和任务真值"| Observer
        end
        S2["DeepSeek Harness headless 子进程<br/>S2 规划"]
        VLA[".model-venv · Xiaomi BF16 服务<br/>127.0.0.1:19186"]
        Files["本地验收产物<br/>JSON、录像和静态验收页"]
        HTTP["本地静态 HTTP 服务<br/>127.0.0.1:7500"]
        Runner -->|"任务文本、定位、获准地图"| S2
        S2 -->|"导航或操作方案"| Runner
        Runner -->|"三路相机历史、14 维状态、操作指令"| VLA
        VLA -->|"12 维动作块"| Runner
        Runner -->|"控制权事件、录像"| Files
        Observer -->|"评分与标注"| Files
        Files --> HTTP
    end
    Browser["浏览器 · 独立验收页"]
    HTTP --> Browser
```

### 版本与回合

| 任务 | 原版报告成功率 | 候选 seed | 验收重点 |
| --- | --- | --- | --- |
| `OpenCabinet` | 45/50 | 257 | 用原版柜门判据验收策略纯操作接管 |
| `StoreLeftoversInBowl` | 42/50 | 1607，必要时按原版已成功回合换候选 | 两样食材进碗，稳定持碗时跨工位，到冰箱交接放置 |
| `LoadDishwasher` | 36/50 | 1058 | 以原版评分器验收策略多步操作，并记录失败与回退 |
| `PrepareCoffee` | 8/50 | 1208 | 第二轮验证长程执行与恢复 |

保留 `pretrain / target50` 的基准设定。官方评估器按基础 seed 7、任务在 target50 的全局索引和回合索引计算实际 seed。固定 Xiaomi 评估代码 `0dd7aef8dc87296246aae812a1f59ccb708e5546` 和权重 `3a6d0293bfa90759d34a7fc48c2c62413cd7bcf4`。先试已准备的 RoboCasa365 `8471065f52d088a0070d310c0d6ed599d099089e`、robosuite `5ce6643f3092639d08f7b0f90ed1c6a84f50552c` 与 MuJoCo 3.3.1。上游公开结果没有绑定这组仿真提交，最终版本以可复现的本地基线为准。[官方评估入口](https://github.com/XiaomiRobotics/Xiaomi-Robotics-1/tree/0dd7aef8dc87296246aae812a1f59ccb708e5546/eval_robocasa365) · [固定权重](https://huggingface.co/XiaomiRobotics/Xiaomi-Robotics-1-RoboCasa365/tree/3a6d0293bfa90759d34a7fc48c2c62413cd7bcf4)

### 对照顺序

1. 原版评估器直接控制 PandaOmron，采集回合配置、初始状态、三相机与逐步动作、底盘姿态、原版终态成功。
2. 经 Steward 适配透传同一策略协议，沿用原任务文本与完整原版动作，对照同初态重置、动作转换与原版评分，建立接入对照。
3. 启用真实 S2 混合任务。在同初态使用 S2 规划纯导航，S1 VLA 执行操作。严格验收轮禁用技能回退，另用一轮核验回退行为。
4. 剩菜任务用原版逐帧标注或实测持物轨迹确认餐台到冰箱的离散工位移动。筛选时参照官方标注器的 0.65 m 最短导航段条件。若首个候选的原版 rollout 无合格导航，登记另一个在本机成功且有合格移动的回合。[官方剩菜任务标注器](https://github.com/robocasa/robocasa/blob/8471065f52d088a0070d310c0d6ed599d099089e/robocasa/utils/subtask_labeling/storing_leftovers/store_leftovers_in_bowl.py)

### 接口与时序

- **RoboCasa365 侧** 持有 reset、step、原生 20 Hz 时钟及 `info.success`，按同一 episode 输出三路 RGB、原始机器人观测、任务文本。原版 Xiaomi 客户端从观测派生 14 维状态，沿用 4 帧历史、2 步采样间隔、0.95 裁剪和每次最多执行 16 帧的默认配置。
- **S1 适配** 复用 Xiaomi processor 与原版评估客户端的解码，通过原版 `convert_action` 提交 12 维动作。字段为末端平移 3、旋转 3、夹爪 1、底盘及躯干 4、控制模式 1。在线入口核对适用本体、步进频率、动作块维度和有限值，控制模式沿用原版转换。
- **S2 导航** 使用获准的定位与地图观测走现有导航能力。适配层把导航目标转换为原版局部底盘动作。持碗移动前先证明原生控制器可保持手臂位置和闭爪，按站位误差、底盘速度及持物状态发出到位回执。需要协同的移动操作继续由 VLA 控制全动作。
- **控制权** Runtime 绑定 episode、step、任务、分段和控制权代次。分段内串行推进模拟器，重复提交返回同一作业。取消、重置或过期响应用状态拒绝动作。交还时清理旧动作队列，停稳后由 S2 读取新观测；新策略段只用当前 episode 的观测历史。
- **部署** 每个服务仅在回环地址或经受控通道连接。模型 BF16 推理与仿真可分配在两个现有 4090，也可在显存实测允许后单卡串行。记录模型与渲染峰值、吞吐及首次推理，用实际数据判断单卡可行性。

```mermaid
sequenceDiagram
    participant S2 as Steward S2
    participant R as 独立验证 Runtime
    participant E as RoboCasa365
    participant V as Xiaomi VLA
    S2->>R: 返回地图许可的空爪导航方案
    R->>E: 发送原生底盘步进
    E-->>R: 位姿、速度与机器人观测
    R->>R: 记录到位回执，转交 S1 控制权
    R->>E: 获取当前 episode 观测
    R->>V: 三相机历史、机器人状态、操作指令
    V-->>R: 预测动作块
    R->>E: 校验后按 20 Hz 执行
    E-->>R: 观测与遥测
    R->>R: 停稳、释放控制权并记录最终评分
```

## Risks / Trade-offs

- 原版 Box 链接在 4090 主机上返回 HTTP 404。采用 RoboCasa 和 NVIDIA 发布的资产固定版本，校验完整下载与解压后再验证 reset。已有一次在资产未齐状态下重置报对象采样错误。
- 发布结果中的单回合成功仍需在当前环境复现。若接入透传的表现发生偏差，优先比对 RGB、状态、解码动作、控制模式及 history，然后才运行混合对照。
- 持物导航中底盘加速度、控制模式和制动可能导致掉落。保持手臂和夹爪的原生控制并单独记录失持；不能拆开的阶段交由移动操作策略。
- 原版内部真值和子任务标签由 Observer 单独读取。对照报告保留动作归属和证据路径，避免把技能回退或仅完成连接误记为策略成功。
