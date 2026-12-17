# Dishwasher Monitor

A Home Assistant integration that turns a smart plug's power reading into a
dishwasher you can see and automate: which phase it is in, how long is left,
when it is done, and whether the clean dishes have been put away. It needs no
helpers or automations.

![icon](custom_components/dishwasher_monitor/brand/icon@2x.png)

## What you get

One **Dishwasher** device with:

| Entity | What it shows |
| --- | --- |
| `sensor.dishwasher` | Phase: Idle, Pre-wash, Main wash, Rinse, Final rinse, Drying, Clean. This is the main entity; open it for the dishwasher view. |
| `sensor.dishwasher_time_remaining` | Minutes left in the cycle |
| `sensor.dishwasher_finish_time` | When the cycle should end |
| `sensor.dishwasher_progress` | Percentage done |
| `sensor.dishwasher_last_cycle_energy` | kWh used by the last cycle |
| `binary_sensor.dishwasher_running` | A cycle is running |
| `binary_sensor.dishwasher_needs_emptying` | Clean dishes are waiting |
| `button.dishwasher_mark_emptied` | Mark the clean dishes put away |
| `event.dishwasher_cycle` | `started`, `finished`, `emptied` |

### The dishwasher view

Opening the dishwasher entity anywhere (a tile, the device page, search) shows
a thermostat-style view inside Home Assistant's normal more-info dialog:

- a progress ring with the time left and the expected finish time
- the phase steps, with the current one highlighted
- the live power draw, energy this cycle, and when it started
- **Mark emptied** and **Snooze** buttons when the dishes are clean

The view uses your theme's colours, fonts and corner radius. To change the
colour of one phase, set `dishwasher-<phase>-color` in your theme, for example
`dishwasher-rinse-color: "#26a69a"`.

The view loads automatically; you don't need to add a dashboard resource. It
uses Home Assistant's `custom_ui_more_info` hook, so HA itself renders it in the
dialog. The sensor's usual state row, history graph and logbook are hidden there,
as they are for thermostats and vacuums; history is still on the History page.

### Automations

- **Action:** `dishwasher_monitor.mark_emptied` (and `dishwasher_monitor.snooze_reminder`),
  or the device action *Mark Dishwasher emptied*.
- **Triggers:** the device triggers *started a cycle*, *finished (dishes clean)*
  and *was emptied*, or the `event.dishwasher_cycle` entity.

### Notifications

In the integration's options, pick the notify actions to use (phones first).
When the dishes are clean you get a notification with **Mark emptied** and
**Remind me later** buttons. While the dishes stay clean, it reminds you every
*N* minutes (set N to 0 to turn reminders off). The notification is cleared
from the phones once the dishwasher is emptied.

**Live progress** (on by default): while a cycle runs, phones get a
lock-screen notification with the phase, a progress bar and a countdown to the
estimated finish, like a flight or delivery tracker. It is updated quietly at
every phase change and every 10 minutes, and replaced by the "dishes are
clean" notification at the end. It uses the Companion app's `live_update`
notifications (Home Assistant 2026.7 or later):

- **Android 16+** shows it as a Live Update (pinned, with the finish time in
  the status-bar chip and the dishwasher icon). On
  Samsung, the chip may need *Live notifications for all apps* in developer
  options. Older Android versions show it as a persistent notification with a
  progress bar.
- **iPhone (iOS 17.2+)** shows it as a Live Activity on the lock screen and in
  the Dynamic Island. Live Activities are still a beta feature of the iOS app;
  turn them on in the app's settings.

### Door sensor (optional)

With a door or vibration sensor configured, activity lasting more than 30
seconds while the dishes are clean (a second burst within 3½ minutes, or
continuous activity) counts as unloading and marks the dishwasher emptied. A
quick peek does not.

## How the phases are detected

The detector was fitted to the power signature of a standard program:

| Power | Meaning |
| --- | --- |
| above 5 W | a cycle has started (Pre-wash) |
| above 600 W | wash heater: the first time is Main wash; after Rinse it is the Final rinse |
| 15 to 28 W | drain pump after the main wash: Rinse |
| 450 to 620 W for a minute | drying heater: Drying |
| below 5 W for 5 minutes | the program has ended: Clean |

The time remaining starts from a per-phase estimate (about 175 minutes for a
whole cycle). After every full cycle it is refined from what actually happened,
so the countdown adapts to your machine.

## Install

1. In HACS (the Marketplace), add this repository as a custom integration repository and install it.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Dishwasher Monitor**
   and pick the plug's power sensor (and, optionally, a door sensor).

## Development

```bash
pip install pytest-homeassistant-custom-component
python -m pytest
```

`tools/make_icon.py` redraws the brand icon.
