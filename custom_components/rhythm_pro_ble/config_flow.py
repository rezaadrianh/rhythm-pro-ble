"""Configure a Rhythm Pro BLE tape light by its Bluetooth address."""

import re

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import DEVICE_NAME, DOMAIN

ADDRESS_PATTERN = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


class RhythmProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create one config entry per controller."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        address = ""
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            if ADDRESS_PATTERN.fullmatch(address):
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=DEVICE_NAME, data={CONF_ADDRESS: address}
                )
            errors[CONF_ADDRESS] = "invalid_address"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS, default=address): str}),
            errors=errors,
        )
