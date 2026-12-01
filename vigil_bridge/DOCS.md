# Vigil bridge

Starts a live session for your Netvue camera on demand and publishes it into go2rtc,
so Home Assistant can play it.

## Setup

1. Install the **go2rtc** app.
2. Fill in this app's options:
   - `email` / `password`: your Netvue account (a second account that the camera is shared with is a good idea)
   - `go2rtc_url`: `http://<HA-IP>:1984`
   - `stream_prefix`: start of every stream name (default `vigil`)
   - `control_token`: a long random string; it protects the start/stop address
3. Start the app and open its **Log** tab. It lists every camera on the account and its stream
   name, for example `camera 0: Front Door -> stream 'vigil_front_door'`.
4. Nothing to add in go2rtc: the app creates each camera's stream itself the first time you start it.
   If the log says it could not create a stream, add `vigil_front_door: ""` style lines under `streams:`
   in go2rtc's configuration instead.
5. For each camera, add a **Generic Camera** with the stream source
   `rtsp://<HA-IP>:8554/<stream name>`.

You can also see the list at `http://<HA-IP>:8099/cameras?token=YOURTOKEN`.

## Start and stop

The camera only streams while a session is running (this spares its battery). Add to `configuration.yaml`:

```yaml
rest_command:
  vigil_start:
    url: "http://<HA-IP>:8099/start?token=YOURTOKEN&camera={{ camera }}&minutes=10"
    method: post
  vigil_stop:
    url: "http://<HA-IP>:8099/stop?token=YOURTOKEN&camera={{ camera }}"
    method: post
```

Call `rest_command.vigil_start` with `camera` set to a number (`0`), a stream name
(`vigil_front_door`), or `all`. With a single camera you can leave `camera` out of the URL.
Sessions last up to 30 minutes. Each running camera uses its own headless browser, so start
only the ones you are watching.

## Notes

- Needs an x86-64 (amd64) machine; it runs real Google Chrome inside the app.
- The first install takes a few minutes while Chrome downloads.
- Your credentials stay in this app's options on your own Home Assistant.

## Always on (for Frigate)

List cameras in the `always_on` option (a camera name, a stream name, a number, or `all`) and the app keeps
a session running for them from start-up: it starts a fresh one every 25 minutes and restarts one that
stops delivering video. Expect a gap of 20 to 40 seconds each time a session is replaced, and the camera
stays awake. This is experimental; Netvue may limit very long sessions.
