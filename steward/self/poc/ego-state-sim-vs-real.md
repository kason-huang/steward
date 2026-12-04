# Steward 仿真与真机的 Ego Runtime 和状态差异

截至 2026-11-24，AgileX 上的仿真和真机 Console 共用 Harness 侧的 `ctx.ego` 接口，各自通过 provider 连接自己的运行时。两边都有名为 `ego_state` 的模型工具。仿真返回场景摘要，真机 Console 返回运动执行缓存。客户端是否能复用，取决于它依赖哪些字段和数据语义。 [AgileX 源码版本](https://github.com/hosea1008/steward/commit/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7) · [工位接入架构评审](ego-real-agilex-architecture-review.md)

## 运行时与调用方

| 运行时 | 主要职责 | AgileX 部署 |
| --- | --- | --- |
| 仿真 `EgoRuntime` | 维护场景估计，提供观测、对象查询和技能执行。Harness 和本机客户端通过 Ego HTTP API 访问。 | `127.0.0.1:7420` 正在监听。 |
| 真机 Console 的 `Motion` | 管理导航、升降、动作串行化、取消、故障锁定和最近执行结果。通过驱动读取底盘反馈。 | Console 在 `8400`。Motion 使用 Console 持有的回环动态端口和私有凭据。 |
| 独立真机工位 `Runtime` | 管理控制租约、按需观测、动作准入和工位作业。独立 HTTP API 的状态入口是 `/ego/summary`。 | 默认 `127.0.0.1:7421`，实测未监听。仓库现有启动入口只支持 `fake` 后端。 |

Ego API 是机器人运行时给 Harness 工具和本机任务客户端提供的 HTTP 接口。运行时据此交付状态、观测和作业能力。当前 Console 的导航与升降经 Motion provider 和设备驱动执行，因此独立工位 ER 未启动时，Console 也能执行这两类动作。 [仿真路由](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/server.py#L116) · [Console 装配](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/chat.py#L50) · [工位 API](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/api.py#L13) · [工位启动入口](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/__main__.py#L11)

## Ego Runtime 的执行机制

| 维度 | 仿真 `EgoRuntime` | 真机 Console `Motion` | 独立真机工位 `Runtime` |
| --- | --- | --- | --- |
| 设备连接与时钟 | `RobotLink` 连接仿真机器人端口，读取传感器并发送控制指令。感知和控制按仿真世界时钟推进，可记录和重放影响机器人状态的 Ego API 请求。 | 导航连接 NAVIS，升降连接本机串口。动作超时以主机单调时钟计算。 | 通过 `Device` 接入采集、就绪、动作发送及停机保持。租约、帧和准入凭证的时限以主机单调时钟计算。 |
| 状态维护 | 后台感知循环用 `EgoEstimator` 更新物体及关系。读取 `SceneState` 时尝试补入更新的本体位姿和关节反馈。 | 保留当前动作、最近结果和软件故障。Console 单独采集画面供网页展示，实时底盘状态通过独立查询取得。 | 按需获取图像和夹爪反馈，缓存带时间与执行代次的观测帧。运行时保存租约、设备就绪状态和作业记录。 |
| 动作准入 | 支持显式取得控制权。常规技能由 ESim 根据场景预测，运行前检查预测凭证是否过期、已使用、属于当前执行代次，以及可行性和风险。 | 操作员回合开启后可提交动作。Motion 校验参数、运动开关和故障状态，同时只接受一个运动动作。导航驱动还检查地图和定位。 | 任务宿主持有并续租控制权。启动前检查工位就绪，准入凭证关联操作版本和有效观测帧，并在执行前复核。 |
| 执行与结果 | `SkillExecutor` 启动作业，调用方可按作业 ID 查询、等待或停止。执行指令通过 `RobotLink` 发给仿真机器人。 | 单次工具调用等待驱动结果。导航依据控制器终态和定位误差判定到位，升降依据停稳反馈和高度误差判定。 | 作业在后台执行，可按 ID 查询。同一有效准入凭证重复提交会返回原作业。作业状态、保持确认和物理结果分别记录，现有 fake 后端的物理结果为 `unknown`。 |
| 停止与故障 | `/skill/stop` 停止仿真技能。已取得独占控制时，其他调用方仍可请求停止。 | 回合结束、断开或显式停止会撤销本轮运动权限并等待执行退出。执行失败保留软件故障，需明确清除。导航取消由控制器确认，物理停稳需要额外证据。 | 租约到期或释放会结束租约并停机。停止时撤销当前执行代次，驱动发送前检查代次，保持未确认时锁定故障。 |

仿真的预测凭证和工位的准入凭证服务于不同的检查。前者绑定一个经场景预测的计划，后者绑定租约下已登记的操作和有效观测。Console 现有导航和升降采用回合内直接调用，并由各驱动提供动作终态证据。 [仿真状态与时钟](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/runtime.py#L813-L849) · [仿真技能准入](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/runtime.py#L2110-L2136) · [Console 执行与停止](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/motion.py#L172-L260) · [工位控制与作业](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/runtime.py#L60-L246)

`ctx.ego` 统一的是 Harness 到 provider 的调用入口。Console `Motion` 和工位 `Runtime` 各自管理动作准入、执行状态和停止，当前没有跨进程的共同设备仲裁。若同一台真机后续同时接入导航、升降和工位抓取，需要在设备侧协调它们的执行权。若只需让仿真和真机都支持某项工具，可先约定该项能力的数据和结果语义，再由各自的 provider 提供对应实现。 [真机 provider 职责](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-tool-ego-real/README.md#L3-L9) · [设备侧控制设计](ego-real-agilex-architecture-review.md#推荐架构)

## 同名工具读取的状态

| | 仿真 | 当前真机 Console |
| --- | --- | --- |
| 模型工具 | `ego_state` → `ctx.ego.summary()` | `ego_state` → `ctx.ego.summary()` |
| provider 请求 | `GET /ego/summary` | 私有 Motion API 的 `POST /state` |
| 返回内容 | `self` 包含位姿、关节和持物，`objects` 包含已感知物体、估计位置和不确定度，`currentSkill` 表示当前技能。 | `motion_enabled`、`active`、`fault`、`last_result`、配置地图、限速、工具列表及升降归零说明。 |
| 其他状态入口 | `GET /ego/state` 返回序列化的完整 `SceneState`，供需要原始场景结构的调用方使用。 | Console 的 `GET /api/state` 返回整页状态，`agent.motion` 是同一份 Motion 缓存。实时底盘状态由 `get_navigation_state` 单独向 NAVIS 获取。 |

真机缓存中的 `last_result.pose` 是上次导航结束时的定位反馈。查实时位姿时，`get_navigation_state` 返回当前地图坐标、朝向、定位有效性、导航和调度状态，以及任务进度。真机 Console 当前没有产出与仿真 `SceneState` 对应的物体列表和持物状态。 [仿真客户端](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-ego-runtime-client/src/index.ts#L55) · [仿真摘要](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/runtime.py#L1025) · [Motion provider](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/dsh/packages/dsh-tool-ego-real/src/motion-provider.ts#L44) · [真机工具说明](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/README.md#L30)

## 从本机读取真机状态

```sh
curl -fsS http://192.168.8.174:8400/api/state | jq '.agent.motion'
```

去掉 `jq` 可查看完整 Console 快照，包括连接阶段、机器人配置、设备连通检查、三路相机状态、Agent 会话与任务上下文、独立工位 ER 的探测结果，以及诊断事件。来源为真机 Motion 的数据在 `agent.motion`，独立工位 ER 的探测结果在顶层 `runtime` 和 `runtime_error`。当前 `runtime` 为 `null`，Console 仍能读取 Motion 状态。 [Console 状态实现](https://github.com/hosea1008/steward/blob/a4a07de0828ccdc1626d3199c49f5dcc8e9db6a7/steward/src/steward/ego/real/console/service.py#L162)

从 AgileX 主机实测，仿真 `7420/ego/state` 返回 `200`，真机 Console 的 `8400/ego/state` 返回 `404`，`8400/api/state` 返回 `200`。固定调用 `{{ego_url}}/ego/state` 的客户端如果只需要真机运动状态，可以改读 `/api/state` 的 `agent.motion`。如果它依赖完整的仿真 `SceneState`，要提供兼容接口，还需要真机感知和状态估计产出对应的对象、持物和关系等字段。
