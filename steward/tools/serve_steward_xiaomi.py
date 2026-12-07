"""Bridge Steward's synchronous camera history to Xiaomi's checkpoint processor and model server."""

import argparse
import base64
from io import BytesIO
import threading
from urllib.parse import urlparse

import numpy as np
from PIL import Image

from steward.ego.pandaomron import CAMERAS
from steward.net import HttpError, JsonServer


def main():
    from eval_robocasa365.entry import EvalClient

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--model", default="tcp://127.0.0.1:19186")
    parser.add_argument("--port", type=int, default=19187)
    args = parser.parse_args()
    address = urlparse(args.model)
    client = EvalClient(args.checkpoint, address.hostname, address.port, "robocasa365", 0.95)
    client.client.client_socket.settimeout(60)
    lock = threading.Lock()

    def infer(_, body):
        try:
            instruction = body["instruction"]
            states = np.asarray(body["states"], dtype=np.float32)
            history = body["images"]
            if states.shape != (4, 14) or len(history) != 4 or not np.isfinite(states).all() or not instruction.strip():
                raise ValueError("Expected four camera frames and four finite 14-dimensional states")
            frames = {}
            for camera in CAMERAS:
                images = []
                for sample in history:
                    with Image.open(BytesIO(base64.b64decode(sample[camera], validate=True))) as image:
                        if image.size != (256, 256):
                            raise ValueError("Expected 256 × 256 policy images")
                        images.append(np.asarray(image.convert("RGB")))
                frames["video." + camera] = np.stack(images)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            raise HttpError(400, str(exc)) from exc
        with lock:
            return {"actions": client.infer(states, frames, instruction).tolist()}

    api = JsonServer({("POST", "/infer"): infer}, port=args.port, name="xiaomi-bridge").start()
    print(api.url, flush=True)
    try:
        threading.Event().wait()
    finally:
        api.stop()
        client.close()


if __name__ == "__main__":
    main()
