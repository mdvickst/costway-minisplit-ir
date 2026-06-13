"""Decode received IR signals back into Costway state.

The exact inverse of the encoder: raw mark/space timings -> 13-byte frame ->
CostwayState. Used to keep Home Assistant in sync when the physical remote (or
any other IR source) commands the minisplit. Frames that fail the header or
checksum validation are ignored, so unrelated IR traffic is harmless.
"""

from __future__ import annotations

from .encoder import CostwayState

# Tolerant thresholds (µs) for classifying real received timings, which jitter.
# Nominal protocol values: leader 9100/4500, bit mark 560, zero 560, one 1690.
_LEADER_MARK_MIN_US = 6000
_LEADER_SPACE_MIN_US = 3000
_LEADER_SPACE_MAX_US = 6000
_BIT_ONE_THRESHOLD_US = 1000
_DATA_BITS = 104
_FRAME_HEADER = 0xC3

# Inverse byte maps (see encoder.py / docs/superpowers/protocol-findings.md).
_FAN_FROM_BYTE4 = {0xA0: "auto", 0x60: "low", 0x40: "medium", 0x20: "high"}
_MODE_FROM_BYTE6 = {0x22: "cool", 0x82: "heat"}
_HSWING_VALUES = (0xE0, 0x00)  # off, on

# Sanity range for the Fahrenheit setpoint byte (the unit's own range is 60-86).
_MIN_PLAUSIBLE_F = 50
_MAX_PLAUSIBLE_F = 95


def decode_timings(timings: list[int]) -> list[int] | None:
    """Decode raw IR timings into a validated 13-byte frame, or None.

    Accepts signed (positive mark / negative space) or all-positive timings.
    Returns None unless the leader, bit count, header byte, and checksum all
    check out — unrelated IR signals simply fail validation.
    """
    if len(timings) < 2 + 2 * _DATA_BITS:
        return None
    t = [abs(v) for v in timings]
    if t[0] < _LEADER_MARK_MIN_US:
        return None
    if not _LEADER_SPACE_MIN_US <= t[1] <= _LEADER_SPACE_MAX_US:
        return None

    bits = [
        1 if t[i + 1] > _BIT_ONE_THRESHOLD_US else 0
        for i in range(2, 2 + 2 * _DATA_BITS, 2)
    ]
    frame = [
        sum(bit << j for j, bit in enumerate(bits[i : i + 8]))
        for i in range(0, _DATA_BITS, 8)
    ]

    if frame[0] != _FRAME_HEADER:
        return None
    if frame[12] != sum(frame[:12]) & 0xFF:
        return None
    return frame


def frame_to_state(frame: list[int]) -> CostwayState | None:
    """Map a validated 13-byte frame to CostwayState, or None if implausible.

    A power-off frame returns power=False; its mode/fan/swing bytes are the
    remote's fixed off-frame defaults, not real state, so callers should only
    act on the power field in that case.
    """
    if frame[6] not in _MODE_FROM_BYTE6:
        return None
    if frame[4] not in _FAN_FROM_BYTE4:
        return None
    if frame[2] not in _HSWING_VALUES:
        return None
    temp_f = (frame[10] >> 1) - 8
    if not _MIN_PLAUSIBLE_F <= temp_f <= _MAX_PLAUSIBLE_F:
        return None
    return CostwayState(
        power=frame[9] != 0x00,
        target_temp_f=temp_f,
        mode=_MODE_FROM_BYTE6[frame[6]],
        fan=_FAN_FROM_BYTE4[frame[4]],
        swing_vertical=bool(frame[1] & 0x07),
        swing_horizontal=frame[2] == 0x00,
    )
