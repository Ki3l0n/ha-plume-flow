"""Mapping from raw log channels to the pollutants the app displays.

Each pollutant is read from one raw channel of the newest per-minute record
and passed through a linear fit ``value = slope * channel + intercept``.

The channel assignment is firm (it matches the app's magnitude ordering):
    channel 1 -> NO2
    channel 2 -> PM2.5
    channel 3 -> VOC
    channel 4 -> PM10
    channel 6 -> (humidity / temperature, unconfirmed)
    channel 8 -> (constant 100, unconfirmed)

The slopes/intercepts below are PROVISIONAL: they are fitted from a single
simultaneous app reading, so only their general scale is trustworthy. Add
more ``(channel_value, app_value)`` pairs per pollutant and refit (a plain
least-squares line) to improve them. With one point the intercept is forced
to 0.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Calibration:
    channel: int
    slope: float
    intercept: float = 0.0
    # The (raw_channel, app_value) samples the fit is based on, for the record.
    samples: tuple[tuple[float, float], ...] = ()

    def apply(self, channels: dict[int, float]) -> float | None:
        raw = channels.get(self.channel)
        if raw is None:
            return None
        value = self.slope * raw + self.intercept
        return round(max(value, 0.0), 1)


# Fitted from one sample: app PM2.5=57, PM10=28, NO2=2, VOC=12 against the
# newest captured record ch1=2.48, ch2=148.0, ch3=22.67, ch4=24.28.
CALIBRATION: dict[str, Calibration] = {
    "no2": Calibration(channel=1, slope=0.81, samples=((2.48, 2.0),)),
    "pm25": Calibration(channel=2, slope=0.385, samples=((148.0, 57.0),)),
    "voc": Calibration(channel=3, slope=0.53, samples=((22.67, 12.0),)),
    "pm10": Calibration(channel=4, slope=1.15, samples=((24.28, 28.0),)),
}
