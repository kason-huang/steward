"""The robot agent's live thinking and tool calls from the latest
DSH session under its Harness home, read from the newest ``session.v4.jsonl.zstd`` file.

Reads are cached per file: a session file that did not change (same modification time and size)
is not decoded again, and each robot's read is limited to ``_TIME_BUDGET_S`` so a growing session
file cannot hold up the console's state refresh.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import threading
import time

import zstandard

_TEXT_LIMIT = 2000
_SKILL_ARGUMENT_PREVIEW = 180
_TIME_BUDGET_S = 0.5
_S0_COMMANDS = frozenset({
    "body_set_joints", "body_set_pose", "body_set_gripper", "body_move_base", "body_stop",
    "body_set_lift", "body_execute_rab_actions",
})
_CAPABILITY_TOOLS = frozenset({"capability_list", "capability_get", "capability_save", "capability_delete"})

_cache: dict[str, tuple[float, int, list[dict]]] = {}
_lock = threading.Lock()


def session_files(robot_home: str) -> set[str]:
    """Every DSH session file of the robot's Harness home."""
    return set(glob.glob(f"{robot_home}/sessions/*/*/session.v4.jsonl.zstd"))


def _session_file(robot_home: str, exclude: frozenset[str]) -> str | None:
    """The newest DSH session file of the robot's Harness home that is not in ``exclude``."""
    files = session_files(robot_home) - exclude
    return max(files, key=os.path.getmtime) if files else None


def _decode(path: str) -> list[dict]:
    try:
        with open(path, "rb") as fh:
            data = zstandard.ZstdDecompressor().stream_reader(fh, read_across_frames=True).read()
    except zstandard.ZstdError as exc:
        raise RuntimeError(f"zstd failed to decode {path}: {exc}") from exc
    text = data.decode("utf-8", errors="replace")  # dsh writes UTF-8 whatever the locale
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _rows(path: str, deadline: float) -> list[dict]:
    """The session's rows, from the cache while the file is unchanged."""
    stat = os.stat(path)
    if time.monotonic() > deadline:
        raise TimeoutError(f"reading {path} would exceed the thinking budget")
    with _lock:
        cached = _cache.get(path)
        if cached is not None and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
            return cached[2]
    rows = _decode(path)
    with _lock:
        _cache[path] = (stat.st_mtime, stat.st_size, rows)
        for other in [p for p in _cache if p != path][:20]:
            _cache.pop(other, None)
    return rows


def _entry_id(path: str, index: int) -> str:
    """Identify an append-only session row without exposing its filesystem path."""
    return f"{hashlib.sha256(path.encode()).hexdigest()[:16]}:{index}"


def _prompt_text(message: dict) -> str:
    content = message.get("content", "")
    return content if isinstance(content, str) else "\n".join(
        block["text"] for block in content if block.get("type") == "text")


def _session_by_id(home: str, session_id: str) -> str | None:
    return next((path for path in session_files(home)
                 if os.path.basename(os.path.dirname(path)) == session_id), None)


def session_prompts(home: str, session_id: str, after: str = "") -> dict:
    """Read the latest logged prompts for the console's active session."""
    path = _session_by_id(home, session_id)
    if path is None:
        return {"sessionId": session_id, "ready": False}
    rows = _rows(path, time.monotonic() + _TIME_BUDGET_S)
    system = next((row for row in reversed(rows) if row.get("type") == "system/message"), None)
    operator = next((row for row in reversed(rows) if row.get("type") == "user/message"
                     and row["data"].get("source", {}).get("kind") == "user"), None)
    context_sources = {"agent-instructions", "runtime-context", "skill-catalog", "ego-reflection"}
    injected = [row for row in rows if row.get("type") == "user/message"
                and row["data"].get("source", {}).get("kind") in context_sources
                and (operator is None or row["seq"] > operator["seq"])]
    revision = ":".join(str(row["seq"]) if row is not None else "-"
                        for row in (system, operator, *injected))
    if revision == after:
        return {"sessionId": session_id, "revision": revision, "unchanged": True}
    return {"sessionId": session_id, "ready": system is not None or operator is not None, "revision": revision,
            "systemPrompt": _prompt_text(system["data"]["message"]) if system is not None else None,
            "operatorPrompt": _prompt_text(operator["data"]) if operator is not None else None,
            "injectedPrompts": [{"source": row["data"]["source"]["kind"], "text": _prompt_text(row["data"])}
                                for row in injected]}


def _reasoning(row: dict) -> str:
    """Reasoning text of an assistant event, or empty text for other events."""
    if row.get("type") != "assistant/message":
        return ""
    return "".join(p["text"] for p in row["data"]["message"]["content"] if p["type"] == "reasoning").strip()


def _recorded_calls(rows: list[dict]) -> dict[tuple, dict]:
    """Merge call and result events in order of first appearance."""
    calls: dict[tuple, dict] = {}
    for row in rows:
        kind = row.get("type")
        if kind in ("tool/ptc-dispatch-start", "tool/ptc-dispatch"):
            data = row["data"]
            key = ("ptc", data["rootCallId"], data["subCallId"])
        elif kind == "tool/call":
            data = row["data"]
            key = ("direct", data.get("turn"), data.get("step"), data["callId"])
        elif kind == "tool/result":
            event = row["data"]
            data = event["message"]
            key = ("direct", event.get("turn"), event.get("step"), data["toolCallId"])
        else:
            continue
        calls[key] = {**calls.get(key, {}), **data}
    return calls


def _thinking_calls(
    rows: list[dict],
) -> tuple[dict[str, dict[str, dict]], dict[tuple[int | None, int | None, str], dict]]:
    """Index recorded calls by the tool-call keys on each thinking step."""
    nested: dict[str, dict[str, dict]] = {}
    direct: dict[tuple[int | None, int | None, str], dict] = {}
    for key, data in _recorded_calls(rows).items():
        if key[0] == "ptc":
            _, root, sub = key
            nested.setdefault(root, {})[sub] = data
        else:
            _, turn, step, call_id = key
            direct[(turn, step, call_id)] = data
    return nested, direct


def _arguments(data: dict) -> dict | None:
    """Normalize nested arguments and raw JSON arguments from direct calls."""
    arguments = data.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return None
    return arguments if isinstance(arguments, dict) else None


def _call_status(data: dict) -> str:
    """Use the recorded result to distinguish pending, successful and failed calls."""
    if "isError" not in data:
        return "started"
    return "failed" if data["isError"] else "completed"


def _call_result(data: dict) -> dict:
    try:
        value = json.loads(_prompt_text(data))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _skill_call_id(path: str, key: tuple) -> str:
    return hashlib.sha256(json.dumps([path, key]).encode()).hexdigest()[:24]


def session_skill_arguments(home: str, session_id: str, call_id: str) -> str:
    """Return the recorded JSON arguments for a call in the selected session."""
    path = _session_by_id(home, session_id)
    if path is not None:
        for key, data in _recorded_calls(_rows(path, time.monotonic() + _TIME_BUDGET_S)).items():
            if _skill_call_id(path, key) == call_id and (args := _arguments(data)) is not None:
                return json.dumps(args, ensure_ascii=False, indent=2)
    raise KeyError(call_id)


def session_skill_calls(home: str, session_id: str, terminal_jobs: dict | None = None) -> list[dict]:
    """Project the current session's recent motion and capability calls for the activity panel."""
    path = _session_by_id(home, session_id)
    if path is None:
        return []
    recent = []
    receipts: dict[str, str] = {}
    for key, data in _recorded_calls(_rows(path, time.monotonic() + _TIME_BUDGET_S)).items():
        tool = data.get("name")
        status = _call_status(data)
        if tool in _S0_COMMANDS:
            command = _s0_call(data)
            call = {"level": "S0", "tool": tool, "action": "control", "status": command["status"]}
            if tool == "body_set_lift":
                lift = (command["arguments"] or {}).get("liftM")
                if type(lift) in (int, float):
                    call["targetLiftM"] = lift
        elif tool in _CAPABILITY_TOOLS:
            call = {"level": "S2", "tool": tool, "action": tool.removeprefix("capability_"), "status": status}
            name = (_arguments(data) or {}).get("name")
            if isinstance(name, str) and name:
                call["name"] = name
        elif tool in ("ego_predict", "skill_run", "skill_status", "ego_explore", "policy_run", "policy_status"):
            args = _arguments(data) or {}
            result = _call_result(data) if status == "completed" else {}
            if tool == "policy_run" and terminal_jobs:
                result = {**result, **terminal_jobs.get(result.get("jobId"), {})}
            name = result.get("skillId") or result.get("skill") or args.get("skill")
            if tool == "ego_predict":
                receipt = result.get("receipt")
                if isinstance(receipt, str) and isinstance(name, str):
                    receipts[receipt] = name
                if isinstance(result.get("feasible"), bool):
                    status = "feasible" if result["feasible"] else "infeasible"
            elif tool == "ego_explore":
                name = name or "look_around"
            elif not name and isinstance(args.get("receipt"), str):
                name = receipts.get(args["receipt"])
            if tool != "ego_predict" and result.get("state") in (
                "running", "queued", "succeeded", "failed", "cancelled", "interrupted", "returned", "stopped",
            ):
                status = result["state"]
            call = {"level": "S1", "tool": tool,
                    "action": {"ego_predict": "predict", "policy_status": "status", "skill_status": "status"}.get(tool, "execute"), "status": status,
                    **{k: result[k] for k in ("skillId", "implementationId", "version") if k in result}}
            if isinstance(name, str) and name:
                call["name"] = name
        else:
            continue
        recent.append((key, call, data))
    visible = []
    for key, call, data in recent[-40:]:
        if args := _arguments(data):
            text = json.dumps(args, ensure_ascii=False, separators=(",", ":"))
            call["arguments"] = text[:_SKILL_ARGUMENT_PREVIEW]
            if len(text) > _SKILL_ARGUMENT_PREVIEW:
                call["argumentsId"] = _skill_call_id(path, key)
        visible.append(call)
    return visible


def _s0_call(data: dict) -> dict:
    """Expose the command and status with encoder values from confirmed arrivals."""
    arguments = _arguments(data)
    if data["name"] == "body_execute_rab_actions" and arguments is not None:
        actions = arguments.get("actions")
        arguments = {"frames": len(actions)} if isinstance(actions, list) else None
    call = {"name": data["name"], "arguments": arguments, "status": _call_status(data)}
    if call["status"] != "completed":
        return call
    result = _call_result(data)
    if result.get("state") == "reached":
        call["status"] = "reached"
        call["measuredJoints"] = result.get("joints")
        if data["name"] == "body_set_pose":
            call["measuredPose"] = result.get("pose")
    return call


def _thinking_of(rows: list[dict], limit: int, path: str) -> list[dict]:
    """Preview steps with reasoning or tool calls, oldest first."""
    starts = [r for r in rows if r.get("type") == "step/start"]
    last_start = starts[-1]["time"] if starts else 0
    nested, direct = _thinking_calls(rows)
    out = []
    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        if row.get("type") != "assistant/message":
            continue
        reasoning = _reasoning(row)
        assistant = row["data"]
        tools = [p for p in assistant["message"]["content"] if p["type"] == "tool-call"]
        if not (reasoning or tools):
            continue
        calls = []
        for tool in tools:
            call_id = tool.get("id")
            recorded = direct.get((assistant.get("turn"), assistant["step"], call_id))
            if recorded is not None:
                calls.append({**tool, **recorded})
            calls.extend(nested.get(call_id, {}).values())
        s0_calls = []
        tool_calls = []
        capability_calls = []
        capabilities: dict[str, None] = {}
        for data in calls:
            name = data["name"]
            status = _call_status(data)
            if name in _S0_COMMANDS:
                s0_calls.append(_s0_call(data))
            elif name in _CAPABILITY_TOOLS:
                call = {"name": name, "status": status}
                capability = (_arguments(data) or {}).get("name")
                if isinstance(capability, str) and capability:
                    call["capability"] = capability
                    if name == "capability_get" and status == "completed":
                        capabilities[capability] = None
                capability_calls.append(call)
            else:
                tool_calls.append({"name": name, "status": status})
        out.append({"id": _entry_id(path, index), "step": assistant["step"], "active": row["time"] >= last_start,
                    "text": reasoning[-_TEXT_LIMIT:], "truncated": len(reasoning) > _TEXT_LIMIT,
                    "totalChars": len(reasoning), "conclusion": [tool["name"] for tool in tools],
                    **({"s0Calls": s0_calls} if s0_calls else {}),
                    **({"toolCalls": tool_calls} if tool_calls else {}),
                    **({"capabilityCalls": capability_calls} if capability_calls else {}),
                    **({"capabilities": list(capabilities)} if capabilities else {})})
        if len(out) == limit:
            break
    return out[::-1]


def thinking_state(robot_homes: dict[str, str], limit: int = 3, exclude: frozenset[str] = frozenset()) -> dict[str, dict]:
    """Live thinking per robot, including recorded tool and capability-library calls.

    :param robot_homes: robot id to its DSH home directory.
    :param limit: displayed steps per robot, newest last.
    :param exclude: session files not to read (those of an episode the operator reset).
    :returns: per robot ``{entries, error}`` (one of them None)."""
    deadline = time.monotonic() + _TIME_BUDGET_S
    out: dict[str, dict] = {}
    for rid, home in robot_homes.items():
        path = _session_file(home, exclude)
        if path is None:
            continue
        try:
            out[rid] = {"entries": _thinking_of(_rows(path, deadline), limit, path), "error": None}
        except (OSError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
            out[rid] = {"entries": [], "error": f"{type(exc).__name__}: {exc}"}
    return out


def thinking_text(robot_homes: dict[str, str], robot: str, entry: str,
                  exclude: frozenset[str] = frozenset()) -> dict:
    """Read one reasoning block in full from the robot's current non-excluded session.

    :param robot_homes: configured robot ids and Harness homes; callers cannot supply paths.
    :param robot: configured robot id.
    :param entry: opaque id returned by ``thinking_state``.
    :param exclude: sessions hidden after an episode reset.
    :returns: ``{id, text}`` with the untruncated reasoning text.
    :raises KeyError: unknown robot, expired session, or missing reasoning entry.
    :raises OSError: the session cannot be read.
    :raises RuntimeError: compressed session data is invalid.
    :raises TimeoutError: the read deadline expired.
    :raises json.JSONDecodeError: session events are malformed.
    """
    deadline = time.monotonic() + _TIME_BUDGET_S
    home = robot_homes.get(robot)
    path = _session_file(home, exclude) if home is not None else None
    if path is None:
        raise KeyError(entry)
    rows = _rows(path, deadline)
    for index, row in enumerate(rows):
        if _entry_id(path, index) == entry:
            text = _reasoning(row)
            if text:
                return {"id": entry, "text": text}
            break
    raise KeyError(entry)
