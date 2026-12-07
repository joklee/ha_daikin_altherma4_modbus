"""Facade data manager composed of transport/session, repository and mapping layers."""

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..common.helpers import to_signed_16bit
from ..modbus.io import ModbusIO
from ..modbus.register_repository import ModbusRegisterRepository
from ..modbus.transport_session import ModbusTransportSession
from .data_types import StateData
from .exceptions import ModbusReadException, ReadOnlyModeError
from .mapping_transform import ModbusMappingTransform
from .register_constants import (
    COIL_REGISTERS,
    DISCRETE_REGISTERS,
    HOLDING_REGISTERS,
    INPUT_REGISTERS,
)

_LOGGER = logging.getLogger(__name__)


def _canonical_register_name(register_name: str | int, prefix: str) -> str:
    """Return the canonical register name for a name or numeric address.

    Write callers historically passed either the canonical name
    (``"coil_1"``) or the bare Modbus address (``1``). Coordinator data is
    keyed by canonical names, so numeric input must be normalized before
    both the write and the cache update - not only immediately before the
    Modbus call. Invalid values are rejected here instead of surfacing as
    a missing cache entry after a successful write.
    """
    if isinstance(register_name, bool):
        raise TypeError(f"Invalid register name: {register_name!r}")
    if isinstance(register_name, int):
        return f"{prefix}_{register_name}"
    if isinstance(register_name, str):
        name = register_name.strip()
        if name.isdigit():
            return f"{prefix}_{int(name)}"
        return name
    raise TypeError(f"Invalid register name: {register_name!r}")


@dataclass
class ModbusDataManager:
    """Compatibility facade orchestrating the three data layers."""

    host: str
    port: int
    io: ModbusIO
    demo_mode: bool = False
    hass: Any | None = None
    entry: Any | None = None
    unit_id: int | None = None
    read_only: bool = False

    _session: ModbusTransportSession = field(init=False)
    _repository: ModbusRegisterRepository = field(init=False)
    _mapping: ModbusMappingTransform = field(init=False)
    _client_initialized: bool = field(default=False, init=False)
    coordinator: Any = field(default=None, init=False)

    def __post_init__(self):
        """Initialize internal components after dataclass creation."""
        self._session = ModbusTransportSession(
            self.host, self.port, self.demo_mode, self.hass, self.entry, self.unit_id
        )
        self._repository = ModbusRegisterRepository(self._session)
        self._mapping = ModbusMappingTransform()

        # Keep legacy public state references for compatibility.
        self.previous_data = self._mapping.previous_data
        self.last_triggered = self._mapping.last_triggered

    @staticmethod
    def _is_modbus_error(response) -> object | bool:
        """Compatibility shim for legacy call sites."""
        return ModbusTransportSession.is_modbus_error(response)

    async def _ensure_connection_and_prepare_data(self) -> StateData:
        """Ensure active connection and keep legacy return contract."""
        await self._session.ensure_connection()
        # Detect the register map (v2/v3 vs v4) once the connection is up so
        # polling and device info know which version-specific registers may
        # be requested. Best effort only: detection is cached, transient
        # failures are retried on the next fetch, and polling never breaks.
        try:
            await self._repository.detect_register_version()
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Register version detection deferred: %s", err)
        return {}

    def _update_coordinator_data(self, register_name: str, value: Any) -> None:
        """Update coordinator data from a post-write register read-back.

        Stores the value in the same scaled form as polled data. Callers
        pass the value actually read from the device after the write, never
        the requested value: an acknowledged write alone is not treated as
        a confirmed device state. If the read-back fails, the cache is left
        untouched and the regular post-write refresh is the only source of
        truth.
        """
        coordinator = self.coordinator
        if coordinator is None or register_name not in coordinator.data:
            return
        payload = coordinator.data.get(register_name)
        if payload is None:
            return

        # Normalize bool coil read-backs to the 0/1 ints produced by polling.
        if isinstance(value, bool):
            value = int(value)

        # Apply the register's scaling so the stored value matches the
        # format produced by ModbusMappingTransform (e.g. TEMP16 -> °C).
        register_config = next(
            (
                r
                for r in (*HOLDING_REGISTERS, *COIL_REGISTERS)
                if getattr(r, "register_name", None) == register_name
            ),
            None,
        )
        data_type = getattr(register_config, "data_type", None)
        # Read-backs are raw unsigned 16-bit values; signed registers must be
        # converted before scaling (e.g. 65531 -> -5 -> -5.00 °C).
        if (
            data_type is not None
            and getattr(data_type, "signed", False)
            and isinstance(value, int)
        ):
            value = to_signed_16bit(value)

        scale = 1
        if data_type is not None:
            scale = getattr(data_type, "scaling", 1) or 1
        try:
            scale = float(scale)
        except (TypeError, ValueError):
            scale = 1.0
        stored_value = round(float(value) * scale, 2) if scale != 1 else value

        now = time.time()
        if isinstance(payload, dict):
            payload["value"] = stored_value
            payload["last_updated"] = now
        else:
            payload.value = stored_value
            payload.last_updated = now

        if hasattr(coordinator, "async_set_updated_data"):
            try:
                coordinator.async_set_updated_data(coordinator.data.copy())
            except Exception as err:
                _LOGGER.warning("Failed to notify coordinator of data change: %s", err)

    async def fetch_input_registers_data(self) -> StateData:
        """Fetch only input registers."""
        async with self.io.atomic("fetch input registers"):
            return await self._fetch_input_registers_data_locked()

    async def _fetch_input_registers_data_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_input_registers())
        else:
            _LOGGER.warning(
                "Skipping input registers fetch - no Modbus connection available"
            )

        self.previous_data.update(data)
        _LOGGER.debug("Input Registers processed in %.3fs", time.time() - start_time)
        return data

    async def fetch_discrete_inputs_data(self) -> StateData:
        """Fetch only discrete inputs."""
        async with self.io.atomic("fetch discrete inputs"):
            return await self._fetch_discrete_inputs_data_locked()

    async def _fetch_discrete_inputs_data_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_discrete_inputs())
        else:
            _LOGGER.warning(
                "Skipping discrete inputs fetch - no Modbus connection available"
            )

        self._update_last_triggered(data)
        self.previous_data.update(data)
        _LOGGER.debug("Discrete Inputs processed in %.3fs", time.time() - start_time)
        return data

    async def fetch_coils_data(self) -> StateData:
        """Fetch only coils."""
        async with self.io.atomic("fetch coils"):
            return await self._fetch_coils_data_locked()

    async def _fetch_coils_data_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_coils())
        else:
            _LOGGER.warning("Skipping coils fetch - no Modbus connection available")

        self.previous_data.update(data)
        _LOGGER.debug("Coils processed in %.3fs", time.time() - start_time)
        return data

    async def fetch_holding_registers_data(self) -> StateData:
        """Fetch only holding registers."""
        async with self.io.atomic("fetch holding registers"):
            return await self._fetch_holding_registers_data_locked()

    async def _fetch_holding_registers_data_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_holding_data())
        else:
            _LOGGER.warning(
                "Skipping holding registers fetch - no Modbus connection available"
            )

        self.previous_data.update(data)
        _LOGGER.debug("Holding Registers processed in %.3fs", time.time() - start_time)
        return data

    async def refresh_holding_registers(self) -> StateData:
        """Refresh holding registers for interval updates."""
        async with self.io.atomic("refresh holding registers"):
            return await self._refresh_holding_registers_locked()

    async def _refresh_holding_registers_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_holding_data())
            _LOGGER.debug("Holding Registers refresh: %.3fs", time.time() - start_time)
        else:
            _LOGGER.warning(
                "Skipping holding registers refresh - no Modbus connection available"
            )

        return data

    async def refresh_coils(self) -> StateData:
        """Refresh coils for interval updates."""
        async with self.io.atomic("refresh coils"):
            return await self._refresh_coils_locked()

    async def _refresh_coils_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_coils())
            _LOGGER.debug("Coils Refresh: %.3fs", time.time() - start_time)
        else:
            _LOGGER.warning("Skipping coils refresh - no Modbus connection available")

        return data

    async def refresh_all_data(self) -> StateData:
        """Refresh all Modbus data for interval updates."""
        async with self.io.atomic("refresh all data"):
            return await self._refresh_all_data_locked()

    async def _refresh_all_data_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_all_register_data())
            _LOGGER.debug(
                "Register refresh: Input + Discrete + Coils + Holding = %.3fs",
                time.time() - start_time,
            )
        else:
            _LOGGER.warning(
                "Skipping register refresh - no Modbus connection available"
            )

        return data

    async def fetch_all_data(self) -> StateData:
        """Fetch all Modbus data and return structured data dictionary."""
        async with self.io.atomic("fetch all data"):
            return await self._fetch_all_data_locked()

    async def _fetch_all_data_locked(self) -> StateData:
        start_time = time.time()
        data = await self._ensure_connection_and_prepare_data()

        if self._session.client is not None:
            data.update(await self._fetch_all_register_data())
        else:
            _LOGGER.warning(
                "Skipping all register fetches - no Modbus connection available"
            )

        self._update_last_triggered(data)
        self.previous_data.update(data)
        _LOGGER.debug("All registers read in %.3fs", time.time() - start_time)
        return data

    async def poll_normal(self) -> StateData:
        """Fetch input and discrete registers as one atomic poll."""
        async with self.io.atomic("poll normal"):
            data = await self._fetch_input_registers_data_locked()
            data.update(await self._fetch_discrete_inputs_data_locked())
            return data

    async def poll_slow(self) -> StateData:
        """Fetch coils and holding registers as one atomic poll."""
        async with self.io.atomic("poll slow"):
            data = await self._refresh_coils_locked()
            data.update(await self._refresh_holding_registers_locked())
            return data

    async def _fetch_all_register_data(self) -> StateData:
        """Common method to fetch all register groups."""
        data = {}
        data.update(await self._fetch_input_registers())
        data.update(await self._fetch_discrete_inputs())
        data.update(await self._fetch_coils())
        data.update(await self._fetch_holding_data())
        return data

    async def _fetch_input_registers(self) -> StateData:
        """Fetch all input registers in configured blocks.

        Raises:
            ModbusReadException: If no input block could be read at all
                (full batch plus fallback splits failed). A completely dead
                input space must fail the poll instead of silently yielding
                an empty dict that the coordinator would count as success.
        """
        start_time = time.time()
        data = {}

        blocks = await self._repository.read_input_blocks()
        if not blocks:
            raise ModbusReadException(
                "Input registers unreadable (batch 21-87 and fallback splits failed)"
            )
        for (
            result,
            min_addr,
            max_addr,
            offset,
        ) in blocks:
            data.update(
                self._mapping.process_input_register_block(
                    result, INPUT_REGISTERS, min_addr, max_addr, offset
                )
            )

        _LOGGER.debug("Input Registers fully read in %.3fs", time.time() - start_time)
        return data

    async def _fetch_discrete_inputs(self) -> StateData:
        """Fetch all discrete inputs.

        Discrete inputs are an explicitly best-effort, optional space: pure
        status bits whose absence degrades (stale/empty statuses) but must
        not fail the whole poll. Devices may legitimately not support this
        register type, and the setup/recovery paths rely on tolerating an
        empty discrete space while other spaces deliver data.
        """
        start_time = time.time()
        data = {}

        result = await self._repository.read_discrete_inputs()
        if result is not None:
            data.update(
                self._mapping.process_bit_sensors(
                    result, DISCRETE_REGISTERS, "discrete_input"
                )
            )

        _LOGGER.debug("Discrete Inputs fully read in %.3fs", time.time() - start_time)
        return data

    async def _fetch_coils(self) -> StateData:
        """Fetch all coils.

        Raises:
            ModbusReadException: If the coil space could not be read at all.
                Like inputs, a completely dead coil space must fail the poll
                instead of silently freezing the switch entities.
        """
        start_time = time.time()
        data = {}

        result = await self._repository.read_coils()
        if result is None:
            raise ModbusReadException("Coils unreadable (read plus retry failed)")
        data.update(self._mapping.process_bit_sensors(result, COIL_REGISTERS, "coil"))

        _LOGGER.debug("Coils fully read in %.3fs", time.time() - start_time)
        return data

    async def _fetch_holding_data(self) -> StateData:
        """Fetch all holding/select/switch registers in configured blocks.

        Raises:
            ModbusReadException: If no holding block could be read at all
                (full batch plus fallback splits failed). See
                :meth:`_fetch_input_registers` for why silence is worse.
        """
        start_time = time.time()
        data = {}
        all_holding_registers = HOLDING_REGISTERS

        blocks = await self._repository.read_holding_blocks()
        if not blocks:
            raise ModbusReadException(
                "Holding registers unreadable (batch 1-80 and fallback splits failed)"
            )
        for (
            result,
            min_addr,
            max_addr,
            offset,
        ) in blocks:
            data.update(
                self._mapping.process_holding_register_block(
                    result, all_holding_registers, min_addr, max_addr, offset
                )
            )

        _LOGGER.debug("Holding Registers fully read in %.3fs", time.time() - start_time)
        return data

    async def _read_back_register(self, register_name: str, reader_name: str) -> Any:
        """Read a register back after a write, returning None on failure."""
        reader = getattr(self._repository, reader_name, None)
        if not callable(reader):
            return None
        try:
            return await reader(register_name)
        except Exception as err:
            _LOGGER.warning(
                "Could not read back %s after write; leaving cached state "
                "unchanged until the next poll: %s",
                register_name,
                err,
            )
            return None

    async def read_holding_register(self, register_name: str | int) -> int | None:
        """Read one holding register directly from the device."""
        register_name = _canonical_register_name(register_name, "holding")
        return await self.io.execute(
            f"read {register_name}",
            lambda: self._repository.read_holding_register(register_name),
        )

    async def read_coil_register(self, register_name: str | int) -> bool | None:
        """Read one coil directly from the device."""
        register_name = _canonical_register_name(register_name, "coil")
        return await self.io.execute(
            f"read {register_name}",
            lambda: self._repository.read_coil_register(register_name),
        )

    async def wait_for_pending_writes(self) -> None:
        """Wait until every write that already holds the I/O lock finishes.

        Used as a barrier when read-only mode is enabled: the flag is
        flipped first, then this drains the in-flight write. Writes that
        are still queued acquire the lock afterwards and fail their
        read-only check inside it.
        """
        async with self.io.atomic("wait for pending writes"):
            pass

    async def write_holding_register(self, register_name: str | int, value: int) -> Any:
        """Write to a holding register and cache the device read-back.

        The Modbus write and the verifying read-back run as one transaction
        under the shared I/O lock: no poll or other write can interleave and
        make the read-back observe a value belonging to a different operation.
        """
        register_name = _canonical_register_name(register_name, "holding")
        async with self.io.atomic(f"write {register_name}"):
            # Check inside the lock so a toggle cannot slip between the
            # decision and the actual Modbus write.
            if self.read_only:
                raise ReadOnlyModeError(
                    f"Write to {register_name} rejected: read-only mode is enabled"
                )
            result = await self._repository.write_holding_register(register_name, value)
            if result is not None:
                actual = await self._read_back_register(
                    register_name, "read_holding_register"
                )
                if actual is not None:
                    self._update_coordinator_data(register_name, actual)
        return result

    async def write_coil_register(self, register_name: str | int, value: bool) -> Any:
        """Write to a coil register and cache the device read-back.

        See :meth:`write_holding_register` for the transaction semantics.
        """
        register_name = _canonical_register_name(register_name, "coil")
        async with self.io.atomic(f"write {register_name}"):
            # Check inside the lock so a toggle cannot slip between the
            # decision and the actual Modbus write.
            if self.read_only:
                raise ReadOnlyModeError(
                    f"Write to {register_name} rejected: read-only mode is enabled"
                )
            result = await self._repository.write_coil_register(register_name, value)
            if result is not None:
                actual = await self._read_back_register(
                    register_name, "read_coil_register"
                )
                if actual is not None:
                    self._update_coordinator_data(register_name, actual)
        return result

    async def refresh_connection(self) -> None:
        """Refresh the Modbus connection by reconnecting the transport session."""
        async with self.io.atomic("refresh connection"):
            await self._reconnect_locked()

    async def _reconnect_locked(self) -> None:
        """Reconnect while the caller already holds the I/O lock."""
        _LOGGER.debug("Refreshing Modbus connection in data manager")
        try:
            await self._session.reconnect_with_new_client()
            _LOGGER.debug("Successfully refreshed Modbus connection in data manager")
        except Exception as err:
            _LOGGER.error(
                "Failed to refresh Modbus connection in data manager: %s", err
            )
            raise

    async def reconnect_locked(self) -> None:
        """Reconnect inside an existing cross-data-manager transaction."""
        await self._reconnect_locked()

    async def disconnect_locked(self) -> None:
        """Disconnect the transport while the caller holds the I/O lock."""
        client = self._session.client
        if client is not None and bool(getattr(client, "connected", False)):
            await client.disconnect()
        self._session.client = None

    @property
    def is_connected(self) -> bool:
        """Whether the transport currently holds a connected client."""
        client = self._session.client
        return client is not None and bool(getattr(client, "connected", False))

    @property
    def last_read_at(self) -> float | None:
        """Epoch of the newest successful read on this transport."""
        return getattr(self._session.client, "last_read_at", None)

    @property
    def last_write_at(self) -> float | None:
        """Epoch of the newest successful write on this transport."""
        return getattr(self._session.client, "last_write_at", None)

    @property
    def last_error_at(self) -> float | None:
        """Epoch of the newest transport failure."""
        return getattr(self._session.client, "last_error_at", None)

    @property
    def last_error(self) -> str | None:
        """Description of the newest transport failure."""
        return getattr(self._session.client, "last_error", None)

    @property
    def error_counts(self) -> dict[str, int]:
        """Raw client error counters, if the transport exposes them."""
        counts = getattr(self._session.client, "error_counts", None)
        return counts if isinstance(counts, dict) else {}

    async def read_raw_snapshot(
        self,
    ) -> tuple[dict[str, dict[int, int | bool]], dict[str, str]]:
        """Read all four spaces raw (snapshot for the diagnostics download)."""
        return await self.io.execute(
            "read raw snapshot", self._repository.read_raw_snapshot
        )

    async def diagnostics_snapshot(
        self,
    ) -> tuple[str | None, dict[str, dict[int, int | bool]], dict[str, str]]:
        """Read version and raw snapshot as one atomic diagnostics operation."""
        async with self.io.atomic("diagnostics"):
            return await self.diagnostics_snapshot_locked()

    async def diagnostics_snapshot_locked(
        self,
    ) -> tuple[str | None, dict[str, dict[int, int | bool]], dict[str, str]]:
        """Collect version and raw snapshot while the I/O lock is held."""
        failed: dict[str, str] = {}
        version = self._repository.register_version
        if version is None:
            try:
                version = await self._repository.detect_register_version()
            except Exception as err:
                failed["register_version"] = f"{type(err).__name__}: {err}"
        if version is None:
            version = self._repository.register_version
        try:
            spaces, space_failed = await self._repository.read_raw_snapshot()
        except Exception as err:
            failed["snapshot"] = f"{type(err).__name__}: {err}"
            spaces, space_failed = {}, {}
        failed.update(space_failed)
        return version, spaces, failed

    @property
    def register_version(self) -> str | None:
        """Detected register-map version ("v3"/"v4") or None if unknown."""
        return self._repository.register_version

    async def detect_register_version(self) -> str | None:
        """Probe version-discriminating registers once (cached thereafter)."""
        return await self.io.execute(
            "detect register version", self._repository.detect_register_version
        )

    def _update_last_triggered(self, data: StateData):
        """Update last-triggered calculated sensors."""
        self._mapping.update_last_triggered(data)
