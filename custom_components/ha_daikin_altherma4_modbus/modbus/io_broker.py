"""Cross-data-manager Modbus compositions.

The integration has one :class:`~.io.ModbusIO` and two data managers over
the same physical link. Operations that must span *both* managers (reconnect,
a diagnostics snapshot, shutdown) are composed here so they run inside a
single ``ModbusIO.atomic()`` transaction. Coordinators, services, diagnostics
and the manager never acquire the lock themselves.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .io import ModbusIO

if TYPE_CHECKING:  # pragma: no cover - import cycle guard
    from ..core.data_manager import ModbusDataManager


class ModbusIOBroker:
    """Run multi-data-manager physical operations under one shared lock."""

    def __init__(
        self,
        io: ModbusIO,
        normal: ModbusDataManager,
        slow: ModbusDataManager,
    ) -> None:
        self._io = io
        self._normal = normal
        self._slow = slow

    async def reconnect(self) -> None:
        """Reconnect both data-manager transports in one transaction."""
        async with self._io.atomic("reconnect"):
            await self._normal.reconnect_locked()
            await self._slow.reconnect_locked()

    async def diagnostics_snapshot(
        self,
    ) -> tuple[str | None, dict[str, dict[int, int | bool]], dict[str, str]]:
        """Read the register version and raw snapshot in one transaction.

        Both data managers read every register space through the same link,
        so a snapshot from either is complete. Prefer the connected manager
        and fall back to the normal one (which records the failure if the
        link is down).
        """
        async with self._io.atomic("diagnostics"):
            manager = self._normal if self._normal.is_connected else self._slow
            return await manager.diagnostics_snapshot_locked()

    async def shutdown(self, disconnect_clients: bool = True) -> None:
        """Disconnect both transports in one transaction."""
        if not disconnect_clients:
            return
        async with self._io.atomic("shutdown"):
            await self._normal.disconnect_locked()
            await self._slow.disconnect_locked()

    @property
    def io(self) -> ModbusIO:
        """The shared I/O primitive (introspection for wiring tests)."""
        return self._io

    def managers(self) -> tuple[Any, Any]:
        """Return the two managed data managers."""
        return self._normal, self._slow
