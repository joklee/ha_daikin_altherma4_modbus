import logging

from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady

from .config_flow import ConfigFlow as ConfigFlow
from .core.const import (
    CONF_HOST,
    CONF_IMPOSED_POWER_LIMIT_MAX,
    CONF_PORT,
    CONF_READ_ONLY,
    CONF_UNIT_ID,
    DEFAULT_IMPOSED_POWER_LIMIT_MAX,
    DEFAULT_UNIT_ID,
    DOMAIN,
    NORMAL_SCAN_INTERVAL,
    SLOW_SCAN_INTERVAL,
    resolve_imposed_power_limit_max,
)
from .integration.config_entry_utils import entry_data_value, entry_value
from .integration.coordinator_manager import CoordinatorManager, UnifiedCoordinator
from .integration.repair import (
    async_create_connection_issue,
    async_create_unsupported_temperature_unit_issue,
    async_delete_connection_issue,
    async_delete_unsupported_temperature_unit_issue,
)
from .integration.runtime_data import RuntimeData
from .integration.services import (
    async_cancel_single_heatup,
    async_recover_dhw_single_heatup,
    register_services,
)
from .integration.units import is_fahrenheit

_LOGGER = logging.getLogger(__name__)


async def _async_options_updated(hass, entry) -> None:
    """Apply options that can change at runtime without a reload.

    Read-only mode is enforced inside the data managers, so it can be
    toggled live. Other options still take effect on the next reload.
    """
    runtime_data = getattr(entry, "runtime_data", None)
    if runtime_data is None:
        return
    manager = getattr(runtime_data, "manager", None)
    if manager is None:
        return

    # The imposed-power-limit maximum is baked into the number entity at
    # setup, so a changed value needs a reload; remember the applied
    # value on the manager to detect the change (absent on managers
    # created before this option existed -> just record it, no reload).
    new_imposed_max = resolve_imposed_power_limit_max(
        entry_value(
            entry,
            CONF_IMPOSED_POWER_LIMIT_MAX,
            DEFAULT_IMPOSED_POWER_LIMIT_MAX,
        )
    )
    previous_imposed_max = getattr(manager, "imposed_power_limit_max", None)
    if previous_imposed_max is None:
        # No applied value recorded yet (manager predates this option or
        # test fake): record without reloading. The value is only
        # overwritten after a successful reload below, so a failed
        # reload leaves manager and entity consistent (old value) and
        # the next options update retries.
        manager.imposed_power_limit_max = new_imposed_max

    read_only = bool(entry_value(entry, CONF_READ_ONLY, False))
    was_read_only = bool(getattr(manager, "read_only", False))
    await manager.set_read_only(read_only)
    if read_only:
        # A running heat-up cannot restore the device state without writes.
        # Stop it locally; its cleanup skips writes while read-only is on and
        # keeps the persisted recovery state for a later cleanup.
        await async_cancel_single_heatup(entry.entry_id)
    elif was_read_only:
        # Restore or resume a DHW run that was deferred while read-only was
        # active. Recovery is idempotent and keeps its state on failure.
        try:
            await async_recover_dhw_single_heatup(hass, entry)
        except Exception as err:
            _LOGGER.warning(
                "Could not recover DHW single heat-up state for entry %s "
                "after disabling read-only: %s",
                entry.entry_id,
                err,
            )

    if previous_imposed_max is not None and new_imposed_max != previous_imposed_max:
        _LOGGER.debug(
            "Imposed power limit max changed (%s -> %s kW); reloading entry %s",
            previous_imposed_max,
            new_imposed_max,
            entry.entry_id,
        )
        try:
            reloaded = await hass.config_entries.async_reload(entry.entry_id)
        # Keep the old value on failure; the next options update retries.
        except Exception as err:
            _LOGGER.warning(
                "Reload after imposed power limit max change failed for entry %s: %s",
                entry.entry_id,
                err,
            )
            reloaded = False
        if reloaded:
            manager.imposed_power_limit_max = new_imposed_max
        else:
            _LOGGER.warning(
                "Imposed power limit max for entry %s stays at %s kW "
                "until a reload succeeds (new option value: %s kW)",
                entry.entry_id,
                previous_imposed_max,
                new_imposed_max,
            )


async def async_migrate_entry(hass, entry) -> bool:
    """Migrate a stored config entry to a newer version.

    Version 2 introduces the Modbus unit id (``unit_id``) to the entry
    ``data`` and includes it in the ``unique_id`` (``host:port:unit_id``).
    Old version-1 entries receive the default unit id (1) while every
    other value is preserved, so no reconfiguration is required.
    The function is idempotent: calling it again on an already-migrated
    entry is a no-op.
    """
    if entry.version < 2:
        data = {**entry.data}
        data.setdefault(CONF_UNIT_ID, DEFAULT_UNIT_ID)
        updates: dict = {"data": data, "version": 2}
        # Rewrite old-style unique_ids ("host:port") so the same triple
        # keeps matching after the scheme change. Anything else (already
        # new-style, None, custom) is left untouched.
        host = data.get(CONF_HOST)
        port = data.get(CONF_PORT)
        if (
            host is not None
            and port is not None
            and entry.unique_id == f"{host}:{port}"
        ):
            updates["unique_id"] = f"{host}:{port}:{data[CONF_UNIT_ID]}"
        hass.config_entries.async_update_entry(entry, **updates)

    # ``True`` is a valid result on every Home Assistant version supported
    # by this release (2026.11+ also accepts ``None``).
    return True


def _has_other_entry_for_endpoint(
    hass, current_entry_id: str, host: str, port: int
) -> bool:
    """Return True if another loaded entry uses the same host/port."""
    domain_entries = hass.config_entries.async_entries(DOMAIN)
    for entry in domain_entries:
        if entry.entry_id == current_entry_id:
            continue
        if hasattr(entry, "runtime_data") and entry.runtime_data:
            manager = entry.runtime_data.manager
            if manager and manager.host == host and manager.port == port:
                return True
    return False


async def async_setup_entry(hass, entry) -> bool:
    """Set up config entry and roll back resources on partial failure."""
    # The integration writes raw Celsius register values (including
    # temperature deltas, which Home Assistant cannot convert), so refuse to
    # start under a Fahrenheit unit system instead of silently writing
    # mis-scaled values to the heat pump.
    if is_fahrenheit(hass):
        async_create_unsupported_temperature_unit_issue(hass, entry)
        _LOGGER.error(
            "Cannot set up %s: the integration requires the metric unit "
            "system (°C), Home Assistant is configured for %s",
            entry.title,
            hass.config.units.temperature_unit,
        )
        raise ConfigEntryError(
            "Daikin Altherma 4 requires the metric unit system (°C); "
            "Fahrenheit is not supported"
        )
    async_delete_unsupported_temperature_unit_issue(hass, entry)

    host = entry_data_value(entry, "host", "")
    port = entry_data_value(entry, "port", 502)
    scan_interval = entry_value(entry, "scan_interval", NORMAL_SCAN_INTERVAL)
    slow_scan_interval = entry_value(entry, "slow_scan_interval", SLOW_SCAN_INTERVAL)
    demo_mode = entry_value(entry, "demo_mode", False)
    read_only = bool(entry_value(entry, CONF_READ_ONLY, False))

    # Test connection before setting up (unless in demo mode)
    if not demo_mode:
        _LOGGER.debug(f"Testing connection during setup to {host}:{port}")
        unit_id = entry_data_value(entry, CONF_UNIT_ID, DEFAULT_UNIT_ID)
        try:
            # Local import: same helper the config/repair flows use, so the
            # real-HA tests can stub one seam (config_flow._test_connection).
            from .integration.config_flow import _test_connection

            connection_ok, _error_key = await _test_connection(
                hass, host, port, unit_id
            )
            if not connection_ok:
                _LOGGER.error(f"Cannot connect to {host}:{port} during setup")
                async_create_connection_issue(
                    hass, entry, f"Cannot connect to {host}:{port}"
                )
                raise ConfigEntryNotReady(f"Cannot connect to {host}:{port}")
            _LOGGER.debug(f"Connection test successful during setup to {host}:{port}")
        except ConfigEntryNotReady:
            raise
        except Exception as err:
            _LOGGER.error(
                f"Connection test failed during setup to {host}:{port}: {err}"
            )
            async_create_connection_issue(
                hass, entry, f"Connection failed to {host}:{port}"
            )
            raise ConfigEntryNotReady(f"Connection failed to {host}:{port}") from err
    unit_id = entry_data_value(entry, CONF_UNIT_ID, DEFAULT_UNIT_ID)

    manager = CoordinatorManager(
        hass,
        host,
        port,
        scan_interval,
        slow_scan_interval,
        demo_mode,
        entry,
        unit_id,
        read_only=read_only,
    )
    # Record the applied imposed-power-limit maximum so a later options
    # change can be detected (and reloaded) by _async_options_updated.
    manager.imposed_power_limit_max = resolve_imposed_power_limit_max(
        entry_value(
            entry,
            CONF_IMPOSED_POWER_LIMIT_MAX,
            DEFAULT_IMPOSED_POWER_LIMIT_MAX,
        )
    )
    normal_coordinator = manager.get_coordinator("normal")
    slow_coordinator = manager.get_coordinator("slow")
    unified_coordinator = UnifiedCoordinator(
        hass,
        manager,
        normal_coordinator,
        slow_coordinator,
    )
    platforms = ["sensor", "binary_sensor", "number", "select", "climate", "switch"]
    stored_entry = False

    try:
        await unified_coordinator.async_setup()
        await manager.async_setup()

        _LOGGER.debug(
            "Unified coordinator initialized with %d data points",
            len(unified_coordinator.data),
        )

        hass.data.setdefault(DOMAIN, {})

        # Store runtime data in ConfigEntry.runtime_data
        entry.runtime_data = RuntimeData(
            coordinator=unified_coordinator,
            normal_coordinator=normal_coordinator,
            slow_coordinator=slow_coordinator,
            manager=manager,
        )

        # Keep minimal data in hass.data for backward compatibility during transition
        hass.data[DOMAIN][entry.entry_id] = {
            "runtime_data": entry.runtime_data,
        }
        stored_entry = True

        # Apply runtime-toggleable options (read-only mode) without a reload.
        # Fake entries in unit tests may not implement the listener API.
        if hasattr(entry, "add_update_listener") and hasattr(entry, "async_on_unload"):
            entry.async_on_unload(entry.add_update_listener(_async_options_updated))

        await hass.config_entries.async_forward_entry_setups(entry, platforms)

        # Register integration services
        register_services(hass)

        # Clean up or resume a DHW single heat-up that was interrupted by a
        # Home Assistant restart. Never block setup on recovery problems.
        try:
            await async_recover_dhw_single_heatup(hass, entry)
        except Exception as err:
            _LOGGER.warning(
                "Could not recover DHW single heat-up state for entry %s: %s",
                entry.entry_id,
                err,
            )

        # Connection is healthy - delete any existing connection repair issue
        async_delete_connection_issue(hass, entry)
    except Exception as err:
        _LOGGER.error("Failed to set up entry %s: %s", entry.entry_id, err)

        domain_data = hass.data.get(DOMAIN, {})
        shared_endpoint_in_use = _has_other_entry_for_endpoint(
            hass, entry.entry_id, host, port
        )

        if stored_entry:
            domain_data.pop(entry.entry_id, None)

        if hasattr(unified_coordinator, "async_shutdown"):
            try:
                await unified_coordinator.async_shutdown()
            except Exception as shutdown_err:
                _LOGGER.debug(
                    "Failed shutting down unified coordinator after setup failure: %s",
                    shutdown_err,
                )

        try:
            await manager.async_shutdown(disconnect_clients=not shared_endpoint_in_use)
        except Exception as shutdown_err:
            _LOGGER.debug(
                "Failed shutting down manager after setup failure: %s", shutdown_err
            )

        if not domain_data and DOMAIN in hass.data:
            hass.data.pop(DOMAIN, None)

        raise ConfigEntryNotReady(f"Failed to set up entry: {err}") from err

    # ``True`` remains a valid result on Home Assistant 2026.11 (which also
    # accepts ``None``) and keeps older test runtimes happy.
    return True


async def async_unload_entry(hass, entry) -> bool:
    """Handle config entry unload and close connections before HA restart."""
    _LOGGER.info("Unloading entry %s - closing Modbus connections", entry.entry_id)

    # Get runtime data from config entry
    runtime_data = getattr(entry, "runtime_data", None)
    if not runtime_data:
        _LOGGER.warning("No runtime data found for entry %s", entry.entry_id)
        return False

    unified_coordinator = runtime_data.coordinator
    manager = runtime_data.manager

    # Stop any running DHW single heat-up first so no write targets a
    # torn-down device after this point.
    await async_cancel_single_heatup(entry.entry_id)

    platforms = ["sensor", "binary_sensor", "number", "select", "climate", "switch"]
    await hass.config_entries.async_unload_platforms_or_raise(entry, platforms)

    if unified_coordinator and hasattr(unified_coordinator, "async_shutdown"):
        try:
            await unified_coordinator.async_shutdown()
        except Exception as shutdown_err:
            _LOGGER.debug(
                "Failed shutting down unified coordinator during unload: %s",
                shutdown_err,
            )

    host = entry_data_value(entry, "host", "")
    port = entry_data_value(entry, "port", 502)
    shared_endpoint_in_use = _has_other_entry_for_endpoint(
        hass, entry.entry_id, host, port
    )

    if manager:
        try:
            await manager.async_shutdown(disconnect_clients=not shared_endpoint_in_use)
        except Exception as shutdown_err:
            _LOGGER.debug(
                "Failed shutting down manager during unload: %s", shutdown_err
            )

    # Clean up hass.data
    domain_data = hass.data.get(DOMAIN, {})
    domain_data.pop(entry.entry_id, None)
    if not domain_data and DOMAIN in hass.data:
        hass.data.pop(DOMAIN, None)

    _LOGGER.info("Successfully unloaded entry %s", entry.entry_id)

    return True
