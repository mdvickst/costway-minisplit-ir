import pytest

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.costway_infrared.const import DOMAIN, CONF_EMITTER


@pytest.mark.asyncio
async def test_setup_and_unload_entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_EMITTER: "infrared.studio"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.entry_id in hass.data[DOMAIN]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.entry_id not in hass.data[DOMAIN]
