# Proposal

## Why

切换本体会重新编译场景并启动对应的 Ego Runtime。已构建场景在切换时缺少持续提示，快速轮询也会清除当前共用错误区的内容。

## What Changes

- Console 在接受加载操作后显示正在加载的目标，并暂时禁用加载按钮。
- 加载完成后，场景栏显示后端确认的当前本体。加载失败后保留原因，直至下一次确认加载。

## Capabilities

### New Capabilities

### Modified Capabilities

- `episode-lifecycle` — 增加 Console 场景加载与本体切换的状态反馈。

## Impact

涉及 Console 场景工具栏、相关前端测试和使用说明。后端加载契约沿用现有接口。
