"""Dishwasher Monitor: cycle phases, countdown and unload reminders from a power plug."""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_extract_config_entry_ids
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import (
    ATTR_MINUTES,
    DOMAIN,
    FRONTEND_SCRIPT,
    FRONTEND_URL,
    SERVICE_MARK_EMPTIED,
    SERVICE_SNOOZE_REMINDER,
)
from .monitor import DishwasherMonitor

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type DishwasherConfigEntry = ConfigEntry[DishwasherMonitor]

DATA_FRONTEND = f"{DOMAIN}_frontend"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions and the more-info view once."""
    _register_services(hass)
    await _register_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DishwasherConfigEntry) -> bool:
    monitor = DishwasherMonitor(hass, entry)
    await monitor.async_start()
    entry.runtime_data = monitor
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DishwasherConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unloaded


# ------------------------------------------------------------------- services


async def _monitors_for(hass: HomeAssistant, call: ServiceCall) -> list[DishwasherMonitor]:
    """The dishwashers an action targets (all of them when none is given)."""
    entries = [
        entry
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if hasattr(entry, "runtime_data")
    ]
    has_target = any(call.data.get(k) for k in ("entity_id", "device_id", "area_id"))
    if has_target:
        wanted = await async_extract_config_entry_ids(call)
        entries = [entry for entry in entries if entry.entry_id in wanted]
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_dishwasher"
        )
    return [entry.runtime_data for entry in entries]


@callback
def _register_services(hass: HomeAssistant) -> None:
    async def mark_emptied(call: ServiceCall) -> None:
        for monitor in await _monitors_for(hass, call):
            monitor.mark_emptied()

    async def snooze_reminder(call: ServiceCall) -> None:
        for monitor in await _monitors_for(hass, call):
            monitor.notifier.snooze(call.data.get(ATTR_MINUTES))

    target = cv.make_entity_service_schema({})
    hass.services.async_register(
        DOMAIN, SERVICE_MARK_EMPTIED, mark_emptied, schema=target
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SNOOZE_REMINDER,
        snooze_reminder,
        schema=cv.make_entity_service_schema(
            {vol.Optional(ATTR_MINUTES): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440))}
        ),
    )


# ------------------------------------------------------------------- frontend


async def _register_frontend(hass: HomeAssistant) -> None:
    """Serve the more-info view and load it on every dashboard."""
    if hass.data.get(DATA_FRONTEND) or not getattr(hass, "http", None):
        return
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig
    except ImportError:  # pragma: no cover - frontend not available
        return
    version = (await async_get_integration(hass, DOMAIN)).version or "0"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                FRONTEND_URL, str(Path(__file__).parent / "frontend"), cache_headers=False
            )
        ]
    )
    try:
        add_extra_js_url(hass, f"{FRONTEND_URL}/{FRONTEND_SCRIPT}?v={version}")
    except KeyError:
        _LOGGER.debug("Frontend not loaded; the dishwasher view is not registered")
        return
    hass.data[DATA_FRONTEND] = True
