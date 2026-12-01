# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Keep streaming (the bridge app) and, disabled by default, camera setting switches."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NetvueConfigEntry
from .bridge import BridgeError
from .entity import NetvueEntity, device_info
from .netvue_client import NetvueError

SCAN_INTERVAL = timedelta(seconds=30)

# key, name, setting to read (want_*), payload builder
CONTROLS = (
    ("status_light", "Status light control", "want_status_light", lambda v: {"statusLight": v}),
    ("startup_tone", "Startup tone control", "want_startup_tone", lambda v: {"startUpTone": v}),
    ("motion_on", "Motion detection control", "want_motion_on", lambda v: {"motion": {"on": v}}),
    ("pir", "PIR sensor control", "want_pir", lambda v: {"motion": {"pir": v}}),
    ("flip", "Flip image control", "want_flip", lambda v: {"flip": v}),
)


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    data = entry.runtime_data
    coordinator = data.coordinator
    try:
        streams = {c["name"]: c["stream"] for c in await data.bridge.cameras()}
    except BridgeError:
        streams = {}
    entities: list = []
    for d in coordinator.devices:
        stream = streams.get(d.get("deviceName"))
        if stream:
            entities.append(NetvueKeepStreaming(d, data.bridge, stream))
        entities.extend(NetvueControl(coordinator, d, *c) for c in CONTROLS)
    add(entities)


class NetvueKeepStreaming(SwitchEntity):
    """Keeps a live session running (restarted every 25 minutes), e.g. for Frigate. The camera stays awake."""

    _attr_has_entity_name = True
    _attr_name = "Keep streaming"
    _attr_icon = "mdi:video-wireless"
    _attr_should_poll = True

    def __init__(self, device: dict, bridge, stream: str) -> None:
        self._bridge = bridge
        self._stream = stream
        self._attr_unique_id = f"{device['serialNumber']}_keep_streaming"
        self._attr_device_info = device_info(device)
        self._attr_is_on = None

    async def async_update(self) -> None:
        try:
            for cam in await self._bridge.cameras():
                if cam["stream"] == self._stream:
                    self._attr_is_on = bool(cam.get("always_on"))
            self._attr_available = True
        except BridgeError:
            self._attr_available = False

    async def _set(self, on: bool) -> None:
        try:
            await self._bridge.set_always_on(self._stream, on)
        except BridgeError as err:
            raise HomeAssistantError(str(err)) from err
        self._attr_is_on = on
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


class NetvueControl(NetvueEntity, SwitchEntity):
    """Changes a camera setting by updating its cloud shadow. Experimental, so off until you enable it."""

    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, device, key, name, want, build) -> None:
        super().__init__(coordinator, device)
        self._device_for_write = device
        self._want = want
        self._build = build
        self._attr_name = name
        self._attr_unique_id = f"{self._serial}_{key}_control"

    @property
    def is_on(self) -> bool | None:
        value = self.status.get(self._want)
        return None if value is None else bool(value)

    async def _write(self, on: bool) -> None:
        try:
            await self.coordinator.client.set_desired(self._device_for_write, self._build(on))
        except NetvueError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs) -> None:
        await self._write(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._write(False)
