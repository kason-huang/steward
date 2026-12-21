"""Verify one-bag authorization at the order's business relay."""

import pytest

from steward.factory.business_calls import BusinessCalls
from steward.factory.console import Console
from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.net import HttpError


@pytest.mark.parametrize(("code", "slot"), [("M01", "top_0"), ("M04", "middle_0")])
def test_interchangeable_bag_requires_one_verified_transfer(tmp_path, monkeypatch, code, slot):
    config = read_config(DEFAULT_SCENE.with_name("inventory_scene.json"))
    order = {"current_line_id": "L1", "status": "处理中", "stage": "拣选",
             "lines": [{"line_id": "L1", "material_code": code}]}
    gripper = {"holding": None, "state": "open"}

    def box(entity, category, center, size):
        return dict(id=entity, category=category, center=center, size=size, yaw=0, upright=True)

    first = box(f"w:{slot}/Bag_01", "fiber-cable-bag", [0, 0, 1.04], [.2, .16, .04])
    second = box(f"w:{slot}/Bag_02", "fiber-cable-bag", [0, 0, 1.08], [.2, .16, .04])
    basket = box("w:order-basket", "box", [1, 0, .85], [.46, .38, .18])
    source = box("w:bin/" + slot, "storage-bin", [0, 0, 1.1], [.6, .5, .3])
    snapshot = {"scenario": "inventory", "t": 0, "groundTruth": [first, second, source, basket],
                "inventoryBinHeights": {slot: {"floor_min": .95, "floor": 1, "rim": 1.25}},
                "holding": {config["robot"]: {"grippers": {"left": gripper}}}}
    debits = []

    def world_call(method, url, **options):
        snapshot["t"] += 1
        assert url == "http://world/console/state"
        return snapshot

    def business_call(method, url, body=None, **options):
        if "/orders/" in url:
            return order
        if url.endswith("/wca/status"):
            return {"t": snapshot["t"]}
        assert url.endswith("/picks/pick-1")
        debits.append(body)
        return body

    monkeypatch.setattr("steward.factory.single_bag.call", world_call)
    monkeypatch.setattr("steward.factory.business_calls.call", business_call)
    bridge = BusinessCalls("order", "http://orders", "http://stock", "http://world", tmp_path / "log", config)
    detail = dict(order_id="order", line_id="L1", material_code=code, location_code=slot, quantity=1)

    def check(action):
        return bridge.dispatch("POST", ("inventory-service", "single-bag", action), {}, {})

    def debit(pick_id="pick-1", **changes):
        return bridge.dispatch("PUT", ("inventory-service", "picks", pick_id), {}, detail | changes)

    with pytest.raises(HttpError):
        debit()
    assert check("prepare") == {"floor_min_z_m": .95, "floor_z_m": 1, "rim_z_m": 1.25}
    # The initial candidate can disappear. Preparing again with the same physical state is safe.
    check("prepare")
    with pytest.raises(HttpError):
        check("lifted")

    # A different bag was chosen. The first one came along at first.
    first["center"], second["center"] = [0, 0, 1.29], [0, 0, 1.33]
    gripper.update(holding=second["id"], state="closed")
    with pytest.raises(HttpError):
        check("lifted")
    assert not debits
    first["center"] = [0, 0, 1.04]
    with pytest.raises(HttpError, match="两侧夹指"):
        check("lifted")
    gripper.update(contactForcesN=[1.0, 1.2], otherContactN=0.5)
    with pytest.raises(HttpError, match="两侧夹指"):
        check("lifted")
    gripper.update(otherContactN=0.0)
    assert check("lifted") == {"verified_quantity": 1}
    second["center"] = [1, 0, .83]
    with pytest.raises(HttpError):
        debit()
    gripper.update(holding=None, state="open")
    first["center"] = [1.1, 0, .83]
    with pytest.raises(HttpError):
        debit()
    first["center"] = [0, 0, 1.04]
    with pytest.raises(HttpError):
        debit(quantity=2)
    assert not debits
    assert debit() == detail
    assert debit() == detail
    with pytest.raises(HttpError):
        debit("pick-2")
    assert debits == [detail, detail]


def test_inventory_prompt_reselects_missing_tracks_and_checks_physical_quantity(tmp_path):
    config = read_config(DEFAULT_SCENE.with_name("inventory_scene.json"))
    prompt = Console("", "", "", config, tmp_path).prompt("order", "http://business")
    assert "M01（top_0）与 M04（middle_0）" in prompt
    assert "unknown object" in prompt and "重新预测" in prompt
    assert "/single-bag/prepare" in prompt and "/single-bag/lifted" in prompt
