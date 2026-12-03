"""Exercise native22 using the real Ego HTTP service and a MuJoCo world."""

import base64
import io
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from steward.ego.bodies import prepare_body
from steward.rab_g1 import JOINTS, NATIVE_JOINTS
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.ego.server import ego_api
from steward.net import HttpError, call
from steward.world.server import StewardHost


@pytest.mark.parametrize(("freeze_idle", "step", "issue", "error"), [
    (False, 0.0005, "freeze_idle", "--freeze-idle"),
    (True, 0.00045, "timestep", "timestep must divide"),
])
def test_console_reports_clock_setting_that_blocks_rab(tmp_path, monkeypatch, freeze_idle, step, issue, error):
    monkeypatch.setattr("steward.world.sim.G1_TIMESTEP", step)
    host = StewardHost(tmp_path, scenario="phase0-kitchen", body="agibot-g1", freeze_idle=freeze_idle).start()
    robot = "w:robot-1"
    setup = prepare_body("agibot-g1")
    runtime = EgoRuntime(RobotLink(host.robot_servers[robot].url), setup.model, setup.config, arm=setup.arm)
    api = ego_api(runtime).start()
    try:
        capabilities = call("GET", f"{api.url}/ego/control")["capabilities"]
        assert capabilities["rabTimingIssue"] == issue
        assert "body_execute_rab_actions" not in capabilities["s0Tools"]
        console = call("GET", f"{host.wca.url}/console/state")
        assert console["robots"][robot]["rabTimingIssue"] == issue
        with pytest.raises(ValueError, match=error):
            host.sim.rab_state(robot)
    finally:
        api.stop()
        runtime.stop()
        host.stop()


def test_rab_stream_applies_whole_body_frames_at_simulation_boundaries(tmp_path):
    host = StewardHost(tmp_path, scenario="phase0-kitchen", body="agibot-g1", freeze_idle=True, speed=4).start()
    robot = "w:robot-1"
    setup = prepare_body("agibot-g1")
    runtime = EgoRuntime(RobotLink(host.robot_servers[robot].url), setup.model, setup.config, arm=setup.arm)
    api = ego_api(runtime).start()
    try:
        assert call("GET", f"{host.wca.url}/console/state")["robots"][robot]["rabTimingIssue"] is None
        assert call("GET", f"{api.url}/ego/control")["capabilities"]["s0Tools"]["body_execute_rab_actions"] == "control"
        contract = call("GET", f"{api.url}/ego/rab/contract")
        assert contract["control_hz"] == 20
        assert contract["action_order"][:20] == list(JOINTS)
        observation = call("GET", f"{api.url}/ego/rab/observation", timeout=20)
        assert observation["image_step"] == observation["step"]
        assert set(observation["joints"]) == set(NATIVE_JOINTS)
        for name, size in zip(("head", "left", "right"), ((1280, 800), (848, 480), (848, 480)), strict=True):
            with Image.open(io.BytesIO(base64.b64decode(observation["images"][name]))) as frame:
                assert frame.size == size
                assert frame.format == "PNG"

        first = [observation["joints"][joint] for joint in JOINTS] + [0.006, 0.0]
        first[0] += 0.02
        first[7] -= 0.02
        first[14:20] = [0.52, 0.25, 0.05, 0.4, 0.4, 0.6]
        second = first.copy()
        second[0] += 0.02
        second[18] = 0.3
        second[20] = 0.012
        endpoint = f"{api.url}/ego/body/command"
        request = {"episode_id": observation["episode_id"], "expected_step": observation["step"],
                   "time_s": observation["time_s"], "actions": [first, second]}
        with pytest.raises(HttpError, match="active, controlled"):
            call("POST", endpoint, {"rabActions": request})
        runtime.acquire_control("operator")
        scope = {"owner": "operator", "taskId": "rab-test"}
        with pytest.raises(HttpError, match="frame 1.*22 finite"):
            call("POST", endpoint, {**scope, "rabActions": {**request, "actions": [first, second[:21]]}})
        assert host.sim.time == observation["time_s"]
        with pytest.raises(HttpError, match="frame 1 exceeds base acceleration"):
            too_fast = [*second[:20], 0.06, 0.0]
            call("POST", endpoint, {**scope, "rabActions": {**request, "actions": [first, too_fast]}})
        assert host.sim.time == observation["time_s"]

        names = host.sim.build.names[robot]
        samples = []

        def sample():
            samples.append([host.sim.data.actuator(names.actuators[j]).ctrl[0] for j in JOINTS])

        dispose = host.sim.subscribe_steps(sample)
        try:
            result = call("POST", endpoint, {**scope, "rabActions": request})
        finally:
            dispose()
        assert result["frames"] == 2
        assert result["step"] == observation["step"] + 2
        assert result["time_s"] - result["start_time_s"] == pytest.approx(0.1)
        assert len(samples) == 200
        for sample_values in samples[:100]:
            assert sample_values == pytest.approx(first[:20])
        for sample_values in samples[100:]:
            assert sample_values == pytest.approx(second[:20])
        state = host.sim.rab_state(robot)
        assert state["previous_base"] == [0.012, 0.0]
        assert state["joints"][JOINTS[14]] < observation["joints"][JOINTS[14]]
        assert state["base_state"]["position_world_m"][0] > observation["base_state"]["position_world_m"][0]
        with pytest.raises(HttpError, match="observation is stale"):
            call("POST", endpoint, {**scope, "rabActions": request})

        started = threading.Event()
        dispose = host.sim.subscribe_steps(started.set)
        continuation = {"episode_id": result["episode_id"], "expected_step": result["step"],
                        "time_s": result["time_s"], "actions": [second] * 80}
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                run = executor.submit(call, "POST", endpoint, {**scope, "rabActions": continuation})
                assert started.wait(4)
                assert runtime.stop_motion(task_id=scope["taskId"])["direct"]
                with pytest.raises(HttpError, match="interrupt|hold|clock"):
                    run.result(timeout=5)
                assert host.sim.time < result["time_s"] + 4.0
        finally:
            dispose()
    finally:
        api.stop()
        host.stop()
