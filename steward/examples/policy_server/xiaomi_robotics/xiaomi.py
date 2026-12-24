"""Xiaomi Robotics 1, RoboCasa365 processor and Ascend inference.

The protocol carries RGB and robot measurements. The 60-wide state tensor,
video template, normalization and rollout horizon belong only to this adapter.
"""
from collections import deque
from pathlib import Path
import time

import numpy as np
from PIL import Image

CAMERAS = ("robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand")
ROBOT = "robocasa365"
POLICY = "xiaomi-robotics-1-robocasa365"
REPLAN = 16


def crop(rgb):
    """Crop once before tokenization, using the reference 0.95 ratio."""
    frame = Image.fromarray(rgb)
    w, h = frame.size
    cw, ch = int(w * 0.95), int(h * 0.95)
    x, y = (w - cw) // 2, (h - ch) // 2
    return frame.crop((x, y, x + cw, y + ch)).resize((w, h), Image.Resampling.BILINEAR)


class History:
    """One episode of one instruction. Keep RGB and state aligned across batches."""

    def __init__(self):
        self.frames = deque(maxlen=7)

    def append(self, batch):
        if not isinstance(batch, list) or len(batch) != (REPLAN if self.frames else 1):
            raise ValueError("Expected the reset frame or a complete control batch")
        for frame in batch:
            if self.frames:
                last = self.frames[-1]
                if frame["episode"] != last["episode"] or not np.isclose(
                        frame["stamp"] - last["stamp"], 0.05, rtol=0, atol=1e-6):
                    raise ValueError("Nonconsecutive PandaOmron observations")
            if not np.isfinite(frame["stamp"]):
                raise ValueError("Missing simulation time")
            state = frame["state"]
            if state.shape != (14,) or state.dtype != np.float32 or not np.isfinite(state).all():
                raise ValueError("Expected 14 finite float32 state values")
            for name in CAMERAS:
                rgb = frame["images"][name]
                if rgb.shape != (256, 256, 3) or rgb.dtype != np.uint8:
                    raise ValueError(f"Invalid RGB frame for {name}")
            self.frames.append(frame)
        return [self.frames[max(0, len(self.frames) - 1 - i)] for i in (6, 4, 2, 0)]


def prepare(processor, frames, instruction):
    state = np.zeros((1, 4, 60), dtype=np.float32)
    state[0, :, :14] = np.stack([f["state"] for f in frames])
    content = []
    for name, label in zip(CAMERAS, ("Left camera: ", "\nRight camera: ", "\nWrist camera: "), strict=True):
        content.append({"type": "text", "text": label})
        content.append({"type": "video", "video": [crop(f["images"][name]) for f in frames]})
    content.append({"type": "text", "text": f"\n\nGenerate robot actions for the task:\n{instruction} /no_cot"})
    messages = [{"role": "user", "content": content},
                {"role": "assistant", "content": [{"type": "text", "text": "<cot></cot>"}]}]
    return processor.apply_chat_template(messages, tokenize=True, return_dict=True, return_tensors="pt",
                                         do_resize=False, state=state, robot_type=ROBOT)


class Xiaomi:
    """Load a verified local Hugging Face snapshot on an explicitly selected NPU."""

    def __init__(self, model_dir, device="npu:0", attention="eager"):
        import torch
        import torch_npu  # noqa: F401 - registers the Ascend backend
        from transformers import AutoModel, AutoProcessor

        self.device = torch.device(device)
        torch.npu.set_device(self.device)
        snapshot = Path(model_dir).resolve(strict=True)
        self.processor = AutoProcessor.from_pretrained(
            snapshot, local_files_only=True, trust_remote_code=True, use_fast=False)
        if ROBOT not in self.processor.list_robot_types():
            raise ValueError("Checkpoint has no RoboCasa365 action statistics")
        self.model = AutoModel.from_pretrained(
            snapshot, local_files_only=True, trust_remote_code=True, attn_implementation=attention,
            dtype=torch.bfloat16).eval().to(device=self.device, dtype=torch.bfloat16)

    def infer(self, frames, instruction):
        import torch

        start = time.monotonic()
        inputs = prepare(self.processor, frames, instruction)
        with torch.inference_mode():
            values = {k: (v.to(device=self.device, dtype=self.model.dtype if v.is_floating_point() else v.dtype)
                          if torch.is_tensor(v) else v) for k, v in inputs.items()}
            torch.npu.synchronize(self.device)
            ready = time.monotonic()
            raw = self.model(**values, task_id=ROBOT).actions.cpu()
            end = time.monotonic()
            decoded = self.processor.decode_action(raw, robot_type=ROBOT)
            actions = decoded[0, :REPLAN, :12].float().contiguous().numpy()
        if actions.shape != (REPLAN, 12) or not np.isfinite(actions).all():
            raise ValueError("Xiaomi returned an invalid action chunk")
        return actions, {"preprocess_s": ready-start, "inference_s": end-ready,
                         "server_s": time.monotonic()-start}
