# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Netvue Vigil cameras: live view through the Vigil bridge app, plus status."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .bridge import Bridge
from .const import CONF_BRIDGE_TOKEN, CONF_BRIDGE_URL, CONF_GO2RTC_URL
from .coordinator import NetvueCoordinator
from .netvue_client import NetvueClient

PLATFORMS = [Platform.CAMERA, Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON,
             Platform.SWITCH, Platform.NUMBER, Platform.UPDATE, Platform.EVENT]


@dataclass
class NetvueData:
    coordinator: NetvueCoordinator
    bridge: Bridge


type NetvueConfigEntry = ConfigEntry[NetvueData]


async def async_setup_entry(hass: HomeAssistant, entry: NetvueConfigEntry) -> bool:
    http = async_get_clientsession(hass)
    client = NetvueClient(http, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD], udid=f"ha-{entry.entry_id}")
    coordinator = NetvueCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    bridge = Bridge(http, entry.data[CONF_BRIDGE_URL], entry.data[CONF_BRIDGE_TOKEN], entry.data[CONF_GO2RTC_URL])
    entry.runtime_data = NetvueData(coordinator, bridge)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NetvueConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
