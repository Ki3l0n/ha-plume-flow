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
    PERCENTAGE,
    EntityCategory,
    UnitOfDensity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FlowConfigEntry
from homeassistant.util import dt as dt_util

from .const import AQI_CATEGORIES, AVAILABLE_GRACE, DOMAIN
from .coordinator import FlowCoordinator, FlowData

UG = UnitOfDensity.MICROGRAMS_PER_CUBIC_METER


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
        getter=lambda d: d.pollutant("pm25"),
    ),
    FlowSensor(
        key="pm10",
        translation_key="pm10",
        device_class=SensorDeviceClass.PM10,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.pollutant("pm10"),
    ),
    FlowSensor(
        key="no2",
        translation_key="no2",
        device_class=SensorDeviceClass.NITROGEN_DIOXIDE,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.pollutant("no2"),
    ),
    FlowSensor(
        key="voc",
        translation_key="voc",
        device_class=SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS,
        native_unit_of_measurement=UG,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.pollutant("voc"),
    ),
    FlowSensor(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        getter=lambda d: d.battery,
    ),
    FlowSensor(
        key="aqi",
        translation_key="aqi",
        device_class=SensorDeviceClass.AQI,
        state_class=SensorStateClass.MEASUREMENT,
        getter=lambda d: d.aqi(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlowConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        FlowValueSensor(coordinator, desc) for desc in SENSORS
    ]
    entities.append(FlowCategorySensor(coordinator))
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


class FlowBaseSensor(CoordinatorEntity[FlowCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = _device_info(coordinator.address)

    @property
    def available(self) -> bool:
        """Stay available through brief outages if we have a recent reading."""
        if self.coordinator.data is None:
            return False
        if self.coordinator.last_update_success:
            return True
        last = self.coordinator.last_ok
        if last is None:
            return False
        return (dt_util.utcnow() - last).total_seconds() < AVAILABLE_GRACE


class FlowValueSensor(FlowBaseSensor):
    def __init__(self, coordinator: FlowCoordinator, description: FlowSensor) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"

    @property
    def native_value(self) -> float | int | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.getter(self.coordinator.data)


class FlowCategorySensor(FlowBaseSensor):
    """Overall air-quality band, like the app's Low/Moderate/High label."""

    _attr_translation_key = "air_quality"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(AQI_CATEGORIES)

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_air_quality"

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.aqi_category()


class FlowRawSensor(FlowBaseSensor):
    """Diagnostic sensor exposing every raw channel as attributes.

    Use it to confirm the pollutant mapping: compare the app's live values
    with channel_1..channel_4 here (1=NO2, 2=PM2.5, 3=VOC, 4=PM10).
    """

    _attr_name = "Raw channels"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:code-brackets"

    def __init__(self, coordinator: FlowCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_raw"

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return ",".join(
            f"{c}:{v}" for c, v in sorted(self.coordinator.data.channels.items())
        )

    @property
    def extra_state_attributes(self) -> dict[str, float | int]:
        if self.coordinator.data is None:
            return {}
        return self.coordinator.data.raw_attributes()
