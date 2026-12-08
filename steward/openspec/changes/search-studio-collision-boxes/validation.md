# 验证记录

## 规格检查

`npx --yes @fission-ai/openspec@2.2.0 validate search-studio-collision-boxes --strict --no-interactive` 通过。

## 行为检查

- `node --test tests/console-navigation.test.mjs` 35 项通过。覆盖按中文名称和 ID 筛选、选择匹配项，以及搜索无结果时保留当前叠加。
- 使用 Mesa EGL 和软件渲染执行 `.venv/bin/python -m pytest -q --tb=short -x tests/test_robocasa_control.py tests/test_host.py`，24 项通过。核对第 4 组碰撞盒的线框数据在选中时发出，模型校验值保持一致。
- 从本机 Chrome 访问 SSH 转发的 Console，在装洗碗机场景切到 Studio 3D。搜索 `counter_1_left_group_1_main` 后候选列表只保留匹配对象，按 Enter 后显示 10 个碰撞盒，清空选择后移除叠加。
