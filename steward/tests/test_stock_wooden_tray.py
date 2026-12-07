"""Acceptance for the G1 single-can transfer and its world-side evidence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os

import pytest

from steward.authoring.service import AuthoringError, AuthoringService
from steward.authoring.stock_wooden_tray import CAN, CAN_TEMPLATE_ENV, ROBOT, SCENARIO, SHELF, TABLE, TRAY
from steward.ego.bodies import prepare_body
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.ego.server import ego_api
from steward.mission import stock_wooden_tray
from steward.world.server import StewardHost
from steward.world.stock_wooden_tray import StockTrayAssessment, TrayProgress


local_assets = pytest.mark.skipif(
    not os.environ.get("STEWARD_AGIBOT_G1_MJCF") or not os.environ.get(CAN_TEMPLATE_ENV),
    reason="requires local G1 MJCF and imported RobotAgentBench can",
)


def test_stock_tray_reports_missing_can_asset(tmp_path, monkeypatch):
    monkeypatch.delenv(CAN_TEMPLATE_ENV, raising=False)
    service = AuthoringService(tmp_path)
    with pytest.raises(AuthoringError, match=CAN_TEMPLATE_ENV):
        service.ensure_scenario(SCENARIO)
    assert SCENARIO not in service.list_scenarios()


def test_hold_must_be_contiguous_and_off_the_original_shelf():
    progress = TrayProgress()
    progress.observe(1.0, CAN, True)
    progress.observe(4.0, CAN, True)
    progress.observe(5.0, CAN, False)
    progress.observe(7.0, CAN, False)
    progress.observe(7.5, None, False)
    progress.observe(8.0, CAN, False)
    progress.observe(10.9, CAN, False)
    assert not progress.report(released=True, supported=True, inside=True)["success"]
    progress.observe(11.0, CAN, False)
    progress.observe(11.1, None, False, release_in_tray=True)
    assert progress.report(released=True, supported=True, inside=True)["success"]


def test_placement_requires_the_correct_object_release_and_tray_interior():
    progress = TrayProgress()
    progress.observe(0.0, CAN, False)
    progress.observe(3.0, CAN, False)
    progress.observe(3.1, None, False)
    assert not progress.report(released=True, supported=True, inside=True)["success"]
    progress.observe(3.2, CAN, False)
    progress.observe(3.3, None, False, release_in_tray=True)
    assert not progress.report(released=False, supported=True, inside=True)["success"]
    assert not progress.report(released=True, supported=False, inside=True)["success"]
    assert not progress.report(released=True, supported=True, inside=False)["success"]
    progress.observe(4.0, "w:other-can", False)
    wrong = progress.report(released=True, supported=True, inside=True)
    assert wrong["wrongObject"] and wrong["holdComplete"] and not wrong["success"]


def _supported(sim, upper: str, lower: str) -> bool:
    return any(r["type"] == "supported-by" and r["a"]["entity"] == upper and r["b"]["entity"] == lower
               for r in sim.world_state()["relations"])


@local_assets
def test_stock_tray_initial_support_invalid_placements_and_reset(tmp_path):
    host = StewardHost(tmp_path, scenario=SCENARIO, body="agibot-g1")
    sim = host.sim
    assess = StockTrayAssessment(sim)
    try:
        sim.step_seconds(0.5)
        assert _supported(sim, CAN, SHELF)
        assert _supported(sim, TRAY, TABLE)
        assert assess.report()["released"]

        # Seed only the carry progress so these cases isolate physical placement and reset evidence.
        assess.progress.observe(0.0, CAN, False)
        assess.progress.observe(3.0, CAN, False)
        assess.progress.observe(3.1, None, False, release_in_tray=True)
        sim.edit_move(CAN, {"on": TABLE, "offset": [-0.25, 0.1]})
        sim.step_seconds(0.25)
        assert _supported(sim, CAN, TABLE) and not assess.report()["success"]

        sim.edit_move(CAN, {"on": TRAY, "offset": [0.234, 0.0]})
        sim.step_seconds(0.04)
        edge = assess.report()
        assert _supported(sim, CAN, TRAY) and not edge["insideTray"] and not edge["success"]

        sim.edit_move(CAN, {"on": TRAY, "offset": [0.0, 0.0]})
        sim.step_seconds(0.3)
        assert assess.report()["success"]
        old_episode = sim.episode
        sim.reset()
        sim.step_seconds(0.25)
        reset = assess.report()
        assert sim.episode != old_episode and _supported(sim, CAN, SHELF)
        assert not reset["grasped"] and reset["heldOffShelfS"] == 0 and not reset["success"]

        host.load_episode(SCENARIO)
        host.sim.step_seconds(0.25)
        assert host.sim.episode != sim.episode
        assert _supported(host.sim, CAN, SHELF) and _supported(host.sim, TRAY, TABLE)
    finally:
        assess.close()
        host.stop()


@local_assets
def test_g1_stock_wooden_tray_end_to_end(tmp_path):
    host = StewardHost(tmp_path, scenario=SCENARIO, body="agibot-g1", speed=4.0, seed=11,
                       run_dir=tmp_path / "run").start()
    assess = StockTrayAssessment(host.sim)
    setup = prepare_body("agibot-g1")
    runtime = EgoRuntime(RobotLink(host.robot_servers[ROBOT].url), setup.model, config=setup.config, arm=setup.arm)
    runtime.start()
    api = ego_api(runtime).start()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            mission = pool.submit(stock_wooden_tray, api.url)
            while not mission.done():
                host.pump(0.02)
            result = mission.result()
        assert result["log"][-1]["step"] == "place"
        evidence = assess.report()
        assert evidence["success"], evidence
        assert host.observer.report()[ROBOT]["leaks"] == 0
        assert all(warning.number == 0 for warning in host.sim.data.warning)
    finally:
        assess.close()
        api.stop()
        runtime.stop()
        host.stop()


def test_stock_tray_report_keeps_initial_identity_and_owned_policy_trace(tmp_path):
    import json
    from types import SimpleNamespace

    from steward.world.server import StewardHost

    run_dir = tmp_path / "run"
    trace = run_dir / "ego-robot-1" / "policy-jobs.jsonl"
    trace.parent.mkdir(parents=True)
    records = [
        {"taskId": "first", "event": "start", "checkpoint": "fixed-v1", "segmentFrames": 4, "startedAt": 1},
        {"taskId": "second", "event": "start", "checkpoint": "model-v1", "segmentFrames": 6, "startedAt": 2},
        {"taskId": "second", "event": "batch", "observationStep": 10, "appliedFrames": 6, "inferenceS": 0.2},
    ]
    trace.write_text("".join(json.dumps(record) + "\n" for record in records) + '{"unfinished":')
    host = SimpleNamespace(run_dir=run_dir, scenario={"sceneState": {"name": "same-initial-scene"}},
                           seed=11, sim=SimpleNamespace(episode=1, time=2.5))
    for task, policy in (("first", "fixed"), ("second", "model")):
        StewardHost._write_stock_tray_report(host, (task, policy), "operator-stop", {"success": False})
    fixed, model = (json.loads((run_dir / f"stock-tray-{task}.json").read_text()) for task in ("first", "second"))
    assert fixed["sceneSha256"] == model["sceneSha256"]
    assert fixed["seed"] == model["seed"] == 11
    assert model["simulationTimeS"] == 2.5 and model["wallSinceFirstPolicyS"] > 0
    assert fixed["mode"] == model["mode"] == "hybrid"
    assert fixed["policyId"] != model["policyId"]
    assert list(fixed["policyTraces"].values()) == [[records[0]]]
    assert list(model["policyTraces"].values()) == [records[1:]]
    assert not model["stockWoodenTray"]["success"]
