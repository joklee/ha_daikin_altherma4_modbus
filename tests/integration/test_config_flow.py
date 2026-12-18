"""Config flow tests for ha_daikin_altherma4_modbus integration."""

import pytest

pytestmark = [pytest.mark.config_flow]

from unittest import mock

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_daikin_altherma4_modbus.core.const import (
    BUH_STAGE_POWER_KEYS,
    CONF_BSH_POWER,
    CONF_BSH_POWER_SENSOR,
    CONF_BUH_POWER_SENSOR,
    CONF_DELTA_T_OFFSET,
    CONF_ELECTRIC_POWER_SENSOR_SCOPE,
    CONF_INPUT_51_SCOPE,
    CONF_UNIT_ID,
    DOMAIN,
)
from custom_components.ha_daikin_altherma4_modbus.integration import (
    config_flow as config_flow_module,
)
from custom_components.ha_daikin_altherma4_modbus.integration.config_flow import (
    _ADVANCED_SECTION_KEYS,
    ConfigFlow,
    OptionsFlow,
)

# Single source of truth: derive from the production section definition so
# a newly added advanced field is nested here automatically.
_ADVANCED_OPTION_KEYS = frozenset(_ADVANCED_SECTION_KEYS)


def _nest_advanced(user_input):
    """Nest advanced option keys the way the collapsible section submits them."""
    advanced = {
        key: value for key, value in user_input.items() if key in _ADVANCED_OPTION_KEYS
    }
    if not advanced:
        return user_input
    return {
        **{
            key: value
            for key, value in user_input.items()
            if key not in _ADVANCED_OPTION_KEYS
        },
        "advanced_options": advanced,
    }


@pytest.mark.asyncio
async def test_config_flow_success(hass, enable_custom_integrations):
    """Test successful config flow execution."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "electric_power_sensor": "sensor.power",
            "demo_mode": True,
        },
    )

    assert result["type"] == "create_entry"
    assert result["title"] == "Daikin Altherma 4 (192.168.1.100)"
    assert result["data"] == {
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 502,
        CONF_UNIT_ID: 1,
    }
    assert result["options"] == {
        "scan_interval": 15,
        "slow_scan_interval": 300,
        "electric_power_sensor": "sensor.power",
        "demo_mode": True,
        "read_only": False,
        "imposed_power_limit_max": 20.0,
    }


@pytest.mark.asyncio
async def test_options_flow_form_default_sanitizes_imposed_limit(
    hass, enable_custom_integrations
):
    """An invalid stored imposed limit (250) shows the resolved default
    (20) as the form default instead of the raw invalid value."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 10,
            "slow_scan_interval": 600,
            "demo_mode": False,
            "imposed_power_limit_max": 250,
        },
    )

    result = await OptionsFlow(entry).async_step_init(None)

    assert result["type"] == "form"
    section_marker = next(
        key for key in result["data_schema"].schema if key.schema == "advanced_options"
    )
    section_schema = result["data_schema"].schema[section_marker].schema
    marker = next(
        key for key in section_schema.schema if key.schema == "imposed_power_limit_max"
    )
    assert marker.default() == 20.0


@pytest.mark.asyncio
async def test_config_flow_read_only_option(hass, enable_custom_integrations):
    """The user flow stores the read-only option."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": True,
            "read_only": True,
        },
    )

    assert result["type"] == "create_entry"
    assert result["options"]["read_only"] is True


@pytest.mark.asyncio
async def test_config_flow_aborts_under_fahrenheit(hass, enable_custom_integrations):
    """The flow refuses to create an entry while Home Assistant uses °F."""
    hass.config.units = US_CUSTOMARY_SYSTEM

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )

    assert result["type"] == "abort"
    assert result["reason"] == "unsupported_temperature_unit"
    assert result["description_placeholders"] == {"temperature_unit": "°F"}
    assert hass.config_entries.flow.async_progress() == []


@pytest.mark.asyncio
async def test_config_flow_invalid_host(hass, enable_custom_integrations):
    """Test config flow with invalid host."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "invalid host with spaces",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert "errors" in result
    assert result["errors"][CONF_HOST] == "invalid_host"


@pytest.mark.asyncio
async def test_config_flow_connection_error(hass, enable_custom_integrations):
    """Test config flow with connection error - connection test fails."""
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(False, "cannot_connect"),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,  # Not demo mode, so connection test runs
            },
        )

    assert result["type"] == "form"
    assert "errors" in result
    assert result["errors"][CONF_HOST] == "cannot_connect"


@pytest.mark.asyncio
async def test_config_flow_connection_success_demo_mode(
    hass, enable_custom_integrations
):
    """Test config flow skips connection test in demo mode."""
    # Even when the Modbus connection would fail, demo mode should bypass the
    # connection test entirely.
    with mock.patch.object(
        config_flow_module,
        "_test_connection",
        new=mock.AsyncMock(side_effect=ConnectionError("device not reachable")),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": True,  # Demo mode skips connection test
            },
        )

    assert result["type"] == "create_entry"
    assert result["title"] == "Daikin Altherma 4 (192.168.1.100)"


@pytest.mark.asyncio
async def test_options_flow(hass, enable_custom_integrations):
    """Test options flow execution."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "electric_power_sensor": "existing_sensor",
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    assert result["step_id"] == "init"

    # Mock user input with updated values
    user_input = _nest_advanced(
        {
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": True,
            "electric_power_sensor": "new_sensor",
        }
    )

    # Execute the options step
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    # Verify successful creation of entry
    assert result["type"] == "create_entry"
    assert result["title"] == ""

    # Verify the updated options
    options_data = result["data"]
    assert options_data["scan_interval"] == 20
    assert options_data["slow_scan_interval"] == 400
    assert options_data["demo_mode"] is True
    assert options_data["electric_power_sensor"] == "new_sensor"
    assert options_data["read_only"] is False


@pytest.mark.asyncio
async def test_options_flow_read_only_toggle(hass, enable_custom_integrations):
    """The options flow can toggle read-only mode."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "read_only": False,
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        _nest_advanced(
            {
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
                "read_only": True,
            }
        ),
    )

    assert result["type"] == "create_entry"
    assert result["data"]["read_only"] is True


class _FakeReadOnlyManager:
    """Minimal manager double for read-only flow checks."""

    def __init__(self, read_only=False, sessions=0):
        self.read_only = read_only
        self.active_write_sessions = sessions

    def apply_read_only(self, enabled):
        self.read_only = bool(enabled)


@pytest.mark.asyncio
async def test_options_flow_read_only_busy_while_service_runs(
    hass, enable_custom_integrations
):
    """Enabling read-only is refused while a write service is running."""
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "read_only": False,
        },
    )
    entry.add_to_hass(hass)
    manager = _FakeReadOnlyManager(read_only=False, sessions=1)
    entry.runtime_data = SimpleNamespace(manager=manager)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        _nest_advanced(
            {
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
                "read_only": True,
            }
        ),
    )

    assert result["type"] == "form"
    assert result["errors"] == {"read_only": "read_only_busy"}
    assert entry.options["read_only"] is False
    assert manager.read_only is False


@pytest.mark.asyncio
async def test_options_flow_read_only_applies_when_idle(
    hass, enable_custom_integrations
):
    """Read-only flips live before the options entry is returned."""
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "read_only": False,
        },
    )
    entry.add_to_hass(hass)
    manager = _FakeReadOnlyManager(read_only=False, sessions=0)
    entry.runtime_data = SimpleNamespace(manager=manager)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        _nest_advanced(
            {
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
                "read_only": True,
            }
        ),
    )

    assert result["type"] == "create_entry"
    assert result["data"]["read_only"] is True
    assert manager.read_only is True


@pytest.mark.asyncio
async def test_options_flow_validation_errors(hass, enable_custom_integrations):
    """Test options flow validation errors."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"

    # Test invalid scan_interval (<= 0)
    user_input = _nest_advanced(
        {
            "scan_interval": 0,
            "slow_scan_interval": 300,
            "demo_mode": False,
        }
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    # Should return form with errors
    assert result["type"] == "form"
    assert "errors" in result
    assert "scan_interval" in result["errors"]
    assert result["errors"]["scan_interval"] == "invalid_scan_interval"

    # Test slow_scan_interval < scan_interval
    user_input = _nest_advanced(
        {
            "scan_interval": 20,
            "slow_scan_interval": 10,  # Less than scan_interval
            "demo_mode": False,
        }
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    # Should return form with errors
    assert result["type"] == "form"
    assert "errors" in result
    assert "slow_scan_interval" in result["errors"]
    assert result["errors"]["slow_scan_interval"] == "slow_must_be_gte_scan"


@pytest.mark.asyncio
async def test_config_flow_show_form_no_input(hass, enable_custom_integrations):
    """Test config flow shows form when no user input provided."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data=None,
    )

    assert result["type"] == "form"
    assert result["step_id"] == "user"
    assert result["errors"] == {}
    assert result["last_step"] is True


@pytest.mark.asyncio
async def test_config_flow_empty_electric_power_sensor(
    hass, enable_custom_integrations
):
    """Test config flow excludes empty electric_power_sensor from options."""
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        # Prevent auto-setup after entry creation from opening real sockets
        # (blocked by pytest-socket in the HA test harness).
        mock.patch(
            "custom_components.ha_daikin_altherma4_modbus.async_setup_entry",
            new=mock.AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "electric_power_sensor": "",  # Empty string
                "demo_mode": False,
            },
        )

    assert result["type"] == "create_entry"
    assert result["title"] == "Daikin Altherma 4 (192.168.1.100)"
    assert result["data"] == {
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 502,
        CONF_UNIT_ID: 1,
    }
    # Empty electric_power_sensor should not be in options
    assert "electric_power_sensor" not in result["options"]
    assert result["options"]["scan_interval"] == 15
    assert result["options"]["demo_mode"] is False


@pytest.mark.asyncio
async def test_config_flow_invalid_port_low(hass, enable_custom_integrations):
    """Test config flow with port < 1."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 0,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_PORT] == "invalid_port"


@pytest.mark.asyncio
async def test_config_flow_invalid_port_high(hass, enable_custom_integrations):
    """Test config flow with port > 65535."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 65536,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_PORT] == "invalid_port"


@pytest.mark.asyncio
async def test_config_flow_invalid_scan_interval_zero(hass, enable_custom_integrations):
    """Test config flow with scan_interval = 0."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": 0,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"]["scan_interval"] == "invalid_scan_interval"


@pytest.mark.asyncio
async def test_config_flow_invalid_scan_interval_negative(
    hass, enable_custom_integrations
):
    """Test config flow with negative scan_interval."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": -5,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"]["scan_interval"] == "invalid_scan_interval"


@pytest.mark.asyncio
async def test_config_flow_slow_less_than_scan(hass, enable_custom_integrations):
    """Test config flow with slow_scan_interval < scan_interval."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": 30,
            "slow_scan_interval": 20,  # Less than scan_interval
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"]["slow_scan_interval"] == "slow_must_be_gte_scan"


@pytest.mark.asyncio
async def test_options_flow_show_form_with_current_values(
    hass, enable_custom_integrations
):
    """Test that options flow shows form with current values."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 25,
            "slow_scan_interval": 500,
            "demo_mode": True,
            "electric_power_sensor": "test_sensor",
        },
    )
    entry.add_to_hass(hass)

    # Call without user input to show form
    result = await hass.config_entries.options.async_init(entry.entry_id)

    # Verify form is shown
    assert result["type"] == "form"
    assert result["step_id"] == "init"

    # Verify schema contains current values as defaults
    schema = result["data_schema"].schema
    assert "scan_interval" in schema
    assert "slow_scan_interval" in schema
    section_marker = next(key for key in schema if key.schema == "advanced_options")
    section_schema = schema[section_marker].schema.schema
    assert "demo_mode" in section_schema
    assert "electric_power_sensor" in section_schema


@pytest.mark.asyncio
async def test_options_flow_empty_electric_power_sensor(
    hass, enable_custom_integrations
):
    """Test that options flow excludes empty electric_power_sensor from options."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "electric_power_sensor": "existing_sensor",
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"

    # Provide empty electric_power_sensor
    user_input = _nest_advanced(
        {
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": True,
            "electric_power_sensor": "",  # Empty string
        }
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    # Verify successful creation of entry
    assert result["type"] == "create_entry"
    # Empty electric_power_sensor should not be in options
    assert "electric_power_sensor" not in result["data"]
    assert result["data"]["scan_interval"] == 20
    assert result["data"]["demo_mode"] is True


@pytest.mark.asyncio
async def test_config_flow_ipv6_host(hass, enable_custom_integrations):
    """Test config flow with IPv6 address."""
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        # Prevent auto-setup after entry creation from opening real sockets
        # (blocked by pytest-socket in the HA test harness).
        mock.patch(
            "custom_components.ha_daikin_altherma4_modbus.async_setup_entry",
            new=mock.AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "::1",  # IPv6 localhost
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
            },
        )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_HOST] == "::1"


@pytest.mark.asyncio
async def test_config_flow_valid_hostname(hass, enable_custom_integrations):
    """Test config flow with valid hostname."""
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        # Prevent auto-setup after entry creation from opening real sockets
        # (blocked by pytest-socket in the HA test harness).
        mock.patch(
            "custom_components.ha_daikin_altherma4_modbus.async_setup_entry",
            new=mock.AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "heatpump.local",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
            },
        )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_HOST] == "heatpump.local"


@pytest.mark.asyncio
async def test_config_flow_empty_host(hass, enable_custom_integrations):
    """Test config flow with empty host."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_HOST] == "invalid_host"


@pytest.mark.asyncio
async def test_config_flow_hostname_too_long(hass, enable_custom_integrations):
    """Test config flow with hostname exceeding 253 chars."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "a" * 254,  # Too long
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_HOST] == "invalid_host"


@pytest.mark.asyncio
async def test_config_flow_hostname_hyphen_edge_cases(hass, enable_custom_integrations):
    """Test config flow with hostname starting/ending with hyphen."""
    # Hostname starting with hyphen
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "-invalid.local",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_HOST] == "invalid_host"

    # Hostname ending with hyphen
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "invalid-.local",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_HOST] == "invalid_host"


@pytest.mark.asyncio
async def test_config_flow_hostname_empty_label(hass, enable_custom_integrations):
    """Test config flow with empty label in hostname."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "invalid..host.local",  # Empty label between dots
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_HOST] == "invalid_host"


@pytest.mark.asyncio
async def test_async_get_options_flow(hass, enable_custom_integrations):
    """Test that async_get_options_flow returns OptionsFlow instance."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )

    flow = ConfigFlow()
    options_flow = flow.async_get_options_flow(config_entry)

    assert isinstance(options_flow, OptionsFlow)
    assert options_flow._config_entry == config_entry


@pytest.mark.asyncio
async def test_config_flow_probe_read_failure_still_creates_entry(
    hass, enable_custom_integrations
):
    """A failed probe read must not block entry creation once connected.

    The probe seam reports success (connection verified); the read inside the
    temporary unit is what exercises the device, so an exception there must
    not be surfaced to the user.
    """
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        # Prevent auto-setup after entry creation from opening real sockets
        # (blocked by pytest-socket in the HA test harness).
        mock.patch(
            "custom_components.ha_daikin_altherma4_modbus.async_setup_entry",
            new=mock.AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
            },
        )

    assert result["type"] == "create_entry"
    assert result["title"] == "Daikin Altherma 4 (192.168.1.100)"


@pytest.mark.asyncio
async def test_config_flow_probe_exception_becomes_cannot_connect(
    hass, enable_custom_integrations
):
    """An unexpected probe exception is surfaced as cannot_connect.

    The probe runs inside ``config_flow._test_connection``'s own error
    handling; the flow must present the failure as a normal form error
    instead of letting the exception escape.
    """
    import custom_components.ha_daikin_altherma4_modbus.modbus.connection_manager as cm

    with mock.patch.object(
        cm,
        "async_test_connection_with_temporary_unit",
        new=mock.AsyncMock(side_effect=ConnectionError("probe crashed")),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
            },
        )

    assert result["type"] == "form"
    assert "errors" in result
    assert result["errors"][CONF_HOST] == "cannot_connect"


@pytest.mark.asyncio
async def test_config_flow_single_label_hostname(hass, enable_custom_integrations):
    """Test config flow with single label hostname."""
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        # Prevent auto-setup after entry creation from opening real sockets
        # (blocked by pytest-socket in the HA test harness).
        mock.patch(
            "custom_components.ha_daikin_altherma4_modbus.async_setup_entry",
            new=mock.AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "localhost",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
            },
        )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_HOST] == "localhost"


@pytest.mark.asyncio
async def test_config_flow_hostname_with_only_numbers(hass, enable_custom_integrations):
    """Test config flow with hostname containing only numbers."""
    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        # Prevent auto-setup after entry creation from opening real sockets
        # (blocked by pytest-socket in the HA test harness).
        mock.patch(
            "custom_components.ha_daikin_altherma4_modbus.async_setup_entry",
            new=mock.AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={
                CONF_HOST: "123456",
                CONF_PORT: 502,
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
            },
        )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_HOST] == "123456"


@pytest.mark.asyncio
async def test_options_flow_missing_keys_in_input(hass, enable_custom_integrations):
    """Test options flow when some keys are missing from user input."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "electric_power_sensor": "existing_sensor",
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"

    # Provide partial input (missing electric_power_sensor)
    user_input = _nest_advanced(
        {
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": True,
            # electric_power_sensor is missing
        }
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    # Should still create entry with provided values
    assert result["type"] == "create_entry"
    assert result["data"]["scan_interval"] == 20
    assert result["data"]["slow_scan_interval"] == 400
    assert result["data"]["demo_mode"] is True
    # The real HA flow applies the options schema, which fills missing keys
    # with the current option values used as form defaults.
    assert result["data"]["electric_power_sensor"] == "existing_sensor"


@pytest.mark.asyncio
async def test_config_flow_uses_homeassistant_const(hass, enable_custom_integrations):
    """Test config flow resolves CONF_HOST/CONF_PORT from Home Assistant.

    The integration imports the connection constants from
    ``homeassistant.const`` at module import time. In a real HA environment
    this import always succeeds, so the module-level constants must be the
    ones provided by Home Assistant.
    """
    assert config_flow_module.CONF_HOST is CONF_HOST
    assert config_flow_module.CONF_PORT is CONF_PORT


@pytest.mark.asyncio
async def test_config_flow_reauth_shows_form(hass, enable_custom_integrations):
    """Test reauth flow shows form."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reauth"


@pytest.mark.asyncio
async def test_config_flow_reauth_success(hass, enable_custom_integrations):
    """Test reauth flow success."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    # Schedule-reload would load the whole integration; only assert the call.
    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ) as reload_mock:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_HOST] == "192.168.1.200"
    assert entry.options["scan_interval"] == 20
    reload_mock.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_config_flow_reauth_sets_new_electric_power_sensor(
    hass, enable_custom_integrations
):
    """Test reauth flow writes a provided electric power sensor to options."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    # Schedule-reload would load the whole integration; only assert the call.
    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ) as reload_mock:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "electric_power_sensor": "  sensor.new  ",  # stripped before writing
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.options["electric_power_sensor"] == "sensor.new"
    reload_mock.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_config_flow_reauth_empty_electric_power_sensor_not_written(
    hass, enable_custom_integrations
):
    """Test reauth flow does not write an empty electric power sensor."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "electric_power_sensor": "sensor.old"},
    )
    entry.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ) as reload_mock:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "electric_power_sensor": "",
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    # Reauth rebuilds options from scratch: an empty sensor is not written and
    # a previously configured sensor is dropped (unlike reconfigure, which
    # copies existing options).
    assert entry.options == {
        "scan_interval": 20,
        "slow_scan_interval": 400,
        "demo_mode": True,
        "read_only": False,
        "imposed_power_limit_max": 20.0,
    }
    reload_mock.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_config_flow_reauth_connection_success(hass, enable_custom_integrations):
    """Test reauth flow with demo_mode=False and a successful connection test."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        mock.patch.object(
            hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
        ) as reload_mock,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": False,  # Not demo mode, so connection test runs
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_HOST] == "192.168.1.200"
    assert entry.options["scan_interval"] == 20
    reload_mock.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_config_flow_reauth_duplicate_host_port(hass, enable_custom_integrations):
    """Test reauth aborts when the target host/port/unit already exists.

    Reauth must not be able to give two entries the same identity
    (host:port:unit_id) by reauthenticating one entry onto another
    entry's connection details.
    """
    entry_a = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502:1",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry_b = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.200:502:1",
        data={CONF_HOST: "192.168.1.200", CONF_PORT: 502, CONF_UNIT_ID: 1},
        options={"scan_interval": 15},
    )
    entry_a.add_to_hass(hass)
    entry_b.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ) as reload_mock:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry_a.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",  # already used by entry_b
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    # Neither entry may have been modified.
    assert entry_a.data == {CONF_HOST: "192.168.1.100", CONF_PORT: 502}
    assert entry_b.data == {
        CONF_HOST: "192.168.1.200",
        CONF_PORT: 502,
        CONF_UNIT_ID: 1,
    }
    reload_mock.assert_not_called()


@pytest.mark.asyncio
async def test_config_flow_reauth_invalid_host(hass, enable_custom_integrations):
    """Test reauth flow with invalid host."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
        data={
            CONF_HOST: "invalid host with spaces",
            CONF_PORT: 502,
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reauth"
    assert "errors" in result
    assert result["errors"][CONF_HOST] == "invalid_host"


@pytest.mark.asyncio
async def test_config_flow_reauth_connection_error(hass, enable_custom_integrations):
    """Test reauth flow with connection error keeps the entry unchanged."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(False, "cannot_connect"),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": False,  # Not demo mode, so connection test runs
            },
        )

    # Flow stays open with the connection error.
    assert result["type"] == "form"
    assert result["step_id"] == "reauth"
    assert result["errors"][CONF_HOST] == "cannot_connect"

    # Existing working configuration must not be overwritten.
    assert entry.data == {CONF_HOST: "192.168.1.100", CONF_PORT: 502}
    assert entry.options == {"scan_interval": 15}
    assert entry.unique_id == "192.168.1.100:502"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_shows_form(hass, enable_custom_integrations):
    """Test reconfigure flow shows form."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_success(hass, enable_custom_integrations):
    """Test reconfigure flow updates data, options and unique_id, then reloads."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "electric_power_sensor": "sensor.power",
            "imposed_power_limit_max": 30,
        },
    )
    entry.add_to_hass(hass)

    # Schedule-reload would load the whole integration; only assert the call.
    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ) as reload_mock:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {
        CONF_HOST: "192.168.1.200",
        CONF_PORT: 502,
        CONF_UNIT_ID: 1,
    }
    assert entry.options == {
        "electric_power_sensor": "sensor.power",
        "scan_interval": 20,
        "slow_scan_interval": 400,
        "demo_mode": True,
        "read_only": False,
        # Carried over (normalized) although the reconfigure flow has
        # no field for it.
        "imposed_power_limit_max": 30.0,
    }
    assert entry.unique_id == "192.168.1.200:502:1"
    reload_mock.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_config_flow_reconfigure_preserves_unknown_options(
    hass, enable_custom_integrations
):
    """Test reconfigure flow preserves options the integration does not know."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            "electric_power_sensor": "sensor.power",
            "some_future_option": "keep-me",
        },
    )
    entry.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    # Unknown/future options survive the reconfigure merge.
    assert entry.options["some_future_option"] == "keep-me"
    # Known options are preserved when not provided and updated when provided.
    assert entry.options["electric_power_sensor"] == "sensor.power"
    assert entry.options["scan_interval"] == 20
    assert entry.options["slow_scan_interval"] == 400
    assert entry.options["demo_mode"] is True


@pytest.mark.asyncio
async def test_config_flow_reauth_read_only_busy(hass, enable_custom_integrations):
    """Reauth refuses to enable read-only while a write service runs."""
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "read_only": False},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        manager=_FakeReadOnlyManager(read_only=False, sessions=1)
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_REAUTH,
            "entry_id": entry.entry_id,
        },
        data={
            CONF_HOST: "192.168.1.200",
            CONF_PORT: 502,
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": True,
            "read_only": True,
        },
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reauth"
    assert result["errors"] == {"read_only": "read_only_busy"}
    assert entry.data[CONF_HOST] == "192.168.1.100"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_read_only_busy(hass, enable_custom_integrations):
    """Reconfigure refuses to enable read-only while a write service runs."""
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "read_only": False},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        manager=_FakeReadOnlyManager(read_only=False, sessions=1)
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
        data={
            CONF_HOST: "192.168.1.200",
            CONF_PORT: 502,
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": True,
            "read_only": True,
        },
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"read_only": "read_only_busy"}
    assert entry.data[CONF_HOST] == "192.168.1.100"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_rechecks_busy_after_connection_test(
    hass, enable_custom_integrations
):
    """A service starting during the connection test still blocks read-only."""
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "read_only": False},
    )
    entry.add_to_hass(hass)
    manager = _FakeReadOnlyManager(read_only=False, sessions=0)
    entry.runtime_data = SimpleNamespace(manager=manager)

    async def connection_test(*_args, **_kwargs):
        manager.active_write_sessions = 1
        return True, None

    with mock.patch.object(
        config_flow_module, "_test_connection", side_effect=connection_test
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": False,
                "read_only": True,
            },
        )

    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"read_only": "read_only_busy"}
    assert manager.read_only is False
    assert entry.data[CONF_HOST] == "192.168.1.100"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_connection_success_not_demo(
    hass, enable_custom_integrations
):
    """Test reconfigure flow with demo_mode=False and a successful connection."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "electric_power_sensor": "sensor.power"},
    )
    entry.add_to_hass(hass)

    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(True, None),
        ),
        mock.patch.object(
            hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
        ) as reload_mock,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": False,  # Not demo mode, so connection test runs
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {
        CONF_HOST: "192.168.1.200",
        CONF_PORT: 502,
        CONF_UNIT_ID: 1,
    }
    assert entry.options["scan_interval"] == 20
    assert entry.options["electric_power_sensor"] == "sensor.power"
    assert entry.unique_id == "192.168.1.200:502:1"
    reload_mock.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_config_flow_reconfigure_empty_electric_power_sensor_clears_existing(
    hass, enable_custom_integrations
):
    """Test reconfigure flow with an empty sensor input clears the existing one.

    Like reauth and the options flow, reconfigure treats an explicit empty
    string as "no sensor" and removes the previously configured value.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "electric_power_sensor": "sensor.power"},
    )
    entry.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "electric_power_sensor": "",
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    # An explicit empty string clears the previously configured sensor.
    assert "electric_power_sensor" not in entry.options


@pytest.mark.asyncio
async def test_config_flow_reconfigure_updates_electric_power_sensor(
    hass, enable_custom_integrations
):
    """Test reconfigure flow writes a non-empty electric power sensor.

    Complements the empty-sensor test above: a non-empty value must
    overwrite a previously configured sensor in the merged options.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "electric_power_sensor": "sensor.power"},
    )
    entry.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "electric_power_sensor": "  sensor.new  ",  # stripped before writing
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    # A non-empty value overwrites the previously configured sensor.
    assert entry.options["electric_power_sensor"] == "sensor.new"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_validation_error(
    hass, enable_custom_integrations
):
    """Test reconfigure flow with invalid input keeps the entry unchanged."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
        data={
            CONF_HOST: "invalid host with spaces",
            CONF_PORT: 502,
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": False,
        },
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"
    assert "errors" in result
    assert result["errors"][CONF_HOST] == "invalid_host"
    assert entry.data[CONF_HOST] == "192.168.1.100"
    assert entry.unique_id == "192.168.1.100:502"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_connection_error(
    hass, enable_custom_integrations
):
    """Test reconfigure flow with connection error keeps the entry unchanged."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            return_value=(False, "cannot_connect"),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": False,  # Not demo mode, so connection test runs
            },
        )

    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"
    assert "errors" in result
    assert result["errors"][CONF_HOST] == "cannot_connect"
    assert entry.data[CONF_HOST] == "192.168.1.100"
    assert entry.unique_id == "192.168.1.100:502"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_duplicate_host_port(
    hass, enable_custom_integrations
):
    """Test reconfigure aborts when the target host/port/unit already exists."""
    entry_a = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502:1",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry_b = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.200:502:1",
        data={CONF_HOST: "192.168.1.200", CONF_PORT: 502, CONF_UNIT_ID: 1},
        options={"scan_interval": 15},
    )
    entry_a.add_to_hass(hass)
    entry_b.add_to_hass(hass)

    # Schedule-reload would load the whole integration; only assert the call.
    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ) as reload_mock:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry_a.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",  # already used by entry_b
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    # Neither entry may have been modified.
    assert entry_a.data == {CONF_HOST: "192.168.1.100", CONF_PORT: 502}
    assert entry_b.data == {
        CONF_HOST: "192.168.1.200",
        CONF_PORT: 502,
        CONF_UNIT_ID: 1,
    }
    reload_mock.assert_not_called()


@pytest.mark.asyncio
async def test_config_flow_unique_id_prevents_duplicates(
    hass, enable_custom_integrations
):
    """Test that unique ID prevents duplicate entries."""
    existing = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502:1",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "demo_mode": True},
    )
    existing.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": True,
        },
    )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


def test_config_flow_registers_as_handler_for_domain():
    """Regression: the flow class must self-register as handler for DOMAIN.

    Home Assistant only registers config flow handlers when the flow class is
    declared with ``domain=<DOMAIN>`` (see ``ConfigFlow.__init_subclass__`` in
    ``homeassistant.config_entries``). Without registration, boot-time
    migration of a stored entry fails with "Flow handler not found for entry
    ..." and the entry is left in MIGRATION_ERROR state.
    """
    # Importing the module above registers the class in the HA handler registry.
    assert config_entries.HANDLERS.get(DOMAIN) is ConfigFlow

    # Since config schema version 2 the entry ``data`` carries ``unit_id``.
    # Stored version-1 entries (existing installs, Docker demo test) are
    # migrated at boot by ``async_migrate_entry`` without user interaction.
    assert ConfigFlow.VERSION == 2
    assert ConfigFlow.MINOR_VERSION == 1


@pytest.mark.asyncio
async def test_options_flow_persists_thermal_options(hass, enable_custom_integrations):
    """Thermal/electrical options are written and unknown keys survive."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "some_future_option": "keep-me"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"

    user_input = _nest_advanced(
        {
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": False,
            CONF_DELTA_T_OFFSET: 1.5,
            CONF_INPUT_51_SCOPE: "compressor",
            CONF_ELECTRIC_POWER_SENSOR_SCOPE: "compressor",
            CONF_BUH_POWER_SENSOR: "  sensor.buh  ",
            CONF_BSH_POWER_SENSOR: "sensor.bsh",
            CONF_BSH_POWER: 2.0,
            "buh_stage_power_1": 1.0,
            "buh_stage_power_2": 2.0,
        }
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )

    assert result["type"] == "create_entry"
    options = result["data"]
    assert options[CONF_DELTA_T_OFFSET] == 1.5
    assert options[CONF_INPUT_51_SCOPE] == "compressor"
    assert options[CONF_ELECTRIC_POWER_SENSOR_SCOPE] == "compressor"
    assert options[CONF_BUH_POWER_SENSOR] == "sensor.buh"
    assert options[CONF_BSH_POWER_SENSOR] == "sensor.bsh"
    assert options[CONF_BSH_POWER] == 2.0
    assert options["buh_stage_power_1"] == 1.0
    assert options["buh_stage_power_2"] == 2.0
    assert options["some_future_option"] == "keep-me"


@pytest.mark.asyncio
async def test_options_flow_clears_empty_thermal_sensor_ids(
    hass, enable_custom_integrations
):
    """Clearing a previously configured sensor entity removes the key."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            CONF_BUH_POWER_SENSOR: "sensor.buh",
            CONF_BSH_POWER_SENSOR: "sensor.bsh",
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        _nest_advanced(
            {
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
                CONF_BUH_POWER_SENSOR: "   ",
                CONF_BSH_POWER_SENSOR: "",
            }
        ),
    )

    assert result["type"] == "create_entry"
    assert CONF_BUH_POWER_SENSOR not in result["data"]
    assert CONF_BSH_POWER_SENSOR not in result["data"]


@pytest.mark.asyncio
async def test_options_flow_rejects_invalid_scope(hass, enable_custom_integrations):
    """An invalid electrical scope re-renders the form with an error."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        _nest_advanced(
            {
                "scan_interval": 15,
                "slow_scan_interval": 300,
                "demo_mode": False,
                CONF_INPUT_51_SCOPE: "bogus",
                CONF_ELECTRIC_POWER_SENSOR_SCOPE: "bogus",
            }
        ),
    )

    assert result["type"] == "form"
    assert result["step_id"] == "init"
    assert result["errors"] == {
        CONF_INPUT_51_SCOPE: "invalid_scope",
        CONF_ELECTRIC_POWER_SENSOR_SCOPE: "invalid_scope",
    }


def test_advanced_schema_rejects_out_of_range_values():
    """The form schema rejects out-of-range thermal values before merging."""
    import voluptuous as vol

    schema = vol.Schema(config_flow_module._advanced_option_fields({}))

    with pytest.raises(vol.Invalid):
        schema({CONF_DELTA_T_OFFSET: 42.0})
    with pytest.raises(vol.Invalid):
        schema({CONF_DELTA_T_OFFSET: -6.0})
    with pytest.raises(vol.Invalid):
        schema({CONF_BSH_POWER: -1.0})
    with pytest.raises(vol.Invalid):
        schema({"buh_stage_power_1": 99.0})


def test_validate_advanced_values_reports_invalid_fields():
    """The defensive validator maps bad values to their specific errors."""
    errors = config_flow_module._validate_advanced_values(
        {
            CONF_INPUT_51_SCOPE: "bogus",
            CONF_ELECTRIC_POWER_SENSOR_SCOPE: "bogus",
            CONF_DELTA_T_OFFSET: "not-a-number",
            CONF_BSH_POWER: "not-a-number",
            "buh_stage_power_1": 99.0,
        }
    )

    assert errors == {
        CONF_INPUT_51_SCOPE: "invalid_scope",
        CONF_ELECTRIC_POWER_SENSOR_SCOPE: "invalid_scope",
        CONF_DELTA_T_OFFSET: "invalid_delta_t_offset",
        CONF_BSH_POWER: "invalid_power",
        "buh_stage_power_1": "invalid_power",
    }


@pytest.mark.asyncio
async def test_options_flow_thermal_defaults(hass, enable_custom_integrations):
    """The advanced fields default to the documented values."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"]
    defaults = schema({"advanced_options": {}})["advanced_options"]

    assert defaults[CONF_DELTA_T_OFFSET] == 0.0
    assert defaults[CONF_INPUT_51_SCOPE] == "total"
    assert defaults[CONF_ELECTRIC_POWER_SENSOR_SCOPE] == "total"
    assert defaults[CONF_BSH_POWER] == 0.0
    for key in BUH_STAGE_POWER_KEYS:
        assert defaults[key] == 0.0


@pytest.mark.asyncio
async def test_config_flow_reauth_preserves_thermal_and_unknown_options(
    hass, enable_custom_integrations
):
    """Reauth updates advanced options while preserving unknown keys."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            CONF_DELTA_T_OFFSET: 0.5,
            CONF_INPUT_51_SCOPE: "total",
            "some_future_option": "keep-me",
        },
    )
    entry.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
                CONF_DELTA_T_OFFSET: 1.0,
                CONF_INPUT_51_SCOPE: "compressor",
                CONF_BUH_POWER_SENSOR: "sensor.buh",
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.options[CONF_DELTA_T_OFFSET] == 1.0
    assert entry.options[CONF_INPUT_51_SCOPE] == "compressor"
    assert entry.options[CONF_BUH_POWER_SENSOR] == "sensor.buh"
    assert entry.options["some_future_option"] == "keep-me"


@pytest.mark.asyncio
async def test_config_flow_reauth_rejects_invalid_scope(
    hass, enable_custom_integrations
):
    """Reauth refuses an invalid electrical scope without saving."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, CONF_INPUT_51_SCOPE: "total"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_REAUTH,
            "entry_id": entry.entry_id,
        },
        data={
            CONF_HOST: "192.168.1.200",
            CONF_PORT: 502,
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "demo_mode": True,
            CONF_INPUT_51_SCOPE: "nonsense",
        },
    )

    assert result["type"] == "form"
    assert result["step_id"] == "reauth"
    assert result["errors"] == {CONF_INPUT_51_SCOPE: "invalid_scope"}
    assert entry.options[CONF_INPUT_51_SCOPE] == "total"


@pytest.mark.asyncio
async def test_config_flow_reconfigure_updates_thermal_options(
    hass, enable_custom_integrations
):
    """Reconfigure writes advanced options and keeps unknown keys."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            CONF_DELTA_T_OFFSET: 0.0,
            "some_future_option": "keep-me",
        },
    )
    entry.add_to_hass(hass)

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_RECONFIGURE,
                "entry_id": entry.entry_id,
            },
            data={
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "demo_mode": True,
                CONF_DELTA_T_OFFSET: -0.5,
                CONF_ELECTRIC_POWER_SENSOR_SCOPE: "compressor",
                "buh_stage_power_3": 1.5,
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert entry.options[CONF_DELTA_T_OFFSET] == -0.5
    assert entry.options[CONF_ELECTRIC_POWER_SENSOR_SCOPE] == "compressor"
    assert entry.options["buh_stage_power_3"] == 1.5
    assert entry.options["some_future_option"] == "keep-me"


def _schema_default(schema_dict, key):
    """Return the default of the schema marker for ``key``."""
    marker = next(item for item in schema_dict if item.schema == key)
    return marker.default()


def _section_inner_schema(schema_dict):
    """Return the inner schema dict of the advanced_options section."""
    section_marker = next(
        item for item in schema_dict if item.schema == "advanced_options"
    )
    return schema_dict[section_marker].schema.schema


@pytest.mark.asyncio
async def test_options_flow_demo_mode_fallback_preserves_current(
    hass, enable_custom_integrations
):
    """A missing demo_mode key keeps the stored value (direct step call)."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "demo_mode": True,
        },
    )
    entry.add_to_hass(hass)

    flow = OptionsFlow(entry)
    result = await flow.async_step_init(
        {
            "scan_interval": 20,
            "slow_scan_interval": 400,
            "advanced_options": {},
        }
    )

    assert result["type"] == "create_entry"
    assert result["data"]["demo_mode"] is True


@pytest.mark.asyncio
async def test_options_flow_rejects_non_string_electric_power_sensor(
    hass, enable_custom_integrations
):
    """A non-string electric_power_sensor is rejected, not crashed on."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "slow_scan_interval": 300},
    )
    entry.add_to_hass(hass)

    flow = OptionsFlow(entry)
    result = await flow.async_step_init(
        {
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "advanced_options": {"electric_power_sensor": 123},
        }
    )

    assert result["type"] == "form"
    assert result["errors"]["electric_power_sensor"] == "invalid_entity_id"


@pytest.mark.asyncio
async def test_options_flow_error_form_preserves_submitted_values(
    hass, enable_custom_integrations
):
    """After a validation error the form keeps the submitted values."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "slow_scan_interval": 300},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        _nest_advanced(
            {
                "scan_interval": 0,
                "slow_scan_interval": 777,
                CONF_DELTA_T_OFFSET: 1.5,
            }
        ),
    )

    assert result["type"] == "form"
    assert result["errors"]["scan_interval"] == "invalid_scan_interval"
    schema = result["data_schema"].schema
    assert _schema_default(schema, "slow_scan_interval") == 777
    inner = _section_inner_schema(schema)
    assert _schema_default(inner, CONF_DELTA_T_OFFSET) == 1.5


@pytest.mark.asyncio
async def test_config_flow_user_error_form_preserves_advanced_input(
    hass, enable_custom_integrations
):
    """After a user-step error the advanced section keeps the input."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={
            CONF_HOST: "bad host!",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "advanced_options": {
                "demo_mode": True,
                "electric_power_sensor": "sensor.power",
                CONF_DELTA_T_OFFSET: 2.0,
            },
        },
    )

    assert result["type"] == "form"
    assert result["errors"][CONF_HOST] == "invalid_host"
    schema = result["data_schema"].schema
    assert _schema_default(schema, CONF_HOST) == "bad host!"
    inner = _section_inner_schema(schema)
    assert _schema_default(inner, "demo_mode") is True
    assert _schema_default(inner, "electric_power_sensor") == "sensor.power"
    assert _schema_default(inner, CONF_DELTA_T_OFFSET) == 2.0


@pytest.mark.asyncio
async def test_config_flow_user_nested_advanced_via_configure(
    hass, enable_custom_integrations
):
    """User step accepts the nested section via the real flow-schema path."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == "form"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "192.168.1.50",
            CONF_PORT: 502,
            "scan_interval": 15,
            "slow_scan_interval": 300,
            "advanced_options": {
                "demo_mode": True,
                "electric_power_sensor": "  sensor.power  ",
                CONF_DELTA_T_OFFSET: 1.5,
            },
        },
    )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_HOST] == "192.168.1.50"
    assert result["options"]["demo_mode"] is True
    assert result["options"]["electric_power_sensor"] == "sensor.power"
    assert result["options"][CONF_DELTA_T_OFFSET] == 1.5


@pytest.mark.asyncio
async def test_config_flow_reauth_nested_advanced_via_configure(
    hass, enable_custom_integrations
):
    """Reauth step accepts the nested section via the real flow-schema path."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "electric_power_sensor": "sensor.old"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
    )
    assert result["type"] == "form"

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "advanced_options": {
                    "demo_mode": True,
                    "electric_power_sensor": "  sensor.new  ",
                    CONF_DELTA_T_OFFSET: 2.0,
                },
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.options["demo_mode"] is True
    assert entry.options["electric_power_sensor"] == "sensor.new"
    assert entry.options[CONF_DELTA_T_OFFSET] == 2.0


@pytest.mark.asyncio
async def test_config_flow_reconfigure_nested_advanced_via_configure(
    hass, enable_custom_integrations
):
    """Reconfigure accepts nested input; explicit empty sensor clears it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={CONF_HOST: "192.168.1.100", CONF_PORT: 502},
        options={"scan_interval": 15, "electric_power_sensor": "sensor.power"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    assert result["type"] == "form"

    with mock.patch.object(
        hass.config_entries, "async_schedule_reload", new=mock.MagicMock()
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.200",
                CONF_PORT: 502,
                "scan_interval": 20,
                "slow_scan_interval": 400,
                "advanced_options": {
                    "demo_mode": True,
                    "electric_power_sensor": "",
                    CONF_DELTA_T_OFFSET: 3.0,
                },
            },
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert entry.options["demo_mode"] is True
    assert "electric_power_sensor" not in entry.options
    assert entry.options[CONF_DELTA_T_OFFSET] == 3.0


@pytest.mark.asyncio
async def test_options_flow_defaults_fall_back_to_entry_data(
    hass, enable_custom_integrations
):
    """Values stored only in ``data`` still show as form defaults."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="192.168.1.100:502",
        data={
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 502,
            "scan_interval": 42,
            "slow_scan_interval": 4242,
            "demo_mode": True,
        },
        options={},
    )
    entry.add_to_hass(hass)

    result = await OptionsFlow(entry).async_step_init(None)

    assert result["type"] == "form"
    schema = result["data_schema"].schema
    assert _schema_default(schema, "scan_interval") == 42
    assert _schema_default(schema, "slow_scan_interval") == 4242
    assert _schema_default(_section_inner_schema(schema), "demo_mode") is True
