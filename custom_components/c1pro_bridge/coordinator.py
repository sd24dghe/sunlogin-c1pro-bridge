"""Data coordinator for the Sunlogin C1Pro Bridge integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    C1ProAuthError,
    C1ProConnectionError,
    C1ProError,
    async_get_profiles,
    request_json,
)
from .const import CONF_TOKEN, CONF_URL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class C1ProCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll the local bridge for all configured profiles."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.entry = entry
        self.url = str(entry.data.get(CONF_URL, "")).rstrip("/")
        self.token = str(entry.data.get(CONF_TOKEN, "") or "")
        self.session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await async_get_profiles(
                self.session, self.url, self.token, refresh=True
            )
        except C1ProAuthError as exc:
            raise ConfigEntryAuthFailed(f"Authentication failed: {exc}") from exc
        except C1ProConnectionError as exc:
            raise UpdateFailed(f"Cannot connect to bridge: {exc}") from exc
        except C1ProError as exc:
            raise UpdateFailed(str(exc)) from exc

    async def async_set_state(self, profile: str, turn_on: bool) -> None:
        path = ("/on" if turn_on else "/off") + f"?profile={quote(profile, safe='')}"
        try:
            result = await request_json(
                self.session, self.url, self.token, "POST", path
            )
        except C1ProAuthError:
            self.entry.async_start_reauth(self.hass)
            raise
        data = dict(self.data or {})
        profiles = [dict(item) for item in data.get("profiles", [])]
        for item in profiles:
            if item.get("profile") == profile:
                item["state"] = str(result.get("state", "on" if turn_on else "off"))
                item["pending"] = bool(result.get("pending", True))
                item["source"] = str(result.get("source", "optimistic"))
                item["available"] = True
                item["error"] = ""
        data["profiles"] = profiles
        self.async_set_updated_data(data)
