"""Test service actions for ha_daikin_altherma4_modbus integration."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.service import ServiceCall, ServiceValidationError

from custom_components.ha_daikin_altherma4_modbus.core.const import (
    DOMAIN,
    HVAC_COOL,
    HVAC_HEAT,
    HVAC_OFF,
    SERVICE_REFRESH_CONNECTION,
    SERVICE_SET_ADDITIONAL_ZONE_SETPOINT,
    SERVICE_SET_ADDITIONAL_ZONE_STATE,
    SERVICE_SET_COOLING_OFFSET,
    SERVICE_SET_DHW_BOOSTER_MODE,
    SERVICE_SET_DHW_SINGLE_HEATUP,
    SERVICE_SET_DHW_STATE,
    SERVICE_SET_HEATING_OFFSET,
    SERVICE_SET_MAIN_ZONE_STATE,
    SERVICE_SET_OPERATION_MODE,
    SERVICE_SET_POWER_LIMIT,
    SERVICE_SET_QUIET_MODE,
    SERVICE_SET_ROOM_COOLING_SETPOINT,
    SERVICE_SET_ROOM_HEATING_SETPOINT,
    SERVICE_SET_SMART_GRID_MODE,
    SERVICE_START_DHW_SINGLE_HEATUP,
)
from custom_components.ha_daikin_altherma4_modbus.integration.services import (
    SERVICE_REFRESH_CONNECTION_SCHEMA,
    SERVICE_SET_ADDITIONAL_ZONE_SETPOINT_SCHEMA,
    SERVICE_SET_ADDITIONAL_ZONE_STATE_SCHEMA,
    SERVICE_SET_COOLING_OFFSET_SCHEMA,
    SERVICE_SET_DHW_BOOSTER_MODE_SCHEMA,
    SERVICE_SET_DHW_SINGLE_HEATUP_SCHEMA,
    SERVICE_SET_DHW_STATE_SCHEMA,
    SERVICE_SET_HEATING_OFFSET_SCHEMA,
    SERVICE_SET_MAIN_ZONE_STATE_SCHEMA,
    SERVICE_SET_OPERATION_MODE_SCHEMA,
    SERVICE_SET_POWER_LIMIT_SCHEMA,
    SERVICE_SET_QUIET_MODE_SCHEMA,
    SERVICE_SET_ROOM_COOLING_SETPOINT_SCHEMA,
    SERVICE_SET_ROOM_HEATING_SETPOINT_SCHEMA,
    SERVICE_SET_SMART_GRID_MODE_SCHEMA,
    SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA,
    async_refresh_connection,
    async_set_additional_zone_setpoint,
    async_set_additional_zone_state,
    async_set_cooling_offset,
    async_set_dhw_booster_mode,
    async_set_dhw_single_heatup,
    async_set_dhw_state,
    async_set_heating_offset,
    async_set_main_zone_state,
    async_set_operation_mode,
    async_set_power_limit,
    async_set_quiet_mode,
    async_set_room_cooling_setpoint,
    async_set_room_heating_setpoint,
    async_set_smart_grid_mode,
    get_operation_mode_map,
    get_quiet_mode_map,
    get_smart_grid_mode_map,
)


@pytest.fixture
def hass():
    """Create a Home Assistant fixture."""
    hass = MagicMock(spec=HomeAssistant)
    hass.services = MagicMock()
    hass.services.async_register = MagicMock()
    hass.config_entries = MagicMock()
    return hass


@pytest.fixture
def mock_config_entry():
    """Create a mock config entry."""
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.state = ConfigEntryState.LOADED
    return entry


@pytest.fixture
def mock_runtime_data():
    """Create mock runtime data."""
    runtime_data = MagicMock()
    runtime_data.manager = AsyncMock()
    runtime_data.manager.host = "192.168.1.100"
    runtime_data.manager.port = 502
    runtime_data.coordinator = MagicMock()
    runtime_data.coordinator.data_manager = MagicMock()
    runtime_data.coordinator.data_manager.write_holding_register = AsyncMock(
        return_value=True
    )
    runtime_data.coordinator.data_manager.write_coil_register = AsyncMock(
        return_value=True
    )
    runtime_data.manager.get_all_data = MagicMock(
        return_value={"holding_16": {"value": 45.0}}
    )
    return runtime_data


async def test_write_session_wrapper_releases_on_exception(monkeypatch):
    """A failing write service still decrements the active session counter."""
    from custom_components.ha_daikin_altherma4_modbus.integration import (
        services as services_module,
    )

    manager = MagicMock()
    manager.begin_write_session = MagicMock()
    manager.end_write_session = MagicMock()
    entry = SimpleNamespace(runtime_data=SimpleNamespace(manager=manager))

    monkeypatch.setattr(
        services_module,
        "_get_entry_and_validate",
        lambda hass, entry_id: entry,
    )

    async def failing_handler(call):
        manager.begin_write_session.assert_called_once_with()
        raise RuntimeError("service boom")

    wrapped = services_module._track_write_session(failing_handler)
    call = SimpleNamespace(
        hass=object(),
        data={services_module.ATTR_CONFIG_ENTRY_ID: "entry-id"},
    )

    with pytest.raises(RuntimeError, match="service boom"):
        await wrapped(call)

    manager.begin_write_session.assert_called_once_with()
    manager.end_write_session.assert_called_once_with()


class TestServiceSetup:
    """Test service setup and registration."""

    def test_async_setup_registers_services(self, hass, monkeypatch):
        """Test that register_services registers services correctly."""
        # Ensure a fresh services module: a previous test module may have
        # patched integration.services in sys.modules (e.g. test_config_model
        # replaces register_services with a Mock), which would otherwise leave
        # HAS_HA in a stale/False state and skip registration entirely.
        import sys

        monkeypatch.delitem(
            sys.modules,
            "custom_components.ha_daikin_altherma4_modbus.integration.services",
            raising=False,
        )
        from custom_components.ha_daikin_altherma4_modbus.integration import (
            services as fresh_services,
        )

        assert fresh_services.HAS_HA, "expected real Home Assistant import"
        register_services = fresh_services.register_services
        register_services(hass)

        assert hass.services.async_register.call_count == 16

        # Check service registration calls
        calls = hass.services.async_register.call_args_list

        # Expected services in order
        expected_services = [
            (SERVICE_SET_OPERATION_MODE, SERVICE_SET_OPERATION_MODE_SCHEMA),
            (SERVICE_SET_DHW_STATE, SERVICE_SET_DHW_STATE_SCHEMA),
            (SERVICE_SET_MAIN_ZONE_STATE, SERVICE_SET_MAIN_ZONE_STATE_SCHEMA),
            (
                SERVICE_SET_ADDITIONAL_ZONE_STATE,
                SERVICE_SET_ADDITIONAL_ZONE_STATE_SCHEMA,
            ),
            (SERVICE_SET_SMART_GRID_MODE, SERVICE_SET_SMART_GRID_MODE_SCHEMA),
            (SERVICE_SET_QUIET_MODE, SERVICE_SET_QUIET_MODE_SCHEMA),
            (SERVICE_SET_DHW_BOOSTER_MODE, SERVICE_SET_DHW_BOOSTER_MODE_SCHEMA),
            (SERVICE_SET_DHW_SINGLE_HEATUP, SERVICE_SET_DHW_SINGLE_HEATUP_SCHEMA),
            (
                SERVICE_START_DHW_SINGLE_HEATUP,
                SERVICE_START_DHW_SINGLE_HEATUP_SCHEMA,
            ),
            (SERVICE_SET_POWER_LIMIT, SERVICE_SET_POWER_LIMIT_SCHEMA),
            (SERVICE_SET_HEATING_OFFSET, SERVICE_SET_HEATING_OFFSET_SCHEMA),
            (SERVICE_SET_COOLING_OFFSET, SERVICE_SET_COOLING_OFFSET_SCHEMA),
            (
                SERVICE_SET_ROOM_HEATING_SETPOINT,
                SERVICE_SET_ROOM_HEATING_SETPOINT_SCHEMA,
            ),
            (
                SERVICE_SET_ROOM_COOLING_SETPOINT,
                SERVICE_SET_ROOM_COOLING_SETPOINT_SCHEMA,
            ),
            (
                SERVICE_SET_ADDITIONAL_ZONE_SETPOINT,
                SERVICE_SET_ADDITIONAL_ZONE_SETPOINT_SCHEMA,
            ),
            (SERVICE_REFRESH_CONNECTION, SERVICE_REFRESH_CONNECTION_SCHEMA),
        ]

        for i, (service_name, schema) in enumerate(expected_services):
            assert calls[i][0][0] == DOMAIN
            assert calls[i][0][1] == service_name
            # Schema comparison skipped due to object recreation on module reload


class TestSetOperationModeService:
    """Test set_operation_mode service."""

    async def test_set_operation_mode_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful operation mode setting."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_OPERATION_MODE,
            data={
                "config_entry_id": "test_entry_id",
                "operation_mode": "heat",
            },
        )

        # Execute service call
        await async_set_operation_mode(call)

        # Verify the write was called
        operation_mode_map = get_operation_mode_map()
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_3", operation_mode_map["heat"]
        )

    async def test_set_operation_mode_invalid_entry(self, hass):
        """Test service with invalid config entry."""

        # Setup
        hass.config_entries.async_get_entry.return_value = None

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_OPERATION_MODE,
            data={
                "config_entry_id": "invalid_entry_id",
                "operation_mode": "heat",
            },
        )

        # Execute and expect error
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_operation_mode(call)

    async def test_set_operation_mode_entry_not_loaded(self, hass, mock_config_entry):
        """Test service with entry not loaded."""

        # Setup
        mock_config_entry.state = ConfigEntryState.NOT_LOADED
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_OPERATION_MODE,
            data={
                "config_entry_id": "test_entry_id",
                "operation_mode": "heat",
            },
        )

        # Execute and expect error
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_operation_mode(call)

    async def test_set_operation_mode_invalid_mode(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test service with invalid operation mode."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call with invalid mode
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_OPERATION_MODE,
            data={
                "config_entry_id": "test_entry_id",
                "operation_mode": "invalid_mode",
            },
        )

        # Execute and expect error
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_operation_mode(call)


class TestSetDHWStateService:
    """Test set_dhw_state service."""

    async def test_set_dhw_state_on_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful DHW state set to on."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_DHW_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": True,
            },
        )

        # Execute service call
        await async_set_dhw_state(call)

        # Verify the write was called with the canonical coil name
        mock_runtime_data.coordinator.data_manager.write_coil_register.assert_called_once_with(
            "coil_1", True
        )

    async def test_set_dhw_state_off_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful DHW state set to off."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_DHW_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": False,
            },
        )

        # Execute service call
        await async_set_dhw_state(call)

        # Verify the write was called with the canonical coil name
        mock_runtime_data.coordinator.data_manager.write_coil_register.assert_called_once_with(
            "coil_1", False
        )

    async def test_set_dhw_state_invalid_entry(self, hass):
        """Test service with invalid config entry."""

        # Setup
        hass.config_entries.async_get_entry.return_value = None

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_DHW_STATE,
            data={
                "config_entry_id": "invalid_entry_id",
                "state": True,
            },
        )

        # Execute and expect error
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_dhw_state(call)


class TestSetMainZoneStateService:
    """Test set_main_zone_state service."""

    async def test_set_main_zone_state_on_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful main zone state set to on."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_MAIN_ZONE_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": True,
            },
        )

        # Execute service call
        await async_set_main_zone_state(call)

        # Verify the write was called with the canonical coil name
        mock_runtime_data.coordinator.data_manager.write_coil_register.assert_called_once_with(
            "coil_2", True
        )

    async def test_set_main_zone_state_off_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful main zone state set to off."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_MAIN_ZONE_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": False,
            },
        )

        # Execute service call
        await async_set_main_zone_state(call)

        # Verify the write was called with the canonical coil name
        mock_runtime_data.coordinator.data_manager.write_coil_register.assert_called_once_with(
            "coil_2", False
        )


class TestSetAdditionalZoneStateService:
    """Test set_additional_zone_state service."""

    async def test_set_additional_zone_state_on_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful additional zone state set to on."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_ADDITIONAL_ZONE_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": True,
            },
        )

        # Execute service call
        await async_set_additional_zone_state(call)

        # Verify the write was called with the canonical coil name
        mock_runtime_data.coordinator.data_manager.write_coil_register.assert_called_once_with(
            "coil_3", True
        )

    async def test_set_additional_zone_state_off_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful additional zone state set to off."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_ADDITIONAL_ZONE_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": False,
            },
        )

        # Execute service call
        await async_set_additional_zone_state(call)

        # Verify the write was called with the canonical coil name
        mock_runtime_data.coordinator.data_manager.write_coil_register.assert_called_once_with(
            "coil_3", False
        )


class TestServiceSchemas:
    """Test service validation schemas."""

    def test_set_operation_mode_schema_valid(self):
        """Test valid schema validation for set_operation_mode."""
        valid_data = {
            "config_entry_id": "test_entry_id",
            "operation_mode": "heat",
        }

        # Should not raise exception
        SERVICE_SET_OPERATION_MODE_SCHEMA(valid_data)

    def test_set_operation_mode_schema_invalid_mode(self):
        """Test invalid operation mode in schema."""
        invalid_data = {
            "config_entry_id": "test_entry_id",
            "operation_mode": "invalid_mode",
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_OPERATION_MODE_SCHEMA(invalid_data)

    def test_set_operation_mode_schema_missing_required(self):
        """Test missing required fields in schema."""
        invalid_data = {
            "config_entry_id": "test_entry_id",
            # Missing operation_mode
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_OPERATION_MODE_SCHEMA(invalid_data)

    def test_set_dhw_state_schema_valid(self):
        """Test valid schema validation for set_dhw_state."""
        valid_data = {
            "config_entry_id": "test_entry_id",
            "state": True,
        }

        # Should not raise exception
        SERVICE_SET_DHW_STATE_SCHEMA(valid_data)

    def test_set_dhw_state_schema_invalid_state(self):
        """Test invalid state in set_dhw_state schema."""
        invalid_data = {
            "config_entry_id": "test_entry_id",
            "state": "invalid",
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_DHW_STATE_SCHEMA(invalid_data)

    def test_set_dhw_state_schema_missing_required(self):
        """Test missing required fields in set_dhw_state schema."""
        invalid_data = {
            # Missing config_entry_id and state
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_DHW_STATE_SCHEMA(invalid_data)

    def test_set_main_zone_state_schema_valid(self):
        """Test valid schema validation for set_main_zone_state."""
        valid_data = {
            "config_entry_id": "test_entry_id",
            "state": True,
        }

        # Should not raise exception
        SERVICE_SET_MAIN_ZONE_STATE_SCHEMA(valid_data)

    def test_set_main_zone_state_schema_missing_required(self):
        """Test missing required fields in set_main_zone_state schema."""
        invalid_data = {
            "config_entry_id": "test_entry_id",
            # Missing state
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_MAIN_ZONE_STATE_SCHEMA(invalid_data)

    def test_set_additional_zone_state_schema_valid(self):
        """Test valid schema validation for set_additional_zone_state."""
        valid_data = {
            "config_entry_id": "test_entry_id",
            "state": False,
        }

        # Should not raise exception
        SERVICE_SET_ADDITIONAL_ZONE_STATE_SCHEMA(valid_data)

    def test_set_additional_zone_state_schema_missing_required(self):
        """Test missing required fields in set_additional_zone_state schema."""
        invalid_data = {
            # Missing config_entry_id and state
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_ADDITIONAL_ZONE_STATE_SCHEMA(invalid_data)


class TestSetSmartGridModeService:
    """Test set_smart_grid_mode service."""

    async def test_set_smart_grid_mode_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test successful Smart Grid mode setting."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_SMART_GRID_MODE,
            data={
                "config_entry_id": "test_entry_id",
                "smart_grid_mode": "recommended_on",
            },
        )

        # Execute service call
        await async_set_smart_grid_mode(call)

        # Verify the write was called
        smart_grid_mode_map = get_smart_grid_mode_map()
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_56", smart_grid_mode_map["recommended_on"]
        )

    async def test_set_smart_grid_mode_invalid_entry(self, hass):
        """Test service with invalid config entry."""

        # Setup
        hass.config_entries.async_get_entry.return_value = None

        # Create service call
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_SMART_GRID_MODE,
            data={
                "config_entry_id": "invalid_entry_id",
                "smart_grid_mode": "recommended_on",
            },
        )

        # Execute and expect error
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_smart_grid_mode(call)

    async def test_set_smart_grid_mode_invalid_mode(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test service with invalid Smart Grid mode."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call with invalid mode
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_SMART_GRID_MODE,
            data={
                "config_entry_id": "test_entry_id",
                "smart_grid_mode": "invalid_mode",
            },
        )

        # Execute and expect error
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_smart_grid_mode(call)


class TestServiceSchemasExtended:
    """Extended schema validation tests for all services."""

    def test_set_smart_grid_mode_schema_valid(self):
        """Test valid schema validation for set_smart_grid_mode."""
        valid_data = {
            "config_entry_id": "test_entry_id",
            "smart_grid_mode": "recommended_on",
        }

        # Should not raise exception
        SERVICE_SET_SMART_GRID_MODE_SCHEMA(valid_data)

    def test_set_smart_grid_mode_schema_invalid_mode(self):
        """Test invalid Smart Grid mode in schema."""
        invalid_data = {
            "config_entry_id": "test_entry_id",
            "smart_grid_mode": "invalid_mode",
        }

        with pytest.raises(vol.Invalid):
            SERVICE_SET_SMART_GRID_MODE_SCHEMA(invalid_data)

    async def test_set_smart_grid_mode_schema_missing_required(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Test missing required fields in set_smart_grid_mode schema."""

        # Setup
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry

        # Create service call with missing smart_grid_mode
        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_SMART_GRID_MODE,
            data={
                "config_entry_id": "test_entry_id",
                # Missing smart_grid_mode
            },
        )

        # Execute and expect error (service handler validates required fields)
        with pytest.raises(
            ServiceValidationError,
        ):
            await async_set_smart_grid_mode(call)


class TestOperationModeMapping:
    """Test operation mode mapping."""

    def test_operation_mode_mapping(self):
        """Test that operation mode mapping is correct."""
        operation_mode_map = get_operation_mode_map()
        assert operation_mode_map["off"] == HVAC_OFF
        assert operation_mode_map["heat"] == HVAC_HEAT
        assert operation_mode_map["cool"] == HVAC_COOL


class TestSmartGridModeMapping:
    """Test Smart Grid mode mapping."""

    def test_smart_grid_mode_mapping(self):
        """Test that Smart Grid mode mapping is correct."""
        smart_grid_mode_map = get_smart_grid_mode_map()
        assert smart_grid_mode_map["free_running"] == 0
        assert smart_grid_mode_map["forced_off"] == 1
        assert smart_grid_mode_map["recommended_on"] == 2
        assert smart_grid_mode_map["forced_on"] == 3


class TestRemainingServiceHandlers:
    """Success paths for the write-heavy service handlers."""

    def _call(self, hass, mock_config_entry, mock_runtime_data, service, data):
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry
        return ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=service,
            data={"config_entry_id": "test_entry_id", **data},
        )

    async def test_set_quiet_mode_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        mode = next(iter(get_quiet_mode_map()))
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_QUIET_MODE,
            {"quiet_mode": mode},
        )
        await async_set_quiet_mode(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_9", get_quiet_mode_map()[mode]
        )

    async def test_set_dhw_booster_mode_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_DHW_BOOSTER_MODE,
            {"booster_mode": True},
        )
        await async_set_dhw_booster_mode(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_13", 1
        )

    async def test_set_dhw_single_heatup_without_setpoint(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_DHW_SINGLE_HEATUP,
            {"single_heatup": True},
        )
        await async_set_dhw_single_heatup(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_15", 1
        )

    async def test_set_dhw_single_heatup_with_setpoint(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_DHW_SINGLE_HEATUP,
            {"single_heatup": True, "setpoint": 45.0},
        )
        await async_set_dhw_single_heatup(call)
        assert (
            mock_runtime_data.coordinator.data_manager.write_holding_register.call_count
            == 2
        )
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_any_call(
            "holding_15", 1
        )
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_any_call(
            "holding_16", 4500
        )

    async def test_set_dhw_single_heatup_serializes_concurrent_calls(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """Overlapping service calls must not interleave their writes."""
        writer = mock_runtime_data.coordinator.data_manager
        writer.read_holding_register = AsyncMock(return_value=4500)

        first_write_started = asyncio.Event()
        release_first_write = asyncio.Event()
        active_writes = 0
        max_active_writes = 0

        async def _write(register_name, value):
            nonlocal active_writes, max_active_writes
            active_writes += 1
            max_active_writes = max(max_active_writes, active_writes)
            if register_name == "holding_16" and not first_write_started.is_set():
                first_write_started.set()
                await release_first_write.wait()
            active_writes -= 1
            return True

        writer.write_holding_register = AsyncMock(side_effect=_write)

        first = asyncio.create_task(
            async_set_dhw_single_heatup(
                self._call(
                    hass,
                    mock_config_entry,
                    mock_runtime_data,
                    SERVICE_SET_DHW_SINGLE_HEATUP,
                    {"single_heatup": True, "setpoint": 50.0},
                )
            )
        )
        await first_write_started.wait()

        second = asyncio.create_task(
            async_set_dhw_single_heatup(
                self._call(
                    hass,
                    mock_config_entry,
                    mock_runtime_data,
                    SERVICE_SET_DHW_SINGLE_HEATUP,
                    {"single_heatup": True, "setpoint": 52.0},
                )
            )
        )
        await asyncio.sleep(0)

        # The second call is parked on the per-entry lock: no second write.
        assert writer.write_holding_register.await_count == 1
        assert max_active_writes == 1

        release_first_write.set()
        await asyncio.gather(first, second)

        assert max_active_writes == 1

    async def test_set_power_limit_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_POWER_LIMIT,
            {"power_limit": 3.5},
        )
        await async_set_power_limit(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_58", 3500
        )

    async def test_set_heating_offset_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_HEATING_OFFSET,
            {"offset": 2.5},
        )
        await async_set_heating_offset(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_54", 250
        )

    async def test_set_cooling_offset_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_COOLING_OFFSET,
            {"offset": -1.5},
        )
        await async_set_cooling_offset(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_55", -150
        )

    async def test_set_room_heating_setpoint_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_ROOM_HEATING_SETPOINT,
            {"setpoint": 21.0},
        )
        await async_set_room_heating_setpoint(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_6", 2100
        )

    async def test_set_room_cooling_setpoint_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_ROOM_COOLING_SETPOINT,
            {"setpoint": 25.0},
        )
        await async_set_room_cooling_setpoint(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_7", 2500
        )

    async def test_set_additional_zone_setpoint_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_ADDITIONAL_ZONE_SETPOINT,
            {"setpoint": 40.0},
        )
        await async_set_additional_zone_setpoint(call)
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_called_once_with(
            "holding_63", 4000
        )

    async def test_refresh_connection_success(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        mock_runtime_data.manager.refresh_connection = AsyncMock()
        call = self._call(
            hass, mock_config_entry, mock_runtime_data, SERVICE_REFRESH_CONNECTION, {}
        )
        await async_refresh_connection(call)
        mock_runtime_data.manager.refresh_connection.assert_awaited_once()


class TestServiceWriteFailures:
    """Transport failures must surface as HomeAssistantError (Silver)."""

    async def test_write_failure_raises_homeassistant_error(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """A dead transport during a service write raises HomeAssistantError."""
        from homeassistant.exceptions import HomeAssistantError

        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry
        mock_runtime_data.coordinator.data_manager.write_holding_register = AsyncMock(
            side_effect=OSError("dead gateway")
        )

        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_OPERATION_MODE,
            data={
                "config_entry_id": "test_entry_id",
                "operation_mode": "heat",
            },
        )

        with pytest.raises(HomeAssistantError) as exc_info:
            await async_set_operation_mode(call)
        assert "holding_3" in str(exc_info.value.translation_placeholders)

    async def test_coil_write_failure_raises_homeassistant_error(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        """A dead transport during a coil write raises HomeAssistantError."""
        from homeassistant.exceptions import HomeAssistantError

        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry
        mock_runtime_data.coordinator.data_manager.write_coil_register = AsyncMock(
            side_effect=OSError("dead gateway")
        )

        call = ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=SERVICE_SET_DHW_STATE,
            data={
                "config_entry_id": "test_entry_id",
                "state": True,
            },
        )

        with pytest.raises(HomeAssistantError):
            await async_set_dhw_state(call)


class TestReadOnlyModeServices:
    """Read-only mode blocks every write service except refresh_connection."""

    def _call(self, hass, mock_config_entry, mock_runtime_data, service, data):
        mock_config_entry.runtime_data = mock_runtime_data
        hass.config_entries.async_get_entry.return_value = mock_config_entry
        return ServiceCall(
            hass=hass,
            domain=DOMAIN,
            service=service,
            data={"config_entry_id": "test_entry_id", **data},
        )

    async def test_write_service_rejected_in_read_only(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        mock_runtime_data.manager.read_only = True
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_OPERATION_MODE,
            {"operation_mode": "heat"},
        )

        with pytest.raises(ServiceValidationError) as exc_info:
            await async_set_operation_mode(call)

        assert exc_info.value.translation_key == "read_only_mode"
        mock_runtime_data.coordinator.data_manager.write_holding_register.assert_not_awaited()

    async def test_refresh_connection_allowed_in_read_only(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        mock_runtime_data.manager.read_only = True
        mock_runtime_data.manager.refresh_connection = AsyncMock()
        call = self._call(
            hass, mock_config_entry, mock_runtime_data, SERVICE_REFRESH_CONNECTION, {}
        )

        await async_refresh_connection(call)

        mock_runtime_data.manager.refresh_connection.assert_awaited_once()

    async def test_guarded_write_maps_read_only_error(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        from homeassistant.exceptions import HomeAssistantError

        from custom_components.ha_daikin_altherma4_modbus.core.exceptions import (
            ReadOnlyModeError,
        )

        mock_runtime_data.manager.read_only = False
        mock_runtime_data.coordinator.data_manager.write_holding_register = AsyncMock(
            side_effect=ReadOnlyModeError("read-only")
        )
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_SET_OPERATION_MODE,
            {"operation_mode": "heat"},
        )

        with pytest.raises(HomeAssistantError) as exc_info:
            await async_set_operation_mode(call)

        assert exc_info.value.translation_key == "read_only_mode"

    async def test_start_heatup_rejected_in_read_only(
        self, hass, mock_config_entry, mock_runtime_data
    ):
        from custom_components.ha_daikin_altherma4_modbus.integration.services import (
            async_start_dhw_single_heatup,
        )

        mock_runtime_data.manager.read_only = True
        call = self._call(
            hass,
            mock_config_entry,
            mock_runtime_data,
            SERVICE_START_DHW_SINGLE_HEATUP,
            {"target_temperature": 55},
        )

        with pytest.raises(ServiceValidationError) as exc_info:
            await async_start_dhw_single_heatup(call)

        assert exc_info.value.translation_key == "read_only_mode"
