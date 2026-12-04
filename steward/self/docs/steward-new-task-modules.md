# Steward 新增任务类别与模块分工

本文说明 Steward 新增任务类别时需要补充的系统内容，以及任务 prompt、操作地点和完成判断分别归属哪个模块。以拼图和玩具装配的现有代码说明模块分工，并以叠衣服作扩展对照；叠衣服相关内容是待评估方向，不代表已经实现。本文是模块职责参考，玩具装配例子区分任务要求、已有实现与验证缺口。

## 摘要与目录

现有模块划分能够覆盖玩具装配，但新增类别还需要检查工具参数接入、感知信息来源、预测与执行的一致性，以及评分是否覆盖任务的全部要求。场景能生成、工具能预测，并不等于机器人已经能完成整项任务。

- [新增任务需要补充什么](#新增任务需要补充什么)
- [模块图](#模块图)
- [任务需要专门的 prompt 吗](#任务需要专门的-prompt-吗)
- [操作地点在哪里指定](#操作地点在哪里指定)
- [代码位置对应](#代码位置对应)
- [新增场景的实现步骤](#新增场景的实现步骤)
- [运行时序](#运行时序)
- [实例：玩具装配](#实例玩具装配)
- [新增类别的完整性检查](#新增类别的完整性检查)

## 新增任务需要补充什么

新增任务需要检查场景与资产、感知与状态、操作能力、任务描述和完成判断，还要检查工具接口与启动入口、执行反馈和验证覆盖。已有能力直接复用，只有不足的模块才需要扩展。换一张拼图主要涉及资产与配置；从拼图扩展到叠衣服，可能同时涉及物理仿真、状态表达、动作预测、控制与评分。任务描述无法补足系统缺少的物理或操作能力。

| 系统部分 | 拼图 | 玩具装配 | 叠衣服 |
| --- | --- | --- | --- |
| 场景与资产 | 拼片、参考图、盒子、桌面与初始摆放 | 飞机与汽车零件、孔位、螺丝、螺丝刀、两张桌子及说明书和成品图 | 衣物、操作台、初始展开或堆叠状态，以及可变形布料仿真 |
| 感知与状态 | 拼片身份、图案、位置、朝向、正反面 | 零件类别、位姿、孔位及其来源；固定状态还需单独表达 | 衣物轮廓、角点、边缘、折叠与遮挡状态；现有刚体位置描述可能不足 |
| 操作能力 | 抓取、翻面、搬运、精确摆放、图案匹配 | 复用抓取和翻转，扩展孔位对齐放置；拧紧固定不能由摆放替代 | 抓住布料局部、提起、展开、对齐、折叠和释放，可能需要双臂协同 |
| 任务描述 | 按哪张参考图拼、在哪里拼、有什么限制 | 按说明装车和飞机、逐件固定、螺丝刀朝下、车身翻侧 | 叠哪件衣服、叠成什么样、放在哪里 |
| 完成判断 | 图案与拼片相对位置、朝向、正反面 | 当前只评结构件相对位姿；未覆盖螺丝固定与装配顺序，见下文 | 折叠后的轮廓、尺寸、对齐程度与最终位置 |

## 模块图

下图表示新增任务内容的模块归属和运行时主要信息流。世界侧维护仿真真实状态并独立评分；机器人侧使用自身观测和明确标注的先验理解、执行任务，不能从评分规则中读取答案。图中的传感器输出包括理想检测模式；该模式与从 RGB-D 图像识别孔位不是同一种能力。

```mermaid
flowchart TB
    subgraph TASK["任务定义"]
        S["Scenario<br/>场景、资产、初始摆放、本体"]
        T["任务描述 / task prompt<br/>目标、操作地点、限制条件"]
        G["目标配置<br/>完成条件、容差、指定区域"]
    end

    subgraph WORLD["Steward 世界侧"]
        A["资产库<br/>几何、外观、物理属性"]
        W["WSim 世界仿真<br/>刚体、关节、接触<br/>叠衣服需扩展布料支持"]
        SEN["传感器输出<br/>RGB-D 或理想检测、关节与夹爪反馈"]
        J["独立目标评分<br/>根据世界实际状态判断完成"]
        A --> W
        W --> SEN
        W --> J
    end

    subgraph EGO["Ego 机器人侧"]
        subgraph EH["EH：理解与编排"]
            P["任务规划<br/>理解目标、选择操作区域"]
            C["能力库<br/>可复用方法与操作程序"]
            P <--> C
        end

        subgraph ER["ER：感知、预测与执行"]
            PER["感知与状态估计<br/>识别对象、位姿、任务状态"]
            ES["ES 自我态<br/>保存观测、融合估计与标注先验"]
            PRE["ESim / 动作预测<br/>检查可达性、碰撞与风险"]
            SK["技能与控制<br/>抓取、放置、翻面<br/>按需扩展布料与双臂操作"]
            PER --> ES
            ES --> PRE
            PRE --> SK
        end

        ES -->|"状态与证据"| P
        P -->|"经 Ego 工具接口传入技能、对象、位置参数"| PRE
        SK -->|"执行反馈"| P
    end

    S --> A
    S --> W
    T --> P
    G --> J
    SEN --> PER
    SK -->|"控制命令"| W
    J --> R["实验结果与失败分析"]
    P -->|"机器人完成判断"| R
```

## 任务需要专门的 prompt 吗

每个任务需要明确目标和约束，但通常不必为每个任务重写一套系统 prompt。任务输入与操作经验可以分成三层：

- 通用规则：观察环境、动作前预测、执行后检查，以及失败时停止或调整，跨任务复用。
- 任务描述：说明这次处理哪个对象、达到什么状态、在哪里完成及有哪些限制，由任务定义提供给 EH。
- 类别经验：拼图匹配、衣物折叠等方法，放进可复用技能或能力程序；确有需要时提供类别操作说明。当前玩具装配的类别说明写在共享机器人 brief 与任务描述中，并未由这两个提交写入能力库。

例如，“把操作台上的蓝色毛巾对折两次，放到收纳篮里”表达目标与约束，不必在任务 prompt 中写死每一步关节动作。系统仍需要能够观察折叠状态、执行布料操作并判断结果。

当前拼图使用共享的 `PUZZLE_TASK` 模板，填入图案主题、片数和拼好尺寸，并要求打开盒子、倒出拼片、参照盒盖拼好及图案面朝上。猫、长城和狗共用此模板，见[拼图任务定义](../../steward/src/steward/authoring/service.py)。当前拼图还依赖图案检查与匹配等工具支持，不能据此认为任意新类别只需换一句指令。

## 操作地点在哪里指定

操作地点分别涉及场景条件、任务要求和实际动作规划，不一定需要在 prompt 中给出精确坐标。

| 地点要求 | 对应模块与处理方式 |
| --- | --- |
| 场景实际摆放 | Authoring / Scenario 配置桌子、物体、机器人初态及可用空间 |
| 任意合适位置都可以 | EH 根据 ES 选择平整、空闲、可达的区域，ER 预测并执行动作 |
| 必须在某张桌子上操作 | 任务描述通过可观察的名称或特征指定，例如“白色操作台”；机器人根据感知找到它 |
| 必须在指定区域完成 | 场景提供可辨认区域或标记，任务描述表达区域要求，世界侧评分检查最终位置 |

机器人执行时使用自身感知建立的对象引用与位置估计，不应通过任务 prompt 获得世界侧隐藏的物体真值 ID、位姿或答案。

当前拼图指令要求“在桌上拼”，没有规定精确拼图区；世界侧 `relative-poses` 目标主要检查拼片之间的相对位置、朝向与正面朝上要求。如果增加“必须拼在桌面右侧指定区域”的要求，还需要相应的区域信息与评分支持，仅在 prompt 中写地点不能保证评估覆盖该要求。

## 代码位置对应

以下路径用于定位现有实现。新增任务不一定修改所有文件，具体取决于现有能力是否足够。

| 添加或扩展内容 | 主要位置 |
| --- | --- |
| 场景、初始摆放、任务描述及目标配置 | [authoring/service.py](../../steward/src/steward/authoring/service.py) |
| 物体资产与物理实现 | [assets/](../../steward/src/steward/assets/)、[scene/](../../steward/src/steward/scene/)、[world/](../../steward/src/steward/world/) |
| 感知与状态表达 | [priors.py](../../steward/src/steward/ego/priors.py)、[classify.py](../../steward/src/steward/ego/classify.py)、[runtime.py](../../steward/src/steward/ego/runtime.py)、[segmenter.py](../../steward/src/steward/ego/segmenter.py)、[estimator.py](../../steward/src/steward/ego/estimator.py) |
| EH 组合配置与工具参数接入 | [Ego bundle](../../steward/dsh/packages/dsh-bundle-ego/cordis.patch.yml)、[dsh-tool-ego](../../steward/dsh/packages/dsh-tool-ego/src/index.ts) |
| 共享机器人操作说明 | [world/chat.py](../../steward/src/steward/world/chat.py) 的 `ROBOT_BRIEF_BODY` |
| 场景选择与启动入口 | [cli.py](../../steward/src/steward/cli.py)、[launch-desktop.sh](../../steward/scripts/launch-desktop.sh)、[launch-desktop.ps1](../../steward/scripts/launch-desktop.ps1) |
| 技能、动作预测与控制 | [skills.py](../../steward/src/steward/ego/skills.py)、[esim.py](../../steward/src/steward/ego/esim.py)、[planner.py](../../steward/src/steward/ego/planner.py)，以及本体对应实现 |
| 能力经验的保存与复用 | [dsh-tool-ego-capabilities](../../steward/dsh/packages/dsh-tool-ego-capabilities/src/index.ts) |
| 独立完成判断 | [world/goals.py](../../steward/src/steward/world/goals.py) |

新增类别时，先确认机器人能否观察任务状态、现有动作能否完成操作，以及系统能否独立判断结果。这三项具备后，任务描述主要负责表达目标、地点与限制。拼图现有工具与执行流程的展开说明见[拼图流程图](puzzle-greatwall-流程图.md)。

## 新增场景的实现步骤

下面先以提交 [`67dfe71839`](https://github.com/hengliao1972/steward/commit/67dfe71839dfb27c8a4ca8194e0149f405fb81e7) 中首次加入的 `toy-assembly` 为例，再用 `steward_bot` 完成 `phase0-kitchen` 说明已有能力充足时如何复用。该提交完成了场景、资产、孔位感知、工具参数和对孔放置；它没有实现螺丝紧固物理或完整拧紧技能。后续代码调整了任务顺序并继续扩展装配能力，因此本节在涉及该提交时明确写“提交版本”，涉及当前仓库时写“当前代码”。

### 工程接入分十步

新增一种可运行任务通常需要完成下面十步。已有模块能够直接表达新任务时，可以复用而不修改；但仍应逐步确认输入、输出和验证证据。

#### 对照一：`toy-assembly`

| 步骤 | 要做什么 | `toy-assembly` 的做法 | 实现细节（结合代码） | 主要代码 | 该步的可验证结果 |
| --- | --- | --- | --- | --- | --- |
| 1. 定义任务与验收范围 | 写清对象、顺序、地点、限制和完成条件；区分给机器人的任务文字与世界侧评分 | `TOY_ASSEMBLY_TASK` 描述两套玩具和逐件装配；`toy_assembly_goal()` 定义结构件相对位姿 | **实现手段：**人工编写任务文字，并用 Python 字典声明验收规则；规则按结构件之间的相对位置和朝向计算结果。<br>**代码过程：**`TOY_ASSEMBLY_TASK` 保存给机器人的自然语言任务，`save_scenario()` 写入 `task`；`toy_assembly_goal()` 另外生成 8 个结构件、6 条相对位姿约束，保存在世界侧 `goal`，不把目标真值交给机器人。<br>**模块：**Authoring（任务定义与保存）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`TOY_ASSEMBLY_TASK`、`toy_assembly_goal()`、`save_scenario()` | [authoring/service.py](../../steward/src/steward/authoring/service.py) | 场景记录同时含 `task`、`goal`、`phase` 和机器人列表；任务文字不泄露世界真值坐标 |
| 2. 建立资产模板 | 为每类新物体定义尺寸、几何、质量、摩擦和可供性 | 用 box/cylinder 生成机身、机翼、起落架、车身、车轮、螺丝和螺丝刀 | **实现手段：**直接用 Python 代码生成资产：用 box、cylinder 等基础几何拼出零件，代码同时指定尺寸、颜色、质量和摩擦。当前这些零件不经过模型生成服务或外部 3D 模型下载；房间、桌子和机器人也调用已有程序化生成器。<br>**代码过程：**`TOY_ASSEMBLY_ASSETS` 将发布名映射为 `(generator, params)`；`create_asset()` 经 `GENERATORS[generator](**params)` 调用 `airplane_fuselage()`、`airplane_wing()`、`airplane_landing_gear()`、`car_body()`、`car_wheel()`、`toy_screw()` 和 `electric_screwdriver()`。函数用 box/cylinder、质量、摩擦和 link 拼成 `w:template` Entity；房间、桌子与机器人复用已有 generator，资产在本地程序生成。<br>**模块：**Assets（程序化建模）与 Scene（实体数据）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`TOY_ASSEMBLY_ASSETS`、`create_asset()`；[assets/generators.py](../../steward/src/steward/assets/generators.py)：`GENERATORS`、各零件 generator、`_entity()`；[scene/schema.py](../../steward/src/steward/scene/schema.py)：`Entity`、`Link`、`primitive()` | [assets/generators.py](../../steward/src/steward/assets/generators.py) | 每个 generator 返回合法 `Entity` 模板，并在 `GENERATORS` 中注册 |
| 3. 表达任务语义 | 把后续感知和动作需要的语义放到资产上，而不是只画外观 | `_hole()` 画深色孔标记；`_hole_affordance()` 写入 `{screw-hole: {id, p}}` | **实现手段：**在代码生成的零件上同时添加深色圆柱几何标记和孔位坐标数据；孔的可见外观与供程序读取的语义数据分别保存。<br>**代码过程：**`_hole(p)` 给零件几何添加深色圆柱标记；`_hole_affordance(id, p)` 给 link 写入 `{screw-hole: {id, p}}`，`p` 以米表示零件局部坐标。几何标记负责外观，结构化 affordance 供 phase0 检测读取；它们不建立螺纹或刚性连接。<br>**模块：**Assets（零件几何与 affordance）。<br>**文件 / 函数：**[assets/generators.py](../../steward/src/steward/assets/generators.py)：`_hole()`、`_hole_affordance()` | [assets/generators.py](../../steward/src/steward/assets/generators.py) | 零件既有可见孔标记，也有零件坐标系中的孔 ID 和位置；二者都不等于紧固状态 |
| 4. 生成说明材料 | 生成机器人可观察的说明书和成品参考图 | Pillow 在构建时生成四张 720×720 PNG，再用 `printed_board` 制成薄板资产 | **实现手段：**用 Pillow 的文字、矩形、圆等绘图操作直接生成说明书和成品示意图，再把 PNG 纹理贴到代码生成的薄板上。<br>**代码过程：**`airplane_manual_texture()` / `car_manual_texture()` 调用 `_text_sheet()`，成品图函数直接用 Pillow 绘图；四张 720×720 图片经 `_png_b64_image()` 编码为 base64 PNG，再由 `_publish_sheet()` 调用 `printed_board(texture=...)`，生成 24 cm 见方的薄板 Entity 并发布。<br>**模块：**Authoring（绘图）与 Assets（纹理薄板）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`_text_sheet()`、四个 `*_texture()`、`_png_b64_image()`、`_publish_sheet()`；[assets/generators.py](../../steward/src/steward/assets/generators.py)：`printed_board()` | [authoring/service.py](../../steward/src/steward/authoring/service.py) 的 `_text_sheet()`、四个 `*_texture()` 和 `_publish_sheet()` | 场景中的 `manual`、`picture` 实体带纹理；图片不是预存的外部模型文件 |
| 5. 编排场景布局 | 指定房间、桌子、零件、机器人和初始位姿，先放支撑物再放其上的物体 | `toy_assembly_spec()` 建立两张桌子、25 个实体和 workshop 区域；`on` 与 `offset` 表示桌面摆放 | **实现手段：**用 Python 字典列出每个实体、资产引用和摆放参数；布局器复制模板并计算世界位姿，形成一份完整 SceneState。<br>**代码过程：**`toy_assembly_spec()` 列出房间、两张桌子、零件、四张图板和机器人，共 25 个实例；桌子用 `at` 指定世界位置，零件用 `on` 指定支撑物、`offset` 指定支撑物局部偏移。`compose_scene()` 读取资产版本，`_placement_pose()` 求支撑物 OBB 顶面并转换位置，`instantiate()` 将模板复制成独立 `w:` 实例。<br>**模块：**Authoring（布局解析）与 AssetLibrary（实例化）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`toy_assembly_spec()`、`compose_scene()`、`_placement_pose()`；[assets/library.py](../../steward/src/steward/assets/library.py)：`AssetLibrary.get()`、`instantiate()` | [authoring/service.py](../../steward/src/steward/authoring/service.py) 的 `toy_assembly_spec()`、`compose_scene()` 和 `_placement_pose()` | 所有引用的资产已发布，实体 ID 唯一，支撑物先于被支撑物出现 |
| 6. 构建、校验并发布 | 生成资产版本，组合场景，做静态与物理检查，保存场景和 scenario | `build_toy_assembly()` 调用 `create_asset()`、`publish_asset()`、`compose_scene()` 和 `save_scenario()` | **实现手段：**用 MuJoCo 实际编译并短时仿真验证模板和布局；用 SHA-256 标识模板内容，以 JSON 文件保存版本、世界实例及任务配置。<br>**代码过程：**`build_toy_assembly()` 先发布 10 类基础资产，再发布 4 类图板；`validate_template()` 做单体 MuJoCo 校验，`publish_asset()` 按模板 JSON 的 SHA-256 保存版本及预览。`compose_scene()` 再检查完整布局的穿插与沉降，通过后写 scene；`save_scenario()` 保存 task、goal、phase 和 robots。<br>**模块：**Authoring、Assets（校验与版本库）、Scene（仿真编译）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`build_toy_assembly()`、`publish_asset()`、`check_scene()`；[assets/validator.py](../../steward/src/steward/assets/validator.py)：`validate_template()`；[assets/library.py](../../steward/src/steward/assets/library.py)：`template_hash()`、`AssetLibrary.publish()`；[scene/mjcf.py](../../steward/src/steward/scene/mjcf.py)：`build_mjcf()` | [authoring/service.py](../../steward/src/steward/authoring/service.py) | 模板通过校验；场景无明显初始穿插，仿真沉降 1 秒时自由物体位移不超过检查阈值；生成 `scenes/toy-assembly.json` 和 `scenarios/toy-assembly.json` |
| 7. 接入启动入口 | 让 CLI、桌面选择器和按需构建目录都能找到场景 | 注册 `BUILTIN_SCENARIOS["toy-assembly"]`，增加 `build-toy-assembly` 命令和桌面选择项 | **实现手段：**通过注册表把场景名绑定到构建函数；CLI 和桌面选择器传递场景名，首次加载缺少文件时自动执行 Python builder。<br>**代码过程：**`BUILTIN_SCENARIOS` 保存 builder、spec 和目录任务；CLI 的 `cmd_build_toy_assembly()` 支持显式构建。运行时 `StewardHost.scenario_for()` 先调用 `ensure_scenario()`，缺少内置 scenario 时执行 builder，再加载 sceneState；桌面脚本把用户选项转换为场景名。<br>**模块：**CLI、Authoring（内置注册）、World Host、桌面启动器。<br>**文件 / 函数：**[cli.py](../../steward/src/steward/cli.py)：`cmd_build_toy_assembly()`、`cmd_up()`；[authoring/service.py](../../steward/src/steward/authoring/service.py)：`BUILTIN_SCENARIOS`、`ensure_scenario()`；[world/server.py](../../steward/src/steward/world/server.py)：`StewardHost.scenario_for()`；[launch-desktop.sh](../../steward/scripts/launch-desktop.sh)、[launch-desktop.ps1](../../steward/scripts/launch-desktop.ps1) | [authoring/service.py](../../steward/src/steward/authoring/service.py)、[cli.py](../../steward/src/steward/cli.py)、[launch-desktop.sh](../../steward/scripts/launch-desktop.sh)、[launch-desktop.ps1](../../steward/scripts/launch-desktop.ps1) | `steward up --scenario toy-assembly` 首次使用时可按需构建；桌面启动器可以选择并打开该场景 |
| 8. 贯通感知与 ES | 让世界传感器输出任务所需信息，让机器人状态保存信息并标明来源 | 理想检测从资产 affordance 输出 `screwHoles`；Estimator 融合观测，缺少观测时从类别先验补孔位 | **实现手段：**phase0 从世界模型读取类别、包围盒和孔位，再添加观测噪声；机器人用 Estimator 融合检测。没有孔位观测时按类别查已知孔位表，并明确标为先验。<br>**代码过程：**`WorldSim._screw_holes()` 从检测到的零件 affordance 提取孔位，写进 detection.screwHoles；`Estimator._remember_screw_holes()` 保存到 track。`_track_entity()` 有检测值时标 `observed`，否则查询 `priors.SCREW_HOLES` 标 `prior`；Runtime 将孔位公开给 `ego_state` / `ego_observe`。RGB-D 路径套用类别先验不代表看到了孔。<br>**模块：**World Sensors → Ego Estimator → Ego Runtime。<br>**文件 / 函数：**[world/sim.py](../../steward/src/steward/world/sim.py)：`_detections()`、`_screw_holes()`；[ego/estimator.py](../../steward/src/steward/ego/estimator.py)：`_remember_screw_holes()`、`_track_entity()`；[ego/priors.py](../../steward/src/steward/ego/priors.py)：`SCREW_HOLES`、`screw_holes()`；[ego/runtime.py](../../steward/src/steward/ego/runtime.py)：`observe()`、`_screw_holes_view()` | [world/sim.py](../../steward/src/steward/world/sim.py)、[ego/estimator.py](../../steward/src/steward/ego/estimator.py)、[ego/priors.py](../../steward/src/steward/ego/priors.py)、[ego/runtime.py](../../steward/src/steward/ego/runtime.py) | `ego_observe` 和 `ego_state` 能返回孔位；调用方可区分 `observed` 与 `prior`，并知道 `p` 位于零件坐标系 |
| 9. 贯通工具、预测与执行 | 在工具 schema 中声明参数，转发到 ER，让 ESim 和技能执行器采用一致的放置含义 | `ego_predict` 接收 `alignTo`、`hole`、`alignHoles`；ESim 计算孔对孔的平移与 yaw；技能执行放置计划 | **实现手段：**先用几何变换计算两组孔应如何平移和转动，再做可达性、风险等检查生成计划；技能执行器按计划发送运动命令，释放时采用配合放置判据。<br>**代码过程：**`dsh-tool-ego` 声明并转发 `alignTo`、`hole`、`alignHoles`；`ESim._place_hole_align()` / `_mate_offset_yaw()` 用两零件局部孔位求平面 offset 和 yaw，生成 receipt.plan。`EgoRuntime.run()` 检查收据可行性、期限与风险后启动技能；`SkillExecutor` 按计划运动，配合放置用 `mate` 释放判据。<br>**模块：**DSH Ego 工具 → Ego Runtime → ESim → Skills。<br>**文件 / 函数：**[dsh-tool-ego/src/index.ts](../../steward/dsh/packages/dsh-tool-ego/src/index.ts)：`ego_predict` 工具参数；[ego/runtime.py](../../steward/src/steward/ego/runtime.py)：`predict()`、`run()`；[ego/esim.py](../../steward/src/steward/ego/esim.py)：`_place_hole_align()`、`_mate_offset_yaw()`；[ego/skills.py](../../steward/src/steward/ego/skills.py)：`_place()`、`_over_support()` | [dsh-tool-ego](../../steward/dsh/packages/dsh-tool-ego/src/index.ts)、[ego/esim.py](../../steward/src/steward/ego/esim.py)、[ego/skills.py](../../steward/src/steward/ego/skills.py) | 工具参数进入收据和执行计划；不可达或风险超限时返回问题；可行时 `skill_run` 消费同一份计划 |
| 10. 补验证闭环 | 分别验证资产、感知、计划、执行和评分，并运行完整任务 | 提交版本增加场景、孔位感知、孔位放置和手腕姿态测试；完整拧紧与整局成功仍是缺口 | **实现手段：**用自动化测试构造场景、检测和放置输入并断言输出；用世界真实位姿计算评分。现有用例验证局部能力，完整紧固任务仍缺少实现与验收。<br>**代码过程：**`test_toy_assembly.py` 验证布局、纹理和稳定性；`test_screw_hole_perception.py` 验证检测到 ES 的孔位及来源；`test_place_align_holes.py` 验证孔位对齐计划和释放条件。世界评分复用 `world/goals.py` 的相对位姿评估；这些局部证据不覆盖完整插螺丝、旋拧和固定顺序。<br>**模块：**Tests（局部回归）与 World Goals（独立评分）。<br>**文件 / 函数：**[test_toy_assembly.py](../../steward/tests/test_toy_assembly.py)、[test_screw_hole_perception.py](../../steward/tests/test_screw_hole_perception.py)、[test_place_align_holes.py](../../steward/tests/test_place_align_holes.py)；[world/goals.py](../../steward/src/steward/world/goals.py)：相对位姿评分 | [test_toy_assembly.py](../../steward/tests/test_toy_assembly.py)、[test_screw_hole_perception.py](../../steward/tests/test_screw_hole_perception.py)、[test_place_align_holes.py](../../steward/tests/test_place_align_holes.py)、[world/goals.py](../../steward/src/steward/world/goals.py) | 局部测试通过只能证明对应路径；完整任务还需要任务回执、最终观测和独立评分同时成立 |

#### 对照二：`steward_bot` 完成 `phase0-kitchen`

这个场景的任务是“把杯子放到桌上”。它用 `steward_bot` 从操作台拿起杯子并放到餐桌，不需要 `toy-assembly` 的孔位、说明书或紧固机制。十步仍然都要确认，只是多数步骤直接复用已有模块。

| 步骤 | `phase0-kitchen` 要做什么 | 新增还是复用 | 实现细节（结合代码） | 对应代码 | 该步的可验证结果 |
| --- | --- | --- | --- | --- | --- |
| 1. 定义任务与验收范围 | 给机器人一句可观察的任务文字；把端到端成功定义为杯子受餐桌支撑 | 新增场景任务；复用世界关系作为验收证据 | **实现手段：**人工写一句任务文字；端到端测试通过 MuJoCo 接触推导出的支撑关系判断杯子是否已放到餐桌。<br>**代码过程：**`KITCHEN_TASK` 为目录保存“把杯子放到桌上。”；`build_default_kitchen()` 用同一句文字写入 scenario.task。该 scenario 不配置 goal；`test_cup_to_table_end_to_end()` 在执行后读取世界 `supported-by` 关系，独立检查杯子是否受餐桌支撑。<br>**模块：**Authoring（任务定义）与 E2E（任务验收）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`KITCHEN_TASK`、`build_default_kitchen()`、`save_scenario()`；[test_e2e.py](../../steward/tests/test_e2e.py)：`test_cup_to_table_end_to_end()` | `KITCHEN_TASK` 与 `BUILTIN_SCENARIOS["phase0-kitchen"]` 在 [authoring/service.py](../../steward/src/steward/authoring/service.py)，验收在 [test_e2e.py](../../steward/tests/test_e2e.py) | scenario 的 `task` 为“把杯子放到桌上。”；测试最终读到 `supported-by(w:cup-1, w:table-1)`。当前 scenario 没有单独保存 `goal` 字段 |
| 2. 建立资产模板 | 准备房间、操作台、抽屉柜、餐桌、杯、碗、盘和机器人 | 全部复用程序化 generator；`steward_bot` 由底盘、升降、水平伸臂、腕部、理想夹爪和两台 RGB-D 相机组成 | **实现手段：**直接用 Python 代码生成八种场景资产：家具由 box 拼装，杯、碗、盘用 cylinder 表达，机器人由 link、joint 和相机配置组成。构建时调用已有 generator，得到 Entity 模板，随后发布到本地资产库。<br>**代码过程：**`KITCHEN_ASSETS` 映射资产名到 generator 和参数；例如 `cup: (cup, {})` 最终调用 `GENERATORS["cup"](**{})`。`building()`、家具和餐具函数用基础几何生成 Entity，`steward_bot()` 生成底盘、升降、伸臂、腕部、理想夹爪与双 RGB-D 相机；八种直接资产均在本地生成，复用既有代码。<br>**模块：**Assets（复用的程序化建模）与 Authoring（资产清单）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`KITCHEN_ASSETS`、`create_asset()`；[assets/generators.py](../../steward/src/steward/assets/generators.py)：`GENERATORS`、`building()`、`counter()`、`cabinet_with_drawer()`、`dining_table()`、`cup()`、`bowl()`、`plate()`、`steward_bot()` | [assets/generators.py](../../steward/src/steward/assets/generators.py) 的 `building()`、`counter()`、`cabinet_with_drawer()`、`dining_table()`、`cup()`、`bowl()`、`plate()` 和 `steward_bot()` | `KITCHEN_ASSETS` 中的名字都能生成合法模板；场景引用的八种资产均已发布 |
| 3. 表达任务语义 | 让杯子可抓取，让餐桌可作为放置支撑面 | 复用 `graspable` 和 `support-surface` affordance，不增加场景专用字段 | **实现手段：**在资产生成代码中写入可抓取、容器、支撑面等标签；机器人按检测类别从自己的先验表获得对应操作属性。<br>**代码过程：**世界资产的 `cup()` 在 link 上写 `graspable/container`，`dining_table()` 写 `support-surface`。机器人侧独立复用 `priors.CATEGORY_PRIORS`：Estimator 按检测类别为 ES 添加抓取和支撑语义；ESim 据此规划 pick/place，不需要增加厨房专用 affordance。<br>**模块：**Assets（世界语义）与 Ego Priors（机器人知识）。<br>**文件 / 函数：**[assets/generators.py](../../steward/src/steward/assets/generators.py)：`cup()`、`dining_table()`；[ego/priors.py](../../steward/src/steward/ego/priors.py)：`CATEGORY_PRIORS`；[ego/estimator.py](../../steward/src/steward/ego/estimator.py)：`_track_entity()` | [assets/generators.py](../../steward/src/steward/assets/generators.py) 的 `cup()` 与 `dining_table()` | 通用 pick 能选择杯子，通用 place 能把餐桌作为 `on` 目标；不需要螺丝孔或连接状态 |
| 4. 生成说明材料 | 判断任务是否需要说明书、参考图或纹理资产 | 不需要；任务对象和目标家具可由类别与观测辨认 | **实现手段：**通过自然语言任务与物体类别指认目标；不生成专用说明图片，任务客户端从机器人状态估计中选择杯子和餐桌。<br>**代码过程：**不生成任务专用图板。确定性验收客户端 `cup_to_table()` 在 explore 后读 `/ego/summary`，由 `_find()` 按类别概率与 existence 找到 cup/table；正式运行则由 Ego Harness 结合任务与 Ego 工具编排动作，两者都使用感知得到的对象引用。<br>**模块：**Mission（确定性客户端）与 HarnessChat（模型任务调度）。<br>**文件 / 函数：**[mission.py](../../steward/src/steward/mission.py)：`cup_to_table()`、`_find()`；[world/server.py](../../steward/src/steward/world/server.py)：`dispatch_scenario_task()`；[world/chat.py](../../steward/src/steward/world/chat.py)：`HarnessChat.assign()` | `KITCHEN_TASK` 与 [mission.py](../../steward/src/steward/mission.py) 的 `_find()` | 构建结果不包含任务专用图片；任务脚本从 Ego Summary 的类别分布寻找 `cup` 和 `table` |
| 5. 编排场景布局 | 放置房间、家具、物品和 `w:robot-1`；让杯子初始在操作台、目标餐桌保持可放置 | 新增 `kitchen_spec()`，复用 `on`、`offset` 和 `at` 布局语义 | **实现手段：**用 kitchen_spec() 返回的 Python 字典直接编排布局；用 at 放家具，用 on/offset 把杯子等放到支撑物上，布局器计算高度和坐标变换。<br>**代码过程：**`kitchen_spec()` 定义 8 个实体：counter 上的杯与碗、table 一侧的盘、柜子、房间和机器人。杯子的 `{asset:"cup", on:"w:counter-1", offset:[-0.5,0]}` 由 `_placement_pose()` 转成世界位姿；`instantiate()` 将 `w:template` 复制为 `w:cup-1` 并记录资产哈希，复用通用布局机制。<br>**模块：**Authoring（复用布局器）与 AssetLibrary（实例化）。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`kitchen_spec()`、`compose_scene()`、`_placement_pose()`；[assets/library.py](../../steward/src/steward/assets/library.py)：`instantiate()` | [authoring/service.py](../../steward/src/steward/authoring/service.py) 的 `kitchen_spec()` | 场景含 8 个实体；杯子在 `w:counter-1`，盘子在餐桌一侧，机器人从 `(-1.8, -1.2)` 出发 |
| 6. 构建、校验并发布 | 生成并发布共享厨房资产，组合 `phase0-kitchen`，保存 scene 和 scenario | 新增厨房构建入口；与 shuttle、chores 和 puzzles 共用一次资产发布 | **实现手段：**调用共享 Python builder 批量生成模板，做 MuJoCo 单体和整场检查，再将资产、scene 和 scenario 保存为本地 JSON 文件及预览图。<br>**代码过程：**`build_default_kitchen()` 遍历共享 `KITCHEN_ASSETS`，调用 `create_asset()` 校验、`publish_asset()` 以 SHA-256 发布模板，再组合 kitchen 并保存 scenario；同一 builder 还构建 shuttle、chores 和 puzzles。`check_scene()` 检查整场穿插及沉降，发布资产数量可多于本场景的 8 个实例。<br>**模块：**Authoring → Validator → AssetLibrary → Scene MJCF。<br>**文件 / 函数：**[authoring/service.py](../../steward/src/steward/authoring/service.py)：`build_default_kitchen()`、`create_asset()`、`publish_asset()`、`check_scene()`；[assets/validator.py](../../steward/src/steward/assets/validator.py)：`validate_template()`；[assets/library.py](../../steward/src/steward/assets/library.py)：`AssetLibrary.publish()`；[scene/mjcf.py](../../steward/src/steward/scene/mjcf.py)：`build_mjcf()` | [authoring/service.py](../../steward/src/steward/authoring/service.py) 的 `KITCHEN_ASSETS` 与 `build_default_kitchen()` | `steward build-kitchen` 生成 `scenes/phase0-kitchen.json` 和 `scenarios/phase0-kitchen.json`；任一资产校验失败时停止构建 |
| 7. 接入启动入口 | 让按需构建、CLI 和桌面选择器识别场景 | 注册内置场景并增加桌面选项；复用 `steward up` 启动流程 | **实现手段：**把场景名注册到 Python 构建函数；启动时读取或按需生成 scene，创建世界服务和机器人 Runtime 进程。<br>**代码过程：**`BUILTIN_SCENARIOS["phase0-kitchen"]` 指向 `build_default_kitchen/kitchen_spec/KITCHEN_TASK`；`cmd_build_kitchen()` 支持显式构建，`scenario_for() → ensure_scenario()` 支持首次按需构建。`cmd_up()` 复用 Host 与 `EgoSupervisor.reconcile()` 启动机器人；桌面脚本只负责选择场景名。<br>**模块：**CLI、Authoring、World Host 与 EgoSupervisor。<br>**文件 / 函数：**[cli.py](../../steward/src/steward/cli.py)：`cmd_build_kitchen()`、`cmd_up()`、`EgoSupervisor.reconcile()`；[authoring/service.py](../../steward/src/steward/authoring/service.py)：`BUILTIN_SCENARIOS`、`ensure_scenario()`；[world/server.py](../../steward/src/steward/world/server.py)：`scenario_for()`、`load_episode()`；[launch-desktop.sh](../../steward/scripts/launch-desktop.sh)、[launch-desktop.ps1](../../steward/scripts/launch-desktop.ps1) | [authoring/service.py](../../steward/src/steward/authoring/service.py)、[cli.py](../../steward/src/steward/cli.py)、[launch-desktop.sh](../../steward/scripts/launch-desktop.sh) 和 [launch-desktop.ps1](../../steward/scripts/launch-desktop.ps1) | `steward up --scenario phase0-kitchen` 能按需构建并启动；桌面选项显示“杯子放到桌上” |
| 8. 贯通感知与 ES | 通过机器人端口获得理想检测，建立杯子、餐桌和机器人自身的 Ego-State | 完全复用 Phase 0 感知、Estimator 和 Summary；不输出世界实体 ID | **实现手段：**使用 phase0 理想检测：从仿真世界计算可见物体类别和带噪声包围盒，通过机器人端口发送给 Estimator，融合成机器人的 e: 对象与支撑关系估计。<br>**代码过程：**`WorldSim.sensors()` / `_detections()` 输出类别、带噪声位姿和尺寸，不给机器人世界 `w:` ID；`EgoRuntime._poll_once()` 识别 detections 模式后调用 `Estimator.update()`，融合成机器人自己的 `e:` tracks。`summary()` 汇总类别、位置、不确定度和 `on` 关系，整条链直接复用。<br>**模块：**World Sensors → RobotLink → Ego Estimator → Summary。<br>**文件 / 函数：**[world/sim.py](../../steward/src/steward/world/sim.py)：`sensors()`、`_detections()`；[ego/runtime.py](../../steward/src/steward/ego/runtime.py)：`RobotLink.sensors()`、`_poll_once()`、`summary()`；[ego/estimator.py](../../steward/src/steward/ego/estimator.py)：`update()` | [world/sim.py](../../steward/src/steward/world/sim.py)、[ego/estimator.py](../../steward/src/steward/ego/estimator.py) 和 [ego/runtime.py](../../steward/src/steward/ego/runtime.py) | explore 后 Summary 中可找到 `cup` 与 `table` 的 `e:` track；机器人传感器响应不含 `w:` 世界 ID |
| 9. 贯通工具、预测与执行 | explore 后预测并执行 pick，再预测并执行 `place({on: table})`，动作后复查支撑关系 | 复用通用 `ego_explore`、`ego_predict`、`skill_run`、`skill_wait` 和 pick/place 技能；`cup_to_table()` 是无语言模型的验收客户端 | **实现手段：**按探索、预测抓取、执行、预测放置、执行、复查的顺序调用 Ego API；通用规划器计算路径和操作位姿，执行器发送底盘和关节目标。夹爪采用仿真中的理想附着/释放机制。<br>**代码过程：**`cup_to_table() → _move()` 先 `_safe_receipt("pick", {target:e_id})`，执行完再预测 `place({on:table_e_id})`；`_run()` 调 `/skill/run` 并经 `wait_job()` 等待。底层复用 `EgoRuntime.predict → ESim._predict_pick/_predict_place` 和 `SkillExecutor._pick/_place → RobotLink.command`；风险高时先靠近观察并重算收据。<br>**模块：**Mission → Ego API → ESim → SkillExecutor → RobotLink。<br>**文件 / 函数：**[mission.py](../../steward/src/steward/mission.py)：`_move()`、`_safe_receipt()`、`_run()`、`wait_job()`；[ego/server.py](../../steward/src/steward/ego/server.py)：`ego_api()` 的 predict/run/wait 路由；[ego/runtime.py](../../steward/src/steward/ego/runtime.py)：`predict()`、`run()`、`RobotLink.command()`；[ego/esim.py](../../steward/src/steward/ego/esim.py)：`_predict_pick()`、`_predict_place()`；[ego/skills.py](../../steward/src/steward/ego/skills.py)：`_pick()`、`_place()` | [mission.py](../../steward/src/steward/mission.py) 的 `cup_to_table()`、`_move()`、[ego/esim.py](../../steward/src/steward/ego/esim.py) 和 [ego/skills.py](../../steward/src/steward/ego/skills.py) | 每个动作先产生可行收据再执行；放置后 Ego Summary 报告杯子 `on` 餐桌，未持物时再次预测 place 必须不可行 |
| 10. 补验证闭环 | 同时检查任务结果、感知改进、世界真值隔离和动作后的失败条件 | 新增端到端验收，复用 Host、Ego Runtime 和 API 测试设施 | **实现手段：**在测试中实际启动 Host、Runtime 和 API，执行搬运；分别检查机器人 ES 后验和世界接触关系，并断言真值隔离、误差和空手动作失败条件。<br>**代码过程：**测试建立 `StewardHost + EgoRuntime + ego_api` 后调用 `cup_to_table()`；脚本检查 ES 的 cup.on，测试再通过 `WorldSim.world_state()/_relations()` 检查真实接触关系。同时验证日志末步 place、位置误差下降、leaks=0、空手 place 不可行，以及机器人端口访问 WCA 返回 404。<br>**模块：**E2E Tests、WorldSim 与 Observer。<br>**文件 / 函数：**[test_e2e.py](../../steward/tests/test_e2e.py)：`test_cup_to_table_end_to_end()`、`test_robot_port_exposes_no_world_state()`；[world/sim.py](../../steward/src/steward/world/sim.py)：`world_state()`、`_relations()`；[observer/observer.py](../../steward/src/steward/observer/observer.py)：`Observer.report()` | [test_e2e.py](../../steward/tests/test_e2e.py) 的 `test_cup_to_table_end_to_end()` 与 `test_robot_port_exposes_no_world_state()` | 世界侧确认杯子受餐桌支撑；任务日志最后一步为 place；位置误差下降、泄漏计数为 0，机器人端口不能访问 WCA 世界接口 |

这个对照说明“分十步”不是要求每个场景都新增十组代码。`phase0-kitchen` 真正新增的是任务定义、布局、构建注册和端到端用例；资产语义、感知、预测与执行都沿用平台能力。只有逐步列出复用点，才能确认这是有证据的复用，而不是遗漏实现。

这十步分成三个闭环：第 1–7 步让场景能够被构建和启动；第 8–9 步让机器人能够观察并操作；第 10 步判断系统是否真的完成任务。只完成第一个闭环，会得到一个能看的仿真场景；只完成前两个闭环，会得到一个能执行局部动作的机器人；三个闭环都通过，才有完整任务证据。

### 第 8 步展开：四个 phase level 与三条感知路径

当前代码定义了四个可选择的 phase level，但只有三条感知路径。`phase0-misnamed` 仍走理想检测，只在检测结果进入 ER 前替换类别名称；它用于验证错误命名下的反思，不是一套独立的视觉实现。配置来源是 [phases.py](../../steward/src/steward/phases.py) 的 `PHASES`。

| Phase level | WorldSim 给机器人什么 | Ego Runtime 模式 | 接入新任务时何时需要修改 | `phase0-kitchen` 的具体情况 | `toy-assembly` 的具体情况 |
| --- | --- | --- | --- | --- | --- |
| `phase0` | 带噪声的类别、位姿、尺寸和可选任务语义 | `detections` | 新资产类别会自动作为 detection 类别输出；只有新增结构化感知字段时才需要改 WorldSim、Estimator 和公开 ES | `cup`、`table` 已有类别与 affordance，无需改感知代码；[test_e2e.py](../../steward/tests/test_e2e.py) 已验证整任务 | [world/sim.py](../../steward/src/steward/world/sim.py) 的 `_screw_holes()` 从资产 affordance 提取孔位并写入 `screwHoles`；Estimator 将其记为 `observed` |
| `phase0-misnamed` | 与 `phase0` 相同，但按 `misnames` 映射替换类别名 | `detections` | 普通新任务不修改；只有要故意混淆新类别并验证反思时才更新 [misnames.toml](../../steward/config/misnames.toml) 和 [test_misnames.py](../../steward/tests/test_misnames.py) | 已发布配置把 `table` 报成 `dinner table`，因此不能把 phase0 的 `cup_to_table()` 结果直接当作该 level 的验收结果 | 当前映射不改装配零件名称；除非任务要验证“机翼被误报”等反思行为，否则不需要接入 |
| `phase1` | RGB、深度和匿名实例 mask；mask 不含类别 | `rgbd` | 新类别通常要补 [classify.py](../../steward/src/steward/ego/classify.py) 的尺寸/颜色原型和 [priors.py](../../steward/src/steward/ego/priors.py) 的 affordance；再用 RGB-D 测试验证分类、跟踪和关系 | `SHAPES` 已有 `cup`、`table`，`CATEGORY_PRIORS` 已有抓取和支撑语义；`test_phase1_exploration_builds_an_accurate_ego_state_from_rgbd()` 验证厨房建图，但还没有在该 level 验证完整杯子搬运 | 零件类别已进入 `SHAPES` 和 `CATEGORY_PRIORS`；RGB-D 不会读取资产隐藏 affordance，孔位由 `SCREW_HOLES` 类别先验补充并标为 `prior`，不等于视觉观察到孔 |
| `phase1-sam` | 只有 RGB 和深度，不提供世界实例 mask | `rgbd-segmenter` | 除 phase1 的分类和先验外，新类别通常还要加入 [segmentation.toml](../../steward/config/segmentation.toml) 的 prompt→类别映射；小物体还可能需要 `crop_prompts`，最后必须用真实或替身 segmenter 验证 | `vocabulary` 已有 `cup`、`table`，`crop_prompts` 已有 `cup`；现有测试证明无世界 mask 时会调用 segmenter，但尚未证明整任务稳定完成 | 配置只包含整架 `toy airplane`，没有 fuselage、wing、wheel、screw 等装配零件 prompt；不能仅因 shape prior 已存在就宣称该 level 支持装配任务 |

#### 运行时代码如何选择感知路径

WorldSim 根据 `PerceptionConfig` 发送两类帧。`ideal` 模式写 `detections`；`rgbd` 模式写 `imaging: "rgbd"`，并用 `masks` 表示是否携带匿名实例 mask：

```python
# steward/src/steward/world/sim.py
if self.perception.mode == "rgbd":
    frame["imaging"] = "rgbd"
    frame["masks"] = self.perception.masks
else:
    frame["detections"] = [...]
```

Ego Runtime 不依赖 phase 名称，而是检查帧字段。这使运行中切换 phase 后，机器人能够丢弃旧对象轨迹并用新的感知路径重新建立 ES：

```python
# steward/src/steward/ego/runtime.py
if frame.get("imaging") != "rgbd":
    mode = "detections"
else:
    mode = "rgbd" if frame.get("masks", True) else "rgbd-segmenter"
```

三种模式随后进入不同入口：`detections` 调用 `Estimator.update()`；`rgbd` 解码世界提供的匿名 mask 后调用 `update_rgbd()`；`rgbd-segmenter` 先调用机器人侧 segmenter 生成 mask 和类别分数，再调用同一个 `update_rgbd()`。因此新增场景无需复制 Estimator；要补的是目标 phase 缺少的输入、类别知识或结构化语义。

#### 实例一：`phase0-kitchen` 为什么不需要修改四个 level

杯子搬运使用的两个核心类别已经同时存在于 RGB-D 分类原型和机器人类别先验中：

```python
# steward/src/steward/ego/classify.py
"table": {"dims": (1.20, 0.80, 0.75), "floor": True, "color": "birch"},
"cup": {"dims": (0.08, 0.08, 0.10), "floor": False},

# steward/src/steward/ego/priors.py
"table": {..., "affordances": ["support-surface"], ...},
"cup": {..., "affordances": ["graspable", "container"], ...},
```

`phase1-sam` 也已有对应配置：全图 prompt 能识别 `table`，支撑面局部裁剪会再次询问 `cup`。所以接入 `phase0-kitchen` 时不应复制或修改这几项；应分别补运行证据。当前证据只能写成：phase0 整任务已通过，phase1 已通过厨房建图测试，phase1-sam 已通过无世界 mask 的分割链路测试。后两者在新增整任务用例前不能标为完整支持。

#### 实例二：`screwHoles` 为什么必须区分 observed 与 prior

`toy-assembly` 在 phase0 中能直接观察资产上的孔位：

```python
# steward/src/steward/world/sim.py
holes = self._screw_holes(ent, links)
if holes:
    det["screwHoles"] = holes
```

Estimator 保存 detection 携带的孔位；如果 RGB-D 路径没有观察字段，则按已分类的零件类别查询 [priors.py](../../steward/src/steward/ego/priors.py) 的 `SCREW_HOLES`：

```python
# steward/src/steward/ego/estimator.py
if track.screw_holes is not None:
    hole_src, holes = "observed", track.screw_holes
else:
    hole_src, holes = "prior", screw_holes(track.category)
```

这段回退可以让 phase1 的放置规划获得标准件孔位，但只能证明“分类后可套用已知模板”。如果任务要求机器人从任意新零件的图像中发现实际孔位，就必须增加 RGB-D 孔位检测或标记识别，并让测试确认 `source == "observed"`；只往 `SCREW_HOLES` 增加常量不能算视觉能力。

#### 新任务修改判定

| 新任务引入的变化 | 必须检查或修改的代码 | 不需要做的事 |
| --- | --- | --- |
| 只改变布局和任务文字，类别、属性和动作均已存在 | 场景构建与目标；在声称支持的每个 phase 下运行整任务 | 不修改 `phases.py`，不复制 Estimator |
| 新增物体类别 | 资产 generator；`CATEGORY_PRIORS`；phase1 的 `SHAPES`；phase1-sam 的 `vocabulary`、必要时 `crop_prompts` | 不为该类别新增 phase 名称 |
| 新增结构化感知语义，例如孔位、把手或文字 | phase0 的 detection 输出；Track/Estimator/公开 ES；phase1 与 phase1-sam 的真实观测方案或明确的先验回退 | 不把资产隐藏字段直接泄漏给 RGB-D 路径 |
| 新增故意误命名的反思用例 | `misnames.toml`、加载校验和反思测试 | 不把 `phase0-misnamed` 当成产品任务的默认验收阶段 |
| 只调整 SAM 识别范围或小物体召回 | `segmentation.toml`、segmenter 测试和真实服务验证 | 不改 phase0 的 detection 实现 |

每个 scenario 的 `phase` 只是未显式指定 `--phase` 时的默认值。CLI 或控制台可以用其他 level 运行同一 scenario；不需要复制成 `phase1-kitchen` 或 `phase1-sam-kitchen`。文档和测试应记录“场景 × 本体 × phase”的支持矩阵，而不是把 phase 写进新的场景名称。

### 提交版本中的任务执行分八步

`67dfe71839` 的任务文字要求先装飞机、再装汽车。当前代码后来改为先装汽车、再装飞机，并补充了车身翻侧和螺丝刀姿态说明。无论顺序如何，机器人侧一次装配循环都应按下面八步运行。

| 步骤 | EH 做什么 | ER / 世界侧做什么 | 提交版本是否具备 |
| --- | --- | --- | --- |
| 1. 接收任务 | Ego Harness 收到 scenario 的 `task`，建立本轮计划 | World Harness 保留 `goal`，不把目标真值坐标交给机器人 | 具备 |
| 2. 建立环境认识 | 调用 `ego_state`；对象不足时调用 `ego_explore` 或导航后 `ego_observe` | Ego Runtime 周期读取传感器，Estimator 建立 `e:` track | 具备；提交场景是 phase0 理想检测 |
| 3. 选择当前零件 | 按说明书一次只选一个松散零件，读取该零件和本体的 `screwHoles` | ES 返回对象位姿、不确定度、孔位和来源 | 具备 |
| 4. 抓取零件 | 先 `ego_predict({skill:"pick", target})`，检查风险后执行 `skill_run` | ESim 生成抓取收据；技能控制底盘、升降、伸臂和夹爪 | 复用已有能力 |
| 5. 对孔放置 | 对机翼可用 `place({on: fuselage})`；对桌面承接但与另一零件配合时传 `alignTo` 和 `hole` | `_place_hole_align()` 与 `_mate_offset_yaw()` 将零件孔变换到配合零件坐标系，计算目标平移和 yaw；技能执行放置 | 这是该提交新增的核心能力 |
| 6. 重新观察 | 等待动作结束，再读 `ego_state` / `ego_observe`，确认零件位置后再继续 | 感知循环重新融合实际观测；世界状态也可独立计算目标进度 | 具备状态读取；提交版本没有专门的放置后验收字段 |
| 7. 插螺丝并拧紧 | 按任务文字抓螺丝、插孔、拿螺丝刀并旋拧 | 需要螺丝就位、螺丝刀姿态、旋转动作、连接状态和失败反馈 | **该提交不具备完整实现**；`place` 对孔不能替代紧固 |
| 8. 处理下一件并验收 | 当前零件固定后再处理下一件；最后比较说明书和成品图并报告 | 世界侧用 `toy_assembly_goal()` 评估结构件相对位姿 | 可循环局部动作，但提交版本的评分不覆盖螺丝、紧固和顺序，且多成品完成判据存在下文所述问题 |

第 7 步是提交版本的关键缺口。任务 prompt、螺丝资产和螺丝刀 affordance 只表达了意图与对象；它们没有自动产生“插入”“旋拧”“连接”这三个行为。文档和验收必须把“对孔放置已实现”与“装配任务已完整实现”分开。

## 运行时序

运行时分为三个时间尺度：场景首次构建发生一次，`steward up` 每次启动建立世界与机器人进程，任务执行则反复走“观察—预测—执行—复查”。下面的时序图分别展开这三段。

### 首次构建场景

`toy-assembly` 可以由 `build-toy-assembly` 显式构建，也可以在 `StewardHost.scenario_for()` 中通过 `ensure_scenario()` 首次加载时按需构建。两条入口最终都调用 `build_toy_assembly()`。

```mermaid
sequenceDiagram
    autonumber
    actor User as 操作员 / 启动器
    participant CLI as steward CLI
    participant AS as AuthoringService
    participant Gen as 资产生成器 / Pillow
    participant Lib as AssetLibrary
    participant MJ as MuJoCo 校验
    participant Disk as scenes/ + scenarios/

    User->>CLI: build-toy-assembly<br/>或首次选择 toy-assembly
    CLI->>AS: build_toy_assembly(service)
    loop TOY_ASSEMBLY_ASSETS 中每个程序化资产
        AS->>Gen: create_asset(generator, params)
        Gen-->>AS: Entity template
        AS->>AS: validate_template(template)
        AS->>Lib: publish_asset(name, template, meta)
        Lib-->>AS: 内容寻址的资产版本
    end
    loop 四张说明书 / 成品图
        AS->>Gen: Pillow 绘图并编码 PNG
        AS->>Gen: printed_board(texture)
        AS->>Lib: publish_asset(...)
    end
    AS->>AS: toy_assembly_spec()
    AS->>Lib: 逐个读取 placement 引用的资产
    AS->>AS: _placement_pose(on / offset / at)
    AS->>MJ: check_scene(scene)<br/>编译、穿插检查、沉降 1 秒
    alt 校验失败
        MJ-->>AS: errors
        AS-->>CLI: AuthoringError，停止保存
    else 校验通过
        MJ-->>AS: report.ok = true
        AS->>Disk: 保存 scene JSON
        AS->>Disk: save_scenario(task, goal, phase, robots)
        AS-->>CLI: 资产版本、场景报告、scenario 摘要
    end
```

### 启动世界并下发任务

桌面脚本只负责选择场景、启动 `steward up`、等待控制台和 Ego API 可用并打开浏览器。`steward up` 在一个父进程中管理 World Host，并为场景中的每个机器人启动独立 Ego Runtime；任务执行本身由新启动的 Ego Harness 会话承担。

```mermaid
sequenceDiagram
    autonumber
    actor User as 操作员
    participant Launch as launch-desktop.sh
    participant Up as steward up
    participant Host as StewardHost / WCA
    participant WSim as WorldSim
    participant Sup as EgoSupervisor
    participant Ego as Ego Runtime + Ego API
    participant Chat as HarnessChat
    participant EH as dsh --profile ego

    User->>Launch: 选择 toy-assembly
    Launch->>Up: up --scenario toy-assembly --speed max --freeze-idle
    Up->>Host: 构造 Host，scenario_for(toy-assembly)
    Host->>Host: ensure_scenario()<br/>未构建则执行首次构建时序
    Host->>WSim: load_episode(sceneState, phase0)
    Up->>Sup: reconcile(host)
    Sup->>Ego: 启动机器人对应的 Ego Runtime 子进程
    Ego->>WSim: 通过 RobotLink 轮询机器人端口
    Sup->>Host: attach_ego_api(robot, url)
    Up->>Host: start()
    Host->>WSim: start simulation
    Up->>Host: dispatch_scenario_task()
    Host->>Chat: assign("robot", scenario.task)
    Chat->>EH: 新建 DSH Session<br/>系统 brief + 任务文字 + Ego 工具
    Launch->>Host: 等待 /console
    Launch->>Ego: 等待 /ego/state
    Launch-->>User: 打开控制台
```

### 一次“抓取并对孔放置”的执行循环

EH 不直接读取 World State，也不直接控制 MuJoCo。它只能通过 Ego 工具读取 ES、请求预测、执行收据并复查；世界侧评分并行读取真实仿真状态。下面以“拿起机翼并放到机身孔位”为例。

```mermaid
sequenceDiagram
    autonumber
    participant EH as Ego Harness
    participant Tool as dsh-tool-ego
    participant API as Ego API
    participant RT as EgoRuntime
    participant ES as EgoEstimator / ES
    participant ESim as ESim
    participant Skill as Skills
    participant Robot as RobotLink
    participant WSim as WorldSim
    participant Host as StewardHost / WCA
    participant Goal as world/goals.py

    loop 感知线程持续运行
        RT->>Robot: sensors() / rgbd()
        Robot->>WSim: 读取相机、里程计、关节和夹爪
        WSim-->>Robot: 检测；phase0 可含 screwHoles
        Robot-->>RT: 传感器帧
        RT->>ES: update(frame)
        ES->>ES: 融合 track、位姿、不确定度和孔位来源
    end

    EH->>Tool: ego_state 或 ego_observe
    Tool->>API: GET Ego 状态 / 当前观测
    API->>RT: state() / observe()
    RT-->>EH: e:wing、e:fuse、screwHoles、source

    EH->>Tool: ego_predict(pick, target=e:wing)
    Tool->>API: predict("pick", params)
    API->>RT: predict()
    RT->>ESim: predict(ES snapshot, "pick", params)
    ESim-->>EH: receipt、risk、issues、plan
    alt 收据不可行或风险超限
        EH->>Tool: ego_explore / navigate / observe
        Note over EH,ES: 更新证据后必须重新预测，不能执行旧收据
    else 收据可执行
        EH->>Tool: skill_run(receipt id)
        Tool->>API: run(receipt id)
        API->>RT: 校验收据仍属于当前状态
        RT->>Skill: 执行 pick plan
        Skill->>Robot: 底盘、升降、伸臂、夹爪命令
        Robot->>WSim: 应用控制并推进仿真
        WSim-->>Skill: 编码器和夹爪反馈
        Skill-->>EH: Job 终态与日志
    end

    EH->>Tool: ego_predict(place, on=e:fuse)
    Tool->>API: predict("place", params)
    API->>RT: predict()
    RT->>ESim: _predict_place()
    ESim->>ESim: _place_hole_align()<br/>_mate_offset_yaw()
    ESim-->>EH: 目标 spot、yaw、alignTo、孔位说明
    EH->>Tool: skill_run(place receipt)
    Tool->>API: run(receipt id)
    API->>Skill: 执行 place plan
    Skill->>Robot: 对接、伸臂、下降、释放、退回
    Robot->>WSim: 应用动作
    WSim-->>RT: 后续传感器帧
    RT->>ES: 更新放置后的机器人自我态
    EH->>Tool: ego_state / ego_observe
    Tool-->>EH: 放置后的估计与证据

    par 世界侧独立评分
        Goal->>WSim: 读取真实实体位姿
        WSim-->>Goal: world poses
        Goal-->>Host: goal progress
    and 机器人决定下一步
        EH->>EH: 根据回执和新观测继续、修正或报告受阻
    end

    Note over EH,WSim: 在 67dfe71839 提交中，时序到“对孔放置”已有实现；插螺丝、旋拧和建立紧固连接没有完整闭环。
```

这三个时序之间通过持久化产物和运行时 API 衔接：首次构建写出的 asset、scene 和 scenario 供启动阶段加载；启动阶段建立的 World、Ego API 和 DSH Session 供动作循环使用；动作循环改变 WorldSim，感知线程再把变化投影到 ES，世界侧评分则始终从真实状态独立计算。

## 实例：玩具装配

实现参考：[玩具装配场景与孔位对齐](https://github.com/hengliao1972/steward/commit/67dfe71839dfb27c8a4ca8194e0149f405fb81e7)覆盖场景、资产、感知与工具接入；[配合放置与装配说明](https://github.com/hengliao1972/steward/commit/c703656d304a3d5c1f0796762744544a9a033150)覆盖 `mate` 释放判据及螺丝刀、车身姿态和装配顺序说明。下文描述当前代码，不把提交说明视为整项任务通过的证据。

### 任务与模块的对应

`toy-assembly` 场景在两张桌子上放置飞机、汽车零件和各自的说明书、成品图，另有八根螺丝和一把电动螺丝刀。当前任务要求先装汽车、再装飞机；每次对齐一个零件后立即用螺丝和螺丝刀固定，再装下一个。螺丝刀要求刀头朝下，汽车要求先翻侧、让待装一侧的孔朝上。这些是任务与操作说明，不能据此认定控制器已实现拧紧动作。

| 模块 | 本例的对应实现 | 需要区分的职责 |
| --- | --- | --- |
| Authoring / Scenario | `TOY_ASSEMBLY_TASK`、`toy_assembly_spec()`、`build_toy_assembly()` 与内置场景注册 | 定义目标、桌面布局、机器人初态，生成说明书和成品图纹理；不是 EH 的动作程序 |
| 资产与 WSim | `assets/generators.py` 生成零件和结构化 `screw-hole` 标记；`world/sim.py` 输出理想检测孔位 | 提供物体与物理环境；孔位标记和螺丝刀外观不代表已经有螺纹、旋拧或零件紧固机制 |
| 感知与 ES | `ego/priors.py`、`classify.py`、`estimator.py`、`runtime.py` | 识别和保存零件信息，将孔位以 `screwHoles` 暴露给 EH，并区分 `observed` 与 `prior` |
| EH 与工具接口 | `world/chat.py` 的共享 brief；`dsh-tool-ego/src/index.ts` 的工具说明、参数声明与转发 | 说明逐件装配、翻侧和对孔方法，把 `alignTo`、`hole`、`alignHoles` 传给 ER；无需新增一个装配专用 Harness |
| ESim 预测 | `ego/esim.py` 的 `_place_hole_align()` 与 `_mate_offset_yaw()` | 用 ES 中的孔位计算平面偏移和 yaw，结合已有可达性与碰撞检查生成放置计划；不是完整三维插接或旋拧仿真 |
| 技能执行 | `ego/skills.py` 的 `_over_support()` | 区分桌面放置与零件配合放置，按预测计划检查释放条件；机翼可以伸出机身，不能沿用整块物体必须落在支撑面内的要求 |
| 世界侧评分 | `toy_assembly_goal()` 与 `world/goals.py` | 独立读取世界真实位姿，不把目标配置发给机器人；当前覆盖范围和完成判断问题见下文 |
| 周边接入 | CLI、桌面启动脚本、诊断和 Ego 视图 | 让场景可选、可启动、可辨认；这些是使用与排查入口，不是新的操作能力 |

### 孔位信息怎样进入动作

本例的主要数据流是“资产孔位标记 → 理想检测或类别先验 → ES → Ego 工具 → ESim 计划 → 技能执行 → 再观察”，评分沿独立的世界状态路径运行。

1. 理想检测模式由 `WorldSim._screw_holes()` 从被检测零件的资产标记提供孔位。`EgoEstimator` 保存检测中的 `screwHoles`；尚无孔位观测时，从零件类别先验补充，并标为 `prior`。这里的 `observed` 表示由理想检测报告，不等于从真实相机图像估计出了孔中心。
2. `ego_observe` 返回当前检测中的孔位；`ego_state` 返回融合状态中的孔位及 `source`。孔位的 `p` 是零件自身坐标系中的米制坐标，不能直接当作世界坐标。该路径不能证明 RGB-D 或分割模式已经具备同样的孔位识别能力。
3. EH 根据已知零件选择 `place`，由 `ego_predict` 将 `on`、`alignTo`、`hole` 等参数传入 ER。`on` 表示承接物；若孔位属于另一零件，用 `alignTo` 指定它；`hole` 选择某个孔或孔族。引用使用机器人状态中的 `e:` 对象 ID。
4. ESim 计算对孔偏移和 yaw。`alignHoles: false` 可关闭对孔；启用对孔时会覆盖手工 `offset`，并将 `clearance` 设为零。配合物为带孔且非家具支撑面的零件时，计划设置 `mate: true`；执行器据此允许部件伸出配合物，只检查中心落在配合物范围内并留少量容差。
5. EH 根据预测回执决定是否执行，再通过状态与观测检查结果。预测通过只说明该动作计划通过了现有检查，不能代替动作成功、螺丝固定或整项任务完成的证据。

下面的参数来自已运行的[孔位放置测试](../../steward/tests/test_place_align_holes.py)，都使用 `place` 技能，并以机器人已拿起相应零件为前提。`e:` ID 是测试场景中的 ES 引用；实际调用必须换成当前 `ego_state` 返回的 ID。这些例子验证对孔计划，不是机器人完整装车的运行记录。

| 手持零件与目的 | 传入 ER 的参数 | 测试核对的计划结果 |
| --- | --- | --- |
| 把机翼放到机身上 | `{"on":"e:fuse"}` | 自动选择机翼孔族，机翼中心相对机身向前 2 cm，计划包含 `alignTo` 和 `mate: true` |
| 把起落架放在桌面上，对准机身底孔 | `{"on":"e:table","alignTo":"e:fuse","hole":"gear"}` | 承接物是桌子，对孔对象是机身，目标平面位置与机身中心一致 |
| 把车轮中心孔对准指定车身孔 | `{"on":"e:table","alignTo":"e:body","hole":"wheel_1"}` | 目标平面位置使用车身坐标中的指定孔位，不是车身中心 |
| 关闭自动对孔，保留手工位置 | `{"on":"e:table","alignTo":"e:fuse","alignHoles":false,"offset":[-0.28,-0.28],"clearance":0}` | 计划保留桌面坐标系中的指定偏移，不包含对孔的 `alignTo` |

### 任务说明与控制能力分别补什么

装配需要同时说明“怎么做”并让底层能够执行。共享 brief、任务文字和桌面说明书都强调逐件固定、螺丝刀竖直、车身翻侧及轮孔对齐；类别操作说明可以帮助 EH 选择动作。与此同时，机翼比机身宽，即使文字清楚，执行器若仍要求整个机翼投影落在机身内，也会拒绝释放；因此 ESim 和执行器需要共同采用 `mate` 放置判据。这说明补充 prompt 与修正操作能力是两个模块的工作。

地点也对应原文的三层划分：Scenario 把飞机和汽车分放两桌，任务用左右桌和说明书指认对象，EH 再根据观测选择操作位置。现有评分没有检查成品是否仍在各自桌上；如果把“必须在指定桌面完成”作为验收条件，还需要独立的位置评分。

### 完成判断与验证缺口

当前实现不能作为“整项玩具装配已经完成”的证据，主要有以下限制。

- **固定与顺序未被评分覆盖。** `toy_assembly_goal()` 只列八个结构件与六条相对位姿约束，位置容差为 4 cm，yaw 容差为 20°，并要求零件正面朝上。评分计算相对 x/y 与 yaw，不检查相对高度、孔轴、螺丝、紧固连接或逐件装配顺序。两个提交也没有增加实际旋拧与紧固技能，不能把对孔放置当作拧紧固定。
- **多个成品与整体完成判据不匹配。** `world/goals.py` 以最大连通组包含全部实体作为 `complete` 条件；飞机三件与汽车五件的约束互不连接。即使六条约束全部满足，结果仍是 `satisfied=6`、`total=6`、`largestGroup=5`、`entities=8`、`complete=false`。这已用满足全部目标偏移的构造位姿调用评分函数复现；新增多成品任务需要支持独立目标组或组合完成条件，不能靠任意连接两个成品来凑齐连通组。
- **当前证据以局部测试为主。** [场景测试](../../steward/tests/test_toy_assembly.py)检查资产、初始稳定性、任务文字和说明图；[孔位感知测试](../../steward/tests/test_screw_hole_perception.py)检查理想检测、ES 融合与孔位来源；[孔位放置测试](../../steward/tests/test_place_align_holes.py)检查对齐计划、手工偏移与宽部件释放。这些测试不覆盖从观察说明书到实际拧紧并得到世界评分完成的全过程。

## 新增类别的完整性检查

按以下顺序检查，可以区分需要补场景、接工具、扩动作还是改评估。

1. **定义可观察目标。** 明确对象、地点、最终状态与必要过程约束；为机器人提供能看到或读到的参照，世界侧另存验收规则。
2. **确认世界能表达任务。** 检查资产、接触和关节机制是否足够；要验证拧紧固定或折叠，就必须能表达连接状态或布料状态，而不只是最终摆放位置。
3. **确认机器人能获得必要信息。** 明确每个 phase 的观测来源、单位与坐标系，区分检测、融合和先验；不能把理想检测测试结果直接推广到 RGB-D 模式。
4. **贯通工具、预测与执行。** 核对 EH 可调用的工具参数是否声明并转发到 ER，预测计划是否被执行器正确消费，失败是否有可用反馈；同一物理要求在预测和执行中必须一致。
5. **核对评分覆盖与可满足性。** 分别检查结果、位置、连接和过程要求；构造一个应通过和一个应拒绝的状态，特别检查多目标组是否能共同完成。过程约束需要过程证据，最终位姿不足以证明操作顺序。
6. **验证可运行的完整任务。** 检查场景注册与启动入口，补足局部测试，并运行对应感知模式和本体的端到端任务。保留执行回执、最终观测和独立评分，只有这些证据一致时才报告任务完成；能力经验可在此基础上保存和复用。

## 附录：`phase0-kitchen` 代码走读

本附录从代码入口走到任务验收，说明“工程接入分十步”在 `phase0-kitchen` 中分别落在哪些函数。正式运行与端到端测试使用不同的任务客户端：`steward up` 通过 `dispatch_scenario_task()` 把 scenario 的任务文字交给 Ego Harness；[test_e2e.py](../../steward/tests/test_e2e.py) 调用 `cup_to_table()`，作为不经过语言模型的确定性客户端。两条路径都只通过 Ego API 感知和行动，后者用于验证同一套 Runtime、ESim 与技能执行链路。

### 十步对应的代码

| 步骤 | 本场景新增的代码 | 复用的代码 | 数据如何进入下一步 |
| --- | --- | --- | --- |
| 1. 定义任务与验收范围 | [authoring/service.py](../../steward/src/steward/authoring/service.py) 的 `KITCHEN_TASK` 和 `BUILTIN_SCENARIOS["phase0-kitchen"]` 声明目录任务；`build_default_kitchen()` 保存同样的任务文字 | [test_e2e.py](../../steward/tests/test_e2e.py) 复用 World State 的 `supported-by` 关系作为独立验收；该 scenario 没有 `goal` 字段 | scenario 保存 `task="把杯子放到桌上。"`；启动时交给 Ego Harness，测试时由 `cup_to_table()` 表达同一目标 |
| 2. 建立资产模板 | 本场景没有新增专用 generator；`KITCHEN_ASSETS` 选择已有 generator 并给它们命名 | [assets/generators.py](../../steward/src/steward/assets/generators.py) 的 `building()`、`counter()`、`cabinet_with_drawer()`、`dining_table()`、`cup()`、`bowl()`、`plate()`、`steward_bot()` | `build_default_kitchen()` 调用 `create_asset(generator, params)`，校验后由 `publish_asset()` 写入内容寻址的资产版本 |
| 3. 表达任务语义 | 没有新增场景专用语义 | 资产中的 cup `graspable` 和 table `support-surface` 描述物体用途；机器人侧 [priors.py](../../steward/src/steward/ego/priors.py) 的 `CATEGORY_PRIORS` 为 ES 中的 `cup`、`table` 提供同名 affordance | phase0 detection 不复制资产 affordance；Estimator 根据检测类别与机器人先验把 affordance 放入 ES，不从世界资产偷读答案 |
| 4. 生成说明材料 | 不生成说明书、参考图或任务纹理 | [mission.py](../../steward/src/steward/mission.py) 的 `_find(summary, "cup")` 和 `_find(summary, "table")` 复用类别分布查找对象 | 客户端从 `/ego/summary` 获得运行时 `e:` 对象引用，不依赖 `w:cup-1`、`w:table-1` |
| 5. 编排场景布局 | `kitchen_spec()` 定义 8 个实体、厨房区域、家具位姿、杯子/碗/盘的支撑关系及机器人初态 | `compose_scene()`、`_placement_pose()` 复用 `at`、`on`、`offset` 语义，并解析已发布资产 | 生成 `scenes/phase0-kitchen.json`；杯子初始在 counter，目标 table 上已有一只偏置放置的 plate |
| 6. 构建、校验并发布 | `build_default_kitchen()` 组合厨房 scene，保存 kitchen、shuttle、chores 和 puzzle scenarios | `AuthoringService.create_asset()`、`publish_asset()`、`compose_scene()`、`save_scenario()`；同一 builder 发布全部 `KITCHEN_ASSETS`，因此会生成多于本场景直接使用的 8 类资产 | 显式入口是 [cli.py](../../steward/src/steward/cli.py) 的 `cmd_build_kitchen()`；按需入口是 `ensure_scenario()` 调用注册表中的同一 builder |
| 7. 接入启动入口 | `BUILTIN_SCENARIOS` 注册名字、builder、spec 和目录任务；桌面脚本加入“杯子放到桌上” | `cmd_up()`、`StewardHost.scenario_for()`、`load_episode()`、`EgoSupervisor.reconcile()` 复用通用启动流程 | `scenario_for()` 先 `ensure_scenario()`，再加载 scenario；其记录未写 `phase`，Host 使用 `DEFAULT_PHASE="phase0"`，随后建立 WorldSim、机器人端口与 Ego Runtime |
| 8. 贯通感知与 ES | 没有修改感知代码 | [world/sim.py](../../steward/src/steward/world/sim.py) 的 `sensors()` / `_detections()`、[ego/runtime.py](../../steward/src/steward/ego/runtime.py) 的 `_poll_once()`、[ego/estimator.py](../../steward/src/steward/ego/estimator.py) 的 `update()` | WorldSim 发送不含 `w:` ID 的 detections；Runtime 选择 `detections` 模式，Estimator 建立 `e:` tracks；`/ego/summary` 发布类别、位置、不确定度和 `on` 关系 |
| 9. 贯通预测与执行 | 没有新增 kitchen 专用技能；[mission.py](../../steward/src/steward/mission.py) 的 `cup_to_table()`、`_move()` 只是验收客户端 | `/ego/explore`、`/ego/predict`、`/skill/run`、`/skill/wait`；`EgoRuntime.predict()`、`ESim.predict()`、`EgoRuntime.run()`、`SkillExecutor._pick()` / `_place()`、`RobotLink.command()` | 客户端用 `e:` ID 预测 pick；可行收据执行完成后再预测 `place({on: table})`；技能通过机器人端口发送底盘、升降、伸臂和夹爪命令 |
| 10. 补验证闭环 | `test_cup_to_table_end_to_end()` 和 `test_robot_port_exposes_no_world_state()` 固化任务验收与信息隔离 | `WorldSim.world_state()` / `_relations()`、Observer 报告以及动作后再次 `ego_predict(place)` 的通用失败检查 | Ego Summary 先确认杯子 `on` 目标；世界侧再确认 `supported-by(w:cup-1, w:table-1)`，并检查最后一步、感知误差、泄漏计数和空手 place 不可行 |

### 资产细节：从 generator 到场景实例

`phase0-kitchen` 直接使用的八种资产都由本仓库的 Python generator 在构建时生成，不依赖外部 CAD、USD、OBJ 或预制 JSON 文件。`KITCHEN_ASSETS` 不是资产内容本身，而是一张“发布名称 → generator 名称 + 参数”的构建清单：

| 场景引用的资产名 | Generator | 生成的主要内容 | 在场景中的实例 |
| --- | --- | --- | --- |
| `kitchen-room` | `building(width=6.0, depth=5.0)` | 地面和四面墙的固定环境几何 | `w:room` |
| `counter` | `counter()` | 固定操作台、碰撞几何和支撑面 | `w:counter-1` |
| `drawer-cabinet` | `cabinet_with_drawer()` | 柜体、抽屉 link、prismatic joint 和容器语义 | `w:cabinet-1` |
| `dining-table` | `dining_table()` | 桌面、四条桌腿、质量、摩擦和支撑面 | `w:table-1` |
| `cup` | `cup()` | 圆柱碰撞体、质量、摩擦、易碎度、可抓取与容器语义 | `w:cup-1` |
| `bowl` | `bowl()` | 圆柱碰撞体及可抓取、容器语义 | `w:bowl-1` |
| `plate` | `plate()` | 薄圆柱碰撞体及可抓取、支撑面语义 | `w:plate-1` |
| `steward-bot` | `steward_bot()` | 平面底盘、升降与伸臂关节、腕部、理想夹爪和两台 RGB-D 相机 | `w:robot-1` |

同一个 `build_default_kitchen()` 还发布 sideboard、彩色嵌套碗和 chores/puzzle 使用的物体，所以一次 `build-kitchen` 会输出多于上表八种的资产。它们是共享 builder 的产物，不是 `phase0-kitchen` scene 中隐藏的实体；scene 最终只有 `kitchen_spec()` 列出的 8 个实例。

#### 1. Generator 先产生模板

[generators.py](../../steward/src/steward/assets/generators.py) 的 `GENERATORS` 把字符串名称映射到 Python 函数。以杯子为例，`KITCHEN_ASSETS` 先声明发布名和 generator：

```python
# steward/src/steward/authoring/service.py
KITCHEN_ASSETS = {
    # ...
    "cup": ("cup", {}),
    # ...
}
```

`AuthoringService.create_asset()` 根据 generator 名从 `GENERATORS` 取函数并传入参数。函数返回 `Entity`，随后转换为普通字典。所有模板使用固定 ID `w:template`，还没有场景实例 ID 或场景位姿：

```python
# steward/src/steward/authoring/service.py
template = GENERATORS[generator](**(params or {})).to_dict()
return {"template": template, "validation": validate_template(template)}
```

`cup()` 使用程序化圆柱创建碰撞几何，并直接声明物理属性与资产语义：

```python
# steward/src/steward/assets/generators.py
def cup(radius=0.04, height=0.10, mass=0.25, fragile=True):
    link = Link(
        id="body",
        geometry={"collision": [primitive("cylinder", [radius, height], ...)]},
        inertial=exact({"mass": mass}),
        material=exact({"friction": 1.0, "fragility": 0.8 if fragile else 0.2}),
        affordances=[exact("graspable"), exact("container")],
    )
    return _entity("cup", "object", "free", [link])
```

这里的 primitive、Link、质量、关节和 affordance 共同构成资产。图片只负责外观时，可以作为纹理嵌入模板；例如 `toy-assembly` 的说明书由 Pillow 在构建时生成 PNG，再传给 `printed_board()`。这仍是程序生成资产，不是 scene 直接引用图片文件。

#### 2. 模板在独立 MuJoCo 场景中校验

[assets/validator.py](../../steward/src/steward/assets/validator.py) 的 `validate_template()` 先检查模板能否解析为合法 World State Entity，再编译成独立 MuJoCo 模型。校验会确认活动 link 有质量，记录 prismatic/revolute joint 缺少 limits 的 warning，并把可移动资产放到验证地面上沉降 2 秒；持续运动、倾倒超过 10°、穿透超过 1 cm 或数值发散都会使 `ok=false`。因此 generator 能返回字典不代表资产已经可以发布。

`build_default_kitchen()` 在第一次校验失败时抛出 `AuthoringError`，不会继续组合 scene：

```python
created = service.create_asset(generator=generator, params=params)
if not created["validation"]["ok"]:
    raise AuthoringError(...)
published[name] = service.publish_asset(name, created["template"], meta={...})
```

#### 3. 发布生成内容寻址的资产版本

[assets/library.py](../../steward/src/steward/assets/library.py) 的 `AssetLibrary.publish()` 对模板的规范化 JSON 计算 SHA-256。相同模板重复发布会得到相同版本哈希；名称相同但模板变化会新增版本并把 `latest` 指向新哈希。发布目录位于构建 root 下：

```text
assets/
├── index.json                 # 资产名 → latest + versions
├── objects/<sha256>.json      # template、category、meta、validation
└── previews/<hash>-<view>.png # 发布时生成的预览图
```

`meta` 保存 generator 名和参数，便于追溯资产如何生成；真正决定版本的是 template JSON，不是 `meta` 或发布时间。`publish_asset()` 还会用模板渲染预览，但预览图不参与仿真资产版本计算。

#### 4. Scene placement 把模板实例化

`kitchen_spec()` 只写逻辑引用和摆放信息。例如杯子引用资产名 `cup`，放在已出现的 `w:counter-1` 上，并在操作台坐标系偏移 `[-0.5, 0.0]`：

```python
{"id": "w:cup-1", "asset": "cup", "on": "w:counter-1", "offset": [-0.5, 0.0]}
```

`compose_scene()` 用 `AssetLibrary.get(asset, version)` 读取显式版本；placement 没有 `version` 时读取该名称的 `latest`。`_placement_pose()` 先把支撑物单独编译成 MuJoCo 模型，计算其 oriented bounding box 顶面，再把 offset 从支撑物局部坐标变换到世界坐标。支撑物必须先出现在 `entities` 列表中，否则构建立即失败。

`instantiate()` 深拷贝模板，执行三项替换：把 `w:template` 改成 placement 的世界 ID，把模板 pose 改成计算出的世界 pose，并记录 `{asset id, version hash}`。同一个 `cup` 版本因此可以在一个或多个 scene 中实例化多次，每个实例拥有独立的世界 ID 和状态。

#### 5. 完整 scene 再做一次物理检查

资产单体通过不表示组合布局正确。`compose_scene()` 完成全部实例后先调用 `validate_world()`，再由 `check_scene()` 编译整个 scene，拒绝实体间超过 1 cm 的初始穿插，并让自由物体沉降 1 秒。任一自由物体移动超过 3 cm 或仿真数值发散时，scene 不会保存。

通过后写入 `scenes/phase0-kitchen.json`。这个文件保存实例化后的完整 `SceneState`，包含每个实体所引用的资产名和版本；`scenarios/phase0-kitchen.json` 则只保存 scene 名、机器人列表、任务文字及 scenario 级配置。两者职责不同：scene 描述世界，scenario 描述如何运行和交付任务。

#### 六种名称不要混用

| 名称 | `cup` 的实例 | 谁创建 | 用途 |
| --- | --- | --- | --- |
| Generator 名 | `cup` 函数 / `GENERATORS["cup"]` | 源代码注册 | 决定模板如何生成 |
| 发布资产名 | `cup` | `KITCHEN_ASSETS` 与 `publish_asset()` | 供 scene placement 引用 |
| 资产版本 | SHA-256 哈希 | `AssetLibrary.publish()` | 固定模板内容；支持同名多版本 |
| 资产类别 | `cup` | generator 返回的模板 | detection、分类先验和动作语义的类别键 |
| 世界实体 ID | `w:cup-1` | `kitchen_spec()` + `instantiate()` | WorldSim 和独立验收使用的真实实例 ID |
| Ego-State ID | 运行时生成的 `e:<n>` | Estimator | 机器人感知、预测和执行使用；不能由任务文字获得 `w:` ID |

这六项在当前例子中有多个都叫 `cup`，但它们不是同一层的标识。新场景可以复用已有资产名而创建新的世界实体 ID；修改 generator 后重新发布会产生新版本；机器人每轮仍只操作自己感知得到的 `e:` ID。

### 构建代码：从注册表生成 scene 和 scenario

`BUILTIN_SCENARIOS` 既给未构建目录提供名字和任务，也保存按需构建函数。`scenario_for()` 首次加载时调用 `ensure_scenario()`，因此显式 `build-kitchen` 与首次 `up` 最终进入同一个 builder：

```python
# steward/src/steward/authoring/service.py
BUILTIN_SCENARIOS = {
    "phase0-kitchen": {
        "build": build_default_kitchen,
        "spec": kitchen_spec,
        "task": KITCHEN_TASK,
    },
    # ...
}

def ensure_scenario(self, name: str) -> None:
    if name in BUILTIN_SCENARIOS and name not in self.list_scenarios():
        BUILTIN_SCENARIOS[name]["build"](self)
```

`KITCHEN_ASSETS` 是资产名到 generator 与参数的映射。下面的循环会发布整组共享厨房资产；`phase0-kitchen` 自身只引用其中的 room、counter、drawer cabinet、dining table、cup、bowl、plate 和 `steward-bot`：

```python
# steward/src/steward/authoring/service.py
for name, (generator, params) in KITCHEN_ASSETS.items():
    created = service.create_asset(generator=generator, params=params)
    if not created["validation"]["ok"]:
        raise AuthoringError(...)
    published[name] = service.publish_asset(name, created["template"], meta={...})

scene = service.compose_scene(kitchen_spec())
scenario = service.save_scenario({
    "name": "phase0-kitchen",
    "scene": "phase0-kitchen",
    "robots": ["w:robot-1"],
    "task": "把杯子放到桌上。",
})
```

这里没有写 `phase`。`StewardHost` 没收到显式 `--phase` 且 scenario 也没有声明 phase 时，采用 [phases.py](../../steward/src/steward/phases.py) 的 `DEFAULT_PHASE = "phase0"`。`phase0-kitchen` 是场景名称，不是把 phase 固化在 scenario 字段中。

### 启动代码：Host 与 Ego Runtime 如何接上

`cmd_up()` 先创建未启动的 Host，再让 `EgoSupervisor` 根据 scenario 中的机器人构型启动或复用 Ego Runtime，最后启动世界服务并下发任务：

```python
# steward/src/steward/cli.py
host = _host(args, run_dir, start=False)
egos = EgoSupervisor(args, run_dir)
egos.reconcile(host)
host.on_episode_loaded = lambda: egos.reconcile(host)
host.start()
host.dispatch_scenario_task()
```

`StewardHost.load_episode()` 将 phase 配置转换成 WorldSim 的传感器配置。phase0 对应 `perception="ideal"`，所以机器人端口返回 detections；Ego Runtime 从帧字段选择 `detections` 模式并调用 Estimator：

```python
# steward/src/steward/world/server.py
self.sim = WorldSim(
    scenario["sceneState"],
    perception=PerceptionConfig(
        mode=phase_modules(self.phase)["perception"],
        masks=phase_modules(self.phase).get("masks", True),
        misnames=self._misnames_at(self.phase),
    ),
)

# steward/src/steward/ego/runtime.py
frame = self.link.sensors()
mode = "detections" if frame.get("imaging") != "rgbd" else ...
self.estimator.update(frame)
```

正式的 `steward up` 在 `dispatch_task` 开启时调用 `HarnessChat.assign("robot", scenario["task"])`。Ego Harness 决定工具调用顺序；`cup_to_table()` 不参与这条生产调度路径。

### 执行代码：从 explore 到 pick/place

确定性验收客户端先探索并读取 Summary，只保留机器人拥有的 `e:` 引用：

```python
# steward/src/steward/mission.py
def cup_to_table(api: str, timeout_s: float = 180.0) -> dict:
    log = [{"step": "explore", "state": _explore(api, timeout_s)["state"]}]
    summary = call("GET", f"{api}/ego/summary")
    cup, table = _find(summary, "cup"), _find(summary, "table")
    if cup is None or table is None:
        raise MissionFailed(...)
    _move(api, cup, table, log, timeout_s)
    return {...}
```

`_move()` 对 pick 和 place 都遵守“先预测、再执行收据、再等待”的规则。`_safe_receipt()` 会在风险过高或观测不足时靠近目标并重新预测；它不会绕过不可行收据：

```python
# steward/src/steward/mission.py
pick = _safe_receipt(api, "pick", {"target": obj["id"]}, obj, log)
_run(api, pick, timeout_s)

place = _safe_receipt(api, "place", {"on": support["id"]}, support, log)
_run(api, place, timeout_s)

placed = next(o for o in call("GET", f"{api}/ego/summary")["objects"]
              if o["id"] == obj["id"])
if placed["on"] != support["id"]:
    raise MissionFailed(...)
```

Ego API 将 `/ego/predict` 映射到 `EgoRuntime.predict()`。Runtime 用当前 ES 调用 `ESim.predict()`，添加风险上限并缓存收据；`run()` 再检查收据未使用、未过期、可行且风险未超限，然后才启动 `SkillExecutor`：

```python
# steward/src/steward/ego/runtime.py
receipt = self.esim.predict(self.ego_state(), skill, params)
receipt["withinRiskLimit"] = receipt["feasible"] and receipt["risk"] <= limit
self.receipts[receipt["id"]] = receipt

# 执行前再次检查 used / feasible / expiresAt / risk
receipt["used"] = True
job = self.executor.start(receipt["skill"], receipt)
```

`SkillExecutor._run()` 根据 receipt 的 `skill` 分派 `_pick()` 或 `_place()`。这些通用技能通过 `RobotLink.command()` 控制 `steward_bot`；厨房任务没有自己的控制器。

### 验收代码：机器人判断和世界判断分开

`_move()` 的最后一次 Summary 检查属于机器人侧后验：它确认自身 ES 认为杯子在餐桌上。端到端测试随后读取 World State，独立检查真实接触关系：

```python
# steward/tests/test_e2e.py
result = cup_to_table(api.url)
ws = host.sim.world_state()
assert any(
    relation["type"] == "supported-by"
    and relation["a"]["entity"] == "w:cup-1"
    and relation["b"]["entity"] == "w:table-1"
    for relation in ws["relations"]
)
```

`WorldSim._relations()` 根据 MuJoCo 接触法向生成 `supported-by`。测试还确认任务日志最后一步为 place、Observer 没有世界真值泄漏、感知位置误差下降，以及机器人空手时新的 place 预测不可行。任一检查失败，都不能只凭任务客户端返回成功来报告完成。

### 完整串接时序

下面把首次按需构建、启动、phase0 感知、任务执行和独立验收放到一张图中。`任务客户端` 在正式运行中是 Ego Harness，在端到端测试中是 `cup_to_table()`；二者从 Ego API 之后共用同一条路径。

```mermaid
sequenceDiagram
    autonumber
    actor User as 操作员 / 测试
    participant CLI as steward CLI
    participant Host as StewardHost
    participant Author as AuthoringService
    participant WSim as WorldSim
    participant ER as Ego Runtime
    participant Est as Estimator / ES
    participant Client as 任务客户端<br/>EH 或 cup_to_table()
    participant ESim as ESim
    participant Skill as SkillExecutor
    participant Robot as RobotLink / 机器人端口

    User->>CLI: up --scenario phase0-kitchen<br/>或启动 test_e2e
    CLI->>Host: 创建 Host(scenario)
    Host->>Author: scenario_for() → ensure_scenario()
    alt scenario 尚未构建
        Author->>Author: build_default_kitchen()
        loop KITCHEN_ASSETS
            Author->>Author: create_asset() → validate → publish_asset()
        end
        Author->>Author: kitchen_spec() → compose_scene()
        Author->>Author: save_scenario(task, robots)
    end
    Author-->>Host: scenario + sceneState
    Host->>WSim: load_episode()<br/>DEFAULT_PHASE=phase0 → ideal detections
    CLI->>ER: EgoSupervisor.reconcile()<br/>启动 steward_bot Runtime
    ER->>Robot: GET /sensors
    Robot->>WSim: 读取机器人传感器
    WSim-->>ER: detections(category, pose, size)，不含 w: ID
    ER->>Est: update(frame)
    Est-->>ER: e:cup、e:table、affordance、on 关系

    alt 正式 steward up 且 dispatch_task 开启
        Host->>Client: HarnessChat.assign(scenario.task)
    else 端到端测试
        User->>Client: cup_to_table(api.url)
    end

    Client->>ER: POST /ego/explore
    ER->>Skill: start(look_around)
    Skill->>Robot: 底盘转动命令
    Robot->>WSim: command
    Client->>ER: GET /ego/summary
    ER-->>Client: cup/table 的 e: ID 与不确定度

    Client->>ER: POST /ego/predict pick(target=e:cup)
    ER->>ESim: predict(current ES, pick, params)
    ESim-->>ER: receipt(feasible, risk, plan)
    ER-->>Client: receipt + withinRiskLimit
    Client->>ER: POST /skill/run + /skill/wait
    ER->>Skill: start(pick, receipt)
    Skill->>Robot: 导航、升降、伸臂、闭合夹爪
    Robot->>WSim: command / ideal attach
    WSim-->>ER: 新 detections 与夹爪状态
    ER->>Est: 更新 held 对象

    Client->>ER: POST /ego/predict place(on=e:table)
    ER->>ESim: predict(current ES, place, params)
    ESim-->>ER: 放置 receipt
    Client->>ER: POST /skill/run + /skill/wait
    ER->>Skill: start(place, receipt)
    Skill->>Robot: 对接、伸臂、下降、释放、退回
    Robot->>WSim: command / detach
    WSim-->>ER: 放置后的 detections
    ER->>Est: 更新 supported-by 估计
    Client->>ER: GET /ego/summary
    ER-->>Client: cup.on == table

    User->>WSim: world_state()（仅测试 / 世界侧）
    WSim-->>User: supported-by(w:cup-1, w:table-1)
    Note over Client,WSim: ES 后验与 World State 验收必须同时成立
```
