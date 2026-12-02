"""Constants for the Plume Flow 2 integration.

Protocol details come from the community reverse engineering in
https://github.com/moohan/flow-bt (MIT licensed).
"""

DOMAIN = "plume_flow"

SERVICE_UUID = "30390100-4e55-4c10-9dce-b654f35fdf99"
UUID_AUTH = "30390201-4e55-4c10-9dce-b654f35fdf99"
UUID_COMMAND = "30390101-4e55-4c10-9dce-b654f35fdf99"
UUID_DATA = "30390102-4e55-4c10-9dce-b654f35fdf99"
UUID_BATTERY = "00002a19-0000-1000-8000-00805f9b34fb"

# Static key, identical for every Flow 2 unit.
AUTH_KEY = bytes([0xA5, 0x97, 0x14, 0x69, 0x30, 0xB0, 0x13, 0x03])
CMD_ACTIVATE = bytes([0x02])

LIVE_PACKET_SIZE = 20
PM25_OFFSET = 8

# How often to connect, grab a reading and disconnect (seconds).
UPDATE_INTERVAL = 300
# How long to wait for a live packet after each activate command.
LIVE_WAIT = 6.0
LIVE_ATTEMPTS = 3
