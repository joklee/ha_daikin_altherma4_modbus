import ipaddress
import logging
import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import section

try:
    # Module alias: homeassistant declares these as Final (no direct rebinding).
    from homeassistant import const as _ha_const

    CONF_HOST = _ha_const.CONF_HOST
    CONF_PORT = _ha_const.CONF_PORT
except ImportError:  # pragma: no cover - fallback only without Home Assistant
    # Fallback for testing when homeassistant is not available
    CONF_HOST = "host"
    CONF_PORT = "port"

from ..core.const import (
    BUH_STAGE_POWER_KEYS,
    CONF_BSH_POWER,
    CONF_BSH_POWER_SENSOR,
    CONF_BUH_POWER_SENSOR,
    CONF_DELTA_T_OFFSET,
    CONF_ELECTRIC_POWER_SENSOR_SCOPE,
    CONF_IMPOSED_POWER_LIMIT_MAX,
    CONF_INPUT_51_SCOPE,
    CONF_READ_ONLY,
    CONF_UNIT_ID,
    DEFAULT_BSH_POWER,
    DEFAULT_BUH_STAGE_POWER,
    DEFAULT_DELTA_T_OFFSET,
    DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE,
    DEFAULT_IMPOSED_POWER_LIMIT_MAX,
    DEFAULT_INPUT_51_SCOPE,
    DEFAULT_UNIT_ID,
    DOMAIN,
    ELECTRIC_POWER_SCOPES,
    IMPOSED_POWER_LIMIT_CONFIG_MAX,
    NORMAL_SCAN_INTERVAL,
    SLOW_SCAN_INTERVAL,
    resolve_imposed_power_limit_max,
)
from .config_entry_utils import (
    entry_data_value,
    entry_value,
)
from .units import is_fahrenheit

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 502
HOSTNAME_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,63}$")

ADVANCED_SECTION_KEY = "advanced_options"

_ADVANCED_SECTION_KEYS = (
    "demo_mode",
    "electric_power_sensor",
    CONF_IMPOSED_POWER_LIMIT_MAX,
    CONF_DELTA_T_OFFSET,
    CONF_BSH_POWER,
    *BUH_STAGE_POWER_KEYS,
    CONF_INPUT_51_SCOPE,
    CONF_ELECTRIC_POWER_SENSOR_SCOPE,
    CONF_BUH_POWER_SENSOR,
    CONF_BSH_POWER_SENSOR,
)


def _sensor_id(value) -> str:
    """Return a stripped entity id string, or "" for non-string input."""
    return value.strip() if isinstance(value, str) else ""


def _apply_electric_power_sensor(target: dict, advanced: dict) -> None:
    """Set or clear ``electric_power_sensor`` in ``target`` from ``advanced``.

    Only an explicitly submitted key changes the value: a present but empty
    (or non-string) value clears it, while a missing key preserves any
    existing value already present in ``target``.
    """
    if "electric_power_sensor" not in advanced:
        return
    sensor = _sensor_id(advanced.get("electric_power_sensor"))
    if sensor:
        target["electric_power_sensor"] = sensor
    else:
        target.pop("electric_power_sensor", None)


def _advanced_input(user_input: dict) -> dict:
    """Flatten the collapsible advanced section back to flat option keys.

    Only known advanced keys are returned. Flat keys are accepted for
    programmatic/direct step calls that bypass the form schema (e.g.
    ``async_init`` with ``data=``); real frontend submissions are validated
    against the schema — always nested, never flat.
    """
    values = {}
    nested = user_input.get(ADVANCED_SECTION_KEY)
    if isinstance(nested, dict):
        for key in _ADVANCED_SECTION_KEYS:
            if key in nested:
                values[key] = nested[key]
    for key in _ADVANCED_SECTION_KEYS:
        if key in user_input:
            values[key] = user_input[key]
    return values


async def _test_connection(
    hass, host: str, port: int, unit_id: int = DEFAULT_UNIT_ID
) -> tuple[bool, str | None]:
    """Test Modbus connection to the device.

    Uses HA's async_get_temporary_unit to test the connection without
    a config entry.

    This probe is an explicit exclusion from the integration-internal
    ``ModbusIO`` guarantee: it runs before a config entry exists, obtains
    HA's temporary unit (which HA serializes per connection), performs one
    read, and releases it. No runtime coordinator, data manager or
    integration I/O lock is involved.

    Args:
        hass: Home Assistant instance
        host: Modbus server host
        port: Modbus server port
        unit_id: Modbus unit id (1-247)

    Returns:
        Tuple of (success, error_message)
        - success: True if connection was successful
        - error_message: None if successful, otherwise the error description
    """
    try:
        # Import here to avoid issues during testing without dependencies
        from ..modbus.connection_manager import (
            async_test_connection_with_temporary_unit,
        )

        return await async_test_connection_with_temporary_unit(
            hass, host, port, unit_id
        )
    except Exception as err:
        _LOGGER.debug(f"Connection test failed to {host}:{port}: {err}")
        return False, "cannot_connect"


def _is_valid_host(host: str) -> bool:
    """Validate host as IP address or DNS hostname."""
    if not host or " " in host:
        return False

    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass

    if len(host) > 253:
        return False

    labels = host.split(".")
    for label in labels:
        if not label or not HOSTNAME_PATTERN.match(label):
            return False
        if label.startswith("-") or label.endswith("-"):
            return False

    return True


def _connection_unique_id(host: str, port: int, unit_id: int = DEFAULT_UNIT_ID) -> str:
    """Build the config entry unique_id from connection details.

    The unit id is part of the identity: several units may share one
    host/port (shared Modbus connection), while the same host/port/unit
    triple must map to exactly one entry.
    """
    return f"{host}:{port}:{unit_id}"


def _option_float(options: dict, key: str, default: float) -> float:
    """Return a numeric option as float, falling back to the default."""
    try:
        return float(options.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _advanced_option_fields(options: dict) -> dict:
    """Return the thermal/electrical option fields shared by all flows."""
    fields = {
        vol.Optional(
            CONF_DELTA_T_OFFSET,
            default=_option_float(options, CONF_DELTA_T_OFFSET, DEFAULT_DELTA_T_OFFSET),
        ): vol.All(vol.Coerce(float), vol.Range(min=-5.0, max=5.0)),
        vol.Optional(
            CONF_INPUT_51_SCOPE,
            default=options.get(CONF_INPUT_51_SCOPE, DEFAULT_INPUT_51_SCOPE),
        ): str,
        vol.Optional(
            CONF_ELECTRIC_POWER_SENSOR_SCOPE,
            default=options.get(
                CONF_ELECTRIC_POWER_SENSOR_SCOPE,
                DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE,
            ),
        ): str,
        vol.Optional(
            CONF_BUH_POWER_SENSOR,
            default=options.get(CONF_BUH_POWER_SENSOR, ""),
        ): str,
        vol.Optional(
            CONF_BSH_POWER_SENSOR,
            default=options.get(CONF_BSH_POWER_SENSOR, ""),
        ): str,
        vol.Optional(
            CONF_BSH_POWER,
            default=_option_float(options, CONF_BSH_POWER, DEFAULT_BSH_POWER),
        ): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=20.0)),
    }
    for key in BUH_STAGE_POWER_KEYS:
        fields[
            vol.Optional(
                key,
                default=_option_float(options, key, DEFAULT_BUH_STAGE_POWER),
            )
        ] = vol.All(vol.Coerce(float), vol.Range(min=0.0, max=20.0))
    return fields


def _advanced_section(options: dict, include_imposed_limit: bool = True) -> dict:
    """Return the collapsible advanced-options section for a form schema.

    The section nests its fields under ``ADVANCED_SECTION_KEY`` in the
    submitted input; ``_advanced_input`` flattens them again.
    """
    inner = {
        vol.Optional("demo_mode", default=options.get("demo_mode", False)): bool,
        vol.Optional(
            "electric_power_sensor",
            default=options.get("electric_power_sensor", ""),
        ): str,
    }
    if include_imposed_limit:
        inner[
            vol.Optional(
                CONF_IMPOSED_POWER_LIMIT_MAX,
                default=resolve_imposed_power_limit_max(
                    options.get(
                        CONF_IMPOSED_POWER_LIMIT_MAX,
                        DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                    )
                ),
            )
        ] = vol.All(
            vol.Coerce(float),
            vol.Range(min=1, max=IMPOSED_POWER_LIMIT_CONFIG_MAX),
        )
    inner.update(_advanced_option_fields(options))
    return {
        vol.Required(ADVANCED_SECTION_KEY): section(
            vol.Schema(inner), {"collapsed": True}
        )
    }


def _build_user_schema(
    options: dict,
    host: str = "",
    port: int = DEFAULT_PORT,
    unit_id: int = DEFAULT_UNIT_ID,
) -> vol.Schema:
    """Build the schema for the user step, defaulting from ``options``."""
    fields = {
        vol.Required(CONF_HOST, default=host): str,
        vol.Optional(CONF_PORT, default=port): int,
        vol.Optional(CONF_UNIT_ID, default=unit_id): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=247)
        ),
        vol.Optional(
            "scan_interval",
            default=options.get("scan_interval", NORMAL_SCAN_INTERVAL),
        ): int,
        vol.Optional(
            "slow_scan_interval",
            default=options.get("slow_scan_interval", SLOW_SCAN_INTERVAL),
        ): int,
        vol.Optional(CONF_READ_ONLY, default=options.get(CONF_READ_ONLY, False)): bool,
    }
    fields.update(_advanced_section(options))
    return vol.Schema(fields)


def _build_reauth_schema(
    host: str,
    port: int,
    unit_id: int = DEFAULT_UNIT_ID,
    read_only: bool = False,
    options: dict | None = None,
) -> vol.Schema:
    """Build the schema for the reauth step."""
    options = options or {}
    fields = {
        vol.Required(CONF_HOST, default=host): str,
        vol.Optional(CONF_PORT, default=port): int,
        vol.Optional(CONF_UNIT_ID, default=unit_id): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=247)
        ),
        vol.Optional(
            "scan_interval",
            default=options.get("scan_interval", NORMAL_SCAN_INTERVAL),
        ): int,
        vol.Optional(
            "slow_scan_interval",
            default=options.get("slow_scan_interval", SLOW_SCAN_INTERVAL),
        ): int,
        vol.Optional(CONF_READ_ONLY, default=read_only): bool,
    }
    fields.update(_advanced_section(options, include_imposed_limit=False))
    return vol.Schema(fields)


def _build_reconfigure_schema(
    host: str,
    port: int,
    unit_id: int = DEFAULT_UNIT_ID,
    read_only: bool = False,
    options: dict | None = None,
) -> vol.Schema:
    """Build the schema for the reconfigure step."""
    options = options or {}
    fields = {
        vol.Required(CONF_HOST, default=host): str,
        vol.Optional(CONF_PORT, default=port): int,
        vol.Optional(CONF_UNIT_ID, default=unit_id): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=247)
        ),
        vol.Optional(
            "scan_interval",
            default=options.get("scan_interval", NORMAL_SCAN_INTERVAL),
        ): int,
        vol.Optional(
            "slow_scan_interval",
            default=options.get("slow_scan_interval", SLOW_SCAN_INTERVAL),
        ): int,
        vol.Optional(CONF_READ_ONLY, default=read_only): bool,
    }
    fields.update(_advanced_section(options, include_imposed_limit=False))
    return vol.Schema(fields)


def _validate_advanced_values(values: dict) -> dict:
    """Validate thermal/electrical options; returns HA form errors."""
    errors = {}

    for scope_key in (CONF_INPUT_51_SCOPE, CONF_ELECTRIC_POWER_SENSOR_SCOPE):
        if scope_key in values and values[scope_key] not in ELECTRIC_POWER_SCOPES:
            errors[scope_key] = "invalid_scope"

    if CONF_DELTA_T_OFFSET in values:
        try:
            offset = float(values[CONF_DELTA_T_OFFSET])
        except (TypeError, ValueError):
            errors[CONF_DELTA_T_OFFSET] = "invalid_delta_t_offset"
        else:
            if not -5.0 <= offset <= 5.0:
                errors[CONF_DELTA_T_OFFSET] = "invalid_delta_t_offset"

    numeric_keys = (CONF_BSH_POWER, *BUH_STAGE_POWER_KEYS)
    for key in numeric_keys:
        if key not in values:
            continue
        try:
            power = float(values[key])
        except (TypeError, ValueError):
            errors[key] = "invalid_power"
        else:
            if not 0.0 <= power <= 20.0:
                errors[key] = "invalid_power"

    for key in (
        "electric_power_sensor",
        CONF_BUH_POWER_SENSOR,
        CONF_BSH_POWER_SENSOR,
    ):
        if key in values and not isinstance(values[key], str):
            errors[key] = "invalid_entity_id"

    return errors


def _merge_advanced_options(target: dict, user_input: dict) -> None:
    """Copy thermal/electrical values present in user input into options."""
    for key in (CONF_DELTA_T_OFFSET, CONF_BSH_POWER, *BUH_STAGE_POWER_KEYS):
        if key in user_input:
            target[key] = user_input[key]
    for key in (
        CONF_INPUT_51_SCOPE,
        CONF_ELECTRIC_POWER_SENSOR_SCOPE,
        CONF_BUH_POWER_SENSOR,
        CONF_BSH_POWER_SENSOR,
    ):
        if key not in user_input:
            continue
        value = user_input[key]
        value = value.strip() if isinstance(value, str) else ""
        if value:
            target[key] = value
        else:
            target.pop(key, None)


def _build_fix_schema(host: str, port: int) -> vol.Schema:
    """Build the schema for the connection fix flow."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Optional(CONF_PORT, default=port): int,
        }
    )


def _validate_common_values(
    host: str | None,
    port: int | None,
    scan_interval: int,
    slow_scan_interval: int,
    unit_id: int | None = None,
) -> dict:
    """Validate config/options values and return HA form errors."""
    errors = {}

    if host is not None and not _is_valid_host(host):
        errors[CONF_HOST] = "invalid_host"

    if port is not None and not (1 <= port <= 65535):
        errors[CONF_PORT] = "invalid_port"

    if unit_id is not None and not (1 <= unit_id <= 247):
        errors[CONF_UNIT_ID] = "invalid_unit_id"

    if scan_interval <= 0:
        errors["scan_interval"] = "invalid_scan_interval"

    if slow_scan_interval < scan_interval:
        errors["slow_scan_interval"] = "slow_must_be_gte_scan"

    return errors


def _runtime_manager(entry):
    """Return the coordinator manager of a loaded entry, if available."""
    runtime_data = getattr(entry, "runtime_data", None)
    return getattr(runtime_data, "manager", None)


def _active_write_sessions(entry) -> int:
    """Return the number of running write services for an entry.

    Only real integer counters count; mocks in tests must not make the flow
    think a service is running.
    """
    sessions = getattr(_runtime_manager(entry), "active_write_sessions", 0)
    if isinstance(sessions, bool) or not isinstance(sessions, int):
        return 0
    return sessions


def _apply_read_only_now(entry, enabled: bool) -> bool:
    """Flip the live read-only flags synchronously, if the manager is real."""
    manager = _runtime_manager(entry)
    if not isinstance(getattr(manager, "read_only", None), bool):
        return False
    apply = getattr(manager, "apply_read_only", None)
    if not callable(apply):
        return False
    apply(enabled)
    return True


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Minimaler Config Flow für Daikin Altherma 4 Modbus."""

    VERSION = 2
    MINOR_VERSION = 1

    def _abort_unsupported_temperature_unit(self):
        """Abort the flow when Home Assistant uses Fahrenheit."""
        units = getattr(getattr(self.hass, "config", None), "units", None)
        return self.async_abort(
            reason="unsupported_temperature_unit",
            description_placeholders={
                "temperature_unit": str(getattr(units, "temperature_unit", "°F"))
            },
        )

    async def async_step_user(self, user_input=None):
        """Handle the user step."""
        if is_fahrenheit(getattr(self, "hass", None)):
            return self._abort_unsupported_temperature_unit()

        errors = {}
        data_schema = _build_user_schema({})

        if user_input is not None:
            advanced = _advanced_input(user_input)
            host = user_input.get(CONF_HOST, "").strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            demo_mode = advanced.get("demo_mode", False)
            read_only = bool(user_input.get(CONF_READ_ONLY, False))
            errors = _validate_common_values(
                host=host,
                port=port,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
                unit_id=unit_id,
            )
            errors.update(_validate_advanced_values(advanced))

            # Rebuild the schema from the submitted values so a validation
            # error does not discard what the user entered.
            form_options = {
                **advanced,
                "scan_interval": scan_interval,
                "slow_scan_interval": slow_scan_interval,
                "demo_mode": demo_mode,
                CONF_READ_ONLY: read_only,
            }
            error_schema = _build_user_schema(
                form_options, host=host, port=port, unit_id=unit_id
            )

            if errors:
                return self.async_show_form(
                    step_id="user",
                    data_schema=error_schema,
                    errors=errors,
                    last_step=True,
                )

            # Test connection to device (unless in demo mode)
            if not demo_mode:
                connection_ok, error_key = await _test_connection(
                    self.hass, host, port, unit_id
                )
                if not connection_ok:
                    errors = {CONF_HOST: error_key}
                    return self.async_show_form(
                        step_id="user",
                        data_schema=error_schema,
                        errors=errors,
                        last_step=True,
                    )

            # Set unique ID to prevent duplicate entries for the same device
            await self.async_set_unique_id(_connection_unique_id(host, port, unit_id))
            self._abort_if_unique_id_configured()

            data = {
                CONF_HOST: host,
                CONF_PORT: port,
                CONF_UNIT_ID: unit_id,
            }
            options = {
                "scan_interval": scan_interval,
                "slow_scan_interval": slow_scan_interval,
                "demo_mode": demo_mode,
                CONF_READ_ONLY: bool(user_input.get(CONF_READ_ONLY, False)),
                CONF_IMPOSED_POWER_LIMIT_MAX: resolve_imposed_power_limit_max(
                    advanced.get(
                        CONF_IMPOSED_POWER_LIMIT_MAX,
                        DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                    )
                ),
            }
            _apply_electric_power_sensor(options, advanced)
            _merge_advanced_options(options, advanced)
            return self.async_create_entry(
                title=f"Daikin Altherma 4 ({host})",
                data=data,
                options=options,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
            last_step=True,
        )

    async def async_step_reauth(self, user_input=None):
        """Handle reauthentication when the heat pump connection changes.

        This is triggered when the heat pump is no longer reachable at the
        configured host/port, allowing the user to update the connection details.
        """
        if is_fahrenheit(getattr(self, "hass", None)):
            return self._abort_unsupported_temperature_unit()

        config_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        assert config_entry is not None

        host = entry_data_value(config_entry, "host", "")
        port = entry_data_value(config_entry, "port", 502)
        current_unit_id = entry_data_value(config_entry, "unit_id", DEFAULT_UNIT_ID)
        current_read_only = entry_value(config_entry, CONF_READ_ONLY, False)
        current_options = dict(config_entry.options)

        if user_input is not None:
            advanced = _advanced_input(user_input)
            host = user_input.get(CONF_HOST, "").strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, current_unit_id)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            demo_mode = advanced.get(
                "demo_mode", current_options.get("demo_mode", False)
            )
            read_only = bool(user_input.get(CONF_READ_ONLY, current_read_only))
            enabling_read_only = read_only and not current_read_only
            # Rebuild the schema from the submitted values so a validation
            # error does not discard what the user entered.
            form_options = {
                **current_options,
                **advanced,
                "scan_interval": scan_interval,
                "slow_scan_interval": slow_scan_interval,
                "demo_mode": demo_mode,
                CONF_READ_ONLY: read_only,
            }

            errors = _validate_common_values(
                host=host,
                port=port,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
                unit_id=unit_id,
            )
            errors.update(_validate_advanced_values(advanced))
            # A running write service must not be interrupted halfway.
            if (
                not errors
                and enabling_read_only
                and _active_write_sessions(config_entry) > 0
            ):
                errors[CONF_READ_ONLY] = "read_only_busy"
            if errors:
                return self.async_show_form(
                    step_id="reauth",
                    data_schema=_build_reauth_schema(
                        host, port, unit_id, read_only, form_options
                    ),
                    errors=errors,
                )

            # Test connection (unless in demo mode)
            if not demo_mode:
                connection_ok, error_key = await _test_connection(
                    self.hass, host, port, unit_id
                )
                if not connection_ok:
                    return self.async_show_form(
                        step_id="reauth",
                        data_schema=_build_reauth_schema(
                            host, port, unit_id, read_only, form_options
                        ),
                        errors={CONF_HOST: error_key},
                    )

            # Abort if another config entry already uses this host/port/unit
            # (prevents two entries sharing the same unique_id
            # "host:port:unit_id")
            self._async_abort_entries_match(
                {CONF_HOST: host, CONF_PORT: port, CONF_UNIT_ID: unit_id}
            )

            # Start from the existing options so unknown/future keys survive.
            new_options = current_options
            new_options["scan_interval"] = scan_interval
            new_options["slow_scan_interval"] = slow_scan_interval
            new_options["demo_mode"] = demo_mode
            new_options[CONF_READ_ONLY] = read_only
            new_options[CONF_IMPOSED_POWER_LIMIT_MAX] = resolve_imposed_power_limit_max(
                entry_value(
                    config_entry,
                    CONF_IMPOSED_POWER_LIMIT_MAX,
                    DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                ),
            )
            _apply_electric_power_sensor(new_options, advanced)
            _merge_advanced_options(new_options, advanced)

            # Re-check right before flipping the flag: the connection test
            # above yielded, so a write service may have started meanwhile.
            if enabling_read_only and _active_write_sessions(config_entry) > 0:
                return self.async_show_form(
                    step_id="reauth",
                    data_schema=_build_reauth_schema(
                        host, port, unit_id, read_only, form_options
                    ),
                    errors={CONF_READ_ONLY: "read_only_busy"},
                )

            # data_updates preserves unknown data keys on the entry
            if enabling_read_only:
                # Flip the live flag before the flow yields so a new write
                # service cannot start between the busy check and the reload.
                _apply_read_only_now(config_entry, True)
            return self.async_update_reload_and_abort(
                config_entry,
                unique_id=_connection_unique_id(host, port, unit_id),
                data_updates={
                    CONF_HOST: host,
                    CONF_PORT: port,
                    CONF_UNIT_ID: unit_id,
                },
                options=new_options,
                reason="reauth_successful",
            )

        return self.async_show_form(
            step_id="reauth",
            data_schema=_build_reauth_schema(
                host,
                port,
                current_unit_id,
                current_read_only,
                current_options,
            ),
            errors={},
        )

    async def async_step_reconfigure(self, user_input=None):
        """Handle reconfiguration of connection details.

        This allows the user to update host/port from the integration
        configuration page without needing a reauth trigger.
        """
        if is_fahrenheit(getattr(self, "hass", None)):
            return self._abort_unsupported_temperature_unit()

        reconfigure_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        assert reconfigure_entry is not None

        current_host = entry_data_value(reconfigure_entry, "host", "")
        current_port = entry_data_value(reconfigure_entry, "port", 502)
        current_unit_id = entry_data_value(
            reconfigure_entry, "unit_id", DEFAULT_UNIT_ID
        )
        current_read_only = entry_value(reconfigure_entry, CONF_READ_ONLY, False)
        current_options = dict(reconfigure_entry.options)

        if user_input is not None:
            advanced = _advanced_input(user_input)
            host = user_input.get(CONF_HOST, "").strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, current_unit_id)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            read_only = bool(user_input.get(CONF_READ_ONLY, current_read_only))
            enabling_read_only = read_only and not current_read_only
            demo_mode = advanced.get(
                "demo_mode", current_options.get("demo_mode", False)
            )
            # Rebuild the schema from the submitted values so a validation
            # error does not discard what the user entered.
            form_options = {
                **current_options,
                **advanced,
                "scan_interval": scan_interval,
                "slow_scan_interval": slow_scan_interval,
                "demo_mode": demo_mode,
                CONF_READ_ONLY: read_only,
            }

            errors = _validate_common_values(
                host=host,
                port=port,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
                unit_id=unit_id,
            )
            errors.update(_validate_advanced_values(advanced))
            # A running write service must not be interrupted halfway.
            if (
                not errors
                and enabling_read_only
                and _active_write_sessions(reconfigure_entry) > 0
            ):
                errors[CONF_READ_ONLY] = "read_only_busy"
            if errors:
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_build_reconfigure_schema(
                        host, port, unit_id, read_only, form_options
                    ),
                    errors=errors,
                )

            # Test connection (unless in demo mode)
            if not demo_mode:
                connection_ok, error_key = await _test_connection(
                    self.hass, host, port, unit_id
                )
                if not connection_ok:
                    return self.async_show_form(
                        step_id="reconfigure",
                        data_schema=_build_reconfigure_schema(
                            host, port, unit_id, read_only, form_options
                        ),
                        errors={CONF_HOST: error_key},
                    )

            # Abort if another config entry already uses this host/port/unit
            # (prevents two entries sharing the same unique_id
            # "host:port:unit_id")
            self._async_abort_entries_match(
                {CONF_HOST: host, CONF_PORT: port, CONF_UNIT_ID: unit_id}
            )

            new_options = current_options
            new_options["scan_interval"] = scan_interval
            new_options["slow_scan_interval"] = slow_scan_interval
            new_options["demo_mode"] = demo_mode
            new_options[CONF_READ_ONLY] = read_only
            # No field in this flow: carry the value over (normalized to
            # the default when missing/invalid, like reauth).
            new_options[CONF_IMPOSED_POWER_LIMIT_MAX] = resolve_imposed_power_limit_max(
                entry_value(
                    reconfigure_entry,
                    CONF_IMPOSED_POWER_LIMIT_MAX,
                    DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                )
            )
            _apply_electric_power_sensor(new_options, advanced)
            _merge_advanced_options(new_options, advanced)

            # Re-check right before flipping the flag: the connection test
            # above yielded, so a write service may have started meanwhile.
            if enabling_read_only and _active_write_sessions(reconfigure_entry) > 0:
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_build_reconfigure_schema(
                        host, port, unit_id, read_only, form_options
                    ),
                    errors={CONF_READ_ONLY: "read_only_busy"},
                )

            # data_updates preserves unknown data keys on the entry
            if enabling_read_only:
                # Flip the live flag before the flow yields so a new write
                # service cannot start between the busy check and the reload.
                _apply_read_only_now(reconfigure_entry, True)
            return self.async_update_reload_and_abort(
                reconfigure_entry,
                unique_id=_connection_unique_id(host, port, unit_id),
                data_updates={
                    CONF_HOST: host,
                    CONF_PORT: port,
                    CONF_UNIT_ID: unit_id,
                },
                options=new_options,
                reason="reconfigure_successful",
            )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_reconfigure_schema(
                current_host,
                current_port,
                current_unit_id,
                current_read_only,
                current_options,
            ),
            errors={},
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        """Get the options flow for this handler."""
        return OptionsFlow(config_entry)


class OptionsFlow(config_entries.OptionsFlow):
    """Options flow for Daikin Altherma 4 Modbus."""

    def __init__(self, config_entry):
        """Initialize options flow."""
        self._config_entry = config_entry

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        errors = {}
        _LOGGER.debug(f"OptionsFlow step_init. User input: {user_input}")
        current_read_only = entry_value(self._config_entry, CONF_READ_ONLY, False)
        current_options = dict(self._config_entry.options)
        # Display defaults follow entry_value precedence (options, then
        # data) so values stored only in data still show in the form.
        effective_options = {
            **dict(getattr(self._config_entry, "data", {}) or {}),
            **current_options,
        }
        form_options = effective_options

        if user_input is not None:
            advanced = _advanced_input(user_input)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            requested_read_only = bool(
                user_input.get(CONF_READ_ONLY, current_read_only)
            )
            enabling_read_only = requested_read_only and not current_read_only
            demo_mode = advanced.get(
                "demo_mode", effective_options.get("demo_mode", False)
            )
            # Rebuild the schema from the submitted values so a validation
            # error does not discard what the user entered.
            form_options = {
                **effective_options,
                **advanced,
                "scan_interval": scan_interval,
                "slow_scan_interval": slow_scan_interval,
                "demo_mode": demo_mode,
                CONF_READ_ONLY: requested_read_only,
            }
            errors = _validate_common_values(
                host=None,
                port=None,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
            )
            errors.update(_validate_advanced_values(advanced))

            # A running write service must not be interrupted halfway.
            if (
                not errors
                and enabling_read_only
                and _active_write_sessions(self._config_entry) > 0
            ):
                errors[CONF_READ_ONLY] = "read_only_busy"

            # If no errors, proceed with update
            if not errors:
                options_data = current_options
                options_data["scan_interval"] = scan_interval
                options_data["slow_scan_interval"] = slow_scan_interval
                options_data["demo_mode"] = demo_mode
                options_data[CONF_READ_ONLY] = requested_read_only
                options_data[CONF_IMPOSED_POWER_LIMIT_MAX] = (
                    resolve_imposed_power_limit_max(
                        advanced.get(
                            CONF_IMPOSED_POWER_LIMIT_MAX,
                            entry_value(
                                self._config_entry,
                                CONF_IMPOSED_POWER_LIMIT_MAX,
                                DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                            ),
                        )
                    )
                )
                _apply_electric_power_sensor(options_data, advanced)
                _merge_advanced_options(options_data, advanced)

                # Flip the live flag synchronously before the flow yields so
                # no new write service can start while the options are saved.
                applied = False
                if enabling_read_only:
                    applied = _apply_read_only_now(self._config_entry, True)

                _LOGGER.debug("Updating config entry options: %s", options_data)
                try:
                    return self.async_create_entry(title="", data=options_data)
                except Exception:
                    if applied:
                        _apply_read_only_now(self._config_entry, False)
                    raise

        # Get current values (or the submitted values after a validation error)
        current_scan_interval = form_options.get(
            "scan_interval", NORMAL_SCAN_INTERVAL
        )
        current_slow_scan_interval = form_options.get(
            "slow_scan_interval", SLOW_SCAN_INTERVAL
        )

        _LOGGER.debug(
            "OptionsFlow showing form. Current values: scan_interval=%s, "
            "slow_scan_interval=%s, electric_power_sensor='%s', demo_mode=%s, "
            "read_only=%s",
            current_scan_interval,
            current_slow_scan_interval,
            form_options.get("electric_power_sensor", ""),
            form_options.get("demo_mode", False),
            current_read_only,
        )

        fields = {
            vol.Optional("scan_interval", default=current_scan_interval): int,
            vol.Optional("slow_scan_interval", default=current_slow_scan_interval): int,
            vol.Optional(
                CONF_READ_ONLY,
                default=form_options.get(CONF_READ_ONLY, current_read_only),
            ): bool,
        }
        fields.update(_advanced_section(form_options))
        data_schema = vol.Schema(fields)

        return self.async_show_form(
            step_id="init",
            data_schema=data_schema,
            errors=errors,
            last_step=True,
        )
