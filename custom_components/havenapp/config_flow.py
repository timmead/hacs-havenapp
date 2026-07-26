"""Config flow for HavenApp.

Deliberately optionless: the integration has nothing for a user to configure,
so setup is a single confirmation step. Only one instance is allowed.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class HavenAppConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HavenApp."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is None:
            return self.async_show_form(step_id="user")

        return self.async_create_entry(title="HavenApp", data={})
