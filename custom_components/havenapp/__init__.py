"""The HavenApp integration.

Gives HavenApp a server-side home inside the user's own Home Assistant:
scoped, versioned configuration storage that syncs across the household's
devices. There is no Haven-operated server anywhere in this design.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .store import ConfigStore
from .websocket_api import async_register

type HavenAppConfigEntry = ConfigEntry


async def async_setup_entry(hass: HomeAssistant, entry: HavenAppConfigEntry) -> bool:
    """Set up HavenApp from a config entry."""
    store = ConfigStore(hass)
    await store.async_load()
    hass.data[DOMAIN] = store
    async_register(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HavenAppConfigEntry) -> bool:
    """Unload a config entry.

    The WebSocket commands stay registered for the lifetime of the process —
    Home Assistant has no unregister API — but they fail cleanly once the
    stored data is gone, and setup re-registers idempotently.
    """
    hass.data.pop(DOMAIN, None)
    return True
