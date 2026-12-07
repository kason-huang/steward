"""Ego API: the robot-local HTTP interface the Ego Harness tools call.

Every response is derived from the Ego-State and the robot's own receipts and jobs. A client may
take exclusive control (``/ego/control``); skill and explore requests then carry ``owner``.
``/ego/view`` sets the camera, rate and size of the rendered Ego-State view and
``/ego/view/frame`` returns its newest frame (``204`` when none is newer than ``after``).
Most requests that change the robot's state are applied at a world instant and recorded with its
time (``/ego/inputs``); :func:`replay` reapplies the recorded inputs at those times.
Face matching records and releases its observation snapshot before pure correlation; its input
record therefore does not signal calculation completion. Peer disconnect cancels correlation
between pieces/rotations; snapshot acquisition still completes at its scheduled world instant.
"""

from __future__ import annotations

from steward.assembly_profile import enabled as _assembly_enabled


from concurrent.futures import CancelledError

from steward.ego.identity import EgoIdentity
from steward.authoring.imported_kitchens import PANDAOMRON
from steward.ego.runtime import EgoRuntime
from steward.ego.skill_catalog import PUBLIC_SKILLS
from steward.ego.s0 import ORIENTATION_TOLERANCE_RAD, POSITION_TOLERANCE_M
if _assembly_enabled():
    from steward.ego.public import public_json
from steward.net import NO_CONTENT, CancellableHandler, HttpError, JsonServer
from steward.viewloop import ViewSettings, frame_response


_DIRECT_BODY_ROUTE = ("POST", "/ego/body/command")
_S0_TOOL_ROUTES = {
    "body_stop": ("control", ("POST", "/skill/stop")),
    "ego_motion_status": ("read", ("GET", "/ego/motion")),
    "ego_gripper_pose": ("read", ("GET", "/ego/gripper/pose")),
}


def _s0_tools(routes: dict, runtime: EgoRuntime) -> dict[str, str]:
    tools = {name: access for name, (access, route) in _S0_TOOL_ROUTES.items() if route in routes}
    if runtime.body_id == "agibot-g1":
        tools.update({name: "read" for name, route in {
            "ego_capture_cameras": ("POST", "/ego/cameras/capture"),
            "ego_camera_calibration": ("GET", "/ego/cameras/calibration"),
            "ego_observe": ("POST", "/ego/observe"),
        }.items() if route in routes})
    if _DIRECT_BODY_ROUTE in routes and runtime.body_control is not None:
        tools.update(dict.fromkeys(runtime.body_control.tools, "control"))
    return tools


def _capabilities(routes: dict, runtime: EgoRuntime) -> dict:
    tools = _s0_tools(routes, runtime)
    result = {**runtime.describe_body(), "s0Tools": tools, "skillStatus": ("GET", "/skill/status") in routes}
    if "body_execute_rab_actions" in tools:
        identity = runtime.link.identity()
        if "rabTimingIssue" in identity:
            result["rabTimingIssue"] = identity["rabTimingIssue"]
        if "rabTimingIssue" not in identity or identity["rabTimingIssue"] is not None:
            del tools["body_execute_rab_actions"]
        elif runtime.policy.configs:
            result["policyConfigurations"] = runtime.policy.catalog()
    if "body_set_pose" in tools:
        result["tcp"] = {"frame": "base", "baseAxes": "x_forward_y_left_z_up", "toolTipAxis": "+z",
                         "positionUnit": "m", "orientationOrder": "wxyz",
                         "positionToleranceM": POSITION_TOLERANCE_M,
                         "orientationToleranceRad": ORIENTATION_TOLERANCE_RAD}
    if runtime.body_id == PANDAOMRON and not runtime.link.identity().get("pandaomronTimingIssue", True):
        result["policyConfigurations"] = runtime.policy.catalog()
    return result


# Reads, live motion/protection calls and waits stay outside the recorded world inputs.
UNRECORDED = frozenset({
    ("GET", "/ego/state"), ("GET", "/ego/control"), ("GET", "/ego/alerts"), ("GET", "/ego/dropped"), ("GET", "/ego/view"),
    ("POST", "/ego/view"),
    ("GET", "/ego/segmentation"),
    ("GET", "/ego/localization"),
    ("GET", "/ego/localization/preview"),
    ("GET", "/ego/view/frame"), ("GET", "/ego/plan"), ("GET", "/ego/receipt"), ("GET", "/skill/status"),
    ("POST", "/skill/wait"), ("POST", "/clock/sleep"), ("GET", "/ego/inputs"),
    # S0 protection and reads must work even when an input pins the world clock.
    ("POST", "/skill/stop"), ("GET", "/ego/motion"), ("POST", "/ego/motion/resume"),
    ("POST", "/ego/intent/revise"),
    # Direct S0 commands wait for live encoders; they cannot pin the simulated clock.
    _DIRECT_BODY_ROUTE, ("GET", "/ego/rab/contract"), ("GET", "/ego/rab/observation"),
    ("GET", "/ego/events"),
    ("GET", "/ego/verifications"),
})


def ego_api(runtime: EgoRuntime, port: int = 0, bind_wait_s: float = 0.0, *,
            robot_identity: dict | None = None) -> JsonServer:
    """Serve an Ego Runtime and advertise its capabilities when its robot identity is known."""
    def guarded(route, fn):
        def wrapped(q, b):
            try:
                return fn(q, b or {})
            except HttpError:
                raise
            except CancelledError:
                raise
            except KeyError as exc:
                raise HttpError(404, str(exc).strip("'")) from None
            except (PermissionError, RuntimeError, ValueError) as exc:
                raise HttpError(409, str(exc)) from None
            except Exception as exc:  # noqa: BLE001 - reported to the operator, then to the caller as 500
                runtime.alert(f"Ego API {route[0]} {route[1]} 出现异常：{type(exc).__name__}: {exc}", "api")
                raise HttpError(500, f"{type(exc).__name__}: {exc}") from None
        return wrapped

    def recorded(route, fn):
        if route in UNRECORDED:
            return fn
        method, path = route
        return lambda q, b: runtime.apply({"method": method, "path": path, "query": q, "body": b}, lambda: fn(q, b))

    routes = _routes(runtime)
    if _DIRECT_BODY_ROUTE in routes and runtime.body_id == "agibot-g1":
        routes[("GET", "/ego/rab/contract")] = lambda q, b: runtime.rab_contract()
        routes[("GET", "/ego/rab/observation")] = lambda q, b: runtime.rab_observation()
    handlers = {k: guarded(k, recorded(k, v)) for k, v in routes.items()}
    if ("GET", "/ego/rab/contract") in routes or runtime.body_id == PANDAOMRON:
        # Async jobs and scoped status must not pin/advance the World input clock.
        policy_routes = {
            ("POST", "/ego/policy/run"): lambda q, b: runtime.policy.run(b),
            ("GET", "/ego/policy/status"): lambda q, b: runtime.policy.status(q["job"], q["sessionId"], q["taskId"]),
        }
        handlers.update({route: guarded(route, fn) for route, fn in policy_routes.items()})
    match_route = ("POST", "/ego/match-face")

    def match(q, b, cancelled):
        def run(q, b):
            snapshot = runtime.apply({"method": "POST", "path": "/ego/match-face", "query": q, "body": b},
                                     lambda: runtime.prepare_face_match(b.get("entities"), b["reference"], int(b.get("px", 24))))
            return runtime.compute_face_match(snapshot, cancelled)
        return guarded(match_route, run)(q, b)

    handlers[match_route] = CancellableHandler(match)
    if _DIRECT_BODY_ROUTE in routes:
        def direct_body(q, b, cancelled):
            return guarded(_DIRECT_BODY_ROUTE, lambda _, body: runtime.direct_body(body, cancelled))(q, b)

        handlers[_DIRECT_BODY_ROUTE] = CancellableHandler(direct_body)

    if robot_identity is not None:
        model = runtime.estimator.robot_model
        sensors = {sensor["id"] for link in model["body"]["links"] for sensor in link.get("sensors", [])}
        identity = EgoIdentity.create(robot_identity["robotId"], robot_identity["embodiment"],
                                      skills=tuple(runtime.available_skills()), arms=runtime.selectable_arms,
                                      fixed_base=getattr(runtime, "fixed_base", False),
                                      fixed_heading=getattr(runtime, "fixed_heading", False),
                                      head_recording="head_camera" in sensors and ("POST", "/ego/rgb/record/start") in routes,
                                      prediction=("POST", "/ego/predict") in routes)
        identity.add_routes(handlers)
    if _assembly_enabled():
        import json
        import sys
        print('STEWARD_EGO_INTERFACE ' + json.dumps({
            'profile': 'toy', 'module': __file__,
            'runtimeModule': sys.modules[EgoRuntime.__module__].__file__,
            'skills': PUBLIC_SKILLS,
            'routes': sorted(f'{method} {path}' for method, path in handlers),
        }), file=sys.stderr)
        return JsonServer(handlers, port=port, name="ego-api",
                          bind_wait_s=bind_wait_s, json_view=public_json)
    else:
        return JsonServer(handlers, port=port, name="ego-api",
                          bind_wait_s=bind_wait_s)


def replay(runtime: EgoRuntime, inputs: list[dict]) -> None:
    """Apply recorded Ego API requests (:attr:`EgoRuntime.inputs`) again, each at its recorded world
    time. With the same scenario, seed and phase, the runtime started at the same world time and the
    first request armed before the world runs on (``runtime.link.arm("input", inputs[0]["t"], rank=1)``),
    the run repeats exactly, at any speed."""
    routes = _routes(runtime)
    for i, request in enumerate(inputs):
        fn = routes[(request["method"], request["path"])]
        then = inputs[i + 1]["t"] if i + 1 < len(inputs) else None
        try:
            runtime.apply({k: request[k] for k in ("method", "path", "query", "body")},
                          lambda: fn(request["query"], request["body"] or {}), at=request["t"], then=then)
        except Exception:  # noqa: BLE001 - the request failed when it was recorded too; its effects are what count
            pass


def _routes(runtime: EgoRuntime) -> dict:
    def report(b):
        message = str(b.get("message", "")).strip()
        if not message:
            raise ValueError("an alert needs a message")
        return runtime.alert(message, str(b.get("source", "agent")), str(b.get("level", "blocked")),
                             goal=str(b.get("goal") or ""), step=str(b.get("step") or ""),
                             diagnosis=str(b.get("diagnosis") or ""))

    def image_view(q, *, viewing=False):
        session = q.get("session")
        view = runtime.view if session is None else runtime.console_views.get(session, viewing=viewing)
        if view is None:
            raise HttpError(409, "the ego view is not configured; POST /ego/view first")
        return view

    def set_view(q, body):
        settings = ViewSettings.parse(body)
        session = q.get("session")
        if session is None:
            return runtime.view.configure(settings)
        return runtime.console_views.configure(session, settings).status()

    def view_frame(q):
        view = image_view(q, viewing=True)
        frame = view.latest(int(q["after"]) if q.get("after") else None)
        if frame is not None:
            return frame_response(frame, view.status())
        status = view.status()
        if status["settings"] is None:
            raise HttpError(409, "the ego view is not configured; POST /ego/view first")
        if status["error"] and status["frame"] is None:
            raise HttpError(503, f"the ego view cannot render: {status['error']}")
        return NO_CONTENT

    def read_control(q):
        caps = _capabilities(routes, runtime)
        if "sessionId" in q:
            caps = runtime.task_capabilities(q.get("taskId"), q["sessionId"], caps)
        return {**runtime.control(), "capabilities": caps}

    def control(b):
        if b.get("action") == "acquire":
            if "skillSession" in b:
                return runtime.acquire_skill_session(b["owner"], b["skillSession"], _capabilities(routes, runtime))
            return runtime.acquire_control(b.get("owner", ""))
        if b.get("action") == "release":
            return runtime.release_control(b.get("owner", ""))
        raise ValueError("action must be acquire or release")

    if _assembly_enabled():
        routes = {
            ("GET", "/ego/localization"): lambda q, b: runtime.localization_status(),
            ("GET", "/ego/localization/preview"): lambda q, b: runtime.localization_preview(q.get("episode"), q.get("version")),
            ("GET", "/ego/segmentation"): lambda q, b: {
                "active": runtime.perception_mode == "rgbd-segmenter",
                "error": runtime.segmentation["lastError"],
                "frame": (runtime.segmentation_preview.latest(q.get("camera", "head_camera"), q.get("after"))
                          if runtime.perception_mode == "rgbd-segmenter" else None)},
            ("GET", "/ego/summary"): lambda q, b: runtime.summary(),
            ("GET", "/ego/state"): lambda q, b: runtime.ego_state().to_dict(),
            ("GET", "/ego/query"): lambda q, b: {"objects": runtime.query(
                q.get("category"), q.get("near"), float(q["radius"]) if "radius" in q else None)},
            ("POST", "/ego/observe"): lambda q, b: runtime.observe(),
            ("POST", "/ego/cameras/capture"): lambda q, b: runtime.capture_cameras(),
            ("GET", "/ego/cameras/calibration"): lambda q, b: runtime.camera_calibration(),
            ("GET", "/ego/gripper/pose"): lambda q, b: runtime.gripper_pose(q.get("arm")),
            ("POST", "/ego/rgb/record/start"): lambda q, b: runtime.link.rgb_recording_start(b),
            ("GET", "/ego/rgb/record/status"): lambda q, b: runtime.link.rgb_recording_status(q["recording_id"]),
            ("POST", "/ego/rgb/record/stop"): lambda q, b: runtime.link.rgb_recording_stop(b["recording_id"], b.get("cancel", False)),
            ("POST", "/ego/rgb/record/export"): lambda q, b: runtime.recording_evidence(b["recording_id"]),
            ("POST", "/ego/rgb/prepare-novelanything"): lambda q, b: runtime.prepare_novelanything(b["recording_id"], b.get("num_source_views")),
            ("POST", "/ego/explore"): lambda q, b: runtime.explore(
                b.get("owner"), b.get("intentRevision"), task_id=b.get("taskId"), timeout_s=b.get("timeoutS", 120.)),
            ("GET", "/ego/control"): lambda q, b: {**read_control(q), "assemblyProfile": "toy"},
            ("GET", "/ego/alerts"): lambda q, b: runtime.alerts_view(),
            ("GET", "/ego/dropped"): lambda q, b: {"dropped": runtime.dropped()},
            ("POST", "/ego/alert"): lambda q, b: report(b),
            ("POST", "/ego/alerts/ack"): lambda q, b: runtime.acknowledge(b.get("id")),
            ("GET", "/ego/view"): lambda q, b: image_view(q).status(),
            ("POST", "/ego/view"): set_view,
            ("GET", "/ego/view/frame"): lambda q, b: view_frame(q),
            ("GET", "/ego/plan"): lambda q, b: runtime.plan_view(int(q.get("since", 0))) | {
                "availableS0Tools": _s0_tools(routes, runtime)},
            ("POST", "/ego/plan"): lambda q, b: runtime.set_plan(b),
            ("POST", "/ego/control"): lambda q, b: control(b),
            ("POST", "/ego/predict"): lambda q, b: runtime.predict_for_task(b),
            ("POST", "/ego/annotate"): lambda q, b: runtime.annotate(b),
            ("POST", "/ego/stage-protect"): lambda q, b: runtime.stage_protect(b),
            ("POST", "/ego/forget"): lambda q, b: runtime.forget(b),
            ("POST", "/ego/candidates"): lambda q, b: runtime.candidates(b),
            ("POST", "/ego/reflect"): lambda q, b: runtime.reflect(b),
            ("POST", "/ego/inspect"): lambda q, b: runtime.inspect(b["entity"], int(b.get("px", 24))),
            ("POST", "/ego/match-face"): lambda q, b: runtime.match_face(b.get("entities"), b["reference"], int(b.get("px", 24))),
            ("GET", "/ego/receipt"): lambda q, b: runtime.receipt(q["id"]),
            ("POST", "/skill/run"): lambda q, b: runtime.run(
                b["receipt"], b.get("owner"), b.get("intentRevision"),
                task_id=b.get("taskId"), notify_completion=b.get("notifyCompletion") is True),
            ("GET", "/skill/status"): lambda q, b: (
                runtime.job_for_receipt(q["receipt"]) if "receipt" in q else runtime.job(q["job"])),
            ("POST", "/skill/wait"): lambda q, b: runtime.wait(b["job"], float(b.get("timeoutS", 120))),
            ("POST", "/skill/stop"): lambda q, b: runtime.stop_motion(
                owner=b.get("owner"), intent_revision=b.get("intentRevision"), task_id=b.get("taskId"),
                hold_during_handoff=b.get("holdDuringHandoff") is True),
            ("GET", "/ego/motion"): lambda q, b: runtime.link.motion_status(),
            ("GET", "/ego/events"): lambda q, b: runtime.monitor.events(int(q.get("since", 0))),
            ("POST", "/ego/verify-placement"): lambda q, b: runtime.verify_placement(
                b["job"], b["goal"], b.get("owner"), b.get("intentRevision")),
            ("GET", "/ego/verifications"): lambda q, b: {"records": list(runtime.verifications)},
            ("POST", "/ego/motion/resume"): lambda q, b: runtime.resume_motion(b["epoch"], b.get("owner")),
            ("POST", "/ego/intent/revise"): lambda q, b: runtime.revise_intent(b["owner"], b["instruction"]),
            ("POST", "/clock/sleep"): lambda q, b: {"t": runtime.link.sleep(float(b["seconds"]))},
            ("GET", "/ego/inputs"): lambda q, b: {"inputs": runtime.inputs},
        }
        return routes
    routes = {
        ("GET", "/ego/localization"): lambda q, b: runtime.localization_status(),
        ("GET", "/ego/localization/preview"): lambda q, b: runtime.localization_preview(q.get("episode"), q.get("version")),
        ("GET", "/ego/segmentation"): lambda q, b: {
            "active": runtime.perception_mode == "rgbd-segmenter",
            "error": runtime.segmentation["lastError"],
            "frame": (runtime.segmentation_preview.latest(q.get("camera", "head_camera"), q.get("after"))
                      if runtime.perception_mode == "rgbd-segmenter" else None)},
        ("GET", "/ego/summary"): lambda q, b: runtime.summary(),
        ("GET", "/ego/state"): lambda q, b: runtime.ego_state().to_dict(),
        ("GET", "/ego/query"): lambda q, b: {"objects": runtime.query(
            q.get("category"), q.get("near"), float(q["radius"]) if "radius" in q else None)},
        ("POST", "/ego/observe"): lambda q, b: runtime.observe(),
        ("POST", "/ego/cameras/capture"): lambda q, b: runtime.capture_cameras(),
        ("GET", "/ego/cameras/calibration"): lambda q, b: runtime.camera_calibration(),
        ("GET", "/ego/gripper/pose"): lambda q, b: runtime.gripper_pose(q.get("arm")),
        ("POST", "/ego/rgb/record/start"): lambda q, b: runtime.link.rgb_recording_start(b),
        ("GET", "/ego/rgb/record/status"): lambda q, b: runtime.link.rgb_recording_status(q["recording_id"]),
        ("POST", "/ego/rgb/record/stop"): lambda q, b: runtime.link.rgb_recording_stop(b["recording_id"], b.get("cancel", False)),
        ("POST", "/ego/rgb/record/export"): lambda q, b: runtime.recording_evidence(b["recording_id"]),
        ("POST", "/ego/rgb/prepare-novelanything"): lambda q, b: runtime.prepare_novelanything(b["recording_id"], b.get("num_source_views")),
        ("POST", "/ego/explore"): lambda q, b: runtime.explore(
            b.get("owner"), b.get("intentRevision"), task_id=b.get("taskId")),
        ("GET", "/ego/control"): lambda q, b: read_control(q),
        ("GET", "/ego/alerts"): lambda q, b: runtime.alerts_view(),
        ("GET", "/ego/dropped"): lambda q, b: {"dropped": runtime.dropped()},
        ("POST", "/ego/alert"): lambda q, b: report(b),
        ("POST", "/ego/alerts/ack"): lambda q, b: runtime.acknowledge(b.get("id")),
        ("GET", "/ego/view"): lambda q, b: image_view(q).status(),
        ("POST", "/ego/view"): set_view,
        ("GET", "/ego/view/frame"): lambda q, b: view_frame(q),
        ("GET", "/ego/plan"): lambda q, b: runtime.plan_view(int(q.get("since", 0))) | {
            "availableS0Tools": _s0_tools(routes, runtime)},
        ("POST", "/ego/plan"): lambda q, b: runtime.set_plan(b),
        ("POST", "/ego/control"): lambda q, b: control(b),
        ("POST", "/ego/predict"): lambda q, b: runtime.predict_for_task(b),
        ("POST", "/ego/annotate"): lambda q, b: runtime.annotate(b),
        ("POST", "/ego/stage-protect"): lambda q, b: runtime.stage_protect(b),
        ("POST", "/ego/forget"): lambda q, b: runtime.forget(b),
        ("POST", "/ego/candidates"): lambda q, b: runtime.candidates(b),
        ("POST", "/ego/reflect"): lambda q, b: runtime.reflect(b),
        ("POST", "/ego/inspect"): lambda q, b: runtime.inspect(b["entity"], int(b.get("px", 24))),
        ("POST", "/ego/screw-holes"): lambda q, b: runtime.screw_holes(b["entity"]),
        ("POST", "/ego/match-face"): lambda q, b: runtime.match_face(b.get("entities"), b["reference"], int(b.get("px", 24))),
        ("GET", "/ego/receipt"): lambda q, b: runtime.receipt(q["id"]),
        ("POST", "/skill/run"): lambda q, b: runtime.run(
            b["receipt"], b.get("owner"), b.get("intentRevision"),
            task_id=b.get("taskId"), notify_completion=b.get("notifyCompletion") is True),
        ("GET", "/skill/status"): lambda q, b: (
            runtime.job_for_receipt(q["receipt"]) if "receipt" in q else runtime.job(q["job"])),
        ("POST", "/skill/wait"): lambda q, b: runtime.wait(b["job"], float(b.get("timeoutS", 120))),
        ("POST", "/skill/stop"): lambda q, b: runtime.stop_motion(
            owner=b.get("owner"), intent_revision=b.get("intentRevision"), task_id=b.get("taskId"),
            hold_during_handoff=b.get("holdDuringHandoff") is True),
        ("GET", "/ego/motion"): lambda q, b: runtime.link.motion_status(),
        ("GET", "/ego/events"): lambda q, b: runtime.monitor.events(int(q.get("since", 0))),
        ("POST", "/ego/verify-placement"): lambda q, b: runtime.verify_placement(
            b["job"], b["goal"], b.get("owner"), b.get("intentRevision")),
        ("GET", "/ego/verifications"): lambda q, b: {"records": list(runtime.verifications)},
        ("POST", "/ego/motion/resume"): lambda q, b: runtime.resume_motion(b["epoch"], b.get("owner")),
        ("POST", "/ego/intent/revise"): lambda q, b: runtime.revise_intent(b["owner"], b["instruction"]),
        ("POST", "/clock/sleep"): lambda q, b: {"t": runtime.link.sleep(float(b["seconds"]))},
        ("GET", "/ego/inputs"): lambda q, b: {"inputs": runtime.inputs},
    }
    if runtime.body_control is not None:
        routes[_DIRECT_BODY_ROUTE] = lambda q, b: runtime.direct_body(b, lambda: False)
    return routes
