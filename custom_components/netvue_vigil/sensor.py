# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .bridge import BridgeError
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
    data = entry.runtime_data
    coordinator = data.coordinator
    entities = [NetvueSensor(coordinator, d, desc) for d in coordinator.devices for desc in SENSORS]
    try:
        streams = {c["name"]: c["stream"] for c in await data.bridge.cameras()}
    except BridgeError:
        streams = {}
    entities.extend(NetvueEventsSensor(coordinator, d) for d in coordinator.devices)
    for d in coordinator.devices:
        stream = streams.get(d.get("deviceName"))
        if stream:
            entities.append(NetvueRtspSensor(coordinator, d, f"rtsp://{data.bridge.rtsp_host}:8554/{stream}"))
    add(entities)


class NetvueSensor(NetvueEntity, SensorEntity):
    def __init__(self, coordinator, device: dict, description: Desc) -> None:
        super().__init__(coordinator, device)
        self.entity_description = description
        self._attr_unique_id = f"{self._serial}_{description.key}"

    @property
    def native_value(self):
        return self.status.get(self.entity_description.key)


class NetvueRtspSensor(NetvueEntity, SensorEntity):
    """The camera's RTSP address, for VLC, Frigate or other players. It only plays while a session is running."""

    _attr_name = "RTSP stream address"
    _attr_icon = "mdi:cctv"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, device: dict, url: str) -> None:
        super().__init__(coordinator, device)
        self._url = url
        self._attr_unique_id = f"{self._serial}_rtsp_url"

    @property
    def native_value(self) -> str:
        return self._url


class NetvueEventsSensor(NetvueEntity, SensorEntity):
    """How many events Netvue lists for the camera in the last 24 hours. New ones also fire a
    `netvue_vigil_event` event with the raw data, for automations."""

    _attr_name = "Events (24 h)"
    _attr_icon = "mdi:bell-ring"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, device: dict) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"{self._serial}_events_24h"

    @property
    def native_value(self) -> int:
        return len(self.coordinator.events.get(self._serial, []))

    @property
    def extra_state_attributes(self) -> dict:
        events = self.coordinator.events.get(self._serial, [])
        return {"latest": events[0]} if events else {}
