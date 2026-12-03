from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import ACInfinityControlEntity
from .models import ACInfinityConfigEntry, ACInfinityData

# The vent queues its own commands (see ACInfinityDevice._command_turn).
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ACInfinityConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    data = entry.runtime_data
    if isinstance(data, ACInfinityData):
        async_add_entities(
            [ACInfinityRefreshButton(data.coordinator, data.device, "refresh_settings")]
        )


class ACInfinityRefreshButton(ACInfinityControlEntity, ButtonEntity):
    """Connect once to read the vent's settings. Nothing polls them."""

    _attr_translation_key = "refresh_settings"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        await self._device.refresh_settings()
