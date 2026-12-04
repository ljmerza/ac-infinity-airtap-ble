# Changelog

## 3.1.0

- Needs Home Assistant 2026.9 or newer. The ac-infinity-ble library is now 1.0.0, which
  needs the Bluetooth libraries Home Assistant ships from 2026.9 on.
- An AC Infinity device the library doesn't recognize isn't offered for setup anymore.

## 3.0.0

- When AC Infinity refuses a Wi-Fi AirTap's saved login, Home Assistant now asks you to
  sign in again instead of retrying forever. Once the vent is running it waits for three
  refused polls in a row first, so a short cloud hiccup doesn't. **Reconfigure** moves a
  Wi-Fi AirTap to another AC Infinity account, or picks it up again after it was removed
  and added back in the app.
- A repair shows when a Wi-Fi AirTap is no longer on its AC Infinity account.
- The log says when a Bluetooth AirTap drops off and when it's back. Its controls now go
  unavailable with its sensors when no adapter or proxy that can connect has heard it for a
  few minutes. Before they stayed available, but a command couldn't reach the vent then
  anyway. An automation that sets one of them skips it while it's unavailable.
- Settings (Off Speed, the Auto temperatures and transition, Temperature Calibration, Temp
  AI Threshold, Display Brightness, Temperature Unit, Vent Behavior) are in the device
  page's configuration section, Refresh Settings is under diagnostics, and Temperature
  Calibration starts disabled on newly added vents. Entity IDs and names don't change.
  **Breaking:** Home Assistant leaves these out of actions aimed at an area, floor or
  device, so an automation that sets one that way needs its entity ID listed instead. The switches (Display, Auto High and Low Trigger, Touch Sound, Child
  Lock), Mode and the Cool and Heat triggers stay where they were.
- The VPD sensor of older AC Infinity controllers is called VPD and uses the pressure
  device class. It was named Atmospheric pressure before. Its entity ID doesn't change.
- Changes sent to a Wi-Fi AirTap at the same time, like Mode and Cool Trigger from one
  automation, now go one after the other. Each one sends the vent's whole record back, so
  before, one could carry the other's old value.
- Entity names, icons and errors come from translations, and setup fields have
  descriptions.
- Removing or reloading a vent's entry now unloads it properly and drops any open
  Bluetooth connection.
- The integration declares the Platinum tier of Home Assistant's integration quality
  scale, with tests and strict typing to back it.

## 2.3.2

- Fix setup failing with "Config flow could not be loaded: Handler ConfigFlow doesn't
  support step no_devices" when no AirTap is found over Bluetooth. The choice between
  signing in to AC Infinity and entering a MAC address added in 2.3.1 was missing the
  step Home Assistant needs to show it.

## 2.3.1

- Wi-Fi AirTaps can be added without Home Assistant hearing them over Bluetooth. Setup
  only offered the AC Infinity sign in after discovering the vent, so with nothing
  discovered it went straight to the MAC address box. It now offers a choice between
  signing in to AC Infinity, which lists the Wi-Fi AirTaps on the account, and entering a
  Bluetooth MAC address.

## 2.3.0

- Add Wi-Fi AirTaps (Airtap AI, device type 48, like the AC-RBF4-B). They don't take
  commands over Bluetooth, the AC Infinity app only uses Bluetooth to put them on Wi-Fi,
  so setup asks for your AC Infinity login and controls them through the AC Infinity
  cloud. A second one reuses the login.
- Wi-Fi AirTaps get power and speed, Mode (Fan, Cool, Heat, Temp AI, Advanced), Vent
  Behavior, Cool and Heat triggers, the Temp AI threshold, temperature calibration,
  display on/off and brightness, temperature unit, touch sound and child lock, with
  temperature, current speed, AI status and vent open sensors. Writes go through the
  cloud the same way the app sends them, and a change shows right away even though the
  cloud takes about 20 seconds to catch up.
- Add a Vent Louvers cover for Wi-Fi AirTaps. The app has no close command, so closing
  sets Vent Behavior to Auto and turns the vent's fan off, which keeps the louvers shut
  whatever the house HVAC is doing. Opening sets it to Open.
- Setup logs why it can't reach a vent: which step failed, the vent's GATT services when
  it's missing the ones we use, and when no adapter or proxy can reach a MAC typed in.
  Setup steps and errors get their own text.
- Add a diagnostics download, and the debug logging button now covers the
  `ac_infinity_ble` library too. Diagnostics leave out the login and the vent's Matter
  pairing code.
- Bluetooth AirTaps work the same as before.

## 2.2.0

- Add Auto mode: an Auto preset on the fan, high and low temperature triggers with
  enable switches, and an Auto Transition setting. The vent runs Auto itself.
- Add Off Speed, Temperature Calibration and Temperature Unit settings.
- Add a Current Speed sensor and a Refresh Settings button.
- Read the vent's mode, speed and settings while already connected for a command, so
  the display controls and new settings show real values instead of unknown. Settings
  changed on the vent or in the app appear after the next command or refresh.
- Use the advertised speed for the fan. A proxy can replay an old copy of the
  advertisement for minutes, so repeats and a proxy's first copy aren't trusted, which
  also keeps old temperatures out.
- Restore display and settings values after a Home Assistant restart.

## 2.1.0

- Stop polling the vent. It was connecting about 70 times an hour, and a vent can
  stop advertising for good after a failed connection, until it is power cycled.
  Temperature now comes from the advertisement, and the integration only connects
  to send a command.
- The advertised temperature can trail the value read over a connection (up to
  about 1.5 degrees C seen). Changes made on the vent itself or in the app no
  longer show up in Home Assistant.
- Fix a running vent flipping to off. An advertisement with a fan byte of 0 was
  overwriting the commanded speed, so this release ignores that byte. This entry
  first said the byte is always 0, which was wrong: it appears to report the real
  speed while the vent runs.
- Restore the fan's on/off state and speed after a Home Assistant restart.
- The display switch and brightness show as unknown until you set them, because
  nothing reads them from the vent anymore.
- Fix commands being dropped with a "device unreachable?" error when a second one
  arrived while the first was still connecting. Commands now take turns on one
  connection, and while waiting, a newer command replaces an older one of the same
  kind.

## 2.0.2

- Pass `sw_version` to the device registry as a string. The upstream
  `ac_infinity_ble.DeviceInfo.version` field is an `int`, and handing that
  straight to `DeviceInfo` made Home Assistant log a deprecation warning on
  every startup, once per platform. Non-string values stop being accepted in
  Home Assistant 2026.12.0.

## 2.0.1

Upgrading from 1.x no longer requires deleting and re-adding the integration.

2.0.0 renamed the domain but left users to migrate by hand, because Home
Assistant cannot move a config entry between domains. Entries created by 1.x do
survive in `.storage/core.config_entries` under the old `ac_infinity` domain,
so the config flow now adopts them: the orphaned entry is removed and recreated
under the current domain with the same data, title and unique ID.

The old entry is removed *before* the new one is created, which releases its
entity registry rows, so entity IDs are preserved rather than gaining `_2`
suffixes. Adoption happens on Bluetooth discovery and on manual MAC entry, so
vents that do not advertise reliably are covered too.

Only entries carrying a BLE address are adopted, so a co-installed
[dalinicus/homeassistant-acinfinity](https://github.com/dalinicus/homeassistant-acinfinity)
(cloud, same old domain) is never touched.

## 2.0.0

**Breaking:** the integration domain changed from `ac_infinity` to
`ac_infinity_airtap_ble`, and `custom_components/ac_infinity/` moved to
`custom_components/ac_infinity_airtap_ble/`.

The old domain collided with [dalinicus/homeassistant-acinfinity](https://github.com/dalinicus/homeassistant-acinfinity),
which is already in the HACS default catalogue and installs to the same path.
Both integrations could not be installed side by side, and HACS cannot list two
repositories that claim one domain.

Home Assistant cannot move a config entry between domains, so upgrading from 1.x
requires deleting the existing entry, updating, restarting, and adding the
integration again. Remove any stale `config/custom_components/ac_infinity/`
directory if you installed manually.

- Add brand assets (`brand/icon.png`, `brand/icon@2x.png`).

## 1.3.0

- Rename the project to the correct spelling (**AirTap**); the repository moved to
  `ljmerza/ac-infinity-airtap-ble` (the old `ac-infinity-airtrap-ble` URL redirects).
- Add HACS + hassfest validation and Ruff lint GitHub Actions workflows.
- Declare `integration_type: device` in the manifest.

## 1.2.0

- Initial release: local Bluetooth LE control of AC Infinity AirTap booster-fan
  vents — fan on/off and 10-step speed control, plus a temperature sensor.
