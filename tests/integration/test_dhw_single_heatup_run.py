"""Tests for the start_dhw_single_heatup background service (issue #21).

The service writes setpoint + start request, returns immediately, and a
background task watches the DHW temperature until target, timeout or
cancel - then stops the request and fires an event. All tests stay
offline via demo entries and stubbed writers.
"""

import asyncio
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import ServiceCall, ServiceValidationError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_daikin_altherma4_modbus.core.const import (
    CONF_UNIT_ID,
    DOMAIN,
)
from custom_components.ha_daikin_altherma4_modbus.integration import (
    services as services_module,
)
from custom_components.ha_daikin_altherma4_modbus.integration.repair import (
    dhw_heatup_restore_issue_id,
)
from custom_components.ha_daikin_altherma4_modbus.integration.services import (
    _SINGLE_HEATUP_TASKS,
    EVENT_DHW_SINGLE_HEATUP_FINISHED,
    SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA,
    async_cancel_single_heatup,
    async_start_dhw_single_heatup,
)

HOST = "192.0.2.80"
ENTRY_ID_ATTRS = {"config_entry_id": "test_entry"}


@pytest.fixture(autouse=True)
async def _cleanup_tasks(hass):
    """Never leak background tasks between tests."""
    yield
    for task in list(_SINGLE_HEATUP_TASKS.values()):
        task.cancel()
    if _SINGLE_HEATUP_TASKS:
        await asyncio.gather(*_SINGLE_HEATUP_TASKS.values(), return_exceptions=True)
    _SINGLE_HEATUP_TASKS.clear()


async def _setup_demo(hass):
    """Set up a demo entry and return it with stubbed writer/temps."""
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


def _stub_io(entry, temp):
    """Replace writer + temperature source with controllable fakes."""
    writer = SimpleNamespace(
        write_holding_register=AsyncMock(return_value=True),
        write_coil_register=AsyncMock(return_value=True),
    )
    entry.runtime_data.coordinator.data_manager = writer
    manager = entry.runtime_data.manager
    manager.get_all_data = MagicMock(
        return_value={
            "input_43": {"value": temp},
            "coil_1": {"value": 1},
            "holding_16": {"value": 48.0, "scale": 0.01},
        }
    )
    return writer, manager


def _call(hass, entry_id, **data):
    return ServiceCall(
        hass=hass,
        domain=DOMAIN,
        service="start_dhw_single_heatup",
        data={"config_entry_id": entry_id, **data},
    )


def test_schema_accepts_valid_input():
    """A full valid payload passes validation."""
    validated = SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA(
        {
            "config_entry_id": "abc",
            "target_temperature": 48,
            "timeout": timedelta(minutes=30),
            "hysteresis": 0.5,
        }
    )
    assert validated["target_temperature"] == 48.0
    assert validated["timeout"] == timedelta(minutes=30)


def test_schema_rejects_invalid_input():
    """Missing/out-of-range values raise vol.Invalid."""
    base = {"config_entry_id": "abc", "target_temperature": 48.0}
    with pytest.raises(vol.Invalid):
        SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA(
            {"config_entry_id": "abc", "timeout": timedelta(minutes=30)}
        )
    with pytest.raises(vol.Invalid):
        SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA({**base, "target_temperature": 20.0})
    with pytest.raises(vol.Invalid):
        SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA(
            {**base, "timeout": timedelta(seconds=10)}
        )
    with pytest.raises(vol.Invalid):
        SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA({**base, "timeout": timedelta(hours=7)})
    with pytest.raises(vol.Invalid):
        SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA({**base, "hysteresis": 9.0})


async def test_start_writes_setpoint_and_request(hass, enable_custom_integrations):
    """Start writes holding_16 + holding_15 and tracks the task."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0)
    )

    writer.write_holding_register.assert_any_call("holding_16", 4800)
    writer.write_holding_register.assert_any_call("holding_15", 1)
    assert entry.entry_id in _SINGLE_HEATUP_TASKS
    assert not _SINGLE_HEATUP_TASKS[entry.entry_id].done()


async def test_background_run_holds_write_session(
    hass, enable_custom_integrations, monkeypatch
):
    """The background heat-up keeps a write session until it ends."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 30.0)
    entry = await _setup_demo(hass)
    _, manager = _stub_io(entry, temp=30.0)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0)
    )
    assert manager.active_write_sessions == 1

    await async_cancel_single_heatup(entry.entry_id)
    await hass.async_block_till_done()
    assert manager.active_write_sessions == 0


async def test_write_session_released_when_run_finishes(
    hass, enable_custom_integrations
):
    """The lease is released when the background run ends on its own."""
    entry = await _setup_demo(hass)
    _, manager = _stub_io(entry, temp=48.0)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0)
    )
    await hass.async_block_till_done()

    assert manager.active_write_sessions == 0


async def test_options_flow_refuses_read_only_while_heatup_runs(
    hass, enable_custom_integrations, monkeypatch
):
    """The options flow sees the background run as an active write session."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 30.0)
    entry = await _setup_demo(hass)
    _stub_io(entry, temp=30.0)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0)
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scan_interval": 5,
            "slow_scan_interval": 30,
            "read_only": True,
            "advanced_options": {"demo_mode": True},
        },
    )

    assert result["type"] == "form"
    assert result["errors"] == {"read_only": "read_only_busy"}
    assert entry.options.get("read_only", False) is False

    await async_cancel_single_heatup(entry.entry_id)
    await hass.async_block_till_done()


async def test_stopping_single_heatup_cancels_and_restores(
    hass, enable_custom_integrations, monkeypatch
):
    """Stopping via set_dhw_single_heatup cancels the run and restores state."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 30.0)
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=30.0)
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=50.0)
    )
    assert manager.active_write_sessions == 1

    await services_module.async_set_dhw_single_heatup(
        _call(hass, entry.entry_id, single_heatup=False)
    )
    await hass.async_block_till_done()

    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    assert manager.active_write_sessions == 0
    writer.write_holding_register.assert_any_call("holding_15", 0)
    writer.write_holding_register.assert_any_call("holding_16", 4800)
    assert len(events) == 1
    assert events[0].data["outcome"] == "cancelled"


async def test_read_only_cancel_defers_restore_until_disabled(
    hass, enable_custom_integrations, monkeypatch
):
    """A read-only cancel stores restore_pending and restores after disable."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 30.0)
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=30.0)
    device = {"holding_15": 1, "holding_16": 4800}
    writer.read_holding_register = AsyncMock(side_effect=lambda name: device[name])

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=50.0)
    )
    # The run has written its target to the device; that is what recovery
    # must detect before rolling the setpoint back to the pre-run value.
    device["holding_16"] = 5000
    manager.read_only = True
    await async_cancel_single_heatup(entry.entry_id)
    await hass.async_block_till_done()

    state = await services_module._async_load_dhw_state(hass, entry.entry_id)
    assert state is not None
    assert state["phase"] == "restore_pending"
    assert state["restore_failed"] is True
    writer.write_holding_register.assert_any_call("holding_16", 5000)

    manager.read_only = False
    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    writer.write_holding_register.assert_any_call("holding_15", 0)
    writer.write_holding_register.assert_any_call("holding_16", 4800)
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None


async def test_second_start_while_running_rejected(hass, enable_custom_integrations):
    """A second run for the same entry raises ServiceValidationError."""
    entry = await _setup_demo(hass)
    _stub_io(entry, temp=30.0)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0)
    )
    with pytest.raises(ServiceValidationError):
        await async_start_dhw_single_heatup(
            _call(hass, entry.entry_id, target_temperature=50.0)
        )


async def test_start_write_failure_raises_without_task(
    hass, enable_custom_integrations
):
    """A dead transport surfaces HomeAssistantError and starts nothing."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)
    writer.write_holding_register = AsyncMock(side_effect=OSError("dead gateway"))
    entry.runtime_data.coordinator.data_manager = writer

    with pytest.raises(HomeAssistantError):
        await async_start_dhw_single_heatup(
            _call(hass, entry.entry_id, target_temperature=48.0)
        )
    assert entry.entry_id not in _SINGLE_HEATUP_TASKS


async def test_run_reaches_target(hass, enable_custom_integrations):
    """Target reached: stop written, event fired, task popped."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=47.8)
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0, hysteresis=0.5)
    )
    # An eager task may already have finalized before registration.
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    assert len(events) == 1
    assert events[0].data["outcome"] == "reached"
    assert events[0].data["target_temperature"] == 48.0
    assert events[0].data["current_temperature"] == pytest.approx(47.8)


async def test_run_timeout(hass, enable_custom_integrations, monkeypatch):
    """Timeout: stop written, timeout outcome, task popped."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 0.05)
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(
            hass, entry.entry_id, target_temperature=48.0, timeout=timedelta(seconds=1)
        )
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    assert len(events) == 1
    assert events[0].data["outcome"] == "timeout"


async def test_cancel_stops_run(hass, enable_custom_integrations, monkeypatch):
    """Explicit cancel ends the run with a cancelled outcome."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 30.0)
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0, timeout=timedelta(hours=2))
    )
    assert entry.entry_id in _SINGLE_HEATUP_TASKS

    await async_cancel_single_heatup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert len(events) == 1
    assert events[0].data["outcome"] == "cancelled"


async def test_unload_cancels_running_heatup(hass, enable_custom_integrations):
    """Unload tears down a running heat-up (no writes after teardown)."""
    entry = await _setup_demo(hass)
    _stub_io(entry, temp=30.0)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0, timeout=timedelta(hours=2))
    )
    assert entry.entry_id in _SINGLE_HEATUP_TASKS

    assert await hass.config_entries.async_unload(entry.entry_id) is True
    await hass.async_block_till_done()

    assert entry.entry_id not in _SINGLE_HEATUP_TASKS


async def test_run_without_temperature_reading_waits_for_timeout(
    hass, enable_custom_integrations, monkeypatch
):
    """Unknown temperature never counts as reached."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 0.05)
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=None)
    manager.get_all_data = MagicMock(
        return_value={
            "coil_1": {"value": 1},
            "holding_16": {"value": 48.0},
        }
    )
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(
            hass, entry.entry_id, target_temperature=48.0, timeout=timedelta(seconds=1)
        )
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    assert events[0].data["outcome"] == "timeout"
    assert events[0].data["current_temperature"] is None
    writer.write_holding_register.assert_any_call("holding_15", 0)


async def test_start_enables_dhw_when_off_and_restores_after_reached(
    hass, enable_custom_integrations
):
    """DHW off: service enables coil_1 and restores off after target reached."""
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=47.8)
    manager.get_all_data = MagicMock(
        return_value={
            "input_43": {"value": 47.8},
            "coil_1": {"value": 0},
            "holding_16": {"value": 48.0},
        }
    )
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0, hysteresis=0.5)
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    writer.write_coil_register.assert_any_call("coil_1", True)
    writer.write_coil_register.assert_any_call("coil_1", False)
    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert len(events) == 1
    assert events[0].data["outcome"] == "reached"


async def test_start_leaves_dhw_on_when_already_on(hass, enable_custom_integrations):
    """DHW on: service touches neither the coil nor the restore path."""
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=47.8)
    manager.get_all_data = MagicMock(
        return_value={
            "input_43": {"value": 47.8},
            "coil_1": {"value": 1},
            "holding_16": {"value": 48.0},
        }
    )
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0, hysteresis=0.5)
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    writer.write_coil_register.assert_not_called()
    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert len(events) == 1
    assert events[0].data["outcome"] == "reached"


async def test_start_rejected_when_dhw_state_unknown(hass, enable_custom_integrations):
    """Unknown DHW state: start aborts with ServiceValidationError, no writes."""
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=47.8)
    manager.get_all_data = MagicMock(
        return_value={
            "input_43": {"value": 47.8},
            "holding_16": {"value": 48.0},
        }  # no coil_1 -> unknown
    )
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    with pytest.raises(ServiceValidationError):
        await async_start_dhw_single_heatup(
            _call(hass, entry.entry_id, target_temperature=48.0, hysteresis=0.5)
        )

    writer.write_coil_register.assert_not_called()
    writer.write_holding_register.assert_not_called()
    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    assert events == []


async def test_run_restore_failure_flagged_in_event(hass, enable_custom_integrations):
    """Failed final restore sets restore_failed in the finish event."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=47.8)

    async def flaky_write(register_name, value):
        if register_name == "holding_15" and value == 0:
            raise OSError("dead gateway")
        return True

    writer.write_holding_register = AsyncMock(side_effect=flaky_write)
    entry.runtime_data.coordinator.data_manager = writer
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0, hysteresis=0.5)
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data["outcome"] == "reached"
    assert events[0].data["restore_failed"] is True


async def test_start_rejected_when_previous_setpoint_unknown(
    hass, enable_custom_integrations
):
    """Unknown previous setpoint aborts before any write is attempted."""
    entry = await _setup_demo(hass)
    writer, manager = _stub_io(entry, temp=47.8)
    manager.get_all_data = MagicMock(
        return_value={
            "input_43": {"value": 47.8},
            "coil_1": {"value": 1},
            # no holding_16 -> previous setpoint unknown
        }
    )

    with pytest.raises(ServiceValidationError):
        await async_start_dhw_single_heatup(
            _call(hass, entry.entry_id, target_temperature=48.0)
        )

    writer.write_holding_register.assert_not_called()
    writer.write_coil_register.assert_not_called()
    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None


async def test_stale_temperature_does_not_count_as_reached(
    hass, enable_custom_integrations, monkeypatch
):
    """A stale reading above target must not end the run as reached."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 0.05)
    entry = await _setup_demo(hass)
    _, manager = _stub_io(entry, temp=60.0)
    manager.normal_coordinator.last_successful_poll = (
        time.monotonic() - services_module._DHW_MAX_DATA_AGE - 30
    )
    events = []
    hass.bus.async_listen(EVENT_DHW_SINGLE_HEATUP_FINISHED, events.append)

    await async_start_dhw_single_heatup(
        _call(
            hass,
            entry.entry_id,
            target_temperature=48.0,
            timeout=timedelta(seconds=1),
        )
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data["outcome"] == "timeout"
    assert events[0].data["data_stale"] is True
    assert events[0].data["current_temperature"] == pytest.approx(60.0)


async def test_restore_failure_creates_repair_issue_and_keeps_state(
    hass, enable_custom_integrations
):
    """A failed restore raises a repair issue and keeps recovery data."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=47.8)

    async def flaky_write(register_name, value):
        if register_name == "holding_15" and value == 0:
            raise OSError("dead gateway")
        return True

    writer.write_holding_register = AsyncMock(side_effect=flaky_write)
    entry.runtime_data.coordinator.data_manager = writer

    await async_start_dhw_single_heatup(
        _call(hass, entry.entry_id, target_temperature=48.0)
    )
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()

    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, dhw_heatup_restore_issue_id(entry)
    )
    assert issue is not None

    state = await services_module._async_load_dhw_state(hass, entry.entry_id)
    assert state is not None
    assert state["restore_failed"] is True


async def test_recovery_cleans_up_interrupted_start(hass, enable_custom_integrations):
    """A persisted 'starting' phase is rolled back on recovery."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)
    # Device still holds the setpoint the run wrote (48.0 C -> 4800).
    writer.read_holding_register = AsyncMock(return_value=4800)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "starting",
            "started_at": time.time() - 10,
            "deadline": time.time() + 3600,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": True,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    writer.write_holding_register.assert_any_call("holding_15", 0)
    writer.write_holding_register.assert_any_call("holding_16", 4500)
    writer.write_coil_register.assert_any_call("coil_1", False)
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None


async def test_recovery_resumes_active_run(
    hass, enable_custom_integrations, monkeypatch
):
    """A still-active persisted run is resumed and finishes normally."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 0.05)
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)

    async def read_register(name):
        return 1 if name == "holding_15" else 4800

    writer.read_holding_register = AsyncMock(side_effect=read_register)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "running",
            "started_at": time.time() - 10,
            "deadline": time.time() + 1,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": False,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    task = _SINGLE_HEATUP_TASKS.get(entry.entry_id)
    assert task is not None
    manager = entry.runtime_data.manager
    assert manager.active_write_sessions == 1
    await asyncio.wait_for(task, timeout=10)
    await hass.async_block_till_done()
    assert manager.active_write_sessions == 0

    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None


async def test_recovery_restore_failure_keeps_state_and_issue(
    hass, enable_custom_integrations
):
    """A failed recovery restore keeps the state and raises a repair issue."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)
    writer.write_holding_register = AsyncMock(side_effect=OSError("dead gateway"))
    writer.read_holding_register = AsyncMock(return_value=4800)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "starting",
            "started_at": time.time() - 10,
            "deadline": time.time() + 3600,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": True,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, dhw_heatup_restore_issue_id(entry)
    )
    assert issue is not None
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is not None


async def test_recovery_skips_restore_when_user_changed_setpoint(
    hass, enable_custom_integrations
):
    """A setpoint changed while HA was down is never overwritten."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)

    async def read_register(name):
        if name == "holding_15":
            return 0
        return 5000  # user set 50.0 C while HA was down

    writer.read_holding_register = AsyncMock(side_effect=read_register)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "starting",
            "started_at": time.time() - 10,
            "deadline": time.time() + 3600,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": True,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    # The heat-up request is still cleared, but neither the setpoint nor
    # the DHW state is touched and no repair issue is raised.
    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert all(
        call.args[0] != "holding_16"
        for call in writer.write_holding_register.await_args_list
    )
    writer.write_coil_register.assert_not_called()
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None
    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, dhw_heatup_restore_issue_id(entry))
        is None
    )


async def test_recovery_skips_setpoint_write_when_already_restored(
    hass, enable_custom_integrations
):
    """A setpoint already back at the previous value needs no rewrite."""
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)

    async def read_register(name):
        if name == "holding_15":
            return 0
        return 4500  # previous setpoint - run's write never landed

    writer.read_holding_register = AsyncMock(side_effect=read_register)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "starting",
            "started_at": time.time() - 10,
            "deadline": time.time() + 3600,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": True,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert all(
        call.args[0] != "holding_16"
        for call in writer.write_holding_register.await_args_list
    )
    # The DHW-off restore still runs: the coil change was ours.
    writer.write_coil_register.assert_any_call("coil_1", False)
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None


async def test_recovery_keeps_state_when_setpoint_unreadable(
    hass, enable_custom_integrations, monkeypatch
):
    """An unverifiable setpoint keeps recovery state instead of guessing."""
    issue_mock = MagicMock()
    monkeypatch.setattr(
        services_module, "async_create_dhw_heatup_restore_issue", issue_mock
    )
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)

    async def read_register(name):
        if name == "holding_15":
            return 0
        raise OSError("read failed")

    writer.read_holding_register = AsyncMock(side_effect=read_register)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "starting",
            "started_at": time.time() - 10,
            "deadline": time.time() + 3600,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": True,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    assert all(
        call.args[0] != "holding_16"
        for call in writer.write_holding_register.await_args_list
    )
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is not None
    issue_mock.assert_called_once()


async def test_recovery_does_not_resume_when_user_changed_setpoint(
    hass, enable_custom_integrations, monkeypatch
):
    """A persisted run is not resumed once the user changed the setpoint."""
    monkeypatch.setattr(services_module, "_DHW_RUN_STATUS_POLL_INTERVAL", 0.05)
    entry = await _setup_demo(hass)
    writer, _ = _stub_io(entry, temp=30.0)

    async def read_register(name):
        if name == "holding_15":
            return 1
        return 5000  # user set 50.0 C while HA was down

    writer.read_holding_register = AsyncMock(side_effect=read_register)
    await services_module._async_save_dhw_state(
        hass,
        entry.entry_id,
        {
            "phase": "running",
            "started_at": time.time() - 10,
            "deadline": time.time() + 3600,
            "target": 48.0,
            "hysteresis": 0.5,
            "restore_dhw_off": False,
            "dhw_coil_name": "coil_1",
            "previous_setpoint": 4500,
        },
    )

    await services_module.async_recover_dhw_single_heatup(hass, entry)
    await hass.async_block_till_done()

    # No background run is resumed; only the request register is cleared.
    assert entry.entry_id not in _SINGLE_HEATUP_TASKS
    writer.write_holding_register.assert_any_call("holding_15", 0)
    assert all(
        call.args[0] != "holding_16"
        for call in writer.write_holding_register.await_args_list
    )
    assert await services_module._async_load_dhw_state(hass, entry.entry_id) is None
