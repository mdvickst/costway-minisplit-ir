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

## Open items (need more captures)

- **Power off / power on frames** — not yet captured. `byte[4]=0xA0` is the
  cool/fan-auto/**on** state; the power-off frame likely changes `byte[4]` (and the
  checksum follows). Needed to implement `HVACMode.OFF`. Capture `power_off.txt`
  and `power_on.txt`.
- **Mode / fan bytes** — out of MVP scope; `byte[4]` is the candidate when we
  extend later.

## infrared platform API

_To be filled from Task 6 introspection in the user's HA environment
(`async_send_command`, `async_get_emitters`, raw-timings command constructor)._
