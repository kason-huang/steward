# 验证记录

## 规格检查

- `npx --yes @fission-ai/openspec@2.2.0 validate --all --strict --no-interactive` 通过 20 项，0 项失败。

## 行为检查

- `MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json LIBGL_ALWAYS_SOFTWARE=true .venv/bin/python -m pytest -q tests/test_views.py tests/test_host.py` 通过 29 项。覆盖同一 Host 两个页面和默认视图，以及机器人端首次取帧时补发本页配置。
- `node --test tests/console-navigation.test.mjs` 通过 31 项。覆盖两个面板共同更新本页视角和键盘导航。
- 在本机 `7527` 预览使用 Firefox 运行 `python3 /tmp/steward-check-console-view-isolation.py`。两个窗口分别选择西南视角和正上方，连续 12 秒取得 47 对采样，两端的 World State 和 Ego-State 都保持自己的方位。刷新一个窗口后，另一个窗口仍保持原视角。仿真时间保持 0 秒。关闭已完成的旧复跑预览释放 GPU 资源后完成硬件 EGL 验收。[采样记录](../../../var/steward/robocasa-chat-preview/evidence/console-view-isolation.json)
