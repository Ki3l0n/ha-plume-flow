"""Constants for the Plume Flow 2 integration.

Service/characteristic UUIDs and the auth key come from the community
reverse engineering in https://github.com/moohan/flow-bt (MIT). The live
log-stream protocol (command sequence, paging, per-minute record layout)
was reverse engineered from an HCI capture of the official app on
firmware v310.
"""

DOMAIN = "plume_flow"

SERVICE_UUID = "30390100-4e55-4c10-9dce-b654f35fdf99"
UUID_AUTH = "30390201-4e55-4c10-9dce-b654f35fdf99"
UUID_COMMAND = "30390101-4e55-4c10-9dce-b654f35fdf99"
UUID_DATA = "30390102-4e55-4c10-9dce-b654f35fdf99"
UUID_BATTERY = "00002a19-0000-1000-8000-00805f9b34fb"

# Static key, identical for every Flow 2 unit.
AUTH_KEY = bytes([0xA5, 0x97, 0x14, 0x69, 0x30, 0xB0, 0x13, 0x03])

# Command sequence that makes the device stream its log. The app then pages
# backwards (newest first) with 0x06 cursors; we only need the first page.
CMD_ACTIVATE = bytes([0x02])
CMD_PREPARE = bytes([0x03])
CMD_READ_PAGE = bytes.fromhex("010500")

# Each per-minute record is a set of sub-records: type(1) + ts(4, LE) +
# value(4, LE float32) + metadata. The device RTC is not wall-clock; only
# relative ordering (highest ts = newest) is meaningful.
RECORD_CHANNELS = (1, 2, 3, 4, 6, 8)
TS_MIN = 0x50000000
TS_MAX = 0x80000000

# How often to connect, pull the latest record and disconnect (seconds).
UPDATE_INTERVAL = 300
ACK_WAIT = 4.0          # wait for each command ack
PAGE_TIMEOUT = 15.0     # overall cap on collecting the first page
IDLE_GAP = 1.5          # stop collecting once this long passes with no data
PAGE_ATTEMPTS = 3       # retry the read sequence if the first page is empty
# Keep showing the last reading through brief outages (app contention, a
# missed poll) before marking sensors unavailable.
AVAILABLE_GRACE = 1200  # seconds

# Plume AQI bands (from the app: Moderate <=50, High 51-100). The overall
# AQI equals the max of the pollutant sub-indices.
AQI_CATEGORIES = ("low", "moderate", "high", "very_high", "excessive")
AQI_BANDS = ((20, "low"), (50, "moderate"), (100, "high"), (150, "very_high"))
