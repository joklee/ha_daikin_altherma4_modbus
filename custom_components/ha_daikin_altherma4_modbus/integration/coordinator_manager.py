"""Coordinator manager to handle multiple coordinators with different intervals."""

import asyncio
import logging
from typing import Any

from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from ..core.const import DOMAIN
from ..core.data_manager import ModbusDataManager
from ..modbus.io import ModbusIO
from ..modbus.io_broker import ModbusIOBroker
from .coordinator import DaikinAlthermaNormalCoordinator, DaikinAlthermaSlowCoordinator

_LOGGER = logging.getLogger(__name__)

# Aggregated device health. ``ok`` means every poll group is readable,
# ``degraded`` means the link or at least one poll group still works but
# others fail, and ``unreachable`` means nothing answers.
DEVICE_STATUS_OK = "ok"
DEVICE_STATUS_DEGRADED = "degraded"
DEVICE_STATUS_UNREACHABLE = "unreachable"


class CoordinatorManager:
    """Manages multiple coordinators and ensures they run independently."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        port: int,
        normal_interval: int = 10,
        slow_interval: int = 600,
        demo_mode: bool = False,
        entry=None,
        unit_id: int | None = None,
        read_only: bool = False,
    ):
        """Initialize the coordinator manager."""
        self.hass = hass
        self.host = host
        self.port = port
        self.demo_mode = demo_mode
        self.entry = entry
        self.unit_id = unit_id
        self.read_only = bool(read_only)
        self._active_write_sessions = 0

        # One I/O lock for the whole integration. Every regular physical
        # request (polls, writes, read-backs, reconnect, diagnostics) runs
        # through this primitive. Both data managers receive this exact
        # instance; they never create their own lock.
        self.io = ModbusIO()

        normal_data_manager = ModbusDataManager(
            host, port, self.io, demo_mode, hass, entry, unit_id, self.read_only
        )
        slow_data_manager = ModbusDataManager(
            host, port, self.io, demo_mode, hass, entry, unit_id, self.read_only
        )
        self.normal_data_manager = normal_data_manager
        self.slow_data_manager = slow_data_manager

        # Create coordinators over the manager-owned data managers.
        self.normal_coordinator = DaikinAlthermaNormalCoordinator(
            hass,
            normal_data_manager,
            normal_interval,
        )
        self.slow_coordinator = DaikinAlthermaSlowCoordinator(
            hass,
            slow_data_manager,
            slow_interval,
        )

        # Cross-data-manager compositions (reconnect, diagnostics, shutdown)
        # run inside one explicit transaction owned by the broker.
        self.broker = ModbusIOBroker(self.io, normal_data_manager, slow_data_manager)

        self.coordinators = {
            "normal": self.normal_coordinator,
            "slow": self.slow_coordinator,
        }

    @property
    def active_write_sessions(self) -> int:
        """Return the number of write services currently running."""
        return self._active_write_sessions

    def begin_write_session(self) -> None:
        """Mark the start of a write service.

        Read-only activation is refused while at least one session is
        active, so a multi-step service is never interrupted halfway.
        """
        self._active_write_sessions += 1

    def end_write_session(self) -> None:
        """Mark the end of a write service."""
        if self._active_write_sessions > 0:
            self._active_write_sessions -= 1

    def apply_read_only(self, enabled: bool) -> None:
        """Set the read-only flags without waiting for I/O.

        Config flows call this synchronously after their busy check so the
        flags change before the flow yields control again. That closes the
        window in which a new write service could start.
        """
        enabled = bool(enabled)
        changed = self.read_only != enabled
        self.read_only = enabled
        for coordinator in self.coordinators.values():
            data_manager = getattr(coordinator, "data_manager", None)
            if data_manager is not None:
                data_manager.read_only = enabled
        if changed:
            _LOGGER.info(
                "Read-only mode %s for %s:%s",
                "enabled" if enabled else "disabled",
                self.host,
                self.port,
            )

    async def set_read_only(self, enabled: bool) -> None:
        """Apply read-only mode and drain in-flight single writes.

        The flags are flipped synchronously first. When enabling, the shared
        I/O lock is then acquired and released as a barrier: any write that
        started before the toggle has finished, and any write still waiting
        for the lock rejects on its check inside the lock.
        """
        enabled = bool(enabled)
        self.apply_read_only(enabled)
        if enabled:
            # Let the data managers drain the shared I/O lock. They own the
            # transport primitive; the manager only owns and injects the IO.
            for coordinator in self.coordinators.values():
                data_manager = getattr(coordinator, "data_manager", None)
                drain = getattr(data_manager, "wait_for_pending_writes", None)
                if callable(drain):
                    await drain()

    async def async_setup(self):
        """Set up all coordinators using the normal DataUpdateCoordinator lifecycle."""
        _LOGGER.info("Setting up CoordinatorManager")

        for name, coordinator in self.coordinators.items():
            await coordinator.async_config_entry_first_refresh()
            _LOGGER.info("%s coordinator first refresh completed", name)

        _LOGGER.info("CoordinatorManager setup completed")

    async def async_shutdown(self, disconnect_clients: bool = True):
        """Shutdown all coordinators and disconnect underlying clients."""
        _LOGGER.info("Shutting down CoordinatorManager")

        for name, coordinator in self.coordinators.items():
            try:
                if hasattr(coordinator, "async_shutdown"):
                    await coordinator.async_shutdown()
                _LOGGER.info("%s coordinator shutdown completed", name)
            except Exception as e:
                _LOGGER.warning("%s coordinator shutdown failed: %s", name, e)

        # Both transports are disconnected inside one shared transaction.
        try:
            await self.broker.shutdown(disconnect_clients)
        except Exception as e:
            _LOGGER.warning("Modbus shutdown failed: %s", e)

    def get_coordinator(self, coordinator_type: str):
        """Get a specific coordinator by type."""
        return self.coordinators.get(coordinator_type)

    @staticmethod
    def _data_manager_of(coordinator) -> Any | None:
        """Return a coordinator's data manager, if any."""
        return getattr(coordinator, "data_manager", None)

    @staticmethod
    def _latest(*values: float | None) -> float | None:
        """Return the newest timestamp, ignoring unset ones."""
        valid = [value for value in values if value is not None]
        return max(valid) if valid else None

    @property
    def connection_active(self) -> bool:
        """Whether any coordinator currently holds a connected client.

        This is shared-link state, not device health: the link can be up
        while the device stops answering. Prefer :meth:`device_reachable`
        as the user-facing health metric.
        """
        for coordinator in self.coordinators.values():
            data_manager = self._data_manager_of(coordinator)
            if getattr(data_manager, "is_connected", False):
                return True
        return False

    @property
    def tcp_connected(self) -> bool:
        """Whether any coordinator currently holds a connected TCP client.

        This is shared-link state, not device health: the link can be up
        while the device stops answering.
        """
        return self.connection_active

    @staticmethod
    def _poll_group_readable(coordinator) -> bool:
        """Whether one coordinator's last poll succeeded without failures."""
        if coordinator is None:
            return False
        last_ok = getattr(coordinator, "last_update_success", False) is True
        failures = int(getattr(coordinator, "_consecutive_failures", 0) or 0)
        return last_ok and failures == 0

    @property
    def input_registers_readable(self) -> bool:
        """Whether input/discrete registers were readable in the last poll.

        Served by the normal (fast) coordinator.
        """
        return self._poll_group_readable(self.normal_coordinator)

    @property
    def holding_registers_readable(self) -> bool:
        """Whether holding/coil registers were readable in the last poll.

        Served by the slow coordinator.
        """
        return self._poll_group_readable(self.slow_coordinator)

    @property
    def device_status(self) -> str:
        """Aggregated device health: ``ok``, ``degraded`` or ``unreachable``.

        All poll groups readable -> ``ok``. Only some groups (or just the
        TCP link) alive -> ``degraded``. Nothing answering -> ``unreachable``.
        """
        input_ok = self.input_registers_readable
        holding_ok = self.holding_registers_readable
        if input_ok and holding_ok:
            return DEVICE_STATUS_OK
        if input_ok or holding_ok or self.tcp_connected:
            return DEVICE_STATUS_DEGRADED
        return DEVICE_STATUS_UNREACHABLE

    @property
    def device_reachable(self) -> bool:
        """Whether the device is fully usable for the integration.

        True only when *all* poll groups succeeded without pending
        consecutive failures. Previously a single working coordinator was
        enough, which reported a device whose holding registers could not
        be read as reachable. Use :attr:`device_status` to distinguish a
        partially working device (``degraded``) from a dead one.
        """
        return self.input_registers_readable and self.holding_registers_readable

    @property
    def max_consecutive_failures(self) -> int:
        """Highest consecutive-failure count across coordinators.

        Mirrors the transient/persistent classification used for repair
        issues (see ``REPAIR_ISSUE_CONSECUTIVE_FAILURES``): 0 means
        healthy, higher values count down to a repair issue.
        """
        return max(
            (
                int(getattr(coordinator, "_consecutive_failures", 0) or 0)
                for coordinator in self.coordinators.values()
            ),
            default=0,
        )

    @property
    def last_read_at(self) -> float | None:
        """Epoch of the newest successful read across coordinators."""
        return self._latest(
            *(
                getattr(self._data_manager_of(coordinator), "last_read_at", None)
                for coordinator in self.coordinators.values()
            )
        )

    @property
    def last_write_at(self) -> float | None:
        """Epoch of the newest successful write across coordinators."""
        return self._latest(
            *(
                getattr(self._data_manager_of(coordinator), "last_write_at", None)
                for coordinator in self.coordinators.values()
            )
        )

    @staticmethod
    def _error_counts(coordinator, direction: str) -> dict[str, int]:
        """Return a data manager's client error counters for one direction."""
        data_manager = CoordinatorManager._data_manager_of(coordinator)
        counts = getattr(data_manager, "error_counts", None)
        if not isinstance(counts, dict):
            return {}
        return {
            key: int(counts.get(f"{direction}_{key}", 0) or 0)
            for key in ("timeout", "connection", "invalid_address", "other")
        }

    def error_breakdown(self, direction: str) -> dict[str, int]:
        """Summed error counters for reads or writes across coordinators."""
        total = {"timeout": 0, "connection": 0, "invalid_address": 0, "other": 0}
        for coordinator in self.coordinators.values():
            for key, value in self._error_counts(coordinator, direction).items():
                total[key] += value
        return total

    @property
    def read_errors(self) -> int:
        """Total failed reads across coordinators."""
        return sum(self.error_breakdown("read").values())

    @property
    def write_errors(self) -> int:
        """Total failed writes across coordinators."""
        return sum(self.error_breakdown("write").values())

    @property
    def last_error_at(self) -> float | None:
        """Epoch of the newest failure across coordinators."""
        return self._latest(
            *(
                getattr(self._data_manager_of(coordinator), "last_error_at", None)
                for coordinator in self.coordinators.values()
            )
        )

    @property
    def last_error(self) -> str | None:
        """Description of the newest failure across coordinators."""
        newest: float | None = None
        message: str | None = None
        for coordinator in self.coordinators.values():
            data_manager = self._data_manager_of(coordinator)
            stamp = getattr(data_manager, "last_error_at", None)
            if stamp is not None and (newest is None or stamp > newest):
                newest = stamp
                text = getattr(data_manager, "last_error", None)
                message = str(text) if text is not None else None
        return message

    def get_all_data(self):
        """Get combined data from all coordinators."""
        combined_data = {}
        for coordinator in self.coordinators.values():
            if hasattr(coordinator, "data") and coordinator.data:
                combined_data.update(coordinator.data)
        return combined_data

    async def async_request_refresh_all(self) -> None:
        """Trigger refresh on all managed coordinators."""
        for coordinator in self.coordinators.values():
            await coordinator.async_request_refresh()

    async def refresh_connection(self) -> None:
        """Refresh the Modbus connection by reconnecting both transports."""
        _LOGGER.debug("Refreshing Modbus connection for all coordinators")
        try:
            # The broker holds the shared lock across both reconnects so no
            # poll or write can race them.
            await self.broker.reconnect()

            # Trigger data refresh after reconnection
            await self.async_request_refresh_all()

            _LOGGER.debug("Successfully refreshed Modbus connection")
        except Exception as err:
            _LOGGER.error("Failed to refresh Modbus connection: %s", err)
            raise

    async def diagnostics_snapshot(
        self,
    ) -> tuple[str | None, dict[str, dict[int, int | bool]], dict[str, str]]:
        """Return the raw diagnostics snapshot under the shared I/O lock."""
        return await self.broker.diagnostics_snapshot()


class UnifiedWriteProxy:
    """Write operations routed through source coordinators plus refresh."""

    def __init__(
        self,
        normal_coordinator: DaikinAlthermaNormalCoordinator,
        slow_coordinator: DaikinAlthermaSlowCoordinator,
    ):
        self._normal_coordinator = normal_coordinator
        self._slow_coordinator = slow_coordinator

    @property
    def register_version(self) -> str | None:
        """Detected register-map version ("v2/v3"/"v4") or None if unknown."""
        for coordinator in (self._normal_coordinator, self._slow_coordinator):
            version = getattr(
                getattr(coordinator, "data_manager", None),
                "register_version",
                None,
            )
            if version is not None:
                return version
        return None

    async def _async_fire_write_event(self, register_name: str, value: Any) -> None:
        """Fire domain event for write operations."""
        event_data = {
            "register_name": register_name,
            "value": value,
            "source": "write_operation",
        }

        # Fire domain event for automatic refresh
        self._normal_coordinator.hass.bus.async_fire(
            f"{DOMAIN}_register_written", event_data
        )

    async def read_holding_register(self, register_name: str) -> int | None:
        """Read one holding register directly; the data manager serializes."""
        return await self._slow_coordinator.data_manager.read_holding_register(
            register_name
        )

    async def read_coil_register(self, register_name: str) -> bool | None:
        """Read one coil directly; the data manager serializes."""
        return await self._slow_coordinator.data_manager.read_coil_register(
            register_name
        )

    async def write_holding_register(self, register_name: str, value: int) -> Any:
        """Write a holding register and fire domain event.

        No proxy-level lock here: ``ModbusDataManager.write_*`` acquires the
        shared I/O lock itself so the Modbus write and its verifying
        read-back form a single atomic transaction.
        """
        result = await self._slow_coordinator.data_manager.write_holding_register(
            register_name, value
        )
        if result is not None:
            await self._async_fire_write_event(register_name, value)
        return result

    async def write_coil_register(self, register_name: str, value: bool) -> Any:
        """Write a coil register and refresh coordinators.

        See :meth:`write_holding_register` for the locking contract.
        """
        result = await self._slow_coordinator.data_manager.write_coil_register(
            register_name, value
        )
        if result is not None:
            await self._async_fire_write_event(register_name, value)
        return result


class UnifiedCoordinator(DataUpdateCoordinator):
    """Unified coordinator fed by normal and slow coordinators."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: CoordinatorManager,
        normal_coordinator: DaikinAlthermaNormalCoordinator,
        slow_coordinator: DaikinAlthermaSlowCoordinator,
    ):
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_unified",
            update_interval=None,
        )
        self.manager = manager
        self.normal_coordinator = normal_coordinator
        self.slow_coordinator = slow_coordinator
        self.data_manager = UnifiedWriteProxy(normal_coordinator, slow_coordinator)
        self._unsubscribers: list = []
        self._refresh_tasks: set[asyncio.Task[Any]] = set()

    async def async_setup(self) -> None:
        """Attach listeners to source coordinators and domain events."""
        # Listen to source coordinator updates
        self._unsubscribers.append(
            self.normal_coordinator.async_add_listener(
                self._handle_source_coordinator_update
            )
        )
        self._unsubscribers.append(
            self.slow_coordinator.async_add_listener(
                self._handle_source_coordinator_update
            )
        )

        # Listen to domain write events for automatic refresh
        self._unsubscribers.append(
            self.hass.bus.async_listen(
                f"{DOMAIN}_register_written", self._handle_write_event
            )
        )

    async def async_shutdown(self) -> None:
        """Detach source coordinator listeners."""
        while self._unsubscribers:
            unsubscribe = self._unsubscribers.pop()
            try:
                unsubscribe()
            except Exception as err:
                _LOGGER.debug("Failed to unsubscribe unified listener: %s", err)

        if self._refresh_tasks:
            for task in tuple(self._refresh_tasks):
                task.cancel()

            await asyncio.gather(*self._refresh_tasks, return_exceptions=True)
            self._refresh_tasks.clear()

    def _handle_source_coordinator_update(self) -> None:
        """Push merged data whenever one source coordinator updates."""
        self.async_set_updated_data(self.manager.get_all_data())

    def _handle_write_event(self, event: Event) -> None:
        """Handle write events by triggering refresh."""
        _LOGGER.debug(
            f"Write event received for register {event.data.get('register_name')}, "
            f"triggering automatic refresh"
        )
        # Track refresh tasks so they can be cancelled on unload.
        # Use call_soon_threadsafe to ensure async_create_task is called from the main loop
        self.hass.loop.call_soon_threadsafe(lambda: self._schedule_refresh_task())

    def _schedule_refresh_task(self) -> None:
        """Schedule refresh task from the main event loop."""
        if hasattr(self.hass, "async_create_task"):
            task = self.hass.async_create_task(self._async_refresh_after_write())
        else:
            task = asyncio.create_task(self._async_refresh_after_write())
        self._refresh_tasks.add(task)
        task.add_done_callback(self._refresh_tasks.discard)

    async def _async_refresh_after_write(self) -> None:
        """Refresh both source coordinators after write operation."""
        results = await asyncio.gather(
            self.slow_coordinator.async_request_refresh(),
            self.normal_coordinator.async_request_refresh(),
            return_exceptions=True,
        )

        for result in results:
            if isinstance(result, Exception):
                _LOGGER.warning("Post-write refresh failed: %s", result)

    async def _async_update_data(self):
        """Manual refresh path for user-triggered refreshes."""
        await self.manager.async_request_refresh_all()
        return self.manager.get_all_data()
