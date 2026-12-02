# 验收

- 规格校验：`npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` 通过，4 项。
- 仿真与隔离：`.venv/bin/python -m pytest -q tests/test_host.py tests/test_console_navigation.py tests/test_e2e.py::test_robot_port_exposes_no_world_state` 通过，8 项。WebSocket 帧包含当前 WorldSim 的完整积分状态。机器人关节运动、重置和切场景后均收到对应状态。机器人端口拒绝开放 Studio。缺少 Studio 组件时 Console 仍可访问。
- Console 回归：`node --test tests/console-navigation.test.mjs` 通过，16 项。
- 浏览器：macOS Chrome、MuJoCo 4.0.1、`phase0-chores`。通过 Playwright 验证默认图像、切到 Studio、保留 Ego、切回图像、启动失败提示与图像回退。Studio 从当前仿真收到模型和二进制状态帧，WebGL 成功绘制，拖动可改变视角。
- 构建：仓库根目录 `pnpm run build` 通过，10 项。
- Preview 范围：本机浏览器与独立 Studio 镜头。只读模式下 Studio 自带的控制连接状态可能显示「Connecting」，浏览器与仿真间的状态流仍在更新。Edge 尚未单独验证。
