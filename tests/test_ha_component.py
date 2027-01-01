from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
for path in (str(TESTS_DIR), str(REPO_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

import ha_stubs  # noqa: E402

ha_stubs.install_homeassistant_stubs()

import custom_components.c1pro_bridge as integration  # noqa: E402
from custom_components.c1pro_bridge import (  # noqa: E402
    api,
    config_flow,
    coordinator as coordinator_module,
    switch,
)
from custom_components.c1pro_bridge.const import (  # noqa: E402
    CONF_TOKEN,
    CONF_URL,
    DOMAIN,
    VERSION,
)
from custom_components.c1pro_bridge.coordinator import C1ProCoordinator  # noqa: E402


class FakeResponse:
    def __init__(self, status: int, payload: object) -> None:
        self.status = status
        self._text = payload if isinstance(payload, str) else json.dumps(payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def text(self) -> str:
        return self._text


class FakeSession:
    def __init__(self, routes: dict[str, tuple[int, object]]) -> None:
        self.routes = routes
        self.calls: list[dict] = []

    def request(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers or {}),
                "json": json,
            }
        )
        for suffix, (status, payload) in self.routes.items():
            if url.endswith(suffix):
                return FakeResponse(status, payload)
        return FakeResponse(404, {"ok": False, "error": "not_found"})


class IntegrationSetupTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_and_unload(self) -> None:
        hass = ha_stubs.HomeAssistant()
        entry = ha_stubs.ConfigEntry(entry_id="entry-1", title="Bridge")
        with mock.patch.object(
            coordinator_module.C1ProCoordinator,
            "async_config_entry_first_refresh",
            new=mock.AsyncMock(return_value=None),
        ):
            self.assertTrue(await integration.async_setup_entry(hass, entry))
        self.assertIn(entry.entry_id, hass.data[DOMAIN])
        self.assertEqual(hass.config_entries.forwarded, [("entry-1", ("switch",))])
        self.assertTrue(await integration.async_unload_entry(hass, entry))
        self.assertNotIn(entry.entry_id, hass.data[DOMAIN])


class APITests(unittest.IsolatedAsyncioTestCase):
    async def test_current_profiles_request(self) -> None:
        session = FakeSession(
            {
                "/profiles?refresh=1": (
                    200,
                    {
                        "ok": True,
                        "version": "1.0.2",
                        "default": "home",
                        "profiles": [{"profile": "home", "state": "on"}],
                    },
                )
            }
        )
        data = await api.async_get_profiles(
            session, "http://bridge:8787", "secret", refresh=True
        )
        self.assertEqual(data["version"], "1.0.2")
        self.assertFalse(data["legacy"])
        self.assertEqual(data["profiles"][0]["profile"], "home")
        self.assertEqual(session.calls[0]["headers"]["X-Bridge-Token"], "secret")

    async def test_legacy_profiles_fallback(self) -> None:
        session = FakeSession(
            {
                "/profiles?refresh=1": (404, {"ok": False, "error": "not_found"}),
                "/health": (
                    200,
                    {"ok": True, "version": "0.2.0", "device": "C1Pro", "sn_last4": "1234"},
                ),
                "/status": (200, {"ok": True, "state": "on"}),
            }
        )
        data = await api.async_get_profiles(
            session, "http://bridge:8787", "secret", refresh=True
        )
        self.assertTrue(data["legacy"])
        self.assertEqual(data["version"], "0.2.0")
        self.assertEqual(data["profiles"][0]["state"], "on")
        self.assertEqual(data["profiles"][0]["profile"], "default")

    async def test_auth_error(self) -> None:
        session = FakeSession(
            {"/profiles?refresh=1": (401, {"ok": False, "error": "unauthorized"})}
        )
        with self.assertRaises(api.C1ProAuthError):
            await api.async_get_profiles(
                session, "http://bridge:8787", "bad", refresh=True
            )


class CoordinatorTests(unittest.IsolatedAsyncioTestCase):
    def make(self):
        hass = ha_stubs.HomeAssistant()
        entry = ha_stubs.ConfigEntry(
            entry_id="entry-1",
            data={CONF_URL: "http://bridge:8787", CONF_TOKEN: "secret"},
            unique_id="http://bridge:8787",
            title="Bridge",
        )
        hass.config_entries.entries.append(entry)
        coordinator = C1ProCoordinator(hass, entry)
        return hass, entry, coordinator

    async def test_update_data_and_auth_failure(self) -> None:
        _hass, _entry, coordinator = self.make()
        with mock.patch.object(
            coordinator_module,
            "async_get_profiles",
            new=mock.AsyncMock(return_value={"profiles": [], "version": "1.0.2"}),
        ):
            data = await coordinator._async_update_data()
        self.assertEqual(data["version"], "1.0.2")

        with mock.patch.object(
            coordinator_module,
            "async_get_profiles",
            new=mock.AsyncMock(side_effect=api.C1ProAuthError("bad token")),
        ):
            with self.assertRaises(ha_stubs.ConfigEntryAuthFailed):
                await coordinator._async_update_data()

        with mock.patch.object(
            coordinator_module,
            "async_get_profiles",
            new=mock.AsyncMock(side_effect=api.C1ProConnectionError("offline")),
        ):
            with self.assertRaises(ha_stubs.UpdateFailed):
                await coordinator._async_update_data()

    async def test_set_state_updates_optimistic_data(self) -> None:
        _hass, _entry, coordinator = self.make()
        coordinator.data = {
            "version": "1.0.2",
            "profiles": [{"profile": "home", "state": "off", "pending": False}],
        }
        with mock.patch.object(
            coordinator_module,
            "request_json",
            new=mock.AsyncMock(
                return_value={
                    "ok": True,
                    "state": "on",
                    "pending": True,
                    "source": "optimistic",
                }
            ),
        ):
            await coordinator.async_set_state("home", True)
        self.assertEqual(coordinator.data["profiles"][0]["state"], "on")
        self.assertTrue(coordinator.data["profiles"][0]["pending"])

    async def test_set_state_auth_failure_starts_reauth(self) -> None:
        hass, entry, coordinator = self.make()
        with mock.patch.object(
            coordinator_module,
            "request_json",
            new=mock.AsyncMock(side_effect=api.C1ProAuthError("bad token")),
        ):
            with self.assertRaises(api.C1ProAuthError):
                await coordinator.async_set_state("home", True)
        self.assertEqual(entry.reauth_starts, [hass])


class SwitchTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_profiles_are_added_after_setup(self) -> None:
        hass = ha_stubs.HomeAssistant()
        entry = ha_stubs.ConfigEntry(entry_id="entry-1", title="Bridge")
        hass.config_entries.entries.append(entry)
        coordinator = C1ProCoordinator(hass, entry)
        coordinator.data = {
            "version": VERSION,
            "profiles": [
                {
                    "profile": "home",
                    "name": "NAS",
                    "device": "C1Pro-BLE-V3",
                    "available": True,
                    "state": "on",
                    "pending": False,
                    "source": "cloud",
                    "error": "",
                }
            ],
        }
        hass.data = {DOMAIN: {entry.entry_id: coordinator}}
        added = []

        def add_entities(entities):
            added.extend(entities)

        await switch.async_setup_entry(hass, entry, add_entities)
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]._attr_unique_id, "entry-1_home")
        self.assertTrue(added[0].is_on)
        self.assertTrue(added[0].available)

        # A new profile appears on a later coordinator poll: the platform
        # listener must add it without requiring an integration reload.
        coordinator.data = {
            "version": VERSION,
            "profiles": coordinator.data["profiles"]
            + [
                {
                    "profile": "office",
                    "name": "Office",
                    "device": "C1Pro",
                    "available": True,
                    "state": "off",
                    "pending": False,
                    "source": "cloud",
                    "error": "",
                }
            ],
        }
        coordinator.async_set_updated_data(coordinator.data)
        self.assertEqual(len(added), 2)
        self.assertEqual(added[1]._attr_unique_id, "entry-1_office")
        # Repeated polls do not duplicate entities.
        coordinator.async_set_updated_data(coordinator.data)
        self.assertEqual(len(added), 2)


class ConfigFlowTests(unittest.IsolatedAsyncioTestCase):
    def make(self, source: str = "user", entry: ha_stubs.ConfigEntry | None = None):
        hass = ha_stubs.HomeAssistant()
        if entry is not None:
            hass.config_entries.entries.append(entry)
        flow = config_flow.ConfigFlow()
        flow.hass = hass
        flow.source = source
        flow.context = {"entry_id": entry.entry_id} if entry else {}
        return hass, flow

    async def test_user_flow_and_invalid_url(self) -> None:
        _hass, flow = self.make()
        with mock.patch.object(
            config_flow,
            "async_get_profiles",
            new=mock.AsyncMock(return_value={"profiles": []}),
        ), mock.patch.object(
            config_flow, "async_get_clientsession", return_value=object()
        ):
            result = await flow.async_step_user(
                {CONF_URL: "http://bridge:8787", CONF_TOKEN: "secret"}
            )
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(result["data"][CONF_URL], "http://bridge:8787")

        _hass, flow = self.make()
        with mock.patch.object(config_flow, "async_get_profiles") as profiles:
            result = await flow.async_step_user({CONF_URL: "not-a-url"})
        self.assertEqual(result["type"], "form")
        self.assertEqual(result["errors"]["base"], "invalid_url")
        profiles.assert_not_called()

    async def test_reauth_updates_token_without_recreating_entry(self) -> None:
        entry = ha_stubs.ConfigEntry(
            entry_id="entry-1",
            data={CONF_URL: "http://bridge:8787", CONF_TOKEN: "old"},
            unique_id="http://bridge:8787",
            title="Bridge",
        )
        hass, flow = self.make(source="reauth", entry=entry)
        with mock.patch.object(
            config_flow,
            "async_get_profiles",
            new=mock.AsyncMock(return_value={"profiles": []}),
        ) as profiles, mock.patch.object(
            config_flow, "async_get_clientsession", return_value=object()
        ):
            form = await flow.async_step_reauth(dict(entry.data))
            self.assertEqual(form["type"], "form")
            result = await flow.async_step_reauth_confirm({CONF_TOKEN: "new"})
        self.assertEqual(result["type"], "abort")
        self.assertEqual(result["reason"], "reauth_successful")
        self.assertEqual(entry.data[CONF_TOKEN], "new")
        self.assertIn(entry.entry_id, hass.config_entries.reloaded)
        profiles.assert_awaited()

    async def test_reconfigure_updates_url_and_rejects_duplicates(self) -> None:
        entry = ha_stubs.ConfigEntry(
            entry_id="entry-1",
            data={CONF_URL: "http://old:8787", CONF_TOKEN: "old"},
            unique_id="http://old:8787",
            title="Old",
        )
        hass, flow = self.make(source="reconfigure", entry=entry)
        with mock.patch.object(
            config_flow,
            "async_get_profiles",
            new=mock.AsyncMock(return_value={"profiles": []}),
        ), mock.patch.object(
            config_flow, "async_get_clientsession", return_value=object()
        ):
            result = await flow.async_step_reconfigure(
                {CONF_URL: "http://new:8787", CONF_TOKEN: "new"}
            )
        self.assertEqual(result["type"], "abort")
        self.assertEqual(result["reason"], "reconfigure_successful")
        self.assertEqual(entry.unique_id, "http://new:8787")
        self.assertEqual(entry.title, "C1Pro Bridge (new:8787)")
        self.assertEqual(entry.data[CONF_URL], "http://new:8787")

        other = ha_stubs.ConfigEntry(
            entry_id="entry-2",
            data={CONF_URL: "http://new:8787", CONF_TOKEN: "other"},
            unique_id="http://new:8787",
            title="Other",
        )
        hass.config_entries.entries.append(other)
        with mock.patch.object(
            config_flow,
            "async_get_profiles",
            new=mock.AsyncMock(return_value={"profiles": []}),
        ), mock.patch.object(
            config_flow, "async_get_clientsession", return_value=object()
        ):
            result = await flow.async_step_reconfigure(
                {CONF_URL: "http://new:8787", CONF_TOKEN: "new"}
            )
        self.assertEqual(result["type"], "form")
        self.assertEqual(result["errors"]["base"], "already_configured")
        self.assertEqual(entry.unique_id, "http://new:8787")


if __name__ == "__main__":
    unittest.main()
