## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate show-skill-call-arguments --strict --no-interactive` 通过。

## 行为检查

- `MUJOCO_GL=egl .venv/bin/python -m pytest -q tests/test_thinking.py tests/test_chat.py` 通过 42 项。
- `node --test tests/console-navigation.test.mjs` 通过 26 项。
- Chrome 回放实际会话的 6 条调用，核对底盘前移 0.20 米、抓取目标 `e:2` 和收据 `rcpt-5`。浏览器另用测试数据验证长参数展开和收起。
- 运行中的机器人仍持有雪碧，保留现场。参数投影和全文接口待下一次服务重启启用。
