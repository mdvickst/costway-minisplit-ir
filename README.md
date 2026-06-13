# Costway Infrared

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

A Home Assistant custom integration that controls a **Costway minisplit air
conditioner over infrared**. It builds on Home Assistant's core
[`infrared`](https://www.home-assistant.io/integrations/infrared/) integration
(introduced in 2026.4), so any IR emitter that platform supports — for example a
[Seeed XIAO IR Mate](https://wiki.seeedstudio.com/XIAO_IR_Mate_Smart_IR_Remote/)
running ESPHome — can drive the unit.

The IR protocol was reverse‑engineered from captured remote signals, so commands
are **computed** (not replayed recordings): any temperature, mode, fan speed, or
swing combination is generated on the fly. See
[`docs/superpowers/protocol-findings.md`](docs/superpowers/protocol-findings.md)
for the full byte‑level breakdown.

## Features

A standard Home Assistant `climate` entity exposing:

- **Power** on / off
- **Target temperature** (60–86 °F; the unit and frames are Fahrenheit‑native)
- **HVAC modes**: Off, Cool, Heat
- **Fan speed**: Auto, Low, Medium, High
- **Vertical swing** (on / off)
- **Horizontal swing** (on / off)

Commands are fire‑and‑forget, and Home Assistant keeps an optimistic assumed
state that is restored across restarts. Optionally, configure an IR **receiver**
(Home Assistant 2026.6+) and the integration also **listens**: when the physical
remote is used, the received frame is decoded and Home Assistant's state stays
in sync instead of going stale.

## Requirements

- Home Assistant **2026.4** or newer.
- The core **`infrared`** integration, already set up with at least one IR
  **emitter** entity (e.g. a XIAO IR Mate / ESPHome device with an IR LED).
- A Costway minisplit using the supported IR protocol (13‑byte, NEC‑style,
  38 kHz — header byte `0xC3`). If your remote differs, the codes may not match;
  open an issue with a capture.

## Installation

### HACS (custom repository)

1. In Home Assistant, go to **HACS → ⋮ (top right) → Custom repositories**.
2. Add `https://github.com/mdvickst/costway-minisplit-ir` with category
   **Integration**, then click **Add**.
3. Find **Costway Infrared** in HACS, click **Download**, and restart Home
   Assistant.

### Manual

Copy `custom_components/costway_infrared/` into your Home Assistant
`config/custom_components/` directory and restart.

## Configuration

1. **Settings → Devices & Services → Add Integration → “Costway Infrared”.**
2. Select the **infrared emitter** entity to transmit through (the integration
   aborts with *no emitters* if none are configured yet — set up the `infrared`
   integration first).
3. Optionally select an **infrared receiver** entity (HA 2026.6+) to keep state
   in sync when the physical remote is used.
4. Optionally name the device.

To add or change the receiver later, use **Reconfigure** on the integration
entry — no need to remove and re‑add it.

A climate card appears with temperature, mode, fan, and swing controls. Point the
emitter at the minisplit.

## How it works

Each command is a complete 13‑byte state frame:

| Feature | Byte(s) |
|---|---|
| Temperature | `byte[1]` (°C) + `byte[10]` (°F) |
| Vertical swing | `byte[1]` low 3 bits |
| Horizontal swing | `byte[2]` |
| Fan speed | `byte[4]` |
| Mode + power | `byte[6]` + `byte[9]` |
| Checksum | `byte[12]` = `sum(byte[0:12]) & 0xFF` |

The integration computes the frame, renders it to raw mark/space timings, and
sends it via `infrared.async_send_command()`.

## Limitations & roadmap

- Without a configured receiver, state is assumed and using the physical remote
  can desync Home Assistant. Configure the optional **receiver** to fix this.
- Fan speeds beyond Auto/Low/Medium/High and additional modes (dry/fan‑only) are
  not yet mapped.

## Development

```bash
pip install -r requirements_test.txt
pytest
```

`tools/decode.py` parses ESPHome Pronto IR dumps into bytes — useful for
capturing and analyzing new remote signals.

## License

[MIT](LICENSE)
