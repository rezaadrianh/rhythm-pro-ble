"""Power, static RGB and brightness for a Rhythm Pro BLE tape light."""

import asyncio
from dataclasses import dataclass, field
import logging
from typing import Any

from bleak.backends.characteristic import BleakGATTCharacteristic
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
_IDLE_SECONDS = 30
_WRITE_INTERVAL = 0.05


@dataclass
class _Adjustment:
    """Combine slider changes until the BLE link is ready to write."""

    rgb: tuple[int, int, int] | None
    brightness: int | None
    task: asyncio.Task[None] = field(init=False, repr=False)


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
        self._client: BleakClientWithServiceCache | None = None
        self._idle_timer: asyncio.TimerHandle | None = None
        self._next_write = 0.0
        self._pending: _Adjustment | None = None
        self._removed = False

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
        if rgb is None and brightness is None:
            await self._async_power(True)
            return

        if (change := self._pending) is None:
            change = self._pending = _Adjustment(rgb, brightness)
            change.task = self.hass.async_create_task(self._async_send(True, change))
        else:
            if rgb is not None:
                change.rgb = rgb
            if brightness is not None:
                change.brightness = brightness
        await asyncio.shield(change.task)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_power(False)

    async def _async_power(self, on: bool) -> None:
        # A power command separates two groups of slider changes.
        self._pending = None
        await self.hass.async_create_task(self._async_send(on))

    async def async_will_remove_from_hass(self) -> None:
        self._removed = True
        async with self._write_lock:
            self._cancel_idle_timer()
            await self._async_disconnect()
        await super().async_will_remove_from_hass()

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _idle_expired(self) -> None:
        self._idle_timer = None
        self.hass.async_create_task(self._async_close_idle())

    async def _async_close_idle(self) -> None:
        async with self._write_lock:
            if self._idle_timer is None:
                await self._async_disconnect()

    async def _async_disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None and client.is_connected:
            try:
                async with asyncio.timeout(5):
                    await client.disconnect()
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("Could not disconnect %s: %s", self._address, err)

    async def _async_connect(self) -> BleakClientWithServiceCache:
        if self._client is not None and self._client.is_connected:
            return self._client
        device = bluetooth.async_ble_device_from_address(
            self.hass, self._address, connectable=True
        )
        if device is None:
            raise HomeAssistantError(
                f"No connectable Bluetooth advertisement from {DEVICE_NAME} "
                f"({self._address})"
            )
        self._client = await establish_connection(
            BleakClientWithServiceCache, device, DEVICE_NAME, max_attempts=2
        )
        return self._client

    @staticmethod
    def _characteristic(client: BleakClientWithServiceCache) -> BleakGATTCharacteristic:
        service = client.services.get_service(SERVICE_UUID)
        characteristic = (
            service.get_characteristic(WRITE_CHARACTERISTIC_UUID)
            if service is not None else None
        )
        if (
            characteristic is None
            or "write-without-response" not in characteristic.properties
            or characteristic.max_write_without_response_size < FRAME_LENGTH
        ):
            raise HomeAssistantError(
                f"{DEVICE_NAME} did not expose a compatible BLE write characteristic"
            )
        return characteristic

    async def _async_send(self, on: bool, change: _Adjustment | None = None) -> None:
        async with self._write_lock:
            self._cancel_idle_timer()
            try:
                if self._removed:
                    raise HomeAssistantError(f"{DEVICE_NAME} was unloaded")
                async with asyncio.timeout(22):
                    reused = self._client is not None and self._client.is_connected
                    try:
                        await self._async_write(on, change)
                    except (BleakError, TimeoutError, OSError):
                        if not reused:
                            raise
                        # A cached connection may go stale before BLE reports a drop.
                        await self._async_disconnect()
                        await self._async_write(on, change)
                self._idle_timer = asyncio.get_running_loop().call_later(
                    _IDLE_SECONDS, self._idle_expired
                )
            except (BleakError, TimeoutError, OSError) as err:
                raise HomeAssistantError(
                    f"BLE light control failed for {DEVICE_NAME} ({self._address}): {err}"
                ) from err
            finally:
                if change is self._pending:
                    self._pending = None
                if self._idle_timer is None:
                    await self._async_disconnect()

    async def _async_write(self, on: bool, change: _Adjustment | None) -> None:
        client = await self._async_connect()
        characteristic = self._characteristic(client)
        loop = asyncio.get_running_loop()
        if (delay := self._next_write - loop.time()) > 0:
            await asyncio.sleep(delay)
        if change is None or not self._attr_is_on:
            await client.write_gatt_char(
                characteristic, self._packets.power(on), response=False
            )
            self._next_write = loop.time() + (0.15 if on else _WRITE_INTERVAL)
            self._attr_is_on = on
            self.async_write_ha_state()
            if change is None:
                return
            await asyncio.sleep(0.15)

        # Freeze this frame before yielding. Later changes start a new frame.
        if change is self._pending:
            self._pending = None
        color = tuple(change.rgb) if change.rgb is not None else self._attr_rgb_color
        level = change.brightness if change.brightness is not None else self._attr_brightness
        value = self._packets.rgb(*color, level_percent=level * 100 / 255)
        await client.write_gatt_char(characteristic, value, response=False)
        self._next_write = loop.time() + _WRITE_INTERVAL
        self._attr_rgb_color = color
        self._attr_brightness = level
        self.async_write_ha_state()
