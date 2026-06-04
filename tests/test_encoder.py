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


# (temp_f, full 13-byte frame) decoded from tests/fixtures/labeled/heat_auto_<temp>f.txt
HEAT_GOLDEN = [
    (65, [0xC3,0x57,0xE0,0x00,0x60,0x00,0x82,0x00,0x00,0x30,0x92,0x01,0x9F]),
    (66, [0xC3,0x5F,0xE0,0x00,0x60,0x00,0x82,0x00,0x00,0x30,0x94,0x01,0xA9]),
]


@pytest.mark.parametrize("temp_f,expected", HEAT_GOLDEN)
def test_computed_encoder_heat_matches_capture(temp_f, expected):
    enc = ComputedEncoder()
    state = CostwayState(power=True, target_temp_f=temp_f, mode="heat")
    assert enc.build_frame(state) == expected


def test_state_mode_defaults_to_cool():
    assert CostwayState(power=True, target_temp_f=72).mode == "cool"


def test_power_off_is_mode_independent():
    # Turning off while in heat still sends the verified Cool power-off frame.
    enc = ComputedEncoder()
    off_cool = enc.build_frame(CostwayState(power=False, target_temp_f=75, mode="cool"))
    off_heat = enc.build_frame(CostwayState(power=False, target_temp_f=75, mode="heat"))
    assert off_cool == off_heat


# (fan, full 13-byte frame) decoded from tests/fixtures/labeled/cool_<fan>_72f.txt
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


def test_fan_auto_setpoint_frame_unchanged():
    # fan defaults to auto; a plain setpoint keeps byte[4]=0xA0, byte[11]=0x00.
    enc = ComputedEncoder()
    frame = enc.build_frame(CostwayState(power=True, target_temp_f=72))
    assert frame[4] == 0xA0
    assert frame[11] == 0x00


def test_heat_fan_falls_back_to_auto_until_captured():
    # Heat + non-auto fan is not yet captured; byte[4] falls back to Heat/Auto.
    enc = ComputedEncoder()
    auto = enc.build_frame(CostwayState(power=True, target_temp_f=65, mode="heat"))
    high = enc.build_frame(
        CostwayState(power=True, target_temp_f=65, mode="heat", fan="high")
    )
    assert auto[4] == high[4] == 0x60
