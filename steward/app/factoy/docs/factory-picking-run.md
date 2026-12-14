# 工厂拣料 Console

在订单页选物料并创建订单。打开详情后查看当前场景的 World State 和 Ego State。待场景就绪，点击「启动任务」。订单详情复用原版 Steward 的可操作仿真视图和下方诊断面板。右栏显示逐项进度、取料记录及本单只读的 Ego Harness 执行记录。Ego State 下方的机器人活动框显示下单系统和库存系统的实际 HTTP 调用、业务目的及状态。订单详情可切换拣料全景、料框与篮内近景、D01 交付近景，视角和渲染帧率与原版 Console 共用。本单执行期间，原版 Console 的场景、仿真控制和对话操作暂时锁定。库存页按物料名称或编码查询当前库存。

工厂订单详情的独立模板是 [workspace.html](../factory/workspace.html)。工厂界面的样式和订单交互可以分别在 [workspace.css](../factory/workspace.css) 和 [workspace.js](../factory/workspace.js) 中调整。

## 查看 DeepSeek 请求

在订单详情右侧的「本单执行记录」旁点击「DeepSeek 请求」。面板默认打开最新一条，可按序号和时间切换。阅读历史内容时，新请求只更新列表，点击「最新」即可跟进。按消息查看系统指令、对话和工具定义，或用「查看 JSON」「复制 JSON」读取含模型参数和扩展字段的请求体。

新订单的 Ego Harness 在调用 DeepSeek 时按订单和会话保存请求体，包括同一会话的辅助请求和重试。记录不含 HTTP 请求头，已配置的 DeepSeek 密钥会被替换。请求可能包含业务数据和工具输出，仅在受信任的本机或 SSH 隧道中查看。压缩文件保存在机器人 Harness 目录的 `factory-prompts/<订单号>/<会话 ID>/` 下，默认路径为 `var/dsh/robot-1`。若仿真指定了其他 `--robot-harness` 目录，启动工厂 Console 时传入同一路径作为 `--robot-home`。

没有原始请求的历史订单按会话日志中的步骤还原上下文。面板会标注来源，历史还原无法精确重现重试、上下文压缩或传输格式。部署此功能时需在订单结束后重启仿真和工厂 Console。

## 启动

从仓库内的 `steward/` 目录运行。首次运行先按 Steward 的说明安装 Python 依赖和 `ego` profile，并配置模型凭据。 [Steward 启动说明](../../../README.zh.md#与-deepseek-harness-一起运行)

在不同终端启动物料和下单服务。两者默认分别监听本机 7482 和 7481，SQLite 默认保存在 `var/factory/`。

```sh
.venv/bin/python -m steward.factory materials
.venv/bin/python -m steward.factory orders
```

从场景配置与当前库存构建仿真数据，再启动独立的 Steward 仿真。无图形桌面的 Linux 可设置 `MUJOCO_GL=osmesa`。在 910C 上可同时设置 `GALLIUM_DRIVER=softpipe`。Ego Harness 在 Linux 上需要可用的系统沙箱，例如 bubblewrap。

```sh
.venv/bin/python -m steward.factory scene --world-data var/factory/world --materials http://127.0.0.1:7482
.venv/bin/python -m steward.cli --root var/factory/world up --scenario factory-picking --no-dispatch-task
```

启动工厂 Console，浏览器打开 `http://127.0.0.1:7480`。远程仿真可用 SSH 转发该端口。

```sh
.venv/bin/python -m steward.factory console
```

## 更换场景

以默认场景 JSON 为模板，修改机器人、货架、物料、篮子和交付点。各服务及 `scene` 命令共用同一个 `--config` 参数。参数放在子命令前面。切换另一套库存布局时，三个服务使用新的 `--data` 目录，Steward 使用新的 `--world-data`。库存位置和仿真实物使用相同的库位编码。 [默认场景配置](../factory/default_scene.json)

每张订单复用当前场景。上一单交付后需要再次准备空篮。可在没有进行中任务时按上面的命令，用当前库存余额重建并重新加载场景。这保留订单、库存余额和会话记录。

[需求规格](factory-picking-requirements.md) · [应用设计](factory-picking-design.md)

查看 [工厂拣料成功案例的离线回放](../replay/README.md)。

[Agent Loop、入篮判断与逐件扣减实例](factory-agent-loop.md)
