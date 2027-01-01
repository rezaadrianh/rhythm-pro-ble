"""Power, static RGB and brightness for a Rhythm Pro BLE tape light."""

import asyncio
import logging
from typing import Any

from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoredExtraData, RestoreEntity

from .const import DEVICE_NAME, DOMAIN
from .protocol import FRAME_LENGTH, PacketSession, SERVICE_UUID, WRITE_CHARACTERISTIC_UUID

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([RhythmProLight(entry.data[CONF_ADDRESS])])


class RhythmProLight(LightEntity, RestoreEntity):
    """Represent the last successful BLE write as an assumed light state."""

    _attr_assumed_state = True
    _attr_color_mode = ColorMode.RGB
    _attr_brightness = 255
    _attr_rgb_color = (255, 255, 255)
    _attr_has_entity_name = True
    _attr_is_on = None
    _attr_name = None
    _attr_should_poll = False
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, address: str) -> None:
        self._address = address
        self._attr_unique_id = address
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)}, name=DEVICE_NAME
        )
        self._packets = PacketSession()
        self._write_lock = asyncio.Lock()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous is not None and previous.state in (STATE_ON, STATE_OFF):
            self._attr_is_on = previous.state == STATE_ON
        if (extra := await self.async_get_last_extra_data()) is not None:
            data = extra.as_dict()
            self._attr_rgb_color = tuple(data[ATTR_RGB_COLOR])
            self._attr_brightness = data[ATTR_BRIGHTNESS]

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Keep the last color and brightness even when the light is off."""
        return RestoredExtraData({
            ATTR_RGB_COLOR: self._attr_rgb_color,
            ATTR_BRIGHTNESS: self._attr_brightness,
        })

    async def async_turn_on(self, **kwargs: Any) -> None:
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        rgb = kwargs.get(ATTR_RGB_COLOR)
        if brightness == 0 or (rgb is not None and not any(rgb)):
            await self.async_turn_off()
            return
        await self._async_set_light(True, rgb, brightness)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_light(False)

    async def _async_set_light(
        self,
        on: bool,
        rgb: tuple[int, int, int] | None = None,
        brightness: int | None = None,
    ) -> None:
        async with self._write_lock:
            device = bluetooth.async_ble_device_from_address(
                self.hass, self._address, connectable=True
            )
            if device is None:
                raise HomeAssistantError(
                    f"No connectable Bluetooth advertisement from {DEVICE_NAME} "
                    f"({self._address})"
                )

            client = None
            try:
                async with asyncio.timeout(22):
                    client = await establish_connection(
                        BleakClientWithServiceCache, device, DEVICE_NAME, max_attempts=2
                    )
                    service = client.services.get_service(SERVICE_UUID)
                    characteristic = (
                        service.get_characteristic(WRITE_CHARACTERISTIC_UUID)
                        if service is not None
                        else None
                    )
                    if (
                        characteristic is None
                        or "write-without-response" not in characteristic.properties
                        or characteristic.max_write_without_response_size < FRAME_LENGTH
                    ):
                        raise HomeAssistantError(
                            f"{DEVICE_NAME} did not expose a compatible BLE write characteristic"
                        )
                    set_color = rgb is not None or brightness is not None
                    if not set_color or not self._attr_is_on:
                        await client.write_gatt_char(
                            characteristic, self._packets.power(on), response=False
                        )
                        self._attr_is_on = on
                        self.async_write_ha_state()
                        if set_color:
                            await asyncio.sleep(0.15)

                    if set_color:
                        # The controller receives scaled RGB. Keep the original color
                        # so repeated brightness changes never compound the dimming.
                        color = tuple(rgb) if rgb is not None else self._attr_rgb_color
                        level = brightness if brightness is not None else self._attr_brightness
                        value = self._packets.rgb(*color, level_percent=level * 100 / 255)
                        await client.write_gatt_char(characteristic, value, response=False)
                        self._attr_rgb_color = color
                        self._attr_brightness = level
                        self.async_write_ha_state()

                    # Let the controller process the unacknowledged write before disconnecting.
                    await asyncio.sleep(0.25)
            except (BleakError, TimeoutError) as err:
                raise HomeAssistantError(
                    f"BLE light control failed for {DEVICE_NAME} ({self._address}): {err}"
                ) from err
            finally:
                if client is not None and client.is_connected:
                    try:
                        async with asyncio.timeout(5):
                            await client.disconnect()
                    except (BleakError, TimeoutError) as err:
                        _LOGGER.debug("Could not disconnect %s: %s", self._address, err)
