# Steward 核心论文

围绕 Steward 的实际架构精选 16 篇：每篇承担不同的阅读目的，优先考虑直接关联和方法代表性。论文来源已核对至 2026-11-12，年份采用 arXiv 首次提交年份；模块对应与取舍是项目分析，未复现论文结果。项目背景见 [Steward 设计](../../steward.md)。

## 先读：整体架构与具身 agent

| 论文 | 为什么保留 | 对应 Steward |
|---|---|---|
| **[Towards Agentic Robots: Model, Data, Environment, and Harness](https://arxiv.org/abs/2610.20442)**（2026） | 全局综述，统一讨论 Model、Data、Environment、Harness。先读第 3 节定义和第 7 节 harness，再按需要读第 6 节环境。 | 用来检查 EH、ER、ES、能力库、WH 与评测如何组成完整系统；分类覆盖不代表能力已实现。 |
| **[RoboEXP: Action-Conditioned Scene Graph via Interactive Exploration for Robotic Manipulation](https://arxiv.org/abs/2402.15487)**（2024） | 把感知、显式记忆、决策和动作连成闭环，通过交互探索建立动作条件场景图。 | 最接近“开抽屉、移开遮挡物、更新 ES、继续任务”的整体机制；场景图不是完整物理世界模型。 |
| **[Code as Policies: Language Model Programs for Embodied Control](https://arxiv.org/abs/2209.07753)**（2022） | LLM 用程序表达策略，处理感知输出并调用控制 API。 | 直接对应 EH 的 `run_code` 和工具组合；需要独立检查物理结果。 |
| **[RoboHarness: A Simple Harness Outperforms VLA and World Action Models](https://arxiv.org/abs/2610.14018)**（2026） | 为 coding agent 提供视觉关键点跟踪、深度反投影和几何约束动作工具，由底层完成 IK 与轨迹执行。 | 与 EH 经工具控制 ER 的路线直接相关，可研究更通用的操作接口。BEHAVIOR 结果仅覆盖前 10 个任务、各 5 个实例，使用人工任务流程提示；不能泛化为全面优于 VLA，也不等同于 ES/ESim。 |

综述提供全局分类，RoboEXP 侧重交互探索，Code as Policies 解释代码策略，RoboHarness 直接展示 coding agent 与几何操作工具的组合。RoboHarness 的方法与评测限制参见[原文第 3、5、6 节及附录 A](https://arxiv.org/html/2610.14018v2)；几何约束的表达能力不保证接触稳定或所有任务可执行。

## 感知与 ES：看见、定位、记住

| 论文 | 为什么保留 | 对应 Steward |
|---|---|---|
| **[SAM 3: Segment Anything with Concepts](https://arxiv.org/abs/2511.16719)**（2025） | 基于概念提示检测、分割和跟踪对象。 | 对应 `segmenter.py`；分割输出不等于三维坐标，论文与本地 SAM 3.1 服务的权重对应仍需核实。 |
| **[FoundationPose: Unified 6D Pose Estimation and Tracking of Novel Objects](https://arxiv.org/abs/2312.08344)**（2023） | 给定 CAD 或少量参考图像，估计并跟踪物体六自由度位姿。 | 对应精细抓取和摆放需要的朝向估计；需满足对象模型或参考图条件。 |
| **[ConceptGraphs: Open-Vocabulary 3D Scene Graphs for Perception and Planning](https://arxiv.org/abs/2309.16650)**（2023） | 将二维模型输出通过多视角关联融合成对象级三维语义场景图。 | 对应 `estimator.py` 的跨帧关联、语义与关系查询；概率校准和动态一致性仍需单独处理。 |

Steward 各感知模式的验证范围不同，见 [感知与定位说明](steward-perception-models-and-object-localization.md)。当前定位依赖模拟深度与本体信息，不能把分割或融合效果当成完整视觉 SLAM 的验证。

## 具身模型与操作：从目标到身体动作

| 论文 | 为什么保留 | 对应 Steward |
|---|---|---|
| **[Gemini Robotics 1.5: Pushing the Frontier of Generalist Robots with Advanced Embodied Reasoning, Thinking, and Motion Transfer](https://arxiv.org/abs/2510.03342)**（2025） | 同时讨论具身推理与多本体 VLA，适合比较高层推理和学习型动作生成如何结合。 | 对照 EH 与 ER 技能提供方的分工；本文的 ER 指 Embodied Reasoning，区别于 Steward 的 Ego Runtime。接入策略需要本体和动作接口适配。 |
| **[ReKep: Spatio-Temporal Reasoning of Relational Keypoint Constraints for Robotic Manipulation](https://arxiv.org/abs/2409.01652)**（2024） | 将三维关键点关系写成 Python 约束，通过层次优化实现多阶段、单臂与双臂操作。 | 对应拼图摆放、倾倒及双臂相对约束；依赖可靠关键点和优化建模。 |
| **[cuRobo: Parallelized Collision-Free Minimum-Jerk Robot Motion Generation](https://arxiv.org/abs/2310.17274)**（2023） | 结合碰撞自由 IK、几何规划与 GPU 优化生成机械臂轨迹。 | 对应 `ik.py`、`cobot_arm.py` 的轨迹与碰撞检查扩展；几何无碰撞不等于接触稳定。 |

具身 agent 负责组织行为，VLA 提供学习型动作策略，两者可以结合。当前 ER 还包含几何规划和解析控制，不能整体等同于 VLA。

## ESim 与世界：预测、构建与生成数据

| 论文 | 为什么保留 | 对应 Steward |
|---|---|---|
| **[V-JEPA 2: Self-Supervised Video Models Enable Understanding, Prediction and Planning](https://arxiv.org/abs/2506.09985)**（2025） | 其中的 V-JEPA 2-AC 用机器人数据学习动作条件潜在模型，用于目标导向规划。 | 为 ESim 候选动作评估提供代表性学习路线；潜在误差不能直接当作碰撞概率。当前 ESim 主要是几何与概率检查，尚非完整物理 rollout。 |
| **[RoboGen: Towards Unleashing Infinite Data for Automated Robot Learning via Generative Simulation](https://arxiv.org/abs/2311.01455)**（2023） | 用基础模型提出任务、生成场景、分解子任务并组织学习监督。 | 对应 WH 的世界与任务构建；需检查资产有效性和任务可解性。 |
| **[RoboTwin: Dual-Arm Robot Benchmark with Generative Digital Twins](https://arxiv.org/abs/2504.13059)**（2025） | 用生成式数字孪生与代码生成构建双臂示范和评测，在 COBOT Magic 平台验证。 | 与 Steward 的 cobot-magic 本体直接相关，优先参考仿真、数据和任务流程；资产接入不代表策略已完成 Sim2Real。 |

## 运行与评测：发现失败，确认完成

| 论文 | 为什么保留 | 对应 Steward |
|---|---|---|
| **[DoReMi: Grounding Language Model by Detecting and Recovering from Plan-Execution Misalignment](https://arxiv.org/abs/2307.00329)**（2023） | 用 LLM 生成执行约束，VLM 持续检测偏离并触发恢复。 | 对应 WH 扰动后的监控与重规划；视觉检测的延迟和漏报使其不能替代实时安全控制。 |
| **[Embodied Agent Interface: Benchmarking LLMs for Embodied Decision Making](https://arxiv.org/abs/2410.07166)**（2024） | 分别评测目标解释、子目标分解、动作排序与状态转移建模。 | 对应 EH 分项诊断，区分理解、规划与预测错误；不替代低层控制评测。 |
| **[BEHAVIOR-1K: A Human-Centered, Embodied AI Benchmark with 1,000 Everyday Activities and Realistic Simulation](https://arxiv.org/abs/2403.09227)**（2024） | 为长时家庭活动定义任务、对象状态和现实需求驱动的评测。 | 对应“准备晚餐”等任务与 Observer 的成功判据；不同仿真与输入条件下的成功率需先对齐再比较。 |

## 阅读顺序与验证重点

先读 **Towards Agentic Robots → RoboHarness → Code as Policies → RoboEXP**，建立与 Steward 最贴近的整体理解。其余按正在开发的模块选读，每次集中一到两篇。

优先验证三个问题：ES 的误差是否让动作预测失准；代码技能是否能跨场景完成真实目标；动作前预测与执行中监控结合，是否比单独使用任何一种更可靠。结果应由独立评测确认，区分程序运行成功与物理目标达成。
