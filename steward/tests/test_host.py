"""Steward host behaviour that depends on the main-thread OpenGL rule."""

from __future__ import annotations

import sys
import threading
import time

import mujoco
import numpy as np
import pytest

from steward.net import HttpError, call, fetch
from steward.phases import PHASES
from steward.world.server import StewardHost
from steward.world.sim import HIDDEN_GROUP


def _pump_while(host: StewardHost, work) -> dict:
    result: dict = {}

    def run() -> None:
        try:
            result["value"] = work()
        except Exception as exc:  # noqa: BLE001 - captured for the assertion
            result["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    while thread.is_alive():
        host.pump(0.05)
    return result


def test_episode_load_and_reset_over_wca_run_on_main_thread(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path).start()
    try:
        wca = host.wca.url
        png = _pump_while(host, lambda: call("GET", f"{wca}/wca/render?camera=overview&width=160&height=120"))
        assert png["value"].startswith(b"\x89PNG")
        jpeg = _pump_while(host, lambda: call("GET", f"{wca}/wca/render?camera=overview&width=160&height=120&format=jpeg"))
        assert jpeg["value"].startswith(b"\xff\xd8")
        bad = _pump_while(host, lambda: call("GET", f"{wca}/wca/render?camera=overview&format=gif"))
        assert bad["error"].status == 400
        loaded = _pump_while(host, lambda: call("POST", f"{wca}/wca/episode",
                                                {"action": "load", "scenario": "phase0-kitchen"}))
        assert loaded["value"]["scenario"] == "phase0-kitchen"
        reset = _pump_while(host, lambda: call("POST", f"{wca}/wca/episode", {"action": "reset"}))
        assert reset["value"] == {"reset": True}
        assert call("GET", f"{wca}/wca/status")["t"] < 5.0
    finally:
        host.stop()


@pytest.mark.parametrize("level", PHASES)
def test_phase_switch_updates_the_robot_sensor_interface(kitchen_root, tmp_path, level):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path,
                       misnames={"cup": "picture"}).start()
    try:
        result = call("POST", f"{host.wca.url}/wca/phase", {"level": level})
        assert result["level"] == level
        assert {phase["level"] for phase in result["levels"]} == set(PHASES)
        robot = host.robot_servers["w:robot-1"].url
        frame = call("GET", f"{robot}/sensors")
        assert (frame.get("imaging"), frame.get("masks"), "detections" in frame) == {
            "phase0": (None, None, True),
            "phase0-misnamed": (None, None, True),
            "phase1": ("rgbd", True, False),
            "phase1-sam": ("rgbd", False, False),
        }[level]
    finally:
        host.stop()


def test_console_appearance_applies_on_load_and_survives_reset(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", appearance="textured", run_dir=tmp_path).start()
    try:
        wca = host.wca.url
        initial = host.sim.episode
        before_load = []
        host.before_episode_load = before_load.append
        state = call("GET", f"{wca}/console/state")
        assert state["appearance"] == "textured"
        assert "rabTimingIssue" not in state["robots"]["w:robot-1"]
        assert host.sim.build.shadows

        load = {"action": "load", "scenario": "phase0-kitchen"}
        for invalid in ("invalid", None, []):
            with pytest.raises(HttpError) as rejected:
                call("POST", f"{wca}/wca/episode", {**load, "appearance": invalid})
            assert rejected.value.status == 400
        assert not before_load and host.sim.episode == initial
        assert call("GET", f"{wca}/console/state")["appearance"] == "textured"

        for request in ({**load, "appearance": "flat"}, {"action": "reset"}, load):
            response = _pump_while(host, lambda: call("POST", f"{wca}/wca/episode", request))
            assert "value" in response, response
            assert call("GET", f"{wca}/console/state")["appearance"] == "flat"
            assert not host.sim.build.shadows
        assert host.sim.episode != initial
    finally:
        host.stop()


def test_studio_stream_follows_world_motion_reset_and_scene_load(kitchen_root, tmp_path):
    pytest.importorskip("mujoco_studio_wasm")
    websocket = pytest.importorskip("websockets.sync.client")
    from mujoco.studio.web import state_payload

    host = StewardHost(kitchen_root, scenario="phase0-kitchen", freeze_idle=True).start()
    try:
        wca = host.wca.url
        camera = {"lookat": [0, 0, 0.5], "distance": 8.1, "azimuth": 90, "elevation": -50}
        host.set_view({"camera": camera, "fps": 5, "width": 160, "height": 120})
        studio_url = _pump_while(host, lambda: call("POST", f"{wca}/console/studio", {}))["value"]["url"]
        robot_url = host.robot_servers["w:robot-1"].url
        with pytest.raises(HttpError) as rejected:
            call("POST", f"{robot_url}/console/studio", {})
        assert rejected.value.status == 404

        def receive_current_state():
            sim = host.sim
            with sim.lock:
                signature = mujoco.mjtState.mjSTATE_INTEGRATION
                state = np.empty(mujoco.mj_stateSize(sim.model, signature))
                mujoco.mj_getState(sim.model, sim.data, state, signature)
                expected = state.tobytes()

            def receive():
                with websocket.connect(studio_url.replace("http:", "ws:") + "state", open_timeout=3) as stream:
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        packet = stream.recv(timeout=max(0, deadline - time.monotonic()))
                        if isinstance(packet, bytes):
                            if expected in packet:
                                return True
                            stream.send("state_ack")
                return False

            assert _pump_while(host, receive) == {"value": True}

        receive_current_state()
        original_model = fetch(studio_url + "model")[1]
        sim = host.sim
        near_walls = sim.cutaway_walls(camera)
        assert near_walls
        binary, _ = state_payload.parse_model_bundle(original_model)
        model_path = tmp_path / "studio.mjb"
        model_path.write_bytes(binary)
        studio_model = mujoco.MjModel.from_binary_path(str(model_path))
        expected_groups = sim.model.geom_group.copy()
        assert all(expected_groups[gid] != HIDDEN_GROUP for gid in near_walls)
        expected_groups[near_walls] = HIDDEN_GROUP
        np.testing.assert_array_equal(studio_model.geom_group, expected_groups)
        initial = sim.data.qpos.copy()
        assert call("POST", f"{robot_url}/command", {"wrist_yaw": 0.35})["ok"]
        sim.step_seconds(0.4)
        assert np.max(np.abs(sim.data.qpos - initial)) > 0.05
        receive_current_state()

        assert _pump_while(host, lambda: call("POST", f"{wca}/wca/episode",
                                            {"action": "reset"})) == {"value": {"reset": True}}
        assert sim.time == 0
        receive_current_state()

        loaded = _pump_while(host, lambda: call("POST", f"{wca}/wca/episode",
                                               {"action": "load", "scenario": "phase0-chores"}))
        assert loaded["value"]["scenario"] == "phase0-chores"
        receive_current_state()
        assert fetch(studio_url + "model")[1] != original_model
    finally:
        host.stop()


def test_world_studio_shows_only_the_selected_entitys_collision_boxes(kitchen_root, monkeypatch):
    pytest.importorskip("mujoco_studio_wasm")
    from mujoco.studio.web import state_payload

    frames = []
    serialize = state_payload.serialize_state_payload

    def capture(*args):
        frames.append((args[0], [(int(g.type), list(g.size), list(g.pos)) for g in args[-2]]))
        return serialize(*args)

    monkeypatch.setattr(state_payload, "serialize_state_payload", capture)
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", freeze_idle=True).start()
    try:
        start = f"{host.wca.url}/console/studio"
        selection = f"{start}/collision-boxes"

        def post(url, arguments):
            return _pump_while(host, lambda: call("POST", url, arguments))

        sim = host.sim
        entities = [(ent.id, sim.entity_collision_boxes(ent.id)) for ent in sim.template.entities]
        targets = [(entity, ids) for entity, ids in entities if ids][:2]
        assert len(targets) == 2
        # RoboCasa puts real contact boxes in the group hidden by the normal renderer.
        sim.model.geom_group[targets[0][1]] = 4

        world = post(start, {})["value"]
        model_crc, geometries = frames[-1]
        assert world["collisionBoxEntity"] is None
        assert not geometries
        assert post(selection, {"entity": True})["error"].status == 400
        assert post(selection, {"entity": "w:missing"})["error"].status == 404

        for entity, ids in targets:
            assert post(selection, {"entity": entity})["value"] == {
                "collisionBoxEntity": entity, "count": len(ids),
            }
            crc, geometries = frames[-1]
            assert crc == model_crc
            assert len(geometries) == len(ids)
            for geom, geom_id in zip(geometries, ids, strict=True):
                assert geom[0] == int(mujoco.mjtGeom.mjGEOM_LINEBOX)
                np.testing.assert_allclose(geom[1:], [sim.model.geom_size[geom_id], sim.data.geom_xpos[geom_id]])

        camera = post(f"{host.wca.url}/console/camera/studio", {
            "robot": "w:robot-1", "sensor": "head_camera",
        })
        assert "value" in camera
        assert frames[-1][1] == []

        no_boxes = next(entity for entity, ids in entities if not ids)
        assert post(selection, {"entity": no_boxes})["value"]["count"] == 0
        assert post(start, {})["value"]["collisionBoxEntity"] == no_boxes
        assert frames[-1] == (model_crc, [])
        assert post(selection, {"entity": None})["value"] == {"collisionBoxEntity": None, "count": 0}
        assert post(start, {})["value"] == world
        assert frames[-1] == (model_crc, [])
    finally:
        host.stop()


def test_missing_studio_keeps_the_console_available(kitchen_root, monkeypatch):
    monkeypatch.setitem(sys.modules, "mujoco_studio_wasm", None)
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", freeze_idle=True).start()
    try:
        result = _pump_while(host, lambda: call("POST", f"{host.wca.url}/console/studio", {}))
        assert result["error"].status == 503
        assert "MuJoCo 4.0.1" in str(result["error"])
        assert fetch(f"{host.wca.url}/console")[0] == 200
    finally:
        host.stop()


def test_robot_camera_studio_selects_a_fixed_camera_independent_of_world(kitchen_root, monkeypatch):
    pytest.importorskip("mujoco_studio_wasm")
    from mujoco.studio.web import state_payload

    frames = []
    serialize = state_payload.serialize_state_payload

    def capture(*args):
        camera, viewer_input = args[3], args[-1]
        frames.append((int(camera.type), camera.fixedcamid, viewer_input.camera_generation))
        return serialize(*args)

    monkeypatch.setattr(state_payload, "serialize_state_payload", capture)
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", freeze_idle=True).start()
    try:
        wca = host.wca.url
        robot = "w:robot-1"
        route = f"{wca}/console/camera/studio"
        world = _pump_while(host, lambda: call("POST", f"{wca}/console/studio", {}))["value"]
        world_frame = frames[-1]
        assert world_frame[0] == mujoco.mjtCamera.mjCAMERA_FREE

        def select(sensor):
            return _pump_while(host, lambda: call("POST", route, {"robot": robot, "sensor": sensor}))

        head = select("head_camera")["value"]
        first = frames[-1]
        assert head["url"] != world["url"] and head["aspect"] == 4 / 3
        assert first[:2] == (mujoco.mjtCamera.mjCAMERA_FIXED, host.sim.model.camera(
            host.sim.robot_camera_name(robot, "head_camera")).id)
        assert select("wide_camera")["value"]["url"] == head["url"]
        second = frames[-1]
        assert second[:2] == (mujoco.mjtCamera.mjCAMERA_FIXED, host.sim.model.camera(
            host.sim.robot_camera_name(robot, "wide_camera")).id)
        assert second[2] > first[2]
        assert select("missing_camera")["error"].status == 404
        assert _pump_while(host, lambda: call("POST", f"{wca}/console/studio", {}))["value"] == world
        assert frames[-1] == world_frame
        assert _pump_while(host, lambda: call("POST", f"{wca}/wca/episode",
                                            {"action": "reset"})) == {"value": {"reset": True}}
        assert select("wide_camera")["value"] == head
        assert frames[-1][:2] == second[:2] and frames[-1][2] > second[2]
        with pytest.raises(HttpError) as rejected:
            call("POST", f"{host.robot_servers[robot].url}/console/camera/studio",
                 {"robot": robot, "sensor": "head_camera"})
        assert rejected.value.status == 404
    finally:
        host.stop()


def test_rejected_misnamed_phase_preserves_the_sensors_and_the_next_episode(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-chores", phase="phase1", run_dir=tmp_path).start()
    try:
        wca = host.wca.url
        robot = host.robot_servers["w:robot-1"].url
        with pytest.raises(HttpError, match="no misnames configured") as rejected:
            call("POST", f"{wca}/wca/phase", {"level": "phase0-misnamed"})
        assert rejected.value.status == 400
        assert call("GET", f"{wca}/wca/phase")["level"] == "phase1"
        sensors = call("GET", f"{robot}/sensors")
        assert sensors["imaging"] == "rgbd" and sensors["masks"]

        loaded = _pump_while(host, lambda: call("POST", f"{wca}/wca/episode",
                                                {"action": "load", "scenario": "phase0-shuttle"}))
        assert loaded["value"]["scenario"] == "phase0-shuttle"
        assert call("GET", f"{wca}/wca/phase")["level"] == "phase1"
        sensors = call("GET", f"{robot}/sensors")
        assert sensors["imaging"] == "rgbd" and sensors["masks"]
    finally:
        host.stop()


def test_ego_runtime_forgets_ego_state_when_the_episode_restarts(kitchen_root, tmp_path):
    from steward.assets.generators import steward_bot
    from steward.ego.runtime import EgoRuntime, RobotLink

    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path)
    runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    host.sim.step_seconds(1.0)
    runtime._poll_once()
    assert runtime.estimator.tracks
    old = runtime.estimator
    host.sim.reset()
    runtime._poll_once()
    assert runtime.estimator is not old
    assert runtime.estimator.version == 1
    host.stop()


def test_ego_runtime_forgets_ego_state_on_a_reset_before_the_clock_moved(kitchen_root, tmp_path):
    """With the world frozen while idle, a reset can land at the time the episode started; the new
    episode number still makes the robot forget all it believed, ids and roles included."""
    from steward.assets.generators import steward_bot
    from steward.ego.runtime import EgoRuntime, RobotLink

    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path)
    runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    runtime._poll_once()
    old = runtime.estimator
    assert old.tracks and old.stamp == 0.0
    runtime._roles[next(iter(old.tracks))] = "table"
    host.sim.reset()
    runtime._poll_once()
    assert runtime.estimator is not old and runtime.estimator.version == 1
    assert not runtime._roles
    host.stop()
