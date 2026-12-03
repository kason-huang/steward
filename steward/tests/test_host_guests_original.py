"""Verify the scene loaded from the original RobotAgentBench guest-visit episode."""

from __future__ import annotations

import numpy as np
import pytest

from steward.assets.agibot_g1 import ARCHIVE_ENV, GRIPPER
from steward.authoring.host_guests import (
    BOOK, COFFEE_TABLE, DISTRACTOR, OREO, ROBOT, SHELF, SIDE_TABLE, SOFA, SPRITE, TRAY,
)
from steward.authoring.host_guests_original import ASSETS_ENV, SCENARIO
from steward.authoring.service import AuthoringError, AuthoringService
from steward.embodiments import describe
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


def test_original_guest_visit_restores_native_spawn_and_supports(tmp_path, monkeypatch):
    monkeypatch.delenv(ARCHIVE_ENV, raising=False)
    monkeypatch.delenv(ASSETS_ENV, raising=False)
    host = StewardHost(tmp_path, scenario=SCENARIO, body="agibot-g1")
    try:
        sim = host.sim
        assert host.scenario["source"]["episode"] == "host_guests_seed001"
        spawn = {"p": [-0.632583, 5.925545, 0.0], "q": [0.678191, 0.0, 0.0, 0.734886]}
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
