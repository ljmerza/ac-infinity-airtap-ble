from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .cloud import ID_CHILD_LOCK, IDS_SETTINGS
from .coordinator import ACInfinityDataUpdateCoordinator
from .device import ACInfinityDevice
from .entity import ACInfinityEntity, CloudEntity
from .models import ACInfinityCloudData, ACInfinityConfigEntry

# The vent queues its own commands (see ACInfinityDevice._command_turn), and each cloud
# write is a single request.
PARALLEL_UPDATES = 0

# Device settings a type 48 vent keeps in the cloud: (key, field, ids).
# The app shows Display only when the cloud reports hasBacklightSwitch.
CLOUD_SWITCHES = (
    ("display", "backlightSwitch", list(IDS_SETTINGS)),
    ("touch_sound", "keytoneSwitch", list(IDS_SETTINGS)),
    ("child_lock", "devCsm1", [ID_CHILD_LOCK]),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ACInfinityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    if isinstance(data, ACInfinityCloudData):
        settings = data.coordinator.settings
        async_add_entities(
            CloudSwitch(data, key, field, ids)
            for key, field, ids in CLOUD_SWITCHES
            if settings.get(field) is not None
            and (field != "backlightSwitch" or settings.get("hasBacklightSwitch", 1))
        )
        return
    async_add_entities(
        [
            ACInfinityDisplaySwitch(data.coordinator, data.device, "display"),
            ACInfinityAutoHighSwitch(data.coordinator, data.device, "auto_high_trigger"),
            ACInfinityAutoLowSwitch(data.coordinator, data.device, "auto_low_trigger"),
        ]
    )


class ACInfinityDisplaySwitch(ACInfinityEntity, SwitchEntity, RestoreEntity):
    """Toggle the AirTap's on-unit display (cmd-3 setting key 0x21)."""

    _attr_translation_key = "display"
    _attr_entity_category = EntityCategory.CONFIG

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
        if last is not None and last.state in (STATE_ON, STATE_OFF):
            self._restore(last.state == STATE_ON)
            self._update_attrs()

    @callback
    def _restore(self, is_on: bool) -> None:
        if self._device.state.display_on is None:
            self._device.state.display_on = is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._device.set_display(True)
        self._write_state_from_device()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._device.set_display(False)
        self._write_state_from_device()

    @callback
    def _write_state_from_device(self) -> None:
        """Reflect commanded display state in HA immediately.

        Like the fan entity, this device's status pushes aren't decoded for
        type 48, so we surface the optimistic commanded state right away.
        """
        self._update_attrs()
        self.async_write_ha_state()

    @callback
    def _update_attrs(self) -> None:
        """Handle updating _attr values."""
        # None until first toggled -> HA shows the switch as unknown.
        self._attr_is_on = self._device.display_on

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_attrs()
        super()._handle_coordinator_update()


class ACInfinityAutoHighSwitch(ACInfinityDisplaySwitch):
    """Enable the Auto high temperature trigger (key 0x13 byte[0] bit 0x08)."""

    _attr_translation_key = "auto_high_trigger"

    @callback
    def _restore(self, is_on: bool) -> None:
        if self._device.state.auto_high_on is None:
            self._device.state.auto_high_on = is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._device.set_auto_high_enabled(True)
        self._write_state_from_device()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._device.set_auto_high_enabled(False)
        self._write_state_from_device()

    @callback
    def _update_attrs(self) -> None:
        self._attr_is_on = self._device.state.auto_high_on


class ACInfinityAutoLowSwitch(ACInfinityDisplaySwitch):
    """Enable the Auto low temperature trigger (key 0x13 byte[0] bit 0x04)."""

    _attr_translation_key = "auto_low_trigger"

    @callback
    def _restore(self, is_on: bool) -> None:
        if self._device.state.auto_low_on is None:
            self._device.state.auto_low_on = is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._device.set_auto_low_enabled(True)
        self._write_state_from_device()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._device.set_auto_low_enabled(False)
        self._write_state_from_device()

    @callback
    def _update_attrs(self) -> None:
        self._attr_is_on = self._device.state.auto_low_on


class CloudSwitch(CloudEntity, SwitchEntity):
    """An on/off device setting of a type 48 vent, through the AC Infinity cloud."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, data: ACInfinityCloudData, key: str, field: str, ids: list[int]
    ) -> None:
        super().__init__(data, key)
        self._attr_translation_key = key
        self._field = field
        self._ids = ids

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.settings.get(self._field)
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._send(self.coordinator.set_setting(self._ids, **{self._field: 1}))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(self.coordinator.set_setting(self._ids, **{self._field: 0}))
