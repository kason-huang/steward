from contextlib import ExitStack

import pytest

from steward.factory.console import Console
from steward.factory.http import serve
from steward.factory.materials import Materials
from steward.factory.orders import Orders
from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.net import HttpError, call


def test_case_reset_archives_old_data_and_resumes_partial_reset(tmp_path):
    config = read_config(DEFAULT_SCENE)
    order_path = tmp_path / "orders.sqlite3"
    stock_path = tmp_path / "stock.sqlite3"
    operations = []
    simulate_failure = True

    def world(method, path, query, body):
        if path == ("console", "factory", "order"):
            operations.append(body["action"])
        elif path == ("console", "factory", "case-reset"):
            assert all(slot["quantity"] == 3 for slot in body["config"]["slots"])
            operations.append("world-reset")
        return {}

    def materials(method, path, query, body):
        if path[0] == "case-resets" and simulate_failure:
            raise HttpError(503, "temporary failure")
        return inventory.dispatch(method, path, query, body)

    stock_server = serve(materials, 0)
    order_server = serve(Orders(order_path, "D01", stock_server.url).dispatch, 0)
    inventory = Materials(stock_path, config["slots"], order_server.url)
    with ExitStack() as stack:
        def open_server(server):
            stack.callback(server.stop)
            return server.start().url

        stock_url = open_server(stock_server)
        orders = open_server(order_server)
        world_url = open_server(serve(world, 0))
        ui = open_server(serve(Console(orders, stock_url, world_url, config, tmp_path / "sessions").dispatch, 0))
        order_body = {"lines": [{"material_code": "M01", "quantity": 1}]}
        previous = call("POST", ui + "/api/orders", order_body)["order_id"]
        call("PATCH", stock_url + "/stock/R01-L01-P01", {"available_quantity": 1})
        key = "ab" * 16
        endpoint = ui + "/api/case-reset"
        with pytest.raises(HttpError) as interrupted:
            call("POST", endpoint, {"reset_id": key})
        assert interrupted.value.status == 503
        assert call("GET", orders + "/orders") == []
        assert next(row for row in call("GET", stock_url + "/stock") if row["material_code"] == "M01")["available_quantity"] == 1
        for path in ("/api/orders", "/api/data-init", f"/api/orders/{previous}/start"):
            with pytest.raises(HttpError) as blocked:
                call("POST", ui + path, order_body)
            assert blocked.value.status == 409

        simulate_failure = False
        result = call("POST", endpoint, {"reset_id": key})
        assert result["reset_id"] == key
        assert operations.count("world-reset") == 2
        assert {row["material_code"]: row["available_quantity"] for row in call("GET", ui + "/api/stock")} == {
            "M01": 3, "M02": 3,
        }
        archive = tmp_path / "case-reset-archives" / key
        assert previous in (archive / "orders.sql").read_text()
        assert "R01-L01-P01" in (archive / "stock.sql").read_text()

        new = call("POST", ui + "/api/orders", order_body)["order_id"]
        assert call("POST", endpoint, {"reset_id": key}) == result
        assert call("GET", orders + "/orders/" + new)["status"] == "待处理"
        fresh_key = "cd" * 16
        assert call("POST", endpoint, {"reset_id": fresh_key})["reset_id"] == fresh_key
        newer = call("POST", ui + "/api/orders", order_body)["order_id"]
        assert call("POST", endpoint, {"reset_id": key}) == result
        assert call("GET", orders + "/orders/" + newer)["status"] == "待处理"
        call("POST", orders + "/orders/" + newer + "/claim")
        with pytest.raises(HttpError) as active:
            call("POST", endpoint, {"reset_id": "ef" * 16})
        assert active.value.status == 409 and operations.count("world-reset") == 3
