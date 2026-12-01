# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""A button that starts (or stops) a live session, so the RTSP address has something to play."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .bridge import BridgeError
from .const import DEFAULT_SESSION_MINUTES
from .entity import NetvueEntity


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    data = entry.runtime_data
    try:
        streams = {c["name"]: c["stream"] for c in await data.bridge.cameras()}
    except BridgeError:
        streams = {}
    entities = []
    for d in data.coordinator.devices:
        stream = streams.get(d.get("deviceName"))
        if stream:
            entities.append(NetvueStreamButton(data.coordinator, d, data.bridge, stream, True))
            entities.append(NetvueStreamButton(data.coordinator, d, data.bridge, stream, False))
    add(entities)


class NetvueStreamButton(NetvueEntity, ButtonEntity):
    def __init__(self, coordinator, device, bridge, stream: str, start: bool) -> None:
        super().__init__(coordinator, device)
        self._bridge = bridge
        self._stream = stream
        self._start = start
        self._attr_name = "Start stream" if start else "Stop stream"
        self._attr_icon = "mdi:play-circle" if start else "mdi:stop-circle"
        self._attr_unique_id = f"{self._serial}_{'start' if start else 'stop'}_stream"

    async def async_press(self) -> None:
        if self._start:
            await self._bridge.start(self._stream, DEFAULT_SESSION_MINUTES)
        else:
            await self._bridge.stop(self._stream)
