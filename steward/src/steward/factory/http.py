"""HTTP and storage primitives for the independently deployed factory services."""

import json
import logging
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from steward.net import Binary, HttpError, NO_CONTENT


class FactoryServer(ThreadingHTTPServer):
    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"

    def start(self):
        from threading import Thread

        Thread(target=self.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.shutdown()
        self.server_close()


def serve(dispatch, port, host="127.0.0.1"):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            target = urlsplit(self.path)
            parts = tuple(unquote(segment) for segment in target.path.split("/") if segment)
            query = {key: values[-1] for key, values in parse_qs(target.query).items()}
            status = 200
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 65536:
                    raise HttpError(413, "请求体太大")
                try:
                    body = json.loads(self.rfile.read(length)) if length else {}
                except (ValueError, UnicodeError, RecursionError) as exc:
                    raise HttpError(400, "请求体必须是 JSON 对象") from exc
                if not isinstance(body, dict):
                    raise HttpError(400, "请求体必须是 JSON 对象")
                result = dispatch(self.command, parts, query, body)
            except HttpError as exc:
                status, result = exc.status, {"error": str(exc)}
            except Exception:
                logging.exception("Factory request failed: %s %s", self.command, target.path)
                status, result = 500, {"error": "工厂服务处理失败"}
            if result is NO_CONTENT:
                self.send_response(204)
                self.end_headers()
                return
            if not isinstance(result, Binary):
                result = Binary(json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8")
            self.send_response(status)
            self.send_header("Content-Type", result.content_type)
            self.send_header("Content-Length", str(len(result.data)))
            self.send_header("Cache-Control", "no-store")
            for key, value in result.headers.items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(result.data)
            except (BrokenPipeError, ConnectionResetError):
                return

        def log_message(self, *_args):
            return

        do_GET = do_POST = do_PATCH = do_PUT = handle_request

    return FactoryServer((host, port), Handler)


@contextmanager
def database(path, *, write=False):
    with closing(sqlite3.connect(path, timeout=10)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def required_text(body, key):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HttpError(400, f"{key} 必须为非空字符串")
    return value.strip()


def quantity(body, key="quantity", *, minimum=1):
    value = body.get(key)
    if type(value) is not int or not minimum <= value < 2**63:
        raise HttpError(400, f"{key} 必须为不小于 {minimum} 的整数")
    return value
