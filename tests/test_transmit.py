from unittest.mock import AsyncMock, patch

import pytest

from custom_components.costway_infrared.transmit import (
    CostwayCommand,
    async_send_timings,
    async_get_emitter_ids,
)


def test_costway_command_negates_spaces_and_sets_modulation():
    # Positive mark/space pairs in; spaces (odd indices) come out negative.
    cmd = CostwayCommand([9100, 4500, 560, 1690, 560, 560])
    assert cmd.get_raw_timings() == [9100, -4500, 560, -1690, 560, -560]
    assert cmd.modulation == 38000


@pytest.mark.asyncio
async def test_async_send_timings_calls_infrared(hass):
    timings = [9100, 4500, 560, 560, 560, 1690]
    with patch(
        "custom_components.costway_infrared.transmit.infrared.async_send_command",
        new=AsyncMock(),
    ) as mock_send:
        await async_send_timings(hass, "infrared.studio", timings)
    assert mock_send.await_count == 1
    # args: (hass, emitter_entity_id, command)
    call = mock_send.await_args
    assert call.args[1] == "infrared.studio"
    assert call.args[2].get_raw_timings() == [9100, -4500, 560, -560, 560, -1690]


def test_async_get_emitter_ids_delegates(hass):
    with patch(
        "custom_components.costway_infrared.transmit.infrared.async_get_emitters",
        return_value=["infrared.studio", "infrared.bedroom"],
    ):
        assert async_get_emitter_ids(hass) == ["infrared.studio", "infrared.bedroom"]
