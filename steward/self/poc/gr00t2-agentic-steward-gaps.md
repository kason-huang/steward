# Steward 与 GR00T 2 的配合方式、差异及改进建议

本文比较 GR00T 2 的高层决策与机器人执行如何配合，以及 Steward 要实现类似能力还缺什么。分析依据是 Steward 源码版本 `b0af02e596`、[GR00T 2 项目页](https://research.nvidia.com/labs/gear/gr00t-2/)和[技术白皮书](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf)。源码问题按该版本记录，是否已经修复需另行核对。

文中几个名称的含义：

- **S2**：理解目标、安排步骤、检查结果的高层推理模型。
- **WAM**：GR00T 2 的动作模型，根据观测和指令联合预测未来画面与机器人动作。
- **CaP**：用代码调用机器人能力来执行操作。
- **EH（Ego Harness）**：Steward 中模型写程序、调用工具并接收结果的系统。
- **ER（Ego Runtime）**：Steward 中负责感知、规划和执行机器人技能的服务。
- **执行收据**：`ego_predict` 返回的预测结果和执行凭据，`skill_run` 据此执行。
- **动作块（chunk）**：模型一次预测的一小段连续动作。

建议分两阶段做：先使用现有 ER 技能，让 S2 能在执行中发现问题、停稳机器人、恢复并检查结果；再接入 WAM，处理模型适配、控制交接和连续动作。下文先说明两边分别怎么做，再列出 15 项具体差异。

## S2 与下层执行：GR00T 2 和 Steward 分别怎么做

这里把 Steward 中负责理解任务、编写程序的模型称为 S2，便于与 GR00T 2 对照。

### GR00T 2：S2 可以边看执行边介入，也可以分步骤调用下层

GR00T 2 有两种主要配合方式：

- **让 WAM 连续干，S2 在旁边检查。** WAM 根据相机画面和指令持续生成动作。S2 在执行期间按需查看画面和机器人状态；发现零件掉落、动作卡住等问题时，可以停止 WAM，调用 CaP 技能恢复现场，确认后再让 WAM 继续。这是实机装配中的 Assist 方式。
- **S2 用程序组织步骤，让 CaP 和 WAM 各做一部分。** 例如插网线时，CaP 负责定位、抓取和移到接口附近，WAM 负责精密插入；S2 检查结果，再决定处理下一根还是恢复重试。这是 Augment 方式。

因此，GR00T 2 既能让下层连续执行并由 S2 监督，也能按步骤调用下层。公开资料没有明确说 S2 必须先生成一个完整任务列表；下一步会根据实际结果调整。[白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

### Steward：S2 写一段程序，程序执行和检查，返回后 S2 再判断

Steward 默认 Ego Harness 的做法是：

1. **S2 写程序。** 收到任务后，模型生成一段 `run_code`，可以一次安排多个步骤，例如循环抓取、检查并摆放一组物体。
2. **程序调用 ER 技能并检查反馈。** 每个动作先预测，再执行，检查结果后继续。程序里已有逻辑能处理的情况，如换备选位置、跳过已完成对象或有限重试，就直接在程序里处理；ER 技能自身也能做局部恢复。
3. **程序返回后，S2 再判断。** 程序结束或遇到需要重新判断的问题时，结果交回模型。模型结合失败信息和反思提示，决定下一段程序怎么写。

**长程序运行期间，S2 不会同时在旁边持续查看画面并主动介入。** 这段时间的检查依靠程序和 ER 技能；即使工具失败触发反思，模型也要等程序返回后才能据此重新决策。系统提示词明确要求把能连续处理的工作写进同一程序，只在需要模型判断时返回。[程序执行要求](../../steward/src/steward/world/chat.py#L129)、[反思返回时机](../../steward/dsh/packages/dsh-ego-reflection/src/index.ts#L33)

Steward 虽然有 `plan.steps`，但它用于发布步骤和进度，Runtime 不会自动按这个列表调度执行。默认执行仍由模型写出的程序推进。当前这条路径调用的是 ER 技能，还没有接入供 S2 选择调用的 WAM。[计划记录](../../steward/src/steward/ego/runtime.py#L1904)、[执行配置](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml#L33)

### 主要差异

| 问题 | GR00T 2 | Steward 默认 Ego Harness |
|---|---|---|
| 下层由谁执行？ | WAM，也可配合 CaP 技能 | 模型写的程序调用 ER 技能 |
| S2 什么时候看反馈？ | Assist 中可在 WAM 执行期间检查；分步调用时也会检查结果 | 当前程序返回后，模型再看结果 |
| 长动作运行时谁检查？ | Assist 中 S2 可检查并停止 WAM，下层策略也持续使用观测 | 程序和 ER 技能检查，S2 不同时运行 |
| 出问题后怎么改？ | S2 可停止 WAM、调用恢复技能，再交回 WAM | 程序或 ER 先处理已有逻辑覆盖的问题；需要模型判断时返回，由 S2 改写后续程序 |

Steward 已具备“安排步骤、执行、看结果再调整”的配合方式。要接近 GR00T 2 的 Assist，还需要让 S2 在长程序或技能运行时获得反馈、及时介入，并在停止后恢复执行。具体缺口见下文 #1、#3 和 #8。

## 现有执行方式需要调整的地方

### 1. 让 S2 在执行途中检查和介入

**GR00T 2 怎么做**

在 WAM 执行期间，S2 可以按需看相机画面和机器人状态，修改指令，或调用 `stop_wam` 停止执行。同一次任务中，会话上下文一直保留。 [白皮书 Figure 6](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=10) [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 现在怎样**

`skill_run` 默认等技能结束才返回。即使设成 `wait=false`，模型仍要等当前 `run_code` 返回后才能再判断。后台任务工具 `tool-jobs` 也已禁用。

此外，每条聊天消息都会启动一个独立的 `dsh` 进程。开始时申请控制权会先停止当前技能，回合结束时释放控制权并清空程序内存。回合执行中收到新消息会返回 `409`，因此不能靠再发一条消息来监督当前任务。 [技能工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L417) [PTC 与禁用项](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml#L45) [回合控制权与 409](../../steward/src/steward/world/chat.py#L318) [抢占即停机](../../steward/src/steward/ego/runtime.py#L1944)

**建议怎么改**

先在同一个长回合里增加事件等待工具，例如 `skill_watch`：技能继续运行，程序等待进度或异常事件；事件发生后，工具返回，程序及时结束，让模型判断下一步。

如果还要支持跨回合继续任务或执行中接收新指令，需要让同一个控制者再次申请控制权时不触发停机，或让会话进程长期运行。任务进度也要保存到文件或数据库，不能只放在程序内存里。

### 2. 分清哪些失败由技能自己处理，哪些交给 S2

**GR00T 2 怎么做**

正常操作可以由 CaP 做定位和搬运，再让 WAM 做精密接触。出问题时，S2 停止当前执行、组织恢复，确认后再继续。

恢复也有能力限制：仿真失败中有 38%–39% 是 CaP 恢复动作精度不够；实机也出现过介入太晚、装错后无法拆回，以及零件掉出桌面无法恢复。 [白皮书 G.1 失败分析](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=100)

**Steward 现在怎样**

ER 的复合技能已经能换视角、回撤、重抓和重新规划。外层模型也会重试，因此可能出现技能内部已经反复尝试，模型返回后又重复同一套尝试。 [插螺丝技能](../../steward/src/steward/ego/skills.py#L1701) [紧固恢复](../../steward/src/steward/ego/fasten.py#L407)

**建议怎么改**

让 ER 在限定次数或时间内处理小范围调整，并报告当前阶段和已经尝试过的方法。次数用完、目标改变、认不清物体或观测互相矛盾时，交给 S2 判断。

插入、紧固等难以撤销的动作前，先确认零件和孔位。接入 WAM 后，可以让它承担需要精细接触的恢复；零件掉出工作区等无法恢复的情况，用 `report_problem` 结束并说明原因。

### 3. 停止后要拿稳物体，并确认旧动作不会继续执行

**GR00T 2 怎么做**

`stop_wam` 用来停止 WAM，方便恢复技能接管。另有 Real-Time Chunking（RTC），用于让前后预测的动作块平滑接上。公开资料没有完整说明停止后如何确认停稳、如何清空已排队动作。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98) [白皮书 J.2.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=122)

**Steward 现在怎样**

厨房机器人的 `stop()` 设置停止标志并保持底盘，但没有同时保持升降柱和机械臂姿态。有些失败路径先把任务标成 `failed`，之后才安全回撤。

双臂版本的 `CobotSkills.stop()` 会直接张开双爪；如果正在拿零件或插拧，中途停止就可能把物体松掉。 [底盘停止](../../steward/src/steward/ego/skills.py#L315) [失败回撤](../../steward/src/steward/ego/skills.py#L410) [Cobot 停机松爪](../../steward/src/steward/ego/cobot_skills.py#L125)

**建议怎么改**

把停止分成三种操作：`freeze_hold` 保持底盘、关节和夹爪当前状态，供 S2 接管；`safe_retract` 拿稳物体后安全回撤；`release_abort` 明确放弃持物。

新执行器发动作前，必须确认旧执行器已停稳，且排队中的动作已清空。“收到停止请求”不能当成“已经停止”。停止超时或回撤失败时，不切换执行器。

### 4. 统一控制入口，避免两套系统同时指挥机器人

**GR00T 2 怎么做**

WAM 和 CaP 的底层命令由同一个 control worker 协调，避免两者同时控制机器人。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 现在怎样**

`control_owner` 限制哪个客户端能启动技能，`SkillExecutor` 和 `CobotSkills` 各自也只允许一个运行中的任务。但这些限制还不能统一管理未来 ER、WAM 和人工操作之间的切换。

Cobot 还有两套未打通的实现：主路径把双臂当成单个平面工作臂使用，固定左臂、右臂不动；另一套 `CobotSkills` 支持选臂，却没有接入主路径的执行收据和装配状态。提示词要求双臂并行，与主路径能力不一致。 [控制权](../../steward/src/steward/ego/runtime.py#L1944) [单任务限制](../../steward/src/steward/ego/skills.py#L298) [Cobot 提示词](../../steward/src/steward/world/chat.py#L48) [单平面臂虚拟化](../../steward/src/steward/ego/cobot_arm.py#L40) [独立 Cobot 服务](../../steward/src/steward/ego/cobot_server.py#L33)

**建议怎么改**

先统一 Cobot 的两套实现，再让 ER、WAM 和人工操作通过同一个入口发动作。每次交接更新控制编号，拒绝旧编号的迟到命令和残留动作块。

第一阶段可以规定整台机器人同时只由一个执行器控制。控制接口预留底盘、躯干、左臂和右臂的占用记录，方便后续支持一臂扶稳、另一臂插拧。

### 5. 让安全检查适应 WAM 边观察边生成动作的方式

**GR00T 2 怎么做**

WAM 根据最新观测持续生成动作。S2 可以在执行中修改语言指令，也可以通过程序分步调用 `wam_act`。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 现在怎样**

Steward 的动作先经过两次检查：Harness 检查 `skill_run` 是否有有效收据、风险是否超限，ER 在执行前再检查一次。`/estop` 可以直接急停，不必等待模型。

当前还有两个问题：收据被使用后，`used` 标记没有正确写回，可能被重复执行；给模型看的预测结果漏掉了 `warnings`，例如对称孔位的朝向歧义。 [Harness 安全门禁与急停](../../steward/dsh/packages/dsh-robot-safety/src/index.ts#L52) [收据浅拷贝](../../steward/src/steward/ego/runtime.py#L1789) [收据核验](../../steward/src/steward/ego/runtime.py#L2110) [警告裁剪](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L30)

**建议怎么改**

先修复收据重复使用和警告丢失。接入 WAM 后，不能只批准一条预先算好的轨迹，还要规定这次任务允许使用哪只臂、在哪个区域运动、力和速度上限，以及最长执行时间。

目标、手臂或工作区域变化时，两层安全检查都要重新确认。`/estop` 也必须能立即切断 WAM 的动作输出。

### 6. 让仿真真正出现需要监督和恢复的失败

**GR00T 2 怎么做**

S2 根据相机、机器人状态和工具反馈判断现场。仿真装配则用不同精度的碰撞模型分别处理抓取和精密配合，并加入到位连接机制，以复现接触失败和恢复。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98) [白皮书 J.1.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=119)

**Steward 现在怎样**

ER 已与仿真器内部的真实状态隔离，Observer 独立评估结果。但默认抓取使用理想吸附：物体进入 `capture_radius` 后刚性固定在夹爪上，并屏蔽夹持接触。未配置环境变量时，紧固模式也默认关闭。

这样不容易自然出现夹爪内打滑、接头转偏和对孔卡住，监督系统可能没有机会暴露问题。 [Observer](../../steward/src/steward/observer/observer.py) [世界侧告警](../../steward/src/steward/world/server.py#L496) [理想抓取吸附](../../steward/src/steward/world/sim.py#L168) [紧固默认开关](../../steward/src/steward/scene/fasteners.py#L53)

**建议怎么改**

机器人决策继续只使用自身传感器和状态；Observer 可以读取仿真真实状态来独立评分，统计误报成功和漏掉的失败。实验中人为暂停仿真要单独记录。

第一阶段主动加入抓偏、松手、遮挡或物体在手中转偏等故障，并显式开启紧固模式。第二阶段评估 WAM 接触能力前，再补充真实的抓取和插配碰撞行为。

## 使用现有 ER 技能也要补的能力

### 7. 把任务步骤和成功条件单独写清楚

**GR00T 2 怎么做**

S2 分别读取系统规则 `AGENTS.md`、技能说明 `SKILL.md`，以及当前任务的 `task.md`。任务文件说明阶段、成功条件和已知失败，供 S2 判断有没有进展。 [白皮书 Figure 6](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=10) [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 现在怎样**

ER 能检测底盘移动或转向是否卡住，但没有统一的任务进度判断。任务顺序、孔位朝向和异常处理要求集中在 `chat.py` 的全局长提示词中，缺少独立的任务说明。 [运动停滞检测](../../steward/src/steward/ego/skills.py#L497) [全局硬编码提示词](../../steward/src/steward/world/chat.py#L61)

**建议怎么改**

把每个任务的步骤、完成条件、单步时间限制和失败处理写成独立文件。说明哪些动作前必须检查，以及哪些观察过程不算停滞，例如换视角核验时装配关系本来就不会变化。

这样 S2 和调度程序才能区分“正在正常检查”“确实卡住”和“任务已完成”。

### 8. 在关键事件发生时叫 S2 检查

**GR00T 2 怎么做**

G.2 的视觉引导在夹爪释放、视觉模型判断步骤完成，或 45 秒没有步骤结束信号时调用 S2。

YAM 长任务的 435 次触发中，418 次来自不需要模型推理的夹爪事件，延迟约 1.5 秒。持续调用快速视觉模型确认完成，中位延迟为 3.9–6.7 秒，占总推理成本的 26%–36%，所以仅用于关抽屉等没有释放动作的步骤。 [白皮书 G.2 触发与成本分析](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=106)

**Steward 现在怎样**

反思在工具返回后触发，阶段回顾按已执行的程序数量触发，并不直接对应机器人发生了什么。当前配置把各阶段推理强度都设成 `low`，以复用 DeepSeek 提示词缓存。 [反思触发](../../steward/dsh/packages/dsh-ego-reflection/src/index.ts#L623) [前缀缓存配置](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml#L20)

**建议怎么改**

优先监听夹爪释放、持物丢失、行程异常、阶段超时和局部重试耗尽等信号。这些信号可以直接由机器人状态判断，无需每次都调用视觉模型。没有合适信号的步骤，再用低频视觉检查。

事件要说明所属任务、步骤、技能任务编号、状态版本和传感器时间，让 S2 知道是在何时、哪个步骤出了问题。消息格式保持稳定，便于复用提示词缓存。

### 9. 区分“动作执行完了”和“事情真的做成了”

**GR00T 2 怎么做**

插入任务既检查插的是不是正确槽位，也检查网口灯或充电器字母灯等功能信号。但视觉判断仍会错：实机装配的 8 次失败中，有 3 次是螺丝只拧了一半，WAM 和 S2 都误判完成。 [白皮书 G.1 插入验证与失败分析](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=101)

**Steward 现在怎样**

装配和紧固技能已经能返回几何、螺丝下沉等证据，区分通过、失败和无法确认。但通用反思主要识别报错或 `failed`；如果任务状态是 `succeeded`、实际结果却无法确认，不会自动阻止后续步骤。 [装配核验](../../steward/src/steward/ego/assembly_motion.py#L19) [反思失败识别](../../steward/dsh/packages/dsh-ego-reflection/src/index.ts#L159)

**建议怎么改**

分别记录动作是否执行结束，以及物理结果是否成立。例如机械臂按轨迹走完，不代表零件装对；夹爪松开，也不代表零件放稳。

建议用 `executionState` 表示执行状态，用 `effectState` 表示结果：`met` 已确认、`violated` 不符合、`unobserved` 无法确认。无法确认时必须补观察或上报，不能按成功继续。紧固结果应结合行程、下沉量和多视角证据。

### 10. 恢复前先确认物体现在在哪里、哪些步骤还有效

**GR00T 2 怎么做**

恢复针对中断时的真实现场：重抓掉落零件、扶正倾倒物体，或在插头夹歪时提前停止重试。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98)

**Steward 现在怎样**

装配记录了夹爪是否已释放等信息。但物体掉落距离超过关联阈值后，旧对象记录可能还留在半空，真实零件却被识别成一个新 ID。系统可能因此继续操作不存在的旧对象。

此外，发现装配基准移动后，`_validate_placement` 只记警告，再把基准标回 `frozen`，后续步骤可能沿用已经失效的位置。 [装配执行](../../steward/src/steward/ego/assemble.py#L451) [重定位阈值](../../steward/src/steward/ego/runtime.py#L2035) [基准冻结处理](../../steward/src/steward/ego/runtime.py#L2092)

**建议怎么改**

停稳后先重新观察：夹爪里是什么，原目标还在不在，掉落物是否变成了新 ID。必要时用 `ego_candidates` 找回并关联目标，用 `ego_forget` 删除过时记录。

装配基准移动后，原定位必须失效并重新测量。核对完成后，再决定从原步骤继续、退回重做，还是请操作员处理。

### 11. 只有确认恢复成功，才能把技能记为可靠

**GR00T 2 怎么做**

通过 ASPIRE 在仿真中开发、验证恢复技能，再迁移到真机。每次干预后还要独立检查效果。 [白皮书 G.1](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=98) [白皮书 J.2.4](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=123)

**Steward 现在怎样**

EH 能保存 TypeScript 技能或操作配方。但能力库按外层 `run_code` 是否报错累计成功次数，并自动标为 `verified`。如果程序正常返回“结果待确认”，也可能被记成成功。 [能力库](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts)

**建议怎么改**

保存恢复技能时，要写清它处理什么故障、适用于什么机器人和末端工具、开始前需要哪些证据、最多重试多少次，以及怎样确认成功。

只有技能确实被调用、且物理结果已确认时，才累计有效成功。验证记录还要注明机器人配置和仿真的接触设置，避免把简单仿真中的成功直接当成真机可靠性。

### 12. 用真实时间测试，避免仿真暂停掩盖问题

**GR00T 2 怎么做**

官方比较有无 Agent 的成功率，也单独统计模型延迟和机器人等待时间。G.2 中机器人静止等待占比为 32%–38%。白皮书还指出，仿真若暂停等待推理，就不能反映机器人运动时推理延迟带来的影响。 [白皮书 G.2 延迟统计](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=107) [白皮书 J.2.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=123)

**Steward 现在怎样**

在 `freeze_idle=True` 时，只有技能持有推动仿真时钟的标记（`pulls=True` 的 hold），物理时间才会前进。机器人停止等待模型期间，世界会冻结，因此看不到本来可能发生的滑落、漂移，也低估了等待成本。

部分旧玩具场景的完成判断也有问题：把两个独立装配体当成一个整体判断，且没有检查螺丝是否真正紧固。 [锁步时钟](../../steward/src/steward/world/sim.py#L543) [Observer 实现](../../steward/src/steward/observer/observer.py#L39) [目标评估器](../../steward/src/steward/world/goals.py)

**建议怎么改**

先修正完成判断，让它能分别检查多个装配体及紧固连接。再做两组实验：`freeze_idle=True` 用来检查执行逻辑；`freeze_idle=False, speed=1.0` 用来观察真实推理和图像分割耗时的影响。

记录成功率、误报成功、无法确认、异常发现时间、误中断、停机交接时间、恢复成功率和机器人等待占比，才能判断 S2 监督是否真的有效。

## 接入 WAM 和图像画点还要补什么

### 13. 先让 WAM 的输入和动作适配 Steward 的机器人

**GR00T 2 怎么做**

GR00T 2 输入多相机近期视频和机器人状态，联合预测未来画面与动作。典型配置使用 `320×224` 图像、0.8 秒历史，在 30 Hz 下预测 48 步（1.6 秒），执行前 30 步后再更新。

动作通过对应机器人的输出头和底层控制器执行；G1 则由 50 Hz 的 SONIC 控制全身。 [官网模型架构](https://research.nvidia.com/labs/gear/gr00t-2/#model) [白皮书 Table 21](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=104)

**Steward 现在怎样**

移动厨房机器人和 Cobot Magic 的底盘、关节数、相机位置和控制频率不同。厨房机器人使用头部和宽角相机，Cobot 有桅杆头相机和左右腕部 RGB-D 相机。目前两者都由 ER 规划并执行技能。 [Steward 本体说明](../../steward/src/steward/world/chat.py#L41) [本体配置](../../steward/src/steward/ego/bodies.py#L94)

**建议怎么改**

优先在相机配置更接近的 Cobot 上试接 WAM，逐项对齐视野、图像裁剪、分辨率、关节顺序、坐标系、夹爪开度和动作频率。

先只测试一个操作，例如已经对准后的插孔或拧紧。确认 WAM 能根据新观测稳定执行，再交给 S2 组织完整任务。

### 14. 把 WAM 的快速读写与慢速感知分开

**GR00T 2 怎么做**

机器人反馈分成两路：30 Hz 连续送给 WAM，用来生成动作；S2 则按需调用工具取画面和状态。RTC 让新预测的动作接上已执行的动作，减少不连续。 [白皮书 Figure 6](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=10) [白皮书 J.2.2](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=122)

**Steward 现在怎样**

当前感知循环和外部 API 通过 `_input_lock` 等机制串行处理。如果 WAM 的高频观测和动作也走这里，慢图像分割或 S2 查询就可能让控制等待。

接入 WAM 后，还需要把它造成的持物和零件位置变化更新到 ER，否则 ER 接管时可能继续使用旧状态。 [ER 感知与请求锁](../../steward/src/steward/ego/runtime.py#L779) [相机工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts#L91)

**建议怎么改**

为 WAM 单独提供连续图像、机器人状态和动作发送通道，避开慢分割和 S2 查询使用的锁。观测要按时间对齐，动作队列要支持 RTC 衔接。

仿真暂停、推理超时或任务重置后，要识别并丢弃旧观测和旧动作，例如检查 `sensorEpoch`。WAM 交回 ER 前，重新观察并确认持物、对象身份和装配基准。

### 15. 图像上画点需要专门训练，也有表达限制

**GR00T 2 怎么做**

G.2 给当前画面加抓取圆点和释放加号，并附单步指令；左臂用品红色，右臂用青色。模型经过 20k 步的点条件训练，直接给原始预训练模型画点没有效果。[G.2 视觉引导](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=102)

已持物时，抓取点沿用上次抓取位置的投影。每步只支持单臂，不支持双臂协同；双臂交接是实机主要失败来源。点也不能表达最终朝向、倒水或擦拭路径，这些仍需语言说明。 [白皮书 G.2 训练、规则与局限](https://research.nvidia.com/labs/gear/gr00t-2/assets/gr00t2_whitepaper.pdf#page=103)

**Steward 现在怎样**

Steward 主要用对象 ID 和三维位置指定操作。头相机原图是 `2560×1920`，尚未实现把三维目标转换到 WAM 输入图像的像素位置，也没有记录抓取和释放标记的当前状态。 [高分帧打包](../../steward/src/steward/world/sim.py#L56)

**建议怎么改**

先取得经过点条件训练的模型，再实现画点。根据拍照时的相机标定，以及裁剪、缩放方式，计算正确像素位置；相机或底盘移动后重新取点。

分别处理空手和已持物状态。双臂交接或对朝向要求严格的操作，应明确安排步骤和约束，不能只靠两个点表达。

## 建议先做什么，怎样算通过

### 第 0 步：先修正会影响判断和接管的问题

- 收据使用后正确标记，避免重复执行；把预测警告完整交给模型。
- 结果无法确认时，不把能力库中的技能记为成功或升级为 `verified`。
- 修正停止时松爪、不保持机械臂姿态的问题，提供拿稳物体并停住的 `freeze_hold`。
- 修正多个装配体和螺丝紧固的完成判断。

### 第一阶段：用现有 ER 技能验证 S2 监督和恢复

重点验证 #1、#3 和 #7–#10。在同一个长回合里执行任务：机器人报告进度或异常，ER 在限定次数内尝试恢复；处理不了时，让程序返回给 S2。S2 停稳机器人，重新确认现场，选择恢复动作，最后检查实际结果。

实验覆盖五种情况：正常完成、ER 自己恢复、S2 接管恢复、结果无法确认，以及无法恢复而上报。分别在仿真等待时暂停和真实时间继续流逝两种设置下运行。

通过条件：

- 旧执行器确认停稳前，新执行器绝不发动作。
- 中途停止不会误松夹爪、丢掉物体。
- 结果无法确认时，保留待确认状态，不按成功继续。

### 第二阶段：接入 WAM 完成精密操作

重点验证 #4–#6 和 #13–#15。先统一 Cobot 的控制入口，为 WAM 建立独立的高频观测和动作通道，并补齐接触仿真、安全限制和急停。

优先尝试一个明确分工：ER 定位、抓取并移到接口附近，`wam_act` 完成精密插入或拧紧。验证单个步骤可靠后，再扩展到长任务。

按 #12 分别比较加入 S2 监督、再加入 WAM 后的成功率、恢复率和机器人等待时间，区分收益来自哪里。

上述改进顺序是工程建议。停止和交接是否可靠、实时运行下延迟影响多大，以及 WAM 能否适配当前机器人，都需要运行实验确认。
