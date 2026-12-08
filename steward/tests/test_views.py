"""Console views: each renders on its own thread, and views stay in step through the frame clock."""

from __future__ import annotations

import mujoco

import json
import threading
import time

import pytest

from steward.assets.generators import steward_bot
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.ego.server import ego_api
from steward.net import call, fetch
from steward.viewloop import FrameClock, ViewLoop, ViewSettings
from steward.world.server import StewardHost

CAMERA = {"lookat": [0.0, 0.0, 0.5], "distance": 8.0, "azimuth": 90.0, "elevation": -50.0}


def test_console_pages_keep_separate_world_and_ego_cameras(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path).start()
    robot = "w:robot-1"
    runtime = EgoRuntime(RobotLink(host.robot_servers[robot].url), steward_bot().to_dict())
    api = ego_api(runtime).start()
    runtime.view.start()
    views = {"": 60.0, "&session=" + "a" * 32: 90.0, "&session=" + "b" * 32: 155.0}
    try:
        for session, azimuth in views.items():
            settings = {"camera": {**CAMERA, "azimuth": azimuth}, "fps": 5, "width": 160, "height": 120}
            call("POST", f"{host.wca.url}/console/view?{session}", settings)
        # The Ego API has just appeared and needs the matching configuration on first frame request.
        host.attach_ego_api(robot, api.url, view_only=True)
        pending = {(kind, session) for kind in ("world", "ego") for session in views}
        deadline = time.monotonic() + 8
        while pending and time.monotonic() < deadline:
            for kind, session in list(pending):
                status, _, headers = fetch(f"{host.wca.url}/console/frame?view={kind}{session}")
                if status == 200:
                    assert json.loads(headers["X-Frame-Camera"])["azimuth"] == views[session]
                    pending.remove((kind, session))
            time.sleep(0.05)
        assert not pending
    finally:
        runtime.stop()
        api.stop()
        host.stop()


def test_frame_ticks_lie_on_the_shared_wall_clock():
    clock = FrameClock(now=lambda: 100.04)
    assert clock.next_tick(10) == (1001, pytest.approx(100.1))
    assert clock.next_tick(10, after=1002) == (1003, pytest.approx(100.3)), "a tick just ahead is skipped past"
    assert clock.next_tick(10, after=1005)[0] == 1001, "a far tick (another rate, a restart) is ignored"
    assert clock.next_tick(4)[0] == 401


@pytest.mark.parametrize("body", [
    {"camera": CAMERA, "fps": 0, "width": 320, "height": 240},
    {"camera": CAMERA, "fps": 60, "width": 320, "height": 240},
    {"camera": {**CAMERA, "distance": -1}, "fps": 10, "width": 320, "height": 240},
    {"camera": {**CAMERA, "lookat": [0, 0]}, "fps": 10, "width": 320, "height": 240},
    {"camera": CAMERA, "fps": 10, "width": 10, "height": 240},
    {"fps": 10, "width": 320, "height": 240},
])
def test_invalid_view_settings_are_rejected(body):
    with pytest.raises(ValueError):
        ViewSettings.parse(body)


def test_a_view_renders_on_its_own_thread_only_while_viewed_and_releases_there():
    threads: list[str] = []

    def render(settings: ViewSettings):
        threads.append(threading.current_thread().name)
        return b"img", "image/jpeg", {}

    loop = ViewLoop("probe", render, close=lambda: threads.append("close:" + threading.current_thread().name),
                    idle_s=0.5).start()
    try:
        loop.configure(ViewSettings(CAMERA, 20, 64, 64))
        time.sleep(0.3)
        assert threads == [], "nobody fetched a frame yet"
        deadline = time.monotonic() + 2.0
        while loop.latest() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        first = loop.latest()
        assert first is not None and first.index == round(first.stamp * 20)
        time.sleep(0.3)
        assert loop.latest(after=first.index).index > first.index
        time.sleep(1.0)
        rendered = len(threads)
        time.sleep(0.4)
        assert len(threads) == rendered, "rendering stops once nobody views"
    finally:
        loop.stop()
    assert set(threads) == {"view-probe", "close:view-probe"}


def test_views_in_step_through_the_clock_alone_render_the_same_frames():
    frames: dict[str, list[int]] = {"a": [], "b": []}

    def make(name: str):
        def render(settings: ViewSettings):
            time.sleep(0.01 if name == "a" else 0.03)  # different render costs, same ticks
            return b"img", "image/jpeg", {}
        return render

    loops = {name: ViewLoop(name, make(name)).start() for name in frames}
    try:
        for loop in loops.values():
            loop.configure(ViewSettings(CAMERA, 10, 64, 64))
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            for name, loop in loops.items():
                frame = loop.latest()
                if frame is not None and (not frames[name] or frames[name][-1] != frame.index):
                    frames[name].append(frame.index)
            time.sleep(0.02)
    finally:
        for loop in loops.values():
            loop.stop()
    shared = set(frames["a"]) & set(frames["b"])
    assert len(shared) >= 0.7 * max(len(frames["a"]), len(frames["b"])) >= 10, frames
    assert all(loop.status()["fps"] == pytest.approx(10, abs=1.5) for loop in loops.values())


def test_the_host_renders_the_world_off_the_main_thread_and_relays_the_robot_rendered_ego_view(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path).start()
    runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    api = ego_api(runtime).start()
    runtime.view.start()  # only the view: perception would need the host's main thread for sensor frames
    try:
        host.attach_ego_api("w:robot-1", api.url, view_only=True)
        wca = host.wca.url
        state = call("POST", f"{wca}/console/view", {"camera": CAMERA, "fps": 5, "width": 160, "height": 120})
        assert state["world"]["settings"]["fps"] == 5 and state["ego"]["w:robot-1"]["settings"]["fps"] == 5
        got: dict[str, list[tuple[int, bytes]]] = {"world": [], "ego": []}
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline and min(len(v) for v in got.values()) < 4:
            for view in got:
                after = f"&after={got[view][-1][0]}" if got[view] else ""
                status, image, headers = fetch(f"{wca}/console/frame?view={view}{after}")
                if status == 200:
                    got[view].append((int(headers["X-Frame-Index"]), image[:2]))
                    assert json.loads(headers["X-Frame-Camera"])["azimuth"] == 90.0
            time.sleep(0.05)
        assert all(len(v) >= 4 for v in got.values()), "frames arrive with nobody pumping the main thread"
        assert all(head == b"\xff\xd8" for v in got.values() for _, head in v)
        world, ego = {i for i, _ in got["world"]}, {i for i, _ in got["ego"]}
        assert len(world & ego) >= 2, f"both views render the same ticks: {sorted(world)} / {sorted(ego)}"
    finally:
        runtime.view.stop()
        api.stop()
        host.stop()


def test_the_ego_view_draws_tracks_in_box_slots_and_recompiles_only_to_grow(kitchen_scene):
    import copy

    from steward.ego.estimator import EgoEstimator
    from steward.ego.view import SLOT_MIN, EgoViewRenderer
    from steward.world.sim import WorldSim

    sim = WorldSim(kitchen_scene, seed=1)
    est = EgoEstimator(robot_model=steward_bot().to_dict())
    est.update(sim.sensors("w:robot-1"))
    ego = est.to_scene().to_dict()
    settings = ViewSettings(CAMERA, 10, 160, 120)
    view = EgoViewRenderer()
    try:
        assert view.render(ego, settings).startswith(b"\xff\xd8")
        compiled = view._compiled
        fewer = copy.deepcopy(ego)
        fewer["entities"] = [e for e in fewer["entities"] if e["role"] == "robot"]
        view.render(fewer, settings)
        view.render(ego, settings)
        assert view._compiled is compiled, "tracks coming and going reuse the compiled model"
        track = next(e for e in ego["entities"] if e["role"] != "robot" and e["role"] != "environment")
        styled = copy.deepcopy(fewer)
        for category, size in (
            ("floor_1_backing_room", [6, 5, 0.1]),
            ("counter_1_left_group", [3, 0.7, 0.9]),
            ("cab_1_main_group", [0.6, 0.5, 0.5]),
            ("box_right_group", [1, 1, 2.2]),
            ("coffee_machine_left_group", [0.32, 0.53, 0.34]),
            ("toaster_main_group", [0.34, 0.46, 0.18]),
            ("box", [0.2, 0.2, 0.2]),
            ("cup", [0.08, 0.08, 0.1]),
        ):
            entity = copy.deepcopy(track)
            entity["id"] = "e:" + category
            entity["category"]["value"] = category
            entity["existence"] = 1
            entity["body"]["links"][0]["geometry"]["collision"][0]["size"] = size
            styled["entities"].append(entity)
        view.render(styled, settings)
        scene = compiled.renderers[(160, 120)].scene
        assert sum(g.type == mujoco.mjtGeom.mjGEOM_LINEBOX for g in scene.geoms[:scene.ngeom]) == 5
        assert sum(compiled.model.geom_group[gid] == 0 for _, gid in compiled.slots) == 2
        many = copy.deepcopy(ego)
        many["entities"] += [{**copy.deepcopy(track), "id": f"e:copy-{k}"} for k in range(SLOT_MIN)]
        view.render(many, settings)
        assert view._compiled is not compiled and len(view._compiled.slots) == 2 * SLOT_MIN
    finally:
        view.close()
        sim.stop()


def test_ego_plan_reports_only_running_skill_targets(kitchen_root, tmp_path, monkeypatch):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path).start()
    runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    api = ego_api(runtime).start()
    release = threading.Event()
    finished = threading.Event()

    def run_without_motion(job, skill, _receipt):
        release.wait(timeout=4)
        job.state = "succeeded" if skill == "pick" else "stopped"
        finished.set()

    monkeypatch.setattr(runtime.executor, "_run", run_without_motion)
    try:
        plan = lambda: call("GET", f"{api.url}/ego/plan")
        assert plan()["skill"] is None
        for name, receipt, targets in (
            ("pick", {"id": "pick-receipt", "params": {"target": "e:cup"},
                      "plan": {"support": "e:table"}}, ["e:cup"]),
            ("place", {"id": "place-receipt", "params": {"on": "e:counter"},
                       "plan": {"object": "e:cup", "support": "e:counter"}},
             ["e:cup", "e:counter"]),
        ):
            release.clear()
            finished.clear()
            runtime.executor.start(name, receipt)
            assert plan()["skill"]["targetIds"] == targets
            release.set()
            assert finished.wait(timeout=2)
            assert plan()["skill"] is None
    finally:
        release.set()
        api.stop()
        host.stop()


def test_an_unconfigured_robot_view_is_waited_for_not_reported(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path).start()
    runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    api = ego_api(runtime).start()
    runtime.view.start()
    try:
        host.attach_ego_api("w:robot-1", api.url, view_only=True)
        status, _, _ = fetch(f"{host.wca.url}/console/frame?view=ego")
        assert status == 204, "no camera yet anywhere: nothing to show, nothing wrong"
    finally:
        runtime.view.stop()
        api.stop()
        host.stop()


def test_a_viewer_holding_a_higher_tick_from_another_rate_still_gets_new_frames():
    loop = ViewLoop("probe", lambda settings: (b"img", "image/jpeg", {}), idle_s=5.0).start()
    try:
        loop.configure(ViewSettings(CAMERA, 3, 64, 64))
        deadline = time.monotonic() + 3.0
        frame = None
        while frame is None and time.monotonic() < deadline:
            frame = loop.latest()
            time.sleep(0.05)
        stale_tick_at_10_fps = round(time.time() * 10)
        assert frame is not None and frame.index < stale_tick_at_10_fps
        assert loop.latest(after=stale_tick_at_10_fps) is frame, "the frame is new to this viewer"
        assert loop.latest(after=frame.index) is None
    finally:
        loop.stop()


def test_a_tick_counted_at_another_rate_does_not_push_the_next_frame_into_the_future():
    clock = FrameClock(now=lambda: 1000.0)
    index, stamp = clock.next_tick(3, after=10_000 * 10)  # last frame counted at 10 fps
    assert stamp == pytest.approx(1000.0 + 1 / 3, abs=1e-6) and index == 3001


def test_a_view_survives_its_rate_changing_back_and_forth():
    loop = ViewLoop("probe", lambda settings: (b"img", "image/jpeg", {}), idle_s=5.0).start()
    try:
        for fps in (10, 3, 10, 3):
            loop.configure(ViewSettings(CAMERA, fps, 64, 64))
            loop.latest()
            time.sleep(0.4)
        first = loop.latest()
        time.sleep(0.8)
        assert loop._thread.is_alive() and loop.latest(after=first.index) is not None
    finally:
        loop.stop()
