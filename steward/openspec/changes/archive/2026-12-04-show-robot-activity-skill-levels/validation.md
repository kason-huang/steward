## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate show-robot-activity-skill-levels --strict --no-interactive` 通过。

## 行为检查

- `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_thinking.py tests/test_chat.py` 通过 41 项，覆盖调用关联、会话隔离与 Chat 轮询返回的层级信息。
- `node --test tests/console-navigation.test.mjs` 通过 26 项，覆盖活动框的 S0、S1、S2 显示。
- Chrome 在当前 Console 页中回放真实会话的 29 条调用，显示升降柱到位和抓取预测不可行。活动框同时保留 16 条运行时活动记录。
- Chrome 打开运行中的 Console，确认同一滚动框内显示 6 条真实技能调用和 12 条活动记录。最后一条技能调用显示 S1 抓取执行成功。
