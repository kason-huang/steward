"""Opt-in runtime coverage of Steward's Isaac Sim inventory backend."""

import io
import json
import math
import os
from collections import Counter
from hashlib import sha256
from threading import Lock
from types import SimpleNamespace
from urllib.request import urlopen

import numpy as np
import pytest
from PIL import Image

from steward.inventory import ROBOT_ID
from steward.inventory.picking import BASKET
from steward.inventory.isaac_process import SCENE, _gpu_memory_exhausted
from steward.inventory.isaac_world import IsaacInventoryWorld
from steward.net import call
from steward.scene.validate import validate_world
from steward.world.console import _box, _world_snapshot
from steward.world.server import StewardHost


def test_inventory_usd_has_the_reference_root_layer():
    assert sha256(SCENE.with_name("scene_inventory.usda").read_bytes()).hexdigest() == "0f98597aeaef6b0fedef6928cb9fe0cbe7db99dd0033b78397e6e31508034235"


def test_gpu_memory_diagnosis_excludes_previous_workers(tmp_path):
    log = tmp_path / "isaac-sim.log"
    allocation_error = b"[Error] [carb.graphics-vulkan.plugin] Out of GPU memory allocating resource"
    log.write_bytes(allocation_error + b"\n")
    current_worker = log.stat().st_size
    with log.open("ab") as output:
        output.write(b"Simulation App Startup Complete\n")
    assert not _gpu_memory_exhausted(log, current_worker)
    with log.open("ab") as output:
        output.write(allocation_error)
    assert _gpu_memory_exhausted(log, current_worker)


def test_inventory_snapshot_copies_poses_before_computing_boxes():
    sim = object.__new__(IsaacInventoryWorld)
    sim.lock = Lock()
    sim._bounds = {eid: ([0.5, 0, 0], [1, 2, 3]) for eid in ("a", "b")}
    entities = [{"id": eid, "category": "box", "role": "object"} for eid in ("b", "a")]
    sim.template = SimpleNamespace(entities=[SimpleNamespace(id=e["id"]) for e in entities])
    sim.status = lambda: {"entities": entities, "t": 42}
    sim.goal_progress = lambda: None
    copied = []

    def read_pose(eid):
        assert sim.lock.locked()
        copied.append(eid)
        return {"p": [1 if eid == "a" else 2, 0, 0], "q": [1, 0, 0, 0]}

    def compute_box(value, bounds):
        assert not sim.lock.locked()
        assert set(copied) == {"a", "b"}
        return IsaacInventoryWorld._item_obb(value, bounds)

    sim._entity_pose = read_pose
    sim._item_obb = compute_box
    status, goal, boxes = _world_snapshot(sim)
    assert status["t"] == 42 and goal is None
    assert [(box["id"], box["center"]) for box in boxes] == [("b", [2.5, 0, 0]), ("a", [1.5, 0, 0])]


@pytest.mark.skipif(not os.environ.get("STEWARD_ISAAC_PYTHON"), reason="requires an Isaac Sim 5.1 environment")
def test_inventory_uses_physx_and_rtx_through_steward(tmp_path):
    host = StewardHost(tmp_path, scenario="inventory", speed=math.inf, freeze_idle=True,
                       isaac_python=os.environ["STEWARD_ISAAC_PYTHON"], run_dir=tmp_path).start()
    try:
        world = host.wca.url
        robot = host.robot_servers[ROBOT_ID].url
        status = call("GET", world + "/wca/status")
        assert status["simulator"] == "isaac-sim"
        assert len(status["entities"]) == 81  # 67 stock, robot, rack, nine bins, two tables and basket
        snapshot = call("GET", world + "/console/state")
        assert snapshot["holding"] == status["robots"]
        assert snapshot["groundTruth"] == [
            _box(e.id, e.category.value, e.role, host.sim.entity_obb(e.id)) for e in host.sim.template.entities
        ]
        start = call("GET", world + "/wca/scene")
        assert not validate_world(start)
        stock = {entity["id"]: entity["category"]["value"] for entity in start["entities"]}
        assert stock["w:order-basket"] == "box"
        assert stock["w:basket-table"] == stock["w:delivery-table"] == "table"
        middle_right = [category for eid, category in stock.items() if eid.startswith("w:middle_2/")]
        bottom_right = [category for eid, category in stock.items() if eid.startswith("w:bottom_2/")]
        assert len(middle_right) == 7 and all(kind.endswith("-cable-bag") for kind in middle_right)
        assert len(bottom_right) == 10 and all(kind.startswith("carton-") for kind in bottom_right)
        detections = call("GET", robot + "/sensors")["detections"]
        categories = Counter(detection["category"] for detection in detections)
        assert categories["storage-rack"] == 1
        assert categories["storage-bin"] > 0
        assert categories["fiber-cable-bag"] > 0
        assert categories["carton-large-500g"] > 0
        assert "inventory-item" not in categories
        assert all("entity" not in detection for detection in detections)
        proprioception = call("GET", robot + "/sensors/proprioception")
        assert proprioception["joints"]["lift"] == pytest.approx(-0.45, abs=0.002)
        call("POST", robot + "/command", {"base": [0.05, -1.05, math.pi / 2],
                                         "joints": {"lift": -0.4, "L_joint1": 0.12, "R_joint1": -0.12},
                                         "gripper": {"L_link6": "close"}})
        call("POST", robot + "/clock/wait", {"until": 2, "hold": "test"})
        after = call("GET", world + "/wca/scene")
        updated = call("GET", robot + "/sensors/proprioception")
        assert updated["joints"]["lift"] == pytest.approx(-0.4, abs=0.005)
        assert updated["joints"]["L_joint1"] == pytest.approx(0.12, abs=0.02)
        assert updated["joints"]["R_joint1"] == pytest.approx(-0.12, abs=0.02)
        assert updated["grippers"]["L_link6"]["state"] == "closed"
        assert updated["grippers"]["R_link6"]["state"] == "open"
        assert after["entities"][0]["pose"]["value"]["p"][0] == pytest.approx(0.05, abs=0.01)
        initial_xyz = np.array([e["pose"]["value"]["p"] for e in start["entities"][1:]])
        settled_xyz = np.array([e["pose"]["value"]["p"] for e in after["entities"][1:]])
        drift = np.linalg.norm(settled_xyz - initial_xyz, axis=1)
        unguided = np.array([e["id"].startswith("w:bottom_2/Item_0_") for e in start["entities"][1:]])
        assert 0.0001 < drift[~unguided].max() < 0.02
        # Unguided cartons can settle on the sloped floor but must stay within half a slot.
        assert drift[unguided].max() < 0.0575

        with urlopen(world + "/wca/render?width=640&height=480", timeout=30) as response:
            rgb = np.array(Image.open(io.BytesIO(response.read())))
        assert rgb.shape == (480, 640, 3)
        assert rgb.std() > 10
        for camera, shape in (("head_camera", (240, 320)), ("wide_camera", (360, 480))):
            with urlopen(robot + f"/sensors/rgbd?camera={camera}", timeout=30) as response:
                data = io.BytesIO(response.read())
            with np.load(data) as image:
                assert image["rgb"].shape == (*shape, 3)
                assert image["depth"].shape == shape
                assert image["depth"].max() > 0
                assert json.loads(image["header"].item())["stamp"] == 2.0

        evidence = call("GET", robot + "/sensors/cameras", timeout=30)
        assert all(evidence["views"][c]["image"].startswith("data:image/jpeg;") for c in ("head_camera", "wide_camera"))
        call("POST", robot + "/clock/release", {"hold": "test"})
        recording = call("POST", robot + "/sensors/rgb/record/start", {"fps": 2, "max_frames": 2, "request_key": "isaac-test"})
        recording_id = recording["recording_id"]
        call("POST", robot + "/clock/wait", {"seconds": 0.5})
        call("POST", robot + "/sensors/rgb/record/stop", {"recording_id": recording_id})
        result = call("GET", robot + f"/sensors/rgb/record/result?recording_id={recording_id}")
        assert [frame["stamp"] for frame in result["frames"]] == [2.0, 2.5]

        host.sim.reset()
        reset = call("GET", robot + "/sensors/proprioception")
        assert reset["stamp"] == 0
        assert reset["episode"] != proprioception["episode"]
        assert reset["joints"]["lift"] == pytest.approx(-0.45, abs=0.002)

        # Put one stock item between the fingers without requiring a navigation or IK policy.
        sim = host.sim
        item, path = next(iter(sim._item_paths.items()))
        with sim.lock:
            grip = sim.grasp_point(ROBOT_ID, "L_link6")["p"]
            center, _ = sim._bounds[item]
            p = np.subtract(grip, center).tolist()
            sim._sync(sim.engine.call("step", 1, {}, {path: {"p": p, "q": [1, 0, 0, 0]}}))
        call("POST", robot + "/command", {"gripper": {"L_link6": "close"}})
        assert call("GET", robot + "/sensors/proprioception")["grippers"]["L_link6"]["holding"]
        call("POST", robot + "/command", {"joints": {"lift": -0.4}})
        call("POST", robot + "/clock/wait", {"until": 0.5, "hold": "grasp"})
        held_z = sim._entity_pose(item)["p"][2]
        assert held_z > p[2] + 0.03
        call("POST", robot + "/command", {"gripper": {"L_link6": "open"}})
        call("POST", robot + "/clock/wait", {"until": 1, "hold": "grasp"})
        assert not call("GET", robot + "/sensors/proprioception")["grippers"]["L_link6"]["holding"]
        assert sim._entity_pose(item)["p"][2] < held_z - 0.1

        # Test PhysX contact independently of grasp planning. Only the basket is driven during lift.
        sim.reset()
        with sim.lock:
            engine = sim.engine
            paths = engine.description["items"]
            carton = "/World/Inventory/bottom_1/Item_0_0"
            indices = [paths.index(BASKET), paths.index(carton)]
            assert len(engine.description["catalog"]) == 67
            x, y, z = sim._entity_pose("w:order-basket")["p"]
            engine.call("step", 1, {}, {carton: {"p": [x, y, z - .05], "q": [1, 0, 0, 0]}})
            start = engine.call("step", 100, {}, {})[2][indices, 2]
            for dz in np.linspace(0, .12, 120):
                lifted = engine.call("step", 1, {}, {BASKET: {"p": [x, y, z + float(dz)], "q": [1, 0, 0, 0]}})
            assert np.all(lifted[2][indices, 2] - start > .09)
            settled = engine.call("step", 100, {}, {})
            np.testing.assert_allclose(settled[2][indices, 2], start, atol=.01)
            sim._sync(settled)
    finally:
        host.stop()
