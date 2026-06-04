from unittest.mock import patch

import pytest

from homeassistant import config_entries, data_entry_flow

from custom_components.costway_infrared.const import DOMAIN, CONF_EMITTER


@pytest.mark.asyncio
async def test_flow_aborts_without_emitters(hass):
    with patch(
        "custom_components.costway_infrared.config_flow.async_get_emitter_ids",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "no_emitters"


@pytest.mark.asyncio
async def test_flow_creates_entry(hass):
    with patch(
        "custom_components.costway_infrared.config_flow.async_get_emitter_ids",
        return_value=["infrared.studio"],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMITTER: "infrared.studio"}
        )
    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_EMITTER] == "infrared.studio"
