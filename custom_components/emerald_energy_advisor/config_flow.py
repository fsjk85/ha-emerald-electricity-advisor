"""Config flow for the Emerald Electricity Advisor integration."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers import selector

from .const import (
    CONF_PAIRING_CODE,
    CONF_PULSES_PER_KWH,
    DEFAULT_PULSES_PER_KWH,
    DOMAIN,
)


def _normalise_address(address: str) -> str:
    """Normalise a conventional Bluetooth MAC address."""
    return address.strip().upper().replace("-", ":")


def _pairing_code(value: Any) -> str:
    """Validate and preserve a six-digit passkey, including leading zeroes."""
    code = str(value).strip()
    if len(code) != 6 or not code.isdigit():
        raise vol.Invalid("Pairing code must contain exactly six digits")
    return code


def _positive_int(value: Any) -> int:
    result = vol.Coerce(int)(value)
    if result <= 0:
        raise vol.Invalid("Pulse rate must be positive")
    return result


class EmeraldConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle Emerald Electricity Advisor setup."""

    VERSION = 1

    def __init__(self) -> None:
        super().__init__()
        self._address: str | None = None
        self._name = "Emerald Electricity Advisor"

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle Bluetooth discovery."""
        if not discovery_info.connectable:
            return self.async_abort(reason="not_connectable")

        self._address = discovery_info.address
        self._name = discovery_info.name or self._name
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_credentials()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle manually initiated setup."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = _normalise_address(user_input[CONF_ADDRESS])
            if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                self._address = address
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return await self.async_step_credentials()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): str
                }
            ),
            errors=errors,
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the passkey and electricity meter pulse rate."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                pairing_code = _pairing_code(user_input[CONF_PAIRING_CODE])
            except vol.Invalid:
                errors[CONF_PAIRING_CODE] = "invalid_pairing_code"

            try:
                pulses_per_kwh = _positive_int(user_input[CONF_PULSES_PER_KWH])
            except (TypeError, ValueError, vol.Invalid):
                errors[CONF_PULSES_PER_KWH] = "invalid_pulse_rate"

            if not errors:
                assert self._address is not None
                return self.async_create_entry(
                    title=self._name,
                    data={
                        CONF_ADDRESS: self._address,
                        CONF_PAIRING_CODE: pairing_code,
                        CONF_PULSES_PER_KWH: pulses_per_kwh,
                    },
                )

        return self.async_show_form(
            step_id="credentials",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PAIRING_CODE): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD,
                            autocomplete="off",
                        )
                    ),
                    vol.Required(
                        CONF_PULSES_PER_KWH, default=DEFAULT_PULSES_PER_KWH
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1,
                            step=1,
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"name": self._name},
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> EmeraldOptionsFlow:
        """Return the options flow."""
        return EmeraldOptionsFlow()


class EmeraldOptionsFlow(config_entries.OptionsFlow):
    """Update pairing and pulse-rate settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                pairing_code = _pairing_code(user_input[CONF_PAIRING_CODE])
            except vol.Invalid:
                errors[CONF_PAIRING_CODE] = "invalid_pairing_code"

            try:
                pulses_per_kwh = _positive_int(user_input[CONF_PULSES_PER_KWH])
            except (TypeError, ValueError, vol.Invalid):
                errors[CONF_PULSES_PER_KWH] = "invalid_pulse_rate"

            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_PAIRING_CODE: pairing_code,
                        CONF_PULSES_PER_KWH: pulses_per_kwh,
                    }
                )

        settings = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_PAIRING_CODE,
                        default=settings[CONF_PAIRING_CODE],
                    ): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD,
                            autocomplete="off",
                        )
                    ),
                    vol.Required(
                        CONF_PULSES_PER_KWH,
                        default=settings[CONF_PULSES_PER_KWH],
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1,
                            step=1,
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            errors=errors,
        )
