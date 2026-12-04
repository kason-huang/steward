# Ego Harness 真机接入与任务信息设计

基于 `mac-dev-hqk-01` 工作树的静态代码检查，2026-11-19。

真机接入的主要改动集中在 `steward/src/steward/ego/` 和任务提交入口。保留 Ego API 的接口语义，就能复用现有 Ego Harness 插件。独立运行真机时，StewardHost 和 World Harness 都可以保持原样。需要用现有 Console 同时管理仿真和真机时，主要改动落在 StewardHost 的机器人目标路由、状态展示和生命周期管理。

## 真机接入的代码落点

当前链路是 `Ego Harness → Ego API → Ego Runtime → RobotLink → 仿真 Robot Port`。Ego Harness 负责理解任务和调用工具，Ego Runtime 负责感知、状态估计、预测和执行。真机接入可以在 `RobotLink` 这一层提供真机实现，或让硬件服务实现兼容的 Robot Port。沿用 Ego API 时，Ego profile 通过 `steward-ego-runtime.config.endpoint` 选择对应的 Runtime。 [Ego profile](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml#L1) · [Ego Runtime 入口](../../steward/src/steward/cli.py#L186) · [RobotLink](../../steward/src/steward/ego/runtime.py#L171)

| 改动 | 主要落点 |
| --- | --- |
| 传感器和动作接口 | 在 `ego/` 接入实际的 RGB-D、里程计、关节反馈和动作驱动。调整感知与控制循环的时钟来源。当前 `RobotLink` 依赖 `/clock/wait`、`/clock/renew` 和 `/clock/release`，因此只更换 `--robot-url` 的前提是新端点实现了 Runtime 所依赖的接口。 [时钟接口](../../steward/src/steward/ego/runtime.py#L228) · [感知循环](../../steward/src/steward/ego/runtime.py#L779) |
| 本体和技能 | 在 `bodies.py` 及对应本体实现中校准机器人模型、相机和运动参数。按真机反馈核对 `skills.py` 的控制节拍、到位判定和停止语义。 [本体配置](../../steward/src/steward/ego/bodies.py#L18) · [技能执行](../../steward/src/steward/ego/skills.py#L1) |

## 任务信息放在哪里

- **模型需要知道的信息**，例如工位说明、物料清单、操作顺序和验收要求，由真机任务入口组装成首轮任务消息，沿用 DSH Session 记录。当前 Console 已经按这条路径把 `ROBOT_BRIEF`、能力清单和任务正文送给 Ego Harness。 [独立 Ego 入口](../../steward/scripts/run-ego.sh#L1) · [首轮任务输入](../../steward/src/steward/world/chat.py#L524)
- **程序需要管理的信息**，例如任务 ID、输入参数、重试和恢复状态，在任务提交入口按需定义结构化记录。速度、工作区等需要强制执行的限制由 Ego Runtime 或本体控制器校验。当前仿真派发直接读取 `scenario["task"]` 文本。 [场景任务派发](../../steward/src/steward/world/server.py#L299)
- **进度和验收证据**有各自的来源。运行过程可以复用 `/ego/plan`。当前仿真 Scenario 的 `goal` 由 Host 对照 World State 评分，真机验收则需要机器人观测、外部测量或人工确认。 [计划状态](../../steward/src/steward/ego/runtime.py#L1904) · [仿真目标评分](../../steward/src/steward/world/server.py#L234)

## 对 StewardHost 和 World Harness 的影响

**独立运行真机。** 单独启动真机侧 Ego Runtime，通过独立入口提交任务并运行 `ego` profile。这条路径可以绕开 StewardHost、仿真 Episode 和 World Harness。 [独立启动入口](../../steward/src/steward/cli.py#L200) · [Ego 运行脚本](../../steward/scripts/run-ego.sh#L1)

**用同一个 Console 管理真机和仿真。** 当前 `HarnessChat` 只有一个 `robot` 目标和一个 Ego API 地址，Host 加载 Scenario 时会更新这个目标的名字和本体信息。Console 的机器人列表也来自 Scenario。需要给真机独立的目标、会话、状态和控制权。尤其要隔离 Episode reset，即使关闭自动派发，它仍会停止 `robot` 的当前回合并清理对话记录。仿真 reset 应只管理仿真机器人。 [Chat 目标配置](../../steward/src/steward/world/chat.py#L299) · [加载 Scenario](../../steward/src/steward/world/server.py#L161) · [Episode reset](../../steward/src/steward/world/server.py#L387) · [Console 状态](../../steward/src/steward/world/console.py#L33)

**让 World Harness 定义或派发真机任务。** 这才需要扩展 World Harness 的工具。目前 `scenario_save` 保存仿真场景及其任务，`episode_control` 加载或重置仿真。如果需要由 World Harness 操作真机任务，可以给它独立的任务提交接口，明确目标机器人和任务参数。 [World Harness 工具](../../steward/dsh/packages/dsh-tool-world/src/index.ts#L171)

## 首版 PoC 范围

先用**真机适配和独立任务入口**跑通一个带任务上下文的任务，沿用现有 Ego API、`ego` profile 和会话记录。验收时看任务信息是否实际进入会话、技能是否根据真机反馈执行、任务结果是否有可核对的证据。统一 Console 和 World Harness 派发分别由操作台需求和任务来源决定。
