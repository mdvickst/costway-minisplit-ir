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
    fan: str = "auto"  # "auto", "low", "medium", "high"


class CostwayEncoder(Protocol):
    """Turns a CostwayState into raw IR mark/space microsecond timings."""

    def encode(self, state: CostwayState, command: str = "setpoint") -> list[int]:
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

# Per-mode bytes (decoder LSB-first representation).
# - b1_flag is OR'd into the Celsius setpoint byte (byte[1]).
# - b6 is the mode constant byte; b9_on is byte[9] when powered on.
# - b11_set is the byte[11] marker for a setpoint (temperature) command.
_MODES = {
    "cool": {"b1_flag": 0x00, "b6": 0x22, "b9_on": 0x20, "b11_set": 0x00},
    "heat": {"b1_flag": 0x07, "b6": 0x82, "b9_on": 0x30, "b11_set": 0x01},
}

# byte[4] encodes mode + fan speed (decoder LSB-first representation).
# Cool is fully captured; Heat only has fan Auto so far — other Heat fans fall
# back to Heat/Auto until captured.
_BYTE4 = {
    ("cool", "auto"): 0xA0,
    ("cool", "low"): 0x60,
    ("cool", "medium"): 0x40,
    ("cool", "high"): 0x20,
    ("heat", "auto"): 0x60,
}

# byte[11] command markers (which remote button the frame represents).
_CMD_FAN = 0x04
_CMD_POWER_BUTTON = 0x05

# Verified power-off command (mode-independent): byte[9]=0x00, byte[11]=0x05,
# carrying the Cool/Auto constant bytes. The unit powers off regardless of mode.
_POWER_OFF_B9 = 0x00


def _byte4(mode: str, fan: str) -> int:
    """byte[4] for a (mode, fan) pair, falling back to the mode's Auto value."""
    return _BYTE4.get((mode, fan), _BYTE4[(mode, "auto")])


def _celsius_setpoint_byte(temp_f: int) -> int:
    """byte[1]: Celsius equivalent of the Fahrenheit setpoint."""
    celsius = round((temp_f - 32) * 5 / 9)
    return (celsius - 8) << 3


def _fahrenheit_setpoint_byte(temp_f: int) -> int:
    """byte[10]: Fahrenheit setpoint."""
    return (temp_f + 8) << 1


class ComputedEncoder:
    """Computes Costway IR frames algorithmically from state.

    Reproduces captured Cool (auto/low/med/high) and Heat (fan-auto) frames
    byte-for-byte. ``command`` selects the byte[11] marker so a frame matches the
    remote button it represents ("setpoint" for temperature/mode, "fan" for a fan
    change). When powered off, emits the verified power-off frame.
    """

    def build_frame(self, state: CostwayState, command: str = "setpoint") -> list[int]:
        frame = [0] * FRAME_LEN
        frame[0] = 0xC3
        frame[2] = 0xE0
        frame[1] = _celsius_setpoint_byte(state.target_temp_f)
        frame[10] = _fahrenheit_setpoint_byte(state.target_temp_f)
        if state.power:
            mode = _MODES[state.mode]
            frame[1] |= mode["b1_flag"]
            frame[4] = _byte4(state.mode, state.fan)
            frame[6] = mode["b6"]
            frame[9] = mode["b9_on"]
            frame[11] = _CMD_FAN if command == "fan" else mode["b11_set"]
        else:
            frame[4] = _byte4("cool", "auto")
            frame[6] = _MODES["cool"]["b6"]
            frame[9] = _POWER_OFF_B9
            frame[11] = _CMD_POWER_BUTTON
        frame[_CHECKSUM_INDEX] = sum(frame[:_CHECKSUM_INDEX]) & 0xFF
        return frame

    def encode(self, state: CostwayState, command: str = "setpoint") -> list[int]:
        return render_nec_timings(self.build_frame(state, command))
