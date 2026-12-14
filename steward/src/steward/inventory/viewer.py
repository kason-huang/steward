"""Interactive inspection and unactuated simulation of the inventory world."""

from queue import SimpleQueue
from time import monotonic, sleep

import mujoco
import mujoco.viewer

from steward.inventory import OVERVIEW, load_model


def view() -> None:
    """Open the paused inventory scene until the operator closes the window."""
    model = load_model()
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    keys = SimpleQueue()
    running = False
    steps_per_frame = 8
    period = model.opt.timestep * steps_per_frame
    with mujoco.viewer.launch_passive(model, data, key_callback=keys.put) as viewer:
        with viewer.lock():
            viewer.cam.lookat[:] = OVERVIEW["lookat"]
            viewer.cam.distance = OVERVIEW["distance"]
            viewer.cam.azimuth = OVERVIEW["azimuth"]
            viewer.cam.elevation = OVERVIEW["elevation"]
        print("Inventory paused. Space to run or pause. R to reset.", flush=True)
        while viewer.is_running():
            start = monotonic()
            while not keys.empty():
                key = keys.get_nowait()
                if key == ord(" "):
                    running = not running
                elif key in (ord("R"), ord("r")):
                    mujoco.mj_resetData(model, data)
                    mujoco.mj_forward(model, data)
            if running:
                mujoco.mj_step(model, data, nstep=steps_per_frame)
            viewer.sync()
            sleep(max(0.0, period - (monotonic() - start)))
