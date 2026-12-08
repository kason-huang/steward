# 验证记录

## 规格检查

`npx --yes @fission-ai/openspec@2.2.0 validate clarify-ego-state-display --strict --no-interactive` 通过。

## 行为检查

- 4090-3 使用 Mesa EGL 运行 `.venv/bin/python -m pytest -q --tb=short -x tests/test_views.py tests/test_robocasa_control.py`，27 项通过。验证背景线框、物体填充以及绘制时复用渲染模型。
- `node --test tests/console-navigation.test.mjs` 36 项通过。验证选中的框可见，背景标签不遮挡，真值对照只画匹配对象。
- 从本机 Chrome 打开转发后的装洗碗机场景，确认 Phase 0 视图有 30 条跟踪轨迹，地板和背板未重复填充。选中杯子并打开真值对照，核对详情和实际画面。

### 剩菜场景复查

- 复用上述 Python 和 Node 回归命令，分别通过 27 项和 36 项。验证高柜与小型电器使用线框，打开 2σ 时只绘制一个选中轨迹的误差圈。
- 4090-3 以 Mesa EGL 渲染「存放剩菜」Phase 0 的实际 Ego JPEG。130 条轨迹全部保留，原来实心显示的高柜、炉灶、咖啡机、烤面包机和纸巾架均改为线框，碗仍以填充框显示。

### 当前操作目标

- 复用 Mesa EGL Python 回归命令，28 项通过。启动执行器作业后从 Ego API 读取抓取目标和放置目标，完成或停止后确认目标清除。测试替换了运动工作线程。
- `node --test tests/console-navigation.test.mjs` 37 项通过。验证当前机器人和 Episode 限定、金色自动高亮与青色手动高亮、未知实体跳过、停止和策略未报告实体的处理。
- 部署后通过转发核对 Console、当前机器人身份和 Studio 3D。
