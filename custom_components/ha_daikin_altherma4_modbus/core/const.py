try:
    # Module alias: homeassistant declares CONF_HOST/CONF_PORT as Final, so
    # importing the names directly would forbid the fallback assignments below.
    from homeassistant import const as _ha_const

    CONF_HOST = _ha_const.CONF_HOST
    CONF_PORT = _ha_const.CONF_PORT
except ImportError:  # pragma: no cover - fallback only without Home Assistant
    # Fallback for testing when homeassistant is not available
    CONF_HOST = "host"
    CONF_PORT = "port"


DOMAIN = "ha_daikin_altherma4_modbus"
DEFAULT_PORT = 502

# Configuration constants
CONF_BSH_POWER = "bsh_power"
CONF_BSH_POWER_SENSOR = "bsh_power_sensor"
CONF_BUH_POWER_SENSOR = "buh_power_sensor"
CONF_DELTA_T_OFFSET = "delta_t_offset"
CONF_DEMO_MODE = "demo_mode"
CONF_ELECTRIC_POWER_SENSOR = "electric_power_sensor"
CONF_ELECTRIC_POWER_SENSOR_SCOPE = "electric_power_sensor_scope"
CONF_INPUT_51_SCOPE = "input_51_scope"
CONF_READ_ONLY = "read_only"
CONF_HA = "ha"
CONF_INTEGRATION = "integration"
CONF_MODBUS = "modbus"
CONF_PORT = "port"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SLOW = "slow"
CONF_SLOW_SCAN_INTERVAL = "slow_scan_interval"
CONF_UNIT = "unit"
CONF_UNIT_ID = "unit_id"
CONF_IMPOSED_POWER_LIMIT_MAX = "imposed_power_limit_max"
DEFAULT_UNIT_ID = 1  # Daikin Altherma 4 over a direct TCP link is unit 1
DEFAULT_IMPOSED_POWER_LIMIT_MAX = 20  # kW, documented register maximum
# Absolute ceiling for the configurable imposed-power-limit maximum. The
# documented register range is 0-20 kW, but some heat pumps accept higher
# values (Pow16 can represent far more); the device itself may still clamp
# or reject values above its real limit.
IMPOSED_POWER_LIMIT_CONFIG_MAX = 30  # kW


def resolve_imposed_power_limit_max(value) -> float:
    """Return a safe imposed-power-limit maximum for a stored config value.

    Falls back to the documented default (20 kW) for missing, non-numeric,
    non-finite, or out-of-range values so a stale/hand-edited config entry
    can never break entity setup or widen the limit beyond the ceiling.
    """
    # Only plain numbers/numeric strings count; anything else (None,
    # bool, arbitrary objects whose __float__ would silently coerce)
    # falls back to the default.
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return float(DEFAULT_IMPOSED_POWER_LIMIT_MAX)
    try:
        resolved = float(value)
    except (TypeError, ValueError):
        return float(DEFAULT_IMPOSED_POWER_LIMIT_MAX)
    if not (1 <= resolved <= IMPOSED_POWER_LIMIT_CONFIG_MAX):
        return float(DEFAULT_IMPOSED_POWER_LIMIT_MAX)
    return resolved


# Thermal / electrical performance options (issues #127, #113, FR-04)
SCOPE_COMPRESSOR = "compressor"
SCOPE_TOTAL = "total"
ELECTRIC_POWER_SCOPES = (SCOPE_COMPRESSOR, SCOPE_TOTAL)

DEFAULT_DELTA_T_OFFSET = 0.0
DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE = SCOPE_TOTAL
DEFAULT_INPUT_51_SCOPE = SCOPE_TOTAL
DEFAULT_BUH_STAGE_POWER = 0.0
DEFAULT_BSH_POWER = 0.0

# BUH relays K800-K805 map to discrete_2 ... discrete_7.
BUH_STAGE_POWER_KEYS = tuple(f"buh_stage_power_{index}" for index in range(1, 7))

SLOW_SCAN_INTERVAL = 30
NORMAL_SCAN_INTERVAL = 5

# Valid Modbus address ranges based on device documentation
MIN_MODBUS_ADDRESS = 1
MAX_MODBUS_ADDRESS = 87

# Register constants for Daikin Altherma 4
REGISTER_OPERATION_MODE = "holding_3"  # Operation mode
REGISTER_CURRENT_TEMP = (
    "input_40"  # Leaving water temperature PHE (plate heat exchanger)
)
REGISTER_OFFSET_HEATING = (
    "holding_54"  # Weather-dependent mode Main LWT Heating setpoint offset
)
REGISTER_OFFSET_COOLING = (
    "holding_55"  # Weather-dependent mode Main LWT Cooling setpoint offset
)

# Additional register constants for Daikin Altherma 4
REGISTER_QUIET_MODE = "holding_9"  # Quiet mode operation
REGISTER_COMPRESSOR = "input_31"  # Compressor status

# Room thermostat Main (issue #94): HA only displays/adjusts the room
# setpoint, the Daikin remains the controller. OFF disables space
# heating/cooling via holding_4; coil_2 only gates the main zone.
REGISTER_ROOM_TEMP_MAIN = "input_50"  # Remote controller room temperature (Main)
REGISTER_ROOM_HEATING_SETPOINT_FINE = (
    "holding_76"  # Room Heating setpoint Main (Fine, Temp16)
)
REGISTER_ROOM_COOLING_SETPOINT_FINE = (
    "holding_77"  # Room Cooling setpoint Main (Fine, Temp16)
)
REGISTER_ROOM_HEATING_MIN = "input_84"  # Room Heating setpoint Lower limit
REGISTER_ROOM_HEATING_MAX = "input_85"  # Room Heating setpoint Upper limit
REGISTER_ROOM_COOLING_MIN = "input_86"  # Room Cooling setpoint Lower limit
REGISTER_ROOM_COOLING_MAX = "input_87"  # Room Cooling setpoint Upper limit
REGISTER_SPACE_HEATING_COOLING_SWITCH = "holding_4"  # Space heating/cooling ON/OFF
REGISTER_MAIN_ZONE_SWITCH = "coil_2"  # Main zone ON/OFF
REGISTER_MAIN_ZONE_RUNNING = "discrete_20"  # Main zone running
REGISTER_ROOM_OPERATION_MODE_ACTUAL = (
    "input_38"  # Operation mode (actual: none/heating/cooling)
)

# DHW Control constants
REGISTER_DHW_HVAC_MODE = "coil_1"  # Domestic Hot Water
REGISTER_DHW_SETPOINT = "holding_10"  # DHW Single heat-up setpoint (Manual)
REGISTER_DHW_RUNNING = "discrete_19"  # DHW running status
REGISTER_DHW_TEMP = "input_43"  # DHW temperature

# DHW Booster Control constants
REGISTER_DHW_BOOSTER_HVAC_MODE = "holding_13"  # Domestic Hot Water
REGISTER_DHW_BOOSTER_SETPOINT = "holding_14"  # DHW Single heat-up setpoint (Manual)
REGISTER_DHW_BOOSTER_RUNNING = "discrete_19"  # DHW running status
REGISTER_DHW_BOOSTER_TEMP = "input_43"  # DHW temperature

# Imposed power limit (holding register 58, kW)
REGISTER_IMPOSED_POWER_LIMIT = "holding_58"

# Register constants for thermal heat output calculation
REGISTER_FLOW_RATE = "input_49"  # Flow rate in L/min
REGISTER_LEAVING_WATER_TEMP = "input_40"  # Daikin "Leaving water temp. PHE" (R1T)
REGISTER_LEAVING_WATER_TEMP_BUH = "input_41"  # Leaving water temperature BUH
REGISTER_RETURN_WATER_TEMP = "input_42"  # Return water temperature
REGISTER_HEAT_PUMP_POWER = "input_51"  # Heat pump power consumption

# Volumetric heat factor for water, rho * cp / 60 in W per (L/min * K).
# ~70.0 around 5-8 °C, ~69.1 at 40 °C and ~68.9 at 45-50 °C. Using a single
# 70 is within flow-sensor accuracy in normal operation. Glycol mixtures and
# large temperature excursions lower the true factor, so keep this in mind
# when interpreting thermal output.
WATER_HEAT_FACTOR_W_PER_LPM_K = 70.0

# Operation-state registers used for signed Delta-T and heater detection
REGISTER_DEFROST_ACTIVE = "input_35"  # Defrost/restart
REGISTER_THREE_WAY_VALVE = "input_37"  # 3-way valve: 0 heating, 1 DHW
REGISTER_BSH_RUN = "discrete_8"  # Booster heater (DHW tank element)
REGISTER_BSH_RUN_STATUS = "input_32"  # Booster heater run (fallback)

# Compressor run status. ``input_31`` (Int16, 0/1) is primary,
# ``discrete_11`` (bit) is the fallback. A confirmed 0 means the compressor
# cannot deliver heat, so a missing flow/temperature reading must not hide
# a valid BUH-only thermal output.
REGISTER_COMPRESSOR_RUN_BIT = "discrete_11"

# BUH relays K800-K805 (backup heater stages).
# The K800 -> discrete_2 ... K805 -> discrete_7 assignment is inferred from
# the register order in the Daikin register list. Verify the stage-to-relay
# mapping against the unit's wiring/documentation before relying on it.
REGISTER_BUH_RELAYS = (
    "discrete_2",
    "discrete_3",
    "discrete_4",
    "discrete_5",
    "discrete_6",
    "discrete_7",
)

# Fan mode constants (quiet mode)
FAN_OFF = "OFF"
FAN_AUTO = "Auto"
FAN_MANUAL = "Manual"
FAN_FAN_OFF = "Off"

# HVAC mode constants
HVAC_OFF = 0
HVAC_HEAT = 1
HVAC_COOL = 2

# DHW constants
DHW_OFF = False
DHW_ON = True

# Special Modbus register return values (Daikin HomeHub)
# These values are returned when reading a register as signed or unsigned 16-bit.
# Single source of truth lives in common/const.py; re-exported here for
# backwards compatibility (tests patch either module).
try:
    from ..common.const import (
        SCALED_SPECIAL_REGISTER_VALUES,
        SPECIAL_REGISTER_NOT_AVAILABLE,
        SPECIAL_REGISTER_NOT_SUPPORTED,
        SPECIAL_REGISTER_VALUES,
        SPECIAL_REGISTER_WAITING,
    )
except ImportError:  # pragma: no cover - fallback only without common module
    SPECIAL_REGISTER_NOT_SUPPORTED = (
        32767  # Device does not support the requested register
    )
    SPECIAL_REGISTER_NOT_AVAILABLE = (
        32766  # Register not available in current configuration
    )
    SPECIAL_REGISTER_WAITING = 32765  # Register value not yet loaded

    # Set of all special/unavailable register values
    SPECIAL_REGISTER_VALUES = frozenset(
        {
            SPECIAL_REGISTER_NOT_SUPPORTED,
            SPECIAL_REGISTER_NOT_AVAILABLE,
            SPECIAL_REGISTER_WAITING,
        }
    )
    SCALED_SPECIAL_REGISTER_VALUES = frozenset({327.67, 327.66, 327.65})

# Service names
SERVICE_SET_OPERATION_MODE = "set_operation_mode"
SERVICE_SET_DHW_STATE = "set_dhw_state"
SERVICE_SET_MAIN_ZONE_STATE = "set_main_zone_state"
SERVICE_SET_ADDITIONAL_ZONE_STATE = "set_additional_zone_state"
SERVICE_SET_SMART_GRID_MODE = "set_smart_grid_mode"
SERVICE_SET_QUIET_MODE = "set_quiet_mode"
SERVICE_SET_DHW_BOOSTER_MODE = "set_dhw_booster_mode"
SERVICE_SET_DHW_SINGLE_HEATUP = "set_dhw_single_heatup"
SERVICE_START_DHW_SINGLE_HEATUP = "start_dhw_single_heatup"
SERVICE_SET_POWER_LIMIT = "set_power_limit"
SERVICE_SET_HEATING_OFFSET = "set_heating_offset"
SERVICE_SET_COOLING_OFFSET = "set_cooling_offset"
SERVICE_SET_ROOM_HEATING_SETPOINT = "set_room_heating_setpoint"
SERVICE_SET_ROOM_COOLING_SETPOINT = "set_room_cooling_setpoint"
SERVICE_SET_ADDITIONAL_ZONE_SETPOINT = "set_additional_zone_setpoint"
SERVICE_REFRESH_CONNECTION = "refresh_connection"
