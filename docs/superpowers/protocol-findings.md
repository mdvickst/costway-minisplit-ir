# Costway Minisplit IR — Protocol Findings

**Date:** 2026-06-04
**Source data:** `tests/fixtures/labeled/cool_auto_65f.txt` … `cool_auto_75f.txt`
(Cool mode, fan Auto, °F display), decoded with `tools/decode.py`.

## GATE DECISION: **COMPUTED**

A single checksum formula and clean temperature encodings verify across **all 11
captured frames** (see `verify` note below). We implement a computed encoder
(plan Task 11A); the table encoder (Task 11B) is skipped.

## Frame format

- 13 bytes, NEC-style pulse-distance, carrier ≈ 38 kHz (Pronto `carrier_word=0x6D`).
- Decoder reads bits **LSB-first per byte**; `encoder.render_nec_timings` emits bits
  LSB-first, so byte values below are in that same representation and round-trip
  exactly to the captured timings.

### Decoded captures (Cool / fan Auto)

```
°F  b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 b12
65  C3 50 E0 00 A0 00 22 00 00 20 92  00  67
66  C3 58 E0 00 A0 00 22 00 00 20 94  00  71
67  C3 58 E0 00 A0 00 22 00 00 20 96  00  73
68  C3 60 E0 00 A0 00 22 00 00 20 98  00  7D
69  C3 68 E0 00 A0 00 22 00 00 20 9A  00  87
70  C3 68 E0 00 A0 00 22 00 00 20 9C  00  89
71  C3 70 E0 00 A0 00 22 00 00 20 9E  00  93
72  C3 70 E0 00 A0 00 22 00 00 20 A0  00  95
73  C3 78 E0 00 A0 00 22 00 00 20 A2  00  9F
74  C3 78 E0 00 A0 00 22 00 00 20 A4  00  A1
75  C3 80 E0 00 A0 00 22 00 00 20 A6  00  AB
```

### Byte semantics

| Byte | Meaning | Value / formula |
|---|---|---|
| 0 | Header / address | `0xC3` (constant) |
| 1 | **Celsius setpoint** | `(round((°F − 32) × 5/9) − 8) << 3` |
| 2 | Constant | `0xE0` |
| 3 | Constant | `0x00` |
| 4 | Mode + fan + power state | `0xA0` = Cool / fan Auto / on |
| 5 | Constant | `0x00` |
| 6 | Constant | `0x22` |
| 7 | Constant | `0x00` |
| 8 | Constant | `0x00` |
| 9 | Constant | `0x20` |
| 10 | **Fahrenheit setpoint** | `(°F + 8) << 1` |
| 11 | Constant | `0x00` |
| 12 | **Checksum** | `sum(bytes[0:12]) & 0xFF` |

Verified: a generator using the three formulas + the constants above reproduces
**all 11** captured 13-byte frames byte-for-byte.

### Timings (from Pronto values × `0x6D × 0.241246` ≈ 26.3 µs/unit)

| Element | Pronto | µs (approx) |
|---|---|---|
| Leader mark | `0x15B` | ~9100 |
| Leader space | `0x0AC` | ~4500 |
| Bit mark | `0x015` | ~560 |
| Zero space | `0x016` | ~560 |
| One space | `0x041` | ~1690 |
| Stop space | `0x181` | ~10000 |

These match the defaults already in `encoder.py`.

## Power on/off (verified)

Captured at 75 °F, Cool:
```
power_off  C3 80 E0 00 A0 00 22 00 00 00 A6 05 90
power_on   C3 80 E0 00 A0 00 22 00 00 20 A6 05 B0
cool set   C3 80 E0 00 A0 00 22 00 00 20 A6 00 AB   (setpoint, for reference)
```

- **`byte[9]` = power state:** `0x20` = on, `0x00` = off.
- **`byte[11]` = command marker:** `0x00` = normal setpoint, `0x05` = power-button press.
- Checksum follows automatically (`sum(bytes[0:12]) & 0xFF`).

**Encoder model (MVP):**
- `power=True` → setpoint frame: `byte[9]=0x20, byte[11]=0x00` (matches all 11 temp captures).
- `power=False` → power-off frame: `byte[9]=0x00, byte[11]=0x05` (matches `power_off` capture).
- A dedicated power-**on** button frame (`byte[9]=0x20, byte[11]=0x05`) also exists; not
  needed unless on-unit testing shows a setpoint frame won't wake an off unit.

## Mode: Cool vs Heat (IMPLEMENTED)

`CostwayState.mode` ("cool"/"heat") selects the byte set below; `ComputedEncoder`
reproduces both modes' setpoint frames. OFF sends the verified mode-independent
power-off frame. Heat-specific power-off was not separately captured (not needed,
since the power-off command turns the unit off regardless of prior mode).


Cool/fan-auto vs Heat/auto differ in bytes `[1, 4, 6, 9, 11]` (checksum follows):

| byte | Cool | Heat | meaning |
|---|---|---|---|
| 1 (low 3 bits) | `000` | `111` | mode flag; upper 5 bits remain the °C setpoint |
| 4 | `0xA0` | `0x60` | mode + fan |
| 6 | `0x22` | `0x82` | mode |
| 9 (on) | `0x20` | `0x30` | heat sets bit `0x10` |
| 11 (setpoint) | `0x00` | `0x01` | mode marker |

`byte[10]` (°F setpoint) and the checksum are mode-independent.

## Fan speed (Cool IMPLEMENTED; Heat pending)

`byte[4]` combines mode + fan. Cool captures at 72 °F:

| Fan | byte[4] | byte[11] |
|---|---|---|
| Auto | `0xA0` | `0x00` (setpoint) |
| Low | `0x60` | `0x04` (fan button) |
| Medium | `0x40` | `0x04` |
| High | `0x20` | `0x04` |

`byte[11]` is the **command/button marker**: `0x00` cool-setpoint, `0x01`
heat-setpoint, `0x02` swing-vertical, `0x03` swing-horizontal, `0x04` fan,
`0x05` power. `ComputedEncoder.build_frame(state, command=...)` sets it.

Heat + non-auto fan is **not yet captured** (`byte[4]` for those combos unknown);
the encoder falls back to Heat/Auto until captured.

## Swing (analysis — NOT yet implemented; needs disambiguation)

At Cool / fan Auto / 72 °F (baseline `byte[1]=0x70`, `byte[2]=0xE0`):
- **Vertical** → `byte[1]` low-3 bits flip `0x0`↔`0x7`; button marker `byte[11]=0x02`.
- **Horizontal** → `byte[2]` `0xE0`→`0x00`; button marker `byte[11]=0x03`.

**Open question:** the `byte[1]` low-3 bits that vertical swing flips are the
**same bits currently used as the Heat mode flag** (`0x07`). Either those bits are
vertical-swing-only (and the Heat captures happened to have vertical swing ON,
meaning the Heat encoder's `byte[1] |= 0x07` is wrong), or they encode mode. Mode
is independently distinguished by `byte[4]/[6]/[9]`. **Resolve with a Heat capture
taken with vertical swing OFF** before implementing swing / trusting Heat.

## Receiver / listening (HA 2026.6 — planned)

`homeassistant.components.infrared.async_subscribe_receiver(hass, entity_id,
callback)` delivers an `InfraredReceivedSignal` (unsubscribe callable returned);
device integrations can instead extend `InfraredReceiverConsumerEntity` and
implement `_handle_signal(signal)`. Plan: subscribe to the XIAO receiver, decode
incoming frames (runtime port of `tools/decode.py`), and update HA state so the
physical remote keeps HA in sync. (Needs `InfraredReceivedSignal` structure.)

## infrared platform API (HA 2026.4, from home-assistant/core `dev`)

From `homeassistant.components.infrared`:
```python
@callback
def async_get_emitters(hass: HomeAssistant) -> list[str]: ...   # emitter entity_ids

async def async_send_command(
    hass: HomeAssistant,
    entity_id_or_uuid: str,
    command: InfraredCommand,          # = infrared_protocols.commands.Command
    context: Context | None = None,
) -> None: ...
```

The command type is `infrared_protocols.commands.Command` (abstract):
```python
class Command(abc.ABC):
    def __init__(self, *, modulation: int, repeat_count: int = 0) -> None: ...
    @abc.abstractmethod
    def get_raw_timings(self) -> list[int]:
        """Positive = pulse (high) µs; negative = space (low) µs."""
```
- `modulation` is the carrier in **Hz** (NEC uses `38000`).
- The library's `NECCommand` is fixed at 32-bit NEC — unusable for our 104-bit
  frame. We define our own `Command` subclass.

**Bridge plan (`transmit.py`):** our `encoder.encode(state)` returns *positive*
mark/space pairs `[mark, space, mark, space, …]`. A `CostwayCommand(Command)`
wraps them, returning `get_raw_timings()` as signed µs (negate odd indices =
spaces), with `modulation=CARRIER_HZ`. `async_send_timings(hass, emitter_id,
timings)` constructs it and calls `infrared.async_send_command`.
`async_get_emitter_ids(hass)` returns `infrared.async_get_emitters(hass)` directly.

**Note:** the HA entity layer (`transmit`, `config_flow`, `climate`, `__init__`)
cannot be unit-tested on this Python 3.11 box (HA needs 3.13+); its tests run in
the user's HA environment and on-unit (plan Task 15).
