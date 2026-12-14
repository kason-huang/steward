"""Packaged inventory geometry, passive preview and the actuated server embodiment."""

from pathlib import Path
from xml.etree import ElementTree

import mujoco
import numpy as np
import pytest

from steward import inventory


def test_inventory_asset_paths_stay_inside_the_package():
    folder = Path(inventory.__file__).parent
    for xml in folder.glob("*.xml"):
        for node in ElementTree.parse(xml).iterfind(".//*[@file]"):
            path = Path(node.attrib["file"])
            assert not path.is_absolute()
            assert (folder / path).resolve().is_relative_to(folder)
            assert (folder / path).is_file()


def test_inventory_composes_the_standalone_robot_and_loose_stock():
    model = inventory.load_model()
    robot_path = Path(inventory.__file__).with_name("robot.xml")
    robot = mujoco.MjModel.from_xml_path(str(robot_path))
    assert robot.njnt == 28
    for i in range(robot.njnt):
        joint = robot.joint(i)
        np.testing.assert_array_equal(model.joint(joint.name).range, joint.range)

    stock = [model.joint(i) for i in range(model.njnt)
             if model.body(model.jnt_bodyid[i]).name.startswith("/World/Inventory/")]
    assert len(stock) == 67
    assert all(joint.type.item() == mujoco.mjtJoint.mjJNT_FREE for joint in stock)
    assert model.njnt == robot.njnt + len(stock)
    assert model.nu == 0

    names = [model.geom(i).name for i in range(model.ngeom)]
    assert not any(name.startswith(("/World/Task/", "/World/InventoryFixtures/middle_2/Guide_1_",
                                    "/World/InventoryFixtures/bottom_2/Guide_0_")) for name in names)
    bottom_right = [model.body(model.jnt_bodyid[joint.id]).name for joint in stock
                    if model.body(model.jnt_bodyid[joint.id]).name.startswith("/World/Inventory/bottom_2/")]
    assert len(bottom_right) == 10
    assert all(name + "/Visual/Carton" in names for name in bottom_right)

    data = mujoco.MjData(model)
    mujoco.mj_step(model, data, nstep=1000)
    assert data.time == pytest.approx(2.0)
    assert np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()
    assert all(warning.number == 0 for warning in data.warning)


def test_inventory_episode_exposes_the_native_model_in_the_world_console(tmp_path):
    from steward.net import call
    from steward.scene.validate import validate_world
    from steward.world.server import StewardHost

    host = StewardHost(tmp_path, scenario="inventory", dispatch_task=True, freeze_idle=True).start()
    try:
        url = host.wca.url
        catalog = call("GET", f"{url}/scenarios")["catalog"]
        assert next(entry for entry in catalog if entry["name"] == "inventory")["fixedBody"]
        state = call("GET", f"{url}/console/state")
        assert not state["paused"] and state["task"] == ""
        assert list(state["robots"]) == [inventory.ROBOT_ID]
        assert state["view"]["lookat"] == inventory.OVERVIEW["lookat"]
        assert len(state["groundTruth"]) == 68
        assert any(box["role"] == "robot" and min(box["size"]) > 0 for box in state["groundTruth"])
        scene = call("GET", f"{url}/wca/scene")
        assert not validate_world(scene)
        robot = next(e for e in scene["entities"] if e["role"] == "robot")
        assert robot["asset"]["id"] == inventory.BODY_ID
        assert len(robot["body"]["links"]) > 2
        port = host.robot_servers[inventory.ROBOT_ID].url
        sensors = call("GET", port + "/sensors/proprioception")
        assert sensors["joints"]["lift"] == pytest.approx(-0.45, abs=0.002)
        assert {"L_joint1", "R_joint1"} <= sensors["joints"].keys()
        assert len(sensors["grippers"]) == 2
        assert {cam["id"] for cam in host.sim.robot_cameras(inventory.ROBOT_ID)} == {"head_camera", "wide_camera"}
        assert call("GET", f"{url}/wca/status")["freezeIdle"]
        host.sim.reset()
        assert len(host.sim.template.entities) == 68
        assert not list((tmp_path / "scenarios").glob("*.json"))
    finally:
        host.stop()


def test_inventory_drives_its_base_arms_and_grippers_independently():
    from steward.inventory.world import InventoryWorld

    sim = InventoryWorld(inventory.scenario()["sceneState"])
    try:
        rid = inventory.ROBOT_ID
        start = sim.proprioception(rid)
        sim.command(rid, {"base": [0.05, -1.05, np.pi / 2],
                          "joints": {"L_joint1": 0.12, "R_joint1": -0.12},
                          "gripper": {g: "close" for g in start["grippers"]}})
        mujoco.mj_step(sim.model, sim.data, nstep=650)
        feedback = sim.proprioception(rid)
        assert feedback["joints"]["L_joint1"] == pytest.approx(0.12, abs=0.02)
        assert feedback["joints"]["R_joint1"] == pytest.approx(-0.12, abs=0.02)
        assert sim._entity_pose(rid)["p"][0] == pytest.approx(0.05, abs=0.01)
        assert all(g["state"] == "closed" for g in feedback["grippers"].values())
        sim.command(rid, {"gripper": {"L_link6": "open"}})
        grips = sim.proprioception(rid)["grippers"]
        assert grips["L_link6"]["state"] == "open" and grips["R_link6"]["state"] == "closed"
    finally:
        sim.stop()
