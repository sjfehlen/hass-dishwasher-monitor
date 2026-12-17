"""Constants for the Dishwasher Monitor integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "dishwasher_monitor"

CONF_POWER_ENTITY: Final = "power_entity"
CONF_DOOR_ENTITY: Final = "door_entity"

OPT_NOTIFY_TARGETS: Final = "notify_targets"
OPT_NOTIFY_FINISHED: Final = "notify_finished"
OPT_LIVE_PROGRESS: Final = "live_progress"
OPT_REMINDER_MINUTES: Final = "reminder_minutes"
OPT_DOOR_EMPTIES: Final = "door_marks_emptied"

DEFAULT_NAME: Final = "Dishwasher"
DEFAULT_REMINDER_MINUTES: Final = 60
# How often the live progress notification is refreshed between phase changes.
LIVE_REFRESH_MINUTES: Final = 10

SERVICE_MARK_EMPTIED: Final = "mark_emptied"
SERVICE_SNOOZE_REMINDER: Final = "snooze_reminder"
ATTR_MINUTES: Final = "minutes"

# Fired on the bus for every cycle event; device triggers listen to it.
EVENT_DISHWASHER: Final = f"{DOMAIN}_event"
EVENT_STARTED: Final = "started"
EVENT_FINISHED: Final = "finished"
EVENT_EMPTIED: Final = "emptied"
EVENT_TYPES: Final = [EVENT_STARTED, EVENT_FINISHED, EVENT_EMPTIED]

# Mobile app notification buttons.
NOTIFICATION_ACTION_EVENT: Final = "mobile_app_notification_action"
ACTION_PREFIX: Final = "DWM"
ACTION_EMPTIED: Final = "EMPTIED"
ACTION_SNOOZE: Final = "SNOOZE"

FRONTEND_URL: Final = f"/{DOMAIN}_static"
MORE_INFO_ELEMENT: Final = "dishwasher-monitor-view"
FRONTEND_SCRIPT: Final = "dishwasher-monitor-more-info.js"

# How often the cycle is re-evaluated without a new power reading (the plug
# only reports on change, so "quiet for 5 minutes" needs a clock).
TICK_SECONDS: Final = 15

STORAGE_VERSION: Final = 1
