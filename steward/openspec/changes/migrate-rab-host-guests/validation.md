# Validation

## 规格

- OpenSpec 2.2.0 `validate --all --strict --no-interactive` 通过 6 项。

## 原版整屋

- 原生预览使用 RobotAgentBench `cf9c1e3659f28a960a7e6864523b3b439edd54e8`、`host_guests_seed001`（Episode 1，seed 1）、布局 `ID_43_LIVING_STRAIGHT.usdc`。原布局配置为 `generated_rooms/compact_host_guests_01_d147088e6a61/launch.json`。恢复层在 `var/steward/imports/rab-host-guests-original/episode-1/room.usdc`，SHA-256 为 `02b5af779e187b1b547d6d106c46e278e9d8cba1ea3a25453560eb4045bafec8`。同目录的 `native-overview.png` 与用户图中的布局、家具和出发位置相符。
- USD 使用米、Z 向上。转换保留家具和物件的世界坐标，从刚体的世界变换提取 G1 底盘位姿 `[-0.632583359, 5.925544776, 0]` 和四元数 `[0.678190801, 0, 0, 0.734885867]`（wxyz）。G1 应用保存姿态 042 的左臂角度，升降柱和夹爪使用 Steward 的初始设置。分柜体保留橱柜的原始网格，避免把厨房通道并入障碍物。332 组视觉网格保留漫反射贴图与 UV。渲染使用 MuJoCo 的灯光和漫反射，原版某些可动门、布料、灯具与包装使用固定或简单刚体碰撞。源场景的旧版手提箱 USD 引用在恢复环境中未解析。
- 墙体、地板、沙发座面、货架层板和托盘凹槽使用与原版位置相符的独立碰撞体。打开整屋后让物理演进 0.65 秒，核对书由沙发支撑、雪碧和奥利奥由原货架支撑、托盘由原茶几支撑。MuJoCo 警告计数为零，qpos 有限值检查通过。缺少资产配置或布局 ID 错误时，场景加载报告错误。
- Chrome 实测初始场景为 `phase0-rab-host-guests-original`，G1 头部相机为 480×360。点击 Console 的重置按钮后出现 `episode/reset`，Episode 从 1 变为 2。机器人端口访问 `/wca/host-guests` 返回 404。MuJoCo 俯视图与浏览器验证记录位于 `var/steward/runs/host-guests-original.9n4FIP/`。
- 世界侧验收测试将两件茶点摆到托盘内区、将书放到边桌，经过物理稳定后结果为成功，干扰品继续由各自货架层板支撑。该测试通过场景编辑设置物件位置。另运行 `tests/test_scene.py`，36 项通过。两份启动 README 通过 `pnpm run verify-translation-pairing steward/README.md`。
- `.venv/bin/steward demo --scenario phase0-rab-host-guests-original --seed 1 --speed 1.5` 通过 Ego 观测识别了奥利奥、雪碧、茶几托盘和书。脚本在奥利奥的停靠规划处停止。靠墙方向没有足够的转身空间，其余方向的停靠与墙或货架冲突。三项均未归位，货架干扰品未移动，Observer 真值泄漏为 0。报告见 `var/steward/runs/host-guests-original-baseline.VU4uwx/report.json`。
- 真实自主运行使用 `deepseek-flash`、Phase 0、seed 1 和 `--dispatch-task --freeze-idle --speed 2 --turn-budget-s 450`。G1 自主从原厨房出生点进入客厅并到达货架旁，预测到一条可抓奥利奥的方案。继续检查雪碧的抓取停靠时，墙体、货架和臂展限制阻止了可行方案，模型回合以 `turn-budget` 结束。三项均未归位，干扰品仍在货架，Observer 真值泄漏为 0。会话 `session-7890ffbe-d2d1-4be5-b36a-5fd14b4ad6f3` 的终态位于 `var/steward/runs/host-guests-original-agent.BoPpsv/evidence/host-guests-final.json`。该运行采用补齐衣帽架原生圆柱和球体之前的整屋版本。
- `.venv/bin/python -m pytest -q tests/test_host_guests_original.py tests/test_e2e.py::test_g1_cup_to_table_end_to_end` 最终 3 项通过。第一次合跑杯子上桌后，重载请求超时，复跑中重载通过。原版任务的端到端验收仍待完成，保留原版布局、货架位置和 G1 出生点作为后续调试的基准。
- 跨机器部署使用 `assets/rab-host-guests-original/` 和 `assets/agibot-g1/g1.zip`。关闭两个资产路径覆盖后，运行 `tests/test_host_guests_original.py tests/test_embodiments.py::test_g1_start_requires_its_native_asset`，3 项通过。通过 `pip wheel --no-deps .` 生成 wheel 后，在 checkout 外安装到隔离目录，确认 Python 包、房间和 G1 文件均来自该安装目录。使用全新的数据目录加载并渲染布局 43，确认四个夹爪闭链约束与货架物件初始支撑。wheel SHA-256 为 `e5d0b7c2ee6347ee5f252a04272e930bc1e4629739f68c3244c779051f355bae`。
- 左夹爪在改动前开场即垂直朝下，世界高度为 1.108 m。应用记录的七个左臂角度后，初始高度为 1.231 m。重置恢复该高度和朝向，对应场景的 2 项测试通过。新 Console 经 Ego API 完成一轮 `look_around`，左手在底盘坐标系中的高度从 1.228 m 稳定到 1.208 m，运动状态为 `ready`。更新后的 wheel 独立安装检查通过，SHA-256 为 `abe06c483a9e19a3d368d4d0ed3a2ba784425e22c9678d0143b4d6e5c4af8f7a`。
- `tests/test_host_guests_original.py tests/test_embodiments.py` 共 11 项通过，覆盖新数据目录中的场景列表、原版场景所列的 G1 本体及其他场景切换。`node --test tests/console-navigation.test.mjs` 共 16 项通过。

## 原版厨房转角柜

- 规格校验通过。使用 OpenSpec 2.2.0 执行 `openspec validate migrate-rab-host-guests --strict --no-interactive`。
- 行为回归使用 MuJoCo 4.0.1，执行 `.venv/bin/python -m pytest -q tests/test_host_guests_original.py tests/test_scene.py`，42 项通过。两块凸网格均覆盖实体内部，原误碰点外侧没有碰撞网格。旧场景装载时修正原装碰撞体，并保留改过的碰撞设置。
- 在原版布局 43 的保存出生点，通过 `POST /ego/body/command` 完成九段原地左转。编码器累计角度在 180° 的 0.02 弧度容差内，底盘平移在 0.02 米容差内，运动状态为 `ready`。默认端口上的 Console 已装载柜体新网格。

## 紧凑回归场景的行为

- 相同固定布局使用 seed 11、Phase 0、MuJoCo 4.0.1 和本地 G1 原生 MJCF。Chrome 在隔离 Console 验证来访请求、实时 G1 相机、重置生成新 Episode、世界侧结果初态，以及机器人端口对 `/wca/host-guests` 返回 404。
- `.venv/bin/python -m pytest -q tests/test_host_guests.py tests/test_chat.py` 首轮 22 项通过。派发测试扩展到来访请求后，`.venv/bin/python -m pytest -q tests/test_chat.py -k scenario_task` 对厨房和来访场景均通过，验证重置后新建会话。
- 首轮脚本从默认出生点经 Ego API 成功把雪碧放入木托盘。奥利奥初次夹到后在起升中触发保护，整体未通过。Observer 真值泄漏数为 0。
- 校准后的脚本用 `.venv/bin/steward demo --scenario phase0-rab-host-guests --seed 11 --speed 4` 从默认出生点运行。退出码为 0，三个目标均已释放并由指定支撑面承托，两件茶点保留在同一木托盘的内区，干扰品仍在货架上，Observer 真值泄漏数为 0。运行耗时 338.5 秒，仿真时间 323.0 秒，报告位于 `var/steward/runs/host-guests-script.5XNX2s/report.json`。
- 首轮真实 Ego Harness 自主运行使用 `deepseek-flash`，选择先处理书。记录到 `carried-object-lost` 后触发运动保护，Agent 结束回合并报告现场。三项结果均未通过，Observer 真值泄漏数为 0。会话 ID 为 `session-1f38bab5-93c0-4a77-acc4-dd641a06438f`，现场材料位于 `var/steward/runs/host-guests-agent.NhhzUr/`。
- 校准后的实际自主验收使用 `.venv/bin/steward up --scenario phase0-rab-host-guests --body agibot-g1 --seed 11 --phase phase0 --dispatch-task --freeze-idle --speed 4 --turn-budget-s 540` 和单独的 Ego Harness home。模型 `deepseek-flash` 从来访请求和家庭记忆自行决定先搬奥利奥、再搬雪碧、最后归位书。回合正常结束，世界侧三项均成功，干扰品仍由货架支撑，Observer 真值泄漏数为 0。会话 ID 为 `session-d36a7f91-1966-4b08-8221-ca2dfe880cfa`。终止时约 340 秒仿真时间，终态 JSON、动作事件、Console 会话及截图位于 `var/steward/runs/host-guests-agent.mpfwWm/`。
- G1 杯子上桌、机器人端口访问隔离和单件托盘补货合跑通过 7 项。运行命令为 `.venv/bin/python -m pytest -q tests/test_e2e.py::test_g1_cup_to_table_end_to_end tests/test_e2e.py::test_robot_port_exposes_no_world_state tests/test_stock_wooden_tray.py`。

## 紧凑回归场景的资产

按 [RobotAgentBench 0.1.7 清单](https://github.com/AetherLabsAI/RobotAgentBench/blob/fa207f52d8da139f591f9dc590eb002c58f72383/resources/assets-0.1.7.json) 固定 Hugging Face 资源修订 `8c0c1c95f29dd658476e1ad8572ebf960ba98aa2`，逐项核对被提取的资源成员 SHA-256。任务物件属 RobotAgentBench contributors / AetherLabsAI，许可为 CC BY 4.0。采用 MuJoCo 和 4.0.0 的 USD 解码环境转换为 Steward 模板。

| 物件 | USD 成员与 SHA-256 | 导入物理尺寸与质量 |
| --- | --- | --- |
| 雪碧 | `libraries/current_assets/all_assets/sprite_c1/asset.usda`，`c8b1fccdaaaf7921ee29a85e5fbd1327164cbed7177e1c390b79e31fadf195e2` | 0.0664 × 0.0664 × 0.122 m，0.355 kg |
| 奥利奥 | `libraries/generic_current/assets/house_scene_l1/demo_sim/newcans/bags/oreo_gf_pack/asset.usda`，`c7388eacaf6138a25f9c42f99910a5a94cfa61d3f9d29afe8dae2fb9f4016a5d` | 原始外形 0.205 × 0.034 × 0.135 m，场景碰撞厚 0.056 m，质量 0.08 kg |
| 红书 | `libraries/current_assets/all_assets/book_red/asset.usda`，`51eec72e59abcad17411ffdda8c1b6b278438c1b326397a10c143d4ed0504026` | 原始外形 0.18 × 0.25 × 0.018 m，场景质量 0.24 kg |
| 西柚汽水 | 已验收的 [补货任务资产](../archive/2026-12-02-migrate-rab-stock-wooden-tray/validation.md#资产) | 沿用原模板，0.355 kg |

奥利奥与书封面相关的归档分片 010 和 002 下载时连接重置。本机使用发布版的备用奥利奥包装网格并加入刚体盒碰撞体。书和奥利奥各有一张未取得的贴图，转换时仅省略其渲染引用。现有导入器保留漫反射色和几何。

书在沙发上以长边竖立，夹爪沿接近方向对合。保留原视觉网格，使用厚 0.055 m 的碰撞盒作为首版硬壳书的物理近似。奥利奥包装夹持面与货架前沿平行。隔离 MuJoCo 接触试验测到书从约 0.83 m 抬至 1.06 m，奥利奥从约 0.97 m 抬至 1.09 m。原边桌位置的搬运记录出现底盘受阻，场景扩大了边桌前的通行空间，并让 Ego 观测到独立的沙发座面。

## 茶几旁默认出生点

- 规格校验使用 OpenSpec 2.2.0 执行 `validate --all --strict --no-interactive`，9 项通过。启动 README 和迁移说明的双语校验及升级指南格式校验通过。
- 行为检查在 4090-3 使用 MuJoCo EGL 执行 `.venv/bin/python -m pytest -q tests/test_host_guests_original.py tests/test_scene.py`，43 项通过。覆盖空数据目录、已有原始位姿、保留自定义位姿、重置和原厨房转身回归。
- 构建 wheel 后，在独立目录中从 wheel 导入代码并使用自带资产生成场景。G1 根位姿为 `(-1.95, 0.98, 0)` 米、航向 180°，录制位姿仍保存在来源记录中。这一轮未重跑完整自主会客任务。
