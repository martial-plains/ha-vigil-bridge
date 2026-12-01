# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .entity import NetvueEntity


Desc = SensorEntityDescription


SENSORS = (
    Desc(key="wifi_signal", name="Wi-Fi signal", device_class=SensorDeviceClass.SIGNAL_STRENGTH,
         native_unit_of_measurement="dBm", state_class=SensorStateClass.MEASUREMENT,
         entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="wifi_noise", name="Wi-Fi noise", native_unit_of_measurement="dBm",
         state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
         entity_registry_enabled_default=False),
    Desc(key="firmware", name="Firmware", entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="upgrade_state", name="Upgrade state", entity_category=EntityCategory.DIAGNOSTIC,
         entity_registry_enabled_default=False),
    Desc(key="speaker_volume", name="Speaker volume", native_unit_of_measurement=PERCENTAGE,
         entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="light_brightness", name="Light brightness", native_unit_of_measurement=PERCENTAGE,
         entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="motion_sensitivity", name="Motion sensitivity", entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="night_vision_mode", name="Night vision mode", entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="storage_status", name="Storage status", entity_category=EntityCategory.DIAGNOSTIC,
         entity_registry_enabled_default=False),
)


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data.coordinator
    add(NetvueSensor(coordinator, d, desc) for d in coordinator.devices for desc in SENSORS)


class NetvueSensor(NetvueEntity, SensorEntity):
    def __init__(self, coordinator, device: dict, description: Desc) -> None:
        super().__init__(coordinator, device)
        self.entity_description = description
        self._attr_unique_id = f"{self._serial}_{description.key}"

    @property
    def native_value(self):
        return self.status.get(self.entity_description.key)
