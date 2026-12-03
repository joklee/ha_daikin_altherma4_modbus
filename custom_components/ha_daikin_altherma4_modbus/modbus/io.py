"""Shared Modbus I/O synchronization primitive.

The integration owns exactly one :class:`ModbusIO` per config entry. Every
regular physical Modbus request runs inside ``atomic()`` so polling, writes,
read-backs, reconnects and diagnostics cannot overlap on the wire.

The lock is deliberately **not** reentrant. A public operation that is called
while a transaction is already active raises :class:`NestedModbusIOError`
instead of deadlocking. Composite operations must therefore use one explicit
``atomic()`` block and call the ``*_locked`` internals of the data manager.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TypeVar

from ..core.exceptions import NestedModbusIOError

T = TypeVar("T")


@dataclass(frozen=True)
class _Transaction:
    """Identity of the transaction that currently owns the lock."""

    operation: str
    task: asyncio.Task | None


class ModbusIO:
    """Serialize every physical request of one config entry."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._current: _Transaction | None = None
        # ContextVar so child tasks inherit the active transaction and can be
        # rejected instead of silently deadlocking on the lock their parent
        # still holds.
        self._active: ContextVar[_Transaction | None] = ContextVar(
            "modbus_io_active", default=None
        )

    @asynccontextmanager
    async def atomic(self, operation: str):
        """Hold the integration-wide I/O lock for a composite operation."""
        inherited = self._active.get()
        if inherited is not None and self._current is inherited:
            raise NestedModbusIOError(operation, inherited.operation)

        # A child task created inside a transaction inherits the ContextVar,
        # but the transaction may have finished before the child runs. In
        # that case ``_current`` no longer points at ``inherited``; treat it
        # as stale and acquire normally.
        async with self._lock:
            transaction = _Transaction(operation, asyncio.current_task())
            self._current = transaction
            token = self._active.set(transaction)
            try:
                yield
            finally:
                self._active.reset(token)
                self._current = None

    async def execute(self, operation: str, fn: Callable[[], Awaitable[T]]) -> T:
        """Run a single physical operation inside the shared lock."""
        async with self.atomic(operation):
            return await fn()
