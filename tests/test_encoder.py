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
