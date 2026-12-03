"""Base entities: one for Bluetooth vents, one for Wi-Fi vents run through the cloud."""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.components.bluetooth.passive_update_coordinator import (
    PassiveBluetoothCoordinatorEntity,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .cloud import CloudError
from .const import DEVICE_MODEL, DOMAIN, MANUFACTURER, TYPE_AIRTAP_AI
from .coordinator import ACInfinityDataUpdateCoordinator, AirtapCloudCoordinator
from .device import ACInfinityDevice
from .models import ACInfinityCloudData


class ACInfinityEntity(PassiveBluetoothCoordinatorEntity[ACInfinityDataUpdateCoordinator]):
    """An entity of a Bluetooth vent.

    Available while an adapter or proxy that can connect still hears the vent. Controls
    are ACInfinityControlEntity, which stays available.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ACInfinityDataUpdateCoordinator,
        device: ACInfinityDevice,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self._device = device
        # The key is the slug of the name the entity had before translations, so the
        # unique ID doesn't change.
        self._attr_unique_id = f"{device.address}_{key}"
        self._attr_device_info = DeviceInfo(
            name=device.name,
            model=DEVICE_MODEL[device.state.type],
            manufacturer=MANUFACTURER,
            sw_version=str(device.state.version),
            connections={(dr.CONNECTION_BLUETOOTH, device.address)},
        )


class ACInfinityControlEntity(ACInfinityEntity):
    """An entity of a Bluetooth vent that sends commands.

    Always available, as controls were in 2.3.2. The vent's advertisements can lapse while
    it still answers a connection, and each command connects on its own, so it's worth
    trying. A command that can't reach the vent raises an error instead. Sensors still go
    unavailable, which is what shows the vent dropped off.
    """

    @property
    def available(self) -> bool:
        return True


def cloud_device_info(data: ACInfinityCloudData) -> DeviceInfo:
    """Device info for a cloud entry, shared by its entities."""
    device = data.coordinator.data or {}
    return DeviceInfo(
        name=data.title,
        model=DEVICE_MODEL[TYPE_AIRTAP_AI],
        manufacturer=MANUFACTURER,
        sw_version=device.get("firmwareVersion"),
        hw_version=device.get("hardwareVersion"),
        connections={(dr.CONNECTION_BLUETOOTH, data.address)},
    )


class CloudEntity(CoordinatorEntity[AirtapCloudCoordinator]):
    """An entity of a type 48 vent, read from and written to the AC Infinity cloud."""

    _attr_has_entity_name = True

    def __init__(self, data: ACInfinityCloudData, key: str) -> None:
        super().__init__(data.coordinator)
        # The key is the slug of the name the entity had before translations, so the
        # unique ID doesn't change.
        self._attr_unique_id = f"{data.address}_{key}"
        self._attr_device_info = cloud_device_info(data)

    async def _send(self, write: Awaitable[None]) -> None:
        """Run a cloud write, turning a refusal into an error Home Assistant shows."""
        try:
            await write
        except CloudError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cloud_command_failed",
                translation_placeholders={"name": self.coordinator.name, "error": str(err)},
            ) from err
