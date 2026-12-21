"""Isaac interpreter fixture for a physically pinched and released inventory bag."""

import sys
from pathlib import Path

from isaacsim import SimulationApp

app = SimulationApp({"headless": True, "disable_viewport_updates": True})
try:
    import numpy as np
    from scipy.spatial.transform import Rotation

    steward_dir = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(steward_dir / "src/steward/inventory"))
    from isaac_worker import Stage

    stage = Stage(steward_dir / "assets/inventory/scene_inventory_steward.usda", 1 / 120)
    indices = {name: index for index, name in enumerate(stage.robot.dof_names)}
    # A tool-down pose in the clear aisle, solved against the imported AgileX kinematics.
    column = -0.5999874
    raw = {"lifting_joint": column,
           **{f"fl_joint{i}": q for i, q in enumerate(
               (-.004403, 2.438464, -1.484164, .000422, .703554, 1.565912), 1)}}
    for arm in ("fl", "fr"):
        raw.update({f"{arm}_joint7": .05, f"{arm}_joint8": -.05})
    stage.reset({indices[k]: v for k, v in raw.items()})
    stage.step(16, {})
    bag = "/World/Inventory/middle_0/Bag_29"
    row = stage.items.index(bag)
    body = stage.indices[row]
    tcp, wrist_quat = stage.links["L_link6"].get_world_poses()
    wrist = Rotation.from_quat(np.roll(wrist_quat[0], -1))
    # Position the real bag between open fingers. Suspending gravity here is only
    # a fixture for setup and closing. The lift and the release run with gravity.
    orientation = wrist * Rotation.from_matrix([[0, 1, 0], [1, 0, 0], [0, 0, -1]])
    center = stage.bounds[bag][0]
    origin = tcp[0] + wrist.apply([0, 0, .145]) - orientation.apply(center)
    stage.rigids.disable_gravities(indices=[body])
    stage.rigids.set_world_poses(np.array([origin]),
                                np.array([np.roll(orientation.as_quat(), 1)]), indices=[body])
    stage.rigids.set_velocities(np.zeros((1, 6), dtype=np.float32), indices=[body])
    close = {indices["fl_joint7"]: 0., indices["fl_joint8"]: 0.}
    frame = stage.step(160, close)
    assert frame[-1]["L_link6"]["path"] == bag
    start_z = frame[2][row, 2]
    stage.rigids.enable_gravities(indices=[body])
    for tick in range(1, 13):
        frame = stage.step(12, {indices["lifting_joint"]: column + .06 * tick / 12})
        grip = frame[-1]["L_link6"]
        assert grip["path"] == bag and min(grip["contactForcesN"]) > .1
        assert grip["otherContactN"] < .1
    lifted_z = frame[2][row, 2]
    assert lifted_z - start_z > .045
    frame = stage.step(150, {indices["fl_joint7"]: .05, indices["fl_joint8"]: -.05})
    assert "L_link6" not in frame[-1]
    assert frame[2][row, 2] < lifted_z - .1
    print("PHYSX_GRASP_VERIFIED", flush=True)
finally:
    app.close(wait_for_replicator=False)
