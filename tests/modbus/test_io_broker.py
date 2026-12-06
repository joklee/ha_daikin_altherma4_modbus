"""Tests for the cross-data-manager Modbus compositions."""

from unittest.mock import AsyncMock

import pytest

from custom_components.ha_daikin_altherma4_modbus.core.exceptions import (
    NestedModbusIOError,
)
from custom_components.ha_daikin_altherma4_modbus.modbus.io import ModbusIO
from custom_components.ha_daikin_altherma4_modbus.modbus.io_broker import (
    ModbusIOBroker,
)


class _FakeDataManager:
    def __init__(self, io: ModbusIO, name: str, *, connected: bool = True) -> None:
        self.io = io
        self.name = name
        self.connected = connected
        self.calls: list[str] = []
        self.snapshot = (
            f"version-{name}",
            {"input": {name: 1}},
            {},
        )

    @property
    def is_connected(self) -> bool:
        return self.connected

    async def reconnect_locked(self) -> None:
        self.calls.append("reconnect")
        # The broker's transaction is active, so public I/O is rejected.
        with pytest.raises(NestedModbusIOError):
            await self.io.execute("nested", AsyncMock())

    async def diagnostics_snapshot_locked(self):
        self.calls.append("diagnostics")
        with pytest.raises(NestedModbusIOError):
            await self.io.execute("nested", AsyncMock())
        return self.snapshot

    async def disconnect_locked(self) -> None:
        self.calls.append("disconnect")
        self.connected = False


def _broker(
    *, normal_connected: bool = True
) -> tuple[ModbusIOBroker, _FakeDataManager, _FakeDataManager]:
    io = ModbusIO()
    normal = _FakeDataManager(io, "normal", connected=normal_connected)
    slow = _FakeDataManager(io, "slow")
    return ModbusIOBroker(io, normal, slow), normal, slow


async def test_reconnect_runs_both_managers_in_one_transaction():
    broker, normal, slow = _broker()

    await broker.reconnect()

    assert normal.calls == ["reconnect"]
    assert slow.calls == ["reconnect"]


async def test_diagnostics_prefers_connected_normal_manager():
    broker, normal, slow = _broker(normal_connected=True)

    version, spaces, failed = await broker.diagnostics_snapshot()

    assert version == "version-normal"
    assert spaces == {"input": {"normal": 1}}
    assert failed == {}
    assert normal.calls == ["diagnostics"]
    assert slow.calls == []


async def test_diagnostics_falls_back_to_slow_manager():
    broker, normal, slow = _broker(normal_connected=False)

    version, spaces, _failed = await broker.diagnostics_snapshot()

    assert version == "version-slow"
    assert spaces == {"input": {"slow": 1}}
    assert normal.calls == []
    assert slow.calls == ["diagnostics"]


async def test_shutdown_disconnects_both_managers():
    broker, normal, slow = _broker()

    await broker.shutdown()

    assert normal.calls == ["disconnect"]
    assert slow.calls == ["disconnect"]
    assert normal.connected is False
    assert slow.connected is False


async def test_shutdown_can_skip_disconnect():
    broker, normal, slow = _broker()

    await broker.shutdown(disconnect_clients=False)

    assert normal.calls == []
    assert slow.calls == []
    assert normal.connected is True
    assert slow.connected is True
