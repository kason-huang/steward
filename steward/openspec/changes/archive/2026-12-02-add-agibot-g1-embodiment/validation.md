# 验证记录

## 规格校验

- OpenSpec 2.2.0，运行 `openspec validate --all --strict --no-interactive`。4 项通过，包括本变更和 2 份主规格。

## 基线行为

- macOS arm64、Python 3.12.5。在独立环境执行 `uv sync --locked --group dev`，解析到 MuJoCo 4.0.0。
- 在该环境执行 `uv run --locked python -m pytest -q tests/test_host.py tests/test_e2e.py::test_cup_to_table_end_to_end tests/test_e2e.py::test_robot_port_exposes_no_world_state`，7 项通过，1 项因锁定 MuJoCo 版本缺少 Studio Web Viewer 而跳过。此结果覆盖默认本体、Episode 生命周期和访问规则。
- 执行 `uv run --locked python -m pytest -q tests/test_embodiments.py tests/test_e2e.py`，11 项通过。G1 验收单独提供本地资产运行。

## G1 资产转换实验

评估器提交为 `fa207f52d8da139f591f9dc590eb002c58f72383`。使用资产发布版 0.1.7，Hugging Face 锁定修订为 `8c0c1c95f29dd658476e1ad8572ebf960ba98aa2`。`resource-index-v17.json` 的 SHA-256 为 `ca061ede0f47c4550868d46da3d1caac65095d0658606c1afa8433d4634c7ec4`。按索引的 `profiles/room/assets/house_scene_l1/source/geniesim/assets/robot/G1_omnipicker/` 恢复机器人层，保留相对路径，对提取的文件逐个与发布清单核对 SHA-256。

| 文件 | 清单中的 SHA-256 |
| --- | --- |
| `robot.usda` | `98e42ad4028c0ea21392188b635fd11b94103a5393d3b3af497ec3d96c740347` |
| `configuration/Cam.usd` | `0ccb700998f7994cf5cf3ddf6dde0d18a1266313e6b64be327b1d9d050dde039` |
| `configuration/robot_base.usd` | `2187eb6d7e88caaaf9919e624a3a176b51d11f67a87bb906794714335d1f531b` |
| `configuration/robot_physics.usd` | `6e07643a33e0b5c7991fd92205687b0b4cadf73631fd90fe1e894866ee2cac92` |
| `configuration/robot_robot.usd` | `a71c9abc0b830fb9101dd955bf8003bc691a3da64a770507d0df77987d124587` |
| `configuration/robot_sensor.usd` | `df3e0cdbd9602efeef99a8e2eaa5989cf86c471f68632ec5a94caff1a2d17780` |

在独立 Python 3.12.5 环境运行 `pip install -e '.[usd]'`，使用 MuJoCo 4.0.0、mujoco-usd 4.0.0 和 usd-core 25.11。分层下载期间运行过缺少依赖的输入，导入器报出 `unresolved USD dependencies` 并退出。

### 完整机器人模型

在转换环境执行 `from steward.assets.usd import import_usd; import_usd(Path('G1_omnipicker/robot.usda'), Path('g1-import'))`，沿用导入器的默认参数。OpenUSD 解析全部 6 个机器人层，只剩导入器允许缺失的材质 `OmniPBR.mdl`。MuJoCo 原生解码后编译得到 43 个 body（含 world）、34 个关节、84 个几何体和 4 个 `connect` 约束。Steward 转写场景模板时以 `USD model contains tendons, equalities, flexes or native actuators not supported by this importer` 退出，未发布模板。实际触发项为 4 个夹爪闭链约束。该模型的 tendon、flex 和 actuator 数量均为零。

在转换环境写出原生 MJCF 作为独立探针。首次回读因部分网格的逐面 UV 无对应索引而失败。探针清空了纹理坐标与纹理坐标索引，保留几何顶点、三角面和 4 个闭链约束。在锁定的 MuJoCo 4.0.0 环境用 `MjSpec.from_zip(...).compile()` 回读，再以 `MjSpec.attach(..., prefix="g1:")` 装入空场景，两次均保留 43 个 body、34 个关节、84 个几何体和 4 个约束。该实验确认无驱动的原生模型可加载。

### 运动与夹爪探针

对原生模型加三个平面自由度和位置驱动。上半身采用上游 `layout_task_activation_v1/task_scene_registration_v1/recorded_ready_pose_042_v1.json` 的 `targets_rad`，两只夹爪从零角度起步。保留四个 `connect`，为左右内侧首关节各加一个与同侧外侧首关节反向的线性约束。先保持 2 s，再依次发送底盘前进 0.3 m、偏航 0.4 rad、左臂第三关节在初始目标上增加 0.1 rad、左外爪目标 0.4 rad，每次推进 1.2 s。

使用 2 ms 步长的初始探针在夹爪动作时报告 `QACC` 数值不稳定。使用 0.5 ms 步长、夹爪位置增益 3、速度增益 0.08、扭矩上限 0.35 N·m，夹爪可闭合，但每个四连杆闭合销轴两侧仍产生重叠接触。仅对四个 `connect` 对应的刚体对添加碰撞排除后，空载探针在 6.8 s 内没有数值警告和自碰撞。末帧底盘达到 0.300 m、0.400 rad，左夹爪内外驱动关节约为 −0.391 rad 和 0.394 rad，四处闭合约束的各轴残差绝对值不超过 0.22 mm。

## 原生挂载实现验证

- 在隔离的 USD 环境运行 `python scripts/prepare_agibot_g1.py /tmp/steward-g1-spike/G1_omnipicker/robot.usda /tmp/steward-g1-spike/g1-final.zip`。转换归档在锁定的 MuJoCo 4.0.0 环境加载，包含四个 `connect` 和两个线性联动约束。`StewardHost(..., scenario="phase0-kitchen", body="agibot-g1")` 通过起点穿透检查，原厨房场景挂载后的模型仍含四个 `connect`。
- `uv run --locked python -m pytest -q tests/test_embodiments.py::test_g1_start_requires_its_native_asset` 通过。缺本地归档时返回需配置 `STEWARD_AGIBOT_G1_MJCF` 的错误。
- 用原厨房布局和固定的模拟基座姿态 `(-0.26, 1.52, π/2)` 做独立接触实验。将左夹爪举到 1.09 m 后，保持虚拟伸长 0.41 m、前倾 0.22 rad，分步降到 0.96 m，再闭合。MuJoCo 读到两侧指尖对杯子的法向力分别约 2.68 N 和 4.36 N。抬到 1.07 m 后保持 0.5 s，杯底由约 0.900 m 上升至 0.992 m。张开夹爪后无双指持杯状态，杯子回落到原台面。实验设置基座起点仅用于标定，正式任务从默认出生点开始。
- 首轮厨房探测确认可识别杯子和桌子。调校将仿真头部相机放到本体碰撞网格前方，并将底盘轮廓合并为一个以根为中心的规划包围盒。真实腕口接触仍由原生网格和闭链决定。
- G1 在仿真时钟为零时执行 `WorldSim.reset()`。通过机器人端口读取下一帧后，Ego 重建估计器、清除上一 Episode 的角色，挂载模型仍保留四个 `connect`。
- 通过 `steward up --scenario phase0-kitchen --body agibot-g1 --no-dispatch-task` 启动 CLI，关闭 Harness 并使用临时目录、动态端口。启动响应和机器人 `/identity` 均报告 `agibot-g1`，独立 Ego 进程的 `/ego/summary` 正常响应。

## `cup_to_table` 任务验收

- 验收使用本地归档 `var/steward/imports/agibot-g1/g1-grip.zip`，SHA-256 为 `ae1cdb3e471a392ce761abda41f184b9708bfac9ea7fc2ea3899ae4ce1f6f252`。用 `python scripts/prepare_agibot_g1.py var/steward/imports/agibot-g1/source/robot.usda <归档路径>` 生成，转换环境同资产转换实验。重新转换后逐项核对 ZIP 内容，与验收归档一致。厨房仿真使用 0.5 ms 步长、椭圆摩擦锥和 8 次无滑移迭代。
- 从 `phase0-kitchen` 默认出生点运行现有脚本，种子为 11。完成探索、抓杯、运输、松爪和退回。松爪后 MuJoCo 中有杯底与桌面的接触，世界关系为 `w:cup-1 supported-by w:table-1`，Observer 泄漏数为 0。
- 在锁定环境设置 `STEWARD_AGIBOT_G1_MJCF`，运行 `uv run --locked python -m pytest -q -s tests/test_e2e.py::test_g1_cup_to_table_end_to_end`，1 项通过，耗时 112.42 s。任务结束时夹爪空载，MuJoCo 的物理警告计数均为 0。通过 WCA 重载同一场景后，Ego 重建估计器，模型仍有四个闭链约束。
- Phase 0 的 Ego 回执将杯子标为已观测，证据来自现有的理想检测器。回执的 `postcondition.ok` 仍为 `null`。桌面支撑由独立的世界侧断言核实。
