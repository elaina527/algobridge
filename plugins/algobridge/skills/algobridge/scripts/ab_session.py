"""Kernel-held writer guard and pre-launch accounting for source experiments."""
import time

from ab_lock import exclusive
from tune import Budget


def writer(root):
    if (root / ".evolve.lock").exists():
        raise ValueError("legacy writer marker present, review before continuing")
    return exclusive(root / ".evolve.guard")


class SessionBudget(Budget):
    def __init__(self, limits, files, state, save):
        super().__init__(limits, files)
        self.state, self.save = state, save
        self.launches = state["launches"]
        self.previous = state["elapsed_s"]
        self.deadline -= self.previous

    def checkpoint(self, reserve=0):
        self.state.update(launches=self.launches,
                          elapsed_s=self.previous + (time.monotonic() - self.started) + reserve)
        self.save()

    def start(self, timeout):
        timeout = super().start(timeout)
        # On hard interruption, conservatively charge the unfinished command's
        # entire timeout. A normal exit replaces this reservation with actual use.
        self.checkpoint(timeout)
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("time_budget")
        return min(timeout, remaining)
