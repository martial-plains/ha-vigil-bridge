# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""One camera entity per Netvue camera. Opening the stream starts a bridge session on demand."""
from __future__ import annotations

import asyncio
import logging

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .bridge import Bridge, BridgeError
from .const import DEFAULT_SESSION_MINUTES
from .entity import NetvueEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    data = entry.runtime_data
    try:
        streams = {c["name"]: c["stream"] for c in await data.bridge.cameras()}
    except BridgeError:
        streams = {}
    entities = []
    for device in data.coordinator.devices:
        stream = streams.get(device.get("deviceName"))
        if stream is None:
            continue  # the bridge app does not know this camera yet
        entities.append(NetvueCamera(data.coordinator, device, data.bridge, stream))
    add(entities)


class NetvueCamera(NetvueEntity, Camera):
    _attr_name = None
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator, device: dict, bridge: Bridge, stream: str) -> None:
        NetvueEntity.__init__(self, coordinator, device)
        Camera.__init__(self)
        self._bridge = bridge
        self._stream = stream
        self._lock = asyncio.Lock()
        self._attr_unique_id = f"{self._serial}_camera"

    @property
    def available(self) -> bool:
        return super().available and self.status.get("online") is not False

    async def _ensure_running(self) -> bool:
        """Start a bridge session if needed; True once go2rtc has a live source."""
        async with self._lock:
            if await self._bridge.is_publishing(self._stream):
                return True
            await self._bridge.start(self._stream, DEFAULT_SESSION_MINUTES)
            for _ in range(40):
                await asyncio.sleep(1)
                if await self._bridge.is_publishing(self._stream):
                    return True
            return False

    async def stream_source(self) -> str | None:
        try:
            live = await self._ensure_running()
        except BridgeError as err:
            _LOGGER.warning("Cannot start %s: %s", self._stream, err)
            return None
        if not live:
            _LOGGER.warning("Stream %s did not go live within 40 s; check the Vigil bridge app log", self._stream)
            return None
        return f"rtsp://{self._bridge.rtsp_host}:8554/{self._stream}"

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """A still only while a session is already running; never wakes the camera."""
        if await self._bridge.is_publishing(self._stream):
            return await self._bridge.snapshot(self._stream)
        return None
