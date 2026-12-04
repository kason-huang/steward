# Validation

## 规格校验

`npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive`：17 项通过。

## 行为检查

- `node --test tests/console-navigation.test.mjs`：29 项通过。
- `MUJOCO_GL=osmesa uv run --locked python -m pytest -q tests/test_console_navigation.py`：1 项通过。
- Chrome 实际页面显示当前运行本体为 AgiBot G1 Omnipicker。使用浏览器内的模拟加载响应检查进行中提示、按钮禁用、重复点击、失败原因跨刷新保留、取消、重试及成功后显示已确认本体。验收继续使用正在运行的 G1 Episode。
- `git diff --check`：通过。
