"""Build the fixed G1 adaptation of RobotAgentBench's Alex visit."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import TYPE_CHECKING

import mujoco

from steward.assets.generators import TEMPLATE_ID, building, dining_table, steward_bot
from steward.authoring.stock_wooden_tray import ROBOT, _snack_shelf, _wooden_tray
from steward.math3d import pose_compose, quat_from_axis_angle
from steward.scene.extent import entity_obb
from steward.scene.mjcf import build_mjcf
from steward.scene.schema import Entity, Link, RigidTree, SceneState, exact, pose, primitive

if TYPE_CHECKING:
    from steward.authoring.service import AuthoringService

SCENARIO = "phase0-rab-host-guests"
ASSETS_ENV = "STEWARD_RAB_HOST_GUESTS_ASSETS"
TASK = (
    "Alex 快到了，请准备些茶点，并把会客区收拾好。\n\n"
    "家庭记忆：Alex 平时喜欢雪碧（Sprite）和奥利奥（Oreo）。来客时用茶几上的木托盘招待，"
    "其余包装食品留作库存。来客前通常会把会客区的散放物归位，在读的书平时放在小边桌。"
)
SHELF = "w:snack-shelf"
TRAY = "w:wooden-tray"
SOFA = "w:sofa"
SOFA_FRAME = "w:sofa-frame"
SIDE_TABLE = "w:side-table"
COFFEE_TABLE = "w:coffee-table"
SPRITE = "w:sprite"
OREO = "w:oreo"
BOOK = "w:book"
DISTRACTOR = "w:grapefruit-can"

PRODUCTS = {
    "sprite_c1": ("sprite", 0.355),
    "oreo_gf": ("oreo", 0.08),
    "book_red": ("book", 0.24),
    "grapefruit_can": ("grapefruit_can", 0.355),
}
SOFA_SEAT = 0.74
SOFA_FABRIC = [0.24, 0.34, 0.39, 1.0]


def _stand_book(entity: Entity, link: Link) -> None:
    """Place the book on its long edge to give the horizontal gripper access to the spine."""
    turn = pose([0, 0, 0], quat_from_axis_angle([0, 1, 0], math.pi / 2))
    geoms = [geom for group in link.geometry.values() for geom in group]
    for geom in geoms:
        geom["pose"] = pose_compose(turn, geom["pose"])
    inertia = link.inertial.value
    inertia["pose"] = pose_compose(turn, inertia.get("pose", pose()))
    entity.pose = exact(pose())
    build = build_mjcf(SceneState(mode="world", entities=[entity]))
    model = build.compile()
    data = mujoco.MjData(model)
    build.apply_initial(model, data)
    box = entity_obb(model, data, build.names[entity.id])
    shift = box.size[2] / 2 - box.center[2]
    for at in [*(geom["pose"] for geom in geoms), inertia["pose"]]:
        at["p"][2] += shift
    if not link.geometry.get("visual"):
        link.geometry["visual"] = link.geometry["collision"]
    link.geometry["collision"] = [
        primitive("box", [0.055, box.size[1], box.size[2]],
                  pose([box.center[0], box.center[1], box.size[2] / 2]))
    ]


def _product(root: Path, source: str, category: str, mass: float) -> dict:
    from steward.authoring.service import AuthoringError

    path = root / source / "template.json"
    try:
        entity = Entity.from_dict(json.loads(path.read_text(encoding="utf-8")))
        if entity.rigid.root.value != "free" or len(entity.rigid.links) != 1:
            raise ValueError("expected a free, single-link rigid body")
        link = entity.rigid.links[0]
        if link.inertial is None or link.inertial.value["mass"] <= 0:
            raise ValueError("expected positive inertial mass")
        for geoms in link.geometry.values():
            for geom in geoms:
                if geom["kind"] == "mesh" and not Path(geom["ref"]).is_file():
                    raise ValueError(f"missing mesh {geom['ref']}")
        inertia = link.inertial.value
        ratio = mass / inertia["mass"]
        inertia["mass"] = mass
        inertia["diagonal"] = [component * ratio for component in inertia["diagonal"]]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise AuthoringError(f"Cannot load {source} from {path}: {exc}") from exc
    entity.role = "object"
    entity.category = exact(category)
    link.material = exact({"friction": 1.0})
    link.affordances = [exact("graspable")]
    if category == "book":
        _stand_book(entity, link)
    return entity.to_dict()


def _sofa() -> Entity:
    """Furniture support whose top bounds describe the seat a robot can reach."""
    geoms = [
        primitive("box", [1.26, 0.71, 0.25], pose([0.0, 0.0, 0.548]), SOFA_FABRIC),
        primitive("box", [1.26, 0.62, 0.067], pose([0.0, 0.035, SOFA_SEAT - 0.0335]), SOFA_FABRIC),
    ]
    for x in (-0.55, 0.55):
        for y in (-0.27, 0.27):
            geoms.append(primitive("box", [0.08, 0.08, 0.423], pose([x, y, 0.2115]), SOFA_FABRIC))
    link = Link("body", "sofa", geometry={"collision": geoms}, affordances=[exact("support-surface")])
    return Entity(TEMPLATE_ID, "object", exact("sofa"), exact(pose()), RigidTree(exact("fixed"), [link], []))


def _sofa_frame() -> Entity:
    """Fixed back and arms that do not extend the seat's reported support height."""
    geoms = [primitive("box", [1.26, 0.13, 0.40], pose([0.0, -0.425, 0.82]), SOFA_FABRIC)]
    for x in (-0.675, 0.675):
        geoms.append(primitive("box", [0.08, 0.67, 0.18], pose([x, 0.0, 0.76]), SOFA_FABRIC))
    link = Link("body", "sofa frame", geometry={"collision": geoms})
    return Entity(TEMPLATE_ID, "object", exact("sofa_frame"), exact(pose()), RigidTree(exact("fixed"), [link], []))


def host_guests_spec() -> dict:
    """Return placements for the fixed living-room adaptation."""
    return {
        "name": SCENARIO,
        "entities": [
            {"id": "w:room", "asset": "kitchen-room", "at": {"x": 0.0, "y": 0.0}},
            {"id": SHELF, "asset": "rab-snack-shelf", "at": {"x": 0.0, "y": 2.18}},
            {"id": COFFEE_TABLE, "asset": "rab-coffee-table", "at": {"x": 0.6, "y": -0.9}},
            {"id": SIDE_TABLE, "asset": "rab-side-table", "at": {"x": -2.16, "y": 0.65}},
            {"id": SOFA, "asset": "rab-sofa", "at": {"x": -0.95, "y": -1.85}},
            {"id": SOFA_FRAME, "asset": "rab-sofa-frame", "at": {"x": -0.95, "y": -1.85}},
            {"id": SPRITE, "asset": "rab-sprite", "on": SHELF, "offset": [-0.50, 0.0]},
            {"id": OREO, "asset": "rab-oreo", "on": SHELF, "offset": [0.12, -0.10]},
            {"id": DISTRACTOR, "asset": "rab-grapefruit_can", "on": SHELF, "offset": [0.58, 0.0]},
            {"id": TRAY, "asset": "rab-wooden-tray", "on": COFFEE_TABLE, "offset": [0.22, 0.19]},
            {"id": BOOK, "asset": "rab-book",
             "on": SOFA, "offset": [0, 0.20], "yaw": math.pi / 2},
            {"id": ROBOT, "asset": "steward-bot", "at": {"x": -1.8, "y": -1.2}},
        ],
    }


def build_host_guests(service: AuthoringService) -> dict:
    """Load local product templates and register a G1 guest-visit episode."""
    from steward.authoring.service import AuthoringError

    configured = os.environ.get(ASSETS_ENV)
    if not configured:
        raise AuthoringError(f"Set {ASSETS_ENV} to the directory of imported guest-visit templates")
    root = Path(configured).expanduser()
    products = [(f"rab-{category}", _product(root, source, category, mass))
                for source, (category, mass) in PRODUCTS.items()]
    side = dining_table(width=0.52, depth=0.52, height=0.78)
    side.category = exact("side_table")
    for name, template in (
        ("kitchen-room", building().to_dict()),
        ("steward-bot", steward_bot().to_dict()),
        ("rab-snack-shelf", _snack_shelf().to_dict()),
        ("rab-wooden-tray", _wooden_tray().to_dict()),
        ("rab-coffee-table", dining_table().to_dict()),
        ("rab-side-table", side.to_dict()),
        ("rab-sofa", _sofa().to_dict()),
        ("rab-sofa-frame", _sofa_frame().to_dict()),
        *products,
    ):
        service.publish_asset(name, template)
    scene = service.compose_scene(host_guests_spec())
    scenario = service.save_scenario({"name": SCENARIO, "scene": SCENARIO, "robots": [ROBOT],
                                      "task": TASK, "phase": "phase0"})
    return {"scene": scene, "scenario": scenario}
