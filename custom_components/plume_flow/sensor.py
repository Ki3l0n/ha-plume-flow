"""Sensors for Plume Flow 2."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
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
from .coordinator import FlowCoordinator, FlowData

UG = CONCENTRATION_MICROGRAMS_PER_CUBIC_METER


@dataclass(frozen=True, kw_only=True)
class FlowSensor(SensorEntityDescription):
    """Describes a Plume Flow sensor and how to pull its value."""

    getter: Callable[[FlowData], float | int | None]


SENSORS: tuple[FlowSensor, ...] = (
    FlowSensor(
        key="pm25",
        translation_key="pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.value("pm25"),
    ),
    FlowSensor(
        key="pm10",
        translation_key="pm10",
        device_class=SensorDeviceClass.PM10,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.value("pm10"),
    ),
    FlowSensor(
        key="pm1",
        translation_key="pm1",
        device_class=SensorDeviceClass.PM1,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.value("pm1"),
    ),
    FlowSensor(
        key="no2",
        translation_key="no2",
        device_class=SensorDeviceClass.NITROGEN_DIOXIDE,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.value("no2"),
    ),
    FlowSensor(
        key="voc",
        translation_key="voc",
        device_class=SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.value("voc"),
    ),
    FlowSensor(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        getter=lambda d: d.battery,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlowConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        FlowValueSensor(coordinator, desc) for desc in SENSORS
    ]
    entities.append(FlowRawSensor(coordinator))
    async_add_entities(entities)


def _device_info(address: str) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, address)},
        connections={(CONNECTION_BLUETOOTH, address)},
        manufacturer="Plume Labs",
        model="Flow 2",
        name="Plume Flow",
    )


class FlowValueSensor(CoordinatorEntity[FlowCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: FlowCoordinator, description: FlowSensor) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_device_info = _device_info(coordinator.address)

    @property
    def native_value(self) -> float | int | None:
        return self.entity_description.getter(self.coordinator.data)


class FlowRawSensor(CoordinatorEntity[FlowCoordinator], SensorEntity):
    """Diagnostic sensor exposing every raw register float as attributes.

    Use it to confirm which index maps to which pollutant: read the app's
    live values and compare with the meas_0..meas_5 attributes here.
    """

    _attr_has_entity_name = True
    _attr_name = "Raw registers"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:code-brackets"

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_raw"
        self._attr_device_info = _device_info(coordinator.address)

    @property
    def native_value(self) -> str:
        return ",".join(str(v) for v in self.coordinator.data.meas)

    @property
    def extra_state_attributes(self) -> dict[str, float]:
        return self.coordinator.data.raw_attributes()
