"""Cycle detection from a dishwasher's power draw.

Pure Python (no Home Assistant imports) so it can be tested on its own.

The thresholds come from the power signature of the default program:
standby 0.5-1.3 W, fill valve ~8 W, drain pump ~23 W, wash pump 32-37 W,
wash heater ~760 W, drying heater ~540 W pulsed 2 min on / 1 min off.
The longest quiet gap inside a cycle is about a minute, so five quiet
minutes means the program has ended.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any


class Phase(StrEnum):
    """Where the dishwasher is in its program."""

    IDLE = "idle"
    PREWASH = "prewash"
    MAIN_WASH = "main_wash"
    RINSE = "rinse"
    FINAL_RINSE = "final_rinse"
    DRYING = "drying"
    CLEAN = "clean"


RUNNING_PHASES: tuple[Phase, ...] = (
    Phase.PREWASH,
    Phase.MAIN_WASH,
    Phase.RINSE,
    Phase.FINAL_RINSE,
    Phase.DRYING,
)

# Minutes left until the machine stops, at the moment each phase begins.
# Fitted to recorded cycles of ~170-180 minutes; refined by every full cycle.
DEFAULT_PROFILE: dict[Phase, float] = {
    Phase.PREWASH: 175.0,
    Phase.MAIN_WASH: 142.0,
    Phase.RINSE: 103.0,
    Phase.FINAL_RINSE: 80.0,
    Phase.DRYING: 45.0,
}

LEARN_RATE = 0.3
# A cycle teaches the profile only if it looks like a normal full program.
LEARN_MIN_MINUTES = 60.0


@dataclass(frozen=True)
class Thresholds:
    """Power levels (W) and durations that separate the phases."""

    running_above: float = 5.0
    heater_above: float = 600.0
    drain_low: float = 15.0
    drain_high: float = 28.0
    drying_low: float = 450.0
    drying_high: float = 620.0
    drying_for: timedelta = timedelta(minutes=1)
    quiet_below: float = 5.0
    quiet_for: timedelta = timedelta(minutes=5)
    # Door activity while clean: a second burst (or still active) this soon
    # after the first means someone is unloading, not just peeking.
    unload_min: timedelta = timedelta(seconds=30)
    unload_max: timedelta = timedelta(minutes=3, seconds=30)


@dataclass(frozen=True)
class CycleEvent:
    """Something that happened: a phase change, or started/finished/emptied."""

    kind: str  # "phase", "started", "finished", "emptied"
    phase: Phase
    at: datetime


@dataclass(frozen=True)
class CycleSummary:
    """The most recent finished cycle."""

    started: datetime
    finished: datetime
    energy_kwh: float

    @property
    def minutes(self) -> float:
        return (self.finished - self.started).total_seconds() / 60


@dataclass
class CycleDetector:
    """State machine that turns power readings into dishwasher phases."""

    thresholds: Thresholds = field(default_factory=Thresholds)
    phase: Phase = Phase.IDLE
    cycle_started: datetime | None = None
    phase_started: dict[Phase, datetime] = field(default_factory=dict)
    finished_at: datetime | None = None
    energy_wh: float = 0.0
    profile: dict[Phase, float] = field(default_factory=lambda: dict(DEFAULT_PROFILE))
    last_cycle: CycleSummary | None = None
    cycles_completed: int = 0

    # Runtime only (not stored).
    _power: float | None = field(default=None, repr=False)
    _power_at: datetime | None = field(default=None, repr=False)
    _quiet_since: datetime | None = field(default=None, repr=False)
    _drying_since: datetime | None = field(default=None, repr=False)
    _door_on: bool = field(default=False, repr=False)
    _door_first: datetime | None = field(default=None, repr=False)

    # ------------------------------------------------------------------ input

    def feed(self, power: float | None, now: datetime) -> list[CycleEvent]:
        """Process a new power reading."""
        if power is None:
            return []
        # Settle what the previous reading implied up to now first, e.g. a
        # drying pulse that lasted two minutes before this reading ended it.
        events = self.tick(now)
        self._accumulate(now)
        self._power, self._power_at = power, now
        t = self.thresholds

        if power < t.quiet_below:
            if self._quiet_since is None:
                self._quiet_since = now
        else:
            self._quiet_since = None

        if t.drying_low < power < t.drying_high:
            if self._drying_since is None:
                self._drying_since = now
        else:
            self._drying_since = None

        if self.phase in (Phase.IDLE, Phase.CLEAN) and power > t.running_above:
            events += self._start(now)
        if power > t.heater_above and self.phase is Phase.PREWASH:
            events += self._enter(Phase.MAIN_WASH, now)
        elif t.drain_low < power < t.drain_high and self.phase is Phase.MAIN_WASH:
            events += self._enter(Phase.RINSE, now)
        elif power > t.heater_above and self.phase is Phase.RINSE:
            events += self._enter(Phase.FINAL_RINSE, now)

        events += self.tick(now)
        return events

    def tick(self, now: datetime) -> list[CycleEvent]:
        """Re-evaluate time-based rules without a new reading."""
        t = self.thresholds
        events: list[CycleEvent] = []
        if (
            self._drying_since is not None
            and self.phase in RUNNING_PHASES
            and self.phase is not Phase.DRYING
            and now - self._drying_since >= t.drying_for
        ):
            events += self._enter(Phase.DRYING, now)
        if (
            self._quiet_since is not None
            and self.phase in RUNNING_PHASES
            and now - self._quiet_since >= t.quiet_for
        ):
            events += self._finish(self._quiet_since, now)
        if (
            self.phase is Phase.CLEAN
            and self._door_on
            and self._door_first is not None
            and now - self._door_first >= t.unload_min
        ):
            events += self.mark_emptied(now)
        return events

    def door_activity(self, active: bool, now: datetime) -> list[CycleEvent]:
        """Process the door/vibration sensor turning on or off."""
        was_on, self._door_on = self._door_on, active
        if self.phase is not Phase.CLEAN or not active or was_on:
            return self.tick(now)
        t = self.thresholds
        first = self._door_first
        if first is not None and t.unload_min <= now - first <= t.unload_max:
            return self.mark_emptied(now)
        if first is None or now - first > t.unload_max:
            self._door_first = now
        return []

    def mark_emptied(self, now: datetime) -> list[CycleEvent]:
        """The clean dishes have been put away."""
        if self.phase is not Phase.CLEAN:
            return []
        self.phase = Phase.IDLE
        self._door_first = None
        return [CycleEvent("emptied", Phase.IDLE, now)]

    # ---------------------------------------------------------------- outputs

    @property
    def running(self) -> bool:
        return self.phase in RUNNING_PHASES

    @property
    def power(self) -> float | None:
        return self._power

    def minutes_remaining(self, now: datetime) -> float | None:
        """Estimated minutes until the program ends (None when not running)."""
        if not self.running:
            return None
        started = self.phase_started.get(self.phase, now)
        in_phase = (now - started).total_seconds() / 60
        return max(self.profile[self.phase] - in_phase, 1.0)

    def finishes_at(self, now: datetime) -> datetime | None:
        left = self.minutes_remaining(now)
        return None if left is None else now + timedelta(minutes=left)

    def progress(self, now: datetime) -> float | None:
        """Percentage of the program done (None when not running)."""
        left = self.minutes_remaining(now)
        if left is None or self.cycle_started is None:
            return None
        done = (now - self.cycle_started).total_seconds() / 60
        return round(min(done / (done + left) * 100, 99.0), 1)

    def cycle_energy_kwh(self, now: datetime) -> float | None:
        if not self.running:
            return None
        return round((self.energy_wh + self._pending_wh(now)) / 1000, 3)

    # -------------------------------------------------------------- internals

    def _start(self, now: datetime) -> list[CycleEvent]:
        self.cycle_started = now
        self.finished_at = None
        self.phase_started = {}
        self.energy_wh = 0.0
        self._door_first = None
        events = [CycleEvent("started", Phase.PREWASH, now)]
        return events + self._enter(Phase.PREWASH, now)

    def _enter(self, phase: Phase, now: datetime) -> list[CycleEvent]:
        self.phase = phase
        self.phase_started[phase] = now
        return [CycleEvent("phase", phase, now)]

    def _finish(self, stopped: datetime, now: datetime) -> list[CycleEvent]:
        self._accumulate(now)
        started = self.cycle_started or stopped
        self.last_cycle = CycleSummary(
            started=started,
            finished=stopped,
            energy_kwh=round(self.energy_wh / 1000, 3),
        )
        self.cycles_completed += 1
        self._learn(stopped)
        self.phase = Phase.CLEAN
        self.finished_at = stopped
        self._door_first = None
        return [CycleEvent("finished", Phase.CLEAN, stopped)]

    def _learn(self, stopped: datetime) -> None:
        if self.last_cycle is None or self.last_cycle.minutes < LEARN_MIN_MINUTES:
            return
        if Phase.DRYING not in self.phase_started:
            return
        for phase, began in self.phase_started.items():
            actual = (stopped - began).total_seconds() / 60
            old = self.profile.get(phase, actual)
            self.profile[phase] = round(old + LEARN_RATE * (actual - old), 1)

    def _pending_wh(self, now: datetime) -> float:
        if self._power is None or self._power_at is None:
            return 0.0
        hours = max((now - self._power_at).total_seconds(), 0) / 3600
        return self._power * hours

    def _accumulate(self, now: datetime) -> None:
        """Add energy since the last reading (the plug holds its last value)."""
        if self.running:
            self.energy_wh += self._pending_wh(now)
        if self._power_at is not None:
            self._power_at = max(self._power_at, now)

    # ---------------------------------------------------------------- storage

    def as_dict(self) -> dict[str, Any]:
        iso = lambda d: d.isoformat() if d else None  # noqa: E731
        return {
            "phase": self.phase.value,
            "cycle_started": iso(self.cycle_started),
            "phase_started": {p.value: d.isoformat() for p, d in self.phase_started.items()},
            "finished_at": iso(self.finished_at),
            "energy_wh": round(self.energy_wh, 2),
            "profile": {p.value: v for p, v in self.profile.items()},
            "cycles_completed": self.cycles_completed,
            "last_cycle": None
            if self.last_cycle is None
            else {
                "started": self.last_cycle.started.isoformat(),
                "finished": self.last_cycle.finished.isoformat(),
                "energy_kwh": self.last_cycle.energy_kwh,
            },
        }

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], thresholds: Thresholds | None = None
    ) -> CycleDetector:
        dt = lambda s: datetime.fromisoformat(s) if s else None  # noqa: E731
        det = cls(thresholds=thresholds or Thresholds())
        try:
            det.phase = Phase(data.get("phase", Phase.IDLE))
        except ValueError:
            det.phase = Phase.IDLE
        det.cycle_started = dt(data.get("cycle_started"))
        det.phase_started = {
            Phase(p): datetime.fromisoformat(d)
            for p, d in (data.get("phase_started") or {}).items()
            if p in Phase._value2member_map_
        }
        det.finished_at = dt(data.get("finished_at"))
        det.energy_wh = float(data.get("energy_wh") or 0.0)
        for p, v in (data.get("profile") or {}).items():
            if p in Phase._value2member_map_:
                det.profile[Phase(p)] = float(v)
        det.cycles_completed = int(data.get("cycles_completed") or 0)
        if last := data.get("last_cycle"):
            det.last_cycle = CycleSummary(
                started=datetime.fromisoformat(last["started"]),
                finished=datetime.fromisoformat(last["finished"]),
                energy_kwh=float(last["energy_kwh"]),
            )
        return det
