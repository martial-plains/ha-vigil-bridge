# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .bridge import Bridge, BridgeError
from .const import CONF_BRIDGE_TOKEN, CONF_BRIDGE_URL, CONF_GO2RTC_URL, DOMAIN
from .netvue_client import NetvueClient, NetvueError


class NetvueVigilConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            http = async_get_clientsession(self.hass)
            try:
                await NetvueClient(http, user_input[CONF_EMAIL], user_input[CONF_PASSWORD]).login()
            except NetvueError:
                errors["base"] = "invalid_auth"
            if not errors:
                try:
                    await Bridge(http, user_input[CONF_BRIDGE_URL], user_input[CONF_BRIDGE_TOKEN],
                                 user_input[CONF_GO2RTC_URL]).cameras()
                except BridgeError:
                    errors["base"] = "bridge_unreachable"
            if not errors:
                await self.async_set_unique_id(user_input[CONF_EMAIL].strip().lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input[CONF_EMAIL], data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_EMAIL): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Required(CONF_BRIDGE_URL, default="http://homeassistant.local:8099"): str,
            vol.Required(CONF_BRIDGE_TOKEN): str,
            vol.Required(CONF_GO2RTC_URL, default="http://homeassistant.local:1984"): str,
        })
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input),
                                    errors=errors)
