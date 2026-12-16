# 工厂拣料离线回放

当前案例为订单 `O-4082524c56714d83`，使用 `app-01` 的 `3197a4b788` 录制。Cobot Magic 从每种 3 件的期初库存各取 1 件，整篮交付到 D01。回放包含货架和篮内近景、库存扣减、订单回写及每次业务调用的用途。

从仓库内的 `steward/` 目录启动静态服务。

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory app/factoy/replay
```

浏览器打开 [工厂拣料回放](http://127.0.0.1:8765/)。可播放、暂停、拖动时间线、调整倍速、跳到各订单阶段，或直接打开料框和 D01 的近景。回放末帧保留交付验收结果。

案例记录由同一次 Cobot Magic 仿真采集，包含 World State、Ego State、订单进度、库存和下单系统的实际请求。播放只读取归档的数据和图像，运行时无需仿真器、机器人服务或模型凭据。回放包结构参考 [Steward PR #68](https://github.com/hengliao1972/steward/pull/68)。

可用 `python -m steward.factory.replay_capture --help` 查看录制参数。录制应在库存已经准备好的独立仿真场景中执行。
