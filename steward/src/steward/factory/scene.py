"""Build a configurable Steward scene from the same slots used to seed inventory."""

import json
import re
from pathlib import Path

DEFAULT_SCENE = Path(__file__).with_name("default_scene.json")


def read_config(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    if not re.fullmatch(r"[A-Za-z0-9_-]+", config["name"]):
        raise ValueError("场景名称只能包含字母、数字、下划线和连字符")
    locations = [row["location_code"] for row in config["slots"]]
    if len(locations) != len(set(locations)) or not locations:
        raise ValueError("场景须提供唯一的库位编码")
    for slot in config["slots"]:
        if type(slot["quantity"]) is not int or not 0 <= slot["quantity"] <= len(slot["offsets"]):
            raise ValueError(f"{slot['location_code']} 的摆放位置与库存数量不匹配")
    return config


def rack_template(definition):
    from steward.scene.schema import Entity, Link, RigidTree, exact, pose, primitive

    width, depth = definition["width"], definition["depth"]
    levels = definition["shelves"]
    height = max(levels) + 0.13
    construction = [([width, depth, 0.026], [0, 0, z - 0.013]) for z in levels]
    construction.extend(([0.035, 0.035, height], [x, y, height / 2])
                        for x in (-width / 2, width / 2) for y in (-depth / 2, depth / 2))
    geometry = [primitive("box", size, pose(center), [0.24, 0.33, 0.41, 1])
                for size, center in construction]
    link = Link(id="body", name="open rack", geometry={"collision": geometry},
                affordances=[exact("support-surface"), exact("receptacle")])
    return Entity(id="w:template", role="object", category=exact("shelf"), pose=exact(pose()),
                  body=RigidTree(root=exact("fixed"), links=[link])).to_dict()


def publish(service, name, *, asset=None, template=None):
    asset = asset or {}
    created = service.create_asset(template=template, generator=asset.get("generator"), params=asset.get("params"))
    if not created["validation"]["ok"]:
        raise ValueError(f"{name} 无法发布：{created['validation']['errors']}")
    service.library.publish(name, created["template"], validation=created["validation"])


def build(config, data_root, balances=None):
    from steward.assets.cobot import cobot_magic
    from steward.assets.generators import GENERATORS
    from steward.authoring.service import AuthoringService

    service = AuthoringService(data_root)
    GENERATORS.setdefault("cobot_magic", cobot_magic)
    for name, asset in config["assets"].items():
        if "shelves" in asset:
            publish(service, name, template=rack_template(asset))
        else:
            publish(service, name, asset=asset)
    entities = list(config["placements"])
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
