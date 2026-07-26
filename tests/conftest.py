"""Shared fixtures for the HavenApp integration tests."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import CLIENT_ID, MockConfigEntry

from custom_components.havenapp.const import DOMAIN


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load `custom_components/havenapp` during tests."""
    yield


@pytest.fixture
def ws_client_for(hass: HomeAssistant, hass_ws_client):
    """Build a WebSocket client authenticated as a specific Home Assistant user.

    Each call mints its own refresh token, which is what HavenApp does per
    install — so this also exercises the per-install identity that device-scope
    ownership binds to.
    """

    async def _make(user):
        refresh_token = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
        access_token = hass.auth.async_create_access_token(refresh_token)
        return await hass_ws_client(hass, access_token)

    return _make


@pytest.fixture
async def setup_integration(hass: HomeAssistant) -> MockConfigEntry:
    """Set up HavenApp and return its config entry."""
    entry = MockConfigEntry(domain=DOMAIN, title="HavenApp", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
