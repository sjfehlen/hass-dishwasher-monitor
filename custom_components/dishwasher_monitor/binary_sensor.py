"""Binary sensors: running, and clean dishes waiting to be put away."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DishwasherConfigEntry
from .detector import Phase
from .entity import DishwasherEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DishwasherConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    monitor = entry.runtime_data
    async_add_entities([RunningSensor(monitor), NeedsEmptyingSensor(monitor)])


class RunningSensor(DishwasherEntity, BinarySensorEntity):
    _attr_translation_key = "running"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, monitor) -> None:
        super().__init__(monitor, "running")

    @property
    def is_on(self) -> bool:
        return self.monitor.detector.running


class NeedsEmptyingSensor(DishwasherEntity, BinarySensorEntity):
    _attr_translation_key = "needs_emptying"

    def __init__(self, monitor) -> None:
        super().__init__(monitor, "needs_emptying")

    @property
    def is_on(self) -> bool:
        return self.monitor.detector.phase is Phase.CLEAN
