"""Tests for the reverse-engineered Emerald BLE packet decoder."""

from datetime import datetime
import importlib.util
from pathlib import Path
import sys

MODULE_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "emerald_energy_advisor"
    / "protocol.py"
)
SPEC = importlib.util.spec_from_file_location("emerald_protocol", MODULE_PATH)
assert SPEC and SPEC.loader
protocol = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = protocol
SPEC.loader.exec_module(protocol)


def _packed_date(value: datetime) -> int:
    return (
        ((value.year - 2000) << 26)
        | (value.month << 22)
        | (value.day << 17)
        | (value.hour << 12)
        | (value.minute << 6)
        | value.second
    )


def test_parse_30_second_power_notification() -> None:
    timestamp = datetime(2024, 3, 10, 14, 23, 42)
    data = (
        bytes.fromhex("0001020a06")
        + _packed_date(timestamp).to_bytes(4, "big")
        + (12).to_bytes(2, "big")
    )

    sample = protocol.parse_notification(data, 1000)

    assert sample is not None
    assert sample.timestamp == timestamp
    assert sample.pulses == 12
    assert sample.power_w == 1440


def test_ignore_other_or_malformed_packets() -> None:
    assert protocol.parse_notification(bytes.fromhex("00010202040000000000"), 1000) is None
    assert protocol.parse_notification(bytes.fromhex("0001020a06"), 1000) is None


def test_invalid_timestamp_keeps_power_sample() -> None:
    data = bytes.fromhex("0001020a06") + bytes(4) + (1).to_bytes(2, "big")

    sample = protocol.parse_notification(data, 1000)

    assert sample is not None
    assert sample.timestamp is None
    assert sample.power_w == 120
