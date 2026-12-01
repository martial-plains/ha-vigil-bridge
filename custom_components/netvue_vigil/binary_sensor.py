# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .entity import NetvueEntity

D = EntityCategory.DIAGNOSTIC
SENSORS = (
    BinarySensorEntityDescription(key="online", name="Online", device_class=BinarySensorDeviceClass.CONNECTIVITY,
                                  entity_category=D),
    BinarySensorEntityDescription(key="sleeping", name="Sleeping", entity_category=D),
    BinarySensorEntityDescription(key="motion_on", name="Motion detection", entity_category=D),
    BinarySensorEntityDescription(key="motion_pir", name="PIR sensor", entity_category=D),
    BinarySensorEntityDescription(key="status_light", name="Status light", entity_category=D),
    BinarySensorEntityDescription(key="startup_tone", name="Startup tone", entity_category=D),
    BinarySensorEntityDescription(key="flip", name="Image flipped", entity_category=D),
    BinarySensorEntityDescription(key="motion_bd", name="Motion option bd (meaning unconfirmed)",
                                  entity_category=D, entity_registry_enabled_default=False),
    BinarySensorEntityDescription(key="storage_available", name="SD card usable", entity_category=D),
)


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data.coordinator
    add(NetvueBinary(coordinator, d, desc) for d in coordinator.devices for desc in SENSORS)


class NetvueBinary(NetvueEntity, BinarySensorEntity):
    def __init__(self, coordinator, device: dict, description: BinarySensorEntityDescription) -> None:
        super().__init__(coordinator, device)
        self.entity_description = description
        self._attr_unique_id = f"{self._serial}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        value = self.status.get(self.entity_description.key)
        return None if value is None else bool(value)
