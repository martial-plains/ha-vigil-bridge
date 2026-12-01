# Vigil bridge

Starts a live session for your Netvue camera on demand and publishes it into go2rtc,
so Home Assistant can play it.

## Setup

1. Install the **go2rtc** app and add `vigil: ""` under `streams:` in its configuration.
2. Fill in this app's options:
   - `email` / `password`: your Netvue account (a second account that the camera is shared with is a good idea)
   - `go2rtc_url`: `http://<HA-IP>:1984`
   - `stream`: the stream name from step 1 (`vigil`)
   - `camera_index`: `0` for the first camera
   - `control_token`: a long random string; it protects the start/stop address
3. Start the app.
4. Add a **Generic Camera** with the stream source `rtsp://<HA-IP>:8554/vigil`.

## Start and stop

The camera only streams while a session is running (this spares its battery). Add to `configuration.yaml`:

```yaml
rest_command:
  vigil_start:
    url: "http://<HA-IP>:8099/start?token=YOURTOKEN&minutes=10"
    method: post
  vigil_stop:
    url: "http://<HA-IP>:8099/stop?token=YOURTOKEN"
    method: post
```

Call `rest_command.vigil_start` from a button or an automation.
Sessions last up to 30 minutes.

## Notes

- Needs an x86-64 (amd64) machine; it runs real Google Chrome inside the app.
- The first install takes a few minutes while Chrome downloads.
- Your credentials stay in this app's options on your own Home Assistant.
