"""Sensors for an Emerald Electricity Advisor."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EmeraldCoordinator, EmeraldState


@dataclass(frozen=True, kw_only=True)
class EmeraldSensorDescription(SensorEntityDescription):
    """Describe an Emerald sensor."""

    value_fn: Callable[[EmeraldState], float | int | datetime | None]


SENSORS: tuple[EmeraldSensorDescription, ...] = (
    EmeraldSensorDescription(
        key="power",
        translation_key="power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=0,
        value_fn=lambda state: state.power_w,
    ),
    EmeraldSensorDescription(
        key="energy",
        translation_key="energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_fn=lambda state: state.energy_kwh,
    ),
    EmeraldSensorDescription(
        key="daily_energy",
        translation_key="daily_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_fn=lambda state: state.daily_energy_kwh,
    ),
    EmeraldSensorDescription(
        key="battery",
        translation_key="battery",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_registry_enabled_default=True,
        value_fn=lambda state: state.battery_percent,
    ),
    EmeraldSensorDescription(
        key="last_sample",
        translation_key="last_sample",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda state: state.sample_time,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Emerald sensors."""
    coordinator: EmeraldCoordinator = entry.runtime_data
    async_add_entities(
        EmeraldSensor(coordinator, entry, description) for description in SENSORS
    )


class EmeraldSensor(CoordinatorEntity[EmeraldCoordinator], SensorEntity):
    """A sensor backed by the Emerald coordinator."""

    entity_description: EmeraldSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EmeraldCoordinator,
        entry: ConfigEntry,
        description: EmeraldSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.address)},
            connections={("bluetooth", coordinator.address)},
            name=entry.title,
            manufacturer="Emerald",
            model="Electricity Advisor",
        )

    @property
    def native_value(self) -> float | int | datetime | None:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def available(self) -> bool:
        """Return whether the device is connected and this value exists."""
        return bool(
            self.coordinator.data.connected
            and self.entity_description.value_fn(self.coordinator.data) is not None
        )
