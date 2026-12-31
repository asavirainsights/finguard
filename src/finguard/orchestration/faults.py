"""Fault injection used by the reliability tests and experiment E4."""
from __future__ import annotations

import os

POINTS = ("bronze.before_write", "bronze.after_write", "silver.before_write", "silver.after_write",
          "gold.mid_transaction", "gold.after_commit", "score.before_write", "marts.before_write")


class TransientError(RuntimeError):
    """Temporary failure: the retry policy should absorb it."""


class SimulatedCrash(BaseException):
    """Ends the run immediately and is never retried, like a killed process."""


class FaultInjector:
    def __init__(self, point: str | None = None, kind: str = "transient", times: int = 1, skip: int = 0):
        self.point, self.kind, self.left, self.skip, self.fired = point, kind, times, skip, 0

    def hit(self, point: str) -> None:
        if point != self.point or self.left <= 0:
            return
        if self.skip > 0:
            self.skip -= 1
            return
        self.left -= 1
        self.fired += 1
        if self.kind == "transient":
            raise TransientError(f"injected at {point}")
        if self.kind == "crash":
            raise SimulatedCrash(point)
        os._exit(137)   # kind == "kill": no cleanup handlers run at all
