"""Decode the Emerald Electricity Advisor BLE protocol."""

from dataclasses import dataclass
from datetime import datetime

RETURN_30_SECOND_POWER = bytes.fromhex("0001020a06")


@dataclass(frozen=True, slots=True)
class PowerSample:
    """A decoded 30-second pulse sample."""

    timestamp: datetime | None
    pulses: int
    power_w: float


def decode_timestamp(value: int) -> datetime | None:
    """Decode Emerald's packed local date/time value."""
    try:
        return datetime(
            2000 + (value >> 26),
            (value >> 22) & 0x0F,
            (value >> 17) & 0x1F,
            (value >> 12) & 0x1F,
            (value >> 6) & 0x3F,
            value & 0x3F,
        )
    except ValueError:
        return None


def parse_notification(data: bytes, pulses_per_kwh: int) -> PowerSample | None:
    """Parse a live 30-second power notification."""
    if len(data) != 11 or data[:5] != RETURN_30_SECOND_POWER:
        return None
    if pulses_per_kwh <= 0:
        raise ValueError("pulses_per_kwh must be positive")

    packed_timestamp = int.from_bytes(data[5:9], "big")
    pulses = int.from_bytes(data[9:11], "big")

    # Each packet covers 30 seconds. A pulse represents 1 / pulse_rate kWh.
    power_w = pulses * 120_000 / pulses_per_kwh
    return PowerSample(decode_timestamp(packed_timestamp), pulses, power_w)
