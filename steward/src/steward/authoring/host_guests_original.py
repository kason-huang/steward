"""Register RobotAgentBench's original host_guests Episode 1 as a Steward scene."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from steward.assets.agibot_g1 import ARM_JOINTS
from steward.authoring.host_guests import ROBOT, TASK
from steward.embodiments import robot_entity
from steward.scene.schema import exact
from steward.scene.validate import require_valid

if TYPE_CHECKING:
    from steward.authoring.service import AuthoringService

SCENARIO = "phase0-rab-host-guests-original"
ASSETS_ENV = "STEWARD_RAB_HOST_GUESTS_ORIGINAL"
_ASSET_DIR = "rab-host-guests-original"
_WHEEL_ASSETS = Path(__file__).resolve().parents[1] / "assets" / _ASSET_DIR
_CHECKOUT_ASSETS = Path(__file__).resolve().parents[3] / "assets" / _ASSET_DIR
_DEFAULT_ASSETS = _WHEEL_ASSETS if _WHEEL_ASSETS.is_dir() else _CHECKOUT_ASSETS
_CORNER_CABINET = "w:kitchen-bp-kitchen7"
_LEGACY_CORNER_BOXES = [
    {"kind": "primitive", "shape": "box", "size": size,
     "pose": {"p": pos, "q": [1.0, 0.0, 0.0, 0.0]}}
    for size, pos in (
        ([0.9000000561773763, 0.9000002087652632, 0.8772092827184258],
         [4.440892098500626e-16, 0.0, 0.4386046413592129]),
        ([0.9000000561773763, 0.9000002850592068, 0.07173249550103244],
         [4.440892098500626e-16, 1.9073485901799359e-07, 0.913075530468942]),
    )
]
VIEW = {"lookat": [0.0, 1.66, 0.6], "distance": 14.9, "azimuth": 90.0, "elevation": -57.0}
# Left-arm encoder targets from the restored Episode's recorded ready pose 042.
_LEFT_ARM_READY = dict(zip(ARM_JOINTS, (
    -0.9567024708, 0.5711846948, 0.2733040154, -1.1674968004,
    1.2575404644, 1.3616355658, -0.1679024845,
), strict=True))


def host_guests_original_spec() -> dict:
    """Describe the original guest visit in the catalog before loading its bundle."""
    return {"name": SCENARIO, "entities": [{"id": ROBOT, "asset": "agibot-g1"}]}


def refresh_original_cabinet_collision(scene: dict) -> None:
    """Upgrade the stock corner collider in older generated scenes at load time."""
    cabinet = next((e for e in scene["entities"] if e["id"] == _CORNER_CABINET), None)
    if cabinet is None or cabinet["body"].get("root", {}).get("value") != "fixed":
        return
    link = next((link for link in cabinet["body"]["links"] if link["id"] == "body"), None)
    if link is None or "inertial" in link or link.get("geometry", {}).get("collision") != _LEGACY_CORNER_BOXES:
        return
    bundle = json.loads((_DEFAULT_ASSETS / "scene.json").read_text(encoding="utf-8"))
    source = next(e for e in bundle["scene"]["entities"] if e["id"] == _CORNER_CABINET)
    source_link = source["body"]["links"][0]
    # Match the original visual assets apart from their resolved bundle paths.
    visual = link["geometry"].get("visual", [])
    source_visual = source_link["geometry"]["visual"]
    if [Path(geom.get("ref", "")).name for geom in visual] != [
        Path(geom["ref"]).name for geom in source_visual
    ]:
        return
    collision = source_link["geometry"]["collision"]
    for geom in collision:
        geom["ref"] = str(_DEFAULT_ASSETS / geom["ref"])
    link["geometry"]["collision"] = collision
    link["inertial"] = source_link["inertial"]


def _coffee_table_spawn() -> dict:
    """Return the default G1 root pose east of the coffee table, facing west."""
    return {"p": [-1.95, 0.98, 0.0], "q": [0.0, 0.0, 0.0, 1.0]}


def refresh_original_spawn(scene: dict, recorded_spawn: dict | None) -> None:
    """Upgrade the recorded kitchen spawn in an older scene without changing custom poses."""
    if recorded_spawn is None:
        return
    robot = next((entity for entity in scene["entities"] if entity["id"] == ROBOT), None)
    if robot is not None and robot["pose"]["value"] == recorded_spawn:
        robot["pose"] = exact(_coffee_table_spawn()).to_dict()


def build_host_guests_original(service: AuthoringService) -> dict:
    """Load the original room and place Steward's G1 at the coffee table."""
    from steward.authoring.service import AuthoringError

    root = Path(os.environ.get(ASSETS_ENV, str(_DEFAULT_ASSETS))).expanduser().resolve()
    try:
        bundle = json.loads((root / "scene.json").read_text(encoding="utf-8"))
        source = bundle["provenance"]
        if source["episode"] != "host_guests_seed001" or source["layoutId"] != 43:
            raise ValueError("the bundle must be host_guests Episode 1, layout 43")
        data = bundle["scene"]
        for entity in data["entities"]:
            for link in entity["body"]["links"]:
                for group in link.get("geometry", {}).values():
                    for geom in group:
                        for key in ("ref", "textureRef"):
                            if key not in geom:
                                continue
                            path = (root / geom[key]).resolve()
                            if not path.is_relative_to(root) or not path.is_file():
                                raise ValueError(f"missing or out-of-bundle asset {geom[key]}")
                            geom[key] = str(path)
        robot = robot_entity("agibot-g1")
        robot.update(id=ROBOT, pose=exact(_coffee_table_spawn()).to_dict(), asset={"id": "agibot-g1"})
        for joint in robot["body"]["joints"]:
            if joint["id"] in _LEFT_ARM_READY:
                joint["q"] = exact([_LEFT_ARM_READY[joint["id"]]]).to_dict()
        data["entities"].append(robot)
        require_valid(data)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise AuthoringError(f"Cannot load {ASSETS_ENV} bundle at {root}: {exc}") from exc

    scene_path = service.root / "scenes" / f"{SCENARIO}.json"
    scene_path.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    return service.save_scenario({"name": SCENARIO, "scene": SCENARIO, "robots": [ROBOT],
                                  "task": TASK, "phase": "phase0", "view": VIEW, "source": source})
