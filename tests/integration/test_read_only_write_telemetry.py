"""Regression: rejected writes must not touch the write telemetry timestamp.

``connection_last_write`` (and ``CoordinatorManager.last_write_at``) reads the
timestamp the Modbus client stamps after a successful write. Read-only mode
must reject writes before the client is reached, so the timestamp stays frozen.
After read-only is disabled, the next successful entity write must advance it
again.

The entities are real integration entities backed by a real ``ModbusDataManager``
and the demo Modbus client, so the whole path from entity to client telemetry is
exercised without hardware.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.ha_daikin_altherma4_modbus.core.data_manager import (
    ModbusDataManager,
)
from custom_components.ha_daikin_altherma4_modbus.entities.number import DaikinNumber
from custom_components.ha_daikin_altherma4_modbus.entities.select import DaikinSelect
from custom_components.ha_daikin_altherma4_modbus.entities.sensor import (
    ConnectionTimestampSensor,
)
from custom_components.ha_daikin_altherma4_modbus.entities.switch import (
    DaikinCoilSwitch,
    DaikinHoldingSwitch,
)
from custom_components.ha_daikin_altherma4_modbus.modbus.io import ModbusIO


class _RuntimeManager:
    """Expose the data manager's write stamp like ``CoordinatorManager``."""

    def __init__(self, data_manager):
        self._data_manager = data_manager

    @property
    def last_write_at(self):
        return self._data_manager.last_write_at


def _coordinator(manager):
    """Return a coordinator stand-in with the data the entities expect."""
    return SimpleNamespace(
        data={
            "coil_1": {"value": 0},
            "holding_3": {"value": 0},
            "holding_16": {"value": 48.0, "scale": 0.01},
            "holding_27": {"value": 0},
        },
        data_manager=manager,
        manager=_RuntimeManager(manager),
        async_request_refresh=AsyncMock(),
    )


def _entities(coordinator):
    """Build one entity of each write shape used by the integration."""
    entry = SimpleNamespace(entry_id="read-only-telemetry")
    return [
        DaikinCoilSwitch(
            coordinator,
            entry,
            address=1,
            register_name="coil_1",
            translation_key="coil_1",
        ),
        DaikinHoldingSwitch(
            coordinator,
            entry,
            address=3,
            register_name="holding_3",
            translation_key="holding_3",
        ),
        DaikinNumber(
            coordinator,
            entry,
            address=16,
            min_v=30,
            max_v=85,
            step=0.5,
            unit="°C",
            data_type=SimpleNamespace(scaling=0.01),
            register_name="holding_16",
            translation_key="holding_16",
        ),
        DaikinSelect(
            coordinator,
            entry,
            address=27,
            register_name="holding_27",
            enum_map={0: "off", 1: "on"},
            translation_key="holding_27",
        ),
    ]


def _write_attempts(entities):
    """Return one pending write call per entity, using different write paths."""
    switch, holding_switch, number, select = entities
    return [
        switch.async_turn_off(),
        holding_switch.async_turn_on(),
        number.async_set_native_value(50.0),
        select.async_select_option("on"),
    ]


async def test_read_only_keeps_write_timestamp_frozen_until_disabled():
    """Rejected writes leave the timestamp alone; a later real write updates it."""
    manager = ModbusDataManager(
        "192.0.2.10",
        502,
        ModbusIO(),
        demo_mode=True,
    )
    entities = _entities(_coordinator(manager))
    coordinator = entities[0].coordinator
    last_write = ConnectionTimestampSensor(
        coordinator,
        SimpleNamespace(entry_id="read-only-telemetry"),
        unique_id="connection_last_write",
        stamp_kind="write",
    )

    # Seed the telemetry with a real write.
    await entities[0].async_turn_on()
    baseline = last_write.native_value
    assert baseline is not None

    manager.read_only = True

    for attempt in _write_attempts(entities):
        with pytest.raises(HomeAssistantError) as err:
            await attempt
        assert err.value.translation_key == "read_only_mode"

    # No rejected write may reach the Modbus client and refresh the timestamp.
    assert last_write.native_value == baseline

    manager.read_only = False
    # Let the wall clock advance so the next stamp is observably newer.
    await asyncio.sleep(0.01)
    await entities[0].async_turn_off()

    assert last_write.native_value is not None
    assert last_write.native_value > baseline
