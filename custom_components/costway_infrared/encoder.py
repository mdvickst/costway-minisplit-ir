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
    """Optimistic state of the minisplit. Extend with fan/swing later."""

    power: bool
    target_temp_f: int
    mode: str = "cool"  # "cool" or "heat"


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
_CHECKSUM_INDEX = 12

# Per-mode bytes (decoder LSB-first representation), fan Auto.
# - b1_flag is OR'd into the Celsius setpoint byte (byte[1]).
# - b4/b6 are the mode constant bytes.
# - b9_on is byte[9] when powered on; b11_set is the byte[11] setpoint marker.
_MODES = {
    "cool": {"b1_flag": 0x00, "b4": 0xA0, "b6": 0x22, "b9_on": 0x20, "b11_set": 0x00},
    "heat": {"b1_flag": 0x07, "b4": 0x60, "b6": 0x82, "b9_on": 0x30, "b11_set": 0x01},
}

# Verified power-off command (mode-independent): byte[9]=0x00, byte[11]=0x05,
# carrying the Cool constant bytes. The unit powers off regardless of prior mode.
_POWER_OFF_B9 = 0x00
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

    Reproduces captured Cool and Heat (fan-auto) frames byte-for-byte. When
    powered on, emits a mode-specific setpoint frame; when powered off, emits the
    verified mode-independent power-off frame (byte[9]=0x00, byte[11]=0x05).
    """

    def build_frame(self, state: CostwayState) -> list[int]:
        frame = [0] * FRAME_LEN
        frame[0] = 0xC3
        frame[2] = 0xE0
        frame[1] = _celsius_setpoint_byte(state.target_temp_f)
        frame[10] = _fahrenheit_setpoint_byte(state.target_temp_f)
        if state.power:
            mode = _MODES[state.mode]
            frame[1] |= mode["b1_flag"]
            frame[4] = mode["b4"]
            frame[6] = mode["b6"]
            frame[9] = mode["b9_on"]
            frame[11] = mode["b11_set"]
        else:
            frame[4] = _MODES["cool"]["b4"]
            frame[6] = _MODES["cool"]["b6"]
            frame[9] = _POWER_OFF_B9
            frame[11] = _CMD_POWER_BUTTON
        frame[_CHECKSUM_INDEX] = sum(frame[:_CHECKSUM_INDEX]) & 0xFF
        return frame

    def encode(self, state: CostwayState) -> list[int]:
        return render_nec_timings(self.build_frame(state))
