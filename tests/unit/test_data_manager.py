"""Unit tests for ModbusDataManager orchestration (no HA instance needed).

The manager is a thin facade over session/repository/mapping: the session
and repository are stubbed at the I/O boundary while the real mapping
transform runs, so fetch paths are exercised end to end without hardware.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.ha_daikin_altherma4_modbus.core.data_manager import (
    ModbusDataManager,
)
from custom_components.ha_daikin_altherma4_modbus.core.exceptions import (
    ModbusReadException,
    NestedModbusIOError,
    ReadOnlyModeError,
)
from custom_components.ha_daikin_altherma4_modbus.modbus.io import ModbusIO
from custom_components.ha_daikin_altherma4_modbus.modbus.transport_session import (
    ModbusTransportSession,
)

_MISSING = object()


def _manager(*, client=_MISSING):
    if client is _MISSING:
        client = object()
    manager = ModbusDataManager("192.168.1.100", 502, ModbusIO())
    manager._session = SimpleNamespace(ensure_connection=AsyncMock(), client=client)
    return manager


def _repository(**overrides):
    defaults = {
        "read_input_blocks": AsyncMock(return_value=[([0] * 67, 21, 87, 21)]),
        "read_discrete_inputs": AsyncMock(return_value=[False] * 26),
        "read_coils": AsyncMock(return_value=[False] * 3),
        "read_holding_blocks": AsyncMock(return_value=[([0] * 80, 1, 80, 1)]),
        "write_holding_register": AsyncMock(return_value=True),
        "write_coil_register": AsyncMock(return_value=True),
        "read_holding_register": AsyncMock(return_value=1),
        "read_coil_register": AsyncMock(return_value=True),
        "read_raw_snapshot": AsyncMock(return_value=({"input": {}}, {})),
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


async def test_fetch_coils_data():
    manager = _manager()
    manager._repository = _repository()
    data = await manager.fetch_coils_data()
    assert isinstance(data, dict)
    manager._repository.read_coils.assert_awaited_once()


async def test_fetch_holding_registers_data():
    manager = _manager()
    manager._repository = _repository()
    data = await manager.fetch_holding_registers_data()
    assert isinstance(data, dict)
    manager._repository.read_holding_blocks.assert_awaited_once()


async def test_refresh_paths():
    manager = _manager()
    manager._repository = _repository()
    assert isinstance(await manager.refresh_holding_registers(), dict)
    assert isinstance(await manager.refresh_coils(), dict)
    assert isinstance(await manager.refresh_all_data(), dict)
    assert isinstance(await manager.fetch_all_data(), dict)


async def test_fetch_without_client_returns_empty():
    """No client: every fetch warns and returns an empty dict."""
    manager = _manager(client=None)
    manager._repository = _repository()
    assert await manager.fetch_input_registers_data() == {}
    assert await manager.fetch_discrete_inputs_data() == {}
    assert await manager.fetch_coils_data() == {}
    assert await manager.fetch_holding_registers_data() == {}
    assert await manager.refresh_holding_registers() == {}
    assert await manager.refresh_coils() == {}
    assert await manager.refresh_all_data() == {}
    assert await manager.fetch_all_data() == {}


async def test_none_results_are_skipped():
    """None discrete reads produce empty data without failing (optional space)."""
    manager = _manager()
    manager._repository = _repository(
        read_discrete_inputs=AsyncMock(return_value=None),
    )
    assert await manager.fetch_discrete_inputs_data() == {}


async def test_dead_spaces_raise_instead_of_silence():
    """Total failure of input/coil/holding spaces must fail loudly.

    An empty dict would let the coordinator count the poll as success;
    raising lets it count a consecutive failure and eventually repair.
    """
    manager = _manager()
    manager._repository = _repository(
        read_input_blocks=AsyncMock(return_value=[]),
    )
    with pytest.raises(ModbusReadException):
        await manager.fetch_input_registers_data()

    manager = _manager()
    manager._repository = _repository(
        read_coils=AsyncMock(return_value=None),
    )
    with pytest.raises(ModbusReadException):
        await manager.fetch_coils_data()

    manager = _manager()
    manager._repository = _repository(
        read_holding_blocks=AsyncMock(return_value=[]),
    )
    with pytest.raises(ModbusReadException):
        await manager.fetch_holding_registers_data()


async def test_fetch_input_registers_data_success():
    """Delivered input blocks are processed normally."""
    manager = _manager()
    manager._repository = _repository()
    data = await manager.fetch_input_registers_data()
    assert isinstance(data, dict)
    manager._repository.read_input_blocks.assert_awaited_once()


async def test_writes_update_coordinator_data():
    manager = _manager()
    manager._repository = _repository()
    manager.coordinator = SimpleNamespace(
        data={"holding_3": {"value": 0}},
        # NOTE: HA's DataUpdateCoordinator.async_set_updated_data is a
        # synchronous callback (the async_ prefix only mandates event-loop
        # context), so the double must be sync too. An AsyncMock here
        # would leave a "coroutine was never awaited" RuntimeWarning.
        async_set_updated_data=Mock(),
    )
    assert await manager.write_holding_register("holding_3", 1) is True
    assert manager.coordinator.data["holding_3"]["value"] == 1
    assert await manager.write_coil_register("coil_1", True) is True


@pytest.mark.parametrize("register_name", [1, "1"])
async def test_numeric_coil_write_updates_canonical_cache(register_name):
    """A numeric coil address is written and cached under its canonical name."""
    manager = _manager()
    manager._repository = _repository()
    manager.coordinator = SimpleNamespace(
        data={"coil_1": {"value": 0}},
        async_set_updated_data=Mock(),
    )

    assert await manager.write_coil_register(register_name, True) is True

    manager._repository.write_coil_register.assert_awaited_once_with("coil_1", True)
    assert manager.coordinator.data["coil_1"]["value"] == 1


@pytest.mark.parametrize("register_name", [15, "15"])
async def test_numeric_holding_write_updates_canonical_cache(register_name):
    """A numeric holding address is written and cached under its canonical name."""
    manager = _manager()
    manager._repository = _repository()
    manager.coordinator = SimpleNamespace(
        data={"holding_15": {"value": 0}},
        async_set_updated_data=Mock(),
    )

    assert await manager.write_holding_register(register_name, 1) is True

    manager._repository.write_holding_register.assert_awaited_once_with("holding_15", 1)
    assert manager.coordinator.data["holding_15"]["value"] == 1


async def test_read_register_methods_delegate_to_repository():
    """Public single-register reads canonicalize names and use the repository."""
    manager = _manager()
    manager._repository = _repository(
        read_holding_register=AsyncMock(return_value=123),
        read_coil_register=AsyncMock(return_value=True),
    )

    assert await manager.read_holding_register(16) == 123
    manager._repository.read_holding_register.assert_awaited_once_with("holding_16")
    assert await manager.read_coil_register(1) is True
    manager._repository.read_coil_register.assert_awaited_once_with("coil_1")


async def test_write_caches_read_back_not_requested_value():
    """The cache reflects the device read-back, not the requested value."""
    manager = _manager()
    manager._repository = _repository(
        read_holding_register=AsyncMock(return_value=7),
    )
    manager.coordinator = SimpleNamespace(
        data={"holding_3": {"value": 0}},
        async_set_updated_data=Mock(),
    )

    assert await manager.write_holding_register("holding_3", 1) is True

    manager._repository.read_holding_register.assert_awaited_once_with("holding_3")
    assert manager.coordinator.data["holding_3"]["value"] == 7


async def test_signed_holding_read_back_is_converted_and_scaled():
    """Raw two's-complement read-backs become signed, scaled values."""
    manager = _manager()
    manager._repository = _repository(
        read_holding_register=AsyncMock(return_value=65531),
    )
    manager.coordinator = SimpleNamespace(
        data={"holding_54": {"value": 0}},
        async_set_updated_data=Mock(),
    )

    assert await manager.write_holding_register("holding_54", -5) is True
    assert manager.coordinator.data["holding_54"]["value"] == -5


async def test_write_transaction_covers_write_and_read_back():
    """The shared I/O transaction spans write, read-back and cache update.

    Without this, a concurrent poll or write could interleave between the
    write and its verifying read-back and make the read-back observe a
    value belonging to a different operation. Public I/O inside the
    transaction is rejected instead of silently re-entering the lock.
    """
    manager = _manager()
    seen = []

    async def write_reg(name, value):
        with pytest.raises(NestedModbusIOError):
            await manager.io.execute("nested write", AsyncMock())
        seen.append("write")
        return True

    async def read_reg(name):
        with pytest.raises(NestedModbusIOError):
            await manager.io.execute("nested read", AsyncMock())
        seen.append("read")
        return 1

    manager._repository = _repository(
        write_holding_register=write_reg,
        read_holding_register=read_reg,
    )

    assert await manager.write_holding_register("holding_3", 1) is True
    assert seen == ["write", "read"]

    # The transaction released the lock afterwards.
    async with manager.io.atomic("after"):
        pass


def _manager_with_client(io, client):
    """Build a real data manager whose session uses the given fake client."""
    manager = ModbusDataManager("192.168.1.100", 502, io)
    manager._session.client = client
    return manager


async def test_two_data_managers_sharing_one_io_serialize_physical_io():
    """Two data managers on one link never overlap a physical request.

    This exercises the real session/repository stack over a recording fake
    client. If the two managers were wired to different ``ModbusIO``
    instances, both reads would be active at the same time.
    """
    from tests.fakes.modbus import RecordingModbusClient

    io = ModbusIO()
    client = RecordingModbusClient(connected=True, delay=0.01)
    normal = _manager_with_client(io, client)
    slow = _manager_with_client(io, client)

    results = await asyncio.gather(
        normal.read_holding_register("holding_1"),
        slow.read_holding_register("holding_2"),
    )

    assert all(result is not None for result in results)
    assert client.max_concurrent_operations == 1

    starts = [operation for kind, operation in client.events if kind == "start"]
    ends = [operation for kind, operation in client.events if kind == "end"]
    assert len(starts) == len(ends) == 2
    assert set(starts) == {
        "read_holding_registers(1, 1)",
        "read_holding_registers(2, 1)",
    }
    # No second start before the first end: the physical requests are
    # strictly contiguous, not merely counted.
    assert client.events == [
        ("start", starts[0]),
        ("end", starts[0]),
        ("start", starts[1]),
        ("end", starts[1]),
    ]


async def test_distinct_io_instances_allow_overlap():
    """Negative control for the recording fake and the shared-lock guard.

    Production never wires different ``ModbusIO`` instances; the static
    architecture test rejects that. This test proves the recorder would
    detect the resulting overlap if it happened.
    """
    from tests.fakes.modbus import RecordingModbusClient

    client = RecordingModbusClient(connected=True, delay=0.01)
    normal = _manager_with_client(ModbusIO(), client)
    slow = _manager_with_client(ModbusIO(), client)

    await asyncio.gather(
        normal.read_holding_register("holding_1"),
        slow.read_holding_register("holding_2"),
    )

    assert client.max_concurrent_operations == 2


async def test_concurrent_writes_are_serialized():
    """Two writes cannot interleave their write/read-back sequences."""
    manager = _manager()
    order = []

    async def slow_write(name, value):
        order.append(f"start-{value}")
        await asyncio.sleep(0.01)
        order.append(f"end-{value}")
        return True

    manager._repository = _repository(
        write_holding_register=slow_write,
        read_holding_register=AsyncMock(return_value=1),
    )

    await asyncio.gather(
        manager.write_holding_register("holding_3", 1),
        manager.write_holding_register("holding_3", 2),
    )
    assert order == ["start-1", "end-1", "start-2", "end-2"]


async def test_read_back_failure_leaves_cache_unchanged():
    """A failed read-back is not replaced by the optimistic write value."""
    manager = _manager()
    manager._repository = _repository(
        read_holding_register=AsyncMock(
            side_effect=ModbusReadException("read-back failed")
        ),
    )
    manager.coordinator = SimpleNamespace(
        data={"holding_3": {"value": 0}},
        async_set_updated_data=Mock(),
    )

    assert await manager.write_holding_register("holding_3", 1) is True

    assert manager.coordinator.data["holding_3"]["value"] == 0
    manager.coordinator.async_set_updated_data.assert_not_called()


async def test_writes_without_result_skip_coordinator_update():
    manager = _manager()
    manager._repository = _repository(
        write_holding_register=AsyncMock(return_value=None),
        write_coil_register=AsyncMock(return_value=None),
    )
    # Sync double, see note in test_writes_update_coordinator_data.
    manager.coordinator = SimpleNamespace(data={}, async_set_updated_data=Mock())
    assert await manager.write_holding_register("holding_3", 1) is None
    assert await manager.write_coil_register("coil_1", True) is None
    manager.coordinator.async_set_updated_data.assert_not_called()


async def test_read_only_blocks_writes_before_io():
    """Read-only mode rejects writes before any repository call."""
    manager = _manager()
    manager.read_only = True
    manager._repository = _repository()

    with pytest.raises(ReadOnlyModeError):
        await manager.write_holding_register("holding_3", 1)
    with pytest.raises(ReadOnlyModeError):
        await manager.write_coil_register("coil_1", True)

    manager._repository.write_holding_register.assert_not_awaited()
    manager._repository.write_coil_register.assert_not_awaited()


async def test_writes_allowed_again_after_read_only_disabled():
    """Toggling read-only off restores write access immediately."""
    manager = _manager()
    manager._repository = _repository()
    manager.read_only = True
    with pytest.raises(ReadOnlyModeError):
        await manager.write_holding_register("holding_3", 1)

    manager.read_only = False
    assert await manager.write_holding_register("holding_3", 1) is True
    manager._repository.write_holding_register.assert_awaited_once_with("holding_3", 1)


async def test_queued_write_rejects_after_read_only_flip():
    """A write queued behind the I/O lock re-checks read-only and fails."""
    manager = _manager()
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking_write(_name, _value):
        started.set()
        await release.wait()
        return True

    manager._repository = _repository(
        write_holding_register=blocking_write,
        read_holding_register=AsyncMock(return_value=1),
    )

    first = asyncio.create_task(manager.write_holding_register("holding_3", 1))
    await started.wait()
    queued = asyncio.create_task(manager.write_holding_register("holding_3", 2))
    await asyncio.sleep(0)

    manager.read_only = True
    release.set()

    assert await first is True
    with pytest.raises(ReadOnlyModeError):
        await queued


async def test_wait_for_pending_writes_waits_for_active_write():
    """The read-only barrier only finishes after the active write releases."""
    manager = _manager()
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking_write(_name, _value):
        started.set()
        await release.wait()
        return True

    manager._repository = _repository(
        write_holding_register=blocking_write,
        read_holding_register=AsyncMock(return_value=1),
    )

    write_task = asyncio.create_task(manager.write_holding_register("holding_3", 1))
    await started.wait()
    drain_task = asyncio.create_task(manager.wait_for_pending_writes())
    await asyncio.sleep(0)
    assert not drain_task.done()

    release.set()
    await write_task
    await drain_task


async def test_coordinator_notify_failure_is_swallowed():
    """A failing async_set_updated_data only warns."""

    # Sync double (HA callback is synchronous); must raise inline so the
    # production try/except swallows it instead of leaving an
    # un-awaited coroutine behind.
    def raising_notify(_data):
        raise RuntimeError("listener boom")

    manager = _manager()
    manager._repository = _repository()
    manager.coordinator = SimpleNamespace(
        data={"holding_3": {"value": 0}},
        async_set_updated_data=raising_notify,
    )
    assert await manager.write_holding_register("holding_3", 1) is True


async def test_refresh_connection_success_and_failure():
    manager = _manager()
    manager._session.reconnect_with_new_client = AsyncMock()
    await manager.refresh_connection()
    manager._session.reconnect_with_new_client.assert_awaited_once()

    manager._session.reconnect_with_new_client = AsyncMock(
        side_effect=OSError("link down")
    )
    with pytest.raises(OSError):
        await manager.refresh_connection()


async def test_read_raw_snapshot_delegates():
    manager = _manager()
    manager._repository = _repository()
    snapshot = await manager.read_raw_snapshot()
    assert snapshot == ({"input": {}}, {})
    manager._repository.read_raw_snapshot.assert_awaited_once()


def test_transport_metrics_and_error_shim():
    manager = _manager(
        client=SimpleNamespace(
            connected=True,
            last_read_at=10.0,
            last_write_at=20.0,
            last_error_at=30.0,
            last_error="boom",
            error_counts={"read_timeout": 1},
        )
    )
    assert manager.is_connected is True
    assert manager.last_read_at == 10.0
    assert manager.last_write_at == 20.0
    assert manager.last_error_at == 30.0
    assert manager.last_error == "boom"
    assert manager.error_counts == {"read_timeout": 1}
    assert ModbusDataManager._is_modbus_error([1, 2, 3]) is False
    assert ModbusTransportSession.is_modbus_error([1, 2, 3]) is False


def test_transport_metrics_absent_without_client():
    manager = _manager(client=None)
    assert manager.is_connected is False
    assert manager.last_read_at is None
    assert manager.last_write_at is None
    assert manager.last_error_at is None
    assert manager.last_error is None
    assert manager.error_counts == {}


def test_update_last_triggered_delegates():
    manager = _manager()
    manager._update_last_triggered({"input_40": {"value": 2150}})
