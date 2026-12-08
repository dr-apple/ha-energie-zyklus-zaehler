# Energie Zyklus Zähler

**English** · [Deutsch](README.de.md)

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

![Energie Zyklus Zähler](docs/images/banner.svg)

A small Home Assistant integration for the common "I have a lot of power-metered
smart plugs and want Day/Week/Month/Year consumption counters for each one"
situation — without hand-building four [`utility_meter`](https://www.home-assistant.io/integrations/utility_meter/)
helpers per plug and without a custom options dialog to remember.

## Why

Home Assistant's built-in `utility_meter` helper already does the actual
counting correctly — cycle resets, month lengths, leap years, and handling a
source sensor that occasionally resets to zero. There's no reason to
reimplement that. What's missing is a quick way to say *"for this energy
sensor, give me a Day counter and a Month counter, but skip Week and Year"* —
and to change your mind later without re-adding anything.

This integration is a thin, entity-based manager on top of `utility_meter`:

- Add an energy sensor once via **Settings → Devices & Services → Add
  Integration → "Energie Zyklus Zähler"**.
- You get a device page with four switches — **Tageszähler aktiv**,
  **Wochenzähler aktiv**, **Monatszähler aktiv**, **Jahreszähler aktiv** — all
  on by default.
- Each switch creates (or removes) the matching `utility_meter` entry behind
  the scenes, and its resulting counter sensor is folded onto the same
  device page — so everything for one plug lives in one place.
- Turn a switch off later and its counter disappears; turn it back on and it
  reappears with a fresh cycle, exactly like adding it new.

No options flow, no YAML, no separate settings screen — the switches on the
device page *are* the configuration.

![How it works: energy sensor → switches → utility_meter → Energy dashboard](docs/images/how-it-works.svg)

<img src="docs/images/device-page.svg" alt="Device page with four cycle switches and the resulting counters" width="460">

*Illustration – the week switch is off, so no weekly counter exists for this plug.*

![Device page of a simulated garden pump with cycle switches and counters](docs/images/ha-device-page.png)

*Real screenshot from a Home Assistant installation (German UI, personal data replaced).*

## Installation

### HACS (custom repository)

1. HACS → Integrations → ⋮ → Custom repositories.
2. Add `https://github.com/dr-apple/ha-energie-zyklus-zaehler`, category
   "Integration".
3. Install "Energie Zyklus Zähler", restart Home Assistant.

### Manual

Copy `custom_components/energie_zyklus_zaehler` into your
`config/custom_components/` folder and restart Home Assistant.

## Setup

1. **Settings → Devices & Services → Add Integration → "Energie Zyklus
   Zähler"**.
2. Pick one of two sources:
   - **Echten Energiesensor verwenden** — pick any existing energy sensor
     (filtered to `device_class: energy`), optionally give it a name.
   - **Verbrauch simulieren** — for a device with no real power measurement
     but a known, roughly constant draw (a satellite distributor running
     24/7, an always-on network switch, ...): give it a name and a wattage.
     A `Simulierte Energie` sensor then accumulates kWh over time from that
     constant figure, exactly like a real total_increasing energy sensor —
     the wattage stays live-editable afterward via a `Simulierte Leistung`
     number entity on the same device page, no need to remove and re-add.
     A `Leistung` power sensor (W, `device_class: power`) on the same device
     page shows the current draw (0 W while the gate entity is off), so the
     simulated device can also be picked as a power sensor, e.g. in the
     Energy dashboard.
     **Optional:** pick a gate entity (a switch, `input_boolean`, binary sensor,
     ...) — the load is then only counted while that entity is `on`, e.g. a
     garden pump that draws 700 W only while `switch.garten_wasserpumpe` is on.
     The gate can be changed or cleared later via the entry's **Configure**
     button.
   - **Zyklisch simulieren (Kühlschrank, Gefrierschrank …)** — for a device
     that repeatedly runs and pauses, like a fridge's compressor: give a name,
     the wattage *while running*, the run length and the pause length in
     minutes. The power sensor shows that wattage during each run and 0 W
     during each pause, and the energy counter books exactly the run periods.
     The cycle runs continuously from setup on (it is calculated from the clock,
     so it survives restarts). The run/pause lengths can be changed later via
     **Configure**; the optional gate entity works the same as above.
   - **Aus Messung ableiten** — no need to know the numbers: plug a
     power-metered plug into the device for e.g. 24 h, then pick its power
     sensor and the period. The integration reads the recorded history and
     derives wattage, run and pause length (readings above the threshold,
     default 5 W, count as "running"; the first and last run of the window
     are ignored because they are cut off). You see the result and confirm.
     Afterward it is a normal cycling device, editable via **Configure**.
3. Repeat once per smart plug / energy sensor / simulated device you want
   counters for.
4. On each device page, toggle the four switches to pick which cycles you
   actually want for that source.

## Notes

- Each cycle's counter is a real `utility_meter` sensor (so it works with
  anything else that already expects one: the Energy dashboard, cost
  templates, statistics cards) — this integration only manages *which* of
  them exist for a given source.
- Removing the integration entry for a source removes every `utility_meter`
  entry it created for that source too — nothing is left orphaned.
- A real source sensor must report `state_class: total_increasing` (or
  `total`) and a `device_class: energy` — the same requirement `utility_meter`
  itself has. A simulated source already satisfies this by construction.
- With a gate entity, energy is booked exactly for the periods it was `on`
  (state changes are accounted for at the moment they happen, not just at
  the 60 s tick). `unknown`/`unavailable` count as off.
- Simulation assumes a *constant* load. For a device whose draw actually
  varies, add a real power-metered plug instead — this won't track spikes
  or idle periods.

## Examples

**Daily cost of a plug** (template sensor, price as a fixed value or from an `input_number`):

```yaml
template:
  - sensor:
      - name: Coffee machine cost today
        unit_of_measurement: "€"
        state: >
          {{ (states('sensor.coffee_machine_daily') | float(0) * 0.32) | round(2) }}
```

**Simulated always-on device** – e.g. a network switch drawing a constant 9 W: choose *Verbrauch simulieren*, name `Network switch`, 9 W. You get `Simulierte Energie` (kWh, total_increasing), `Leistung` (W) and the cycle counters – ready for the Energy dashboard as an *individual device*.

**Fridge / freezer** – e.g. 100 W while running, 20 min on, 40 min pause: choose *Zyklisch simulieren*, name `Kitchen fridge freezer`, 100 W, 20 min, 40 min. Its power sensor is then `sensor.kitchen_fridge_freezer_leistung` (the sensor name stays German, like the other entities). These are starting values – tune them against the real consumption history.

**Garden pump with gate** – 700 W, only counted while `switch.garden_pump` is on: choose *Verbrauch simulieren*, 700 W, gate entity `switch.garden_pump`.

## Troubleshooting

| Problem | Fix |
|---|---|
| Sensor not offered in the setup dialog | It needs `device_class: energy` and `state_class: total_increasing` (or `total`). |
| Counter starts at 0 after re-enabling | Intended – turning a cycle switch back on creates a fresh `utility_meter`. |
| Leftover counters | Removing the integration entry removes all `utility_meter` entries it created. |

## License

MIT — see [LICENSE](LICENSE).
