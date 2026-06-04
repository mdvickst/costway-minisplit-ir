# Costway Infrared Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a HACS-installable Home Assistant `climate` integration (`costway_infrared`) that controls a Costway minisplit's target temperature and power over IR, transmitting through the core `infrared` platform / XIAO IR Mate.

**Architecture:** A `ClimateEntity` holds optimistic state and asks a swappable `CostwayEncoder` to turn that state into an `InfraredCommand` (raw mark/space timings), then sends it via `infrared.async_send_command()`. The encoder backend is decided by a gated protocol-decode phase: a **computed** encoder if the 13-byte NEC-style frame's temperature/checksum structure cracks, otherwise a **learned table** encoder built from captured frames.

**Tech Stack:** Python 3.12+, Home Assistant 2026.4+ (`infrared` integration), pytest + `pytest-homeassistant-custom-component`, ESPHome (XIAO IR Mate, discovery only).

---

## File structure

```
costway-minisplit-ir/
├── custom_components/costway_infrared/
│   ├── __init__.py          # config entry setup/unload, builds the encoder, forwards to climate
│   ├── manifest.json        # metadata; dependencies: ["infrared"]
│   ├── const.py             # DOMAIN, temp range/step, config keys
│   ├── config_flow.py       # select infrared emitter entity
│   ├── transmit.py          # thin wrapper over the infrared platform API
│   ├── encoder.py           # CostwayState, CostwayEncoder protocol, NEC renderer, Table/Computed encoders
│   ├── climate.py           # CostwayClimate entity (optimistic, RestoreEntity)
│   ├── strings.json         # UI strings
│   └── translations/en.json # English translations
├── tools/
│   └── decode.py            # dev-only: parse ESPHome Pronto dumps -> bytes; diff frames
├── tests/
│   ├── conftest.py
│   ├── fixtures/sample_log.txt   # real captured ESPHome log (discovery data)
│   ├── test_decode.py
│   ├── test_encoder.py
│   ├── test_transmit.py
│   ├── test_config_flow.py
│   └── test_climate.py
├── docs/superpowers/
│   ├── specs/2026-06-03-costway-infrared-design.md   # (exists)
│   ├── plans/2026-06-03-costway-infrared.md          # (this file)
│   └── protocol-findings.md                          # produced in Phase 1
├── hacs.json
├── requirements_test.txt
├── pyproject.toml
├── .gitignore
└── README.md
```

**Decision gate:** Task 9 produces `docs/superpowers/protocol-findings.md` and selects **Computed** (Task 11A) or **Table** (Task 11B). All later tasks depend only on the `CostwayEncoder` interface, so the rest of the plan is identical either way.

---

## Phase 0 — Scaffolding

### Task 1: Repo scaffolding and tooling config

**Files:**
- Create: `.gitignore`, `pyproject.toml`, `requirements_test.txt`, `hacs.json`, `README.md`
- Create: `custom_components/costway_infrared/__init__.py` (placeholder), `const.py`, `manifest.json`
- Create: `tests/conftest.py`

- [ ] **Step 1: Create `.gitignore`**

```gitignore
__pycache__/
*.pyc
.pytest_cache/
.venv/
venv/
.coverage
htmlcov/
*.egg-info/
.DS_Store
```

- [ ] **Step 2: Create `requirements_test.txt`**

```
homeassistant>=2026.4
pytest>=8.0
pytest-homeassistant-custom-component>=0.13
```

- [ ] **Step 3: Create `pyproject.toml`**

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"

[tool.ruff]
target-version = "py312"
line-length = 88
```

- [ ] **Step 4: Create `hacs.json`**

```json
{
  "name": "Costway Infrared",
  "render_readme": true,
  "homeassistant": "2026.4.0"
}
```

- [ ] **Step 5: Create `custom_components/costway_infrared/const.py`**

```python
"""Constants for the Costway Infrared integration."""

DOMAIN = "costway_infrared"

CONF_EMITTER = "emitter"
CONF_NAME = "name"

# Costway remote is Fahrenheit-native.
MIN_TEMP_F = 60
MAX_TEMP_F = 86
TEMP_STEP_F = 1
```

- [ ] **Step 6: Create `custom_components/costway_infrared/manifest.json`**

```json
{
  "domain": "costway_infrared",
  "name": "Costway Infrared",
  "codeowners": ["@mark-vickstrom"],
  "config_flow": true,
  "dependencies": ["infrared"],
  "documentation": "https://github.com/mark-vickstrom/costway-minisplit-ir",
  "integration_type": "device",
  "iot_class": "assumed_state",
  "requirements": [],
  "version": "0.1.0"
}
```

- [ ] **Step 7: Create placeholder `custom_components/costway_infrared/__init__.py`**

```python
"""The Costway Infrared integration."""
```

- [ ] **Step 8: Create `tests/conftest.py`**

```python
"""Pytest fixtures for the Costway Infrared integration."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""
    yield
```

- [ ] **Step 9: Create `README.md`**

```markdown
# Costway Infrared

Home Assistant custom integration that controls a Costway minisplit's
temperature and power over IR via the core `infrared` integration
(e.g. a Seeed XIAO IR Mate). See `docs/superpowers/specs/` for design.
```

- [ ] **Step 10: Install test deps and verify collection**

Run: `pip install -r requirements_test.txt && pytest -q`
Expected: pytest runs and collects 0 tests (exit 0, "no tests ran").

- [ ] **Step 11: Commit**

```bash
git add .gitignore pyproject.toml requirements_test.txt hacs.json README.md custom_components tests
git commit -m "chore: scaffold costway_infrared integration"
```

---

## Phase 1 — Protocol decode tooling (gated)

### Task 2: Capture-data fixture

**Files:**
- Create: `tests/fixtures/sample_log.txt`

- [ ] **Step 1: Save two real captured frames as a fixture**

Create `tests/fixtures/sample_log.txt` with this exact content (two distinct-temperature frames captured from the Costway remote during discovery):

```
[18:11:09.570][I][remote.pronto:231]: Received Pronto: data=
[18:11:09.576][I][remote.pronto:239]: 0000 006D 006A 0000 015B 00AC 0016 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016
[18:11:09.582][I][remote.pronto:239]: 0015 0016 0015 0041 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016
[18:11:09.592][I][remote.pronto:239]: 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016
[18:11:09.592][I][remote.pronto:239]: 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0041 0015 0016
[18:11:09.596][I][remote.pronto:239]: 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0041 0015 0016 0015 0041 0015 0016 0015 0041 0015 0016 0015 0181
[18:11:13.560][I][remote.pronto:231]: Received Pronto: data=
[18:11:13.564][I][remote.pronto:239]: 0000 006D 006A 0000 015B 00AC 0016 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016
[18:11:13.570][I][remote.pronto:239]: 0015 0016 0015 0041 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016
[18:11:13.585][I][remote.pronto:239]: 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016
[18:11:13.586][I][remote.pronto:239]: 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0016 0015 0016 0015 0041 0015 0016 0015 0041 0015 0016
[18:11:13.589][I][remote.pronto:239]: 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0016 0015 0041 0015 0041 0015 0016 0015 0041 0015 0016 0015 0041 0015 0041 0015 0016 0015 0181
```

- [ ] **Step 2: Commit**

```bash
git add tests/fixtures/sample_log.txt
git commit -m "test: add real Costway IR capture fixture"
```

---

### Task 3: Pronto parser in `tools/decode.py`

**Files:**
- Create: `tools/decode.py`
- Test: `tests/test_decode.py`

The Pronto "learned" format is a list of 16-bit hex words: `[0x0000, carrier_word, n1, n2, <2*n1 burst pairs...>]`. Carrier period µs = `carrier_word * 0.241246`. Each burst pair is `(mark, space)`. For this device: pair[0] is the leader, pair[-1] is the stop; the 104 pairs between are bits where `space > 40` means `1`, else `0`. Bytes are LSB-first (NEC convention).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_decode.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_decode.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.decode'`.

- [ ] **Step 3: Write `tools/decode.py`**

```python
"""Dev tool: parse ESPHome Pronto IR dumps into bytes for protocol analysis."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PRONTO_UNIT_US = 0.241246
SPACE_ONE_THRESHOLD = 40  # space value above this is a logical 1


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
            if current is not None:
                frames.append([int(w, 16) for w in current])
            current = []
            continue
        if current is not None and "remote.pronto" in line:
            hexpart = line.split("]:", 1)[-1].strip()
            current.extend(re.findall(r"[0-9A-Fa-f]{4}", hexpart))
    if current:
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
```

- [ ] **Step 4: Add `tools/__init__.py` so the package imports in tests**

Create empty file `tools/__init__.py`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_decode.py -v`
Expected: PASS (4 passed).

- [ ] **Step 6: Commit**

```bash
git add tools/decode.py tools/__init__.py tests/test_decode.py
git commit -m "feat: add Pronto IR dump decoder tool"
```

---

### Task 4: Capture the labeled dataset (manual, hardware)

**Files:**
- Create: `tests/fixtures/labeled/` (one log file per labeled capture)

This is a manual hardware step; no code. The XIAO must still have `dump: all` on its `remote_receiver` (from discovery).

- [ ] **Step 1: Capture temperature sweep**

Set the remote to **Cool, fan Auto**. Point it at the XIAO. For each temperature from 60 °F to 86 °F, press until the display shows that temp, fire once, and copy the resulting `Received Pronto` block (the `:231` header line + all following `:239` lines) into `tests/fixtures/labeled/cool_auto_<temp>f.txt`. Capture each temperature twice to confirm stability.

- [ ] **Step 2: Capture power frames**

Capture `tests/fixtures/labeled/power_off.txt` (press power off) and `tests/fixtures/labeled/power_on.txt` (press power on).

- [ ] **Step 3: Sanity-decode the dataset**

Run: `python -m tools.decode tests/fixtures/labeled/cool_auto_72f.txt`
Expected: prints `frame ...: carrier=38022Hz bytes=[...]` with 13 bytes.

- [ ] **Step 4: Commit**

```bash
git add tests/fixtures/labeled
git commit -m "test: add labeled Costway IR capture dataset"
```

---

### Task 5: Protocol analysis and decision gate

**Files:**
- Create: `docs/superpowers/protocol-findings.md`

No production code. Use `tools/decode.py` to analyze the labeled dataset and write findings.

- [ ] **Step 1: Decode every labeled frame**

Run: `for f in tests/fixtures/labeled/*.txt; do echo "$f"; python -m tools.decode "$f"; done`
Expected: a 13-byte array per file.

- [ ] **Step 2: Identify the structure**

Lay the decoded byte arrays side by side ordered by temperature. Determine and record in `docs/superpowers/protocol-findings.md`:
- Which byte index(es) are constant (header/address) and their values.
- Which byte(s) change monotonically with temperature, and the exact formula (e.g. `byte[i] = temp_f - OFFSET`, or BCD, or bit-reversed).
- The checksum: test hypotheses `checksum == (sum(payload) & 0xFF)`, `sum(payload, +const) & 0xFF`, and `XOR(payload)`. Record the formula that holds for **every** frame, and which byte index holds it.
- The power-off / power-on byte differences vs a running frame.
- The carrier frequency and the leader/bit/stop timings (mark µs, space-0 µs, space-1 µs, leader mark/space µs, stop space µs) computed from the Pronto values × `0.241246 × carrier_word`.

- [ ] **Step 3: Record the decision**

In the findings doc, state the **GATE DECISION**:
- **COMPUTED** if a single checksum formula verifies across all frames and the temperature encoding is a clean function → implement Task 11A, skip 11B.
- **TABLE** otherwise → implement Task 11B, skip 11A.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/protocol-findings.md
git commit -m "docs: record Costway IR protocol findings and encoder decision"
```

---

### Task 6: Confirm the `infrared` platform API

**Files:**
- Modify: `docs/superpowers/protocol-findings.md` (append an "infrared API" section)

- [ ] **Step 1: Locate the API in the installed HA**

Run: `python -c "import homeassistant.components.infrared as m, inspect, os; print(os.path.dirname(m.__file__))"`
Then inspect that directory's `__init__.py` for the public helpers.

- [ ] **Step 2: Record the exact signatures**

Append to the findings doc the real signatures for:
- `async_get_emitters(hass)` — return type and what identifies each emitter (entity_id).
- `async_send_command(hass, emitter_entity_id, command, context=...)`.
- How to build a command from raw timings: the `InfraredCommand` class/constructor or a `from_raw_timings`-style helper, and the units it expects (µs, carrier Hz, repeat count). Note `command.get_raw_timings()` yields objects with `.high_us` / `.low_us`.

This section is the contract Task 7 (`transmit.py`) and Task 10/11 implement against.

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/protocol-findings.md
git commit -m "docs: record infrared platform API contract"
```

---

## Phase 2 — Encoder

### Task 7: State model + NEC raw-timings renderer

**Files:**
- Create: `custom_components/costway_infrared/encoder.py`
- Test: `tests/test_encoder.py`

This task builds the parts that do **not** depend on the gate: the immutable state, the encoder protocol, and a function that renders a 13-byte frame into raw mark/space µs timings using the timings recorded in the findings doc.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_encoder.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_encoder.py -v`
Expected: FAIL with `ModuleNotFoundError` / `ImportError`.

- [ ] **Step 3: Write `encoder.py` (state, protocol, renderer)**

Replace the µs constants below with the exact values recorded in `protocol-findings.md` (computed from the Pronto values). The defaults shown are the discovery measurements (carrier_word 0x6D, unit 26.30 µs).

```python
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
    """Optimistic state of the minisplit. Extend with mode/fan later."""

    power: bool
    target_temp_f: int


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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_encoder.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add custom_components/costway_infrared/encoder.py tests/test_encoder.py
git commit -m "feat: add Costway state model and NEC timing renderer"
```

---

### Task 8: Round-trip helper for golden tests

**Files:**
- Modify: `tests/test_encoder.py`

Add a test that proves `render_nec_timings` reproduces a real captured frame's bit pattern, so the encoder tasks (11A/11B) can be verified against captures.

- [ ] **Step 1: Write the failing test**

```python
# append to tests/test_encoder.py
from pathlib import Path

from tools.decode import extract_pronto_frames, decode_frame
from custom_components.costway_infrared.encoder import render_nec_timings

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
```

- [ ] **Step 2: Run test to verify it passes**

Run: `pytest tests/test_encoder.py::test_render_matches_captured_frame_bits -v`
Expected: PASS (the renderer's bit layout matches the decoder's).

- [ ] **Step 3: Commit**

```bash
git add tests/test_encoder.py
git commit -m "test: verify renderer reproduces captured frame bits"
```

---

### Task 11A: Computed encoder — **only if GATE DECISION == COMPUTED**

**Files:**
- Modify: `custom_components/costway_infrared/encoder.py`
- Test: `tests/test_encoder.py`

Implement the frame builder using the byte layout, temperature formula, and checksum recorded in `protocol-findings.md`. The golden test asserts the encoder reproduces the captured frames byte-for-byte.

- [ ] **Step 1: Write the failing golden test**

```python
# append to tests/test_encoder.py
import pytest
from custom_components.costway_infrared.encoder import ComputedEncoder, CostwayState

# (temp_f, expected 13 bytes) taken from running:
#   python -m tools.decode tests/fixtures/labeled/cool_auto_<temp>f.txt
# Fill GOLDEN from the decoded labeled dataset before implementing.
GOLDEN = [
    # (72, [0xC3, 0x..., ...]),
    # (68, [0xC3, 0x..., ...]),
]


@pytest.mark.parametrize("temp_f,expected", GOLDEN)
def test_computed_encoder_matches_capture(temp_f, expected):
    enc = ComputedEncoder()
    frame = enc.build_frame(CostwayState(power=True, target_temp_f=temp_f))
    assert frame == expected
```

- [ ] **Step 2: Populate GOLDEN**

Run `python -m tools.decode` on at least three `cool_auto_<temp>f.txt` files and paste their `(temp_f, [bytes])` into `GOLDEN`.

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/test_encoder.py -k computed -v`
Expected: FAIL (`ComputedEncoder` not defined).

- [ ] **Step 4: Implement `ComputedEncoder` in `encoder.py`**

Use the constants discovered in the findings doc. Template (replace `HEADER`, `TEMP_INDEX`, `TEMP_OFFSET`, `CHECKSUM_INDEX`, `_checksum` to match findings):

```python
# append to custom_components/costway_infrared/encoder.py

HEADER = (0xC3,)              # constant leading byte(s) from findings
FRAME_LEN = 13               # bytes
TEMP_INDEX = 6               # byte index encoding temperature (from findings)
TEMP_OFFSET = 0              # temp_f - TEMP_OFFSET, or BCD, per findings
POWER_INDEX = 5              # byte index whose bit toggles power (from findings)
POWER_BIT = 0x08             # power-on bit mask (from findings)
CHECKSUM_INDEX = 12          # byte index holding the checksum (from findings)


def _checksum(payload: list[int]) -> int:
    """Checksum formula verified across all captured frames (from findings)."""
    return sum(payload) & 0xFF


class ComputedEncoder:
    """Computes Costway IR frames algorithmically from state."""

    def build_frame(self, state: CostwayState) -> list[int]:
        frame = [0] * FRAME_LEN
        for i, b in enumerate(HEADER):
            frame[i] = b
        frame[TEMP_INDEX] = state.target_temp_f - TEMP_OFFSET
        if state.power:
            frame[POWER_INDEX] |= POWER_BIT
        frame[CHECKSUM_INDEX] = _checksum(frame[:CHECKSUM_INDEX])
        return frame

    def encode(self, state: CostwayState) -> list[int]:
        return render_nec_timings(self.build_frame(state))
```

- [ ] **Step 5: Iterate until the golden test passes**

Run: `pytest tests/test_encoder.py -k computed -v`
Expected: PASS for every GOLDEN entry. Adjust the constants/`_checksum` to match findings until green.

- [ ] **Step 6: Commit**

```bash
git add custom_components/costway_infrared/encoder.py tests/test_encoder.py
git commit -m "feat: add computed Costway IR encoder"
```

---

### Task 11B: Table encoder — **only if GATE DECISION == TABLE**

**Files:**
- Modify: `custom_components/costway_infrared/encoder.py`
- Create: `custom_components/costway_infrared/codes.py`
- Test: `tests/test_encoder.py`

Build a lookup table from the captured raw timings and a `TableEncoder` that replays them.

- [ ] **Step 1: Generate `codes.py` from the labeled dataset**

For each labeled file, decode to raw timings and record them keyed by state. Create `custom_components/costway_infrared/codes.py`:

```python
"""Captured Costway IR codes as raw mark/space µs timings.

Generated from tests/fixtures/labeled/*.txt via tools/decode.py + encoder.render_nec_timings.
Keys: (power: bool, target_temp_f: int). Power-off uses target_temp_f=-1.
"""

CODES: dict[tuple[bool, int], list[int]] = {
    # (True, 72): [9100, 4500, 560, 1690, ...],
}
```

Populate `CODES` by running, for each labeled temperature file:
`python -m tools.decode <file>` to get bytes, then `render_nec_timings(bytes)` for the timings — or store the decoded raw timings directly. Include all captured temps + `(False, -1)` for power-off and `(True, <last_temp>)` for power-on.

- [ ] **Step 2: Write the failing test**

```python
# append to tests/test_encoder.py
from custom_components.costway_infrared.encoder import TableEncoder, CostwayState
from custom_components.costway_infrared.codes import CODES


def test_table_encoder_returns_captured_timings():
    (power, temp), timings = next(iter(CODES.items()))
    enc = TableEncoder(CODES)
    assert enc.encode(CostwayState(power=power, target_temp_f=temp)) == timings


def test_table_encoder_clamps_to_nearest_known_temp():
    enc = TableEncoder(CODES)
    # 999 is out of range; must not raise, returns a known code.
    result = enc.encode(CostwayState(power=True, target_temp_f=999))
    assert result in CODES.values()
```

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/test_encoder.py -k table -v`
Expected: FAIL (`TableEncoder` not defined).

- [ ] **Step 4: Implement `TableEncoder` in `encoder.py`**

```python
# append to custom_components/costway_infrared/encoder.py

class TableEncoder:
    """Replays captured IR timings from a lookup table."""

    def __init__(self, codes: dict[tuple[bool, int], list[int]]) -> None:
        self._codes = codes

    def encode(self, state: CostwayState) -> list[int]:
        key = (state.power, state.target_temp_f)
        if key in self._codes:
            return self._codes[key]
        # Clamp to the nearest known temp for the same power state.
        candidates = [t for (p, t) in self._codes if p == state.power]
        if not candidates:
            candidates = [t for (_p, t) in self._codes]
        nearest = min(candidates, key=lambda t: abs(t - state.target_temp_f))
        power = state.power if (state.power, nearest) in self._codes else (
            not state.power
        )
        return self._codes[(power, nearest)]
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_encoder.py -k table -v`
Expected: PASS (2 passed).

- [ ] **Step 6: Commit**

```bash
git add custom_components/costway_infrared/encoder.py custom_components/costway_infrared/codes.py tests/test_encoder.py
git commit -m "feat: add table-based Costway IR encoder"
```

---

## Phase 3 — Home Assistant integration

### Task 9: Transmit wrapper

**Files:**
- Create: `custom_components/costway_infrared/transmit.py`
- Test: `tests/test_transmit.py`

Wrap the `infrared` API (signatures from Task 6 findings) so the rest of the integration depends on one small surface. Adjust the body to the real API; the wrapper's own signature stays as below.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_transmit.py
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.costway_infrared.transmit import async_send_timings


@pytest.mark.asyncio
async def test_async_send_timings_calls_infrared(hass):
    timings = [9100, 4500, 560, 560, 560, 1690]
    with patch(
        "custom_components.costway_infrared.transmit.infrared.async_send_command",
        new=AsyncMock(),
    ) as mock_send:
        await async_send_timings(hass, "infrared.living_room", timings)
    assert mock_send.await_count == 1
    args = mock_send.await_args
    assert args.args[1] == "infrared.living_room"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_transmit.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write `transmit.py`**

Use the real command constructor recorded in the findings doc in place of `_build_command`.

```python
"""Wrapper over the Home Assistant infrared platform."""

from __future__ import annotations

from homeassistant.components import infrared
from homeassistant.core import HomeAssistant

from .encoder import CARRIER_HZ


def _build_command(timings: list[int]):
    """Build an InfraredCommand from raw mark/space µs timings.

    Replace with the real constructor from homeassistant.components.infrared
    recorded in docs/superpowers/protocol-findings.md (Task 6).
    """
    return infrared.InfraredCommand.from_raw_timings(timings, carrier=CARRIER_HZ)


async def async_send_timings(
    hass: HomeAssistant, emitter_entity_id: str, timings: list[int]
) -> None:
    """Transmit raw IR timings through the given emitter entity."""
    await infrared.async_send_command(hass, emitter_entity_id, _build_command(timings))


def async_get_emitter_ids(hass: HomeAssistant) -> list[str]:
    """Return entity_ids of available infrared emitters."""
    return [e.entity_id for e in infrared.async_get_emitters(hass)]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_transmit.py -v`
Expected: PASS (1 passed).

- [ ] **Step 5: Commit**

```bash
git add custom_components/costway_infrared/transmit.py tests/test_transmit.py
git commit -m "feat: add infrared transmit wrapper"
```

---

### Task 10: Config flow

**Files:**
- Create: `custom_components/costway_infrared/config_flow.py`
- Test: `tests/test_config_flow.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config_flow.py
from unittest.mock import patch

import pytest

from homeassistant import config_entries, data_entry_flow

from custom_components.costway_infrared.const import DOMAIN, CONF_EMITTER


@pytest.mark.asyncio
async def test_flow_aborts_without_emitters(hass):
    with patch(
        "custom_components.costway_infrared.config_flow.async_get_emitter_ids",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "no_emitters"


@pytest.mark.asyncio
async def test_flow_creates_entry(hass):
    with patch(
        "custom_components.costway_infrared.config_flow.async_get_emitter_ids",
        return_value=["infrared.studio"],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMITTER: "infrared.studio"}
        )
    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_EMITTER] == "infrared.studio"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_config_flow.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write `config_flow.py`**

```python
"""Config flow for the Costway Infrared integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import CONF_EMITTER, CONF_NAME, DOMAIN
from .transmit import async_get_emitter_ids


class CostwayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Costway Infrared config flow."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        emitters = async_get_emitter_ids(self.hass)
        if not emitters:
            return self.async_abort(reason="no_emitters")

        if user_input is not None:
            return self.async_create_entry(
                title=user_input.get(CONF_NAME) or "Costway Minisplit",
                data=user_input,
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_EMITTER): vol.In(emitters),
                vol.Optional(CONF_NAME, default="Costway Minisplit"): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config_flow.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add custom_components/costway_infrared/config_flow.py tests/test_config_flow.py
git commit -m "feat: add config flow with emitter selection"
```

---

### Task 12: Climate entity

**Files:**
- Create: `custom_components/costway_infrared/climate.py`
- Test: `tests/test_climate.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_climate.py
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.components.climate import HVACMode

from custom_components.costway_infrared.climate import CostwayClimate
from custom_components.costway_infrared.encoder import CostwayState


class FakeEncoder:
    def __init__(self):
        self.last_state = None

    def encode(self, state: CostwayState):
        self.last_state = state
        return [1, 2, 3]


@pytest.mark.asyncio
async def test_set_temperature_sends_and_updates_state(hass):
    enc = FakeEncoder()
    entity = CostwayClimate("entry1", "Costway", "infrared.studio", enc)
    entity.hass = hass
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ) as mock_send:
        await entity.async_set_temperature(temperature=72)
    assert entity.target_temperature == 72
    assert enc.last_state == CostwayState(power=True, target_temp_f=72)
    assert mock_send.await_count == 1


@pytest.mark.asyncio
async def test_turn_off_sends_power_off(hass):
    enc = FakeEncoder()
    entity = CostwayClimate("entry1", "Costway", "infrared.studio", enc)
    entity.hass = hass
    with patch(
        "custom_components.costway_infrared.climate.async_send_timings",
        new=AsyncMock(),
    ):
        await entity.async_set_hvac_mode(HVACMode.OFF)
    assert entity.hvac_mode == HVACMode.OFF
    assert enc.last_state.power is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_climate.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Write `climate.py`**

```python
"""Climate entity for the Costway minisplit."""

from __future__ import annotations

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_EMITTER,
    CONF_NAME,
    DOMAIN,
    MAX_TEMP_F,
    MIN_TEMP_F,
    TEMP_STEP_F,
)
from .encoder import CostwayEncoder, CostwayState
from .transmit import async_send_timings


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the climate entity from a config entry."""
    encoder: CostwayEncoder = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            CostwayClimate(
                entry.entry_id,
                entry.data.get(CONF_NAME, "Costway Minisplit"),
                entry.data[CONF_EMITTER],
                encoder,
            )
        ]
    )


class CostwayClimate(RestoreEntity, ClimateEntity):
    """Optimistic, fire-and-forget climate entity for the Costway minisplit."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_min_temp = MIN_TEMP_F
    _attr_max_temp = MAX_TEMP_F
    _attr_target_temperature_step = TEMP_STEP_F
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.COOL]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(
        self,
        entry_id: str,
        name: str,
        emitter_entity_id: str,
        encoder: CostwayEncoder,
    ) -> None:
        self._encoder = encoder
        self._emitter_entity_id = emitter_entity_id
        self._attr_unique_id = entry_id
        self._attr_device_info = {"identifiers": {(DOMAIN, entry_id)}, "name": name}
        self._attr_hvac_mode = HVACMode.OFF
        self._attr_target_temperature = 72

    async def async_added_to_hass(self) -> None:
        """Restore previous optimistic state."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            if last.state in (HVACMode.OFF, HVACMode.COOL):
                self._attr_hvac_mode = HVACMode(last.state)
            temp = last.attributes.get(ATTR_TEMPERATURE)
            if temp is not None:
                self._attr_target_temperature = int(temp)

    def _current_state(self) -> CostwayState:
        return CostwayState(
            power=self._attr_hvac_mode != HVACMode.OFF,
            target_temp_f=int(self._attr_target_temperature),
        )

    async def _transmit(self, state: CostwayState) -> None:
        await async_send_timings(
            self.hass, self._emitter_entity_id, self._encoder.encode(state)
        )

    async def async_set_temperature(self, **kwargs) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        self._attr_target_temperature = max(MIN_TEMP_F, min(MAX_TEMP_F, int(temp)))
        if self._attr_hvac_mode == HVACMode.OFF:
            self._attr_hvac_mode = HVACMode.COOL
        await self._transmit(self._current_state())
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self._attr_hvac_mode = hvac_mode
        await self._transmit(self._current_state())
        self.async_write_ha_state()

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.COOL)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_climate.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add custom_components/costway_infrared/climate.py tests/test_climate.py
git commit -m "feat: add Costway climate entity"
```

---

### Task 13: Integration setup wiring

**Files:**
- Modify: `custom_components/costway_infrared/__init__.py`
- Test: `tests/test_init.py`

Build the chosen encoder and forward to the climate platform. Replace `_build_encoder` body to match the gate decision (Computed vs Table).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_init.py
import pytest

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.costway_infrared.const import DOMAIN, CONF_EMITTER


@pytest.mark.asyncio
async def test_setup_and_unload_entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_EMITTER: "infrared.studio"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.entry_id in hass.data[DOMAIN]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.entry_id not in hass.data[DOMAIN]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_init.py -v`
Expected: FAIL (setup not implemented).

- [ ] **Step 3: Write `__init__.py`**

For **COMPUTED**, `_build_encoder` returns `ComputedEncoder()`. For **TABLE**, it returns `TableEncoder(CODES)` (import `CODES` from `.codes`). Use the branch chosen at the gate.

```python
"""The Costway Infrared integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .encoder import CostwayEncoder, ComputedEncoder

PLATFORMS = [Platform.CLIMATE]


def _build_encoder() -> CostwayEncoder:
    """Return the encoder selected by the protocol-decode gate."""
    return ComputedEncoder()
    # TABLE branch instead:
    #   from .codes import CODES
    #   from .encoder import TableEncoder
    #   return TableEncoder(CODES)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = _build_encoder()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_init.py -v`
Expected: PASS (1 passed).

- [ ] **Step 5: Commit**

```bash
git add custom_components/costway_infrared/__init__.py tests/test_init.py
git commit -m "feat: wire up config entry setup and unload"
```

---

### Task 14: UI strings and translations

**Files:**
- Create: `custom_components/costway_infrared/strings.json`
- Create: `custom_components/costway_infrared/translations/en.json`

- [ ] **Step 1: Create `strings.json`**

```json
{
  "config": {
    "step": {
      "user": {
        "title": "Costway Minisplit",
        "data": {
          "emitter": "Infrared emitter",
          "name": "Name"
        }
      }
    },
    "abort": {
      "no_emitters": "No infrared emitters are available. Set up an infrared emitter (e.g. ESPHome / XIAO IR Mate) first."
    }
  }
}
```

- [ ] **Step 2: Create `translations/en.json` with identical content**

Copy the same JSON as `strings.json` into `custom_components/costway_infrared/translations/en.json`.

- [ ] **Step 3: Verify full suite passes**

Run: `pytest -q`
Expected: all tests PASS.

- [ ] **Step 4: Commit**

```bash
git add custom_components/costway_infrared/strings.json custom_components/costway_infrared/translations/en.json
git commit -m "feat: add UI strings and English translations"
```

---

### Task 15: End-to-end hardware verification

No automated test; this validates against the real unit.

- [ ] **Step 1: Install the integration**

Copy `custom_components/costway_infrared/` into the HA `config/custom_components/` directory (or add the repo to HACS as a custom repository) and restart Home Assistant.

- [ ] **Step 2: Add the integration**

Settings → Devices & Services → Add Integration → "Costway Infrared". Select the XIAO IR Mate emitter entity.

- [ ] **Step 3: Verify temperature control**

On the climate card, set several target temperatures and confirm the minisplit changes to each. Confirm turn off / turn on work.

- [ ] **Step 4: Revert discovery dump**

Remove the `dump: all` override (or set `dump: raw`) from the XIAO ESPHome config and re-flash, to stop discovery-time log overhead.

- [ ] **Step 5: Commit any fixes**

```bash
git add -A
git commit -m "fix: end-to-end hardware verification adjustments"
```

---

## Self-review notes

- **Spec coverage:** emitter selection (Task 10), `async_send_command` transmit (Task 9), swappable encoder seam (Tasks 7/11A/11B), decode-first gate + findings doc (Tasks 3–6), climate temp + power on/off in °F (Task 12), optimistic/RestoreEntity (Task 12), `no_emitters` abort (Task 10), golden tests from captures (Tasks 8/11), HACS layout + manifest `dependencies: ["infrared"]` (Task 1), dump revert (Task 15). All spec sections map to tasks.
- **Gate handling:** Tasks 11A and 11B are mutually exclusive per the Task 5 decision; Task 13 `_build_encoder` selects the matching branch. Every downstream task depends only on the `CostwayEncoder.encode()` interface, so the choice is isolated.
- **Type consistency:** `CostwayState(power, target_temp_f)`, `CostwayEncoder.encode() -> list[int]`, `render_nec_timings(bytes) -> list[int]`, `async_send_timings(hass, emitter_entity_id, timings)`, `async_get_emitter_ids(hass)`, `CONF_EMITTER`/`CONF_NAME` are used identically across all tasks.
- **Known unknowns (resolved by execution, not placeholders):** the exact `infrared` command constructor (Task 6 → Task 9 `_build_command`) and the protocol constants/timings (Task 5 → Tasks 7/11A). Both are discovered by earlier tasks and have concrete golden/mocked tests gating their correctness.
