"""Polling coordinator: pull the newest record from the device log stream."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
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

from homeassistant.util import dt as dt_util

from .calibration import CALIBRATION
from .const import (
    ACK_WAIT,
    AQI_BANDS,
    AUTH_KEY,
    CMD_ACTIVATE,
    CMD_PREPARE,
    CMD_READ_PAGE,
    DOMAIN,
    IDLE_GAP,
    PAGE_ATTEMPTS,
    PAGE_TIMEOUT,
    RECORD_CHANNELS,
    TS_MAX,
    TS_MIN,
    UPDATE_INTERVAL,
    UUID_AUTH,
    UUID_BATTERY,
    UUID_COMMAND,
    UUID_DATA,
)

_LOGGER = logging.getLogger(__name__)

# Channels that make a per-minute record "complete" enough to use.
_MAIN = (1, 2, 3, 4)


def parse_records(buf: bytes) -> dict[int, dict[int, float]]:
    """Decode the log byte stream into {timestamp: {channel: value}}."""
    recs: dict[int, dict[int, float]] = {}
    i, n = 0, len(buf)
    while i + 9 <= n:
        chan = buf[i]
        if chan in RECORD_CHANNELS:
            ts = struct.unpack_from("<I", buf, i + 1)[0]
            if TS_MIN <= ts <= TS_MAX:
                (val,) = struct.unpack_from("<f", buf, i + 5)
                if val == val and abs(val) < 1e6:  # not NaN/inf, sane range
                    recs.setdefault(ts, {})[chan] = round(val, 2)
        i += 1
    return recs


def newest_record(buf: bytes) -> tuple[int, dict[int, float]] | None:
    recs = parse_records(buf)
    if not recs:
        return None
    for ts in sorted(recs, reverse=True):
        if all(c in recs[ts] for c in _MAIN):
            return ts, recs[ts]
    ts = max(recs)
    return ts, recs[ts]


@dataclass
class FlowData:
    """Latest decoded snapshot."""

    channels: dict[int, float] = field(default_factory=dict)
    device_ts: int | None = None
    battery: int | None = None

    def pollutant(self, key: str) -> float | None:
        cal = CALIBRATION.get(key)
        if cal is None:
            return None
        return cal.apply(self.channels)

    def aqi(self) -> int | None:
        vals = [self.pollutant(k) for k in ("pm25", "pm10", "no2", "voc")]
        vals = [v for v in vals if v is not None]
        return round(max(vals)) if vals else None

    def aqi_category(self) -> str | None:
        value = self.aqi()
        if value is None:
            return None
        for threshold, name in AQI_BANDS:
            if value <= threshold:
                return name
        return "excessive"

    def raw_attributes(self) -> dict[str, float | int]:
        attrs: dict[str, float | int] = {
            f"channel_{c}": v for c, v in sorted(self.channels.items())
        }
        if self.device_ts is not None:
            attrs["device_timestamp"] = self.device_ts
        return attrs


class FlowCoordinator(DataUpdateCoordinator[FlowData]):
    """Pull the latest measurement from a Flow 2 over BLE / an ESPHome proxy."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, address: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{address}",
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
        )
        self.address = address
        self.last_ok: datetime | None = None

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
        acks: asyncio.Queue[bytes] = asyncio.Queue()
        chunks: list[bytes] = []
        last_data = loop.time()

        def on_cmd(_char, data: bytearray) -> None:
            acks.put_nowait(bytes(data))

        def on_data(_char, data: bytearray) -> None:
            nonlocal last_data
            chunks.append(bytes(data))
            last_data = loop.time()

        async def wait_ack() -> None:
            try:
                data = await asyncio.wait_for(acks.get(), ACK_WAIT)
                _LOGGER.debug("Flow ack: %s", data.hex())
            except TimeoutError:
                _LOGGER.debug("Flow: no ack (continuing)")

        try:
            await client.write_gatt_char(UUID_AUTH, AUTH_KEY, response=True)
            await client.start_notify(UUID_COMMAND, on_cmd)
            await client.start_notify(UUID_DATA, on_data)

            # The phone app can leave the device's log cursor exhausted, so the
            # first page may come back empty. Re-run the sequence a few times.
            for attempt in range(PAGE_ATTEMPTS):
                chunks.clear()
                await client.write_gatt_char(UUID_COMMAND, CMD_ACTIVATE, response=True)
                await wait_ack()
                await client.write_gatt_char(UUID_COMMAND, CMD_PREPARE, response=True)
                await wait_ack()
                await client.write_gatt_char(UUID_COMMAND, CMD_READ_PAGE, response=True)

                deadline = loop.time() + PAGE_TIMEOUT
                while loop.time() < deadline:
                    await asyncio.sleep(0.3)
                    if chunks and (loop.time() - last_data) > IDLE_GAP:
                        break

                if newest_record(b"".join(chunks)) is not None:
                    break
                _LOGGER.debug(
                    "Flow: empty page on attempt %d/%d", attempt + 1, PAGE_ATTEMPTS
                )
                await asyncio.sleep(1.0)

            battery: int | None = None
            try:
                battery = int((await client.read_gatt_char(UUID_BATTERY))[0])
            except (BleakError, IndexError) as err:
                _LOGGER.debug("Battery read failed: %s", err)

            for uuid in (UUID_DATA, UUID_COMMAND):
                try:
                    await client.stop_notify(uuid)
                except BleakError:
                    pass
        finally:
            await client.disconnect()

        buf = b"".join(chunks)
        _LOGGER.debug("Flow collected %d bytes in first page", len(buf))
        result = newest_record(buf)
        if result is None:
            raise UpdateFailed(
                f"Connected and started the stream but decoded no records "
                f"({len(buf)} bytes received)"
            )
        ts, channels = result
        _LOGGER.debug("Flow newest record ts=%s channels=%s", ts, channels)
        self.last_ok = dt_util.utcnow()
        return FlowData(channels=channels, device_ts=ts, battery=battery)
