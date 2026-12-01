# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NetvueCoordinator


def device_info(device: dict) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, device["serialNumber"])},
        name=device.get("deviceName") or "Netvue camera",
        manufacturer="Netvue",
        model=device.get("productCode"),
        sw_version=device.get("currentFirmware"),
    )


class NetvueEntity(CoordinatorEntity[NetvueCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: NetvueCoordinator, device: dict) -> None:
        super().__init__(coordinator)
        self._device_data = device
        self._serial = device["serialNumber"]
        self._attr_device_info = device_info(device)

    @property
    def status(self) -> dict:
        return (self.coordinator.data or {}).get(self._serial, {})
