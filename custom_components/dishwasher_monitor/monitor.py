"""Runtime for one monitored dishwasher: feeds the detector, stores its state."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DOOR_ENTITY,
    CONF_POWER_ENTITY,
    DOMAIN,
    EVENT_DISHWASHER,
    OPT_DOOR_EMPTIES,
    STORAGE_VERSION,
    TICK_SECONDS,
)
from .detector import CycleDetector, CycleEvent
from .notifications import Notifier

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)

SAVE_DELAY = 5


def _as_float(state: str | None) -> float | None:
    if state in (None, STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
        return None
    try:
        return float(state)
    except (TypeError, ValueError):
        return None


class DishwasherMonitor:
    """Watches the power (and optional door) sensor of one dishwasher."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.detector = CycleDetector()
        self.notifier = Notifier(hass, entry, self)
        self._store: Store[dict] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._unsubs: list[CALLBACK_TYPE] = []
        self._listeners: list[Callable[[], None]] = []
        self._event_listeners: list[Callable[[CycleEvent], None]] = []
        self._last_minute: int | None = None

    # ----------------------------------------------------------- configuration

    @property
    def name(self) -> str:
        return self.entry.title

    @property
    def power_entity(self) -> str:
        return self.entry.data[CONF_POWER_ENTITY]

    @property
    def door_entity(self) -> str | None:
        if CONF_DOOR_ENTITY in self.entry.options:
            return self.entry.options[CONF_DOOR_ENTITY] or None
        return self.entry.data.get(CONF_DOOR_ENTITY) or None

    @property
    def door_marks_emptied(self) -> bool:
        return bool(self.entry.options.get(OPT_DOOR_EMPTIES, True))

    @property
    def device_id(self) -> str | None:
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
            if (DOMAIN, self.entry.entry_id) in device.identifiers:
                return device.id
        return None

    # --------------------------------------------------------------- lifecycle

    async def async_start(self) -> None:
        if data := await self._store.async_load():
            self.detector = CycleDetector.from_dict(data)

        now = dt_util.utcnow()
        if state := self.hass.states.get(self.power_entity):
            self._process(self.detector.feed(_as_float(state.state), now))

        self._unsubs.append(
            async_track_state_change_event(self.hass, [self.power_entity], self._on_power)
        )
        if self.door_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, [self.door_entity], self._on_door)
            )
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._on_tick, timedelta(seconds=TICK_SECONDS)
            )
        )
        self.notifier.async_start()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.notifier.async_stop()
        await self._store.async_save(self.detector.as_dict())

    # ----------------------------------------------------------------- inputs

    @callback
    def _on_power(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        value = _as_float(new.state if new else None)
        self._process(self.detector.feed(value, dt_util.utcnow()))

    @callback
    def _on_door(self, event: Event[EventStateChangedData]) -> None:
        if not self.door_marks_emptied:
            return
        new = event.data["new_state"]
        if new is None or new.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return
        self._process(self.detector.door_activity(new.state == STATE_ON, dt_util.utcnow()))

    @callback
    def _on_tick(self, now: datetime) -> None:
        events = self.detector.tick(dt_util.utcnow())
        if events:
            self._process(events)
            return
        # Refresh the countdown once a minute while running.
        if self.detector.running:
            minute = int(dt_util.utcnow().timestamp() // 60)
            if minute != self._last_minute:
                self._last_minute = minute
                self._notify_listeners()

    # ---------------------------------------------------------------- actions

    @callback
    def mark_emptied(self) -> bool:
        """Mark the clean dishes as put away. Returns False if not clean."""
        events = self.detector.mark_emptied(dt_util.utcnow())
        self._process(events)
        return bool(events)

    # ---------------------------------------------------------------- plumbing

    @callback
    def _process(self, events: list[CycleEvent]) -> None:
        if not events:
            return
        self._store.async_delay_save(self.detector.as_dict, SAVE_DELAY)
        device_id = self.device_id
        for event in events:
            _LOGGER.debug("%s: %s (%s)", self.name, event.kind, event.phase)
            if event.kind == "phase":
                self.notifier.handle(event)
                continue
            self.hass.bus.async_fire(
                EVENT_DISHWASHER,
                {
                    "device_id": device_id,
                    "entry_id": self.entry.entry_id,
                    "type": event.kind,
                },
            )
            for listener in list(self._event_listeners):
                listener(event)
            self.notifier.handle(event)
        self._notify_listeners()

    @callback
    def _notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_add_event_listener(
        self, listener: Callable[[CycleEvent], None]
    ) -> CALLBACK_TYPE:
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)
