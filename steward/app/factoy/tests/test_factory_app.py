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


def start_picking(url):
    call("PATCH", url + "/execution", {"stage": "查库存"})
    call("PATCH", url + "/execution", {"stage": "拣选", "line_id": "L1"})


def assert_conflict(method, url, body):
    with pytest.raises(HttpError) as error:
        call(method, url, body)
    assert error.value.status == 409


def test_partial_progress_and_retry(factory):
    orders, stock, order_path, stock_path, slots = factory
    order = create(orders)
    url = orders.url + "/orders/" + order["order_id"]
    assert order["status"] == "待处理"
    assert order["delivery_point"] == "D01"
    assert call("POST", url + "/claim")["claimed"]
    assert not call("POST", url + "/claim")["claimed"]
    line_id = order["lines"][0]["line_id"]
    start_picking(url)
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
    assert_conflict("PUT", url + "/result", {"status": "已完成", "delivery_point": "D01", "released": True})
    call("PATCH", url + "/execution", {"stage": "交付"})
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
    start_picking(url)
    body = dict(order_id=order_id, line_id="L1", material_code="M01", location_code="A1", quantity=5)
    call("PUT", stock.url + "/picks/P1", body)
    completion = url + "/lines/L1/completion"
    expected = call("PUT", completion, {"picked_quantity": 5})
    stock.stop()
    assert call("PUT", completion, {"picked_quantity": 5}) == expected


def test_stock_check_totals_all_lines_before_any_pick(factory):
    orders, stock, *_ = factory
    lines = [{"material_code": "M01", "quantity": 5}] * 2
    order = call("POST", orders.url + "/orders", {"lines": lines})
    url = orders.url + "/orders/" + order["order_id"]
    call("POST", url + "/claim")
    call("PATCH", url + "/execution", {"stage": "查库存"})
    assert_conflict("PATCH", url + "/execution", {"stage": "拣选", "line_id": "L1"})
    pick = dict(order_id=order["order_id"], line_id="L1", material_code="M01", location_code="A1", quantity=1)
    assert_conflict("PUT", stock.url + "/picks/P1", pick)
    assert call("GET", stock.url + "/stock")[0]["available_quantity"] == 8
    assert call("GET", url)["stage"] == "查库存"
    for code, count in [("X", 2), ("M01", 1), ("M01", 999)]:
        assert_conflict("PUT", url + "/result", {"status": "缺货", "shortages": [
            {"material_code": code, "missing_quantity": count}]})
    result = {"status": "缺货", "shortages": [{"material_code": "M01", "missing_quantity": 2}]}
    assert call("PUT", url + "/result", result)["result"]["picked"] == []


def test_order_advances_one_line_at_a_time(factory):
    orders, stock, *_ = factory
    call("POST", stock.url + "/initialization", {"materials": [
        {"material_code": "M01", "name": "零件", "location_code": "A2", "quantity": 2}]})
    lines = [{"material_code": "M01", "quantity": n} for n in (8, 2)]
    order = call("POST", orders.url + "/orders", {"lines": lines})
    url = orders.url + "/orders/" + order["order_id"]
    execution = url + "/execution"
    call("POST", url + "/claim")
    first = {"stage": "拣选", "line_id": "L1"}
    second = {"stage": "拣选", "line_id": "L2"}
    assert_conflict("PATCH", execution, {"stage": "交付"})
    assert_conflict("PATCH", execution, first)
    call("PATCH", execution, {"stage": "查库存"})
    assert_conflict("PATCH", execution, second)
    call("PATCH", execution, first)
    assert_conflict("PATCH", execution, {"stage": "查库存"})
    assert_conflict("PATCH", execution, {"stage": "交付"})
    assert_conflict("PATCH", execution, second)
    p1 = dict(order_id=order["order_id"], line_id="L1", material_code="M01", location_code="A1", quantity=8)
    p2 = p1 | dict(line_id="L2", location_code="A2", quantity=2)
    assert_conflict("PUT", stock.url + "/picks/P2", p2)
    saved = call("PUT", stock.url + "/picks/P1", p1)
    assert_conflict("PATCH", execution, second)
    call("PUT", url + "/lines/L1/completion", {"picked_quantity": 8})
    call("PATCH", execution, {"session_id": "late-session"})
    call("PATCH", execution, second)
    assert call("PUT", stock.url + "/picks/P1", p1) == saved
    call("PUT", stock.url + "/picks/P2", p2)
    call("PUT", url + "/lines/L2/completion", {"picked_quantity": 2})
    call("PATCH", execution, {"stage": "交付"})
    result = {"status": "已完成", "delivery_point": "D01", "released": True}
    assert call("PUT", url + "/result", result)["status"] == "已完成"


def test_physical_shortage_keeps_confirmed_picks(factory):
    orders, stock, *_ = factory
    order = create(orders)
    url = orders.url + "/orders/" + order["order_id"]
    call("POST", url + "/claim")
    start_picking(url)
    pick = dict(order_id=order["order_id"], line_id="L1", material_code="M01", location_code="A1", quantity=2)
    call("PUT", stock.url + "/picks/P1", pick)
    missing = {"material_code": "M01", "missing_quantity": 3}
    assert_conflict("PUT", url + "/result", {"status": "缺货", "shortages": [missing, missing]})
    assert_conflict("PUT", url + "/result", {"status": "缺货", "shortages": [missing | {"missing_quantity": 4}]})
    result = call("PUT", url + "/result", {"status": "缺货", "shortages": [missing]})
    assert result["result"]["picked"] == [{"line_id": "L1", "quantity": 2}]
    assert call("GET", stock.url + "/stock")[0]["available_quantity"] == 6


def test_unavailable_inventory_blocks_picking_but_allows_review(factory):
    orders, stock, *_ = factory
    url = orders.url + "/orders/" + create(orders)["order_id"]
    call("POST", url + "/claim")
    call("PATCH", url + "/execution", {"stage": "查库存"})
    stock.stop()
    with pytest.raises(HttpError) as error:
        call("PATCH", url + "/execution", {"stage": "拣选", "line_id": "L1"})
    assert error.value.status == 503
    with pytest.raises(HttpError) as error:
        call("PUT", url + "/result", {"status": "缺货", "shortages": [{"material_code": "M01", "missing_quantity": 5}]})
    assert error.value.status == 503
    order = call("PUT", url + "/result", {"status": "待人工核对", "reason": "库存不可用"})
    assert order["status"] == "待人工核对"
    assert order["result"]["stage"] == "查库存"
    assert order["result"]["picked"] is None
