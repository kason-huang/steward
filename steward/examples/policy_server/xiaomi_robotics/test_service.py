"""CPU tests for the standalone inference environment."""
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
import unittest

import numpy as np
from websockets.sync.client import connect
from websockets.sync.server import serve

from steward.policy.wire import pack, unpack, MAX_MESSAGE
from .xiaomi import CAMERAS, POLICY
from .__main__ import Service


def frame(i):
    return dict(episode=1, stamp=i / 20, state=np.full(14, i, dtype=np.float32),
                images={c: np.full((256, 256, 3), i, dtype=np.uint8) for c in CAMERAS})


class ServiceTest(unittest.TestCase):
    def test_history_and_reconnect(self):
        sampled = []

        class Backend:
            def infer(self, frames, instruction):
                sampled.append([int(f["state"][0]) for f in frames])
                return np.zeros((16, 12), np.float32), {}

        with ThreadPoolExecutor(1) as pool, serve(Service(pool, Backend()).handle, "127.0.0.1", 0,
                                                 max_size=MAX_MESSAGE, compression=None) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for session in ("a", "b"):
                    with connect(f"ws://127.0.0.1:{server.socket.getsockname()[1]}", proxy=None) as ws:
                        ws.send(pack(dict(op="reset", session_id=session, instruction="open", policy=POLICY)))
                        self.assertTrue(unpack(ws.recv(5))["ready"])
                        for i, batch in enumerate(([frame(0)], [frame(j) for j in range(1, 17)])):
                            ws.send(pack(dict(op="infer", session_id=session, request_id=str(i), observations=batch)))
                            reply = unpack(ws.recv(5))
                            self.assertEqual(reply["actions"].shape, (16, 12))
                            self.assertEqual(reply["session_id"], session)
                            self.assertEqual(reply["request_id"], str(i))
                self.assertEqual(sampled, [[0]*4, [10, 12, 14, 16]]*2)
            finally:
                server.shutdown()
                thread.join(3)

    def test_bad_tensor(self):
        with self.assertRaises(ValueError):
            unpack(pack(dict(dtype="<f4", shape=[4], data=b"123")))
