"""IR frame encoding for the Costway minisplit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

# Carrier and timings — values from docs/superpowers/protocol-findings.md.
CARRIER_HZ = 38000
LEADER_MARK_US = 9100
LEADER_SPACE_US = 4500
BIT_MARK_US = 560
ZERO_SPACE_US = 560
ONE_SPACE_US = 1690
STOP_SPACE_US = 10000


@dataclass(frozen=True)
class CostwayState:
    """Optimistic state of the minisplit. Extend with mode/fan later."""

    power: bool
    target_temp_f: int


class CostwayEncoder(Protocol):
    """Turns a CostwayState into raw IR mark/space microsecond timings."""

    def encode(self, state: CostwayState) -> list[int]:
        """Return alternating mark/space durations in microseconds."""
        ...


def render_nec_timings(data_bytes: list[int]) -> list[int]:
    """Render bytes (LSB-first) into NEC-style raw mark/space µs timings."""
    timings = [LEADER_MARK_US, LEADER_SPACE_US]
    for byte in data_bytes:
        for bit_index in range(8):
            timings.append(BIT_MARK_US)
            if (byte >> bit_index) & 1:
                timings.append(ONE_SPACE_US)
            else:
                timings.append(ZERO_SPACE_US)
    timings.append(BIT_MARK_US)
    timings.append(STOP_SPACE_US)
    return timings
