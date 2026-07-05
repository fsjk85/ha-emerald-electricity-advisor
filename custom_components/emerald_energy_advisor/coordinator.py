"""Connection and state management for an Emerald Electricity Advisor."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import date, datetime
import logging
from typing import Any

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    establish_connection,
)

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    BATTERY_CHAR_UUID,
    ENABLE_AUTO_UPLOAD,
    READ_CHAR_UUID,
    STORAGE_SAVE_DELAY,
    STORAGE_VERSION,
    WRITE_CHAR_UUID,
)
from .pairing import emerald_pairing_agent
from .protocol import parse_notification

_LOGGER = logging.getLogger(__name__)

RECONNECT_MIN_SECONDS = 5
RECONNECT_MAX_SECONDS = 60


@dataclass(frozen=True, slots=True)
class EmeraldState:
    """Current advisor values."""

    connected: bool = False
    power_w: float | None = None
    energy_kwh: float = 0.0
    daily_energy_kwh: float = 0.0
    battery_percent: int | None = None
    sample_time: datetime | None = None
    daily_date: date | None = None
    last_packet: str | None = None


class EmeraldCoordinator(DataUpdateCoordinator[EmeraldState]):
    """Maintain the BLE connection and dispatch push updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        address: str,
        pairing_code: int,
        pulses_per_kwh: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"Emerald Electricity Advisor {address}",
            update_interval=None,
        )
        self.address = address
        self.pairing_code = pairing_code
        self.pulses_per_kwh = pulses_per_kwh
        self.data = EmeraldState(daily_date=dt_util.now().date())
        storage_id = address.lower().replace(":", "")
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"emerald_energy_advisor.{storage_id}"
        )
        self._client: BleakClient | None = None
        self._runner: asyncio.Task[None] | None = None
        self._stopping = asyncio.Event()
        self._disconnected = asyncio.Event()

    async def async_load(self) -> None:
        """Restore accumulated energy across Home Assistant restarts."""
        stored = await self._store.async_load()
        if not stored:
            return

        try:
            stored_day = date.fromisoformat(stored["daily_date"])
            today = dt_util.now().date()
            self.data = replace(
                self.data,
                energy_kwh=max(0.0, float(stored["energy_kwh"])),
                daily_energy_kwh=(
                    max(0.0, float(stored["daily_energy_kwh"]))
                    if stored_day == today
                    else 0.0
                ),
                daily_date=today,
                last_packet=stored.get("last_packet"),
            )
        except (KeyError, TypeError, ValueError):
            _LOGGER.warning("Ignoring invalid stored Emerald energy state")

    @callback
    def async_start(self) -> None:
        """Start the reconnect loop."""
        if self._runner is None:
            self._runner = self.hass.async_create_task(
                self._async_connection_loop(),
                f"emerald_energy_advisor_{self.address}",
            )

    async def async_stop(self) -> None:
        """Stop connecting and persist the latest counters."""
        self._stopping.set()
        if self._runner:
            self._runner.cancel()
            await asyncio.gather(self._runner, return_exceptions=True)
            self._runner = None
        if self._client and self._client.is_connected:
            await self._client.disconnect()
        await self._store.async_save(self._storage_data())

    async def _async_connection_loop(self) -> None:
        """Connect, subscribe, and reconnect for the entry's lifetime."""
        delay = RECONNECT_MIN_SECONDS
        while not self._stopping.is_set():
            device = await self._ble_device()
            if device is None:
                _LOGGER.debug(
                    "Emerald advisor %s is not currently visible to a connectable adapter",
                    self.address,
                )
                await self._async_wait_or_stop(delay)
                delay = min(delay * 2, RECONNECT_MAX_SECONDS)
                continue

            self._disconnected.clear()
            try:
                _LOGGER.debug(
                    "Connecting to Emerald advisor %s via Bluetooth source %s",
                    self.address,
                    device.details,
                )
                async with emerald_pairing_agent(device, self.pairing_code):
                    client = await establish_connection(
                        BleakClientWithServiceCache,
                        device,
                        device.name or self.address,
                        disconnected_callback=self._on_disconnect,
                        pair=True,
                    )
                self._client = client
                _LOGGER.debug("Connected to Emerald advisor %s", self.address)
                await client.start_notify(READ_CHAR_UUID, self._on_power_notification)
                _LOGGER.debug(
                    "Subscribed to Emerald power notifications for %s", self.address
                )
                await self._async_setup_battery(client)
                await client.write_gatt_char(
                    WRITE_CHAR_UUID, ENABLE_AUTO_UPLOAD, response=False
                )
                _LOGGER.debug(
                    "Enabled 30-second automatic uploads for Emerald advisor %s",
                    self.address,
                )
                self.async_set_updated_data(replace(self.data, connected=True))
                delay = RECONNECT_MIN_SECONDS
                await self._async_wait_for_disconnect_or_stop()
            except (BleakError, TimeoutError, EOFError, BrokenPipeError):
                _LOGGER.warning(
                    "Communication with Emerald advisor %s failed; retrying",
                    self.address,
                    exc_info=True,
                )
            finally:
                self.async_set_updated_data(replace(self.data, connected=False))
                if self._client and self._client.is_connected:
                    await self._client.disconnect()
                self._client = None

            if not self._stopping.is_set():
                await self._async_wait_or_stop(delay)
                delay = min(delay * 2, RECONNECT_MAX_SECONDS)

    async def _ble_device(self) -> BLEDevice | None:
        """Get the device through HA so it can select an ESPHome proxy."""
        return bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )

    async def _async_setup_battery(self, client: BleakClient) -> None:
        """Read and subscribe to the standard battery characteristic if present."""
        try:
            battery = await client.read_gatt_char(BATTERY_CHAR_UUID)
            self._update_battery(battery)
            await client.start_notify(BATTERY_CHAR_UUID, self._on_battery_notification)
        except (BleakError, KeyError):
            _LOGGER.debug("Battery characteristic is unavailable", exc_info=True)

    @callback
    def _on_disconnect(self, _client: BleakClient) -> None:
        """Wake the connection loop after an unexpected disconnect."""
        _LOGGER.debug("Emerald advisor %s disconnected", self.address)
        self._disconnected.set()

    @callback
    def _on_power_notification(self, _characteristic: Any, data: bytearray) -> None:
        """Handle a live 30-second pulse packet."""
        raw = bytes(data)
        _LOGGER.debug("Emerald notification from %s: %s", self.address, raw.hex())
        sample = parse_notification(raw, self.pulses_per_kwh)
        if sample is None:
            _LOGGER.debug("Ignoring unsupported Emerald notification: %s", raw.hex())
            return

        packet_key = raw.hex()
        if packet_key == self.data.last_packet:
            return

        now = dt_util.now()
        today = now.date()
        daily_energy = self.data.daily_energy_kwh
        if self.data.daily_date != today:
            daily_energy = 0.0

        interval_kwh = sample.pulses / self.pulses_per_kwh
        local_tz = dt_util.get_time_zone(self.hass.config.time_zone)
        sample_time = (
            sample.timestamp.replace(tzinfo=local_tz) if sample.timestamp else now
        )
        new_state = replace(
            self.data,
            connected=True,
            power_w=round(sample.power_w, 3),
            energy_kwh=self.data.energy_kwh + interval_kwh,
            daily_energy_kwh=daily_energy + interval_kwh,
            daily_date=today,
            sample_time=sample_time,
            last_packet=packet_key,
        )
        _LOGGER.debug(
            "Decoded Emerald sample for %s: pulses=%s power=%s W",
            self.address,
            sample.pulses,
            sample.power_w,
        )
        self.async_set_updated_data(new_state)
        self._store.async_delay_save(self._storage_data, STORAGE_SAVE_DELAY)

    @callback
    def _on_battery_notification(self, _characteristic: Any, data: bytearray) -> None:
        """Handle a standard battery-level notification."""
        self._update_battery(data)

    @callback
    def _update_battery(self, data: bytes | bytearray) -> None:
        if data:
            _LOGGER.debug(
                "Emerald battery update for %s: %s%%", self.address, int(data[0])
            )
            self.async_set_updated_data(
                replace(self.data, battery_percent=min(100, max(0, int(data[0]))))
            )

    def _storage_data(self) -> dict[str, Any]:
        """Build the persistent subset of state."""
        return {
            "energy_kwh": self.data.energy_kwh,
            "daily_energy_kwh": self.data.daily_energy_kwh,
            "daily_date": (self.data.daily_date or dt_util.now().date()).isoformat(),
            "last_packet": self.data.last_packet,
        }

    async def _async_wait_or_stop(self, delay: float) -> None:
        try:
            await asyncio.wait_for(self._stopping.wait(), timeout=delay)
        except TimeoutError:
            pass

    async def _async_wait_for_disconnect_or_stop(self) -> None:
        disconnect_task = asyncio.create_task(self._disconnected.wait())
        stop_task = asyncio.create_task(self._stopping.wait())
        done, pending = await asyncio.wait(
            (disconnect_task, stop_task), return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
