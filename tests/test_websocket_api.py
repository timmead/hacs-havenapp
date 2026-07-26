"""End-to-end tests for the havenapp/* WebSocket commands.

These run against a real in-process Home Assistant, so they exercise the
actual command registration, schema validation and permission checks rather
than mocks.
"""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockUser
from pytest_homeassistant_custom_component.typing import (
    WebSocketGenerator,
)

from custom_components.havenapp.const import (
    ERR_INVALID_SCOPE,
    ERR_NOT_AUTHORIZED,
    ERR_VERSION_CONFLICT,
)

pytestmark = pytest.mark.usefixtures("setup_integration")


async def _send(ws, payload: dict) -> dict:
    await ws.send_json(payload)
    return await ws.receive_json()


async def test_info_reports_version_and_capabilities(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    """havenapp/info is how onboarding detects us and feature-gates."""
    ws = await hass_ws_client(hass)
    res = await _send(ws, {"id": 1, "type": "havenapp/info"})
    assert res["success"]
    assert res["result"]["capabilities"] == ["config.v1"]
    assert res["result"]["schema_version"] == 1
    assert res["result"]["integration_version"] == "0.1.0"
    assert res["result"]["ha_user_is_admin"] is True


async def test_get_missing_key_returns_null(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    ws = await hass_ws_client(hass)
    res = await _send(
        ws, {"id": 1, "type": "havenapp/config/get", "scope": "shared", "key": "nope"}
    )
    assert res["success"]
    assert res["result"] is None


async def test_round_trip_and_version_increments(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    """A payload written by one client is readable, and versions increment."""
    ws = await hass_ws_client(hass)

    res = await _send(
        ws,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "dashboard",
            "base_version": 0,
            "payload": {"floors": ["ground"]},
        },
    )
    assert res["success"]
    assert res["result"] == {"status": "ok", "version": 1}

    res = await _send(
        ws,
        {"id": 2, "type": "havenapp/config/get", "scope": "shared", "key": "dashboard"},
    )
    assert res["result"]["payload"] == {"floors": ["ground"]}
    assert res["result"]["version"] == 1

    res = await _send(
        ws,
        {
            "id": 3,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "dashboard",
            "base_version": 1,
            "payload": {"floors": ["ground", "upstairs"]},
        },
    )
    assert res["result"] == {"status": "ok", "version": 2}


async def test_stale_write_is_rejected_and_returns_current(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    """The core anti-clobber guarantee: a stale write loses, and is told why."""
    ws = await hass_ws_client(hass)
    await _send(
        ws,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "dashboard",
            "base_version": 0,
            "payload": {"v": 1},
        },
    )

    # A second client still believes it is at version 0.
    res = await _send(
        ws,
        {
            "id": 2,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "dashboard",
            "base_version": 0,
            "payload": {"v": "clobber"},
        },
    )
    assert res["success"]
    assert res["result"]["status"] == ERR_VERSION_CONFLICT
    assert res["result"]["current"]["version"] == 1
    assert res["result"]["current"]["payload"] == {"v": 1}

    # The original value survived.
    res = await _send(
        ws,
        {"id": 3, "type": "havenapp/config/get", "scope": "shared", "key": "dashboard"},
    )
    assert res["result"]["payload"] == {"v": 1}


async def test_delete_then_get_returns_null(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    ws = await hass_ws_client(hass)
    await _send(
        ws,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "k",
            "base_version": 0,
            "payload": {"a": 1},
        },
    )
    res = await _send(
        ws, {"id": 2, "type": "havenapp/config/delete", "scope": "shared", "key": "k"}
    )
    assert res["result"] == {"ok": True}

    res = await _send(
        ws, {"id": 3, "type": "havenapp/config/get", "scope": "shared", "key": "k"}
    )
    assert res["result"] is None


async def test_unknown_scope_rejected(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    ws = await hass_ws_client(hass)
    res = await _send(
        ws, {"id": 1, "type": "havenapp/config/get", "scope": "bogus", "key": "k"}
    )
    assert not res["success"]
    assert res["error"]["code"] == ERR_INVALID_SCOPE


async def test_non_admin_can_read_shared_but_not_write_it(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_user: MockUser,
    ws_client_for,
) -> None:
    """The curated household dashboard is admin-curated, everyone-readable."""
    admin_ws = await hass_ws_client(hass)
    await _send(
        admin_ws,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "dashboard",
            "base_version": 0,
            "payload": {"curated": True},
        },
    )

    ro_ws = await ws_client_for(hass_read_only_user)

    res = await _send(
        ro_ws,
        {"id": 1, "type": "havenapp/config/get", "scope": "shared", "key": "dashboard"},
    )
    assert res["success"]
    assert res["result"]["payload"] == {"curated": True}

    res = await _send(
        ro_ws,
        {
            "id": 2,
            "type": "havenapp/config/set",
            "scope": "shared",
            "key": "dashboard",
            "base_version": 1,
            "payload": {"curated": "nope"},
        },
    )
    assert not res["success"]
    assert res["error"]["code"] == ERR_NOT_AUTHORIZED


async def test_user_scope_is_private_to_its_owner(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_user: MockUser,
) -> None:
    """A user cannot read another user's personal overlay."""
    ws = await hass_ws_client(hass)
    res = await _send(
        ws,
        {
            "id": 1,
            "type": "havenapp/config/get",
            "scope": f"user:{hass_read_only_user.id}",
            "key": "prefs",
        },
    )
    assert not res["success"]
    assert res["error"]["code"] == ERR_NOT_AUTHORIZED


async def test_device_scope_binds_owner_on_first_write(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_user: MockUser,
    ws_client_for,
) -> None:
    """Device records are owned from first write; another user cannot touch them.

    This is what stops the installation_id from having to be a secret.
    """
    owner_ws = await hass_ws_client(hass)
    res = await _send(
        owner_ws,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "device:abc-123",
            "key": "widgets",
            "base_version": 0,
            "payload": {"pinned": ["light.kitchen"]},
        },
    )
    assert res["result"]["status"] == "ok"

    other_ws = await ws_client_for(hass_read_only_user)

    res = await _send(
        other_ws,
        {
            "id": 1,
            "type": "havenapp/config/get",
            "scope": "device:abc-123",
            "key": "widgets",
        },
    )
    assert not res["success"]
    assert res["error"]["code"] == ERR_NOT_AUTHORIZED

    res = await _send(
        other_ws,
        {
            "id": 2,
            "type": "havenapp/config/set",
            "scope": "device:abc-123",
            "key": "widgets",
            "base_version": 1,
            "payload": {"pinned": []},
        },
    )
    assert not res["success"]
    assert res["error"]["code"] == ERR_NOT_AUTHORIZED

    # The owner is unaffected.
    res = await _send(
        owner_ws,
        {
            "id": 2,
            "type": "havenapp/config/get",
            "scope": "device:abc-123",
            "key": "widgets",
        },
    )
    assert res["result"]["payload"] == {"pinned": ["light.kitchen"]}


async def test_device_scope_binds_to_the_installing_device_not_just_the_user(
    hass: HomeAssistant,
    hass_admin_user: MockUser,
    ws_client_for,
) -> None:
    """The same user's *other* install cannot write this device's record.

    HavenApp performs a fresh OAuth login per install, so Home Assistant issues
    one refresh token per install; binding to it gives per-install identity with
    no client-held secret. Each ws_client_for() call mints its own token, which
    is what a second install looks like.
    """
    first_install = await ws_client_for(hass_admin_user)
    res = await _send(
        first_install,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "device:same-user-two-phones",
            "key": "widgets",
            "base_version": 0,
            "payload": {"from": "phone"},
        },
    )
    assert res["result"]["status"] == "ok"

    second_install = await ws_client_for(hass_admin_user)
    res = await _send(
        second_install,
        {
            "id": 1,
            "type": "havenapp/config/set",
            "scope": "device:same-user-two-phones",
            "key": "widgets",
            "base_version": 1,
            "payload": {"from": "ipad"},
        },
    )
    assert not res["success"]
    assert res["error"]["code"] == ERR_NOT_AUTHORIZED
