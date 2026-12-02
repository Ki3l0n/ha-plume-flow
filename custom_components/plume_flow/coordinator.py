"""Polling coordinator: connect, authenticate, read one live packet, disconnect."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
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
    AUTH_KEY,
    CMD_ACTIVATE,
    DOMAIN,
    LIVE_ATTEMPTS,
    LIVE_PACKET_SIZE,
    LIVE_WAIT,
    PM25_OFFSET,
    UPDATE_INTERVAL,
    UUID_AUTH,
    UUID_BATTERY,
    UUID_COMMAND,
    UUID_DATA,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class FlowData:
    """One snapshot from the device."""

    packet: bytes
    battery: int | None

    @property
    def pm25(self) -> float | None:
        (value,) = struct.unpack_from("<f", self.packet, PM25_OFFSET)
        if math.isnan(value) or math.isinf(value) or value < 0:
            return None
        return round(value, 1)

    def candidates(self) -> dict[str, float | int]:
        """Every plausible field interpretation, to help map the unknown bytes."""
        out: dict[str, float | int] = {}
        for off in range(0, LIVE_PACKET_SIZE - 3, 4):
            (f,) = struct.unpack_from("<f", self.packet, off)
            if not (math.isnan(f) or math.isinf(f)):
                out[f"f32_{off:02d}"] = round(f, 3)
        for off in range(0, LIVE_PACKET_SIZE - 1, 2):
            out[f"u16_{off:02d}"] = struct.unpack_from("<H", self.packet, off)[0]
        return out


class FlowCoordinator(DataUpdateCoordinator[FlowData]):
    """Fetch data from a Flow 2 over any connectable adapter or ESPHome proxy."""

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
        live: asyncio.Future[bytes] = loop.create_future()

        def _on_notify(_char, data: bytearray) -> None:
            _LOGGER.debug("Flow %s notify (%d bytes): %s", self.address, len(data), data.hex())
            if len(data) == LIVE_PACKET_SIZE and not live.done():
                live.set_result(bytes(data))

        try:
            await client.write_gatt_char(UUID_AUTH, AUTH_KEY, response=True)
            await client.start_notify(UUID_DATA, _on_notify)

            packet: bytes | None = None
            for _ in range(LIVE_ATTEMPTS):
                await client.write_gatt_char(UUID_COMMAND, CMD_ACTIVATE, response=True)
                try:
                    packet = await asyncio.wait_for(asyncio.shield(live), LIVE_WAIT)
                    break
                except TimeoutError:
                    continue
            if packet is None:
                raise UpdateFailed("Connected and authenticated, but no live packet arrived")

            battery: int | None = None
            try:
                battery = int((await client.read_gatt_char(UUID_BATTERY))[0])
            except (BleakError, IndexError) as err:
                _LOGGER.debug("Battery read failed: %s", err)

            try:
                await client.stop_notify(UUID_DATA)
            except BleakError:
                pass
        finally:
            await client.disconnect()

        return FlowData(packet=packet, battery=battery)
