"""The robot agent's live thinking, S0 commands and capability fetches from the latest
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
_TIME_BUDGET_S = 0.5
_S0_COMMANDS = frozenset({"body_set_joints", "body_set_pose", "body_set_gripper", "body_move_base", "body_stop"})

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


def session_prompts(home: str, session_id: str, after: str = "") -> dict:
    """Read the latest logged prompts for the console's active session."""
    path = next((path for path in session_files(home)
                 if os.path.basename(os.path.dirname(path)) == session_id), None)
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


def _thinking_dispatches(rows: list[dict]) -> dict[str, dict[str, dict]]:
    """Index relevant nested dispatches by root tool call, retaining one row per invocation."""
    calls: dict[str, dict[str, dict]] = {}
    for row in rows:
        if row.get("type") not in ("tool/ptc-dispatch-start", "tool/ptc-dispatch"):
            continue
        data = row["data"]
        name = data.get("name")
        if name in _S0_COMMANDS or name == "capability_get":
            calls.setdefault(data["rootCallId"], {})[data["subCallId"]] = data
    return calls


def _s0_call(data: dict) -> dict:
    """Expose the command and status with encoder values from confirmed arrivals."""
    call = {"name": data["name"], "arguments": data.get("arguments"), "status": "started"}
    if "isError" not in data:
        return call
    if data["isError"]:
        return {**call, "status": "failed"}
    call["status"] = "completed"
    try:
        result = json.loads(_prompt_text(data))
    except json.JSONDecodeError:
        return call  # Some direct tools return plain text.
    if isinstance(result, dict) and result.get("state") == "reached":
        call["status"] = "reached"
        call["measuredJoints"] = result.get("joints")
        if data["name"] == "body_set_pose":
            call["measuredPose"] = result.get("pose")
    return call


def _thinking_of(rows: list[dict], limit: int, path: str) -> list[dict]:
    """Preview steps with reasoning, nested S0 commands or successful capability fetches, oldest first.

    Include the step number, recency, top-level tool names, recorded S0 calls and names of
    fetched capabilities. Reasoning previews carry an opaque full-text id, original character
    count and truncation flag.
    """
    starts = [r for r in rows if r.get("type") == "step/start"]
    last_start = starts[-1]["time"] if starts else 0
    dispatches_by_root = _thinking_dispatches(rows)
    out = []
    for index, row in enumerate(rows):
        if row.get("type") != "assistant/message":
            continue
        reasoning = _reasoning(row)
        message = row["data"]["message"]
        tools = [p for p in message["content"] if p["type"] == "tool-call"]
        dispatches = (data for tool in tools for data in dispatches_by_root.get(tool.get("id"), {}).values())
        s0 = []
        capabilities: dict[str, None] = {}
        for data in dispatches:
            if data["name"] in _S0_COMMANDS:
                s0.append(data)
            elif data["name"] == "capability_get" and data.get("isError") is False:
                arguments = data.get("arguments")
                if isinstance(arguments, dict) and isinstance(name := arguments.get("name"), str):
                    capabilities[name] = None
        if not (reasoning or s0 or capabilities):
            continue
        out.append((index, row, reasoning, tools, s0, capabilities))
    return [
        {"id": _entry_id(path, index), "step": row["data"]["step"], "active": row["time"] >= last_start,
         "text": reasoning[-_TEXT_LIMIT:], "truncated": len(reasoning) > _TEXT_LIMIT,
         "totalChars": len(reasoning), "conclusion": [p["name"] for p in tools],
         **({"s0Calls": [_s0_call(data) for data in s0]} if s0 else {}),
         **({"capabilities": list(capabilities)} if capabilities else {})}
        for index, row, reasoning, tools, s0, capabilities in out[-limit:]
    ]


def thinking_state(robot_homes: dict[str, str], limit: int = 3, exclude: frozenset[str] = frozenset()) -> dict[str, dict]:
    """Live thinking per robot, including recorded S0 commands and fetched capabilities.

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
