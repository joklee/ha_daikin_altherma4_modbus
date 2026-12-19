"""Tests for CalculatedCoPSensor."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def _restore_module_state():
    """Restore stubbed namespaces so fake register modules do not leak."""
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
    homeassistant.__path__ = []  # Make it a package
    monkeypatch.setitem(sys.modules, "homeassistant", homeassistant)

    const_module = types.ModuleType("homeassistant.const")
    const_module.CONF_HOST = "host"
    const_module.CONF_PORT = "port"
    const_module.EntityCategory = SimpleNamespace(DIAGNOSTIC="diagnostic")
    monkeypatch.setitem(sys.modules, "homeassistant.const", const_module)

    core_module = types.ModuleType("homeassistant.core")
    core_module.HomeAssistant = object
    core_module.Event = object
    monkeypatch.setitem(sys.modules, "homeassistant.core", core_module)

    helpers_module = types.ModuleType("homeassistant.helpers")
    helpers_module.__path__ = []  # Make it a package
    monkeypatch.setitem(sys.modules, "homeassistant.helpers", helpers_module)

    restore_state_module = types.ModuleType("homeassistant.helpers.restore_state")
    restore_state_module.RestoreEntity = type("RestoreEntity", (), {})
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
        {"MEASUREMENT": "measurement", "TOTAL_INCREASING": "total_increasing"},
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

    util_module = types.ModuleType("homeassistant.util")
    util_module.__path__ = []  # Make it a package
    monkeypatch.setitem(sys.modules, "homeassistant.util", util_module)

    dt_module = types.ModuleType("homeassistant.util.dt")
    from datetime import datetime

    dt_module.parse_datetime = lambda value: datetime.fromisoformat(value)
    monkeypatch.setitem(sys.modules, "homeassistant.util.dt", dt_module)


def _load_sensor_module(monkeypatch):
    _install_common_homeassistant_stubs(monkeypatch)
    package_name = _install_fake_package(monkeypatch)

    const_module_name = f"{package_name}.core.const"
    sensor_module_name = f"{package_name}.entities.sensor"
    common_module_name = f"{package_name}.common"
    config_utils_name = f"{package_name}.integration.config_entry_utils"
    register_constants_name = f"{package_name}.core.register_constants"
    register_types_name = f"{package_name}.core.register_types"

    _reset_modules(
        const_module_name,
        sensor_module_name,
        common_module_name,
        config_utils_name,
        register_constants_name,
        register_types_name,
    )

    # Create register_types module with all register classes
    register_types_module = types.ModuleType(register_types_name)

    class SensorRegister:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class CalculatedRegister:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class NumberRegister:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class SelectRegister:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class SwitchRegister:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class BIT:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    register_types_module.SensorRegister = SensorRegister
    register_types_module.CalculatedRegister = CalculatedRegister
    register_types_module.NumberRegister = NumberRegister
    register_types_module.SelectRegister = SelectRegister
    register_types_module.SwitchRegister = SwitchRegister
    register_types_module.BIT = BIT

    # Add register type constants with proper attributes
    class MockRegisterDataType:
        def __init__(self, name, signed, bits, scaling, range=None):
            self.name = name
            self.signed = signed
            self.bits = bits
            self.scaling = scaling
            self.range = range

    register_types_module.RegisterDataType = MockRegisterDataType
    register_types_module.TEMP16 = MockRegisterDataType(
        "Temp16", True, 16, 0.01, (-327.68, 327.67)
    )
    register_types_module.INT16 = MockRegisterDataType(
        "Int16", True, 16, 1, (-32768, 32767)
    )
    register_types_module.INT16S100 = MockRegisterDataType(
        "Int16", True, 16, 0.01, (-32768, 32767)
    )
    register_types_module.TEXT16 = MockRegisterDataType("Text16", False, 16, 1, None)
    register_types_module.POW16 = MockRegisterDataType(
        "Pow16", True, 16, 0.01, (-327.68, 327.67)
    )
    register_types_module.BIT = MockRegisterDataType("Bit", False, 1, 1, (0, 1))
    register_types_module.TIMESTAMP16 = MockRegisterDataType(
        "Timestamp16", True, 16, 1, (-32768, 32767)
    )

    monkeypatch.setitem(sys.modules, register_types_name, register_types_module)

    # Create const module
    const_module = types.ModuleType(const_module_name)
    const_module.DOMAIN = "ha_daikin_altherma4_modbus"
    const_module.INPUT_DEVICE_INFO = {}
    const_module.CALCULATED_DEVICE_INFO = {}
    const_module.REGISTER_FLOW_RATE = "input_49"
    const_module.REGISTER_LEAVING_WATER_TEMP = "input_40"
    const_module.REGISTER_LEAVING_WATER_TEMP_BUH = "input_41"
    const_module.REGISTER_RETURN_WATER_TEMP = "input_42"
    const_module.REGISTER_HEAT_PUMP_POWER = "input_51"
    const_module.REGISTER_OPERATION_MODE = "holding_3"
    const_module.REGISTER_ROOM_OPERATION_MODE_ACTUAL = "input_38"
    const_module.REGISTER_DEFROST_ACTIVE = "input_35"
    const_module.REGISTER_THREE_WAY_VALVE = "input_37"
    const_module.REGISTER_BSH_RUN = "discrete_8"
    const_module.REGISTER_BSH_RUN_STATUS = "input_32"
    const_module.REGISTER_COMPRESSOR = "input_31"
    const_module.REGISTER_COMPRESSOR_RUN_BIT = "discrete_11"
    const_module.REGISTER_BUH_RELAYS = (
        "discrete_2",
        "discrete_3",
        "discrete_4",
        "discrete_5",
        "discrete_6",
        "discrete_7",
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
    const_module.SCOPE_COMPRESSOR = "compressor"
    const_module.SCOPE_TOTAL = "total"
    const_module.BUH_STAGE_POWER_KEYS = tuple(
        f"buh_stage_power_{index}" for index in range(1, 7)
    )
    const_module.SPECIAL_REGISTER_NOT_SUPPORTED = 32767
    const_module.WATER_HEAT_FACTOR_W_PER_LPM_K = 70.0
    const_module.SPECIAL_REGISTER_NOT_AVAILABLE = 32766
    const_module.SPECIAL_REGISTER_WAITING = 32765
    const_module.SPECIAL_REGISTER_VALUES = frozenset({32765, 32766, 32767})
    const_module.INPUT_REGISTERS = [
        SensorRegister(
            name="Flow rate",
            address=49,
            input_type="input",
            register_name="input_49",
            unit="L/min",
            data_type=register_types_module.POW16,
        ),
        SensorRegister(
            name="Leaving water temperature PHE",
            address=40,
            input_type="input",
            register_name="input_40",
            unit="°C",
            data_type=register_types_module.TEMP16,
        ),
        SensorRegister(
            name="Return water temperature",
            address=42,
            input_type="input",
            register_name="input_42",
            unit="°C",
            data_type=register_types_module.TEMP16,
        ),
        SensorRegister(
            name="Heat pump power consumption",
            address=51,
            input_type="input",
            register_name="input_51",
            unit="W",
            data_type=register_types_module.POW16,
        ),
    ]
    const_module.CALCULATED_SENSORS = [
        CalculatedRegister(
            name="Coefficient of Performance",
            address=0,
            input_type="calculated",
            register_name="cop",
            calc_type="cop",
            unit="CoP",
            translation_key="cop",
        ),
    ]
    monkeypatch.setitem(sys.modules, const_module_name, const_module)

    # Create common module
    common_module = types.ModuleType(common_module_name)

    def get_register_value(data):
        if isinstance(data, dict):
            return data.get("value")
        return None

    def get_register_scale(data):
        if isinstance(data, dict):
            return data.get("scale")
        return None

    def is_entity_available(data, register_name):
        return True

    def is_unavailable_value(val):
        return val in [32765, 32766, 32767]

    def to_signed_16bit(val):
        if val > 32767:
            return val - 65536
        return val

    common_module.get_register_value = get_register_value
    common_module.get_register_scale = get_register_scale
    common_module.is_entity_available = is_entity_available
    common_module.is_unavailable_value = is_unavailable_value
    common_module.to_signed_16bit = to_signed_16bit
    common_module.get_coordinator_from_entry = lambda hass, entry: getattr(
        getattr(entry, "runtime_data", None), "coordinator", None
    )
    common_module.RegisterVersionDeviceInfoMixin = type(
        "RegisterVersionDeviceInfoMixin", (), {}
    )
    monkeypatch.setitem(sys.modules, common_module_name, common_module)

    # Create config_entry_utils module
    config_utils_module = types.ModuleType(config_utils_name)

    def entry_value(entry, key, default=None):
        options = getattr(entry, "options", {}) or {}
        data = getattr(entry, "data", {}) or {}
        return options.get(key, data.get(key, default))

    config_utils_module.entry_value = entry_value
    monkeypatch.setitem(sys.modules, config_utils_name, config_utils_module)

    # Install fake parent packages so real __init__.py files are not executed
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


def test_cop_sensor_with_external_power_sensor(monkeypatch):
    """Test CoP calculation with external power sensor."""
    sensor_module = _load_sensor_module(monkeypatch)

    # Setup: heat_power = 3500W, electric_power = 1000W -> CoP = 3.5
    # Flow = 10 L/min, delta_T = 5K -> heat_power = 10 * 5 * 70 = 3500W
    states = {
        "sensor.external_power": SimpleNamespace(
            state="1000", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},  # Flow = 10 L/min (already scaled)
            "input_40": {"value": 45.0},  # Temp = 45°C (already scaled)
            "input_42": {"value": 40.0},  # Temp = 40°C (already scaled)
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 10 * 5 * 70 = 3500W, electric_power = 1000W
    # CoP = 3500 / 1000 = 3.5
    assert sensor.native_value == 3.5


def test_cop_sensor_with_modbus_power_data(monkeypatch):
    """Test CoP calculation with Modbus power data (input_51)."""
    sensor_module = _load_sensor_module(monkeypatch)

    # No external sensor configured - should use input_51
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},  # Flow = 10 L/min (already scaled)
            "input_40": {"value": 45.0},  # Temp = 45°C (already scaled)
            "input_42": {"value": 40.0},  # Temp = 40°C (already scaled)
            "input_51": {"value": 1.0},  # Power = 1.0 kW = 1000W (already scaled)
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),  # No external sensor
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 10 * 5 * 70 = 3500W, electric_power = 1000W
    # CoP = 3500 / 1000 = 3.5
    assert sensor.native_value == 3.5


def test_cop_sensor_returns_none_when_heat_power_is_zero(monkeypatch):
    """Test that CoP returns None when heat power is zero (pump not running)."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="1000", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {
                "value": 0.0,
            },  # Flow = 0 L/min
            "input_40": {
                "value": 45.0,
            },  # Vorlauf = 45°C
            "input_42": {
                "value": 45.0,
            },  # Rücklauf = 45°C, delta_T = 0
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 0, should return None
    assert sensor.native_value is None


def test_cop_sensor_returns_none_when_electric_power_is_zero(monkeypatch):
    """Test that CoP returns None when electric power is zero."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="0", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {
                "value": 10.0,
            },  # Flow = 10 L/min
            "input_40": {
                "value": 45.0,
            },  # Vorlauf = 45°C
            "input_42": {
                "value": 40.0,
            },  # Rücklauf = 40°C
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # electric_power = 0, should return None
    assert sensor.native_value is None


def test_cop_sensor_returns_none_when_external_sensor_unavailable(monkeypatch):
    """Test that CoP returns None when external power sensor is unavailable."""
    sensor_module = _load_sensor_module(monkeypatch)

    # External sensor returns unavailable
    states = {
        "sensor.external_power": SimpleNamespace(
            state="unavailable", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    # Also no input_51 data available
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {
                "value": 10.0,
            },
            "input_40": {
                "value": 45.0,
            },
            "input_42": {
                "value": 40.0,
            },
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # electric_power is None, should return None
    assert sensor.native_value is None


@pytest.mark.parametrize("bad_state", ["nan", "inf", "-inf", "-5"])
def test_cop_sensor_rejects_non_finite_or_negative_power(monkeypatch, bad_state):
    """Non-finite or negative power sensor values must not reach CoP."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state=bad_state, attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    assert sensor.native_value is None


def test_cop_sensor_with_unscaled_modbus_data(monkeypatch):
    """Test CoP calculation when Modbus data has no scale stored."""
    sensor_module = _load_sensor_module(monkeypatch)

    hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {
                "value": 10.0
            },  # No scale stored in data, but value is already scaled
            "input_40": {
                "value": 45.0
            },  # No scale stored in data, but value is already scaled
            "input_42": {
                "value": 40.0
            },  # No scale stored in data, but value is already scaled
            "input_51": {
                "value": 1.0
            },  # No scale stored in data, but value is already scaled (1.0 kW = 1000W)
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # With raw values (no scale in data), the calculation should still work
    # because sensor.py applies scaling from register definition
    # heat_power = (1000 * 0.01) * ((4500 * 0.01) - (4000 * 0.01)) * 70
    #            = 10 * 5 * 70 = 3500W
    # electric_power = 100 * 10 = 1000W
    # CoP = 3500 / 1000 = 3.5
    assert sensor.native_value == 3.5


def test_cop_sensor_rounds_to_two_decimals(monkeypatch):
    """Test that CoP is rounded to 2 decimal places."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="1175", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {
                "value": 10.0,
            },
            "input_40": {
                "value": 45.0,
            },
            "input_42": {
                "value": 40.0,
            },
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 3500W, electric_power = 1175W
    # CoP = 3500 / 1175 = 2.978723... -> should round to 2.98
    assert sensor.native_value == 2.98


def test_cop_sensor_with_legacy_entry_data(monkeypatch):
    """Test CoP calculation when electric_power_sensor is in entry.data (legacy)."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.legacy_power": SimpleNamespace(
            state="500", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {
                "value": 10.0,
            },
            "input_40": {
                "value": 45.0,
            },
            "input_42": {
                "value": 40.0,
            },
        },
    )

    # Legacy: electric_power_sensor in entry.data, not options
    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={"electric_power_sensor": "sensor.legacy_power"},
            options={},
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 3500W, electric_power = 500W -> CoP = 7.0
    assert sensor.native_value == 7.0


def test_cop_sensor_returns_none_when_electric_power_below_threshold(monkeypatch):
    """Test that CoP returns None when electric power is below 150W threshold."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="100", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},  # Flow = 10 L/min
            "input_40": {"value": 45.0},  # Vorlauf = 45°C
            "input_42": {"value": 40.0},  # Rücklauf = 40°C
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 3500W, electric_power = 100W (< 150W) -> should return None
    assert sensor.native_value is None


def test_cop_sensor_cooling_mode_negative_delta_t(monkeypatch):
    """Test CoP calculation in cooling mode where Vorlauf < Rücklauf (negative delta_t)."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="800", attributes={"unit_of_measurement": "W"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    # Cooling mode: Vorlauf (7°C) < Rücklauf (12°C) -> delta_t = -5K
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},  # Flow = 10 L/min
            "input_40": {"value": 7.0},  # Vorlauf = 7°C (kalt)
            "input_42": {"value": 12.0},  # Rücklauf = 12°C (warm)
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 10 * abs(7 - 12) * 70 = 10 * 5 * 70 = 3500W
    # electric_power = 800W
    # CoP = 3500 / 800 = 4.375 -> rounded to 4.38
    assert sensor.native_value == 4.38


def test_cop_sensor_cooling_mode_with_modbus_power(monkeypatch):
    """Test CoP calculation in cooling mode using Modbus power data."""
    sensor_module = _load_sensor_module(monkeypatch)

    hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))

    # Cooling mode: Vorlauf (8°C) < Rücklauf (14°C) -> delta_t = -6K
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 8.0},  # Flow = 8 L/min
            "input_40": {"value": 8.0},  # Vorlauf = 8°C
            "input_42": {"value": 14.0},  # Rücklauf = 14°C
            "input_51": {"value": 0.72},  # Power = 0.72 kW = 720W
        },
    )

    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 8 * abs(8 - 14) * 70 = 8 * 6 * 70 = 3360W
    # electric_power = 720W
    # CoP = 3360 / 720 = 4.666... -> rounded to 4.67
    assert sensor.native_value == 4.67


def _thermal_sensor(sensor_module, data, options=None):
    coordinator = SimpleNamespace(data=data)
    return sensor_module.ThermalHeatOutput(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options=options or {}),
        unique_id="thermal_heat_output",
        unit="W",
        device_class=None,
    )


def _delta_t_sensor(sensor_module, data, options=None):
    coordinator = SimpleNamespace(data=data)
    return sensor_module.DeltaTSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options=options or {}),
        unique_id="delta_t",
        unit="°C",
        device_class=None,
    )


def test_thermal_heat_output_none_when_flow_missing(monkeypatch):
    """Missing flow must yield unknown, not 0 W."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(
        sensor_module,
        {
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )
    assert sensor.native_value is None


def test_thermal_heat_output_none_when_return_temp_missing(monkeypatch):
    """Missing return temperature must yield unknown, not a fake delta-T."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(
        sensor_module,
        {
            "input_49": {"value": 10.0},
            "input_40": {"value": 45.0},
        },
    )
    assert sensor.native_value is None


def test_thermal_heat_output_none_when_all_missing(monkeypatch):
    """No data at all must yield unknown, not 0 W."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(sensor_module, {})
    assert sensor.native_value is None


def test_thermal_heat_output_zero_flow_is_real_zero(monkeypatch):
    """Explicit 0 L/min is a valid measurement and still computes 0 W."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(
        sensor_module,
        {
            "input_49": {"value": 0.0},
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )
    assert sensor.native_value == 0.0


def test_calculate_functions_memoized_per_data_snapshot(monkeypatch):
    """Calculated values are computed once per coordinator data snapshot.

    Several calculated entities share the same underlying calculation; the
    per-poll cache must return the same value for repeated calls on one
    snapshot and recompute once the coordinator data is replaced.
    """
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        "input_49": {"value": 10.0},
        "input_40": {"value": 45.0},
        "input_42": {"value": 40.0},
    }
    coordinator = SimpleNamespace(data=data)
    entry = SimpleNamespace(data={}, options={})

    first = sensor_module.calculate_thermal_heat_output(coordinator, entry)
    second = sensor_module.calculate_thermal_heat_output(coordinator, entry)
    assert first == second
    # Same snapshot -> cached value, no recompute.
    assert coordinator._calc_cache["values"]["calculate_thermal_heat_output"] == first

    # New data snapshot -> cache invalidated, value recomputed.
    coordinator.data = {**data, "input_49": {"value": 20.0}}
    third = sensor_module.calculate_thermal_heat_output(coordinator, entry)
    assert third != first
    assert coordinator._calc_cache["values"]["calculate_thermal_heat_output"] == third


def test_delta_t_none_when_flow_temp_missing(monkeypatch):
    """Missing Vorlauf must yield unknown, not -35 K."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_42": {"value": 35.0},
        },
    )
    assert sensor.native_value is None


def test_delta_t_none_when_return_temp_missing(monkeypatch):
    """Missing Rücklauf must yield unknown."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 45.0},
        },
    )
    assert sensor.native_value is None


def test_delta_t_none_when_all_missing(monkeypatch):
    """No data at all must yield unknown, not 0 K."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(sensor_module, {})
    assert sensor.native_value is None


def test_delta_t_value_when_data_present(monkeypatch):
    """Complete data still computes the difference."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )
    assert sensor.native_value == 5.0


@pytest.mark.parametrize("special", [32765, 32766, 32767])
def test_delta_t_none_when_flow_temp_is_special_value(monkeypatch, special):
    """Special register values must not leak into Delta-T (e.g. 27 - 32767)."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": special},
            "input_42": {"value": 27.0},
        },
    )
    assert sensor.native_value is None


@pytest.mark.parametrize("special", [32765, 32766, 32767])
def test_delta_t_none_when_return_temp_is_special_value(monkeypatch, special):
    """A special return temperature must yield unknown, not a large negative."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 27.0},
            "input_42": {"value": special},
        },
    )
    assert sensor.native_value is None


def test_thermal_heat_output_none_when_return_temp_is_special_value(monkeypatch):
    """Special return temperature must not produce a fake thermal output."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(
        sensor_module,
        {
            "input_49": {"value": 10.0},
            "input_40": {"value": 27.0},
            "input_42": {"value": 32767},
        },
    )
    assert sensor.native_value is None


def test_cop_sensor_none_when_thermal_inputs_missing(monkeypatch):
    """CoP must be unknown (not crash) when thermal inputs are missing."""
    sensor_module = _load_sensor_module(monkeypatch)
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
            "input_51": {"value": 1.0},
        },
    )
    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )
    assert sensor.native_value is None


def test_cop_sensor_with_kw_external_power_sensor(monkeypatch):
    """CoP must interpret a kW external sensor as watts (consistency)."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="2.5", attributes={"unit_of_measurement": "kW"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )
    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # heat_power = 10 * 5 * 70 = 3500W, electric_power = 2.5kW = 2500W
    # CoP = 3500 / 2500 = 1.4
    assert sensor.native_value == 1.4


def test_cop_sensor_unsupported_unit_falls_back_to_modbus(monkeypatch):
    """An unsupported external unit must not fabricate watts (Modbus fallback)."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="2.5", attributes={"unit_of_measurement": "MW"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
            "input_51": {"value": 1.0},
        },
    )
    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )

    # external MW ignored -> Modbus 1.0kW = 1000W -> CoP = 3500 / 1000 = 3.5
    assert sensor.native_value == 3.5


def test_cop_sensor_unsupported_unit_without_modbus_is_none(monkeypatch):
    """Unsupported external unit without Modbus data must yield unknown."""
    sensor_module = _load_sensor_module(monkeypatch)

    states = {
        "sensor.external_power": SimpleNamespace(
            state="2.5", attributes={"unit_of_measurement": "MW"}
        ),
    }
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )
    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(
            data={}, options={"electric_power_sensor": "sensor.external_power"}
        ),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )
    assert sensor.native_value is None


def test_cop_sensor_none_when_modbus_power_missing(monkeypatch):
    """CoP must be unknown when no external sensor and no input_51."""
    sensor_module = _load_sensor_module(monkeypatch)
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))
    coordinator = SimpleNamespace(
        hass=hass,
        data={
            "input_49": {"value": 10.0},
            "input_40": {"value": 45.0},
            "input_42": {"value": 40.0},
        },
    )
    sensor = sensor_module.CalculatedCoPSensor(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options={}),
        unique_id="cop",
        unit="CoP",
        device_class=None,
    )
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# Helpers for the issue #127 / #113 / FR-04 sensors
# ---------------------------------------------------------------------------


def _make_coordinator(data, states=None):
    """Coordinator stub with optional HA state machine for power sensors."""
    states = states or {}
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    return SimpleNamespace(hass=hass, data=data)


def _make_sensor(sensor_module, class_name, data, options=None, states=None, **kwargs):
    coordinator = _make_coordinator(data, states)
    return getattr(sensor_module, class_name)(
        coordinator=coordinator,
        entry=SimpleNamespace(data={}, options=options or {}),
        unique_id=class_name,
        unit="",
        device_class=None,
        **kwargs,
    )


def _buh_relays(*active):
    """Return all BUH relay registers with the given 0-based stages active."""
    return {
        f"discrete_{index}": {"value": 1 if index in active else 0}
        for index in range(2, 8)
    }


def _heating_data(**overrides):
    data = {
        "input_49": {"value": 10.0},
        "input_40": {"value": 45.0},
        "input_42": {"value": 40.0},
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# Signed Delta-T and offset
# ---------------------------------------------------------------------------


def test_delta_t_heating_uses_leaving_minus_return(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module, {**_heating_data(), "input_38": {"value": 1}}
    )
    assert sensor.native_value == 5.0
    assert sensor.extra_state_attributes["operation_mode"] == "heating"
    assert sensor.extra_state_attributes["raw_delta_t"] == 5.0


def test_delta_t_cooling_uses_return_minus_leaving(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 7.0},
            "input_42": {"value": 12.0},
            "input_38": {"value": 2},
        },
    )
    # Raw is negative, but cooling flips the sign so usable heat is positive.
    assert sensor.native_value == 5.0
    assert sensor.extra_state_attributes["raw_delta_t"] == -5.0
    assert sensor.extra_state_attributes["operation_mode"] == "cooling"


def test_delta_t_defrost_keeps_heating_sign(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 40.0},
            "input_42": {"value": 45.0},
            "input_35": {"value": 1},
        },
    )
    # Defrost reverses the water delta; it must stay negative, not be abs()'d.
    assert sensor.native_value == -5.0
    assert sensor.extra_state_attributes["operation_mode"] == "heating"


def test_delta_t_defrost_overrides_cooling_mode(monkeypatch):
    """Conflicting signals: defrost must keep the heating sign."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 40.0},
            "input_42": {"value": 45.0},
            "input_38": {"value": 2},
            "input_35": {"value": 1},
        },
    )
    # input_38 reports cooling, but an active defrost reverses the water
    # delta and must stay negative under the heating sign.
    assert sensor.native_value == -5.0
    assert sensor.extra_state_attributes["operation_mode"] == "heating"


def test_delta_t_dhw_uses_heating_sign(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 48.0},
            "input_42": {"value": 45.0},
            "input_37": {"value": 1},
        },
    )
    assert sensor.native_value == 3.0
    assert sensor.extra_state_attributes["operation_mode"] == "heating"


def test_delta_t_holding_3_cooling_fallback(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 8.0},
            "input_42": {"value": 13.0},
            "holding_3": {"value": 2},
        },
    )
    assert sensor.native_value == 5.0
    assert sensor.extra_state_attributes["operation_mode"] == "cooling"


def test_delta_t_unknown_mode_uses_absolute_value(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module, {"input_40": {"value": 40.0}, "input_42": {"value": 45.0}}
    )
    assert sensor.native_value == 5.0
    assert sensor.extra_state_attributes["operation_mode"] == "unknown"


def test_delta_t_offset_is_subtracted_and_exposed(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {**_heating_data(), "input_38": {"value": 1}},
        options={"delta_t_offset": 1.5},
    )
    assert sensor.native_value == 3.5
    attributes = sensor.extra_state_attributes
    assert attributes["raw_delta_t"] == 5.0
    assert attributes["delta_t_offset"] == 1.5


def test_delta_t_offset_in_cooling_removes_raw_bias_once(monkeypatch):
    """The offset is a bias on raw input_40 - input_42, not on the cooling sign."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {
            "input_40": {"value": 7.0},
            "input_42": {"value": 12.0},
            "input_38": {"value": 2},
        },
        options={"delta_t_offset": 0.5},
    )
    # raw = -5.0; corrected cooling delta = -(raw - 0.5) = 5.5, not 4.5.
    assert sensor.native_value == 5.5
    assert sensor.extra_state_attributes["raw_delta_t"] == -5.0


def test_delta_t_offset_never_produces_negative_unknown_mode(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _delta_t_sensor(
        sensor_module,
        {"input_40": {"value": 45.0}, "input_42": {"value": 44.5}},
        options={"delta_t_offset": 2.0},
    )
    # Unknown mode: max(|0.5| - 2.0, 0) must clamp to 0, not go negative.
    assert sensor.native_value == 0.0


def test_thermal_output_negative_during_defrost(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(
        sensor_module,
        {
            "input_49": {"value": 10.0},
            "input_40": {"value": 40.0},
            "input_42": {"value": 45.0},
            "input_35": {"value": 1},
        },
    )
    assert sensor.native_value == -3500.0


def test_thermal_output_cooling_is_positive(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _thermal_sensor(
        sensor_module,
        {
            "input_49": {"value": 10.0},
            "input_40": {"value": 7.0},
            "input_42": {"value": 12.0},
            "input_38": {"value": 2},
        },
    )
    assert sensor.native_value == 3500.0


# ---------------------------------------------------------------------------
# BUH power: measured sensor vs configured stage estimate
# ---------------------------------------------------------------------------


def test_buh_power_sums_active_stage_powers(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    options = {"buh_stage_power_1": 1.0, "buh_stage_power_2": 2.0}
    sensor = _make_sensor(
        sensor_module,
        "BuhThermalHeatOutput",
        _buh_relays(2, 3),
        options=options,
    )
    assert sensor.native_value == 3000.0
    assert sensor.extra_state_attributes["source"] == "stage_power"
    assert sensor.extra_state_attributes["estimated"] is True


def test_buh_power_zero_when_no_relay_active(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "BuhThermalHeatOutput",
        _buh_relays(),
        options={"buh_stage_power_1": 1.0},
    )
    assert sensor.native_value == 0.0
    assert sensor.extra_state_attributes["source"] == "stage_power"


def test_buh_power_not_configured_without_relays_or_power(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(sensor_module, "BuhThermalHeatOutput", _buh_relays())
    assert sensor.native_value == 0.0
    assert sensor.extra_state_attributes["source"] == "not_configured"


def test_buh_power_incomplete_stage_config_is_unknown(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    # Stage 1 is active but its nominal power is still 0.
    sensor = _make_sensor(sensor_module, "BuhThermalHeatOutput", _buh_relays(2))
    assert sensor.native_value is None
    assert sensor.extra_state_attributes["source"] == "stage_power_incomplete"


def test_buh_power_unavailable_when_relay_register_missing(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "BuhThermalHeatOutput",
        {"discrete_2": {"value": 0}},
        options={"buh_stage_power_1": 1.0},
    )
    assert sensor.native_value is None
    assert sensor.extra_state_attributes["source"] == "unavailable"


def test_buh_power_sensor_takes_precedence_over_stages(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.buh": SimpleNamespace(
            state="1500", attributes={"unit_of_measurement": "W"}
        )
    }
    sensor = _make_sensor(
        sensor_module,
        "BuhThermalHeatOutput",
        _buh_relays(2),
        options={
            "buh_stage_power_1": 1.0,
            "buh_power_sensor": "sensor.buh",
        },
        states=states,
    )
    assert sensor.native_value == 1500.0
    attributes = sensor.extra_state_attributes
    assert attributes["source"] == "power_sensor"
    assert attributes["estimated"] is False


def test_buh_power_sensor_unavailable_is_not_faked(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.buh": SimpleNamespace(
            state="unavailable", attributes={"unit_of_measurement": "W"}
        )
    }
    sensor = _make_sensor(
        sensor_module,
        "BuhThermalHeatOutput",
        _buh_relays(2),
        options={
            "buh_stage_power_1": 1.0,
            "buh_power_sensor": "sensor.buh",
        },
        states=states,
    )
    assert sensor.native_value is None
    assert sensor.extra_state_attributes["source"] == "unavailable"


def test_total_thermal_includes_buh_and_exposes_breakdown(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        **_heating_data(
            input_41={"value": 45.5},
            input_38={"value": 1},
        ),
        **_buh_relays(2),
    }
    sensor = _make_sensor(
        sensor_module,
        "TotalThermalHeatOutput",
        data,
        options={"buh_stage_power_1": 0.5},
    )
    # 10 L/min * 5 K * 70 = 3500 W plus 500 W resistive BUH.
    assert sensor.native_value == 4000.0
    attributes = sensor.extra_state_attributes
    assert attributes["compressor_w"] == 3500.0
    assert attributes["buh_w"] == 500.0
    assert attributes["buh_estimated"] is True
    assert attributes["delta_t"] == 5.0
    assert attributes["operation_mode"] == "heating"
    assert attributes["buh_water_side_w"] == 350.0


def test_total_thermal_unknown_when_buh_unknown(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    # Relays missing -> BUH unknown -> total thermal must be unknown too.
    sensor = _make_sensor(sensor_module, "TotalThermalHeatOutput", _heating_data())
    assert sensor.native_value is None


def test_total_thermal_buh_only_when_compressor_confirmed_off(monkeypatch):
    """Missing flow/temp data must not hide BUH-only thermal output."""
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        **_buh_relays(2),
        "input_31": {"value": 0},
    }
    sensor = _make_sensor(
        sensor_module,
        "TotalThermalHeatOutput",
        data,
        options={"buh_stage_power_1": 0.5},
    )
    assert sensor.native_value == 500.0
    assert sensor.extra_state_attributes["compressor_w"] == 0.0
    assert sensor.extra_state_attributes["buh_w"] == 500.0


def test_total_thermal_buh_only_via_discrete_11_fallback(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        **_buh_relays(2),
        "discrete_11": {"value": 0},
    }
    sensor = _make_sensor(
        sensor_module,
        "TotalThermalHeatOutput",
        data,
        options={"buh_stage_power_1": 0.5},
    )
    assert sensor.native_value == 500.0


def test_total_thermal_unknown_when_compressor_state_missing(monkeypatch):
    """Without a confirmed compressor stop, missing data stays unknown."""
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "TotalThermalHeatOutput",
        _buh_relays(2),
        options={"buh_stage_power_1": 0.5},
    )
    assert sensor.native_value is None


def test_total_thermal_unknown_when_compressor_running_but_data_missing(
    monkeypatch,
):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        **_buh_relays(2),
        "input_31": {"value": 1},
    }
    sensor = _make_sensor(
        sensor_module,
        "TotalThermalHeatOutput",
        data,
        options={"buh_stage_power_1": 0.5},
    )
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# BSH power: measured sensor vs configured nominal power
# ---------------------------------------------------------------------------


def test_bsh_power_sensor_takes_precedence(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.bsh": SimpleNamespace(
            state="1200", attributes={"unit_of_measurement": "W"}
        )
    }
    sensor = _make_sensor(
        sensor_module,
        "BshThermalHeatOutput",
        {"discrete_8": {"value": 1}},
        options={"bsh_power": 3.0, "bsh_power_sensor": "sensor.bsh"},
        states=states,
    )
    assert sensor.native_value == 1200.0
    assert sensor.extra_state_attributes["source"] == "power_sensor"


def test_bsh_power_falls_back_to_discrete_8(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "BshThermalHeatOutput",
        {"discrete_8": {"value": 1}},
        options={"bsh_power": 2.0},
    )
    assert sensor.native_value == 2000.0
    assert sensor.extra_state_attributes["source"] == "configured_power"
    assert sensor.extra_state_attributes["estimated"] is True


def test_bsh_power_falls_back_to_input_32(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "BshThermalHeatOutput",
        {"input_32": {"value": 1}},
        options={"bsh_power": 1.5},
    )
    assert sensor.native_value == 1500.0


def test_bsh_power_zero_when_not_running(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "BshThermalHeatOutput",
        {"discrete_8": {"value": 0}},
        options={"bsh_power": 2.0},
    )
    assert sensor.native_value == 0.0
    assert sensor.extra_state_attributes["source"] == "not_running"
    assert sensor.extra_state_attributes["estimated"] is False


def test_bsh_power_unknown_when_running_without_config(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "BshThermalHeatOutput",
        {"discrete_8": {"value": 1}},
    )
    assert sensor.native_value is None
    assert sensor.extra_state_attributes["source"] == "not_configured"


def test_bsh_power_unknown_without_any_signal(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(sensor_module, "BshThermalHeatOutput", {})
    assert sensor.native_value is None
    assert sensor.extra_state_attributes["source"] == "unavailable"


# ---------------------------------------------------------------------------
# Electrical power scopes and consistency
# ---------------------------------------------------------------------------


def test_input_51_total_scope_subtracts_buh(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        **_heating_data(input_51={"value": 2.0}),
        **_buh_relays(2),
    }
    options = {"input_51_scope": "total", "buh_stage_power_1": 0.5}
    sensor = _make_sensor(
        sensor_module, "ElectricalPowerSensor", data, options=options, role="total"
    )
    assert sensor.native_value == 2000.0
    assert sensor.extra_state_attributes["buh_included_in_meter"] is True
    assert sensor.extra_state_attributes["compressor_w"] == 1500.0
    assert sensor.extra_state_attributes["buh_w"] == 500.0


def test_input_51_compressor_scope_adds_buh(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        **_heating_data(input_51={"value": 2.0}),
        **_buh_relays(2),
    }
    options = {"input_51_scope": "compressor", "buh_stage_power_1": 0.5}
    total = _make_sensor(
        sensor_module, "ElectricalPowerSensor", data, options=options, role="total"
    )
    compressor = _make_sensor(
        sensor_module,
        "ElectricalPowerSensor",
        data,
        options=options,
        role="compressor",
    )
    assert total.native_value == 2500.0
    assert compressor.native_value == 2000.0
    assert total.extra_state_attributes["buh_included_in_meter"] is False


def test_external_meter_total_scope_subtracts_buh(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.meter": SimpleNamespace(
            state="3000", attributes={"unit_of_measurement": "W"}
        )
    }
    data = {**_heating_data(input_51={"value": 9.0}), **_buh_relays(2)}
    options = {
        "electric_power_sensor": "sensor.meter",
        "electric_power_sensor_scope": "total",
        "buh_stage_power_1": 0.5,
    }
    sensor = _make_sensor(
        sensor_module,
        "ElectricalPowerSensor",
        data,
        options=options,
        states=states,
        role="total",
    )
    assert sensor.native_value == 3000.0
    assert sensor.extra_state_attributes["compressor_w"] == 2500.0
    assert sensor.extra_state_attributes["source"] == "external"


def test_external_meter_compressor_scope_adds_buh(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.meter": SimpleNamespace(
            state="3000", attributes={"unit_of_measurement": "W"}
        )
    }
    data = {**_heating_data(), **_buh_relays(2)}
    options = {
        "electric_power_sensor": "sensor.meter",
        "electric_power_sensor_scope": "compressor",
        "buh_stage_power_1": 0.5,
    }
    sensor = _make_sensor(
        sensor_module,
        "ElectricalPowerSensor",
        data,
        options=options,
        states=states,
        role="total",
    )
    assert sensor.native_value == 3500.0
    assert sensor.extra_state_attributes["compressor_w"] == 3000.0
    assert sensor.extra_state_attributes["buh_included_in_meter"] is False


def test_electrical_marks_inconsistent_when_buh_exceeds_total(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.meter": SimpleNamespace(
            state="400", attributes={"unit_of_measurement": "W"}
        )
    }
    data = {**_heating_data(), **_buh_relays(2)}
    options = {
        "electric_power_sensor": "sensor.meter",
        "electric_power_sensor_scope": "total",
        "buh_stage_power_1": 0.5,
    }
    sensor = _make_sensor(
        sensor_module,
        "ElectricalPowerSensor",
        data,
        options=options,
        states=states,
        role="compressor",
    )
    assert sensor.native_value == 0.0
    assert sensor.extra_state_attributes["inconsistent"] is True


def test_buh_is_not_double_counted_in_total(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {**_heating_data(input_51={"value": 2.0}), **_buh_relays(2)}
    options = {"input_51_scope": "total", "buh_stage_power_1": 0.5}
    total = _make_sensor(
        sensor_module, "ElectricalPowerSensor", data, options=options, role="total"
    )
    compressor = _make_sensor(
        sensor_module,
        "ElectricalPowerSensor",
        data,
        options=options,
        role="compressor",
    )
    buh = _make_sensor(
        sensor_module, "ElectricalPowerSensor", data, options=options, role="buh"
    )
    assert compressor.native_value + buh.native_value == total.native_value


def test_electrical_power_unknown_without_meter_or_input_51(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    sensor = _make_sensor(
        sensor_module,
        "ElectricalPowerSensor",
        {**_heating_data(), **_buh_relays()},
        role="total",
    )
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# System and compressor CoP
# ---------------------------------------------------------------------------


def _cop_setup(monkeypatch, *, options, states=None, data=None):
    sensor_module = _load_sensor_module(monkeypatch)
    data = data or {
        **_heating_data(input_51={"value": 2.0}),
        **_buh_relays(2),
    }
    return (
        sensor_module,
        _make_sensor(
            sensor_module, "SystemCoPSensor", data, options=options, states=states
        ),
        _make_sensor(
            sensor_module, "CompressorCoPSensor", data, options=options, states=states
        ),
    )


def test_cop_system_uses_total_thermal_and_total_electrical(monkeypatch):
    _, system, _ = _cop_setup(
        monkeypatch,
        options={"input_51_scope": "total", "buh_stage_power_1": 0.5},
    )
    # (3500 compressor + 500 BUH) / 2000 total = 2.0
    assert system.native_value == 2.0
    attributes = system.extra_state_attributes
    assert attributes["thermal_total_w"] == 4000.0
    assert attributes["electrical_total_w"] == 2000.0
    assert attributes["thermal_compressor_w"] == 3500.0
    assert attributes["compressor_w"] == 1500.0
    assert attributes["cop_compressor"] == 2.33


def test_cop_system_unknown_when_electrical_inconsistent(monkeypatch):
    """BUH estimate above the measured total must not yield a CoP."""
    states = {
        "sensor.meter": SimpleNamespace(
            state="400", attributes={"unit_of_measurement": "W"}
        )
    }
    _, system, _ = _cop_setup(
        monkeypatch,
        options={
            "electric_power_sensor": "sensor.meter",
            "electric_power_sensor_scope": "total",
            "buh_stage_power_1": 0.5,
        },
        states=states,
    )
    assert system.native_value is None
    assert system.extra_state_attributes["inconsistent"] is True


def test_cop_compressor_uses_compressor_only_values(monkeypatch):
    _, _, compressor = _cop_setup(
        monkeypatch,
        options={"input_51_scope": "total", "buh_stage_power_1": 0.5},
    )
    # 3500 compressor heat / 1500 compressor electrical = 2.33
    assert compressor.native_value == 2.33
    attributes = compressor.extra_state_attributes
    assert attributes["thermal_w"] == 3500.0
    assert attributes["electrical_w"] == 1500.0
    assert attributes["total_w"] == 2000.0


def test_legacy_cop_ignores_scope_and_buh(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {**_heating_data(input_51={"value": 2.0}), **_buh_relays(2)}
    sensor = _make_sensor(
        sensor_module,
        "CalculatedCoPSensor",
        data,
        options={"input_51_scope": "compressor", "buh_stage_power_1": 0.5},
    )
    # Legacy CoP still uses raw input_51: 3500 / 2000 = 1.75
    assert sensor.native_value == 1.75


def test_legacy_cop_with_external_meter_ignores_total_scope(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    states = {
        "sensor.meter": SimpleNamespace(
            state="3000", attributes={"unit_of_measurement": "W"}
        )
    }
    data = {**_heating_data(), **_buh_relays(2)}
    sensor = _make_sensor(
        sensor_module,
        "CalculatedCoPSensor",
        data,
        options={
            "electric_power_sensor": "sensor.meter",
            "electric_power_sensor_scope": "compressor",
            "buh_stage_power_1": 0.5,
        },
        states=states,
    )
    # Legacy CoP uses the external sensor as-is: 3500 / 3000 = 1.17
    assert sensor.native_value == 1.17


def test_cop_compressor_unknown_during_defrost(monkeypatch):
    sensor_module = _load_sensor_module(monkeypatch)
    data = {
        "input_49": {"value": 10.0},
        "input_40": {"value": 40.0},
        "input_42": {"value": 45.0},
        "input_35": {"value": 1},
        "input_51": {"value": 2.0},
        **_buh_relays(),
    }
    sensor = _make_sensor(
        sensor_module,
        "CompressorCoPSensor",
        data,
        options={"input_51_scope": "total"},
    )
    assert sensor.native_value is None
