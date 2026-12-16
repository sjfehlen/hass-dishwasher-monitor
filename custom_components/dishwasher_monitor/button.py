"""Mark emptied button."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DishwasherConfigEntry
from .entity import DishwasherEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DishwasherConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([MarkEmptiedButton(entry.runtime_data)])


class MarkEmptiedButton(DishwasherEntity, ButtonEntity):
    _attr_translation_key = "mark_emptied"

    def __init__(self, monitor) -> None:
        super().__init__(monitor, "mark_emptied")

    async def async_press(self) -> None:
        self.monitor.mark_emptied()
