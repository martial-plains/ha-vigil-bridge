# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey

"""Vigil bridge service: start/stop live sessions for your cameras over a tiny HTTP API.

GET  /cameras?token=T                       list cameras and their go2rtc stream names
POST /start?token=T&camera=X&minutes=10     X = number, stream name, or "all"
POST /stop?token=T&camera=X                 same choices for X
GET  /status?token=T
If the account has one camera, "camera" can be left out.
"""
import asyncio, json, pathlib, re, secrets, sys, threading, uuid

import aiohttp
from aiohttp import web

sys.path.insert(0, "/app")
from netvue_client import NetvueClient, NetvueError
import vigil_bridge as bridge

OPTS = json.load(open("/data/options.json"))
KEY = secrets.token_urlsafe(16)
BASE = OPTS["go2rtc_url"].rstrip("/")
state = {"client": None, "devices": [], "streams": [], "tasks": {}, "loop": None, "relay": {}}


def stable_udid():
    path = pathlib.Path("/data/udid")
    if not path.exists():
        path.write_text(uuid.uuid4().hex)
    return path.read_text().strip()


def make_streams(devices):
    """vigil_front_door, vigil_garage, ... (a number is added to repeated names)."""
    names, seen = [], {}
    for i, d in enumerate(devices):
        slug = re.sub(r"[^a-z0-9]+", "_", (d.get("deviceName") or f"camera{i}").lower()).strip("_") or f"camera{i}"
        seen[slug] = seen.get(slug, 0) + 1
        names.append(slug if seen[slug] == 1 else f"{slug}_{seen[slug]}")
    return [f"{OPTS['stream_prefix']}_{n}" for n in names]


def get_session(cam):  # runs in the page server's thread
    try:
        device = state["devices"][int(cam)]
        session = asyncio.run_coroutine_threadsafe(state["client"].play_session(device), state["loop"]).result(30)
    except NetvueError as err:
        raise ValueError(str(err))
    state["relay"][int(cam)] = {"reply": session.get("reply"), "external": None}
    return session


def relay_signal(cam, body):  # runs in the page server's thread
    index = int(cam)
    entry = state["relay"][index]
    if body.get("action") == "open":
        entry["external"] = body.get("externalSessionId", "")
    try:
        return asyncio.run_coroutine_threadsafe(state["client"].relay_signal(
            state["devices"][index], entry["reply"], body["action"], body.get("offer"),
            body.get("externalSessionId", "")), state["loop"]).result(30)
    except NetvueError as err:
        raise ValueError(str(err))


PLACEHOLDER = "rtsp://127.0.0.1:9/none"  # go2rtc ignores streams with no source, so give it one that never connects


async def ensure_stream(index):
    """Create the go2rtc stream if it is missing, so no go2rtc config edit is needed."""
    name = state["streams"][index]
    http = state["client"]._http
    timeout = aiohttp.ClientTimeout(total=10)
    try:
        async with http.get(f"{BASE}/api/streams", timeout=timeout) as resp:
            if name in (await resp.json(content_type=None) or {}):
                return  # already there; changing it could drop a running feed
        async with http.put(f"{BASE}/api/streams", params={"name": name, "src": PLACEHOLDER}, timeout=timeout) as resp:
            if resp.status >= 400:
                print(f"[{index}] go2rtc would not create stream '{name}' (HTTP {resp.status})", flush=True)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
        print(f"[{index}] cannot reach go2rtc at {BASE}: {type(err).__name__}", flush=True)


def whip_url(cam):
    return f"{BASE}/api/webrtc?dst={state['streams'][int(cam)]}"


async def ensure_login():
    if state["client"] is None:
        http = aiohttp.ClientSession()
        client = NetvueClient(http, OPTS["email"], OPTS["password"], udid=stable_udid())
        await client.login()
        state["devices"] = await client.devices()
        state["streams"] = make_streams(state["devices"])
        state["client"] = client
        for i, s in enumerate(state["streams"]):
            print(f"camera {i}: {state['devices'][i].get('deviceName')} -> stream '{s}'", flush=True)


def pick(request):
    """Return the camera indexes the request asks for."""
    value = request.query.get("camera")
    count = len(state["devices"])
    if value is None:
        if count == 1:
            return [0]
        raise web.HTTPBadRequest(text="several cameras: pass camera=<number|stream name|all>")
    if value == "all":
        return list(range(count))
    if value.isdigit() and int(value) < count:
        return [int(value)]
    if value in state["streams"]:
        return [state["streams"].index(value)]
    raise web.HTTPBadRequest(text="unknown camera")


async def run_session(index, minutes):
    from playwright.async_api import async_playwright

    url = f"http://127.0.0.1:{bridge.PORT}/{KEY}/?cam={index}"
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox"])
        try:
            page = await browser.new_page()
            page.on("console", lambda m: print(f"[{index}] {m.text}", flush=True) if m.text.startswith("BRIDGE ") else None)
            await page.goto(url)
            await asyncio.sleep(minutes * 60)
        finally:
            await browser.close()
            entry = state["relay"].pop(index, None)
            if entry and entry.get("external") is not None:  # tell Netvue's relay we are done
                try:
                    await state["client"].relay_signal(state["devices"][index], entry["reply"], "close",
                                                       None, entry["external"])
                except Exception as err:
                    print(f"[{index}] relay close failed: {type(err).__name__}", flush=True)
            state["tasks"].pop(index, None)
            print(f"[{index}] session ended", flush=True)


def authed(request):
    token = OPTS["control_token"]
    if not token or not secrets.compare_digest(request.query.get("token", ""), token):
        raise web.HTTPForbidden(text="bad token")


async def prepare(request):
    authed(request)
    try:
        await ensure_login()
    except NetvueError as err:
        raise web.HTTPBadGateway(text=f"login failed: {err}")


async def cameras(request):
    await prepare(request)
    return web.json_response([
        {"index": i, "name": d.get("deviceName"), "stream": state["streams"][i], "running": i in state["tasks"]}
        for i, d in enumerate(state["devices"])
    ])


async def start(request):
    await prepare(request)
    minutes = min(float(request.query.get("minutes", 10)), 30)
    started = []
    for i in pick(request):
        if i not in state["tasks"]:
            await ensure_stream(i)
            state["tasks"][i] = asyncio.create_task(run_session(i, minutes))
            started.append(state["streams"][i])
    return web.json_response({"started": started, "minutes": minutes})


async def stop(request):
    await prepare(request)
    stopped = []
    for i in pick(request):
        task = state["tasks"].get(i)
        if task:
            task.cancel()
            stopped.append(state["streams"][i])
    return web.json_response({"stopping": stopped})


async def status(request):
    authed(request)
    return web.json_response({"running": [state["streams"][i] for i in state["tasks"]] if state["streams"] else []})


async def main():
    if not OPTS["control_token"]:
        sys.exit("Set a control_token in the app options.")
    state["loop"] = asyncio.get_running_loop()
    server = bridge.make_server(get_session, whip_url, KEY, relay_signal)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = web.Application()
    app.add_routes([web.get("/cameras", cameras), web.post("/start", start),
                    web.post("/stop", stop), web.get("/status", status)])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 8099).start()
    try:
        await ensure_login()  # prints the camera list and stream names to the log
    except NetvueError as err:
        print(f"Netvue login failed: {err}", flush=True)
    print("Vigil bridge ready on port 8099", flush=True)
    await asyncio.Event().wait()


asyncio.run(main())
