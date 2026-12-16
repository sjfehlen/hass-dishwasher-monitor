"""Base entity: every entity belongs to the one dishwasher device."""

from __future__ import annotations

from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .monitor import DishwasherMonitor


class DishwasherEntity(Entity):
    """Common device info and update wiring."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, monitor: DishwasherMonitor, key: str) -> None:
        self.monitor = monitor
        self._attr_unique_id = f"{monitor.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, monitor.entry.entry_id)},
            name=monitor.name,
            manufacturer="Dishwasher Monitor",
            model="Power-signature cycle tracker",
            via_device=_plug_identifier(monitor),
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.monitor.async_add_listener(self.async_write_ha_state))


def _plug_identifier(monitor: DishwasherMonitor) -> tuple[str, str] | None:
    """Link to the smart plug that measures the power, if it has a device."""
    entity = er.async_get(monitor.hass).async_get(monitor.power_entity)
    if entity is None or entity.device_id is None:
        return None
    device = dr.async_get(monitor.hass).async_get(entity.device_id)
    if device is None or not device.identifiers:
        return None
    return next(iter(device.identifiers))
