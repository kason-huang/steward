"""Launch the single-device inference service, with per-connection observation history."""
import argparse
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from steward.policy.wire import MAX_MESSAGE, pack, unpack
from .xiaomi import History, POLICY, Xiaomi


class Service:
    """Keep all NPU operations on one thread. No state is shared across inference sessions."""

    def __init__(self, worker, backend):
        self.worker, self.backend = worker, backend
        self.slot = threading.Lock()

    def handle(self, ws):
        session = None
        history = None
        try:
            for raw in ws:
                try:
                    req = unpack(raw)
                    op = req["op"]
                    if op == "info":
                        ws.send(pack({"policy": POLICY, "ready": True}))
                        continue
                    if op == "reset" and session is None:
                        instruction = req["instruction"]
                        session = req["session_id"]
                        if (req["policy"] != POLICY or not isinstance(session, str) or not session
                                or not isinstance(instruction, str) or not instruction.strip()):
                            raise ValueError("Invalid policy session")
                        history = History()
                        ws.send(pack({"session_id": session, "ready": True}))
                        continue
                    if session is None or req["session_id"] != session:
                        raise ValueError("No matching policy session")
                    if op == "close":
                        ws.send(pack({"session_id": session, "closed": True}))
                        return
                    if op != "infer" or not isinstance(req["request_id"], str):
                        raise ValueError("Invalid inference request")
                    frames = history.append(req["observations"])
                    # A client may disconnect during inference. Its result remains private to this handler.
                    if not self.slot.acquire(blocking=False):
                        raise RuntimeError("NPU busy")
                    try:
                        actions, timing = self.worker.submit(self.backend.infer, frames, instruction).result()
                    finally:
                        self.slot.release()
                    header = {"session_id": session, "request_id": req["request_id"], "timing": timing}
                    print(json.dumps({**header, "time": time.time()}), flush=True)
                    ws.send(pack({**header, "actions": actions}))
                except ConnectionClosed:
                    return
                except Exception as exc:
                    logging.exception("Closing policy session %s", session)
                    ws.send(pack({"error": str(exc)[:512], "session_id": session}))
                    return
        except ConnectionClosed:
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--device", default="npu:0")
    parser.add_argument("--port", type=int, default=18086)
    parser.add_argument("--attention", choices=("eager", "sdpa"), default="eager")
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=1) as worker:
        backend = worker.submit(Xiaomi, args.model_dir, args.device, args.attention).result()
        service = Service(worker, backend)
        with serve(service.handle, "127.0.0.1", args.port, max_size=MAX_MESSAGE,
                   compression=None, origins=[None]) as server:
            print(f"{POLICY} ready on 127.0.0.1:{args.port}", flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
