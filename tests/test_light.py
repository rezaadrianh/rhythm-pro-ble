"""BLE transport tests using Home Assistant Core with a simulated controller."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.rhythm_pro_ble import light


def controller():
    client = MagicMock(is_connected=True)
    char = client.services.get_service.return_value.get_characteristic.return_value
    char.properties = ["write-without-response"]
    char.max_write_without_response_size = 20
    client.write_gatt_char = AsyncMock()
    client.disconnect = AsyncMock()
    return client


class TestLight(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.lamp = light.RhythmProLight("AA:BB:CC:DD:EE:FF")
        self.lamp.hass = MagicMock()
        self.lamp.hass.async_create_task = asyncio.create_task
        self.lamp.async_write_ha_state = MagicMock()
        self.lamp._attr_is_on = True
        self.client = controller()
        self.lookup = self.enterContext(
            patch.object(light.bluetooth, "async_ble_device_from_address")
        )
        self.connect = self.enterContext(
            patch.object(light, "establish_connection", AsyncMock(return_value=self.client))
        )

    async def asyncTearDown(self):
        if not self.lamp._removed:
            await self.lamp.async_will_remove_from_hass()

    async def test_reuse_without_new_advertisement(self):
        await self.lamp.async_turn_on(brightness=82)
        self.lookup.return_value = None
        await self.lamp.async_turn_on(rgb_color=(225, 35, 20))
        self.connect.assert_awaited_once()
        self.lookup.assert_called_once()
        self.client.disconnect.assert_not_awaited()
        self.assertEqual(self.client.write_gatt_char.await_count, 2)
        self.assertEqual(self.lamp.brightness, 82)
        self.assertEqual(self.lamp.rgb_color, (225, 35, 20))

    async def test_slider_burst_during_connection(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_connect(*args, **kwargs):
            started.set()
            await release.wait()
            return self.client

        self.connect.side_effect = slow_connect
        first = asyncio.create_task(self.lamp.async_turn_on(brightness=1))
        await asyncio.wait_for(started.wait(), timeout=2)
        changes = [asyncio.create_task(self.lamp.async_turn_on(brightness=x))
                   for x in range(2, 51)]
        changes.append(asyncio.create_task(self.lamp.async_turn_on(rgb_color=(10, 20, 30))))
        await asyncio.sleep(0)
        release.set()
        await asyncio.gather(first, *changes)
        self.client.write_gatt_char.assert_awaited_once()
        self.assertEqual(self.lamp.brightness, 50)
        self.assertEqual(self.lamp.rgb_color, (10, 20, 30))

    async def test_off_separates_batches(self):
        await asyncio.gather(
            self.lamp.async_turn_on(brightness=42),
            self.lamp.async_turn_off(),
            self.lamp.async_turn_on(rgb_color=(30, 90, 120)),
        )
        self.assertEqual(self.client.write_gatt_char.await_count, 4)
        self.assertTrue(self.lamp.is_on)
        self.assertEqual(self.lamp.brightness, 42)
        self.assertEqual(self.lamp.rgb_color, (30, 90, 120))
        await self.lamp.async_turn_on(brightness=0)
        self.assertFalse(self.lamp.is_on)

    async def test_idle_then_reconnect_and_unload(self):
        second = controller()
        self.connect.side_effect = [self.client, second]
        with patch.object(light, "_IDLE_SECONDS", 0.01):
            await self.lamp.async_turn_on(brightness=5)
            await asyncio.sleep(0.06)
        self.client.disconnect.assert_awaited_once()
        await self.lamp.async_turn_on(brightness=80)
        second.write_gatt_char.assert_awaited_once()
        timer = self.lamp._idle_timer
        await self.lamp.async_will_remove_from_hass()
        self.assertTrue(timer.cancelled())
        second.disconnect.assert_awaited_once()
        with self.assertRaises(light.HomeAssistantError):
            await self.lamp.async_turn_off()

    async def test_stale_write_retries_once(self):
        second = controller()
        self.connect.side_effect = [self.client, second]
        await self.lamp.async_turn_on(brightness=4)
        self.client.write_gatt_char.side_effect = light.BleakError("lost")
        await self.lamp.async_turn_on(brightness=128)
        self.client.disconnect.assert_awaited_once()
        second.write_gatt_char.assert_awaited_once()
        self.assertEqual(self.lamp.brightness, 128)

    async def test_failed_retry_preserves_last_success(self):
        second = controller()
        self.connect.side_effect = [self.client, second]
        await self.lamp.async_turn_on(brightness=20)
        for client in (self.client, second):
            client.write_gatt_char.side_effect = light.BleakError("lost")
        with self.assertRaises(light.HomeAssistantError):
            await self.lamp.async_turn_on(brightness=40)
        self.assertEqual(self.connect.await_count, 2)
        self.assertEqual(self.lamp.brightness, 20)
        second.disconnect.assert_awaited_once()

    async def test_dropped_link_opens_a_new_connection(self):
        await self.lamp.async_turn_on(brightness=10)
        self.client.is_connected = False
        self.connect.return_value = controller()
        await self.lamp.async_turn_off()
        self.connect.return_value.write_gatt_char.assert_awaited_once()
        self.assertFalse(self.lamp.is_on)
