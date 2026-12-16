"""Command ordering during docking, without physics stepping or asynchronous workers."""

import json
import math
from pathlib import Path

import pytest

from steward.assets.generators import dining_table, steward_bot
from steward.ego.esim import Esim
from steward.ego.estimator import EgoEstimator
from steward.ego.skills import Job, SkillExecutor, SkillFailed, SkillStopped


def _executor(monkeypatch, holding=False):
    state = {"stamp": 1.0, "odometry": {"x": 0.0, "y": 0.0, "yaw": 0.0},
             "gripper": {"holding": holding}, "joints": {"reach": 0.3}, "armResting": not holding}
    commands = []
    executor = SkillExecutor(commands.append, lambda: state, lambda eid: eid)
    job = Job("job-1", "pick", "receipt-1")
    plan = {"path": [[0.0, 0.0], [1.0, 0.0]], "predock": [1.0, 0.0], "dock": [1.2, 0.0],
            "yaw": 0.0, "retractReach": 0.27}

    def turn(yaw):
        commands.append({"base": [state["odometry"]["x"], state["odometry"]["y"], yaw]})
        state["odometry"]["yaw"] = yaw

    def translate(x, y, yaw, *args, **kwargs):
        commands.append({"base": [x, y, yaw]})
        state["odometry"].update(x=x, y=y, yaw=yaw)

    def set_joint(name, target):
        assert job.log[-1] == "docked"
        assert state["odometry"]["x"] == plan["dock"][0]
        commands.append({name: target})

    monkeypatch.setattr(executor, "_turn_to", turn)
    monkeypatch.setattr(executor, "_translate_to", translate)
    monkeypatch.setattr(executor, "_set_joint", set_joint)
    return executor, job, plan, state, commands


@pytest.mark.parametrize("holding", [False, True])
def test_arm_preparation_follows_verified_docking(monkeypatch, holding):
    executor, job, plan, _, commands = _executor(monkeypatch, holding)
    executor._dock(job, plan)
    expected = json.loads((Path(__file__).parent / "expected/docking-order.json").read_text())
    assert commands == expected["holding" if holding else "empty"]


def test_floor_placement_keeps_carrying_reach_after_docking(monkeypatch):
    executor, job, plan, _, commands = _executor(monkeypatch, holding=True)
    executor._dock(job, plan, retract=False)
    assert all(set(command) == {"base"} for command in commands)
    assert job.log[-1] == "docked"


@pytest.mark.parametrize("failure", ["drive", "unexpected", "missed_dock", "stopped"])
def test_failed_approach_does_not_start_arm_recovery_or_homing(monkeypatch, failure):
    executor, job, plan, _, commands = _executor(monkeypatch)
    monkeypatch.setattr(executor, "_safe_retract", lambda: pytest.fail("arm must stay still before arrival"))
    executor._home_empty = lambda tick: pytest.fail("unsuccessful approach must not home the arms")
    if failure == "missed_dock":
        monkeypatch.setattr(executor, "_translate_to", lambda *args, **kwargs: None)
        monkeypatch.setattr(executor, "_backoff", lambda plan: None)
    else:
        def drive(job, path, yaw):
            raise {"drive": SkillFailed, "unexpected": RuntimeError, "stopped": SkillStopped}[failure]("drive stopped")
        monkeypatch.setattr(executor, "_drive", drive)
    executor._run(job, "pick", {"plan": plan})
    assert job.state == ("stopped" if failure == "stopped" else "failed")
    assert all(set(command) == {"base"} for command in commands)
    assert "docked" not in job.log


def test_failure_after_arrival_still_allows_arm_recovery(monkeypatch):
    executor, job, plan, _, _ = _executor(monkeypatch)
    recovered = []

    def pick(job, plan):
        executor._dock(job, plan)
        raise SkillFailed("grasp missed")

    monkeypatch.setattr(executor, "_pick", pick)
    monkeypatch.setattr(executor, "_safe_retract", lambda: recovered.append(True))
    executor._run(job, "pick", {"plan": plan})
    assert job.state == "failed" and recovered == [True]


@pytest.mark.parametrize("resting", [True, False])
def test_pick_unfolds_only_at_pre_dock_before_final_approach(monkeypatch, resting):
    executor, job, plan, state, commands = _executor(monkeypatch)
    state["armResting"] = resting
    if not resting:
        executor.config.retract_reach = 0.28
        state["joints"]["reach"] = 0.19
    monkeypatch.setattr(executor, "_wait", lambda seconds: None)
    plan.update(lift=executor.config.working_lift, reach=executor.config.working_reach)

    def deploy(tick):
        assert state["odometry"]["x"] == plan["predock"][0]
        assert job.log[-2] == "at pre-dock"
        commands.append({"deploy": True})
        state["joints"]["reach"] = executor.config.working_reach
        state["armResting"] = False

    executor._deploy_working = deploy
    executor._dock(job, plan)
    assert commands.count({"deploy": True}) == 1
    assert commands[-1] == {"base": [*plan["dock"], plan["yaw"]]}
    assert job.log[-1] == "docked"


@pytest.mark.parametrize("failure", ["missed", "deploy", "stop"])
def test_failed_pre_dock_never_advances_to_grasp(monkeypatch, failure):
    executor, job, plan, state, commands = _executor(monkeypatch)

    def deploy(tick):
        if failure == "missed":
            pytest.fail("must verify the pre-dock pose before unfolding")
        if failure == "deploy":
            raise SkillFailed("unfold failed")
        raise SkillStopped()

    executor._deploy_working = deploy
    if failure == "missed":
        plan["path"] = [[0.0, 0.0]]
    with pytest.raises(SkillStopped if failure == "stop" else SkillFailed):
        executor._dock(job, plan)
    assert {"base": [*plan["dock"], plan["yaw"]]} not in commands
    assert "docked" not in job.log
    assert not executor._arm_engaged


@pytest.mark.parametrize("reach, expected", [(0.18, 0.18), (0.45, 0.28)])
def test_high_pick_approaches_with_the_tip_raised_and_short(monkeypatch, reach, expected):
    executor, job, plan, state, commands = _executor(monkeypatch)
    executor.config.retract_reach = 0.28
    plan.update(lift=1.12, carryLift=1.22, reach=reach)
    executor._deploy_working = lambda tick: state["joints"].update(lift=0.85, reach=0.40)
    monkeypatch.setattr(executor, "_wait", lambda seconds: None)

    def ramp(targets, seconds):
        assert state["odometry"]["x"] == plan["predock"][0]
        assert targets == {"lift": plan["carryLift"], "reach": expected}
        state["joints"].update(targets)

    monkeypatch.setattr(executor, "_ramp_joints", ramp)
    executor._dock(job, plan)
    assert commands[-1] == {"base": [*plan["dock"], plan["yaw"]]}
    assert job.log[-2].startswith("pick entry at lift")


def test_missed_entry_posture_blocks_final_approach(monkeypatch):
    executor, job, plan, state, commands = _executor(monkeypatch)
    plan.update(lift=1.1, approachLift=1.32, carryLift=1.2, reach=0.26)
    executor._deploy_working = lambda tick: state["joints"].update(lift=0.85, reach=0.40)
    monkeypatch.setattr(executor, "_wait", lambda seconds: None)
    monkeypatch.setattr(executor, "_ramp_joints", lambda targets, seconds: None)
    with pytest.raises(SkillFailed, match="entry posture"):
        executor._dock(job, plan)
    assert state["odometry"]["x"] == plan["predock"][0]


def test_folded_arm_plans_a_return_to_pre_dock_even_when_already_at_target(monkeypatch):
    model = steward_bot().to_dict()
    estimator = EgoEstimator(robot_model=model)
    estimator.odometry = {"x": 0.0, "y": 1.0, "yaw": -math.pi / 2, "sigma": {"pos": 0.0, "yaw": 0.0}}
    estimator.joints = {"lift": 0.85, "reach": 0.1, "wrist_yaw": 0.0, "wrist_roll": 0.0}
    scene = estimator.to_scene()
    planner = Esim(model)
    table = dining_table(width=1.0, depth=0.6, height=0.75)

    def approach():
        return planner._approach(scene, table, (0.0, 0.2), 0.85, set())

    dock = approach()["dock"]
    scene.entity(scene.self_id).pose.value["p"][:2] = dock
    assert approach()["path"] == [dock]
    monkeypatch.setattr(planner.arm, "deploy_working", lambda command, tick: None, raising=False)
    plan = approach()
    assert plan["dock"] == dock
    assert plan["path"][-1] == plan["predock"] != dock
    front_edge = 0.3  # half the table depth
    span = planner.tool_offset + planner.reach_max + planner.config.dock_gap
    assert plan["predock"][1] - front_edge >= span - 1e-6


@pytest.mark.parametrize("case", ["clear", "short", "still_held", "closed", "missing", "stay_near", "flat"])
def test_container_exit_checks_height_before_drawing_back(monkeypatch, case):
    # A 4 cm shortfall can pass the normal joint tolerance with the fingers still inside.
    state = {"stamp": 0., "joints": {"lift": .9, "reach": .4}, "gripper": {"holding": True}}
    moves, releases = [], []

    def command(cmd):
        moves.append((next(iter(cmd)), state["joints"]["lift"]))
        if "gripper" in cmd:
            state["gripper"]["holding"] = case == "still_held"
            if case != "missing":
                state["gripper"]["state"] = "closed" if case == "closed" else "open"
        else:
            state["joints"].update(cmd)
            if case == "short":
                state["joints"]["lift"] = min(state["joints"]["lift"], 1.06)

    def tick():
        state["stamp"] += .05
        return state

    driver = SkillExecutor(command, lambda: state, lambda eid: eid,
                           on_release=lambda eid, spot, **kwargs: releases.append(eid))
    driver.config.joint_tol = .1
    driver.config.arm_speed = .3
    monkeypatch.setattr(driver, "_tick", tick)
    monkeypatch.setattr(driver, "_dock", lambda *args: setattr(driver, "_arm_engaged", True))
    for name in ("_align_lateral", "_reach_over", "_settle_for_release"):
        monkeypatch.setattr(driver, name, lambda *args: None)
    monkeypatch.setattr(driver, "_over_support", lambda plan: True)
    monkeypatch.setattr(driver, "_backoff", lambda plan: moves.append(("base", 0)))
    monkeypatch.setattr(driver, "_safe_retract", lambda: moves.append(("recovery", 0)))
    driver._home_empty = lambda tick: moves.append(("home", 0))
    plan = {"object": "load", "support": "support", "spot": [.4, 0.], "lift": .9,
            "stayNear": case == "stay_near"}
    if case != "flat":
        plan["approachLift"] = 1.1
    job = Job("job", "place", "receipt")
    driver._run(job, "place", {"plan": plan})
    assert moves[0][0] == "gripper"
    unconfirmed = case in ("still_held", "closed", "missing")
    assert releases == ([] if unconfirmed else ["load"])
    if case == "short" or unconfirmed:
        assert job.state == "failed"
        assert all(name == "lift" for name, _ in moves[1:])
        if unconfirmed:
            assert len(moves) == 1
    else:
        assert job.state == "succeeded", job.message
        height = next(z for name, z in moves if name == "reach")
        assert height == pytest.approx(.9 if case == "flat" else 1.1)
        assert (("base", 0) in moves) == (case != "stay_near")
