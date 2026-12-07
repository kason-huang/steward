"""Serialize native PandaOmron control and reject stale observations."""

from dataclasses import dataclass
from threading import Lock
from uuid import UUID, uuid4


@dataclass(frozen=True)
class Segment:
    episode: UUID
    generation: int
    owner: str
    task: str
    segment_id: str


@dataclass(frozen=True)
class ObservationTicket:
    segment: Segment
    step: int


class EpisodeControl:
    """Own simulator steps for one task and issue generation-bound observations."""

    def __init__(self, env, task: str):
        self._env = env
        self._task = task
        self._lock = Lock()
        self._episode = None
        self._generation = 0
        self._step = 0
        self._active = None
        self._segments = {}
        self._observation = None

    def reset(self, seed: int):
        """Invalidate the old episode before resetting the simulator."""
        with self._lock:
            self._active = None
            self._observation = None
            self._segments.clear()
            self._episode = uuid4()
            self._step = 0
            self._observation, info = self._env.reset(seed=seed)
            return self._observation, info

    def begin(self, owner: str, segment_id: str) -> Segment:
        """Admit one segment, returning the original handle for repeated submissions."""
        with self._lock:
            if self._observation is None:
                raise RuntimeError("Reset the episode before acquiring control")
            existing = self._segments.get(segment_id)
            if existing is not None:
                if existing.owner != owner:
                    raise RuntimeError("Segment already belongs to another owner")
                return existing
            if self._active is not None:
                raise RuntimeError("Another segment owns the simulator")
            self._generation += 1
            segment = Segment(self._episode, self._generation, owner, self._task, segment_id)
            self._active = self._segments[segment_id] = segment
            return segment

    def read(self, segment: Segment):
        """Read the current observation with the revision that permits its use."""
        with self._lock:
            self._require_active(segment)
            return ObservationTicket(segment, self._step), self._observation

    def verify(self, ticket: ObservationTicket) -> None:
        """Reject an inference response when its observation can no longer be used."""
        with self._lock:
            self._require_current(ticket)

    def step(self, ticket: ObservationTicket, action):
        """Advance once when the observation and its owner still match."""
        with self._lock:
            self._require_current(ticket)
            try:
                transition = self._env.step(action)
            except Exception:
                self._active = None
                self._observation = None
                raise
            self._step += 1
            self._observation = transition[0]
            return transition

    def release(self, segment: Segment) -> None:
        """Revoke a segment without allowing it to revoke a newer owner."""
        with self._lock:
            self._require_active(segment)
            self._active = None

    def brake(self, segment: Segment) -> Segment:
        """Revoke the acting owner and keep exclusive control for native braking."""
        with self._lock:
            self._require_active(segment)
            self._generation += 1
            braking = Segment(
                self._episode, self._generation, "runtime-hold", self._task, f"{segment.segment_id}:brake",
            )
            self._active = braking
            return braking

    def _require_active(self, segment: Segment) -> None:
        if self._active != segment:
            raise RuntimeError("Stale RoboCasa365 control segment")

    def _require_current(self, ticket: ObservationTicket) -> None:
        self._require_active(ticket.segment)
        if ticket.step != self._step:
            raise RuntimeError("Stale RoboCasa365 observation step")
