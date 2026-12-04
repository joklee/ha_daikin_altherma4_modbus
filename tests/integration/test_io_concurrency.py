"""End-to-end serialization across services, diagnostics and both managers.

The test drives the real Home Assistant integration path:

    hass.services.async_call / coordinator refresh / diagnostics
        ↓
    UnifiedWriteProxy / CoordinatorManager / ModbusIOBroker
        ↓
    both ModbusDataManager instances
        ↓
    recording fake client (transport boundary)

All operations are started concurrently. The shared ``ModbusIO`` must keep
every physical request contiguous; the recording client therefore asserts
both the operation order and the maximum observed overlap.
"""

import asyncio

from homeassistant.const import CONF_HOST, CONF_PORT
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_daikin_altherma4_modbus.core.const import (
    CONF_UNIT_ID,
    DOMAIN,
)
from tests.fakes.modbus import RecordingModbusClient

HOST = "192.0.2.81"


async def _setup_demo_entry(hass):
    """Set up a demo entry so services and the real manager are available."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"{HOST}:502:1",
        data={CONF_HOST: HOST, CONF_PORT: 502, CONF_UNIT_ID: 1},
        options={"scan_interval": 5, "slow_scan_interval": 30, "demo_mode": True},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is True
    await hass.async_block_till_done()
    return entry


def _assert_contiguous(events: list[tuple[str, str]]) -> list[str]:
    """Assert that every start is immediately followed by its own end."""
    assert events, "expected recorded physical operations"
    assert len(events) % 2 == 0
    operations = []
    for index in range(0, len(events), 2):
        start_kind, operation = events[index]
        end_kind, end_operation = events[index + 1]
        assert start_kind == "start"
        assert end_kind == "end"
        assert end_operation == operation
        operations.append(operation)
    return operations


async def test_parallel_service_polls_and_diagnostics_share_one_lock(
    hass, enable_custom_integrations
):
    """A service write, both polls and diagnostics never overlap on the wire.

    The service call goes through Home Assistant's real service dispatch and
    the unified write proxy, the two coordinator refreshes exercise the normal
    and slow data managers, and diagnostics goes through the manager's broker.
    All four start together; only one physical request may be active at a time.
    """
    entry = await _setup_demo_entry(hass)
    manager = entry.runtime_data.manager
    normal = manager.normal_coordinator
    slow = manager.slow_coordinator

    # Replace the demo transports with one shared recording fake. Both data
    # managers observe the same physical link, as in production.
    client = RecordingModbusClient(connected=True, delay=0.01)
    normal.data_manager._session.client = client
    slow.data_manager._session.client = client

    await asyncio.gather(
        hass.services.async_call(
            DOMAIN,
            "set_operation_mode",
            {
                "config_entry_id": entry.entry_id,
                "operation_mode": "heat",
            },
            blocking=True,
        ),
        normal.async_refresh(),
        slow.async_refresh(),
        manager.diagnostics_snapshot(),
    )
    await hass.async_block_till_done()

    assert normal.last_update_success is True
    assert slow.last_update_success is True

    assert client.max_concurrent_operations == 1
    assert client.active_operations == 0
    operations = _assert_contiguous(client.events)

    # Both data managers and the service write really reached the transport.
    assert any(op.startswith("read_input_registers(") for op in operations)
    assert any(op.startswith("read_discrete_inputs(") for op in operations)
    assert any(op.startswith("read_coils(") for op in operations)
    assert any(op.startswith("read_holding_registers(") for op in operations)
    assert any(op.startswith("write_holding_register(") for op in operations)
