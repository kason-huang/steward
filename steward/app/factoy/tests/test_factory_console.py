import json
import re
import time

import pytest

from steward.factory.business_calls import BusinessCalls, call_purpose, read_calls
from steward.factory.console import Console
from steward.factory.http import serve
from steward.factory.materials import Materials
from steward.factory.orders import Orders
from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.net import Binary, HttpError, call, fetch


def test_live_scene_before_start_and_order_scoped_transcript(tmp_path):
    config = read_config(DEFAULT_SCENE)
    slots = config["slots"]
    state = {"opened": False, "dispatches": 0, "resets": 0, "message": None}

    def steward(method, path, query, body):
        match method, path:
            case "GET", ("console", "state"):
                if not state["opened"]:
                    return {"loaded": False}
                return {"loaded": True, "scenario": config["name"], "robots": {config["robot"]: {}}, "view": {}}
            case "POST", ("wca", "episode"):
                assert body == {"action": "load", "scenario": config["name"]}
                state["opened"] = True
                return {}
            case "GET", ("console", "view"):
                return {"world": {"settings": state.get("view")}}
            case "POST", ("console", "view"):
                state["view"] = body
                return {}
            case "GET", ("wca", "status"):
                if not state["opened"]:
                    return {"loaded": False}
                return {"t": 42.0, "scenario": config["name"], "robots": {config["robot"]: {}}}
            case "GET", ("console", "frame"):
                return Binary(b"frame", "image/jpeg", {
                    "X-Frame-Index": "9", "X-Frame-Camera": '{"azimuth": 90}', "X-Render-Fps": "5",
                })
            case "POST", ("console", "factory", "order"):
                if body["action"] == "reserve":
                    assert body["scenario"] == config["name"]
                    state["token"] = body["token"]
                    return {"reserved": True}
                assert body["token"] == state["token"]
                if body["action"] == "run":
                    state["resets"] += 1
                    state["dispatches"] += 1
                    state["message"] = body["message"]
                    call_business_services(body["order_id"], body["message"])
                    return {"accepted": True, "id": 8}
                assert body["action"] == "release"
                state["released"] = True
                return {"released": True}
            case "GET", ("console", "chat"):
                agent = {"available": True, "busy": False, "sessionId": None}
                events = [{"id": 7, "agent": "robot", "role": "assistant", "text": "previous order"}]
                if state["dispatches"]:
                    agent["sessionId"] = "session-factory"
                    events.append({"id": 8, "agent": "robot", "role": "tool", "text": "current order"})
                return {"agents": {"robot": agent}, "messages": [e for e in events if e["id"] > int(query.get("since", 0))]}
            case _:
                raise HttpError(404, "unexpected Steward request")

    def call_business_services(order_id, prompt):
        bridge = re.search(r"http://127\.0\.0\.1:\d+/order-service", prompt).group().removesuffix("/order-service")
        order_url = bridge + "/order-service/orders/" + order_id
        inventory = bridge + "/inventory-service"
        line = call("GET", order_url)["lines"][0]
        call("PATCH", order_url + "/execution", {"stage": "查库存"})
        assert call("GET", inventory + "/stock?material_code=M01")[0]["available_quantity"] == 3
        call("PATCH", order_url + "/execution", {"stage": "拣选", "line_id": line["line_id"]})
        item = {"order_id": order_id, "line_id": line["line_id"], "material_code": "M01",
                "quantity": 1, "location_code": slots[0]["location_code"]}
        call("PUT", inventory + "/picks/confirmed", item)
        progress = call("GET", console.url + "/api/orders/" + order_id)["lines"][0]
        assert (progress["confirmed_quantity"], progress["quantity"], progress["picked_quantity"]) == (1, 2, None)
        with pytest.raises(HttpError) as conflict:
            call("PUT", inventory + "/picks/confirmed", item | {"quantity": 2})
        assert conflict.value.status == 409
        assert call("GET", inventory + "/picks?order_id=" + order_id)[0]["pick_id"] == "confirmed"
        call("PUT", inventory + "/picks/second", item)
        assert call("GET", console.url + "/api/orders/" + order_id)["lines"][0]["confirmed_quantity"] == 2
        with pytest.raises(HttpError) as other:
            call("GET", bridge + "/order-service/orders/O-ffffffffffffffff")
        assert other.value.status == 404

    materials = serve(lambda *request: stock.dispatch(*request), 0)
    orders = serve(Orders(tmp_path / "orders.sqlite3", "D01", materials.url).dispatch, 0)
    stock = Materials(tmp_path / "materials.sqlite3", slots, orders.url)
    materials.start()
    orders.start()
    world = serve(steward, 0).start()
    console = serve(Console(orders.url, materials.url, world.url, config, tmp_path / "sessions").dispatch, 0).start()
    try:
        order = call("POST", console.url + "/api/orders", {"lines": [{"material_code": "M01", "quantity": 2}]})
        url = console.url + "/api/orders/" + order["order_id"]
        assert call("GET", url)["status"] == "待处理"
        view = call("GET", console.url + "/workspace?order=" + order["order_id"]).decode()
        assert 'data-observer-only' in view and '/workspace.js' in view
        assert all(panel in view for panel in ("World State", "Ego State", "SAM 分割结果", "Observer 指标"))
        for route in ("/wca/clock", "/console/chat", "/console/factory/order"):
            with pytest.raises(HttpError) as unavailable:
                call("POST", console.url + route, {})
            assert unavailable.value.status == 404
        assert call("GET", console.url + "/api/scene")["ready"]
        assert state["opened"] and state["view"]["camera"] == config["view"]
        world_state = call("GET", console.url + "/console/state")
        assert world_state["factoryViews"]["factory-overview"] == config["view"]
        assert world_state["factoryViews"]["basket"] == config["view_presets"]["basket"]
        assert world_state["factoryViews"]["delivery"] == config["view_presets"]["delivery"]
        status, _, headers = fetch(console.url + "/api/frame/world")
        assert status == 200
        assert headers["X-Frame-Index"] == "9"
        status, _, headers = fetch(console.url + "/console/frame?view=world")
        assert status == 200 and headers["X-Frame-Camera"] == '{"azimuth": 90}'
        assert headers["X-Render-Fps"] == "5"
        assert call("GET", url)["status"] == "待处理"
        assert state["dispatches"] == 0
        assert call("POST", url + "/start")["claimed"]
        assert not call("POST", url + "/start")["claimed"]
        for _ in range(100):
            order = call("GET", url)
            if order["status"] == "待人工核对" and state.get("released"):
                break
            time.sleep(0.025)
        assert order["status"] == "待人工核对"
        assert order["session_id"] == "session-factory"
        assert state["released"]
        prompt = state["message"]
        assert order["order_id"] in prompt
        assert "/stock?material_code=物料编码" in prompt
        assert "确认本件扣减成功后才能抓取下一件" in prompt
        assert "重试只用原 pick_id 和原请求" in prompt
        assert [line for line in prompt.splitlines() if line.startswith("- ")] == [
            f"- {slot['location_code']}：{slot['label']}。" for slot in slots
        ]
        assert all(slot["name"] not in prompt for slot in slots)
        assert state["resets"] == state["dispatches"] == 1
        record = call("GET", url + "/events")
        assert [event["text"] for event in record["events"]] == ["current order"]
        diagnostics = call("GET", url + "/diagnostics")
        assert [event["text"] for event in diagnostics["messages"]] == ["current order"]
        business = diagnostics["business_calls"]
        assert [(row["service"], row["method"], row["status"]) for row in business] == [
            ("orders", "GET", 200), ("orders", "PATCH", 200), ("inventory", "GET", 200), ("orders", "PATCH", 200),
            ("inventory", "PUT", 200), ("inventory", "PUT", 409), ("inventory", "GET", 200), ("inventory", "PUT", 200),
        ]
        assert business[2]["path"] == "/stock?material_code=M01"
        assert [row["purpose"] for row in business] == [
            "读取订单清单", "切换到查库存阶段", "核对 M01 可用库存", "切换到拣选阶段",
            "确认入篮并扣减 M01 × 1", "确认入篮并扣减 M01 × 2", "核对本单扣减记录", "确认入篮并扣减 M01 × 1",
        ]
        assert all(row["sim_time"] == 42.0 for row in business)
        assert call("GET", console.url + "/api/stock?q=M01")[0]["available_quantity"] == 1

        orphan = call("POST", console.url + "/api/orders", {"lines": [{"material_code": "M02", "quantity": 1}]})
        assert call("POST", orders.url + "/orders/" + orphan["order_id"] + "/claim")["claimed"]
        recovered = call("GET", console.url + "/api/orders/" + orphan["order_id"])
        assert recovered["status"] == "待人工核对"
        assert not call("GET", console.url + "/api/orders/" + orphan["order_id"] + "/diagnostics")["business_calls"]
        assert state["dispatches"] == 1
    finally:
        console.stop()
        world.stop()
        orders.stop()
        materials.stop()


def test_scene_polls_only_status_after_finding_an_existing_view(tmp_path, monkeypatch):
    config = read_config(DEFAULT_SCENE)
    console = Console("", "", "http://world", config, tmp_path)
    status = {"scenario": config["name"], "robots": {config["robot"]: {}}, "paused": True}
    calls = []

    def request(method, url, timeout):
        calls.append((method, url))
        if url.endswith("/console/view"):
            return {"world": {"settings": {"fps": 5}}}
        assert url.endswith("/wca/status")
        return status

    monkeypatch.setattr("steward.factory.console.call", request)
    assert not console.scene()["ready"]
    status["paused"] = False
    assert console.scene()["ready"]
    assert calls == [("GET", "http://world/wca/status"), ("GET", "http://world/console/view"),
                     ("GET", "http://world/wca/status")]


@pytest.mark.parametrize("response, code", [(TimeoutError("timed out"), 503), ({"scenario": "other"}, 409),
                                            ({"robots": {}}, 503)])
def test_scene_never_reloads_on_status_failure(tmp_path, monkeypatch, response, code):
    config = read_config(DEFAULT_SCENE)
    console = Console("", "", "http://world", config, tmp_path)

    def request(method, url, timeout):
        assert (method, url) == ("GET", "http://world/wca/status")
        if isinstance(response, Exception):
            raise response
        return {"scenario": config["name"]} | response

    monkeypatch.setattr("steward.factory.console.call", request)
    with pytest.raises(HttpError) as failure:
        console.dispatch("GET", ("api", "scene"), {}, {})
    assert failure.value.status == code


def test_sim_time_timeout_preserves_business_response_and_log(tmp_path, monkeypatch):
    log = tmp_path / "order.calls.jsonl"
    bridge = BusinessCalls("O-1", "http://orders", "http://materials", "http://world", log)

    def request(method, url, body=None, timeout=None):
        if url == "http://orders/orders/O-1":
            return {"order_id": "O-1"}
        assert (method, url, timeout) == ("GET", "http://world/wca/status", 2.0)
        raise TimeoutError("timed out")

    monkeypatch.setattr("steward.factory.business_calls.call", request)
    assert bridge.dispatch("GET", ("order-service", "orders", "O-1"), {}, {}) == {"order_id": "O-1"}
    entry, = read_calls(log)
    assert entry["status"] == 200 and entry["sim_time"] is None


def test_business_purpose_for_order_progress_and_legacy_calls(tmp_path):
    path = "/orders/O-0123456789abcdef"
    assert call_purpose("orders", "PATCH", path + "/execution", {"stage": "查库存"}) == "切换到查库存阶段"
    assert call_purpose("orders", "PATCH", path + "/execution", {"stage": "交付"}) == "切换到交付阶段"
    assert call_purpose("orders", "PUT", path + "/result", {"status": "缺货"}) == "回写缺货结果"
    assert call_purpose("orders", "PUT", path + "/result", {"status": "已完成"}) == "回写交付完成"
    assert call_purpose("orders", "PUT", path + "/lines/L2/completion") == "回写 L2 拣选完成"

    log = tmp_path / "legacy.calls.jsonl"
    legacy = {"id": 1, "service": "orders", "method": "PATCH", "path": path + "/execution", "status": 200}
    log.write_text(json.dumps(legacy) + "\n")
    assert read_calls(log) == [legacy | {"purpose": "更新订单执行进度"}]
    assert "purpose" not in json.loads(log.read_text())
