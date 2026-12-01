# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey
"""Vigil bridge service: start/stop a live session on demand over a tiny HTTP API.

POST /start?token=T&minutes=10   POST /stop?token=T   GET /status?token=T
"""
import asyncio, json, pathlib, secrets, sys, threading, uuid

import aiohttp
from aiohttp import web

sys.path.insert(0, "/app")
from netvue_client import NetvueClient, NetvueError
import vigil_bridge as bridge

OPTS = json.load(open("/data/options.json"))
KEY = secrets.token_urlsafe(16)
PAGE_URL = f"http://127.0.0.1:{bridge.PORT}/{KEY}/"
WHIP_URL = f"{OPTS['go2rtc_url'].rstrip('/')}/api/webrtc?dst={OPTS['stream']}"
state = {"client": None, "device": None, "task": None, "loop": None}


def stable_udid():
    path = pathlib.Path("/data/udid")
    if not path.exists():
        path.write_text(uuid.uuid4().hex)
    return path.read_text().strip()


def get_session():  # runs in the page server's thread
    try:
        return asyncio.run_coroutine_threadsafe(state["client"].play_agora(state["device"]), state["loop"]).result(30)
    except NetvueError as err:
        raise ValueError(str(err))


async def ensure_login():
    if state["client"] is None:
        http = aiohttp.ClientSession()
        client = NetvueClient(http, OPTS["email"], OPTS["password"], udid=stable_udid())
        await client.login()
        devices = await client.devices()
        state["device"] = devices[OPTS["camera_index"]]
        state["client"] = client


async def run_session(minutes):
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox"])
        try:
            page = await browser.new_page()
            page.on("console", lambda m: print(m.text, flush=True) if m.text.startswith("BRIDGE ") else None)
            await page.goto(PAGE_URL)
            await asyncio.sleep(minutes * 60)
        finally:
            await browser.close()
            state["task"] = None
            print("session ended", flush=True)


def authed(request):
    token = OPTS["control_token"]
    if not token or not secrets.compare_digest(request.query.get("token", ""), token):
        raise web.HTTPForbidden(text="bad token")


async def start(request):
    authed(request)
    minutes = min(float(request.query.get("minutes", 10)), 30)
    if state["task"]:
        return web.json_response({"status": "already running"})
    try:
        await ensure_login()
    except NetvueError as err:
        return web.json_response({"status": "login failed", "error": str(err)}, status=502)
    state["task"] = asyncio.create_task(run_session(minutes))
    return web.json_response({"status": "started", "minutes": minutes})


async def stop(request):
    authed(request)
    if state["task"]:
        state["task"].cancel()
    return web.json_response({"status": "stopping"})


async def status(request):
    authed(request)
    return web.json_response({"running": state["task"] is not None})


async def main():
    if not OPTS["control_token"]:
        sys.exit("Set a control_token in the app options.")
    state["loop"] = asyncio.get_running_loop()
    server = bridge.make_server(get_session, WHIP_URL, KEY)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = web.Application()
    app.add_routes([web.post("/start", start), web.post("/stop", stop), web.get("/status", status)])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 8099).start()
    print("Vigil bridge ready on port 8099", flush=True)
    await asyncio.Event().wait()


asyncio.run(main())
