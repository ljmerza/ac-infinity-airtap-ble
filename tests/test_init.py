"""Setting up, unloading and removing entries."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from ac_infinity_ble import DeviceInfo
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_SERVICE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ac_infinity_airtap_ble.cloud import CLOUD_HOST, POLL_INTERVAL
from custom_components.ac_infinity_airtap_ble.const import DOMAIN
from custom_components.ac_infinity_airtap_ble.coordinator import LOGIN_REFUSALS_BEFORE_REAUTH
from custom_components.ac_infinity_airtap_ble.device import DeviceInfoEx
from custom_components.ac_infinity_airtap_ble.models import ACInfinityCloudData, ACInfinityData

from . import ADDRESS, ble_entry_data, cloud_device
from .conftest import FakeBluetooth, mock_cloud


async def test_ble_setup_and_unload(
    hass: HomeAssistant, setup_ble: MockConfigEntry, mock_connection: dict[str, AsyncMock]
) -> None:
    entry = setup_ble
    assert entry.state is ConfigEntryState.LOADED
    assert isinstance(entry.runtime_data, ACInfinityData)
    assert hass.states.get("fan.office_vent") is None  # named after the device, not the entry
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    mock_connection["disconnect"].assert_awaited()


async def test_ble_setup_retries_until_heard(
    hass: HomeAssistant, ble_entry: MockConfigEntry, fake_bluetooth: FakeBluetooth
) -> None:
    fake_bluetooth.devices.clear()
    ble_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(ble_entry.entry_id)
    assert ble_entry.state is ConfigEntryState.SETUP_RETRY
    assert ADDRESS in str(ble_entry.reason)


@pytest.mark.parametrize(
    "service_data",
    [
        DeviceInfoEx(type=6, name="AirTap", version=1),
        DeviceInfo(type=6, name="AirTap", version=1),
    ],
)
async def test_ble_setup_with_unsaved_service_data(
    hass: HomeAssistant,
    service_data: DeviceInfo,
    mock_connection: dict[str, AsyncMock],
) -> None:
    """Right after the flow, before a restart, the entry holds the dataclass itself."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        data={**ble_entry_data(), CONF_SERVICE_DATA: service_data},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert isinstance(entry.runtime_data, ACInfinityData)
    assert isinstance(entry.runtime_data.device.state, DeviceInfoEx)


async def test_ble_setup_rejects_unknown_service_data(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={**ble_entry_data(), CONF_SERVICE_DATA: "x"}
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_cloud_setup_and_unload(hass: HomeAssistant, setup_cloud: MockConfigEntry) -> None:
    entry = setup_cloud
    assert entry.state is ConfigEntryState.LOADED
    assert isinstance(entry.runtime_data, ACInfinityCloudData)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_cloud_setup_retries_when_unreachable(
    hass: HomeAssistant, cloud_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", status=500)
    cloud_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(cloud_entry.entry_id)
    assert cloud_entry.state is ConfigEntryState.SETUP_RETRY


async def test_cloud_setup_refused_login_starts_reauth(
    hass: HomeAssistant, cloud_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_cloud(aioclient_mock, login={"code": 10001, "msg": "bad password"})
    cloud_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(cloud_entry.entry_id)
    assert cloud_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_cloud_vent_missing_from_account_raises_issue(
    hass: HomeAssistant,
    setup_cloud: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    issue_registry: ir.IssueRegistry,
    freezer: object,
) -> None:
    entry = setup_cloud
    issue_id = f"device_not_in_account_{entry.entry_id}"

    mock_cloud(aioclient_mock, devices=[cloud_device(devId="999")])
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None
    assert hass.states.get("fan.office_vent").state == "unavailable"

    mock_cloud(aioclient_mock)
    async_fire_time_changed(hass)
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None
    assert hass.states.get("fan.office_vent").state == "on"

    # Removing the entry clears an issue it left behind.
    mock_cloud(aioclient_mock, devices=[])
    await entry.runtime_data.coordinator.async_refresh()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is not None
    await hass.config_entries.async_remove(entry.entry_id)
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_cloud_poll_refused_login_starts_reauth(
    hass: HomeAssistant, setup_cloud: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = setup_cloud
    coordinator = entry.runtime_data.coordinator
    mock_cloud(aioclient_mock, login={"code": 10001, "msg": "bad password"})
    # Drop the session token so the next poll has to log in.
    coordinator.cloud._token = None
    # One refusal could be the cloud having a bad moment, so it takes a few polls in a row.
    for _ in range(LOGIN_REFUSALS_BEFORE_REAUTH - 1):
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert not coordinator.last_update_success
        assert "trying again on the next poll" in str(coordinator.last_exception)
        assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_cloud_poll_login_refusal_count_resets(
    hass: HomeAssistant, setup_cloud: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    coordinator = setup_cloud.runtime_data.coordinator
    for _ in range(LOGIN_REFUSALS_BEFORE_REAUTH):
        mock_cloud(aioclient_mock, login={"code": 10001, "msg": "bad password"})
        coordinator.cloud._token = None
        await coordinator.async_refresh()
        assert not coordinator.last_update_success
        # A poll that gets through in between starts the count again.
        mock_cloud(aioclient_mock)
        await coordinator.async_refresh()
        assert coordinator.last_update_success
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert POLL_INTERVAL.total_seconds() == 30
