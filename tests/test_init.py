"""Integration tests: config flow, entities, a full cycle, notifications."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant import config_entries
from homeassistant.components.device_automation import DeviceAutomationType
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.dishwasher_monitor.const import (
    CONF_DOOR_ENTITY,
    CONF_POWER_ENTITY,
    DOMAIN,
    EVENT_DISHWASHER,
    OPT_LIVE_PROGRESS,
    OPT_NOTIFY_TARGETS,
    OPT_REMINDER_MINUTES,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

POWER = "sensor.plug_power"
DOOR = "binary_sensor.door_vibration"
MAIN = "sensor.dishwasher"


async def setup(hass: HomeAssistant, options: dict | None = None) -> MockConfigEntry:
    hass.states.async_set(POWER, "0.7", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set(DOOR, "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dishwasher",
        data={CONF_POWER_ENTITY: POWER, CONF_DOOR_ENTITY: DOOR},
        options=options or {},
        unique_id=POWER,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def power(hass, freezer, watts: float, minutes: float = 0) -> None:
    if minutes:
        freezer.tick(timedelta(minutes=minutes))
        async_fire_time_changed(hass)
    hass.states.async_set(POWER, str(watts), {"unit_of_measurement": "W"})
    await hass.async_block_till_done()


async def run_cycle(hass, freezer) -> None:
    await power(hass, freezer, 35)
    await power(hass, freezer, 770, 35)
    await power(hass, freezer, 35, 27)
    await power(hass, freezer, 23, 12)
    await power(hass, freezer, 35, 1)
    await power(hass, freezer, 765, 20)
    await power(hass, freezer, 35, 33)
    for _ in range(12):
        await power(hass, freezer, 545, 1)
        await power(hass, freezer, 1.0, 2)
        await power(hass, freezer, 0.9, 0)
    for _ in range(25):  # five quiet minutes, ticked every 15 s
        freezer.tick(timedelta(seconds=15))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def test_config_flow(hass: HomeAssistant) -> None:
    hass.states.async_set(POWER, "0.7", {"unit_of_measurement": "W", "device_class": "power"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Kitchen dishwasher", CONF_POWER_ENTITY: POWER}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen dishwasher"
    assert result["data"] == {CONF_POWER_ENTITY: POWER}

    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    again = await hass.config_entries.flow.async_configure(
        again["flow_id"], {"name": "x", CONF_POWER_ENTITY: POWER}
    )
    assert again["type"] is FlowResultType.ABORT


async def test_options_flow(hass: HomeAssistant) -> None:
    async_mock_service(hass, "notify", "mobile_app_phone")
    entry = await setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {OPT_NOTIFY_TARGETS: ["mobile_app_phone"], OPT_REMINDER_MINUTES: 30.0},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[OPT_NOTIFY_TARGETS] == ["mobile_app_phone"]
    assert entry.options[OPT_REMINDER_MINUTES] == 30


async def test_one_device_with_all_entities(hass: HomeAssistant) -> None:
    entry = await setup(hass)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert {e.device_id for e in entities} == {devices[0].id}
    ids = {e.entity_id for e in entities}
    assert {
        MAIN,
        "sensor.dishwasher_time_remaining",
        "sensor.dishwasher_finish_time",
        "sensor.dishwasher_progress",
        "sensor.dishwasher_last_cycle_energy",
        "binary_sensor.dishwasher_running",
        "binary_sensor.dishwasher_needs_emptying",
        "button.dishwasher_mark_emptied",
        "event.dishwasher_cycle",
    } <= ids
    assert hass.states.get(MAIN).state == "idle"


async def test_full_cycle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await setup(hass)
    events = async_capture_events(hass, EVENT_DISHWASHER)

    await power(hass, freezer, 35)
    assert hass.states.get(MAIN).state == "prewash"
    assert hass.states.get("binary_sensor.dishwasher_running").state == "on"
    assert int(hass.states.get("sensor.dishwasher_time_remaining").state) == 175

    await power(hass, freezer, 770, 35)
    assert hass.states.get(MAIN).state == "main_wash"
    attrs = hass.states.get(MAIN).attributes
    assert attrs["time_remaining"] == 142
    assert attrs["finishes_at"] is not None

    freezer.tick(timedelta(minutes=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert int(hass.states.get("sensor.dishwasher_time_remaining").state) == 132

    await power(hass, freezer, 35, 17)
    await power(hass, freezer, 23, 12)
    assert hass.states.get(MAIN).state == "rinse"
    await power(hass, freezer, 765, 21)
    assert hass.states.get(MAIN).state == "final_rinse"
    await power(hass, freezer, 35, 33)
    await power(hass, freezer, 545, 1)
    await power(hass, freezer, 1.0, 2)
    assert hass.states.get(MAIN).state == "drying"

    for _ in range(25):
        freezer.tick(timedelta(seconds=15))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    state = hass.states.get(MAIN)
    assert state.state == "clean"
    assert state.attributes["last_cycle_minutes"] > 100
    assert state.attributes["custom_ui_more_info"] == "dishwasher-monitor-view"
    assert state.attributes["last_cycle_energy"] > 0
    assert hass.states.get("binary_sensor.dishwasher_needs_emptying").state == "on"
    assert hass.states.get("sensor.dishwasher_progress").state == "100"
    assert [e.data["type"] for e in events] == ["started", "finished"]
    assert hass.states.get("event.dishwasher_cycle").attributes["event_type"] == "finished"


async def test_mark_emptied_action_and_button(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass)
    await run_cycle(hass, freezer)
    assert hass.states.get(MAIN).state == "clean"
    await hass.services.async_call(
        DOMAIN, "mark_emptied", {"entity_id": MAIN}, blocking=True
    )
    assert hass.states.get(MAIN).state == "idle"

    await run_cycle(hass, freezer)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.dishwasher_mark_emptied"}, blocking=True
    )
    assert hass.states.get(MAIN).state == "idle"
    assert hass.states.get("event.dishwasher_cycle").attributes["event_type"] == "emptied"


async def test_door_activity_marks_emptied(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass)
    await run_cycle(hass, freezer)
    hass.states.async_set(DOOR, "on")
    await hass.async_block_till_done()
    assert hass.states.get(MAIN).state == "clean"
    for _ in range(3):
        freezer.tick(timedelta(seconds=15))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(MAIN).state == "idle"


async def test_notifications_and_phone_buttons(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    entry = await setup(
        hass,
        {
            OPT_NOTIFY_TARGETS: ["mobile_app_phone"],
            OPT_REMINDER_MINUTES: 60,
            OPT_LIVE_PROGRESS: False,
        },
    )
    await run_cycle(hass, freezer)
    assert len(calls) == 1
    assert calls[0].data["message"].startswith("The dishes are clean.")
    actions = [a["action"] for a in calls[0].data["data"]["actions"]]
    assert actions == [f"DWM_EMPTIED_{entry.entry_id}", f"DWM_SNOOZE_{entry.entry_id}"]

    # reminder an hour later
    freezer.tick(timedelta(minutes=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(calls) == 2
    assert "still waiting" in calls[1].data["message"]

    # "Remind me later" pushes the next reminder back
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": f"DWM_SNOOZE_{entry.entry_id}"}
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(calls) == 2

    # "Mark emptied" from the phone empties it and clears the notification
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": f"DWM_EMPTIED_{entry.entry_id}"}
    )
    await hass.async_block_till_done()
    assert hass.states.get(MAIN).state == "idle"
    assert calls[-1].data["message"] == "clear_notification"

    freezer.tick(timedelta(hours=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert calls[-1].data["message"] == "clear_notification"


async def test_live_progress_notification(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    other = async_mock_service(hass, "notify", "family_tv")
    entry = await setup(
        hass, {OPT_NOTIFY_TARGETS: ["mobile_app_phone", "notify.family_tv"]}
    )
    live_tag = f"dishwasher_monitor_live_{entry.entry_id}"

    def live() -> list:
        return [c.data for c in calls if c.data["data"]["tag"] == live_tag]

    await power(hass, freezer, 35)
    assert len(live()) == 1
    start = live()[0]
    assert start["title"] == "Dishwasher"
    assert start["message"].startswith("Pre-wash · ready at ")
    data = start["data"]
    assert data["live_update"] is True
    assert data["progress"] == 0
    assert data["progress_max"] == 100
    assert data["chronometer"] is True
    assert data["when"] == int((dt_util.utcnow() + timedelta(minutes=175)).timestamp())
    assert data["critical_text"] == "Pre-wash"
    assert "silent" not in data

    # each phase change updates it quietly
    await power(hass, freezer, 770, 35)
    update = live()[-1]
    assert update["message"].startswith("Main wash")
    assert update["data"]["silent"] is True
    assert 0 < update["data"]["progress"] < 100

    # and it is refreshed between phases
    count = len(live())
    freezer.tick(timedelta(minutes=10))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(live()) == count + 1
    assert live()[-1]["data"]["progress"] > update["data"]["progress"]

    # finishing ends it, then the normal "clean" notification follows
    await run_cycle(hass, freezer)  # finishes the running cycle
    clears = [c for c in live() if c["message"] == "clear_notification"]
    assert clears
    assert live()[-1]["message"] == "clear_notification"
    assert calls[-1].data["message"].startswith("The dishes are clean.")
    # only phones get live notifications
    assert all(c.data["data"]["tag"] != live_tag for c in other)

    # no more refreshes once it is clean
    count = len(calls)
    freezer.tick(timedelta(minutes=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert all(c.data["data"]["tag"] != live_tag for c in calls[count:])


async def test_live_progress_android_layout(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    MockConfigEntry(
        domain="mobile_app",
        data={"device_name": "Pixel 9", "os_name": "Android", "webhook_id": "abc"},
    ).add_to_hass(hass)
    android = async_mock_service(hass, "notify", "mobile_app_pixel_9")
    iphone = async_mock_service(hass, "notify", "mobile_app_phone")
    await setup(hass, {OPT_NOTIFY_TARGETS: ["mobile_app_pixel_9", "mobile_app_phone"]})
    await power(hass, freezer, 35)

    data = android[-1].data["data"]
    assert data["live_update"] is True
    assert "chronometer" not in data
    finish = dt_util.as_local(dt_util.utcnow() + timedelta(minutes=175))
    assert data["critical_text"] == finish.strftime("%-I:%M")
    assert data["icon_url"] == "/dishwasher_monitor_static/notification-icon.png"
    assert data["visibility"] == "public"
    assert data["persistent"] is True
    assert iphone[-1].data["data"]["chronometer"] is True
    assert "icon_url" not in iphone[-1].data["data"]


async def test_live_progress_restored_after_reload(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    entry = await setup(hass, {OPT_NOTIFY_TARGETS: ["mobile_app_phone"]})
    await power(hass, freezer, 35)
    await power(hass, freezer, 770, 35)
    count = len(calls)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls) == count + 1
    assert calls[-1].data["message"].startswith("Main wash")
    assert calls[-1].data["data"]["silent"] is True


async def test_no_notifications_without_targets(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    await setup(hass)
    await run_cycle(hass, freezer)
    assert calls == []


async def test_state_survives_reload(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await setup(hass)
    await power(hass, freezer, 35)
    await power(hass, freezer, 770, 35)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(MAIN).state == "main_wash"


async def test_device_action_and_triggers(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    from homeassistant.components.device_automation import async_get_device_automations

    assert await async_setup_component(hass, "device_automation", {})
    entry = await setup(hass)
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0]

    found = await async_get_device_automations(
        hass, DeviceAutomationType.TRIGGER, [device.id]
    )
    ours = {t["type"] for t in found[device.id] if t["domain"] == DOMAIN}
    assert ours == {"started", "finished", "emptied"}

    found = await async_get_device_automations(
        hass, DeviceAutomationType.ACTION, [device.id]
    )
    assert {a["type"] for a in found[device.id] if a["domain"] == DOMAIN} == {"mark_emptied"}

    calls = async_mock_service(hass, "test", "automation")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "triggers": {
                        "platform": "device",
                        "domain": DOMAIN,
                        "device_id": device.id,
                        "type": "finished",
                    },
                    "actions": [
                        {"action": "test.automation"},
                        {"domain": DOMAIN, "device_id": device.id, "type": "mark_emptied"},
                    ],
                }
            ]
        },
    )
    await run_cycle(hass, freezer)
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert hass.states.get(MAIN).state == "idle"
