"""Emerald Electricity Advisor integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_PAIRING_CODE, CONF_PULSES_PER_KWH
from .coordinator import EmeraldCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Emerald Electricity Advisor integration domain."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up an Emerald Electricity Advisor config entry."""
    settings = {**entry.data, **entry.options}
    coordinator = EmeraldCoordinator(
        hass,
        entry,
        settings[CONF_ADDRESS],
        int(settings[CONF_PAIRING_CODE]),
        int(settings[CONF_PULSES_PER_KWH]),
    )
    await coordinator.async_load()
    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start()
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload after options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an Emerald Electricity Advisor config entry."""
    coordinator: EmeraldCoordinator = entry.runtime_data
    await coordinator.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
