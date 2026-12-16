"""Sensors: the phase (main entity), countdown, finish time, progress, energy."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import DishwasherConfigEntry
from .const import MORE_INFO_ELEMENT
from .detector import RUNNING_PHASES, Phase
from .entity import DishwasherEntity
from .monitor import DishwasherMonitor


@dataclass(frozen=True, kw_only=True)
class DishwasherSensorDescription(SensorEntityDescription):
    value_fn: Callable[[DishwasherMonitor, datetime], Any]


def _minutes_left(monitor: DishwasherMonitor, now: datetime) -> int:
    left = monitor.detector.minutes_remaining(now)
    return 0 if left is None else math.ceil(left)


def _progress(monitor: DishwasherMonitor, now: datetime) -> int:
    det = monitor.detector
    if det.phase is Phase.CLEAN:
        return 100
    value = det.progress(now)
    return 0 if value is None else int(value)


SENSORS: tuple[DishwasherSensorDescription, ...] = (
    DishwasherSensorDescription(
        key="time_remaining",
        translation_key="time_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=_minutes_left,
    ),
    DishwasherSensorDescription(
        key="finish_time",
        translation_key="finish_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda m, now: m.detector.finishes_at(now),
    ),
    DishwasherSensorDescription(
        key="progress",
        translation_key="progress",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=_progress,
    ),
    DishwasherSensorDescription(
        key="last_cycle_energy",
        translation_key="last_cycle_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda m, now: m.detector.last_cycle.energy_kwh
        if m.detector.last_cycle
        else None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DishwasherConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    monitor = entry.runtime_data
    async_add_entities(
        [PhaseSensor(monitor), *(DishwasherSensor(monitor, d) for d in SENSORS)]
    )


class PhaseSensor(DishwasherEntity, SensorEntity):
    """The dishwasher itself: its phase, with everything the panel needs."""

    _attr_name = None  # main entity of the device: named after the dishwasher
    _attr_translation_key = "phase"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [phase.value for phase in Phase]
    _unrecorded_attributes = frozenset(
        {"time_remaining", "progress", "cycle_energy", "phases", "profile", "custom_ui_more_info"}
    )

    def __init__(self, monitor: DishwasherMonitor) -> None:
        super().__init__(monitor, "phase")

    @property
    def native_value(self) -> str:
        return self.monitor.detector.phase.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        det = self.monitor.detector
        now = dt_util.utcnow()
        iso = lambda d: d.isoformat() if d else None  # noqa: E731
        last = det.last_cycle
        started = det.phase_started.get(det.phase) if det.running else None
        left = det.minutes_remaining(now)
        return {
            "phases": [p.value for p in RUNNING_PHASES],
            "cycle_started": iso(det.cycle_started) if det.running else None,
            "phase_started": iso(started),
            "finishes_at": iso(det.finishes_at(now)),
            "time_remaining": None if left is None else math.ceil(left),
            "progress": _progress(self.monitor, now),
            "cycle_energy": det.cycle_energy_kwh(now),
            "finished_at": iso(det.finished_at) if det.phase is Phase.CLEAN else None,
            "last_cycle_started": iso(last.started) if last else None,
            "last_cycle_minutes": round(last.minutes) if last else None,
            "last_cycle_energy": last.energy_kwh if last else None,
            "cycles_completed": det.cycles_completed,
            "power_entity": self.monitor.power_entity,
            "door_entity": self.monitor.door_entity,
            "reminders": bool(self.monitor.notifier.targets),
            # Makes the more-info dialog show the dishwasher view (frontend/).
            "custom_ui_more_info": MORE_INFO_ELEMENT,
        }


class DishwasherSensor(DishwasherEntity, SensorEntity):
    entity_description: DishwasherSensorDescription

    def __init__(
        self, monitor: DishwasherMonitor, description: DishwasherSensorDescription
    ) -> None:
        super().__init__(monitor, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.monitor, dt_util.utcnow())
