from pathlib import Path

from tools.decode import (
    parse_pronto_words,
    decode_bits,
    bits_to_bytes_lsb,
    decode_frame,
    extract_pronto_frames,
)

FIXTURE = Path(__file__).parent / "fixtures" / "sample_log.txt"

# Synthetic frame: carrier 0x6D, n1=10 (leader + 8 data bits + stop).
# Data bits received order [1,0,1,0,0,0,0,0] -> LSB-first byte 0x05.
SYNTHETIC = (
    "0000 006D 000A 0000 "
    "015B 00AC "
    "0015 0041 0015 0016 0015 0041 0015 0016 "
    "0015 0016 0015 0016 0015 0016 0015 0016 "
    "0015 0181"
)


def _words(s):
    return [int(w, 16) for w in s.split()]


def test_parse_pronto_words_synthetic():
    parsed = parse_pronto_words(_words(SYNTHETIC))
    assert 37000 <= parsed["carrier_hz"] <= 39000
    assert len(parsed["pairs"]) == 10


def test_decode_synthetic_to_known_byte():
    parsed = parse_pronto_words(_words(SYNTHETIC))
    bits = decode_bits(parsed["pairs"])
    assert len(bits) == 8
    assert bits_to_bytes_lsb(bits) == [0x05]


def test_real_frame_is_thirteen_bytes():
    frames = extract_pronto_frames(FIXTURE.read_text())
    assert len(frames) == 2
    for frame in frames:
        decoded = decode_frame(frame)
        assert len(decoded["bytes"]) == 13
        assert 37000 <= decoded["carrier_hz"] <= 39000


def test_different_temps_decode_differently():
    frames = extract_pronto_frames(FIXTURE.read_text())
    a = decode_frame(frames[0])["bytes"]
    b = decode_frame(frames[1])["bytes"]
    assert a != b


def test_comment_containing_marker_text_is_not_a_frame():
    # A header/comment line may contain the literal "Received Pronto: data="
    # phrase; it must not produce a spurious empty frame.
    log = (
        "# Paste the ESPHome 'Received Pronto: data=' block below\n"
        "[..][I][remote.pronto:231]: Received Pronto: data=\n"
        "[..][I][remote.pronto:239]: " + SYNTHETIC + "\n"
    )
    frames = extract_pronto_frames(log)
    assert len(frames) == 1
    assert decode_frame(frames[0])["bytes"] == [0x05]
