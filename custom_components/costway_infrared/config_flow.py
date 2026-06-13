"""Config flow for the Costway Infrared integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .const import CONF_EMITTER, CONF_NAME, CONF_RECEIVER, DOMAIN
from .transmit import async_get_emitter_ids


def _schema(emitters: list[str]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_EMITTER): vol.In(emitters),
            # There is no receiver-enumeration helper, so offer all infrared
            # entities; the user picks their receiver (optional).
            vol.Optional(CONF_RECEIVER): EntitySelector(
                EntitySelectorConfig(domain="infrared")
            ),
            vol.Optional(CONF_NAME, default="Costway Minisplit"): str,
        }
    )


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

        return self.async_show_form(step_id="user", data_schema=_schema(emitters))

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        """Allow changing the emitter/receiver without re-adding the entry."""
        entry = self._get_reconfigure_entry()
        emitters = async_get_emitter_ids(self.hass)
        if not emitters:
            return self.async_abort(reason="no_emitters")

        if user_input is not None:
            return self.async_update_reload_and_abort(entry, data_updates=user_input)

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _schema(emitters), entry.data
            ),
        )
