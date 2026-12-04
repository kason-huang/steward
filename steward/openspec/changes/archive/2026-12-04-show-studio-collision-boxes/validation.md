## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate show-studio-collision-boxes --strict --no-interactive` 通过。

## 行为检查

- `OPENBLAS_NUM_THREADS=1 MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py --tb=short` 通过 9 项，包含碰撞几何尺寸与位姿、相机独立和模型 CRC 保持。
- `node --test tests/console-navigation.test.mjs` 通过 26 项。
- 以 Chrome 打开隔离的 `phase0-kitchen`，确认叠加默认关闭，打开后画面变化，关闭后叠加消失，切换期间没有请求新模型，返回图像模式时按钮隐藏。
- 4090-3 重启后的 RAB 原版招待场景中，开关使世界 Studio 状态帧大小由 14768 字节变为 42424 字节，模型 CRC 保持一致。关闭后状态帧恢复原大小。
- 中英文 README 配对检查通过。
