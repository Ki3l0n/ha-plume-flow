"""Plume Flow 2 air quality monitor over Bluetooth."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .coordinator import FlowCoordinator

PLATFORMS = [Platform.SENSOR]

type FlowConfigEntry = ConfigEntry[FlowCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: FlowConfigEntry) -> bool:
    coordinator = FlowCoordinator(hass, entry, entry.data[CONF_ADDRESS])
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FlowConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
