# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .netvue_client import NetvueClient, NetvueError, summarize_status

_LOGGER = logging.getLogger(__name__)


class NetvueCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Polls each camera's status (read-only) once a minute."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: NetvueClient) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=timedelta(seconds=60))
        self.client = client
        self.devices: list[dict] = []

    async def _async_setup(self) -> None:
        try:
            await self.client.login()
            self.devices = await self.client.devices()
        except NetvueError as err:
            text = str(err)
            if "answered HTTP" in text and "HTTP 5" not in text:  # Netvue said no, so the login is wrong
                raise ConfigEntryAuthFailed(text) from err
            raise UpdateFailed(str(err)) from err

    async def _async_update_data(self) -> dict[str, dict]:
        data: dict[str, dict] = {}
        errors = 0
        for device in self.devices:
            serial = device["serialNumber"]
            try:
                data[serial] = summarize_status(await self.client.shadow(device))
            except NetvueError as err:
                errors += 1
                _LOGGER.debug("Status for one camera failed: %s", err)
                if self.data and serial in self.data:
                    data[serial] = self.data[serial]
        if self.devices and errors == len(self.devices):
            raise UpdateFailed("Could not read any camera's status")
        return data
