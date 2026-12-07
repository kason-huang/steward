"""Exercise hybrid task dispatch through the G1 Ego API and the actual MuJoCo frame clock."""

import json
import threading
from dataclasses import replace
import time

import pytest

from steward.ego.bodies import prepare_body
from steward.ego.runtime import EgoRuntime, RobotLink
from steward.ego.server import ego_api
from steward.net import HttpError, call
from steward.world.server import StewardHost


def wait_job(api, job, task, session, pump=lambda: None):
    for _ in range(220):
        pump()
        state = call("GET", f"{api.url}/ego/policy/status?job={job}&taskId={task}&sessionId={session}")
        if state["state"] not in ("running", "stopping"):
            return state
        time.sleep(.1)
    pytest.fail(f"segment remained active: {state}")


@pytest.fixture
def g1(tmp_path, monkeypatch):
    config = tmp_path / "policies.json"
    config.write_text(json.dumps({"policies": {"fixed-hold": {"adapter": "fixed", "checkpoint": "fixed-hold",
                                 "segmentFrames": 2, "taskFrames": 2, "framesPerInference": 1}}}))
    monkeypatch.setenv("STEWARD_POLICY_CONFIG", str(config))
    host = StewardHost(tmp_path, scenario="phase0-kitchen", body="agibot-g1", freeze_idle=True, speed=4).start()
    setup = prepare_body("agibot-g1")
    rt = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), setup.model, setup.config,
                    arm=setup.arm, out_dir=tmp_path)
    api = ego_api(rt).start()
    scope = {"sessionId": "session", "taskId": "parent", "owner": "operator"}
    caps = call("GET", f"{api.url}/ego/control")["capabilities"]
    config = rt.skill_catalog.resolve("fixed-hold", caps)
    binding = {**scope, "skillConfigId": config["id"], "revision": config["revision"],
               "instruction": "Parent pick and place", "context": "wooden tray"}
    request = {"action": "acquire", "owner": "operator", "skillSession": binding}
    scope["implementationId"] = "g1_fixed"
    try:
        one = call("POST", f"{api.url}/ego/control", request)
        assert one == call("POST", f"{api.url}/ego/control", request)
        rt.policy.implementation("parent", "session", "operator", "g1_fixed")
        yield rt, api, scope
    finally:
        api.stop()
        rt.stop()
        host.stop()


def test_segment_outlives_turn_and_is_exclusive_idempotent_and_bounded(g1, tmp_path, monkeypatch):
    rt, api, scope = g1
    catalog = call("GET", f"{api.url}/ego/control")["capabilities"]["policyConfigurations"]
    assert catalog == [{"id": "fixed-hold", "adapter": "fixed", "checkpoint": "fixed-hold",
                        "family": "test", "model": "Fixed hold", "interface": "Runtime 内置固定输出"}]
    adapter = rt.policy.bindings["parent"]["fixed-hold"].adapter
    entered, resume = threading.Event(), threading.Event()
    observations = []
    predict = adapter.predict

    def blocked(contract, observation, remaining, timeout):
        observations.append((observation["step"], observation["instruction"], observation["context"]))
        entered.set()
        assert resume.wait(8)
        return predict(contract, observation, remaining, timeout)

    monkeypatch.setattr(adapter, "predict", blocked)
    request = {**scope, "segmentId": "pick-1", "instruction": "lift can"}
    job = call("POST", f"{api.url}/ego/policy/run", request)["jobId"]
    try:
        assert entered.wait(15)
        assert job == call("POST", f"{api.url}/ego/policy/run", request)["jobId"]
        for override in ({"instruction": "move"}, {"segmentId": "pick-2"}, {"taskId": "other-parent"}):
            with pytest.raises(HttpError):
                call("POST", f"{api.url}/ego/policy/run", {**request, **override})
        with pytest.raises(PermissionError, match="policy segment"):
            rt.run("no-receipt", "operator", task_id="parent")
        with pytest.raises(PermissionError, match="policy segment"):
            rt.explore("operator", task_id="parent")
        with pytest.raises(PermissionError, match="current motion|policy segment"):
            rt.direct_body({**scope, "gripper": "open"}, lambda: False)
        rt.release_control("operator")
        assert rt.control()["policyJob"]["jobId"] == job
        with pytest.raises(PermissionError):
            rt.acquire_control("other-owner")
        with pytest.raises(HttpError):
            call("GET", f"{api.url}/ego/policy/status?job={job}&sessionId=other&taskId=parent")
    finally:
        resume.set()
    final = wait_job(api, job, "parent", "session")
    assert (final["state"], final["reason"], final["batches"], final["executedFrames"]) == (
        "returned", "review-boundary", 2, 2), final
    assert observations == [(0, "lift can", "wooden tray"), (1, "lift can", "wooden tray")]
    assert rt.link.motion_status()["state"] == "ready"
    event, = [e for e in rt.monitor.events(0)["events"] if e["job"] == job]
    assert event["kind"] == "policy-finished" and event["taskId"] == "parent" and event["notifyCompletion"]
    assert event["state"] == final["state"]
    report = [json.loads(row) for row in (tmp_path / "policy-jobs.jsonl").read_text().splitlines()]
    assert [r["event"] for r in report] == ["start", "batch", "batch", "finish"]
    assert report[0]["originalInstruction"] == "Parent pick and place"
    assert report[1]["appliedFrames"] == 1 and report[1]["predictedFrames"] == 50
    saved = rt.skill_sessions["parent"]
    call("POST", f"{api.url}/ego/control", {"action": "acquire", "owner": "operator", "skillSession": {
        **scope, "skillConfigId": saved["config"]["id"], "revision": saved["config"]["revision"],
        "instruction": saved["instruction"], "context": saved["context"]}})
    with pytest.raises(HttpError, match="budget"):
        call("POST", f"{api.url}/ego/policy/run", {**request, "segmentId": "new"})


def test_stop_fences_late_prediction_and_preserves_hold(g1, monkeypatch):
    rt, api, scope = g1
    pending, resume, returned = threading.Event(), threading.Event(), threading.Event()
    adapter = rt.policy.bindings["parent"]["fixed-hold"].adapter
    predict = adapter.predict

    def blocked(*args):
        pending.set()
        assert resume.wait(15)
        returned.set()
        return predict(*args)

    monkeypatch.setattr(adapter, "predict", blocked)
    request = {**scope, "segmentId": "late", "instruction": "lift can"}
    job = call("POST", f"{api.url}/ego/policy/run", request)["jobId"]
    try:
        assert pending.wait(15)
        rt.release_control("operator")
        assert rt.stop_motion(task_id="other-parent")["stopped"] is None
        assert rt.stop_motion(task_id="parent")["stopped"] == job
        final = wait_job(api, job, "parent", "session")
        assert (final["state"], final["reason"], final["executedFrames"]) == ("cancelled", "operator-stop", 0)
        assert rt.link.motion_status()["state"] == "held"
    finally:
        resume.set()
    assert returned.wait(2)
    assert rt.policy.active is None
    assert rt.link.motion_status()["reason"] == "protection"
    assert len([e for e in rt.monitor.events(0)["events"] if e["job"] == job]) == 1


@pytest.mark.parametrize("fault", ["malformed", "timeout", "stale-camera"])
def test_failed_segment_returns_to_review_without_motion(g1, monkeypatch, fault):
    rt, api, scope = g1
    binding = rt.policy.bindings["parent"]["fixed-hold"]
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    if fault == "malformed":
        monkeypatch.setattr(binding.adapter, "predict", lambda *args: ([[float("nan")] * 22], 1, None))
        reason = "invalid-prediction"
    elif fault == "stale-camera":
        observe = rt.rab_observation
        monkeypatch.setattr(rt, "rab_observation", lambda **scope: {**observe(**scope), "image_step": -1})
        reason = "invalid-observation"
    else:
        binding.config = replace(binding.config, timeout_s=.1)
        predict = binding.adapter.predict

        def slow(*args):
            entered.set()
            assert release.wait(10)
            finished.set()
            return predict(*args)

        monkeypatch.setattr(binding.adapter, "predict", slow)
        reason = "inference-timeout"

    job = call("POST", f"{api.url}/ego/policy/run", {**scope, "segmentId": "pick-1", "instruction": "lift can"})["jobId"]
    try:
        result = wait_job(api, job, "parent", "session")
        assert (result["state"], result["reason"], result["executedFrames"]) == ("failed", reason, 0), result
        assert rt.link.motion_status()["state"] == "ready"
        assert len([e for e in rt.monitor.events(0)["events"] if e["job"] == job]) == 1
    finally:
        release.set()
    if fault == "timeout":
        assert entered.is_set() and finished.wait(2)


def test_internvla_projects_joints_and_uses_acknowledged_base(g1, monkeypatch):
    codec = pytest.importorskip("robotagentbench.model_examples.internvla.codec")
    from steward import rab_g1
    from steward.ego.policy import InternVLA, PolicyConfig

    rt, _, _ = g1
    observation = rt.rab_observation()
    observation.update(instruction="lift can", context="wooden tray", private_score=1)
    contract = rt.rab_contract()
    adapter = InternVLA(PolicyConfig.load("model", {"adapter": "internvla-http", "checkpoint": "test",
                                                   "endpoint": "http://127.0.0.1:8765/infer"}))
    first = [observation["joints"][j] for j in contract["action_order"][:20]] + [0.00025, -0.000029]
    prediction = codec.actions_response(observation, [first])

    def infer(client, payload):
        public = payload["observation"]
        assert public["instruction"] == "lift can" and public["context"] == "wooden tray"
        assert "private_score" not in public
        return prediction

    monkeypatch.setattr(adapter.client_type, "infer", infer)
    frames, count, report = adapter.predict(contract, observation, 1, 2)
    assert count == 1 and frames == [[*first[:20], 0., 0.]]
    assert report["version"] == "model_action_projection.v1"
    assert [e["reasons"] for e in report["events"]] == [["base_deadband"], ["base_deadband"]]
    observation["previous_base"] = [.06, 0.]
    frames, _, _ = adapter.predict(contract, observation, 1, 2)
    assert frames[0][20:] == pytest.approx([.054, 0.])
    claw = "idx81_gripper_r_outer_joint1"
    column = contract["action_order"].index(claw)
    upper = contract["joint_limits"][claw][1]
    first[column] = 0.794521152973175
    frames, _, evidence = adapter.predict(contract, observation, 1, 2)
    assert frames[0][:20] == [*first[:column], upper, *first[column + 1:20]]
    assert first[column] > upper
    assert {"row": 0, "channel": claw, "raw": first[column], "applied": upper,
            "reasons": ["joint_limit"]} in evidence["events"]
    rab_g1.decode(frames, contract["joint_limits"], tuple(observation["previous_base"]))
    first[column] = float("nan")
    with pytest.raises(ValueError, match="finite"):
        adapter.predict(contract, observation, 1, 2)
    first[column] = upper
    prediction["step"] += 1
    with pytest.raises(ValueError, match="Stale"):
        adapter.predict(contract, observation, 1, 2)


@pytest.mark.parametrize("transition", ["protection", "restart", "shutdown"])
def test_lifecycle_transitions_fence_a_pending_policy_reply(g1, monkeypatch, transition):
    rt, api, scope = g1
    entered, resume, replied = threading.Event(), threading.Event(), threading.Event()
    adapter = rt.policy.bindings["parent"]["fixed-hold"].adapter
    predict = adapter.predict

    def blocked(*args):
        entered.set()
        assert resume.wait(20)
        try:
            return predict(*args)
        finally:
            replied.set()

    monkeypatch.setattr(adapter, "predict", blocked)
    body = {**scope, "segmentId": "lifecycle", "instruction": "hold pose"}
    job = call("POST", f"{api.url}/ego/policy/run", body)["jobId"]
    try:
        assert entered.wait(15)
        if transition == "restart":
            rt._restart()
            expected = "episode-changed"
        elif transition == "shutdown":
            rt.stop()
            expected = "runtime-stopped"
        else:
            with rt._dispatch_lock:
                rt._hold_motion("protection")
            expected = "protection"
        result = wait_job(api, job, "parent", "session")
        assert (result["state"], result["reason"], result["executedFrames"]) == (
            "cancelled", expected, 0), result
    finally:
        resume.set()
    assert replied.wait(3)
    assert rt.policy.active is None
    assert len([event for event in rt.monitor.events(0)["events"] if event["job"] == job]) == 1


def test_xiaomi_jobs_use_current_cameras_and_fence_a_late_reply(tmp_path, monkeypatch):
    from steward.authoring.imported_kitchens import PANDAOMRON
    from steward.ego.view import EgoViewRenderer
    from steward.net import JsonServer
    from steward.viewloop import ViewSettings

    entered, resume = threading.Event(), threading.Event()
    requests = []

    def infer(_, body):
        requests.append(body)
        if body["instruction"] == "invalid model output":
            return {"actions": [[0.] * 11] * 16}
        if body["instruction"] == "wait for cancellation":
            entered.set()
            assert resume.wait(15)
        return {"actions": [[0.] * 12] * 16}

    bridge = JsonServer({("POST", "/infer"): infer}).start()
    cfg = tmp_path / "policies.json"
    cfg.write_text(json.dumps({"policies": {"xiaomi-kitchens": {"adapter": "xiaomi-http", "checkpoint": "Xiaomi-Robotics-1-RoboCasa365 BF16",
                             "endpoint": bridge.url, "segmentFrames": 2, "framesPerInference": 2}}}))
    monkeypatch.setenv("STEWARD_POLICY_CONFIG", str(cfg))
    host = StewardHost(tmp_path, scenario="robocasa365-open-cabinet", freeze_idle=True).start()
    setup = prepare_body(PANDAOMRON)
    rt = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), setup.model, setup.config, out_dir=tmp_path)
    api = ego_api(rt).start()
    try:
        capabilities = call("GET", f"{api.url}/ego/control")["capabilities"]
        assert "navigate" in capabilities["skills"] and "navigationStation" not in capabilities
        prediction = call("POST", f"{api.url}/ego/predict", {"skill": "navigate", "params": {"x": 1.12, "y": -5.42}})
        assert prediction["feasible"], prediction["issues"]
        renderer = EgoViewRenderer()
        settings = ViewSettings({"lookat": [0, 0, 0.5], "distance": 5, "azimuth": 45, "elevation": -30}, 2, 320, 240)
        try:
            for _ in range(2):
                pixels, content_type, _ = rt._render_view(renderer, settings)
                assert content_type == "image/jpeg" and pixels.startswith(b"\xff\xd8")
        finally:
            renderer.close()
        endpoint = f"{api.url}/ego/policy"
        scope = {"sessionId": "session", "taskId": "parent", "owner": "operator"}
        config = rt.skill_catalog.resolve("kitchen-hybrid", capabilities)
        call("POST", api.url + "/ego/control", {"action": "acquire", "owner": "operator", "skillSession":
             {**scope, "skillConfigId": config["id"], "revision": config["revision"], "instruction": "hold pose"}})
        scope["implementationId"] = "xiaomi_kitchen_policy"
        first = {**scope, "segmentId": "hold", "instruction": "hold pose"}
        job = call("POST", f"{endpoint}/run", first)["jobId"]
        assert call("POST", f"{endpoint}/run", first)["jobId"] == job
        end = wait_job(api, job, "parent", "session", host.pump)
        assert end["state"] == "returned" and end["executedFrames"] == 2, end
        assert set(requests[0]) == {"instruction", "states", "images"}
        assert len(requests[0]["states"]) == 4 and len(requests[0]["states"][0]) == 14
        assert len(requests[0]["images"][0]) == 3
        invalid = {**scope, "segmentId": "invalid", "instruction": "invalid model output"}
        invalid_job = call("POST", f"{endpoint}/run", invalid)["jobId"]
        end = wait_job(api, invalid_job, "parent", "session", host.pump)
        assert end["state"] == "failed" and end["executedFrames"] == 0, end
        assert rt.link.motion_status()["state"] == "ready"
        late = {**scope, "segmentId": "late", "instruction": "wait for cancellation"}
        job = call("POST", f"{endpoint}/run", late)["jobId"]
        deadline = time.monotonic() + 10
        while not entered.wait(.05) and time.monotonic() < deadline:
            host.pump()
        assert entered.is_set()
        rt.stop_motion(task_id="parent")
        end = wait_job(api, job, "parent", "session", host.pump)
        stopped_at = host.sim.step_count
        resume.set()
        assert end["state"] == "cancelled" and end["executedFrames"] == 0, end
        assert rt.link.motion_status()["state"] == "held"
        assert host.sim.step_count == stopped_at
    finally:
        resume.set()
        api.stop()
        rt.stop()
        host.stop()
        bridge.stop()


def test_configured_task_rejects_hidden_implementations_rebinding_and_unscoped_receipts(g1):
    rt, api, scope = g1
    capabilities = call("GET", f"{api.url}/ego/control?taskId=parent&sessionId=session")["capabilities"]
    assert "g1_fixed" in {item["implementationId"] for item in capabilities["configuredSkills"]}
    for override in ({"sessionId": "another"}, {"implementationId": "g1_internvla"}, {"taskId": "another"}):
        with pytest.raises(HttpError):
            call("POST", f"{api.url}/ego/policy/run", {**scope, "segmentId": "denied", "instruction": "hold", **override})
    original = rt.skill_sessions["parent"]
    base = {**scope, "skillConfigId": original["config"]["id"], "revision": original["config"]["revision"],
            "instruction": original["instruction"], "context": original["context"]}
    for override in ({"revision": "changed"}, {"sessionId": "another"}):
        with pytest.raises(HttpError):
            call("POST", f"{api.url}/ego/control", {"owner": "operator", "action": "acquire", "skillSession": base | override})
    receipt = {"id": "external", "skill": "navigate", "expiresAt": 1000, "feasible": True}
    rt.receipts["external"] = receipt
    with pytest.raises(PermissionError, match="different task or session"):
        rt.run("external", owner="operator", task_id="parent")
    receipt["skill"] = "hidden_action"
    with pytest.raises(PermissionError, match="未开放"):
        rt.run("external", owner="operator", task_id="parent")
    assert not rt.policy.jobs and not receipt.get("used")
