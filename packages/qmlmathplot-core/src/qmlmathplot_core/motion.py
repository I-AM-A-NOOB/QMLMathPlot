"""Shared camera-motion policy: frame-time integrated critically damped springs.

Both the 2-D and 3-D cameras use these primitives so wheel, keyboard and trackpad moves
have the same feel: accumulate a target, integrate by real elapsed time, no overshoot and
no animation restart when another notch arrives.  Zoom is integrated in log space by the
callers so one notch has the same perceived rate at every scale.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "ANIMATION_DURATION_MS",
    "DEFAULT_SMOOTH_TIME",
    "DampedSpring",
    "critically_damped_step",
    "smooth_time_for_duration",
]

#: Nominal UI move duration in milliseconds (the Cameras' ``animationDuration`` default).
ANIMATION_DURATION_MS = 160
#: Standard critically damped smoothing time in seconds for the default 160 ms move.
DEFAULT_SMOOTH_TIME = 0.0675


def smooth_time_for_duration(duration_ms: float) -> float:
    """Map the public ``animationDuration`` knob (ms) to a critically damped smooth time.

    A critically damped spring reaches about 95 % of a step after ``2.12 * smooth_time``
    seconds, so this keeps the historical duration meaning ("about this long to settle")
    while retaining the spring's continuous velocity through repeated input.
    """
    if duration_ms <= 0.0:
        return 0.0
    return max(0.005, float(duration_ms) * 0.000422)


def critically_damped_step(
    value: float,
    target: float,
    velocity: float,
    dt: float,
    smooth_time: float = DEFAULT_SMOOTH_TIME,
) -> tuple[float, float]:
    """Advance one critically damped spring exactly by ``dt`` seconds.

    ``smooth_time`` is the Unity-style half-life/settle knob (``omega = 2 / smooth_time``).
    The closed-form solution is frame-rate independent and never overshoots from rest.
    """
    if dt <= 0.0:
        return value, velocity
    if smooth_time <= 0.0:
        return target, 0.0
    if value == target and velocity == 0.0:
        return value, velocity
    omega = 2.0 / smooth_time
    x = omega * dt
    decay = math.exp(-x)
    delta = value - target
    impulse = (velocity + omega * delta) * dt
    new_value = target + (delta + impulse) * decay
    new_velocity = (velocity - omega * impulse) * decay
    return new_value, new_velocity


@dataclass(slots=True)
class DampedSpring:
    """One scalar motion channel: current value, target and velocity."""

    value: float
    target: float
    velocity: float = 0.0

    def __post_init__(self) -> None:
        self.value = float(self.value)
        self.target = float(self.target)
        self.velocity = float(self.velocity)

    @classmethod
    def at(cls, value: float) -> DampedSpring:
        value = float(value)
        return cls(value, value, 0.0)

    @property
    def settled(self) -> bool:
        return self.value == self.target and self.velocity == 0.0

    def reset(self, value: float | None = None) -> None:
        """Make the current value the target and clear velocity (freeze/stop/direct edit)."""
        if value is not None:
            self.value = float(value)
        self.target = self.value
        self.velocity = 0.0

    def set_target(self, target: float) -> None:
        self.target = float(target)

    def add_target(self, delta: float) -> None:
        self.target += float(delta)

    def step(self, dt: float, smooth_time: float = DEFAULT_SMOOTH_TIME) -> bool:
        """Integrate one frame; return whether ``value`` changed."""
        old = self.value
        self.value, self.velocity = critically_damped_step(
            self.value, self.target, self.velocity, dt, smooth_time
        )
        return self.value != old

    def snap_if_close(self, value_eps: float, velocity_eps: float) -> bool:
        """Snap to the exact target once both position and velocity are negligible."""
        if (abs(self.value - self.target) <= value_eps
                and abs(self.velocity) <= velocity_eps):
            changed = self.value != self.target or self.velocity != 0.0
            self.value = self.target
            self.velocity = 0.0
            return changed
        return False
