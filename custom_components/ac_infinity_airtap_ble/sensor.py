from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity,
                                             SensorStateClass)
from homeassistant.const import PERCENTAGE, UnitOfPressure, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import FAMILY_E_MODELS
from .entity import ACInfinityEntity, CloudEntity
from .models import ACInfinityCloudData, ACInfinityConfigEntry

# Read-only, and updated by the coordinators.
PARALLEL_UPDATES = 0

# deviceInfo.aiTriggerSta (ControlAirTapModel).
AI_STATUS = {0: "idle", 1: "detecting", 2: "heating", 3: "cooling"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ACInfinityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    if isinstance(data, ACInfinityCloudData):
        async_add_entities(
            [
                CloudTemperatureSensor(data, "temperature"),
                CloudCurrentSpeedSensor(data, "current_speed"),
                CloudAiStatusSensor(data, "ai_status"),
            ]
        )
        return
    entities: list[ACInfinitySensor] = [
        TemperatureSensor(data.coordinator, data.device, "temperature"),
        CurrentSpeedSensor(data.coordinator, data.device, "current_speed"),
    ]

    if data.device.state.type not in [6]:  # Airtap does not have humidity
        entities.append(HumiditySensor(data.coordinator, data.device, "humidity"))

    if data.device.state.version >= 3 and data.device.state.type in FAMILY_E_MODELS:
        entities.append(VpdSensor(data.coordinator, data.device, "vpd"))
    async_add_entities(entities)


class ACInfinitySensor(ACInfinityEntity, SensorEntity):

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        raise NotImplementedError("Not yet implemented.")

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_attrs()
        super()._handle_coordinator_update()


class TemperatureSensor(ACInfinitySensor):
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        self._attr_native_value = self._device.temperature


class CurrentSpeedSensor(ACInfinitySensor):
    """The speed the vent reports, including in Auto and off mode."""

    _attr_translation_key = "current_speed"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        self._attr_native_value = self._device.state.current_speed


class HumiditySensor(ACInfinitySensor):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        self._attr_native_value = self._device.humidity


class VpdSensor(ACInfinitySensor):
    """Vapour pressure deficit: a pressure difference, not the air pressure.

    2.3.2 gave it the atmospheric pressure class, so it was named after that. An existing
    entity keeps its entity ID; only the name changes.
    """

    _attr_translation_key = "vpd"
    _attr_native_unit_of_measurement = UnitOfPressure.KPA
    _attr_device_class = SensorDeviceClass.PRESSURE
    _attr_state_class = SensorStateClass.MEASUREMENT

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        self._attr_native_value = self._device.vpd


class CloudSensor(CloudEntity, SensorEntity):
    """A reading from a type 48 vent's entry in the AC Infinity cloud."""


class CloudTemperatureSensor(CloudSensor):
    """deviceInfo.temperature, in hundredths of a degree C; -32768 is no reading."""

    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | None:
        value = self.coordinator.info.get("temperature")
        if not isinstance(value, (int, float)) or value == -32768:
            return None
        return float(value / 100)


class CloudAiStatusSensor(CloudSensor):
    """What the vent's Temp AI is doing (deviceInfo.aiTriggerSta)."""

    _attr_translation_key = "ai_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(AI_STATUS.values())

    @property
    def native_value(self) -> str | None:
        status: Any = self.coordinator.info.get("aiTriggerSta")
        return AI_STATUS.get(status) if isinstance(status, int) else None


class CloudCurrentSpeedSensor(CloudSensor):
    """The speed the vent is running at (deviceInfo.speak), in any mode."""

    _attr_translation_key = "current_speed"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        speed: int | None = self.coordinator.info.get("speak")
        return speed
