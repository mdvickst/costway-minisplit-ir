"""Bridge the Costway encoder to the Home Assistant infrared platform."""

from __future__ import annotations

from homeassistant.components import infrared
from homeassistant.core import HomeAssistant
from infrared_protocols.commands import Command

from .encoder import CARRIER_HZ


class CostwayCommand(Command):
    """An infrared command built from raw mark/space microsecond pairs.

    The encoder emits positive mark/space pairs; the infrared platform wants
    signed timings (positive = pulse/high, negative = space/low), so spaces
    (odd indices) are negated here.
    """

    def __init__(self, timings: list[int]) -> None:
        super().__init__(modulation=CARRIER_HZ, repeat_count=0)
        self._timings = timings

    def get_raw_timings(self) -> list[int]:
        return [t if i % 2 == 0 else -t for i, t in enumerate(self._timings)]


async def async_send_timings(
    hass: HomeAssistant, emitter_entity_id: str, timings: list[int]
) -> None:
    """Transmit raw mark/space (positive µs) timings through an emitter entity."""
    await infrared.async_send_command(
        hass, emitter_entity_id, CostwayCommand(timings)
    )


def async_get_emitter_ids(hass: HomeAssistant) -> list[str]:
    """Return entity_ids of available infrared emitters."""
    return infrared.async_get_emitters(hass)
