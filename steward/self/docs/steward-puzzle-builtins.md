# Steward 拼图任务的内置支持与代码

本文按当前本地代码说明拼图任务的内置内容。代码块均为对应源文件的节选，省略部分不表示可直接独立运行。本文是实现说明，不是任务成功率报告。

拼图依赖预设场景、专门的任务指令、共享机器人提示中的拼图指导、图案匹配算法，以及通用动作和世界侧评分。系统没有在这些实现中提供一个自动完成全部拼图的固定求解流程：候选分配、操作顺序、工作区选择和失败处理仍需要 EH 或它编写的能力程序完成。

## 1. 预设任务与参数

[authoring/service.py](../../steward/src/steward/authoring/service.py) 中内置猫、长城和狗三个任务。猫和长城为 3×3，狗为 4×4；拼片边长 5.75 cm。桌面大小、盒子离桌端的距离也有预设，其中狗任务使用更大的桌面与不同的盒子位置。这些是人工配置的任务条件。

```python
PUZZLES = {
    "cat": Puzzle("cat.jpg", "猫", 3),
    "greatwall": Puzzle("great-wall.jpg", "长城", 3),
    "dog": Puzzle("dog.jpg", "狗", 4, (1.8, 0.575), 0.45),
}
PUZZLE_PIECE_M = 0.0575
PUZZLE_GAP_M = 0.006  # between the pieces in the box, and between them and its walls
```

## 2. 参考图、拼片和盒子资产

[puzzle_textures](../../steward/src/steward/authoring/service.py) 将原图按网格裁切为拼片纹理，并把完整图印到盒盖上。盒盖中的图案与拼好后的拼图保持相同物理尺度，便于现有匹配工具按同尺度比对。

```python
    image = Image.open(IMAGES / image_file).convert("RGB")
    side = min(image.size)
    step = side // grid
    pieces = [[png_b64(image.crop((c * step, r * step, (c + 1) * step, (r + 1) * step)), 128) for c in range(grid)]
              for r in range(grid)]
    lid_px = 256
    picture_px = round(lid_px * grid * PUZZLE_PIECE_M / lid_m)
    lid = Image.new("RGB", (lid_px, lid_px), PUZZLE_LID_BORDER_RGB)
    margin = (lid_px - picture_px) // 2
    lid.paste(image.crop((0, 0, grid * step, grid * step)).resize((picture_px, picture_px), Image.LANCZOS), (margin, margin))
    return png_b64(lid, lid_px), pieces
```

[printed_board](../../steward/src/steward/assets/generators.py) 把拼片建模为薄的长方体刚体，配置图案、质量、摩擦和可抓取属性。当前任务是方形图片块排列，没有真实异形拼片的凹凸咬合几何。盒子用 `open_box` 的底板与四壁生成，盒盖是可搬动的独立板。

```python
def printed_board(width: float = 0.12, depth: float = 0.12, thickness: float = 0.006, texture: str | None = None,
                  back: list[float] | None = None, mass: float = 0.02, category: str = "board") -> Entity:
    """Thin rigid board with a printed top face (``texture``: base64 PNG, image top towards local
    +y) and a plain back and edges (``back``): a puzzle piece, a box lid, a card."""
    link = Link(id="body", name=category.replace("_", " "),
                geometry={"collision": [primitive("box", [width, depth, thickness], pose([0, 0, thickness / 2]),
                                                  back or CARDBOARD, texture=texture)]},
                inertial=exact({"mass": mass}), material=exact({"friction": 0.8, "fragility": 0.1, "contactTime": 0.005}),
                affordances=[exact("graspable"), exact("flat")])
    return _entity(category, "object", "free", [link])

```

## 3. 初态、地点与任务文本

[puzzle_spec](../../steward/src/steward/authoring/service.py) 内置房间、桌子、盒子、盒盖、机器人初态和拼片初态。拼片在盒内按随机顺序排布，每片初始旋转取 0°、90°、180°、270°；初态并不是任意堆叠。

```python
    rng = np.random.default_rng(seed)
    order = rng.permutation(n * n)
    turns = rng.integers(0, 4, n * n)
    pitch = PUZZLE_PIECE_M + PUZZLE_GAP_M
    middle = (n - 1) / 2
    entities = [
        {"id": "w:room", "asset": "kitchen-room", "at": {"x": 0.0, "y": 0.0}},
        {"id": "w:table-1", "asset": table, "at": {"x": 0.5, "y": -0.6}},
        {"id": "w:box", "asset": f"{name}-box", "on": "w:table-1", "offset": [puzzle.box_from_end_m - table_w / 2, 0.075]},
    ]
    for slot, k in enumerate(order):
        r, c = divmod(int(k), n)
        sr, sc = divmod(slot, n)
        entities.append({"id": f"w:piece-{r}{c}", "asset": f"{name}-piece-{r}{c}", "in": "w:box",
                         "offset": [(sc - middle) * pitch, (middle - sr) * pitch],
                         "yaw": float(turns[slot]) * math.pi / 2})
```

任务文本同样是内置内容，明确给出主题、片数、拼好尺寸、盒盖参照和正面朝上的要求。因此不能将当前任务描述为完全没有任务提示的自主探索。

```python
PUZZLE_TASK = ("餐桌上有一盒拼图，盒盖上印着拼好后的完整图案（{subject}）。盒子上写着：共 {count} 片，"
               "拼好后 {size_cm:.1f} 厘米见方，和盒盖上印的图一样大。打开盒子，把盒子里的拼图块倒在桌上，"
               "再把这些拼图块在桌上拼成和盒盖上一样的图案，拼时每块的图案面都要朝上。")
```

场景生成器将资产、任务文本与目标保存为 `puzzle-cat`、`puzzle-greatwall`、`puzzle-dog`，默认使用 `phase0`。这意味着默认测试并不要求 SAM 从 RGB 自行分割所有拼片；切换到 `phase1-sam` 的结果需另行验证。

```python
        service.compose_scene(spec)
        service.save_scenario({"name": name, "scene": name, "robots": ["w:robot-1"],
                               "task": PUZZLE_TASK.format(subject=puzzle.subject, count=puzzle.grid**2,
                                                          size_cm=puzzle.grid * PUZZLE_PIECE_M * 100),
                               "goal": goal, "phase": "phase0"})
```

场景固定桌子与盒子的位置，任务只要求“在桌上拼”，没有内置完整拼图的绝对中心坐标。摊片区、拼图区、盒子和盒盖暂存区由模型或能力程序根据观测安排。

## 4. 共享机器人 prompt 中的拼图指导

[world/chat.py](../../steward/src/steward/world/chat.py) 的共享机器人提示包含明确的拼图相关指导，不只是“先观察、再执行”这样的通用规则。下面这些内容作为提示文本交给模型，属于操作建议，不是执行器自动实施的流程。

完成前比对参照，不能只检查格位与正反面：

```python
    "执行后用 ego_state 自查结果。宣布完成之前，如果任务要求结果和某个参照图或参照物一致（例如按盒盖图案拼图），"
    "必须用独立证据核对最终状态：把摆好的排列合成图或逐块 ego_match_face 得分与参照比较，相关系数要明显高于随机排列，"
    "达不到就继续修正或调用 reflect，不要只数格位是否占满、正反面是否朝上。完成或无法完成时，用一两句中文向操作员汇报。\n"
    "新视角生成通过 rgbd-video-gen 或 novelanything skill 及其工具调用；明确指定模型时不得替换。"
```

指导如何获得清晰图案、提高匹配采样精度、判断背面和翻面：

```python
    "ego_match_face（找出物体的图案在参考图上的位置和转向；机器人会记住看到过的物体顶面，先走到能看清所有物体的地方，再一次传入全部物体比对；小物体的图案要走近才看得清："
    "ego_inspect 结果的 sourcePx 是顶面在相机图像里的像素宽，带 detailHint 时说明还不够清楚并给出要走到多近，"
    "先按提示走近再看、再比对，不要用看不清的图案硬配；图案比对用 ego_match_face 时把 px 提到 24–32（上限 32），"
    "让相机分辨率真正用到匹配上；卡片、拼图块、照片这类扁平物体可能背面朝上，背面通常是均匀的单一颜色，"
    "判断正反面用 ego_inspect 的 plain（true）或 interiorColors（约 20 以下即背面硬纸板）；"
    "不要用 spread / interiorSpread——桌面光照会让单色背面的 RGB 标准差达到 25–35，看起来像有图案；"
    "拼图块挨着时边缘格还会混进邻块颜色；"
    "判断前先把互相压着的摊开、再走近看清，判定背面朝上的用 place 的 flip 翻过来再比对，侧放用 place 的 roll=π/2）、ego_annotate（标注你认出的物体类别与可供性）"
    "和 ego_predict / skill_run 组合起来，并尽量复用已有的 skill。做成之后用 capability_save 保存："
```

同一提示还要求事先划分主要工作区、倾倒区域与容器暂存区，使用能力库复用程序，并在成功后保存通用技能与 recipe。因此，当前系统已经通过共享提示注入一部分操作经验；这些经验没有全部封装成独立的拼图类别 prompt。

## 5. 感知、外观记忆和图案匹配

[segmentation.toml](../../steward/config/segmentation.toml) 的支撑面裁剪分割词包含 `puzzle piece`、`photo`、`picture`，映射表将 `puzzle piece` 映射为 `puzzle_piece`，将 `photo` 映射为 `picture`。这些配置服务于 `phase1-sam`，不能把它们等同于默认 `phase0` 的感知路径。

[ego/runtime.py](../../steward/src/steward/ego/runtime.py) 提供 `ego_inspect` 对应的顶面外观信息，包括覆盖率、实际图像像素宽度、颜色统计和清晰度提示；`ego_match_face` 则读取机器人观测并记住的顶面，比较拼片与参考图。它不使用世界侧 `w:piece-rc` 的答案编号查目标位置。

工具调用链：

```text
ego_match_face（DSH 工具）
  → EgoRuntimeClient.matchFace
  → POST /ego/match-face
  → prepare_face_match：刷新并复制机器人记住的顶面
  → compute_face_match：统一物理采样尺度
  → perception.match_face：比较平移位置与四种直角旋转
  → 返回 offsetM、turnDeg、placeYawDeg、score 等候选信息
```

对应实现分别在 [DSH 工具](../../steward/dsh/packages/dsh-tool-ego/src/index.ts)、[客户端](../../steward/dsh/packages/dsh-ego-runtime-client/src/index.ts)、[Ego API](../../steward/src/steward/ego/server.py) 与 [runtime](../../steward/src/steward/ego/runtime.py)。

[perception.match_face](../../steward/src/steward/ego/perception.py) 是内置数值算法，尝试四种直角旋转，在参考图上搜索平移位置，以带缺失像素掩码的颜色相关度排序；不是让语言模型自行从颜色网格心算，也没有在这里调用视觉大模型。

```python
    score_maps = []
    reference_fft: dict = {}
    for k in range(4):
        if cancelled is not None and cancelled():
            raise CancelledError("face matching cancelled")
        turned = np.rot90(obj, k)  # counter-clockwise seen from above, row 0 at +y
        h, w = turned.shape[:2]
        if h > ref.shape[0] or w > ref.shape[1]:
            continue
        score_maps.append((_face_score_map(turned, ref, reference_fft), h, w, k))
    reference_fft.clear()
```

Runtime 把匹配的网格位置转换为参考物坐标系中的米制偏移与角度：

```python
            found = match_face(resample_face(rgb, ox, oy), resample_face(ref_rgb, rx, ry), cancelled=cancelled)
            matches = [{"offsetM": [round(float((m["col"] - rx / 2) * ref_size[0] / rx), 3),
                                    round(float((ry / 2 - m["row"]) * ref_size[1] / ry), 3)],
                        "turnDeg": 90 * m["turns"],
                        "placeYawDeg": round(math.degrees(wrap_angle(ref_yaw + m["turns"] * math.pi / 2)), 1),
                        "score": m["score"]} for m in found["matches"]]
```

返回候选不等于完成全局拼图求解。多个拼片可能竞争同一位置，匹配也可能含糊；程序仍需分配格位、处理冲突，并把参考图坐标转换到所选拼图区。`placeYawDeg` 使用度，而放置动作使用弧度。

## 6. 通用操作及针对拼图调过的参数

[ego/esim.py](../../steward/src/steward/ego/esim.py) 负责动作预测，[ego/skills.py](../../steward/src/steward/ego/skills.py) 及本体对应实现负责执行。拼图复用导航、抓取、放置、翻面和倾倒，不是调用一个内置的 `solve_puzzle` 技能。

这些通用能力中也有根据拼图实验调整的参数和逻辑。例如 ESim 的倾倒角度、散落范围余量和倾倒保持时间，会影响把盒内拼片倒到桌上的结果：

```python
    pour_roll: float = 1.9
    # Tipped less, the contents stay in the container: its walls hold them until it is past upright
    # (measured with the puzzle box: at 1.5 rad nothing came out, at 1.75 everything did).
    pour_roll_min: float = 1.7
    pour_check_step: float = 0.1  # roll step at which the whole tip is checked for a continuous motion
    wrist_check_step: float = 0.1  # angular step for a held object's approach, including yaw and roll
    lift_check_step: float = 0.05  # height step at which a grasp's way down and up is checked likewise
    dock_reach_margin: float = 0.04  # a dock lands this far off its pose, and the reach with it
    retract_floor: float = 0.10  # the nearest a tilted tool is checked to come back to (a slide retracts to 0.10)
    retract_step: float = 0.05
    pour_clearance: float = 0.02
    # Poured contents slide up to this many times their largest side beyond the container (measured:
    # 5.75 cm puzzle pieces poured from a box at the rim of a table slid 0.11 m beyond it); the spot
    # keeps that from every edge.
    pour_spill_sizes: float = 2.0
    pour_hold_s: float = 1.5
```

因此需要同时区分“通用接口”与“是否用拼图样例调试过实现”。即使接口不是拼图专用，其默认配置和处理细节也可能包含由拼图实验积累的经验。当前预测及抓放实现不能据此视为已经验证了实机接触抓取或布料操作。

## 7. 世界侧内置正确排列与评分

场景生成器根据原图行列建立每片与右邻、下邻的正确相对位置。3×3 共 12 条相邻约束，4×4 共 24 条。正确排列在世界侧评估中是已知的，但不应交给 Ego 求解。

```python
    constraints = []
    for r in range(n):
        for c in range(n):
            if c + 1 < n:
                constraints.append({"a": f"w:piece-{r}{c}", "b": f"w:piece-{r}{c + 1}", "offset": [PUZZLE_PIECE_M, 0.0]})
            if r + 1 < n:
                constraints.append({"a": f"w:piece-{r}{c}", "b": f"w:piece-{r + 1}{c}", "offset": [0.0, -PUZZLE_PIECE_M]})
    goal = {"kind": "relative-poses", "entities": [f"w:piece-{r}{c}" for r in range(n) for c in range(n)],
            "constraints": constraints, "tolerance": {"positionM": 0.03, "yawDeg": 15.0}, "upright": True}
```

[world/goals.py](../../steward/src/steward/world/goals.py) 使用世界真实位姿逐条检查 XY 相对位置、相对朝向与正面朝上条件，并把通过的约束连接成组。当前位置容差为 3 cm，朝向容差为 15°；正面朝上的判断使用顶面法线与竖直方向夹角小于 20°。

完成条件是最大连通组覆盖全部拼片，代码不是直接要求所有相邻约束全部通过：

```python
largest = max(groups.values()) if groups else 0
return {"kind": "relative-poses", "satisfied": satisfied, "total": len(goal["constraints"]),
        "largestGroup": largest, "entities": len(entities), "complete": largest == len(entities),
        "errors": errors}
```

该评分不直接比较最终渲染图像，也没有在此检查绝对拼图区、桌面归属或相对高度误差。任务 prompt 中的“在桌上拼”和“按参照核验”不等于这些条件都已进入这个评分函数。严格评测需要明确区分机器人自查、世界侧 `complete` 和额外验收条件。

## 8. 能力库与测试中内置的内容

[dsh-tool-ego-capabilities](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts) 内置的是保存、列出和取回能力程序的机制。提示要求先查询已有 recipe，没有则编写程序，并在成功后保存参数化技能与 recipe。某次运行是否已有拼图 recipe 取决于它使用的能力库，不能把历史运行中保存的程序当作所有环境默认自带的求解器。保存程序也不会训练模型权重。

[test_puzzle.py](../../steward/tests/test_puzzle.py) 包含预设场景、资产、观测、动作与目标相关验证；[test_face_matching.py](../../steward/tests/test_face_matching.py) 检查匹配算法。场景定义的测试明确固定了三个拼图的片数与约束数量：

```python
def test_every_puzzle_is_a_scenario_at_phase0_with_an_arrangement_goal(kitchen_root):
    for name, pieces in (("puzzle-cat", 9), ("puzzle-greatwall", 9), ("puzzle-dog", 16)):
        scenario = _scenario(kitchen_root, name)
        assert scenario["phase"] == "phase0" and scenario["goal"]["kind"] == "relative-poses"
        ids = {e["id"] for e in scenario["sceneState"]["entities"]}
        assert {"w:box", "w:lid", "w:table-1"} <= ids and sum(i.startswith("w:piece-") for i in ids) == pieces
        side = math.isqrt(pieces)
        assert len(scenario["goal"]["constraints"]) == 2 * side * (side - 1)
        assert f"共 {pieces} 片" in scenario["task"]
```

这些测试验证系统组件与预设条件，不等于语言模型能稳定完成整项任务。本文仅静态核对实现，未重新运行测试或拼图实验。

## 9. 内置支持与模型职责对照

| 系统已内置 | 仍由模型或能力程序决定 |
| --- | --- |
| 图片裁切、拼片与盒盖生成、场景初态 | 识别当前哪些观测对象对应盒子、盒盖与拼片 |
| 任务模板与拼图相关操作提示 | 根据当前状态制定实际步骤，处理提示未覆盖的情况 |
| 顶面外观记忆、检查与匹配算法 | 处理候选歧义、全局格位冲突与观测不足 |
| 抓放、翻面、倾倒、动作预测与控制 | 选择对象、动作顺序、停靠位、工作区和实际落点 |
| 世界侧正确相邻关系与评分 | 依据机器人侧证据自查，不读取隐藏答案 |
| 能力程序保存与复用机制 | 编写、修正、调用与维护具体程序 |

新增任务的整体模块分工见[新增任务类别与模块分工](steward-new-task-modules.md)，拼图调用流程展开见[拼图流程图](puzzle-greatwall-流程图.md)。
