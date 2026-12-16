"""Device action: Mark emptied."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components.device_automation import InvalidDeviceAutomationConfig
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_TYPE
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType, TemplateVarsType

from .const import DOMAIN, SERVICE_MARK_EMPTIED

ACTION_TYPES = {SERVICE_MARK_EMPTIED}

ACTION_SCHEMA = cv.DEVICE_ACTION_BASE_SCHEMA.extend(
    {vol.Required(CONF_TYPE): vol.In(ACTION_TYPES)}
)


def _entry_id(hass: HomeAssistant, device_id: str) -> str | None:
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    for domain, identifier in device.identifiers:
        if domain == DOMAIN:
            return identifier
    return None


async def async_get_actions(hass: HomeAssistant, device_id: str) -> list[dict[str, str]]:
    if _entry_id(hass, device_id) is None:
        return []
    return [
        {CONF_DEVICE_ID: device_id, CONF_DOMAIN: DOMAIN, CONF_TYPE: action}
        for action in ACTION_TYPES
    ]


async def async_call_action_from_config(
    hass: HomeAssistant,
    config: ConfigType,
    variables: TemplateVarsType,
    context: Context | None,
) -> None:
    entry_id = _entry_id(hass, config[CONF_DEVICE_ID])
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry is None or not hasattr(entry, "runtime_data"):
        raise InvalidDeviceAutomationConfig("Dishwasher is not loaded")
    entry.runtime_data.mark_emptied()
