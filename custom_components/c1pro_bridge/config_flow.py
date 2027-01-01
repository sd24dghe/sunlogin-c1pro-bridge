"""Config flow for the Sunlogin C1Pro Bridge integration."""

from __future__ import annotations

from urllib.parse import urlparse

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    C1ProAuthError,
    C1ProConnectionError,
    C1ProError,
    async_get_profiles,
)
from .const import CONF_TOKEN, CONF_URL, DEFAULT_URL, DOMAIN


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a local c1pro-bridge."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            url = str(user_input.get(CONF_URL, "")).strip().rstrip("/")
            token = str(user_input.get(CONF_TOKEN, "") or "").strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                errors["base"] = "invalid_url"
            else:
                try:
                    await async_get_profiles(
                        async_get_clientsession(self.hass),
                        url,
                        token,
                        refresh=False,
                    )
                except C1ProAuthError:
                    errors["base"] = "invalid_auth"
                except C1ProConnectionError:
                    errors["base"] = "cannot_connect"
                except C1ProError:
                    errors["base"] = "unknown"
                else:
                    await self.async_set_unique_id(url)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"C1Pro Bridge ({parsed.netloc})",
                        data={CONF_URL: url, CONF_TOKEN: token},
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_URL, default=DEFAULT_URL): str,
                    vol.Optional(CONF_TOKEN): str,
                }
            ),
            errors=errors,
        )
