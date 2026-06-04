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


FRAME_LEN = 13

# Constant bytes for Cool mode / fan Auto (decoder LSB-first representation).
_CONST_BYTES = {0: 0xC3, 2: 0xE0, 4: 0xA0, 6: 0x22}
_CHECKSUM_INDEX = 12

_POWER_INDEX = 9
_COMMAND_INDEX = 11
_POWER_ON = 0x20
_POWER_OFF = 0x00
_CMD_SETPOINT = 0x00
_CMD_POWER_BUTTON = 0x05


def _celsius_setpoint_byte(temp_f: int) -> int:
    """byte[1]: Celsius equivalent of the Fahrenheit setpoint."""
    celsius = round((temp_f - 32) * 5 / 9)
    return (celsius - 8) << 3


def _fahrenheit_setpoint_byte(temp_f: int) -> int:
    """byte[10]: Fahrenheit setpoint."""
    return (temp_f + 8) << 1


class ComputedEncoder:
    """Computes Costway IR frames algorithmically from state.

    Reproduces captured Cool / fan-auto frames byte-for-byte. power=True emits a
    setpoint frame (byte[9]=0x20, byte[11]=0x00); power=False emits a power-off
    frame (byte[9]=0x00, byte[11]=0x05).
    """

    def build_frame(self, state: CostwayState) -> list[int]:
        frame = [0] * FRAME_LEN
        for index, value in _CONST_BYTES.items():
            frame[index] = value
        frame[1] = _celsius_setpoint_byte(state.target_temp_f)
        frame[10] = _fahrenheit_setpoint_byte(state.target_temp_f)
        if state.power:
            frame[_POWER_INDEX] = _POWER_ON
            frame[_COMMAND_INDEX] = _CMD_SETPOINT
        else:
            frame[_POWER_INDEX] = _POWER_OFF
            frame[_COMMAND_INDEX] = _CMD_POWER_BUTTON
        frame[_CHECKSUM_INDEX] = sum(frame[:_CHECKSUM_INDEX]) & 0xFF
        return frame

    def encode(self, state: CostwayState) -> list[int]:
        return render_nec_timings(self.build_frame(state))
