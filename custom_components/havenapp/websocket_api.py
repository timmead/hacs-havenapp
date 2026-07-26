"""WebSocket API for the HavenApp integration.

A thin, validated transport over `store.ConfigStore`. Permission checks live
here because this is where the calling user is known.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import (
    CAPABILITIES,
    DOMAIN,
    ERR_INVALID_SCOPE,
    ERR_NOT_AUTHORIZED,
    ERR_VERSION_CONFLICT,
)
from .store import (
    ConfigStore,
    InvalidScope,
    VersionConflict,
    is_device_scope,
    is_user_scope,
    user_id_of_scope,
)


def _integration_version(hass: HomeAssistant) -> str:
    """The version declared in manifest.json, or "unknown" if unavailable."""
    try:
        from homeassistant.loader import async_get_loaded_integration

        return async_get_loaded_integration(hass, DOMAIN).version or "unknown"
    except Exception:  # pragma: no cover - defensive; version is informational
        return "unknown"


def _token_id(connection: websocket_api.ActiveConnection) -> str | None:
    """The caller's refresh-token id, when Home Assistant exposes it.

    This is HavenApp's per-install identity: the app performs a fresh OAuth
    login per install, so HA already issues one refresh token per install and
    we need no client-held secret. Availability is version-dependent, so treat
    it as best-effort — the caller falls back to user-only binding.
    """
    return getattr(connection, "refresh_token_id", None)


def _get_store(hass: HomeAssistant) -> ConfigStore:
    return hass.data[DOMAIN]


def _authorize(
    connection: websocket_api.ActiveConnection,
    scope: str,
    record: Any | None,
    *,
    write: bool,
) -> str | None:
    """Return an error code if the caller may not act on `scope`, else None."""
    user = connection.user

    # shared: everyone reads the curated household config; only admins change it.
    if not is_user_scope(scope) and not is_device_scope(scope):
        if write and not user.is_admin:
            return ERR_NOT_AUTHORIZED
        return None

    # user:<id> — only that user, in either direction.
    if is_user_scope(scope):
        return None if user_id_of_scope(scope) == user.id else ERR_NOT_AUTHORIZED

    # device:<installation_id> — bound to an owner on first write and enforced
    # thereafter. An unowned record is claimable; a mismatched one never is
    # (there is deliberately no takeover path).
    if record is None:
        return None
    if record.owner_user_id is not None and record.owner_user_id != user.id:
        return ERR_NOT_AUTHORIZED
    owner_token = record.owner_token_id
    if owner_token is not None:
        caller_token = _token_id(connection)
        # Only enforce when we can actually identify the caller's install;
        # otherwise the user-id check above is the binding.
        if caller_token is not None and caller_token != owner_token:
            return ERR_NOT_AUTHORIZED
    return None


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register every havenapp/* command."""
    websocket_api.async_register_command(hass, ws_info)
    websocket_api.async_register_command(hass, ws_config_get)
    websocket_api.async_register_command(hass, ws_config_set)
    websocket_api.async_register_command(hass, ws_config_delete)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/info"})
@callback
def ws_info(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Capability handshake.

    Onboarding uses this to detect the integration at all, to decide whether to
    drive a HACS update, and to feature-gate on `capabilities` rather than on
    version arithmetic. `ha_user_is_admin` lets the client show a non-admin
    household member something sensible instead of a confusing write failure.
    """
    connection.send_result(
        msg["id"],
        {
            "integration_version": _integration_version(hass),
            "schema_version": 1,
            "capabilities": CAPABILITIES,
            "ha_user_is_admin": connection.user.is_admin,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/config/get",
        vol.Required("scope"): str,
        vol.Required("key"): str,
    }
)
@websocket_api.async_response
async def ws_config_get(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    store = _get_store(hass)
    try:
        record = store.get(msg["scope"], msg["key"])
    except InvalidScope:
        connection.send_error(msg["id"], ERR_INVALID_SCOPE, "unknown scope")
        return

    if err := _authorize(connection, msg["scope"], record, write=False):
        connection.send_error(msg["id"], err, "not authorized for this scope")
        return

    connection.send_result(msg["id"], record.as_dict() if record else None)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/config/set",
        vol.Required("scope"): str,
        vol.Required("key"): str,
        vol.Required("base_version"): int,
        vol.Required("payload"): vol.Any(dict, list, str, int, float, bool, None),
    }
)
@websocket_api.async_response
async def ws_config_set(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    store = _get_store(hass)
    scope = msg["scope"]
    try:
        existing = store.get(scope, msg["key"])
    except InvalidScope:
        connection.send_error(msg["id"], ERR_INVALID_SCOPE, "unknown scope")
        return

    if err := _authorize(connection, scope, existing, write=True):
        connection.send_error(msg["id"], err, "not authorized for this scope")
        return

    try:
        record = await store.async_set(
            scope,
            msg["key"],
            msg["base_version"],
            msg["payload"],
            user_id=connection.user.id,
            token_id=_token_id(connection),
        )
    except VersionConflict as conflict:
        # A conflict is an expected outcome that carries data, not a protocol
        # error — and HA's send_error cannot attach a payload. So `set` returns
        # a discriminated result and the client branches on `status`, handing
        # it the current record so it can reapply and retry without a refetch.
        connection.send_result(
            msg["id"],
            {"status": ERR_VERSION_CONFLICT, "current": conflict.current},
        )
        return

    connection.send_result(msg["id"], {"status": "ok", "version": record.version})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/config/delete",
        vol.Required("scope"): str,
        vol.Required("key"): str,
    }
)
@websocket_api.async_response
async def ws_config_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    store = _get_store(hass)
    try:
        existing = store.get(msg["scope"], msg["key"])
    except InvalidScope:
        connection.send_error(msg["id"], ERR_INVALID_SCOPE, "unknown scope")
        return

    if err := _authorize(connection, msg["scope"], existing, write=True):
        connection.send_error(msg["id"], err, "not authorized for this scope")
        return

    await store.async_delete(msg["scope"], msg["key"])
    connection.send_result(msg["id"], {"ok": True})
