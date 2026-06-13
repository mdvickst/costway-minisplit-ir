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

### Byte semantics (COMPLETE — verified against all 12 labeled fixtures)

Each feature maps to dedicated, independent bytes (decoder LSB-first view):

| Byte | Meaning | Value / formula |
|---|---|---|
| 0 | Header / address | `0xC3` (constant) |
| 1 | **Celsius setpoint** (upper 5 bits) + **vertical swing** (low 3 bits) | `((round((°F−32)×5/9) − 8) << 3) \| (0x07 if vertical_swing else 0)` |
| 2 | **Horizontal swing** | `0xE0` off / `0x00` on |
| 3 | Constant | `0x00` |
| 4 | **Fan speed** (mode-independent) | Auto `0xA0` / Low `0x60` / Medium `0x40` / High `0x20` |
| 5 | Constant | `0x00` |
| 6 | **Mode** | Cool `0x22` / Heat `0x82` |
| 7, 8 | Constant | `0x00` |
| 9 | **Power + mode** | Off `0x00` / Cool-on `0x20` / Heat-on `0x30` |
| 10 | **Fahrenheit setpoint** | `(°F + 8) << 1` |
| 11 | **Command/button marker** | temp `0x00`, mode `0x01`, swing-V `0x02`, swing-H `0x03`, fan `0x04`, power `0x05` |
| 12 | **Checksum** | `sum(bytes[0:12]) & 0xFF` |

This supersedes the earlier (partly mistaken) analysis: `byte[4]` is fan-**only**
(not mode+fan), mode lives in `byte[6]`/`byte[9]`, and the `byte[1]` low-3 bits are
**vertical swing**, not the heat flag. The two earlier "heat auto 65/66" captures
were actually Heat + fan **Low** + vertical-swing **on** (a stateless toggle left
on). Swing is **absolute** in the frame (on/off are distinct), so Home Assistant
commands it directly with no toggle drift.

**Swing bits ride in every frame (confirmed across all 26 captures).** The
remote's swing buttons are toggles in the UX, but the remote tracks both swing
states internally (no display for them) and stamps the current absolute values
into *every* frame — temp, fan, mode, power alike. Evidence: vertical presses
alternate `7→0` within a session (frame carries the *new* state); the horizontal
bit set during the swing captures persisted into all later heat temp/fan frames.
Two consecutive-looking horizontal captures can therefore be identical — parity
of an undisplayed toggle isn't observable. Consequences: (1) the receiver sync
re-learns swing state from *any* remote press, not just swing presses; (2) every
HA-sent command also enforces HA's swing belief on the unit — configure the
receiver so this stays in sync.

Verified: `ComputedEncoder` reproduces all 12 labeled fixtures (cool temps, cool
fans, heat fans, both swings, power-off) byte-for-byte.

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

## Feature status (all IMPLEMENTED in `ComputedEncoder` + climate)

Mode, fan, vertical swing, and horizontal swing are all live and verified against
the labeled fixtures — see the complete **Byte semantics** table above for the
authoritative encoding. `CostwayState` carries `power, target_temp_f, mode, fan,
swing_vertical, swing_horizontal`; `build_frame(state, command=...)` sets the
`byte[11]` button marker. Power-off is the verified Cool/Auto/no-swing frame.

## Receiver / listening (HA 2026.6 — IMPLEMENTED)

`InfraredReceivedSignal` is a frozen dataclass: `timings: list[int]` (signed µs,
positive mark / negative space) + `modulation: int | None`.
`infrared.async_subscribe_receiver(hass, entity_id, callback)` returns an
unsubscribe callable.

Implementation: `receive.py` is the exact inverse of the encoder —
`decode_timings()` (tolerant thresholds for jitter; validates leader, 104-bit
length, `0xC3` header, and checksum) and `frame_to_state()` (rejects implausible
byte values). The climate entity subscribes when an optional **receiver** is
configured (config flow entity selector; reconfigure step supported) and syncs
HA state from any valid frame it hears. Power-off frames only update the power
aspect (their other bytes are fixed defaults). Echoes of our own transmissions
decode to the state just set, so they are harmless no-ops. Verified: 1728-state
synthetic round-trip + all 26 real captures decode (with jitter); TV-remote
bursts and corrupted frames are rejected.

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
