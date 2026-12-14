"""Build a configurable Steward scene from the same slots used to seed inventory."""

import json
import re
from math import cos, sin
from pathlib import Path

DEFAULT_SCENE = Path(__file__).with_name("default_scene.json")


def read_config(path):
    return validate_config(json.loads(path.read_text(encoding="utf-8")))


def validate_config(config):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", config["name"]):
        raise ValueError("场景名称只能包含字母、数字、下划线和连字符")
    locations = [row["location_code"] for row in config["slots"]]
    if len(locations) != len(set(locations)) or not locations:
        raise ValueError("场景须提供唯一的库位编码")
    for slot in config["slots"]:
        if type(slot["quantity"]) is not int or slot["quantity"] < 0 or (
                config["name"] != "inventory" and slot["quantity"] > len(slot["offsets"])):
            raise ValueError(f"{slot['location_code']} 的摆放位置与库存数量不匹配")
    return config


def rack_parts(definition):
    """Keep the support bounds of each rack level independent in Ego observations."""
    from steward.scene.schema import Entity, Link, RigidTree, exact, pose, primitive

    width, depth = definition["width"], definition["depth"]
    levels = [
        row if isinstance(row, dict) else {"height": row}
        for row in definition["shelves"]
    ]
    height = max(row["height"] for row in levels) + 0.13
    construction = [
        ("shelf", [width, row.get("depth", depth), 0.026],
         [0, row.get("center_y", 0), row["height"] - 0.013])
        for row in levels
    ]
    construction.extend(("rack post", [0.035, 0.035, height], [x, y, height / 2])
                        for x in (-width / 2, width / 2) for y in (-depth / 2, depth / 2))
    for index, (category, size, center) in enumerate(construction, 1):
        geometry = primitive("box", size, pose(), [0.24, 0.33, 0.41, 1])
        affordances = [exact("support-surface")] if category == "shelf" else []
        link = Link(id="body", name=category, geometry={"collision": [geometry]}, affordances=affordances)
        component = Entity(id="w:template", role="object", category=exact(category), pose=exact(pose()),
                           body=RigidTree(root=exact("fixed"), links=[link]))
        yield index, center, component.to_dict()


def publish(service, name, *, asset=None, template=None):
    asset = asset or {}
    created = service.create_asset(template=template, generator=asset.get("generator"), params=asset.get("params"))
    if not created["validation"]["ok"]:
        raise ValueError(f"{name} 无法发布：{created['validation']['errors']}")
    service.library.publish(name, created["template"], validation=created["validation"])


def build(config, data_root, balances=None):
    if config["name"] == "inventory":
        raise ValueError("Inventory 使用内置场景，请直接启动 inventory --simulator isaac-sim")
    from steward.assets.cobot import cobot_magic
    from steward.assets.generators import GENERATORS
    from steward.authoring.service import AuthoringService

    service = AuthoringService(data_root)
    GENERATORS.setdefault("cobot_magic", cobot_magic)
    assets = config["assets"]
    for name, asset in assets.items():
        if "shelves" not in asset:
            publish(service, name, asset=asset)
    entities = []
    for placement in config["placements"]:
        asset = assets[placement["asset"]]
        if "shelves" not in asset:
            entities.append(placement)
            continue
        at = placement["at"]
        yaw = at.get("yaw", 0.0)
        for index, (dx, dy, dz), template in rack_parts(asset):
            name = f"{placement['asset']}-{index}"
            publish(service, name, template=template)
            entities.append({"id": f"{placement['id']}-{index}", "asset": name, "at": {
                "x": at["x"] + cos(yaw) * dx - sin(yaw) * dy,
                "y": at["y"] + sin(yaw) * dx + cos(yaw) * dy,
                "z": at.get("z", 0) + dz, "yaw": yaw,
            }})
    for slot in config["slots"]:
        location = slot["location_code"]
        container = slot["container"]
        count = slot["quantity"] if balances is None else balances[location]
        if count > len(slot["offsets"]):
            raise ValueError(f"{location} 剩余库存超过当前场景可摆放数量")
        entities.append(container)
        for index, offset in enumerate(slot["offsets"][:count], 1):
            entities.append({"id": f"w:{location}-{index}", "asset": slot["asset"],
                             "in": container["id"], "offset": offset})
    if not {config["basket"]["entity"], config["delivery"]["entity"]} <= {item["id"] for item in entities}:
        raise ValueError("场景须包含篮子和交付点实体")
    name = config["name"]
    service.compose_scene({"name": name, "entities": entities})
    return service.save_scenario({"name": name, "scene": name, "robots": [config["robot"]], "task": "",
                                  "view": config["view"], "phase": config.get("phase", "phase0")})
