"""Operator chat: World Harness and Ego Harness turns, and exclusive robot control."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
import zstandard

from steward.assets.generators import steward_bot
from steward.authoring.robot_tests import ROBOT_TESTS
from steward.authoring.service import AuthoringService
from steward.ego.identity import EgoIdentity, EgoTarget
from steward.ego.monitor import MonitorConfig
from steward.ego.runtime import EgoRuntime, RobotLink, RuntimeConfig
from steward.ego.server import ego_api
from steward.ego.skill_catalog import PUBLIC_SKILLS
from steward.net import HttpError, JsonServer, call
from steward.world.chat import ChatConfig, HarnessChat, capabilities_digest, robot_brief
from steward.world.server import StewardHost

EVENTS = [
    {"type": "session", "sessionId": "session-1"},
    {"type": "tool_call", "callId": "c1", "tool": "some_tool", "input": {"action": "x"}},
    {"type": "tool_result", "callId": "c1", "status": "completed", "result": "{\"ok\": true}"},
    {"type": "text", "text": "完成"},
    {"type": "final", "sessionId": "session-1", "text": "完成"},
]


def _launcher(tmp_path, body: str) -> Path:
    """An executable stand-in for the DSH launcher that runs the Python ``body``: a sh wrapper, or on
    Windows a cmd wrapper as npm generates there."""
    script = tmp_path / "fake_dsh.py"
    script.write_text("import os, shutil, sys, time\n" + body, encoding="utf-8")
    if os.name == "nt":
        launcher = tmp_path / "dsh.CMD"
        launcher.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        launcher = tmp_path / "dsh"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    return launcher


def _fake_dsh(tmp_path):
    """A stand-in launcher that records argv, stdin and the patch overlay, then prints run events."""
    lines = "\n".join(json.dumps(e, ensure_ascii=False) for e in EVENTS)
    return _launcher(tmp_path, (
        "home = os.environ['DSH_HOME']\n"
        "args = sys.argv[1:]\n"
        "if '--patch' in args:\n"
        "    shutil.copy(args[args.index('--patch') + 1], os.path.join(home, 'patch.yml'))\n"
        "with open(os.path.join(home, 'argv'), 'a', encoding='utf-8') as fh:\n"
        "    fh.write(''.join(a + '\\n' for a in args) + '\\n')\n"
        "with open(os.path.join(home, 'stdin'), 'w', encoding='utf-8') as fh:\n"
        "    fh.write(sys.stdin.buffer.read().decode('utf-8'))\n"
        "with open(os.path.join(home, 'cwd'), 'w', encoding='utf-8') as fh:\n"
        "    fh.write(os.getcwd())\n"
        f"sys.stdout.buffer.write({lines!r}.encode('utf-8') + b'\\n')\n"))


def _home(tmp_path, name: str, profile: str):
    home = tmp_path / name
    (home / "profiles" / profile).mkdir(parents=True)
    return home


def _wait_idle(chat: HarnessChat, key: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while chat.agents[key].busy and time.time() < deadline:
        time.sleep(0.02)
    assert not chat.agents[key].busy


def test_a_robot_ego_api_answering_an_unexpected_shape_does_not_break_the_chat_state(tmp_path):
    """The console polls /console/chat continuously; a malformed robot answer must be absorbed.

    Only "active" is read from /ego/alerts, and any answer without it (an older or different
    Ego API, a proxy error page) raised out of the poll and took the whole chat endpoint down.
    """
    api = JsonServer({("GET", "/ego/alerts"): lambda q, b: {"alerts": []}}).start()
    try:
        robot = _home(tmp_path, "robot-1", "ego")
        chat = HarnessChat(ChatConfig(dsh=_fake_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                      robot_home=robot, ego_api=api.url),
                           lambda: "http://127.0.0.1:7999")
        state = chat.state()
        assert state["agents"]["robot"]["alerts"] == []
    finally:
        api.stop()


def test_world_chat_keeps_its_session_and_targets_this_hosts_wca(tmp_path):
    world = _home(tmp_path, "world", "world-task")
    chat = HarnessChat(ChatConfig(dsh=_fake_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env", world_home=world),
                       lambda: "http://127.0.0.1:7999")
    chat.send("world", "把杯子放到桌子上")
    _wait_idle(chat, "world")
    chat.send("world", "再放回去")
    _wait_idle(chat, "world")
    state = chat.state()
    assert [m["role"] for m in state["messages"]] == ["user", "tool", "assistant", "user", "tool", "assistant"]
    assert {m["agent"] for m in state["messages"]} == {"world"}
    assert state["messages"][1]["status"] == "completed" and state["agents"]["world"]["sessionId"] == "session-1"
    turns = (world / "argv").read_text(encoding="utf-8").split("\n\n")
    assert "--session-id" not in turns[0] and "--session-id\nsession-1" in turns[1]
    assert "http://127.0.0.1:7999" in (world / "patch.yml").read_text(encoding="utf-8")
    assert (world / "stdin").read_text(encoding="utf-8").startswith("操作员请求：")
    assert chat.state(since=state["messages"][-1]["id"])["messages"] == []
    assert not state["agents"]["robot"]["available"]


def test_console_catalogue_matches_the_tools_reported_by_the_robot_session(tmp_path):
    plan = {"body": "test-body", "availableSkills": ["pick", "place", "look_around"],
            "availableS0Tools": {"body_stop": "control", "ego_motion_status": "read", "ego_gripper_pose": "read",
                                 "body_set_joints": "control", "body_set_gripper": "control"}}
    api = JsonServer({("GET", "/ego/plan"): lambda q, b: plan,
                      ("GET", "/ego/control"): lambda q, b: {"capabilities": {"body": plan["body"], "skills": plan["availableSkills"]}}}).start()
    try:
        home = _home(tmp_path, "robot-1", "ego")
        log = home / "sessions/workspace/session-1/session.v4.jsonl.zstd"
        log.parent.mkdir(parents=True)
        row = {"type": "tool/ptc-dispatch-start", "data": {
            "rootCallId": "root", "subCallId": "child", "name": "ego_predict",
            "arguments": {"skill": "pick"},
        }}
        log.write_bytes(zstandard.ZstdCompressor().compress((json.dumps(row) + "\n").encode()))
        event = {"type": "steward_tool_catalog", "sessionId": "session-1",
                 "tools": ["run_code", "ego_predict", "skill_run", "ego_explore",
                           "body_stop", "ego_motion_status", "body_set_joints", "body_set_gripper", "body_resume"],
                 "predictSkills": ["pick", "navigate"], "readOnly": True}
        events = [
            {"type": "session", "sessionId": "session-1"},
            event,
            {**event, "sessionId": "child-session", "tools": [], "readOnly": False},
        ]
        launcher = _launcher(tmp_path,
                             f"assert os.environ['STEWARD_CONSOLE_SESSION_TOOLS'] == '1'\n"
                             f"sys.stdin.read()\nprint({chr(10).join(map(json.dumps, events))!r})\n")
        chat = HarnessChat(ChatConfig(dsh=launcher, cwd=tmp_path, env_file=tmp_path / ".env",
                                      robot_home=home, ego_api=api.url), lambda: "unused")
        chat.agents["robot"].before_turn = None
        chat.agents["robot"].after_turn = None
        assert chat.state()["agents"]["robot"]["sessionTools"] is None
        assert chat.state()["agents"]["robot"]["sessionSkills"] is None
        assert chat.state()["agents"]["robot"]["sessionPredictionSkills"] is None
        chat.send("robot", "观察")
        _wait_idle(chat, "robot")
        robot = chat.state()["agents"]["robot"]
        assert robot["skillCalls"] == [
            {"level": "S1", "tool": "ego_predict", "action": "predict", "status": "started", "name": "pick",
             "arguments": '{"skill":"pick"}'},
        ]
        with pytest.raises(HttpError) as stale_call:
            chat.skill_arguments("other-session", "arbitrary-call")
        assert stale_call.value.status == 404
        assert robot["sessionTools"] == sorted(event["tools"])
        assert robot["sessionSkills"] == ["pick", "look_around"]
        assert robot["sessionPredictionSkills"] == ["pick"]
        assert robot["profile"] == "ego" and robot["readOnly"]
        assert robot["sessionS0Tools"] == [{"name": "body_stop", "enabled": False},
                                           {"name": "ego_motion_status", "enabled": True},
                                           {"name": "body_set_joints", "enabled": False},
                                           {"name": "body_set_gripper", "enabled": False}]

        event.update(tools=["run_code", "ego_predict", "body_stop", "ego_gripper_pose", "body_set_joints"], readOnly=False)
        _launcher(tmp_path, f"sys.stdin.read()\nprint({json.dumps(event)!r})\n")
        chat.send("robot", "再看一下")
        _wait_idle(chat, "robot")
        robot = chat.state()["agents"]["robot"]
        assert robot["sessionTools"] == sorted(event["tools"])
        assert robot["sessionSkills"] == []
        assert robot["sessionPredictionSkills"] == ["pick"]
        assert robot["sessionS0Tools"] == [{"name": "body_stop", "enabled": True},
                                           {"name": "ego_gripper_pose", "enabled": True},
                                           {"name": "body_set_joints", "enabled": True}]
        first_turn = robot["sessionToolTurnId"]
        packet = {**event, "tools": ["run_code", "ego_predict", "new_perception"],
                  "predictSkills": ["place"], "groups": {"new_perception": "perception", "omitted": "direct"},
                  "invocation": "ptc"}
        stale = {**packet, "turnId": first_turn, "tools": []}
        _launcher(tmp_path, f"sys.stdin.read()\n"
                  f"import json\npacket = {packet!r}\npacket['turnId'] = os.environ['STEWARD_CONSOLE_TURN_ID']\n"
                  f"print(json.dumps(packet))\nprint({json.dumps(stale)!r})\nprint(json.dumps(packet))\n")
        chat.send("robot", "查看本轮工具")
        _wait_idle(chat, "robot")
        robot = chat.state()["agents"]["robot"]
        assert robot["sessionToolTurnId"] != first_turn
        assert robot["sessionToolGroups"] == {"new_perception": "perception"}
        assert robot["sessionToolInvocation"] == "ptc"
        assert robot["sessionTools"] == sorted(packet["tools"])

        event.update(tools=["ego_predict", "skill_run"], readOnly=True)
        for fields, prediction_skills, execution_skills in [
            ({}, None, []),
            ({"predictSkills": None}, None, ["pick", "place"]),
            ({"predictSkills": []}, [], []),
            ({"predictSkills": ["place"], "tools": ["ego_predict"]}, ["place"], []),
            ({"predictSkills": ["place"], "tools": ["skill_run"]}, [], []),
        ]:
            packet = {k: v for k, v in event.items() if k != "predictSkills"} | fields
            _launcher(tmp_path, f"sys.stdin.read()\nprint({json.dumps(packet)!r})\n")
            chat.send("robot", "检查当前目录")
            _wait_idle(chat, "robot")
            robot = chat.state()["agents"]["robot"]
            assert robot["sessionPredictionSkills"] == prediction_skills
            assert robot["sessionSkills"] == execution_skills
        identity = EgoIdentity.create("w:robot-1", "xlerobot", skills=("pick",))
        identity.add_routes(api.routes)
        chat.bind_robot(EgoTarget(api.url, identity))
        changed = chat.state()["agents"]["robot"]
        assert changed["sessionTools"] is None
        assert changed["sessionToolTurnId"] is None
        chat.reset("robot")
        assert chat.state()["agents"]["robot"]["sessionTools"] is None
        assert chat.state()["agents"]["robot"]["sessionSkills"] is None
        assert chat.state()["agents"]["robot"]["sessionPredictionSkills"] is None
        assert chat.state()["agents"]["robot"]["sessionS0Tools"] is None
    finally:
        api.stop()


def test_robot_chat_takes_control_for_the_turn_and_gives_it_back(tmp_path):
    robot = _home(tmp_path, "robot-1", "ego")
    library = robot / "steward-capabilities"
    library.mkdir()
    (library / "flip_flat_objects_face_up.json").write_text(json.dumps({
        "name": "flip_flat_objects_face_up", "layer": "skill", "status": "verified",
        "description": "Inspects flat objects and flips face-down ones picture side up.",
        "requires": "Flat object in view.", "ensures": "Picture side up.",
        "version": 2, "parameters": {"target": "Object ID from the current observation."},
        "code": ("// tools.fake()\nawait tools.ego_state({}); await tools['skill_run']({});"
                 "await tools.ego_predict({target, skill: 'pick'});"
                 "await tools['ego_predict']({other: {skill: 'fake'}, 'skill': /* next */ 'place'});"
                 "await tools.ego_predict({skill: 'pick'}); await tools.ego_predict({skill: args.skill});"
                 "await tools.ego_state({}); return 'private code tools.fake()'"),
    }), encoding="utf-8")
    (library / "invalid.json").write_text("[]", encoding="utf-8")
    calls = []

    def control(q, b):
        calls.append(b["action"])
        assert b["owner"] == "operator"
        return {"owner": "operator" if b["action"] == "acquire" else None}

    identity = EgoIdentity.create("w:robot-1", "steward-bot", skills=PUBLIC_SKILLS,
                                  head_recording=True, prediction=True)
    routes = {("POST", "/ego/control"): control, ("GET", "/ego/control"): lambda q, b: {
        "owner": None, "capabilities": {"body": identity.embodiment, "skills": identity.skills},
    }}
    identity.add_routes(routes)
    ego = JsonServer(routes).start()
    try:
        chat = HarnessChat(ChatConfig(dsh=_fake_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                      robot_home=robot), lambda: "unused")
        chat.bind_robot(EgoTarget(ego.url, identity))
        chat.send("robot", "把杯子放到餐桌上")
        _wait_idle(chat, "robot")
        assert chat.state()["agents"]["robot"]["savedCapabilities"] == [{
            "name": "flip_flat_objects_face_up", "layer": "skill", "status": "verified",
            "description": "Inspects flat objects and flips face-down ones picture side up.",
            "requires": "Flat object in view.", "ensures": "Picture side up.",
            "tools": ["ego_state", "skill_run", "ego_predict"], "skills": ["pick", "place"],
            "version": 2, "parameters": {"target": "Object ID from the current observation."},
        }]
        for fields, expected in [
            ({}, {}),
            ({"version": True, "parameters": []}, {}),
            ({"version": 0, "parameters": {"target": {"code": "private"}}}, {}),
            ({"parameters": {}}, {"parameters": {}}),
        ]:
            (library / "legacy.json").write_text(json.dumps({"name": "legacy", **fields}), encoding="utf-8")
            records = chat.state()["agents"]["robot"]["savedCapabilities"]
            legacy = next(entry for entry in records if entry["name"] == "legacy")
            assert {key: legacy[key] for key in ("version", "parameters") if key in legacy} == expected
    finally:
        ego.stop()
    assert calls == ["acquire", "release"]
    patch = (robot / "patch.yml").read_text(encoding="utf-8")
    assert "steward-ego-runtime" in patch and ego.url in patch and "owner: operator" in patch
    cwd = Path((robot / "cwd").read_text(encoding="utf-8"))
    assert cwd.parts[-2:] == ("robot-1", "workspace"), "the robot runs in its empty workspace"
    stdin = (robot / "stdin").read_text(encoding="utf-8")
    assert stdin.startswith("你是家用服务机器人") and "World State" not in stdin
    assert "Steward 单手" in stdin and "充分利用这一只手" in stdin
    assert "flip_flat_objects_face_up（skill，verified）" in stdin
    assert stdin.endswith("\n\n操作员任务：把杯子放到餐桌上"), "the capability list precedes the instruction marker"
    assert "interiorSpread" in stdin and "相关系数" in stdin
    assert "单手" not in robot_brief(None)
    assert capabilities_digest(None) == "" and capabilities_digest(tmp_path / "empty") == ""
    assert [m["agent"] for m in chat.state()["messages"]] == ["robot"] * 3


@pytest.mark.parametrize("bound", [False, True], ids=["standalone", "bound-runtime"])
def test_stopping_a_robot_turn_ends_the_run_and_releases_control(tmp_path, bound):
    robot = _home(tmp_path, "robot-1", "ego")
    script = _launcher(tmp_path, "sys.stdin.read()\nprint('{\"type\": \"session\", \"sessionId\": \"s-1\"}', flush=True)\ntime.sleep(30)\n")
    calls = []

    identity = EgoIdentity.create("w:bench", "agilex-usd", skills=("pick",))
    ego = _robot_ego(calls, (lambda: identity) if bound else None)
    try:
        chat = HarnessChat(ChatConfig(dsh=script, cwd=tmp_path, env_file=tmp_path / ".env", robot_home=robot,
                                      ego_api=None if bound else ego.url), lambda: "unused")
        if bound:
            chat.bind_robot(EgoTarget(ego.url, identity))
        chat.send("robot", "去拿椅子")
        deadline = time.time() + 5
        while chat.agents["robot"].session_id is None and time.time() < deadline:
            time.sleep(0.02)
        started = time.time()
        assert chat.cancel("robot") == {"stopped": True}
        _wait_idle(chat, "robot")
        assert time.time() - started < 5
    finally:
        ego.stop()
    assert calls == ["acquire", "stop", "release"]
    roles = [m["role"] for m in chat.state()["messages"]]
    assert "system" in roles and "error" not in roles
    assert chat.cancel("robot") == {"stopped": False}


def test_robot_wait_reports_llm_then_run_code_then_llm_again(tmp_path):
    """The console progress bar needs a live wait kind while the turn is busy."""
    robot = _home(tmp_path, "robot-1", "ego")
    gate = tmp_path / "gate"
    script = _launcher(tmp_path, (
        "import json\n"
        "sys.stdin.read()\n"
        "print(json.dumps({'type': 'session', 'sessionId': 's-1'}), flush=True)\n"
        "time.sleep(0.15)\n"
        "print(json.dumps({'type': 'tool_call', 'callId': 'c1', 'tool': 'run_code',"
        " 'input': {'description': 'inspect pieces'}}), flush=True)\n"
        f"open({str(gate)!r}, 'w').write('run')\n"
        "time.sleep(0.2)\n"
        "print(json.dumps({'type': 'tool_result', 'callId': 'c1', 'status': 'completed',"
        " 'result': 'ok'}), flush=True)\n"
        "time.sleep(0.15)\n"
        "print(json.dumps({'type': 'final', 'sessionId': 's-1', 'text': 'done'}), flush=True)\n"))
    ego = JsonServer({("POST", "/ego/control"): lambda q, b: {"owner": None},
                      ("GET", "/ego/control"): lambda q, b: {"owner": None}}).start()
    try:
        chat = HarnessChat(ChatConfig(dsh=script, cwd=tmp_path, env_file=tmp_path / ".env",
                                      robot_home=robot, ego_api=ego.url), lambda: "unused")
        chat.send("robot", "看一眼桌面")
        wait = chat.state()["agents"]["robot"]["wait"]
        assert wait and wait["kind"] == "llm" and isinstance(wait["since"], float)
        deadline = time.time() + 5
        while not gate.exists() and time.time() < deadline:
            time.sleep(0.02)
        assert gate.exists()
        wait = chat.state()["agents"]["robot"]["wait"]
        assert wait["kind"] == "run_code" and wait["tool"] == "run_code" and wait["detail"] == "inspect pieces"
        while (chat.state()["agents"]["robot"].get("wait") or {}).get("kind") != "llm" and time.time() < deadline:
            time.sleep(0.02)
        assert chat.state()["agents"]["robot"]["wait"]["kind"] == "llm"
        _wait_idle(chat, "robot")
    finally:
        ego.stop()
    assert chat.state()["agents"]["robot"]["wait"] is None


def _recording_dsh(tmp_path, *, wait_for_dispatch=False):
    """A stand-in launcher that records each turn (resumed or not, its stdin), prints a session and,
    for a task marked ⏳, keeps running until stopped."""
    return _launcher(tmp_path, (
        "import json\n"
        "args = sys.argv[1:]\n"
        "text = sys.stdin.buffer.read().decode('utf-8')\n"
        "with open(os.path.join(os.environ['DSH_HOME'], 'turns'), 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps({'resumed': '--session-id' in args, 'text': text}) + '\\n')\n"
        "print(json.dumps({'type': 'session', 'sessionId': 's-1'}), flush=True)\n"
        "if text.endswith('⏳'):\n"
        "    time.sleep(30)\n"
        + ("if '--session-id' not in args:\n"
           "    while not os.path.exists(os.path.join(os.environ['DSH_HOME'], 'job-dispatched')):\n"
           "        time.sleep(0.01)\n" if wait_for_dispatch else "")))


def _turns(home: Path) -> list[dict]:
    return [json.loads(line) for line in (home / "turns").read_text(encoding="utf-8").splitlines()]


def _robot_ego(calls: list, identity=None) -> JsonServer:
    routes = {("POST", "/ego/control"): lambda q, b: calls.append(b["action"]) or {"owner": None},
              ("GET", "/ego/control"): lambda q, b: {
                  "owner": None, **({"capabilities": {"body": identity().embodiment, "skills": identity().skills}}
                                    if identity else {}),
              },
              ("GET", "/ego/motion"): lambda q, b: {"state": "ready"},
              ("POST", "/skill/stop"): lambda q, b: calls.append("stop") or {"stopped": None}}
    if identity is not None:
        identity().add_routes(routes)
    return JsonServer(routes).start()


@pytest.mark.parametrize("embodiment", ["agilex-usd", "cobot-magic", "unregistered-twin"])
def test_brief_describes_the_bound_body_and_only_advertised_controls(embodiment):
    identity = EgoIdentity.create("w:alternate", embodiment, skills=("pick",), arms=("R",))
    brief = robot_brief(identity)
    assert "机器人 alternate" in brief and "Steward 单手" not in brief
    assert "当前运行时技能：pick" in brief and "可选值：R" in brief
    assert "ego_predict" not in brief and "head_camera" not in brief and "drive_screw" not in brief
    if embodiment == "unregistered-twin":
        assert "本体：" not in brief
    else:
        assert "AgileX" in brief


def test_switching_robot_changes_control_endpoint_prompt_and_session(tmp_path):
    from steward.embodiments import describe

    robot = _home(tmp_path, "operator", "ego")
    config = ChatConfig(dsh=_fake_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env", robot_home=robot)
    host = StewardHost(tmp_path, run_dir=tmp_path / "run", chat=config)
    first = EgoIdentity.create("w:kitchen", "steward-bot", skills=PUBLIC_SKILLS,
                               head_recording=True, prediction=True)
    second = EgoIdentity.create("w:bench", "agilex-usd", skills=("pick",), arms=("L", "R"), prediction=True)
    host.embodiments = {first.robot_id: describe(first.embodiment), second.robot_id: describe(second.embodiment)}
    first_calls, second_calls = [], []
    first_api = _robot_ego(first_calls, lambda: first)
    second_api = _robot_ego(second_calls, lambda: second)
    chat = host.chat
    try:
        with pytest.raises(HttpError, match="expected 'w:kitchen'"):
            host.attach_ego_api(first.robot_id, second_api.url)

        host.attach_ego_api(second.robot_id, second_api.url)
        host.attach_ego_api(first.robot_id, first_api.url)
        chat.send("robot", "收拾餐桌")
        _wait_idle(chat, "robot")
        assert chat.state()["agents"]["robot"]["label"] == "kitchen"
        assert "Steward 单手" in (robot / "stdin").read_text(encoding="utf-8")
        assert EgoTarget(first_api.url, first).task_url in (robot / "patch.yml").read_text(encoding="utf-8")
        assert chat.turn_status("robot")[-1] == "session-1"

        host.detach_ego_api(first.robot_id)
        assert chat.turn_status("robot")[-1] is None
        chat.send("robot", "拿起零件")
        _wait_idle(chat, "robot")
        assert chat.state()["agents"]["robot"]["label"] == "bench"
        brief = (robot / "stdin").read_text(encoding="utf-8")
        assert "AgileX USD 双 Piper" in brief and "Steward 单手" not in brief
        old_url = EgoTarget(second_api.url, second).task_url
        assert old_url in (robot / "patch.yml").read_text(encoding="utf-8")
        assert "--session-id" not in (robot / "argv").read_text(encoding="utf-8")
        assert first_calls == second_calls == ["acquire", "release"]

        second = EgoIdentity.create(second.robot_id, second.embodiment, skills=second.skills,
                                    arms=second.arms, prediction=second.prediction)
        root_routes = {(method, path): handler for (method, path), handler in second_api.routes.items()
                       if not path.startswith("/instance/")}
        second.add_routes(root_routes)
        second_api.routes = root_routes
        with pytest.raises(HttpError, match="no route"):
            call("POST", f"{old_url}/skill/stop", {})
        chat.send("robot", "继续")
        _wait_idle(chat, "robot")
        assert "identity or capabilities changed" in chat.turn_status("robot")[1]
        assert second_calls == ["acquire", "release"]
        host.attach_ego_api(second.robot_id, second_api.url)
        assert chat.turn_status("robot")[-1] is None
        chat.send("robot", "重新开始")
        _wait_idle(chat, "robot")
        assert second_calls == ["acquire", "release"] * 2
    finally:
        first_api.stop()
        second_api.stop()
        host.stop()


def test_a_task_given_anew_stops_the_running_turn_and_starts_a_new_conversation(tmp_path):
    robot = _home(tmp_path, "robot-1", "ego")
    calls = []
    ego = _robot_ego(calls)
    try:
        chat = HarnessChat(ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                      robot_home=robot, ego_api=ego.url), lambda: "unused")
        chat.send("robot", "收拾餐桌⏳")
        deadline = time.time() + 5
        while chat.agents["robot"].session_id is None and time.time() < deadline:
            time.sleep(0.02)
        chat.assign("robot", "把拼图拼好")
        _wait_idle(chat, "robot")
    finally:
        ego.stop()
    turns = _turns(robot)
    assert [t["resumed"] for t in turns] == [False, False], "the new task opens a new conversation"
    assert turns[1]["text"].startswith("你是当前连接的机器人") and turns[1]["text"].endswith("把拼图拼好")
    assert calls == ["acquire", "stop", "release", "acquire", "release"]

@pytest.mark.parametrize("moving", [False, True])
def test_intent_revision_resumes_the_same_ego_session_in_simulation(kitchen_root, tmp_path, moving):
    robot = _home(tmp_path, "robot-1", "ego")
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", speed=6).start()
    link = RobotLink(host.robot_servers["w:robot-1"].url)
    runtime = EgoRuntime(link, steward_bot().to_dict())
    runtime.start()
    ego = ego_api(runtime, robot_identity=link.identity()).start()
    target = EgoTarget(ego.url, EgoIdentity.read(ego.url))
    chat = HarnessChat(ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                  robot_home=robot), lambda: "unused")
    chat.bind_robot(target)
    try:
        chat.send("robot", "把杯子放到左边⏳")
        deadline = time.monotonic() + 5
        while chat.agents["robot"].session_id is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert chat.agents["robot"].session_id == "s-1"
        job = runtime.explore(owner="operator", task_id=chat.agents["robot"].task.id) if moving else None
        before = link.motion_status()
        updated = chat.revise_robot_intent("改放右边")
        with pytest.raises(HttpError, match="task intent is stale"):
            call("POST", f"{target.task_url}/ego/explore", {"owner": "operator"})
        deadline = time.monotonic() + 10
        while (chat.agents["robot"].revising or chat.agents["robot"].busy) and time.monotonic() < deadline:
            time.sleep(0.02)
        turns = _turns(robot)
        assert [turn["resumed"] for turn in turns] == [False, True]
        assert "改放右边" in turns[1]["text"]
        assert "重新观察" in turns[1]["text"]
        assert updated["intentRevision"] == chat.agents["robot"].intent_revision
        after = link.motion_status()
        assert after["state"] == "ready"
        if moving:
            assert runtime.job(job["id"])["state"] == "stopped"
            assert before["epoch"] != after["epoch"]
        else:
            assert before["epoch"] == after["epoch"], "an idle body needs no stop"
    finally:
        chat.stop()
        ego.stop()
        runtime.stop()
        host.stop()


def test_independent_monitor_holds_the_robot_and_wakes_ego_in_simulation(kitchen_root, tmp_path):
    robot = _home(tmp_path, "robot-1", "ego")
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", speed=2).start()
    link = RobotLink(host.robot_servers["w:robot-1"].url)
    config = RuntimeConfig(monitor=MonitorConfig(poll_s=0.05, job_timeout_s=0.3))
    runtime = EgoRuntime(link, steward_bot().to_dict(), config)
    runtime.start()
    ego = ego_api(runtime).start()
    chat = HarnessChat(ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                  robot_home=robot, ego_api=ego.url), lambda: "unused")
    try:
        chat.send("robot", "看看周围有什么⏳")
        deadline = time.monotonic() + 5
        while chat.agents["robot"].session_id is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert chat.agents["robot"].session_id == "s-1"
        job = runtime.explore(owner="operator", task_id=chat.agents["robot"].task.id)
        deadline = time.monotonic() + 10
        while (chat.agents["robot"].revising or chat.agents["robot"].busy) and time.monotonic() < deadline:
            time.sleep(0.02)
        turns = _turns(robot)
        assert [turn["resumed"] for turn in turns] == [False, True]
        assert "skill-deadline" in turns[1]["text"] and "保持暂停" in turns[1]["text"]
        assert runtime.wait(job["id"], timeout=3)["state"] == "stopped"
        motion = link.motion_status()
        assert motion["reason"] == "protection"
        assert motion["state"] in ("stopping", "held")
        assert motion["epoch"] != job["motionEpoch"]
        events = call("GET", f"{ego.url}/ego/events")["events"]
        deadline_events = [event for event in events if event["kind"] == "skill-deadline"]
        assert len(deadline_events) == 1
        assert deadline_events[0]["job"] == job["id"] and deadline_events[0]["holdAccepted"]
    finally:
        chat.stop()
        ego.stop()
        runtime.stop()
        host.stop()


@pytest.mark.parametrize("outcome", ["protection", "finished", "cancelled"])
def test_detached_job_routes_events_to_its_original_task(kitchen_root, tmp_path, outcome):
    robot = _home(tmp_path, "robot-1", "ego")
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", speed=1).start()
    link = RobotLink(host.robot_servers["w:robot-1"].url)
    config = RuntimeConfig(monitor=MonitorConfig(poll_s=0.05, job_timeout_s=0.7 if outcome == "protection" else None))
    runtime = EgoRuntime(link, steward_bot().to_dict(), config)
    runtime.start()
    ego = ego_api(runtime, robot_identity=link.identity()).start()
    target = EgoTarget(ego.url, EgoIdentity.read(ego.url))
    chat = HarnessChat(ChatConfig(dsh=_recording_dsh(tmp_path, wait_for_dispatch=True), cwd=tmp_path,
                                  env_file=tmp_path / ".env", robot_home=robot), lambda: "unused")
    chat.bind_robot(target)
    try:
        chat.send("robot", "执行后继续核验")
        agent = chat.agents["robot"]
        deadline = time.monotonic() + 5
        while agent.session_id is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert agent.session_id == "s-1"
        task = agent.task
        if outcome == "finished":
            position = link.sensors()["odometry"]
            params = {key: position[key] for key in ("x", "y", "yaw")}
            receipt = call("POST", f"{target.task_url}/ego/predict", {"skill": "navigate", "params": params,
                           "taskId": task.id, "sessionId": agent.skill_session_id})
            assert receipt["withinRiskLimit"], receipt["issues"]
            # Hold the physics clock until the fake model has yielded the turn. A zero-distance
            # navigation can otherwise finish before the process exits on a loaded host.
            with host.sim.lock:
                host.sim.paused = True
            job = call("POST", f"{target.task_url}/skill/run", {"receipt": receipt["id"], "owner": "operator",
                                                               "taskId": task.id, "notifyCompletion": True})
        else:
            job = call("POST", f"{target.task_url}/ego/explore", {"owner": "operator", "taskId": task.id})
        (robot / "job-dispatched").touch()
        _wait_idle(chat, "robot")
        assert runtime.job(job["id"])["state"] == "running"
        if outcome == "finished":
            with host.sim.lock:
                host.sim.paused = False
        if outcome == "cancelled":
            assert chat.cancel("robot") == {"stopped": True}
            assert runtime.wait(job["id"], timeout=3)["state"] == "stopped"
            assert task.ended.is_set()
            assert len(_turns(robot)) == 1
            with pytest.raises(HttpError, match="task has ended"):
                call("POST", f"{ego.url}/ego/explore", {"owner": "operator", "taskId": task.id})
        else:
            expected = "skill-deadline" if outcome == "protection" else "skill-finished"
            deadline = time.monotonic() + 8
            while len(_turns(robot)) < 2 and time.monotonic() < deadline:
                time.sleep(0.02)
            _wait_idle(chat, "robot")
            turns = _turns(robot)
            assert [turn["resumed"] for turn in turns] == [False, True]
            assert expected in turns[1]["text"] and job["id"] in turns[1]["text"]
            if outcome == "protection":
                assert link.motion_status()["reason"] == "protection"
                assert runtime.job(job["id"])["state"] == "stopped"
            else:
                assert runtime.job(job["id"])["state"] == "succeeded"
    finally:
        chat.stop()
        ego.stop()
        runtime.stop()
        host.stop()


def test_operator_preferences_have_an_auditable_lifetime_across_new_tasks(kitchen_root, tmp_path):
    robot = _home(tmp_path, "robot-1", "ego")
    identity = EgoIdentity.create("w:robot-1", "steward-bot", skills=("pick",))
    ego = _robot_ego([], lambda: identity)
    config = ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                        robot_home=robot)

    def start():
        host = StewardHost(kitchen_root, scenario="phase0-kitchen", chat=config)
        host.attach_ego_api(identity.robot_id, ego.url)
        return host.start()

    def set_preference(host, value):
        return call("POST", f"{host.wca.url}/console/preferences", {"key": "默认落点", "value": value})

    try:
        host = start()
        try:
            original = set_preference(host, "蓝色托盘")
            assert original["source"] == "operator"
            with pytest.raises(HttpError) as denied:
                call("GET", f"{host.robot_servers['w:robot-1'].url}/console/preferences")
            assert denied.value.status == 404
            host.chat.assign("robot", "只观察工作区")
            _wait_idle(host.chat, "robot")
        finally:
            host.stop()

        host = start()
        try:
            assert call("GET", f"{host.wca.url}/console/preferences")["preferences"] == [original]
            updated = set_preference(host, "棕色托盘")
            host.chat.assign("robot", "收好物品")
            _wait_idle(host.chat, "robot")
            removed = set_preference(host, None)
            host.chat.assign("robot", "继续观察")
            _wait_idle(host.chat, "robot")
            assert call("GET", f"{host.wca.url}/console/preferences") == {"preferences": []}
            history = call("GET", f"{host.wca.url}/console/preferences?history=true")
            assert history["preferences"] == [removed, updated, original]
        finally:
            host.stop()
    finally:
        ego.stop()

    first, second, third = _turns(robot)
    assert all(not turn["resumed"] for turn in (first, second, third))
    assert "蓝色托盘" in first["text"]
    assert "棕色托盘" in second["text"] and "蓝色托盘" not in second["text"]
    assert '"source": "operator"' in second["text"] and "现场观测为先" in second["text"]
    assert "默认偏好" in third["text"] and "棕色托盘" not in third["text"]


def test_old_task_events_and_synchronous_completions_do_not_wake_a_new_turn(tmp_path):
    robot = _home(tmp_path, "robot-1", "ego")
    events = []
    polled = threading.Event()

    def packet(q, b):
        since = int(q.get("since", 0))
        batch = events.copy()
        if since == 2:
            polled.set()
        return {"boot": "sim", "last": len(batch), "events": [e for e in batch if e["id"] > since]}

    ego = JsonServer({("GET", "/ego/events"): packet,
                      ("GET", "/ego/control"): lambda q, b: {"capabilities": {"body": "test", "skills": []}},
                      ("POST", "/ego/control"): lambda q, b: {"owner": None},
                      ("POST", "/skill/stop"): lambda q, b: {"stopped": None}}).start()
    chat = HarnessChat(ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                  robot_home=robot, ego_api=ego.url), lambda: "unused")
    try:
        chat.send("robot", "旧任务")
        _wait_idle(chat, "robot")
        old = chat.agents["robot"].task.id
        chat.assign("robot", "新任务")
        _wait_idle(chat, "robot")
        current = chat.agents["robot"].task.id
        events.extend([{"id": 1, "kind": "target-position-changed", "job": "job-old", "taskId": old},
                       {"id": 2, "kind": "skill-finished", "job": "job-sync", "taskId": current,
                        "state": "succeeded", "notifyCompletion": False}])
        assert polled.wait(3)
        assert not chat.agents["robot"].busy
        assert len(_turns(robot)) == 2
    finally:
        chat.stop()
        ego.stop()


@pytest.mark.parametrize("scenario_name", ["phase0-kitchen", "phase0-chores", "test-pack-through-gate", "phase0-rab-host-guests"])
def test_the_host_gives_the_scenario_task_to_the_robot_whenever_an_episode_loads_or_resets(
    kitchen_root, tmp_path, scenario_name,
):
    from concurrent.futures import ThreadPoolExecutor
    from steward.authoring.host_guests import SCENARIO, TASK

    if scenario_name == SCENARIO:
        AuthoringService(kitchen_root).save_scenario({
            "name": SCENARIO, "scene": "phase0-kitchen", "robots": ["w:robot-1"],
            "phase": "phase0", "task": TASK,
        })
    robot = _home(tmp_path, "robot-1", "ego")
    calls = []
    root = kitchen_root
    builtin_test = ROBOT_TESTS.get(scenario_name)
    if builtin_test is not None:
        root = tmp_path / "world"
        authoring = AuthoringService(root)
        authoring.ensure_scenario(scenario_name)
        path = root / "scenarios" / f"{scenario_name}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        authoring.save_scenario({**record, "task": "旧版任务"})
    identity = EgoIdentity.create("w:robot-1", "steward-bot", skills=PUBLIC_SKILLS,
                                  head_recording=True, prediction=True)
    ego = _robot_ego(calls, lambda: identity)

    def over_wca(host: StewardHost, body: dict) -> dict:
        with ThreadPoolExecutor(max_workers=1) as executor:
            response = executor.submit(call, "POST", f"{host.wca.url}/wca/episode", body)
            while not response.done():
                host.pump(0.05)
            out = response.result()
        _wait_idle(host.chat, "robot")
        return out

    def host(dispatch: bool) -> StewardHost:
        config = ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                            robot_home=robot)
        result = StewardHost(root, scenario=scenario_name, run_dir=tmp_path, chat=config, dispatch_task=dispatch)
        result.attach_ego_api(identity.robot_id, ego.url)
        return result.start()

    try:
        quiet = host(False)
        try:
            over_wca(quiet, {"action": "load", "scenario": scenario_name})
        finally:
            quiet.stop()
        assert not (robot / "turns").exists(), "without dispatch_task the robot waits for the operator"
        steward = host(True)
        try:
            task = steward.scenario["task"]
            if builtin_test is not None:
                assert task == builtin_test.task
            over_wca(steward, {"action": "load", "scenario": scenario_name})
            before = [m["text"] for m in steward.chat.state()["messages"]]
            over_wca(steward, {"action": "reset"})
            after = [m["text"] for m in steward.chat.state()["messages"]]
            assert steward.chat.robot_turn_termination() == "turn-ended"
        finally:
            steward.stop()
    finally:
        ego.stop()
    turns = _turns(robot)
    assert [t["resumed"] for t in turns] == [False, False], "each episode starts a new conversation"
    assert all(t["text"].replace("\r\n", "\n").endswith(task) for t in turns)
    assert calls == ["acquire", "release"] * 2
    assert after.count(task) == 1 and len(after) < len(before) + 2, "a reset empties the transcript before the new task"


def test_a_turn_ended_by_the_budget_reports_a_designed_stop_not_a_failure(tmp_path):
    """A launcher with unread input cannot block the turn budget. A budget stop produces a system
    message without a failure alert even when the process exits with a nonzero status."""
    script = _launcher(tmp_path, "time.sleep(30)\n")
    calls = []

    def control(q, b):
        calls.append(b["action"])
        return {"owner": None}

    ego = JsonServer({("POST", "/ego/control"): control, ("GET", "/ego/control"): lambda q, b: {"owner": None}}).start()
    try:
        chat = HarnessChat(ChatConfig(dsh=script, cwd=tmp_path, env_file=tmp_path / ".env", robot_home=_home(tmp_path, "robot-1", "ego"),
                                      ego_api=ego.url, timeout_s=0.4), lambda: "unused")
        chat.send("robot", "慢慢来" + "x" * (1024 * 1024))
        _wait_idle(chat, "robot")
    finally:
        ego.stop()
    roles = [m["role"] for m in chat.state()["messages"]]
    assert "error" not in roles
    assert any("回合预算" in m["text"] for m in chat.state()["messages"])


def test_shuttle_pauses_while_an_operator_controls_the_robot():
    from steward.mission import _wait_for_control

    owners = iter(["operator", "operator", None])
    api = JsonServer({("GET", "/ego/control"): lambda q, b: {"owner": next(owners)}}).start()
    waits = []
    try:
        _wait_for_control(api.url, waits.append, poll_s=0.01)
    finally:
        api.stop()
    assert waits == ["operator"]


def test_ego_runtime_control_blocks_other_clients_until_released(kitchen_root, tmp_path):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen", run_dir=tmp_path)
    runtime = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    try:
        runtime._poll_once()
        assert runtime.acquire_control("operator") == {"owner": "operator"}
        with pytest.raises(PermissionError, match="controlled by operator"):
            runtime.explore()
        with pytest.raises(PermissionError, match="controlled by operator"):
            runtime.run("rcpt-x")
        with pytest.raises(KeyError):
            runtime.run("rcpt-x", owner="operator")
        with pytest.raises(PermissionError, match="already controlled"):
            runtime.acquire_control("someone-else")
        runtime.release_control("someone-else")
        assert runtime.control() == {"owner": "operator"}
        runtime.release_control("operator")
        assert runtime.control() == {"owner": None}
        with pytest.raises(KeyError):
            runtime.run("rcpt-x")
    finally:
        runtime.executor.cancel()
        host.stop()


def test_binding_after_scene_load_observes_the_new_episode_before_publishing_tools(kitchen_root):
    host = StewardHost(kitchen_root, scenario="phase0-kitchen").start()
    rt = EgoRuntime(RobotLink(host.robot_servers["w:robot-1"].url), steward_bot().to_dict())
    try:
        rt._poll_once()
        old = rt._episode
        host.load_episode("phase0-kitchen")
        current = rt.link.motion_status()["episode"]
        assert old != current
        # The running perception worker has not delivered the new scene's first frame yet.
        rt._running = True
        caps = {"body": "steward-bot", "skills": rt.available_skills()}
        config = rt.skill_catalog.resolve("steward-bot-default", caps)
        selection = {"taskId": "t", "sessionId": "s", "skillConfigId": config["id"],
                     "revision": config["revision"], "instruction": "navigate"}
        rt.acquire_skill_session("operator", selection, caps)
        rt._poll_once()
        assert rt._episode == current
        assert "navigate" in rt.task_capabilities("t", "s", caps)["skills"]
        rt.acquire_skill_session("operator", selection, caps)
    finally:
        rt._running = False
        rt.stop()
        host.stop()


def test_idle_session_can_switch_config_after_chat_or_background_skill(tmp_path):
    configured = {"body": "robocasa-panda-omron", "skills": ["navigate"], "policyConfigurations": []}
    control = {"owner": None, "capabilities": configured}
    stopped = []
    api = JsonServer({
        ("GET", "/ego/control"): lambda q, b: control,
        ("POST", "/ego/control"): lambda q, b: {},
        ("GET", "/ego/motion"): lambda q, b: {"state": "ready"},
        ("POST", "/skill/stop"): lambda q, b: stopped.append(b["taskId"]) or {"stopped": None},
    }).start()
    home = _home(tmp_path, "robot-1", "ego")
    chat = HarnessChat(ChatConfig(dsh=_fake_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                  robot_home=home, ego_api=api.url), lambda: "unused")
    try:
        chat.send("robot", "hello")
        _wait_idle(chat, "robot")
        task = chat.agents["robot"].task
        control["activeTaskId"] = task.id
        assert chat.state()["agents"]["robot"]["taskActive"]
        with pytest.raises(HttpError) as active:
            chat.reset("robot", "kitchen-hybrid", "policy-first")
        assert active.value.status == 409 and not task.ended.is_set()
        del control["activeTaskId"]
        assert not chat.state()["agents"]["robot"]["taskActive"]
        assert chat.reset("robot", "kitchen-hybrid", "policy-first") == {"reset": True}
        state = chat.state()["agents"]["robot"]
        assert state["skillConfigId"] == "kitchen-hybrid" and state["sessionId"] is None
        assert task.ended.is_set() and stopped == [task.id]
        assert state["orchestrationRuleId"] == "policy-first"
        selection = state["skillConfig"]
        assert selection["items"][1]["reason"] == "模型未部署"
        for config_id, rule in (("unknown", "verify-goal"), ("body-native", "missing")):
            with pytest.raises(HttpError) as invalid:
                chat.reset("robot", config_id, rule)
            assert invalid.value.status == 400 and chat.state()["agents"]["robot"]["skillConfig"] == selection
        chat.reset("robot", "kitchen-hybrid", "verify-goal")
        assert chat.state()["agents"]["robot"]["skillConfig"] == selection
        assert chat.state()["agents"]["robot"]["orchestrationRuleId"] == "verify-goal"
        chat.end_robot_episode()
        assert chat.state()["agents"]["robot"]["skillConfig"] is None
        assert chat.state()["agents"]["robot"]["lastPolicyResult"] is None
    finally:
        chat.stop()
        api.stop()


@pytest.mark.parametrize("visible", [True, False])
def test_first_robot_prompt_respects_skill_visibility(tmp_path, visible):
    identity = EgoIdentity.create("w:panda", "robocasa-panda-omron",
                                  skills=("navigate", "pick"), prediction=True)
    api = _robot_ego([], lambda: identity)
    home = _home(tmp_path, "robot-1", "ego")
    chat = HarnessChat(ChatConfig(dsh=_recording_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                  robot_home=home), lambda: "unused")
    try:
        chat.bind_robot(EgoTarget(api.url, identity))
        chat.skill_catalog.presets["test"] = {
            "id": "test", "name": "test", "items": [
                {"skillId": "navigate", "implementationId": "native_navigate", "version": "v1", "visible": visible},
            ],
        }
        chat.reset("robot", "test", "verify-goal")
        chat.send("robot", "列出可用技能")
        _wait_idle(chat, "robot")
        prompt = _turns(home)[0]["text"]
        assert "pick" not in prompt and "native_pick" not in prompt
        assert ("native_navigate" in prompt) is visible
        assert ("ego_predict" in prompt) is visible
        assert ("当前配置没有可用任务技能" in prompt) is not visible
    finally:
        chat.stop()
        api.stop()


@pytest.mark.parametrize("outcome", ["returned", "failed"])
def test_configured_chat_polls_frames_and_deduplicates_policy_return(tmp_path, outcome):
    policy_config = {"id": "fixed-hold", "adapter": "fixed", "checkpoint": "fixed-hold"}
    binding, events = {}, []
    active = {"jobId": "pj-1", "state": "running", "executedFrames": 0}

    def control(q, b):
        if b and "skillSession" in b:
            binding.update(b["skillSession"])
        return {"owner": None, "capabilities": {"body":"agibot-g1", "policyConfigurations": [policy_config]},
                "policyJob": dict(active) if active else None}

    def event_feed(q, b):
        last = int(q.get("since", "0"))
        return {"boot": "test", "last": max(last, len(events)), "events": events[last:]}

    def stop(q, b):
        assert b["taskId"] == binding["taskId"]
        active.clear()
        return {"stopped": "pj-2"}

    api = JsonServer({
        ("GET", "/ego/control"): control,
        ("POST", "/ego/control"): control,
        ("GET", "/ego/motion"): lambda q, b: {"state": "ready"},
        ("GET", "/ego/events"): event_feed,
        ("POST", "/skill/stop"): stop,
    }).start()
    home = _home(tmp_path, "robot-1", "ego")
    notes = []

    def assess(event):
        notes.append(event["job"])
        return "Steward 已核验当前回合。"

    chat = HarnessChat(ChatConfig(dsh=_fake_dsh(tmp_path), cwd=tmp_path, env_file=tmp_path / ".env",
                                  robot_home=home, ego_api=api.url), lambda: "unused", assess_policy=assess)
    try:
        chat.reset("robot", "fixed-hold", "policy-first")
        chat.send("robot", "拿起罐子")
        _wait_idle(chat, "robot")
        agent = chat.state()["agents"]["robot"]
        assert not agent["busy"] and agent["taskActive"] and agent["policyJob"]["executedFrames"] == 0
        active["executedFrames"] = 4
        assert chat.state()["agents"]["robot"]["policyJob"]["executedFrames"] == 4
        active.clear()
        terminal = {"kind": "policy-finished", "job": "pj-1", "taskId": binding["taskId"],
                    "sessionId": binding["sessionId"], "intentRevision": None,
                    "state": outcome, "reason": "review-boundary", "executedFrames": 4}
        events.extend([{**terminal, "id": 1, "job": "stale", "sessionId": "earlier-session"},
                       {**terminal, "id": 2}, {**terminal, "id": 3}])
        deadline = time.monotonic() + 8
        while not chat.agents["robot"].last_policy_result and time.monotonic() < deadline:
            time.sleep(.02)
        _wait_idle(chat, "robot")
        state = chat.state()
        info = state["agents"]["robot"]
        assert info["lastPolicyResult"]["job"] == "pj-1"
        assert info["lastPolicyResult"]["state"] == outcome
        assert info["lastPolicyResult"]["executedFrames"] == 4
        assert info["sessionId"] == agent["sessionId"]
        assert [(m["role"], m["text"]) for m in state["messages"]
                if "policy-finished" in m["text"]] == [("system", "Ego Runtime 事件 policy-finished，作业 pj-1")]
        assert notes == ["pj-1"]
        assert any(m["role"] == "system" and m["text"] == "Steward 已核验当前回合。" for m in state["messages"])
        active.update(jobId="pj-2", state="running", executedFrames=1)
        assert chat.cancel("robot") == {"stopped": True}
        info = chat.state()["agents"]["robot"]
        assert not info["taskActive"] and info["policyJob"] is None
    finally:
        chat.stop()
        api.stop()
