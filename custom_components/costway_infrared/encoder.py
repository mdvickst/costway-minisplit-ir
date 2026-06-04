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
    """Full desired state of the minisplit (each field maps to dedicated bytes)."""

    power: bool
    target_temp_f: int
    mode: str = "cool"  # "cool" or "heat"
    fan: str = "auto"  # "auto", "low", "medium", "high"
    swing_vertical: bool = False
    swing_horizontal: bool = False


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

# Each feature maps to dedicated, independent bytes (decoder LSB-first view):
#   byte[1] = Celsius setpoint, OR'd with the vertical-swing flag (low 3 bits)
#   byte[2] = horizontal swing (0xE0 off / 0x00 on)
#   byte[4] = fan speed (mode-independent)
#   byte[6], byte[9] = mode (and byte[9] also carries power on/off)
#   byte[10] = Fahrenheit setpoint
#   byte[11] = command/button marker
_FAN_BYTE4 = {"auto": 0xA0, "low": 0x60, "medium": 0x40, "high": 0x20}
_MODE = {
    "cool": {"b6": 0x22, "b9_on": 0x20},
    "heat": {"b6": 0x82, "b9_on": 0x30},
}
_VERTICAL_SWING_FLAG = 0x07  # OR'd into byte[1] when vertical swing is on
_HSWING_OFF = 0xE0
_HSWING_ON = 0x00

# byte[11] markers — which remote button the frame represents.
_CMD_MARKER = {
    "setpoint": 0x00,
    "mode": 0x01,
    "swing_vertical": 0x02,
    "swing_horizontal": 0x03,
    "fan": 0x04,
}
_CMD_POWER_BUTTON = 0x05


def _celsius_setpoint_byte(temp_f: int) -> int:
    """byte[1] (upper 5 bits): Celsius equivalent of the Fahrenheit setpoint."""
    celsius = round((temp_f - 32) * 5 / 9)
    return (celsius - 8) << 3


def _fahrenheit_setpoint_byte(temp_f: int) -> int:
    """byte[10]: Fahrenheit setpoint."""
    return (temp_f + 8) << 1


class ComputedEncoder:
    """Computes Costway IR frames algorithmically from full state.

    Each field of CostwayState maps to dedicated bytes, so any combination of
    mode/fan/swing/temperature reproduces real remote frames byte-for-byte.
    ``command`` selects the byte[11] button marker. Powered off emits the verified
    power-off frame (byte[9]=0x00, byte[11]=0x05).
    """

    def build_frame(self, state: CostwayState, command: str = "setpoint") -> list[int]:
        frame = [0] * FRAME_LEN
        frame[0] = 0xC3
        frame[1] = _celsius_setpoint_byte(state.target_temp_f)
        frame[10] = _fahrenheit_setpoint_byte(state.target_temp_f)
        if not state.power:
            # Verified power-off frame: Cool / Auto / no swing, byte[9]=0x00,
            # byte[11]=0x05. The unit powers off regardless of prior state.
            frame[2] = _HSWING_OFF
            frame[4] = _FAN_BYTE4["auto"]
            frame[6] = _MODE["cool"]["b6"]
            frame[9] = 0x00
            frame[11] = _CMD_POWER_BUTTON
        else:
            if state.swing_vertical:
                frame[1] |= _VERTICAL_SWING_FLAG
            frame[2] = _HSWING_ON if state.swing_horizontal else _HSWING_OFF
            frame[4] = _FAN_BYTE4[state.fan]
            frame[6] = _MODE[state.mode]["b6"]
            frame[9] = _MODE[state.mode]["b9_on"]
            frame[11] = _CMD_MARKER.get(command, _CMD_MARKER["setpoint"])
        frame[_CHECKSUM_INDEX] = sum(frame[:_CHECKSUM_INDEX]) & 0xFF
        return frame

    def encode(self, state: CostwayState, command: str = "setpoint") -> list[int]:
        return render_nec_timings(self.build_frame(state, command))
