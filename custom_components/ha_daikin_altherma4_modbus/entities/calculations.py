"""Calculated sensor values (thermal/electrical power, CoP, Delta-T).

This module holds the calculation engine for the calculated sensors. It is
kept separate from ``sensor.py`` (entity classes) so the entity layer only
consumes ready-made values. All public ``calculate_*`` functions are
memoized per coordinator data snapshot (see :func:`_memoized_per_poll`).
"""

import functools
import logging
import math

from ..common import get_register_value, is_unavailable_value
from ..core.const import (
    BUH_STAGE_POWER_KEYS,
    CONF_BSH_POWER,
    CONF_BSH_POWER_SENSOR,
    CONF_BUH_POWER_SENSOR,
    CONF_DELTA_T_OFFSET,
    CONF_ELECTRIC_POWER_SENSOR_SCOPE,
    CONF_INPUT_51_SCOPE,
    DEFAULT_BSH_POWER,
    DEFAULT_BUH_STAGE_POWER,
    DEFAULT_DELTA_T_OFFSET,
    DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE,
    DEFAULT_INPUT_51_SCOPE,
    REGISTER_BSH_RUN,
    REGISTER_BSH_RUN_STATUS,
    REGISTER_BUH_RELAYS,
    REGISTER_COMPRESSOR,
    REGISTER_COMPRESSOR_RUN_BIT,
    REGISTER_DEFROST_ACTIVE,
    REGISTER_FLOW_RATE,
    REGISTER_HEAT_PUMP_POWER,
    REGISTER_LEAVING_WATER_TEMP,
    REGISTER_LEAVING_WATER_TEMP_BUH,
    REGISTER_OPERATION_MODE,
    REGISTER_RETURN_WATER_TEMP,
    REGISTER_ROOM_OPERATION_MODE_ACTUAL,
    REGISTER_THREE_WAY_VALVE,
    SCOPE_COMPRESSOR,
    WATER_HEAT_FACTOR_W_PER_LPM_K,
)
from ..integration.config_entry_utils import entry_value

_LOGGER = logging.getLogger(__name__)


def _power_sensor_watts(coordinator, entity_id, label) -> float | None:
    """Read a configured HA power sensor, normalized to watts.

    ``W`` (or unitless, treated as W for backwards compatibility) is used
    as-is, ``kW`` is converted. Any other unit yields None — a misconfigured
    unit must never fabricate a power reading.
    """
    if not entity_id:
        return None
    hass = getattr(coordinator, "hass", None)
    if hass is None:
        return None
    state = hass.states.get(entity_id)
    if not state or state.state in [None, "unknown", "unavailable"]:
        return None
    unit = getattr(state, "attributes", {}).get("unit_of_measurement")
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        _LOGGER.warning("%s: Cannot convert %s to float", label, state.state)
        return None
    if not math.isfinite(value) or value < 0:
        _LOGGER.warning(
            "%s: Ignoring non-finite or negative power value %s",
            label,
            state.state,
        )
        return None
    if unit == "kW":
        return value * 1000
    if unit is None or unit == "W":
        return value
    _LOGGER.warning("%s: Unsupported unit %s, expected W or kW", label, unit)
    return None


def _external_electric_power_watts(coordinator, entry) -> float | None:
    """Read the configured external power sensor, normalized to watts.

    Single source of truth for both the display sensor and the CoP
    calculation so the same data point can never be interpreted twice.
    """
    return _power_sensor_watts(
        coordinator,
        entry_value(entry, "electric_power_sensor"),
        "ExternalElectricPowerSensor",
    )


def _entry_float(entry, key, default: float) -> float:
    """Read an option as float, falling back to ``default`` when invalid."""
    value = entry_value(entry, key, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _register_measurement(coordinator, register_name):
    """Return a scaled register value or None for missing/unavailable data."""
    data = getattr(coordinator, "data", None)
    if not data:
        return None
    raw = data.get(register_name)
    if raw is None:
        return None
    value = get_register_value(raw)
    if value is None or is_unavailable_value(value):
        return None
    return value


MODE_HEATING = "heating"
MODE_COOLING = "cooling"
MODE_UNKNOWN = "unknown"


def detect_operation_mode(coordinator) -> str:
    """Resolve the effective operation mode for the Delta-T sign.

    Defrost (``input_35``) is checked first: an active defrost always keeps
    the heating sign, even when ``input_38`` briefly reports cooling.
    ``input_38`` is the primary mode signal otherwise, DHW (``input_37``)
    keeps the heating sign as well, and ``holding_3`` is the final fallback.
    """
    if _register_measurement(coordinator, REGISTER_DEFROST_ACTIVE) == 1:
        return MODE_HEATING

    operation_mode = _register_measurement(
        coordinator, REGISTER_ROOM_OPERATION_MODE_ACTUAL
    )
    if operation_mode == 2:
        return MODE_COOLING
    if operation_mode == 1:
        return MODE_HEATING

    if _register_measurement(coordinator, REGISTER_THREE_WAY_VALVE) == 1:
        return MODE_HEATING

    fallback_mode = _register_measurement(coordinator, REGISTER_OPERATION_MODE)
    if fallback_mode == 2:
        return MODE_COOLING
    if fallback_mode == 1:
        return MODE_HEATING
    return MODE_UNKNOWN


def _calc_cache(coordinator, entry) -> dict | None:
    """Per-poll memoization cache for calculated sensors.

    ``coordinator.data`` is replaced on every source-coordinator update, so
    the data dict's identity is a safe poll epoch: a new dict means a new
    poll and all calculated values must be recomputed. Entry options are
    static per config entry but included for correctness. Returns None when
    the coordinator does not support attribute storage (tests, stubs), in
    which case callers compute without caching.
    """
    data = getattr(coordinator, "data", None)
    cache = getattr(coordinator, "_calc_cache", None)
    if (
        cache is None
        or cache.get("data") is not data
        or cache.get("entry") is not entry
    ):
        cache = {"data": data, "entry": entry, "values": {}}
        try:
            coordinator._calc_cache = cache
        except (AttributeError, TypeError):
            return None
    return cache["values"]


def _memoized_per_poll(func):
    """Memoize a calculate function per coordinator data snapshot.

    Calculated sensors are evaluated by Home Assistant once per entity per
    poll (``native_value`` and ``extra_state_attributes``), and several
    entities share the same underlying calculation. Caching per data
    snapshot computes each value once per poll instead of once per entity.
    """

    @functools.wraps(func)
    def wrapper(coordinator, entry=None, *args, **kwargs):
        cache = _calc_cache(coordinator, entry)
        if cache is None:
            return func(coordinator, entry, *args, **kwargs)
        key = func.__name__
        if key not in cache:
            cache[key] = func(coordinator, entry, *args, **kwargs)
        return cache[key]

    return wrapper


@_memoized_per_poll
def calculate_corrected_delta_t(coordinator, entry=None):
    """Return ``(corrected_delta_t, raw_delta_t, operation_mode)``.

    The raw value is ``leaving - return``. The configured offset is a bias
    correction for that raw difference (sensor calibration), so it is
    removed before the mode sign is applied: heating uses ``raw - offset``
    and cooling ``-(raw - offset)``. This keeps the same physical bias
    correction in both modes instead of subtracting it twice in cooling.
    Defrost keeps the heating sign and is therefore negative. Without a
    known mode the bias-corrected magnitude is used as a safe fallback.
    """
    leaving = _register_measurement(coordinator, REGISTER_LEAVING_WATER_TEMP)
    returning = _register_measurement(coordinator, REGISTER_RETURN_WATER_TEMP)
    mode = detect_operation_mode(coordinator)

    if leaving is None or returning is None:
        return None, None, mode

    raw_delta_t = leaving - returning
    offset = _entry_float(entry, CONF_DELTA_T_OFFSET, DEFAULT_DELTA_T_OFFSET)

    if mode == MODE_COOLING:
        # raw = leaving - return, so the cooling delta is -(raw - offset).
        corrected = -raw_delta_t + offset
    elif mode == MODE_HEATING:
        corrected = raw_delta_t - offset
    else:
        corrected = max(abs(raw_delta_t) - offset, 0.0)

    return round(corrected, 2), round(raw_delta_t, 2), mode


@_memoized_per_poll
def calculate_buh_power(coordinator, entry) -> dict:
    """Return the BUH electrical power and how it was determined.

    A configured power sensor wins (measured). Otherwise the active backup
    heater relays (``discrete_2`` … ``discrete_7``) are multiplied by the
    configured stage powers (estimated). If an active relay has no
    configured power, the result is unknown instead of a partial sum.
    """
    active_relays = [
        register
        for register in REGISTER_BUH_RELAYS
        if _register_measurement(coordinator, register) == 1
    ]
    result = {
        "watts": None,
        "source": "not_configured",
        "estimated": False,
        "active_relays": active_relays,
    }

    sensor_id = entry_value(entry, CONF_BUH_POWER_SENSOR)
    sensor_id = sensor_id.strip() if isinstance(sensor_id, str) else ""
    if sensor_id:
        watts = _power_sensor_watts(coordinator, sensor_id, "BUH power sensor")
        result["watts"] = watts
        result["source"] = "power_sensor" if watts is not None else "unavailable"
        return result

    relay_states = [
        _register_measurement(coordinator, register) for register in REGISTER_BUH_RELAYS
    ]
    if any(state is None for state in relay_states):
        result["source"] = "unavailable"
        return result

    stage_powers = [
        _entry_float(entry, key, DEFAULT_BUH_STAGE_POWER)
        for key in BUH_STAGE_POWER_KEYS
    ]
    if not active_relays:
        result["watts"] = 0.0
        result["source"] = (
            "stage_power"
            if any(power > 0 for power in stage_powers)
            else "not_configured"
        )
        return result

    active_stages = [
        stage_powers[index]
        for index, register in enumerate(REGISTER_BUH_RELAYS)
        if register in active_relays
    ]
    if any(power <= 0 for power in active_stages):
        result["source"] = "stage_power_incomplete"
        result["estimated"] = True
        return result

    result["watts"] = round(sum(active_stages) * 1000, 2)
    result["source"] = "stage_power"
    result["estimated"] = True
    return result


@_memoized_per_poll
def calculate_bsh_power(coordinator, entry) -> dict:
    """Return the BSH (DHW tank booster) electrical power and its source.

    BSH is monitored separately from the space-heating/system CoP because
    the water-side measurement does not represent DHW tank heat reliably.
    """
    sensor_id = entry_value(entry, CONF_BSH_POWER_SENSOR)
    sensor_id = sensor_id.strip() if isinstance(sensor_id, str) else ""
    if sensor_id:
        watts = _power_sensor_watts(coordinator, sensor_id, "BSH power sensor")
        return {
            "watts": watts,
            "source": "power_sensor" if watts is not None else "unavailable",
            "estimated": False,
        }

    running = _register_measurement(coordinator, REGISTER_BSH_RUN)
    if running is None:
        running = _register_measurement(coordinator, REGISTER_BSH_RUN_STATUS)
    if running is None:
        return {"watts": None, "source": "unavailable", "estimated": False}

    if running != 1:
        return {"watts": 0.0, "source": "not_running", "estimated": False}

    configured = _entry_float(entry, CONF_BSH_POWER, DEFAULT_BSH_POWER)
    if configured <= 0:
        return {"watts": None, "source": "not_configured", "estimated": False}

    return {
        "watts": round(configured * 1000, 2),
        "source": "configured_power",
        "estimated": True,
    }


def _legacy_electric_power_watts(coordinator, entry) -> float | None:
    """Electrical power used by the legacy CoP sensor, unchanged."""
    external = _external_electric_power_watts(coordinator, entry)
    if external is not None:
        return external

    power_raw = _register_measurement(coordinator, REGISTER_HEAT_PUMP_POWER)
    if power_raw is None:
        return None
    return power_raw * 1000


@_memoized_per_poll
def calculate_electrical_power(coordinator, entry) -> dict:
    """Return the electrical power breakdown used by system/compressor CoP."""
    external = _external_electric_power_watts(coordinator, entry)
    input_51 = _register_measurement(coordinator, REGISTER_HEAT_PUMP_POWER)
    input_51_watts = input_51 * 1000 if input_51 is not None else None

    buh = calculate_buh_power(coordinator, entry)
    buh_watts = buh["watts"]

    total = None
    compressor = None
    source = None
    buh_included_in_meter = False

    if external is not None:
        scope = entry_value(
            entry,
            CONF_ELECTRIC_POWER_SENSOR_SCOPE,
            DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE,
        )
        source = "external"
        if scope == SCOPE_COMPRESSOR:
            compressor = external
            total = external + buh_watts if buh_watts is not None else None
        else:
            total = external
            buh_included_in_meter = True
            compressor = (
                max(external - buh_watts, 0.0) if buh_watts is not None else None
            )
    elif input_51_watts is not None:
        scope = entry_value(entry, CONF_INPUT_51_SCOPE, DEFAULT_INPUT_51_SCOPE)
        source = REGISTER_HEAT_PUMP_POWER
        if scope == SCOPE_COMPRESSOR:
            compressor = input_51_watts
            total = input_51_watts + buh_watts if buh_watts is not None else None
        else:
            total = input_51_watts
            buh_included_in_meter = True
            compressor = (
                max(input_51_watts - buh_watts, 0.0) if buh_watts is not None else None
            )

    inconsistent = False
    if total is not None and buh_watts is not None and buh_watts > total:
        compressor = 0.0
        inconsistent = True

    return {
        "total": total,
        "compressor": compressor,
        "buh": buh_watts,
        "buh_source": buh["source"],
        "buh_estimated": buh["estimated"],
        "source": source,
        "buh_included_in_meter": buh_included_in_meter,
        "inconsistent": inconsistent,
    }


def _calculate_cop(heat_power, electric_power) -> float | None:
    """CoP gate shared by all CoP sensors."""
    if (
        heat_power is None
        or electric_power is None
        or electric_power < 150
        or heat_power <= 0
    ):
        return None
    return round(heat_power / electric_power, 2)


@_memoized_per_poll
def calculate_thermal_heat_output(coordinator, entry=None):
    """Berechnet die thermische Leistung in W, oder None wenn Daten fehlen.

    Uses the signed, offset-corrected Delta-T from
    :func:`calculate_corrected_delta_t`. Missing registers (unavailable)
    must never be treated as 0: a real 0 L/min or 0 °C is a valid reading,
    missing data has to yield unknown.
    """
    flow = _register_measurement(coordinator, REGISTER_FLOW_RATE)
    corrected_delta_t, _, _ = calculate_corrected_delta_t(coordinator, entry)

    if flow is None or corrected_delta_t is None:
        _LOGGER.debug(
            "thermal_heat_output unavailable: flow=%s delta_t=%s",
            flow,
            corrected_delta_t,
        )
        return None

    thermal_heat_output = flow * corrected_delta_t * WATER_HEAT_FACTOR_W_PER_LPM_K
    _LOGGER.debug(
        "thermal_heat_output: flow=%s L/min delta_t=%s °C -> %s W",
        flow,
        corrected_delta_t,
        thermal_heat_output,
    )
    return round(thermal_heat_output, 2)


def _compressor_confirmed_off(coordinator) -> bool:
    """True only when a compressor-run register is present and reads 0.

    ``input_31`` is primary, ``discrete_11`` the fallback. Missing registers
    return False: without a confirmed stop, absent flow/temperature data
    must keep the thermal output unknown instead of guessing 0 W.
    """
    run = _register_measurement(coordinator, REGISTER_COMPRESSOR)
    if run is None:
        run = _register_measurement(coordinator, REGISTER_COMPRESSOR_RUN_BIT)
    return run == 0


def _compressor_thermal_heat_output(coordinator, entry):
    """Compressor thermal output with confirmed-off fallback.

    Returns 0.0 when the compressor is confirmed stopped but the flow or
    temperature registers are missing; otherwise the raw calculation result
    (which may be None).
    """
    value = calculate_thermal_heat_output(coordinator, entry)
    if value is None and _compressor_confirmed_off(coordinator):
        return 0.0
    return value


@_memoized_per_poll
def calculate_total_thermal_heat_output(coordinator, entry) -> float | None:
    """Compressor thermal output plus BUH heat (resistive, efficiency 1.0).

    A confirmed inactive compressor contributes 0 W even when the flow or
    temperature registers are missing, so BUH-only operation still yields a
    valid total. Missing compressor measurements without a confirmed stop
    keep the total unknown.
    """
    compressor = _compressor_thermal_heat_output(coordinator, entry)
    buh = calculate_buh_power(coordinator, entry)["watts"]
    if compressor is None or buh is None:
        return None
    return round(compressor + buh, 2)


@_memoized_per_poll
def calculate_buh_thermal_heat_output(coordinator, entry) -> float | None:
    """BUH heat: electrical power times a fixed efficiency of 1.0."""
    return calculate_buh_power(coordinator, entry)["watts"]


@_memoized_per_poll
def calculate_bsh_thermal_heat_output(coordinator, entry) -> float | None:
    """BSH heat: electrical power times a fixed efficiency of 1.0."""
    return calculate_bsh_power(coordinator, entry)["watts"]


def _buh_water_side_watts(coordinator) -> float | None:
    """Diagnostic water-side BUH heat from ``input_41 - input_40``.

    Only exposed as an attribute and never added to the total, because the
    BUH-side temperature sensors are known to read high.
    """
    flow = _register_measurement(coordinator, REGISTER_FLOW_RATE)
    before = _register_measurement(coordinator, REGISTER_LEAVING_WATER_TEMP)
    after = _register_measurement(coordinator, REGISTER_LEAVING_WATER_TEMP_BUH)
    if flow is None or before is None or after is None:
        return None
    return round(flow * (after - before) * WATER_HEAT_FACTOR_W_PER_LPM_K, 2)
