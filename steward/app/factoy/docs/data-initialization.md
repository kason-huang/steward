# 初始化工厂业务数据

在工厂 Console 顶部进入「数据初始化」。可以录入物料编码、名称和库位，为新库位设置期初数量，也可以预建一张或多张待处理订单。使用「载入默认样例」可预填物料和清单。已有库位保留当前库存，重复提交同一批次会返回原有订单号。

初始化只需要下单服务、库存服务和工厂 Console。以下命令从仓库内层的 `steward/` 目录分别启动三个服务。用 `--data` 指定同一套业务数据目录且使用 `materials --empty` 时，库存从空库开始。该参数只跳过默认期初数据的写入。

```sh
.venv/bin/python -m steward.factory --data var/factory/custom materials --empty
.venv/bin/python -m steward.factory --data var/factory/custom orders
.venv/bin/python -m steward.factory --data var/factory/custom console
```

也可向 Console 发送 `POST /api/data-init`。提供 `batch_id`、`materials` 和 `orders`，网络重试时复用原批次编号和原请求。

```json
{
  "batch_id": "warehouse-opening-01",
  "materials": [
    {"material_code": "M01", "name": "蓝色零件", "location_code": "R01-L01-P01", "quantity": 8}
  ],
  "orders": [
    {"lines": [{"material_code": "M01", "quantity": 2}]}
  ]
}
```

## 案例重置

点击「案例重置」并确认后，初始工厂场景重新载入，篮子为空，按当前场景配置恢复库存（原 Factory 每种 3 件，Inventory 共 67 件），当前订单和取料记录清空。旧数据库的 SQL 备份保存在各服务数据目录的 `case-reset-archives/` 下。执行中的订单结束后才能重置。若重置中途失败，可在同一页面再次点击「案例重置」继续。
