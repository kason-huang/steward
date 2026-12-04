# Design

## Context

Console 的 `HarnessChat` 每轮按 profile 和临时 patch 启动 DSH，续聊传入同一 Session ID。当前 Ego profile 使用 PTC，已能按本体和只读权限注册工具，并通过 `steward_tool_catalog` 在 Console 核对实际作用域。Harness 回合结束时会释放控制权，RAB 动作批次则要求有活动任务、独占控制权和匹配的观测身份。 [会话启动](../../../src/steward/world/chat.py) · [目录上报](../../../dsh/packages/dsh-ego-runtime-client/src/session-tools.ts) · [RAB 执行约定](../add-rab-g1-action-stream/design.md)

`run_rab_g1_policy.py` 已用原版 InternVLA codec 跑过固定输出服务、三相机和 MuJoCo 动作。原验证未运行真实模型权重。木托盘补货的物理判据已经实现在世界侧 `StockTrayAssessment`，目前由 CLI 演示挂载。 [验证记录](../add-rab-g1-action-stream/validation.md) · [现有策略脚本](../../../scripts/run_rab_g1_policy.py) · [补货评估](../../../src/steward/world/stock_wooden_tray.py)

## Goals / Non-Goals

**Goals**

- 操作者从现有 Console 创建并核对 Policy Session，正式评测使用原始任务指令与选定策略配置。
- 学习策略独占执行完整任务，运行时继续使用 G1 观测、动作和保护机制。
- 任意两个兼容的策略可复用启动流程、初态和评分。

**Non-Goals**

- 混合模式会另行设计由 Ego 分配的子任务、分段控制交接和代码验证。
- 首次交付的适配范围是 MuJoCo 中的 G1。其他机器人、训练和真机验证分别按对应模型及控制契约接入。

## Decisions

### 1. 会话模式由 Steward 决定

使用 `code` 和 `policy` 两个会话模式。Console 创建机器人会话时提交模式及已配置的策略标识，后端在首次启动前核对本体、部署时序和策略配置。绑定记录随当前 Session 保存，并用于之后每一轮的 profile 和调用许可。已有 Session 或省略字段的旧客户端使用 `code`。切换模式复用已有的新会话入口，在旧任务停稳后创建新 Session。

Policy 使用专用的 Ego profile 组合，在现有 DSH PTC 中只加载 Policy 工具提供方所需的服务。选择 profile 影响系统提示、`tools:sdk` 和程序的实际绑定，适合将这三处保持一致。Console 只信任与当前 Session 及回合相符的上报，等待上报时显示当前模式与待确认状态。世界侧 Console 停止按钮走既有任务控制入口。

正式评测把操作员提交的原始任务文本与配置好的公开上下文绑定到任务。`policy_run` 从宿主取得任务和策略配置，无需模型重写指令或填入 checkpoint、URL 及动作。若同一 Policy Session 已有作业在运行，继续操作可以查阅 Console 状态或显式停止。新的运动任务在前一个作业终止并停稳后启动。

### 2. Policy Job 按任务持有控制权

```text
Console --> Ego Harness --> policy_run --> Ego Runtime Policy Job
                                                  |
                                                  v
                                         observe / infer / act
                                                  |
                                                  v
                                            G1 / MuJoCo
                                                  |
                                                  v
                                      World Host / StockTrayAssessment
                                                  |
                                             stop signal
                                                  |
                                                  v
                                             Policy Job
```

`policy_run` 在现有派发锁下验证 Session、任务、Ego 实例、Episode 与运动状态，并原子地将控制权从启动回合交给该任务的 Policy 作业，同步返回作业 ID。由这个作业持有独占控制，Harness 回合结束可以正常清理自己的控制权。这样模型工具、浏览器与推理请求各自的超时可以单独处理。

现有 `rab_observation()` 和 `_rab_actions()` 会拒绝正在运行的 S1 作业。首期将 Policy 作为 Ego Runtime 的任务级作业管理，在共享派发锁中与 S1 和外部 S0 直控互斥。每个 Policy 批次走既有 RAB 观测身份校验、边界检查和仿真节拍，控制方是已注册的 Policy 作业。控制交接与批次派发之间的所有权检查集中在 Runtime。

同一任务的开始请求按任务 ID 幂等，重复请求返回同一作业的状态。作业记录 Episode、任务和运动世代。停止时先使作业和运动令牌失效，并在安全边界停止当前批次，直到运行时确认停稳才开放下一次运动。推理可能在远端继续计算，结果回到 Runtime 时按同一身份重新核对。重置、保护、切换 Ego 实例和宿主关闭使用同一停止链路。恢复操作以显式新运行开始，可复查先前的中断报告。

### 3. 适配器拥有模型协议，Runtime 拥有执行协议

适配器把一帧 Ego 观测与已绑定的指令、上下文编码成模型请求，将模型结果解码为 G1 的物理单位动作批次。首个适配器复用 RobotAgentBench 原版 InternVLA HTTP codec，配套配置显式记录 checkpoint、归一化统计、接口版本、相机和执行块设置。Runtime 验证观测身份及 22 维动作协议，按 20 Hz 执行。帧数按配置和剩余预算裁切，报告保留实际执行帧数。 `--freeze-idle` 让仿真在批次间等待推理。 [上游接口与模型说明](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/src/robotagentbench/model_examples/internvla/README.md)

策略配置由操作者选择，模型进程负责推理，Steward 继续负责动作接受和调度。更换兼容 checkpoint 走配置。更换兼容输出的策略实现时，新增适配器负责该模型的编码和解码。固定输出的测试适配器与真实 InternVLA 使用同一个运行入口。首期在启用 Policy 前核对观测通道、时序和动作格式。

### 4. 评分与停止由可信任务端管理

World Host 在 Policy 启动前关联本 Episode 的 `StockTrayAssessment`，沿用其步骤监听或等价的物理采样机制。它用抓取、离架持有和最终托盘支撑判定完成，向 Runtime 发送终止信号；模型输入只包括公开指令、上下文和机器人观测。终止后在世界侧生成最终物理报告。执行成功、预算耗尽、人工取消、运动保护和模型或接口故障分别写入报告。

运行身份和配置在首个批次前写入当前 run 目录。逐批记录观测身份、推理耗时、模型输出帧数、执行帧数与拒绝原因。终态同时记录世界物理进度和停止原因，便于区分策略表现和基础设施故障。报告的初态字段至少包含场景版本、本体、种子、Episode 与关键运行配置，便于之后做同初态对照。默认仅保存复查所需的元数据和结果证据。

## Risks / Trade-offs

- RAB 动作批次基于即时观测。推理迟到、重置和取消通过 Episode、步号及运动世代校验处理。传输结果不确定时记录中断，避免重复下发动作。
- 模型和 MuJoCo 的相机、接触及状态分布可能不同。先用固定输出确认接口，再以真实权重运行完整评估，分别报告接口通过、任务完成与部分进度。
- 模型推理时长和仿真进度分别受限。运行配置同时设定单次推理超时、累计动作帧数和总墙钟预算，报告区分两种时间口径。
- 仿真重置后可能迟到旧的目录上报或动作结果。Session、回合、任务与 Episode 身份分别用于目录、启动和执行校验。

## Migration Plan

先在独立 G1 仿真实例启用 Policy 配置，运行固定输出和故障用例，再配置真实权重验证木托盘补货。现有入口省略模式时进入代码策略。若需要撤下 Policy，先终止并等待正在运行的作业停稳，再停用该模式的配置；保留运行报告供复查。

## Open Questions

首轮实测确定合适的动作执行块长度、推理上限和总预算，并记录采用值。实际权重的镜头与动作兼容性以及任务是否成功，以 GPU 环境的验收结果为准。
