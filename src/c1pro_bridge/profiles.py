from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")


class ProfileConfigError(ValueError):
    """Raised when a profiles.json file is missing or invalid."""


@dataclass(frozen=True)
class ProfileSpec:
    name: str
    match: str | None = None
    sn: str | None = None
    mqtt_node_id: str | None = None


@dataclass(frozen=True)
class ProfilesConfig:
    default: str
    profiles: tuple[ProfileSpec, ...]


def validate_profile_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        raise ProfileConfigError(
            "profile names must match [A-Za-z0-9][A-Za-z0-9_.-]{0,31}"
        )
    return name


def profile_config_dir(base: str | Path, name: str) -> Path:
    validate_profile_name(name)
    return Path(base).expanduser() / "profiles" / name


def profile_keychain_namespace(name: str) -> str:
    validate_profile_name(name)
    return f"profile.{name}"


def _optional_text(entry: dict, key: str) -> str | None:
    value = entry.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProfileConfigError(f"profile {key!r} must be a string")
    value = value.strip()
    return value or None


def load_profiles(path: str | Path) -> ProfilesConfig:
    path = Path(path).expanduser()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProfileConfigError(f"cannot read profiles file: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProfileConfigError(f"invalid JSON in profiles file: {exc}") from exc
    if not isinstance(data, dict):
        raise ProfileConfigError("profiles file must contain a JSON object")
    raw_profiles = data.get("profiles")
    if not isinstance(raw_profiles, list) or not raw_profiles:
        raise ProfileConfigError("profiles must be a non-empty list")

    profiles: list[ProfileSpec] = []
    seen: set[str] = set()
    mqtt_nodes: set[str] = set()
    for raw in raw_profiles:
        if not isinstance(raw, dict):
            raise ProfileConfigError("each profile must be a JSON object")
        name = validate_profile_name(raw.get("name", ""))
        if name in seen:
            raise ProfileConfigError(f"duplicate profile name: {name}")
        seen.add(name)
        match = _optional_text(raw, "match")
        sn = _optional_text(raw, "sn")
        if match and sn:
            raise ProfileConfigError(f"profile {name} sets both match and sn")
        mqtt_node_id = _optional_text(raw, "mqtt_node_id")
        if mqtt_node_id:
            validate_profile_name(mqtt_node_id)
            if mqtt_node_id in mqtt_nodes:
                raise ProfileConfigError(f"duplicate mqtt_node_id: {mqtt_node_id}")
            mqtt_nodes.add(mqtt_node_id)
        profiles.append(
            ProfileSpec(
                name=name,
                match=match,
                sn=sn,
                mqtt_node_id=mqtt_node_id,
            )
        )

    default = data.get("default") or profiles[0].name
    if not isinstance(default, str) or default not in seen:
        raise ProfileConfigError(f"default profile not found: {default}")
    return ProfilesConfig(default=default, profiles=tuple(profiles))
