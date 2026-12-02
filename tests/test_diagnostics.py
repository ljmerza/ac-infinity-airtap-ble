"""The diagnostics download."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from . import ADDRESS, PASSWORD, manufacturer_data, service_info
from .conftest import FakeBluetooth

BT = "homeassistant.components.bluetooth"


async def test_ble_diagnostics(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, setup_ble: MockConfigEntry
) -> None:
    with (
        patch(f"{BT}.async_scanner_count", return_value=2),
        patch(
            f"{BT}.async_last_service_info",
            side_effect=lambda hass, address, connectable: service_info(data=manufacturer_data())
            if connectable
            else None,
        ),
    ):
        diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, setup_ble)
    assert diagnostics["entry_data"]["address"] == ADDRESS
    assert diagnostics["state"]["tmp"] == 21.5
    assert diagnostics["cloud_device"] is None
    assert diagnostics["scanners"] == {"connectable": 2, "total": 2}
    assert diagnostics["seen_by_connectable_scanner"] is True
    assert diagnostics["last_advertisement_connectable"]["manufacturer_data"] == {
        "2306": manufacturer_data().hex()
    }
    assert diagnostics["last_advertisement_any"] is None


async def test_diagnostics_of_an_entry_that_failed(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    ble_entry: MockConfigEntry,
    fake_bluetooth: FakeBluetooth,
) -> None:
    """A vent that can't be reached is when the download helps most."""
    fake_bluetooth.devices.clear()
    ble_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(ble_entry.entry_id)
    with patch(f"{BT}.async_last_service_info", return_value=None):
        diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, ble_entry)
    assert diagnostics["state"] is None
    assert diagnostics["seen_by_connectable_scanner"] is False


async def test_cloud_diagnostics_redact_the_login(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, setup_cloud: MockConfigEntry
) -> None:
    with patch(f"{BT}.async_last_service_info", return_value=None):
        diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, setup_cloud)
    cloud = diagnostics["entry_data"]["cloud"]
    assert cloud["email"] == "**REDACTED**"
    assert cloud["password"] == "**REDACTED**"
    assert PASSWORD not in str(diagnostics)
    assert diagnostics["cloud_device_settings"]["matterCode"] == "**REDACTED**"
    assert diagnostics["cloud_mode_settings"]["onSpead"] == 4
    assert diagnostics["cloud_device"]["devName"] == "Office Vent"
