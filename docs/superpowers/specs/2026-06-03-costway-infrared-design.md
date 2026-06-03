# Costway Minisplit IR — Home Assistant Integration Design

**Date:** 2026-06-03
**Status:** Approved (brainstorming complete)
**Domain:** `costway_infrared`

## Summary

A HACS-installable Home Assistant custom integration that exposes a `climate`
entity for a Costway minisplit air conditioner and transmits commands over
infrared. It builds on the core **`infrared`** integration (introduced in Home
Assistant 2026.4) and mirrors the structure of the **`lg_infrared`** integration:
the config flow selects an infrared *emitter* entity, and commands are sent with
`infrared.async_send_command()`. Communication is one-way, fire-and-forget, with
optimistic local state (no feedback channel from the unit).

The MVP controls **target temperature** and **power on/off**. Mode (cool/heat)
and fan speed are explicitly deferred but the architecture is designed so they
can be added without reworking the entity.

## Background / discovery findings

The Costway remote was captured with a Seeed **XIAO IR Mate** (ESPHome
`ir_rf_proxy`) using `dump: all` on its `remote_receiver`. Findings:

- **Full-state protocol, not relative.** Every button press transmits a complete
  ~13-byte frame (≈104 data bits, 106 Pronto burst pairs). Temperature — and
  presumably mode/fan/power — are encoded inside each frame. There is **no
  discrete "temp up"/"temp down" code** to replay.
- **Each temperature is a distinct, reproducible frame.** Frames share a constant
  leader (`015B 00AC …`) and differ in specific bit positions as temperature
  changes.
- **NEC-style timing, but not natively decoded.** Leader ≈ 9 ms mark / 4.5 ms
  space; pulse-distance bits (`0015 0016` = 0, `0015 0041` = 1). The frame is
  ~104 bits, so ESPHome's `NEC` decoder correctly rejects it. The `JVC`/`LG`
  decoder lines seen in the logs are **false partial decodes** of the first
  16/32 bits — note the constant `0xC3` device-address header. ESPHome's AC
  decoders (Coolix, Toshiba, …) did not fire, so **no off-the-shelf protocol
  library exists** for this device.
- **Conclusion:** the protocol is regular and very likely reverse-engineerable
  into a computed encoder. Discrete up/down (relative + assumed state) is
  impossible; pure library reuse (the easy `lg_infrared` path) is unavailable.

## Decisions

- **Direction: decode-first.** Capture a labeled dataset, attempt to crack the
  byte layout + checksum. If it cracks → computed encoder. If not → learned
  lookup table. The capture work feeds both, so the gate is low-risk.
- **MVP scope:** target temperature + power on/off. `hvac_modes = [OFF, COOL]`,
  where `COOL` is the single "running" mode for now.
- **Temperature unit:** Fahrenheit. The remote and frames are °F-native; the
  entity reports `°F` and Home Assistant converts for display if the system is
  metric.

## Architecture

### The swappable protocol backend (the key seam)

The climate entity never knows *how* a frame is built. It depends only on:

```python
class CostwayEncoder(Protocol):
    def encode(self, state: CostwayState) -> InfraredCommand: ...

@dataclass
class CostwayState:
    power: bool
    target_temp_f: int
    # mode, fan added later
```

Two interchangeable implementations, selected by the decode result:

- **`ComputedEncoder` (A′):** constructs the 13-byte frame from `state`, computes
  the checksum, and renders NEC-style raw mark/space microsecond timings.
  Scales naturally to mode/fan.
- **`TableEncoder` (B):** `dict[CostwayState, raw_timings]` populated from captured
  frames. Fallback if the checksum will not crack. Does not scale to mode/fan
  (combinatorial capture), so it is an MVP-only stopgap.

The entity calls `encode(state)` and passes the result to
`infrared.async_send_command()`. Swapping backends never touches the entity.

### Components

| File | Responsibility |
|---|---|
| `custom_components/costway_infrared/__init__.py` | Set up config entry, forward to `climate` platform |
| `custom_components/costway_infrared/manifest.json` | Metadata; `dependencies: ["infrared"]` |
| `custom_components/costway_infrared/const.py` | Domain, defaults, temp range/step |
| `custom_components/costway_infrared/config_flow.py` | Select emitter via `infrared.async_get_emitters()`; abort `no_emitters` |
| `custom_components/costway_infrared/climate.py` | `ClimateEntity`, optimistic state, calls encoder + `async_send_command` |
| `custom_components/costway_infrared/encoder.py` | `CostwayState`, `CostwayEncoder` protocol, `ComputedEncoder` / `TableEncoder` |
| `custom_components/costway_infrared/strings.json` + `translations/` | UI strings |
| `tools/decode.py` | Dev-only: parse ESPHome Pronto dumps → bits → bytes; diff frames |
| `tests/` | Encoder golden tests, decoder tests, config-flow tests |

### Data flow

```
User sets temp in HA
  → climate entity updates optimistic CostwayState
  → encoder.encode(state) → InfraredCommand (raw timings)
  → infrared.async_send_command(hass, emitter_entity_id, command)
  → XIAO IR Mate transmits IR
  → minisplit
```

## Phase 1 — decode (gated)

1. **Capture a labeled dataset** with a precise script: fixed mode/fan, one frame
   per temperature across the full range (capture each ≥2× for stability), plus
   power-off and power-on frames. Save raw ESPHome logs.
2. **`tools/decode.py`** parses Pronto dumps into bytes and diffs frames to locate:
   - the temperature byte(s) and their encoding (binary / BCD / offset),
   - the constant header (`0xC3 …`),
   - the checksum byte (hypothesize sum or XOR of the payload; verify across all
     frames).
3. **Gate:** checksum hypothesis verifies across the entire dataset → implement
   `ComputedEncoder`. Otherwise → `TableEncoder` from the captured frames.
4. Captured frames become **golden test fixtures** regardless of outcome.

### Known unknown to confirm in Phase 1

The public API for constructing an `InfraredCommand` from our own raw timings.
`lg_infrared` uses `make_lg_tv_command(...)` from the external `infrared_protocols`
library; we need the raw-timings constructor exposed by
`homeassistant.components.infrared`. Confirm against source before building the
encoder.

## Error handling

- Fire-and-forget: no acknowledgement from the unit. State is optimistic and
  restored across restarts (`RestoreEntity`).
- No emitter configured/available → entity `unavailable`.
- Target temperature clamped to the supported range.
- `dump: all` on the XIAO is a discovery-only change; revert (or set `dump: raw`)
  after Phase 1 to avoid log overhead.

## Testing strategy

- **Encoder golden tests:** known `CostwayState` → exact captured frame bytes →
  expected raw timings, asserted against real captures.
- **`decode.py` tests:** parse known dump fixtures → expected byte frames.
- **Config-flow tests:** emitter selection, `no_emitters` abort, per HA patterns.

## Out of scope (for now)

- HVAC modes beyond OFF/COOL (heat, dry, fan-only, auto).
- Fan speed and swing control.
- Reading actual unit state (no feedback channel exists).
- Celsius-native operation / remote C/F toggle handling.

## Distribution

`custom_components/costway_infrared/` installable via HACS as a custom repository,
or by manual copy into the Home Assistant `config/custom_components/` directory.
