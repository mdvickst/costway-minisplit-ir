from pathlib import Path

import pytest

from custom_components.costway_infrared.encoder import ComputedEncoder, CostwayState
from custom_components.costway_infrared.receive import decode_timings, frame_to_state
from tools.decode import extract_pronto_frames, parse_pronto_words

PRONTO_UNIT_US = 0x6D * 0.241246
LABELED = Path(__file__).parent / "fixtures" / "labeled"


def _signed(timings):
    """Encoder output (all positive) -> platform convention (spaces negative)."""
    return [v if i % 2 == 0 else -v for i, v in enumerate(timings)]


def _fixture_timings(name):
    """Real captured fixture -> signed µs timings, as the receiver delivers."""
    words = extract_pronto_frames((LABELED / name).read_text())[0]
    pairs = parse_pronto_words(words)["pairs"]
    return [
        int(round(value * PRONTO_UNIT_US)) * (1 if j == 0 else -1)
        for mark, space in pairs
        for j, value in enumerate((mark, space))
    ]


@pytest.mark.parametrize(
    "state",
    [
        CostwayState(power=True, target_temp_f=72),
        CostwayState(power=True, target_temp_f=65, mode="heat", fan="high"),
        CostwayState(
            power=True,
            target_temp_f=80,
            fan="low",
            swing_vertical=True,
            swing_horizontal=True,
        ),
    ],
)
def test_round_trip_encoder_to_state(state):
    enc = ComputedEncoder()
    frame = decode_timings(_signed(enc.encode(state)))
    assert frame is not None
    assert frame_to_state(frame) == state


def test_power_off_round_trip_reports_power_false():
    enc = ComputedEncoder()
    frame = decode_timings(
        _signed(enc.encode(CostwayState(power=False, target_temp_f=75)))
    )
    assert frame is not None
    assert frame_to_state(frame).power is False


def test_real_capture_decodes_with_jitter():
    # Real captured timings (with capture jitter), not synthetic renders.
    frame = decode_timings(_fixture_timings("cool_low_72f.txt"))
    assert frame is not None
    state = frame_to_state(frame)
    assert state == CostwayState(power=True, target_temp_f=72, fan="low")


def test_unrelated_signal_is_rejected():
    # NEC-style 32-bit TV remote burst: right shape, wrong length -> None.
    tv = [9000, -4500] + [560, -560] * 32 + [560]
    assert decode_timings(tv) is None


def test_corrupted_frame_fails_checksum():
    enc = ComputedEncoder()
    timings = _signed(enc.encode(CostwayState(power=True, target_temp_f=72)))
    # Flip one data bit (a space) -> frame checksum must reject it.
    timings[11] = -1690 if timings[11] == -560 else -560
    assert decode_timings(timings) is None


def test_no_leader_is_rejected():
    assert decode_timings([100, -100] * 110) is None
