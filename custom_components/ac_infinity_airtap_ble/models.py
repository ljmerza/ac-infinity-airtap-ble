from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry

from .coordinator import ACInfinityDataUpdateCoordinator, AirtapCloudCoordinator
from .device import ACInfinityDevice


@dataclass
class ACInfinityData:
    title: str
    device: ACInfinityDevice
    coordinator: ACInfinityDataUpdateCoordinator


@dataclass
class ACInfinityCloudData:
    """A vent controlled through the AC Infinity cloud (type 48)."""

    title: str
    address: str
    coordinator: AirtapCloudCoordinator


type ACInfinityConfigEntry = ConfigEntry[ACInfinityData | ACInfinityCloudData]
