"""Test BLE discovery and manual entry with the Home Assistant config flow."""

from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowManager, FlowResultType

from custom_components.rhythm_pro_ble import config_flow

NEW = "AA:BB:CC:DD:EE:01"
CONFIGURED = "AA:BB:CC:DD:EE:02"
OTHER = "AA:BB:CC:DD:EE:03"


class DiscoveryFlowManager(FlowManager):
    """Run the same step dispatch and validation as the live setup dialog."""

    async def async_create_flow(self, handler_key, *, context=None, data=None):
        flow = config_flow.RhythmProConfigFlow()
        flow.init_step = context["source"]
        return flow

    async def async_finish_flow(self, flow, result):
        return result


class TestConfigFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.flow = config_flow.RhythmProConfigFlow()
        self.flow.hass = object()
        self.flow.flow_id = "test"
        self.flow.handler = config_flow.DOMAIN
        self.flow.context = {}
        self.app_scan = self.enterContext(
            patch.object(config_flow.bluetooth, "async_discovered_service_info")
        )
        self.app_scan.return_value = [
            SimpleNamespace(address=NEW.lower(), name=" TAPE LIGHTS "),
            SimpleNamespace(address=NEW, name="TAPE LIGHTS"),
            SimpleNamespace(address=CONFIGURED, name="Rhythm Pro"),
            SimpleNamespace(address=OTHER, name="Headphones"),
        ]
        self.enterContext(
            patch.object(self.flow, "_async_current_ids", return_value={CONFIGURED})
        )
        self.unique_id = self.enterContext(
            patch.object(self.flow, "async_set_unique_id", new_callable=AsyncMock)
        )
        self.duplicate_check = self.enterContext(
            patch.object(self.flow, "_abort_if_unique_id_configured")
        )

    async def test_setup_menu_offers_scan_and_manual(self):
        result = await self.flow.async_step_user()
        self.assertEqual(result["type"], FlowResultType.MENU)
        self.assertEqual(result["menu_options"], ["scan", "manual"])

    async def test_scan_deduplicates_and_ignores_configured_and_other_devices(self):
        result = await self.flow.async_step_scan()
        options = next(iter(result["data_schema"].schema.values())).config["options"]
        self.assertEqual(options, [{"value": NEW, "label": f"TAPE LIGHTS ({NEW})"}])
        self.app_scan.assert_called_once_with(self.flow.hass, connectable=True)
        result = await self.flow.async_step_scan({"address": NEW})
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        self.assertEqual(result["data"], {"address": NEW})
        self.unique_id.assert_awaited_once_with(NEW)
        self.duplicate_check.assert_called_once()

    async def test_empty_scan_can_retry_or_use_manual(self):
        self.app_scan.return_value = self.app_scan.return_value[2:]
        manager = DiscoveryFlowManager(HomeAssistant("."))
        with patch.object(
            config_flow.RhythmProConfigFlow, "_async_current_ids", return_value={CONFIGURED}
        ):
            menu = await manager.async_init(config_flow.DOMAIN, context={"source": "user"})
            flow_id = menu["flow_id"]
            result = await manager.async_configure(flow_id, {"next_step_id": "scan"})
            self.assertEqual(result["step_id"], "scan_empty")
            self.assertEqual(result["menu_options"], ["scan", "manual"])
            retry = await manager.async_configure(flow_id, {"next_step_id": "scan"})
            self.assertEqual(retry["step_id"], "scan_empty")
            manual = await manager.async_configure(flow_id, {"next_step_id": "manual"})
            self.assertEqual(manual["step_id"], "manual")
            manager.async_abort(flow_id)

            self.app_scan.return_value.append(SimpleNamespace(address=NEW, name="TAPE LIGHTS"))
            menu = await manager.async_init(config_flow.DOMAIN, context={"source": "user"})
            discovered = await manager.async_configure(menu["flow_id"], {"next_step_id": "scan"})
            self.assertEqual(discovered["type"], FlowResultType.FORM)
            self.assertEqual(discovered["step_id"], "scan")
            manager.async_abort(menu["flow_id"])

    async def test_scan_submission_checks_availability_again(self):
        result = await self.flow.async_step_scan({"address": OTHER})
        self.assertEqual(result["errors"], {"address": "device_unavailable"})
        self.unique_id.assert_not_awaited()

    async def test_manual_normalizes_address_and_checks_duplicates(self):
        result = await self.flow.async_step_manual({"address": f" {NEW.lower()} "})
        self.assertEqual(result["data"], {"address": NEW})
        self.unique_id.assert_awaited_once_with(NEW)
        self.duplicate_check.assert_called_once()
        self.app_scan.assert_not_called()

    async def test_manual_rejects_invalid_address(self):
        result = await self.flow.async_step_manual({"address": "bad address"})
        self.assertEqual(result["errors"], {"address": "invalid_address"})
        self.unique_id.assert_not_awaited()
