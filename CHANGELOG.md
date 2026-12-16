# Changelog

## 0.1.2

- The dishwasher view now appears in the more-info dialog through Home
  Assistant's `custom_ui_more_info` hook, and hides the sensor's state row,
  history graph and logbook. The previous patch of the dialog's internals, and
  its pop-up fallback, are gone.
- Device linked to the plug with `via_device_id`, and the device lookup no longer
  uses the deprecated `async_get_device` (both stop working in HA 2027.8).
- Requires Home Assistant 2026.8 or newer.

## 0.1.0

- First release: phase detection from a power sensor, countdown, finish time,
  progress, cycle energy, a thermostat-style more-info view, notifications with
  Mark emptied / Remind me later buttons, unload reminders, door-sensor unloading,
  device triggers and the Mark emptied action.
