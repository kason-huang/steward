"""Classify a load from measured PhysX contact forces at the two finger links."""

# Thresholds follow the physical inventory experiment. The short dwell rejects
# transient impacts while closing and does not retain a load after contact is lost.
CONTACT_FORCE_N = 0.1
CONTACT_DWELL_S = 0.10
FINGER_SPEED_M_S = 0.04
FINGER_SETTLE_S = 1.75  # full USD finger travel plus servo settling and contact dwell


class PinchContacts:
    """Report one common stock body per gripper across consecutive physics ticks."""

    def __init__(self, fingers, timestep):
        self.fingers = fingers
        self.timestep = timestep
        self.reset()

    def reset(self):
        self.tick_forces = {}
        self.streaks = {}
        self.holding = {}

    def begin(self):
        self.tick_forces.clear()

    def record(self, item, other, force):
        if not force:
            return
        contacts = self.tick_forces.setdefault(item, {})
        contacts[other] = contacts.get(other, 0.0) + force

    def finish(self):
        self.holding = {}
        for link, (first, second) in self.fingers.items():
            left = {item for item, hits in self.tick_forces.items() if hits.get(first, 0) > CONTACT_FORCE_N}
            right = {item for item, hits in self.tick_forces.items() if hits.get(second, 0) > CONTACT_FORCE_N}
            if left != right or len(left) != 1:
                self.streaks.pop(link, None)
                continue
            item = next(iter(left))
            previous, count = self.streaks.get(link, (None, 0))
            count = count + 1 if item == previous else 1
            self.streaks[link] = (item, count)
            if count * self.timestep < CONTACT_DWELL_S:
                continue
            hits = self.tick_forces[item]
            self.holding[link] = {
                "path": item,
                "contactForcesN": [hits[first], hits[second]],
                "otherContactN": sum(force for actor, force in hits.items() if actor not in (first, second)),
            }
