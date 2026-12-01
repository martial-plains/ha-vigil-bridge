# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Download diagnostics: settings and event field names, with account details removed."""
from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import NetvueConfigEntry
from .netvue_client import PRIVATE_STATUS_KEYS

REDACT = {"email", "password", "bridge_token", "bridge_url", "go2rtc_url"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: NetvueConfigEntry) -> dict:
    coordinator = entry.runtime_data.coordinator
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "cameras": [
            {"model": d.get("productCode"), "firmware": d.get("currentFirmware"),
             "newest_firmware": d.get("newestFirmware"), "region": d.get("region"),
             "rtsaAvailable": d.get("rtsaAvailable"), "owner": d.get("ownerID") == coordinator.client.user_id}
            for d in coordinator.devices
        ],
        "reported": list(coordinator.raw.values()),
        "event_time_unit": {1000: "milliseconds", 1: "seconds", None: "not learned (no events seen)"}[coordinator._event_scale],
        "status": [{k: v for k, v in s.items() if k not in PRIVATE_STATUS_KEYS}
                   for s in (coordinator.data or {}).values()],
        "event_counts": {f"camera{i}": len(v) for i, v in enumerate(coordinator.events.values())},
        "event_fields": sorted({k for v in coordinator.events.values() for e in v if isinstance(e, dict) for k in e}),
    }
