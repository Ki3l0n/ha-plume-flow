"""Sensors for Plume Flow 2."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
    PERCENTAGE,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FlowConfigEntry
from .const import DOMAIN
from .coordinator import FlowCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: FlowConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities([FlowPM25(c), FlowBattery(c), FlowRawPacket(c)])


class FlowEntity(CoordinatorEntity[FlowCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: FlowCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.address)},
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            manufacturer="Plume Labs",
            model="Flow 2",
            name="Plume Flow",
        )


class FlowPM25(FlowEntity):
    _attr_device_class = SensorDeviceClass.PM25
    _attr_native_unit_of_measurement = CONCENTRATION_MICROGRAMS_PER_CUBIC_METER
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator, "pm25")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.pm25


class FlowBattery(FlowEntity):
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator, "battery")

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.battery


class FlowRawPacket(FlowEntity):
    """Raw live packet; attributes decode every offset so the unknown fields
    (PM1, PM10, NO2, VOC, AQI…) can be matched against the Flow app."""

    _attr_name = "Raw live packet"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:code-brackets"

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator, "raw")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.packet.hex()

    @property
    def extra_state_attributes(self) -> dict:
        return self.coordinator.data.candidates()
