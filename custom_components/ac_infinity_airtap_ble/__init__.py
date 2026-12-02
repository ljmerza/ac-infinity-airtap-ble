from __future__ import annotations

import logging
from typing import Any

from ac_infinity_ble import DeviceInfo
from homeassistant.components import bluetooth
from homeassistant.const import (
    CONF_ADDRESS,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_SERVICE_DATA,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir

from .cloud import AcInfinityCloud
from .const import CONF_CLOUD, CONF_DEV_ID, DOMAIN
from .coordinator import (
    ACInfinityDataUpdateCoordinator,
    AirtapCloudCoordinator,
    device_not_in_account_issue_id,
)
from .device import ACInfinityDevice, DeviceInfoEx
from .models import ACInfinityCloudData, ACInfinityConfigEntry, ACInfinityData

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.FAN,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

# Cloud entries get what the cloud can do for an AIRTAP. Each platform only creates the
# entities whose fields the cloud reports for the vent.
CLOUD_PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.COVER,
    Platform.FAN,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ACInfinityConfigEntry) -> bool:
    if cloud := entry.data.get(CONF_CLOUD):
        return await _async_setup_cloud_entry(hass, entry, cloud)

    address: str = entry.data[CONF_ADDRESS]
    ble_device = bluetooth.async_ble_device_from_address(hass, address.upper(), True)
    if not ble_device:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="device_not_found",
            translation_placeholders={"address": address},
        )

    service_data = entry.data[CONF_SERVICE_DATA]
    if type(service_data) is dict:
        device_info = DeviceInfoEx(**service_data)
    elif type(service_data) is DeviceInfoEx:
        device_info = service_data
    elif type(service_data) is DeviceInfo:
        device_info = DeviceInfoEx.create(service_data)
    else:
        raise ValueError(
            f"Unexpected config entry service data type: {type(service_data)}"
        )

    _LOGGER.debug(
        "Setting up %s [%s] (type %s, version %s)",
        entry.title,
        address,
        device_info.type,
        device_info.version,
    )
    device = ACInfinityDevice(ble_device, device_info)
    coordinator = ACInfinityDataUpdateCoordinator(hass, _LOGGER, ble_device, device)

    entry.runtime_data = ACInfinityData(entry.title, device, coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(coordinator.async_start())

    return True


async def _async_setup_cloud_entry(
    hass: HomeAssistant, entry: ACInfinityConfigEntry, cloud: dict[str, Any]
) -> bool:
    """A type 48 vent: poll and control it through the AC Infinity cloud."""
    client = AcInfinityCloud(hass, cloud[CONF_EMAIL], cloud[CONF_PASSWORD])
    coordinator = AirtapCloudCoordinator(hass, entry, client, cloud[CONF_DEV_ID])
    # Raises ConfigEntryNotReady while the cloud can't be reached, and starts
    # reauthentication when the login is refused.
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = ACInfinityCloudData(
        entry.title, entry.data[CONF_ADDRESS], coordinator
    )
    await hass.config_entries.async_forward_entry_setups(entry, CLOUD_PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ACInfinityConfigEntry) -> bool:
    """Unload the entry, and drop a Bluetooth vent's connection if one is open."""
    data = entry.runtime_data
    if isinstance(data, ACInfinityCloudData):
        return await hass.config_entries.async_unload_platforms(entry, CLOUD_PLATFORMS)
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await data.device.stop()
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ACInfinityConfigEntry) -> None:
    """Clear the repair issue a removed Wi-Fi vent may have left behind."""
    ir.async_delete_issue(hass, DOMAIN, device_not_in_account_issue_id(entry))
