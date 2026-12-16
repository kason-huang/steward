"""Packaged MuJoCo inventory scene and dual-Piper robot."""

from math import sqrt
from pathlib import Path

import mujoco


SCENARIO_NAME = "inventory"
ROBOT_ID = "w:inventory-robot"
BODY_ID = "agilex-usd"
BODY_LABEL = "双 Piper（库存场景）"
SCENE_PATH = Path(__file__).with_name("scene.xml")
OVERVIEW = {"lookat": [0, -0.3, 1], "distance": 5, "azimuth": 65, "elevation": -20}


def load_model() -> mujoco.MjModel:
    """Load a fresh inventory world with the robot at its imported pose."""
    return mujoco.MjModel.from_xml_path(str(SCENE_PATH))


def scenario() -> dict:
    """Bind the packaged warehouse to its calibrated dual-Piper embodiment."""
    from steward.embodiments import robot_entity
    from steward.scene.schema import Entity, SceneState, exact, pose

    robot = Entity.from_dict(robot_entity(BODY_ID))
    robot.id = ROBOT_ID
    robot.pose = exact(pose([0, -1.05, 0], [sqrt(0.5), 0, 0, sqrt(0.5)]))
    return {"operatorGuidance": ("你在库存场景中，按操作员本轮指令工作。用自身相机、里程计和关节编码器观察。"
                                "拿取或放置时通过 ego_state 或 ego_observe 获取感知目标，使用当前有效的回执执行动作。"
                                "回报执行结果；目标不明确时向操作员澄清。\n"),
            "chatExamples": {"robot": ["把升降柱抬高 5 厘米", "看看周围有什么"],
                             "world": ["列出当前库存物品", "查看仿真时钟"]},
            "name": SCENARIO_NAME, "phase": "phase0", "fixedBody": BODY_LABEL, "robots": [ROBOT_ID],
            "task": "", "view": OVERVIEW, "sceneState": SceneState(mode="world", entities=[robot]).to_dict()}
