# 验证记录

## 外观与物理

- 以 RobotAgentBench 0.1.7 的 G1 USD 生成 `var/steward/imports/agibot-g1/g1-original-appearance.zip`。在独立 OpenUSD 环境使用 MuJoCo/mujoco-usd 4.0.0，执行 `python scripts/prepare_agibot_g1.py var/steward/imports/agibot-g1/source/robot.usda <新归档路径>`。再次生成的 ZIP 内容逐项一致。部署归档 SHA-256 为 `75650e2c7597f79e627db782d250149a71f411f1ec70d059d81d88250ccb06c3`。
- 在 MuJoCo 4.0.0 中分别挂载旧、新归档到相同场景。断言 41 个 G1 碰撞几何的姿态、尺寸、碰撞位掩码和接触参数一致，新归档的碰撞组在默认视图隐藏。关节、质量、惯量、执行器与等式约束一致。静置 0.25 s 后的关节位置数组完全一致，模型包含 4 个夹爪闭链约束。
- 检查面罩为源材质的黑色，胸甲为源材质的暖白色，底盘的红色面集使用源底色。以同一镜头保存前后截图，并经运行中的 Console / WCA 请求验证部署后的渲染。截图位于 `var/steward/runs/agibot-g1-appearance/`。画面使用 MuJoCo 的灯光与材质响应。

## 回归

- 配置新 G1 归档和西柚汽水罐模板，运行 `uv run --locked python -m pytest -q -s tests/test_stock_wooden_tray.py`。5 项通过，包含从默认出生点抓取、搬运、在托盘内释放和承托的端到端回归。Observer 泄漏数为 0。
- `pnpm run verify-translation-pairing steward/README.md` 通过。OpenSpec 2.2.0 的 `validate --all --strict --no-interactive` 通过。

## Studio 3D 对照

- 使用 MuJoCo Studio 4.0.1 的 Filament 渲染相同 G1 镜头，复现先前归档的金属色反射。重建 `g1-studio-appearance.zip` 后，6 个源 USD 未声明金属度的材质显式使用 0。新旧归档的底色、粗糙度及实测碰撞、惯量、驱动和约束参数相同。Studio 用归档 SHA-256 为 `f47acfca4766c6b74daa5823dbd58680cdb4a6cc651d9a4ec0abae22e9a57ec5`。
- 通过本机 Chrome 在真实 Console 切换「图像」和「Studio 3D」，检查新模型加载、浅色外壳及黑色面罩、近侧墙切除后露出的轮式底盘。对照截图位于 `var/steward/runs/agibot-g1-appearance/studio-comparison/`。
- 使用项目 `.venv` 的 MuJoCo 4.0.1，运行 `python -m pytest -q tests/test_host.py::test_studio_stream_follows_world_motion_reset_and_scene_load tests/test_host.py::test_missing_studio_keeps_the_console_available`，2 项通过。检查 Web Viewer 使用与默认视角相同的近侧墙剖切，仿真模型的几何组保留原值。
