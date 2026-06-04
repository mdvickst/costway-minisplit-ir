from pathlib import Path

from tools.decode import extract_pronto_frames, decode_frame
from custom_components.costway_infrared.encoder import (
    CostwayState,
    render_nec_timings,
    LEADER_MARK_US,
    LEADER_SPACE_US,
    BIT_MARK_US,
    ZERO_SPACE_US,
    ONE_SPACE_US,
    STOP_SPACE_US,
)


def test_state_is_hashable_and_frozen():
    s = CostwayState(power=True, target_temp_f=72)
    assert s == CostwayState(power=True, target_temp_f=72)
    assert hash(s) == hash(CostwayState(power=True, target_temp_f=72))


def test_render_nec_timings_structure():
    # One byte 0x05 = bits LSB-first 1,0,1,0,0,0,0,0
    timings = render_nec_timings([0x05])
    # leader(2) + 8 bits * 2 + stop(2)
    assert timings[:2] == [LEADER_MARK_US, LEADER_SPACE_US]
    assert timings[-1] == STOP_SPACE_US
    # first bit is 1: mark then ONE space
    assert timings[2] == BIT_MARK_US
    assert timings[3] == ONE_SPACE_US
    # second bit is 0: mark then ZERO space
    assert timings[4] == BIT_MARK_US
    assert timings[5] == ZERO_SPACE_US


FIXTURE = Path(__file__).parent / "fixtures" / "sample_log.txt"


def _timings_to_bits(timings):
    # Skip leader (first 2). Pairs of (mark, space); stop is the final mark+space.
    body = timings[2:-2]
    bits = []
    for i in range(0, len(body), 2):
        space = body[i + 1]
        bits.append(1 if space > 1000 else 0)
    return bits


def test_render_matches_captured_frame_bits():
    frame = extract_pronto_frames(FIXTURE.read_text())[0]
    decoded = decode_frame(frame)
    timings = render_nec_timings(decoded["bytes"])
    assert _timings_to_bits(timings) == decoded["bits"]


import pytest

from custom_components.costway_infrared.encoder import ComputedEncoder

# (temp_f, full 13-byte frame) decoded from tests/fixtures/labeled/cool_auto_<temp>f.txt
GOLDEN = [
    (65, [0xC3,0x50,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x92,0x00,0x67]),
    (66, [0xC3,0x58,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x94,0x00,0x71]),
    (67, [0xC3,0x58,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x96,0x00,0x73]),
    (68, [0xC3,0x60,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x98,0x00,0x7D]),
    (69, [0xC3,0x68,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x9A,0x00,0x87]),
    (70, [0xC3,0x68,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x9C,0x00,0x89]),
    (71, [0xC3,0x70,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0x9E,0x00,0x93]),
    (72, [0xC3,0x70,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0xA0,0x00,0x95]),
    (73, [0xC3,0x78,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0xA2,0x00,0x9F]),
    (74, [0xC3,0x78,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0xA4,0x00,0xA1]),
    (75, [0xC3,0x80,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0xA6,0x00,0xAB]),
]


@pytest.mark.parametrize("temp_f,expected", GOLDEN)
def test_computed_encoder_matches_capture(temp_f, expected):
    enc = ComputedEncoder()
    assert enc.build_frame(CostwayState(power=True, target_temp_f=temp_f)) == expected


def test_computed_encoder_encode_round_trips_through_renderer():
    from tools.decode import decode_frame
    # encode() -> timings; decode timings back to bytes must equal build_frame.
    enc = ComputedEncoder()
    state = CostwayState(power=True, target_temp_f=72)
    timings = enc.encode(state)
    # Rebuild a Pronto-ish word list is unnecessary; verify length + that decoding
    # the rendered bits reproduces the frame bytes.
    frame = enc.build_frame(state)
    # Reconstruct bits from timings (skip leader 2 and stop 2), LSB-first per byte.
    body = timings[2:-2]
    bits = [1 if body[i + 1] > 1000 else 0 for i in range(0, len(body), 2)]
    rebuilt = []
    for i in range(0, len(bits), 8):
        rebuilt.append(sum(b << j for j, b in enumerate(bits[i:i + 8])))
    assert rebuilt == frame


def test_computed_encoder_power_off_matches_capture():
    # Real power_off capture at 75F (Cool): byte[9]=0x00 (off), byte[11]=0x05 (power button).
    expected = [0xC3,0x80,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x00,0xA6,0x05,0x90]
    enc = ComputedEncoder()
    assert enc.build_frame(CostwayState(power=False, target_temp_f=75)) == expected


def test_computed_encoder_power_on_is_setpoint_frame():
    # power=True keeps byte[9]=0x20 (on) and byte[11]=0x00 (normal setpoint).
    enc = ComputedEncoder()
    frame = enc.build_frame(CostwayState(power=True, target_temp_f=75))
    assert frame[9] == 0x20
    assert frame[11] == 0x00


def test_state_mode_defaults_to_cool():
    state = CostwayState(power=True, target_temp_f=72)
    assert state.mode == "cool"
    assert state.fan == "auto"
    assert state.swing_vertical is False
    assert state.swing_horizontal is False


def test_power_off_is_mode_independent():
    # Power-off is the verified Cool/Auto/no-swing frame regardless of prior state.
    enc = ComputedEncoder()
    off_cool = enc.build_frame(CostwayState(power=False, target_temp_f=75, mode="cool"))
    off_heat = enc.build_frame(
        CostwayState(power=False, target_temp_f=75, mode="heat", swing_vertical=True)
    )
    assert off_cool == off_heat
    assert off_cool == [0xC3,0x80,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x00,0xA6,0x05,0x90]


# (fan, command, full 13-byte frame) from tests/fixtures/labeled/cool_<fan>_72f.txt
FAN_GOLDEN = [
    ("low", [0xC3,0x70,0xE0,0x00,0x60,0x00,0x22,0x00,0x00,0x20,0xA0,0x04,0x59]),
    ("medium", [0xC3,0x70,0xE0,0x00,0x40,0x00,0x22,0x00,0x00,0x20,0xA0,0x04,0x39]),
    ("high", [0xC3,0x70,0xE0,0x00,0x20,0x00,0x22,0x00,0x00,0x20,0xA0,0x04,0x19]),
]


@pytest.mark.parametrize("fan,expected", FAN_GOLDEN)
def test_computed_encoder_cool_fan_matches_capture(fan, expected):
    enc = ComputedEncoder()
    state = CostwayState(power=True, target_temp_f=72, fan=fan)
    assert enc.build_frame(state, command="fan") == expected


# byte[4] is fan-only (mode-independent): Heat fans match the Cool fan bytes.
# From tests/fixtures/labeled/heat_<fan>_72f.txt (captured with both swings on).
HEAT_GOLDEN = [
    ("auto", "setpoint", [0xC3,0x77,0x00,0x00,0xA0,0x00,0x82,0x00,0x00,0x30,0xA0,0x00,0x2C]),
    ("low", "fan", [0xC3,0x77,0x00,0x00,0x60,0x00,0x82,0x00,0x00,0x30,0xA0,0x04,0xF0]),
    ("medium", "fan", [0xC3,0x77,0x00,0x00,0x40,0x00,0x82,0x00,0x00,0x30,0xA0,0x04,0xD0]),
    ("high", "fan", [0xC3,0x77,0x00,0x00,0x20,0x00,0x82,0x00,0x00,0x30,0xA0,0x04,0xB0]),
]


@pytest.mark.parametrize("fan,command,expected", HEAT_GOLDEN)
def test_computed_encoder_heat_matches_capture(fan, command, expected):
    # Heat captures were taken with both swings on (the stateless toggles were
    # left on), so the frame has byte[1] low-3 set and byte[2]=0x00.
    enc = ComputedEncoder()
    state = CostwayState(
        power=True,
        target_temp_f=72,
        mode="heat",
        fan=fan,
        swing_vertical=True,
        swing_horizontal=True,
    )
    assert enc.build_frame(state, command=command) == expected


def test_fan_auto_setpoint_frame_unchanged():
    # fan defaults to auto; a plain setpoint keeps byte[4]=0xA0, byte[11]=0x00.
    enc = ComputedEncoder()
    frame = enc.build_frame(CostwayState(power=True, target_temp_f=72))
    assert frame[4] == 0xA0
    assert frame[11] == 0x00


# (kwargs, command, full 13-byte frame) from the swing captures at Cool/Auto/72.
SWING_GOLDEN = [
    (
        {"swing_vertical": True},
        "swing_vertical",
        [0xC3,0x77,0xE0,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0xA0,0x02,0x9E],
    ),
    (
        {"swing_horizontal": True},
        "swing_horizontal",
        [0xC3,0x70,0x00,0x00,0xA0,0x00,0x22,0x00,0x00,0x20,0xA0,0x03,0xB8],
    ),
]


@pytest.mark.parametrize("kwargs,command,expected", SWING_GOLDEN)
def test_computed_encoder_swing_matches_capture(kwargs, command, expected):
    enc = ComputedEncoder()
    state = CostwayState(power=True, target_temp_f=72, **kwargs)
    assert enc.build_frame(state, command=command) == expected


def test_vertical_swing_sets_byte1_flag():
    enc = ComputedEncoder()
    off = enc.build_frame(CostwayState(power=True, target_temp_f=72))
    on = enc.build_frame(
        CostwayState(power=True, target_temp_f=72, swing_vertical=True)
    )
    assert off[1] & 0x07 == 0x00
    assert on[1] & 0x07 == 0x07


def test_horizontal_swing_sets_byte2():
    enc = ComputedEncoder()
    off = enc.build_frame(CostwayState(power=True, target_temp_f=72))
    on = enc.build_frame(
        CostwayState(power=True, target_temp_f=72, swing_horizontal=True)
    )
    assert off[2] == 0xE0
    assert on[2] == 0x00
