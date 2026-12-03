"""Entities of a Bluetooth vent."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.fan import (
    ATTR_PERCENTAGE,
    ATTR_PRESET_MODE,
    SERVICE_SET_PERCENTAGE,
    SERVICE_SET_PRESET_MODE,
)
from homeassistant.components.number import ATTR_VALUE, SERVICE_SET_VALUE
from homeassistant.components.select import ATTR_OPTION, SERVICE_SELECT_OPTION
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EntityCategory,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
    mock_restore_cache_with_extra_data,
)

from custom_components.ac_infinity_airtap_ble.const import DOMAIN
from custom_components.ac_infinity_airtap_ble.coordinator import ACInfinityDataUpdateCoordinator
from custom_components.ac_infinity_airtap_ble.device import WORK_TYPE_AUTO

from . import ADDRESS, ble_entry_data, manufacturer_data, service_info
from .conftest import FakeBluetooth

FAN = "fan.airtap"

# Every unique ID 2.3.2 created. They must never change, or users' entities are renamed.
UNIQUE_IDS = {
    f"{ADDRESS}_{key}": entity_id
    for key, entity_id in {
        "fan": FAN,
        "temperature": "sensor.airtap_temperature",
        "current_speed": "sensor.airtap_current_speed",
        "refresh_settings": "button.airtap_refresh_settings",
        "off_speed": "number.airtap_off_speed",
        "temperature_calibration": "number.airtap_temperature_calibration",
        "auto_transition": "number.airtap_auto_transition",
        "auto_high_temperature": "number.airtap_auto_high_temperature",
        "auto_low_temperature": "number.airtap_auto_low_temperature",
        "display_brightness": "select.airtap_display_brightness",
        "temperature_unit": "select.airtap_temperature_unit",
        "display": "switch.airtap_display",
        "auto_high_trigger": "switch.airtap_auto_high_trigger",
        "auto_low_trigger": "switch.airtap_auto_low_trigger",
    }.items()
}


# The entities enabled by default.
ENTITY_IDS = [
    entity_id
    for entity_id in UNIQUE_IDS.values()
    if entity_id != "number.airtap_temperature_calibration"
]


def _writes(send: AsyncMock) -> list[list[int]]:
    return [list(c.args[0][10:-2]) for c in send.call_args_list if c.args[0][9] == 3]


async def _call(hass: HomeAssistant, domain: str, service: str, entity_id: str, **data: object) -> None:
    await hass.services.async_call(
        domain, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


async def test_entities_keep_their_ids(
    hass: HomeAssistant, setup_ble: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    entries = er.async_entries_for_config_entry(entity_registry, setup_ble.entry_id)
    assert {e.unique_id: e.entity_id for e in entries} == UNIQUE_IDS
    names = {e.entity_id: e.original_name for e in entries}
    assert names[FAN] is None
    assert names["number.airtap_off_speed"] == "Off Speed"
    assert names["switch.airtap_auto_high_trigger"] == "Auto High Trigger"
    calibration = entity_registry.async_get("number.airtap_temperature_calibration")
    assert calibration.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert calibration.entity_category is EntityCategory.CONFIG
    refresh = entity_registry.async_get("button.airtap_refresh_settings")
    assert refresh.entity_category is EntityCategory.DIAGNOSTIC
    # Switches get no category, so actions aimed at an area or device still reach them.
    for switch in ("display", "auto_high_trigger", "auto_low_trigger"):
        assert entity_registry.async_get(f"switch.airtap_{switch}").entity_category is None


async def test_sensors(hass: HomeAssistant, setup_ble: MockConfigEntry) -> None:
    assert hass.states.get("sensor.airtap_temperature").state == "21.5"
    assert hass.states.get("sensor.airtap_current_speed").state == STATE_UNKNOWN


async def test_controller_sensors(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, mock_connection: dict[str, AsyncMock]
) -> None:
    """Older AC Infinity controllers also report humidity, and VPD from version 3."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ADDRESS, data=ble_entry_data(7, 3))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.airtap_humidity") is not None
    vpd = hass.states.get("sensor.airtap_vpd")
    assert vpd.name == "AirTap VPD"
    assert vpd.attributes["device_class"] == "pressure"


async def test_vpd_keeps_its_entity_id(
    hass: HomeAssistant,
    fake_bluetooth: FakeBluetooth,
    mock_connection: dict[str, AsyncMock],
    entity_registry: er.EntityRegistry,
) -> None:
    """2.3.2 named VPD after the atmospheric pressure class. Its entity ID stays."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=ADDRESS, data=ble_entry_data(7, 3))
    entry.add_to_hass(hass)
    entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{ADDRESS}_vpd",
        config_entry=entry,
        suggested_object_id="airtap_atmospheric_pressure",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entity_registry.async_get_entity_id("sensor", DOMAIN, f"{ADDRESS}_vpd") == (
        "sensor.airtap_atmospheric_pressure"
    )
    assert hass.states.get("sensor.airtap_atmospheric_pressure").name == "AirTap VPD"


async def test_fan(
    hass: HomeAssistant, setup_ble: MockConfigEntry, mock_connection: dict[str, AsyncMock]
) -> None:
    send = mock_connection["send"]
    await _call(hass, "fan", SERVICE_TURN_ON, FAN)
    assert hass.states.get(FAN).state == "on"
    assert hass.states.get(FAN).attributes[ATTR_PERCENTAGE] == 100

    await _call(hass, "fan", SERVICE_TURN_ON, FAN, percentage=30)
    assert _writes(send)[-1] == [0x10, 1, 2, 0x12, 1, 3]
    assert hass.states.get(FAN).attributes[ATTR_PERCENTAGE] == 30

    await _call(hass, "fan", SERVICE_SET_PERCENTAGE, FAN, percentage=55)
    assert _writes(send)[-1] == [0x10, 1, 2, 0x12, 1, 6]

    await _call(hass, "fan", SERVICE_SET_PRESET_MODE, FAN, preset_mode="Auto")
    assert _writes(send)[-1] == [0x10, 1, 3]
    assert hass.states.get(FAN).attributes[ATTR_PRESET_MODE] == "Auto"

    await _call(hass, "fan", SERVICE_SET_PERCENTAGE, FAN, percentage=0)
    await _call(hass, "fan", SERVICE_TURN_OFF, FAN)
    assert _writes(send)[-1] == [0x10, 1, 1]
    assert hass.states.get(FAN).state == "off"


async def test_command_failure_raises(
    hass: HomeAssistant, setup_ble: MockConfigEntry, mock_connection: dict[str, AsyncMock]
) -> None:
    mock_connection["connect"].side_effect = TimeoutError
    with pytest.raises(HomeAssistantError, match="failed to send BLE command"):
        await _call(hass, "fan", SERVICE_TURN_ON, FAN)


async def test_settings(
    hass: HomeAssistant, setup_ble: MockConfigEntry, mock_connection: dict[str, AsyncMock]
) -> None:
    send = mock_connection["send"]
    await _call(hass, "number", SERVICE_SET_VALUE, "number.airtap_off_speed", **{ATTR_VALUE: 2})
    assert _writes(send)[-1] == [0x11, 1, 2]
    assert hass.states.get("number.airtap_off_speed").state == "2"

    transition = "number.airtap_auto_transition"
    assert hass.states.get(transition).attributes["unit_of_measurement"] == "°F"
    await _call(hass, "select", SERVICE_SELECT_OPTION, "select.airtap_temperature_unit", **{ATTR_OPTION: "°C"})
    assert _writes(send)[-1] == [0x20, 1, 1]
    await hass.async_block_till_done()
    state = hass.states.get(transition)
    assert state.attributes["unit_of_measurement"] == "°C"
    assert state.attributes["max"] == 10
    await _call(hass, "number", SERVICE_SET_VALUE, transition, **{ATTR_VALUE: 3})
    assert _writes(send)[-1] == [0x22, 3, 5, 3, 0]
    assert hass.states.get(transition).state == "3"
    await _call(hass, "select", SERVICE_SELECT_OPTION, "select.airtap_temperature_unit", **{ATTR_OPTION: "°F"})
    assert hass.states.get(transition).state == "5"

    await _call(hass, "select", SERVICE_SELECT_OPTION, "select.airtap_display_brightness", **{ATTR_OPTION: "3"})
    assert _writes(send)[-1] == [0x21, 2, 0x03, 1]
    assert hass.states.get("select.airtap_display_brightness").state == "3"
    assert hass.states.get("switch.airtap_display").state == "on"
    await _call(hass, "switch", SERVICE_TURN_OFF, "switch.airtap_display")
    assert _writes(send)[-1] == [0x21, 2, 0x03, 0]
    assert hass.states.get("switch.airtap_display").state == "off"
    await _call(hass, "switch", SERVICE_TURN_ON, "switch.airtap_display")
    assert hass.states.get("switch.airtap_display").state == "on"

    for entity_id in ("switch.airtap_auto_high_trigger", "switch.airtap_auto_low_trigger"):
        await _call(hass, "switch", SERVICE_TURN_ON, entity_id)
        assert hass.states.get(entity_id).state == "on"
        await _call(hass, "switch", SERVICE_TURN_OFF, entity_id)
        assert hass.states.get(entity_id).state == "off"
    await _call(hass, "number", SERVICE_SET_VALUE, "number.airtap_auto_high_temperature", **{ATTR_VALUE: 90})
    assert hass.states.get("number.airtap_auto_high_temperature").state == "90"


async def test_refresh_button(
    hass: HomeAssistant, setup_ble: MockConfigEntry, mock_connection: dict[str, AsyncMock]
) -> None:
    reply = b"\xa5" + bytes(9) + bytes([0x10, 1, WORK_TYPE_AUTO]) + b"\x00\x00"
    mock_connection["send"].side_effect = [reply, None]
    await _call(hass, "button", "press", "button.airtap_refresh_settings")
    await hass.async_block_till_done()
    # The read back reaches every entity through the coordinator.
    assert hass.states.get(FAN).attributes[ATTR_PRESET_MODE] == "Auto"


async def test_restore_after_restart(
    hass: HomeAssistant,
    ble_entry: MockConfigEntry,
    fake_bluetooth: FakeBluetooth,
    mock_connection: dict[str, AsyncMock],
) -> None:
    """Nothing reads the vent at startup, so the last values come back from the restore cache."""
    mock_restore_cache_with_extra_data(
        hass,
        [
            (State(FAN, "on", {ATTR_PERCENTAGE: 40, ATTR_PRESET_MODE: None}), {}),
            (State("select.airtap_display_brightness", "2"), {}),
            (State("select.airtap_temperature_unit", "°C"), {}),
            (State("switch.airtap_display", "off"), {}),
            (State("switch.airtap_auto_high_trigger", "on"), {}),
            (State("switch.airtap_auto_low_trigger", "off"), {}),
            (
                State("number.airtap_off_speed", "3"),
                {"native_value": 3, "native_unit_of_measurement": None, "native_min_value": 0,
                 "native_max_value": 10, "native_step": 1},
            ),
            (
                State("number.airtap_auto_high_temperature", "30"),
                {"native_value": 30, "native_unit_of_measurement": "°C", "native_min_value": 0,
                 "native_max_value": 90, "native_step": 1},
            ),
            (
                State("number.airtap_auto_low_temperature", "60"),
                {"native_value": 60, "native_unit_of_measurement": "°F", "native_min_value": 32,
                 "native_max_value": 194, "native_step": 1},
            ),
        ],
    )
    ble_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(ble_entry.entry_id)
    await hass.async_block_till_done()

    state = ble_entry.runtime_data.device.state
    assert hass.states.get(FAN).attributes[ATTR_PERCENTAGE] == 40
    assert state.display_brightness == 0x02
    assert state.unit_celsius is True
    assert state.display_on is False
    assert (state.auto_high_on, state.auto_low_on) == (True, False)
    assert state.level_off == 3
    assert (state.auto_high_f, state.auto_high_c) == (86, 30)
    assert (state.auto_low_f, state.auto_low_c) == (60, 16)
    # Shown in the restored unit once anything updates the entities.
    ble_entry.runtime_data.coordinator.async_update_listeners()
    assert hass.states.get("number.airtap_auto_low_temperature").state == "16"


async def test_restore_auto_preset(
    hass: HomeAssistant, ble_entry: MockConfigEntry, mock_connection: dict[str, AsyncMock]
) -> None:
    mock_restore_cache(hass, [State(FAN, "on", {ATTR_PERCENTAGE: None, ATTR_PRESET_MODE: "Auto"})])
    ble_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(ble_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(FAN).attributes[ATTR_PRESET_MODE] == "Auto"


async def test_availability_follows_bluetooth(
    hass: HomeAssistant,
    setup_ble: MockConfigEntry,
    fake_bluetooth: FakeBluetooth,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    info = service_info(data=manufacturer_data())
    fake_bluetooth.lose(info)
    await hass.async_block_till_done()
    # Controls too: with nothing hearing the vent, a command has no way to reach it.
    for entity_id in ENTITY_IDS:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id
    assert caplog.text.count("is unavailable") == 1
    fake_bluetooth.lose(info)  # logged once only
    assert caplog.text.count("is unavailable") == 1

    fake_bluetooth.advertise(info)
    await hass.async_block_till_done()
    for entity_id in ENTITY_IDS:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE, entity_id
    assert caplog.text.count("reachable over Bluetooth again") == 1


async def test_advertisements(hass: HomeAssistant, setup_ble: MockConfigEntry, fake_bluetooth: FakeBluetooth) -> None:
    """Repeats and a proxy's first copy can be stale, so only fresh data counts."""
    coordinator: ACInfinityDataUpdateCoordinator = setup_ble.runtime_data.coordinator
    device = setup_ble.runtime_data.device
    await _call(hass, "fan", SERVICE_TURN_ON, FAN, percentage=20)

    fake_bluetooth.advertise(service_info(data=manufacturer_data(fan=7, tmp=2200), source="proxy2"))
    assert device.temperature == 21.5  # a proxy's first copy isn't trusted
    fake_bluetooth.advertise(service_info(data=manufacturer_data(fan=7, tmp=2200), source="proxy2"))
    assert device.temperature == 21.5  # nor a repeat
    fake_bluetooth.advertise(service_info(data=manufacturer_data(fan=8, tmp=2300), source="proxy2"))
    await hass.async_block_till_done()
    assert device.temperature == 23.0
    assert hass.states.get(FAN).attributes[ATTR_PERCENTAGE] == 80

    fake_bluetooth.advertise(service_info())  # no manufacturer data
    assert await coordinator.async_wait_ready()
