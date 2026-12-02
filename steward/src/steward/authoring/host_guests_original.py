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
VIEW = {"lookat": [0.0, 1.66, 0.6], "distance": 14.9, "azimuth": 90.0, "elevation": -57.0}
# Left-arm encoder targets from the restored Episode's recorded ready pose 042.
_LEFT_ARM_READY = dict(zip(ARM_JOINTS, (
    -0.9567024708, 0.5711846948, 0.2733040154, -1.1674968004,
    1.2575404644, 1.3616355658, -0.1679024845,
), strict=True))


def host_guests_original_spec() -> dict:
    """Name the source Episode represented by the prepared room bundle."""
    return {"name": SCENARIO, "source": "RobotAgentBench host_guests Episode 1, layout 43"}


def build_host_guests_original(service: AuthoringService) -> dict:
    """Load the prepared room bundle and install its original start pose with Steward's G1."""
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
        robot.update(id=ROBOT, pose=exact(source["spawn"]).to_dict(), asset={"id": "agibot-g1"})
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
