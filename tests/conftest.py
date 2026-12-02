"""Fixtures for the AC Infinity AirTap (BLE) tests."""

from __future__ import annotations

from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from bleak.backends.device import BLEDevice
from homeassistant.components.bluetooth import BluetoothChange, BluetoothServiceInfoBleak
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ac_infinity_airtap_ble.cloud import CLOUD_HOST
from custom_components.ac_infinity_airtap_ble.const import DOMAIN

from . import (
    ADDRESS,
    CLOUD_ADDRESS,
    ble_device,
    ble_entry_data,
    cloud_device,
    cloud_entry_data,
    cloud_mode,
    cloud_settings,
    manufacturer_data,
    service_info,
)

BT = "homeassistant.components.bluetooth"
COORDINATOR_BT = "homeassistant.components.bluetooth.update_coordinator"
FLOW = "custom_components.ac_infinity_airtap_ble.config_flow"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components/ in every test."""


@pytest.fixture(autouse=True)
def auto_mock_bluetooth(mock_bluetooth: None) -> None:
    """Keep Home Assistant's Bluetooth stack off the real adapters."""


@dataclass
class FakeBluetooth:
    """Stands in for the Bluetooth API calls the integration makes."""

    devices: dict[str, BLEDevice] = field(default_factory=dict)
    discovered: list[BluetoothServiceInfoBleak] = field(default_factory=list)
    callbacks: list[Callable[[BluetoothServiceInfoBleak, BluetoothChange], None]] = field(
        default_factory=list
    )
    unavailable: list[Callable[[BluetoothServiceInfoBleak], None]] = field(default_factory=list)

    def ble_device_from_address(
        self, hass: HomeAssistant, address: str, connectable: bool = True
    ) -> BLEDevice | None:
        return self.devices.get(address.upper())

    def register(self, hass: HomeAssistant, cb: Any, *args: Any, **kwargs: Any) -> Callable[[], None]:
        self.callbacks.append(cb)
        return lambda: self.callbacks.remove(cb)

    def track_unavailable(
        self, hass: HomeAssistant, cb: Any, *args: Any, **kwargs: Any
    ) -> Callable[[], None]:
        self.unavailable.append(cb)
        return lambda: self.unavailable.remove(cb)

    def advertise(self, info: BluetoothServiceInfoBleak) -> None:
        for cb in list(self.callbacks):
            cb(info, BluetoothChange.ADVERTISEMENT)

    def lose(self, info: BluetoothServiceInfoBleak) -> None:
        for cb in list(self.unavailable):
            cb(info)


@pytest.fixture(autouse=True)
def fake_bluetooth() -> Generator[FakeBluetooth]:
    fake = FakeBluetooth(devices={ADDRESS: ble_device()})
    with (
        patch(f"{BT}.async_ble_device_from_address", side_effect=fake.ble_device_from_address),
        patch(f"{FLOW}.async_ble_device_from_address", side_effect=fake.ble_device_from_address),
        patch(f"{FLOW}.async_discovered_service_info", side_effect=lambda hass: fake.discovered),
        patch(f"{COORDINATOR_BT}.async_address_present", return_value=True),
        patch(f"{COORDINATOR_BT}.async_register_callback", side_effect=fake.register),
        patch(f"{COORDINATOR_BT}.async_track_unavailable", side_effect=fake.track_unavailable),
    ):
        yield fake


@pytest.fixture
def mock_connection() -> Generator[dict[str, AsyncMock]]:
    """Replace the GATT connection with mocks. Replies default to none."""
    device = "custom_components.ac_infinity_airtap_ble.device.ACInfinityDevice"
    with (
        patch(f"{device}._ensure_connected", new=AsyncMock()) as connect,
        patch(f"{device}._send_command", new=AsyncMock(return_value=None)) as send,
        patch(f"{device}._execute_disconnect", new=AsyncMock()) as disconnect,
    ):
        yield {"connect": connect, "send": send, "disconnect": disconnect}


@pytest.fixture
def ble_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, title="Office Vent", unique_id=ADDRESS, data=ble_entry_data()
    )


@pytest.fixture
def cloud_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, title="Office Vent", unique_id=CLOUD_ADDRESS, data=cloud_entry_data()
    )


@pytest.fixture
async def setup_ble(
    hass: HomeAssistant,
    ble_entry: MockConfigEntry,
    fake_bluetooth: FakeBluetooth,
    mock_connection: dict[str, AsyncMock],
) -> MockConfigEntry:
    """A loaded Bluetooth entry that has heard one advertisement."""
    ble_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(ble_entry.entry_id)
    await hass.async_block_till_done()
    fake_bluetooth.advertise(service_info(data=manufacturer_data(tmp=2150)))
    await hass.async_block_till_done()
    return ble_entry


def mock_cloud(
    aioclient_mock: AiohttpClientMocker,
    *,
    devices: list[dict[str, Any]] | None = None,
    mode: dict[str, Any] | None = None,
    settings: dict[str, Any] | None = None,
    login: dict[str, Any] | None = None,
) -> None:
    """Answer the AC Infinity API calls."""
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/user/appUserLogin",
        json=login if login is not None else {"code": 200, "data": {"appId": "token123"}},
    )
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/user/devInfoListAll",
        json={"code": 200, "data": devices if devices is not None else [cloud_device()]},
    )
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/dev/getdevModeSettingList",
        json={"code": 200, "data": mode if mode is not None else cloud_mode()},
    )
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/dev/getDevSetting",
        json={"code": 200, "data": settings if settings is not None else cloud_settings()},
    )
    aioclient_mock.put(f"{CLOUD_HOST}/api/dev/modeAndSetting", json={"code": 200, "data": None})


@pytest.fixture
async def setup_cloud(
    hass: HomeAssistant, cloud_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> MockConfigEntry:
    mock_cloud(aioclient_mock)
    cloud_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(cloud_entry.entry_id)
    await hass.async_block_till_done()
    return cloud_entry
