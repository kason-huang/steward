## 行为

- `.venv/bin/python -m pytest -q tests/test_host.py -k 'appearance or episode_load_and_reset'` 通过 2 项。覆盖由 CLI 配置的初始模式、World Control API 应用所选外观、未提供外观时沿用已应用值、重置和无效值返回 HTTP 400。
- `node --test tests/console-navigation.test.mjs` 通过 16 项。
- 在实际运行的厨房 Console 中用 Chrome 验证启动值、下拉框选择经状态轮询保留、点击加载应用、页面刷新保留已应用值、重置撤销未应用的草稿，以及再次加载纹理模式。
- 双语 README 命名文档对校验通过。

## 规格

- OpenSpec 2.2.0 严格校验通过。
