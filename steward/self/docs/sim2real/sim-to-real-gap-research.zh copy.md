# 具身智能 Sim-to-Real Gap 调研

截至 2026 年 11 月 30 日。本报告以有真机对照、消融或可复核测量的一手研究为主，重点覆盖移动操作、接触装配、导航与足式运动。近年的预印本和纯仿真压力测试按各自的证据范围解读。报告包含论文导读、面向 Steward 的拟议实验和按主题组织的论文索引。样例优先选择仓库已有的移动操作、接触装配、状态估计与任务级 Agent。

## 摘要

**先找首次分歧。** 匹配初态后，依次比较感知结果、动作命令、实际运动和物体状态。仿真可能在等待感知结果时停住世界，真机上的机器人和物体仍会动。仿真里的平面位姿目标可以直接交给根关节伺服，真机轮式底盘需要通过轮地接触实现运动。仿真里的物体也可能在闭爪时被刚性附着，真机必须靠接触力持续夹持。这些简化分别可能掩盖观测过期、靠台超调和抓取后滑脱。 [Aljalbout 等综述，§3](https://arxiv.org/html/2510.20808) · [Steward 时钟实现](../../../steward/src/steward/world/sim.py#L874) · [Steward 本体说明](../../../steward/README.md)

**训练迁移和评测迁移需要分别验证。** 仿真训练的策略能上真机，支持该策略在指定条件下的迁移结论。仿真能筛掉较差策略，需要验证排序。仿真分数能预测真机成功率，需要验证绝对偏差与不确定度。2026 年的对照研究中，SIMPLER 在不同策略和扰动协议下得到明显不同的相关性，说明可预测性属于特定的任务、平台、策略和测试分布。 [Wang 等，表 2](https://arxiv.org/html/2606.10366) · [SureSim](https://arxiv.org/html/2510.04354)

**对 Steward，优先验证“抓住了、还抓着、放稳了”与“看到时的数据还有效”。** 现有理想附着、接触夹爪、感知分阶段和位姿漂移实验提供了定位入口。最短的验证路径是在一种有对应真机的本体上，配对测量同一抓放和同一靠台动作，再逐项替换感知、动作反馈、接触和时钟条件。 [Steward 本体与反馈](../../../steward/README.md) · [定位实验](../../../steward/docs/localization/README.zh.md)

## 目录

- [综述与推荐章节](#综述与推荐章节)
- [优先读的 5 篇论文](#优先读的-5-篇论文)
- [1. 怎样定义差距](#1-怎样定义差距)
- [2. 差距在哪里产生](#2-差距在哪里产生)
  - [2.1 时间流逝与观测时序](#21-时间流逝与观测时序)
  - [2.2 控制方式与实际运动](#22-控制方式与实际运动)
  - [2.3 一个抓放失败怎样归因](#23-一个抓放失败怎样归因)
- [3. 真机证据与反例](#3-真机证据与反例)
- [4. 缩小差距的方法](#4-缩小差距的方法)
- [5. 怎样设计配对实验](#5-怎样设计配对实验)
- [6. Steward 的验证路线](#6-steward-的验证路线)
- [7. 仍值得研究的问题](#7-仍值得研究的问题)
- [8. 其余论文索引](#8-其余论文索引)

## 综述与推荐章节

| 综述 | 建议先看 | 对本报告的用处 |
| --- | --- | --- |
| **The Reality Gap in Robotics: Challenges, Solutions, and Best Practices**，Aljalbout 等，*Annual Review of Control, Robotics, and Autonomous Systems*，2026。 [期刊全文](https://doi.org/10.1146/annurev-control-031924-100130) · [PDF](https://arxiv.org/pdf/2510.20808) | §2.3 区分现实差异和策略性能差异。§3 和图 2 按动力学、感知、驱动与控制、系统设计列来源与症状。§3.3–3.4 专门讨论固件驱动、控制频率、通信延迟、丢包和保护机制。§5 讲评估 | **最直接回答“仿真和现实到底差在哪里”**。下文采用其分类，用原始实验检查具体因果链，并单列 Steward 的时钟调度 |
| **Robot Learning From Randomized Simulations: A Review**，Muratore 等，*Frontiers in Robotics and AI*，2022。 [全文](https://doi.org/10.3389/frobt.2022.799893) · [PDF](https://www.frontiersin.org/journals/robotics-and-ai/articles/10.3389/frobt.2022.799893/pdf) | §3.2–3.4 看参数化仿真、随机化和迁移性，§4.6 看系统辨识，§5 比较静态、自适应与对抗式随机化 | 确定模型已有哪种机制、哪些参数可从真实数据拟合、哪些变化需要覆盖。用来理解为什么扩大参数范围仍可能遗漏真实失败 |
| **A Survey of Sim-to-Real Methods in RL: Progress, Prospects and Challenges with Foundation Models**，Da 等，2025 预印本。 [全文](https://arxiv.org/html/2502.13187) · [PDF](https://arxiv.org/pdf/2502.13187) | §3.2 的 Action Space Scale、Action Delays 和 Action Uncertainties，另看 §3.3 的状态转移 | 适合定位动作单位、延迟和响应不确定性，也把动作问题与传感和动力学分开 |
| **Data Pyramid for Embodied Manipulation: A Survey**，Ye 等，2026 预印本。 [全文](https://arxiv.org/html/2607.24744) · [PDF](https://arxiv.org/pdf/2607.24744) | §5.6 看合成数据的观测与交互差异，§7.2.2 看跨本体动作表示，§8.2 看失败与恢复数据 | 将上述差异联系到 VLA 的训练数据，适合判断数据缺的是相机观测、动作对齐，还是接触和恢复轨迹 |

## 优先读的 5 篇论文

按阅读顺序排列。筛选依据是真机证据能否定位或验证一种关键差距，以及实验能否迁移到 Steward 的移动操作、装配和高层技能研究中。

1. **SIMPLER — Evaluating Real-World Robot Manipulation Policies in Simulation**（Li 等，CoRL，论文集 2025）。先读 §4–5、表 1 和表 11。它展示如何对齐视觉与控制、构建仿真和真机的配对评测，以及为什么要分别看策略排序和绝对成功率。适合用来定 Steward 第一轮的评测设计。 [论文页](https://proceedings.mlr.press/v270/li25c.html) · [PDF](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf)
2. **Sim-to-Real: Learning Agile Locomotion for Quadruped Robots**（Tan 等，RSS 2018）。先读 §V-A、§VI-A 和图 6。作者通过电机、延迟建模和扰动训练的对照，说明如何把“真机一跑就失败”定位到可单独测量的执行因素。适合借鉴其消融设计来验证 Steward 的底盘和伺服响应。 [论文页](https://roboticsproceedings.org/rss14/p10.html) · [PDF](https://roboticsproceedings.org/rss14/p10.pdf)
3. **IndustReal — Transferring Contact-Rich Assembly Tasks from Simulation to Reality**（Tang 等，RSS 2023）。先读 §V–VI，重点看部署侧动作积分、各工序成功率与端到端结果。它把接触任务的训练方法与真机执行误差连起来，适合设计插入、卡滞、到位与装配完成的分段判定。 [论文页](https://roboticsproceedings.org/rss19/p039.html) · [PDF](https://arxiv.org/pdf/2305.17110)
4. **A Practical Recipe Towards Improving Sim-and-Real Correlation for VLA Evaluation**（Wang 等，2026 预印本）。先读 §4、表 2 和表 4。它比较多个仿真平台和五种 VLA，检验名次和扰动敏感度能否在真机复现。与第 1 篇对读，可判断哪些仿真评测结论需要在新的策略和扰动下重测。 [HTML 全文](https://arxiv.org/html/2606.10366) · [PDF](https://arxiv.org/pdf/2606.10366)
5. **ASPIRE — Agentic /Skills Discovery for Robotics**（Lu 等，2026 预印本）。先读 §3.6 和表 1。它用同一真实本体对比有无仿真提炼的文本技能，并允许 Agent 用真机反馈调试。适合 Steward 研究高层技能能否减少真机适配次数、时间和推理成本。 [HTML 全文 v2](https://arxiv.org/html/2607.00272v2) · [PDF v2](https://arxiv.org/pdf/2607.00272v2)

## 1. 怎样定义差距

可把机器人视为部分可观测的闭环系统。环境决定初始条件，传感器把世界状态变成带时间戳的观测，策略根据观测历史发出命令，驱动器把命令变成物理输入，下一次观测体现该动作的实际结果。独立评估器再按目标、时限和事件判定结果。仿真可以在每一步都产生偏差。单帧相似度只能检查观测的一部分。一次抓取偏几毫米，可能使夹爪接触后侧推物体，改变后续物体位置和遮挡，再把策略带入训练中少见的观测。 [Sim2Real-VLA，§3](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf) · [IndustReal](https://arxiv.org/abs/2305.17110)

**机制差异和性能损失分别记录。** 机制层比较同一状态和命令下，传感器交付了什么、命令何时及如何施加、物体如何移动。结果层比较同一策略的成功率、误差和恢复次数。两边都成功时，轨迹或接触力仍可能不同。两边成功率不同，也可能只是初态或判分口径不同。把“抓取差距”改写成可证伪的问题，例如“固定初态和抓取命令，仿真与真机在首次触物前的 TCP 位姿是否已经分歧？”固定的条件与首个分歧点决定下一次该改哪一项。 [Aljalbout 等，§2.3、§5](https://arxiv.org/html/2510.20808) · [SIMPLER，§4.1](https://proceedings.mlr.press/v270/li25c.html)

| 研究问题 | 最小可检验主张 | 应保留的结果 |
| --- | --- | --- |
| 仿真训练 → 真机执行 | 固定一个策略，仿真训练后在定义好的真机分布上达到某项要求 | 各任务真机成功/总数、仿真与真机差值、失败分布、使用过哪些真机数据 |
| 真机 → 仿真评测 | 在目标平台和任务上，仿真可以预测候选策略的相对优劣、绝对分数或扰动敏感度 | 策略排序和不确定度、绝对分数偏差、每种扰动的性能下降 |
| 真机 → 仿真 → 真机 | 用有限的真机数据重建、辨识或对齐，再通过仿真训练提升未参与拟合的真机表现 | 用于拟合和留出的条件、同等数据预算下的对照、适配前后的真机结果 |
| 换本体或换场景 | 在新本体、场景或任务上保留哪些能力 | 以同本体配对为基线，单列换本体、换场景和换任务的下降 |

对固定策略与同一目标条件集合，可报告有符号差值 `Δ = J_real − J_sim`，负值表示仿真较乐观。条件集合至少写明初态、物体、场景、硬件、控制频率和判分规则。真实场景里的对象和任务若不同，原始分数差会同时包含任务分布变化。报告多个策略时，另算排序指标。Pearson 相关即使为 1，也允许所有仿真分数比真机高固定的 20 个百分点。 [SIMPLER，§5](https://proceedings.mlr.press/v270/li25c.html) · [SureSim，§3–4](https://arxiv.org/html/2510.04354)

“零样本”应交代实际预算。真机 CAD 或扫描、延迟与增益标定、用真机表现筛 checkpoint、真机数据微调是不同的信息来源。记录每类数据的用途和用量，才能复核“仿真训练”“部署前已标定”或“无真机动作数据更新”的具体含义。Sim2Real-VLA 附录 A.3 就单独交代了 Real2Sim 先验与其零样本定义。 [Sim2Real-VLA，附录 A.3](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf)

## 2. 差距在哪里产生

```mermaid
flowchart LR
    S["物理状态"] --> O["传感器与时间戳"]
    O --> E["状态估计"]
    E --> P["策略或高层 Agent"]
    P --> C["动作接口与驱动器"]
    C --> K["运动与接触"]
    K --> S
    K --> V["独立评估器"]
```

比较下面各项时，先写清所选仿真配置以及真机实际能读到的信号。有些仿真使用简化模型，也有仿真已经显式处理这些机制。表中给的是可验证的因果假设，具体严重程度以配对证据为准。 [Aljalbout 等，§3](https://arxiv.org/html/2510.20808)

| 差异 | 仿真中的假设或简化 | 真机中的过程及其后果 | 怎样区分原因 |
| --- | --- | --- | --- |
| 时间推进与采样 | 固定步长，观测、决策和动作可以在同一个逻辑时刻完成。等待期间世界可暂停 | 相机曝光、推理、通信和驱动队列各耗时。旧动作可能继续执行，物体也可能移动。新动作到达时原抓取点已过期，或控制回路出现停顿、振荡 | 固定物理模型和命令，分别让等待时间计入和不计入世界推进。测采集至动作生效的年龄与动作生效时的相对位姿误差。 [RTC，§4.2](https://arxiv.org/html/2506.07339) |
| 动作含义与控制方向 | 直接设关节或平面底盘的位置目标，有时以世界坐标下的位姿作为动作 | 目标端可能接收机体坐标的速度、末端增量、位置设定值或其他控制量。参考系、单位、持续时间或控制模式对不上时，同一指令会移动到不同位置 | 在空载时分别发送单轴平移、转向与方向反转，核对坐标系、量纲、实际轨迹和停点。 [SIMPLER，§4.1](https://proceedings.mlr.press/v270/li25c.html) · [Steward 命令实现](../../../steward/src/steward/world/sim.py#L999) |
| 电机、固件与低层伺服 | 用少量增益、阻尼、速度或力矩上限近似响应 | 固件插值、速率限制、饱和、回差和载荷下垂会改变自由空间轨迹。相同目标可能迟到、达不到或冲过，首次接触位置也随之改变 | 在接触前重放同一命令，分空载/带载、正向/反向量到达时间、稳态误差和超调。 [Tan 等，§V-A](https://roboticsproceedings.org/rss14/p10.pdf) · [Aljalbout 等，§3.3](https://arxiv.org/html/2510.20808) |
| 接触、几何与材料 | 碰撞代理、固定摩擦和柔顺性参数近似实物。简化夹爪可在接近目标时建立附着 | 真实夹爪需形成足够的夹持力，接触位置、材质、间隙和负载质心会改变粘着或滑移。手已经到位仍可能抓空、抬升后掉落，或在插入时卡住 | 匹配首次接触前位姿，测两指接触、抬升后相对滑移、插入深度及支撑。力数据可用时，另测峰值与冲量。 [Acosta 等](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf) · [FORGE](https://arxiv.org/abs/2408.04587) |
| 感知的数据来源与光学 | 可用仿真类别和包围盒、实例掩码、较完整的深度，以及精确的相机参数 | 遮挡、反光或透明材料会造成漏检、深度缺失或深度落到背景。相机标定误差会把正确像素变成错误的 3D 抓取点 | 同机位回放两域观测，分开量识别召回、目标边缘有效深度、物体相对位姿及规划命令改变。 [REALM，§III–IV](https://openreview.net/pdf/11109f4d8382792d440b466b6f59384a5c79a7e7.pdf) · [ClearGrasp](https://arxiv.org/abs/1910.02550) |
| 定位与异步融合 | 里程计误差可能由独立噪声和可设偏置生成，RGB-D 与本体状态可读到同一仿真时刻 | 轮地打滑会让误差随方向、地面和载荷变化。相机和编码器若不同步，把旧帧与当前位姿组合会将目标投到错误地点，靠台时位置和朝向均可能偏离 | 同一观测序列先检查坐标与时间配准，再用外部参考量姿态误差、无有效校正时长、台边相对误差。 [Steward 定位协议](../../../steward/docs/localization/README.zh.md) · [Aljalbout 等，§3.2、§3.4](https://arxiv.org/html/2510.20808) |
| 初态、复位与重试 | 复位能精确恢复物体、机器人状态和随机种子。可按指定场景单独重跑一个步骤 | 真实复位有位置与朝向误差。失败会挪动物体，夹爪可能仍持物，下一次重试面对的是新状态。只统计重置后的成功会高估在线恢复能力 | 分开测试干净初态和失败后续跑。记录上次失败造成的物体变化、残留动作或人工复位。 [Aljalbout 等，§3.4.3](https://arxiv.org/html/2510.20808) · [TRANSIC](https://arxiv.org/abs/2405.10315) |
| 终止、保护与判分 | 可读取精确接触、位姿或支撑关系，评估也可使用纯模拟时间 | 真机可能限速、拒绝指令或保护停机。软件收到执行确认后，物体仍可能落错或从支撑面滑下。判断信号不足时会产生“结束了但未确认” | 分别记录命令接受、实测到位、保护介入与独立物理结果。声明两个域的时限、终止原因和人工干预口径。 [Aljalbout 等，§3.4.2–3.4.3](https://arxiv.org/html/2510.20808) · [Steward 装配判定](../../../steward/docs/toy-assembly-operator-notes.md) |

**机制缺失和参数不准要分别处理。** 接触模型已有滑移时，可用真机数据估计摩擦分布。物体闭爪后直接附着时，随机化底层摩擦也不会产生夹持不足导致的掉落。类似地，固定步长运行可以复现离散控制，但仍需把实际等待和队列行为映射到正确的世界推进与控制更新时刻。 [Muratore 等，§3.2–3.4](https://doi.org/10.3389/frobt.2022.799893) · [BayesSim](https://roboticsproceedings.org/rss15/p29.pdf)

### 2.1 时间流逝与观测时序

**物理步长、控制周期和墙钟等待各有作用。** 物理步长决定积分和接触的分辨率。控制周期决定设定值多久更新，两个控制时刻之间硬件可能继续跟踪旧目标、保持或按固件规则停止。墙钟等待来自采样、传输、计算和排队。仿真可以选择推进多少物理时间。真机即使控制器停下，惯性、重力和外界变化仍会继续。采集、结果返回、下发和动作生效应分别记时间戳。跨设备比较前要校准时钟偏移。 [Aljalbout 等，§3.1.3、§3.4.1、§3.4.4](https://arxiv.org/html/2510.20808) · [RTC，§2、§4.2](https://arxiv.org/html/2506.07339)

**Steward 里有两个独立的等待机制。** 开启 `freeze_idle` 后，如果没有等待推进世界时间的调用且机器人无需继续制动，纯感知等待不会推进世界。另一个机制是在已唤醒的时钟持有者运行时，世界不会继续步进。Ego Runtime 的感知循环覆盖整个 `_poll_once`，运行期间续租持有。因此 `speed=1` 只规定世界可推进时的节奏，仍可能在处理感知时停住。持有释放后，循环可以追赶墙钟目标。只看结束时的模拟时间会漏掉中途停顿和它对观测的影响。用真实模型处理仿真 RGB-D 可以测试图像链路。只有物理也在对应等待期内推进，才会同时测到旧观测跟不上场景变化的影响。 [WorldSim 时钟与持有逻辑](../../../steward/src/steward/world/sim.py#L874) · [Ego Runtime 感知循环](../../../steward/src/steward/ego/runtime.py#L1560) · [时钟回归测试](../../../steward/tests/test_world.py#L97)

本次在厨房仿真中单独核验了时钟行为。设 `speed=1.0` 并关闭空闲冻结，持有时钟约 0.200 秒墙钟期间，模拟时间增加 0.000 秒，释放后恢复推进。这个探针只验证调度机制。拿取或靠台是否因此失败，需要把可复现的延迟和场景变化加入同一任务比较。 [时钟测试与代码](../../../steward/tests/test_world.py#L97)

**先定位哪段延迟导致哪个问题。** 画面采集到策略收到结果的延迟会把旧场景交给决策。命令下发到驱动生效的延迟会让旧命令多作用一段时间。反馈回报延迟会让控制器对已经发生的运动继续补偿。若 300 ms 的等待期间目标相对夹爪以约 0.05 m/s 移动，旧位姿与动作生效时的相对位置可相差约 15 mm，按这段时间匀速近似。位置差可能来自物体的运动，也可能来自机器人自己的位姿变化。该例是数量级换算。实测应分别记录采集到生效、指令到生效、外界变化到可检测动作响应，并报告中位数、尾部延迟、超时和失效条件。 [Tan 等，§V-A](https://roboticsproceedings.org/rss14/p10.pdf) · [RTC，§4.2](https://arxiv.org/html/2506.07339)

**延迟能直接改变失败类型。** RTC 的真机实验在原有推理链路上额外注入 100 ms 或 200 ms 延迟。论文报告两种时间集成基线出现足以触发保护停机的振荡，RTC 在该协议中保持任务吞吐。这类试验说明相同模型的部署时序和指令合并方式会改变真机行为，也说明需要保留保护触发原因。 [RTC，§4.2、图 6](https://arxiv.org/html/2506.07339)

### 2.2 控制方式与实际运动

**先对齐命令含义，再比较驱动响应。** “前移 5 cm”可能是当前机体系中的位姿增量，也可能被编译成地图系目标或在一段时间内的速度命令。测试时记录参考系、单位、绝对或相对、目标保持多久、允许的速度与加速度、指令是否可抢占，以及成功回执代表接收、到位还是任务完成。即使接口一致，仿真伺服与真机固件仍可能用不同的插值、增益、限幅和保护，导致同一命令产生不同的轨迹。 [Aljalbout 等，§3.3–3.4](https://arxiv.org/html/2510.20808) · [Da 等，§3.2](https://arxiv.org/html/2502.13187)

**以 Steward 的靠台为例。** `agilex-usd` 把移动底盘建成平面位置控制，轮关节固定。仿真命令将 `base: [x, y, yaw]` 分别写入根部执行器的三个目标。该模型可以测场景几何、技能规划与到位链路。迁到轮式真机时，需要让实际底盘控制器通过轮速及轮地接触实现相同目标。即使几何路径相同，带载横移的侧偏、轮胎打滑、转向与刹停过程仍会改变停点、车身朝向和臂的可达余量。这些是待测的物理后果，当前仿真结果未量出真机上的幅度。首轮在无接触情况下分别量直走、横向调整和转向后停车，每项保留发出的目标、编码器轨迹和独立的底盘/台边相对位姿。 [Steward AgileX 说明](../../../steward/README.md) · [WorldSim 底盘命令](../../../steward/src/steward/world/sim.py#L999)

**用开环重放把控制误差放大到可见。** SIMPLER 在同一初始末端位姿上重放真机动作，用 20 条已有示范拟合模拟刚度和阻尼。直接套真机 PD 数值的模拟未跟上末端轨迹并错过罐子。拟合后同一动作序列在模拟里抓到目标。这表明控制误差也会让仿真低估真实策略。Minitaur 研究还分别测到微控制器 PD 回路约 3 ms、TX2 运动控制回路通常 15–19 ms 的命令至观测反馈延迟。两个回路的数据要按各自时序对齐。拟合自由空间轨迹之后，还要用留出的带载和接触用例复核。 [SIMPLER，§4.1](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf) · [Tan 等，§V-A](https://roboticsproceedings.org/rss14/p10.pdf)

### 2.3 一个抓放失败怎样归因

- **抓取前就发了不同命令。** 在对齐的初态和采样时刻比较输入、估计位姿和动作。如果旧图像使估计或选点改变，优先复核采样时刻、外参与感知输出。可用同一帧流重放比较策略输出。 [SIMPLER，§4.2](https://proceedings.mlr.press/v270/li25c.html) · [Steward Phase 定义](../../../steward/src/steward/phases.py)
- **发了同一命令，触物前走出了不同轨迹。** 分别查动作参考系、到位时间、单位、伺服与限位。把实际夹爪位姿与目标位姿对齐到同一时刻，校验控制到达与反馈回报之间的差值。 [SIMPLER，§4.1](https://proceedings.mlr.press/v270/li25c.html)
- **触物时位姿一致，抬升后只有一边滑落。** 查手指闭合与负载是否形成相同接触。Steward 的 XLeRobot 依靠 MuJoCo 接触与摩擦，部分其他仿真本体采用刚性附着。跨本体比较同时改变运动学和控制，优先用同一夹爪和对象匹配这些条件。 [Steward 各本体说明](../../../steward/README.md) · [夹持采样实现](../../../steward/src/steward/world/sim.py#L1214)
- **两边都执行了释放，只有一边被判成功。** 查看物体是否真正稳定在目标支撑上，再核对可用观察和时限。可行的预测收据、已执行的动作状态、观察到完成以及独立终点验收分别入日志，便于定位判分差异。 [Steward 装配判定](../../../steward/docs/toy-assembly-operator-notes.md)

## 3. 真机证据与反例

| 研究 | 对照与结果 | 支持的结论 |
| --- | --- | --- |
| Habitat PointGoal，Kadian 等（2020） | 同一实验室扫描重建，九个模型进行仿真及真机对照。成功率的 Sim-vs-Real Correlation Coefficient 从 2019 Challenge 设置的 0.18 提升到调整后的 0.844。原设置允许沿墙滑动，这是作者定位到的主要差异 | 低层碰撞规则能改写策略排名。数值适用于论文的 PointGoal、机器人与配对场景。 [论文](https://arxiv.org/abs/1912.06321) |
| ObjectGoal，Gervet 等（2023） | 论文报告端到端方案从仿真 77% 降到真机 23%，模块化方案在六个真实家庭的评测中达到 90%。仿真和真机场景来自不同集合 | RGB-D 上的导航可通过可部署的语义与地图表示降低迁移难度。百分数同时包含场景分布差异。 [论文](https://arxiv.org/abs/2212.00922) |
| SIMPLER，Li 等（CoRL，论文集 2025） | Google Robot 的六个 checkpoint、三个任务组，视觉匹配的任务平均 Pearson r=0.924、MMRV=0.056，视觉变体聚合为 0.778、0.143，验证集动作 MSE 为 0.308、0.375。抽屉组的 r 分别为 0.942 和 0.486 | 视觉匹配能保留任务内排序，效果随任务变化。相近排名不会自动给出相同绝对成功率。 [论文表 1](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf) |
| REALM，Sedláček 等（2025 预印本，后获 IEEE RA-L 接收） | 基准提供七类技能和十五种扰动。真机验证实际覆盖 DROID 上三个 VLA、七个任务和五种扰动，近 800 对 rollout，以任务进展评分比较 | 视觉和控制对齐后，部分单类扰动的性能变化得到真机验证。完整基准与真机覆盖范围应分别引用。 [论文 §IV](https://openreview.net/pdf/11109f4d8382792d440b466b6f59384a5c79a7e7.pdf) |
| PolaRiS，Jain 等（2025 预印本） | DROID 六个评估场景，四类策略，每策略每场景 20 次真机试验。场景平均 Pearson r=0.90，最低场景 0.81。独立场景的少量仿真数据共同微调后排序更好。对照中的 LIBERO-90 分数大多集中在 90–95%，难以区分真机表现 | 可用未参与微调的场景做对照，同时须区分原始 checkpoint 和仿真数据微调后的 checkpoint。 [论文 §5.2–5.3](https://arxiv.org/html/2512.16881) |
| Wang 等（2026 预印本） | 五种较新的 VLA，1,115 次真机 rollout，每策略、任务和扰动维度通常五次。REALM、VLA-Arena、SIMPLER 的跨维度平均 Pearson r 分别为 0.785、0.725、0.402，MMRV 为 0.030、0.060、0.128。SIMPLER 在该对照缺少行为扰动维度，语言维度 r=0.086 | 同一仿真基准换策略代际、任务对齐方式和扰动协议后，相关性须重新测量。每格真机试验量和各基准覆盖的维度限制横向比较。 [论文 §4、表 2](https://arxiv.org/html/2606.10366) |
| 软体与接触评测，Zhang 等（2025 预印本） | 以真实视频辅助估计物理参数，加上 Gaussian Splatting 视觉渲染。绳索穿绕 Pearson r=0.901，论文中的 Isaac Lab 基线为 0.237。去掉物理优化后为 0.832，去掉颜色对齐后为 0.714。每 checkpoint 16–27 次试验 | 这个任务同时受视觉和动力学影响。基线与完整方法的差值不能都算到物理辨识头上，消融才说明单项贡献。 [论文表 I](https://arxiv.org/html/2511.04665) |
| RoboTwin-Phys（2026 预印本） | 在仿真中连续改变 13 项属性，包含质量、摩擦、关节阻尼及几何、相机等条件。论文观察到部分 WAM/VLA 在物理条件变化时明显退化 | 适合发现仿真里遗漏的敏感方向。真机上的退化幅度仍需配对验证。 [论文](https://arxiv.org/html/2609.26292) |

分数偏差可与高相关并存。SIMPLER 在 Pick Coke Can 的扩展实验中得到 Pearson r=0.959，同一张表中的 RT-1-X 真机成功率为 76.0%，视觉匹配仿真为 56.7%。这个策略的真机分数比仿真高 19.3 个百分点。 [SIMPLER，表 11](https://raw.githubusercontent.com/mlresearch/v270/main/assets/li25c/li25c.pdf)

较新的评估工作也展示了两个不同的扩展方向。2026 年预印本 **RoboColiseum** 报告 22 对机器人–任务配置的聚合分数 Pearson r=0.9686，样本单位是配置，指标使用各任务自己的评分，适于说明跨配置分数相关。**RoboColosseum** 是另一项跨场地真机研究，使用现场条件匹配的盲测比较策略，也通过部分进度识别完全成功率同为零时的行为差异。前者的数字可与配置分数相联，后者的比较可与其现场评测分布相联。 [RoboColiseum，§4.3](https://arxiv.org/html/2611.27042) · [RoboColosseum](https://arxiv.org/abs/2611.02497)

### 足式与装配的机制证据

- **从驱动器与时钟校准开始。** Tan 等给 Minitaur 仿真加入电机模型、测量到的延迟和扰动训练。对照比较中，仅加扰动的基线仍未得到可用的真机步态。论文给出的 gallop 案例为仿真 1.34 m/s、真机 1.18 m/s。后续 PACE 分别用驱动器、全机悬空轨迹和地面运动的数据做分层辨识，并公开原始与处理后的数据。两项研究主要验证移动时的状态跟踪、稳定性或能耗。 [Tan 等，RSS 2018](https://roboticsproceedings.org/rss14/p10.html) · [PACE](https://arxiv.org/abs/2509.06342) · [ETH 数据集](https://www.research-collection.ethz.ch/items/ea53e17a-76eb-460f-81ba-6e65f7078539)
- **整体位姿能对上时，短时接触力仍需单独验证。** Acosta 等使用 550 条方块撞桌轨迹比较 Drake、MuJoCo 和 Bullet，并用 22 次 Cassie 跳跃比较 Drake 与 MuJoCo。Cassie 的整体运动可较好匹配，接触过渡仍受模型差异限制。可用相似的轨迹定位落脚或落点问题，力敏感任务还需按量程、频宽和接触窗口验证力与冲量。 [Acosta 等，RA-L 2022](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf)
- **设计能跨域的技能与执行反馈。** IndustReal 通过仿真感知的策略更新、SDF 奖励、课程学习及部署侧动作积分器实现插销和齿轮装配。论文概述的 600 次试验中，各项设置的成功率为 83–99%，并另列端到端流程；零件、装夹、视觉与控制设置属于该结果的条件。FORGE 在不确定装配位姿下引入力感知和探索，展示传感器本身可以为接触恢复提供信息。 [IndustReal，实验章节](https://openreview.net/pdf/cccfecee06184a651debc5cf94f1fd587ce71317.pdf) · [FORGE](https://arxiv.org/abs/2408.04587)
- **用实测区分驱动误差和接触误差。** 2026 年执行器响应整形预印本在七自由度机械臂的 8 字轨迹上，加入底层前馈、反馈及扰动观测器，真机末端偏离仿真轨迹的数值从原厂串级控制的 37 ± 35 mm 降到 1.3 ± 0.9 mm，每条件五次。FORGE 在 855 次接触装配真机试验中分层测试，不同条件分别计分。表 I 的 M16 螺母任务中，有力观测和无力观测的成功率分别为 69% 与 40%，每设置 45 次。前一个研究测自由空间跟踪，后一个测接触中的任务结果。 [执行器响应整形，表 1](https://arxiv.org/html/2607.02205) · [FORGE，表 I](https://noseworm.github.io/forge/static/forge_paper.pdf)
- **合成训练能迁移，真机损失仍可很大。** ICLR 2026 的 Sim2Real-VLA 使用对象中心表示、可供性链和低层执行反馈。表 3 六个任务的总计是仿真 227/300（75.7%），真机 73/120（60.8%），相差 14.8 个百分点。前三个任务每项真机 16–17/20，后面三个 7–9/20。作者用少量真实遥操作和人类视频轨迹重建仿真任务，策略用重建环境生成的仿真数据训练。 [Sim2Real-VLA 表 3、附录 A.3](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf)

## 4. 缩小差距的方法

| 方法 | 适用场景与最小验证 | 成本与容易失效的条件 |
| --- | --- | --- |
| 系统辨识与控制对齐 | 先用空载/带载动作、方向反转、驻停和时间响应确定增益、延迟、回差等。用留出的速度、负载与轨迹检验误差。有真机轨迹、参数难独立确定时可用 BayesSim、DROPO 一类方法估计参数分布 | 硬件标定成本随本体、固件和工况增加。关节响应拟合好，仍可能缺少夹爪滑移或轮地接触机制。 [BayesSim](https://arxiv.org/abs/1906.01728) · [DROPO](https://www.sciencedirect.com/science/article/pii/S0921889023000714) |
| 视觉和动力学域随机化 | 视觉采样光照、背景、材质和机位，动力学采样负载、摩擦、增益和延迟。优先用实测区间和关联结构。可用少量真机 rollout 迭代分布 | 过宽的分布增加训练负担，可能牺牲常见工况性能。独立采样可能生成不可能组合。固定到一轮的标定偏差和逐帧抖动应分别建模。 [Tobin 等](https://arxiv.org/abs/1703.06907) · [Peng 等](https://arxiv.org/abs/1710.06537) · [SimOpt](https://arxiv.org/abs/1810.05687) |
| Real2Sim 与场景重建 | 收集带标定的视角和动作，把渲染资产、碰撞几何、可动物体关节与控制响应分别对齐。抓取优先检查手–物遮挡和碰撞，导航优先检查通行空间与相机位姿 | Gaussian Splatting 擅长复现已观测外观。可动物体、未见表面、摩擦与质量仍需独立处理。好看的渲染无法替代传感器与执行测量。 [PolaRiS](https://arxiv.org/html/2512.16881) · [软体交互评测](https://arxiv.org/html/2511.04665) |
| 感知抽象与技能分层 | 高层使用类别、对象相对位姿、可供性和任务进展。低层以实测关节、力或接触反馈频繁修正。用同一组高层指令分别在仿真与真机验证技能 | 表示若丢掉接触模式、物体局部几何或不确定度，错误仍会传到下一层。用解析出的中间量准确度和任务成功各自评分。 [ObjectGoal](https://arxiv.org/abs/2212.00922) · [Sim2Real-VLA](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf) |
| 历史适应与本地反馈 | 利用近期状态和动作推断地形、负载或执行偏差，或让本地控制器及时重规划。用突然改变负载和已稳定负载分别测试，并测恢复耗时 | 不可观测的两种状态可能给出近似历史。策略看到历史也需要足够的响应带宽。RMA 的证据范围是 A1 足式运动。 [RMA](https://arxiv.org/abs/2107.04034) |
| 真机残差、纠正示范与混合数据 | 用仿真获得可重复的粗动作，用真机干预记录或残差策略修复近接触偏差。对照应固定真机数据量，比较真机单独训练、仿真单独训练、联合训练和残差适配 | 真机采样和人工纠正有成本。用新场景、物体或偏差类型检验恢复能力。以模型从未执行过的成功示范堆量，可能很少覆盖部署时自己的失败状态。 [RialTo](https://arxiv.org/abs/2403.03949) · [TRANSIC](https://arxiv.org/abs/2405.10315) · [SPARR](https://arxiv.org/abs/2602.23253) |
| 推理与执行协同 | 为在线策略重放真实延迟分布。慢速高层规划与快速反馈分开，动作块按预计执行时间对齐。报告事件发生到运动响应的延迟和任务耗时 | 只降低推理均值或加长动作块可能延长对外界变化的反应。异步方案尤其需要记录何时采集观测、何时覆盖在途动作。 [RTC](https://www.pi.website/research/real_time_chunking) · [VLASH](https://arxiv.org/abs/2512.01031) |
| 多种仿真条件与合成示范 | 扩展对象、布局和动作初态的覆盖。用不同求解设置或不同引擎筛选对单一接触实现异常敏感的策略。用真实预留条件验证实际收益 | 多个模拟器可能共享遗漏机制。合成规模只说明数据生产能力。MimicGen 报告用约 200 个来源示范生成超过 5 万个示范，适合作为数据扩展案例。 [Acosta 等](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf) · [MimicGen](https://proceedings.mlr.press/v229/mandlekar23a.html) |

方法选择取决于观察到的首个分歧。相同动作还未接触就有较大误差，优先查动作语义、伺服与坐标。空载一致、持物后才分歧，检查夹持、质量与接触。相同物理状态下生成了不同指令，检查图像、估计状态、指令解释与时间戳。各组干预能复现一部分失败后，再做交叉条件来检查共同作用。 [SIMPLER](https://proceedings.mlr.press/v270/li25c.html) · [TRANSIC](https://arxiv.org/abs/2405.10315)

## 5. 怎样设计配对实验

1. **定义要预测的真机条件。** 固定本体、固件、相机位置、策略版本、低层控制模式、动作频率、初态、物体与放置/装配容差。用配对 ID 关联同一试验条件。记录无法完全对齐的温度、光照、复位误差等。用独立的姿态、支撑或插入证据判定终点。 [SIMPLER，§4–5](https://proceedings.mlr.press/v270/li25c.html)
2. **先测三个单环节，再测闭环。** 先回放真实观测，观察感知与规划输出。再在匹配初态下回放同一命令，测自由空间和接触响应。最后运行同一策略，允许两边各自反馈，通过首次分歧定位哪个误差进入了后续决策。开环回放能找接口差异，完整 rollout 才能测恢复与累计效应。 [REALM](https://openreview.net/pdf/11109f4d8382792d440b466b6f59384a5c79a7e7.pdf) · [SimOpt](https://arxiv.org/abs/1810.05687)
3. **拆分扰动与数据用途。** 先做干净配对，再分别改变物体位姿、相机、延迟、摩擦/负载。挑最有影响的两类做交互实验，例如末端偏差 × 摩擦、漂移 × 观测过期。分开标定条件、研发条件和隐藏条件。配对的数据用于确认差距，也可以用留出的组检验调整后是否真的改善。 [Wang 等，§3–4](https://arxiv.org/html/2606.10366) · [PolaRiS，§5.3](https://arxiv.org/html/2512.16881)
4. **同时保留得分、机制与成本。** 每个条件记录成功数、总数、部分进展、到失败时间、干预、恢复、实际耗时，以及首次失败阶段。按任务再报告自由空间轨迹误差、接触起点与滑移、观测年龄或危险接触。保留未确认结果。随机化测试顺序或按场地、试验日和本体分块，记录人为复位和排除标准。 [RoboArena](https://robo-arena.github.io/) · [RoboColosseum](https://arxiv.org/abs/2611.02497)
5. **让结论的精度与真机样本量相符。** 每个设置列出分母和区间。20 次独立试验里的 16 次成功，95% Wilson 区间约为 58%–92%，适合发现大差距。配对比较成功与否时，保留“只真机成功”和“只仿真成功”的次数，用配对方法估差。若多个 rollout 共用场景、物体、装夹或采集日期，按独立采样单位分块报告不确定度。 [SureSim](https://arxiv.org/html/2510.04354)
6. **把三类预测性能分别报出来。** 用差值和 MAE 比较绝对成绩，用 Spearman 或 Kendall 衡量排序，用 MMRV 按真实分差衡量错排严重程度。每种扰动另外报告两边相对干净条件的性能下降。相关性高时，再看同任务内排序与误差区间，避免把任务难度造成的跨任务相关当成策略鉴别力。 [SIMPLER，§5](https://proceedings.mlr.press/v270/li25c.html) · [Wang 等，§3](https://arxiv.org/html/2606.10366)

长程任务可用条件成功率定位弱点。六个必经阶段各自在前序成功条件下有 90% 成功率，端到端成功率就只有约 53%。若允许重试，另记第一次失败的阶段、恢复后状态、尝试次数与总耗时。多轮重试共用同一个世界，前次失败导致的场景变化本身就是测试对象。 [TRANSIC](https://arxiv.org/abs/2405.10315) · [RoboColosseum](https://arxiv.org/abs/2611.02497)

如果需要用大量仿真来估计真机成功率，可考虑 SureSim 的预测驱动推断。它用同一条件下的少量真机与仿真配对估计偏差，再与大量仿真样本合用，给出有限样本区间。在论文选择的 diffusion policy 和 π₀ 操作任务中，相近区间宽度下节省约 20–25% 真机评估；论文也给出仿真关联太弱、改用纯真机更合适的情况。 [SureSim，§3–6](https://arxiv.org/html/2510.04354)

## 6. Steward 的验证路线

Steward 的高层任务推理、Ego State 估计、技能预测与执行、仿真 World State 和 Observer 分别提供了不同的观测点。仓库现有证据主要来自仿真。下列实验用于确定哪一种差距在目标真机上最先改变动作或结果。 [Steward 设计](../../../steward.md) · [Steward 实现说明](../../../steward/README.md)

| 仓库已有入口 | 可先回答的问题 | 需要补的真机对照 |
| --- | --- | --- |
| Phase 0 理想检测与 `phase0-misnamed` | 使用由仿真真值生成的带噪检测，观察任务分解、实体选择和失败反思能否工作。人为更名可以单独测语义错绑的一部分 | 同一动作和采样位置的真实 RGB-D，带有遮挡、缺深度、漏检、重识别和旧观测。把 GT 只留给评估器或单列诊断基线。 [阶段设计](../../../steward.md) |
| `phase1-sam` 与定位实验 | 现有轨迹日志可比较里程计漂移、融合校正和语义中断。已有试验注入 +1% 平移尺度偏差、0.005 rad/m 累计航向漂移 | 记录实体底盘不同地面、正反向、原地转动和靠台的误差分布。已有注入值是实验条件。对 SAM 作真机采集还需保留采集时刻、返回时刻和真实/仿真来源。 [定位文档](../../../steward/docs/localization/README.zh.md) · [已有对照协议](../../../steward/docs/localization/results/motion-control-matrix-20261117/protocol.json) |
| `cobot-magic`、`agilex-usd` 与 `xlerobot` | 前两种本体可提供结构与技能回归入口。AgileX USD 有简化底盘驱动，Phase 0 有理想附着。XLeRobot 使用 MuJoCo 指垫接触与摩擦 | 如选定 XLeRobot，使用一致的夹爪、夹持垫和物体，配对检验抓取和释放。如果选 AgileX，单独验证轮地驱动与真实抓持闭环。跨本体对比同时改变运动学、夹爪与控制，不能用于估计单一接触因素。 [本体说明](../../../steward/README.md) |
| ESim 预测收据、S0 命令和 Observer | 可同时观察规划的可行性、实际伺服反馈和世界状态。装配已有 `executed_unverified` 和 `complete_observed` 等表达 | 用独立评分计算“预判可行 → 真机成功”的比例。区分命令被接收、运动到位、装配完成和结果未确认。对齐保护停机、人工接管和超时口径。 [Steward 设计](../../../steward.md) · [装配操作与判定](../../../steward/docs/toy-assembly-operator-notes.md) |
| 仿真时钟和暂停思考模式 | 适合固定条件下的回归和动作复盘 | 以现有时钟调度作回归基线，再建立可验证等待期内物理持续推进的对照条件。复现实测的感知、模型请求和技能排队延迟。实测两条时钟，确认等待消耗了多少世界时间，并让两域的时限可比。 [时钟实现](../../../steward/src/steward/world/sim.py#L874) · [RTC](https://www.pi.website/research/real_time_chunking) |

现有绕房归档展示了为什么要同时记录估计精度和时效。三个种子在约 15.8 m、带注入漂移的仿真路线中，原始位置 RMSE 均约 10.1 cm。用处理仿真 RGB-D 帧的 SAM 和融合后，连续位置 RMSE 为 1.1–3.0 cm，但最长无接受校正间隔仍为 12–15 秒模拟时间。该归档支持在此场景下进一步测校正时效与靠台容差。 [Steward 绕房结果](../../../steward/docs/localization/results/segmented-room-loop-20261117/summary.json)

### 先隔离时间和控制

先用一次靠台到停稳的动作做两个单因素实验，后续再做交叉对照。下表是拟议实验。用于对齐的真机轨迹和最后验证用的真机轨迹分别保存。 [SIMPLER，§4.1](https://proceedings.mlr.press/v270/li25c.html) · [RTC，§4.2](https://arxiv.org/html/2506.07339)

| 假设 | 只改这一项 | 看什么结果 |
| --- | --- | --- |
| 世界暂停掩盖了观测过期 | 固定几何、控制接口、同一个有可测相对运动的脚本与同一段延迟。比较等待期间暂停、等待期间持续推进两组。记录两组的实际推进时间 | 若后者在命令生效时的目标相对误差增大，而同一命令在两组的自由空间响应接近，支持时序假设。若误差在采集时已出现，回查标定或观测。同样的墙钟等待需要实际进入仿真物理时间，给阻塞调用增加等待本身不够 |
| 平面伺服掩盖了真实底盘响应 | 固定输入时序和坐标参考，先用相同目标及等价时机重放短动作，比较平面模型与真机。再在仿真加入用独立轨迹识别的驱动响应，测试留出动作 | 在尚未接触且观测时间匹配时，若真机已经出现仿真缺少的启动迟滞、侧偏、超调或停车误差，支持控制/驱动假设。将拟合过的模型用于新方向和负载，检验停点误差是否缩小 |
| 两种差异会相互放大 | 在仿真里交叉“世界按现有方式调度／等待时间计入物理推进”和“原平面伺服／已辨识的响应模型”两个因素。使用相同的测试输入与初态 | 比较四组在首次靠台失败前的观测年龄、停车误差和朝向。若只有同时开启两种条件才复现真机失败，继续核对两种因素的相互作用；若四组都未复现，再查轮地接触、物体几何或观测质量 |

所有组按同一事件顺序记录采集、估计更新、下发、收到、驱动生效、实测到位和独立完成判定。仿真组同时记墙钟和模拟时间。真机组保存底盘/末端反馈、旧命令在等待期间如何处理、保护介入及人工接管。若动作生效时刻只能由运动日志推断，将其标为估计值。 [Aljalbout 等，§3.4、§5](https://arxiv.org/html/2510.20808)

### 首轮对照

1. **同一平台配对抓放。** 先选一台有可用真机、能读取实际关节和夹爪反馈的代表性本体。用一个刚性易观测物体和一个易侧滑物体。匹配初始目标相对位姿，先执行冻结脚本或同一低层技能，再固定同一高层策略。逐阶段记录“触达 → 闭爪 → 离开支撑面 → 持物移动 → 释放 → 物体稳定在目标支撑”。最先比较空载到位误差与持物后的滑移。 [Steward 抓放与反馈](../../../steward/README.md) · [IndustReal](https://arxiv.org/abs/2305.17110)
2. **再测同一靠台任务。** 让移动本体走一段可在仿真和真机重现的直线、转向和低速靠台。固定路线、控制输出、负载与末端任务空间，独立记录底盘轨迹和最终台边相对位姿。重复同一路线，分别使用里程计、融合结果和诊断用参考位姿，以比较感知校正与执行误差。参考位姿只出现在明确标记的诊断条件或独立评分中。 [Steward 定位文档](../../../steward/docs/localization/README.zh.md) · [Habitat PointGoal 对照](https://arxiv.org/abs/1912.06321)
3. **区分感知、物理和时间。** 固定本体或同一物理模型，分别对照观测输入、接触模型、延迟与反馈条件。若切换 Phase 同时改变观测和夹持机制，另做观测回放和短窗命令重放，定位具体贡献。冻结场景、参数和判分，在一组新物体或新初始位姿上做留出验证。 [SIMPLER](https://proceedings.mlr.press/v270/li25c.html) · [Wang 等](https://arxiv.org/html/2606.10366)
4. **最后加装配与任务级恢复。** 首个装配任务选可独立测量的单接口，记录接触后姿态、插入深度、是否卡滞、干预和退回状态。继而比较长程任务的错误传播。把至少一种接触后扰动放在留出测试里，区分首次成功、恢复后成功和结果未确认。 [Steward 装配操作](../../../steward/docs/toy-assembly-operator-notes.md) · [FORGE](https://arxiv.org/abs/2408.04587) · [TRANSIC](https://arxiv.org/abs/2405.10315)

首轮每个关键条件可用 10–20 次配对作为探索预算，优先识别重复出现的失败模式。根据测得的离散度、关心的最小差异和资源再定验证样本量。每个 episode 建议保留本体/版本、匹配初态、观测来源、命令和实测时间戳、首个分歧阶段、干预次数和独立终点判分。真机标定集与留出评估集分别登记。 [SureSim](https://arxiv.org/html/2510.04354) · [Steward 既有实验协议](../../../steward/docs/localization/results/motion-control-matrix-20261117/protocol.json)

### 具身 Agent 的迁移对象

Steward 可以分别研究**高层策略、可移植技能说明、低层技能参数**。冻结高层和低层做双域对照，测的是当前实现的直接迁移。允许 Agent 读真机轨迹后修改实现，再在留出条件测试，测的是仿真中的经验如何减少真机适配成本。2026 年 ASPIRE 预印本把 Franka 仿真提炼的文本技能交给双臂 YAM 上的编码 Agent，允许使用真机反馈调试。三项留出真机任务各 20 次，碗放盘为 20/20 → 20/20，易拉罐 13/20 → 19/20，抽屉 0/20 → 11/20。抽屉的无技能条件耗尽了调试预算。这类实验应同时记录成功率、真机尝试次数、人工干预和适配时间。 [ASPIRE，§3.6、表 1](https://arxiv.org/html/2607.00272v2)

LocoManiLab 提供另一种可对照的问题。三类模型按各域数据分别训练，每模型每任务做 20 次仿真评估和 10 次真机评估。三项任务的平均排名一致，杯子任务上第二、三名互换。这组数据支持其训练方案在该协议下的排序比较。对于 Steward，比较技能架构和预测冻结版本的真机成功仍应采用各自对应的试验。 [LocoManiLab，§4.6、表 6](https://arxiv.org/html/2610.30876v2)

## 7. 仍值得研究的问题

- **哪些最小物理观测足以识别接触模式？** 比较编码器/电流、腕力、视觉与触觉的组合，在相同目标误差下测试对滑移、初触、卡滞的识别。装配研究可把动作定位在估计不确定、超过力阈值或真正插入三个阶段。 [FORGE](https://arxiv.org/abs/2408.04587) · [Acosta 等](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf)
- **什么仿真数据能提高每条真机示范的价值？** 固定总示范量和策略容量，比较仿真/真机采样比例、光照重渲染、从失败中恢复的示范。OASIS 在每组 50 条轨迹的对照中报告混合数据优于单域设置。重渲染拓展视觉覆盖，物体运动仍取决于原始轨迹和动力学。 [OASIS，§4.2–4.3、§6](https://arxiv.org/html/2606.08548v1)
- **仿真的压力测试能否识别真机失败类型？** 当前高相关性的研究多按任务、配置或策略聚合。可以验证同一种扰动是否触发相同的首个失败阶段，并比较重排能力与绝对误差。 [Wang 等](https://arxiv.org/html/2606.10366) · [RoboTwin-Phys](https://arxiv.org/html/2609.26292)
- **世界模型何时具备可用的动作反事实？** 除视觉连贯性外，应验证接触后的状态、物体身份和遮挡后的持续性，以及小动作改动是否产生可分辨而物理合理的结果。PolaRiS 测试的 Ctrl-World 在多场景互动时会产生幻觉，比较得到 MMRV 0.22。这是对该模型和协议的结果。 [PolaRiS，§5.2](https://arxiv.org/html/2512.16881)
- **多少真机数据足以确认可部署性？** 对频繁失败可先测成因与改动效果。对稀有接触或干预事件，零事件结果也应报告可支持的上限。例如 100 次独立同分布的零事件试验，单侧 95% 二项上限仍约为 3%。应按设备、场景、工况和试验日识别共享诱因。 [SureSim 的有限样本讨论](https://arxiv.org/html/2510.04354)

## 8. 其余论文索引

### 评测能否预测真机

- **Sim2Real Predictivity: Does Evaluation in Simulation Predict Real-World Performance?** 同场地 PointGoal 配对实验，定位碰撞时沿墙滑动如何扭曲排名。 [PDF](https://arxiv.org/pdf/1912.06321)
- **Navigating to Objects in the Real World.** 端到端与模块化 ObjectGoal 导航在真实家庭的对照。 [PDF](https://arxiv.org/pdf/2212.00922)
- **REALM: A Real-to-Sim Validated Benchmark for Generalization in Robotic Manipulation.** 覆盖视觉、语义和行为扰动，可参考论文 §IV 的配对设计。 [项目页](https://martin-sedlacek.com/realm/) · [PDF](https://arxiv.org/pdf/2512.19562)
- **PolaRiS: Scalable Real-to-Sim Evaluations for Generalist Robot Policies.** 重建真机环境并在留出场景验证策略排序，包含仿真数据微调、LIBERO 和视频世界模型对照。 [PDF](https://arxiv.org/pdf/2512.16881)
- **Reliable and Scalable Robot Policy Evaluation with Imperfect Simulators（SureSim）.** 用少量配对真机结果校正大量仿真结果，估计有置信区间的真机表现。 [PDF](https://arxiv.org/pdf/2510.04354)
- **Real-to-Sim Robot Policy Evaluation with Gaussian Splatting Simulation of Soft-Body Interactions.** 对绳索、软物体与 T 形块操作做视觉和物理消融。 [PDF](https://arxiv.org/pdf/2511.04665)
- **RoboTwin-Phys: Do WAMs and VLAs Understand the Physical World?** 仿真内改变质量、摩擦与阻尼等属性，测策略对物理变化的敏感性。 [PDF](https://arxiv.org/pdf/2609.26292)
- **RoboColiseum: Co-evolution of Simulation, Evaluation, and Models.** 比较配对机器人–任务配置的聚合分数。 [PDF](https://arxiv.org/pdf/2611.27042)
- **RoboArena: Distributed Real-World Evaluation of Generalist Robot Policies.** 在分布式真机站点做盲测配对。 [PDF](https://arxiv.org/pdf/2506.18123)
- **RoboColosseum: Evaluating Physical Intelligence at Scale In-The-Wild.** 跨场地、跨本体的真机评估，含部分进展评分。 [PDF](https://arxiv.org/pdf/2611.02497)

### 物理、执行器与时延

- **Validating Robotics Simulators on Real-World Impacts.** 用方块碰撞和 Cassie 落地测短时接触误差。 [PDF](https://dair.seas.upenn.edu/assets/pdf/Acosta2022.pdf)
- **FORGE: Force-Guided Exploration for Robust Contact-Rich Manipulation under Uncertainty.** 用力观测配合探索解决有位姿偏差的装配。 [PDF](https://noseworm.github.io/forge/static/forge_paper.pdf)
- **Berkeley Humanoid: A Research Platform for Learning-based Control.** 查看人形机器人仿真与真机速度跟踪的分轴误差。 [PDF](https://arxiv.org/pdf/2407.21781)
- **Towards bridging the gap: Systematic sim-to-real transfer for diverse legged robots（PACE）.** 从执行器到悬空整机，再到地面运动，逐层做参数辨识。 [PDF](https://arxiv.org/pdf/2509.06342)
- **Actuator Reality Shaping for Zero-Shot Sim-to-Real Robot Learning.** 在真机低层塑造驱动响应，使其接近仿真参考模型。 [PDF](https://arxiv.org/pdf/2607.02205)
- **RMA: Rapid Motor Adaptation for Legged Robots.** 用本体与动作历史估计环境变化并在线适应。 [PDF](https://arxiv.org/pdf/2107.04034)
- **Real-Time Execution of Action Chunking Flow Policies（RTC）.** 考察异步执行、动作块衔接和注入延迟。 [PDF](https://arxiv.org/pdf/2506.07339)
- **VLASH: Real-Time VLAs via Future-State-Aware Asynchronous Inference.** 预测命令实际执行时的机器人状态，处理观测陈旧。 [PDF](https://arxiv.org/pdf/2512.01031)

### 随机化、真实数据与技能适配

- **Domain Randomization for Transferring Deep Neural Networks from Simulation to the Real World.** 视觉域随机化在机器人目标定位上的早期实证。 [PDF](https://arxiv.org/pdf/1703.06907)
- **Sim-to-Real Transfer of Robotic Control with Dynamics Randomization.** 用动力学随机化和历史观测迁移推物控制。 [PDF](https://arxiv.org/pdf/1710.06537)
- **Closing the Sim-to-Real Loop: Adapting Simulation Randomization with Real World Experience（SimOpt）.** 用少量真机轨迹迭代仿真随机化分布。 [PDF](https://arxiv.org/pdf/1810.05687)
- **BayesSim: Adaptive Domain Randomization via Probabilistic Inference for Robotics Simulators.** 从轨迹推断仿真参数的后验分布。 [PDF](https://roboticsproceedings.org/rss15/p29.pdf)
- **DROPO: Sim-to-Real Transfer with Offline Domain Randomization.** 用离线真机数据估计动力学随机化分布。 [出版全文](https://www.sciencedirect.com/science/article/pii/S0921889023000714)
- **ClearGrasp: 3D Shape Estimation of Transparent Objects for Manipulation.** 检查透明物体造成的深度缺失，以及补全对操作的影响。 [PDF](https://arxiv.org/pdf/1910.02550)
- **Reconciling Reality through Simulation: A Real-to-Sim-to-Real Approach for Robust Manipulation（RialTo）.** 用少量真机数据重建任务，在仿真中提升示范策略的鲁棒性。 [PDF](https://arxiv.org/pdf/2403.03949)
- **TRANSIC: Sim-to-Real Policy Transfer by Learning from Online Correction.** 从真机纠正中学习残差策略。 [PDF](https://arxiv.org/pdf/2405.10315)
- **SPARR: Simulation-based Policies with Asymmetric Real-world Residuals for Assembly.** 用真机视觉残差补偿仿真装配策略的偏差。 [PDF](https://arxiv.org/pdf/2602.23253)
- **MimicGen: A Data Generation System for Scalable Robot Learning using Human Demonstrations.** 从少量示范扩展任务、布局和本体覆盖。 [论文页及 PDF](https://proceedings.mlr.press/v229/mandlekar23a.html)
- **Sim2Real-VLA: Zero-Shot Generalization of Synthesized Skills to Realistic Manipulation.** 用可供性链和执行反馈迁移合成技能，附录交代真实数据如何参与场景重建。 [PDF](https://openreview.net/pdf/132681872d6709576f01b4c98c0db07965c1bc7d.pdf)
- **OASIS: From Simulation Data Collection to Real-World Humanoid Loco-Manipulation.** 固定总轨迹数，对比仿真、真机与混合数据。 [PDF](https://arxiv.org/pdf/2606.08548v1)
- **LocoManiLab: A Unified Testbed for Data, Policies, Controllers, and Deployment in Humanoid Loco-Manipulation.** 分域训练和评测，比较同一训练方案的跨域排序。 [PDF](https://arxiv.org/pdf/2610.30876v2)
