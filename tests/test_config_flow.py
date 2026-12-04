"""The config flow: Bluetooth discovery, manual entry, the AC Infinity account, reauth and
reconfigure."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import voluptuous as vol
from bleak.exc import BleakError
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS, CONF_EMAIL, CONF_PASSWORD, CONF_SERVICE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.json import json_bytes

from custom_components.ac_infinity_airtap_ble.cloud import CLOUD_HOST
from custom_components.ac_infinity_airtap_ble.const import (
    CONF_CLOUD,
    CONF_DEV_ID,
    DOMAIN,
    LEGACY_DOMAIN,
)

from . import (
    ADDRESS,
    CLOUD_ADDRESS,
    DEV_ID,
    EMAIL,
    PASSWORD,
    as_dict,
    ble_device,
    ble_entry_data,
    cloud_device,
    cloud_entry_data,
    manufacturer_data,
    service_info,
)
from .common import AiohttpClientMocker, MockConfigEntry
from .conftest import FakeBluetooth, mock_cloud

DEVICE ="custom_components.ac_infinity_airtap_ble.config_flow.ACInfinityDevice"
LOGIN = {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD}
CLOUD_INFO = service_info(
    CLOUD_ADDRESS,
    data=manufacturer_data(device_type=48, mac=bytes.fromhex("348518000010")),
)


@pytest.fixture
def mock_device() -> Any:
    """The vent the flow connects to, to check it can."""
    with patch(DEVICE, autospec=True) as device_class:
        device = device_class.return_value
        device.name = "Office Vent"
        device.update = AsyncMock()
        device.stop = AsyncMock()
        yield device


def _legacy_entry(hass: HomeAssistant, address: str = ADDRESS) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=LEGACY_DOMAIN, title="Old Vent", unique_id=address, data=ble_entry_data()
    )
    entry.add_to_hass(hass)
    return entry


async def test_bluetooth_discovery(hass: HomeAssistant, mock_device: Any) -> None:
    info = service_info(data=manufacturer_data())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=info
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Office Vent"
    assert result["result"].unique_id == ADDRESS
    # A dict, so the entry can be saved as JSON.
    assert result["data"][CONF_SERVICE_DATA]["type"] == 6
    json_bytes(result["data"])
    mock_device.stop.assert_awaited_once()


@pytest.mark.parametrize(
    ("error", "reason"), [(BleakError("gone"), "cannot_connect"), (RuntimeError, "unknown")]
)
async def test_bluetooth_discovery_connect_errors(
    hass: HomeAssistant, mock_device: Any, error: Exception, reason: str
) -> None:
    mock_device.update.side_effect = error
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info(data=manufacturer_data())
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": reason}

    mock_device.update.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == ADDRESS


async def test_bluetooth_discovery_already_configured(
    hass: HomeAssistant, ble_entry: MockConfigEntry
) -> None:
    ble_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info(data=manufacturer_data())
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_bluetooth_discovery_unsupported_device(hass: HomeAssistant) -> None:
    """An AC Infinity device type ac-infinity-ble doesn't know isn't offered."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_BLUETOOTH},
        data=service_info(data=manufacturer_data(device_type=10)),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_supported"


async def test_bluetooth_discovery_adopts_legacy_entry(hass: HomeAssistant) -> None:
    legacy = _legacy_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info(data=manufacturer_data())
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Old Vent"
    assert result["result"].unique_id == ADDRESS
    assert result["data"] == legacy.data
    assert hass.config_entries.async_get_entry(legacy.entry_id) is None


async def test_user_picks_discovered_vent(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, mock_device: Any
) -> None:
    configured = MockConfigEntry(domain=DOMAIN, unique_id="11:22:33:44:55:66", data={})
    configured.add_to_hass(hass)
    info = service_info(data=manufacturer_data())
    fake_bluetooth.discovered = [
        info,
        info,  # listed twice by two proxies
        service_info("11:22:33:44:55:66", data=manufacturer_data()),  # already set up
        service_info("AA:BB:CC:DD:EE:FF"),  # not AC Infinity
        # A device type ac-infinity-ble doesn't know.
        service_info("BB:BB:BB:BB:BB:BB", data=manufacturer_data(device_type=10)),
    ]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    with pytest.raises(vol.Invalid):
        result["data_schema"]({CONF_ADDRESS: "BB:BB:BB:BB:BB:BB"})

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == ADDRESS


async def test_user_adopts_legacy_entry(hass: HomeAssistant, fake_bluetooth: FakeBluetooth) -> None:
    _legacy_entry(hass)
    fake_bluetooth.discovered = [service_info(data=manufacturer_data())]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Old Vent"
    assert result["result"].unique_id == ADDRESS


async def test_discovered_wifi_vent_signs_in(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=CLOUD_INFO
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: CLOUD_ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cloud"

    mock_cloud(aioclient_mock, login={"code": 10001, "msg": "bad password"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", status=503)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "cloud_unreachable"}

    mock_cloud(aioclient_mock, devices=[cloud_device(devMacAddr="000000000000")])
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "not_in_account"}

    mock_cloud(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Office Vent"
    assert result["result"].unique_id == CLOUD_ADDRESS
    assert result["data"][CONF_CLOUD] == {**LOGIN, CONF_DEV_ID: DEV_ID}
    assert result["data"][CONF_ADDRESS] == CLOUD_ADDRESS


async def test_discovered_wifi_vent_reuses_saved_login(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    other = MockConfigEntry(domain=DOMAIN, unique_id="34:85:18:00:00:99", data=cloud_entry_data())
    other.add_to_hass(hass)
    mock_cloud(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=CLOUD_INFO
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: CLOUD_ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == CLOUD_ADDRESS
    assert result["data"][CONF_CLOUD][CONF_EMAIL] == EMAIL


async def test_saved_login_without_the_vent_asks(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    other = MockConfigEntry(domain=DOMAIN, unique_id="34:85:18:00:00:99", data=cloud_entry_data())
    other.add_to_hass(hass)
    mock_cloud(aioclient_mock, devices=[])
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=CLOUD_INFO
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: CLOUD_ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cloud"
    assert result["errors"] == {}


async def test_no_devices_offers_a_menu(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "no_devices"
    assert result["menu_options"] == ["cloud_account", "manual"]


async def _manual(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    assert result["step_id"] == "manual"
    return result


async def test_manual_entry(hass: HomeAssistant, mock_device: Any) -> None:
    result = await _manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: f" {ADDRESS.lower()} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Office Vent"
    assert result["result"].unique_id == ADDRESS
    assert result["data"] == {
        CONF_ADDRESS: ADDRESS,
        CONF_SERVICE_DATA: {
            **as_dict(result["data"][CONF_SERVICE_DATA]),
            "type": 6,
            "name": "AirTap",
            "version": 0,
        },
    }


async def test_manual_entry_falls_back_to_address_as_title(
    hass: HomeAssistant, mock_device: Any, fake_bluetooth: FakeBluetooth
) -> None:
    mock_device.name = ""
    fake_bluetooth.devices[ADDRESS] = ble_device(name="")
    result = await _manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["title"] == ADDRESS
    assert result["result"].unique_id == ADDRESS
    assert result["data"][CONF_SERVICE_DATA]["name"] == ADDRESS


async def test_manual_entry_not_heard(
    hass: HomeAssistant, mock_device: Any, fake_bluetooth: FakeBluetooth
) -> None:
    fake_bluetooth.devices.clear()
    result = await _manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    # A proxy hears it now.
    fake_bluetooth.devices[ADDRESS] = ble_device()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == ADDRESS


@pytest.mark.parametrize(
    ("error", "reason"), [(TimeoutError, "cannot_connect"), (RuntimeError, "unknown")]
)
async def test_manual_entry_connect_errors(
    hass: HomeAssistant, mock_device: Any, error: type[Exception], reason: str
) -> None:
    mock_device.update.side_effect = error
    result = await _manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": reason}

    mock_device.update.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == ADDRESS


async def test_manual_entry_already_configured(
    hass: HomeAssistant, ble_entry: MockConfigEntry
) -> None:
    ble_entry.add_to_hass(hass)
    result = await _manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_manual_entry_adopts_legacy_entry(hass: HomeAssistant) -> None:
    # dalinicus/homeassistant-acinfinity uses the same old domain; never adopt its entries.
    MockConfigEntry(domain=LEGACY_DOMAIN, data={CONF_EMAIL: EMAIL}).add_to_hass(hass)
    _legacy_entry(hass)
    result = await _manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Old Vent"
    assert result["result"].unique_id == ADDRESS


async def _cloud_account(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud_account"}
    )


async def test_cloud_account_single_vent(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    result = await _cloud_account(hass)
    assert result["step_id"] == "cloud_account"

    mock_cloud(aioclient_mock, login={"code": 10001, "msg": "bad password"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", exc=TimeoutError)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "cloud_unreachable"}

    mock_cloud(aioclient_mock, devices=[cloud_device(devType=11, airTap=False)])
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "no_airtaps"}

    mock_cloud(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Office Vent"
    assert result["result"].unique_id == CLOUD_ADDRESS
    assert result["data"][CONF_SERVICE_DATA] == {
        **result["data"][CONF_SERVICE_DATA],
        "type": 48,
        "name": "A-ABCDE",
        "version": 3,
    }


async def test_cloud_account_picks_from_several(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    second = cloud_device(
        devId="2", devName=None, devCode="FGHIJ", devMacAddr="348518000020", devVersion=None
    )
    mock_cloud(aioclient_mock, devices=[cloud_device(), second])
    result = await _cloud_account(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["step_id"] == "cloud_pick"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEV_ID: "2"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "A-FGHIJ"
    assert result["result"].unique_id == "34:85:18:00:00:22"
    assert result["data"][CONF_SERVICE_DATA]["version"] == 0


async def test_cloud_account_saved_login(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    other = MockConfigEntry(domain=DOMAIN, unique_id="34:85:18:00:00:99", data=cloud_entry_data())
    other.add_to_hass(hass)
    mock_cloud(aioclient_mock)
    result = await _cloud_account(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == CLOUD_ADDRESS

    # A saved login whose vents are all set up just shows the form.
    result = await _cloud_account(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}


async def test_cloud_account_vent_already_configured(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    second = cloud_device(devId="2", devMacAddr="348518000020")
    mock_cloud(aioclient_mock, devices=[cloud_device(), second])
    result = await _cloud_account(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["step_id"] == "cloud_pick"
    # Set up from somewhere else while this flow waited.
    MockConfigEntry(domain=DOMAIN, unique_id="34:85:18:00:00:22", data={}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_DEV_ID: "2"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


def _login_error(aioclient_mock: AiohttpClientMocker, error: str) -> None:
    """Make the next sign-in end in one of the errors reauth and reconfigure can show."""
    if error == "invalid_auth":
        mock_cloud(aioclient_mock, login={"code": 10001, "msg": "bad password"})
    elif error == "cloud_unreachable":
        aioclient_mock.clear_requests()
        aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", status=503)
    else:
        mock_cloud(aioclient_mock, devices=[cloud_device(devId="1", devMacAddr="111111111111")])


LOGIN_ERRORS = pytest.mark.parametrize(
    "error", ["invalid_auth", "cloud_unreachable", "not_in_account"]
)


@LOGIN_ERRORS
async def test_reauth(
    hass: HomeAssistant,
    cloud_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    error: str,
) -> None:
    cloud_entry.add_to_hass(hass)
    result = await cloud_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {"name": "Office Vent"}

    _login_error(aioclient_mock, error)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: "wrong"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_cloud(aioclient_mock)
    with patch("custom_components.ac_infinity_airtap_ble.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: "new password"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert cloud_entry.data[CONF_CLOUD][CONF_PASSWORD] == "new password"
    assert cloud_entry.data[CONF_CLOUD][CONF_DEV_ID] == DEV_ID


@LOGIN_ERRORS
async def test_reconfigure(
    hass: HomeAssistant,
    cloud_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    error: str,
) -> None:
    cloud_entry.add_to_hass(hass)
    result = await cloud_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"

    _login_error(aioclient_mock, error)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_cloud(aioclient_mock)
    with patch("custom_components.ac_infinity_airtap_ble.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMAIL: "other@example.com", CONF_PASSWORD: PASSWORD}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert cloud_entry.data[CONF_CLOUD] == {
        CONF_EMAIL: "other@example.com",
        CONF_PASSWORD: PASSWORD,
        CONF_DEV_ID: DEV_ID,
    }


async def test_reconfigure_finds_vent_by_mac(
    hass: HomeAssistant, cloud_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """Added again in the app, the vent has a new device id but the same MAC."""
    cloud_entry.add_to_hass(hass)
    result = await cloud_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"

    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", status=500)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "cloud_unreachable"}

    mock_cloud(aioclient_mock, devices=[cloud_device(devId="1", devMacAddr="111111111111")])
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "not_in_account"}

    mock_cloud(aioclient_mock, devices=[cloud_device(devId="777")])
    with patch("custom_components.ac_infinity_airtap_ble.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMAIL: "other@example.com", CONF_PASSWORD: PASSWORD}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert cloud_entry.data[CONF_CLOUD] == {
        CONF_EMAIL: "other@example.com",
        CONF_PASSWORD: PASSWORD,
        CONF_DEV_ID: "777",
    }


async def test_reconfigure_bluetooth_entry_aborts(
    hass: HomeAssistant, ble_entry: MockConfigEntry
) -> None:
    ble_entry.add_to_hass(hass)
    result = await ble_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "bluetooth_entry"
