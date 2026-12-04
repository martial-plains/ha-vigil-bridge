# Vigil bridge apps for Home Assistant

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmartial-plains%2Fha-vigil-bridge)

Or add it by hand: **Settings → Apps → App store → ⋮ → Repositories**, then paste
`https://github.com/martial-plains/ha-vigil-bridge`.

## What's in this repository

- **Vigil bridge app** (`vigil_bridge/`): brings your Netvue cameras' live view (Agora) into go2rtc so
  Home Assistant can play it. Setup: [vigil_bridge/DOCS.md](vigil_bridge/DOCS.md).
- **Netvue Vigil integration** (`custom_components/netvue_vigil/`): adds your cameras to Home Assistant.
  - A camera entity per camera. Opening it starts a bridge session on demand and stops after 10 minutes.
  - Sensors: Wi-Fi signal, firmware, speaker volume, light brightness, motion sensitivity, night vision mode.
  - Binary sensors: online, sleeping, motion detection, PIR, status light, startup tone, image flipped.
  - Read-only for now. Motion events and controls are not available yet.

## Install the integration

1. Install and start the Vigil bridge app first (see its docs), and set up go2rtc.
2. Install the integration with HACS: HACS → ⋮ → Custom repositories → add
   `https://github.com/martial-plains/ha-vigil-bridge` with type **Integration**, then download it
   and restart Home Assistant. (Or copy `custom_components/netvue_vigil` into your config folder.)
3. Settings → Devices & services → Add integration → **Netvue Vigil**. Enter your Netvue email and password,
   the bridge app address (`http://<HA-IP>:8099`) and its control token, and the go2rtc address
   (`http://<HA-IP>:1984`).

## What you get in Home Assistant

Per camera: a live camera (with a last-frame preview), RTSP address sensor, Start/Stop stream buttons,
a **Keep streaming** switch (for Frigate), status sensors (Wi-Fi, firmware, storage, motion settings,
online, sleeping), an **Events (24 h)** sensor plus a `netvue_vigil_event` event for automations,
a **Motion** event entity,
a firmware **update** entity (it reports; install in the Netvue app) and downloadable diagnostics.

Setting controls (status light, startup tone, motion detection, speaker volume, motion sensitivity) are
**experimental and disabled by default**. They use the standard AWS IoT shadow update, which was never
observed from the Netvue app, and a camera shared with you may refuse them. Enable them under the
camera's device page (entities named "... control") if you want to try.

## Phone notifications

The integration fires a `netvue_vigil_event` event for every new event Netvue lists. When the event has a
picture, it is saved in the local media folder (`netvue/`) and its address is in
`trigger.event.data.image`. Pictures older than 14 days are deleted. The picture download is new and has
not yet been confirmed against Netvue; if it fails, the log says `Event picture not saved`.

Ready-made automations are in [examples/](examples/).

Netvue only lists events when motion detection is on for the camera, so turn that on first. For people and
vehicle alerts that do not depend on Netvue, use Frigate on the camera's RTSP stream.

## License

Copyright (c) 2026 Allister Isaiah Harvey

Licensed under either of

- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE))
- MIT license ([LICENSE-MIT](LICENSE-MIT))

at your option.

The bridge page loads Agora's web SDK from a CDN; it is not included here and is covered by
Agora's own terms. Not affiliated with Netvue or Agora.
