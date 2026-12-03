"""Entities of a Wi-Fi vent, run through the AC Infinity cloud."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.cover import CoverState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_CLOSE_COVER,
    SERVICE_OPEN_COVER,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ac_infinity_airtap_ble.cloud import CLOUD_HOST, ID_COOL_TRIGGER, ID_MODE
from custom_components.ac_infinity_airtap_ble.coordinator import AirtapCloudCoordinator

from . import CLOUD_ADDRESS, cloud_device, cloud_mode, cloud_settings
from .conftest import mock_cloud

FAN = "fan.office_vent"

UNIQUE_IDS = {
    f"{CLOUD_ADDRESS}_{key}": entity_id
    for key, entity_id in {
        "fan": FAN,
        "temperature": "sensor.office_vent_temperature",
        "current_speed": "sensor.office_vent_current_speed",
        "ai_status": "sensor.office_vent_ai_status",
        "vent": "binary_sensor.office_vent_vent",
        "vent_louvers": "cover.office_vent_vent_louvers",
        "cool_trigger": "number.office_vent_cool_trigger",
        "heat_trigger": "number.office_vent_heat_trigger",
        "temp_ai_threshold": "number.office_vent_temp_ai_threshold",
        "temperature_calibration": "number.office_vent_temperature_calibration",
        "mode": "select.office_vent_mode",
        "vent_behavior": "select.office_vent_vent_behavior",
        "display_brightness": "select.office_vent_display_brightness",
        "temperature_unit": "select.office_vent_temperature_unit",
        "display": "switch.office_vent_display",
        "touch_sound": "switch.office_vent_touch_sound",
        "child_lock": "switch.office_vent_child_lock",
    }.items()
}


@pytest.fixture(autouse=True)
def fahrenheit(hass: HomeAssistant) -> None:
    """The vent's triggers are °F; keep Home Assistant from converting them."""
    hass.config.units = US_CUSTOMARY_SYSTEM


def _writes(aioclient_mock: AiohttpClientMocker) -> list[dict[str, Any]]:
    """The fields of every PUT sent, as {"ids": ..., field: value}."""
    writes = []
    for method, url, _data, _headers in aioclient_mock.mock_calls:
        if method.lower() == "put":
            query = dict(url.query)
            query["ids"] = query.pop("modeAndSettingIdStr")
            writes.append(query)
    return writes


async def _call(hass: HomeAssistant, domain: str, service: str, entity_id: str, **data: Any) -> None:
    await hass.services.async_call(
        domain, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


async def test_entities_keep_their_ids(
    hass: HomeAssistant,
    setup_cloud: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    entries = er.async_entries_for_config_entry(entity_registry, setup_cloud.entry_id)
    assert {e.unique_id: e.entity_id for e in entries} == UNIQUE_IDS
    calibration = entity_registry.async_get("number.office_vent_temperature_calibration")
    assert calibration.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert calibration.original_name == "Temperature Calibration"
    assert entity_registry.async_get("select.office_vent_vent_behavior").entity_category is (
        EntityCategory.CONFIG
    )
    # Switches get no category, so actions aimed at an area or device still reach them.
    for switch in ("display", "touch_sound", "child_lock"):
        assert entity_registry.async_get(f"switch.office_vent_{switch}").entity_category is None
    [device] = dr.async_entries_for_config_entry(device_registry, setup_cloud.entry_id)
    assert device.connections == {(dr.CONNECTION_BLUETOOTH, CLOUD_ADDRESS)}
    assert (device.name, device.model, device.sw_version) == ("Office Vent", "Airtap AI", "1.2.3")


async def test_states(hass: HomeAssistant, setup_cloud: MockConfigEntry) -> None:
    assert hass.states.get(FAN).state == "on"
    assert hass.states.get(FAN).attributes["percentage"] == 40
    assert hass.states.get(FAN).attributes["mode"] == "Fan"
    assert hass.states.get("sensor.office_vent_temperature").state == "70.7"  # 21.5 °C
    assert hass.states.get("sensor.office_vent_current_speed").state == "4"
    assert hass.states.get("sensor.office_vent_ai_status").state == "idle"
    assert hass.states.get("binary_sensor.office_vent_vent").state == "on"
    assert hass.states.get("cover.office_vent_vent_louvers").state == CoverState.OPEN
    assert hass.states.get("number.office_vent_cool_trigger").state == "75"
    assert hass.states.get("select.office_vent_vent_behavior").state == "Open"
    assert hass.states.get("select.office_vent_display_brightness").state == "5"
    assert hass.states.get("select.office_vent_temperature_unit").state == "°F"
    assert hass.states.get("switch.office_vent_touch_sound").state == "off"


async def test_only_reported_fields_get_entities(
    hass: HomeAssistant, cloud_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    info = {"temperature": -32768, "speak": 3, "aiTriggerSta": 9}
    mock_cloud(
        aioclient_mock,
        devices=[cloud_device(deviceInfo=info)],
        mode={"atType": 0},
        settings={"keytoneSwitch": 1, "backlightSwitch": 1, "hasBacklightSwitch": 0},
    )
    cloud_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(cloud_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("cover.office_vent_vent_louvers") is None
    assert hass.states.get("select.office_vent_vent_behavior") is None
    assert hass.states.get("number.office_vent_cool_trigger") is None
    assert hass.states.get("switch.office_vent_display") is None
    assert hass.states.get("switch.office_vent_touch_sound").state == "on"
    assert hass.states.get("sensor.office_vent_temperature").state == "unknown"
    assert hass.states.get("sensor.office_vent_ai_status").state == "unknown"
    assert hass.states.get("binary_sensor.office_vent_vent").state == "unknown"
    # No power state: on while it runs.
    assert hass.states.get(FAN).state == "on"
    assert hass.states.get(FAN).attributes["percentage"] == 30


async def test_fan_commands(
    hass: HomeAssistant, setup_cloud: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    await _call(hass, "fan", SERVICE_TURN_OFF, FAN)
    assert _writes(aioclient_mock)[-1]["powerState"] == "0"
    assert _writes(aioclient_mock)[-1]["ids"] == "[22]"
    # Shown before the cloud catches up.
    assert hass.states.get(FAN).state == "off"

    # A speed while off turns the vent on too.
    await _call(hass, "fan", SERVICE_TURN_ON, FAN, percentage=60)
    speed, power = _writes(aioclient_mock)[-2:]
    assert (speed["ids"], speed["onSpead"]) == ("[18]", "6")
    assert (power["ids"], power["powerState"]) == ("[22]", "1")
    assert hass.states.get(FAN).state == "on"

    await _call(hass, "fan", "set_percentage", FAN, percentage=0)
    assert _writes(aioclient_mock)[-1]["powerState"] == "0"
    await _call(hass, "fan", SERVICE_TURN_ON, FAN)
    assert _writes(aioclient_mock)[-1]["powerState"] == "1"
    count = len(_writes(aioclient_mock))
    await _call(hass, "fan", "set_percentage", FAN, percentage=100)
    assert len(_writes(aioclient_mock)) == count + 1  # already on


async def test_settings_commands(
    hass: HomeAssistant, setup_cloud: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    await _call(hass, "select", "select_option", "select.office_vent_mode", option="Temp AI")
    assert _writes(aioclient_mock)[-1]["atType"] == "3"
    assert hass.states.get("select.office_vent_mode").state == "Temp AI"
    assert hass.states.get(FAN).attributes["mode"] == "Temp AI"

    await _call(hass, "number", "set_value", "number.office_vent_cool_trigger", value=70)
    write = _writes(aioclient_mock)[-1]
    assert (write["targetTempF"], write["targetTemp"], write["ids"]) == ("70", "21", "[19]")
    await _call(hass, "number", "set_value", "number.office_vent_heat_trigger", value=88)
    assert _writes(aioclient_mock)[-1]["waterTempHighValue"] == "31"
    await _call(hass, "number", "set_value", "number.office_vent_temp_ai_threshold", value=2)
    write = _writes(aioclient_mock)[-1]
    assert (write["devLtf"], write["devLt"]) == ("2", "1")  # not raised to 32

    await _call(hass, "select", "select_option", "select.office_vent_vent_behavior", option="Auto")
    assert _writes(aioclient_mock)[-1]["co2Accuracy"] == "0"
    await _call(hass, "select", "select_option", "select.office_vent_display_brightness", option="2")
    assert _writes(aioclient_mock)[-1]["devLight"] == "2"
    await _call(hass, "select", "select_option", "select.office_vent_temperature_unit", option="°C")
    write = _writes(aioclient_mock)[-1]
    assert (write["devCompany"], write["ids"]) == ("1", "[32,33]")
    assert "matterCode" in write  # the whole record goes back, as the app sends it

    await _call(hass, "switch", SERVICE_TURN_ON, "switch.office_vent_touch_sound")
    assert _writes(aioclient_mock)[-1]["keytoneSwitch"] == "1"
    assert hass.states.get("switch.office_vent_touch_sound").state == "on"
    await _call(hass, "switch", SERVICE_TURN_ON, "switch.office_vent_child_lock")
    await _call(hass, "switch", SERVICE_TURN_OFF, "switch.office_vent_child_lock")
    assert _writes(aioclient_mock)[-1]["ids"] == "[35]"


async def test_writes_at_once_keep_each_other(
    hass: HomeAssistant,
    setup_cloud: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each write sends the whole record back, so a second one waits for the first."""
    coordinator: AirtapCloudCoordinator = setup_cloud.runtime_data.coordinator
    write = coordinator.cloud.write

    async def slow_write(ids: list[int], params: dict[str, str]) -> None:
        await asyncio.sleep(0)  # the other write reads and merges here without the lock
        await write(ids, params)

    monkeypatch.setattr(coordinator.cloud, "write", slow_write)
    await asyncio.gather(
        coordinator.set_control(ID_MODE, atType=3),
        coordinator.set_control(ID_COOL_TRIGGER, targetTempF=70, targetTemp=21),
    )
    mode, cool = _writes(aioclient_mock)[-2:]
    assert (mode["ids"], mode["atType"]) == ("[16]", "3")
    assert (cool["ids"], cool["targetTempF"], cool["atType"]) == ("[19]", "70", "3")


async def test_calibration(
    hass: HomeAssistant,
    setup_cloud: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    entity_registry: er.EntityRegistry,
) -> None:
    entity_id = "number.office_vent_temperature_calibration"
    entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(setup_cloud.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "4"
    await _call(hass, "number", "set_value", entity_id, value=-6)
    write = _writes(aioclient_mock)[-1]
    assert (write["devCth"], write["devCt"], write["ids"]) == ("-6", "-3", "[36]")


async def test_cover(
    hass: HomeAssistant,
    setup_cloud: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    cover = "cover.office_vent_vent_louvers"
    await _call(hass, "cover", SERVICE_CLOSE_COVER, cover)
    behavior, power = _writes(aioclient_mock)[-2:]
    assert (behavior["co2Accuracy"], power["powerState"]) == ("0", "0")
    assert hass.states.get(cover).state == CoverState.CLOSING

    # The vent reports closed.
    coordinator: AirtapCloudCoordinator = setup_cloud.runtime_data.coordinator
    closed = cloud_device()
    closed["deviceInfo"]["isWindSteering"] = 0
    mock_cloud(aioclient_mock, devices=[closed])
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(cover).state == CoverState.CLOSED

    await _call(hass, "cover", SERVICE_OPEN_COVER, cover)
    assert _writes(aioclient_mock)[-1]["co2Accuracy"] == "1"
    assert hass.states.get(cover).state == CoverState.OPENING

    # The vent never reports open: stop showing "opening" after a while.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "custom_components.ac_infinity_airtap_ble.cover.time.monotonic", lambda: 1e12
        )
        coordinator.async_update_listeners()
        assert hass.states.get(cover).state == CoverState.CLOSED


async def test_refused_write_raises(
    hass: HomeAssistant, setup_cloud: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_cloud(aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", json={"code": 200, "data": {"appId": 1}})
    aioclient_mock.post(f"{CLOUD_HOST}/api/dev/getdevModeSettingList", status=500)
    aioclient_mock.post(f"{CLOUD_HOST}/api/dev/getDevSetting", status=500)
    aioclient_mock.put(f"{CLOUD_HOST}/api/dev/modeAndSetting", json={"code": 500, "msg": "nope"})
    with pytest.raises(HomeAssistantError, match="nope"):
        await _call(hass, "fan", SERVICE_TURN_OFF, FAN)
    with pytest.raises(HomeAssistantError, match="nope"):
        await _call(hass, "switch", SERVICE_TURN_ON, "switch.office_vent_touch_sound")


async def test_settings_read_failure_keeps_last(
    hass: HomeAssistant, setup_cloud: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    coordinator: AirtapCloudCoordinator = setup_cloud.runtime_data.coordinator
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/user/devInfoListAll", json={"code": 200, "data": [cloud_device()]}
    )
    aioclient_mock.post(f"{CLOUD_HOST}/api/dev/getdevModeSettingList", status=500)
    aioclient_mock.post(f"{CLOUD_HOST}/api/dev/getDevSetting", status=500)
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", json={"code": 200, "data": {"appId": 1}})
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.mode_value("targetTempF") == cloud_mode()["targetTempF"]
    assert coordinator.settings["devCth"] == cloud_settings()["devCth"]
    # Settings the cloud reports as missing keep the last ones too.
    mock_cloud(aioclient_mock, mode={}, settings={})
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/user/devInfoListAll", json={"code": 200, "data": [cloud_device()]}
    )
    aioclient_mock.post(f"{CLOUD_HOST}/api/dev/getdevModeSettingList", json={"code": 200, "data": None})
    aioclient_mock.post(f"{CLOUD_HOST}/api/dev/getDevSetting", json={"code": 200, "data": None})
    await coordinator.async_refresh()
    assert coordinator.mode_value("targetTempF") == cloud_mode()["targetTempF"]
