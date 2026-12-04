# phase0-chores 代码走读

这是一份从入口走到实际动作、再走到验收的阅读教程。你只需要理解 Python 函数、字典、循环和异常；读完应能沿调用关系找到“下一步由谁决定、位置如何算出、失败在哪处理、成功由谁确认”。建议先读第 1～3 节建立执行框架，再读三个业务阶段，最后看恢复和验收。

本文按当前工作区源码摘录关键片段；片段保留原文，未展开的调用会给出源码入口。图中的简化步骤用于解释代码，不是一次实际任务的运行记录。本次只生成和检查文档，没有启动机器人家务任务。

完整业务流程见 [phase0-chores 流程说明](phase0-chores-流程图.html)。这里集中解释代码怎样实现这些步骤。

## 1. 先确定读哪条执行路径

同一场景有两种编排方式。理解这个区别，才能知道 `chores.py` 是否真的在你的任务调用栈里。

| 你怎样发任务 | 谁决定下一步 | 本文怎样阅读 |
|---|---|---|
| 在控制台向 Ego 发自然语言任务 | DSH 中的模型根据观察和工具结果决定 | 先理解公共动作链，再看第 11 节模型入口 |
| 运行专用 `steward chores` 命令 | `chores()` 按固定阶段调用 `Chores` 方法 | 从第 2 节一直顺着函数读 |

场景名字叫 `phase0-chores`，但它不意味着强制选中 Phase 0 感知；场景定义未指定 `phase`，普通 CLI 的回退配置是 `phase1`。感知配置和“脚本还是模型编排”是两个独立选择，详见原流程说明。

```mermaid
flowchart TD
    A[控制台自然语言任务] --> B[HarnessChat.send / _run]
    B --> C[DSH 模型循环]
    C --> D[ego_state / ego_predict / skill_run 等工具]
    E[专用 chores CLI] --> F[cmd_chores]
    F --> G[chores 主循环]
    G --> H[三个 Chores 阶段方法]
    H --> I[mission 帮助函数]
    D --> J[Ego HTTP API]
    I --> J
    J --> K[EgoRuntime + ESim + 技能执行器]
    K --> L[机器人运动和新的观测]
```

主阅读顺序是 `cli.py → chores.py → mission.py → ego/server.py → ego/runtime.py → ego/esim.py / ego/skills.py`。验收另读 `world/chores_check.py`，不要把验收使用的世界真值当成机器人已有的信息。

## 2. CLI 怎样接线：执行线程与验收回调

从 `cmd_chores(args)` 开始。若指定已有 Ego API，CLI 使用它并通过 WCA 读取真值；否则 CLI 创建 Host、EgoRuntime 和 Ego HTTP 服务。随后定义四类回调：步骤输出、阶段核对、失败输出、接管等待提示。

[本地源码：steward/src/steward/cli.py:741](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L741-L840)

关键接线如下。`mission()` 放在线程里执行，因为自行创建 Host 时，主线程还需要持续调用 `host.pump(0.05)` 驱动物理世界；连接外部服务时则等待工作线程结束。

[本地源码：steward/src/steward/cli.py:802](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L802-L820)

```python
    outcome: dict = {}

    def mission() -> None:
        try:
            outcome["result"] = chores(api_url, args.rounds, on_step=on_step, on_phase=on_phase, on_failure=on_failure,
                                       on_wait=on_wait)
        except MissionFailed as exc:
            outcome["error"] = str(exc)

    worker = threading.Thread(target=mission, name="chores", daemon=True)
    worker.start()
    interrupted = False
    try:
        while worker.is_alive():
            if host is not None:
                host.pump(0.05)
            else:
                worker.join(0.2)
    except KeyboardInterrupt:
```

这里的 `on_phase` 是执行后的观察者：它读取真值并记录结果，不返回放置坐标，也不替执行器求解下一步。

## 3. 主循环：一轮到底是什么

`Chores` 实例保存 `api`、单动作等待预算、`log`、发布到控制台的 `plan`，以及失败历史。它不是神经网络；它是有状态的 Python 编排器。

`chores()` 开始时发布计划、尝试环顾、等待感知积累，然后对每一轮依次执行 `table → sideboard → drawers`。正数 `rounds` 表示有限轮；`rounds <= 0` 使用无限计数器。每个阶段开始前先检查是否有人接管控制。

[本地源码：steward/src/steward/chores.py:682](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L682-L700)

```python
    runner = Chores(api, timeout_s, on_step)
    runner.publish(current="开局：环顾一周，建立对房间的感知")
    runner.log.append({"step": "explore", "state": _safe_explore(api, timeout_s)})
    _settle(api)  # a slow segmenter needs a few frames before there is a room to plan in
    completed = []
    streak: dict[str, tuple[str, int]] = {}
    failures = 0  # consecutive failed phases, whatever their reasons
    escaped = False
    for index in (range(rounds) if rounds > 0 else itertools.count()):
        runner.publish(round=index + 1, status={phase: "pending" for phase in PHASES})
        for phase in PHASES:
            _wait_for_control(api, on_wait)
            runner.publish(status={phase: "active"}, state="running", current=f"开始：{PHASE_NAMES[phase]}")
            try:
                {"table": runner.arrange_on_table, "sideboard": runner.stack_on_sideboard,
                 "drawers": runner.swap_drawers}[phase]()
            except (MissionFailed, HttpError, OSError) as exc:
                message = str(exc)
                runner.publish(status={phase: "failed"}, state="recovering", difficulty=f"{PHASE_NAMES[phase]}：{message}")
```

字典中的值是绑定到 `runner` 的方法，最后的 `[phase]()` 才执行其中一个。阶段函数正常返回后，主循环把该阶段记为 `done`，追加到 `completed`，再调用 `on_phase`。因此 `completed` 记录的是方法完成，和真值验收是两套记录。

```mermaid
flowchart TD
    A[环顾 / 等待感知] --> B[新一轮：三个阶段 pending]
    B --> C[等待人工交还控制]
    C --> D[当前阶段 active]
    D --> E[调用对应阶段函数]
    E -->|正常返回| F[done / completed 追加]
    F --> G[on_phase：独立核对真值]
    G --> H{还有阶段或下一轮?}
    H -->|有| C
    H -->|有限轮结束| I[返回 completed 和 log]
    E -->|抛异常| J[失败分支：有限轮退出或持续循环恢复]
```

## 4. 先读数据：机器人怎样找到对象

`_summary()` 读取 `/ego/summary`。你会反复遇到这些字段：

| 字段 | 在这条流程中的用途 |
|---|---|
| `id`，例如 `e:12` | 当前 Ego 跟踪对象 ID，可能因轨迹合并或重建而变化 |
| `role` / `category` / `categories` | 场景角色、类别及类别概率；`_objects` 优先按角色筛选 |
| `existence` | 排除低可信存在的对象，常用门槛是 0.5 |
| `position` / `yawDeg` | Ego 估计的位置和朝向，用于布局和导航 |
| `extentM` / `sizeM` | 估计尺寸，用于占地面积和间距 |
| `on` | Ego 估计的支撑对象，用于判断桌面、碗内或抽屉内 |
| `lastSeenAgoS` | 最近一次看到的时间，餐具筛选默认只接受 45 秒以内 |

“按大小”具体由 `_area` 定义为水平占地面积，不是高度或容积。布局宽度则取水平尺寸的较大值。

[本地源码：steward/src/steward/chores.py:81](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L81-L103)

```python
def _area(obj: dict) -> float:
    e = obj["extentM"] or obj["sizeM"]
    return e[0] * e[1]


def _width(obj: dict) -> float:
    e = obj["extentM"] or obj["sizeM"]
    return max(e[0], e[1])


def tableware(summary: dict) -> list[dict]:
    """Tableware tracks ordered from the smallest to the largest footprint.

    Things that cost a pick per round and never yield are left out: what lies on the floor (a flat
    thing on the floor read as a bowl or plate is a mat or a marker), what has not been seen for a
    while (a track outlives the view it came from), and what stands on nothing (a cup at table
    height with no support under it is a corner of a wall or the edge of a leg). When no support
    surface has been read at all, nothing is supported, and then all of them are kept rather than
    none."""
    items = [o for cat in TABLEWARE for o in _fresh_objects(summary, cat) if _bottom(o) >= FLOOR_LEVEL_M]
    supported = [o for o in items if o.get("on") is not None]
    return sorted(supported or items, key=_area)

```

`tableware()` 还排除底部低于 0.15 米的候选；如果有带支撑关系的候选，优先只保留它们，否则保留所有通过过滤的候选。这些规则降低误识别影响，但不保证五件餐具都被正确看到。

`_confirmed(role)` 对家具先检查角色和置信度：没有角色时搜索房间或靠近概率候选；置信度低时靠近观察再判断。重试耗尽时，若已存在该角色的对象，即使置信度仍低也可返回；若始终没有则失败。

[本地源码：steward/src/steward/chores.py:326](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L326-L373)

`_refresh()` 解决的是另一件事：选中物体后，导航过程中它的 Ego ID 可能变化。它先找原 ID，再按附近位置和同角色重关联；大件家具还允许用附近大尺寸对象找回。找不到就抛 `MissionFailed`，不会把旧 ID 永久当作有效对象。

[本地源码：steward/src/steward/mission.py:94](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L94-L123)

## 5. table：从面积顺序算到桌面落点

`arrange_on_table()` 先确认桌子、靠近观察、等待更新，再取得按面积升序排列的餐具。若其中至少两件明确在桌上，就只排列这些桌上物体；否则使用过滤后的候选。少于两件时阶段失败。

[本地源码：steward/src/steward/chores.py:409](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L409-L437)

```python
    def arrange_on_table(self) -> list[str]:
        table = self._confirmed("table")
        # Plan the row only after a close look: a transparent glass is not detected in every frame.
        _approach_to_observe(self.api, table, distance=1.3)
        simtime_sleep(self.api, 2.0)
        s = _settle(self.api, seconds=25.0)
        table = _refresh(self.api, table)
        items = tableware(s)
        # The task is to arrange what stands on the table. When at least two pieces are seen
        # resting on it, those are the row — a fragment of the tabletop's edge that happens to
        # read as a bowl has no support and stays out.
        on_table = [o for o in items if o.get("on") == table["id"]]
        if len(on_table) >= 2:
            items = on_table
        if len(items) < 2:
            raise MissionFailed(f"only {len(items)} pieces of tableware are known")
        offsets = row_offsets([_width(o) for o in items])
        order = []
        for obj, x in zip(items, offsets, strict=True):
            obj = _refresh(self.api, obj)
            order.append(obj["id"])
            spot = _world(table, _offset(table, x, TABLE_ROW_Y))
            if obj["on"] == table["id"] and math.dist(obj["position"][:2], spot) < 0.03:
                continue
            self._doing(f"把{describe(obj)} 放到餐桌第 {len(order)} 位")
            self._clearing("table", lambda o=obj, xy=spot: _move(self.api, o, _place_at(self.api, table, xy),
                                                                  table, self.log, self.timeout_s))
            self._step("table", f"{describe(obj)} → 餐桌第 {len(order)} 位", object=obj["id"])
        return order
```

把这段拆成三步看：先算整排布局，再把局部偏移换成世界位置，最后对每件物体执行搬运。物体已经在桌上、且距离目标小于 3 厘米时，直接跳过。

### 5.1 间距怎样计算

`row_offsets` 把整排的“物体宽度总和 + 间隙总和”居中。假设三件物体宽度为 `[0.10, 0.20, 0.30]` 米，间隙为 `0.05` 米，返回中心坐标 `[-0.30, -0.10, 0.20]` 米。注意这是一个解释布局的三件物体例子，不是场景里五件餐具的真实尺寸。

[本地源码：steward/src/steward/chores.py:110](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L110-L117)

```python
def row_offsets(widths: list[float], gap: float = ROW_GAP) -> list[float]:
    """Centres of a row of items with the given widths, centred on 0."""
    total = sum(widths) + gap * (len(widths) - 1)
    out, x = [], -total / 2
    for w in widths:
        out.append(x + w / 2)
        x += w + gap
    return out
```

### 5.2 为什么要做两次坐标转换

`_offset(table, x, TABLE_ROW_Y)` 将排布方向映射到估计桌面的水平长边；`TABLE_ROW_Y = 0.18` 是横向偏移。`_world` 用桌面位置和 yaw 把偏移变成固定的世界目标点。调用 `_place_at` 时又刷新桌面，再用 `_local` 把这个固定点转换到最新桌面坐标系。

这样，即使两次观测中的桌面估计朝向发生变化，计划仍指向原先选定的位置；它没有直接读取 World State 的正确坐标。

[本地源码：steward/src/steward/chores.py:127](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L127-L144)

```python
def _world(support: dict, offset: list[float]) -> list[float]:
    yaw = math.radians(support["yawDeg"])
    c, s = math.cos(yaw), math.sin(yaw)
    return [support["position"][0] + c * offset[0] - s * offset[1], support["position"][1] + s * offset[0] + c * offset[1]]


def _place_at(api: str, support: dict, xy: list[float]) -> dict:
    """Place params for a fixed world spot on a support, in the support's current frame (a fitted box
    may turn half way round between views; the spot must not move with it)."""
    current = _refresh(api, support)
    return {"on": current["id"], "offset": [round(v, 4) for v in _local(current, xy)]}


def _local(support: dict, xy: list[float]) -> tuple[float, float]:
    yaw = math.radians(support["yawDeg"])
    dx, dy = xy[0] - support["position"][0], xy[1] - support["position"][1]
    c, s = math.cos(-yaw), math.sin(-yaw)
    return c * dx - s * dy, s * dx + c * dy
```

## 6. 公共搬运链：预测收据不是动作结果

三个阶段都复用 `chores._move()`。它通常先靠近物体，再刷新对象 ID；为 `pick` 取得安全预测收据、运行并等待；之后才为 `place` 预测和执行。一次完整搬运包含两个技能作业。

```mermaid
sequenceDiagram
    participant C as Chores._move
    participant M as mission helpers
    participant R as EgoRuntime
    participant S as ESim
    participant X as SkillExecutor
    C->>M: _safe_receipt(pick, target)
    M->>R: POST /ego/predict
    R->>S: predict(ego_state, skill, params)
    S-->>R: feasible / risk / plan / issues
    R-->>M: 保存后的 receipt + withinRiskLimit
    C->>M: _run(receipt)
    M->>R: POST /skill/run：receipt ID
    R->>R: 检查控制权、可行性、有效期、风险和是否用过
    R->>X: start(skill, receipt)
    X-->>M: 通过 wait 读取作业结果
    M-->>C: succeeded 才正常返回
    C->>M: 对 place 重复预测、运行、等待
```

### 6.1 预测失败怎样处理

`_safe_receipt()` 第一次预测安全就直接返回；若目标 ID 不存在，尝试刷新；若不可行且有可移动障碍，抛 `Blocked` 交给上层清障；其余不安全情况先靠近观察，再调用 `_predict_until_safe` 重试。

[本地源码：steward/src/steward/mission.py:131](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L131-L140)

[本地源码：steward/src/steward/mission.py:172](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L172-L188)

ESim 根据当前 Ego State 生成导航、抓取、放置、开关抽屉等计划。它评估的是可执行性和风险；得到 `withinRiskLimit=True` 不等于物理动作已发生。

[本地源码：steward/src/steward/ego/esim.py:721](../../steward/src/steward/ego/esim.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/esim.py#L721-L741)

### 6.2 收据怎样变成真实作业

HTTP 路由将 `/ego/predict`、`/skill/run`、`/skill/wait` 分别转交运行时。`EgoRuntime.run` 会再次检查收据，拒绝复用、过期、不可行或超风险的收据，再启动执行器。执行器按技能分派到 `_drive`、`_pick`、`_place`、`_open`、`_close` 等方法，并更新作业状态。

[本地源码：steward/src/steward/ego/server.py:142](../../steward/src/steward/ego/server.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/server.py#L142-L152)

[本地源码：steward/src/steward/ego/runtime.py:1804](../../steward/src/steward/ego/runtime.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/runtime.py#L1804-L1826)

[本地源码：steward/src/steward/ego/skills.py:284](../../steward/src/steward/ego/skills.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/ego/skills.py#L284-L342)

[本地源码：steward/src/steward/mission.py:159](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L159-L164)

```python
def _run(api: str, receipt: dict, timeout_s: float) -> dict:
    job = call("POST", f"{api}/skill/run", {"receipt": receipt["id"]})
    job = wait_job(api, job["id"], timeout_s)
    if job["state"] != "succeeded":
        raise MissionFailed(f"{receipt['skill']} {job['state']}: {job['message']}")
    return job
```

`wait_job` 按切片等待，预算同时参考墙钟和世界时钟：两者都用完才判超时，世界时钟长期不动还会触发停滞保护。它可能返回仍为 `running` 的作业，随后 `_run` 把非 `succeeded` 状态转为失败。**这段等待逻辑本身没有发送停止作业的请求**，所以“等待超时”和“底层动作已取消”要分开看。

[本地源码：steward/src/steward/mission.py:41](../../steward/src/steward/mission.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/mission.py#L41-L66)

### 6.3 放下以后怎样继续追踪

`_move` 放置后等待 0.8 秒世界时间，再调用 `_landed()` 找回物体。优先找同 ID；ID 改变时按角色、尺寸和目标附近位置匹配；暂时找不到时，返回一个把位置改到预期落点的对象记录，供后续刷新。

这个兜底记录代表“后续要去哪里重新找”，不代表新观测已经证实成功，更不代表世界验收已通过。

[本地源码：steward/src/steward/chores.py:147](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L147-L199)

## 7. sideboard：用 below 变量构造支撑链

`stack_on_sideboard()` 先确认餐边柜。碗按占地面积降序排列，其余餐具另成一组。布局槽位只为“最大碗的底座 + 每个非碗餐具”分配，不会给每只碗分配独立台面位置。

核心变量是 `below`：第一只碗落在餐边柜，后续每只碗落在前一只碗上，然后将 `below` 更新为刚放好的碗。

[本地源码：steward/src/steward/chores.py:453](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L453-L475)

```python
        slot = iter(offsets)
        below = None
        for bowl in bowls:
            bowl = _refresh(self.api, bowl)
            if below is None:
                offset = next(slot)
                if bowl["on"] != board["id"]:
                    spot = _world(board, _offset(board, offset, 0.0))
                    self._doing(f"把{describe(bowl)} 放到餐边柜上作叠放底座")
                    was = bowl
                    bowl = self._clearing("sideboard", lambda b=bowl, xy=spot: _move(
                        self.api, b, _place_at(self.api, board, xy), board, self.log, self.timeout_s))
                    self._step("sideboard", f"{describe(was)} → 餐边柜（叠放底座）", object=bowl["id"])
            else:
                below = _refresh(self.api, below)
                if bowl["on"] != below["id"]:
                    self._doing(f"把{describe(bowl)} 叠进{describe(below)}")
                    was = bowl
                    bowl = self._clearing("sideboard", lambda b=bowl, u=below: _move(
                        self.api, b, {"on": u["id"]}, u, self.log, self.timeout_s))
                    self._step("sideboard", f"{describe(was)} → 叠进{describe(below)}",
                               object=bowl["id"])
            below = bowl
```

假设碗依次是大、中、小，目标支撑关系就是 `大碗.on = 餐边柜`、`中碗.on = 大碗`、`小碗.on = 中碗`。`below = bowl` 使循环自然生成这条链。

若当前关系已经正确就跳过对应搬运。其余杯具直接放到餐边柜；已经在该台面上的杯具也会跳过，不会为了重新对齐布局而强制搬一次。

```mermaid
flowchart LR
    A[按面积降序的碗] --> B[最大碗放餐边柜台面]
    B --> C[below = 最大碗]
    C --> D[中碗放 below 上]
    D --> E[below = 中碗]
    E --> F[小碗放 below 上]
    F --> G[其余杯具直接放台面]
```

## 8. drawers：先记录成员，再分三批搬运

`swap_drawers()` 是最适合完整读的一段。记餐边柜抽屉为 A、柜子抽屉为 B、餐边柜台面为 T：

[本地源码：steward/src/steward/chores.py:518](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L518-L533)

```python
    def swap_drawers(self) -> None:
        """Exchange the contents of the sideboard and cabinet drawers. Only the pulled-out part of a
        drawer can take an object, so one drawer never holds both sets: the sideboard drawer's items
        wait on the sideboard top while the cabinet's move across."""
        board, cabinet = self._confirmed("sideboard"), self._confirmed("cabinet")
        a = self._open(board)
        a_items = _contents(_summary(self.api), a)
        b = self._open(cabinet)
        b_items = _contents(_summary(self.api), b)
        a_items = [self._transfer(item, board, f"暂放到{describe(board)} 台面上") for item in a_items]
        for item in b_items:
            self._transfer(item, a, f"从柜子的抽屉移到餐边柜的抽屉 {a['id']}")
        for item in a_items:
            self._transfer(item, b, f"从台面移到柜子的抽屉 {b['id']}")
        self._clearing("drawers", lambda: self._close(b))
        self._clearing("drawers", lambda: self._close(a))
```

按执行顺序追踪集合：

| 时点 | A 抽屉 | B 抽屉 | 暂存台面 T |
|---|---|---|---|
| 记录开局成员 | A0 | B0 | 不含 A0 |
| 第一批 A0 → T | 空 | B0 | A0 |
| 第二批 B0 → A | B0 | 空 | A0 |
| 第三批 A0 → B | B0 | A0 | A0 已搬离 |

这里 `a_items` 是先记录的 A0，搬到台面后用 `_transfer` 返回的新对象记录替换；它不会临时把 B0 误加入 A0。`_contents` 按面积从大到小列出抽屉物品，减少小物件先占住可用位置的问题。

`_open_once()` 先走到家具正面，再从家具附近找 Ego 抽屉对象；估计开度不足 0.2 米才尝试打开。交换后先关 B、再关 A；`_close()` 估计开度小于 0.05 米会跳过。

注意两种 ID：动作层把抽屉作为独立 Ego 对象；世界验收把它表示为“家具实体 + drawer link”。不能直接把两者的 ID 当作同一个字段比较。

[本地源码：steward/src/steward/chores.py:248](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L248-L261)

[本地源码：steward/src/steward/chores.py:491](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L491-L516)

## 9. 失败怎样逐层向上处理

先在最近的处理层寻找原因，再看主循环，能减少把所有失败都理解为“模型没想对”的情况。

| 层次 | 处理方式 | 到此还解决不了时 |
|---|---|---|
| `_move` 抓取 | 对 missed / not closing / re-plan 等失败最多尝试两次 | 抛给业务阶段 |
| `_safe_receipt` 预测 | 刷新未知 ID、靠近观察、再次预测 | 抛不可行、风险或障碍错误 |
| `_clearing` 障碍 | 搬开收据给出的可移动障碍，每次调用最多清两个 | 继续抛 `Blocked` |
| `chores()` 阶段 | 有限轮失败退出；持续循环执行恢复与活锁判断 | 自救后仍无进展时告警等待 |

抓取尝试中的靠近观察失败会被局部容忍，因为机器人还可从当前位置观察和预测；它不等于已经忽略了抓取或放置失败。

### 9.1 有限轮为什么不会一直自救

主循环异常分支先发布 `failed / recovering` 并调用失败回调，然后检查 `rounds > 0`；有限轮直接重新抛出异常，尚未走到 `recover()`。因此 CLI 的失败提示文字虽然说“恢复后继续”，也不能据此认定有限轮实际执行了恢复。

[本地源码：steward/src/steward/chores.py:701](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L701-L720)

```python
                if on_failure is not None:
                    on_failure(index, phase, message)
                if rounds > 0:
                    raise
                _wait_for_control(api, on_wait)
                runner.note_failure(phase, message)
                runner.recover(message)
                sig = _signature(phase, message)
                previous, count = streak.get(phase, ("", 0))
                streak[phase] = (sig, count + 1 if sig == previous else 1)
                failures += 1
                if streak[phase][1] < LIVELOCK_REPEATS and failures < len(PHASES):
                    continue
                why = (f"「{PHASE_NAMES[phase]}」连续 {streak[phase][1]} 次因同一原因失败" if streak[phase][1] >= LIVELOCK_REPEATS
                       else f"连续 {failures} 个阶段失败、没有任何进展")
                streak, failures = {}, 0
                diagnosis = runner.diagnose()
                if not escaped:
                    escaped = True
                    runner.publish(state="escaping", difficulty=f"疑似活锁：{why}，先自救。\n自我诊断：{diagnosis.text}\n最近一次：{message}")
```

持续循环模式才会继续：先尝试放下手持物品；错误包含感知缺失关键词时重新环顾；记录规范化失败原因。某阶段同类原因重复两次，或连续三个阶段失败，会触发活锁处理。

第一次达到阈值调用 `escape()`：尝试移动离开障碍、巡游观察点、重建观察。它返回“是否能移动”，主循环不会把这个返回值当作业务验收成功。再次达到阈值且中间没有阶段完成时，发布 `waiting-operator`，告警等待确认或 180 秒到期，然后循环还可能继续。

```mermaid
flowchart TD
    A[阶段抛异常] --> B{rounds 为正数?}
    B -->|是| C[重新抛出 / 结束有限任务]
    B -->|否| D[记录失败 / recover]
    D --> E{重复失败达到阈值?}
    E -->|否| F[进入后续阶段]
    E -->|是| G{尚未自救?}
    G -->|是| H[escape 后继续]
    G -->|否| I[发布告警并等待]
    I --> J[确认或等待到期]
    J --> F
    H --> F
```

`diagnosis.py` 将失败日志和 Ego 摘要按规则归类、生成说明。此脚本路径的诊断不是另一次隐藏的模型推理。计划发布失败只记日志并继续；`/ego/plan` 是控制台进度信息，不是动作执行凭证。

[本地源码：steward/src/steward/chores.py:546](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L546-L586)

[本地源码：steward/src/steward/chores.py:647](../../steward/src/steward/chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/chores.py#L647-L667)

[本地源码：steward/src/steward/diagnosis.py:148](../../steward/src/steward/diagnosis.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/diagnosis.py#L148-L171)

## 10. 世界验收怎样与执行结果分开

回到 `cmd_chores.on_phase()`：阶段函数结束后读取 World State 和真实尺寸，按阶段调用对应检查，追加布尔值。这个回调没有对 `ok=False` 抛异常，也不执行纠正动作。

[本地源码：steward/src/steward/cli.py:781](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L781-L795)

```python
    def on_phase(index: int, phase: str) -> None:
        time.sleep(0.5)
        scene, boxes = truth()
        if phase == "table":
            ok, detail = check_table(scene, boxes)
        elif phase == "sideboard":
            ok, detail = check_sideboard(scene, boxes)
        else:
            ok, detail = check_swap(drawers_before["contents"], scene)
            drawers_before["contents"] = drawer_contents(scene)
        results.append(ok)
        print(f"[第 {index + 1} 轮] {PHASE_NAMES[phase]}完成  World State {'确认' if ok else '不一致'}：{detail}  {stamp()}",
              flush=True)

    def on_failure(index: int, phase: str, message: str) -> None:
```

三个检查分别验证什么：

| 检查 | 核心条件 | 阅读时需要知道的局限 |
|---|---|---|
| `check_table` | 全部目标餐具直接支撑在桌上，沿桌子方向的位置顺序与真实占地面积顺序一致，任一端开始都可以 | 未单独验证横向共线、等间距和杯具直立 |
| `check_sideboard` | 真实尺寸由大到小的碗形成逐级支撑链，其余杯具直接在台面上 | 未把整体美观和倾斜角作为单独指标 |
| `check_swap` | 两侧成员集合精确交换，且抽屉滑动量不超过 0.02 米 | 看的是成员身份和物理开度，不是仅看数量 |

动作关闭判断使用 Ego 估计的 0.05 米，真值验收使用 0.02 米；前者跳过动作时，后者仍可能判失败。执行与验收条件并不等价。

[本地源码：steward/src/steward/world/chores_check.py:91](../../steward/src/steward/world/chores_check.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/chores_check.py#L91-L103)

```python
def check_swap(before: dict[str, set[str]], scene: dict) -> tuple[bool, str]:
    """The sideboard and cabinet drawers exchanged their contents and both are closed."""
    after = drawer_contents(scene)
    board, cabinet = _of(scene, "sideboard")[0], _of(scene, "cabinet")[0]
    swapped = after.get(board, set()) == before.get(cabinet, set()) and after.get(cabinet, set()) == before.get(board, set())
    closed = drawers_closed(scene)

    def names(s: set[str]) -> str:
        return "、".join(sorted(e.removeprefix("w:") for e in s)) or "空"

    detail = f"餐边柜抽屉：{names(after.get(board, set()))}；柜子抽屉：{names(after.get(cabinet, set()))}"
    return swapped and closed, detail + ("" if closed else "；抽屉没有关好")
```

最终 `allConfirmedByWorldState` 还要求任务结束条件成立；有限轮必须收到 `3 * rounds` 个阶段核对结果，而且所有结果都为真。`on_failure` 会刷新抽屉基准成员集合；抽屉阶段核对后也更新基准，所以它核对的是最新基准到本次结束的交换。

可以用四级含义理解日志：`withinRiskLimit` 是预测可接受，作业 `succeeded` 是技能执行报告成功，阶段 `done` 是业务函数返回，`allConfirmedByWorldState` 是 CLI 汇总世界检查。它们各自回答不同的问题。

[本地源码：steward/src/steward/cli.py:828](../../steward/src/steward/cli.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/cli.py#L828-L840)

## 11. 如果是控制台自然语言任务，代码从哪里不同

自然语言任务进入 `HarnessChat.send()`：记录消息、置 busy、在线程里启动 `_run()`。后者通过受支持的 DSH profile 启动模型会话，已有会话时传入 session ID，然后把任务文本写入该会话。它不会自动调用 `Chores.arrange_on_table()`。

[本地源码：steward/src/steward/world/chat.py:291](../../steward/src/steward/world/chat.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/chat.py#L291-L309)

[本地源码：steward/src/steward/world/chat.py:454](../../steward/src/steward/world/chat.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/src/steward/world/chat.py#L454-L477)

模型工具注册在 `dsh-tool-ego/src/index.ts`。`ego_state` 返回摘要，`ego_predict` 生成预测收据，`skill_run` 使用收据执行动作；模型根据这些返回结果选下一步。它们和脚本最终都到达 Ego HTTP API 与同一个运行时。

所以 `chores.py` 能帮助理解业务算法和公共技能链，但不能把其中固定的排序、三批交换或失败次数，直接当成一次模型会话必然采用的策略。要确认模型实际怎样做，需再读对应会话工具调用记录。

[本地源码：steward/dsh/packages/dsh-tool-ego/src/index.ts:56](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/dsh/packages/dsh-tool-ego/src/index.ts#L56-L69)

[本地源码：steward/dsh/packages/dsh-tool-ego/src/index.ts:175](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/dsh/packages/dsh-tool-ego/src/index.ts#L175-L225)

[本地源码：steward/dsh/packages/dsh-tool-ego/src/index.ts:335](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/dsh/packages/dsh-tool-ego/src/index.ts#L335-L347)

## 12. 带着三个问题回读代码

1. **为什么看到 `e:12`，下一次却变成 `e:19`？** 跟踪可能重建。沿 `_refresh → _landed` 读重关联；不要把记录变化直接解释成世界里多了一个物体。
2. **为什么显示阶段完成，结果却不一致？** 沿阶段正常返回、`publish(done)`、`on_phase` 读。业务方法结束后还要核对世界；核对失败不会自动回滚。
3. **为什么失败后还继续，或反而直接退出？** 先看编排方式，再看 `rounds`。脚本有限轮、脚本持续循环和模型会话分别有自己的控制逻辑。

现有测试可帮助对照意图：`test_row_offsets_space_items_by_width_around_the_centre` 对应排布公式；`test_drawer_contents_are_carried_largest_first` 对应搬运顺序；`test_a_round_without_progress_triggers_self_rescue_then_a_diagnosed_operator_alert` 对应活锁升级。

`test_one_chores_round_is_confirmed_by_world_state` 会创建 Host、Runtime 和 Ego API，顺序执行三个阶段，逐阶段用世界真值断言，并检查 observer 的 leaks 为零。它覆盖的是测试中的固定场景和感知配置，不等于所有感知条件、所有模型会话都会完成任务。本次文档生成没有重新运行这些物理任务测试。

[本地源码：steward/tests/test_chores.py:325](../../steward/tests/test_chores.py) · [GitHub 对应行](https://github.com/kason-huang/steward/blob/1fc1634bdb03a3d2b2f669961be2bf5d2b5c32c6/steward/tests/test_chores.py#L325-L351)

### 阅读结束后的定位表

| 你要理解或修改的行为 | 优先打开 |
|---|---|
| 阶段顺序、轮数、失败继续条件 | `chores.py` 的 `chores()` |
| 桌面对象筛选与布局 | `tableware`、`row_offsets`、`arrange_on_table` |
| 碗的套叠顺序 | `stack_on_sideboard` |
| 抽屉成员交换 | `swap_drawers`、`_contents`、`_transfer` |
| 对象丢失、轨迹 ID 变化 | `mission._refresh`、`chores._landed` |
| 可行性、风险、路径和落点预测 | `ego/esim.py` |
| 收据检查与技能启动 | `EgoRuntime.predict / run` |
| 真正的运动执行与失败状态 | `ego/skills.py` |
| 世界检查条件和最终退出码 | `world/chores_check.py`、`cmd_chores` |
| 模型实际选择了什么动作 | `world/chat.py`、Ego 工具注册、具体会话日志 |
