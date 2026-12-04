# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from datetime import timedelta
import json
import logging
from pathlib import Path
import re
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .netvue_client import NetvueClient, NetvueError, summarize_status

_LOGGER = logging.getLogger(__name__)
_PRIVATE = {"wifiSsid", "wifiIp", "localKey", "wifiPort"}
PHOTO_DAYS = 14  # event pictures older than this are deleted


def event_key(event: dict) -> str:
    """Identifies an event even if Netvue later changes its details (isReady, status)."""
    if event.get("alarmId"):
        return str(event["alarmId"])
    return json.dumps(event, sort_keys=True, default=str)


def scrub(value):
    """A copy of the shadow's reported state without network names, addresses or keys."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in _PRIVATE}
    return value


class NetvueCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Polls each camera's status (read-only) every 30 seconds."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: NetvueClient) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=timedelta(seconds=30))
        self.client = client
        self.devices: list[dict] = []
        self.events: dict[str, list] = {}   # serial -> events in the last 24 hours, newest first as Netvue sends them
        self._seen: dict[str, set] = {}
        self._polls = 0
        self.seen_motion: dict[str, list] = {}  # serial -> [(unix time, event)] detected here in the last 24 hours
        self._event_scale = None            # 1000 (milliseconds) or 1 (seconds), learned from the first reply
        self.raw: dict[str, dict] = {}      # last reported shadow per camera, private fields removed

    async def _async_setup(self) -> None:
        try:
            await self.client.login()
            self.devices = await self.client.devices()
        except NetvueError as err:
            text = str(err)
            if "answered HTTP" in text and "HTTP 5" not in text:  # Netvue said no, so the login is wrong
                raise ConfigEntryAuthFailed(text) from err
            raise UpdateFailed(str(err)) from err

    def _check_motion(self, device: dict, before: dict | None, after: dict) -> None:
        """Experimental: the camera's reported motion.time seems to hold the last motion; fire an event when it changes."""
        new = after.get("motion_time")
        if before is None or not new or new == before.get("motion_time"):
            return
        event = {"type": "motion", "time": new, "zone": after.get("motion_zone")}
        self.hass.bus.async_fire(f"{DOMAIN}_event", {
            "serial": device["serialNumber"], "name": device.get("deviceName"), "event": event})
        log = self.seen_motion.setdefault(device["serialNumber"], [])
        log.append((time.time(), event))
        cutoff = time.time() - 86400
        self.seen_motion[device["serialNumber"]] = [x for x in log if x[0] >= cutoff]

    async def _save_picture(self, device: dict, event: dict) -> str | None:
        """Save the event's picture in the local media folder; return its address for notifications."""
        media = self.hass.config.media_dirs.get("local")
        if not media or not event.get("pic"):
            return None
        try:
            image = await self.client.event_image(device, event["pic"])
            name = re.sub(r"[^A-Za-z0-9_-]", "", f"{device['serialNumber']}_{event.get('alarmId')}") + ".jpg"
            path = Path(media) / "netvue" / name

            prefixes = tuple(f"{d['serialNumber']}_" for d in self.devices)

            def save() -> None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(image)
                cutoff = time.time() - PHOTO_DAYS * 86400
                for old in path.parent.glob("*.jpg"):
                    # only files named like ours (<serial>_<alarmId>.jpg) are ever deleted
                    if old.name.startswith(prefixes) and old.stat().st_mtime < cutoff:
                        old.unlink(missing_ok=True)

            await self.hass.async_add_executor_job(save)
        except (NetvueError, OSError, KeyError) as err:
            _LOGGER.warning("Event picture not saved: %s", err)
            return None
        return f"/media/local/netvue/{name}"

    async def _poll_events(self, device: dict) -> None:
        """Read recent events; anything new after the first poll is fired as a netvue_vigil_event."""
        serial = device["serialNumber"]
        now = time.time()
        # The time unit Netvue expects was never seen, so try milliseconds then seconds until one returns events.
        scales = [self._event_scale] if self._event_scale else [1000, 1]
        events: list = []
        try:
            for scale in scales:
                events = await self.client.events(device, (now - 86400) * scale, now * scale, limit=20)
                if events:
                    self._event_scale = scale
                    break
        except NetvueError as err:
            _LOGGER.debug("Events for one camera failed: %s", err)
            return
        seen = self._seen.get(serial)
        keys = [event_key(e) for e in events]
        waiting = set()  # new events whose picture is not uploaded yet; looked at again next poll
        if seen is not None:
            for event, key in zip(events, keys):
                if key not in seen:
                    if event.get("isReady") is False:
                        waiting.add(key)
                        continue
                    image = await self._save_picture(device, event)
                    self.hass.bus.async_fire(f"{DOMAIN}_event", {"serial": serial, "name": device.get("deviceName"),
                                                                "event": event, "image": image})
        self._seen[serial] = (set(keys) - waiting) | (seen or set())
        self.events[serial] = events

    async def _async_update_data(self) -> dict[str, dict]:
        data: dict[str, dict] = {}
        errors = 0
        self._polls += 1
        if self._polls % 60 == 0:  # firmware versions change rarely
            try:
                self.devices = await self.client.devices() or self.devices
            except NetvueError:
                pass
        for device in self.devices:
            serial = device["serialNumber"]
            try:
                shadow = await self.client.shadow(device)
                data[serial] = summarize_status(shadow)
                self._check_motion(device, (self.data or {}).get(serial), data[serial])
                self.raw[serial] = scrub((shadow.get("state") or {}).get("reported") or {})
            except NetvueError as err:
                errors += 1
                _LOGGER.debug("Status for one camera failed: %s", err)
                if self.data and serial in self.data:
                    data[serial] = self.data[serial]
            await self._poll_events(device)
        if self.devices and errors == len(self.devices):
            raise UpdateFailed("Could not read any camera's status")
        return data
