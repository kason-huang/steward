# Validation

## 规格校验

- `npx --yes @fission-ai/openspec@2.2.0 validate show-world-object-bounds --strict --no-interactive` 通过。
- 归档后运行 `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive`，18 项检查通过。

## 行为验收

- `.venv/bin/python -m pytest -q tests/test_host.py tests/test_views.py` 通过，24 项测试。
- 使用本机 Chrome 和 Playwright 访问默认家务整理场景。确认物体列表、默认无选择、换选、手动清除、标签关闭时仍显示、切换相机后重新投影。观察餐桌截图，虚线包围桌面与桌腿。
- 浏览器拦截 Console 状态响应，分别注入餐桌倾斜及移除状态，确认线框随完整朝向变化以及选择自动清空。

## RTX 4090-3 同步验收

- `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_host.py tests/test_views.py` 通过，30 项测试。
- Console JavaScript 语法检查通过。用 Node.js 验证物体列表、12 条虚线边、换选、绕 X 轴旋转和移除所选物体。
- `npx --yes @fission-ai/openspec@2.2.0 validate world-object-bounds --type spec --strict --no-interactive` 通过。
