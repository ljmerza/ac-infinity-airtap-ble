"""The AC Infinity cloud client and its helpers."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ac_infinity_airtap_ble.cloud import (
    CLOUD_HOST,
    AcInfinityCloud,
    CloudAuthError,
    CloudError,
    ble_address_from_cloud_mac,
    mac_candidates,
    normalize_mac,
    record_params,
)

from . import CLOUD_ADDRESS, CLOUD_MAC, DEV_ID, EMAIL, PASSWORD, cloud_device, cloud_mode
from .conftest import mock_cloud


def test_mac_helpers() -> None:
    assert normalize_mac("34:85:18:00:00:10") == CLOUD_MAC
    assert ble_address_from_cloud_mac(CLOUD_MAC) == CLOUD_ADDRESS
    assert mac_candidates(CLOUD_ADDRESS, bytes.fromhex("AABBCCDDEEFF00")) == {
        "348518000012",
        CLOUD_MAC,
        "AABBCCDDEEFF",
    }
    assert mac_candidates(CLOUD_ADDRESS, b"\x01") == {"348518000012", CLOUD_MAC}


def test_record_params() -> None:
    record = {
        "a": None,
        "b": [1],
        "c": {"x": 1},
        "on": True,
        "off": False,
        "devLtf": 4,
        "targetTempF": 20,
        "devHtf": "x",
    }
    assert record_params(record) == {
        "on": "true",
        "off": "false",
        "devLtf": "32",
        "targetTempF": "32",
        "devHtf": "x",
    }
    # The Temp AI threshold is a small number of degrees, not a temperature.
    assert record_params(record, skip_clamp="devLtf")["devLtf"] == "4"


async def test_requests(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    mock_cloud(aioclient_mock)
    cloud = AcInfinityCloud(hass, EMAIL, "x" * 30)
    assert await cloud.devices() == [cloud_device()]
    assert await cloud.mode_settings(DEV_ID) == cloud_mode()
    assert (await cloud.device_settings(DEV_ID))["devCth"] == 4
    await cloud.write([18], {"onSpead": "5"})

    login, devices, mode, settings, write = aioclient_mock.mock_calls
    # The app cuts passwords to 25 characters.
    assert login[2] == {"appEmail": EMAIL, "appPasswordl": "x" * 25}
    assert devices[2] == {"userId": "token123"}
    assert mode[2] == {"devId": DEV_ID, "port": 0}
    assert write[1].query["modeAndSettingIdStr"] == "[18]"
    assert write[1].query["onSpead"] == "5"
    assert write[3]["token"] == "token123"
    assert write[3]["devType"] == "48"


async def test_logs_in_again_when_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", json={"code": 200, "data": {"appId": 1}})
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/user/devInfoListAll", json={"code": 403, "msg": "token expired"}
    )
    cloud = AcInfinityCloud(hass, EMAIL, PASSWORD)
    with pytest.raises(CloudError, match="token expired"):
        await cloud.devices()
    # Logged in, tried, logged in again, tried again.
    assert [call[1].path for call in aioclient_mock.mock_calls] == [
        "/api/user/appUserLogin",
        "/api/user/devInfoListAll",
        "/api/user/appUserLogin",
        "/api/user/devInfoListAll",
    ]


async def test_login_refused(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(
        f"{CLOUD_HOST}/api/user/appUserLogin", json={"code": 10001, "msg": "bad password"}
    )
    with pytest.raises(CloudAuthError, match=r"\(10001\): bad password"):
        await AcInfinityCloud(hass, EMAIL, PASSWORD).devices()


@pytest.mark.parametrize(
    "kwargs",
    [{"status": 502}, {"exc": TimeoutError}, {"text": "not json"}, {"json": ["a list"]}],
)
async def test_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs: dict[str, object]
) -> None:
    aioclient_mock.post(f"{CLOUD_HOST}/api/user/appUserLogin", **kwargs)
    with pytest.raises(CloudError):
        await AcInfinityCloud(hass, EMAIL, PASSWORD).login()
