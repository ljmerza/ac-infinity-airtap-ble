from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .cloud import (
    ID_MODE,
    ID_VENT_BEHAVIOR,
    IDS_SETTINGS,
    MODE_NAMES,
)
from .coordinator import ACInfinityDataUpdateCoordinator, AirtapCloudCoordinator
from .device import BRIGHTNESS_BYTE_TO_LEVEL, BRIGHTNESS_LEVEL_TO_BYTE, ACInfinityDevice
from .entity import ACInfinityControlEntity, CloudEntity
from .models import ACInfinityCloudData, ACInfinityConfigEntry

# The vent queues its own commands (see ACInfinityDevice._command_turn), and the cloud
# coordinator holds a lock across each read, merge and write (AirtapCloudCoordinator._write_lock).
PARALLEL_UPDATES = 0

BRIGHTNESS_OPTIONS = [str(lvl) for lvl in sorted(BRIGHTNESS_LEVEL_TO_BYTE)]  # "1".."5"
VENT_BEHAVIOR = {0: "Auto", 1: "Open"}  # co2Accuracy: Auto closes the vent while idle
UNITS = {0: UnitOfTemperature.FAHRENHEIT, 1: UnitOfTemperature.CELSIUS}  # devCompany


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ACInfinityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    if isinstance(data, ACInfinityCloudData):
        coordinator = data.coordinator
        entities = [
            CloudSelect(
                data, "mode", None, list(MODE_NAMES.values()),
                lambda c: _name(MODE_NAMES, c.info.get("curMode")),
                lambda c, o: c.set_control(ID_MODE, atType=_key(MODE_NAMES, o)),
            )
        ]
        if coordinator.mode_value("co2Accuracy") is not None:
            entities.append(
                CloudSelect(
                    data, "vent_behavior", EntityCategory.CONFIG, list(VENT_BEHAVIOR.values()),
                    lambda c: _name(VENT_BEHAVIOR, c.mode_value("co2Accuracy")),
                    lambda c, o: c.set_control(ID_VENT_BEHAVIOR, co2Accuracy=_key(VENT_BEHAVIOR, o)),
                )
            )
        if coordinator.settings.get("devLight") is not None:
            entities.append(
                CloudSelect(
                    data, "display_brightness", EntityCategory.CONFIG, BRIGHTNESS_OPTIONS,
                    lambda c: _str(_name(BRIGHTNESS_BYTE_TO_LEVEL, c.settings.get("devLight"))),
                    lambda c, o: c.set_setting(
                        list(IDS_SETTINGS), devLight=BRIGHTNESS_LEVEL_TO_BYTE[int(o)]
                    ),
                )
            )
        if coordinator.settings.get("devCompany") is not None:
            entities.append(
                CloudSelect(
                    data, "temperature_unit", EntityCategory.CONFIG, list(UNITS.values()),
                    lambda c: _name(UNITS, c.settings.get("devCompany")),
                    lambda c, o: c.set_setting(list(IDS_SETTINGS), devCompany=_key(UNITS, o)),
                )
            )
        async_add_entities(entities)
        return
    async_add_entities(
        [
            ACInfinityDisplayBrightness(data.coordinator, data.device, "display_brightness"),
            ACInfinityTemperatureUnit(data.coordinator, data.device, "temperature_unit"),
        ]
    )


class ACInfinityDisplayBrightness(ACInfinityControlEntity, SelectEntity, RestoreEntity):
    """Display brightness, 5 discrete levels (cmd-3 setting key 0x21 byte[0])."""

    _attr_translation_key = "display_brightness"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = BRIGHTNESS_OPTIONS

    def __init__(
        self,
        coordinator: ACInfinityDataUpdateCoordinator,
        device: ACInfinityDevice,
        key: str,
    ) -> None:
        super().__init__(coordinator, device, key)
        self._update_attrs()

    async def async_added_to_hass(self) -> None:
        """Restore the last known value; nothing reads it until a command connects."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in self.options:
            self._restore(last.state)
            self._update_attrs()

    @callback
    def _restore(self, option: str) -> None:
        if self._device.state.display_brightness is None:
            self._device.state.display_brightness = BRIGHTNESS_LEVEL_TO_BYTE[int(option)]

    async def async_select_option(self, option: str) -> None:
        await self._device.set_display_brightness_level(int(option))
        self._write_state_from_device()

    @callback
    def _write_state_from_device(self) -> None:
        """Reflect commanded brightness in HA immediately (optimistic, like the switch)."""
        self._update_attrs()
        self.async_write_ha_state()

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        level = self._device.display_brightness_level
        # None until first set -> HA shows no selection.
        self._attr_current_option = str(level) if level is not None else None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_attrs()
        super()._handle_coordinator_update()


class ACInfinityTemperatureUnit(ACInfinityDisplayBrightness):
    """The unit the vent displays (cmd-3 setting key 0x20)."""

    _attr_translation_key = "temperature_unit"
    _attr_options = [UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.CELSIUS]

    @callback
    def _restore(self, option: str) -> None:
        if self._device.state.unit_celsius is None:
            self._device.state.unit_celsius = option == UnitOfTemperature.CELSIUS

    async def async_select_option(self, option: str) -> None:
        await self._device.set_temperature_unit(option == UnitOfTemperature.CELSIUS)
        self._write_state_from_device()

    @callback
    def _update_attrs(self) -> None:
        unit = self._device.state.unit_celsius
        if unit is None:
            self._attr_current_option = None
        else:
            self._attr_current_option = (
                UnitOfTemperature.CELSIUS if unit else UnitOfTemperature.FAHRENHEIT
            )


def _key(mapping: Mapping[int, str], value: str) -> int:
    return next(k for k, v in mapping.items() if v == value)


def _name[T](mapping: Mapping[int, T], value: Any) -> T | None:
    """What a number the cloud reports stands for, if it's one of ours."""
    return mapping.get(value) if isinstance(value, int) else None


def _str(value: Any) -> str | None:
    return None if value is None else str(value)


class CloudSelect(CloudEntity, SelectEntity):
    """A choice on a type 48 vent, read and written through the AC Infinity cloud."""

    def __init__(
        self,
        data: ACInfinityCloudData,
        key: str,
        category: EntityCategory | None,
        options: list[str],
        read: Callable[[AirtapCloudCoordinator], str | None],
        write: Callable[[AirtapCloudCoordinator, str], Awaitable[None]],
    ) -> None:
        super().__init__(data, key)
        self._attr_translation_key = key
        self._attr_entity_category = category
        self._attr_options = options
        self._read = read
        self._write = write

    @property
    def current_option(self) -> str | None:
        return self._read(self.coordinator)

    async def async_select_option(self, option: str) -> None:
        await self._send(self._write(self.coordinator, option))
