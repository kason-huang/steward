# Agentic Robotics 五个项目速查

## uni-robot-agent

**是什么**　一个让智能体通过统一工具操作不同机器人的开源框架。上层智能体可以读取相机画面、发起动作，底层适配器负责和具体环境通信。项目既接入了 RoboTwin 等仿真环境，也提供 ARX ONE 双臂真机的接入实现。

**亮点**　它把执行过程保留下来，方便查清一次任务为什么成功或失败。回放时可以跳到某次工具调用，对照当时的相机画面。系统还分别记录「智能体何时宣布完成」和「环境是否确认成功」。如果环境没有提供成功判定，结果就保留为未知。[项目仓库与回放说明](https://github.com/Open-RUA/uni-robot-agent)

**基于它可以做什么**　可以用 uni-robot-agent 在仿真里运行看图操作机器人的 Agent，回放它的每一步，也可以通过 Python SDK 把自己的策略接到同一套环境。

| 你想做什么 | 使用的能力 | 可以从哪里开始 |
| --- | --- | --- |
| **先看 Agent 做完一个任务** | 相机图像理解、目标识别（碗）、工具调用、抓取与放置 | 从 RoboDojo 的 `stack_bowls`（叠碗）开始。在 Linux GPU 主机准备环境，配置视觉模型，按 Quick start 用 Direct 模式启动，打开 `--monitor` 看相机和工具调用。[叠碗快速开始](https://github.com/Open-RUA/uni-robot-agent#quick-start) |
| **比较直接调用工具和使用动作模型** | 视觉感知、工具控制（Direct）、VLA 动作生成（Hybrid 的 π0.5）、回合评测 | 在同时支持两种模式的 RoboDojo 任务上，用同一批初始条件比较 Direct 和接入 π0.5 的 Hybrid。分别记录环境报告的成功率与耗时，再从失败回合定位差异。[支持的环境与模式](https://github.com/Open-RUA/uni-robot-agent#environments) · [回放工具](https://github.com/Open-RUA/uni-robot-agent/blob/main/docs/running.md#local-web-monitor) |
| **写自己的 Agent 或控制策略** | 读取观测、编排工具、发送动作、回放执行记录 | 用 Python SDK 的 `Session.tools` 查询现场、发送动作，再用 `RunRecord` 读取已保存的回合。适合在同一任务上比较自己写的策略和内置 Agent。[SDK 示例](https://github.com/Open-RUA/uni-robot-agent/tree/main/examples/sdk) |
| **手头有 ARX ONE，想接真机** | 多相机观测、双臂与夹爪控制、相机与机械臂标定（现场完成） | 按 ARX ONE 集成说明准备双臂、相机和设备进程，然后通过项目的工具接口读取观测、调用动作。设备配置和标定按现场完成。[ARX ONE 集成与部署](https://github.com/Open-RUA/uni-robot-agent/tree/main/uni_robot_agent/integrations/arx_one) |

## PhyAgentOS

**是什么**　一个把任务规划、机器人技能和结果验证串起来的具身智能体框架。机械臂控制或动作策略可以封装成带版本的技能，由上层按任务需要调用。项目提供了从 Piper 仿真到机械臂真机接入的示例。

**亮点**　它关心一次执行能为下一次任务留下什么。智能体根据现场观测和执行反馈判断目标是否达成，失败时可以在限定次数或资源内调整计划。经过验证的做法可以保存为工作流程或注明适用条件的经验，供后续同类任务调用。[中文项目说明](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/README_zh.md)

**基于它可以做什么**　可以用 PhyAgentOS 做一个能调用机械臂、检查执行结果、失败后决定下一步的具身 Agent，也可以用它评测视觉－语言－动作（VLA）策略。模型通过可安装的 Skill 调用仿真环境、真机或动作策略。

| 你想做什么 | 使用的能力 | 可以从哪里开始 |
| --- | --- | --- |
| **手头没有机械臂，先跑一个 Demo** | 本体感知（读取关节状态）、关节与末端位姿控制、仿真录像 | 在 MuJoCo 中控制松灵 PiPER，读取关节状态、指定关节角或末端位姿、复位，并把过程录成 MP4。新手教程中的确定性动作脚本已在 Linux x86_64 验证，可在没有模型账号的情况下运行。[新手仿真教程](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/example/beginner-simulation/README_zh.md) · [末端控制示例](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/docs/quickstart-mujoco_zh.md) |
| **手头有 PiPER，想做真机任务** | 末端位姿控制、夹爪控制。随机摆放时需自接视觉感知和物体定位 | 用 USB-CAN 接入真机，先调用末端移动和夹爪开合工具，再把已知位置的动作组合成固定工位取放。要抓随机摆放的物体，还需接入相机、标定和定位。[PiPER 真机教程](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/example/quickstart/piper-quickstart.md) |
| **做 VLA 策略评测** | VLA 控制（π0.5）、检查点视觉监督（GPT-6 监督模式）、任务成功率评估 | LIBERO-10 提供两条路线：π0.5 独立执行，以及 GPT-6 在检查点监督 π0.5。仓库还列出了 RoboTwin 2.0 和 CALVIN 的策略配置。[LIBERO 教程](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/example/quickstart/libero-quickstart.md) · [评测配置](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/docs/benchmarks.md#benchmark-skills) |
| **接自己的机器人或策略** | 设备驱动适配、观测与动作接口对齐、技能封装、结果验证 | 参考 PiPER X 示例，把机械臂模型和控制节点封装成 Skill。接自有策略时，先对齐相机输入、状态和动作格式，再复用任务调用与结果验证流程。[PiPER X 示例](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/docs/user_development_guide/PIPER_X_DEMO_zh.md) · [Skill 开发指南](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/docs/user_development_guide/track_b/README_zh.md) |

**做 VLA 研究可以先选 LIBERO-10。** 两条路线先各跑少量相同的任务和初始状态，记录哪些回合从失败变为成功、哪些从成功变为失败，以及监督增加的耗时。这样可以直接回答“什么时候值得让高层介入”。[监督式测评教程](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/example/quickstart/libero-quickstart.md)

## NVIDIA GR00T 2

**是什么**　一个联合预测未来画面和机器人动作的世界动作模型（WAM）。在 Agentic GR00T 2 系统里，高层智能体（S2）能读取相机和机器人状态，把主要操作交给 WAM，也能按需要调用其他技能。

**亮点**　真机玩具装配展示了两者怎样交接控制。WAM 正常执行装配，零件掉落或操作卡住时，S2 可以暂停 WAM，调用恢复技能处理现场，再交回控制。另一组视觉引导实验展示了更直接的协作方式。S2 在当前相机画面上标出抓取点和释放点，WAM 根据标记完成动作。[官方项目与真机演示](https://research.nvidia.com/labs/gear/gr00t-2/)

**基于它可以做什么**　可以从 GR00T 2 研究三类真机能力：装配失败后恢复、按图像标记抓放、用少量示范适配新任务。截至 2026-11-26，项目页标注代码计划于 12 月公开，目前的入口是实验视频、技术报告和已公开的数据。[官方项目页](https://research.nvidia.com/labs/gear/gr00t-2/)

| 你想做什么 | 使用的能力 | 可以从哪里开始 |
| --- | --- | --- |
| **看高层如何救回一次装配** | 实验中使用相机与本体感知、WAM 操作、异常判断、恢复技能和控制权交接 | 从 YAM 玩具装配视频看 WAM 正常操作、零件掉落、S2 调恢复技能以及交回控制的过程，再对照附录 G.1 看有哪些工具可用。[真机演示](https://research.nvidia.com/labs/gear/gr00t-2/#agentic-control) · [附录 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98) |
| **研究怎样把抓放目标交给动作模型** | 实验中使用图像目标定位（抓取点、释放点）、WAM 抓放、步骤验收 | 看垃圾分拣实验中 S2 如何在相机画面上标记抓取点和释放点，再对照仅给任务指令时的表现。附录 G.2 给出该实验触发步骤复查的具体条件。[视觉引导演示](https://research.nvidia.com/labs/gear/gr00t-2/#steering) · [附录 G.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=103) |
| **研究人类示范与少样本适配** | 第一视角视频分析。论文实验涉及跨机器人技能迁移、少样本微调 | 浏览已公开的 Human-1M-100K 第一视角视频数据，再看项目在新任务上比较零示范与五次目标机器人示范的实验。前者可以直接用于数据分析，后者给出适配实验的设置和结果。[视频数据集](https://huggingface.co/datasets/nvidia/PhysicalAI-Human-1M-100K) · [适配实验](https://research.nvidia.com/labs/gear/gr00t-2/#adaptation) |

## Steward

**是什么**　一个基于 DeepSeek Harness 的具身机器人系统。每台机器人的 Ego Runtime 根据自身传感器持续更新它对现场的估计（Ego-State），高层智能体据此规划任务、调用技能和处理异常。仿真端另外保存场景中物体的真实状态。[系统设计](../../steward.md)

**亮点**　同一次失败可以从机器人和评估者两个角度还原。例如抓取后盒子还在桌上，可以先查机器人当时把盒子定位在哪里，再与仿真中的实际位置对照，帮助区分感知偏差和抓取失败。AgileX 真机方案把这个思路用在黑盒抓取验收上，计划分别记录动作结束、设备停稳和黑盒实际抓稳。[真机接入方案](../poc/ego-real-agilex-integration-plan.md)

**基于它可以做什么**　可以用 Steward 运行一个有相机、有自身状态估计、能执行任务的仿真机器人，并从控制台对照它看到的现场和世界里的实际结果。

| 你想做什么 | 使用的能力 | 可以从哪里开始 |
| --- | --- | --- |
| **在本机看一次完整搬运** | 仿真场景感知、移动与抓放、基于世界状态的结果验收 | 从 `steward demo` 开始，看机器人把杯子放到桌上，由仿真世界判定是否成功。要观察连续运行，可启动 `phase0-shuttle`，在控制台看机器人往返餐桌、柜子和餐边柜。[快速开始](../../steward/README.zh.md#快速开始) |
| **用自然语言给机器人派任务** | 语言指令理解、任务规划、技能调用、场景构建（World Harness） | 配置 DeepSeek Harness 的模型与项目 profile 后，用 `scripts/run-ego.sh "把杯子放到桌上"` 给机器人下指令。想用自然语言构建厨房场景，则从同一节的 World Harness 示例开始。[Harness 启动示例](../../steward/README.zh.md#与-deepseek-harness-一起运行) |
| **分析机器人为什么抓错** | RGB-D 感知、物体位置估计、与仿真真值对照、抓取失败分析 | 选一次失败回合，把机器人用相机估计的物体位置（Ego-State）和同一时刻的世界真实状态对照。这样能先查清它有没有看错目标，再查接近和抓取动作。[系统设计](../../steward.md) |
| **准备接 AgileX 真机** | PoC 计划接入相机与关节感知、观测时间对齐、停稳确认、抓稳验收 | 本地 PoC 给出了从只读取相机与关节反馈，到验证停止、运行固定工位黑盒抓取的实施顺序。可从第一步核对帧龄、左右臂来源和单位开始，把每一步的验收记录作为下一步的输入。[AgileX 接入计划](../poc/ego-real-agilex-integration-plan.md) |

## Grid Robotics · Agentic Robotics Roadmap

**是什么**　一份关于机器人智能体的研究路线图。它把系统分为高层推理与规划（S2）、技能执行（S1）和底层实时控制（S0），并说明这几层在环境变化或任务被打断时怎样配合。[项目主页](https://grid-robotics-official.github.io/agentic-robotics-roadmap/)

**亮点**　它把「谁一直看现场」和「谁决定下一步」讲得很具体。监控器持续观察，用户临时改目标时可以唤醒 S2 重新规划。一次技能执行返回后，也可以叫 S2 用新观测验收。遇到需要立即保护的情况，监控器可以直接触发底层减速或停止。这给出了设计分工，具体监控频率和触发阈值由实现者按任务选择。[论文第 2 节](https://arxiv.org/html/2611.18359v1#S2)

**基于它可以做什么**　这份路线图可以用来做架构设计、设计对照实验和选择研究问题。可直接使用的是论文里的分层图、任务时序和评估框架。

| 你想做什么 | 使用的能力 | 可以从哪里开始 |
| --- | --- | --- |
| **画清一次真机任务由谁负责** | 架构设计涉及意图理解、任务规划、技能执行、本地实时控制 | 按图 3 给现有模块定位：S2 理解目标并决定下一步，S1 提供技能，S0 负责本地控制。再按图 5 追一遍用户中途改口时，谁观察、谁打断、谁重新规划。[参考架构](https://arxiv.org/html/2611.18359v1#S2.SS1) · [任务时序](https://arxiv.org/html/2611.18359v1#S2.SS2) |
| **设计高层介入和本地停止的条件** | 架构设计涉及事件监控、结果验收、重规划、本地保护 | 用实时事件监控器的分工整理三类场景：技能结束后验收、目标变化时唤醒 S2、紧急情况交给本地控制层。把自己的信号来源和响应时限填进去，就得到一份可实现的事件处理表。[实时事件监控器](https://arxiv.org/html/2611.18359v1#S2.SS1) |
| **给具身 Agent 设计评测** | 评估模型的视觉判断与决策、整机任务成功率及异常恢复能力 | 用第 4 节把两个问题分别测量：模型能否根据观测选对下一步，机器人接上感知、工具和控制后能否最终完成任务。例如给模型看同一张掉件图测判断，再用完整回合测能否恢复。[评估框架](https://arxiv.org/html/2611.18359v1#S4) |

## 怎样组织一套兼顾仿真和真机的系统

**建议用 Steward 的 Ego Runtime 统一管理作业和控制权，让仿真和真机共用一套任务流程。** S2 负责选技能、看结果、决定下一步。执行器可以是 WAM，也可以是程序技能。换机器人时，主要更换设备适配器、标定和适用于这台机器人的技能。下面是面向 Steward 的设计建议，落地从一个可独立验收的抓取任务开始。

### 五个项目各借鉴什么

| 借鉴对象 | 放到系统哪里 | 解决什么实际问题 |
| --- | --- | --- |
| Steward | 让高层通过 Ego Runtime 读取带采集时间的图像、夹爪和关节状态。仿真与真机提供含义一致的观测，仿真世界的真实坐标只供评估端使用。 | 在仿真里就能暴露遮挡、定位误差和观测过期。迁到真机时可以沿用同一个任务和验收逻辑。[Steward 设计](../../steward.md) |
| uni-robot-agent | 给技能统一提供启动、查状态、取消和取结果的接口。适配器声明设备能读什么、能做什么，以及坐标系和单位。把观测、工具调用和执行回执按同一作业串起来。 | 换机械臂时，设备差异集中在适配层。现场失败后可以回放出错前的画面和指令，判断应该改感知、技能还是驱动。[项目与真机集成](https://github.com/Open-RUA/uni-robot-agent) |
| GR00T 2 | 让 WAM 负责连续操作，把重新观察、重新定位和恢复做成 S2 可以单独调用的技能。WAM 和恢复技能都通过同一个 Runtime 申请设备控制权。 | 一次掉件还有局部恢复的机会。确认旧动作已经停稳且队列失效，再把控制权交给恢复技能，可以避免两个执行器同时驱动机械臂。[真机装配实验](https://research.nvidia.com/labs/gear/gr00t-2/) |
| Grid Robotics Roadmap | 让监控器持续读现场信号，检测到疑似滑落等关键变化时唤醒 S2。技能返回后做结果复查，长时间收不到结果时也触发检查。现场需要立即停机时由本地控制层处理。 | 把高层推理延迟移出停机路径，也能减少运行正常时反复调用 S2 的开销。WAM 内部阶段未知时，仍可依靠作业边界、现场事件和时限工作。[路线图](https://arxiv.org/html/2611.18359v1#S2) · [六种触发方式](../poc/ego-s2-observation-trigger-research.md) |
| PhyAgentOS | 给技能定义启动条件、成功证据、失败原因及允许重试的条件。作业启动时记录技能和模型版本。动作响应丢失时，用原动作 ID 查结果，状态仍不明就暂停。 | 避免网络超时后重复执行物理动作。恢复办法经过回放和实机复核后，连同适用工位、设备和版本一起保存，后续可以复用和回退。[技能与动作契约](https://github.com/PhyAgentOS/PhyAgentOS-core/blob/main/docs/forge/README_zh.md) |

### 用一次黑盒抓取走通仿真和真机

1. **先把「抓稳」定义清楚。** 同一份任务要求黑盒被提离台面，并在约定的观察时间内随夹爪保持稳定。仿真评估端按物体真实轨迹验收。真机用提起前后的连续图像和夹爪反馈核验，遮挡导致无法判断就记为「未知」。动作已结束、设备已停稳、黑盒已抓稳分别记录。
2. **先验证基础动作，再接高层。** 仿真里跑正常抓取、空抓、掉件和回执丢失。到真机先只读取图像和本体反馈，核对时间、坐标和单位，再验证本地停止与控制权交接。随后让 WAM 只输出动作供核对，再由操作员启动一次可验收的抓取。这样得到的基础成功率，可作为接入 S2 后的对照。[AgileX 实施顺序](../poc/ego-real-agilex-integration-plan.md)
3. **接入 S2 后，用相同任务验证恢复。** 例如监控器看到黑盒滑落，S2 先看事件前后的新图。确需重抓时，由 Runtime 确认原动作停稳，重新定位黑盒，尝试恢复，再按同一标准验收。若停稳情况不明、目标看不清或重试次数用尽，就保留现场记录并请操作员处理。

### 怎样判断改动是否值得保留

| 关心什么 | 怎么衡量 |
| --- | --- |
| 任务成功率 | 分别报告首次抓稳率和允许有限恢复后的自主成功率。两者都以已启动的全部任务为分母，同时列出成功数和总数。人工接管和结果未知单列，计入分母。这样能看出收益来自基础动作变准，还是系统能从失败中恢复。 |
| 现场可用性 | 在原定运行时段内，统计系统可接单时间占比、每百次任务的人工接管次数、故障后恢复到可接单状态的时间。相机断流造成的停工会体现在这里，即使当时没有任务启动。 |
| 可维护性 | 每次失败保留作业 ID、事件前后观测、动作回执、模型及技能版本。记录从报错到定位原因的时间。把已定位的失败加入回归用例，升级模型、技能或驱动后重跑。 |

比较方案时固定工位、初始位置分布和验收标准，分别报告仿真与真机结果。先比较「基础技能」和「同一技能加 S2 监控与恢复」，同时记录每次任务耗时和 S2 调用次数。这样才能判断，多完成的任务是否值得额外等待，以及下一轮应该优先改动作策略、监控器还是设备适配。
