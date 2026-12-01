#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Copyright (c) 2026 Allister Isaiah Harvey
"""Bridge: Netvue camera (Agora) -> go2rtc (WHIP), so Home Assistant can play it.

Usage:
  python vigil_bridge.py http://GO2RTC_HOST:1984 vigil [minutes]

Needs netvue_client.py in the same folder, plus:  pip install aiohttp playwright
Uses your installed Google Chrome (or BRIDGE_BROWSER=webkit); Agora's H.264 needs real codecs.
go2rtc needs an (empty) stream named like the 3rd argument:  streams: { vigil: "" }
Runs one live session of [minutes] (default 10) to spare the camera battery, then quits.
"""
import asyncio, getpass, json, os, secrets, sys, threading, urllib.request
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import aiohttp

from netvue_client import NetvueClient, NetvueError

PORT = 8766
SDK = "https://cdn.jsdelivr.net/npm/agora-rtc-sdk-ng@4.24.0/AgoraRTC_N-production.js"

PAGE = """<!doctype html><meta charset="utf-8"><title>Vigil bridge</title>
<script src="SDK_URL"></script>
<script>
const say = m => console.log('BRIDGE ' + m);
let me, pc;
// Chrome only delivers a remote audio track's samples while something is consuming it, so a track that is
// merely forwarded to go2rtc arrives silent. Attach each audio track to a (muted-output) player element.
function keepAudioFlowing(track) {
  try {
    const el = document.createElement('audio');
    el.srcObject = new MediaStream([track]);
    el.autoplay = true;
    el.volume = 0.01;
    document.body.appendChild(el);
    el.play().catch(e => say('audio player ' + e.name));
    watchLevel(track);
  } catch (e) { say('audio player failed ' + e.name); }
}
// Logs how loud the camera's audio is (0 = silence), so a missing microphone can be told apart from a lost track.
function watchLevel(track) {
  try {
    const ctx = new AudioContext();
    const src = ctx.createMediaStreamSource(new MediaStream([track]));
    const an = ctx.createAnalyser();
    src.connect(an);
    const buf = new Float32Array(an.fftSize);
    let n = 0, peak = 0;
    const timer = setInterval(() => {
      an.getFloatTimeDomainData(buf);
      for (const v of buf) peak = Math.max(peak, Math.abs(v));
      if (++n % 5 === 0) { say('audio peak ' + peak.toFixed(4) + ' (track ' + track.readyState + ', muted ' + track.muted + ')'); peak = 0; }
      if (n >= 30) clearInterval(timer);
    }, 1000);
  } catch (e) { say('level meter failed ' + e.name); }
}
async function reportSent() {
  if (!pc) return;
  const stats = await pc.getStats();
  stats.forEach(r => { if (r.type === 'outbound-rtp') say('sending ' + r.kind + ': ' + r.packetsSent + ' packets'); });
}
async function run() {
  AgoraRTC.disableLogUpload();
  me = AgoraRTC.createClient({mode: 'rtc', codec: 'h264'});
  const tracks = [];
  let started = false;
  me.on('connection-state-change', s => say('connection ' + s));
  me.on('user-published', async (user, kind) => {
    try {
      await me.subscribe(user, kind);
      const t = (kind === 'video' ? user.videoTrack : user.audioTrack).getMediaStreamTrack();
      tracks.push(t); say('got ' + kind);
      if (kind === 'audio') keepAudioFlowing(t);
      if (kind === 'video' && !started) { started = true; setTimeout(() => publish(tracks), 1500); }
    } catch (e) { say('subscribe failed ' + (e.code || e.name)); }
  });
  me.on('user-left', () => say('camera left'));
  const s = await (await fetch('session' + location.search, {method: 'POST'})).json();
  if (s.error) throw new Error(s.error);
  if (s.kind === 'relay') return runRelay();
  await me.join(s.appId, s.channel, s.token, null);
  say('joined');
}
async function runRelay() {
  say('using relay');
  const rpc = new RTCPeerConnection({iceServers: [{urls: 'stun:webcs.agora.io:3478'}]});
  const tracks = [];
  let started = false;
  rpc.ontrack = e => {
    tracks.push(e.track); say('got ' + e.track.kind);
    if (e.track.kind === 'audio') keepAudioFlowing(e.track);
    if (e.track.kind === 'video' && !started) { started = true; setTimeout(() => publish(tracks), 1500); }
  };
  rpc.onconnectionstatechange = () => say('relay ' + rpc.connectionState);
  rpc.addTransceiver('audio', {direction: 'recvonly'});
  rpc.addTransceiver('video', {direction: 'recvonly'});
  await rpc.setLocalDescription(await rpc.createOffer({offerToReceiveAudio: true, offerToReceiveVideo: true}));
  await new Promise(r => {
    if (rpc.iceGatheringState === 'complete') return r();
    rpc.onicegatheringstatechange = () => rpc.iceGatheringState === 'complete' && r();
    setTimeout(r, 5000);
  });
  const r = await fetch('relay' + location.search, {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action: 'open', offer: rpc.localDescription.sdp, externalSessionId: crypto.randomUUID()})});
  const a = await r.json();
  if (a.error || !a.rtcAnswer) throw new Error(a.error || 'relay gave no answer');
  await rpc.setRemoteDescription({type: 'answer', sdp: a.rtcAnswer});
  say('relay answered');
}
async function publish(tracks) {
  pc = new RTCPeerConnection({iceServers: []});
  const stream = new MediaStream();
  tracks.forEach(t => { stream.addTrack(t); pc.addTrack(t, stream); });
  await pc.setLocalDescription(await pc.createOffer());
  await new Promise(r => {
    if (pc.iceGatheringState === 'complete') return r();
    pc.onicegatheringstatechange = () => pc.iceGatheringState === 'complete' && r();
    setTimeout(r, 2000);
  });
  const r = await fetch('whip' + location.search, {method: 'POST', headers: {'Content-Type': 'application/sdp'},
                                 body: pc.localDescription.sdp});
  if (!r.ok) throw new Error('go2rtc answered HTTP ' + r.status);
  await pc.setRemoteDescription({type: 'answer', sdp: await r.text()});
  pc.onconnectionstatechange = () => say('publish ' + pc.connectionState);
  say('publishing');
  setTimeout(reportSent, 8000);
}
run().catch(e => say('failed ' + (e.code || '') + ' ' + e.message));
</script>""".replace("SDK_URL", SDK)


def make_server(get_session, whip_url, key, relay=None):
    """get_session(cam) and whip_url(cam) are called with the page's ?cam= value (or None).
    relay(cam, body) handles the relay signalling the page posts (body is the parsed JSON)."""
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, kind):
            body = body.encode() if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def ok(self, path):
            return (self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                    and urlsplit(self.path).path == f"/{key}/{path}")

        def cam(self):
            return parse_qs(urlsplit(self.path).query).get("cam", [None])[0]

        def do_GET(self):
            if not self.ok(""):
                return self.reply(404, "Not found", "text/plain")
            self.reply(200, PAGE, "text/html; charset=utf-8")

        def do_POST(self):
            try:
                if self.ok("session"):
                    return self.reply(200, json.dumps(get_session(self.cam())), "application/json")
                if self.ok("relay") and relay:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    return self.reply(200, json.dumps(relay(self.cam(), body)), "application/json")
                if self.ok("whip"):
                    sdp = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                    req = urllib.request.Request(whip_url(self.cam()), data=sdp, method="POST",
                                                 headers={"Content-Type": "application/sdp"})
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        return self.reply(200, resp.read(), "application/sdp")
            except Exception as err:
                reason = str(err) if isinstance(err, ValueError) else type(err).__name__
                return self.reply(502, json.dumps({"error": reason}), "application/json")
            self.reply(404, "Not found", "text/plain")

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", PORT), Handler)


async def watch(url, minutes):
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        if os.environ.get("BRIDGE_BROWSER") == "webkit":  # Safari's engine
            browser = await p.webkit.launch(headless=True)
        else:
            browser = await p.chromium.launch(channel="chrome", headless=True, args=["--autoplay-policy=no-user-gesture-required"])
        page = await browser.new_page()
        page.on("console", lambda m: print(m.text[7:]) if m.text.startswith("BRIDGE ") else None)
        await page.goto(url)
        await asyncio.sleep(minutes * 60)
        await browser.close()


async def pick_camera(client):
    await client.login()
    devices = await client.devices()
    if not devices:
        sys.exit("No cameras found on this account.")
    for i, d in enumerate(devices):
        print(f"[{i}] {d.get('deviceName')}")
    return devices[int(input("Camera number: ") or 0) if len(devices) > 1 else 0]


def main(go2rtc, stream, minutes):
    email = input("Netvue email (use the second account): ")
    password = getpass.getpass("Password (hidden): ")
    loop = asyncio.new_event_loop()
    http = loop.run_until_complete(_open_http())
    client = NetvueClient(http, email, password)
    device = loop.run_until_complete(pick_camera(client))

    played = {}

    def get_session(cam):  # called from the page server's thread
        try:
            session = asyncio.run_coroutine_threadsafe(client.play_session(device), loop).result(30)
        except NetvueError as err:
            raise ValueError(str(err))
        played["reply"] = session.get("reply")
        return session

    def relay(cam, body):
        try:
            return asyncio.run_coroutine_threadsafe(client.relay_signal(
                device, played["reply"], body["action"], body.get("offer"), body.get("externalSessionId", "")), loop).result(30)
        except NetvueError as err:
            raise ValueError(str(err))

    threading.Thread(target=loop.run_forever, daemon=True).start()
    key = secrets.token_urlsafe(16)
    whip_url = f"{go2rtc.rstrip('/')}/api/webrtc?dst={stream}"
    server = make_server(get_session, lambda cam: whip_url, key, relay)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Bridging for {minutes} min -> {whip_url}. Ctrl+C quits.")
    try:
        asyncio.run(watch(f"http://127.0.0.1:{PORT}/{key}/", minutes))
    except KeyboardInterrupt:
        pass
    print("Done")


async def _open_http():
    return aiohttp.ClientSession()


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) == 4 else 10)
