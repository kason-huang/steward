"""Model evidence preserves the existing head/wide camera rig and deterministic sensor readings."""
import threading

import numpy as np
import pytest

from steward.ego.bodies import prepare_body
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.embodiments import with_body
from steward.world.server import StewardHost
from steward.world.sim import WorldSim
from steward.world.sensor_cameras import SensorCameras


@pytest.mark.parametrize("body", ["steward-bot", "xlerobot"])
def test_model_snapshot_uses_existing_cameras_with_their_own_intrinsics(kitchen_root, body):
    setup = prepare_body(body)
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", body=body)
    try:
        runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), setup.model, setup.config, arm=setup.arm)
        before = host.sim.sensors("w:robot-1")
        mounts = host.sim.model.cam_quat.copy()
        captured = runtime.capture_cameras()
        assert set(captured["views"]) == {"head_camera", "wide_camera"}
        assert all(view["image"].startswith("data:image/jpeg;base64,") for view in captured["views"].values())
        assert set(captured["gripper_pose"]["gripper_to_camera"]) == {"head_camera", "wide_camera"}
        assert captured["views"]["head_camera"]["K"] != captured["views"]["wide_camera"]["K"]
        np.testing.assert_allclose(captured["views"]["head_camera"]["camera_to_reference"], np.eye(4))
        np.testing.assert_array_equal(host.sim.model.cam_quat, mounts)
        assert host.sim.sensors("w:robot-1") == before
        assert "camera_to_world" not in str(captured)
    finally:
        host.stop()


@pytest.mark.parametrize("body", ["steward-bot", "xlerobot"])
def test_recording_advances_freeze_idle_clock_and_releases_its_clock_hold(kitchen_scene, body):
    scenario = with_body({"robots": ["w:robot-1"], "sceneState": kitchen_scene}, body)
    sim = WorldSim(scenario["sceneState"], freeze_idle=True)
    cameras = SensorCameras(lambda: sim)
    sim.start()
    try:
        result = cameras.recordings.start("w:robot-1", {"fps": 2, "max_frames": 3, "request_key": "freeze-record-001"})
        job = cameras.recordings.get("w:robot-1", result["recording_id"])
        assert job.done.wait(15)
        assert job.status()["status"] == "succeeded", job.status()
        assert job.status()["written_frames"] == 3
        assert job.id not in sim._holds and not sim._step_listeners
        assert all("images" not in frame for frame in job.result()["frames"])
    finally:
        cameras.close(); sim.stop()
    assert not any(t.name.startswith(("sensor-evidence", "rgb-record-")) for t in threading.enumerate())
