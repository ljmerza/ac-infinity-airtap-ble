# AC Infinity AirTap (BLE)

<p align="center">
<img src="https://img.shields.io/github/stars/ljmerza/ac-infinity-airtap-ble?style=for-the-badge&label=Stars&color=orange" alt="Stars">
<a href="https://github.com/ljmerza/ac-infinity-airtap-ble/releases/latest"><img src="https://img.shields.io/github/v/release/ljmerza/ac-infinity-airtap-ble?style=for-the-badge&color=purple" alt="Version"></a>
<a href="https://github.com/ljmerza/ac-infinity-airtap-ble/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ljmerza/ac-infinity-airtap-ble/ci.yml?style=for-the-badge&label=CI" alt="CI"></a>
<a href="https://github.com/ljmerza/ac-infinity-airtap-ble/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ljmerza/ac-infinity-airtap-ble?style=for-the-badge&label=License&color=green" alt="License"></a>
</p>

<p align="center">
<a href="https://www.buymeacoffee.com/JMISm06AD"><img src="https://img.shields.io/badge/Buy%20Me%20A%20Coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black" alt="Buy Me A Coffee"></a>
</p>

A Home Assistant custom integration for **local Bluetooth LE control** of
[AC Infinity AIRTAP](https://acinfinity.com/register-booster-fans/) register /
booster-fan vents (e.g. the AIRTAP T4) — no vendor cloud or phone app required.

This is a trimmed, BLE-only build focused on the AirTap: **fan control +
temperature**, nothing else.

## Features

- **Fan**: on / off, 10-step speed control and an **Auto** preset (`fan.*`).
- **Temperature** and **Current Speed** sensors (`sensor.*`).
- **Auto mode**: high and low temperature triggers, each with an enable switch, plus
  the Auto Transition step. The vent runs these itself, so Auto keeps working when
  Home Assistant or Bluetooth is down.
- **Off Speed**, **Temperature Calibration** and **Temperature Unit** settings.
- **Display** switch and **Display Brightness** select.
- **Refresh Settings** button.

The AirTap T4 reports no humidity, so no humidity entity is created.

### How Auto mode runs

| Auto trigger state | Speed the vent reported |
|---|---|
| Triggered | On speed (the fan's speed setting) |
| Not triggered | Off Speed |

Changing a trigger keeps the vent's current mode. Choosing the Auto preset is what
starts Auto. Pick a speed or turn the fan off to leave it.

Plain off mode reported speed 0 with an Off Speed of 10, so Off Speed only seems to
apply in Auto. A vent with a high Off Speed can run fast in Auto when it isn't triggered.

### Wi-Fi AirTaps (Airtap AI)

Wi-Fi AirTaps like the AC-RBF4-B run through the AC Infinity cloud. Each one only gets the
entities its cloud record reports.

- **Fan** for power and the 1–10 fan level. Its `mode` attribute shows the vent's mode.
- **Mode** select (Fan, Cool, Heat, Temp AI, Advanced) and **Vent Behavior** select (Auto
  closes the louvers while the fan is idle, Open keeps them open).
- **Cool Trigger**, **Heat Trigger** and **Temp AI Threshold** numbers.
- **Vent Louvers** cover and a **Vent** open/closed sensor.
- **Temperature**, **Current Speed** and **AI Status** sensors.
- **Display**, **Touch Sound** and **Child Lock** switches, **Display Brightness** and
  **Temperature Unit** selects, and **Temperature Calibration** (off until you enable it).

There are no actions of its own. Everything goes through the usual fan, number, select,
switch and cover actions.

## Requirements

- A **connectable** Bluetooth path in range of the vent — typically an
  [ESPHome `bluetooth_proxy`](https://esphome.io/components/bluetooth_proxy.html)
  node, or a local adapter on the HA host.
- **Active scanning** is recommended on that proxy
  (`esp32_ble_tracker: scan_parameters: active: true`). The AirTap does not
  reliably broadcast its manufacturer data, so passive-only scanners may never
  surface it for auto-discovery.

## Install

**HACS (custom repository):**

1. HACS → ⋯ → *Custom repositories* → add
   `https://github.com/ljmerza/ac-infinity-airtap-ble` as an **Integration**.
2. Install **AC Infinity AirTap (BLE)**, then restart Home Assistant.

**Manual:** copy `custom_components/ac_infinity_airtap_ble/` into your HA `config/custom_components/`.

## Setup

Settings → **Devices & Services** → **Add Integration** → *AC Infinity AirTap (BLE)*.

- If the vent is advertising AC Infinity manufacturer data (company id `0x0902`),
  it is offered for auto-discovery / appears in the device list.
- If it isn't (common on the AirTap), the flow falls back to a **manual entry**
  where you paste the vent's **BLE MAC address**. The integration then connects
  to it directly through your proxy.

### What setup asks for

| Field | When | What to enter |
|---|---|---|
| Vent | Vents heard over Bluetooth | The AirTap to add, with its Bluetooth address |
| MAC address | Nothing heard over Bluetooth | The vent's Bluetooth MAC address, like `A4:C1:38:41:4C:80` |
| Email and Password | Wi-Fi AirTaps | The login you use in the AC Infinity app. Only the first 25 characters of the password count, same as the app |
| Vent (account) | Several Wi-Fi AirTaps on the account | The one to add |

A second Wi-Fi AirTap reuses the login of the first, so it only asks if that login doesn't
find the vent.

There are no options after setup. The vent's settings are entities on its device.

If AC Infinity stops accepting the saved login, Home Assistant asks you to sign in again.
Once the vent is running that takes three refused polls in a row, about a minute, so a short
cloud hiccup doesn't.
To move a Wi-Fi AirTap to another AC Infinity account, or after removing it and adding it
back in the app, open it under **Settings** > **Devices & services** and pick
**Reconfigure**. Bluetooth AirTaps have nothing to reconfigure, since their address is what
identifies them.

## How it talks to the vent

Control uses the AC Infinity GATT protocol (service `70D51000-…`, write `…1001`,
notify `…1002`). Commands are `cmd 3` writes: key `0x10` = mode (`01` off / `02` on /
`03` auto), key `0x12` = fan speed (`0`–`10`), key `0x11` = off speed, key `0x13` = Auto
triggers, key `0x20` = unit, key `0x22` = Auto transition, key `0x24` = calibration.

The integration only connects to carry a command or a Refresh Settings press. It does
not poll, because the vent can stop advertising until it is power cycled after a failed
connection. While connected for a command, it also reads the vent's mode, speed and
settings (`cmd 1`), so those stay correct without extra connections. A setting changed
on the vent itself or in the app shows up after the next command or refresh. Between
those, temperature comes from the advertisement's manufacturer data, so it can trail
the real value slightly.

### Wi-Fi AirTaps

These poll the AC Infinity cloud every 30 seconds. The cloud takes about 20 seconds to
show a change, so a change you make shows in Home Assistant right away and the vent's own
values take over again on a later poll.

## Supported devices

| Vent | Type | How | Tested |
|---|---|---|---|
| AIRTAP T4 and other Bluetooth AirTaps | 6 | Bluetooth | Yes |
| AIRTAP Wi-Fi models (Airtap AI), like the AC-RBF4-B | 48 | AC Infinity cloud | Yes |
| AC Infinity Controller 67, 69 and 69 Pro | 1, 7, 11 | Bluetooth | No |

The controllers come from the original integration this is based on. The code still sets
them up, with humidity and VPD sensors where they report them, but nothing here is tested
on them.

## Use cases

- Push more air into a room that runs warm or cold when the house HVAC is running.
- Let the vent's own Auto mode run on its high and low triggers, which keeps working when
  Home Assistant or Bluetooth is down.
- Close a Wi-Fi AirTap's louvers in rooms nobody is using.
- Turn the vent's display off at night.

## Examples

Run the vent harder while the room is warm, and hand it back to Auto mode once it cools:

```yaml
automation:
  - alias: "Office vent boost"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.office_vent_temperature
        above: 26
        id: warm
      - trigger: numeric_state
        entity_id: sensor.office_vent_temperature
        below: 24
        id: cool
    actions:
      - choose:
          - conditions:
              - condition: trigger
                id: warm
            sequence:
              - action: fan.set_percentage
                target:
                  entity_id: fan.office_vent
                data:
                  percentage: 80
          - conditions:
              - condition: trigger
                id: cool
            sequence:
              - action: fan.set_preset_mode
                target:
                  entity_id: fan.office_vent
                data:
                  preset_mode: Auto
```

Close a Wi-Fi AirTap's louvers at night:

```yaml
automation:
  - alias: "Close the guest room vent at night"
    triggers:
      - trigger: time
        at: "22:00:00"
    actions:
      - action: cover.close_cover
        target:
          entity_id: cover.guest_room_vent_vent_louvers
```

## Known limitations

- Bluetooth AirTaps aren't polled. A setting changed on the vent or in the app shows up
  after the next command or a **Refresh Settings** press, and temperature can trail the real
  value a little.
- A failed connection can leave a vent not advertising until it's power cycled. The
  integration only connects to send a command for that reason.
- While the AC Infinity app is open it can hold the vent's Bluetooth connection, and the
  vent stops advertising. Its sensors go unavailable until the app lets go.
- When no Bluetooth adapter or proxy that can connect has heard a Bluetooth AirTap for a few
  minutes, all its entities go unavailable, controls included. Home Assistant only connects
  through an adapter or proxy that heard the vent recently, so a command couldn't reach it
  anyway. They come back with the next advertisement.
- The AirTap T4 has no humidity sensor.
- Wi-Fi AirTaps need the AC Infinity cloud and an internet connection. They don't take
  commands over Bluetooth.
- The app has no command to close a Wi-Fi AirTap's louvers. Closing the cover sets Vent
  Behavior to Auto and turns the fan off, which keeps them shut. Opening sets Open.

## Troubleshooting

Enable debug logging:

```yaml
logger:
  default: info
  logs:
    ac_infinity_ble: debug
    custom_components.ac_infinity_airtap_ble: debug
```

### Setup can't find the vent

- Use a proxy with active scanning near the vent (see Requirements), or enter its MAC
  address by hand.
- A Wi-Fi AirTap doesn't need Bluetooth. Pick **Sign in to AC Infinity** instead.

### The vent's entities are unavailable

No Bluetooth adapter or proxy that can connect has heard the vent recently, so a command
can't reach it either. Check the proxy is in
range and has a free connection slot, close the AC Infinity app, and power cycle the vent if
it still doesn't come back. The log says when the vent drops off and when it's back.

### "Couldn't reach the vent" or a failed command

Same causes as above. The log has the step that failed, and when the vent is missing the
services we use, its GATT table.

### A Wi-Fi AirTap is missing from your AC Infinity account

Home Assistant raises a repair when the account no longer lists the vent. Check it's still
in the app. If you removed it and added it back, or moved it to another account, use
**Reconfigure** on the vent.

### Diagnostics

Download them from the vent's entry under **Settings** > **Devices & services**. They have
the vent's state, its last advertisements and which adapters can hear it. The AC Infinity
login and the vent's Matter pairing code are left out.

## Removal

1. Go to **Settings** > **Devices & services**, open **AC Infinity AirTap (BLE)**, and
   delete each vent's entry.
2. Remove the integration in HACS (or delete
   `custom_components/ac_infinity_airtap_ble/`), then restart Home Assistant.

Nothing on the vent changes. Auto mode triggers stay stored on the vent and keep running,
and a Wi-Fi AirTap stays on your AC Infinity account.

## Development

CI runs the tests on Python 3.14 against the oldest Home Assistant `hacs.json` allows
(`requirements_test_min.txt`) and the newest one the tests support (`requirements_test.txt`),
along with Ruff, mypy, hassfest and the HACS check. To run the newest one locally

```bash
uv venv -p 3.14 .venv && uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/pytest --cov && .venv/bin/mypy
```

To release, bump `version` in `custom_components/ac_infinity_airtap_ble/manifest.json` and add
a `## X.Y.Z` section to `CHANGELOG.md`. Once that's merged, tag the merge commit `vX.Y.Z` and
push the tag. The release workflow checks the tag matches the manifest, runs the tests, then
publishes the release with that changelog section as its notes. Beta tags like
`v3.1.0-beta.1` don't trigger it, so those are still made by hand with
`gh release create --prerelease`.

## Credits

This builds directly on the work of others:

- [**mtsphere/ac-infinity-airtap-hacs**](https://github.com/mtsphere/ac-infinity-airtap-hacs)
  — the AirTap-focused fork this project is based on.
- [**hunterjm/ac-infinity-hacs**](https://github.com/hunterjm/ac-infinity-hacs)
  and the [**ac-infinity-ble**](https://github.com/hunterjm/ac-infinity-ble)
  library by Jason Hunter — the original integration and BLE codec.

Licensed under the MIT License (see [`LICENSE`](LICENSE)); original copyright
retained.
