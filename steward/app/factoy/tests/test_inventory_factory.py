"""Verify the packaged inventory layout independently of the running Kit process."""

from steward.factory.case_reset import case_config
from steward.factory.console import Console
from steward.factory.materials import Materials
from steward.factory.scene import DEFAULT_SCENE, read_config
from steward.inventory import ROBOT_ID


def test_inventory_defaults_and_reset(tmp_path):
    config = read_config(DEFAULT_SCENE.with_name("inventory_scene.json"))
    assert config["robot"] == ROBOT_ID
    slots = case_config(config)["slots"]
    assert len(slots) == 8
    assert sum(slot["quantity"] for slot in slots) == 109
    console = Console("", "", "", config, tmp_path / "sessions")
    sample = console.dispatch("GET", ("api", "data-init", "template"), {}, {})
    assert sample["orders"] == [{"lines": [{"material_code": "M04", "quantity": 1},
                                            {"material_code": "M07", "quantity": 1}]}]
    inventory = Materials(tmp_path / "stock.sqlite3", slots, "")
    inventory.dispatch("PATCH", ("stock", "middle_0"), {}, {"available_quantity": 13})
    inventory.initialize(sample)
    assert inventory.stock({"material_code": "M04"})[0]["available_quantity"] == 13
    inventory.reset("ab" * 16, sample)
    assert inventory.stock({"material_code": "M04"})[0]["available_quantity"] == 34
    assert sum(item["available_quantity"] for item in inventory.stock({})) == 109
