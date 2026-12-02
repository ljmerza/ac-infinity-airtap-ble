"""Binary sensors. Only cloud entries (type 48) have any: whether the vent is open."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import CloudEntity
from .models import ACInfinityCloudData, ACInfinityConfigEntry

# Read-only, and updated by the coordinator.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ACInfinityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    if isinstance(data, ACInfinityCloudData):
        async_add_entities([CloudVentOpen(data, "vent")])


class CloudVentOpen(CloudEntity, BinarySensorEntity):
    """Whether the vent's louvers are open (deviceInfo.isWindSteering, 0 = closed)."""

    _attr_translation_key = "vent"
    _attr_device_class = BinarySensorDeviceClass.OPENING

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.info.get("isWindSteering")
        return None if value is None else bool(value != 0)
