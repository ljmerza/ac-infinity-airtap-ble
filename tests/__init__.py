"""Tests for the AC Infinity AirTap (BLE) integration."""

from __future__ import annotations

import dataclasses
from typing import Any

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.const import CONF_ADDRESS, CONF_EMAIL, CONF_PASSWORD, CONF_SERVICE_DATA

from custom_components.ac_infinity_airtap_ble.const import CONF_CLOUD, CONF_DEV_ID

ADDRESS = "A4:C1:38:41:4C:80"
CLOUD_ADDRESS = "34:85:18:00:00:12"
# The cloud lists a Wi-Fi vent under its Bluetooth address minus 2.
CLOUD_MAC = "348518000010"
DEV_ID = "1424979258063365738"
EMAIL = "user@example.com"
PASSWORD = "hunter2"
MANUFACTURER_ID = 2306


def manufacturer_data(
    *,
    device_type: int = 6,
    version: int = 1,
    tmp: int = 2150,
    fan: int = 0,
    mac: bytes = bytes.fromhex("A4C138414C7E"),
) -> bytes:
    """An AC Infinity advertisement payload, laid out as ac_infinity_ble parses it."""
    return (
        mac
        + b"12345"
        + bytes([version, device_type, 0])
        + tmp.to_bytes(2, "big")
        + (0).to_bytes(2, "big")
        + bytes([fan])
        + bytes(8)
    )


def ble_device(address: str = ADDRESS, name: str = "AirTap") -> BLEDevice:
    return BLEDevice(address, name, {})


def service_info(
    address: str = ADDRESS,
    *,
    data: bytes | None = None,
    source: str = "proxy1",
    name: str = "AirTap",
) -> BluetoothServiceInfoBleak:
    """An advertisement as Home Assistant's Bluetooth stack hands it over."""
    manufacturer = {MANUFACTURER_ID: data} if data is not None else {}
    advertisement = AdvertisementData(
        local_name=name,
        manufacturer_data=manufacturer,
        service_data={},
        service_uuids=[],
        tx_power=-127,
        rssi=-60,
        platform_data=(),
    )
    return BluetoothServiceInfoBleak(
        name=name,
        address=address,
        rssi=-60,
        manufacturer_data=manufacturer,
        service_data={},
        service_uuids=[],
        source=source,
        device=ble_device(address, name),
        advertisement=advertisement,
        connectable=True,
        time=0,
        tx_power=-127,
    )


def ble_entry_data(device_type: int = 6, version: int = 1) -> dict[str, Any]:
    return {
        CONF_ADDRESS: ADDRESS,
        CONF_SERVICE_DATA: {"type": device_type, "name": "AirTap", "version": version},
    }


def cloud_entry_data() -> dict[str, Any]:
    return {
        CONF_ADDRESS: CLOUD_ADDRESS,
        CONF_SERVICE_DATA: {"type": 48, "name": "A-ABCDE", "version": 3},
        CONF_CLOUD: {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD, CONF_DEV_ID: DEV_ID},
    }


def cloud_device(**changes: Any) -> dict[str, Any]:
    """A devInfoListAll entry for a Wi-Fi AirTap."""
    device: dict[str, Any] = {
        "devId": DEV_ID,
        "devCode": "ABCDE",
        "devName": "Office Vent",
        "devType": 48,
        "airTap": True,
        "devMacAddr": CLOUD_MAC,
        "devVersion": 3,
        "firmwareVersion": "1.2.3",
        "hardwareVersion": "1.0",
        "deviceInfo": {
            "temperature": 2150,
            "speak": 4,
            "curMode": 0,
            "powerState": 1,
            "aiTriggerSta": 0,
            "isWindSteering": 1,
        },
    }
    device.update(changes)
    return device


def cloud_mode() -> dict[str, Any]:
    """A getdevModeSettingList record."""
    return {
        "devId": DEV_ID,
        "atType": 0,
        "onSpead": 4,
        "targetTempF": 75,
        "targetTemp": 24,
        "waterTempHighValueF": 68,
        "waterTempHighValue": 20,
        "devLtf": 4,
        "devLt": 2,
        "devAdvGroups": [{"x": 1}],
        "devSetting": {"co2Accuracy": 1, "ignored": None},
    }


def cloud_settings() -> dict[str, Any]:
    """A getDevSetting record."""
    return {
        "devId": DEV_ID,
        "devCompany": 0,
        "devLight": 0xA3,
        "backlightSwitch": 1,
        "hasBacklightSwitch": 1,
        "keytoneSwitch": 0,
        "devCsm1": 0,
        "devCth": 4,
        "devCt": 2,
        "matterCode": "1234-5678",
    }


def as_dict(value: Any) -> Any:
    return dataclasses.asdict(value) if dataclasses.is_dataclass(value) else value
