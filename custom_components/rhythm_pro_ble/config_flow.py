"""Find or manually configure a Rhythm Pro BLE tape light."""

import re

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import DEVICE_NAME, DOMAIN

ADDRESS_PATTERN = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")
ADVERTISED_NAMES = {"tape lights", "rhythm pro"}


class RhythmProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create one config entry per controller."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["scan", "manual"])

    async def async_step_scan(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        configured = self._async_current_ids()
        devices: dict[str, str] = {}
        for info in bluetooth.async_discovered_service_info(self.hass, connectable=True):
            address = info.address.upper()
            name = info.name.strip()
            if (
                name.casefold() in ADVERTISED_NAMES
                and ADDRESS_PATTERN.fullmatch(address)
                and address not in configured
            ):
                devices[address] = name

        if not devices:
            return await self.async_step_scan_empty()

        errors = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            if address in devices:
                return await self._async_create_device(address)
            errors[CONF_ADDRESS] = "device_unavailable"

        options = [
            {"value": address, "label": f"{name} ({address})"}
            for address, name in sorted(devices.items())
        ]
        return self.async_show_form(
            step_id="scan",
            data_schema=vol.Schema({
                vol.Required(CONF_ADDRESS): SelectSelector(
                    SelectSelectorConfig(options=options)
                )
            }),
            errors=errors,
        )

    async def async_step_scan_empty(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="scan_empty", menu_options=["scan", "manual"]
        )

    async def async_step_manual(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        address = ""
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            if ADDRESS_PATTERN.fullmatch(address):
                return await self._async_create_device(address)
            errors[CONF_ADDRESS] = "invalid_address"

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS, default=address): str}),
            errors=errors,
        )

    async def _async_create_device(self, address: str) -> ConfigFlowResult:
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=DEVICE_NAME, data={CONF_ADDRESS: address})
