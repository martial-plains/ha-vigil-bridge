# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Setting sliders. Experimental and disabled by default; they update the camera's cloud shadow."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .entity import NetvueEntity
from .netvue_client import NetvueError

NUMBERS = (
    ("speaker_volume", "Speaker volume control", "want_speaker_volume", lambda v: {"speakerVolume": v}, PERCENTAGE),
    ("motion_sensitivity", "Motion sensitivity control", "want_motion_sensitivity",
     lambda v: {"motion": {"sensitivity": v}}, None),
)


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data.coordinator
    add(NetvueNumber(coordinator, d, *n) for d in coordinator.devices for n in NUMBERS)


class NetvueNumber(NetvueEntity, NumberEntity):
    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator, device, key, name, want, build, unit) -> None:
        super().__init__(coordinator, device)
        self._device_for_write = device
        self._want = want
        self._build = build
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_unique_id = f"{self._serial}_{key}_control"

    @property
    def native_value(self) -> float | None:
        return self.status.get(self._want)

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.coordinator.client.set_desired(self._device_for_write, self._build(int(value)))
        except NetvueError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
