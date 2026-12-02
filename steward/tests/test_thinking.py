"""The console's live robot thinking, read from the robot's DSH session file."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import zstandard

from steward.net import HttpError
from steward.world.console import _thinking, _thinking_homes, console_thinking_text
from steward.world.thinking import session_files, session_prompts, thinking_state, thinking_text

pytestmark = pytest.mark.steward_extension


def _row(kind: str, time: int, data: dict | None = None) -> bytes:
    return (json.dumps({"type": kind, "time": time, "data": data or {}}, ensure_ascii=False) + "\n").encode("utf-8")


def test_reasoning_spread_over_several_zstd_frames_is_read_with_its_tool_calls(tmp_path):
    session = tmp_path / "sessions" / "workspace" / "session-1"
    session.mkdir(parents=True)
    message = {"content": [{"type": "reasoning", "text": "先看清桌面上的拼图块"},
                           {"type": "tool-call", "name": "run_code"}]}
    frames = [_row("step/start", 1), _row("assistant/message", 2, {"step": 1, "message": message})]
    compressor = zstandard.ZstdCompressor()
    (session / "session.v4.jsonl.zstd").write_bytes(b"".join(compressor.compress(f) for f in frames))

    state = thinking_state({"robot-1": str(tmp_path)})

    entry = state["robot-1"]["entries"][0]
    assert entry["id"].endswith(":1")
    assert state["robot-1"] == {"entries": [{"id": entry["id"], "step": 1, "active": True, "text": "先看清桌面上的拼图块",
                                             "truncated": False, "totalChars": 10,
                                             "conclusion": ["run_code"]}], "error": None}


def test_thinking_shows_actual_s0_calls_inside_their_run_code_step(tmp_path):
    session = tmp_path / "sessions/workspace/session-1"
    session.mkdir(parents=True)
    path = session / "session.v4.jsonl.zstd"
    compressor = zstandard.ZstdCompressor()
    message = {"content": [{"type": "tool-call", "id": "run-1", "name": "run_code",
                            "arguments": '{"code":"if (false) await tools.body_set_gripper({action:\\"open\\"})"}'}]}
    call = {"rootCallId": "run-1", "parentCallId": "nested-run", "subCallId": "s0-1",
            "name": "body_set_joints", "arguments": {"joint3": -0.12}}
    pending = {**call, "subCallId": "s0-2", "arguments": {"joint3": -0.3}}
    result = {"state": "reached", "joints": {"joint3": -0.12532341145091186}}
    completed = {**call, "isError": False, "content": [{"type": "text", "text": json.dumps(result)}]}
    rows = [_row("step/start", 1), _row("assistant/message", 2, {"step": 1, "message": message}),
            _row("tool/ptc-dispatch-start", 3, call), _row("tool/ptc-dispatch", 4, completed),
            _row("tool/ptc-dispatch-start", 5, pending),
            _row("tool/ptc-dispatch-start", 6, {**pending, "rootCallId": "another-run"})]
    path.write_bytes(compressor.compress(b"".join(rows)))
    homes = {"robot-1": str(tmp_path)}
    entry, = thinking_state(homes)["robot-1"]["entries"]
    assert entry["conclusion"] == ["run_code"]
    assert entry["s0Calls"] == [
        {"name": "body_set_joints", "arguments": {"joint3": -0.12}, "status": "reached",
         "measuredJoints": result["joints"]},
        {"name": "body_set_joints", "arguments": {"joint3": -0.3}, "status": "started"},
    ]
    with path.open("ab") as fh:
        failed = {**pending, "isError": True, "content": [{"type": "text", "text": "Motion refused"}]}
        fh.write(compressor.compress(_row("tool/ptc-dispatch", 7, failed)))
    updated, = thinking_state(homes)["robot-1"]["entries"]
    assert updated["id"] == entry["id"]
    assert updated["s0Calls"][1] == {**entry["s0Calls"][1], "status": "failed"}


def test_thinking_names_capabilities_fetched_inside_their_run_code_step(tmp_path):
    path = tmp_path / "sessions/workspace/session-1/session.v4.jsonl.zstd"
    path.parent.mkdir(parents=True)
    compressor = zstandard.ZstdCompressor()
    homes = {"robot-1": str(tmp_path)}

    def program(step, time):
        tool = {"type": "tool-call", "id": f"run-{step}", "name": "run_code"}
        return _row("assistant/message", time, {"step": step, "message": {"content": [tool]}})

    def fetch(root, sub, name):
        return {"rootCallId": root, "parentCallId": root, "subCallId": sub,
                "name": "capability_get", "arguments": {"name": name}}

    rows = [program(1, 1),
            _row("tool/ptc-dispatch", 2, {**fetch("run-1", "recipe", "puzzle_cat_task"), "isError": False}),
            _row("tool/ptc-dispatch", 3, {**fetch("run-1", "layout", "plan_puzzle_table_layout"), "isError": False}),
            _row("tool/ptc-dispatch", 4, {**fetch("run-1", "repeat", "puzzle_cat_task"), "isError": False}),
            _row("tool/ptc-dispatch", 5, {**fetch("run-1", "failed", "missing_recipe"), "isError": True}),
            _row("tool/ptc-dispatch", 6, {**fetch("run-1", "unnamed", ""), "arguments": None, "isError": False}),
            program(2, 7), _row("tool/ptc-dispatch-start", 8, fetch("run-2", "spread", "spread_pieces_on_table"))]
    path.write_bytes(compressor.compress(b"".join(rows)))

    first, = thinking_state(homes)["robot-1"]["entries"]
    assert first["step"] == 1 and first["conclusion"] == ["run_code"]
    assert first["capabilities"] == ["puzzle_cat_task", "plan_puzzle_table_layout"]

    with path.open("ab") as stream:
        stream.write(compressor.compress(_row("tool/ptc-dispatch", 9, {
            **fetch("run-2", "spread", "spread_pieces_on_table"), "isError": False})))
    previous, latest = thinking_state(homes)["robot-1"]["entries"]
    assert previous == first
    assert latest["step"] == 2 and latest["capabilities"] == ["spread_pieces_on_table"]


def test_a_corrupt_session_file_is_reported_not_raised(tmp_path):
    session = tmp_path / "sessions" / "workspace" / "session-1"
    session.mkdir(parents=True)
    (session / "session.v4.jsonl.zstd").write_bytes(b"not zstd")

    state = thinking_state({"robot-1": str(tmp_path)})

    assert state["robot-1"]["entries"] == [] and "zstd failed to decode" in state["robot-1"]["error"]


def test_the_sessions_of_a_reset_episode_are_no_longer_read(tmp_path):
    session = tmp_path / "sessions" / "workspace" / "session-1"
    session.mkdir(parents=True)
    message = {"content": [{"type": "reasoning", "text": "上一轮的思考"}]}
    (session / "session.v4.jsonl.zstd").write_bytes(
        zstandard.ZstdCompressor().compress(_row("assistant/message", 1, {"step": 1, "message": message})))

    state = thinking_state({"robot-1": str(tmp_path)}, exclude=frozenset(session_files(str(tmp_path))))

    assert state == {}


@pytest.mark.parametrize("length", [1999, 2000, 2001, 8000])
def test_preview_marks_only_truncated_text_and_full_read_retains_the_start(tmp_path, length):
    session = tmp_path / "sessions/workspace/session-1"
    session.mkdir(parents=True)
    text = "开头" + "想" * (length - 4) + "结尾"
    message = {"content": [{"type": "reasoning", "text": text}]}
    path = session / "session.v4.jsonl.zstd"
    path.write_bytes(zstandard.ZstdCompressor().compress(_row("assistant/message", 1, {"step": 1, "message": message})))

    homes = {"robot-1": str(tmp_path)}
    entry = thinking_state(homes)["robot-1"]["entries"][0]
    assert entry["text"] == text[-2000:]
    assert entry["totalChars"] == length
    assert entry["truncated"] == (length > 2000)
    assert "fullText" not in entry
    assert thinking_text(homes, "robot-1", entry["id"]) == {"id": entry["id"], "text": text}

    with pytest.raises(KeyError):
        thinking_text(homes, "robot-1", entry["id"], exclude=frozenset(session_files(str(tmp_path))))
    with pytest.raises(KeyError):
        thinking_text(homes, "other-robot", entry["id"])
    with pytest.raises(KeyError):
        thinking_text(homes, "robot-1", "../../arbitrary-file")


@pytest.mark.parametrize("robot", ["w:robot-1", "w:cobot-1"])
def test_full_text_route_rejects_missing_ids_and_excluded_sessions(tmp_path, robot):
    session = tmp_path / "sessions/workspace/session-1"
    session.mkdir(parents=True)
    path = session / "session.v4.jsonl.zstd"
    message = {"content": [{"type": "reasoning", "text": "完整思考"}]}
    path.write_bytes(zstandard.ZstdCompressor().compress(_row("assistant/message", 1, {"step": 1, "message": message})))
    host = SimpleNamespace(chat=SimpleNamespace(config=SimpleNamespace(robot_home=tmp_path)), stale_sessions=frozenset(),
                           scenario={"robots": [robot, "w:other"]})
    state = _thinking(host)
    assert list(state) == [robot]
    entry = state[robot]["entries"][0]
    assert console_thinking_text(host, robot, entry["id"])["text"] == "完整思考"
    with pytest.raises(HttpError) as missing:
        console_thinking_text(host, "", "")
    assert missing.value.status == 400
    host.stale_sessions = frozenset(session_files(str(tmp_path)))
    with pytest.raises(HttpError) as excluded:
        console_thinking_text(host, robot, entry["id"])
    assert excluded.value.status == 404
    host.stale_sessions = frozenset()
    path.write_bytes(b"invalid compressed session")
    with pytest.raises(HttpError) as unreadable:
        console_thinking_text(host, robot, entry["id"])
    assert unreadable.value.status == 503


def test_entry_ids_survive_appends_but_do_not_alias_other_sessions(tmp_path):
    homes = {}
    for name in ["first", "second"]:
        home = tmp_path / name
        path = home / "sessions/workspace/session-1/session.v4.jsonl.zstd"
        path.parent.mkdir(parents=True)
        message = {"content": [{"type": "reasoning", "text": name}]}
        path.write_bytes(zstandard.ZstdCompressor().compress(_row("assistant/message", 1, {"step": 1, "message": message})))
        homes[name] = str(home)
    before = thinking_state(homes)
    first_id = before["first"]["entries"][0]["id"]
    second_id = before["second"]["entries"][0]["id"]
    assert first_id != second_id
    with pytest.raises(KeyError):
        thinking_text(homes, "second", first_id)
    path = tmp_path / "first/sessions/workspace/session-1/session.v4.jsonl.zstd"
    with path.open("ab") as stream:
        stream.write(zstandard.ZstdCompressor().compress(_row("step/start", 2, {"step": 2})))
    assert thinking_state(homes)["first"]["entries"][0]["id"] == first_id
    assert thinking_text(homes, "first", first_id)["text"] == "first"


@pytest.mark.parametrize("scenario", [None, {"robots": []}])
def test_thinking_without_a_loaded_robot_does_not_assign_a_session(tmp_path, scenario):
    host = SimpleNamespace(chat=SimpleNamespace(config=SimpleNamespace(robot_home=tmp_path)), scenario=scenario)
    assert _thinking_homes(host) == {}


def test_prompt_inspection_reads_the_named_session_and_its_latest_operator_input(tmp_path):
    def user(kind, text):
        return {"source": {"kind": kind}, "content": [{"type": "text", "text": text}]}

    def session(session_id, records):
        path = tmp_path / "sessions/workspace" / session_id / "session.v4.jsonl.zstd"
        path.parent.mkdir(parents=True)
        rows = [dict(type=kind, seq=seq, data=data) for seq, (kind, data) in enumerate(records, 1)]
        body = "".join(json.dumps(row) + "\n" for row in rows).encode()
        path.write_bytes(zstandard.ZstdCompressor().compress(body))

    session("session-active", [
        ("system/message", {"message": user("profile", "有效系统提示")}),
        ("user/message", user("user", "上一轮输入")),
        ("user/message", user("ego-reflection", "上一轮反思")),
        ("user/message", user("user", "本轮输入")),
        ("user/message", user("runtime-context", "本轮运行时提示")),
    ])
    session("session-other", [("system/message", {"message": user("profile", "另一会话")})])

    result = session_prompts(str(tmp_path), "session-active")
    assert result["systemPrompt"] == "有效系统提示"
    assert result["operatorPrompt"] == "本轮输入"
    assert result["injectedPrompts"] == [{"source": "runtime-context", "text": "本轮运行时提示"}]
    assert session_prompts(str(tmp_path), "session-active", result["revision"])["unchanged"]
    assert not session_prompts(str(tmp_path), "missing")["ready"]
