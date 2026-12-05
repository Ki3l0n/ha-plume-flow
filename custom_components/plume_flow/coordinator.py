"""Polling coordinator: connect, authenticate, read the live registers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import math
import struct

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    establish_connection,
)

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    ACK_WAIT,
    AUTH_KEY,
    CMD_ACTIVATE,
    DOMAIN,
    MEAS_FIELDS,
    UPDATE_INTERVAL,
    UUID_AUTH,
    UUID_BATTERY,
    UUID_COMMAND,
    UUID_LIVE_AUX1,
    UUID_LIVE_AUX3,
    UUID_LIVE_MEAS,
)

_LOGGER = logging.getLogger(__name__)


def _floats(data: bytes) -> list[float]:
    out: list[float] = []
    for off in range(0, len(data) - 3, 4):
        (v,) = struct.unpack_from("<f", data, off)
        out.append(round(v, 2) if not (math.isnan(v) or math.isinf(v)) else 0.0)
    return out


@dataclass
class FlowData:
    """One snapshot read from the device."""

    meas: list[float] = field(default_factory=list)
    aux1: list[float] = field(default_factory=list)
    aux3: list[float] = field(default_factory=list)
    battery: int | None = None

    def value(self, key: str) -> float | None:
        idx = MEAS_FIELDS[key]
        if idx < len(self.meas):
            v = self.meas[idx]
            if v >= 0:
                return v
        return None

    def raw_attributes(self) -> dict[str, float]:
        attrs: dict[str, float] = {}
        for i, v in enumerate(self.meas):
            attrs[f"meas_{i}"] = v
        for i, v in enumerate(self.aux1):
            attrs[f"aux1_{i}"] = v
        for i, v in enumerate(self.aux3):
            attrs[f"aux3_{i}"] = v
        return attrs


class FlowCoordinator(DataUpdateCoordinator[FlowData]):
    """Read the Flow 2 over any connectable adapter or ESPHome proxy."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, address: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{address}",
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
        )
        self.address = address

    async def _async_update_data(self) -> FlowData:
        ble_device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if ble_device is None:
            raise UpdateFailed(
                f"Flow {self.address} is not in range of any connectable "
                "Bluetooth adapter or active proxy"
            )
        try:
            return await self._poll(ble_device)
        except (BleakError, TimeoutError) as err:
            raise UpdateFailed(f"Error talking to Flow {self.address}: {err}") from err

    async def _poll(self, ble_device: BLEDevice) -> FlowData:
        client = await establish_connection(
            BleakClientWithServiceCache,
            ble_device,
            ble_device.name or self.address,
            max_attempts=3,
        )
        loop = asyncio.get_running_loop()
        ack: asyncio.Future[bytes] = loop.create_future()

        def _on_ack(_char, data: bytearray) -> None:
            _LOGGER.debug("Flow %s command ack: %s", self.address, data.hex())
            if not ack.done():
                ack.set_result(bytes(data))

        try:
            await client.write_gatt_char(UUID_AUTH, AUTH_KEY, response=True)

            # Ask the device to refresh its registers. It replies on the same
            # characteristic via indicate; wait for that before reading.
            try:
                await client.start_notify(UUID_COMMAND, _on_ack)
                await client.write_gatt_char(UUID_COMMAND, CMD_ACTIVATE, response=True)
                await asyncio.wait_for(ack, ACK_WAIT)
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("Flow activate step skipped/failed: %s", err)

            meas = _floats(await client.read_gatt_char(UUID_LIVE_MEAS))
            aux1 = _floats(await client.read_gatt_char(UUID_LIVE_AUX1))
            aux3 = _floats(await client.read_gatt_char(UUID_LIVE_AUX3))
            _LOGGER.debug("Flow meas=%s aux1=%s aux3=%s", meas, aux1, aux3)

            battery: int | None = None
            try:
                battery = int((await client.read_gatt_char(UUID_BATTERY))[0])
            except (BleakError, IndexError) as err:
                _LOGGER.debug("Battery read failed: %s", err)

            try:
                await client.stop_notify(UUID_COMMAND)
            except BleakError:
                pass
        finally:
            await client.disconnect()

        if not any(meas):
            raise UpdateFailed("Read the device but all live values were zero")

        return FlowData(meas=meas, aux1=aux1, aux3=aux3, battery=battery)
