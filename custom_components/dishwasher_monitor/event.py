"""Cycle event entity: started, finished, emptied."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DishwasherConfigEntry
from .const import EVENT_TYPES
from .detector import CycleEvent
from .entity import DishwasherEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DishwasherConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CycleEventEntity(entry.runtime_data)])


class CycleEventEntity(DishwasherEntity, EventEntity):
    _attr_translation_key = "cycle"
    _attr_event_types = EVENT_TYPES

    def __init__(self, monitor) -> None:
        super().__init__(monitor, "cycle")

    async def async_added_to_hass(self) -> None:
        # Only cycle events change this entity, not every countdown refresh.
        self.async_on_remove(self.monitor.async_add_event_listener(self._on_event))

    @callback
    def _on_event(self, event: CycleEvent) -> None:
        self._trigger_event(event.kind)
        self.async_write_ha_state()
