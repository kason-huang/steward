# Steward 实现 GR00T 2 式 Agentic Control 的冲突与缺口

基于 Steward 当前实现（`b0af02e596`）和 NVIDIA 公布的架构。**第一阶段可以用现有 Ego Runtime（ER）技能验证运行中监督、接管与恢复。接入 WAM 是第二阶段，额外涉及动作审批、本体适配和观测时序。**

NVIDIA 白皮书 G.1 的 S2 监控默认执行器，必要时停止执行，调用 CaP 恢复，在核验后交还控制。G.2 的规则与快速 VLM checker 决定何时再次询问 S2，WAM 继续执行运动。本文以 G.1 为主要目标，单列 G.2 的视觉引导要求。[G.1 执行监督与恢复](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)、[G.2 视觉引导](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=103)

## 和现有机制的冲突

### 1. 执行中介入与 EH 工具回合

**GR00T 2 的做法**

G.1 的 S2 在执行期间读取观测和反馈，能修改 WAM 指令或发起停止。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

`skill_run` 默认等待。`wait=false` 可让程序继续运行，EH 模型在当前 `run_code` 返回后才重新推理。 [技能工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L417)

**如何处理**

让 job 独立于程序等待，并让监督事件能触发新的 EH 决策。PoC 可以让 EH 提交 job 后尽快返回，由调度器在收到事件时唤醒 EH。

### 2. EH 接管与 ER 局部恢复

**GR00T 2 的做法**

G.1 由 S2 判断何时停止 WAM 并调用 CaP 恢复，核验后再交回控制。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

ER 技能内部已经能换视角、回撤、重抓和重新规划。 [插螺丝技能](../../steward/src/steward/ego/skills.py#L1701)、[紧固恢复](../../steward/src/steward/ego/fasten.py#L407)

**如何处理**

ER 在限定预算内处理局部失败。预算耗尽、目标变化、证据矛盾等情况上交 EH。接管时让 EH 知道 ER 正在哪个阶段，避免两层同时恢复。

### 3. 停止返回与可交接状态

**GR00T 2 的做法**

G.1 提供 `stop_wam` 以便恢复技能接管。公开资料描述了接管流程，停止确认和缓冲动作的处理语义未披露。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

`stop()` 设置停止标志并下发底盘保持指令。部分失败路径会先发布 `failed`，再回撤。 [停止实现](../../steward/src/steward/ego/skills.py#L315)、[失败收尾](../../steward/src/steward/ego/skills.py#L404)

**如何处理**

分别确认停止已请求、旧执行器已停止发令并完成必要收尾、后继可以发令。用交接确认决定何时启动恢复，验证停止超时和回撤失败时保持控制权。

### 4. 客户端独占与执行器仲裁

**GR00T 2 的做法**

G.1 由一个 control worker 仲裁 WAM 与 CaP 的动作。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

`control_owner` 限制哪个客户端能启动技能，`SkillExecutor` 限制同一时间启动的技能。 [控制权](../../steward/src/steward/ego/runtime.py#L1944)、[技能启动](../../steward/src/steward/ego/skills.py#L298)

**如何处理**

接入第二种执行器时，在动作出口统一仲裁 WAM、ER 和人工操作。控制权切换后拒收旧执行器迟到的命令。

### 5. 固定计划收据与 WAM 在线动作

**GR00T 2 的做法**

WAM 随观测生成后续动作，G.1 允许执行中修改语言指令。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

收据批准的是基于 ES 预测出的具体技能计划，由 EH 和 ER 检查后执行。 [ESim](../../steward/src/steward/ego/esim.py)、[收据核验](../../steward/src/steward/ego/runtime.py#L2110)

**如何处理**

接入 WAM 时分别定义任务级放行和执行期间的动作约束。改变目标、手臂或工作空间时，按约束变化决定是否重新审批。

### 6. 世界真值与机器人自主监督

**GR00T 2 的做法**

G.1 在线监督以相机、机器人状态和工具反馈为依据。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

ER 有机器人自身观测。Observer 另用世界真值比较 ES，并可通过世界端告警或暂停仿真。 [Observer](../../steward/src/steward/observer/observer.py)、[世界侧告警](../../steward/src/steward/world/server.py#L496)

**如何处理**

监督与恢复只消费机器人自身可获得的证据。Observer 单独判分并统计漏报，仿真暂停单独记为实验干预。

## 使用现有 ER 技能也要补的能力

### 7. 任务级进度定义

**GR00T 2 的做法**

G.1 的 S2 根据任务阶段、成功标准和工具反馈判断执行是否停滞。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

ER 能检测航点或转向误差是否缩小。这个信号只说明运动进度。 [运动停滞检测](../../steward/src/steward/ego/skills.py#L497)

**如何处理**

为关键步骤定义可观测结果、允许的中间阶段和进展时限。例如换视角属于核验过程，装配关系暂时不变可以是预期行为。

### 8. 监督事件与 EH 唤醒

**GR00T 2 的做法**

G.2 在释放、快速 VLM 判完成或 45 秒没有 step-end 时再次询问 S2。 [白皮书 G.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=103)

**Steward 的现状**

反思插件在工具返回后运行，阶段回顾按程序次数触发。 [反思触发](../../steward/dsh/packages/dsh-ego-reflection/src/index.ts#L623)

**如何处理**

从 ER 暴露释放、掉件、验证失败、证据超时和恢复耗尽等事件。关联任务、步骤、job 与时间戳，定义去重和 EH 忙碌时的处理。优先用已有结构化证据触发。

### 9. 后置条件的判定与消费

**GR00T 2 的做法**

G.1 在恢复后再次核验。G.2 由 S2 根据最新观察决定推进、重做、重规划或结束。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)、[白皮书 G.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=103)

**Steward 的现状**

装配已能报告通过、失败或证据不足，反思主要识别工具错误和 job 失败。 [装配核验](../../steward/src/steward/ego/assembly_motion.py#L19)、[反思失败识别](../../steward/dsh/packages/dsh-ego-reflection/src/index.ts#L159)

**如何处理**

让调度器和 EH 消费后置条件。将动作已执行、零件在位、紧固确认分别表达。证据不足时保留待确认状态，按步骤策略重新观察或上报。

### 10. 部分完成后的恢复

**GR00T 2 的做法**

G.1 的 CaP 恢复针对中途的物理状态，例如重抓掉落零件或重新摆正部件。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

装配有 `releaseExecuted` 等字段。停下时可能还持物，也可能已放下但未紧固。 [装配执行](../../steward/src/steward/ego/assemble.py#L451)

**如何处理**

保留步骤阶段和已确认的动作。接管后重新观测现场，再决定继续下一阶段、撤回、换技能或交给操作员。

### 11. 恢复技能的适用条件和验收

**GR00T 2 的做法**

G.1 使用 ASPIRE 获得可复用的 CaP 恢复技能，并在恢复后核验。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 的现状**

EH 可以保存 TypeScript skill 或 recipe。能力库的 `verified` 主要依据多次程序无错误结束。 [能力库](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

**如何处理**

先为现有恢复技能标明适用故障、可观测前置条件、重试预算和物理成功判据，再由 EH 根据现场证据选择。

### 12. 监督效果的独立验证

**GR00T 2 的做法**

NVIDIA 对真机装配比较了单独运行策略和带 agent 的策略。 [官方实验](https://research.nvidia.com/labs/gear/gr00t-2/#agentic)

**Steward 的现状**

Steward 的 Observer 可进行独立仿真判分，适合控制任务和故障条件。 [Observer 实现](../../steward/src/steward/observer/observer.py#L39)

**如何处理**

先比较同条件下原版 ER 与带监督的 ER。接入 WAM 后再做有无监督的对照。记录任务成功率、发现延迟、误中断、交接时间、恢复成功率和未知结果误判率。

## WAM 与视觉引导的新增缺口

### 13. 本体与动作适配

**GR00T 2 的做法**

GR00T 2 根据近期视频、指令和机器人状态预测动作，按本体将输出映射到控制命令。 [NVIDIA 模型架构](https://research.nvidia.com/labs/gear/gr00t-2/#architecture)

**Steward 的现状**

Steward 的移动厨房机器人与双臂 Cobot 有不同的相机、运动学和控制接口，当前操作由 ER 显式技能执行。 [Steward 本体说明](../../steward/src/steward/world/chat.py#L36)

**如何处理**

逐本体确认策略支持的相机布局、编码器字段、关节顺序、动作坐标、夹爪和频率。用独立任务验证策略在该本体上的操作能力。

### 14. 策略观测与 ER 状态同步

**GR00T 2 的做法**

WAM 按近期视频和本体状态生成动作，再用新观测继续预测。 [NVIDIA 模型架构](https://research.nvidia.com/labs/gear/gr00t-2/#architecture)

**Steward 的现状**

EH 主要读 ES 与按需图像，ER 按仿真时钟更新感知。WAM 执行后的实际持物和装配状态仍需供 ER 恢复使用。 [ER 感知循环](../../steward/src/steward/ego/runtime.py#L779)、[相机工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L91)

**如何处理**

为策略提供时间对齐的图像和本体状态。处理仿真暂停、推理迟到、episode 重置。交回 ER 前重新确认持物、对象位置及装配基准。

### 15. ES 对象与像素引导

**GR00T 2 的做法**

G.2 通过策略所见相机视图上的抓取、释放像素点及手臂和语言指令来引导 WAM。 [白皮书 G.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=103)

**Steward 的现状**

Steward 的技能参数主要使用 ES 对象和几何目标，现有相机工具提供观测与标定。

**如何处理**

将对象、手臂和像素引导绑定到 WAM 实际使用的帧。相机或目标变化后重取点，最终朝向与中间动作继续用任务约束表达。

## PoC 顺序与验收

第一批先验证 #3 与 #7–#10。选现有装配技能，从“放置后出现偏差或证据不足”切入，贯通机器人侧观测、异常触发、ER 自治或上交 EH、停稳确认、按现场状态恢复和结果复核。至少覆盖正常推进、局部恢复、需要 EH 接管和证据不足四条路径。通过条件是旧执行器交出控制权后后继才可动作，并且证据未知时任务保留待确认状态。

第二批接入 WAM，验证动作约束、本体适配以及 WAM 与 ER 的双向交接。再按 #12 比较同一任务中的成功率，分别估计监督闭环与学习策略带来的收益。

这是基于源码的设计分析。优先级为工程判断，停止时延、交接可靠性和策略适配仍需运行验证。
