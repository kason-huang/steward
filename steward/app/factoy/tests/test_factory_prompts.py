import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
import zstandard

from steward.factory.console import Console
from steward.factory.prompts import prompts
from steward.net import HttpError

ORDER = {"order_id": "O-0123456789abcdef", "session_id": "session-01234567-89ab-cdef-0123-456789abcdef"}


def test_capture_keeps_each_wire_body_without_headers(tmp_path, monkeypatch):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the Ego Harness")
    module = Path(__file__).parents[1] / "factory/capture-prompts.mjs"
    env = os.environ | {
        "DSH_HOME": str(tmp_path), "DEEPSEEK_API_KEY": "test-secret",
        "NODE_OPTIONS": "--import=" + module.as_uri() + "?order=" + ORDER["order_id"],
    }
    subprocess.run([node, "--input-type=module", "-e", """
        import {createServer} from 'node:http';
        import {once} from 'node:events';
        const server = createServer((req,res) => {
          let text = '';
          req.setEncoding('utf8');
          req.on('data', part => text += part);
          req.on('end', () => res.end(text));
        }).listen(0, '127.0.0.1');
        await once(server, 'listening');
        const url = 'http://127.0.0.1:' + server.address().port;
        const headers = {'x-deepseek-harness-session-id':process.argv[1], authorization:'Bearer hidden'};
        for (let i = 1; i <= 2; i++) {
          const body = JSON.stringify({model:'deepseek-flash',system:'instructions',tools:[{name:'pick'}],
            messages:[{role:'user',content:'汉'.repeat(90000)+i}], extra:'test-secret'});
          const reply = await fetch(url+'/anthropic/v1/messages', {method:'POST',headers,body});
          if (await reply.text() !== body) throw Error('Modified request');
        }
        await fetch(url+'/stock', {method:'POST',headers,body:'{}'});
        server.close();
    """, ORDER["session_id"]], check=True, env=env, timeout=15)
    console = Console("orders", "stock", "world", {}, tmp_path / "records", tmp_path)
    monkeypatch.setattr(console, "get_order", lambda _: ORDER)
    path = ("api", "orders", ORDER["order_id"], "prompts")
    assert not console.dispatch("GET", path, {}, {})["times"]
    console.save_record(ORDER["order_id"], ORDER["session_id"], [])
    assert len(console.dispatch("GET", path, {}, {})["times"]) == 2
    for i in ("1", "2"):
        raw = console.dispatch("GET", path + (i,), {}, {}).data
        assert b"hidden" not in raw and b"test-secret" not in raw
        data = json.loads(raw)
        assert data["messages"][0]["content"] == "汉" * 90000 + i
        assert data["system"] == "instructions" and data["tools"] == [{"name": "pick"}]
    for number in ("0", "3", ".."):
        with pytest.raises(HttpError, match="找不到"):
            prompts(tmp_path, ORDER, number)
    assert not prompts(tmp_path, ORDER | {"order_id": "O-ffffffffffffffff"})["times"]


def test_historical_step_excludes_its_own_response(tmp_path):
    folder = tmp_path / "sessions/workspace" / ORDER["session_id"]
    folder.mkdir(parents=True)
    rows = [{"type": "session", "id": ORDER["session_id"]}]
    for kind, data in [
        ("step/start", {}),
        ("system/message", {"message": {"role": "system", "content": "system"}}),
        ("user/message", {"role": "user", "content": "执行工厂订单 " + ORDER["order_id"] + "。"}),
        ("request/header", {"header": {"tools": ["pick"], "config": {}}}),
        ("assistant/message", {"message": {"role": "assistant", "content": "response"}}),
        ("tool/result", {"message": {"role": "tool", "content": "result"}}),
        ("step/start", {}),
    ]:
        rows.append(dict(type=kind, data=data, time=len(rows), seq=len(rows)))
    (folder / "session.v4.jsonl.zstd").write_bytes(zstandard.ZstdCompressor().compress(
        "\n".join(map(json.dumps, rows)).encode()))
    assert prompts(tmp_path, ORDER) == {"source": "history", "times": [1, 7]}
    assert len(prompts(tmp_path, ORDER, "1")["messages"]) == 2
    assert len(prompts(tmp_path, ORDER, "2")["messages"]) == 4
    assert not prompts(tmp_path, ORDER | {"order_id": "O-ffffffffffffffff"})["times"]
