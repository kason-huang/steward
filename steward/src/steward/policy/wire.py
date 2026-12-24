"""MessagePack for local policy requests. RGB and float arrays travel without copies to lists."""
import math

import msgpack
import numpy as np

MAX_MESSAGE = 16 * 1024 * 1024  # One 16-step 3-camera batch is 9 MiB before metadata.
_DTYPES = {"|u1": np.dtype("uint8"), "<f4": np.dtype("<f4")}


def _encode(value):
    if not isinstance(value, np.ndarray) or value.dtype.str not in _DTYPES:
        raise TypeError("Policy tensors must be uint8 or little-endian float32")
    return {"dtype": value.dtype.str, "shape": list(value.shape), "data": value.tobytes()}


def _decode(value):
    if set(value) != {"dtype", "shape", "data"}:
        return value
    dtype = _DTYPES.get(value["dtype"])
    shape, data = value["shape"], value["data"]
    if (dtype is None or not isinstance(shape, list) or not 1 <= len(shape) <= 4
            or any(type(n) is not int or n < 1 for n in shape) or not isinstance(data, bytes)
            or math.prod(shape) * dtype.itemsize != len(data)):
        raise ValueError("Invalid policy tensor")
    return np.frombuffer(data, dtype=dtype).reshape(shape)


def pack(message):
    raw = msgpack.packb(message, default=_encode, use_bin_type=True)
    if len(raw) > MAX_MESSAGE:
        raise ValueError("Policy message too large")
    return raw


def unpack(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_MESSAGE:
        raise ValueError("Expected a binary policy message within size limit")
    message = msgpack.unpackb(raw, raw=False, object_hook=_decode)
    if not isinstance(message, dict):
        raise ValueError("Expected a policy message map")
    return message
