# Emerald Electricity Advisor for Home Assistant

A local-push Home Assistant custom integration for the Emerald Electricity
Advisor. It connects over Bluetooth, including through a compatible ESPHome
Bluetooth proxy, without using the Emerald cloud service.

This project is not affiliated with Emerald. The BLE protocol was documented
by the original
[emerald_electricity_advisor reverse-engineering project](https://github.com/WeekendWarrior1/emerald_electricity_advisor).

## Entities

- Current power
- Recorded energy
- Daily energy
- Battery level

The advisor sends a pulse sample every 30 seconds. Energy totals are retained
across Home Assistant restarts.

## Install with HACS

Until this repository is included in HACS by default:

1. Open HACS, select the menu, then **Custom repositories**.
2. Add `https://github.com/fsjk85/ha-emerald-electricity-advisor` as an
   **Integration** repository.
3. Install **Emerald Electricity Advisor** and restart Home Assistant.
4. Open **Settings > Devices & services**. Use the discovered advisor, or
   select **Add integration > Emerald Electricity Advisor**.

## Manual install

Copy `custom_components/emerald_energy_advisor` into the
`custom_components` directory under your Home Assistant configuration, then
restart Home Assistant.

## Configuration

Setup requires:

- The advisor's Bluetooth MAC address if it is not discovered automatically.
- Its six-digit pairing code. Leading zeroes are supported.
- The electricity meter pulse rate in impulses per kWh, commonly `1000`.

Keep the Emerald mobile app disconnected while Home Assistant establishes the
initial bond.

## ESPHome Bluetooth proxy

The advisor requires secure pairing with a passkey. Add the following to the
proxy configuration, using the advisor's MAC address and numeric passkey. A
code such as `000627` must be entered as `627`.

```yaml
esp32_ble:
  io_capability: keyboard_display
  auth_req_mode: sc_mitm_bond
  max_key_size: 16

ble_client:
  - mac_address: 30:1B:97:00:00:00
    id: emerald_pairing
    auto_connect: false
    on_passkey_request:
      then:
        - ble_client.passkey_reply:
            id: emerald_pairing
            passkey: 123456
```

Keep the proxy's existing `bluetooth_proxy` and `esp32_ble_tracker`
configuration. Re-flash the proxy before setting up or reloading the
integration.

## Local Bluetooth

Initial pairing through a local Linux/BlueZ adapter is also supported. The
integration temporarily registers a BlueZ passkey agent while connecting.

## Troubleshooting

Enable debug logging in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.emerald_energy_advisor: debug
```

After restarting, inspect **Settings > System > Logs**. If another central
(such as the Emerald app) owns the connection, disconnect it and power-cycle
the advisor before retrying.

## License

GPL-3.0. See [LICENSE](LICENSE).

## Releasing

Update `version` in the integration manifest, commit the change, then push a
matching tag such as `v0.1.9`. GitHub Actions creates the HACS release archive
and GitHub release automatically.
