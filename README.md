![CI](https://github.com/joklee/ha_daikin_altherma4_modbus/actions/workflows/ci.yml/badge.svg)
![GitHub release (latest by date)](https://img.shields.io/github/v/release/joklee/ha_daikin_altherma4_modbus)
![GitHub stars](https://img.shields.io/github/stars/joklee/ha_daikin_altherma4_modbus?style=social)
![GitHub issues](https://img.shields.io/github/issues/joklee/ha_daikin_altherma4_modbus)
![License](https://img.shields.io/github/license/joklee/ha_daikin_altherma4_modbus)
   ![Marketplace](https://img.shields.io/badge/Home_Assistant_Marketplace-Integration-blue)
![Python](https://img.shields.io/badge/python-3.13%2B-blue)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-blue)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ffdd00?style=flat&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/joklee)

# Daikin Altherma 4 Modbus Integration for Home Assistant

**Short description:** This integration connects Daikin Altherma 4 heat pumps (EPSX series) to Home Assistant via Modbus TCP. It provides comprehensive monitoring of temperatures, power consumption, and operating states, as well as control of heating zones, domestic hot water, and operation modes.

**⚠️ WARNING: Use at your own risk! This integration modifies heat pump settings. Incorrect configuration may damage your equipment or void your warranty. Always consult the official Daikin documentation before making changes.**

**Note:** Not all registers may provide valid values depending on your heat pump model and configuration. Some registers might return zero, error codes, or unexpected values. Always verify values against your heat pump's display or official documentation.

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Enabling Modbus TCP](#enabling-modbus-tcp)
- [Installation](#installation)
- [Configuration](#configuration)
- [Supported Features & Entities](#supported-features--entities)
- [Services](#services)
- [Use Cases](#use-cases)
- [Automation Examples](#automation-examples)
- [Known Limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Removal](#removal)
- [Supported Devices](#supported-devices)
- [Development & Testing](#development--testing)
- [License](#license)
- [Support Me](#support-me)

---

## Prerequisites

1. **Daikin Altherma 4 heat pump** (EPSX series) with Modbus TCP support
2. **MMI Version 2.2.0 or higher** (check the version on your heat pump's display)
3. **Ethernet network access** to the heat pump (WiFi is not supported)
4. **Network cable (RJ45)** connected between your heat pump and network
5. **Modbus TCP enabled** on your heat pump (see activation instructions below)
6. **Home Assistant 2026.11 or higher** (the integration is installed through the built-in **Marketplace** and uses HA's shared `modbus` component)
7. **Metric unit system (°C)** — the integration writes raw Celsius register values and does not support Fahrenheit. Setup is blocked with a repair issue while Home Assistant is configured for °F.

---

## Enabling Modbus TCP

Before using this integration, you need to enable Modbus TCP communication on your Daikin Altherma 4 heat pump.

### Modbus Protocol

- **Protocol:** Modbus TCP/IP
- **Network:** Ethernet only (WiFi is not supported)
- **Port without encryption:** 502
- **Port with TLS encryption:** 802 (not tested)

> **⚠️ Warning – Unsecured Modbus TCP connection**
>
> An exposed Modbus TCP connection (port 502, and port 802 even with TLS) is not protected by user authentication. Anyone with network access to the heat pump can read all registers and send commands (for example, change setpoints or operating modes). As a possible mitigation, segment your network: put the heat pump in a dedicated IoT VLAN and restrict access to ports 502 and 802 to Home Assistant only via firewall rules. Never expose the Modbus ports to the internet.

> **Note:** If the unit receives commands from both Modbus and Cloud interfaces, it will execute the command that was received most recently.

### Connection Limits

The heat pump supports a total of **3 concurrent connections**. Examples:
- 3× port 502
- 3× port 802
- Combination, e.g. 1× port 502 and 2× port 802

The integration does not open its own Modbus connection: it uses Home Assistant's
shared `modbus` component (`modbus-connection`), so multiple integrations can share
one physical connection per `host:port`. The configured **Unit ID** selects the
addressed unit on that shared connection.

### Step-by-Step Activation

1. **Access the heat pump controller** – Navigate to the main control unit (outdoor unit or hydrobox)
2. **Enter installer mode** – Press and hold the installer button (may require installer password)
3. **Navigate to network settings** – Go to: **Settings** → **Network** → **Modbus**
4. **Enable Modbus TCP/IP** – Set Modbus TCP to **Enabled**
5. **Configure network parameters:**
   - **Port:** Set to `502` (standard Modbus TCP port)
   - **IP Address:** Note the IP address assigned to your heat pump
6. **Save settings** and exit installer mode
7. **Verify network connectivity** – Ensure the heat pump is reachable from your Home Assistant network
8. **Test the connection:** `telnet <heat-pump-ip> 502`

---

## Installation

### Marketplace Installation (Recommended)

The integration is installed through the built-in **Marketplace** in Home Assistant 2026.11+ — there is nothing extra to install.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ha_daikin_altherma4_modbus)

1. Open Home Assistant and navigate to **Settings** → **Marketplace**
2. If the integration is not listed in the catalog, click **Add from link** and enter the repository URL: `https://github.com/joklee/ha_daikin_altherma4_modbus`
3. Select the integration **Daikin Altherma 4 Modbus** and click **Install**
4. The configuration flow opens automatically (a restart is only prompted in the Marketplace repair list if needed)
5. Enter your heat pump's IP address, port (default: 502) and unit ID (default: 1)
6. Complete the configuration with your preferred polling intervals

The integration will appear alongside your other updates via its update entity — future releases are installed through **Settings** → **Updates**.

### Manual Installation

1. Download the latest release from GitHub
2. Copy the `custom_components/ha_daikin_altherma4_modbus` folder to your Home Assistant `config/custom_components` directory
3. Restart Home Assistant
4. Go to **Settings** → **Devices & Services** → **Integrations**
5. Click **+ Add Integration** and search for "Daikin Altherma 4 Modbus"
6. Enter your heat pump's IP address, port (default: 502) and unit ID (default: 1)
7. Complete the configuration with your preferred polling intervals

### Testing Without Hardware

If you want to test the integration without a physical heat pump connected:
- Enable the **Demo Mode** option during configuration
- The integration will use realistic mock data and skip the connection test
- All 50+ input registers generate realistic values
- Perfect for development and demonstration

---

## Configuration

### Required Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| **Host** | IP address of your Daikin heat pump | – |
| **Port** | Modbus TCP port | `502` |
| **Unit ID** | Modbus unit address (slave ID) of the heat pump | `1` |

### Optional Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| **Scan Interval (seconds)** | Polling interval for normal registers | `5` |
| **Slow Scan Interval (seconds)** | Polling interval for slowly changing registers | `30` |
| **Electric Power Sensor** | Entity ID of an external power sensor for CoP calculation | – |
| **Electric Power Sensor Scope** | `total` if the meter includes the backup heater, `compressor` if it measures only the compressor/outdoor unit | `total` |
| **input_51 Scope** | `total` if the Modbus power register already includes the backup heater, otherwise `compressor` | `total` |
| **Delta-T Offset** | Constant bias correction in K for raw `input_40 − input_42` (sensor calibration) | `0.0` |
| **BUH Power Sensor** | Optional measured backup-heater electrical power (W or kW) | – |
| **BUH Stage 1…6 Power** | Nominal kW of backup-heater relays K800…K805, used as an estimate when no sensor is configured (mapping inferred from register order) | `0.0` |
| **BSH Power Sensor** | Optional measured DHW tank booster electrical power (W or kW) | – |
| **BSH Power** | Nominal kW of the DHW tank booster, used when no sensor is configured | `0.0` |
| **Demo Mode** | Use simulated mock data and skip the connection test (for testing without hardware) | `false` |
| **Read-only Mode** | Block all write access while keeping entities visible; can be toggled at runtime | `false` |

### External Power Sensor

The **Electric Power Sensor** parameter allows you to integrate an external power measurement device for more accurate energy monitoring:

**Purpose:**
- Improves the calculated **Coefficient of Performance (CoP)** with real electrical power data
- Enables real-time thermal efficiency calculation
- Integrates with the Home Assistant Energy Dashboard

**Compatible Sensors:**
- **Smart Plugs:** Shelly, TP-Link Kasa, Sonoff POW
- **Energy Meters:** Modbus power sensors, DIN-rail energy meters
- **Any sensor** providing power readings in **Watts (W)**

**How to Configure:**
1. Install your power sensor (smart plug, energy meter, etc.)
2. Add it to Home Assistant (if not already done)
3. Find the entity ID in Developer Tools → States
4. Enter the full entity ID in the integration configuration
5. Make sure the sensor provides power readings in Watts

**Examples:**
```
sensor.shelly_em_power          # Shelly EM (whole house)
sensor.shelly_plug_power        # Shelly Plug (heat pump only)
sensor.modbus_electric_power    # Modbus energy meter
sensor.total_home_power         # Home Assistant Energy
```

### Thermal Output, BUH/BSH and CoP

The integration separates compressor heat from backup-heater (BUH) and
DHW tank-booster (BSH) heat so the system performance stays correct without
double-counting.

**Signed Delta-T and offset**

```text
raw       = input_40 − input_42
heating:  ΔT = raw − offset
cooling:  ΔT = −(raw − offset) = −raw + offset
defrost:  negative ΔT (heating sign kept via input_35)
unknown:  ΔT = max(|raw| − offset, 0)
```

`input_40` is Daikin's "Leaving water temp. PHE" (R1T). It is measured
indoors before the BUH; `input_74` (R10T, PHE outlet in the outdoor unit) is
not used. The **Delta-T Offset** is a constant bias correction for
`input_40 − input_42`, removed before the mode sign is applied, so the same
physical sensor bias is corrected in heating and cooling instead of being
subtracted twice in cooling. Determine it pump-only in maintenance mode at a
typical return temperature of your system (for example ~40 °C); the bias can
differ per unit and may depend on water temperature. The Delta-T sensor shows
the corrected value and exposes `raw_delta_t`, `operation_mode` and
`delta_t_offset`. A defrost cycle produces a negative ΔT, and therefore
negative compressor thermal output and an unknown compressor CoP.

**Thermal output**

```text
P_th_compressor = flow × ΔT_corrected × K_water
P_th_BUH        = P_el_BUH × 1.0        # resistive heater
P_th_total      = P_th_compressor + P_th_BUH
```

`K_water` is `WATER_HEAT_FACTOR_W_PER_LPM_K = 70 W/(L/min·K)`, approximately
ρ·cp/60 for water. It is slightly lower at higher water temperatures, and
glycol mixtures lower it further; the fixed value is within typical flow
sensor accuracy.

Because `input_40` is measured before the BUH, BUH heat is not counted twice
in principle. On some units the `input_40` sensor sits in the BUH housing and
reads slightly high while the BUH runs, so compressor heat can be
overestimated by a few hundred watts whenever the BUH is active. The
water-side BUH difference (`input_41 − input_40`) is exposed only as the
diagnostic attribute `buh_water_side_w`; it is not added to the total. Both
R1T and R2T can read well above the electrical BUH power while the heater
runs, so treat that attribute as diagnostic only.

**Electrical power**

```text
P_el_BUH = BUH power sensor                       # measured, preferred
         | Σ(active relay × configured stage kW)  # estimated
         | unknown

P_el_total = external meter (scope=total)
           | input_51 (scope=total)
           | external meter + P_el_BUH (scope=compressor)
           | input_51 + P_el_BUH (scope=compressor)

P_el_compressor = external meter (scope=compressor)
                | P_el_total − P_el_BUH
```

Set **input_51 Scope** to `total` when register 51 already contains the backup
heater (the default for Altherma 4), so the BUH is not added twice. Auxiliary
consumption (pump, fan, electronics) is part of `input_51` or the external
meter and is not added separately. If the estimated BUH power exceeds the
measured total, compressor power is clamped to 0 and the sensor reports
`inconsistent: true`.

The stage powers default to `0.0`. With that default an active BUH reports
`unknown` instead of guessing. Configure each stage to enable the estimate,
for example `buh_stage_power_1…6 = 1 / 2 / 3 / 1 / 2 / 0` kW. The
K800→`discrete_2` … K805→`discrete_7` assignment is inferred from the
register order; verify the stage-to-relay mapping against your unit's
wiring/documentation. The BSH (DHW tank booster) is handled the same way: a
`bsh_power_sensor` is measured, otherwise `discrete_8`/`input_32` plus the
configured `bsh_power` gives an estimate. `P_th_BSH` and `P_el_BSH` are
exposed separately and never added to the space-heating total or system CoP.

**CoP sensors**

```text
cop            = P_th_compressor / P_el_legacy      # legacy formula
cop_system     = P_th_total      / P_el_total
cop_compressor = P_th_compressor / P_el_compressor
```

`P_el_legacy` is the external sensor when configured, otherwise `input_51`,
exactly as before, and all three formulas keep their meaning outside defrost.
One visible change remains: the previous `abs()` counted heat extracted
during defrost as positive, while the signed value is negative and the legacy
`cop` becomes unknown there. After updating, integrated thermal energy from
the legacy sensor will therefore be lower (about 12 % on a 9 kW unit with
~8 defrosts per day); adjust automations and Energy Dashboard expectations
accordingly. BSH is monitored separately and is not mixed into `cop_system`,
because the water-side measurement does not represent DHW tank heat reliably.

**No kWh sensors**

The integration provides power sensors only. Create energy sensors in Home
Assistant with the Riemann sum integration, for example:

```yaml
sensor:
  - platform: integration
    source: sensor.daikin_altherma4_electrical_power_total
    name: Daikin Electrical Energy Total
    unit_prefix: k
    unit_time: h
    method: left
  - platform: integration
    source: sensor.daikin_altherma4_thermal_heat_output_total
    name: Daikin Thermal Energy Total
    unit_prefix: k
    unit_time: h
    method: left
```

Add those energy sensors to the Home Assistant Energy Dashboard.

### Read-only Mode

Enable **Read-only Mode** to prevent the integration from writing anything to
the heat pump. This is useful while commissioning or when the device is
controlled by another system.

- All entities stay visible, but any change attempt is rejected with a
  translated `read_only_mode` error before any Modbus write is sent.
- Services that write are blocked; `refresh_connection` still works.
- A DHW single heat-up is not started, and a deferred recovery is kept until
  read-only mode is disabled.
- The option can be toggled at runtime via **Configure**; it takes effect
  immediately without a restart or reload.
- Enabling read-only mode is refused with a translated `read_only_busy` error
  while a write operation is still running, including a DHW single heat-up
  that continues in the background. Wait until it finishes, or stop it first
  with `set_dhw_single_heatup` (`single_heatup: false`), which cancels the
  background run and restores the previous device state.
- After disabling read-only mode, a pending DHW recovery is executed
  automatically; a restart also retries it.

### Changing Options

After installation, you can modify settings via:
1. **Settings** → **Devices & Services**
2. Find your Daikin Altherma 4 Modbus integration
3. Click **Configure** to edit options

**Read-only Mode** changes apply immediately. Other options take effect on the
next reload or restart.

### Changing Connection Details

You can change the host address, port, and unit ID via the reconfigure flow:
1. **Settings** → **Devices & Services** → **Daikin Altherma 4 Modbus**
2. Click **Configure**
3. Change host/port/unit ID – the new connection will be tested before applying

---

## Supported Features & Entities

### Overview

| Platform | Count | Description |
|----------|-------|-------------|
| Sensor | ~50+ | Temperatures, power, status values |
| Binary Sensor | 26 | Binary status indicators (diagnostic) |
| Switch | 7 | On/Off control (coils + holding, incl. v4 model restart) |
| Number | 18 | Setpoint settings |
| Select | 8 | Operation mode selection |
| Climate | 4 | Thermostat control (heating, room thermostat, DHW manual/booster) |
| Connection diagnostics (Enhanced device) | 2 binary + 6 sensors | Reachability, link status, timestamps, error counters (all diagnostic) |

#### Register map versions (MMI v2/v3 vs. v4.x)

The integration auto-detects the Modbus register map once per connection by probing the version-discriminating registers (discrete input 26 vs. input 138/139) and shows it as `sw_version` in the device info (`Register v2/v3`, `Register v4`, or `Register unbekannt` while still unknown). Version-specific registers are only polled on a matching map:

| Register | Map | Behaviour on the other map |
|----------|-----|----------------------------|
| Discrete input 26 (Imposed limit acceptance) | v2/v3 only | No data on v4 (entity `unavailable`) |
| Input 138 (Time until model restart), input 139 (Active operation state), holding 81 (Execute model restart) | v4 only | No data on v2/v3 (entities `unavailable`) |

### Sensors (Input Registers)

#### Temperature Sensors
| Sensor | Address | Unit | Device Class | State Class | Description |
|--------|---------|------|-------------|------------|-------------|
| Leaving water temperature PHE | 40 | °C | temperature | measurement | Primary heat exchanger outlet |
| Leaving water temperature BUH | 41 | °C | temperature | measurement | Backup heater outlet |
| Return water temperature | 42 | °C | temperature | measurement | Water return |
| DHW temperature | 43 | °C | temperature | measurement | Domestic hot water |
| Outside air temperature | 44 | °C | temperature | measurement | Outdoor sensor |
| Liquid refrigerant temperature | 45 | °C | temperature | measurement | Refrigerant |
| Remote control room temp (Main) | 50 | °C | temperature | measurement | Thermostat reading |
| Remote control room temp (Add) | 78 | °C | temperature | measurement | Thermostat reading additional zone |
| Mixing leaving water temp | 72 | °C | temperature | measurement | Mixing kit outlet |
| Space heating/cooling target Main in mixing kit | 73 | °C | temperature | measurement | Mixing kit target temperature |
| Leaving water temp prePHE outdoor | 74 | °C | temperature | measurement | – |
| Leaving water temp Tank valve | 75 | °C | temperature | measurement | – |
| DHW Upper temperature | 76 | °C | temperature | measurement | – |
| DHW Lower temperature | 77 | °C | temperature | measurement | – |

#### Power and Flow Sensors
| Sensor | Address | Unit | Device Class | State Class | Description |
|--------|---------|------|-------------|------------|-------------|
| Flow rate | 49 | L/min | volume_flow_rate | measurement | Water flow rate |
| Heat pump power consumption | 51 | kW | power | measurement | Electrical input power |
| Water pressure | 79 | bar | pressure | measurement | – |

#### Operating Status
| Sensor | Address | Description |
|--------|---------|-------------|
| Operation mode | 38 | None/Heating/Cooling |
| 3-way valve | 37 | Heating/DHW |
| Circulation pump running | 30 | On/Off |
| Compressor run | 31 | On/Off |
| Booster heater run | 32 | On/Off |
| Disinfection operation | 33 | On/Off |
| Defrost/Restart | 35 | On/Off |
| Hot start | 36 | On/Off |
| Unit operation mode | 83 | Stop/Tank Heat Up/Heating/Cooling/Actuator |
| Active operation state | 139 | Normal/Maintenance/Restart pending (MMI v4.x only) |

#### Status and Control Values
| Sensor | Address | Unit | Device Class | State Class | Description |
|--------|---------|------|-------------|------------|-------------|
| Bypass valve position | 66 | % | – | measurement | – |
| Storage valve position | 67 | % | – | measurement | – |
| Circulation pump speed | 68 | % | – | measurement | – |
| Mixed pump PWM | 69 | % | – | measurement | – |
| Direct pump PWM | 70 | % | – | measurement | – |
| Mixing valve position | 71 | % | – | measurement | – |
| Time until model restart | 138 | min | – | measurement | MMI v4.x only (diagnostic) |

#### Error Monitoring
| Sensor | Address | State Class | Description |
|--------|---------|-------------|-------------|
| Unit abnormality | 21 | – | 0=No error, 1=Fault, 2=Warning |
| Abnormality code | 22 | – | Raw 16-bit code (e.g. 14152) |
| Abnormality sub code | 23 | – | Numeric sub code (e.g. 19) |
| Abnormality decoded | – | – | Decoded fault code (e.g. `7H-19`, `unknown` when no fault); description as attribute |
| Abnormality counter | 82 | total_increasing | User abnormality counter |

The decoded code combines the two ASCII bytes of register 22 with the
sub code from register 23, matching the fault codes in the Daikin
installer reference guide (e.g. `7H-19`). Meanings for all ~195
documented codes (4PEN820808-1) are built in; codes outside the table
still decode structurally, only the description stays empty and the
main-code family title applies.

#### Setpoint Limits
| Sensor | Address | Unit | Description |
|--------|---------|------|-------------|
| Heating leaving water Min/Max (Main) | 54-55 | °C | – |
| Cooling leaving water Min/Max (Main) | 56-57 | °C | – |
| Heating leaving water Min/Max (Add) | 58-59 | °C | – |
| Cooling leaving water Min/Max (Add) | 60-61 | °C | – |
| Room heating Min/Max | 84-85 | °C | – |
| Room cooling Min/Max | 86-87 | °C | – |

### Binary Sensors (Discrete Inputs)

All binary sensors have the **Diagnostic** category.

| Sensor | Address | Device Class |
|--------|---------|-------------|
| Shut-off valve | 1 | running |
| Backup heater relays 1-6 | 2-7 | running |
| Booster heater | 8 | running |
| Tank boiler | 9 | running |
| Bivalent | 10 | running |
| Compressor running | 11 | running |
| Quiet mode operation active | 12 | – |
| Holiday mode active | 13 | – |
| Antifrost status | 14 | – |
| Water pipe freeze prevention | 15 | – |
| Disinfection operation | 16 | running |
| Defrost | 17 | running |
| Hot start | 18 | running |
| DHW running | 19 | running |
| Main zone running | 20 | running |
| Additional zone running | 21 | running |
| Powerful tank heat up request | 22 | – |
| Manual tank heat up request | 23 | – |
| Emergency active | 24 | problem |
| Circulation pump running | 25 | running |
| Imposed limit acceptance (MMI v2/v3 only) | 26 | – |

### Switches

#### Coil Registers (On/Off)
| Switch | Address | Description |
|--------|---------|-------------|
| Domestic Hot Water On/Off | 1 | Enable/disable DHW |
| Main zone On/Off | 2 | Enable/disable main heating zone |
| Additional zone On/Off | 3 | Enable/disable additional heating zone |

#### Holding Registers (Switchable)
| Switch | Address | Description |
|--------|---------|-------------|
| Space heating/cooling On/Off | 4 | Heating/cooling operation (also used by the heating climate entities) |
| DHW booster mode (Powerful) | 13 | DHW rapid heating |
| DHW Single heat-up (Manual) | 15 | Manual DHW one-time heat-up |
| Execute model restart now | 81 | Triggers a pending model restart (MMI v4.x only) |

### Number Entities

| Number | Address | Unit | Min | Max | Description |
|--------|---------|------|-----|-----|-------------|
| Main Heating setpoint | 1 | °C | 0 | 100 | – |
| Main Cooling setpoint | 2 | °C | 0 | 100 | – |
| Room Heating setpoint Main | 6 | °C | 12 | 30 | – |
| Room Cooling setpoint Main | 7 | °C | 12 | 35 | – |
| DHW reheat setpoint | 10 | °C | 30 | 85 | – |
| DHW boost setpoint (Powerful) | 14 | °C | 30 | 85 | Powerful |
| DHW Single Heat-up Setpoint (Manual) | 16 | °C | 30 | 85 | Manual |
| Main LWT Heating offset | 54 | °C | -10 | +10 | Weather-dependent (temperature delta) |
| Main LWT Cooling offset | 55 | °C | -10 | +10 | Weather-dependent (temperature delta) |
| Imposed power limit | 58 | kW | 0 | 20 | – |
| Add Heating setpoint | 63 | °C | 3 | 85 | – |
| Add Cooling setpoint | 64 | °C | 3 | 85 | – |
| Add LWT Heating offset | 66 | °C | -10 | +10 | Weather-dependent (temperature delta) |
| Add LWT Cooling offset | 67 | °C | -10 | +10 | Weather-dependent (temperature delta) |
| Room Heating setpoint Main (Fine) | 76 | °C | 12 | 30 | Temp16 |
| Room Cooling setpoint Main (Fine) | 77 | °C | 12 | 35 | Temp16 |
| Room Heating setpoint Add (Fine) | 78 | °C | 12 | 30 | Temp16 |
| Room Cooling setpoint Add (Fine) | 79 | °C | 12 | 35 | Temp16 |

The four LWT setpoint offsets (54/55/66/67) are exposed as
`NumberDeviceClass.TEMPERATURE_DELTA` in °C: `2` means a difference of
2 °C, not an absolute temperature of 2 °C. Home Assistant therefore never
applies the absolute temperature conversion to them (which would turn 2 into
35.6 °F); if you explicitly select °F as the entity unit it uses the delta
conversion instead (2 °C ↔ 3.6 °F).

### Select Entities

| Select | Address | Options |
|--------|---------|---------|
| Operation mode | 3 | Auto, Heating, Cooling |
| Quiet mode | 9 | Off, Automatic, Manual |
| Weather-dependent Heating Main | 68 | Fixed, Weather-dependent |
| Weather-dependent Cooling Main | 69 | Fixed, Weather-dependent |
| Thermostat Request Main | 74 | None, Heating, Cooling |
| Thermostat Request Add | 75 | None, Heating, Cooling |
| DHW mode | 80 | Reheat, Schedule and reheat, Scheduled, Off |
| Smart Grid | 56 | Free, Forced off, Recommended on, Forced on |

### Climate Entities

| Climate | Description |
|---------|-------------|
| Heating Thermostat Control | Leaving-water offset control; mode via `holding_3` |
| Room Thermostat Main | Main-zone room setpoint (`input_50`, `holding_76/77`); mode via `holding_3` |
| DHW Single Heat-up Thermostat Control | Manual DHW heat-up (`holding_15/16`) |
| DHW Booster Thermostat Control | Powerful DHW boost (`holding_13/14`) |

Both heating thermostats use `holding_4` (space heating/cooling on/off) for
their On/Off state. `holding_3` selects Auto/Heating/Cooling, and
`discrete_20` reports whether the main zone is actually running. The DHW
thermostats use their own DHW registers instead.

### Calculated Sensors

| Sensor | Unit | Device Class | State Class | Description |
|--------|------|-------------|------------|-------------|
| Thermal Heat Output | W | power | measurement | Compressor heat: `flow × ΔT_corrected × K_water` (`K_water = 70 W/(L/min·K)`; legacy sensor, compressor only, negative during defrost) |
| Thermal Heat Output Total | W | power | measurement | Compressor + BUH heat |
| Thermal Heat Output BUH | W | power | measurement | Backup-heater heat from measured/estimated electrical power |
| Thermal Heat Output BSH | W | power | measurement | DHW tank-booster heat (monitored separately) |
| Electrical Power Total | W | power | measurement | Compressor + BUH electrical power |
| Electrical Power Compressor | W | power | measurement | Compressor/outdoor-unit electrical power |
| Electrical Power BUH | W | power | measurement | Backup-heater electrical power |
| Electrical Power BSH | W | power | measurement | DHW tank-booster electrical power |
| Coefficient of Performance | CoP | – | – | Legacy CoP: compressor thermal / legacy electrical power |
| System Coefficient of Performance | CoP | – | – | `Thermal Heat Output Total / Electrical Power Total` |
| Compressor Coefficient of Performance | CoP | – | – | Compressor thermal / compressor electrical power |
| Delta-T | °C | – | measurement | Signed, offset-corrected leaving/return difference |
| Last Compressor Run | – | timestamp | – | Timestamp of last compressor start |
| Last Defrost | – | timestamp | – | Timestamp of last defrost cycle |
| Last Booster Heater | – | timestamp | – | Timestamp of last auxiliary heater activation |
| Last DHW Running | – | timestamp | – | Timestamp of last DHW heating cycle |

### Connection Diagnostics (Enhanced Device)

These diagnostic entities report the health of the shared Modbus connection.
Note the two levels: **link state** (is the shared TCP connection up?) vs.
**device health** (did the heat pump recently answer polls?):

| Entity | Type | Description |
|--------|------|-------------|
| Device reachable | Binary sensor (`connectivity`) | **Primary health metric:** whether the heat pump recently answered polls |
| Connection active | Binary sensor (`connectivity`) | Shared-link state: whether any coordinator holds a live connection (can be on while the device stopped answering) |
| Connection state | Sensor | `connected` / `disconnected` (link state) |
| Last read / Last write | Sensor (`timestamp`) | Newest successful read/write across coordinators |
| Read errors / Write errors | Sensor (counter) | Total failures with per-category breakdown attributes (`timeout`, `connection`, `invalid_address`, `other`) plus `last_error` and `last_error_at` |
| Consecutive failures | Sensor (counter) | Highest consecutive-failure count across coordinators (0 = healthy; repair issue at 3) |

The deep-dive entities (timestamps, error counters, consecutive failures) and the granular discrete inputs start disabled; enable them per entity if needed for troubleshooting.

### Special Register Values

| Value | Meaning | Applies to |
|-------|---------|------------|
| 32765 | Not available / in error state | Various input registers |
| 32766 | No error / not supported | Abnormality sub code, DHW mode |
| 32767 | Register not supported by device | Any input register (skipped during setup) |

When a register returns 32767 during initial setup, the corresponding sensor entity is not created.

---

## Services

The integration provides the following Home Assistant services.

**Note:** All services require the `config_entry_id` parameter (the config entry ID of your heat pump).

### Basic Control

| Service | Description | Parameter | Values |
|---------|-------------|-----------|--------|
| `set_operation_mode` | Set heat pump operation mode | `operation_mode` | `off`, `heat`, `cool` |
| `set_dhw_state` | Enable/disable DHW | `state` | `true`, `false` |
| `set_main_zone_state` | Enable/disable main heating zone | `state` | `true`, `false` |
| `set_additional_zone_state` | Enable/disable additional heating zone | `state` | `true`, `false` |
| `set_smart_grid_mode` | Set Smart Grid mode | `smart_grid_mode` | `free running`, `forced off`, `recommended on`, `forced on` |

### Advanced Control

| Service | Description | Parameter | Values |
|---------|-------------|-----------|--------|
| `set_quiet_mode` | Set quiet/night mode | `quiet_mode` | `off`, `on (automatic)`, `on (manual)` |
| `set_dhw_booster_mode` | DHW booster (Powerful) | `booster_mode` | `true`, `false` |
| `set_dhw_single_heatup` | DHW one-time heat-up | `single_heatup`, `setpoint` | `true`, `false`; 30-85°C (optional) |
| `start_dhw_single_heatup` | DHW one-time heat-up to target with timeout (background run, fires `..._dhw_single_heatup_finished`) | `target_temperature`, `timeout`, `hysteresis` | 30-85°C; 1 min-6 h (default 2 h); 0-5 °C (default 0.5) |
| `set_power_limit` | Imposed power limit | `power_limit` | 0-20 kW |
| `set_heating_offset` | Weather-dependent heating offset | `offset` | -10 to +10 °C |
| `set_cooling_offset` | Weather-dependent cooling offset | `offset` | -10 to +10 °C |
| `set_room_heating_setpoint` | Room thermostat heating setpoint | `setpoint` | 12-30°C |
| `set_room_cooling_setpoint` | Room thermostat cooling setpoint | `setpoint` | 12-35°C |
| `set_additional_zone_setpoint` | Additional zone setpoint | `setpoint` | 3-85°C |
| `refresh_connection` | Refresh Modbus connection | – | – |

---

## Use Cases

### 1. Optimize Energy Costs
Use Smart Grid mode and automatic power limiting to reduce operating costs. The heat pump can automatically heat during low electricity prices and throttle during expensive peak hours.

### 2. Automate Comfort
Adjust room temperature setpoints based on occupancy, time of day, or weather forecast. Use quiet mode automatically at night or during rest periods.

### 3. Domestic Hot Water Management
Schedule DHW heating for peak times (e.g., morning before showers) and use the booster mode for rapid reheating when needed.

### 4. Monitor Energy Efficiency
Track the CoP (Coefficient of Performance) in real-time to monitor your heat pump's efficiency and detect degradation early.

### 5. Outside Temperature-Based Adjustment
Use weather-dependent offsets to automatically adjust the flow temperature based on outdoor conditions, maximizing comfort while maintaining efficiency.

### 6. Multi-Zone Control
Independently control main and additional heating zones with individual setpoints and operation modes for different building areas.

---

## Automation Examples

### Heat DHW During Low Electricity Prices

```yaml
automation:
  - alias: "Heat water when electricity is cheap"
    trigger:
      - platform: numeric_state
        entity_id: sensor.electricity_price
        below: 0.20
    action:
      - service: ha_daikin_altherma4_modbus.set_dhw_state
        data:
          config_entry_id: "abc123def456"
          state: true
```

### Smart Grid with Dynamic Pricing

```yaml
automation:
  - alias: "Smart Grid control"
    trigger:
      - platform: time_pattern
        minutes: "/30"
    action:
      - choose:
          - conditions:
              - condition: numeric_state
                entity_id: sensor.electricity_price
                below: 0.15
            sequence:
              - service: ha_daikin_altherma4_modbus.set_smart_grid_mode
                data:
                  config_entry_id: "abc123def456"
                  smart_grid_mode: "forced on"
          - conditions:
              - condition: numeric_state
                entity_id: sensor.electricity_price
                above: 0.35
            sequence:
              - service: ha_daikin_altherma4_modbus.set_smart_grid_mode
                data:
                  config_entry_id: "abc123def456"
                  smart_grid_mode: "forced off"
```

### Enable Quiet Mode at Night

```yaml
automation:
  - alias: "Night quiet mode"
    trigger:
      - platform: time
        at: "22:00:00"
    action:
      - service: ha_daikin_altherma4_modbus.set_quiet_mode
        data:
          config_entry_id: "abc123def456"
          quiet_mode: "on (automatic)"
```

### Power Limit During Peak Hours

```yaml
automation:
  - alias: "Peak hour power limit"
    trigger:
      - platform: time_pattern
        hours: "18-20"
    action:
      - service: ha_daikin_altherma4_modbus.set_power_limit
        data:
          config_entry_id: "abc123def456"
          power_limit: 3.5
```

### Morning DHW Booster

```yaml
automation:
  - alias: "Morning DHW boost"
    trigger:
      - platform: time
        at: "06:30:00"
    action:
      - service: ha_daikin_altherma4_modbus.set_dhw_booster_mode
        data:
          config_entry_id: "abc123def456"
          booster_mode: true
```

### DHW Single Heat-Up to Target Temperature

Heat the DHW tank once to a target temperature (see issue #21). The
`start_dhw_single_heatup` service runs the whole sequence in the
background — enable DHW when it is off, setpoint, start, wait for
target or timeout, stop, restore DHW when this run switched it on —
and fires a `ha_daikin_altherma4_modbus_dhw_single_heatup_finished`
event with the outcome (`reached`, `timeout` or `cancelled`):

```yaml
automation:
  - alias: "Heat DHW once to target"
    trigger:
      - platform: time
        at: "05:30:00"
    action:
      - service: ha_daikin_altherma4_modbus.start_dhw_single_heatup
        data:
          config_entry_id: "abc123def456"
          target_temperature: 48
          timeout: "02:00:00"

  - alias: "Notify on DHW heat-up finished"
    trigger:
      - platform: event
        event_type: ha_daikin_altherma4_modbus_dhw_single_heatup_finished
    action:
      - service: notify.notify
        data:
          title: "DHW single heat-up {{ trigger.event.data.outcome }}"
          message: "DHW temperature: {{ trigger.event.data.current_temperature }} °C (target: {{ trigger.event.data.target_temperature }} °C)."
```

Tip: to start or stop the request immediately without target or timeout
handling, use the `set_dhw_single_heatup` service with `single_heatup: true`
or `false`. Setting `single_heatup: false` also cancels a running background
heat-up and restores the pre-run state before the service returns. This is the
documented way to stop a heat-up before enabling read-only mode.

### Room Temperature Based on Occupancy

```yaml
automation:
  - alias: "Comfort temperature when home"
    trigger:
      - platform: state
        entity_id: input_boolean.home_occupied
        to: "on"
    action:
      - service: ha_daikin_altherma4_modbus.set_room_heating_setpoint
        data:
          config_entry_id: "abc123def456"
          setpoint: 21

  - alias: "Energy-saving mode when away"
    trigger:
      - platform: state
        entity_id: input_boolean.home_occupied
        to: "off"
    action:
      - service: ha_daikin_altherma4_modbus.set_room_heating_setpoint
        data:
          config_entry_id: "abc123def456"
          setpoint: 17
```

### CoP Monitoring with Notification

```yaml
automation:
  - alias: "Low efficiency notification"
    trigger:
      - platform: numeric_state
        entity_id: sensor.daikin_altherma4_cop
        below: 2.5
        for:
          minutes: 30
    action:
      - service: notify.notify
        data:
          title: "Heat pump efficiency warning"
          message: "CoP has been below 2.5 for 30 minutes (current: {{ states('sensor.daikin_altherma4_cop') }})"
```

### Daily Connection Refresh

```yaml
automation:
  - alias: "Daily connection refresh"
    trigger:
      - platform: time
        at: "03:00:00"
    action:
      - service: ha_daikin_altherma4_modbus.refresh_connection
        data:
          config_entry_id: "abc123def456"
```

---

## Known Limitations

1. **Ethernet only:** WiFi is not supported by the heat pump for Modbus TCP. A wired network connection is required.

2. **Max. 3 connections:** The Daikin Altherma 4 supports a maximum of 3 simultaneous Modbus connections. Other systems (e.g., Daikin Online Controller, other integrations) share this limit.

3. **Model-dependent:** Not all registers are supported by every heat pump model. Registers returning 32767 during setup are automatically skipped.

4. **No real-time control:** Modbus TCP is polling-based (defaults: 5 s normal, 30 s slow registers). This integration is not suitable for immediate reactions.

5. **Change-based algorithm:** The Modbus algorithm is change-based. The heat pump is only updated if a change is detected. To prevent changes from being lost due to communication outages, it is recommended to periodically refresh state from the client side.

6. **TLS not tested:** TLS encryption (port 802) has not been tested and is not officially supported.

7. **CoP calculation:** The automatic CoP calculation is based on internal measurements. For higher accuracy, using an external power sensor is recommended.

8. **No firmware updates:** The integration cannot provide or manage firmware updates for the heat pump.

9. **No auto-discovery:** The heat pump advertises no discovery protocol, so the integration cannot be discovered automatically — configure it manually with the heat pump's IP address, port and unit ID.

10. **Static device set:** All entities are determined by the fixed register map at setup time. Registers your model does not support (returning 32767) are skipped once during setup; no devices appear or disappear afterwards.

---

## Troubleshooting

### Common Issues

| Problem | Cause | Solution |
|---------|-------|----------|
| Connection failed | Wrong IP/port | Verify IP address and port |
| No data | Modbus TCP not enabled | Check Modbus settings on heat pump |
| Entities unavailable | Register not supported | Check heat pump model compatibility |
| Update errors | Scan interval too short | Increase the scan intervals (defaults: 5 s / 30 s) |
| Performance issues | Polling too frequently | Increase scan intervals |

### Connection and Network Issues

- **Device offline:** The integration automatically attempts to reestablish the connection
- **Network interruption:** Automatic reconnection with exponential backoff (max. 30 seconds)
- **Timeout errors:** Retry logic with 2-3 attempts before reporting failure
- **Connection test:** `telnet <heat-pump-ip> 502`

### Enable Debug Logging

Add the following lines to your `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.ha_daikin_altherma4_modbus: debug
```

### Repair Issues

The integration uses the Home Assistant Repair system:
- **Connection lost:** Single failed polls are transient (counted, not reported). Only after 3 consecutive failed polls is a repair issue created; you can fix the connection directly from the HA UI. The issue clears automatically on recovery.
- **Device abnormality:** When the heat pump reports errors or warnings (register 21), an informational repair issue is created.

### Advanced Troubleshooting

1. **Validate Modbus registers:** Use demo mode (host: localhost) to test integration logic
2. **Check network:** Test connectivity with `telnet <ip> 502`
3. **Register coverage:** Check your device documentation for supported register ranges
4. **Monitor performance:** Watch Home Assistant logs for connection patterns
5. **Export data:** Use the diagnostics function (Integration → Download diagnostic data) — the download includes a raw snapshot of all register spaces plus connection diagnostics

---

## Removal

### Remove Integration Entry

1. Go to **Settings** → **Devices & Services** → **Integrations**
2. Find your **Daikin Altherma 4 Modbus** integration entry
3. Click the three dots menu (⋮) and select **Delete**
4. Confirm the deletion

### Cleanup (Optional)

**For Marketplace installation:**
1. Go to **Settings** → **Marketplace**
2. Find **Daikin Altherma 4 Modbus**
3. Click the three dots menu (⋮) and select **Uninstall**
4. Restart Home Assistant (a repair prompts you if needed)

**For manual installation:**
1. Remove the `custom_components/ha_daikin_altherma4_modbus` folder from your Home Assistant configuration directory
2. Restart Home Assistant

### Heat Pump Settings

Removing this integration does not modify any settings on your Daikin Altherma 4 heat pump. The heat pump will continue operating with its current configuration using its internal controls or other connected interfaces.

---

## Supported Devices

### Compatible Models

- EPBX07A, EPBX10A, EPBX14A
- EPSX07P30A, EPSX07P50A
- EPSX(B)10P30A, EPSX(B)10P50A
- EPSX10P50AF
- EPSX(B)14P30A, EPSX(B)14P50A
- EPSXB07P30A, EPSXB07P50A
- EPVX07S(U)18A, EPVX07S(U)23A
- EPVX10S(U)18A, EPVX10S(U)23A
- EPVX14S(U)18A, EPVX14S(U)23A
- EPVZ07S18A, EPVZ07S23A
- EPVZ10S18A, EPVZ10S23A
- EPVZ14S18A, EPVZ14S23A

### Technical Requirements

- Modbus TCP communication protocol
- MMI Version 2.2.0 or higher
- MMI Version 4.1.0 reports an incorrect return water temperature (`input_42`), which also affects Delta-T, thermal power and CoP. Update the MMI firmware to 4.2.0.
- Ethernet connection (WiFi is not supported)
- Port 502 (unencrypted) or Port 802 (TLS)

---

## Development & Testing

### Test Suite

- **Automated tests** covering core functionality
- **Mock client** for development without hardware
- **Coverage reports** for quality assurance
- **Integration tests** for full workflow validation
- **Performance benchmarks** for optimization

### Development Setup

The test suite requires **Home Assistant 2026.11+**. `make install-test-env`
installs the dependencies, overrides the HA version pinned by
`pytest-homeassistant-custom-component`, and applies the temporary harness
patch for HA 2026.11. Pytest refuses to start on an older HA version with
setup instructions instead of reporting misleading API errors.

```bash
# Install the HA 2026.11 test environment (required)
make install-test-env

# Run tests
make test-unit

# Or directly with pytest
python -m pytest tests/ --cov=custom_components/ha_daikin_altherma4_modbus

# Full CI pipeline
make ci-local

# Code quality
make lint
make format-check

# Performance benchmarks
make benchmark
```

### Dev Features

- **Demo mode:** Built-in mock client for testing (enable the Demo Mode option)
- **Debug logging:** Comprehensive logging for troubleshooting
- **Modular architecture:** Clean separation of concerns
- **Type hints:** Full type annotation support
- **Multilingual:** English, German and Dutch translations

### Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the binding layer boundaries,
including the single integration-wide Modbus I/O rule enforced by AST
architecture tests.

---

## License

This project is licensed under the GPL-3.0-or-later License. See the [LICENSE](LICENSE.TXT) file for details.

---

## Contributing

Contributions are welcome! Please feel free to submit pull requests or open issues for bugs and feature requests.

## Credits

- Based on Daikin Altherma HT Modbus documentation
- Built with the Home Assistant Custom Integration Framework
- Uses Home Assistant's shared Modbus component (`modbus-connection`) for Modbus TCP communication
- Multilingual support with comprehensive translations

---

## Support Me

If you find this integration useful, you can support my work:

<a href="https://buymeacoffee.com/joklee"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" width="170"></a>