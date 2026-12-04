"""G1 navigation distinguishes flat floor covers from blocking geometry."""

import numpy as np
import pytest

from steward.ego.bodies import prepare_body
from steward.ego.esim import Esim
from steward.ego.estimator import EgoEstimator, Track


@pytest.fixture(scope="module")
def g1_planner():
    body = prepare_body("agibot-g1")
    return body.model, Esim(body.model, body.config.esim, body.arm)


@pytest.mark.parametrize(("category", "bottom", "size", "traversable"), [
    ("livingroomrug", .003, (1.20, .90, .005), True),
    ("floor", .003, (1.20, .90, .005), True),
    ("floor", .003, (1.20, .90, .020), False),
    ("floor", .020, (1.20, .90, .005), False),
    ("floor", .003, (1.20, .10, .005), False),
    ("table", .000, (1.20, .90, .450), False),
])
def test_g1_navigates_over_a_wide_flat_floor_cover(g1_planner, category, bottom, size, traversable):
    model, planner = g1_planner
    estimator = EgoEstimator(robot_model=model)
    estimator.odometry = {"x": 0.0, "y": 0.0, "yaw": 0.0, "sigma": {"pos": 0.0, "yaw": 0.0}}
    estimator.tracks["e:1"] = Track(
        id="e:1", category_counts={category: 5.0}, pos=np.array([1.50, 0.0, bottom + size[2] / 2]),
        var=np.full(3, 1e-4), yaw=0.0, yaw_var=1e-3, size=np.array(size),
        observations=10, first_seen=0.0, last_seen=0.0, existence=1.0,
    )
    receipt = planner.predict(estimator.to_scene(), "navigate", {"x": 1.5, "y": 0, "yaw": 0})
    assert receipt["feasible"] is traversable, receipt["issues"]
    if not traversable:
        assert receipt["issues"] == ["goal pose collides with e:1"]
