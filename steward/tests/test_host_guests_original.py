"""Verify the scene loaded from the original RobotAgentBench guest-visit episode."""

from __future__ import annotations

from copy import deepcopy
import json
import math

import mujoco
import numpy as np
import pytest

from steward.assets.agibot_g1 import ARCHIVE_ENV, GRIPPER
from steward.authoring.host_guests import (
    BOOK, COFFEE_TABLE, DISTRACTOR, OREO, ROBOT, SHELF, SIDE_TABLE, SOFA, SPRITE, TRAY,
)
from steward.authoring.host_guests_original import ASSETS_ENV, SCENARIO, _CORNER_CABINET, _LEGACY_CORNER_BOXES
from steward.authoring.service import AuthoringError, AuthoringService
from steward.ego.bodies import prepare_body
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.ego.server import ego_api
from steward.embodiments import describe
from steward.net import call
from steward.scene.mjcf import build_mjcf
from steward.world.server import StewardHost


def test_original_guest_visit_is_listed_before_loading(tmp_path, monkeypatch):
    monkeypatch.setenv(ASSETS_ENV, str(tmp_path / "missing"))
    catalog = {entry["name"]: entry for entry in AuthoringService(tmp_path).scenario_catalog()}
    assert catalog[SCENARIO]["built"] is False
    assert catalog[SCENARIO]["robots"] == {ROBOT: describe("agibot-g1")}


def test_original_guest_visit_requires_its_room_bundle(tmp_path, monkeypatch):
    monkeypatch.setenv(ASSETS_ENV, str(tmp_path / "missing"))
    service = AuthoringService(tmp_path)
    assert SCENARIO not in service.list_scenarios()
    with pytest.raises(AuthoringError, match=ASSETS_ENV):
        service.ensure_scenario(SCENARIO)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "scene.json").write_text('{"provenance":{"episode":"host_guests_seed001","layoutId":42}}')
    monkeypatch.setenv(ASSETS_ENV, str(bundle))
    with pytest.raises(AuthoringError, match="Episode 1, layout 43"):
        service.ensure_scenario(SCENARIO)


def test_existing_original_guest_visit_loads_corrected_cabinet(tmp_path):
    service = AuthoringService(tmp_path)
    service.ensure_scenario(SCENARIO)
    path = tmp_path / "scenes" / f"{SCENARIO}.json"

    def cabinet_link(scene):
        return next(e for e in scene["entities"] if e["id"] == _CORNER_CABINET)["body"]["links"][0]

    saved = json.loads(path.read_text())
    link = cabinet_link(saved)
    fixed = deepcopy(link)
    del link["inertial"]
    link["geometry"]["collision"] = deepcopy(_LEGACY_CORNER_BOXES)
    path.write_text(json.dumps(saved))
    assert cabinet_link(service.load_scenario(SCENARIO)["sceneState"]) == fixed
    assert json.loads(path.read_text()) == saved

    link["geometry"]["collision"][0]["size"][0] = 0.85
    path.write_text(json.dumps(saved))
    assert cabinet_link(service.load_scenario(SCENARIO)["sceneState"]) == link


def test_existing_guest_visit_upgrades_only_the_recorded_spawn(tmp_path):
    service = AuthoringService(tmp_path)
    service.ensure_scenario(SCENARIO)
    recorded = service.load_scenario(SCENARIO)["source"]["spawn"]
    path = tmp_path / "scenes" / f"{SCENARIO}.json"

    def robot(scene):
        return next(entity for entity in scene["entities"] if entity["id"] == ROBOT)

    saved = json.loads(path.read_text())
    default_pose = deepcopy(robot(saved)["pose"]["value"])
    assert default_pose["p"] == [-1.95, 0.98, 0.0]
    robot(saved)["pose"]["value"] = recorded
    path.write_text(json.dumps(saved))
    upgraded = service.load_scenario(SCENARIO)
    assert robot(upgraded["sceneState"])["pose"]["value"] == default_pose
    assert upgraded["source"]["spawn"] == recorded
    assert json.loads(path.read_text()) == saved

    custom = deepcopy(recorded)
    custom["p"][0] += 0.1
    robot(saved)["pose"]["value"] = custom
    path.write_text(json.dumps(saved))
    assert robot(service.load_scenario(SCENARIO)["sceneState"])["pose"]["value"] == custom


def test_g1_turns_at_the_original_guest_visit_spawn(tmp_path, monkeypatch):
    from steward.authoring import host_guests_original

    service = AuthoringService(tmp_path / "source")
    service.ensure_scenario(SCENARIO)
    recorded_spawn = service.load_scenario(SCENARIO)["source"]["spawn"]
    monkeypatch.setattr(host_guests_original, "_coffee_table_spawn", lambda: deepcopy(recorded_spawn))
    host = StewardHost(tmp_path, scenario=SCENARIO, body="agibot-g1", freeze_idle=True, speed=4).start()
    try:
        sim = host.sim
        cabinet = sim.model.body(sim.build.names[_CORNER_CABINET].bodies["body"])
        for i in range(2):
            geom = sim.model.geom(f"{cabinet.name}::c{i}")
            for local_xy, should_hit in [((0.06, 0.09), True), ((0.4499, -0.4396), False)]:
                origin = sim.data.xpos[cabinet.id] + [*local_xy, 2.0]
                distance = mujoco.mj_rayMesh(sim.model, sim.data, geom.id, origin, np.array([0., 0., -1.]))
                assert bool(distance >= 0) == should_hit

        setup = prepare_body("agibot-g1")
        link = RobotLink(host.robot_servers[ROBOT].url)
        runtime = EgoRuntime(link, setup.model, setup.config, arm=setup.arm)
        api = ego_api(runtime).start()
        try:
            runtime.acquire_control("operator")
            start = link.proprioception()["joints"]
            for yaw in [0.35] * 8 + [math.pi - 8 * 0.35]:
                result = call("POST", f"{api.url}/ego/body/command",
                              {"owner": "operator", "taskId": "cabinet-turn", "baseDelta": [0, 0, yaw]})
                assert result["state"] == "reached"
            end = link.proprioception()["joints"]
            assert end["base_yaw"] - start["base_yaw"] == pytest.approx(math.pi, abs=0.02)
            assert [end["base_x"], end["base_y"]] == pytest.approx([start["base_x"], start["base_y"]], abs=0.02)
            assert link.motion_status()["state"] == "ready"
        finally:
            api.stop()
            runtime.stop()
    finally:
        host.stop()


def test_original_guest_visit_restores_coffee_table_spawn_and_supports(tmp_path, monkeypatch):
    monkeypatch.delenv(ARCHIVE_ENV, raising=False)
    monkeypatch.delenv(ASSETS_ENV, raising=False)
    host = StewardHost(tmp_path, scenario=SCENARIO, body="agibot-g1")
    try:
        sim = host.sim
        assert host.scenario["source"]["episode"] == "host_guests_seed001"
        spawn = {"p": [-1.95, 0.98, 0.0], "q": [0.0, 0.0, 0.0, 1.0]}
        for key, value in spawn.items():
            assert sim._entity_pose(ROBOT)[key] == pytest.approx(value, abs=1e-6)
        tcp = sim.model.body(sim.build.names[ROBOT].bodies[GRIPPER]).id
        hand_height = sim.data.xpos[tcp, 2]
        assert hand_height == pytest.approx(1.231, abs=0.005)
        assert sim.data.xmat[tcp, 8] == pytest.approx(-0.522, abs=0.02)
        cabinet = sim.entity_obb("w:kitchen-bp-kitchen7")
        assert cabinet.size[:2] == pytest.approx([0.9, 0.9], abs=0.04)
        textured = build_mjcf(sim.template, appearance="textured")
        assert textured.shadows and set(sim.build.assets) <= set(textured.assets)
        assert textured.compile().nmesh == sim.model.nmesh
        sim.step_seconds(0.65)
        assert sim.data.xpos[tcp, 2] == pytest.approx(hand_height, abs=0.03)
        supports = {(r["a"]["entity"], r["b"]["entity"])
                    for r in sim.world_state()["relations"] if r["type"] == "supported-by"}
        assert {(SPRITE, SHELF), (OREO, SHELF), (DISTRACTOR, SHELF), (BOOK, SOFA), (TRAY, COFFEE_TABLE)} <= supports
        assert np.isfinite(sim.data.qpos).all()
        assert not any(warning.number for warning in sim.data.warning)
        initial = host.host_guests_result()
        assert initial["distractorOnShelf"] and not initial["success"]

        sim.edit_move(SPRITE, {"on": TRAY, "offset": [0.0, -0.10]})
        sim.edit_move(OREO, {"on": TRAY, "offset": [0.0, 0.09]})
        sim.edit_move(BOOK, {"on": SIDE_TABLE})
        sim.step_seconds(0.65)
        assert host.host_guests_result()["success"]

        sim.reset()
        assert host.host_guests_result()["episode"] == initial["episode"] + 1
        for key, value in spawn.items():
            assert sim._entity_pose(ROBOT)[key] == pytest.approx(value, abs=1e-6)
        tcp = sim.model.body(sim.build.names[ROBOT].bodies[GRIPPER]).id
        assert sim.data.xpos[tcp, 2] == pytest.approx(hand_height, abs=1e-6)
    finally:
        host.stop()
