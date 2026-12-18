import importlib
import sys
import types
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


def _resolve_imposed_stub(value):
    """Stub for core.const.resolve_imposed_power_limit_max."""
    try:
        resolved = float(value)
    except (TypeError, ValueError):
        return 20.0
    return resolved if 1 <= resolved <= 30 else 20.0


@pytest.fixture(autouse=True)
def _restore_module_state():
    """Snapshot & restore ``sys.modules`` for stubbed namespaces.

    The loaders below re-import integration modules while stub modules are
    installed; without a restore, the re-import caches poisoned modules in
    ``sys.modules`` and breaks later real-HA tests in the same process.
    (Same pattern as tests/modbus/test_unload_shared_endpoint.py.)
    """
    prefixes = ("homeassistant", "custom_components")

    def _is_tracked(key: str) -> bool:
        return key.startswith(prefixes)

    snapshot = {key: module for key, module in sys.modules.items() if _is_tracked(key)}

    yield

    for key in [key for key in list(sys.modules) if _is_tracked(key)]:
        sys.modules.pop(key, None)
    sys.modules.update(snapshot)


def _reset_modules(*names: str) -> None:
    for name in names:
        sys.modules.pop(name, None)


def _install_fake_package(monkeypatch) -> str:
    package_name = "custom_components.ha_daikin_altherma4_modbus"
    package_path = (
        Path(__file__).resolve().parents[2]
        / "custom_components"
        / "ha_daikin_altherma4_modbus"
    )
    package_module = types.ModuleType(package_name)
    package_module.__path__ = [str(package_path)]
    package_module.NORMAL_SCAN_INTERVAL = 10
    monkeypatch.setitem(sys.modules, package_name, package_module)
    return package_name


def _install_common_homeassistant_stubs(monkeypatch) -> None:
    homeassistant = types.ModuleType("homeassistant")
    monkeypatch.setitem(sys.modules, "homeassistant", homeassistant)

    exceptions_module = types.ModuleType("homeassistant.exceptions")
    exceptions_module.ConfigEntryNotReady = Exception
    exceptions_module.ConfigEntryError = Exception
    exceptions_module.HomeAssistantError = type("HomeAssistantError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "homeassistant.exceptions", exceptions_module)

    const_module = types.ModuleType("homeassistant.const")
    const_module.CONF_HOST = "host"
    const_module.CONF_PORT = "port"
    const_module.EntityCategory = SimpleNamespace(DIAGNOSTIC="diagnostic")
    const_module.UnitOfTemperature = SimpleNamespace(CELSIUS="°C")
    monkeypatch.setitem(sys.modules, "homeassistant.const", const_module)

    core_module = types.ModuleType("homeassistant.core")
    core_module.HomeAssistant = object
    core_module.Event = object
    monkeypatch.setitem(sys.modules, "homeassistant.core", core_module)

    helpers_module = types.ModuleType("homeassistant.helpers")
    monkeypatch.setitem(sys.modules, "homeassistant.helpers", helpers_module)

    restore_state_module = types.ModuleType("homeassistant.helpers.restore_state")

    class FakeRestoreEntity:
        async def async_get_last_state(self):
            return None

    restore_state_module.RestoreEntity = FakeRestoreEntity
    monkeypatch.setitem(
        sys.modules, "homeassistant.helpers.restore_state", restore_state_module
    )

    update_coordinator_module = types.ModuleType(
        "homeassistant.helpers.update_coordinator"
    )

    class FakeDataUpdateCoordinator:
        def __init__(self, hass, logger, name, update_interval):
            self.hass = hass
            self.data = {}

        async def async_config_entry_first_refresh(self):
            return None

        async def async_request_refresh(self):
            return None

        def async_add_listener(self, callback):
            return lambda: None

        def async_set_updated_data(self, data):
            self.data = data

    class FakeCoordinatorEntity:
        def __init__(self, coordinator):
            self.coordinator = coordinator

        async def async_added_to_hass(self):
            return None

    update_coordinator_module.DataUpdateCoordinator = FakeDataUpdateCoordinator
    update_coordinator_module.CoordinatorEntity = FakeCoordinatorEntity
    update_coordinator_module.UpdateFailed = Exception
    monkeypatch.setitem(
        sys.modules,
        "homeassistant.helpers.update_coordinator",
        update_coordinator_module,
    )

    components_module = types.ModuleType("homeassistant.components")
    monkeypatch.setitem(sys.modules, "homeassistant.components", components_module)

    sensor_component_module = types.ModuleType("homeassistant.components.sensor")
    sensor_component_module.SensorEntity = type("FakeSensorEntity", (), {})
    # Add SensorStateClass for long-term statistics support
    sensor_component_module.SensorStateClass = type(
        "SensorStateClass",
        (),
        {
            "MEASUREMENT": "measurement",
            "TOTAL_INCREASING": "total_increasing",
        },
    )
    # Add SensorDeviceClass for device class enums
    sensor_component_module.SensorDeviceClass = type(
        "SensorDeviceClass",
        (),
        {
            "TEMPERATURE": "temperature",
            "POWER": "power",
            "RUNNING": "running",
            "PROBLEM": "problem",
            "TIMESTAMP": "timestamp",
            "SPEED": "speed",
            "PRESSURE": "pressure",
            "VOLUME_FLOW_RATE": "volume_flow_rate",
        },
    )
    monkeypatch.setitem(
        sys.modules, "homeassistant.components.sensor", sensor_component_module
    )
    select_component_module = types.ModuleType("homeassistant.components.select")
    select_component_module.SelectEntity = type("FakeSelectEntity", (), {})
    monkeypatch.setitem(
        sys.modules, "homeassistant.components.select", select_component_module
    )

    util_module = types.ModuleType("homeassistant.util")

    util_module = types.ModuleType("homeassistant.util")
    monkeypatch.setitem(sys.modules, "homeassistant.util", util_module)

    dt_module = types.ModuleType("homeassistant.util.dt")
    dt_module.parse_datetime = lambda value: datetime.fromisoformat(value)
    monkeypatch.setitem(sys.modules, "homeassistant.util.dt", dt_module)


def _load_config_flow_module(monkeypatch):
    _install_common_homeassistant_stubs(monkeypatch)
    package_name = _install_fake_package(monkeypatch)

    voluptuous_module = types.ModuleType("voluptuous")

    def _identity(value, default=None):
        return value

    class FakeSchema:
        def __init__(self, schema):
            self.schema = schema

        def __call__(self, value):
            return value

    voluptuous_module.Required = _identity
    voluptuous_module.Optional = _identity
    voluptuous_module.Schema = FakeSchema

    def _coerce(target_type):
        def _convert(value):
            return target_type(value)

        return _convert

    class FakeRange:
        def __init__(self, min=None, max=None):
            self.min = min
            self.max = max

        def __call__(self, value):
            if self.min is not None and value < self.min:
                raise ValueError(f"value must be at least {self.min}")
            if self.max is not None and value > self.max:
                raise ValueError(f"value must be at most {self.max}")
            return value

    def _all(*validators):
        def _apply(value):
            result = value
            for validator in validators:
                result = validator(result)
            return result

        return _apply

    voluptuous_module.All = _all
    voluptuous_module.Coerce = _coerce
    voluptuous_module.Range = FakeRange
    monkeypatch.setitem(sys.modules, "voluptuous", voluptuous_module)

    config_entries_module = types.ModuleType("homeassistant.config_entries")
    config_entries_module.CONN_CLASS_LOCAL_POLL = "local_poll"

    class FakeConfigFlow:
        def __init_subclass__(cls, **kwargs):
            return super().__init_subclass__()

        def async_create_entry(self, title, data, options=None):
            return {
                "type": "create_entry",
                "title": title,
                "data": data,
                "options": options,
            }

        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}

    class FakeOptionsFlow:
        def __init__(self, config_entry):
            self._config_entry = config_entry
            self.hass = SimpleNamespace(config_entries=SimpleNamespace())

        def async_create_entry(self, title, data):
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}

    config_entries_module.ConfigFlow = FakeConfigFlow
    config_entries_module.OptionsFlow = FakeOptionsFlow
    config_entries_module.ConfigEntry = type("ConfigEntry", (), {})
    monkeypatch.setitem(
        sys.modules, "homeassistant.config_entries", config_entries_module
    )

    const_module_name = f"{package_name}.const"
    const_module = types.ModuleType(const_module_name)
    const_module.DOMAIN = "ha_daikin_altherma4_modbus"
    const_module.SERVICE_SET_OPERATION_MODE = "set_operation_mode"
    const_module.SERVICE_SET_DHW_STATE = "set_dhw_state"
    const_module.SERVICE_SET_MAIN_ZONE_STATE = "set_main_zone_state"
    const_module.SERVICE_SET_ADDITIONAL_ZONE_STATE = "set_additional_zone_state"
    const_module.SERVICE_SET_SMART_GRID_MODE = "set_smart_grid_mode"
    const_module.SERVICE_SET_QUIET_MODE = "set_quiet_mode"
    const_module.SERVICE_SET_DHW_BOOSTER_MODE = "set_dhw_booster_mode"
    const_module.SERVICE_SET_DHW_SINGLE_HEATUP = "set_dhw_single_heatup"
    const_module.SERVICE_SET_POWER_LIMIT = "set_power_limit"
    const_module.SERVICE_SET_HEATING_OFFSET = "set_heating_offset"
    const_module.SERVICE_SET_COOLING_OFFSET = "set_cooling_offset"
    const_module.SERVICE_SET_ROOM_HEATING_SETPOINT = "set_room_heating_setpoint"
    const_module.SERVICE_SET_ROOM_COOLING_SETPOINT = "set_room_cooling_setpoint"
    const_module.SERVICE_SET_ADDITIONAL_ZONE_SETPOINT = "set_additional_zone_setpoint"
    const_module.SERVICE_REFRESH_CONNECTION = "refresh_connection"
    const_module.CONF_DEMO_MODE = "demo_mode"
    const_module.CONF_ELECTRIC_POWER_SENSOR = "electric_power_sensor"
    const_module.CONF_HA = "ha"
    const_module.CONF_HOST = "host"
    const_module.CONF_INTEGRATION = "integration"
    const_module.CONF_MODBUS = "modbus"
    const_module.CONF_PORT = "port"
    const_module.CONF_SCAN_INTERVAL = "scan_interval"
    const_module.CONF_SLOW = "slow"
    const_module.CONF_SLOW_SCAN_INTERVAL = "slow_scan_interval"
    const_module.CONF_UNIT = "unit"
    const_module.CONF_UNIT_ID = "unit_id"
    const_module.CONF_READ_ONLY = "read_only"
    const_module.CONF_IMPOSED_POWER_LIMIT_MAX = "imposed_power_limit_max"
    const_module.DEFAULT_IMPOSED_POWER_LIMIT_MAX = 20
    const_module.IMPOSED_POWER_LIMIT_CONFIG_MAX = 30
    const_module.resolve_imposed_power_limit_max = _resolve_imposed_stub
    const_module.DEFAULT_UNIT_ID = 1
    const_module.SLOW_SCAN_INTERVAL = 600
    const_module.NORMAL_SCAN_INTERVAL = 10
    const_module.BUH_STAGE_POWER_KEYS = tuple(
        f"buh_stage_power_{index}" for index in range(1, 7)
    )
    const_module.CONF_BSH_POWER = "bsh_power"
    const_module.CONF_BSH_POWER_SENSOR = "bsh_power_sensor"
    const_module.CONF_BUH_POWER_SENSOR = "buh_power_sensor"
    const_module.CONF_DELTA_T_OFFSET = "delta_t_offset"
    const_module.CONF_ELECTRIC_POWER_SENSOR_SCOPE = "electric_power_sensor_scope"
    const_module.CONF_INPUT_51_SCOPE = "input_51_scope"
    const_module.DEFAULT_BSH_POWER = 0.0
    const_module.DEFAULT_BUH_STAGE_POWER = 0.0
    const_module.DEFAULT_DELTA_T_OFFSET = 0.0
    const_module.DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE = "total"
    const_module.DEFAULT_INPUT_51_SCOPE = "total"
    const_module.ELECTRIC_POWER_SCOPES = ("compressor", "total")
    const_module.SCOPE_COMPRESSOR = "compressor"
    const_module.SCOPE_TOTAL = "total"
    const_module.REGISTER_BSH_RUN = "discrete_8"
    const_module.REGISTER_BSH_RUN_STATUS = "input_32"
    const_module.REGISTER_BUH_RELAYS = (
        "discrete_2",
        "discrete_3",
        "discrete_4",
        "discrete_5",
        "discrete_6",
        "discrete_7",
    )
    const_module.REGISTER_DEFROST_ACTIVE = "input_35"
    const_module.REGISTER_FLOW_RATE = "input_49"
    const_module.REGISTER_HEAT_PUMP_POWER = "input_51"
    const_module.REGISTER_LEAVING_WATER_TEMP = "input_40"
    const_module.REGISTER_LEAVING_WATER_TEMP_BUH = "input_41"
    const_module.REGISTER_OPERATION_MODE = "holding_3"
    const_module.REGISTER_RETURN_WATER_TEMP = "input_42"
    const_module.REGISTER_ROOM_OPERATION_MODE_ACTUAL = "input_38"
    const_module.REGISTER_THREE_WAY_VALVE = "input_37"
    const_module.SPECIAL_REGISTER_NOT_SUPPORTED = 32767
    const_module.SPECIAL_REGISTER_NOT_AVAILABLE = 32766
    const_module.SPECIAL_REGISTER_WAITING = 32765
    const_module.SPECIAL_REGISTER_VALUES = frozenset({32765, 32766, 32767})
    # Add HVAC constants for climate module
    const_module.HVAC_COOL = 2
    const_module.HVAC_HEAT = 1
    const_module.HVAC_OFF = 0
    monkeypatch.setitem(sys.modules, const_module_name, const_module)

    # Mock modbus_client module for connection testing
    modbus_client_name = f"{package_name}.modbus.modbus_client"
    modbus_client_module = types.ModuleType(modbus_client_name)

    class FakeModbusClient:
        def __init__(self, host, port, timeout=10):
            self.host = host
            self.port = port
            self._connected = False

        @classmethod
        async def create(cls, host, port, timeout=10):
            return cls(host, port, timeout)

        async def connect(self):
            self._connected = True

        async def disconnect(self):
            self._connected = False

        @property
        def connected(self):
            return self._connected

        async def read_input_registers(self, address, count):
            return type("Response", (), {"registers": [0] * count})()

    modbus_client_module.RealModbusTcpClient = FakeModbusClient
    monkeypatch.setitem(sys.modules, modbus_client_name, modbus_client_module)

    module_name = f"{package_name}.integration.config_flow"
    _reset_modules(module_name)
    config_flow_module = importlib.import_module(module_name)

    # Add mock methods for unique ID handling to ConfigFlow class
    async def mock_async_set_unique_id(self, unique_id):
        pass

    def mock_abort_if_unique_id_configured(self):
        pass

    config_flow_module.ConfigFlow.async_set_unique_id = mock_async_set_unique_id
    config_flow_module.ConfigFlow._abort_if_unique_id_configured = (
        mock_abort_if_unique_id_configured
    )

    # The connection probe now needs hass; stub it per test via monkeypatch so
    # the real module attribute is restored afterwards (these model tests stay
    # focused on data/options separation, not I/O).
    return config_flow_module


def _load_integration_module(monkeypatch):
    # Set up homeassistant mocks first
    homeassistant = types.ModuleType("homeassistant")
    monkeypatch.setitem(sys.modules, "homeassistant", homeassistant)

    exceptions_module = types.ModuleType("homeassistant.exceptions")
    exceptions_module.ConfigEntryNotReady = Exception
    exceptions_module.ConfigEntryError = Exception
    exceptions_module.HomeAssistantError = type("HomeAssistantError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "homeassistant.exceptions", exceptions_module)

    config_entries_module = types.ModuleType("homeassistant.config_entries")

    class FakeConfigEntries:
        pass

    config_entries_module.ConfigEntries = FakeConfigEntries

    # The package __init__ re-exports the config flow, whose class body
    # expects ``config_entries.ConfigFlow`` at import time.
    def _accept_subclass_kwargs(cls, **kwargs):
        pass

    config_entries_module.ConfigFlow = type(
        "ConfigFlow", (), {"__init_subclass__": _accept_subclass_kwargs}
    )
    config_entries_module.OptionsFlow = type("OptionsFlow", (), {})
    monkeypatch.setitem(
        sys.modules, "homeassistant.config_entries", config_entries_module
    )

    package_name = "custom_components.ha_daikin_altherma4_modbus"
    const_name = f"{package_name}.core.const"
    coordinator_manager_name = f"{package_name}.integration.coordinator_manager"
    modbus_client_name = f"{package_name}.modbus.modbus_client"

    _reset_modules(
        package_name, const_name, coordinator_manager_name, modbus_client_name
    )

    const_module = types.ModuleType(const_name)
    const_module.DOMAIN = "ha_daikin_altherma4_modbus"
    const_module.SERVICE_SET_OPERATION_MODE = "set_operation_mode"
    const_module.SERVICE_SET_DHW_STATE = "set_dhw_state"
    const_module.SERVICE_SET_MAIN_ZONE_STATE = "set_main_zone_state"
    const_module.SERVICE_SET_ADDITIONAL_ZONE_STATE = "set_additional_zone_state"
    const_module.SERVICE_SET_SMART_GRID_MODE = "set_smart_grid_mode"
    const_module.SERVICE_SET_QUIET_MODE = "set_quiet_mode"
    const_module.SERVICE_SET_DHW_BOOSTER_MODE = "set_dhw_booster_mode"
    const_module.SERVICE_SET_DHW_SINGLE_HEATUP = "set_dhw_single_heatup"
    const_module.SERVICE_SET_POWER_LIMIT = "set_power_limit"
    const_module.SERVICE_SET_HEATING_OFFSET = "set_heating_offset"
    const_module.SERVICE_SET_COOLING_OFFSET = "set_cooling_offset"
    const_module.SERVICE_SET_ROOM_HEATING_SETPOINT = "set_room_heating_setpoint"
    const_module.SERVICE_SET_ROOM_COOLING_SETPOINT = "set_room_cooling_setpoint"
    const_module.SERVICE_SET_ADDITIONAL_ZONE_SETPOINT = "set_additional_zone_setpoint"
    const_module.SERVICE_REFRESH_CONNECTION = "refresh_connection"
    const_module.CONF_DEMO_MODE = "demo_mode"
    const_module.CONF_ELECTRIC_POWER_SENSOR = "electric_power_sensor"
    const_module.CONF_HA = "ha"
    const_module.CONF_HOST = "host"
    const_module.CONF_INTEGRATION = "integration"
    const_module.CONF_MODBUS = "modbus"
    const_module.CONF_PORT = "port"
    const_module.CONF_SCAN_INTERVAL = "scan_interval"
    const_module.CONF_SLOW = "slow"
    const_module.CONF_SLOW_SCAN_INTERVAL = "slow_scan_interval"
    const_module.CONF_UNIT = "unit"
    const_module.CONF_UNIT_ID = "unit_id"
    const_module.CONF_READ_ONLY = "read_only"
    const_module.CONF_IMPOSED_POWER_LIMIT_MAX = "imposed_power_limit_max"
    const_module.DEFAULT_IMPOSED_POWER_LIMIT_MAX = 20
    const_module.IMPOSED_POWER_LIMIT_CONFIG_MAX = 30
    const_module.resolve_imposed_power_limit_max = _resolve_imposed_stub
    const_module.DEFAULT_UNIT_ID = 1
    const_module.SLOW_SCAN_INTERVAL = 600
    const_module.NORMAL_SCAN_INTERVAL = 10
    const_module.BUH_STAGE_POWER_KEYS = tuple(
        f"buh_stage_power_{index}" for index in range(1, 7)
    )
    const_module.CONF_BSH_POWER = "bsh_power"
    const_module.CONF_BSH_POWER_SENSOR = "bsh_power_sensor"
    const_module.CONF_BUH_POWER_SENSOR = "buh_power_sensor"
    const_module.CONF_DELTA_T_OFFSET = "delta_t_offset"
    const_module.CONF_ELECTRIC_POWER_SENSOR_SCOPE = "electric_power_sensor_scope"
    const_module.CONF_INPUT_51_SCOPE = "input_51_scope"
    const_module.DEFAULT_BSH_POWER = 0.0
    const_module.DEFAULT_BUH_STAGE_POWER = 0.0
    const_module.DEFAULT_DELTA_T_OFFSET = 0.0
    const_module.DEFAULT_ELECTRIC_POWER_SENSOR_SCOPE = "total"
    const_module.DEFAULT_INPUT_51_SCOPE = "total"
    const_module.ELECTRIC_POWER_SCOPES = ("compressor", "total")
    const_module.SCOPE_COMPRESSOR = "compressor"
    const_module.SCOPE_TOTAL = "total"
    const_module.REGISTER_BSH_RUN = "discrete_8"
    const_module.REGISTER_BSH_RUN_STATUS = "input_32"
    const_module.REGISTER_BUH_RELAYS = (
        "discrete_2",
        "discrete_3",
        "discrete_4",
        "discrete_5",
        "discrete_6",
        "discrete_7",
    )
    const_module.REGISTER_DEFROST_ACTIVE = "input_35"
    const_module.REGISTER_FLOW_RATE = "input_49"
    const_module.REGISTER_HEAT_PUMP_POWER = "input_51"
    const_module.REGISTER_LEAVING_WATER_TEMP = "input_40"
    const_module.REGISTER_LEAVING_WATER_TEMP_BUH = "input_41"
    const_module.REGISTER_OPERATION_MODE = "holding_3"
    const_module.REGISTER_RETURN_WATER_TEMP = "input_42"
    const_module.REGISTER_ROOM_OPERATION_MODE_ACTUAL = "input_38"
    const_module.REGISTER_THREE_WAY_VALVE = "input_37"
    const_module.SPECIAL_REGISTER_NOT_SUPPORTED = 32767
    const_module.SPECIAL_REGISTER_NOT_AVAILABLE = 32766
    const_module.SPECIAL_REGISTER_WAITING = 32765
    const_module.SPECIAL_REGISTER_VALUES = frozenset({32765, 32766, 32767})
    # Add HVAC constants for climate module
    const_module.HVAC_COOL = 2
    const_module.HVAC_HEAT = 1
    const_module.HVAC_OFF = 0
    monkeypatch.setitem(sys.modules, const_name, const_module)

    coordinator_manager_module = types.ModuleType(coordinator_manager_name)

    class FakeCoordinator:
        def __init__(self):
            self.async_config_entry_first_refresh = AsyncMock()
            self.data = {}

    class FakeCoordinatorManager:
        last_instance = None

        def __init__(
            self,
            hass,
            host,
            port,
            normal_interval,
            slow_interval,
            demo_mode,
            entry=None,
            unit_id=None,
            read_only=False,
        ):
            self.normal = FakeCoordinator()
            self.slow = FakeCoordinator()
            self.host = host
            self.port = port
            FakeCoordinatorManager.last_instance = self

        async def async_setup(self):
            await self.normal.async_config_entry_first_refresh()
            await self.slow.async_config_entry_first_refresh()

        def get_coordinator(self, coordinator_type):
            return self.normal if coordinator_type == "normal" else self.slow

        async def async_shutdown(self, disconnect_clients=True):
            return None

        def get_all_data(self):
            return {}

    class FakeUnifiedCoordinator:
        def __init__(self, hass, manager, normal_coordinator, slow_coordinator):
            self.data = {}
            self.async_setup = AsyncMock()

        async def async_shutdown(self):
            return None

    coordinator_manager_module.CoordinatorManager = FakeCoordinatorManager
    coordinator_manager_module.UnifiedCoordinator = FakeUnifiedCoordinator
    monkeypatch.setitem(
        sys.modules, coordinator_manager_name, coordinator_manager_module
    )

    modbus_client_module = types.ModuleType(modbus_client_name)

    class FakeRealModbusTcpClient:
        def __init__(self, host, port, timeout=10):
            self.host = host
            self.port = port
            self._connected = False

        @classmethod
        async def create(cls, host, port, timeout=10):
            return cls(host, port, timeout)

        async def connect(self):
            self._connected = True

        async def disconnect(self):
            self._connected = False

        @property
        def connected(self):
            return self._connected

    modbus_client_module.RealModbusTcpClient = FakeRealModbusTcpClient
    monkeypatch.setitem(sys.modules, modbus_client_name, modbus_client_module)

    # Setup probes the endpoint via HA's temporary unit; stub the
    # connection_manager module so setup reaches the coordinator logic.
    connection_manager_name = f"{package_name}.modbus.connection_manager"
    connection_manager_module = types.ModuleType(connection_manager_name)
    connection_manager_module.async_test_connection_with_temporary_unit = AsyncMock(
        return_value=(True, None)
    )
    monkeypatch.setitem(sys.modules, connection_manager_name, connection_manager_module)

    # Mock integration.config_entry_utils, repair and services so the real
    # subpackage __init__.py files are not executed
    base_path = (
        Path(__file__).resolve().parents[2]
        / "custom_components"
        / "ha_daikin_altherma4_modbus"
    )
    for sub in ("integration", "modbus", "core"):
        parent_name = f"{package_name}.{sub}"
        parent = types.ModuleType(parent_name)
        parent.__path__ = [str(base_path / sub)]
        monkeypatch.setitem(sys.modules, parent_name, parent)

    config_entry_utils_name = f"{package_name}.integration.config_entry_utils"
    config_entry_utils_module = types.ModuleType(config_entry_utils_name)

    def entry_value(entry, key, default=None):
        return entry.options.get(key, default)

    def entry_data_value(entry, key, default=None):
        return entry.data.get(key, default)

    config_entry_utils_module.entry_value = entry_value
    config_entry_utils_module.entry_data_value = entry_data_value
    monkeypatch.setitem(sys.modules, config_entry_utils_name, config_entry_utils_module)

    repair_name = f"{package_name}.integration.repair"
    repair_module = types.ModuleType(repair_name)
    repair_module.async_create_connection_issue = AsyncMock()
    repair_module.async_delete_connection_issue = lambda hass, entry: None
    repair_module.async_create_unsupported_temperature_unit_issue = lambda hass, entry: (
        None
    )
    repair_module.async_delete_unsupported_temperature_unit_issue = lambda hass, entry: (
        None
    )
    repair_module.async_create_abnormality_issue = AsyncMock()
    repair_module.async_delete_abnormality_issue = lambda hass, entry: None
    repair_module.connection_issue_id = lambda entry: (
        f"connection_lost_{entry.entry_id}"
    )
    repair_module.abnormality_issue_id = lambda entry: (
        f"device_abnormality_{entry.entry_id}"
    )
    repair_module.abnormality_issue_pattern = lambda entry: "device_abnormality"
    repair_module.async_refresh_issue_set = lambda hass, entry, pattern: nullcontext(
        False
    )
    monkeypatch.setitem(sys.modules, repair_name, repair_module)

    services_name = f"{package_name}.integration.services"
    services_module = types.ModuleType(services_name)
    # Production calls register_services(hass) synchronously (a plain def),
    # so the mock must not be an AsyncMock.
    services_module.register_services = Mock()

    async def _noop_cancel_single_heatup(config_entry_id):
        return None

    async def _noop_recover_dhw_single_heatup(hass, entry):
        return None

    services_module.async_cancel_single_heatup = _noop_cancel_single_heatup
    services_module.async_recover_dhw_single_heatup = _noop_recover_dhw_single_heatup
    monkeypatch.setitem(sys.modules, services_name, services_module)

    return importlib.import_module(package_name), FakeCoordinatorManager


def _load_sensor_module(monkeypatch):
    _install_common_homeassistant_stubs(monkeypatch)
    package_name = _install_fake_package(monkeypatch)

    const_module_name = f"{package_name}.const"
    sensor_module_name = f"{package_name}.entities.sensor"
    _reset_modules(const_module_name, sensor_module_name)

    const_module = types.ModuleType(const_module_name)
    const_module.DOMAIN = "ha_daikin_altherma4_modbus"
    const_module.SERVICE_SET_OPERATION_MODE = "set_operation_mode"
    const_module.SERVICE_SET_DHW_STATE = "set_dhw_state"
    const_module.SERVICE_SET_MAIN_ZONE_STATE = "set_main_zone_state"
    const_module.SERVICE_SET_ADDITIONAL_ZONE_STATE = "set_additional_zone_state"
    const_module.SERVICE_SET_SMART_GRID_MODE = "set_smart_grid_mode"
    const_module.SERVICE_SET_QUIET_MODE = "set_quiet_mode"
    const_module.SERVICE_SET_DHW_BOOSTER_MODE = "set_dhw_booster_mode"
    const_module.SERVICE_SET_DHW_SINGLE_HEATUP = "set_dhw_single_heatup"
    const_module.SERVICE_SET_POWER_LIMIT = "set_power_limit"
    const_module.SERVICE_SET_HEATING_OFFSET = "set_heating_offset"
    const_module.SERVICE_SET_COOLING_OFFSET = "set_cooling_offset"
    const_module.SERVICE_SET_ROOM_HEATING_SETPOINT = "set_room_heating_setpoint"
    const_module.SERVICE_SET_ROOM_COOLING_SETPOINT = "set_room_cooling_setpoint"
    const_module.SERVICE_SET_ADDITIONAL_ZONE_SETPOINT = "set_additional_zone_setpoint"
    const_module.SERVICE_REFRESH_CONNECTION = "refresh_connection"
    const_module.CONF_DEMO_MODE = "demo_mode"
    const_module.CONF_ELECTRIC_POWER_SENSOR = "electric_power_sensor"
    const_module.CONF_HA = "ha"
    const_module.CONF_HOST = "host"
    const_module.CONF_INTEGRATION = "integration"
    const_module.CONF_MODBUS = "modbus"
    const_module.CONF_PORT = "port"
    const_module.CONF_SCAN_INTERVAL = "scan_interval"
    const_module.CONF_SLOW = "slow"
    const_module.CONF_SLOW_SCAN_INTERVAL = "slow_scan_interval"
    const_module.CONF_UNIT = "unit"
    const_module.INPUT_DEVICE_INFO = {}
    const_module.CALCULATED_DEVICE_INFO = {}
    const_module.INPUT_REGISTERS = []
    const_module.CALCULATED_SENSORS = []
    const_module.SPECIAL_REGISTER_NOT_SUPPORTED = 32767
    const_module.SPECIAL_REGISTER_NOT_AVAILABLE = 32766
    const_module.SPECIAL_REGISTER_WAITING = 32765
    const_module.SPECIAL_REGISTER_VALUES = frozenset({32765, 32766, 32767})
    monkeypatch.setitem(sys.modules, const_module_name, const_module)

    # Install fake parent packages so the real entities/__init__.py (which
    # imports climate and friends) is not executed while loading sensor.
    base_path = (
        Path(__file__).resolve().parents[2]
        / "custom_components"
        / "ha_daikin_altherma4_modbus"
    )
    for sub in ("entities", "core", "integration"):
        parent_name = f"{package_name}.{sub}"
        parent = types.ModuleType(parent_name)
        parent.__path__ = [str(base_path / sub)]
        monkeypatch.setitem(sys.modules, parent_name, parent)

    return importlib.import_module(sensor_module_name)


@pytest.mark.asyncio
async def test_config_flow_user_step_separates_data_and_options(monkeypatch):
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()

    result = await flow.async_step_user(
        {
            "host": " 192.168.1.20 ",
            "port": 1502,
            "scan_interval": 15,
            "slow_scan_interval": 900,
            "electric_power_sensor": " sensor.grid_power ",
            "demo_mode": True,
            "imposed_power_limit_max": 30,
        }
    )

    assert result["type"] == "create_entry"
    assert result["data"] == {
        "host": "192.168.1.20",
        "port": 1502,
        "unit_id": 1,
    }
    assert result["title"] == "Daikin Altherma 4 (192.168.1.20)"
    assert result["options"] == {
        "scan_interval": 15,
        "slow_scan_interval": 900,
        "electric_power_sensor": "sensor.grid_power",
        "demo_mode": True,
        "read_only": False,
        "imposed_power_limit_max": 30.0,
    }


@pytest.mark.asyncio
async def test_options_flow_updates_only_options(monkeypatch):
    config_flow = _load_config_flow_module(monkeypatch)
    entry = SimpleNamespace(
        data={"host": "192.168.1.10", "port": 502},
        options={"scan_interval": 10, "slow_scan_interval": 600, "demo_mode": False},
    )
    flow = config_flow.OptionsFlow(entry)

    result = await flow.async_step_init(
        {
            "scan_interval": 20,
            "slow_scan_interval": 1200,
            "electric_power_sensor": "sensor.new_power",
            "demo_mode": True,
            "imposed_power_limit_max": 28,
        }
    )

    assert result["type"] == "create_entry"
    assert "host" not in result["data"]
    assert "port" not in result["data"]
    assert result["data"] == {
        "scan_interval": 20,
        "slow_scan_interval": 1200,
        "electric_power_sensor": "sensor.new_power",
        "demo_mode": True,
        "read_only": False,
        "imposed_power_limit_max": 28.0,
    }
    assert entry.data == {"host": "192.168.1.10", "port": 502}


@pytest.mark.asyncio
async def test_config_flow_rejects_invalid_port(monkeypatch):
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()

    result = await flow.async_step_user(
        {
            "host": "192.168.1.20",
            "port": 70000,
            "scan_interval": 10,
            "slow_scan_interval": 600,
            "demo_mode": False,
        }
    )

    assert result["type"] == "form"
    assert result["errors"]["port"] == "invalid_port"


@pytest.mark.asyncio
async def test_config_flow_rejects_invalid_host(monkeypatch):
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()

    result = await flow.async_step_user(
        {
            "host": "invalid host",
            "port": 502,
            "scan_interval": 10,
            "slow_scan_interval": 600,
            "demo_mode": False,
        }
    )

    assert result["type"] == "form"
    assert result["errors"]["host"] == "invalid_host"


@pytest.mark.asyncio
async def test_config_flow_rejects_invalid_scan_intervals(monkeypatch):
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()

    result = await flow.async_step_user(
        {
            "host": "192.168.1.20",
            "port": 502,
            "scan_interval": 0,
            "slow_scan_interval": 5,
            "demo_mode": False,
        }
    )

    assert result["type"] == "form"
    assert result["errors"]["scan_interval"] == "invalid_scan_interval"


@pytest.mark.asyncio
async def test_options_flow_rejects_slow_interval_smaller_than_scan(monkeypatch):
    config_flow = _load_config_flow_module(monkeypatch)
    entry = SimpleNamespace(
        data={"host": "192.168.1.10", "port": 502},
        options={"scan_interval": 10, "slow_scan_interval": 600, "demo_mode": False},
    )
    flow = config_flow.OptionsFlow(entry)

    result = await flow.async_step_init(
        {
            "scan_interval": 60,
            "slow_scan_interval": 10,
            "electric_power_sensor": "sensor.power",
            "demo_mode": False,
        }
    )

    assert result["type"] == "form"
    assert result["errors"]["slow_scan_interval"] == "slow_must_be_gte_scan"


@pytest.mark.asyncio
async def test_config_flow_user_step_shows_form_initially(monkeypatch):
    """Test that config flow shows form when no user input provided."""
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()

    result = await flow.async_step_user(None)

    assert result["type"] == "form"
    assert result["step_id"] == "user"
    assert "data_schema" in result


@pytest.mark.asyncio
async def test_config_flow_user_step_trims_whitespace(monkeypatch):
    """Test that config flow trims whitespace from inputs."""
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()

    result = await flow.async_step_user(
        {
            "host": " 192.168.1.100 ",
            "port": 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "electric_power_sensor": " sensor.power ",
            "demo_mode": True,
        }
    )

    assert result["type"] == "create_entry"
    assert result["data"] == {"host": "192.168.1.100", "port": 502, "unit_id": 1}
    assert result["options"]["electric_power_sensor"] == "sensor.power"


@pytest.mark.asyncio
async def test_config_flow_user_step_handles_empty_electric_power_sensor(monkeypatch):
    """Test that config flow handles empty electric power sensor."""
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()
    flow.hass = SimpleNamespace()
    monkeypatch.setattr(
        config_flow, "_test_connection", AsyncMock(return_value=(True, None))
    )

    result = await flow.async_step_user(
        {
            "host": "192.168.1.100",
            "port": 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "electric_power_sensor": "",  # Empty
            "demo_mode": False,
        }
    )

    assert result["type"] == "create_entry"
    assert "electric_power_sensor" not in result["options"]


@pytest.mark.asyncio
async def test_config_flow_get_options_flow_returns_options_flow_instance(monkeypatch):
    """Test that ConfigFlow.async_get_options_flow returns OptionsFlow instance."""
    config_flow = _load_config_flow_module(monkeypatch)

    config_entry = SimpleNamespace(
        entry_id="test_entry",
        data={"host": "192.168.1.100", "port": 502},
        options={"scan_interval": 15, "slow_scan_interval": 300, "demo_mode": False},
    )

    options_flow = config_flow.ConfigFlow.async_get_options_flow(config_entry)

    assert isinstance(options_flow, config_flow.OptionsFlow)
    assert options_flow._config_entry == config_entry


@pytest.mark.asyncio
async def test_config_flow_user_step_uses_default_values(monkeypatch):
    """Test that config flow uses default values when not provided."""
    config_flow = _load_config_flow_module(monkeypatch)
    flow = config_flow.ConfigFlow()
    flow.hass = SimpleNamespace()
    monkeypatch.setattr(
        config_flow, "_test_connection", AsyncMock(return_value=(True, None))
    )

    result = await flow.async_step_user(
        {
            "host": "192.168.1.100",
            "port": 502,
            "scan_interval": 10,  # Default value
            "slow_scan_interval": 600,  # Default value
            "demo_mode": False,  # Default value
        }
    )

    assert result["type"] == "create_entry"
    assert result["data"] == {"host": "192.168.1.100", "port": 502, "unit_id": 1}
    assert result["options"]["scan_interval"] == 10
    assert result["options"]["slow_scan_interval"] == 600
    assert result["options"]["demo_mode"] is False


@pytest.mark.asyncio
async def test_setup_entry_runs_single_initial_refresh_per_coordinator(monkeypatch):
    integration, manager_cls = _load_integration_module(monkeypatch)

    hass = SimpleNamespace(
        data={},
        bus=SimpleNamespace(async_listen=lambda *a, **kw: lambda: None),
        config_entries=SimpleNamespace(
            async_forward_entry_setups=AsyncMock(return_value=True),
            async_entries=lambda domain: [],
        ),
    )
    entry = SimpleNamespace(
        entry_id="entry-id",
        data={"host": "192.168.1.10", "port": 502},
        options={"scan_interval": 10, "slow_scan_interval": 600, "demo_mode": False},
    )

    setup_ok = await integration.async_setup_entry(hass, entry)

    assert setup_ok is True
    manager = manager_cls.last_instance
    assert manager is not None
    assert manager.normal.async_config_entry_first_refresh.await_count == 1
    assert manager.slow.async_config_entry_first_refresh.await_count == 1


def test_external_electric_power_sensor_uses_options_and_fallback(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(state="123.4"),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = SimpleNamespace(hass=hass)

    sensor = sensor_module.ExternalElectricPowerSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="test",
        unit="W",
        device_class="power",
    )
    assert sensor.available is True
    assert sensor.native_value == 123.4

    legacy_sensor = sensor_module.ExternalElectricPowerSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={"electric_power_sensor": "sensor.external_power"},
            options={},
        ),
        unique_id="test_legacy",
        unit="W",
        device_class="power",
    )
    assert legacy_sensor.available is True
    assert legacy_sensor.native_value == 123.4

    unavailable_sensor = sensor_module.ExternalElectricPowerSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),
        unique_id="test_unavailable",
        unit="W",
        device_class="power",
    )
    assert unavailable_sensor.available is False
    assert unavailable_sensor.native_value is None


def test_external_electric_power_sensor_converts_kw_to_w(monkeypatch):
    """A kW external sensor must be shown as watts (consistent with CoP)."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="2.5", attributes={"unit_of_measurement": "kW"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = SimpleNamespace(hass=hass)

    sensor = sensor_module.ExternalElectricPowerSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="test_kw",
        unit="W",
        device_class="power",
    )
    assert sensor.available is True
    assert sensor.native_value == 2500.0


def test_external_electric_power_sensor_rejects_unsupported_unit(monkeypatch):
    """An unsupported unit must yield unknown instead of fake watts."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="2.5", attributes={"unit_of_measurement": "MW"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = SimpleNamespace(hass=hass)

    sensor = sensor_module.ExternalElectricPowerSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="test_mw",
        unit="W",
        device_class="power",
    )
    assert sensor.native_value is None


@pytest.mark.asyncio
async def test_last_triggered_sensor_keeps_restored_value_when_coordinator_data_missing(
    monkeypatch,
):
    sensor_module = _load_sensor_module(monkeypatch)

    restored_state_value = "2026-03-08T10:15:00+00:00"
    restored_dt = datetime.fromisoformat(restored_state_value)
    coordinator = SimpleNamespace(
        data={},
        normal_coordinator=SimpleNamespace(
            data_manager=SimpleNamespace(last_triggered={})
        ),
    )

    sensor = sensor_module.LastTriggeredSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),
        unique_id="last_defrost",
        unit=None,
        device_class="timestamp",
        trigger_register_name="discrete_17",
    )
    sensor.entity_id = "sensor.last_defrost"
    sensor.async_get_last_state = AsyncMock(
        return_value=SimpleNamespace(state=restored_state_value)
    )
    sensor.async_write_ha_state = Mock()

    await sensor.async_added_to_hass()
    coordinator.data.pop("last_defrost", None)

    assert sensor.native_value == restored_dt
