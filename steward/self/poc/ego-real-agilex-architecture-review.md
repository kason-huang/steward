# Steward 真机接入评审与推荐部署

2026-11-24。评审对象为 `agilex:/home/agilex/steward` 的 `master` 顶端提交 `e9afc5fad9`，即该工作树中 `git log` 列出的第一条。分析依据为提交源码、测试用例和 `self` 的既有设计笔记。本次为静态评审，未运行测试或连接机器人设备。 [提交](https://github.com/hosea1008/steward/commit/e9afc5fad9c60b4a16de34c25420b57b5120948d)

**结论。** 独立固定工位 PoC 的拆分合理。长期保留仿真和真机各自的 Ego Runtime，让两边共享 Harness 所需的观测、作业和结果语义，并让每台真机在设备侧统一管理执行权。目前提交验证的目标是 fake 链路，接入 WAM、导航和真实硬件仍需现场证据。

## 提交评审

独立的 `ego-real` profile、会话目录和任务入口让操作员原话进入 DSH 会话，且工位可以脱离 StewardHost、World Harness 和仿真 Episode 单独运行。这符合首版 PoC 的任务范围。现有仿真 `RobotLink` 依赖仿真时钟协议，固定工位另设 Runtime 可以让感知和执行按真实时间演进。 [真机 PoC 设计](ego-harness-real-robot.md#首版-poc-范围) · [工位接入说明](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/src/steward/ego/real/README.md#L3-L12)

工位操作准入绑定当前租约、观测帧和操作版本，启动时重新校验，同一凭据重试可以取回原作业。异步 `skill_run` 让模型可以在作业执行中看图、查状态和请求停止。停机撤销执行代次，发送端会拒绝旧策略迟到的动作。fake 用例覆盖了重复启动、租约到期、停机后迟到的动作和设备保持失败。另一个端到端用例用脚本驱动的模型替身检查任务原文、图像附件、工具调用和作业状态。 [Runtime](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/src/steward/ego/real/runtime.py#L163-L246) · [fake 用例](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/tests/test_real_ego.py#L56-L113) · [DSH 端到端用例](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/dsh/test/ego-real.test.mjs#L21-L90)

提交的启动入口只支持 `fake`，操作目录只有固定指令的 `pick_black_box`。`physical_result` 始终为 `unknown`。图像和作业状态的端到端覆盖提供了软件链路证据。真实相机与执行器反馈、WAM 动作流、导航到位和物理验收仍缺现场数据。 [启动入口](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/src/steward/ego/real/__main__.py#L11-L16) · [实体机器人路线](../problem_feature_roadmap/steward-phase-roadmap.md#phase-5-实体机器人)

真机 profile 复用 DSH 和部分 Ego HTTP 客户端，提供六个原生工位工具。常规 Ego profile 的程序调用、反思和能力库未挂载到该工位。对于一次受限操作，这个取舍缩小了首版范围。跨任务复用技能和事件触发的主动监督仍需相应的能力。 [真机 profile](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/dsh/packages/dsh-bundle-ego-real/cordis.patch.yml#L1-L22) · [原有 Ego 能力](../docs/steward-physical-rsi-ego-memory.md#3-ego-当前有哪些记忆)

目前租约和执行代次只约束一个 Runtime 进程，设备侧的独占还取决于其他驱动调用方也接受同一个仲裁。驱动写入与停止共用一把锁，写入卡住会拖延软件停机。人工 `--stop` 停掉当前作业后保留原租约，原会话取得新帧后仍可申请新动作。现场需要分别定义软件停止、重新授权和独立硬件急停的行为。 [停止与租约实现](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/src/steward/ego/real/runtime.py#L69-L124) · [控制交接设计](gr00t2-agentic-steward-gaps.md#4-统一控制入口避免两套系统同时指挥机器人)

## 推荐架构

![Steward 仿真与真机推荐架构](assets/ego-real-agilex-architecture.png)

把扩展点放在 Ego Harness 和 Ego Runtime 之间。仿真保留按仿真时钟运行的感知、ES/ESim 和程序技能。真机保留连续获取观测与关节反馈、按真实时间执行的本地 Runtime。WAM 可以先服务固定工位，后续再按任务接入依赖状态估计和预测的技能。 [真机接入设计](ego-harness-real-robot.md#真机接入的代码落点) · [Physical RSI 与真实世界](../docs/steward-physical-rsi-ego-memory.md#2-steward-如何对应真实世界)

- **共享作业生命周期。** 统一观测时间、作业 ID、启动重试、状态查询、停止确认和物理结果的含义。仿真的预测收据和真机的操作准入保留各自的检查规则，最终都启动可查询、可停止的作业。现有 `WorkstationClient` 继承完整的 `EgoRuntimeClient`，其后端只支持部分接口。长期适合提取双方实际共有的接口，由后端声明其他可用能力。 [客户端实现](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/dsh/packages/dsh-tool-ego-real/src/provider.ts#L15-L35)
- **每台真机只设一个动作仲裁点。** WAM、导航、程序技能和人工接管都由设备侧协调。交接时要确认旧执行器已停稳、驱动队列里的旧动作已失效，然后新执行器才能发动作。硬件急停沿设备侧的独立回路生效。 [停止与交接设计](gr00t2-agentic-steward-gaps.md#3-停止后要拿稳物体并确认旧动作不会继续执行)
- **由技能提供物理结果的证据。** 策略运行结束、设备确认保持和黑盒抓稳分别记录。抓稳应能由设备反馈、额外观测或人工核实。导航作业结束后，抓取仍需依据实机到位和新观测。 [动作完成与物理结果](gr00t2-agentic-steward-gaps.md#9-区分动作执行完了和事情真的做成了)

## 推荐部署

![Steward 推荐部署拓扑](assets/ego-real-agilex-deployment.png)

操作员通过 SSH 登录 `agilex` 提交任务，`ego-real` DSH 进程与真机 Ego Runtime 在同一台机器人侧主机上，通过本机 HTTP 通信，提交里的默认地址为 `127.0.0.1:7421`。人工软件停止可以直接请求 Runtime，因此即使 DSH 会话阻塞也可独立调用。硬件急停直接接设备侧。 [工位任务入口](https://github.com/hosea1008/steward/blob/e9afc5fad9c60b4a16de34c25420b57b5120948d/steward/scripts/run-real-ego#L16-L31)

EA 推理由 DSH 调用，WAM 推理由 Runtime 的本地客户端调用。图中将两类推理服务放在机器人主机之外，实际可按算力和时延需求分别部署。控制仲裁、驱动写入和设备反馈留在机器人侧。独立仿真环境运行 `ego` profile、仿真 Ego Runtime 和 MuJoCo，有自己的时钟和会话。两张图由 Image Gen 生成，均表示推荐方案。

## 验收重点

先用一个真实操作确认三个事实：所有动作均经过设备侧仲裁，停止后确实停稳且旧动作不会继续，物理结果有可核对的证据。再接第二种执行器，例如导航或程序技能。如果接入只需补该执行器的观测、执行和验收逻辑，仍能沿用作业查询、停止和控制交接，就能检验这次架构拆分是否合理。 [实体机器人验收检查点](../problem_feature_roadmap/steward-phase-roadmap.md#实施检查点与通过条件)
