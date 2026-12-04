# phase0-kitchen 代码走读

## 启动命令速查（对应第 0 节）

以下命令从仓库根目录进入 `steward/` 后执行，适用于 macOS / Linux；各终端都使用这个工作目录。先按 [Steward 快速开始](../../steward/README.md#quick-start) 准备 Python 环境；需要模型执行任务或使用智能体对话时，还需按 [Harness 配置说明](../../steward/README.md#run-with-deepseek-harness) 配好 DSH profiles 和模型凭据。

```sh
cd steward
```

### 一键启动世界、机器人与 console（对应 0.1、0.2）

在终端 A 运行并保持进程开启：

```sh
.venv/bin/steward up --scenario phase0-kitchen --phase phase0
```

这条命令启动世界服务、机器人端口和 Ego Runtime / API，并自动将厨房任务交给 Ego Harness。服务就绪后，在浏览器打开 [Steward console](http://127.0.0.1:7400/console)；macOS 也可在终端 B 执行：

```sh
open http://127.0.0.1:7400/console
```

若希望先观察服务，再手动下发任务，将终端 A 的命令换成：

```sh
.venv/bin/steward up --scenario phase0-kitchen --phase phase0 --no-dispatch-task
```

随后可在 console 的机器人对话中输入“把杯子放到桌上”，或在终端 B 运行：

```sh
./scripts/run-ego.sh "把杯子放到桌上"
```

### 分开启动 world 与 robot（对应 0.3）

要分别观察两个进程，用下面这组命令替代 `up`。先在终端 A 启动世界服务，它同时提供 console 和机器人传感器 / 执行器端口：

```sh
.venv/bin/steward world --scenario phase0-kitchen --phase phase0 \
  --wca-port 7400 --robot-port 7410 --ego-api http://127.0.0.1:7420
```

再在终端 B 启动机器人的 Ego Runtime，连接 world 提供的机器人端口：

```sh
.venv/bin/steward ego --robot-url http://127.0.0.1:7410 --api-port 7420 --body steward-bot
```

两侧就绪后，打开同一个 console 地址，再通过机器人对话或终端 C 的 `./scripts/run-ego.sh "把杯子放到桌上"` 下发任务。这里的机器人运行时子命令叫 `ego`；`world` 与 `ego` 分开启动时不会像 `up` 一样自动下发场景任务。

| 服务或进程 | 启动方式 | 地址与第 0 节的对应关系 |
|---|---|---|
| World / WCA / console | `up` 或 `world` | WCA `http://127.0.0.1:7400`，console 为 `/console`；见 0.2 |
| Robot 传感器与执行器接口 | 随 World 启动 | `http://127.0.0.1:7410`，供 `RobotLink` 连接；见 0.2 |
| Robot Ego Runtime / API | `up` 自动创建，或单独运行 `ego` | `http://127.0.0.1:7420`，供 Ego Harness 调用；见 0.1、0.3 |
| Robot Ego Harness | `up` 自动下发、console 机器人对话或 `run-ego.sh` | 模型通过 Ego API 执行任务；见 0.1 |

console 页面由 World 提供，打开页面即可使用。如果还要单独打开 World Harness 的智能体 Web 界面，可在世界服务运行期间另开终端执行 `./scripts/run-world.sh --port 3091`，再访问 `http://127.0.0.1:3091`；它对应 World Harness profile，与 `7400/console` 是两个入口。

`up` 与分开启动的 `world` / `ego` 是两种替代方式；切换方式前先在原服务终端按 `Ctrl+C` 释放端口。分进程启动时，需要分别停止 world 与 ego。

本文带你从厨房场景定义读到感知、动作和世界验收。阅读前只需理解 Python 函数、字典、循环、异常及 HTTP 请求；先读第 0 节了解服务启动，再读第 1～3 节建立场景与任务入口关系，再读四种感知分支，最后跟着一个杯子的抓取与放置读完调用链。

与 [流程图](phase0-kitchen-流程图.html) 配套：流程图回答“有哪些环节”，本篇回答“哪个函数实现、读什么字段、为什么走这个分支”。源码摘录保留原文，并附本地文件与 GitHub 行号；图与例子用于解释代码，不是某一轮已成功的运行记录。

主线为 `authoring/service.py → cli.py → mission.py → ego/server.py → ego/runtime.py → ego/esim.py / ego/skills.py`。感知更新与任务执行并行发生，需要另沿 `world/sim.py → runtime._poll_once → estimator` 阅读。

## 内置支持总览：哪些已写进系统，哪些由模型决定

本节按当前本地实现梳理 `phase0-kitchen` 的预设、提示与代码支持。后续各节展开调用链；这里的代码均为源码节选，不是某次模型运行记录。首先区分两个条件：场景名字只决定加载什么环境，实际感知级别由启动配置决定；模型路径与固定脚本路径共用底层能力，但任务策略来源不同。

### 场景与资产：固定环境和搬运对象

`KITCHEN_ASSETS` 注册房间、料理台、桌子、杯子、碗、盘子和机器人等生成器；`kitchen_spec()` 决定哪些资产实际进入厨房。共享资产表还含有其他任务使用的物体，不代表这些物体都在当前场景中。

厨房内置杯子在料理台上、盘子在餐桌上、机器人在房间指定位置的初态。家具位置、物体尺寸、碰撞和物理属性由场景及资产生成器提供，机器人不是在完全未知的任意厨房中开始任务。完整摆放代码见第 1 节。

### 任务与 prompt：一句目标加共享操作规则

[build_default_kitchen](../../steward/src/steward/authoring/service.py) 保存的厨房任务是明确的杯子搬运目标，没有像拼图那样附带片数、参考图和图案匹配要求，也没有给机器人精确的目标桌面坐标：

```python
    scenario = service.save_scenario({
        "name": "phase0-kitchen",
        "scene": "phase0-kitchen",
        "robots": ["w:robot-1"],
        "task": "把杯子放到桌上。",
    })
```

模型实际收到的不止这句话。[world/chat.py](../../steward/src/steward/world/chat.py) 的共享机器人提示说明如何观察、理解对象用途、预测和执行动作，以下内容适用于厨房任务：

```python
    "做法：先用 ego_state 看看你已经知道哪些物体；找不到或不确定时用 ego_explore 环顾，或导航靠近观察。"
    "按物体的 role 理解操作员说的「餐边柜」「柜子」「咖啡杯」等指称：role 是结合整个场景推断出的用途标签，"
    "category 只是单个视角下最像的类别，局部视角下家具和相似餐具容易混淆。"
    "每个动作先用 ego_predict 得到收据，风险超限就先靠近观察再预测，然后用 skill_run 执行；"
```

共享提示还指导执行后自查、名称有歧义时核实和标注、失败时报告问题、为后续动作保留操作空间，以及复用能力库。因此模型路径有通用操作经验支持；厨房任务本身没有额外指定一条必须遵循的完整工具调用序列。具体采用什么策略，需要查看该轮 Session；发送给 LLM 的内容组成与厨房交互示例见 [13.1～13.6](#131-发给-llm-的内容分成哪几层)。

### 感知与先验：phase0 已替机器人完成检测

显式选择 `--phase phase0` 时，[WorldSim._detections](../../steward/src/steward/world/sim.py) 根据物体真实几何、相机视场与遮挡生成带噪检测，提供类别、相对位姿、尺寸及置信度。机器人仍要用里程计与相机模型变换坐标、关联轨迹并维护 ES，但此路径不需要 SAM 从 RGB 自行检出杯子和桌子，详见第 4 节。

[ego/priors.py](../../steward/src/steward/ego/priors.py) 还内置类别对应的用途、运动属性、可供性和易碎性先验。例如杯子默认可抓取、可作容器；桌子默认提供支撑面。这些是系统已有的物体知识，不是模型每次从零学得。

```python
    "table": {"role": "object", "root": {"free": 0.7, "fixed": 0.3}, "affordances": ["support-surface"], "fragility": 0.0},
    "cup": {"role": "object", "root": {"free": 1.0}, "affordances": ["graspable", "container"], "fragility": 0.8},
```

这些类别先验由各感知路径使用的估计器逻辑决定如何应用，不能把它们理解为运行时向 Ego 开放完整世界状态。`phase1` 和 `phase1-sam` 的输入来源不同，不能用 phase0 的任务表现代表它们。

### 操作地点与执行：有内置规划和抓取简化

任务指定目标是桌子，场景指定桌子实际位置，Ego 根据自身观测取得桌子的估计位置。放置时可以只传支撑对象，无需 prompt 提供世界坐标；[ESim._choose_spot](../../steward/src/steward/ego/esim.py) 在未指定偏移时负责选择放置点，并考虑支撑面范围和已知占用。指定偏移、朝向时还需按工具所要求的坐标系和单位传入。

导航、抓取、放置、风险预测、收据校验和作业执行均由已有代码提供；模型选择技能与参数，不直接生成每个控制周期的底层执行器命令。第 9～11 节展开这些实现。

当前厨房世界侧抓取还有明确简化：[WorldSim._try_attach](../../steward/src/steward/world/sim.py) 在夹爪闭合时选择捕获范围内符合条件的对象，记录物体相对夹爪的变换并建立理想附着：

```python
        body = self._root_body(best)
        obj_pose = {"p": self.data.xpos[body].tolist(), "q": self.data.xquat[body].tolist()}
        g.attached = best
        g.rel = pose_compose(pose_inverse(self.gripper_pose(rs.entity_id, gripper_link)), obj_pose)
        self._suspend_contacts(rs, g)
        self.events.append({"t": self.time, "type": "grasp/attach", "robot": rs.entity_id, "entity": best})
```

`_suspend_contacts()` 对普通被携物体暂停碰撞，倾倒容器有保留碰撞的处理。杯子搬运因此不能直接当作接触摩擦维持抓持、携物碰撞或真实夹爪可靠性的验证。

### 固定脚本：系统确实内置了一条完整厨房策略

`demo` 调用 [mission.cup_to_table](../../steward/src/steward/mission.py)，固定执行探索、按类别选杯子和桌子、搬运与检查；它不需要语言模型决定整条流程。第 8 节列出完整顶层函数，第 9 节说明 `_move()`。关键动作已经写在代码中：

```python
    pick = _safe_receipt(api, "pick", {"target": obj["id"]}, obj, log)
    log.append({"step": "pick", "target": obj["id"], "risk": pick["risk"], "message": _run(api, pick, timeout_s)["message"]})
    place = _safe_receipt(api, "place", {"on": support["id"]}, support, log)
    log.append({"step": "place", "on": support["id"], "risk": place["risk"], "spot": place["plan"]["spot"],
                "message": _run(api, place, timeout_s)["message"]})
```

脚本从 Ego 摘要中按类别概率、存在概率和不确定度选对象，不直接把 `w:cup-1`、`w:table-1` 当作控制目标。它还内置靠近观察、部分失效 ID 重匹配、作业等待与放置后的 ES 支撑检查。`up` 自动下发及控制台模型路径不会因为启动了 Runtime 就自动调用此脚本。

### 完成判断：脚本检查、世界检查与模型汇报不同

厨房保存的 Scenario 没有拼图使用的 `relative-poses` 目标配置。`demo` 的独立真值检查写在 [cli.cmd_demo](../../steward/src/steward/cli.py)，明确判断真实杯子是否由真实桌子支撑：

```python
    ws = host.sim.world_state()
    on_table = any(r["type"] == "supported-by" and r["a"]["entity"] == "w:cup-1" and r["b"]["entity"] == "w:table-1"
                   for r in ws["relations"])
```

这里可以用世界 ID，因为这是世界侧验收。报告分开记录任务脚本是否正常返回与 `groundTruthCupOnTable`，详见第 12 节。不能把这段 `demo` 检查当成任意模型会话结束时自动执行的通用验收，也不能把模型说“完成”或技能 `succeeded` 等同于实际杯子已经放在桌上。

| 支持层 | 系统内置内容 | 模型路径仍需决定的内容 |
| --- | --- | --- |
| 场景与任务 | 厨房资产、初态、“把杯子放到桌上” | 从观测中确定指令对应的杯子和桌子 |
| 感知与知识 | phase0 带噪检测、轨迹融合、类别先验 | 是否探索、走近复查或纠正对象理解 |
| 提示与策略 | 共享操作规则；demo 的固定搬运脚本 | 模型会话中的实际步骤、恢复与能力复用 |
| 预测与执行 | 停靠、落点选择、风险与收据、抓放、理想附着 | 技能、对象及必要的位置和朝向参数 |
| 结果判断 | ES 支撑反馈；demo 专门的世界真值检查 | 用机器人侧证据核实后汇报；独立评测需另保留世界证据 |


## 0. 服务从哪里启动，彼此怎样调用

先从进程入口看起：`steward/pyproject.toml` 的 `[project.scripts]` 把 `steward` 映射到 `steward.cli:main`；`python -m steward.cli` 也进入同一个 `main()`。`main()` 用 argparse 选择子命令，最后调用 `args.fn(args)`。本节沿 `up --scenario phase0-kitchen --phase phase0` 的参数组合读启动代码；模型执行还需要配置好的 DSH `ego` profile 和模型凭据。

`up` 的默认场景是 `phase0-chores`，因此厨房要显式选 `--scenario phase0-kitchen`；`--phase phase0` 显式选择理想感知。场景名字与感知配置分别由这两个参数决定，省略 `--phase` 的选择规则见第 3 节。

[入口配置：steward/pyproject.toml:17](../../steward/pyproject.toml) · [参数分派：cli.py:855](../../steward/src/steward/cli.py) · [启动编排：cli.py:415](../../steward/src/steward/cli.py)

### 0.1 先启动世界和机器人服务，再下发任务

下面是 `up` 的启动调用树，缩进表示调用或创建关系；标出的 HTTP 请求发生在服务运行期间。

```text
steward / python -m steward.cli
└─ cli.main() → args.fn(args) → cmd_up()
   ├─ _host(start=False) → StewardHost(...)
   │  └─ load_episode("phase0-kitchen")
   │     ├─ scenario_for() → AuthoringService.ensure_scenario/load_scenario
   │     ├─ WorldSim(sceneState, perception=...) + Observer.reset()
   │     └─ 每个机器人创建并启动 JsonServer(_robot_routes)
   ├─ EgoSupervisor.reconcile(host)
   │  └─ 每个已注册构型的机器人创建 _EgoProcess
   │     └─ 子进程：python -m steward.cli ... ego --robot-url ...
   │        └─ cmd_ego() → _start_ego()
   │           ├─ RobotLink(robot_url) + 身体模型 → EgoRuntime
   │           ├─ runtime.start() → 后台感知、物体外观采样线程与 Ego 视图
   │           └─ ego_api(runtime).start() → Ego HTTP API
   │     → 读取子进程首行 egoApi → host.attach_ego_api()
   ├─ host.start() → WCA.start() + world_view.start() + sim.start()
   ├─ host.dispatch_scenario_task()
   │  └─ HarnessChat.assign("robot", task) → send() → 后台 _run()
   │     └─ DSH --profile ego + 临时 patch（Ego API endpoint）
   │        └─ 模型选择 Ego 工具 → HTTP 请求 Ego API
   └─ _wait_forever(..., pump)
      └─ host.pump() + egos.check()；收到退出信号后停止 Ego 子进程和 Host
```

`start=False` 只延后 `StewardHost.start()`：构造 Host 时已经通过 `load_episode()` 打开机器人端口。这样 Ego 子进程能先连接机器人，主进程拿到 Ego API 地址并挂接后，才开放控制台的 WCA、启动世界视图和仿真。`cmd_up()` 还注册场景切换与重置回调，让 `EgoSupervisor` 随场景管理机器人进程。

`up` 默认启用 `dispatch_task`；Host 有 robot chat 且场景任务非空时，`dispatch_scenario_task()` 才会发起 Ego Harness 会话。`--no-dispatch-task` 可关闭自动下发。服务就绪和模型开始执行是两个时刻，`EgoRuntime.start()` 本身不调用 `cup_to_table()`。

[Host 构造与场景加载：world/server.py:83](../../steward/src/steward/world/server.py) · [Host 启停与任务下发：world/server.py:297](../../steward/src/steward/world/server.py) · [机器人进程与监督器：cli.py:253](../../steward/src/steward/cli.py) · [Runtime/API 创建：cli.py:175](../../steward/src/steward/cli.py) · [DSH 启动：world/chat.py:503](../../steward/src/steward/world/chat.py)

### 0.2 三个 HTTP 接口与运行时调用方向

| 服务 | `up` 默认端口 | 谁调用、读写什么 |
|---|---|---|
| WCA / 控制台 | `7400`，控制台路径 `/console` | 操作者、World Harness 查看世界真值、编辑场景、控制 episode；由 Host 提供 |
| 机器人端口 | 第一个机器人 `7410` | Ego 的 `RobotLink` 读取 `/sensors`、RGB-D 等，写入 `/command` 和 `/telemetry`；由 Host 提供，不返回世界实体 ID |
| Ego API | 第一个机器人 `7420` | Ego Harness 工具或固定 Python 任务读取 Ego State、请求预测、提交与等待技能作业；由 Ego 子进程提供 |

运行时有两条相互衔接的调用链：感知链是 `EgoRuntime._poll_once() → RobotLink → 机器人端口 → WorldSim.sensors()/rgbd() → Estimator → Ego State`；动作链是 `模型工具 → Ego API → EgoRuntime.predict()/run() → ESim / SkillExecutor → RobotLink.command() → 机器人端口 → WorldSim.command()`。两条链通过机器人自己的估计状态衔接，Ego 工具不会直接从 WCA 取得真实物体位置。

[机器人 HTTP 客户端：ego/runtime.py:168](../../steward/src/steward/ego/runtime.py) · [机器人路由：world/server.py:663](../../steward/src/steward/world/server.py) · [Ego API：ego/server.py:36](../../steward/src/steward/ego/server.py)

### 0.3 `world`、`ego`、`demo` 在哪里分开

`world` 进入 `cmd_world()`，启动 Host，并可挂接已存在的 Ego API；它不创建 Ego Runtime 子进程。`ego` 进入 `cmd_ego()`，连接已有机器人端口并提供 Ego API；它不创建世界。`up` 用 `EgoSupervisor` 把两侧编排起来。`demo` 则在同一进程创建 Host 和 Runtime/API，在任务线程直接执行 `cup_to_table(api.url)`，主线程持续 `host.pump()`；具体任务调用见第 2 节。

[独立世界入口：cli.py:150](../../steward/src/steward/cli.py) · [独立机器人入口：cli.py:189](../../steward/src/steward/cli.py) · [固定脚本入口：cli.py:449](../../steward/src/steward/cli.py)

## 1. 场景是数据，任务不是 chores 三阶段

`kitchen_spec()` 定义资产和初始摆放。`on` 和 `offset` 让杯子、碗出现在料理台上，盘子出现在桌上；这些是世界构建输入，机器人不会收到这份对象真实身份清单作为动作答案。

[本地源码：steward/src/steward/authoring/service.py:277](../../steward/src/steward/authoring/service.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/authoring/service.py#L277-L297)

```python
def kitchen_spec() -> dict:
    """The Phase 0 kitchen: counter with a cup and a bowl, a dining table with a plate, a drawer
    cabinet, and one robot."""
    return {
        "name": "phase0-kitchen",
        "entities": [
            {"id": "w:room", "asset": "kitchen-room", "at": {"x": 0.0, "y": 0.0}},
            {"id": "w:counter-1", "asset": "counter", "at": {"x": 0.0, "y": 2.18}},
            {"id": "w:cabinet-1", "asset": "drawer-cabinet", "at": {"x": 2.70, "y": 0.6, "yaw": math.pi}},
            {"id": "w:table-1", "asset": "dining-table", "at": {"x": 0.6, "y": -0.9}},
            {"id": "w:cup-1", "asset": "cup", "on": "w:counter-1", "offset": [-0.5, 0.0]},
            {"id": "w:bowl-1", "asset": "bowl", "on": "w:counter-1", "offset": [0.45, 0.02]},
            {"id": "w:plate-1", "asset": "plate", "on": "w:table-1", "offset": [-0.3, 0.1]},
            {"id": "w:robot-1", "asset": "steward-bot", "at": {"x": -1.8, "y": -1.2, "yaw": 0.0}},
        ],
        "regions": [{"id": "kitchen", "label": "kitchen", "polygon": [[-3, -2.5], [3, -2.5], [3, 2.5], [-3, 2.5]]}],
    }


SHUTTLE_TASK = ("反复在餐桌、柜子和餐边柜之间搬运物品，循环进行：物品按「餐桌 → 柜子 → 餐边柜 → 餐桌」的顺序轮转，"
                "每次把下一站空着的那件物品搬过去，任何时候都不要在同一件家具上堆放两件被搬运的物品。")
```

`build_default_kitchen()` 生成并验证资产，发布后组合 kitchen 场景，保存任务“把杯子放到桌上。”。这个构建函数还会生成 shuttle、chores 等场景，但加载 kitchen 不等于依次执行这些任务。

场景记录没有显式 `phase` 字段。名字 `phase0-kitchen` 不能决定当前感知级别；下节的选择逻辑才决定实际路径。

[本地源码：steward/src/steward/authoring/service.py:763](../../steward/src/steward/authoring/service.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/authoring/service.py#L763-L795)

## 2. 先区分模型入口与固定脚本入口

| 入口 | 读哪些代码 | 上层行为 |
|---|---|---|
| 控制台任务 / `up` 自动下发 | `StewardHost` 的任务下发、`HarnessChat.send/_run`、Ego 工具注册 | DSH 模型自主选择观察、预测、运行与恢复步骤 |
| `demo` | `cmd_demo`、`cup_to_table`、`mission._move` | 普通 Python 固定执行一次杯子搬运，随后做真值检查 |

```mermaid
flowchart TD
    A[kitchen 场景任务] --> B{执行入口}
    B --> C[Host 下发 / HarnessChat / DSH]
    C --> D[模型选择 Ego 工具]
    B --> E[cmd_demo]
    E --> F[cup_to_table / mission helpers]
    D --> G[Ego HTTP API]
    F --> G
    G --> H[EgoRuntime]
    H --> I[ESim 预测]
    H --> J[SkillExecutor 执行]
```

`cmd_demo` 先创建 Host、Runtime 和 API；在任务线程中调用 `cup_to_table(api.url)`，主线程持续 `host.pump(0.05)`，让仿真物理推进。任务结束后，CLI 读取真实杯子支撑关系、保存最终画面和报告，停止服务。

[本地源码：steward/src/steward/cli.py:455](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L455-L475)

```python
    run_dir = Path(args.root) / "runs" / ("demo-" + time.strftime("%Y%m%d-%H%M%S"))
    host = _host(args, run_dir)
    runtime, api = _start_ego(host.robot_servers["w:robot-1"].url, 0, run_dir / "ego",
                              segmenter=_segmenter(args.segmentation_config, args.root))
    t0 = time.monotonic()
    outcome: dict = {}

    def mission() -> None:
        try:
            outcome["result"] = cup_to_table(api.url)
        except MissionFailed as exc:
            outcome["error"] = str(exc)

    worker = threading.Thread(target=mission, name="mission", daemon=True)
    worker.start()
    while worker.is_alive():
        host.pump(0.05)
    ok_mission = "result" in outcome
    result = outcome.get("result") or {"error": outcome.get("error")}
    time.sleep(1.0 / max(args.speed, 0.1))
    ws = host.sim.world_state()
```

固定脚本不需要模型参与决策；模型路径则不会因为任务叫 kitchen 就自动调用 `cup_to_table()`。因此下面的脚本步骤不能直接当成真实模型 Session 中必然采用的策略。

[本地源码：steward/src/steward/world/server.py:297](../../steward/src/steward/world/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/server.py#L297-L310)

[本地源码：steward/src/steward/world/chat.py:291](../../steward/src/steward/world/chat.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/chat.py#L291-L309)

## 3. 四种感知配置怎样选中

先读 `phases.py`。这四个键是配置选项，不是任务执行顺序，也不是 Phase 0～3 四代算法。

[本地源码：steward/src/steward/phases.py:14](../../steward/src/steward/phases.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/phases.py#L14-L41)

```python
PHASES: dict[str, dict] = {
    "phase0": {
        "label": "Phase 0 · 理想感知",
        "description": "WSim 直接给出带噪声的检测结果（类别与包围盒）；ER 用卡尔曼融合",
        "perception": "ideal",
    },
    "phase0-misnamed": {
        "label": "Phase 0 · 理想感知（名称混淆）",
        "description": "同 Phase 0，但按 config/misnames.toml 把一些类别报成混淆的名字（例如盒子报成 picture），用来调试 Ego Harness 的反思",
        "perception": "ideal",
        "misnamed": True,
    },
    "phase1": {
        "label": "Phase 1 · RGB-D 感知链路",
        "description": "WSim 只给 RGB、深度与匿名实例掩码；ER 自行反投影、分类、多视角积累与形状补全",
        "perception": "rgbd",
        "masks": True,
    },
    "phase1-sam": {
        "label": "Phase 1 · SAM 3.1 分割",
        "description": "WSim 只给 RGB 与深度；ER 在关键帧调用 SAM 3.1 做开放词汇实例分割，类别以分割词为主、形状先验为辅；可选用深度几何聚类补上 SAM 漏掉的区域",
        "perception": "rgbd",
        "masks": False,
    },
}
DEFAULT_PHASE = "phase0"
# The level the command line starts at: the newest phase, whose modules are being matured.
LATEST_PHASE = "phase1"
```

Host 选择顺序是 `_pinned_phase or scenario.get("phase") or _fallback_phase`。CLI 在 `_host()` 传 `fallback_phase=LATEST_PHASE`，因此没有显式选择的 kitchen CLI 走 phase1；直接创建 `StewardHost` 则默认 fallback 为 phase0。测试若省略 phase，需要回到构造默认值判断，不能套用 CLI 默认。

[本地源码：steward/src/steward/world/server.py:85](../../steward/src/steward/world/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/server.py#L85-L101)

[本地源码：steward/src/steward/world/server.py:161](../../steward/src/steward/world/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/server.py#L161-L174)

[本地源码：steward/src/steward/cli.py:85](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L85-L100)

World 只需要把级别转换成 `PerceptionConfig.mode/masks/misnames`。机器人不必读取操作者选的级别名称；它根据传感器帧实际字段选择处理路径。

```mermaid
flowchart TD
    A[Host 选择 level] --> B{perception 配置}
    B -->|ideal| C[传感器含 detections]
    B -->|rgbd + masks true| D[RGB-D 含匿名掩码]
    B -->|rgbd + masks false| E[RGB-D 不含掩码]
    C --> F[Runtime mode=detections]
    D --> G[Runtime mode=rgbd]
    E --> H[Runtime mode=rgbd-segmenter]
    F --> I[Estimator.update]
    G --> J[Estimator.update_rgbd]
    H --> K[先 Segmenter，再 update_rgbd]
```

## 4. phase0：谁把物体变成检测

`WorldSim.sensors()` 先产生里程计、关节、夹爪和相机信息；再根据模式决定返回 `imaging/masks` 标记，或直接生成 `detections`。关键分支如下。

[本地源码：steward/src/steward/world/sim.py:1040](../../steward/src/steward/world/sim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/sim.py#L1040-L1052)

```python
            if len(grips) == 1:
                frame["gripper"] = next(iter(grips.values()))
            if self.perception.mode == "rgbd":
                frame["imaging"] = "rgbd"
                frame["masks"] = self.perception.masks
            else:
                seen: set = set()
                frame["detections"] = [det for c in cameras
                                       for det in self._detections(robot_id, *self.camera_pose(robot_id, c["id"]), seen,
                                                                   self._sensor_rng(robot_id, f"detect/{c['id']}"))]
            return frame

    def proprioception(self, robot_id: str) -> dict:
```

`_detections()` 对视场与遮挡通过的对象生成相机相对位姿，添加位置、朝向、尺寸噪声，再填类别和置信度。理想感知把检测任务交给模拟器，并非无噪声的整张世界对象表。

Runtime 在非 RGB-D 分支调用 `Estimator.update(frame)`。Estimator 使用机器人自身里程计、关节与相机模型，将检测位姿变换到估计地图坐标，再关联和融合轨迹。

[本地源码：steward/src/steward/ego/estimator.py:530](../../steward/src/steward/ego/estimator.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/estimator.py#L530-L539)

```python
        cams = {c: self.camera_pose(camera=c) for c in cameras}
        measurements = []
        for det in frame.get("detections", []):
            if det.get("camera", self.primary_camera) not in cams:
                continue
            world = pose_compose(cams[det.get("camera", self.primary_camera)], det["pose"])
            rng = float(det.get("range", np.linalg.norm(det["pose"]["p"])))
            rows = self.camera_intrinsics(det.get("camera", self.primary_camera))["height"]
            sigma = (self.config.pos_sigma_base + self.config.pos_sigma_per_m * rng) * self.config.pos_sigma_rows / rows
            measurements.append((det, np.asarray(world["p"]), yaw_from_quat(world["q"]), sigma))
```

这里的变量 `world` 是检测经估计相机位姿变换后的坐标，不是通过 World State API 偷读的真值。看变量名时仍要沿数据来源判断。

## 5. phase0-misnamed：改的是报告类别，不是物理资产

同一 `_detections` 函数通过下面一行决定报告名称。显式映射优先；未配置映射的类别还可能按检测噪声配置混淆。

[本地源码：steward/src/steward/world/sim.py:1266](../../steward/src/steward/world/sim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/sim.py#L1266-L1273)

```python
            label = p.misnames.get(category, category)
            if category not in p.misnames and category in p.confusion and rng.random() < p.confusion_prob:
                label = str(rng.choice(p.confusion[category]))
            seen.add(part)
            det = {"category": label, "confidence": round(float(0.9 - 0.05 * rng_m / p.max_range), 3),
                   "pose": {"p": noisy_p, "q": noisy_q}, "size": size, "range": rng_m,
                   "color": "clear" if alpha < 0.5 else color, "camera": sensor["id"]}
            holes = self._screw_holes(ent, links)
```

默认映射文件包括 `table = "dinner table"` 与 `box = "picture"`。它改变检测文字，物体几何和 World 身份没有因此改变。`phase0-misnamed` 仍进入 Runtime 的 `detections` 分支。

固定脚本 `_find(summary, "table")` 检查的是类别概率里的精确 `table` 键，并没有通用别名翻译。名称混淆下它可能找不到桌子而失败；模型可以查询、观察、通过 `ego_annotate` 标注它判断的类别，但能否判断对需要看实际证据。

`Host.set_phase()` 先检查级别和映射有效，再修改当前配置；缺少映射时拒绝切换并保留现状。

[本地源码：steward/config/misnames.toml:1](../../steward/config/misnames.toml) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/config/misnames.toml#L1-L6)

[本地源码：steward/src/steward/world/server.py:206](../../steward/src/steward/world/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/server.py#L206-L226)

## 6. phase1：从匿名区域到三维对象

`_rgbd_render` 的帧包含 `rgb`、`depth`、匿名 `mask`、相机参数和传感器 `header`。掩码 ID 每帧打乱，既不等于世界实体，也不等于跨帧跟踪 ID。此处默认是模拟器给分割，ER 自己估计类别。

`perception.segments()` 将每块掩码中的深度像素转成点云。焦距由图像高度与垂直视场角计算；相机相对点经过相机旋转和平移转换到估计地图坐标。

[本地源码：steward/src/steward/ego/perception.py:117](../../steward/src/steward/ego/perception.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/perception.py#L117-L138)

```python
    f = (h / 2.0) / math.tan(math.radians(frame["fovy"]) / 2.0)
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    rot = matrix_from_quat(cam_pose["q"])
    origin = np.asarray(cam_pose["p"], float)
    out = []
    for instance in np.unique(mask):
        if instance == 0:
            continue
        ys, xs = np.nonzero(mask == instance)
        d = depth[ys, xs]
        valid = (d > 0.05) & (d < cfg.max_range)
        if int(valid.sum()) < cfg.min_points:
            continue
        u, v, dv = xs[valid].astype(np.float64), ys[valid].astype(np.float64), d[valid].astype(np.float64)
        local = np.stack([dv, -(u - cx) * dv / f, -(v - cy) * dv / f], axis=1)
        measured = local @ rot.T + origin
        above = measured[:, 2] > cfg.floor_cut
        measured = measured[above]
        if len(measured) < cfg.min_points:
            continue
        semantics = None if labels is None else dict(labels.get(int(instance), {})) or None
        # A side or the bottom edge cuts the object off. The top edge does not, when the region
```

理解这几行即可理解反投影：`dv` 是有效深度；`u/v` 是像素；`local` 是相机系三维点；`rot/origin` 是根据机器人自身模型得到的相机位姿。无效、太近、太远或点数不足的区域被排除。

随后 `Estimator.update_rgbd()` 清除机器人身体区域、拟合中心/尺寸/yaw、估计类别概率、关联已有轨迹并融合多视角点。桌面只看到一角、透明杯缺深度或物体互相遮挡，都可能让这些估计不完整。

[本地源码：steward/src/steward/ego/estimator.py:636](../../steward/src/steward/ego/estimator.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/estimator.py#L636-L678)

`category_probs()` 说明 phase1 与 SAM 的分类差异：没有语义标签时依赖几何、颜色等分类；有语义时融合类别得分与形状先验。代码不是简单把一张 mask 当作“已经知道它是杯子”。

[本地源码：steward/src/steward/ego/estimator.py:626](../../steward/src/steward/ego/estimator.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/estimator.py#L626-L633)

```python
        in :meth:`_reclassify_filled_height`."""
        if not semantics:
            return classify(size, bottom, color, invalid_frac, bottom_seen=bottom_seen)
        shape = classify(size, bottom, color, invalid_frac, bottom_seen=bottom_seen, min_prob=0.0)
        cfg = self.config
        fused = fuse_respecting_color(semantics, shape, color, invalid_frac, cfg.semantic_shape_weight,
                                      cfg.semantic_label_floor)
        return shape_over_bottle(fused, shape)
```

## 7. phase1-sam：先补出 mask 和 labels，再进入同一几何链

Runtime 从帧标记发现没有掩码后，进入 `rgbd-segmenter` 模式。它按关键帧策略选择相机，取得完整图与用于融合的降采样图；调用 `_segment()` 填上掩码和标签，再走 `update_rgbd`。

[本地源码：steward/src/steward/ego/runtime.py:393](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L393-L413)

```python
    def _poll_once(self) -> None:
        frame = self.link.sensors()
        if frame.get("imaging") != "rgbd":
            mode = "detections"
        else:
            mode = "rgbd" if frame.get("masks", True) else "rgbd-segmenter"
        # A fast look-around steps farther than the heading window in which a long table is fully
        # inside the head camera, and a border-truncated region does not start a track. Slow the
        # turn only while perception keeps keyframes; fusing every frame already samples that window.
        self.executor._keyframed = mode == "rgbd-segmenter"
        if mode != self.perception_mode:
            with self._lock:
                if self.perception_mode is not None:
                    # The sensors changed kind (a phase switch): objects are perceived afresh with
                    # the new pipeline; what the gripper holds and the running skill are kept.
                    self.estimator.forget_objects()
                self.perception_mode = mode
                self._keyframe = {}
                self._pose_sample = None
                self._still_since = None
        cameras = self._cameras(frame)
```

下一段是两个 RGB-D 分支共享的入口。普通 phase1 每轮对选择的相机取帧；SAM 分支需要关键帧到期，且可能跳过没有必要分割的近距帧。没有可用融合帧时只更新机器人自身状态。

[本地源码：steward/src/steward/ego/runtime.py:414](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L414-L435)

```python
        if mode in ("rgbd", "rgbd-segmenter"):
            due = [c for c in cameras if mode == "rgbd" or self._keyframe_due(frame, c)]
            whole = [decode_rgbd(self.link.rgbd(camera)) for camera in due]
            if mode == "rgbd-segmenter":
                whole = [rgbd for rgbd in whole if not self._idle_near_frame(rgbd)]
            pairs = [(decimated(rgbd, self._perception_rows(rgbd), self.config.depth_join), rgbd) for rgbd in whole]
            unmasked = [pair for pair in pairs if pair[0]["mask"] is None]
            if unmasked and not self._segment(unmasked):
                pairs = [pair for pair in pairs if pair[0]["mask"] is not None]
            frames = [rgbd for rgbd, _whole in pairs]
            with self._lock:
                if self._new_episode(frame):
                    self._restart()
                self._keep_motion_belief()  # what a motion loop reads while this update runs
                if not frames:
                    self.estimator.update_body(frame)
                for rgbd, full in pairs:
                    self.estimator.update_rgbd(rgbd, defer=self._handoff(rgbd, frames))
                    self._look_at_faces(full)
                self._publish_view_scene()
                self._keep_motion_belief()
            return
```

`_segment()` 的服务调用和深度分析可以重叠：RGB 交给 Segmenter，深度用于几何簇；之后进行裁剪放大、配置允许的补漏和区域清理，最终写入 `rgbd["mask"]`、`rgbd["labels"]`。

[本地源码：steward/src/steward/ego/runtime.py:629](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L629-L641)

```python
                with ThreadPoolExecutor(max_workers=len(pairs), thread_name_prefix="depth") as pool:
                    ahead = [pool.submit(self._depth_clusters, rgbd) for rgbd, _whole in pairs]
                    results = self.segmenter.segment_frames(
                        [(rgbd["rgb"], None if whole is rgbd else whole["rgb"]) for rgbd, whole in pairs])
                    views = [future.result() for future in ahead]
                zoomed = self.segmenter.zoom_frames(
                    [(result, rgbd["rgb"], depth, rgbd["fovy"], up_cam, None if whole is rgbd else whole["rgb"])
                     for (rgbd, whole), result, (depth, up_cam, _clusters) in zip(pairs, results, views)],
                    [clusters for _depth, _up_cam, clusters in views])
                for (rgbd, _whole), result, (depth, up_cam, clusters) in zip(pairs, zoomed, views):
                    result = self.segmenter.fill(result, depth, rgbd["fovy"], up_cam, clusters)
                    result = self.segmenter.peel(result, rgbd["rgb"], depth, rgbd["fovy"])
                    rgbd["mask"], rgbd["labels"] = result.mask, result.labels
```

`Segmenter.segment_frames()` 先查缓存；未命中的图片做全图词汇分割，再对支撑面裁剪进行小物体分割。词汇映射、服务、并发、阈值和几何补漏取自配置。这里的并发是分割请求与深度工作的局部安排，不是同时启动四套厨房实验。

SAM 语义分数与几何先验共同参与分类，图像分割并不直接给三维杯子真值坐标。若缺少 Segmenter 或服务失败，Runtime 记录统计和告警，本帧不融合新物体，仍可更新自身状态。旧轨迹暂时还在，并不能证明这次分割成功。

```mermaid
sequenceDiagram
    participant R as Runtime
    participant S as Segmenter / SAM 服务
    participant D as 深度几何分析
    participant E as Estimator
    par 图像分割
        R->>S: segment_frames
        S->>S: 缓存 / 全图 / 支撑面裁剪
        S-->>R: mask 和语义得分
    and 深度分析
        R->>D: 计算深度簇
        D-->>R: 几何候选
    end
    R->>R: zoom / fill / peel
    R->>E: update_rgbd(mask, labels, depth)
    E->>E: 语义 + 形状 / 跟踪与融合
```

[本地源码：steward/src/steward/ego/segmenter.py:429](../../steward/src/steward/ego/segmenter.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/segmenter.py#L429-L481)

[本地源码：steward/src/steward/ego/runtime.py:642](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L642-L658)

### 7.1 运行时切换为什么会丢掉部分对象

`_poll_once()` 比较的是内部 `mode`。模式变化时调用 `forget_objects()`，保留手持对象、清除其他对象，再用新链路重新感知；执行器正在运行的技能被保留。phase0 与 misnamed 都是 `detections`，在二者之间切换不触发这个模式变化分支。

[本地源码：steward/src/steward/ego/estimator.py:4295](../../steward/src/steward/ego/estimator.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/estimator.py#L4295-L4300)

```python
    def forget_objects(self) -> None:
        """Drop every perceived object except the one in the gripper (used when the kind of sensor
        data changes and objects must be perceived afresh)."""
        held = self.tracks.get(self.held_id) if self.held_id else None
        self.tracks = {held.id: held} if held is not None else {}
        self.version += 1
```

所以跨配置比较应分别从初态开始。直接在抓杯子途中切换可以帮助调试，却不能作为四种感知的公平成功率实验。

另需核对部署中的 `STEWARD_SEGMENTER_URL`：WorldSim 的可选 RealSegmenter 路径会改变 RGB-D 掩码来源，与本节机器人侧 SAM 路径是两条不同接线。

[本地源码：steward/src/steward/world/sim.py:1094](../../steward/src/steward/world/sim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/sim.py#L1094-L1120)

## 8. cup_to_table：顶层任务只有这么长

感知分支理解后，回到脚本入口。脚本环顾、读取摘要、找 cup 与 table，调用一次 `_move`，最后返回日志、目标 ID 和摘要。它没有 chores 的三阶段循环、活锁自救或自动清障。

[本地源码：steward/src/steward/mission.py:208](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L208-L216)

```python
def cup_to_table(api: str, timeout_s: float = 180.0) -> dict:
    log = [{"step": "explore", "state": _explore(api, timeout_s)["state"]}]
    summary = call("GET", f"{api}/ego/summary")
    cup, table = _find(summary, "cup"), _find(summary, "table")
    if cup is None or table is None:
        raise MissionFailed(f"after exploring, cup={cup is not None} table={table is not None}")
    log.append({"step": "found", "cup": cup["id"], "table": table["id"], "cupUncertaintyM": cup["uncertaintyM"]})
    _move(api, cup, table, log, timeout_s)
    return {"log": log, "cup": cup["id"], "table": table["id"], "summary": call("GET", f"{api}/ego/summary")}
```

`_find` 并非取摘要中的第一件 cup：它要求存在概率至少 0.5、指定类别概率至少 0.25，再按类别概率和较小位置不确定度选最佳候选。它使用 `categories`，不直接按 `role` 或任意自然语言别名匹配。

[本地源码：steward/src/steward/mission.py:86](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L86-L91)

```python
def _find(summary: dict, category: str, min_probability: float = 0.25) -> dict | None:
    """The most likely object of a category, using the full category distribution so that an
    object briefly mislabelled by perception is still found."""
    cands = [o for o in summary["objects"]
             if o["categories"].get(category, 0.0) >= min_probability and o["existence"] >= 0.5]
    return max(cands, key=lambda o: (o["categories"][category], -o["uncertaintyM"])) if cands else None
```

摘要中的 `e:` ID 是当前跟踪记录；`position` 是估计位置，`uncertaintyM` 是位置不确定度，`on` 是估计支撑关系。它们可随感知变化，不能当作不会更新的世界真值。

## 9. mission._move：抓取和放置是两个作业

这里要读 `mission._move`，不要跳到同名的 `chores._move`。kitchen 的实现先靠近、预测和运行 pick，再为 place 预测和运行，最后重新读摘要确认支撑。

[本地源码：steward/src/steward/mission.py:191](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L191-L205)

```python
def _move(api: str, obj: dict, support: dict, log: list, timeout_s: float) -> None:
    try:
        _approach_to_observe(api, obj, distance=0.9)  # look before moving: fresh look needs the distance
    except MissionFailed:
        pass
    pick = _safe_receipt(api, "pick", {"target": obj["id"]}, obj, log)
    log.append({"step": "pick", "target": obj["id"], "risk": pick["risk"], "message": _run(api, pick, timeout_s)["message"]})
    place = _safe_receipt(api, "place", {"on": support["id"]}, support, log)
    log.append({"step": "place", "on": support["id"], "risk": place["risk"], "spot": place["plan"]["spot"],
                "message": _run(api, place, timeout_s)["message"]})
    simtime_sleep(api, 1.0)
    placed = next((o for o in call("GET", f"{api}/ego/summary")["objects"] if o["id"] == obj["id"]), None)
    if placed is None or placed["on"] != support["id"]:
        where = "lost" if placed is None else f"on {placed['on']} at {placed['position']}"
        raise MissionFailed(f"after placing, {obj['id']} is not on {support['id']} in the ego state ({where})")
```

按顺序跟踪变量：

1. `obj` 与 `support` 最初是摘要中的杯子和桌子。
2. `pick` 是抓取收据，`_run` 返回成功作业后才能继续。
3. `place` 使用抓取后的最新 Ego State 规划桌面可用空间；`plan["spot"]` 是估计坐标下的预测落点。
4. 等 1 秒世界时间，让观测跟进，再按原 `obj["id"]` 找杯子并比较 `on`。

最后一步按原 ID 精确查找。若放下后跟踪重建、杯子换了 Ego ID，即使世界支撑正确也可能在此报 lost；代码没有调用 chores 的 `_landed` 来重关联。`_safe_receipt` 可在预测目标不存在时刷新目标，但不会把 `_move` 中的原对象引用同步替换成新对象。

```mermaid
flowchart TD
    A[obj 杯子 / support 桌子] --> B[尝试靠近观察]
    B --> C[pick 安全收据]
    C --> D[run + wait]
    D --> E[place 安全收据]
    E --> F[run + wait]
    F --> G[等待 1 秒世界时 / 读摘要]
    G --> H{原杯子 ID 的 on 指向桌子?}
    H -->|是| I[脚本返回]
    H -->|否| J[MissionFailed]
```

## 10. 预测怎样成为动作，为什么收据要再检查

`_safe_receipt()` 第一次预测可接受就返回。目标不存在时可刷新再预测；不可行且有可移动障碍时抛 `Blocked`；其余不安全情况先靠近观察，之后 `_predict_until_safe()` 再试。后者最多五次，明确不可行直接失败，始终高风险也失败。

[本地源码：steward/src/steward/mission.py:131](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L131-L140)

[本地源码：steward/src/steward/mission.py:172](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L172-L188)

HTTP 路由把 `/ego/predict` 交给 `EgoRuntime.predict()`。Runtime 以 `ego_state()` 调 ESim，并根据技能风险上限填 `withinRiskLimit`，保存收据及当前 episode 代际信息。

[本地源码：steward/src/steward/ego/runtime.py:1448](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L1448-L1462)

```python
    def predict(self, skill: str, params: dict) -> dict:
        es = self.ego_state()
        if skill == "close":
            # The drawer the robot pulled open is closed by that pull (handle, axis, distance)
            # unless the caller names another: views of the open drawer box it deeper than it is.
            params = {**self.executor.pull_of(str(params.get("target", ""))), **params}
        receipt = self.esim.predict(es, skill, params)
        limit = self.config.max_pick_risk if receipt.get("skill") == "pick" else self.config.max_risk
        receipt["withinRiskLimit"] = receipt["feasible"] and receipt["risk"] <= limit
        receipt["maxRisk"] = limit
        with self._lock:
            self.receipts[receipt["id"]] = receipt
            self._receipt_generation[receipt["id"]] = self._generation
        return receipt

```

ESim 的 `predict()` 按技能分派。`_predict_pick` 检查目标、接近路径、机械臂和抓取计划；`_predict_place` 根据持物与支撑面规划落点及操作路径。它们使用的是 Ego State，不直接读取真实世界杯子的位置。

`EgoRuntime.run()` 再验证控制权、收据是否用过、是否可行、有效期和风险。检查通过才把收据交给执行器。SkillExecutor 按 `pick/place/navigate` 分派到具体运动方法，最终设置作业成功、失败或停止状态。

[本地源码：steward/src/steward/ego/esim.py:721](../../steward/src/steward/ego/esim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/esim.py#L721-L741)

[本地源码：steward/src/steward/ego/esim.py:773](../../steward/src/steward/ego/esim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/esim.py#L773-L795)

[本地源码：steward/src/steward/ego/esim.py:896](../../steward/src/steward/ego/esim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/esim.py#L896-L921)

[本地源码：steward/src/steward/ego/runtime.py:1804](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L1804-L1826)

[本地源码：steward/src/steward/ego/skills.py:284](../../steward/src/steward/ego/skills.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/skills.py#L284-L342)

```mermaid
sequenceDiagram
    participant M as mission / 模型工具
    participant R as Runtime
    participant E as ESim
    participant X as SkillExecutor
    M->>R: predict(skill, params)
    R->>E: 当前 Ego State
    E-->>R: plan / feasible / risk
    R-->>M: 保存后的 receipt
    M->>R: run(receipt ID)
    R->>R: 再次验证
    R->>X: start(skill, receipt)
    M->>R: wait(job)
    X-->>R: 作业终态与 message
    R-->>M: 结果
```

`receipt` 回答“当前计划能不能执行”，`job` 回答“执行到了什么状态”，两者分开记录。拿到 receipt 不能直接记为任务成功。

## 11. 等待失败和取消分别发生在哪里

`_run()` 创建作业，再用 `wait_job` 等待；非 `succeeded` 一律转为 `MissionFailed`。

[本地源码：steward/src/steward/mission.py:159](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L159-L164)

```python
def _run(api: str, receipt: dict, timeout_s: float) -> dict:
    job = call("POST", f"{api}/skill/run", {"receipt": receipt["id"]})
    job = wait_job(api, job["id"], timeout_s)
    if job["state"] != "succeeded":
        raise MissionFailed(f"{receipt['skill']} {job['state']}: {job['message']}")
    return job
```

`wait_job()` 每次用 `/skill/wait` 取状态，同时看墙钟和世界时间，两个预算都耗尽才超时；世界时间长时间不变还有停滞保护。原因是远程图像分割可能让相同的世界动作花更长墙钟时间。

预算耗尽时 `wait_job` 可返回仍是 `running` 的作业，随后 `_run` 失败。**该等待函数不发送停止作业命令**，因此等待结束、HTTP 断开、任务函数失败和技能停止不可混为一谈。要确认取消需要看停止请求与作业终态。

`cup_to_table` 没有内部总恢复循环；找不到目标、技能失败或支撑不符直接向上抛。`cmd_demo` 的工作线程只捕获 `MissionFailed`，不能把其他未捕获异常都描述为受控恢复。模型入口则由模型根据工具结果决定下一步。

[本地源码：steward/src/steward/mission.py:41](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L41-L66)

## 12. 最终真值检查与测试怎样读

脚本完成只是 `ok_mission`，CLI 还独立检查真实世界的杯子支撑关系。

[本地源码：steward/src/steward/cli.py:477](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L477-L486)

```python
                   for r in ws["relations"])
    (run_dir / "overview-final.png").write_bytes(host.sim.render("overview", 800, 600))
    report = {
        "missionCompleted": ok_mission,
        "groundTruthCupOnTable": on_table,
        "wallSeconds": round(time.monotonic() - t0, 1),
        "simSeconds": round(host.sim.time, 1),
        "mission": result.get("log", result),
        "observer": host.observer.report(),
        "egoObjects": [(o["id"], o["category"], o["position"], o["uncertaintyM"], o["existence"])
```

报告包含 `missionCompleted`、`groundTruthCupOnTable`、墙钟和仿真时间、任务日志、Observer 报告、Ego 对象等。退出码为 0 的条件是任务返回且真值支撑正确；两个值要一起看。

[本地源码：steward/src/steward/cli.py:477](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L477-L496)

| 观察到的值 | 对应结论 |
|---|---|
| receipt 安全 | 预测允许执行 |
| job succeeded | 技能执行报告成功 |
| `_move` 返回 | 脚本放置后按原 ID 的 Ego 支撑检查通过 |
| missionCompleted=true | 固定任务函数正常返回 |
| groundTruthCupOnTable=true | 真实杯子由真实桌子支撑 |

`test_cup_to_table_end_to_end` 创建真实 Host、Runtime 和 Ego API，执行 `cup_to_table`，核对世界支撑、Observer leaks、位置误差变化，并确认放置后空手不能再执行 place。它使用直接构造 Host 的默认配置，不是四种感知都运行一次的矩阵测试。

`test_switching_the_phase_level_changes_the_sensors_and_the_robot_follows` 验证检测与 RGB-D 模式切换；它使用 chores 场景，覆盖公共感知接线，不能当作 kitchen 四配置全部成功搬运的证据。本次文档生成没有运行物理任务或远程 SAM 实验。

[本地源码：steward/tests/test_e2e.py:15](../../steward/tests/test_e2e.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/tests/test_e2e.py#L15-L35)

[本地源码：steward/tests/test_phase.py:68](../../steward/tests/test_phase.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/tests/test_phase.py#L68-L102)

## 13. 回到模型路径：代码职责与实际策略

`HarnessChat.send()` 接受任务后记录消息、标记 busy，并启动 `_run()`；后者通过受支持的 DSH profile 运行会话，将首轮上下文和操作员任务送给模型。Host 仅在启用任务下发且机器人会话可用时，把场景任务分配给机器人。

模型工具 `ego_state`、`ego_observe`、`ego_query`、`ego_annotate`、`ego_predict`、`skill_run` 等注册在 `dsh-tool-ego`。`skill_run` 使用预测收据 ID，默认等待结果；它和脚本最终走同一个 Runtime。模型可用这些工具处理名称混淆、补充观察或重新规划，但每种策略是否采用，要看 Session 工具调用记录。

[本地源码：steward/src/steward/world/chat.py:454](../../steward/src/steward/world/chat.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/chat.py#L454-L479)

[本地源码：steward/dsh/packages/dsh-tool-ego/src/index.ts:56](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/dsh/packages/dsh-tool-ego/src/index.ts#L56-L97)

[本地源码：steward/dsh/packages/dsh-tool-ego/src/index.ts:335](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/dsh/packages/dsh-tool-ego/src/index.ts#L335-L347)

### 13.1 发给 LLM 的内容分成哪几层

下面以 `up --scenario phase0-kitchen --phase phase0` 的模型路径作说明，不适用于 `demo` 的固定 Python 任务。内容根据源码整理；提示经过中文概括，所有对象 ID、坐标、风险值、收据和作业编号均为教学示例，不是某轮厨房运行的请求转储或成功记录。

| 内容层 | 从哪里来 | 模型大致收到什么 |
| --- | --- | --- |
| Harness 系统提示与工具说明 | DSH `ego` profile，以及 [Ego bundle](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml) 的 PTC 配置 | 智能体运行规则、`run_code` 用法、可从程序调用的 SDK 及其参数和返回说明 |
| 机器人身份、操作规则与任务 | [robot_brief() / HarnessChat._run()](../../steward/src/steward/world/chat.py) | 单手 Steward 本体说明、共享操作规则、已有能力摘要（若有），以及“操作员任务：把杯子放到桌上。” |
| 历史交互与新增反馈 | 当前会话中已保留的消息、工具结果及插件产生的消息 | 先前观察、预测、执行结果、失败反馈和后续指令；实际保留内容还受 Harness 的上下文处理影响 |
| 模型与请求参数 | 实际加载的 profile、模型配置及请求适配 | provider、model、推理档位等生效设置；具体值须看该轮请求记录，不能从场景名推定 |

`HarnessChat._run()` 在新会话首条消息前拼接完整 brief，并在适用时插入能力库摘要，再接原始任务文本；已有会话的后续操作员消息使用较短的 `操作员任务：` 前缀。机器人 brief 在这里属于提交给 Harness 的用户消息，不应把它与 Harness 自身的 system 提示混为一份源码字符串。HTTP 请求中的最终角色和内容以 provider 适配后的实际请求为准。

### 13.2 首次请求的概念示例

下面按逻辑角色展示输入，省略 SDK 的大量类型声明和与本例无关的共享规则，不表示真实请求只包含这些文字。共享 brief 还含拼图、装配等操作指导，厨房场景不会因此自动执行那些任务。

```text
system：Harness 运行规则与工具 SDK（中文概括）
你是通过 DeepSeek Harness 运行的智能体。
当前 PTC 模式下，直接调用的工具是 run_code。
在程序中用 await tools.工具名(参数) 观察和操作机器人。
run_code 提供 code 和 description。
SDK 说明各工具的参数、结果和使用限制。
程序输出的内容进入后续对话；程序内部取得但未输出的值不会自动展开给模型。

可在程序中使用的部分工具：
- ego_state：读取机器人当前状态估计。
- ego_explore / ego_observe：探索或观察。
- ego_query：按类别或用途查询已感知物体。
- ego_predict：预测动作，取得可行性、风险和收据。
- skill_run / skill_status：执行收据对应动作或读取作业状态。
- report_problem：报告无法自行处理的问题。

user：首轮机器人 brief 与原始任务（中文概括）
你是家用服务机器人 robot-1。
本体是单手 Steward 移动厨房机器人：底盘、升降柱、伸出臂和一个平行爪。
先读已知状态；找不到或不确定时探索、靠近观察。
按 role 和 category 核实杯子与桌子，注意位置不确定性。
每个动作先预测，风险允许后再执行；执行后自查。
有可复用能力时按能力库说明使用，失败时核实并报告。
操作员任务：把杯子放到桌上。
```

这是未通过 `--body` 或 Console 改换本体时的厨房示例；换成 Cobot 后本体说明也会改变。已有能力摘要取决于当前机器人 Harness home，不能把别的实验积累的经验当成本轮必然输入。

### 13.3 第一次观察：模型调用什么，收到什么

模型可以先调用 `run_code`，让程序读取 Ego 摘要。以下是说明调用结构的示例，不是固定策略：

```json
{
  "name": "run_code",
  "arguments": {
    "description": "查看厨房已知物体",
    "code": "var kitchenState = await tools.ego_state({}); console.log(JSON.stringify(kitchenState));"
  }
}
```

`ego_state` 调用 [EgoRuntime.summary()](../../steward/src/steward/ego/runtime.py)，经 Ego 工具返回程序；程序打印的文本再进入对话。假设此时已经观察到杯子、料理台和餐桌，返回内容的节选可能如下。数值与 `e:` ID 均为示意；真实首次观察也可能不包含杯子或桌子，需要后续探索。

```json
{
  "version": 120,
  "t": 12.5,
  "self": {"x": 0.0, "y": -1.8, "yawDeg": 90.0, "holding": null},
  "objects": [
    {
      "id": "e:7",
      "category": "cup",
      "role": "cup",
      "position": [-0.49, 2.17, 0.94],
      "uncertaintyM": 0.012,
      "on": "e:2",
      "existence": 0.98,
      "lastSeenAgoS": 0.4
    },
    {
      "id": "e:4",
      "category": "table",
      "role": "table",
      "position": [0.61, -0.91, 0.38],
      "uncertaintyM": 0.018,
      "affordances": ["support-surface"]
    }
  ]
}
```

这里的 `position` 是机器人估计地图中的米制位置，不是 WCA 的真实物体位姿；`on` 指向 Ego 对象。模型由此选择目标，不能把示例中的 `e:7` 或世界 ID `w:cup-1` 写成通用策略的固定目标。`lastSeenAgoS`、不确定性和身份变化也会影响下一步。

### 13.4 预测与执行怎样成为下一轮输入

确认当前杯子对应 `e:7` 后，模型可以在程序中预测抓取，并输出收据结果：

```javascript
var kitchenPick = await tools.ego_predict({skill: "pick", target: "e:7"});
console.log(JSON.stringify(kitchenPick));
```

[receiptView()](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) 将预测结果整理成工具可见字段。以下只展示字段结构，编号和风险数值是示意，不保证抓取必然可行：

```json
{
  "receipt": "rcpt-1",
  "skill": "pick",
  "feasible": true,
  "risk": 0.08,
  "maxRisk": 0.35,
  "withinRiskLimit": true,
  "issues": []
}
```

预测通过且风险允许后，模型才提交该收据执行；`skill_run` 返回的作业状态和消息也进入后续判断。例如成功时可以收到下面的结果节选：

```json
{"job": "job-1", "skill": "pick", "state": "succeeded", "message": "holding e:7"}
```

这仍不是厨房任务完成。模型还要根据当前感知确认桌子、预测 `place`、执行并检查杯子的最终状态。预测可能返回 `feasible=false`、风险超限或具体拒绝原因；作业也可能失败，或者等待超时但仍在运行。模型接收这些实际结果后决定观察、调整或报告问题，而不是按示例无条件向下执行。

```text
后续某次请求的逻辑组成（不是实际请求体）：
共享 system 提示与 SDK
+ 首轮身份、操作规则和厨房任务
+ 经上下文处理后保留的此前消息
+ 已返回且进入对话的观察、预测、执行结果
+ 本次新增的指令或反馈
→ 模型选择下一动作，例如 place(on=当前桌子的 Ego ID)
```

“再调用 LLM 一步”与“再发一条 Console 用户消息”不同：一次用户任务可以包含许多模型 step，每步工具结果都可能成为后续上下文；同一个 `run_code` 程序也可以顺序完成多个动作。实际顺序和分组由该轮模型决定，不能把这里的分步教学当作系统强制流程。

### 13.5 哪些信息会进入模型，哪些只用于外部观察

| 信息 | 进入模型的条件 | 本例的含义 |
| --- | --- | --- |
| Ego 对象状态、预测和执行结果 | 工具返回并由程序输出进入对话 | 模型据此选择杯子、桌子和动作；程序自行 `.slice()` 截短的输出也只剩截短部分 |
| 相机图像或其他多模态内容 | 经模型可见的工具结果实际附加或被请求引用 | 不能因为 Console 正在显示相机画面，就认为每次 LLM 请求都带着该图 |
| PTC 程序内部中间值 | 程序输出或按工具机制附加后 | 监控端保存的完整子调用结果，可能比模型看到的打印文本更丰富 |
| 世界真值、Observer 关联与独立评分 | 外部诊断和验收单独记录 | 这些不应作为隐藏答案补进机器人请求；第 12 节的 `demo` 世界检查也不是默认模型输入 |

phase0 提供的是理想检测路径，检测先进入 ER 并融合为 Ego 状态；模型并不直接接收整个 `WorldSim` 或全部原始检测数组。模型究竟看到状态文本、图片还是其他内容，取决于当次任务消息、工具程序输出和实际请求。

### 13.6 示例、会话日志与完整请求快照怎样区分

本节根据源码说明请求组成，没有采集新的厨房 Session。此前 Cobot 螺丝板会话中的模型型号、首轮状态、系统提示长度和动作结果不能当作 `phase0-kitchen` 的实际观测。厨房的 provider、model、推理档位、最终消息历史和多模态输入需要在对应运行中确认。

原生 Session 可以保存系统/用户消息、模型回复、工具调用和结果等事件；逐轮最终请求快照还要保存上下文裁剪或压缩、提示合并、工具与多模态适配之后实际发送的完整内容。不能仅凭会话事件完整，就声称第 N 步完整请求体已保存。后续取证按 [steward-e2e 的逐次模型请求约定](../../.agents/skills/steward-e2e/references/recording.md#逐次模型请求与响应) 保存每次请求和响应，并标明重试、部分响应及缺失材料。

### 按问题找代码

| 你的问题 | 先看哪里 |
|---|---|
| 为什么叫 phase0 却走 RGB-D？ | `phases.py`、`cli._host`、`StewardHost.load_episode` |
| 为什么模拟器说 table、机器人却看到 dinner table？ | `misnames.toml`、`WorldSim._detections` |
| 掩码是谁生成的？ | Host mode/masks、`WorldSim.rgbd`、`Runtime._segment` |
| 三维位置从哪来、类别谁判断？ | `perception.segments`、`Estimator.update_rgbd/category_probs` |
| 为什么桌子没被脚本选中？ | `mission._find` 的类别概率与存在阈值 |
| 为什么物理上杯子已放好但脚本说 lost？ | `mission._move` 放置后的精确 ID 检查 |
| 发给 LLM 的提示、状态和历史各有哪些？ | 第 13.1～13.6 节、`HarnessChat._run`、Ego 工具输出 |
| 为什么预测安全却动作失败？ | `Runtime.run`、`SkillExecutor`、作业 message |
| 为什么超时后仍看到动作？ | `wait_job` 是否只返回、是否真正发送 stop |
| 四种感知哪个更好？ | 需要从相同初态分别实测，代码选项本身不提供成功率排名 |

建议回读顺序：先选定实际感知级别，再追踪 cup 和 table 怎样进入摘要；确认脚本如何选中它们，最后沿 receipt、job、Ego 支撑和 World 支撑逐层对照。
