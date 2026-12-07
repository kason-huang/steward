# Design

## Context

`StewardHost.load_episode` 已从场景目录取得 `sceneState` 并创建 `WorldSim`。`WorldSim` 经 `build_mjcf` 编译场景，持有 MuJoCo 模型、数据和时钟，向 WCA、相机和 Observer 提供同一世界状态。四个迁入的厨房复用这条路径。已有独立验证入口的成功轨迹提供固定初态、动作、画面与评分参考。[总体设计](../../design/architecture.md) · [独立验证结果](../validate-robocasa365-policy-handoff/validation.md#变基后重跑)

首轮验证从数据根的 `imports/` 探测厨房，专用按钮通过 `POST /console/kitchen/run` 按场景启动子进程。Steward 机器人聊天经 `POST /console/chat` 把用户消息送入 `HarnessChat` 的会话，再由 Ego Harness 按会话注册能力。PandaOmron 接入此前为 G1 RAB 使用的 `policy_run`、`policy_status` 和异步续轮机制。[厨房注册](../../../src/steward/authoring/imported_kitchens.py) · [机器人会话](../../../src/steward/world/chat.py) · [混合会话设计](../add-policy-agent-session/design.md)

## Goals / Non-Goals

交付四个随 Steward 仓库和应用分发的固定场景，让用户用既有机器人聊天框指挥 PandaOmron 执行同样的任务。RoboCasa 的用途限于资产维护时的离线转换和对照。全量布局采样和其他本体另行处理。

## Decisions

### 部署图

```mermaid
flowchart TB
    subgraph prep["离线迁移与对照"]
        SRC["固定版本的源资产、已验证的四个回合"] --> IMPORT["提取与转换"]
        IMPORT --> PACK["仓库 assets/robocasa365/ · 随应用打包"]
        SRC --> REF["原版动作、相机参考和评分轨迹"]
    end
    subgraph live["Steward 运行环境"]
        PACK --> CAT["本地资产库、场景目录与 SceneState"]
        CAT --> SIM["现有 WorldSim · build_mjcf · Steward MuJoCo"]
        HOST["World Host · WCA"] -->|装载、重置、时钟| SIM
        SIM -->|世界画面、关节和接触| OBS["世界视图与 Steward Observer"]
        UI["主 Console · 机器人聊天框"] <-->|WCA、相机、评分| HOST
        UI -->|自然语言任务| CHAT["HarnessChat · 当前机器人会话"]
        CHAT <-->|当前轮与分段完成续轮| S2["Ego Harness · S2 发现技能、编排、核验"]
        OBS --> HOST
        S2 <-->|导航技能 / policy_run / policy_status| EGO["Ego API / Runtime · 作业与独占控制"]
        EGO <-->|PandaOmron 机器人端口| SIM
    end
    EGO <-->|观测历史与动作块| BRIDGE["Xiaomi 客户端桥接"]
    BRIDGE <-->|Xiaomi TCP 协议| S1["Xiaomi BF16 推理"]
    REF --> DIFF["离线配对报告"]
    OBS -->|Steward 轨迹与评分| DIFF
```

### 资产如何落到 Steward

| Steward 模块 | 本次变化 |
| --- | --- |
| `assets/robocasa365/`、应用打包与 `authoring/` | 存放四个回合的场景 JSON、MJCF、初态、绑定、导航图以及本体、物件和厨房的网格、纹理等依赖。共用内容按哈希去重，随源码 checkout 和 wheel 分发。通过内置资产解析与 AuthoringService 注册，`--root` 继续存放会话、运行记录及自定义数据。 |
| `scene/mjcf.py`、`world/sim.py` | 用 Steward 场景实体装配静态厨房、活动设备、物件和 PandaOmron。对当前格式表达不了的模型要素，添加由 Steward 拥有的具名 MJCF 子模型及实体/关节/geom/site 映射，沿用已有本体挂载方式。世界只编译并步进一个 `MjModel/MjData`。 |
| `embodiments.py`、机器人端口与 Ego Runtime | 复用 PandaOmron 本地驱动、状态投影和相机。将现有 Xiaomi 客户端接入 Ego 策略作业，使用 Episode 绑定的控制票据、取消与制动交还。 |
| `world/chat.py`、Ego Harness profile 与 `dsh-tool-ego` | 复用聊天、按连接注册的技能目录、PTC 工具调用和策略分段结束续轮。依据本体与策略配置暴露兼容工具。 |
| 世界任务判定、Observer、Console | 保留世界侧物理判据。主 Console 由机器人聊天发起任务，展示同一 Episode 的相机、控制交接、技能活动和 Observer 最终评分。 |

每个固定初态以源版本、实际布局/风格、任务文本和有名字的关节、物件及设备状态描述。seed 用来追溯原版回合。保存源坐标系、单位、初始 qpos/qvel、关节零位、执行器初值、接触参数及相机标定。编译后的数组索引可能重排，恢复初态时按名称、自由度及坐标变换映射。发布前校验清单、相对引用和完整性。四个场景目录引用同一资源池，每个引用须落在发行资产根内。正常 checkout 包含实际文件。当前四份测试包合计约 342 MiB，按同名内容哈希合并的网格、贴图等约 166 MiB，需在提交前登记去重后的实际大小、来源和再分发许可。源码运行从仓库资产根解析，安装运行从 wheel 的包资源解析。固定场景 ID 解析到随附资产；旧 `var/.../imports/` 副本无需迁移，也不能覆盖固定场景。资产缺失或损坏时报告具体文件，保持当前 Episode。原版源码路径、指向外部的软链接和机器专有目录不进入运行依赖。[应用打包](../../../pyproject.toml) · [场景编译器](../../../src/steward/scene/mjcf.py)

现有 `import-mjcf` 处理单件刚体，会重算惯量和摩擦并拒绝活动关节。共用其网格、纹理与校验逻辑时，要保留本次物件的原始惯量、局部坐标、碰撞掩码和接触参数。柜门铰链、夹爪、冰箱层架、洗碗机门与滑轨、咖啡机按钮的碰撞区域和参考点分别保留。转换报告列出未映射的项，任务所需项缺失时拒绝发布。包记录各文件的来源、版本、指纹与分发条件。[现有刚体导入器](../../../src/steward/assets/mjcf_object.py)

### 世界时钟、感知与控制

机器人由 Steward 本地的底盘、躯干、Panda 臂、手爪、执行器及三路相机构成。已有本体描述可校对运动学与相机来源。迁移控制器需校对原版操作空间控制的参考帧、动作顺序、缩放、限幅、增益、底盘模式与夹爪方向。策略输出每行 12 维，由本地驱动转成执行器输入，在 WorldSim 的时钟上持续一个 50 ms 控制周期。控制周期内的物理子步使用 Steward 的步进器。暂停、取消、重复动作和迟到响应沿用 Episode 及观测步的控制票据，只有当前执行者能提交有效动作。[本体描述](../../../embodiments/generated/robocasa-panda-omron.yaml) · [现有步进器](../../../src/steward/world/sim.py)

从 Steward 机器人端口采集左视、右视、腕部 RGB 与 14 维本体状态。保持参考策略的相机内外参、图像方向、裁剪、历史顺序与原指令。Xiaomi 推理客户端与原版评估脚本解耦，使在线调用也能在没有 RoboCasa 或 robosuite 的环境中发生。S2 可从会话指定目标坐标和可选朝向，Ego 使用机器人定位与感知到的地面障碍预测路径。场景若附带测绘工位，S2 还可选用该工位。世界视角由同一个 WorldSim 的独立相机渲染。普通 WCA 装载、重置和选择外观的规则沿用现有实现。视觉对照与在线验收显式选择 `textured`。世界回放可在模型服务离线时执行。

### 使用既有聊天与技能编排

1. 操作员在 Console 加载场景，使用既有机器人混合会话选择兼容的 Xiaomi 配置，并在聊天框发送任务。沿用 `POST /console/chat`、`HarnessChat` 的用户消息、父任务和续轮。原有代码策略入口仍可用。
2. S2 从当前会话的目录发现可用工具，用 `ego_capabilities` 核对本体和技能，并按需读取 Harness 技能说明。S2 根据自然语言和当前观测拆解任务，通过 `run_code` 组织执行。独立接近段复用导航的预测收据与 `skill_run`，补齐 PandaOmron 的导航执行绑定。剩菜先编排空爪接近，持碗移动与放置由 Xiaomi 操作段完成。四个场景均按本体注册导航。指定工位的空爪接近复用测绘路线，其他坐标用 Ego 观测的地面障碍与底盘占地预测路径。S2 可按现场条件直接委派操作段。验证过的任务措辞、预热和观测参数作为适配配置或技能指引，场景 ID 不触发固定任务。
3. 复用 `policy_run({segmentId, instruction})` 和 `policy_status({jobId})`。Ego Runtime 按本体选择 Xiaomi 适配器，复用现有推理客户端、观测历史与本地驱动，模型地址和动作预算由当前会话的策略配置提供。作业绑定 Episode、机器人、会话、父任务及意图版本；相同分段与参数重复投递返回原作业，同键参数冲突或控制已被占用时拒绝。仅当前执行方可以提交动作；导航和 S1 每次交权前先停稳，从新观测开始。
4. S1 完成或失败时停稳，交还后通过现有事件唤醒同一会话。S2 用新的机器人观测与作业状态决定继续、恢复或报告受阻。停止、修改意图、重置和换场景走现有任务生命周期，拒绝迟到动作。Console 用聊天、思考与机器人活动记录实际工具调用，世界侧单独显示同 Episode 的最终物理评分。移除专用按钮及其任务启动路由。命令行回放用于诊断。

### Steward 怎样判定同一个任务

从固定版本的原版任务及 fixture helper 提取判据，对照源任务的对象、阈值、更新顺序和终止条件。判据读取 Steward 世界的物理量。洗碗机按两件餐具与指定层架的 geom 接触及机门关闭程度判定，不能用“物体靠近洗碗机”替代。咖啡机在首次按钮触发时记录杯子当时的位置，reset 清除该记忆。剩菜区分入碗、层架接触和夹爪远离。柜门使用当前目标柜体的关节条件。每回合保存判据值、首次成功步以及制动交还后的值。用原版导出的通过、未完成和顺序错误轨迹先独立检查 Steward 评分逻辑，再在本地 WorldSim 重新执行动作验证物理结果。[四项条件](specs/robocasa365-world-scenes/spec.md) · [Steward 目标检查](../../../src/steward/world/episode_goal.py)

### 配对验收

1. **冻结对照。** 在已验证的原版环境登记四个固定初态、任务与权重版本、相机参考、动作和逐步判据。先按原版重复回放测量基线漂移，再登记每条连续量的单位、采样步、误差指标和允许上限。离散评分、记录动作和控制周期数严格匹配。输入、阈值与基准文件在 Steward 回放前封存。
2. **干净部署。** 在另一机器或隔离环境分别从干净 checkout 和安装后的 wheel 启动，使用空的数据根，并隔离原版源码、资产目录和服务。按 CLI、WCA 与 Console 核实四个场景可发现、加载、步进、渲染、重置和评分。验证无需复制 `imports/`，并检查损坏文件的报错与 Episode 保留。
3. **物理与视觉对照。** 按控制步比较底盘、末端、目标物、活动关节、条件接触与任务评分。相机对比内外参、可见目标投影和固定参考帧的像素误差。物理用米、弧度及首次接触步衡量，校准时同时考虑能区分成功与失败的距离或角度。超差保留首差步、最大误差和关键帧，定位到资产、驱动、渲染或判据。
4. **在线完成同样的任务。** 在干净部署上另接推理与 Harness，从 Console 聊天框分别发送四项任务。逐项保留用户消息、同会话的技能发现、S2 实际工具顺序、策略作业与轨迹、交权以及 Steward 的成功判定。剩菜沿用已验证地图与 102 次服务预热条件，检查 S2 空爪导航后由 S1 持碗搬运。登记模型随机条件和全部尝试。旧按钮记录作为底层执行基线。[已验证的推理运行条件](../validate-robocasa365-policy-handoff/validation.md#在线迁移验证)

### 目标运行命令

从新 checkout 的 Steward 应用目录安装锁定依赖并启动。`--root` 可指向新目录。`--freeze-idle` 使查看初态或等待推理时不消耗控制周期。

```bash
uv sync --locked --group dev
.venv/bin/steward --root var/steward-kitchens up --scenario robocasa365-open-cabinet \
  --appearance textured --freeze-idle --no-dispatch-task \
  --no-pause-on-perception-fault --segmentation-config ''
```

按现有混合会话方式配置 DeepSeek Harness 和 Xiaomi 服务。WorldSim、Ego Runtime 和 Harness 各自使用原有环境。使用安装了 Xiaomi 客户端和处理器的环境启动桥接进程，让 Ego Runtime 仍运行 Steward 锁定环境。

```bash
PYTHONPATH="$PWD/src:$XIAOMI_SOURCE" "$XIAOMI_PYTHON" tools/serve_steward_xiaomi.py \
  --checkpoint "$XIAOMI_CHECKPOINT" --model tcp://127.0.0.1:19186 --port 19187
```

将模型配置保存到 JSON 文件，并在启动 Steward 时令 `STEWARD_POLICY_CONFIG` 指向该文件。推理服务和客户端桥接均从本机回环访问。

```json
{
  "policies": {
    "xiaomi-kitchens": {
      "adapter": "xiaomi-http",
      "checkpoint": "Xiaomi-Robotics-1-RoboCasa365 BF16",
      "endpoint": "http://127.0.0.1:19187",
      "framesPerInference": 16,
      "segmentFrames": 2550,
      "taskFrames": 3300,
      "timeoutS": 60,
      "wallBudgetS": 2400,
      "warmup": 102
    }
  }
}
```

打开 `http://127.0.0.1:7400/console`，选择机器人、`xiaomi-kitchens` 和「新会话」，在原有聊天框输入如「打开目标柜子的两扇门」。切换场景后在新 Episode 的会话中发送对应任务。应用分发可以运行 `uv build --wheel`，用 `uv pip install <wheel>` 安装后，以同样参数运行安装环境的 `steward` 命令，`--root` 可为空目录。安装版运行聊天时通过 `--dsh-launcher` 和 `--robot-harness` 指向独立安装的 DSH 启动器与已配置的 Harness home。

```bash
curl -fsS -H 'Content-Type: application/json' -d '{"action":"load","scenario":"robocasa365-prepare-coffee","appearance":"textured"}' http://127.0.0.1:7400/wca/episode
curl -fsS -H 'Content-Type: application/json' -d '{"action":"reset"}' http://127.0.0.1:7400/wca/episode
```

## Risks / Trade-offs

- 参考环境为 MuJoCo 3.3.1，仓库当前锁定 4.0.1。碰撞、求解器和控制器默认设置可能改变抓持与关门结果。先用开柜门验证本地装配和动作转换，再以剩菜的持碗运输检验长程接触误差。未达标的回合继续定位，保留失败证据。[Steward 运行版本](../../../pyproject.toml) · [原版环境](../validate-robocasa365-policy-handoff/validation.md#4090-3-本轮执行)
- 评分可能因接触部位或采样顺序出错。层架与机身分别映射，咖啡启动时刻单独采样，对每个成功样本至少保留一个仅缺关键条件的反例。
- 两个版本的渲染器、光照和材质会影响策略输入。使用迁入的灯光、纹理和实际相机标定进行配对，并用在线结果单独检验策略效果。
