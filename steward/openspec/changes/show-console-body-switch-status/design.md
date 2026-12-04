# Design

## Context

场景工具栏通过 `POST /wca/episode` 加载场景，轮询 `GET /console/state` 读取已运行的 Episode。共用错误区会在正常轮询时清空。

## Goals / Non-Goals

用同一轮加载请求驱动进度、按钮锁与失败提示。运行本体来自已加载 Episode 的状态。交付限于 Console 状态反馈。

## Decisions

- 使用独立的场景加载提示和错误区，使它们与通用状态轮询解耦。
- 本体标签根据已加载的 `embodiments` 渲染，所选目标只用于加载中的提示。等待加载响应并完成一次状态刷新后恢复按钮。
- 再次确认加载时清除上一条加载错误。取消确认保留原来的提示，重复点击不会提交第二个请求。
