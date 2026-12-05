"""Constants for the Plume Flow 2 integration.

Service/characteristic UUIDs and the auth key come from the community
reverse engineering in https://github.com/moohan/flow-bt (MIT). The live
measurement registers and their layout were reverse engineered from an
HCI capture of the official app talking to firmware v310.
"""

DOMAIN = "plume_flow"

SERVICE_UUID = "30390100-4e55-4c10-9dce-b654f35fdf99"
UUID_AUTH = "30390201-4e55-4c10-9dce-b654f35fdf99"
UUID_COMMAND = "30390101-4e55-4c10-9dce-b654f35fdf99"
UUID_BATTERY = "00002a19-0000-1000-8000-00805f9b34fb"

# Readable measurement registers (service 30390300).
#   LIVE_MEAS holds six little-endian float32 values; from the HCI capture
#   and a device read these are, best guess, PM2.5, PM1, PM10, NO2, VOC and
#   a sixth value (humidity / confidence, seen as 100.0). Confirm with one
#   simultaneous app reading before trusting the labels.
UUID_LIVE_MEAS = "30390304-4e55-4c10-9dce-b654f35fdf99"
UUID_LIVE_AUX1 = "30390301-4e55-4c10-9dce-b654f35fdf99"
UUID_LIVE_AUX3 = "30390303-4e55-4c10-9dce-b654f35fdf99"

# Static key, identical for every Flow 2 unit.
AUTH_KEY = bytes([0xA5, 0x97, 0x14, 0x69, 0x30, 0xB0, 0x13, 0x03])
# Writing 0x02 to the command characteristic makes the device refresh its
# registers; it replies with a 7-byte indicate ack (01 02 00 + pointer).
CMD_ACTIVATE = bytes([0x02])

# Best-guess index of each pollutant in the LIVE_MEAS float array. These are
# provisional and easy to change once calibrated against the app.
MEAS_FIELDS = {
    "pm25": 0,
    "pm1": 1,
    "pm10": 2,
    "no2": 3,
    "voc": 4,
    "humidity": 5,
}

# How often to connect, read the registers and disconnect (seconds).
UPDATE_INTERVAL = 300
# How long to wait for the activate ack before reading anyway.
ACK_WAIT = 6.0
