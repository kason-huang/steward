# Steward 真机侧架构

**独立真机保留 EA、EH 和 ER。** EA 在 EH 中负责理解任务、选择技能、核验结果。ER 在机器人侧连接真实传感器和设备驱动，管理作业与动作执行。WAM、导航和程序技能的动作都要经同一个本地控制仲裁。硬件急停走独立的设备侧回路。图中是 AgileX 工位的推荐方案，评审基线 `e9afc5fad9` 仍只提供 fake 后端。 [原有仿真术语](steward-architecture.md#核心术语与关系) · [AgileX 提交评审](../poc/ego-real-agilex-architecture-review.md)

![Steward 真机侧架构，EA 嵌在 EH 中，ER 分别接收真实观测和管理作业，动作经本地仲裁到驱动，硬件急停直达设备侧](assets/steward-real-robot-architecture.png)

## 从仿真换到真机

| 仿真中 | 真机部署中 |
| --- | --- |
| EA 在 EH 里运行，经 Ego API 操作 ER | 保留这层关系。EH 负责会话、模型调用和工具记录。Ego API 提供带时间的观测、作业启动与查询、停止确认和物理结果。 |
| Sensor Renderer 和 Robot Port 提供模拟图像、本体读数及执行器接口 | 真实相机、编码器、夹爪和底盘状态接入设备适配层，动作由本地驱动执行。采集时间、标定和反馈缺失要能被辨认。 |
| ES 估计机器人所处的局部世界，ESim 基于 ES 预测动作后果 | 固定工位可先提供当前图像和本体反馈，供 EA 与 WAM 使用。需要跨视角追踪、几何规划或程序技能时，再接 ES 和适用于该本体的 ESim。 |
| WSim 按仿真时钟推进世界 | 机器人和环境按真实时间变化。ER 根据本地时间判断观测是否过期，并处理推理超时或反馈中断。 |
| WH 编排仿真实验，Observer 把 ES 与 GT 对比 | WH、WSim 和仿真 GT 留在独立实验环境。实机任务可由操作员直接提交，验收依据实际观测，必要时使用外部相机、测量设备或人工确认。 |

## 两条反馈路径与一个动作入口

EA 经 Ego API **按需读取**图像、作业状态和结果，用来选择技能或决定是否介入。WAM 客户端和其他执行器读取**连续的本体反馈**，按自己的要求取带时间的图像和关节状态。WAM 的推理可以在单独的主机上运行，机器人侧负责检查返回的动作是否仍有效。两条反馈路径共享同一批传感来源，各自按所需时序取数。 [推荐部署图](../poc/ego-real-agilex-architecture-review.md#推荐部署) · [WAM 观测和动作通道](../poc/gr00t2-agentic-steward-gaps.md#14-把-wam-的快速读写与慢速感知分开)

**控制权由设备侧持有。** 首版可以按整台机器人互斥，让 WAM、导航和程序技能经同一个入口发送动作。ER 用租约表示当前控制者，用执行代次识别在途和迟到的动作。交接时，先使旧动作失效，再依据驱动反馈确认停稳，之后新执行器才可以接管。软件停止走 ER，允许操作员独立于 DSH 会话调用。硬件急停直接作用于设备安全回路，具体复位和再次授权由现场设备方案确定。 [控制交接与停止设计](../poc/gr00t2-agentic-steward-gaps.md#3-停止后要拿稳物体并确认旧动作不会继续执行)

## 示例：拿起黑盒并保持

1. EA 通过工具看一帧真实工位图像，核对目标后向 ER 申请 `pick_black_box`。ER 检查工位状态、观测新鲜度和控制权，准入通过后启动异步作业。
2. WAM 客户端用连续相机和本体反馈请求动作块。返回的动作由 ER 交给本地仲裁，只有仍属于当前执行代次、满足设备约束的指令才会发送给驱动。
3. WAM 结束后，作业记录分别保存**策略为何结束**、**驱动是否确认保持**以及**黑盒是否抓稳**。EA 再看新观测，结合设备反馈或独立核验报告结果。抓稳证据不足时，物理结果保留为未知。

实施第一步从图中的绿色路径开始，只跑真实传感器到观测 API 的链路。设备侧控制和停机验证通过后，再接 WAM 并验证单次抓取，最后接入 EA 和第二种执行器。 [AgileX 实施顺序与第一步验收](../poc/ego-real-agilex-integration-plan.md)

配图由内置 Image Gen 生成。 [生成提示词](assets/steward-real-robot-architecture.prompt.txt)

## 真机 Console 的 profile 与 Motion 插件

这一节对应 AgileX 仓库提交 `1b972f40fc` 的 Console 导航与升降接入。Steward 用 DSH 的 profile 和 Cordis 的插件机制把 `navigate_to_pose` 注册给 EA，再经自身的 Motion 服务调用导航驱动。 [AgileX Console 提交](https://github.com/hosea1008/steward/commit/1b972f40fc7419d226d12d31b91c5da730f48334) · [DSH 的 Profile 与工具插件](steward-architecture.md#dsh-的-profile-与工具插件)

Console 每轮用 `--profile ego-real --patch <临时文件>` 启动 DSH。临时覆盖关闭基础工位 provider 与工具，另外加载 Motion provider 和 Motion 工具。下面摘出这两条插件配置。provider 行还会收到该 Console 持有的本机 Motion 地址和连接凭据。 [Console 的 RealChat.patch](https://github.com/hosea1008/steward/blob/1b972f40fc7419d226d12d31b91c5da730f48334/steward/src/steward/ego/real/console/chat.py#L49-L61)

```yaml
- insert:
    - id: steward-motion-runtime
      name: '@steward/dsh-tool-ego-real/motion-provider'
    - id: steward-motion-tools
      name: '@steward/dsh-tool-ego-real/motion'
```

| 配置中的名字 | 解析后的角色 |
| --- | --- |
| `id: steward-motion-tools` | 这条插件行的标识，供其他 patch 按 ID 覆盖。 |
| `@steward/dsh-tool-ego-real` | 一个 npm 包。它的 `package.json` 导出表在同一个包里声明两个模块。 |
| `/motion` | 包子路径 `./motion`。运行时加载 `lib/motion.js`，源码是 `src/motion.ts`。它在 `apply(ctx)` 中注册 `navigate_to_pose` 等工具。 |
| `/motion-provider` | 包子路径 `./motion-provider`。运行时加载 `lib/motion-provider.js`，源码是 `src/motion-provider.ts`。它给 `ctx.ego.motion` 提供 HTTP 实现。 |

```mermaid
sequenceDiagram
    actor OP as 操作员
    participant H as Console / HarnessChat
    participant D as DSH / Cordis
    participant T as motion.ts 工具插件
    participant P as motion-provider.ts
    participant M as Python Motion
    participant N as Navigation 驱动

    OP->>H: 提交导航任务
    H->>D: 启动 ego-real 并传入本轮 patch
    Note over H,D: 每轮启动 DSH 子进程，续聊时带已有 Session ID
    D->>P: 解析包导出，建立 ctx.ego.motion
    D->>T: 调用 apply，注册 navigate_to_pose
    D->>T: EA 发出原生工具调用
    T->>P: navigateToPose(args)
    P->>M: POST /execute
    M->>N: navigate(args)
    N-->>M: 执行结果与到位反馈
    M-->>P: JSON 结果
    P-->>T: 工具结果
    T-->>D: 交回结果
    D-->>H: JSON 工具事件
    H-->>OP: Console 显示结果
```

工具插件负责模型看到的名字和参数。provider 把 `ctx.ego.motion` 调用送到本机接口。Python `Motion` 校验请求并执行仲裁，再调用对应设备驱动。由这三层分别决定工具怎样暴露、请求怎样到达设备侧、设备怎样执行。 [包导出](https://github.com/hosea1008/steward/blob/1b972f40fc7419d226d12d31b91c5da730f48334/steward/dsh/packages/dsh-tool-ego-real/package.json) · [工具源码](https://github.com/hosea1008/steward/blob/1b972f40fc7419d226d12d31b91c5da730f48334/steward/dsh/packages/dsh-tool-ego-real/src/motion.ts#L20-L39) · [provider 源码](https://github.com/hosea1008/steward/blob/1b972f40fc7419d226d12d31b91c5da730f48334/steward/dsh/packages/dsh-tool-ego-real/src/motion-provider.ts#L30-L51) · [Motion 执行入口](https://github.com/hosea1008/steward/blob/1b972f40fc7419d226d12d31b91c5da730f48334/steward/src/steward/ego/real/motion.py#L138-L158)
