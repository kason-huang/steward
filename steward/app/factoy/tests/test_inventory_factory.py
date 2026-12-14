"""Verify the packaged inventory layout independently of the running Kit process."""

from collections import Counter
from xml.etree import ElementTree

from steward.factory.case_reset import case_config
from steward.factory.console import Console
from steward.factory.materials import Materials
from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.inventory import ROBOT_ID, SCENE_PATH


def test_inventory_defaults_and_reset(tmp_path):
    config = read_config(DEFAULT_SCENE.with_name("inventory_scene.json"))
    assert config["robot"] == ROBOT_ID
    slots = case_config(config)["slots"]
    bins = Counter(body.get("name").split("/")[3] for body in ElementTree.parse(SCENE_PATH).iter("body")
                   if body.get("name", "").startswith("/World/Inventory/"))
    assert {slot["location_code"]: slot["quantity"] for slot in slots} == bins
    assert len(bins) == 8 and sum(bins.values()) == 67
    console = Console("", "", "", config, tmp_path / "sessions")
    sample = console.dispatch("GET", ("api", "data-init", "template"), {}, {})
    assert sample["orders"] == [{"lines": [{"material_code": "M04", "quantity": 1},
                                            {"material_code": "M07", "quantity": 1}]}]
    inventory = Materials(tmp_path / "stock.sqlite3", slots, "")
    inventory.dispatch("PATCH", ("stock", "middle_0"), {}, {"available_quantity": 13})
    inventory.initialize(sample)
    assert inventory.stock({"material_code": "M04"})[0]["available_quantity"] == 13
    inventory.reset("ab" * 16, sample)
    assert inventory.stock({"material_code": "M04"})[0]["available_quantity"] == 14
    assert sum(item["available_quantity"] for item in inventory.stock({})) == 67
