import ipaddress
import logging
import re

import voluptuous as vol
from homeassistant import config_entries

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
    CONF_IMPOSED_POWER_LIMIT_MAX,
    CONF_READ_ONLY,
    CONF_UNIT_ID,
    DEFAULT_IMPOSED_POWER_LIMIT_MAX,
    DEFAULT_UNIT_ID,
    DOMAIN,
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


def _build_reauth_schema(
    host: str,
    port: int,
    unit_id: int = DEFAULT_UNIT_ID,
    read_only: bool = False,
) -> vol.Schema:
    """Build the schema for the reauth step."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Optional(CONF_PORT, default=port): int,
            vol.Optional(CONF_UNIT_ID, default=unit_id): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=247)
            ),
            vol.Optional("scan_interval", default=NORMAL_SCAN_INTERVAL): int,
            vol.Optional("slow_scan_interval", default=SLOW_SCAN_INTERVAL): int,
            vol.Optional("electric_power_sensor"): str,
            vol.Optional("demo_mode", default=False): bool,
            vol.Optional(CONF_READ_ONLY, default=read_only): bool,
        }
    )


def _build_reconfigure_schema(
    host: str,
    port: int,
    unit_id: int = DEFAULT_UNIT_ID,
    read_only: bool = False,
) -> vol.Schema:
    """Build the schema for the reconfigure step."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Optional(CONF_PORT, default=port): int,
            vol.Optional(CONF_UNIT_ID, default=unit_id): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=247)
            ),
            vol.Optional("scan_interval", default=NORMAL_SCAN_INTERVAL): int,
            vol.Optional("slow_scan_interval", default=SLOW_SCAN_INTERVAL): int,
            vol.Optional("electric_power_sensor"): str,
            vol.Optional("demo_mode", default=False): bool,
            vol.Optional(CONF_READ_ONLY, default=read_only): bool,
        }
    )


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
        data_schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=""): str,
                vol.Optional(CONF_PORT, default=DEFAULT_PORT): int,
                vol.Optional(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=247)
                ),
                vol.Optional("scan_interval", default=NORMAL_SCAN_INTERVAL): int,
                vol.Optional("slow_scan_interval", default=SLOW_SCAN_INTERVAL): int,
                vol.Optional("electric_power_sensor"): str,
                vol.Optional("demo_mode", default=False): bool,
                vol.Optional(CONF_READ_ONLY, default=False): bool,
                vol.Optional(
                    CONF_IMPOSED_POWER_LIMIT_MAX,
                    default=DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                ): vol.All(
                    vol.Coerce(float),
                    vol.Range(min=1, max=IMPOSED_POWER_LIMIT_CONFIG_MAX),
                ),
            }
        )

        if user_input is not None:
            host = user_input.get(CONF_HOST, "").strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            errors = _validate_common_values(
                host=host,
                port=port,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
                unit_id=unit_id,
            )
            if errors:
                return self.async_show_form(
                    step_id="user",
                    data_schema=data_schema,
                    errors=errors,
                    last_step=True,
                )

            # Test connection to device (unless in demo mode)
            demo_mode = user_input.get("demo_mode", False)
            if not demo_mode:
                connection_ok, error_key = await _test_connection(
                    self.hass, host, port, unit_id
                )
                if not connection_ok:
                    errors = {CONF_HOST: error_key}
                    return self.async_show_form(
                        step_id="user",
                        data_schema=data_schema,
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
                    user_input.get(
                        CONF_IMPOSED_POWER_LIMIT_MAX,
                        DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                    )
                ),
            }
            electric_power_sensor = user_input.get("electric_power_sensor", "").strip()
            if electric_power_sensor:
                options["electric_power_sensor"] = electric_power_sensor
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

        if user_input is not None:
            host = user_input.get(CONF_HOST, "").strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, current_unit_id)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            demo_mode = user_input.get("demo_mode", False)
            read_only = bool(user_input.get(CONF_READ_ONLY, current_read_only))
            enabling_read_only = read_only and not current_read_only

            errors = _validate_common_values(
                host=host,
                port=port,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
                unit_id=unit_id,
            )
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
                    data_schema=_build_reauth_schema(host, port, unit_id, read_only),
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
                            host, port, unit_id, read_only
                        ),
                        errors={CONF_HOST: error_key},
                    )

            # Abort if another config entry already uses this host/port/unit
            # (prevents two entries sharing the same unique_id
            # "host:port:unit_id")
            self._async_abort_entries_match(
                {CONF_HOST: host, CONF_PORT: port, CONF_UNIT_ID: unit_id}
            )

            new_options = {
                "scan_interval": scan_interval,
                "slow_scan_interval": slow_scan_interval,
                "demo_mode": demo_mode,
                CONF_READ_ONLY: read_only,
                CONF_IMPOSED_POWER_LIMIT_MAX: resolve_imposed_power_limit_max(
                    entry_value(
                        config_entry,
                        CONF_IMPOSED_POWER_LIMIT_MAX,
                        DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                    ),
                ),
            }
            electric_power_sensor = user_input.get("electric_power_sensor", "").strip()
            if electric_power_sensor:
                new_options["electric_power_sensor"] = electric_power_sensor

            # Re-check right before flipping the flag: the connection test
            # above yielded, so a write service may have started meanwhile.
            if enabling_read_only and _active_write_sessions(config_entry) > 0:
                return self.async_show_form(
                    step_id="reauth",
                    data_schema=_build_reauth_schema(host, port, unit_id, read_only),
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
                host, port, current_unit_id, current_read_only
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

        if user_input is not None:
            host = user_input.get(CONF_HOST, "").strip()
            port = user_input.get(CONF_PORT, DEFAULT_PORT)
            unit_id = user_input.get(CONF_UNIT_ID, current_unit_id)
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            read_only = bool(user_input.get(CONF_READ_ONLY, current_read_only))
            enabling_read_only = read_only and not current_read_only

            errors = _validate_common_values(
                host=host,
                port=port,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
                unit_id=unit_id,
            )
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
                        host, port, unit_id, read_only
                    ),
                    errors=errors,
                )

            # Test connection (unless in demo mode)
            demo_mode = user_input.get("demo_mode", False)
            if not demo_mode:
                connection_ok, error_key = await _test_connection(
                    self.hass, host, port, unit_id
                )
                if not connection_ok:
                    return self.async_show_form(
                        step_id="reconfigure",
                        data_schema=_build_reconfigure_schema(
                            host, port, unit_id, read_only
                        ),
                        errors={CONF_HOST: error_key},
                    )

            # Abort if another config entry already uses this host/port/unit
            # (prevents two entries sharing the same unique_id
            # "host:port:unit_id")
            self._async_abort_entries_match(
                {CONF_HOST: host, CONF_PORT: port, CONF_UNIT_ID: unit_id}
            )

            new_options = dict(reconfigure_entry.options)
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
            electric_power_sensor = user_input.get("electric_power_sensor", "").strip()
            if electric_power_sensor:
                new_options["electric_power_sensor"] = electric_power_sensor

            # Re-check right before flipping the flag: the connection test
            # above yielded, so a write service may have started meanwhile.
            if enabling_read_only and _active_write_sessions(reconfigure_entry) > 0:
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_build_reconfigure_schema(
                        host, port, unit_id, read_only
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
                current_host, current_port, current_unit_id, current_read_only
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

        if user_input is not None:
            scan_interval = user_input.get("scan_interval", NORMAL_SCAN_INTERVAL)
            slow_scan_interval = user_input.get(
                "slow_scan_interval", SLOW_SCAN_INTERVAL
            )
            requested_read_only = bool(
                user_input.get(CONF_READ_ONLY, current_read_only)
            )
            enabling_read_only = requested_read_only and not current_read_only
            errors = _validate_common_values(
                host=None,
                port=None,
                scan_interval=scan_interval,
                slow_scan_interval=slow_scan_interval,
            )

            # A running write service must not be interrupted halfway.
            if (
                not errors
                and enabling_read_only
                and _active_write_sessions(self._config_entry) > 0
            ):
                errors[CONF_READ_ONLY] = "read_only_busy"

            # If no errors, proceed with update
            if not errors:
                electric_power_sensor = user_input.get(
                    "electric_power_sensor", ""
                ).strip()
                options_data = {
                    "scan_interval": scan_interval,
                    "slow_scan_interval": slow_scan_interval,
                    "demo_mode": user_input.get("demo_mode", False),
                    CONF_READ_ONLY: requested_read_only,
                    CONF_IMPOSED_POWER_LIMIT_MAX: resolve_imposed_power_limit_max(
                        user_input.get(
                            CONF_IMPOSED_POWER_LIMIT_MAX,
                            entry_value(
                                self._config_entry,
                                CONF_IMPOSED_POWER_LIMIT_MAX,
                                DEFAULT_IMPOSED_POWER_LIMIT_MAX,
                            ),
                        )
                    ),
                }
                if electric_power_sensor:
                    options_data["electric_power_sensor"] = electric_power_sensor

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

        # Get current values
        current_scan_interval = entry_value(
            self._config_entry, "scan_interval", NORMAL_SCAN_INTERVAL
        )
        current_slow_scan_interval = entry_value(
            self._config_entry, "slow_scan_interval", SLOW_SCAN_INTERVAL
        )
        current_electric_power_sensor = entry_value(
            self._config_entry, "electric_power_sensor", ""
        )
        current_demo_mode = entry_value(self._config_entry, "demo_mode", False)
        # Sanitize like everywhere else: an invalid stored value must
        # show the resolved default as the form default, not fail only
        # on submit.
        current_imposed_limit_max = resolve_imposed_power_limit_max(
            entry_value(
                self._config_entry,
                CONF_IMPOSED_POWER_LIMIT_MAX,
                DEFAULT_IMPOSED_POWER_LIMIT_MAX,
            )
        )

        _LOGGER.debug(
            "OptionsFlow showing form. Current values: scan_interval=%s, "
            "slow_scan_interval=%s, electric_power_sensor='%s', demo_mode=%s, "
            "read_only=%s",
            current_scan_interval,
            current_slow_scan_interval,
            current_electric_power_sensor,
            current_demo_mode,
            current_read_only,
        )

        data_schema = vol.Schema(
            {
                vol.Optional("scan_interval", default=current_scan_interval): int,
                vol.Optional(
                    "slow_scan_interval", default=current_slow_scan_interval
                ): int,
                vol.Optional(
                    "electric_power_sensor", default=current_electric_power_sensor
                ): str,
                vol.Optional("demo_mode", default=current_demo_mode): bool,
                vol.Optional(CONF_READ_ONLY, default=current_read_only): bool,
                vol.Optional(
                    CONF_IMPOSED_POWER_LIMIT_MAX,
                    default=current_imposed_limit_max,
                ): vol.All(
                    vol.Coerce(float),
                    vol.Range(min=1, max=IMPOSED_POWER_LIMIT_CONFIG_MAX),
                ),
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=data_schema,
            errors=errors,
            last_step=True,
        )
