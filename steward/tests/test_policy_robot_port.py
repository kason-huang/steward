"""Exercise the policy channel through the Robot Port, including real MuJoCo control."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from steward.ego.universal_runtime import DirectRobotLink
from steward.net import HttpError, call
from steward.world.pandaomron_observation import policy_state
from steward.world.server import StewardHost

RID = "w:robot-1"
CAMERAS = ["robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand"]


@pytest.fixture
def native_port(tmp_path):
    host = StewardHost(tmp_path, scenario="robocasa365-open-cabinet", phase="phase0", appearance="textured")
    try:
        yield host.sim, DirectRobotLink(host.robot_servers[RID].url)
    finally:
        host.stop()


def test_raw_rgb_and_state_share_one_simulation_stamp(native_port):
    pytest.importorskip("msgpack")
    sim, link = native_port
    frame = link.observation(CAMERAS)
    assert frame["episode"] == sim.episode and frame["stamp"] == sim.time == 0
    assert frame["state"].shape == (14,) and frame["state"].dtype == np.float32
    np.testing.assert_array_equal(frame["state"], policy_state(sim.data))
    assert list(frame["images"]) == CAMERAS
    for image in frame["images"].values():
        assert image.shape == (256, 256, 3) and image.dtype == np.uint8
        assert np.ptp(image) > 0
    assert len({image.tobytes() for image in frame["images"].values()}) == 3

    # Each HTTP request can arrive on a different thread, including simultaneous reads.
    pool = sim._policy_camera
    assert len(pool.renderers) == 1
    renderer = next(iter(pool.renderers.values()))
    with ThreadPoolExecutor(max_workers=3) as clients:
        reads = [clients.submit(link.observation, [camera], state=False) for camera in CAMERAS]
        for camera, read in zip(CAMERAS, reads):
            image_only = read.result()
            assert "state" not in image_only and list(image_only["images"]) == [camera]
            np.testing.assert_array_equal(image_only["images"][camera], frame["images"][camera])
    assert list(pool.renderers.values()) == [renderer]
    assert link.observation([])["images"] == {}
    for cameras, state in [([], False), (["overview"], True), (CAMERAS * 2, True), ([], 1)]:
        with pytest.raises(HttpError) as bad:
            link.observation(cameras, state)
        assert bad.value.status == 400
    assert sim.step_count == 0
    link.command({"action": [0.4] + [0.0] * 11, "episode": frame["episode"], "stamp": frame["stamp"]})
    wrist = CAMERAS[-1]
    after = link.observation([wrist])
    assert after["stamp"] == sim.time == pytest.approx(0.05)
    np.testing.assert_array_equal(after["state"], policy_state(sim.data))
    assert not np.array_equal(after["images"][wrist], frame["images"][wrist])
    sim.reset()
    assert not pool.renderers
    assert link.observation([])["episode"] != frame["episode"]


def test_policy_and_base_commands_share_the_same_clock(native_port):
    sim, link = native_port
    start = link.proprioception()
    action = [0.0] * 12
    action[7] = 0.5
    action[11] = 1
    cmd = {"action": action, "episode": start["episode"], "stamp": start["stamp"]}
    for invalid in ({"action": action}, dict(cmd, action=action[:-1]), dict(cmd, base=[0, 0, 0]),
                    dict(cmd, action=[False] * 12), dict(cmd, action=["1"] * 12),
                    dict(cmd, action=[10 ** 400] * 12)):
        with pytest.raises(HttpError) as bad:
            link.command(invalid)
        assert bad.value.status == 400
    assert sim.step_count == 0

    # A duplicate delta cannot be applied twice, even on two different HTTP threads.
    with ThreadPoolExecutor(max_workers=2) as clients:
        requests = [clients.submit(link.command, cmd) for _ in range(2)]
    accepted, stale = sorted(requests, key=lambda request: request.exception() is not None)
    assert isinstance(stale.exception(), HttpError) and stale.exception().status == 409
    result = accepted.result()
    assert result["ok"] and result["episode"] == start["episode"]
    assert result["t"] == result["stamp"] == sim.time == pytest.approx(0.05)
    current = link.proprioception()
    odom = current["odometry"]
    initial = start["odometry"]
    displacement = [odom["x"] - initial["x"], odom["y"] - initial["y"]]
    assert np.dot(displacement, [np.cos(initial["yaw"]), np.sin(initial["yaw"])]) > 0.001
    base = [odom["x"], odom["y"], odom["yaw"]]
    next_step = link.command({"base": base, "episode": current["episode"], "stamp": current["stamp"]})
    assert next_step["ok"] and next_step["t"] == pytest.approx(0.10)
    with pytest.raises(HttpError, match="stale"):
        link.command(dict(cmd, stamp=current["stamp"]))
    sim.reset()
    with pytest.raises(HttpError, match="stale"):
        link.command(cmd)
    assert sim.step_count == 0


def test_generic_robot_has_no_native_policy_channel(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", phase="phase0", run_dir=tmp_path)
    try:
        url = host.robot_servers[RID].url
        with pytest.raises(HttpError) as missing:
            call("POST", f"{url}/observation", {"cameras": CAMERAS})
        assert missing.value.status == 404
        with pytest.raises(HttpError) as invalid:
            call("POST", f"{url}/command", {"action": [0.0] * 12})
        assert invalid.value.status == 400
        assert host.sim.step_count == 0
    finally:
        host.stop()


def test_delayed_inference_cannot_act_after_navigation_takes_over(tmp_path, monkeypatch):
    import threading
    import time

    pytest.importorskip("msgpack")
    pytest.importorskip("websockets.sync.server")
    from websockets.sync.server import serve
    from websockets.exceptions import ConnectionClosed
    from steward.authoring.imported_kitchens import PANDAOMRON
    from steward.cli import _start_ego
    from steward.policy.wire import pack, unpack

    pending = threading.Event()
    finish = threading.Event()
    returned = threading.Event()

    def handler(ws):
        req = unpack(ws.recv(5))
        session = req["session_id"]
        ws.send(pack(dict(session_id=session, ready=True)))
        infer = unpack(ws.recv(5))
        pending.set()
        assert finish.wait(15)
        try:
            ws.send(pack(dict(session_id=session, request_id=infer["request_id"],
                              actions=np.ones((16, 12), np.float32), timing={})))
        except ConnectionClosed:
            pass
        finally:
            returned.set()

    with serve(handler, "127.0.0.1", 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setenv("STEWARD_POLICY_URL", f"ws://127.0.0.1:{server.socket.getsockname()[1]}")
        host = StewardHost(tmp_path, scenario="robocasa365-open-cabinet", phase="phase0").start()
        runtime = api = None
        try:
            runtime, api = _start_ego(host.robot_servers[RID].url, 0, tmp_path / "ego", body=PANDAOMRON)
            deadline = time.monotonic() + 8
            while runtime._observed_episode != host.sim.episode and time.monotonic() < deadline:
                time.sleep(0.05)
            odom = runtime.link.proprioception()["odometry"]
            job = runtime.policy_execute("Open the cabinet doors.")
            assert pending.wait(5)
            assert runtime.policy_wait(job["job_id"], 0)["state"] == "running"
            receipt = runtime.predict("navigate", dict(odom, x=odom["x"] + 0.20))
            assert receipt["feasible"], receipt["issues"]
            with pytest.raises(RuntimeError, match="Policy motion"):
                runtime.run(receipt["id"])
            stop = runtime.policy_stop(job["job_id"])
            assert stop["state"] == "stopped" and stop["executed_steps"] == 0
            nav = runtime.run(receipt["id"])
            finish.set()
            assert returned.wait(5)
            assert runtime.wait(nav["id"], 20)["state"] == "succeeded"
            assert runtime.policy_wait(job["job_id"], 0) == stop
            assert host.sim._pandaomron_drive.gripper.tolist() == [0.0, 0.0]
        finally:
            finish.set()
            if api:
                api.stop()
            if runtime:
                runtime.stop()
            host.stop()
            server.shutdown()
            thread.join(3)
