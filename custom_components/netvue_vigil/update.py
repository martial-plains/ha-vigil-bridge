# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Shows when a newer firmware exists. Installing is done in the Netvue app; this only reports."""
from __future__ import annotations

from homeassistant.components.update import UpdateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .entity import NetvueEntity


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data.coordinator
    add(NetvueFirmware(coordinator, d) for d in coordinator.devices)


class NetvueFirmware(NetvueEntity, UpdateEntity):
    _attr_name = "Firmware"

    def __init__(self, coordinator, device: dict) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"{self._serial}_firmware_update"

    def _device(self) -> dict:
        return next((d for d in self.coordinator.devices if d["serialNumber"] == self._serial), self._device_data)

    @property
    def installed_version(self) -> str | None:
        return self._device().get("currentFirmware")

    @property
    def latest_version(self) -> str | None:
        return self._device().get("newestFirmware") or self.installed_version
