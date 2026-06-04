"""Dev tool: parse ESPHome Pronto IR dumps into bytes for protocol analysis."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PRONTO_UNIT_US = 0.241246
SPACE_ONE_THRESHOLD = 40  # space value above this is a logical 1
MIN_FRAME_WORDS = 4  # a valid Pronto frame needs at least the 4-word header


def parse_pronto_words(words: list[int]) -> dict:
    """Split a Pronto word list into carrier + (mark, space) burst pairs."""
    _preamble, carrier_word, n1, _n2 = words[:4]
    period_us = carrier_word * PRONTO_UNIT_US
    carrier_hz = round(1_000_000 / period_us) if period_us else 0
    body = words[4 : 4 + 2 * n1]
    pairs = list(zip(body[0::2], body[1::2]))
    return {"carrier_hz": carrier_hz, "pairs": pairs}


def decode_bits(pairs: list[tuple[int, int]]) -> list[int]:
    """Decode data bits, skipping the leader (first pair) and stop (last pair)."""
    return [1 if space > SPACE_ONE_THRESHOLD else 0 for _mark, space in pairs[1:-1]]


def bits_to_bytes_lsb(bits: list[int]) -> list[int]:
    """Group bits into bytes, least-significant bit first (NEC convention)."""
    out = []
    for i in range(0, len(bits) - len(bits) % 8, 8):
        chunk = bits[i : i + 8]
        out.append(sum(b << j for j, b in enumerate(chunk)))
    return out


def decode_frame(words: list[int]) -> dict:
    """Decode a Pronto word list to bytes + carrier."""
    parsed = parse_pronto_words(words)
    bits = decode_bits(parsed["pairs"])
    return {
        "carrier_hz": parsed["carrier_hz"],
        "bits": bits,
        "bytes": bits_to_bytes_lsb(bits),
    }


def extract_pronto_frames(log_text: str) -> list[list[int]]:
    """Pull each 'Received Pronto' frame from an ESPHome log into a word list."""
    frames: list[list[int]] = []
    current: list[str] | None = None
    for line in log_text.splitlines():
        if "Received Pronto: data=" in line:
            if current is not None and len(current) >= MIN_FRAME_WORDS:
                frames.append([int(w, 16) for w in current])
            current = []
            continue
        if current is not None and "remote.pronto" in line:
            hexpart = line.split("]:", 1)[-1].strip()
            current.extend(re.findall(r"[0-9A-Fa-f]{4}", hexpart))
    if current is not None and len(current) >= MIN_FRAME_WORDS:
        frames.append([int(w, 16) for w in current])
    return frames


def main(path: str) -> None:
    """Print decoded bytes for every frame in a log file."""
    for i, frame in enumerate(extract_pronto_frames(Path(path).read_text())):
        decoded = decode_frame(frame)
        hexbytes = " ".join(f"{b:02X}" for b in decoded["bytes"])
        print(f"frame {i}: carrier={decoded['carrier_hz']}Hz bytes=[{hexbytes}]")


if __name__ == "__main__":
    main(sys.argv[1])
