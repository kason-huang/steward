from concurrent.futures import ThreadPoolExecutor

import pytest

from steward.factory.http import serve
from steward.factory.materials import Materials
from steward.factory.orders import Orders
from steward.net import HttpError, call


@pytest.fixture
def factory(tmp_path):
    slots = [{"material_code": "M01", "name": "零件", "location_code": "A1", "quantity": 8}]
    stock_path = tmp_path / "stock.db"
    order_path = tmp_path / "orders.db"
    stock = serve(lambda *request: materials.dispatch(*request), 0)
    orders = serve(Orders(order_path, "D01", stock.url).dispatch, 0)
    materials = Materials(stock_path, slots, orders.url)
    stock.start()
    orders.start()
    try:
        yield orders, stock, order_path, stock_path, slots
    finally:
        orders.stop()
        stock.stop()


def create(orders):
    return call("POST", orders.url + "/orders", {"lines": [{"material_code": "M01", "quantity": 5}]})


def test_partial_progress_and_retry(factory):
    orders, stock, order_path, stock_path, slots = factory
    order = create(orders)
    url = orders.url + "/orders/" + order["order_id"]
    assert order["status"] == "待处理"
    assert order["delivery_point"] == "D01"
    assert call("POST", url + "/claim")["claimed"]
    assert not call("POST", url + "/claim")["claimed"]
    line_id = order["lines"][0]["line_id"]
    body = dict(order_id=order["order_id"], line_id=line_id, material_code="M01", location_code="A1", quantity=2)
    pick = stock.url + "/picks/P1"
    assert call("PUT", pick, body) == call("PUT", pick, body)
    with pytest.raises(HttpError) as conflict:
        call("PUT", pick, body | {"quantity": 1})
    assert conflict.value.status == 409
    with pytest.raises(HttpError) as excessive:
        call("PUT", stock.url + "/picks/extra", body | {"quantity": 4})
    assert excessive.value.status == 409
    with pytest.raises(HttpError) as wrong_line:
        call("PUT", stock.url + "/picks/wrong", body | {"line_id": "L9"})
    assert wrong_line.value.status == 409
    assert call("GET", stock.url + "/stock")[0]["available_quantity"] == 6
    assert call("GET", url)["lines"][0]["picked_quantity"] is None
    completion = url + "/lines/" + line_id + "/completion"
    with pytest.raises(HttpError):
        call("PUT", completion, {"picked_quantity": 5})
    call("PUT", stock.url + "/picks/P2", body | {"quantity": 3})
    call("PUT", completion, {"picked_quantity": 5})
    assert call("GET", url)["status"] == "处理中"
    with pytest.raises(HttpError):
        call("PUT", url + "/result", {"status": "已完成", "delivery_point": "D01", "released": False})
    call("PUT", url + "/result", {"status": "已完成", "delivery_point": "D01", "released": True})
    restarted = serve(Orders(order_path, "D01", stock.url).dispatch, 0).start()
    restocked = serve(Materials(stock_path, slots, restarted.url).dispatch, 0).start()
    try:
        assert call("GET", restarted.url + "/orders/" + order["order_id"])["status"] == "已完成"
        assert call("GET", restocked.url + "/stock")[0]["available_quantity"] == 3
    finally:
        restarted.stop()
        restocked.stop()


def test_two_orders_cannot_claim_the_robot(factory):
    orders, _, *_ = factory
    urls = [orders.url + "/orders/" + create(orders)["order_id"] for _ in range(2)]

    def claim(url):
        try:
            return call("POST", url + "/claim")["claimed"]
        except HttpError as exc:
            assert exc.status == 409
            return False

    with ThreadPoolExecutor() as pool:
        assert sorted(pool.map(claim, urls)) == [False, True]
    assert sorted(call("GET", url)["status"] for url in urls) == ["处理中", "待处理"]


def test_completed_line_replay_when_materials_are_unavailable(factory):
    orders, stock, _, _, _ = factory
    order = create(orders)
    order_id = order["order_id"]
    url = orders.url + "/orders/" + order_id
    assert call("POST", url + "/claim")["claimed"]
    body = dict(order_id=order_id, line_id="L1", material_code="M01", location_code="A1", quantity=5)
    call("PUT", stock.url + "/picks/P1", body)
    completion = url + "/lines/L1/completion"
    expected = call("PUT", completion, {"picked_quantity": 5})
    stock.stop()
    assert call("PUT", completion, {"picked_quantity": 5}) == expected
