import functools
import logging
import math
from typing import ClassVar

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from ..common import (
    RegisterVersionDeviceInfoMixin,
    get_register_value,
    is_entity_available,
    is_unavailable_value,
)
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
    DOMAIN,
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
    SPECIAL_REGISTER_NOT_SUPPORTED,
    WATER_HEAT_FACTOR_W_PER_LPM_K,
)
from ..core.register_constants import (
    CALCULATED_DEVICE_INFO,
    CALCULATED_SENSORS,
    CONNECTION_SENSORS,
    INPUT_DEVICE_INFO,
    INPUT_REGISTERS,
)
from ..core.register_types import TEXT16
from ..integration.config_entry_utils import entry_value
from ..integration.repair import (
    abnormality_issue_pattern,
    async_create_abnormality_issue,
    async_refresh_issue_set,
)

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0  # Managed by DataUpdateCoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    """Setup aller Sensors über Config Entry."""
    from ..common import get_coordinator_from_entry

    unified_coordinator = get_coordinator_from_entry(hass, entry)
    if unified_coordinator is None:
        return
    entities = []

    # Input-Register Sensoren (nur ohne device_class running/problem)
    for item in INPUT_REGISTERS:
        device_class = item.device_class
        if device_class in ["running", "problem"]:
            continue  # Nur als Binärsensoren erstellen

        address = item.address
        register_name = item.register_name

        # Skip registers that returned 32767 (not supported by device)
        reg_data = unified_coordinator.data.get(register_name)
        if reg_data is not None:
            val = get_register_value(reg_data)
            if val is not None and val == SPECIAL_REGISTER_NOT_SUPPORTED:
                _LOGGER.debug(
                    "Skipping sensor %s (address %d): register not supported (32767)",
                    register_name,
                    address,
                )
                continue
        unit = item.unit or ""
        count = item.count or 1
        enum_map = item.enum_map
        entity_category = item.entity_category
        unique_id = item.unique_id or f"{DOMAIN}_{register_name}"
        translation_key = item.translation_key

        data_type = item.data_type

        entities.append(
            DaikinInputSensor(
                coordinator=unified_coordinator,
                entry=entry,
                address=address,
                unit=unit,
                data_type=data_type,
                count=count,
                enum_map=enum_map,
                register_name=register_name,
                device_class=item.device_class,
                entity_category=entity_category,
                unique_id=unique_id,
                translation_key=translation_key,
                device_info=INPUT_DEVICE_INFO,
                state_class=item.state_class,
            )
        )
        _LOGGER.debug(f"unique_id: {unique_id} - translation_key {translation_key}")

    # Externer elektrischer Leistungssensor (immer erstellen, Verfügbarkeit wird über available property gesteuert)
    _LOGGER.debug("Creating External Electric Power Sensor")
    entities.append(
        ExternalElectricPowerSensor(
            coordinator=unified_coordinator,
            entry=entry,
            unique_id=f"{DOMAIN}_external_electric_power",
            unit="W",
            device_class="power",
            entity_category=EntityCategory.DIAGNOSTIC,
            translation_key="external_electric_power",
            device_info=INPUT_DEVICE_INFO,
        )
    )

    # Berechnete Sensoren
    _LOGGER.debug(f"Processing {len(CALCULATED_SENSORS)} calculated sensors")
    for calc in CALCULATED_SENSORS:
        _LOGGER.debug(
            f"Processing calculated sensor: {calc.name} (type: {calc.calc_type})"
        )
        if calc.calc_type == "heat_power":
            entities.append(
                ThermalHeatOutput(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type == "cop":
            entities.append(
                CalculatedCoPSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type in (
            "heat_power_total",
            "heat_power_buh",
            "heat_power_bsh",
        ):
            sensor_class = {
                "heat_power_total": TotalThermalHeatOutput,
                "heat_power_buh": BuhThermalHeatOutput,
                "heat_power_bsh": BshThermalHeatOutput,
            }[calc.calc_type]
            entities.append(
                sensor_class(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type.startswith("electrical_power_"):
            entities.append(
                ElectricalPowerSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                    role=calc.calc_type.removeprefix("electrical_power_"),
                )
            )
        elif calc.calc_type == "cop_system":
            entities.append(
                SystemCoPSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type == "cop_compressor":
            entities.append(
                CompressorCoPSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type == "last_triggered":
            entities.append(
                LastTriggeredSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    trigger_register_name=calc.trigger_register_name,
                    entity_category=calc.entity_category,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type == "abnormality_decoded":
            entities.append(
                AbnormalityDecodedSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )
        elif calc.calc_type == "delta_t":
            entities.append(
                DeltaTSensor(
                    coordinator=unified_coordinator,
                    entry=entry,
                    unique_id=calc.register_name,
                    unit=calc.unit,
                    device_class=calc.device_class,
                    device_info=CALCULATED_DEVICE_INFO,
                    translation_key=calc.translation_key,
                )
            )

    # Connection diagnostic sensors on the "Enhanced" device: timestamps of
    # the last successful read/write through the shared Modbus backend.
    for conn in CONNECTION_SENSORS:
        if conn.calc_type not in ("connection_last_read", "connection_last_write"):
            continue
        entities.append(
            ConnectionTimestampSensor(
                coordinator=unified_coordinator,
                entry=entry,
                unique_id=conn.register_name,
                stamp_kind=(
                    "read" if conn.calc_type == "connection_last_read" else "write"
                ),
                device_class=conn.device_class,
                entity_category=conn.entity_category or EntityCategory.DIAGNOSTIC,
                device_info=CALCULATED_DEVICE_INFO,
                translation_key=conn.translation_key,
                disabled_by_default=conn.disabled_by_default,
            )
        )

    # Connection error counters on the "Enhanced" device: failed reads/writes
    # by category, aggregated across coordinators.
    for conn in CONNECTION_SENSORS:
        if conn.calc_type not in ("connection_read_errors", "connection_write_errors"):
            continue
        entities.append(
            ConnectionErrorSensor(
                coordinator=unified_coordinator,
                entry=entry,
                unique_id=conn.register_name,
                error_kind=(
                    "read" if conn.calc_type == "connection_read_errors" else "write"
                ),
                entity_category=conn.entity_category or EntityCategory.DIAGNOSTIC,
                device_info=CALCULATED_DEVICE_INFO,
                translation_key=conn.translation_key,
                disabled_by_default=conn.disabled_by_default,
            )
        )

    # Connection state on the "Enhanced" device: "connected"/"disconnected"
    # text sensor served live from the CoordinatorManager.
    for conn in CONNECTION_SENSORS:
        if conn.calc_type != "connection_state":
            continue
        entities.append(
            ConnectionStateSensor(
                coordinator=unified_coordinator,
                entry=entry,
                unique_id=conn.register_name,
                entity_category=conn.entity_category or EntityCategory.DIAGNOSTIC,
                device_info=CALCULATED_DEVICE_INFO,
                translation_key=conn.translation_key,
                disabled_by_default=conn.disabled_by_default,
            )
        )

    # Aggregated device health on the "Enhanced" device: ok / degraded /
    # unreachable. Combines TCP link state with per-poll-group readability
    # so a partial outage no longer looks fully healthy or fully dead.
    for conn in CONNECTION_SENSORS:
        if conn.calc_type != "device_status":
            continue
        entities.append(
            DeviceStatusSensor(
                coordinator=unified_coordinator,
                entry=entry,
                unique_id=conn.register_name,
                entity_category=conn.entity_category or EntityCategory.DIAGNOSTIC,
                device_info=CALCULATED_DEVICE_INFO,
                translation_key=conn.translation_key,
                disabled_by_default=conn.disabled_by_default,
            )
        )

    # Consecutive-failure counter on the "Enhanced" device: tracks the
    # transient/persistent outage classification (repair issue threshold).
    for conn in CONNECTION_SENSORS:
        if conn.calc_type != "connection_consecutive_failures":
            continue
        entities.append(
            ConsecutiveFailuresSensor(
                coordinator=unified_coordinator,
                entry=entry,
                unique_id=conn.register_name,
                entity_category=conn.entity_category or EntityCategory.DIAGNOSTIC,
                device_info=CALCULATED_DEVICE_INFO,
                translation_key=conn.translation_key,
                disabled_by_default=conn.disabled_by_default,
            )
        )

    async_add_entities(entities)

    # Set up abnormality monitoring callback
    def _check_abnormality():
        """Check input_21 (Unit abnormality) and refresh the repair issue.

        The refresh context runs on every valid status value (0/1/2), not
        only on transitions: no_error=0 deletes a stale issue even when the
        integration restarts with the pump already recovered, and values 1
        (fault) / 2 (warning) recreate the issue, replacing placeholders
        while a fault persists. The HA 2026.11 refresh API preserves
        ignored ("mark fixed without action") issues.
        """
        data = unified_coordinator.data.get("input_21")
        if data is None:
            return
        val = get_register_value(data)
        if val is None or val not in (0, 1, 2):
            return

        with async_refresh_issue_set(hass, entry, abnormality_issue_pattern(entry)):
            if val in (1, 2):
                # fault=1 or warning=2; report the decoded fault code
                # (issue #79, e.g. "7H-19") alongside the raw registers.
                from ..core.fault_codes import (
                    format_abnormality_label,
                    raw_sub_code,
                )

                code_data = unified_coordinator.data.get("input_22")
                code_val = get_register_value(code_data) if code_data else None
                sub_code_data = unified_coordinator.data.get("input_23")
                sub_code_val = (
                    get_register_value(sub_code_data) if sub_code_data else None
                )
                code_label = format_abnormality_label(code_val, sub_code_val)

                async_create_abnormality_issue(
                    hass,
                    entry,
                    abnormality_code=code_label,
                    abnormality_sub_code=raw_sub_code(sub_code_val) or 0,
                )
            # no_error=0: nothing is recreated, so the refresh deletes the
            # stale (or left over from a previous run) matching issue.

    unified_coordinator.async_add_listener(_check_abnormality)


class DaikinInputSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """A Sensor for Input-Register."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        address,
        unit,
        data_type,
        count,
        enum_map,
        register_name,
        device_class=None,
        entity_category=None,
        unique_id=None,
        device_info=None,
        translation_key=None,
        state_class=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._address = address
        self._data_type = data_type
        # Scale only from register_types (data_type.scaling)
        self._scale = getattr(data_type, "scaling", 1) if data_type else 1
        self._count = count
        self._enum_map = enum_map
        self._attr_register_name = register_name
        self._attr_unique_id = unique_id
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._attr_entity_category = entity_category
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key

        # Enum sensors: special configuration
        if enum_map:
            # Clear unit of measurement for enum sensors (they are not numeric)
            self._attr_native_unit_of_measurement = None
            # Store possible values in extra_state_attributes
            self._attr_extra_state_attributes = {
                "possible_values": list(enum_map.values())
            }
        else:
            # Numeric sensors: enable long-term statistics
            # Use register-defined state_class if specified, otherwise default to MEASUREMENT
            if state_class:
                self._attr_state_class = state_class
            else:
                self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return is_entity_available(self.coordinator.data, self._attr_register_name)

    @property
    def native_value(self):
        """Return the state of the sensor."""
        data = self.coordinator.data.get(self._attr_register_name)
        if data is None:
            return None
        val = get_register_value(data)
        if val is None:
            return None

        # Central unavailable check BEFORE conversion (raw + scaled guard).
        # Must run before float()/int() to avoid int(327.66) -> 327 truncation.
        if is_unavailable_value(val):
            return None

        # Handle string data types directly
        if self._data_type is TEXT16:
            return str(val) if val is not None else None

        # Convert to appropriate type based on sensor characteristics
        try:
            # For scaled sensors, keep as float to preserve decimal places
            scale = getattr(self._data_type, "scaling", 1) if self._data_type else 1
            if scale != 1:
                val = float(val)
            else:
                val = int(val)
        except (ValueError, TypeError):
            return None

        # ENUM Mapping
        if self._enum_map:
            mapped_value = self._enum_map.get(val)
            if mapped_value is not None:
                return mapped_value  # Return string value directly, no scaling
            else:
                # For enum sensors, if value not found in map, return "Unknown"
                _LOGGER.warning(
                    f"Enum sensor {self._attr_unique_id} - value {val} not in enum_map {self._enum_map}"
                )
                return "Unknown"

        # Value is already scaled by data_manager
        # Auf 2 Nachkommastellen runden bei °C Sensoren
        if self._attr_native_unit_of_measurement == "°C":
            return round(val, 2)

        return val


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


class ThermalHeatOutput(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Berechneter Sensor für Wärmepumpenleistung."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        unit,
        device_class,
        entity_category=None,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_entity_category = entity_category
        self._attr_translation_key = translation_key
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._restored_value = None

    def _calculate_thermal_heat_output(self):
        """Berechnet die thermische Leistung in W."""
        return calculate_thermal_heat_output(self.coordinator, self._entry)

    @property
    def native_value(self):
        """Berechnet die thermische Leistung in W."""
        return self._calculate_thermal_heat_output()


class CalculatedCoPSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Berechneter Sensor für Coefficient of Performance (CoP)."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        unit,
        device_class,
        entity_category=None,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_entity_category = entity_category
        self._attr_translation_key = translation_key

    def _calculate_thermal_heat_output(self):
        """Berechnet die thermische Leistung in W."""
        return calculate_thermal_heat_output(self.coordinator, self._entry)

    @property
    def native_value(self):
        """Berechnet den CoP als Verhältnis von Heizleistung zu elektrischer Leistung."""
        # Heizleistung aus der gleichen Berechnung wie ThermalHeatOutput
        heat_power = self._calculate_thermal_heat_output()  # in W

        # Legacy electrical basis: external sensor if configured, else
        # input_51 exactly as before. Scope options do not affect this sensor.
        electric_power = _legacy_electric_power_watts(self.coordinator, self._entry)

        return _calculate_cop(heat_power, electric_power)


class CalculatedSensorBase(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Common boilerplate for the calculated thermal/electrical sensors."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        unit,
        device_class,
        entity_category=None,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_entity_category = entity_category
        self._attr_translation_key = translation_key


class TotalThermalHeatOutput(CalculatedSensorBase):
    """Calculated sensor for compressor + BUH thermal output."""

    @property
    def native_value(self):
        return calculate_total_thermal_heat_output(self.coordinator, self._entry)

    @property
    def extra_state_attributes(self):
        compressor = _compressor_thermal_heat_output(self.coordinator, self._entry)
        buh = calculate_buh_power(self.coordinator, self._entry)
        corrected_delta_t, _, mode = calculate_corrected_delta_t(
            self.coordinator, self._entry
        )
        return {
            "compressor_w": compressor,
            "buh_w": buh["watts"],
            "buh_source": buh["source"],
            "buh_estimated": buh["estimated"],
            "delta_t": corrected_delta_t,
            "operation_mode": mode,
            "delta_t_offset": _entry_float(
                self._entry, CONF_DELTA_T_OFFSET, DEFAULT_DELTA_T_OFFSET
            ),
            "buh_water_side_w": _buh_water_side_watts(self.coordinator),
        }


class BuhThermalHeatOutput(CalculatedSensorBase):
    """Calculated sensor for BUH thermal output."""

    @property
    def native_value(self):
        return calculate_buh_thermal_heat_output(self.coordinator, self._entry)

    @property
    def extra_state_attributes(self):
        buh = calculate_buh_power(self.coordinator, self._entry)
        return {
            "source": buh["source"],
            "estimated": buh["estimated"],
            "active_relays": buh["active_relays"],
        }


class BshThermalHeatOutput(CalculatedSensorBase):
    """Calculated sensor for BSH (DHW tank booster) thermal output."""

    @property
    def native_value(self):
        return calculate_bsh_thermal_heat_output(self.coordinator, self._entry)

    @property
    def extra_state_attributes(self):
        bsh = calculate_bsh_power(self.coordinator, self._entry)
        return {"source": bsh["source"], "estimated": bsh["estimated"]}


class ElectricalPowerSensor(CalculatedSensorBase):
    """Calculated electrical power sensor with a configurable breakdown role."""

    def __init__(self, *args, role, **kwargs):
        super().__init__(*args, **kwargs)
        self._role = role

    def _breakdown(self):
        return calculate_electrical_power(self.coordinator, self._entry)

    @property
    def native_value(self):
        if self._role == "bsh":
            return calculate_bsh_power(self.coordinator, self._entry)["watts"]
        return self._breakdown().get(self._role)

    @property
    def extra_state_attributes(self):
        if self._role == "bsh":
            bsh = calculate_bsh_power(self.coordinator, self._entry)
            return {"source": bsh["source"], "estimated": bsh["estimated"]}
        breakdown = self._breakdown()
        return {
            "source": breakdown["source"],
            "buh_included_in_meter": breakdown["buh_included_in_meter"],
            "compressor_w": breakdown["compressor"],
            "buh_w": breakdown["buh"],
            "buh_source": breakdown["buh_source"],
            "buh_estimated": breakdown["buh_estimated"],
            "inconsistent": breakdown["inconsistent"],
        }


class SystemCoPSensor(CalculatedSensorBase):
    """Calculated system CoP: total thermal / total electrical."""

    @property
    def native_value(self):
        thermal = calculate_total_thermal_heat_output(self.coordinator, self._entry)
        electrical = calculate_electrical_power(self.coordinator, self._entry)
        if electrical["inconsistent"]:
            # BUH estimate exceeds the measured total: the breakdown is not
            # trustworthy, so a system CoP would be misleading.
            return None
        return _calculate_cop(thermal, electrical["total"])

    @property
    def extra_state_attributes(self):
        thermal = calculate_total_thermal_heat_output(self.coordinator, self._entry)
        electrical = calculate_electrical_power(self.coordinator, self._entry)
        compressor_thermal = calculate_thermal_heat_output(
            self.coordinator, self._entry
        )
        compressor_cop = _calculate_cop(compressor_thermal, electrical["compressor"])
        total = electrical["total"]
        return {
            "thermal_total_w": thermal,
            "electrical_total_w": total,
            "thermal_compressor_w": compressor_thermal,
            "compressor_w": electrical["compressor"],
            "cop_compressor": compressor_cop,
            "buh_w": electrical["buh"],
            "buh_share": (
                round(electrical["buh"] / total, 3)
                if total and electrical["buh"] is not None
                else None
            ),
            "source": electrical["source"],
            "buh_included_in_meter": electrical["buh_included_in_meter"],
            "inconsistent": electrical["inconsistent"],
        }


class CompressorCoPSensor(CalculatedSensorBase):
    """Calculated compressor CoP: compressor thermal / compressor electrical."""

    @property
    def native_value(self):
        thermal = calculate_thermal_heat_output(self.coordinator, self._entry)
        electrical = calculate_electrical_power(self.coordinator, self._entry)
        return _calculate_cop(thermal, electrical["compressor"])

    @property
    def extra_state_attributes(self):
        thermal = calculate_thermal_heat_output(self.coordinator, self._entry)
        electrical = calculate_electrical_power(self.coordinator, self._entry)
        return {
            "thermal_w": thermal,
            "electrical_w": electrical["compressor"],
            "total_w": electrical["total"],
            "buh_w": electrical["buh"],
            "source": electrical["source"],
            "inconsistent": electrical["inconsistent"],
        }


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


class LastTriggeredSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity, RestoreEntity
):
    """Sensor für das letzte Auslösen eines Binärsensors."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        unit,
        device_class,
        trigger_register_name,
        entity_category=None,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._trigger_register_name = trigger_register_name
        self._attr_unique_id = unique_id
        self._attr_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_entity_category = entity_category
        self._attr_translation_key = translation_key
        self._restored_value = None  # Initialize to prevent AttributeError

    async def async_added_to_hass(self):
        """Restore previous timestamp state on startup."""
        await super().async_added_to_hass()

        last_state = await self.async_get_last_state()
        if (
            last_state is None
            or last_state.state is None
            or last_state.state in ("unknown", "unavailable")
        ):
            return

        restored_value = dt_util.parse_datetime(last_state.state)
        if restored_value is None:
            _LOGGER.debug(
                "Could not parse restored timestamp for %s: %s",
                self.entity_id,
                last_state.state,
            )
            return

        normal_coordinator = getattr(self.coordinator, "normal_coordinator", None)
        data_manager = getattr(normal_coordinator, "data_manager", None)
        if data_manager is not None:
            data_manager.last_triggered[self._attr_unique_id] = restored_value

        self._restored_value = restored_value
        self.coordinator.data[self._attr_unique_id] = {
            "value": restored_value,
            "input_type": "calculated",
            "register_name": self._attr_unique_id,
        }

        self.async_write_ha_state()

    @property
    def native_value(self):
        data = self.coordinator.data.get(self._attr_unique_id)
        if data:
            value = (
                data.value
                if hasattr(data, "value")
                else data.get("value")
                if isinstance(data, dict)
                else None
            )
            if value is not None:
                self._restored_value = value
                return value
        return self._restored_value


class ExternalElectricPowerSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Sensor für externen elektrischen Leistungssensor."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        unit,
        device_class,
        entity_category=None,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_entity_category = entity_category
        self._attr_translation_key = translation_key

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        # Check if electric_power_sensor is configured
        electric_power_sensor = entry_value(self._entry, "electric_power_sensor")
        _LOGGER.debug(
            f"ExternalElectricPowerSensor available check: electric_power_sensor = {electric_power_sensor}"
        )

        if not electric_power_sensor:
            _LOGGER.debug(
                "ExternalElectricPowerSensor: Not available - no electric_power_sensor configured"
            )
            return False

        # Check if the referenced sensor exists and is available
        state = self.coordinator.hass.states.get(electric_power_sensor)
        is_available = state is not None and state.state not in [
            None,
            "unknown",
            "unavailable",
        ]
        _LOGGER.debug(
            f"ExternalElectricPowerSensor: Referenced sensor available = {is_available}"
        )
        return is_available

    @property
    def native_value(self):
        """Gibt den Wert des externen elektrischen Leistungssensors in W zurück."""
        return _external_electric_power_watts(self.coordinator, self._entry)


class DeltaTSensor(RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity):
    """Calculated sensor for temperature difference (Delta-T)."""

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        unit,
        device_class,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key

    @property
    def native_value(self):
        """Calculate the signed, offset-corrected temperature difference."""
        corrected, _, _ = calculate_corrected_delta_t(self.coordinator, self._entry)
        return corrected

    @property
    def extra_state_attributes(self):
        """Expose the raw Delta-T and mode used for the sign correction."""
        _, raw, mode = calculate_corrected_delta_t(self.coordinator, self._entry)
        return {
            "raw_delta_t": raw,
            "operation_mode": mode,
            "delta_t_offset": _entry_float(
                self._entry, CONF_DELTA_T_OFFSET, DEFAULT_DELTA_T_OFFSET
            ),
        }


class AbnormalityDecodedSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Decoded abnormality fault code, e.g. "7H-19" (issue #79).

    Decodes input_22 (16-bit decimal with ASCII bytes) and combines it
    with the sub code from input_23. Reports unknown unless input_21
    signals an active fault or warning.
    """

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        device_info=None,
        translation_key=None,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key

    def _fault_parts(self):
        """Return (code_raw, sub_raw) or (None, None) without active fault."""
        status = get_register_value(self.coordinator.data.get("input_21"))
        if status not in (1, 2):
            return None, None
        code_raw = get_register_value(self.coordinator.data.get("input_22"))
        sub_raw = get_register_value(self.coordinator.data.get("input_23"))
        return code_raw, sub_raw

    @property
    def available(self) -> bool:
        """Available when coordinator data is present at all."""
        return bool(self.coordinator.data)

    @property
    def native_value(self):
        """Return the decoded fault code like "7H-19", else None (unknown)."""
        from ..core.fault_codes import format_fault_code

        code_raw, sub_raw = self._fault_parts()
        if code_raw is None and sub_raw is None:
            return None
        return format_fault_code(code_raw, sub_raw)

    @property
    def extra_state_attributes(self):
        """Expose the fault meaning and raw values for automations."""
        from ..core.fault_codes import (
            describe_fault_code,
            format_fault_code,
            raw_sub_code,
        )

        code_raw, sub_raw = self._fault_parts()
        full_code = format_fault_code(code_raw, sub_raw)
        return {
            "description": describe_fault_code(full_code),
            "code_raw": code_raw,
            "sub_code_raw": raw_sub_code(sub_raw),
        }


class ConnectionTimestampSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Diagnostic sensor: last successful read/write via the Modbus backend.

    Lives on the "Enhanced" device. The value is served live from the
    CoordinatorManager (newest client timestamp across coordinators), so it
    shows `unknown` until the first successful read/write instead of a
    fabricated value.
    """

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        stamp_kind,
        device_class=None,
        entity_category=None,
        device_info=None,
        translation_key=None,
        disabled_by_default=False,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._stamp_kind = stamp_kind
        self._attr_unique_id = unique_id
        self._attr_device_class = device_class
        self._attr_entity_category = entity_category
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key
        self._attr_entity_registry_enabled_default = not disabled_by_default

    def _manager(self):
        """Return the CoordinatorManager behind the unified coordinator."""
        return getattr(self.coordinator, "manager", None)

    def _stamp(self):
        """Return the newest epoch timestamp for the configured kind."""
        manager = self._manager()
        if manager is None:
            return None
        if self._stamp_kind == "write":
            return manager.last_write_at
        return manager.last_read_at

    @property
    def available(self) -> bool:
        """Available once a first timestamp exists."""
        return self._stamp() is not None

    @property
    def native_value(self):
        """Return the timestamp of the last successful read/write."""
        stamp = self._stamp()
        if stamp is None:
            return None
        return dt_util.utc_from_timestamp(stamp)


class ConnectionErrorSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Diagnostic sensor: failed reads/writes via the Modbus backend.

    Lives on the "Enhanced" device. The native value is the total failure
    count for one direction; the per-category breakdown plus the newest
    failure are exposed as attributes.
    """

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        error_kind,
        entity_category=None,
        device_info=None,
        translation_key=None,
        disabled_by_default=False,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._error_kind = error_kind
        self._attr_unique_id = unique_id
        self._attr_entity_category = entity_category
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key
        self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        self._attr_entity_registry_enabled_default = not disabled_by_default

    def _manager(self):
        """Return the CoordinatorManager behind the unified coordinator."""
        return getattr(self.coordinator, "manager", None)

    @property
    def available(self) -> bool:
        """Available whenever the manager is reachable (zero is valid)."""
        return self._manager() is not None

    @property
    def native_value(self):
        """Return the total failure count for the configured direction."""
        manager = self._manager()
        if manager is None:
            return None
        if self._error_kind == "write":
            return manager.write_errors
        return manager.read_errors

    @property
    def extra_state_attributes(self):
        """Return the per-category breakdown and the newest failure."""
        manager = self._manager()
        if manager is None:
            return None
        last_error_at = manager.last_error_at
        return {
            **manager.error_breakdown(self._error_kind),
            "last_error": manager.last_error,
            "last_error_at": (
                dt_util.utc_from_timestamp(last_error_at).isoformat()
                if last_error_at is not None
                else None
            ),
        }


class ConnectionStateSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Diagnostic sensor: connection state as text.

    Lives on the "Enhanced" device. Reports ``connected`` while any
    coordinator holds a connected transport client, ``disconnected``
    otherwise. Stays available in both states so outages remain visible.
    """

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        entity_category=None,
        device_info=None,
        translation_key=None,
        disabled_by_default=False,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_entity_category = entity_category
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key
        self._attr_entity_registry_enabled_default = not disabled_by_default

    def _manager(self):
        """Return the CoordinatorManager behind the unified coordinator."""
        return getattr(self.coordinator, "manager", None)

    @property
    def available(self) -> bool:
        """Available whenever the manager is reachable."""
        return self._manager() is not None

    @property
    def native_value(self):
        """Return "connected" or "disconnected"."""
        manager = self._manager()
        if manager is None:
            return None
        return "connected" if manager.connection_active else "disconnected"


class DeviceStatusSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Diagnostic sensor: aggregated device health as text.

    Lives on the "Enhanced" device. Reports ``ok`` when every poll group is
    readable, ``degraded`` when only the link or some groups still work, and
    ``unreachable`` when nothing answers. Stays available in all states so
    outages remain visible.
    """

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False
    # getattr fallback: some test stubs provide a SensorDeviceClass without
    # ENUM; the sensor then behaves like a plain text sensor.
    _attr_device_class = getattr(SensorDeviceClass, "ENUM", None)
    _attr_options: ClassVar[list[str]] = ["ok", "degraded", "unreachable"]

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        entity_category=None,
        device_info=None,
        translation_key=None,
        disabled_by_default=False,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_entity_category = entity_category
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key
        self._attr_entity_registry_enabled_default = not disabled_by_default

    def _manager(self):
        """Return the CoordinatorManager behind the unified coordinator."""
        return getattr(self.coordinator, "manager", None)

    @property
    def available(self) -> bool:
        """Available whenever the manager is reachable."""
        return self._manager() is not None

    @property
    def native_value(self):
        """Return ``ok``, ``degraded`` or ``unreachable``."""
        manager = self._manager()
        if manager is None:
            return None
        return manager.device_status


class ConsecutiveFailuresSensor(
    RegisterVersionDeviceInfoMixin, CoordinatorEntity, SensorEntity
):
    """Diagnostic sensor: highest consecutive-failure count across coordinators.

    Lives on the "Enhanced" device. Counts down to a repair issue: 0 means
    healthy, higher values track the transient/persistent classification
    (see ``REPAIR_ISSUE_CONSECUTIVE_FAILURES``).
    """

    _attr_has_entity_name = True
    _attr_log_when_unavailable = False

    def __init__(
        self,
        coordinator,
        entry,
        unique_id,
        entity_category=None,
        device_info=None,
        translation_key=None,
        disabled_by_default=False,
    ):
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = unique_id
        self._attr_entity_category = entity_category
        self._attr_device_info = device_info or CALCULATED_DEVICE_INFO
        self._attr_translation_key = translation_key
        self._attr_entity_registry_enabled_default = not disabled_by_default

    def _manager(self):
        """Return the CoordinatorManager behind the unified coordinator."""
        return getattr(self.coordinator, "manager", None)

    @property
    def available(self) -> bool:
        """Available whenever the manager is reachable (zero is valid)."""
        return self._manager() is not None

    @property
    def native_value(self):
        """Return the highest consecutive-failure count."""
        manager = self._manager()
        if manager is None:
            return None
        return manager.max_consecutive_failures
