"""Phone notifications: live progress, cycle finished, reminders to unload."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util, slugify

from .const import (
    ACTION_EMPTIED,
    ACTION_PREFIX,
    ACTION_SNOOZE,
    DEFAULT_REMINDER_MINUTES,
    FRONTEND_URL,
    LIVE_REFRESH_MINUTES,
    NOTIFICATION_ACTION_EVENT,
    OPT_LIVE_PROGRESS,
    OPT_NOTIFY_FINISHED,
    OPT_NOTIFY_TARGETS,
    OPT_REMINDER_MINUTES,
)
from .detector import CycleEvent, Phase

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .monitor import DishwasherMonitor

_LOGGER = logging.getLogger(__name__)

PHASE_LABELS: dict[Phase, str] = {
    Phase.PREWASH: "Pre-wash",
    Phase.MAIN_WASH: "Main wash",
    Phase.RINSE: "Rinse",
    Phase.FINAL_RINSE: "Final rinse",
    Phase.DRYING: "Drying",
}
LIVE_COLOR = "#1E9E8F"
LIVE_ICON_URL = f"{FRONTEND_URL}/notification-icon.png"


def available_notify_targets(hass: HomeAssistant) -> list[str]:
    """Notify services to offer, phones (mobile_app_*) first."""
    services = hass.services.async_services_for_domain("notify")
    return sorted(
        (name for name in services if name not in ("notify", "send_message", "persistent_notification")),
        key=lambda name: (not name.startswith("mobile_app_"), name),
    )


def format_minutes(minutes: float) -> str:
    total = round(minutes)
    hours, mins = divmod(total, 60)
    if hours and mins:
        return f"{hours} h {mins} min"
    if hours:
        return f"{hours} h"
    return f"{mins} min"


class Notifier:
    """Sends notifications for one dishwasher."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, monitor: DishwasherMonitor) -> None:
        self.hass = hass
        self.entry = entry
        self.monitor = monitor
        self._unsub_action: CALLBACK_TYPE | None = None
        self._unsub_reminder: CALLBACK_TYPE | None = None
        self._shown = False  # a notification may be on the phones
        self._unsub_live: CALLBACK_TYPE | None = None  # live notification refresh

    # ------------------------------------------------------------------ options

    @property
    def targets(self) -> list[str]:
        return [t.removeprefix("notify.") for t in self.entry.options.get(OPT_NOTIFY_TARGETS, [])]

    @property
    def notify_finished(self) -> bool:
        return bool(self.entry.options.get(OPT_NOTIFY_FINISHED, True))

    @property
    def live_progress(self) -> bool:
        return bool(self.entry.options.get(OPT_LIVE_PROGRESS, True))

    @property
    def phones(self) -> list[str]:
        return [t for t in self.targets if t.startswith("mobile_app_")]

    @property
    def reminder_minutes(self) -> int:
        return int(self.entry.options.get(OPT_REMINDER_MINUTES, DEFAULT_REMINDER_MINUTES))

    @property
    def tag(self) -> str:
        return f"dishwasher_monitor_{self.entry.entry_id}"

    @property
    def live_tag(self) -> str:
        return f"dishwasher_monitor_live_{self.entry.entry_id}"

    def _action(self, kind: str) -> str:
        return f"{ACTION_PREFIX}_{kind}_{self.entry.entry_id}"

    # --------------------------------------------------------------- lifecycle

    @callback
    def async_start(self) -> None:
        self._unsub_action = self.hass.bus.async_listen(
            NOTIFICATION_ACTION_EVENT, self._handle_action
        )
        # After a restart, keep reminding about dishes that are still clean.
        if self.monitor.detector.phase is Phase.CLEAN:
            self._shown = bool(self.targets)
            self._schedule_reminder(self.reminder_minutes)
        # After a restart mid-cycle, bring the live notification back up to date.
        elif self.monitor.detector.running:
            self._update_live(first=False)

    @callback
    def async_stop(self) -> None:
        if self._unsub_action:
            self._unsub_action()
            self._unsub_action = None
        self._cancel_reminder()
        self._stop_live_refresh()

    # ------------------------------------------------------------------ events

    @callback
    def handle(self, event: CycleEvent) -> None:
        if event.kind == "phase":
            if event.phase in PHASE_LABELS:
                self._update_live(first=event.phase is Phase.PREWASH)
            return
        if event.kind == "finished":
            self._end_live()
            if self.notify_finished:
                self.hass.async_create_task(self._send_finished())
            self._schedule_reminder(self.reminder_minutes)
        elif event.kind in ("emptied", "started"):
            self._cancel_reminder()
            if self._shown:
                self._shown = False
                self.hass.async_create_task(self._clear())

    @callback
    def snooze(self, minutes: int | None = None) -> bool:
        """Push the next reminder back. Returns False when nothing is waiting."""
        if self.monitor.detector.phase is not Phase.CLEAN:
            return False
        self._schedule_reminder(minutes or self.reminder_minutes or DEFAULT_REMINDER_MINUTES, force=True)
        return True

    async def _handle_action(self, event: Event) -> None:
        action: str = event.data.get("action", "")
        if action == self._action(ACTION_EMPTIED):
            self.monitor.mark_emptied()
        elif action == self._action(ACTION_SNOOZE):
            self.snooze()

    # -------------------------------------------------------- live progress

    @callback
    def _update_live(self, *, first: bool) -> None:
        """Start or refresh the lock-screen progress notification."""
        if not self.live_progress or not self.phones:
            return
        if self._unsub_live is None:
            self._unsub_live = async_track_time_interval(
                self.hass, self._refresh_live, timedelta(minutes=LIVE_REFRESH_MINUTES)
            )
        for target in self.phones:
            payload = self.live_payload(first=first, android=self._is_android(target))
            self.hass.async_create_task(self._call(target, payload))

    def _is_android(self, target: str) -> bool:
        """Whether a mobile_app notify target is an Android phone."""
        for entry in self.hass.config_entries.async_entries("mobile_app"):
            name = entry.data.get("device_name")
            if name and slugify(f"mobile_app_{name}") == target:
                return "android" in str(entry.data.get("os_name", "")).lower()
        return False

    @callback
    def _refresh_live(self, _now: datetime) -> None:
        if not self.monitor.detector.running:
            self._stop_live_refresh()
            return
        self._update_live(first=False)

    @callback
    def _end_live(self) -> None:
        if self._unsub_live is None:
            return
        self._stop_live_refresh()
        self.hass.async_create_task(
            self._call_all(
                {"message": "clear_notification", "data": {"tag": self.live_tag}},
                phones_only=True,
            )
        )

    @callback
    def _stop_live_refresh(self) -> None:
        if self._unsub_live:
            self._unsub_live()
            self._unsub_live = None

    def live_payload(self, *, first: bool, android: bool = False) -> dict[str, Any]:
        """The live notification.

        iPhone (Live Activity): a countdown and a bar that fills.
        Android (Live Update): the finish time in the status-bar chip and the
        dishwasher icon. Android's own countdown sits squashed against the
        title, so it is left out there.
        """
        det = self.monitor.detector
        now = dt_util.utcnow()
        label = PHASE_LABELS.get(det.phase, "Running")
        finish = dt_util.as_local(det.finishes_at(now) or now)
        clock = finish.strftime("%-I:%M")
        ampm = finish.strftime("%p")
        data: dict[str, Any] = {
            "tag": self.live_tag,
            "live_update": True,
            "progress": int(det.progress(now) or 0),
            "progress_max": 100,
            "notification_icon": "mdi:dishwasher",
        }
        if android:
            data |= {
                "critical_text": clock,
                "icon_url": LIVE_ICON_URL,
                "color": LIVE_COLOR,
                "visibility": "public",
                "alert_once": True,
                "sticky": True,
                "persistent": True,
            }
        else:
            data |= {
                "chronometer": True,
                "when": int(finish.timestamp()),
                "critical_text": label,
                "notification_icon_color": LIVE_COLOR,
                "progress_bar_color": LIVE_COLOR,
                "progress_bar_direction": "increasing",
            }
            if not first:
                data["silent"] = True
        return {
            "title": self.monitor.name,
            "message": f"{label} · ready at {clock} {ampm}",
            "data": data,
        }

    # --------------------------------------------------------------- reminders

    @callback
    def _schedule_reminder(self, minutes: int, *, force: bool = False) -> None:
        self._cancel_reminder()
        if minutes <= 0 or not self.targets:
            return
        if not force and self.reminder_minutes <= 0:
            return
        when = dt_util.utcnow() + timedelta(minutes=minutes)
        self._unsub_reminder = async_track_point_in_utc_time(self.hass, self._remind, when)

    @callback
    def _cancel_reminder(self) -> None:
        if self._unsub_reminder:
            self._unsub_reminder()
            self._unsub_reminder = None

    async def _remind(self, _now: datetime) -> None:
        self._unsub_reminder = None
        if self.monitor.detector.phase is not Phase.CLEAN:
            return
        finished = self.monitor.detector.finished_at
        since = ""
        if finished:
            waited = (dt_util.utcnow() - finished).total_seconds() / 60
            since = f" (clean for {format_minutes(waited)})"
        await self._send(f"The clean dishes are still waiting to be put away{since}.")
        if self.reminder_minutes > 0:
            self._schedule_reminder(self.reminder_minutes)

    # ----------------------------------------------------------------- sending

    async def _send_finished(self) -> None:
        last = self.monitor.detector.last_cycle
        detail = ""
        if last is not None:
            detail = f" Took {format_minutes(last.minutes)}"
            if last.energy_kwh:
                detail += f", {last.energy_kwh:.2f} kWh"
            detail += "."
        await self._send(f"The dishes are clean.{detail}")

    async def _send(self, message: str) -> None:
        payload: dict[str, Any] = {
            "title": self.monitor.name,
            "message": message,
            "data": {
                "tag": self.tag,
                "group": "dishwasher_monitor",
                "notification_icon": "mdi:dishwasher",
                "actions": [
                    {"action": self._action(ACTION_EMPTIED), "title": "Mark emptied"},
                    {"action": self._action(ACTION_SNOOZE), "title": "Remind me later"},
                ],
            },
        }
        self._shown = True
        await self._call_all(payload)

    async def _clear(self) -> None:
        payload = {"message": "clear_notification", "data": {"tag": self.tag}}
        await self._call_all(payload, phones_only=True)

    async def _call_all(self, payload: dict[str, Any], *, phones_only: bool = False) -> None:
        for target in self.phones if phones_only else self.targets:
            await self._call(target, payload)

    async def _call(self, target: str, payload: dict[str, Any]) -> None:
        if not self.hass.services.has_service("notify", target):
            _LOGGER.warning("Notify service notify.%s does not exist", target)
            return
        try:
            await self.hass.services.async_call("notify", target, payload, blocking=False)
        except Exception:  # noqa: BLE001 - one bad target must not stop the rest
            _LOGGER.exception("Could not notify notify.%s", target)
