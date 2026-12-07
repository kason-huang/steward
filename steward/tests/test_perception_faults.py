"""Gross perception faults: concave corners must not become solid boxes, and the world watches for
phantoms and a robot standing inside an object."""

from __future__ import annotations

import numpy as np
import pytest

from steward.assets.generators import steward_bot
from steward.authoring.imported_kitchens import pandaomron_robot
from steward.ego.estimator import EgoEstimator, Track
from steward.ego.perception import Segment
from steward.math3d import matrix_from_quat, quat_from_yaw
from steward.observer.observer import ANOMALY_REPEATS, Observer, _anomalies
from steward.world.server import StewardHost


def _wall_points(rng, xs, ys):
    n = 1500
    return np.c_[rng.uniform(*xs, n), rng.uniform(*ys, n), rng.uniform(0.05, 1.1, n)]


def test_the_second_wall_of_a_corner_is_not_fused_into_the_same_track():
    rng = np.random.default_rng(0)
    est = EgoEstimator(robot_model=steward_bot().to_dict())
    first = _wall_points(rng, (-3.0, -1.4), (-2.51, -2.49))
    track = Track(id="e:1", category_counts={"unknown": 5.0}, pos=np.array([-2.2, -2.5, 0.6]), var=np.full(3, 1e-4),
                  yaw=0.0, yaw_var=1e-3, size=np.array([1.6, 0.05, 1.1]), observations=6, first_seen=0.0, last_seen=0.0,
                  existence=1.0)
    track.voxels = np.unique(np.floor(first / 0.01).astype(np.int32), axis=0)
    est.tracks[track.id] = track
    other = _wall_points(rng, (-3.01, -2.99), (-2.5, -1.2))
    seg = Segment(points=other, color=np.array([0.9, 0.9, 0.9]), pixels=4000, invalid_frac=0.0, border=False, range=2.0)
    m = {"seg": seg, "centre": np.array([-3.0, -1.85, 0.6]), "size": np.array([1.3, 0.02, 1.1]), "yaw": 1.57,
         "probs": {"unknown": 1.0}, "footprint": 1.3}
    est._fuse_cloud(track, m, np.array([0.0, 0.0, 1.4]))
    assert max(track.size[:2]) < 1.8 and min(track.size[:2]) < 0.2, "the corner is not filled in as a cube"


def _ent(eid, cat, centre, size, role="object"):
    return {"id": eid, "role": role, "category": {"value": cat},
            "pose": {"value": {"p": centre, "q": [1, 0, 0, 0]}},
            "body": {"links": [{"geometry": {"collision": [{"size": size}]}}]}}


GT = [{"id": "w:room/wall_west", "category": "wall", "center": [-3.05, 0.0, 1.3], "size": [0.1, 5.0, 2.6], "env": True},
      {"id": "w:room/wall_south", "category": "wall", "center": [0.0, -2.55, 1.3], "size": [6.2, 0.1, 2.6], "env": True},
      {"id": "w:chair-1", "category": "chair", "center": [-2.6, -1.4, 0.45], "size": [0.46, 0.46, 0.9], "env": False}]


def test_a_phantom_corner_box_and_a_robot_inside_it_are_explained():
    corner = _ent("e:398", "unknown", [-2.11, -1.83, 0.74], [1.9, 1.48, 1.48])
    found = {a["kind"]: a for a in _anomalies([corner], set(), GT, {"p": [-1.5, -1.24, 0.0]})}
    assert set(found) == {"phantom", "robot-inside"}
    assert "凹进去的墙角被当成了凸出的立方体" in found["phantom"]["analysis"]
    assert "chair-1" in found["phantom"]["analysis"]
    assert "水平投影重叠" in found["robot-inside"]["message"]
    table = _ent("e:6", "table", [0.6, -0.9, 0.38], [1.2, 0.8, 0.76])
    assert _anomalies([table], {"e:6"}, GT, {"p": [-1.5, -1.24, 0.0]}) == [], "a matched object far from the robot is fine"


def test_a_fault_is_reported_once_after_it_persists():
    reports = []
    observer = Observer(lambda: None, on_anomaly=lambda robot, a: reports.append((robot, a["key"])))
    fault = [{"key": "phantom:e:398", "kind": "phantom", "entity": "e:398", "message": "m", "analysis": "a"}]
    for _ in range(ANOMALY_REPEATS - 1):
        observer._watch("w:robot-1", fault)
    assert reports == []
    observer._watch("w:robot-1", fault)
    observer._watch("w:robot-1", fault)
    assert reports == [("w:robot-1", "phantom:e:398")]


def test_a_perception_fault_pauses_the_world_until_acknowledged(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path, pause_on_perception_fault=True)
    try:
        host._perception_fault("w:robot-1", {"kind": "phantom", "entity": "e:398", "message": "幽灵物体", "analysis": "墙角"})
        assert host.sim.paused and [a["message"] for a in host.active_perception_alerts()] == ["幽灵物体"]
        printed = [m["text"] for m in host.chat.state()["messages"] if m["role"] == "error"]
        assert printed and "世界侧感知监测：幽灵物体" in printed[-1], "the operator reads the fault in the chat"
        host.acknowledge_alerts()
        assert not host.sim.paused and host.active_perception_alerts() == []
    finally:
        host.stop()


def test_a_large_object_the_robot_has_not_seen_since_it_was_moved_is_stale_memory_not_a_fault():
    old_table = _ent("e:106", "table", [-1.4, 0.72, 0.37], [1.18, 0.8, 0.74])
    old_table["pose"]["t"] = 40.0
    assert _anomalies([old_table], set(), GT, {"p": [0.6, -2.0, 0.0]}, stamp=50.0) == []
    old_table["pose"]["t"] = 48.0
    assert [a["kind"] for a in _anomalies([old_table], set(), GT, {"p": [0.6, -2.0, 0.0]}, stamp=50.0)] == ["phantom"]


def test_imported_dishwasher_uses_visible_countertop_and_live_odometry(tmp_path):
    host = StewardHost(tmp_path, scenario="robocasa365-load-dishwasher", freeze_idle=True)
    try:
        sim = host.sim
        robot = "w:robot-1"
        dishwasher = sim.template.entity("w:dishwasher_1_left_group_1_main")
        parts = {part: links for part, links, _ in sim.perception_parts(dishwasher)}
        prefix = "dishwasher_1_left_group_1"
        assert parts[dishwasher.id] == [f"{prefix}_main"]
        assert parts[f"{dishwasher.id}/{prefix}_door"] == [f"{prefix}_door", f"{prefix}_Handle001"]
        assert parts[f"{dishwasher.id}/{prefix}_rack0"] == [f"{prefix}_rack0"]
        assert parts[f"{dishwasher.id}/{prefix}_rack1"] == [f"{prefix}_rack1"]
        mask_part, _ = sim._geom_parts(robot)
        def first_geom(suffix):
            return sim.model.body_geomadr[sim.model.body(f"{prefix}_{suffix}").id]

        assert len({mask_part[first_geom(suffix)] for suffix in ("main", "door", "rack0", "rack1")}) == 4
        assert mask_part[first_geom("door")] == mask_part[first_geom("Handle001")]
        gt, _ = host.observer._ground_truth(robot)
        counter = next(entity for entity in gt if entity["id"] == "w:counter_1_left_group_1_main")
        assert counter["center"][2] == pytest.approx(0.91, abs=0.08)
        observed = _ent("e:1", "counter", [1.84, -3.43, 0.455], [1.56, 0.64, 0.91])
        observed["pose"]["value"]["q"] = quat_from_yaw(np.pi / 2)
        assert _anomalies([observed], set(), gt, None) == []
        observed["pose"]["value"]["p"][2] += 0.5
        assert [a["kind"] for a in _anomalies([observed], set(), gt, None)] == ["phantom"]

        before = sim.odometry(robot)
        owner = sim.pandaomron_control(robot, sim.episode, None, release=False)["owner"]
        frame = [0.] * 12
        frame[7], frame[9], frame[11] = 0.35, 0.25, 1.0
        for _ in range(12):
            sim.pandaomron_frame(robot, frame, sim.episode, sim.step_count, owner)
        sensors = sim.sensors(robot)
        after = sensors["odometry"]
        assert abs(after["yaw"] - before["yaw"]) > 0.05
        assert abs(after["x"] - before["x"]) > 0.02
        _, world_pose = host.observer._ground_truth(robot)
        np.testing.assert_allclose(world_pose["p"], [after["x"], after["y"], after["z"]])
        np.testing.assert_allclose(matrix_from_quat(world_pose["q"]), matrix_from_quat(after["q"]))
        estimator = EgoEstimator(pandaomron_robot())
        estimator.update_body(sensors)
        for camera in sim.robot_cameras(robot):
            reconstructed = estimator.camera_pose(camera=camera["id"])
            measured, _ = sim.camera_pose(robot, camera["id"])
            np.testing.assert_allclose(reconstructed["p"], measured["p"], atol=0.001)
            np.testing.assert_allclose(matrix_from_quat(reconstructed["q"]),
                                       matrix_from_quat(measured["q"]), atol=0.001)
    finally:
        host.stop()
