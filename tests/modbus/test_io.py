"""Tests for the shared Modbus I/O transaction primitive."""

import asyncio

import pytest

from custom_components.ha_daikin_altherma4_modbus.core.exceptions import (
    NestedModbusIOError,
)
from custom_components.ha_daikin_altherma4_modbus.modbus.io import ModbusIO


async def test_atomic_serializes_concurrent_transactions():
    io = ModbusIO()
    order: list[str] = []

    async def operation(name: str) -> None:
        async with io.atomic(name):
            order.append(f"start-{name}")
            await asyncio.sleep(0)
            order.append(f"end-{name}")

    await asyncio.gather(operation("a"), operation("b"), operation("c"))

    # Each transaction is contiguous; no start is followed by another start.
    for index in range(0, len(order), 2):
        start, end = order[index], order[index + 1]
        assert start == f"start-{end.removeprefix('end-')}"


async def test_nested_atomic_in_same_task_raises():
    io = ModbusIO()

    async with io.atomic("outer"):
        with pytest.raises(NestedModbusIOError, match="inner"):
            async with io.atomic("inner"):
                pass


async def test_execute_inside_atomic_raises():
    io = ModbusIO()

    async def noop() -> int:
        return 1

    async with io.atomic("outer"):
        with pytest.raises(NestedModbusIOError, match="execute"):
            await io.execute("execute", noop)


async def test_execute_returns_value_and_releases_lock():
    io = ModbusIO()

    async def operation() -> int:
        return 42

    assert await io.execute("read", operation) == 42

    # The lock is free again after a successful operation.
    async with io.atomic("next"):
        pass


async def test_exception_releases_lock():
    io = ModbusIO()

    with pytest.raises(RuntimeError):
        async with io.atomic("boom"):
            raise RuntimeError("boom")

    async with io.atomic("after"):
        pass


async def test_child_task_inside_active_transaction_raises():
    """A child task must not silently wait for a lock its parent holds."""
    io = ModbusIO()

    async def child() -> None:
        async with io.atomic("child"):
            pass

    async with io.atomic("outer"):
        task = asyncio.create_task(child())
        with pytest.raises(NestedModbusIOError, match="child"):
            await task


async def test_task_created_inside_atomic_raises_and_parent_keeps_lock():
    """A task spawned inside a transaction is rejected, not deadlocked.

    The child inherits the active transaction context and must raise; the
    parent keeps ownership, and the lock is reusable once the parent exits.
    """
    io = ModbusIO()

    async def child() -> None:
        async with io.atomic("child"):
            pass

    async with io.atomic("outer"):
        task = asyncio.create_task(child())
        with pytest.raises(NestedModbusIOError, match="child"):
            await task
        with pytest.raises(NestedModbusIOError, match="still nested"):
            async with io.atomic("still nested"):
                pass

    async with io.atomic("after"):
        pass


async def test_child_task_created_in_transaction_runs_after_release():
    """A stale inherited context must not block a later child task."""
    io = ModbusIO()
    gate = asyncio.Event()
    result: list[str] = []

    async def child() -> None:
        await gate.wait()
        async with io.atomic("child"):
            result.append("ran")

    async with io.atomic("outer"):
        task = asyncio.create_task(child())

    gate.set()
    await task

    assert result == ["ran"]


async def test_separate_instances_have_independent_locks():
    first = ModbusIO()
    second = ModbusIO()

    async with first.atomic("first"), second.atomic("second"):
        pass
