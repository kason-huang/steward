# 工厂拣料 Console

在订单页选物料并创建订单。打开详情后查看当前场景的 World State 和 Ego State。待场景就绪，点击「启动任务」。订单详情复用原版 Steward 的可操作仿真视图和下方诊断面板。右栏显示逐项进度、取料记录及本单只读的 Ego Harness 执行记录。Ego State 下方的机器人活动框显示下单系统和库存系统的实际 HTTP 调用、业务目的及状态。订单详情可切换拣料全景、料框与篮内近景、D01 交付近景，视角和渲染帧率与原版 Console 共用。本单执行期间，原版 Console 的场景、仿真控制和对话操作暂时锁定。库存页按物料名称或编码查询当前库存。

工厂订单详情的独立模板是 [workspace.html](../factory/workspace.html)。工厂界面的样式和订单交互可以分别在 [workspace.css](../factory/workspace.css) 和 [workspace.js](../factory/workspace.js) 中调整。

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
