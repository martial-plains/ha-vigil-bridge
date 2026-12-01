# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Talks to the Vigil bridge app and to go2rtc."""
from __future__ import annotations

import aiohttp

from .const import PLACEHOLDER_SOURCE

TIMEOUT = aiohttp.ClientTimeout(total=15)


class BridgeError(Exception):
    pass


class Bridge:
    def __init__(self, http: aiohttp.ClientSession, bridge_url: str, token: str, go2rtc_url: str) -> None:
        self._http = http
        self._bridge = bridge_url.rstrip("/")
        self._token = token
        self.go2rtc = go2rtc_url.rstrip("/")

    @property
    def rtsp_host(self) -> str:
        return self.go2rtc.split("://", 1)[-1].split("/", 1)[0].rsplit(":", 1)[0]

    async def _call(self, method: str, path: str, **params):
        params["token"] = self._token
        try:
            async with self._http.request(method, f"{self._bridge}{path}", params=params, timeout=TIMEOUT) as resp:
                if resp.status == 403:
                    raise BridgeError("The bridge app rejected the token")
                if resp.status >= 400:
                    raise BridgeError(f"The bridge app answered HTTP {resp.status}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise BridgeError(f"Cannot reach the bridge app: {type(err).__name__}") from err

    async def cameras(self) -> list[dict]:
        """[{index, name, stream, running}] from the bridge app."""
        return await self._call("GET", "/cameras")

    async def start(self, stream: str, minutes: float) -> None:
        await self._call("POST", "/start", camera=stream, minutes=minutes)

    async def stop(self, stream: str) -> None:
        await self._call("POST", "/stop", camera=stream)

    async def is_publishing(self, stream: str) -> bool:
        """True when go2rtc has a live source for the stream."""
        try:
            async with self._http.get(f"{self.go2rtc}/api/streams", params={"src": stream}, timeout=TIMEOUT) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return False
        if not isinstance(data, dict):
            return False
        # the placeholder source never carries video; only a real feed counts
        return any(p.get("url") != PLACEHOLDER_SOURCE for p in data.get("producers") or [])

    async def set_always_on(self, stream: str, on: bool) -> None:
        await self._call("POST", "/always_on", camera=stream, on="true" if on else "false")

    async def snapshot(self, stream: str) -> bytes | None:
        try:
            async with self._http.get(f"{self.go2rtc}/api/frame.jpeg", params={"src": stream}, timeout=TIMEOUT) as resp:
                return await resp.read() if resp.status == 200 else None
        except (aiohttp.ClientError, TimeoutError):
            return None
