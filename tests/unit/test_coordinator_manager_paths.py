"""Unit tests for CoordinatorManager/UnifiedCoordinator paths (no HA needed)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from custom_components.ha_daikin_altherma4_modbus.integration.coordinator_manager import (
    CoordinatorManager,
    UnifiedCoordinator,
    UnifiedWriteProxy,
)


def _data_manager(client=None):
    """Fake data-manager metrics surface used by CoordinatorManager."""
    client = client or SimpleNamespace()
    return SimpleNamespace(
        is_connected=bool(getattr(client, "connected", False)),
        last_read_at=getattr(client, "last_read_at", None),
        last_write_at=getattr(client, "last_write_at", None),
        last_error_at=getattr(client, "last_error_at", None),
        last_error=getattr(client, "last_error", None),
        error_counts=getattr(client, "error_counts", None) or {},
    )


def _coordinator(
    *,
    shutdown=None,
    client=None,
    request_refresh=None,
    add_listener=None,
):
    coordinator = SimpleNamespace()
    if shutdown is not None:
        coordinator.async_shutdown = shutdown
    coordinator.data_manager = _data_manager(client)
    coordinator.async_request_refresh = request_refresh or AsyncMock(return_value=None)
    coordinator.async_add_listener = add_listener or MagicMock(return_value=MagicMock())
    return coordinator


def _manager(normal=None, slow=None, broker=None):
    manager = CoordinatorManager.__new__(CoordinatorManager)
    manager.normal_coordinator = normal or _coordinator()
    manager.slow_coordinator = slow or _coordinator()
    manager.coordinators = {
        "normal": manager.normal_coordinator,
        "slow": manager.slow_coordinator,
    }
    manager.broker = broker or SimpleNamespace(
        shutdown=AsyncMock(),
        reconnect=AsyncMock(),
        diagnostics_snapshot=AsyncMock(return_value=(None, {"input": {}}, {})),
    )
    manager.get_all_data = MagicMock(return_value={"a": 1})
    return manager


async def test_shutdown_delegates_disconnect_to_broker():
    manager = _manager()
    await manager.async_shutdown(disconnect_clients=True)
    manager.broker.shutdown.assert_awaited_once_with(True)


async def test_shutdown_skips_disconnect_when_not_requested():
    manager = _manager()
    await manager.async_shutdown(disconnect_clients=False)
    manager.broker.shutdown.assert_awaited_once_with(False)


async def test_shutdown_with_failing_coordinator_and_broker():
    async def boom():
        raise RuntimeError("shutdown failed")

    broker = SimpleNamespace(
        shutdown=AsyncMock(side_effect=RuntimeError("broker failed")),
        reconnect=AsyncMock(),
        diagnostics_snapshot=AsyncMock(),
    )
    manager = _manager(
        normal=_coordinator(shutdown=boom, client=None),
        slow=_coordinator(),
        broker=broker,
    )
    await manager.async_shutdown(disconnect_clients=True)


def test_device_reachable_requires_all_poll_groups():
    """Reachable only when every poll group succeeded without failures."""
    healthy = SimpleNamespace(last_update_success=True)
    healthy._consecutive_failures = 0
    failing = SimpleNamespace(last_update_success=False)
    failing._consecutive_failures = 3
    manager = _manager(normal=healthy, slow=failing)

    # One working group is not enough: the device is degraded, not healthy.
    assert manager.device_reachable is False
    assert manager.input_registers_readable is True
    assert manager.holding_registers_readable is False
    assert manager.device_status == "degraded"
    assert manager.max_consecutive_failures == 3

    failing.last_update_success = True
    failing._consecutive_failures = 0
    assert manager.device_reachable is True
    assert manager.device_status == "ok"

    healthy.last_update_success = False
    healthy._consecutive_failures = 1
    assert manager.device_reachable is False
    assert manager.device_status == "degraded"
    assert manager.max_consecutive_failures == 1


def test_device_status_unreachable_without_success():
    """No successful poll yet means unreachable, zero failures."""
    manager = _manager(
        normal=SimpleNamespace(last_update_success=None),
        slow=SimpleNamespace(last_update_success=None),
    )
    assert manager.device_reachable is False
    assert manager.input_registers_readable is False
    assert manager.holding_registers_readable is False
    assert manager.tcp_connected is False
    assert manager.device_status == "unreachable"
    assert manager.max_consecutive_failures == 0


def test_device_status_degraded_with_link_but_no_polls():
    """A held TCP link without successful polls is degraded, not unreachable."""
    manager = _manager(
        normal=_coordinator(client=SimpleNamespace(connected=True)),
        slow=_coordinator(client=SimpleNamespace(connected=False)),
    )
    assert manager.tcp_connected is True
    assert manager.device_reachable is False
    assert manager.device_status == "degraded"


async def test_get_coordinator_and_delegates():
    manager = _manager()
    assert manager.get_coordinator("normal") is manager.normal_coordinator
    assert manager.get_coordinator("nope") is None
    await manager.async_request_refresh_all()
    manager.normal_coordinator.async_request_refresh.assert_awaited_once()
    manager.slow_coordinator.async_request_refresh.assert_awaited_once()


async def test_refresh_connection_success_and_failure():
    manager = _manager()
    await manager.refresh_connection()
    manager.broker.reconnect.assert_awaited_once()
    manager.normal_coordinator.async_request_refresh.assert_awaited_once()
    manager.slow_coordinator.async_request_refresh.assert_awaited_once()

    manager.broker.reconnect = AsyncMock(side_effect=OSError("down"))
    try:
        await manager.refresh_connection()
    except OSError:
        pass
    else:
        raise AssertionError("expected OSError")


async def test_diagnostics_snapshot_delegates_to_broker():
    manager = _manager()
    result = await manager.diagnostics_snapshot()
    assert result == (None, {"input": {}}, {})
    manager.broker.diagnostics_snapshot.assert_awaited_once()


async def test_write_proxy_fires_event_only_on_result():
    hass = SimpleNamespace(bus=SimpleNamespace(async_fire=MagicMock()))
    normal = _coordinator()
    normal.hass = hass
    slow_data_manager = SimpleNamespace(
        write_holding_register=AsyncMock(return_value=None),
        write_coil_register=AsyncMock(return_value=True),
    )
    slow = _coordinator()
    slow.data_manager = slow_data_manager
    proxy = UnifiedWriteProxy(normal, slow)

    assert await proxy.write_holding_register("holding_3", 1) is None
    hass.bus.async_fire.assert_not_called()

    slow_data_manager.write_holding_register = AsyncMock(return_value=True)
    assert await proxy.write_holding_register("holding_3", 1) is True
    hass.bus.async_fire.assert_called_once()

    assert await proxy.write_coil_register("coil_1", True) is True
    assert hass.bus.async_fire.call_count == 2


async def test_write_proxy_reads_delegate_to_data_manager():
    """Direct reads go through the data manager, which owns the lock."""
    read_holding = AsyncMock(return_value=4800)
    read_coil = AsyncMock(return_value=True)
    normal = _coordinator()
    slow = _coordinator()
    slow.data_manager = SimpleNamespace(
        read_holding_register=read_holding,
        read_coil_register=read_coil,
    )
    proxy = UnifiedWriteProxy(normal, slow)

    assert await proxy.read_holding_register("holding_16") == 4800
    read_holding.assert_awaited_once_with("holding_16")
    assert await proxy.read_coil_register("coil_1") is True
    read_coil.assert_awaited_once_with("coil_1")


async def test_write_proxy_delegates_write_transaction_to_data_manager():
    """The proxy delegates writes without its own lock.

    Write + read-back atomicity is enforced inside
    ``ModbusDataManager.write_*`` (see test_data_manager), so the proxy must
    not hold the shared lock itself - asyncio.Lock is not reentrant and a
    nested acquire would deadlock.
    """
    write = AsyncMock(return_value=True)
    normal = _coordinator()
    normal.hass = SimpleNamespace(bus=SimpleNamespace(async_fire=MagicMock()))
    slow = _coordinator()
    slow.data_manager = SimpleNamespace(
        write_holding_register=write,
        write_coil_register=write,
    )
    proxy = UnifiedWriteProxy(normal, slow)

    assert await proxy.write_holding_register("holding_3", 1) is True
    write.assert_awaited_once_with("holding_3", 1)


def test_manager_shares_one_io_between_data_managers(monkeypatch):
    """Both data managers receive the exact same integration-wide ModbusIO."""
    from custom_components.ha_daikin_altherma4_modbus.integration import (
        coordinator_manager as manager_module,
    )

    seen = []

    class FakeCoordinator:
        def __init__(self, hass, data_manager, scan_interval):
            self.data_manager = data_manager
            self.scan_interval = scan_interval
            seen.append((data_manager, scan_interval))

    monkeypatch.setattr(
        manager_module, "DaikinAlthermaNormalCoordinator", FakeCoordinator
    )
    monkeypatch.setattr(
        manager_module, "DaikinAlthermaSlowCoordinator", FakeCoordinator
    )

    manager = CoordinatorManager(SimpleNamespace(), "host", 502)

    normal_data_manager = manager.normal_coordinator.data_manager
    slow_data_manager = manager.slow_coordinator.data_manager
    assert normal_data_manager.io is manager.io
    assert slow_data_manager.io is manager.io
    assert normal_data_manager.io is slow_data_manager.io
    assert manager.broker.io is manager.io
    assert normal_data_manager.read_only is False
    assert slow_data_manager.read_only is False
    assert seen == [(normal_data_manager, 10), (slow_data_manager, 600)]


async def test_manager_read_only_wiring_and_runtime_toggle(monkeypatch):
    """Read-only is wired into both data managers and can be toggled live."""
    from custom_components.ha_daikin_altherma4_modbus.integration import (
        coordinator_manager as manager_module,
    )

    class FakeCoordinator:
        def __init__(self, hass, data_manager, scan_interval):
            self.data_manager = data_manager

    monkeypatch.setattr(
        manager_module, "DaikinAlthermaNormalCoordinator", FakeCoordinator
    )
    monkeypatch.setattr(
        manager_module, "DaikinAlthermaSlowCoordinator", FakeCoordinator
    )

    manager = CoordinatorManager(SimpleNamespace(), "host", 502, read_only=True)

    assert manager.read_only is True
    assert manager.normal_coordinator.data_manager.read_only is True
    assert manager.slow_coordinator.data_manager.read_only is True

    await manager.set_read_only(False)
    assert manager.read_only is False
    assert manager.normal_coordinator.data_manager.read_only is False
    assert manager.slow_coordinator.data_manager.read_only is False


async def test_set_read_only_tracks_sessions_and_drains_after_flip():
    """Sessions count down safely and the I/O barrier sees the new flag."""
    from types import SimpleNamespace

    manager = CoordinatorManager.__new__(CoordinatorManager)
    manager.read_only = False
    manager._active_write_sessions = 0
    manager.host = "host"
    manager.port = 502
    observed = []

    class FakeDataManager:
        async def wait_for_pending_writes(self):
            observed.append(manager.read_only)

    manager.coordinators = {"normal": SimpleNamespace(data_manager=FakeDataManager())}

    assert manager.active_write_sessions == 0
    manager.begin_write_session()
    manager.begin_write_session()
    assert manager.active_write_sessions == 2
    manager.end_write_session()
    manager.end_write_session()
    manager.end_write_session()
    assert manager.active_write_sessions == 0

    await manager.set_read_only(True)
    assert manager.read_only is True
    assert observed == [True]


async def test_normal_poll_delegates_to_data_manager():
    """A coordinator poll delegates the whole transaction to the data manager."""
    from custom_components.ha_daikin_altherma4_modbus.integration.coordinator import (
        DaikinAlthermaNormalCoordinator,
    )

    coordinator = DaikinAlthermaNormalCoordinator.__new__(
        DaikinAlthermaNormalCoordinator
    )
    coordinator.data = {}
    coordinator._consecutive_failures = 0
    coordinator._unavailable_logged = False
    coordinator._connection_issue_created = False

    poll_normal = AsyncMock(return_value={"input_40": 1})
    coordinator.data_manager = SimpleNamespace(poll_normal=poll_normal)

    assert await coordinator._async_update_data() == {"input_40": 1}
    poll_normal.assert_awaited_once()


def _unified(manager=None):
    manager = manager or _manager()
    manager.async_request_refresh_all = AsyncMock()
    hass = SimpleNamespace(
        bus=SimpleNamespace(async_listen=MagicMock(return_value=MagicMock())),
        loop=None,
        async_create_task=None,
    )
    unified = UnifiedCoordinator.__new__(UnifiedCoordinator)
    # Bypass DataUpdateCoordinator.__init__ (needs a real hass instance).
    unified.manager = manager
    unified.normal_coordinator = manager.normal_coordinator
    unified.slow_coordinator = manager.slow_coordinator
    unified.data_manager = UnifiedWriteProxy(
        manager.normal_coordinator, manager.slow_coordinator
    )
    unified._unsubscribers = []
    unified._refresh_tasks = set()
    unified.hass = hass
    unified.async_set_updated_data = MagicMock()
    return unified, hass


async def test_unified_setup_and_shutdown():
    unified, _ = _unified()
    await unified.async_setup()
    assert len(unified._unsubscribers) == 3
    await unified.async_shutdown()
    assert unified._unsubscribers == []


async def test_unified_source_update_pushes_merged_data():
    unified, _ = _unified()
    unified._handle_source_coordinator_update()
    unified.async_set_updated_data.assert_called_once_with({"a": 1})


async def test_unified_write_event_schedules_refresh():
    unified, hass = _unified()

    def immediate(coro):
        return asyncio.ensure_future(coro)

    hass.async_create_task = immediate
    hass.loop = asyncio.get_running_loop()
    event = SimpleNamespace(data={"register_name": "holding_3", "value": 1})
    # call_soon_threadsafe runs on the test loop; pump until refresh happens.
    unified._handle_write_event(event)
    for _ in range(100):
        if unified.slow_coordinator.async_request_refresh.await_count >= 1:
            break
        await asyncio.sleep(0)
    assert unified.slow_coordinator.async_request_refresh.await_count >= 1
    assert unified.normal_coordinator.async_request_refresh.await_count >= 1


async def test_unified_manual_update_and_shutdown_with_tasks():
    unified, _ = _unified()
    assert await unified._async_update_data() == {"a": 1}

    async def hanging():
        await asyncio.sleep(60)

    task = asyncio.ensure_future(hanging())
    unified._refresh_tasks.add(task)
    await unified.async_shutdown()
    assert unified._refresh_tasks == set()
    assert task.cancelled() or task.done()
