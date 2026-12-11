import pytest

from steward.factory.console import Console
from steward.factory.http import serve
from steward.factory.materials import Materials
from steward.factory.orders import Orders
from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.net import HttpError, call


def test_initialize_business_data_without_world(tmp_path):
    stock = serve(lambda *args: warehouse.dispatch(*args), 0)
    orders = serve(Orders(tmp_path / "orders.sqlite3", "D01", stock.url).dispatch, 0)
    warehouse = Materials(tmp_path / "stock.sqlite3", [], orders.url)
    stock.start()
    orders.start()
    config = read_config(DEFAULT_SCENE)
    app = Console(orders.url, stock.url, "http://127.0.0.1:1", config, tmp_path / "sessions")
    console = serve(app.dispatch, 0).start()
    try:
        url = console.url + "/api/data-init"
        assert call("GET", url + "/template")["materials"][0]["material_code"] == "M01"
        item = {"material_code": "TEST-M", "name": "验证物料", "location_code": "T-01", "quantity": 8}
        order = {"lines": [{"material_code": "TEST-M", "quantity": 2}]}
        invalid = {"lines": [{"material_code": "MISSING", "quantity": 1}]}
        with pytest.raises(HttpError) as rejected:
            call("POST", url, {"batch_id": "bad", "materials": [item], "orders": [invalid]})
        assert rejected.value.status == 400
        assert call("GET", stock.url + "/stock") == []

        batch = {"batch_id": "first", "materials": [item], "orders": [order, order]}
        imported = call("POST", url, batch)
        ids = [order["order_id"] for order in imported["orders"]]
        assert len(set(ids)) == 2
        assert all(row["status"] == "待处理" and row["delivery_point"] == "D01" for row in imported["orders"])
        assert imported["materials"]["added"][0]["available_quantity"] == 8
        call("PATCH", stock.url + "/stock/T-01", {"available_quantity": 5})
        retry = call("POST", url, batch)
        assert [row["order_id"] for row in retry["orders"]] == ids
        assert retry["materials"]["kept"][0]["available_quantity"] == 5
        assert len(call("GET", orders.url + "/orders")) == 2

        conflict = {"material_code": "OTHER", "name": "库位冲突", "location_code": "T-01", "quantity": 1}
        new = item | {"material_code": "NEW", "location_code": "T-02"}
        with pytest.raises(HttpError) as rejected:
            call("POST", url, {"batch_id": "conflict", "materials": [new, conflict]})
        assert rejected.value.status == 409
        assert [row["location_code"] for row in call("GET", stock.url + "/stock")] == ["T-01"]

        changed = {"lines": [{"material_code": "TEST-M", "quantity": 3}]}
        with pytest.raises(HttpError) as rejected:
            call("POST", url, {"batch_id": "first", "materials": [new], "orders": [changed]})
        assert rejected.value.status == 409
        assert len(call("GET", orders.url + "/orders")) == 2
        assert len(call("GET", stock.url + "/stock")) == 1
    finally:
        console.stop()
        orders.stop()
        stock.stop()
