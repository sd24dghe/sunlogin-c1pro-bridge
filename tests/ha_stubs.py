"""Minimal Home Assistant stubs used only by the component unit tests.

The bridge itself does not depend on Home Assistant.  CI should not have to
install all of Home Assistant just to exercise the thin integration layer,
so the tests install these small compatible stand-ins before importing
``custom_components.c1pro_bridge``.
"""

from __future__ import annotations

import sys
import types
from typing import Any, Generic, TypeVar

_T = TypeVar("_T")


class AbortFlow(Exception):
    def __init__(self, reason: str, description_placeholders: dict | None = None):
        super().__init__(reason)
        self.reason = reason
        self.description_placeholders = description_placeholders or {}


class ConfigEntries:
    def __init__(self, entries: list["ConfigEntry"] | None = None) -> None:
        self.entries = list(entries or [])
        self.reloaded: list[str] = []
        self.forwarded: list[tuple[str, tuple[str, ...]]] = []

    def async_get_entry(self, entry_id: str) -> "ConfigEntry":
        for entry in self.entries:
            if entry.entry_id == entry_id:
                return entry
        raise KeyError(entry_id)

    def async_get_known_entry(self, entry_id: str) -> "ConfigEntry":
        return self.async_get_entry(entry_id)

    def async_entries(self, domain: str | None = None) -> list["ConfigEntry"]:
        return list(self.entries)

    def async_update_entry(self, entry: "ConfigEntry", **kwargs: Any) -> bool:
        for key, value in kwargs.items():
            setattr(entry, key, value)
        return True

    async def async_reload(self, entry_id: str) -> None:
        self.reloaded.append(entry_id)

    async def async_forward_entry_setups(self, entry: "ConfigEntry", platforms: list[str]) -> None:
        self.forwarded.append((entry.entry_id, tuple(platforms)))

    async def async_unload_platforms(self, entry: "ConfigEntry", platforms: list[str]) -> bool:
        return True


class ConfigEntry:
    def __init__(
        self,
        entry_id: str = "entry",
        data: dict[str, Any] | None = None,
        unique_id: str | None = None,
        title: str = "",
    ) -> None:
        self.entry_id = entry_id
        self.data = dict(data or {})
        self.unique_id = unique_id
        self.title = title
        self._on_unload: list[Any] = []
        self.reauth_starts: list[Any] = []

    def async_on_unload(self, func: Any) -> None:
        self._on_unload.append(func)

    def async_start_reauth(self, hass: Any) -> None:
        self.reauth_starts.append(hass)


class HomeAssistant:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.config_entries = ConfigEntries()


class ConfigFlow:
    def __init_subclass__(cls, **kwargs: Any) -> None:
        cls.domain = kwargs.get("domain")
        super().__init_subclass__()

    def __init__(self) -> None:
        self.hass: HomeAssistant | None = None
        self.context: dict[str, Any] = {}
        self.source = "user"
        self.unique_id: str | None = None

    async def async_set_unique_id(self, unique_id: str) -> None:
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self) -> None:
        if self.unique_id and any(
            entry.unique_id == self.unique_id
            for entry in self.hass.config_entries.entries  # type: ignore[union-attr]
        ):
            raise AbortFlow("already_configured")

    def _get_reauth_entry(self) -> ConfigEntry:
        return self.hass.config_entries.async_get_entry(  # type: ignore[union-attr]
            self.context["entry_id"]
        )

    def _get_reconfigure_entry(self) -> ConfigEntry:
        return self.hass.config_entries.async_get_entry(  # type: ignore[union-attr]
            self.context["entry_id"]
        )

    def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
        return {"type": "create_entry", "title": title, "data": data}

    def async_show_form(
        self,
        *,
        step_id: str,
        data_schema: Any = None,
        errors: dict[str, str] | None = None,
        description_placeholders: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return {
            "type": "form",
            "step_id": step_id,
            "data_schema": data_schema,
            "errors": errors or {},
            "description_placeholders": description_placeholders or {},
        }

    def async_abort(self, *, reason: str, **kwargs: Any) -> dict[str, Any]:
        return {"type": "abort", "reason": reason}

    def async_update_reload_and_abort(
        self,
        entry: ConfigEntry,
        *,
        unique_id: str | None = None,
        title: str | None = None,
        data_updates: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if unique_id is not None:
            entry.unique_id = unique_id
        if title is not None:
            entry.title = title
        if data_updates:
            entry.data.update(data_updates)
        self.hass.config_entries.reloaded.append(entry.entry_id)  # type: ignore[union-attr]
        reason = (
            "reconfigure_successful"
            if self.source == "reconfigure"
            else "reauth_successful"
        )
        return self.async_abort(reason=reason)


class ConfigEntryAuthFailed(Exception):
    pass


class HomeAssistantError(Exception):
    pass


class UpdateFailed(Exception):
    pass


class DataUpdateCoordinator(Generic[_T]):
    def __init__(
        self,
        hass: HomeAssistant,
        logger: Any,
        *,
        name: str,
        update_interval: Any = None,
    ) -> None:
        self.hass = hass
        self.logger = logger
        self.name = name
        self.update_interval = update_interval
        self.data: Any = None
        self.last_update_success = True
        self._listeners: list[Any] = []

    async def async_config_entry_first_refresh(self) -> None:
        self.data = await self._async_update_data()
        self.last_update_success = True

    async def _async_update_data(self) -> Any:
        raise NotImplementedError

    def async_set_updated_data(self, data: Any) -> None:
        self.data = data
        self.last_update_success = True
        for listener in list(self._listeners):
            listener()

    def async_add_listener(self, listener: Any) -> Any:
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    async def async_request_refresh(self) -> None:
        return None


class CoordinatorEntity:
    def __init__(self, coordinator: Any) -> None:
        self.coordinator = coordinator
        self.hass = getattr(coordinator, "hass", None)

    @property
    def available(self) -> bool:
        return bool(self.coordinator.last_update_success)

    def async_write_ha_state(self) -> None:
        return None

    async def async_added_to_hass(self) -> None:
        return None


class SwitchEntity:
    pass


class SwitchDeviceClass:
    OUTLET = "outlet"


class DeviceInfo(dict):
    pass


def async_get_clientsession(hass: Any) -> Any:
    return object()


def install_homeassistant_stubs() -> None:
    if getattr(sys.modules.get("homeassistant"), "__c1pro_stub__", False):
        return

    ha = types.ModuleType("homeassistant")
    ha.__path__ = []  # type: ignore[attr-defined]
    ha.__c1pro_stub__ = True  # type: ignore[attr-defined]
    sys.modules["homeassistant"] = ha

    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = HomeAssistant
    sys.modules["homeassistant.core"] = core
    ha.core = core

    config_entries = types.ModuleType("homeassistant.config_entries")
    config_entries.ConfigEntry = ConfigEntry
    config_entries.ConfigFlow = ConfigFlow
    config_entries.ConfigFlowResult = Any
    config_entries.ConfigEntries = ConfigEntries
    config_entries.SOURCE_REAUTH = "reauth"
    config_entries.SOURCE_RECONFIGURE = "reconfigure"
    config_entries.SOURCE_USER = "user"
    config_entries.AbortFlow = AbortFlow
    sys.modules["homeassistant.config_entries"] = config_entries
    ha.config_entries = config_entries

    exceptions = types.ModuleType("homeassistant.exceptions")
    exceptions.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    exceptions.HomeAssistantError = HomeAssistantError
    sys.modules["homeassistant.exceptions"] = exceptions
    ha.exceptions = exceptions

    helpers = types.ModuleType("homeassistant.helpers")
    helpers.__path__ = []  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers"] = helpers
    ha.helpers = helpers

    aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
    aiohttp_client.async_get_clientsession = async_get_clientsession
    sys.modules["homeassistant.helpers.aiohttp_client"] = aiohttp_client
    helpers.aiohttp_client = aiohttp_client

    update_coordinator = types.ModuleType("homeassistant.helpers.update_coordinator")
    update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
    update_coordinator.CoordinatorEntity = CoordinatorEntity
    update_coordinator.UpdateFailed = UpdateFailed
    sys.modules["homeassistant.helpers.update_coordinator"] = update_coordinator
    helpers.update_coordinator = update_coordinator

    device_registry = types.ModuleType("homeassistant.helpers.device_registry")
    device_registry.DeviceInfo = DeviceInfo
    sys.modules["homeassistant.helpers.device_registry"] = device_registry
    helpers.device_registry = device_registry

    entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")
    entity_platform.AddEntitiesCallback = Any
    sys.modules["homeassistant.helpers.entity_platform"] = entity_platform
    helpers.entity_platform = entity_platform

    components = types.ModuleType("homeassistant.components")
    components.__path__ = []  # type: ignore[attr-defined]
    sys.modules["homeassistant.components"] = components
    ha.components = components

    switch = types.ModuleType("homeassistant.components.switch")
    switch.SwitchEntity = SwitchEntity
    switch.SwitchDeviceClass = SwitchDeviceClass
    sys.modules["homeassistant.components.switch"] = switch
    components.switch = switch
