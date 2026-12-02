"""Build the Phase 0 MuJoCo adaptation of RobotAgentBench's single-can tray task."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from steward.assets.generators import TEMPLATE_ID, WALNUT, building, dining_table, steward_bot
from steward.scene.schema import Entity, Link, RigidTree, exact, pose, primitive

if TYPE_CHECKING:
    from steward.authoring.service import AuthoringService

SCENARIO = "phase0-stock-wooden-tray"
TASK = "把零食架上的西柚汽水罐搬到桌上的小木托盘里。"
CAN_CATEGORY = "grapefruit_can"
CAN_TEMPLATE_ENV = "STEWARD_RAB_GRAPEFRUIT_CAN_TEMPLATE"
CAN_MASS_KG = 0.355
ROBOT = "w:robot-1"
CAN = "w:grapefruit-can"
SHELF = "w:snack-shelf"
TABLE = "w:table-1"
TRAY = "w:wooden-tray"
TRAY_SIZE_XY = (0.48, 0.36)
TRAY_WALL_M = 0.012
TRAY_INNER_XY = tuple(size / 2 - TRAY_WALL_M for size in TRAY_SIZE_XY)


def _can_template() -> dict:
    from steward.authoring.service import AuthoringError

    path = os.environ.get(CAN_TEMPLATE_ENV)
    if not path:
        raise AuthoringError(f"Set {CAN_TEMPLATE_ENV} to the imported grapefruit_can template.json")
    try:
        entity = Entity.from_dict(json.loads(Path(path).expanduser().read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AuthoringError(f"Cannot load grapefruit_can template from {path}: {exc}") from exc
    if entity.rigid.root.value != "free" or len(entity.rigid.links) != 1:
        raise AuthoringError(f"{CAN_TEMPLATE_ENV} must contain a free, single-link can")
    link = entity.rigid.links[0]
    if link.inertial is None or link.inertial.value["mass"] <= 0:
        raise AuthoringError(f"{CAN_TEMPLATE_ENV} must contain a can with positive mass")
    for geoms in link.geometry.values():
        for geom in geoms:
            if geom["kind"] == "mesh" and not Path(geom["ref"]).is_file():
                raise AuthoringError(f"Can template references a missing mesh: {geom['ref']}")
    entity.role = "object"
    entity.category = exact(CAN_CATEGORY)
    # MuJoCo's decoder infers mass from geometry. Retain the USD-authored mass at the same COM.
    inertia = link.inertial.value
    ratio = CAN_MASS_KG / inertia["mass"]
    inertia["mass"] = CAN_MASS_KG
    inertia["diagonal"] = [component * ratio for component in inertia["diagonal"]]
    link.material = exact({"friction": 1.0})
    link.affordances = [exact("graspable")]
    return entity.to_dict()


def _snack_shelf() -> Entity:
    width, depth, height, board = 1.8, 0.62, 0.9, 0.04
    geoms = [primitive("box", [width, depth, board], pose([0, 0, z]), WALNUT)
             for z in (height - board / 2, 0.2)]
    for x in (-width / 2 + board / 2, width / 2 - board / 2):
        geoms.append(primitive("box", [board, depth, height - board],
                              pose([x, 0, (height - board) / 2]), WALNUT))
    link = Link("body", "snack shelf", geometry={"collision": geoms},
                affordances=[exact("support-surface")])
    return Entity(TEMPLATE_ID, "object", exact("shelf"), exact(pose()), RigidTree(exact("fixed"), [link], []))


def _wooden_tray() -> Entity:
    width, depth = TRAY_SIZE_XY
    floor, rim, wall = 0.010, 0.015, TRAY_WALL_M
    geoms = [primitive("box", [width, depth, floor], pose([0, 0, floor / 2]), WALNUT)]
    z = floor + rim / 2
    for sign in (-1, 1):
        geoms.append(primitive("box", [wall, depth, rim], pose([sign * (width - wall) / 2, 0, z]), WALNUT))
        geoms.append(primitive("box", [width - 2 * wall, wall, rim],
                              pose([0, sign * (depth - wall) / 2, z]), WALNUT))
    link = Link("body", "wooden tray", geometry={"collision": geoms}, inertial=exact({"mass": 0.75}),
                material=exact({"friction": 0.9}), affordances=[exact("support-surface")])
    return Entity(TEMPLATE_ID, "object", exact("tray"), exact(pose()), RigidTree(exact("free"), [link], []))


def stock_wooden_tray_spec() -> dict:
    """Return placements for the fixed one-can scenario."""
    return {
        "name": SCENARIO,
        "entities": [
            {"id": "w:room", "asset": "kitchen-room", "at": {"x": 0.0, "y": 0.0}},
            {"id": SHELF, "asset": "rab-snack-shelf", "at": {"x": 0.0, "y": 2.18}},
            {"id": TABLE, "asset": "dining-table", "at": {"x": 0.6, "y": -0.9}},
            {"id": CAN, "asset": CAN_CATEGORY, "on": SHELF, "offset": [-0.5, 0.0]},
            {"id": TRAY, "asset": "rab-wooden-tray", "on": TABLE, "offset": [0.22, 0.19]},
            {"id": ROBOT, "asset": "steward-bot", "at": {"x": -1.8, "y": -1.2}},
        ],
    }


def build_stock_wooden_tray(service: AuthoringService) -> dict:
    """Publish the fixture assets and build the scenario in the authoring root."""
    can = _can_template()
    # Shared assets use the same generator parameters as the kitchen.
    for name, template in (
        ("kitchen-room", building().to_dict()),
        ("dining-table", dining_table().to_dict()),
        ("steward-bot", steward_bot().to_dict()),
        ("rab-snack-shelf", _snack_shelf().to_dict()),
        ("rab-wooden-tray", _wooden_tray().to_dict()),
        (CAN_CATEGORY, can),
    ):
        service.publish_asset(name, template)
    scene = service.compose_scene(stock_wooden_tray_spec())
    scenario = service.save_scenario({"name": SCENARIO, "scene": SCENARIO, "robots": [ROBOT],
                                      "task": TASK, "phase": "phase0"})
    return {"scene": scene, "scenario": scenario}
