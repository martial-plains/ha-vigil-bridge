# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey
"""Minimal client for Netvue's web API (what my.netvue.com uses).

Written from observing the web app's own requests and script, for use with your own
account and cameras. Needs: aiohttp.
Self-test:  python3 netvue_client.py   (asks for the email and password, shows what comes back
with secrets hidden)
"""
import asyncio, getpass, hashlib, hmac, json, re, time, uuid

import aiohttp

UCID = "41f33045b1"                      # client id the web app sends
API_LOCAL = "https://localweb.netvue.co/v1"
VERSION_HEADER = '{"signature":2}'
MEDIA_BACKEND = "fused-v1"
RET_TIME_INVALID, RET_SIGNATURE_INVALID, RET_TOKEN_EXPIRED = 84, 73, 113
TIMEOUT = aiohttp.ClientTimeout(total=30)


class NetvueError(Exception):
    pass


def md5_hex(text):
    return hashlib.md5(text.encode()).hexdigest()


def sign(token, ucid, udid, user_id, time_ms):
    """Chained HMAC-SHA256: each step's hex digest is the key for the next step."""
    key = ("nvs1" + token).encode()
    for part in (ucid, udid, str(user_id), str(time_ms), "nvs1_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).hexdigest().encode()
    return key.decode()


def app_id_from(token):
    """An Agora version 006 token is '006' + 32-character App ID + signed data."""
    app_id = token[3:35]
    if not (token.startswith("006") and re.fullmatch(r"[0-9a-fA-F]{32}", app_id)):
        raise NetvueError("Unexpected Agora token format")
    return app_id


class NetvueClient:
    def __init__(self, http, email, password, udid=None):
        self._http = http
        self._email = email.strip()
        self._password_md5 = md5_hex(password)
        self.udid = udid or uuid.uuid4().hex
        self.token = self.refresh_token = ""
        self.user_id = 0
        self._skew_ms = 0  # local clock minus server clock

    def _headers(self, signed):
        headers = {
            "accept": "application/json, text/plain, */*",
            "x-nvs-ucid": UCID,
            "x-nvs-udid": self.udid,
        }
        if signed and self.token:
            now = str(int(time.time() * 1000) - self._skew_ms)
            headers.update({
                "x-nvs-version": VERSION_HEADER,
                "x-nvs-userid": str(self.user_id),
                "x-nvs-time": now,
                "x-nvs-signature": sign(self.token, UCID, self.udid, self.user_id, now),
            })
        return headers

    async def _request(self, method, url, body=None, signed=True, retry=True):
        try:
            async with self._http.request(method, url, json=body, headers=self._headers(signed),
                                          timeout=TIMEOUT) as resp:
                data = await resp.json(content_type=None)
                status = resp.status
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise NetvueError(f"Request failed: {type(err).__name__}") from err
        ret = data.get("ret") if isinstance(data, dict) else None
        if status < 400 and ret in (None, 0):
            return data
        if retry and ret == RET_TIME_INVALID:
            try:
                self._skew_ms = int(time.time() * 1000) - int(json.loads(data["msg"])["time"])
            except (KeyError, ValueError, TypeError) as err:
                raise NetvueError("Clock rejected and no server time given") from err
            return await self._request(method, url, body, signed, retry=False)
        if retry and ret in (RET_SIGNATURE_INVALID, RET_TOKEN_EXPIRED) and self.refresh_token:
            await self._refresh()
            return await self._request(method, url, body, signed, retry=False)
        raise NetvueError(f"Netvue answered HTTP {status}, ret={ret}")

    def _take_login(self, data):
        token = data.get("token")
        if not token:
            raise NetvueError("No token in login answer")
        self.token = token
        self.refresh_token = data.get("refreshToken", self.refresh_token)
        self.user_id = data.get("userID") or data.get("userId") or self.user_id

    async def login(self):
        data = await self._request("POST", f"{API_LOCAL}/users/login/v2", {
            "username": self._email, "password": self._password_md5, "locale": "en", "platform": 0,
        }, signed=False)
        self._take_login(data)

    async def _refresh(self):
        data = await self._request("POST", f"{API_LOCAL}/auth/refreshtoken", {
            "token": self.token, "refreshToken": self.refresh_token,
        }, retry=False)
        self._take_login(data)

    async def devices(self):
        data = await self._request("GET", f"{API_LOCAL}/devices/v3")
        return data.get("devices", [])

    async def play_agora(self, device):
        """Ask for a live Agora session; returns appId, channel and token."""
        region = device.get("region") or "us-east-1"
        data = await self._request("POST", f"https://{region}-api2.netvue.co/devices/{device['serialNumber']}/play", {
            "serialNumber": device["serialNumber"], "callType": 0,
            "provider": "AGORA_WEBRTC", "mediaBackendVersion": MEDIA_BACKEND,
        })
        if data.get("provider") != "AGORA_WEBRTC" or not data.get("param"):
            raise NetvueError(f"Netvue returned provider {data.get('provider')}")
        param = data["param"][0]
        return {"appId": app_id_from(param["token"]), "channel": param["channel"], "token": param["token"]}


async def _selftest():
    email = input("Netvue email (use the second account): ")
    password = getpass.getpass("Password (hidden): ")
    async with aiohttp.ClientSession() as http:
        client = NetvueClient(http, email, password)
        await client.login()
        print("Login OK")
        devices = await client.devices()
        for i, d in enumerate(devices):
            print(f"[{i}] {d.get('deviceName')}  rtsaAvailable={d.get('rtsaAvailable')}")
        if devices:
            session = await client.play_agora(devices[0])
            print("Play OK: appId", len(session["appId"]), "chars, channel", len(session["channel"]),
                  "chars, token", len(session["token"]), "chars")


if __name__ == "__main__":
    asyncio.run(_selftest())
