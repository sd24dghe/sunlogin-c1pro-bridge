"""Small async client for the local c1pro-bridge HTTP API."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

REQUEST_TIMEOUT = 60


class C1ProError(Exception):
    """Base error for bridge API calls."""


class C1ProAuthError(C1ProError):
    """The bridge rejected the configured token."""


class C1ProNotFound(C1ProError):
    """The bridge does not implement an endpoint (legacy bridge)."""


class C1ProConnectionError(C1ProError):
    """The bridge could not be reached."""


async def request_json(
    session: aiohttp.ClientSession,
    base_url: str,
    token: str,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    timeout: float = REQUEST_TIMEOUT,
) -> dict[str, Any]:
    """Perform one JSON request against the bridge."""
    url = base_url.rstrip("/") + path
    headers = {"Accept": "application/json"}
    if token:
        headers["X-Bridge-Token"] = token
    try:
        async with session.request(
            method,
            url,
            headers=headers,
            json=payload,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as response:
            text = await response.text()
            if response.status == 401:
                raise C1ProAuthError("unauthorized")
            if response.status == 404:
                raise C1ProNotFound("not_found")
            if response.status >= 400:
                raise C1ProError(f"http={response.status}:{text[:200]}")
            try:
                data = json.loads(text)
            except ValueError as exc:
                raise C1ProError("invalid_response") from exc
            if not isinstance(data, dict):
                raise C1ProError("invalid_response")
            if data.get("ok") is False:
                error = str(data.get("error", "request_failed"))
                if "unauthorized" in error.casefold():
                    raise C1ProAuthError(error)
                raise C1ProError(error)
            return data
    except C1ProError:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
        raise C1ProConnectionError(str(exc)) from exc


async def async_get_profiles(
    session: aiohttp.ClientSession,
    base_url: str,
    token: str,
    refresh: bool = True,
) -> dict[str, Any]:
    """Return profiles plus bridge metadata, with a legacy fallback."""
    try:
        data = await request_json(
            session,
            base_url,
            token,
            "GET",
            "/profiles?refresh=1" if refresh else "/profiles?refresh=0",
        )
    except C1ProNotFound:
        return await _legacy_profiles(session, base_url, token)
    profiles = data.get("profiles")
    if not isinstance(profiles, list):
        raise C1ProError("invalid_profiles_response")
    return {
        "profiles": profiles,
        "version": str(data.get("version", "")),
        "legacy": False,
        "default": str(data.get("default", "")),
    }


async def _legacy_profiles(
    session: aiohttp.ClientSession, base_url: str, token: str
) -> dict[str, Any]:
    """Support bridges from before the /profiles endpoint (<= 0.2.x)."""
    health = await request_json(session, base_url, token, "GET", "/health")
    status: dict[str, Any] | None
    status_error = ""
    try:
        status = await request_json(session, base_url, token, "GET", "/status")
    except C1ProError as exc:
        status = None
        status_error = str(exc)
    profile = {
        "profile": "default",
        "device": str(health.get("device", "") or "C1Pro"),
        "name": "",
        "sn": "",
        "sn_last4": str(health.get("sn_last4", "")),
        "available": True,
        "state": (
            str(status.get("state", "unknown")) if status is not None else "unknown"
        ),
        "pending": bool(status.get("pending", False)) if status is not None else False,
        "source": str(status.get("source", "legacy")) if status is not None else "legacy",
        "error": status_error,
    }
    return {
        "profiles": [profile],
        "version": str(health.get("version", "")),
        "legacy": True,
        "default": "default",
    }
