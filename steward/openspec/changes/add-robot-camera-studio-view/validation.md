# Validation

- MuJoCo 4.0.1 下运行 `.venv/bin/python -m pytest -q tests/test_host.py -k studio`，3 项通过。覆盖头部和广角相机选择、场景重置后的重新绑定、World Studio 独立运行和无效相机请求。
- 运行 `node --test tests/console-navigation.test.mjs`，16 项通过。
- Chrome 在 `phase0-stock-wooden-tray` 中验证 AgiBot G1 头部相机。图像和 Studio 3D 都显示桌子、托盘和夹爪。两路 Studio 使用独立地址，下方切回图像时上方继续运行。模拟下方 Studio 启动返回 HTTP 503 后，界面恢复图像并显示原因。
