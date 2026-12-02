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
    LIVE_PACKET_SIZE,
    KEEPALIVE,
    LIVE_TOTAL,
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
        seen: dict[str, int] = {}
        subscribed: list[str] = []

        def _make_handler(uuid: str):
            def _on_notify(_char, data: bytearray) -> None:
                seen[uuid] = seen.get(uuid, 0) + 1
                _LOGGER.debug(
                    "Flow %s notify %s (%d bytes): %s",
                    self.address, uuid, len(data), data.hex(),
                )
                if (
                    uuid == UUID_DATA
                    and len(data) == LIVE_PACKET_SIZE
                    and not live.done()
                ):
                    live.set_result(bytes(data))

            return _on_notify

        try:
            self._log_gatt(client)

            await client.write_gatt_char(UUID_AUTH, AUTH_KEY, response=True)

            # Subscribe to the data characteristic first, then (debug aid) to
            # every other notify/indicate characteristic, so nothing is missed.
            for service in client.services:
                for char in service.characteristics:
                    if not {"notify", "indicate"} & set(char.properties):
                        continue
                    uuid = char.uuid.lower()
                    try:
                        await client.start_notify(char, _make_handler(uuid))
                        subscribed.append(uuid)
                    except BleakError as err:
                        _LOGGER.debug("Flow: subscribe %s failed: %s", uuid, err)
            if UUID_DATA not in subscribed:
                raise UpdateFailed(f"Could not subscribe to data characteristic {UUID_DATA}")

            await self._log_readable(client)

            # Live packets may only be emitted once per measurement cycle, so keep
            # the stream alive (as flow-bt does) for up to LIVE_TOTAL seconds.
            packet: bytes | None = None
            deadline = loop.time() + LIVE_TOTAL
            while loop.time() < deadline:
                await client.write_gatt_char(UUID_COMMAND, CMD_ACTIVATE, response=True)
                try:
                    packet = await asyncio.wait_for(asyncio.shield(live), KEEPALIVE)
                    break
                except TimeoutError:
                    continue
            if packet is None:
                detail = ", ".join(f"{u}: {n}" for u, n in seen.items()) or "none at all"
                raise UpdateFailed(
                    "Connected and authenticated, but no live packet arrived "
                    f"(notifications received: {detail})"
                )

            battery: int | None = None
            try:
                battery = int((await client.read_gatt_char(UUID_BATTERY))[0])
            except (BleakError, IndexError) as err:
                _LOGGER.debug("Battery read failed: %s", err)

            for uuid in subscribed:
                try:
                    await client.stop_notify(uuid)
                except BleakError:
                    pass
        finally:
            await client.disconnect()

        return FlowData(packet=packet, battery=battery)

    async def _log_readable(self, client) -> None:
        """Debug aid: log the value of every readable characteristic."""
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        for service in client.services:
            if service.uuid.lower().startswith("0000fe59"):
                continue  # Nordic DFU, leave alone
            for char in service.characteristics:
                if "read" not in char.properties:
                    continue
                try:
                    value = await client.read_gatt_char(char)
                    _LOGGER.debug(
                        "Flow read %s (%d bytes): %s %r",
                        char.uuid, len(value), bytes(value).hex(), bytes(value),
                    )
                except BleakError as err:
                    _LOGGER.debug("Flow read %s failed: %s", char.uuid, err)

    def _log_gatt(self, client) -> None:
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        for service in client.services:
            _LOGGER.debug("Flow GATT service %s", service.uuid)
            for char in service.characteristics:
                _LOGGER.debug(
                    "Flow GATT   char %s handle=%s props=%s",
                    char.uuid, char.handle, ",".join(char.properties),
                )
