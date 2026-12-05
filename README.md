# Plume Flow 2 for Home Assistant (Bluetooth)

Local Bluetooth integration for the Plume Labs Flow 2. It works through any
connectable adapter, including an ESPHome Bluetooth proxy such as the
Everything Presence One or Lite.

Protocol from the community reverse engineering at https://github.com/moohan/flow-bt (MIT).

## How it works
Every 5 minutes it connects to the Flow, writes the static auth key, subscribes to
notifications, sends the activate command (`0x02`), takes one 20-byte live packet,
reads battery (0x2A19) and disconnects.

## Entities
- **PM2.5**: float32 LE at offset 8 (this field is known)
- **Battery**
- **Raw live packet** (diagnostic): the hex packet, with every float32 and uint16
  interpretation as attributes. Use it to map PM1, PM10, NO2 and VOC against the app.

## Install
Copy `custom_components/plume_flow` to `/config/custom_components/`, restart HA,
then go to Settings → Devices & services → Add integration → **Plume Flow 2**.

## Requirements and troubleshooting
- The ESPHome proxy must be **active**: `bluetooth_proxy: active: true`.
- **Close or force-stop the Flow phone app.** The Flow accepts one central at a time.
- If the device is not listed, find its MAC under Settings → Bluetooth →
  Advertisement monitor, and enter it manually.
- Debug logs: `logger: logs: custom_components.plume_flow: debug` prints every notification.


## How readings work (firmware v310)

The device does not expose a simple live packet. It keeps a per-minute log,
unlocked with a static key, that the official app streams. This integration
replicates the app's command sequence (activate, prepare, read first page),
reads only the newest record, and decodes its raw channels:

| channel | pollutant |
|---|---|
| 1 | NO2 |
| 2 | PM2.5 |
| 3 | VOC |
| 4 | PM10 |

The app shows **calibrated** values, and that calibration is not in the
Bluetooth data. `calibration.py` applies a linear fit per pollutant to
approximate it. The shipped fit is from a single reading and is provisional;
collect more `(channel, app value)` pairs across different pollution levels
and refit for accuracy. The **Raw channels** diagnostic sensor exposes the
unprocessed values as attributes.
