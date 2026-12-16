"""Tests for the power-signature cycle detector (no Home Assistant needed)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.dishwasher_monitor.detector import (
    DEFAULT_PROFILE,
    CycleDetector,
    Phase,
)

T0 = datetime(2026, 12, 14, 16, 15, tzinfo=timezone.utc)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def run_cycle(det: CycleDetector, *, end: float = 170.0) -> list:
    """Feed the power signature recorded on 2026-12-14 (start -> stop)."""
    events = []
    feed = lambda m, w: events.extend(det.feed(w, at(m)))  # noqa: E731
    feed(0, 8)  # fill valve
    feed(2, 35)  # wash pump
    feed(10, 0.9)  # short pause inside the cycle
    feed(11, 36)
    feed(35, 770)  # main wash heater
    feed(62, 35)
    feed(66, 780)  # short second heater burst, still main wash
    feed(71, 35)
    feed(74, 23)  # drain pump: main wash is over
    feed(75, 35)
    feed(95, 765)  # final (hot) rinse heater
    feed(128, 35)
    # drying heater: 2 min on / 1 min off
    m = 130.0
    while m < end - 1:
        feed(m, 545)
        feed(m + 2, 1.0)
        m += 3
    feed(end, 0.8)
    events.extend(det.tick(at(end + 5.1)))
    return events


def kinds(events) -> list[str]:
    return [e.kind for e in events]


def test_full_cycle_walks_every_phase() -> None:
    det = CycleDetector()
    seen = []
    det_feed = det.feed

    def spy(power, now):
        out = det_feed(power, now)
        seen.append(det.phase)
        return out

    det.feed = spy  # type: ignore[method-assign]
    events = run_cycle(det)
    order = list(dict.fromkeys(seen))
    assert order == [
        Phase.PREWASH,
        Phase.MAIN_WASH,
        Phase.RINSE,
        Phase.FINAL_RINSE,
        Phase.DRYING,
    ]
    assert det.phase is Phase.CLEAN
    assert kinds(events).count("started") == 1
    assert kinds(events).count("finished") == 1


def test_finish_needs_five_quiet_minutes() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    det.feed(0.8, at(10))
    assert det.tick(at(14.9)) == []
    assert det.phase is Phase.PREWASH
    assert kinds(det.tick(at(15.0))) == ["finished"]
    assert det.phase is Phase.CLEAN


def test_short_pause_does_not_finish() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    det.feed(0.9, at(10))
    det.tick(at(11))
    det.feed(36, at(11.02))
    assert det.tick(at(20)) == []
    assert det.phase is Phase.PREWASH


def test_finished_time_is_when_power_dropped() -> None:
    det = CycleDetector()
    run_cycle(det, end=170)
    assert det.last_cycle is not None
    # the last drying pulse switched off at minute 168
    assert det.last_cycle.finished == at(168)
    assert det.last_cycle.minutes == pytest.approx(168, abs=0.1)


def test_energy_is_integrated() -> None:
    det = CycleDetector()
    det.feed(1000, at(0))
    det.feed(1000, at(30))
    det.feed(0.5, at(60))
    det.tick(at(66))
    # 1000 W for 60 minutes
    assert det.last_cycle.energy_kwh == pytest.approx(1.0, abs=0.01)


def test_mark_emptied_only_when_clean() -> None:
    det = CycleDetector()
    assert det.mark_emptied(at(0)) == []
    run_cycle(det)
    assert kinds(det.mark_emptied(at(200))) == ["emptied"]
    assert det.phase is Phase.IDLE


def test_new_cycle_while_clean_starts_over() -> None:
    det = CycleDetector()
    run_cycle(det)
    events = det.feed(8, at(300))
    assert kinds(events) == ["started", "phase"]
    assert det.phase is Phase.PREWASH
    assert det.cycle_started == at(300)


def test_drying_needs_a_sustained_minute() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    det.feed(545, at(10))
    det.feed(35, at(10.5))
    assert det.phase is Phase.PREWASH
    det.feed(545, at(11))
    det.tick(at(12.1))
    assert det.phase is Phase.DRYING


def test_time_remaining_follows_phase_profile() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    assert det.minutes_remaining(at(0)) == pytest.approx(DEFAULT_PROFILE[Phase.PREWASH])
    assert det.minutes_remaining(at(20)) == pytest.approx(
        DEFAULT_PROFILE[Phase.PREWASH] - 20
    )
    det.feed(770, at(35))
    assert det.minutes_remaining(at(35)) == pytest.approx(
        DEFAULT_PROFILE[Phase.MAIN_WASH]
    )


def test_time_remaining_never_hits_zero_while_running() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    assert det.minutes_remaining(at(600)) == 1
    assert det.progress(at(600)) < 100


def test_idle_has_no_time_remaining() -> None:
    det = CycleDetector()
    assert det.minutes_remaining(at(0)) is None
    assert det.progress(at(0)) is None


def test_profile_learns_from_a_full_cycle() -> None:
    det = CycleDetector()
    before = det.profile[Phase.PREWASH]
    run_cycle(det, end=190)  # 20 minutes longer than the defaults expect
    assert det.profile[Phase.PREWASH] > before
    assert det.profile[Phase.PREWASH] < 190


def test_short_odd_run_does_not_teach_the_profile() -> None:
    det = CycleDetector()
    profile = dict(det.profile)
    det.feed(783, at(0))
    det.feed(545, at(1))
    det.tick(at(2.1))
    det.feed(0.9, at(22))
    det.tick(at(27.1))
    assert det.phase is Phase.CLEAN
    assert det.profile == profile


def test_door_burst_then_more_activity_marks_emptied() -> None:
    det = CycleDetector()
    run_cycle(det)
    assert det.door_activity(True, at(200)) == []
    det.door_activity(False, at(200.2))
    assert kinds(det.door_activity(True, at(201))) == ["emptied"]


def test_single_door_peek_is_ignored() -> None:
    det = CycleDetector()
    run_cycle(det)
    det.door_activity(True, at(200))
    det.door_activity(False, at(200.1))
    assert det.tick(at(205)) == []
    # a second burst long after the window starts a new window instead
    assert det.door_activity(True, at(210)) == []
    assert det.phase is Phase.CLEAN


def test_door_held_active_marks_emptied() -> None:
    det = CycleDetector()
    run_cycle(det)
    det.door_activity(True, at(200))
    assert kinds(det.tick(at(200.6))) == ["emptied"]


def test_door_ignored_while_running() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    det.door_activity(True, at(1))
    assert det.tick(at(2)) == []
    assert det.phase is Phase.PREWASH


def test_round_trip_through_storage() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    det.feed(770, at(35))
    data = det.as_dict()
    again = CycleDetector.from_dict(data)
    assert again.phase is Phase.MAIN_WASH
    assert again.cycle_started == at(0)
    assert again.minutes_remaining(at(40)) == det.minutes_remaining(at(40))
    run_cycle(again)
    restored = CycleDetector.from_dict(again.as_dict())
    assert restored.last_cycle == again.last_cycle
    assert restored.cycles_completed == 1


def test_unavailable_power_is_ignored() -> None:
    det = CycleDetector()
    det.feed(35, at(0))
    assert det.feed(None, at(1)) == []
    assert det.phase is Phase.PREWASH
