"""Config flow for the Costway Infrared integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import CONF_EMITTER, CONF_NAME, DOMAIN
from .transmit import async_get_emitter_ids


class CostwayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Costway Infrared config flow."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        emitters = async_get_emitter_ids(self.hass)
        if not emitters:
            return self.async_abort(reason="no_emitters")

        if user_input is not None:
            return self.async_create_entry(
                title=user_input.get(CONF_NAME) or "Costway Minisplit",
                data=user_input,
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_EMITTER): vol.In(emitters),
                vol.Optional(CONF_NAME, default="Costway Minisplit"): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)
