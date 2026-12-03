from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import TYPE_CHECKING, Any

from ac_infinity_ble import DeviceInfo
from ac_infinity_ble.const import CallbackType, MANUFACTURER_ID
from bleak.backends.device import BLEDevice
from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.passive_update_coordinator import \
    PassiveBluetoothDataUpdateCoordinator
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .cloud import (
    ID_AI_THRESHOLD,
    PENDING_SECONDS,
    POLL_INTERVAL,
    AcInfinityCloud,
    CloudAuthError,
    CloudError,
    record_params,
)
from .const import DOMAIN
from .device import ACInfinityDevice

if TYPE_CHECKING:
    # models imports this module for the coordinator classes.
    from .models import ACInfinityConfigEntry

DEVICE_STARTUP_TIMEOUT = 30
# Polls in a row the cloud has to refuse the login before a loaded entry asks to sign in
# again. Which refusal codes mean a wrong password isn't known, so one refusal on its own
# could be the cloud having a bad moment.
LOGIN_REFUSALS_BEFORE_REAUTH = 3

_LOGGER = logging.getLogger(__name__)


def device_not_in_account_issue_id(entry: ACInfinityConfigEntry) -> str:
    """The repair issue raised while a Wi-Fi vent is missing from its AC Infinity account."""
    return f"device_not_in_account_{entry.entry_id}"


class ACInfinityDataUpdateCoordinator(PassiveBluetoothDataUpdateCoordinator):
    """Follow the vent's advertisements; never connect just to read it.

    The vent can stop advertising for good after a failed connection attempt,
    until it is power cycled. Polling meant about 70 connections an hour, so
    GATT connections are now only made to carry a user command. Temperature comes
    from the advertisement's manufacturer data. Active scanning is still requested
    because that data arrives in the scan response.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        logger: logging.Logger,
        ble_device: BLEDevice,
        controller: ACInfinityDevice,
    ) -> None:
        super().__init__(
            hass=hass,
            logger=logger,
            address=ble_device.address,
            mode=bluetooth.BluetoothScanningMode.ACTIVE,
            connectable=True,
        )
        self.ble_device = ble_device
        self.controller = controller
        self._device_ready = asyncio.Event()
        self._last_adverts: dict[str, bytes] = {}
        controller.register_callback(self._handle_device_callback)

    @callback
    def _async_handle_bluetooth_event(
        self,
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        """Handle a Bluetooth event."""
        self.logger.debug("%s (%s) received: %s source=%s",
                          self.ble_device.name,
                          self.ble_device.address,
                          service_info.advertisement,
                          service_info.source)
        if not self._available:
            self.logger.info(
                "%s (%s) is reachable over Bluetooth again", self.controller.name, self.address
            )
        # Always keep the freshest BLEDevice for the next command. AC Infinity
        # manufacturer data (2306) is only present in some advertisements; when
        # it is, refresh state from it.
        self.ble_device = service_info.device
        self.controller._ble_device = service_info.device
        data = service_info.advertisement.manufacturer_data.get(MANUFACTURER_ID)
        if data:
            self._handle_manufacturer_data(service_info, data)
        if self.controller.name:
            self._device_ready.set()
        self.logger.debug("%s (%s) state after advertisement: %s",
                          self.ble_device.name,
                          self.ble_device.address,
                          self.controller.state)
        super()._async_handle_bluetooth_event(service_info, change)

    @callback
    def _async_handle_unavailable(
        self, service_info: bluetooth.BluetoothServiceInfoBleak
    ) -> None:
        """Log once when no adapter or proxy that can connect hears the vent any more."""
        if self._available:
            self.logger.info(
                "%s (%s) is unavailable: no Bluetooth adapter or proxy that can connect "
                "has heard it recently",
                self.controller.name,
                self.address,
            )
        super()._async_handle_unavailable(service_info)

    def _handle_manufacturer_data(
        self, service_info: bluetooth.BluetoothServiceInfoBleak, data: bytes
    ) -> None:
        """Take only fresh data from an advertisement.

        A proxy can keep passing on an old copy of this data long after the vent changed
        it, even across a restart: one replayed speed 3 for minutes while the vent ran
        at 4. So a repeat from the same proxy, and a proxy's first copy, aren't trusted.
        The very first copy overall still gives a temperature to start from.
        """
        source = service_info.source
        previous = self._last_adverts.get(source)
        first_overall = not self._last_adverts
        self._last_adverts[source] = data
        if previous == data or (previous is None and not first_overall):
            self.logger.debug(
                "%s: ignoring %s advertisement from %s: %s",
                self.ble_device.address,
                "repeated" if previous == data else "proxy's first",
                source,
                data.hex(),
            )
            return
        self.controller.set_ble_device_and_advertisement_data(
            service_info.device, service_info.advertisement, use_speed=previous is not None
        )

    def _handle_device_callback(self, _state: DeviceInfo, callback_type: CallbackType) -> None:
        """Show values read over a connection, which arrive outside any advertisement."""
        if callback_type == CallbackType.UPDATE_RESPONSE:
            self.async_update_listeners()

    async def async_wait_ready(self) -> bool:
        """Wait for the device to be ready."""
        with contextlib.suppress(asyncio.TimeoutError):
            async with asyncio.timeout(DEVICE_STARTUP_TIMEOUT):
                await self._device_ready.wait()
                return True
        return False


class AirtapCloudCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the account for one AIRTAP.

    data is its devInfoListAll entry (live state). mode and settings hold its mode record and
    device settings, which entities read their settings from.
    """

    config_entry: ACInfinityConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ACInfinityConfigEntry, cloud: AcInfinityCloud, dev_id: str
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{entry.title} (AC Infinity cloud)",
            update_interval=POLL_INTERVAL,
        )
        self.cloud = cloud
        self.dev_id = str(dev_id)
        self._mode: dict[str, Any] = {}
        self._settings: dict[str, Any] = {}
        # Changes sent but maybe not in the cloud's records yet: field -> (value, until).
        # The cloud takes about 20 s to reflect a write, so reads in between are stale.
        self._pending: dict[str, tuple[Any, float]] = {}
        # A write reads the whole record, merges the change in and sends it all back, so
        # two at once (Mode and Cool Trigger from one automation) could each send the
        # other's old value. Mode records carry devSetting too, so one lock covers both.
        self._write_lock = asyncio.Lock()
        self._login_refusals = 0

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            devices = await self.cloud.devices()
        except CloudAuthError as err:
            self._login_refusals += 1
            # At setup nothing has worked yet, so ask right away.
            if self.data is None or self._login_refusals >= LOGIN_REFUSALS_BEFORE_REAUTH:
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN,
                    translation_key="invalid_auth",
                    translation_placeholders={"error": str(err)},
                ) from err
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="login_refused",
                translation_placeholders={"error": str(err)},
            ) from err
        except CloudError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cloud_update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._login_refusals = 0
        device = next((d for d in devices if str(d.get("devId")) == self.dev_id), None)
        issue_id = device_not_in_account_issue_id(self.config_entry)
        if device is None:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="device_not_in_account",
                translation_placeholders={"name": self.config_entry.title},
            )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="device_not_in_account",
                translation_placeholders={"dev_id": self.dev_id},
            )
        ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        # Settings are secondary: keep the last ones if a read fails.
        for attr, read in (("_mode", self.cloud.mode_settings), ("_settings", self.cloud.device_settings)):
            try:
                if (value := await read(self.dev_id)) is not None:
                    setattr(self, attr, value)
            except CloudError as err:
                _LOGGER.debug("%s: reading %s failed: %s", self.name, attr.strip("_"), err)
        return device

    def _pending_values(self) -> dict[str, Any]:
        now = time.monotonic()
        self._pending = {k: v for k, v in self._pending.items() if v[1] > now}
        return {k: v[0] for k, v in self._pending.items()}

    def _remember(self, changes: dict[str, Any]) -> None:
        until = time.monotonic() + PENDING_SECONDS
        self._pending.update({k: (v, until) for k, v in changes.items()})

    @property
    def info(self) -> dict[str, Any]:
        """deviceInfo, with changes the cloud hasn't caught up with yet."""
        info = dict((self.data or {}).get("deviceInfo") or {})
        pending = self._pending_values()
        if "atType" in pending:
            info["curMode"] = pending["atType"]
        if "powerState" in pending:
            info["powerState"] = pending["powerState"]
        return info

    @property
    def mode(self) -> dict[str, Any]:
        """The mode record, devSetting merged over it as the app does, plus pending changes."""
        merged = {k: v for k, v in self._mode.items() if k not in ("devSetting", "devAdvGroups")}
        merged.update({k: v for k, v in (self._mode.get("devSetting") or {}).items() if v is not None})
        merged.update(self._pending_values())
        return merged

    @property
    def settings(self) -> dict[str, Any]:
        """The device settings, plus pending changes."""
        return {**self._settings, **self._pending_values()}

    def mode_value(self, key: str) -> Any:
        return self.mode.get(key)

    async def set_control(self, field_id: int, **changes: Any) -> None:
        """Change a control (power, mode, speed, triggers, vent behaviour), as the app does.

        Reads the mode record fresh, merges devSetting over it, applies the change and sends
        it all back. The cloud reflects the change about 20 s later, so it's shown right away
        and the next poll picks up the vent's own values.
        """
        async with self._write_lock:
            try:
                if (record := await self.cloud.mode_settings(self.dev_id)) is not None:
                    self._mode = record
            except CloudError as err:
                _LOGGER.debug("%s: reading the mode before a write failed: %s", self.name, err)
            merged = {**self.mode, **changes}
            merged.setdefault("devId", self.dev_id)
            merged["port"] = 0
            await self.cloud.write(
                [field_id],
                record_params(
                    merged, skip_clamp="devLtf" if field_id == ID_AI_THRESHOLD else None
                ),
            )
            self._remember(changes)
        self.async_set_updated_data(dict(self.data or {}))

    async def set_setting(self, field_ids: list[int], **changes: Any) -> None:
        """Change a device setting (unit, display, sound, lock, calibration), as the app does.

        Reads the settings fresh and sends them all back with the change.
        """
        async with self._write_lock:
            try:
                if (record := await self.cloud.device_settings(self.dev_id)) is not None:
                    self._settings = record
            except CloudError as err:
                _LOGGER.debug("%s: reading settings before a write failed: %s", self.name, err)
            merged = {**self.settings, **changes}
            merged.setdefault("devId", self.dev_id)
            merged["port"] = 0
            await self.cloud.write(field_ids, record_params(merged))
            self._remember(changes)
        self.async_set_updated_data(dict(self.data or {}))
