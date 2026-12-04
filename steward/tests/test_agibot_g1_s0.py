"""Check simulated G1 S0 tool discovery and encoder-confirmed control."""

from base64 import b64decode
from io import BytesIO
from types import SimpleNamespace

import numpy as np

import pytest
from PIL import Image

from steward.assets.agibot_g1 import LIFT, RIGHT_ARM_JOINTS, RIGHT_GRIPPER, WRIST_CAMERAS, g1_entity
from steward.ego.bodies import prepare_body
from steward.ego.kinematics import camera_in_base
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.math3d import matrix_from_quat
from steward.ego.server import ego_api
from steward.net import HttpError, call
from steward.scene.schema import SceneState, exact
from steward.world.server import StewardHost
from steward.world.sim import WorldSim


def test_loading_a_legacy_g1_scene_restores_wrist_cameras_and_right_tcp(kitchen_scene):
    scene = SceneState.from_dict(kitchen_scene)
    original = next(entity for entity in scene.entities if entity.role == "robot")
    robot = g1_entity()
    robot.id, robot.pose = original.id, original.pose
    robot.rigid.links[:] = [link for link in robot.rigid.links if link.id != RIGHT_GRIPPER]
    robot.rigid.joints[:] = [joint for joint in robot.rigid.joints if joint.child != RIGHT_GRIPPER]
    for link in robot.rigid.links:
        link.sensors[:] = [sensor for sensor in link.sensors if sensor["id"] not in WRIST_CAMERAS.values()]
    saved_joint = RIGHT_ARM_JOINTS[0]
    next(joint for joint in robot.rigid.joints if joint.id == saved_joint).q = exact([1.0])
    scene.entities[scene.entities.index(original)] = robot

    sim = WorldSim(scene.to_dict())
    frame = sim.proprioception(robot.id)
    assert {sensor["id"] for sensor in sim.robot_cameras(robot.id)} == {"head_camera", *WRIST_CAMERAS.values()}
    assert RIGHT_GRIPPER in frame["grippers"]
    assert frame["joints"][saved_joint] == pytest.approx(1.0)
    model = sim.template.entity(robot.id).to_dict()
    for camera in WRIST_CAMERAS.values():
        mount = camera_in_base(model, frame["joints"], camera)
        camera_id = sim.robot_camera_name(robot.id, camera)
        native = sim.data.camera(camera_id)
        base = sim.data.body(sim.build.names[robot.id].root_body)
        base_rotation = base.xmat.reshape(3, 3)
        assert base_rotation @ mount["p"] + base.xpos == pytest.approx(native.xpos, abs=1e-5)
        assert base_rotation @ matrix_from_quat(mount["q"])[:, 0] == pytest.approx(
            -native.xmat.reshape(3, 3)[:, 2], abs=1e-5)


@pytest.mark.parametrize("arm", ["left", "right"])
def test_wrist_pick_matches_a_nearby_instance_using_frame_encoders(arm, monkeypatch):
    setup = prepare_body("agibot-g1")
    runtime = EgoRuntime(RobotLink("http://localhost:1"), setup.model, setup.config, arm=setup.arm)
    runtime.gripper_link = runtime.body_control.select_arm(arm).describe_arm()["gripper"]
    runtime._episode = "test-episode"
    camera = WRIST_CAMERAS[arm]
    joints = {joint.id: joint.q.value[0] for joint in g1_entity().rigid.joints if joint.q is not None and joint.q.value}
    joints[LIFT] = 0.25
    mount = camera_in_base(setup.model, joints, camera)
    origin = np.asarray(mount["p"])
    forward = matrix_from_quat(mount["q"])[:, 0]
    point = origin + forward * 0.25
    track = SimpleNamespace(pos=point + [0.010, 0, -0.055], size=np.array([0.065, 0.065, 0.12]))
    runtime.estimator.tracks["e:1"] = track
    mask = np.zeros((51, 51), dtype=np.uint8)
    mask[17:34, 17:34] = 7
    frame = {"camera": camera, "mask": mask, "depth": np.full_like(mask, 0.25, dtype=float), "fovy": 45.0,
             "header": {"episode": runtime._episode, "joints": joints, "odometry": {"x": 0, "y": 0, "yaw": 0}}}
    monkeypatch.setattr(runtime.link, "rgbd", lambda requested: frame if requested == camera else {})
    monkeypatch.setattr("steward.ego.runtime.decode_rgbd", lambda packet: packet)

    actual_camera, position = runtime._wrist_pick_reading("e:1", 0.025)
    assert actual_camera == camera
    assert position == pytest.approx(point + [0, 0, -0.055])
    track.pos = point + [0.04, 0, 0]
    assert runtime._wrist_pick_reading("e:1", 0.025) is None
    track.pos = point + [0, 0, -0.15]
    assert runtime._wrist_pick_reading("e:1", 0.025) is None
    track.pos = point
    mask[:] = 0
    assert runtime._wrist_pick_reading("e:1", 0.025) is None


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
        cameras = {"head_camera", *WRIST_CAMERAS.values()}
        assert set(control["cameras"]) == cameras
        assert set(call("GET", f"{api.url}/ego/cameras/calibration")["views"]) == cameras
        frame = call("POST", f"{api.url}/ego/cameras/capture")
        assert set(frame["views"]) == cameras
        for camera in frame["views"].values():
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
