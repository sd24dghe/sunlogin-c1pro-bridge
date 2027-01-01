"""Config flow for the Sunlogin C1Pro Bridge integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant import config_entries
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

    async def _async_validate(self, url: str, token: str) -> dict[str, str]:
        """Validate the URL/token pair against the bridge."""
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {"base": "invalid_url"}
        try:
            await async_get_profiles(
                async_get_clientsession(self.hass),
                url,
                token,
                refresh=False,
            )
        except C1ProAuthError:
            return {"base": "invalid_auth"}
        except C1ProConnectionError:
            return {"base": "cannot_connect"}
        except C1ProError:
            return {"base": "unknown"}
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = str(user_input.get(CONF_URL, "")).strip().rstrip("/")
            token = str(user_input.get(CONF_TOKEN, "") or "").strip()
            errors = await self._async_validate(url, token)
            if not errors:
                parsed = urlparse(url)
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

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Start a reauthentication flow for an existing bridge entry."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            token = str(user_input.get(CONF_TOKEN, "") or "").strip()
            errors = await self._async_validate(
                str(entry.data.get(CONF_URL, "")), token
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_TOKEN: token}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): str}),
            errors=errors,
            description_placeholders={
                "url": str(entry.data.get(CONF_URL, "")),
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            url = str(user_input.get(CONF_URL, "")).strip().rstrip("/")
            token = str(user_input.get(CONF_TOKEN, "") or "").strip()
            errors = await self._async_validate(url, token)
            if not errors:
                for other in self.hass.config_entries.async_entries(DOMAIN):
                    if other.entry_id != entry.entry_id and other.unique_id == url:
                        errors["base"] = "already_configured"
                        break
            if not errors:
                parsed = urlparse(url)
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=url,
                    title=f"C1Pro Bridge ({parsed.netloc})",
                    data_updates={CONF_URL: url, CONF_TOKEN: token},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_URL,
                        default=str(entry.data.get(CONF_URL, DEFAULT_URL)),
                    ): str,
                    vol.Optional(
                        CONF_TOKEN,
                        default=str(entry.data.get(CONF_TOKEN, "") or ""),
                    ): str,
                }
            ),
            errors=errors,
            description_placeholders={
                "url": str(entry.data.get(CONF_URL, "")),
            },
        )
