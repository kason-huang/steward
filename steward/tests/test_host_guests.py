"""Acceptance for the G1 guest-visit scenario and its world-side result."""

from __future__ import annotations

import os

import pytest

from steward.authoring.host_guests import (
    ASSETS_ENV, BOOK, DISTRACTOR, OREO, ROBOT, SCENARIO, SHELF, SIDE_TABLE, SOFA, SPRITE, TASK, TRAY,
)
from steward.authoring.service import AuthoringError, AuthoringService
from steward.assets.agibot_g1 import GRIPPER
from steward.world.host_guests import assess_host_guests
from steward.world.server import StewardHost


local_assets = pytest.mark.skipif(
    not os.environ.get("STEWARD_AGIBOT_G1_MJCF") or not os.environ.get(ASSETS_ENV),
    reason="requires local G1 MJCF and RobotAgentBench guest-visit templates",
)


def test_guest_visit_requires_explicit_asset_directory(tmp_path, monkeypatch):
    monkeypatch.delenv(ASSETS_ENV, raising=False)
    service = AuthoringService(tmp_path)
    with pytest.raises(AuthoringError, match=ASSETS_ENV):
        service.ensure_scenario(SCENARIO)
    assert SCENARIO not in service.list_scenarios()
    monkeypatch.setenv(ASSETS_ENV, str(tmp_path / "missing"))
    with pytest.raises(AuthoringError, match="sprite_c1.*template.json"):
        service.ensure_scenario(SCENARIO)


def test_guest_visit_dispatch_contains_public_context(tmp_path, monkeypatch):
    host = StewardHost(tmp_path, dispatch_task=True)
    messages = []
    monkeypatch.setattr(host.chat, "agents", {"robot": type("Robot", (), {"label": "G1"})()})
    monkeypatch.setattr(host.chat, "assign", lambda agent, task: messages.append((agent, task)))
    host.scenario = {"name": SCENARIO, "task": TASK}
    try:
        host.dispatch_scenario_task()
        assert len(messages) == 1 and messages[0][0] == "robot"
        message = messages[0][1]
        assert all(fragment in message for fragment in ("Alex 快到了", "家庭记忆", "雪碧", "奥利奥", "小边桌"))
        assert all(fragment not in message for fragment in ("w:", "沙发上的书", "supported-by", "score"))
    finally:
        host.chat.agents.clear()
        host.stop()


@local_assets
def test_guest_visit_checks_all_final_placements_and_resets(tmp_path):
    host = StewardHost(tmp_path, scenario=SCENARIO, body="agibot-g1")
    sim = host.sim
    try:
        sim.step_seconds(0.5)
        initial = host.host_guests_result()
        assert not initial["success"] and initial["distractorOnShelf"]
        supports = {(r["a"]["entity"], r["b"]["entity"]) for r in sim.world_state()["relations"]
                    if r["type"] == "supported-by"}
        assert {(SPRITE, SHELF), (OREO, SHELF), (DISTRACTOR, SHELF), (BOOK, SOFA)} <= supports

        sim.edit_move(DISTRACTOR, {"on": TRAY})
        sim.step_seconds(0.25)
        assert not host.host_guests_result()["distractorOnShelf"]
        sim.edit_move(DISTRACTOR, {"on": SHELF, "offset": [0.58, 0.0]})
        sim.edit_move(SPRITE, {"on": TRAY, "offset": [-0.13, 0.0]})
        sim.edit_move(OREO, {"on": TRAY, "offset": [0.09, 0.0]})
        sim.edit_move(BOOK, {"on": SIDE_TABLE})
        sim.step_seconds(0.5)
        report = assess_host_guests(sim, termination_reason="script-completed")
        assert report["success"] and report["terminationReason"] == "script-completed"

        gripper = sim.robots[ROBOT].grippers[GRIPPER]
        gripper.contact_entity = OREO
        assert not assess_host_guests(sim)["items"]["oreo"]["released"]
        gripper.contact_entity = None
        sim.edit_move(SPRITE, {"on": TRAY, "offset": [0.234, 0.0]})
        sim.step_seconds(0.05)
        fallen = host.host_guests_result()
        assert not fallen["success"] and not fallen["items"]["sprite"]["insideTray"]
        assert fallen["items"]["book"]["success"]

        sim.reset()
        sim.step_seconds(0.5)
        reset = host.host_guests_result()
        assert reset["episode"] != initial["episode"]
        assert not any(item["success"] for item in reset["items"].values())
        assert reset["distractorOnShelf"] and reset["terminationReason"] is None
    finally:
        host.stop()
