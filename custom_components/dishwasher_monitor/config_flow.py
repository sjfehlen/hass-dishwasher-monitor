"""Config and options flows for Dishwasher Monitor."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN, SensorDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_DOOR_ENTITY,
    CONF_POWER_ENTITY,
    DEFAULT_NAME,
    DEFAULT_REMINDER_MINUTES,
    DOMAIN,
    OPT_DOOR_EMPTIES,
    OPT_LIVE_PROGRESS,
    OPT_NOTIFY_FINISHED,
    OPT_NOTIFY_TARGETS,
    OPT_REMINDER_MINUTES,
)
from .notifications import available_notify_targets

POWER_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(
        domain=SENSOR_DOMAIN, device_class=SensorDeviceClass.POWER
    )
)
DOOR_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(domain=BINARY_SENSOR_DOMAIN)
)


class DishwasherMonitorConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick the power sensor (and optionally a door sensor)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_POWER_ENTITY])
            self._abort_if_unique_id_configured()
            data = {CONF_POWER_ENTITY: user_input[CONF_POWER_ENTITY]}
            if door := user_input.get(CONF_DOOR_ENTITY):
                data[CONF_DOOR_ENTITY] = door
            return self.async_create_entry(title=user_input[CONF_NAME], data=data)

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Required(CONF_POWER_ENTITY): POWER_SELECTOR,
                vol.Optional(CONF_DOOR_ENTITY): DOOR_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> DishwasherOptionsFlow:
        return DishwasherOptionsFlow()


class DishwasherOptionsFlow(OptionsFlowWithReload):
    """Notifications and the door sensor."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            user_input.setdefault(CONF_DOOR_ENTITY, "")
            user_input[OPT_REMINDER_MINUTES] = int(user_input.get(OPT_REMINDER_MINUTES, 0))
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        door = options.get(CONF_DOOR_ENTITY, self.config_entry.data.get(CONF_DOOR_ENTITY))
        targets = available_notify_targets(self.hass)
        chosen = options.get(OPT_NOTIFY_TARGETS, [])
        schema = vol.Schema(
            {
                vol.Optional(OPT_NOTIFY_TARGETS, default=chosen): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=targets + [t for t in chosen if t not in targets],
                        multiple=True,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(
                    OPT_LIVE_PROGRESS, default=options.get(OPT_LIVE_PROGRESS, True)
                ): selector.BooleanSelector(),
                vol.Optional(
                    OPT_NOTIFY_FINISHED, default=options.get(OPT_NOTIFY_FINISHED, True)
                ): selector.BooleanSelector(),
                vol.Optional(
                    OPT_REMINDER_MINUTES,
                    default=options.get(OPT_REMINDER_MINUTES, DEFAULT_REMINDER_MINUTES),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=720,
                        step=15,
                        unit_of_measurement="min",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_DOOR_ENTITY,
                    description={"suggested_value": door} if door else None,
                ): DOOR_SELECTOR,
                vol.Optional(
                    OPT_DOOR_EMPTIES, default=options.get(OPT_DOOR_EMPTIES, True)
                ): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
