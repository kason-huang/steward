"""Check simulated G1 S0 tool discovery and encoder-confirmed control."""

from base64 import b64decode
from io import BytesIO

import pytest
from PIL import Image

from steward.assets.agibot_g1 import LIFT, RIGHT_ARM_JOINTS, RIGHT_GRIPPER, g1_entity
from steward.ego.bodies import prepare_body
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.ego.server import ego_api
from steward.net import HttpError, call
from steward.scene.schema import SceneState, exact
from steward.world.server import StewardHost
from steward.world.sim import WorldSim


def test_loading_a_legacy_g1_scene_restores_the_right_tcp(kitchen_scene):
    scene = SceneState.from_dict(kitchen_scene)
    original = next(entity for entity in scene.entities if entity.role == "robot")
    robot = g1_entity()
    robot.id, robot.pose = original.id, original.pose
    robot.rigid.links[:] = [link for link in robot.rigid.links if link.id != RIGHT_GRIPPER]
    robot.rigid.joints[:] = [joint for joint in robot.rigid.joints if joint.child != RIGHT_GRIPPER]
    saved_joint = RIGHT_ARM_JOINTS[0]
    next(joint for joint in robot.rigid.joints if joint.id == saved_joint).q = exact([1.0])
    scene.entities[scene.entities.index(original)] = robot

    sim = WorldSim(scene.to_dict())
    frame = sim.proprioception(robot.id)
    assert RIGHT_GRIPPER in frame["grippers"]
    assert frame["joints"][saved_joint] == pytest.approx(1.0)


def test_g1_direct_control_in_a_frozen_world(tmp_path):
    host = StewardHost(tmp_path, scenario="phase0-kitchen", body="agibot-g1", freeze_idle=True).start()
    setup = prepare_body("agibot-g1")
    link = RobotLink(host.robot_servers["w:robot-1"].url)
    runtime = EgoRuntime(link, setup.model, setup.config, arm=setup.arm)
    api = ego_api(runtime).start()
    try:
        control = call("GET", f"{api.url}/ego/control")["capabilities"]
        assert [arm["id"] for arm in control["arms"]] == ["left", "right"]
        assert control["s0Tools"]["body_move_base"] == "control"
        assert control["s0Tools"]["body_set_lift"] == "control"
        assert control["s0Tools"]["ego_capture_cameras"] == "read"
        assert list(call("GET", f"{api.url}/ego/cameras/calibration")["views"]) == ["head_camera"]
        frame = call("POST", f"{api.url}/ego/cameras/capture")
        camera = frame["views"]["head_camera"]
        with Image.open(BytesIO(b64decode(camera["depth"].split(",", 1)[1]))) as depth:
            assert depth.mode in ("I;16", "I") and depth.size == (camera["width"], camera["height"])
            assert depth.getextrema()[1] > 0
        assert frame["stamp"] == frame["gripper_pose"]["stamp"]
        endpoint = f"{api.url}/ego/body/command"
        with pytest.raises(HttpError, match="active, controlled"):
            call("POST", endpoint, {"baseDelta": [0, 0, 0]})
        runtime.acquire_control("operator")
        scope = {"owner": "operator", "taskId": "g1-s0"}
        with pytest.raises(HttpError, match="exceeds"):
            call("POST", endpoint, {**scope, "baseDelta": [1, 0, 0]})
        host.sim.step_seconds(0.6)
        before = call("GET", f"{api.url}/ego/gripper/pose")["tcp_pose"]
        x, y, z = before["position"]
        target = {**before, "position": [x - 0.035, y, z]}
        moved = call("POST", endpoint, {**scope, "pose": target})
        assert moved["state"] == "reached"
        assert moved["pose"]["position"] == pytest.approx(target["position"], abs=0.012)
        closed = call("POST", endpoint, {**scope, "gripper": "close"})
        assert closed["gripper"]["state"] == "closed"
        opened = call("POST", endpoint, {**scope, "gripper": "open"})
        assert opened["gripper"]["state"] == "open"

        right = call("GET", f"{api.url}/ego/gripper/pose?arm=right")
        assert right["gripper_link"] == "steward_right_tcp"
        right_pose = right["tcp_pose"]
        x, y, z = right_pose["position"]
        right_target = {**right_pose, "position": [x - 0.025, y, z]}
        right_move = call("POST", endpoint, {**scope, "pose": right_target, "arm": "right"})
        assert right_move["pose"]["position"] == pytest.approx(right_target["position"], abs=0.012)
        closed_right = call("POST", endpoint, {**scope, "gripper": "close", "arm": "right"})
        assert closed_right["gripper"]["state"] == "closed"
        assert link.proprioception()["grippers"]["steward_left_tcp"]["state"] == "open"
        opened_right = call("POST", endpoint, {**scope, "gripper": "open", "arm": "right"})
        assert opened_right["gripper"]["state"] == "open"
        with pytest.raises(HttpError, match="left.*right"):
            call("POST", endpoint, {**scope, "arm": "both", "gripper": "close"})
        with pytest.raises(HttpError, match="between"):
            call("POST", endpoint, {**scope, "liftM": 1.0})
        with pytest.raises(HttpError, match="arm can only select"):
            call("POST", endpoint, {**scope, "liftM": 0.45, "arm": "right"})
        original_lift = call("GET", f"{api.url}/ego/motion")["liftM"]
        for target_lift in (original_lift - 0.04, original_lift):
            lift = call("POST", endpoint, {**scope, "liftM": target_lift})
            assert lift["command"] == {"joints": {LIFT: target_lift}}
            assert lift["liftM"] == pytest.approx(target_lift, abs=0.008)
            assert call("GET", f"{api.url}/ego/motion")["liftM"] == pytest.approx(lift["liftM"], abs=0.001)
        base = call("POST", endpoint, {**scope, "baseDelta": [-0.08, 0, 0.08]})
        assert base["state"] == "reached"
        assert list(base["joints"].values()) == pytest.approx(base["command"]["base"], abs=0.018)
        runtime.stop_motion(task_id=scope["taskId"])
        with pytest.raises(HttpError, match="task has ended"):
            call("POST", endpoint, {**scope, "baseDelta": [0, 0, 0]})
    finally:
        api.stop()
        host.stop()
