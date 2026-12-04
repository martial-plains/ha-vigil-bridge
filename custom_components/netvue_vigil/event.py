# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""A motion event entity per camera, so automations can be built without YAML."""
from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .const import DOMAIN
from .entity import NetvueEntity


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data.coordinator
    add(NetvueMotionEvent(coordinator, d) for d in coordinator.devices)


class NetvueMotionEvent(NetvueEntity, EventEntity):
    """Fires for events in Netvue's cloud list (the ones that can carry a picture)."""

    _attr_name = "Motion"
    _attr_device_class = EventDeviceClass.MOTION
    _attr_event_types = ["motion"]

    def __init__(self, coordinator, device: dict) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"{self._serial}_motion_event"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hass.bus.async_listen(f"{DOMAIN}_event", self._handle))

    @callback
    def _handle(self, event: Event) -> None:
        raw = event.data.get("event") or {}
        # the status-based motion signal has no alarmId; skipping it avoids firing twice
        if event.data.get("serial") != self._serial or not raw.get("alarmId"):
            return
        self._trigger_event("motion", {"alarm_id": raw["alarmId"], "image": event.data.get("image")})
        self.async_write_ha_state()
