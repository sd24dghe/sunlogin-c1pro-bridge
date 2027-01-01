"""Switch entities for the Sunlogin C1Pro Bridge integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import C1ProError
from .const import DOMAIN, VERSION
from .coordinator import C1ProCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: C1ProCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    def add_new_profiles() -> None:
        profiles = (coordinator.data or {}).get("profiles", [])
        new_entities: list[C1ProSwitch] = []
        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            name = profile.get("profile")
            if not name or name in known:
                continue
            known.add(str(name))
            new_entities.append(C1ProSwitch(coordinator, entry, profile))
        if new_entities:
            async_add_entities(new_entities)

    add_new_profiles()
    entry.async_on_unload(coordinator.async_add_listener(add_new_profiles))


class C1ProSwitch(CoordinatorEntity, SwitchEntity):
    """A single selected plug/profile exposed as a switch."""

    _attr_has_entity_name = True
    _attr_device_class = SwitchDeviceClass.OUTLET

    def __init__(
        self,
        coordinator: C1ProCoordinator,
        entry: ConfigEntry,
        profile: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._profile = str(profile["profile"])
        self._attr_unique_id = f"{entry.entry_id}_{self._profile}"
        name = str(profile.get("name") or f"C1Pro {self._profile}")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{self._profile}")},
            name=name,
            manufacturer="Sunlogin / Oray",
            model=str(profile.get("device") or "C1Pro"),
            sw_version=str((coordinator.data or {}).get("version") or VERSION),
        )

    @property
    def _profile_data(self) -> dict[str, Any]:
        for item in (self.coordinator.data or {}).get("profiles", []):
            if item.get("profile") == self._profile:
                return item
        return {}

    @property
    def is_on(self) -> bool | None:
        state = self._profile_data.get("state")
        if state == "on":
            return True
        if state == "off":
            return False
        return None

    @property
    def available(self) -> bool:
        data = self._profile_data
        return bool(
            super().available
            and data.get("available", False)
            and not data.get("error")
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)

    async def _async_set(self, turn_on: bool) -> None:
        try:
            await self.coordinator.async_set_state(self._profile, turn_on)
        except C1ProError as exc:
            raise HomeAssistantError(f"Failed to control C1Pro: {exc}") from exc

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self._profile_data
        return {
            "profile": self._profile,
            "pending": bool(data.get("pending", False)),
            "source": str(data.get("source", "")),
        }
