"""JSON-over-HTTP services: binding a fixed port that a stopped service or a running one still
holds, and results that JSON cannot represent."""

from __future__ import annotations

import io
import json
import math
import socket
import threading
import urllib.error
import urllib.request
from unittest.mock import Mock

import pytest

from steward.net import Binary, JsonServer, NO_CONTENT, address_in_use


def _held_port() -> socket.socket:
    held = socket.socket()
    held.bind(("127.0.0.1", 0))
    held.listen()
    return held


def test_a_fixed_port_freed_within_the_wait_is_bound():
    held = _held_port()
    port = held.getsockname()[1]
    threading.Timer(0.6, held.close).start()
    server = JsonServer({}, port=port, name="probe", bind_wait_s=5.0).start()
    try:
        assert server.port == port
    finally:
        server.stop()


def test_a_fixed_port_still_held_after_the_wait_fails_loudly():
    held = _held_port()
    try:
        with pytest.raises(OSError) as caught:
            JsonServer({}, port=held.getsockname()[1], name="probe", bind_wait_s=0.6)
        assert address_in_use(caught.value)
    finally:
        held.close()


def test_a_second_server_on_a_running_servers_port_is_refused_not_sharing_it():
    first = JsonServer({}, port=0, name="first").start()
    try:
        with pytest.raises(OSError) as caught:
            JsonServer({}, port=first.port, name="second")
        assert address_in_use(caught.value)
    finally:
        first.stop()


def test_a_result_holding_a_non_finite_number_is_a_json_server_error():
    server = JsonServer({("GET", "/far"): lambda q, b: {"clearance": math.inf}}, port=0, name="probe").start()
    try:
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"{server.url}/far", timeout=5)
        assert caught.value.code == 500
        assert "not representable as JSON" in json.loads(caught.value.read())["error"]
    finally:
        server.stop()


@pytest.mark.parametrize(("result", "writes"), [
    ({"ready": True}, [None, BrokenPipeError()]),
    (Binary(b"frame", "image/jpeg"), [None, ConnectionResetError()]),
    (NO_CONTENT, [BrokenPipeError()]),
])
def test_client_disconnect_logs_only_the_route_and_duration(result, writes, caplog):
    server = JsonServer({("GET", "/state"): lambda q, b: result})
    peer = Mock(spec=socket.socket)
    peer.makefile.return_value = io.BytesIO(b"GET /state?token=private HTTP/1.0\r\n\r\n")
    peer.sendall.side_effect = writes
    try:
        server._httpd.finish_request(peer, ("127.0.0.1", 12345))
        assert len(caplog.records) == 1
        record = caplog.records[0]
        assert f"port {server.port} during GET '/state'" in record.message
        assert " ms" in record.message and type(writes[-1]).__name__ in record.message
        assert "private" not in record.message and record.exc_info is None
    finally:
        server.stop()
