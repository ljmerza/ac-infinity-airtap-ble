"""ACInfinityDevice: the commands it writes and how it reads the vent back."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from ac_infinity_ble import DeviceInfo, DeviceInformation, PortState
from ac_infinity_ble.const import CallbackType
from bleak.exc import BleakError
from homeassistant.exceptions import HomeAssistantError

from custom_components.ac_infinity_airtap_ble.device import (
    WORK_TYPE_AUTO,
    WORK_TYPE_OFF,
    WORK_TYPE_ON,
    ACInfinityDevice,
    DeviceInfoEx,
)

from . import ble_device, manufacturer_data, service_info

ALL_KEYS = [0x20, 0x21, 0x22, 0x24, 0x11, 0x12, 0x13]


def reply(values: dict[int, bytes]) -> bytes:
    """A cmd-1 reply: a 10 byte header, TLV values, then a 2 byte CRC."""
    tlv = b"".join(bytes([key, len(value)]) + value for key, value in values.items())
    return b"\xa5" + bytes(9) + tlv + b"\x00\x00"


def payload(command: bytes) -> list[int]:
    """The TLV payload of a command, without the header and CRC."""
    return list(command[10:-2])


def written(send: AsyncMock) -> list[list[int]]:
    """The cmd-3 writes sent, in order."""
    return [payload(c.args[0]) for c in send.call_args_list if c.args[0][9] == 3]


@pytest.fixture
async def device() -> ACInfinityDevice:
    return ACInfinityDevice(ble_device(), DeviceInfoEx(type=6, name="AirTap", version=1))


@pytest.fixture
def connection(device: ACInfinityDevice) -> dict[str, AsyncMock]:
    mocks = {
        "connect": AsyncMock(),
        "send": AsyncMock(return_value=None),
        "disconnect": AsyncMock(),
    }
    device._ensure_connected = mocks["connect"]  # type: ignore[method-assign]
    device._send_command = mocks["send"]  # type: ignore[method-assign]
    device._execute_disconnect = mocks["disconnect"]  # type: ignore[method-assign]
    return mocks


async def test_state_from_advertisement_data() -> None:
    info = service_info(data=manufacturer_data(fan=3))
    device = ACInfinityDevice(info.device, advertisement_data=info.advertisement)
    assert isinstance(device.state, DeviceInfoEx)
    assert device.speed == 3
    assert device.temperature == 21.5
    assert device.humidity == 0
    assert device.vpd is None
    assert DeviceInfoEx.create(DeviceInfo(type=6, name="x", version=1)).name == "x"


async def test_state_from_saved_entry_data() -> None:
    """Entries save dataclasses.asdict of the state as JSON, nested dataclasses included."""
    state = DeviceInfoEx(type=6, name="AirTap", version=1, ports={1: PortState(1, level=3)})
    saved = json.loads(json.dumps(dataclasses.asdict(state)))
    restored = DeviceInfoEx(**saved)
    assert restored.device_information == DeviceInformation()
    assert restored.ports[1] == PortState(1, level=3)


async def test_unreadable_advertisement_is_ignored(device: ACInfinityDevice) -> None:
    callback = MagicMock()
    device.register_callback(callback)
    info = service_info(data=manufacturer_data(device_type=10))
    device.set_ble_device_and_advertisement_data(info.device, info.advertisement)
    assert device.state.type == 6
    callback.assert_not_called()


async def test_set_speed(device: ACInfinityDevice, connection: dict[str, AsyncMock]) -> None:
    await device.set_speed(5)
    assert written(connection["send"]) == [[0x10, 1, 2, 0x12, 1, 5]]
    # Read back while still connected: mode/sensor/fan, then the settings.
    reads = [payload(c.args[0]) for c in connection["send"].call_args_list[1:]]
    assert reads == [[0x10, 0x02, 0x03], ALL_KEYS]
    assert device.is_on
    assert device.speed == 5
    assert device.state.level_on == 5
    connection["disconnect"].assert_awaited()

    await device.set_speed(0)
    assert written(connection["send"])[-1] == [0x10, 1, 1]
    assert not device.is_on
    assert device.speed == 0

    with pytest.raises(ValueError):
        await device.set_speed(11)


async def test_turn_on_off_and_auto(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    await device.turn_on()
    assert written(connection["send"])[-1] == [0x10, 1, 2]
    assert device.speed == 10  # nothing known yet, so full speed
    await device.turn_on(3)
    assert written(connection["send"])[-1] == [0x10, 1, 2, 0x12, 1, 3]
    await device.turn_off()
    assert written(connection["send"])[-1] == [0x10, 1, 1]
    await device.turn_on()
    assert device.speed == 3  # the last on speed
    await device.set_auto_mode()
    assert written(connection["send"])[-1] == [0x10, 1, 3]
    assert device.is_auto
    assert device.is_on


async def test_settings(device: ACInfinityDevice, connection: dict[str, AsyncMock]) -> None:
    await device.set_off_speed(3)
    assert written(connection["send"])[-1] == [0x11, 1, 3]
    with pytest.raises(ValueError):
        await device.set_off_speed(11)

    await device.set_calibration(-4)  # °F, with its °C twin
    assert written(connection["send"])[-1] == [0x24, 3, 0xFC, 0xFE, 0]
    await device.set_transition(4)
    assert written(connection["send"])[-1] == [0x22, 3, 4, 2, 0]

    await device.set_temperature_unit(True)
    assert written(connection["send"])[-1] == [0x20, 1, 1]
    await device.set_calibration(2)  # now °C
    assert written(connection["send"])[-1] == [0x24, 3, 4, 2, 0]
    assert (device.state.calibration_f, device.state.calibration_c) == (4, 2)
    await device.set_temperature_unit(False)
    assert written(connection["send"])[-1] == [0x20, 1, 0]


async def test_display(device: ACInfinityDevice, connection: dict[str, AsyncMock]) -> None:
    assert device.display_on is None
    assert device.display_brightness_level is None
    await device.set_display(False)
    assert written(connection["send"])[-1] == [0x21, 2, 0xA3, 0]
    await device.set_display_brightness_level(2)
    assert written(connection["send"])[-1] == [0x21, 2, 0x02, 1]
    assert device.display_on
    assert device.display_brightness_level == 2
    with pytest.raises(ValueError):
        await device.set_display_brightness_level(6)


async def test_auto_triggers_read_the_vent_first(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    """A trigger change rewrites the whole key, so the other trigger is read first."""
    triggers = reply({0x13: bytes([0x08, 85, 29, 60, 16, 0, 0])})
    connection["send"].side_effect = [reply({0x10: b"\x02"}), triggers] + [None] * 20
    await device.set_auto_high(90)
    assert written(connection["send"])[-1] == [
        0x13, 7, 0x08, 90, 32, 60, 16, 0, 0, 0x10, 1, WORK_TYPE_ON,
    ]
    # Already known, so no second read.
    calls = connection["send"].await_count
    await device.set_auto_low(55)
    assert connection["send"].await_count == calls + 3  # the write and its read back
    assert written(connection["send"])[-1][5:7] == [55, 13]
    await device.set_auto_high_enabled(False)
    await device.set_auto_low_enabled(True)
    assert written(connection["send"])[-1][2] == 0x04


async def test_auto_trigger_defaults_when_unread(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    """A vent that reads back nothing still gets a full, valid 0x13 write."""
    device.update_state(auto_high_f=0)
    await device.set_auto_low_enabled(True)
    assert written(connection["send"])[-1] == [
        0x13, 7, 0x04, 194, 90, 32, 0, 0, 0, 0x10, 1, WORK_TYPE_OFF,
    ]


async def test_read_back_decodes_settings(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    connection["send"].side_effect = [
        reply({0x10: b"\x03", 0x02: bytes([0, 0x08, 0x66, 0, 0]), 0x03: bytes([0, 0x16])}),
        reply(
            {
                0x20: b"\x01",
                0x21: bytes([0x02, 0]),
                0x22: bytes([4, 2, 0]),
                0x24: bytes([0xFC, 0xFE, 0]),
                0x11: b"\x01",
                0x12: b"\x07",
                0x13: bytes([0x0C, 0, 0, 0, 0, 0, 0]),  # not loaded yet
            }
        ),
        reply({0x13: bytes([0x0C, 80, 27, 60, 16, 0, 0])}),
    ]
    callback = MagicMock()
    device.register_callback(callback)
    await device.refresh_settings()

    state = device.state
    assert state.work_type == WORK_TYPE_AUTO
    assert state.tmp == 21.5
    assert state.current_speed == 6
    assert state.fan == 6  # Auto shows what it runs at
    assert state.level_off == 1
    assert state.level_on == 7
    assert state.unit_celsius is True
    assert (state.display_brightness, state.display_on) == (0x02, False)
    assert (state.transition_f, state.transition_c) == (4, 2)
    assert (state.calibration_f, state.calibration_c) == (-4, -2)
    assert (state.auto_high_on, state.auto_low_on) == (True, True)
    assert (state.auto_high_f, state.auto_low_f) == (80, 60)
    callback.assert_called_with(state, CallbackType.UPDATE_RESPONSE)


@pytest.mark.parametrize(
    ("work_type", "fan"), [(WORK_TYPE_OFF, 0), (WORK_TYPE_ON, 7)]
)
async def test_read_back_speed_by_mode(
    device: ACInfinityDevice, connection: dict[str, AsyncMock], work_type: int, fan: int
) -> None:
    connection["send"].side_effect = [
        reply({0x10: bytes([work_type]), 0x03: bytes([0, 0x02])}),
        reply({0x12: b"\x07"}),
    ]
    await device.refresh_settings()
    assert device.state.fan == fan


async def test_refresh_settings_errors(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    connection["connect"].side_effect = BleakError("out of range")
    with pytest.raises(HomeAssistantError) as err:
        await device.refresh_settings()
    assert err.value.translation_key == "refresh_connect_failed"

    connection["connect"].side_effect = None
    connection["send"].side_effect = TimeoutError
    with pytest.raises(HomeAssistantError) as err:
        await device.refresh_settings()
    assert err.value.translation_key == "refresh_read_failed"


async def test_failed_command_raises(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    connection["connect"].side_effect = BleakError("out of range")
    with pytest.raises(HomeAssistantError) as err:
        await device.set_speed(3)
    assert err.value.translation_key == "command_failed"
    assert err.value.translation_placeholders["name"] == "AirTap"
    connection["disconnect"].assert_awaited()


async def test_newer_command_replaces_a_waiting_one(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    """Commands of one kind that queue up behind a slow one only send the newest."""
    release = asyncio.Event()

    async def slow(command: bytes) -> None:
        if command[9] == 3 and payload(command)[0] == 0x11:
            await release.wait()

    connection["send"].side_effect = slow
    first = asyncio.create_task(device.set_off_speed(1))
    await asyncio.sleep(0)
    queued = [
        asyncio.create_task(device.turn_on()),
        asyncio.create_task(device.turn_off()),
        asyncio.create_task(device.set_auto_mode()),
        asyncio.create_task(device.set_speed(2)),
        asyncio.create_task(device.set_speed(4)),
    ]
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(first, *queued)
    assert written(connection["send"]) == [[0x11, 1, 1], [0x10, 1, 2, 0x12, 1, 4]]
    assert device.speed == 4


async def test_command_turn_stops_the_idle_timer(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    timer = MagicMock()
    device._disconnect_timer = timer
    await device.set_off_speed(2)
    timer.cancel.assert_called_once()
    assert device._disconnect_timer is None


async def test_stop_cancels_the_idle_timer() -> None:
    device = ACInfinityDevice(ble_device(), DeviceInfoEx(type=6, name="AirTap", version=1))
    timer = MagicMock()
    device._disconnect_timer = timer
    await device.stop()
    timer.cancel.assert_called_once()
    await device.stop()


async def test_notifications(device: ACInfinityDevice) -> None:
    callback = MagicMock()
    device.register_callback(callback)
    future: asyncio.Future[bytearray] = asyncio.get_running_loop().create_future()
    device._notify_future = future

    # A status push doesn't answer a waiting read.
    status = bytearray(b"\x1e\xff\x09\x02\x03\x0c\x00\x00\x08\x66\x00\x00\x00\x00\x27\x10\x00\xa2")
    device._notification_handler(1, status)
    assert not future.done()
    assert device.temperature == 21.5
    callback.assert_called_once_with(device.state, CallbackType.NOTIFICATION)

    device._notification_handler(1, bytearray(b"\xa5\x00"))
    assert future.result() == bytearray(b"\xa5\x00")

    callback.reset_mock()
    device._notification_handler(MagicMock(handle=5), bytearray(b"\x00\x01"))
    callback.assert_not_called()


async def test_advertisement_speed(device: ACInfinityDevice) -> None:
    info = service_info(data=manufacturer_data(fan=4, tmp=2300))
    device.set_ble_device_and_advertisement_data(info.device, info.advertisement, use_speed=False)
    assert device.temperature == 23.0
    assert device.state.current_speed is None

    device.update_state(work_type=WORK_TYPE_ON)
    device.set_ble_device_and_advertisement_data(info.device, info.advertisement)
    assert device.state.current_speed == 4
    assert (device.speed, device.state.level_on) == (4, 4)

    # Off mode: the advertised speed is the off speed, so the fan stays off.
    device.update_state(work_type=WORK_TYPE_OFF, fan=0)
    device.set_ble_device_and_advertisement_data(info.device, info.advertisement)
    assert device.speed == 0


async def test_restore_fan_state(device: ACInfinityDevice) -> None:
    device.restore_fan_state(True, None, auto=True)
    assert (device.state.work_type, device.speed) == (WORK_TYPE_AUTO, 0)
    device.restore_fan_state(True, 6)
    assert (device.state.work_type, device.speed, device.state.level_on) == (WORK_TYPE_ON, 6, 6)
    device.restore_fan_state(True, None)
    assert device.speed == 6
    device.restore_fan_state(False, None)
    assert (device.state.work_type, device.speed) == (WORK_TYPE_OFF, 0)


@pytest.mark.parametrize(("resolved", "level"), [(True, "debug"), (False, "warning")])
async def test_resolve_characteristics_logs_gatt_table(
    device: ACInfinityDevice, resolved: bool, level: str
) -> None:
    char = MagicMock(uuid="ff01", handle=12, properties=["write"])
    services = [MagicMock(uuid="ff00", characteristics=[char])]
    with (
        patch(
            "ac_infinity_ble.device.ACInfinityController._resolve_characteristics",
            return_value=resolved,
        ),
        patch("custom_components.ac_infinity_airtap_ble.device._LOGGER") as logger,
    ):
        assert device._resolve_characteristics(services) is resolved  # type: ignore[arg-type]
    getattr(logger, level).assert_called_once()
    assert "ff01 (handle 12, write)" in getattr(logger, level).call_args.args[-1]


def _update_reply(data: bytes | None) -> Callable[..., Any]:
    return AsyncMock(return_value=data)


@pytest.mark.parametrize(
    "data",
    [
        bytes(12) + bytes([2, 0, 0, 1, 0, 0, 7]) + bytes(9),  # a settings reply
        b"\x1e\xff" + bytes(6) + b"\x08\x66" + bytes(8),  # a status frame
        b"\x01\x02",  # nothing we know
        None,
    ],
)
async def test_update(
    device: ACInfinityDevice, connection: dict[str, AsyncMock], data: bytes | None
) -> None:
    connection["send"].return_value = data
    with patch("custom_components.ac_infinity_airtap_ble.device.asyncio.sleep"):
        await device.update()
    connection["disconnect"].assert_awaited_once()
    if data and len(data) >= 28:
        assert (device.state.work_type, device.state.level_off, device.state.level_on) == (2, 1, 7)


async def test_update_failures_are_logged(
    device: ACInfinityDevice, connection: dict[str, AsyncMock]
) -> None:
    with patch("custom_components.ac_infinity_airtap_ble.device._LOGGER") as logger:
        connection["connect"].side_effect = BleakError("no slot")
        with pytest.raises(BleakError):
            await device.update()
        assert "connect" in logger.warning.call_args.args

        connection["connect"].side_effect = None
        connection["send"].side_effect = TimeoutError
        with pytest.raises(TimeoutError):
            await device.update()
        assert "model query" in logger.warning.call_args.args
