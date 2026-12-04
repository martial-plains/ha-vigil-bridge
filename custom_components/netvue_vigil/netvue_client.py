# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey
"""Minimal client for Netvue's web API (what my.netvue.com uses).

Written from observing the web app's own requests and script, for use with your own
account and cameras. Needs: aiohttp.
Self-test:  python3 netvue_client.py   (asks for the email and password, shows what comes back
with secrets hidden)
"""
import asyncio, datetime, getpass, hashlib, hmac, json, re, time, urllib.parse, uuid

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


def sigv4_headers(method, host, path, query, headers, payload, region, service, access_key, secret_key, amz_date):
    """AWS Signature Version 4. `headers` are the lowercase headers to sign (must include host
    and x-amz-date). Returns the Authorization header value."""
    date = amz_date[:8]
    names = sorted(headers)
    canonical_headers = "".join(f"{k}:{str(headers[k]).strip()}\n" for k in names)
    signed = ";".join(names)
    canonical = "\n".join([method, path, query, canonical_headers, signed,
                           hashlib.sha256(payload).hexdigest()])
    scope = f"{date}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = ("AWS4" + secret_key).encode()
    for part in (date, region, service, "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={signature}"


class NetvueClient:
    def __init__(self, http, email, password, udid=None):
        self._http = http
        self._email = email.strip()
        self._password_md5 = md5_hex(password)
        self.udid = udid or uuid.uuid4().hex
        self.token = self.refresh_token = ""
        self.user_id = 0
        self._sts_cache = {}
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

    async def _sts(self, device, service="IoT"):
        """Temporary AWS credentials. The type depends on the service and on whether you own the device."""
        owner = device.get("ownerID") == self.user_id
        kind = (1 if owner else 2) if service == "IoT" else (3 if owner else 4)
        key = (device["groupId"], kind)
        cached = self._sts_cache.get(key)
        if cached and cached[0] > time.time():
            return cached[1]
        data = await self._request("GET", f"{API_LOCAL}/sts/client?area=global&groupId={device['groupId']}&type={kind}")
        # the credentials last an hour; reuse them for most of it
        self._sts_cache[key] = (time.time() + min(int(data.get("expireTime", 3600)) - 300, 3000), data)
        return data

    async def _iot(self, device, method, body=None):
        """Signed request to the camera's AWS IoT shadow."""
        creds = await self._sts(device)
        host = device["iotEndpoint"]
        region = device.get("iotRegion") or "us-east-1"
        path = f"/things/{device['serialNumber']}/shadow"
        payload = json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
        amz = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        headers = {"host": host, "x-amz-date": amz, "x-amz-security-token": creds["sessionToken"]}
        auth = sigv4_headers(method, host, path, "", headers, payload, region, "iotdata",
                             creds["accessKeyId"], creds["secretAccessKey"], amz)
        send = {"x-amz-date": amz, "x-amz-security-token": creds["sessionToken"], "authorization": auth}
        if body is not None:
            send["content-type"] = "application/json"
        try:
            async with self._http.request(method, f"https://{host}{path}", headers=send, data=payload or None,
                                          timeout=TIMEOUT) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    raise NetvueError(f"AWS IoT answered HTTP {resp.status}")
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise NetvueError(f"Shadow request failed: {type(err).__name__}") from err
        except NetvueError:
            self._sts_cache.clear()  # the credentials may have gone stale
            raise
        return data

    async def event_image(self, device, pic):
        """The JPEG for an event's `pic` field ('bucket:key'), read from Netvue's S3 storage."""
        match = re.fullmatch(r"(nvs-([a-z]{2}-[a-z]+-\d)-[a-z0-9-]+):([A-Za-z0-9_./-]+)", pic or "")
        if not match:  # never send credentials to an unexpected host
            raise NetvueError("Unexpected picture location")
        bucket, region, key = match.groups()
        creds = await self._sts(device, service="S3")
        host = f"{bucket}.s3.{region}.amazonaws.com"
        path = "/" + urllib.parse.quote(key)
        amz = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        headers = {"host": host, "x-amz-content-sha256": hashlib.sha256(b"").hexdigest(),
                   "x-amz-date": amz, "x-amz-security-token": creds["sessionToken"]}
        auth = sigv4_headers("GET", host, path, "", headers, b"", region, "s3",
                             creds["accessKeyId"], creds["secretAccessKey"], amz)
        send = {k: v for k, v in headers.items() if k != "host"}
        send["authorization"] = auth
        try:
            async with self._http.get(f"https://{host}{path}", headers=send, timeout=TIMEOUT) as resp:
                if resp.status != 200:
                    raise NetvueError(f"Picture download answered HTTP {resp.status}")
                image = await resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise NetvueError(f"Picture download failed: {type(err).__name__}") from err
        if not image.startswith(b"\xff\xd8"):
            raise NetvueError("Downloaded picture is not a JPEG")
        return image

    async def shadow(self, device):
        """The camera's status and settings (AWS IoT device shadow)."""
        return await self._iot(device, "GET")

    # The only settings this client will write. Values are checked before anything is sent.
    WRITABLE = {
        "statusLight": lambda v: isinstance(v, bool),
        "startUpTone": lambda v: isinstance(v, bool),
        "speakerVolume": lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100,
        "flip": lambda v: isinstance(v, bool),
        "motion": lambda v: isinstance(v, dict) and set(v) <= {"on", "sensitivity", "pir"} and v
                  and all(isinstance(x, (bool, int)) for x in v.values()),
    }

    async def set_desired(self, device, desired):
        """Change a setting by updating the shadow's desired state; the camera applies it when awake.
        Experimental: the request is the standard AWS IoT shadow update, never observed from the app."""
        for key, value in desired.items():
            check = self.WRITABLE.get(key)
            if check is None or not check(value):
                raise NetvueError(f"Refusing to write {key}={value!r}")
        try:
            return await self._iot(device, "POST", {"state": {"desired": desired}})
        except NetvueError as err:
            if "HTTP 403" in str(err):
                raise NetvueError("Netvue refused the change; this account may not be allowed to change "
                                  "settings (a camera shared with you may be read-only)") from err
            raise

    async def play(self, device):
        """Ask Netvue for a live session. The reply says which media service it picked."""
        region = device.get("region") or "us-east-1"
        return await self._request("POST", f"https://{region}-api2.netvue.co/devices/{device['serialNumber']}/play", {
            "serialNumber": device["serialNumber"], "callType": 0,
            "provider": "AGORA_WEBRTC", "mediaBackendVersion": MEDIA_BACKEND,
        })

    async def play_session(self, device):
        """A live session as {kind: 'agora'|'relay', ...}; Netvue decides which per camera."""
        data = await self.play(device)
        provider = data.get("provider")
        if provider == "AGORA_WEBRTC" and data.get("param"):
            param = data["param"][0]
            return {"kind": "agora", "appId": app_id_from(param["token"]),
                    "channel": param["channel"], "token": param["token"]}
        if provider == "NV_RELAY":
            key = data.get("sessionKey") or ((data.get("param") or [{}])[0] or {}).get("sessionKey")
            if not key:
                raise NetvueError("Netvue's relay reply had no session key")
            return {"kind": "relay", "reply": data}
        raise NetvueError(f"Netvue returned provider {provider} (reply fields {sorted(data.keys())})")

    async def play_agora(self, device):
        """Agora details only (used by the self-test)."""
        session = await self.play_session(device)
        if session["kind"] != "agora":
            raise NetvueError("This camera uses Netvue's relay, not Agora")
        return session

    async def relay_signal(self, device, reply, action, offer=None, external_id=""):
        """Relay WebRTC signalling: action 'open' with an SDP offer returns {rtcAnswer}; 'close' ends it."""
        region = device.get("region") or "us-east-1"
        body = {
            "serialNumber": device["serialNumber"], "provider": "NV_RELAY", "mediaBackendVersion": MEDIA_BACKEND,
            "callType": reply.get("callType", 0), "sensorId": reply.get("sensorId"),
            "sessionKey": reply.get("sessionKey") or reply["param"][0]["sessionKey"],
            "rtcAction": action, "rtcClient": "web-client", "externalSessionId": external_id,
        }
        if action == "open":
            body["offer"] = offer
        return await self._request("POST", f"https://{region}-api2.netvue.co/devices/{device['serialNumber']}/play", body)

    async def events(self, device, start_ms, end_ms, limit=20):
        """Recent events for a camera in a time window (read only). Returns the raw list."""
        region = device.get("region") or "us-east-1"
        url = (f"https://{region}-api2.netvue.co/devices/{device['serialNumber']}/events"
               f"?startTime={int(start_ms)}&endTime={int(end_ms)}&limit={int(limit)}")
        data = await self._request("GET", url)
        return data.get("events", [])


def _timestamps(node):
    """Every numeric 'timestamp' inside the shadow's metadata."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "timestamp" and isinstance(value, (int, float)):
                yield value
            else:
                yield from _timestamps(value)


def summarize_status(shadow):
    """The useful parts of a shadow. Network names and addresses are included under wifi_ssid / wifi_ip
    (shown only by sensors that are off by default) and must be removed before anything is shared."""
    state = shadow.get("state") or {}
    rep = state.get("reported") or {}
    want = state.get("desired") or {}
    net = rep.get("netStatus") or {}
    motion = rep.get("motion") or {}
    want_motion = want.get("motion") or {}
    storage = rep.get("extStorage") or {}
    proto = rep.get("protocolVersion") or {}
    meta = (shadow.get("metadata") or {}).get("reported") or {}
    stamps = list(_timestamps(meta))
    return {
        "want_status_light": want.get("statusLight"), "want_startup_tone": want.get("startUpTone"),
        "want_speaker_volume": want.get("speakerVolume"), "want_motion_on": want_motion.get("on"),
        "want_motion_sensitivity": want_motion.get("sensitivity"), "want_pir": want_motion.get("pir"),
        "want_flip": want.get("flip"),
        "online": rep.get("connected"), "sleeping": rep.get("sleep"),
        "wifi_signal": net.get("wifiSignalStrength"), "wifi_noise": net.get("wifiNoiseStrength"),
        "wifi_ssid": net.get("wifiSsid"), "wifi_ip": net.get("wifiIp"),
        "firmware": rep.get("romVersion"), "upgrade_state": rep.get("upgradeState"),
        "speaker_volume": rep.get("speakerVolume"), "flip": rep.get("flip"),
        "night_vision_mode": rep.get("nightVisionMode"), "status_light": rep.get("statusLight"),
        "startup_tone": rep.get("startUpTone"), "light_brightness": rep.get("lightBrightness"),
        "motion_on": motion.get("on"), "motion_sensitivity": motion.get("sensitivity"),
        "motion_pir": motion.get("pir"), "motion_bd": motion.get("bd"),
        "motion_time": motion.get("time"), "motion_zone": motion.get("zone"),
        "motion_zones": motion.get("zone2"), "motion_schedule": motion.get("time2"),
        "sleep_timer": rep.get("sleepTimer"),
        "storage_status": storage.get("status"), "storage_total": storage.get("totalSize"),
        "storage_free": storage.get("freeSize"), "storage_recorded": storage.get("recordedSize"),
        "storage_available": rep.get("extStorageAvailable"),
        "lib_version": rep.get("libVersion"), "git_sha": rep.get("gitSha"),
        "protocol": f"{proto.get('server')}/{proto.get('client')}" if proto else None,
        "ldc": rep.get("ldc"), "vcodec": rep.get("vcodec"),
        "last_report": max(stamps) if stamps else None,
        "connected_since": ((meta.get("connected") or {}).get("timestamp")),
    }


PRIVATE_STATUS_KEYS = ("wifi_ssid", "wifi_ip")


async def _selftest():
    email = input("Netvue email (use the second account): ")
    password = getpass.getpass("Password (hidden): ")
    async with aiohttp.ClientSession() as http:
        client = NetvueClient(http, email, password)
        await client.login()
        print("Login OK")
        devices = await client.devices()
        for i, d in enumerate(devices):
            role = "owner" if d.get("ownerID") == client.user_id else "shared with you"
            print(f"[{i}] {d.get('deviceName')}  model={d.get('productCode')}  {role}  rtsaAvailable={d.get('rtsaAvailable')}")
        print(f"{len(devices)} camera(s) on this account")
        now = int(time.time() * 1000)
        for d in devices:
            try:
                ev = await client.events(d, now - 7 * 86400000, now)
                keys = sorted(ev[0].keys()) if ev else []
                print(f"Events for {d.get('deviceName')}: {len(ev)} in 7 days; fields: {keys}")
            except NetvueError as err:
                print(f"Events for {d.get('deviceName')}: {err}")
        if devices:
            status = {k: v for k, v in summarize_status(await client.shadow(devices[0])).items()
                      if k not in PRIVATE_STATUS_KEYS}
            print("Status OK:", json.dumps(status))
            session = await client.play_agora(devices[0])
            print("Play OK: appId", len(session["appId"]), "chars, channel", len(session["channel"]),
                  "chars, token", len(session["token"]), "chars")


if __name__ == "__main__":
    asyncio.run(_selftest())
