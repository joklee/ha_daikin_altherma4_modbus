"""Setup/unload/coordinator edge paths with the real integration module.

All tests stay offline: demo mode uses the mock client, and non-demo tests
stub the ``config_flow._test_connection`` seam. Covers migration,
endpoint sharing, probe failures, setup rollback, unload failures and
coordinator ``UpdateFailed`` handling with repair issues.
"""

from types import SimpleNamespace
from unittest import mock
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.issue_registry import async_get as async_get_issue_registry
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_daikin_altherma4_modbus import (
    _has_other_entry_for_endpoint,
    async_migrate_entry,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.ha_daikin_altherma4_modbus.core.const import (
    CONF_UNIT_ID,
    DOMAIN,
)
from custom_components.ha_daikin_altherma4_modbus.core.exceptions import (
    ModbusConnectionException,
    ModbusInvalidAddressException,
)
from custom_components.ha_daikin_altherma4_modbus.integration import (
    config_flow as config_flow_module,
)


def _demo_entry(**overrides):
    data = {CONF_HOST: "192.0.2.10", CONF_PORT: 502, CONF_UNIT_ID: 1}
    options = {"scan_interval": 5, "slow_scan_interval": 30, "demo_mode": True}
    data.update(overrides.pop("data", {}))
    options.update(overrides.pop("options", {}))
    return MockConfigEntry(
        domain=DOMAIN,
        title="Daikin Altherma 4 (192.0.2.10)",
        unique_id="192.0.2.10:502:1",
        data=data,
        options=options,
        version=2,
        **overrides,
    )


async def test_migrate_v1_adds_default_unit_id():
    """Version-1 entries gain the default unit id."""
    hass = SimpleNamespace(config_entries=SimpleNamespace())
    updated = {}

    def fake_update(entry, **kwargs):
        updated.update(kwargs)

    hass.config_entries.async_update_entry = fake_update
    entry = SimpleNamespace(
        version=1,
        unique_id="h:502",
        data={CONF_HOST: "h", CONF_PORT: 502},
    )

    assert await async_migrate_entry(hass, entry) is True
    assert updated["data"][CONF_UNIT_ID] == 1
    assert updated["data"][CONF_HOST] == "h"
    assert updated["version"] == 2
    assert updated["unique_id"] == "h:502:1"


async def test_migrate_v1_preserves_unknown_keys():
    """Migration keeps unknown data keys and respects an existing unit id."""
    hass = SimpleNamespace(config_entries=SimpleNamespace())
    updated = {}

    def fake_update(entry, **kwargs):
        updated.update(kwargs)

    hass.config_entries.async_update_entry = fake_update
    entry = SimpleNamespace(
        version=1,
        unique_id="h:502",
        data={
            CONF_HOST: "h",
            CONF_PORT: 502,
            CONF_UNIT_ID: 5,
            "some_future_key": "keep-me",
        },
    )

    assert await async_migrate_entry(hass, entry) is True
    assert updated["data"][CONF_UNIT_ID] == 5
    assert updated["data"]["some_future_key"] == "keep-me"
    assert updated["unique_id"] == "h:502:5"


async def test_migrate_v1_leaves_nonstandard_unique_id():
    """A custom unique_id is not rewritten by the migration."""
    hass = SimpleNamespace(config_entries=SimpleNamespace())
    updated = {}

    def fake_update(entry, **kwargs):
        updated.update(kwargs)

    hass.config_entries.async_update_entry = fake_update
    entry = SimpleNamespace(
        version=1, unique_id="custom-id", data={CONF_HOST: "h", CONF_PORT: 502}
    )

    assert await async_migrate_entry(hass, entry) is True
    assert "unique_id" not in updated
    assert updated["version"] == 2


async def test_migrate_v2_is_noop():
    """Already-migrated entries are left untouched."""
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(async_update_entry=MagicMock())
    )
    entry = SimpleNamespace(
        version=2, data={CONF_HOST: "h", CONF_PORT: 502, CONF_UNIT_ID: 3}
    )

    assert await async_migrate_entry(hass, entry) is True
    hass.config_entries.async_update_entry.assert_not_called()


def test_has_other_entry_for_endpoint():
    """Endpoint sharing is detected across entries, excluding self."""
    me = SimpleNamespace(
        entry_id="me",
        runtime_data=SimpleNamespace(
            manager=SimpleNamespace(host="192.0.2.10", port=502)
        ),
    )
    other = SimpleNamespace(
        entry_id="other",
        runtime_data=SimpleNamespace(
            manager=SimpleNamespace(host="192.0.2.99", port=502)
        ),
    )
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(async_entries=lambda domain: [me, other])
    )
    assert _has_other_entry_for_endpoint(hass, "me", "192.0.2.99", 502) is True
    assert _has_other_entry_for_endpoint(hass, "me", "192.0.2.10", 502) is False
    assert _has_other_entry_for_endpoint(hass, "other", "192.0.2.99", 502) is False

    hass.config_entries.async_entries = lambda domain: [
        SimpleNamespace(entry_id="bare")
    ]
    assert _has_other_entry_for_endpoint(hass, "me", "192.0.2.10", 502) is False


async def test_demo_setup_and_unload_roundtrip(hass, enable_custom_integrations):
    """Full demo setup forwards platforms; unload tears everything down."""
    entry = _demo_entry()
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id) is True
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not None

    assert await hass.config_entries.async_unload(entry.entry_id) is True
    await hass.async_block_till_done()


async def test_setup_probe_exception_becomes_not_ready(
    hass, enable_custom_integrations
):
    """A crashing probe surfaces as ConfigEntryNotReady with a repair issue."""
    entry = _demo_entry(options={"demo_mode": False})
    entry.add_to_hass(hass)

    with (
        mock.patch.object(
            config_flow_module,
            "_test_connection",
            new=mock.AsyncMock(side_effect=RuntimeError("probe exploded")),
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await async_setup_entry(hass, entry)

    registry = async_get_issue_registry(hass)
    assert (DOMAIN, f"connection_lost_{entry.entry_id}") in registry.issues


async def test_setup_rollback_on_forward_failure(hass, enable_custom_integrations):
    """A late setup failure rolls back runtime data and raises."""
    entry = _demo_entry()
    entry.add_to_hass(hass)

    with (
        mock.patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            new=AsyncMock(side_effect=RuntimeError("platform boom")),
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await async_setup_entry(hass, entry)

    assert DOMAIN not in hass.data


async def test_unload_without_runtime_data_is_noop(hass, enable_custom_integrations):
    """Unload without prior setup is a graceful no-op."""
    entry = _demo_entry()
    entry.add_to_hass(hass)
    assert await async_unload_entry(hass, entry) is False


async def test_unload_swallows_manager_shutdown_error(hass, enable_custom_integrations):
    """A failing manager shutdown does not fail the unload."""
    entry = _demo_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is True
    await hass.async_block_till_done()

    with mock.patch.object(
        entry.runtime_data.manager,
        "async_shutdown",
        new=AsyncMock(side_effect=RuntimeError("shutdown boom")),
    ):
        assert await hass.config_entries.async_unload(entry.entry_id) is True
    await hass.async_block_till_done()


async def test_coordinator_failure_creates_repair_issue(
    hass, enable_custom_integrations, caplog
):
    """Transient blips stay silent; persistent outages raise a repair issue."""
    from custom_components.ha_daikin_altherma4_modbus.integration.coordinator import (
        REPAIR_ISSUE_CONSECUTIVE_FAILURES,
    )

    entry = _demo_entry()
    entry.add_to_hass(hass)
    # A second entry without runtime data exercises the lookup skip branch.
    MockConfigEntry(domain=DOMAIN, unique_id="other:1", data={}).add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is True
    await hass.async_block_till_done()

    coordinator = entry.runtime_data.normal_coordinator
    coordinator.data_manager = SimpleNamespace(
        poll_normal=AsyncMock(side_effect=ModbusConnectionException("dead gateway")),
    )
    registry = async_get_issue_registry(hass)
    issue_id = (DOMAIN, f"connection_lost_{entry.entry_id}")

    # Transient: isolated failures raise UpdateFailed but no repair issue.
    for _ in range(REPAIR_ISSUE_CONSECUTIVE_FAILURES - 1):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False
        assert issue_id not in registry.issues

    # Persistent: reaching the threshold raises the repair issue.
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert issue_id in registry.issues

    # Recovery clears the issue and resets the flags.
    coordinator.data_manager = SimpleNamespace(
        poll_normal=AsyncMock(return_value={"input_40": {}}),
    )
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert coordinator._consecutive_failures == 0
    assert issue_id not in registry.issues


async def test_slow_coordinator_failure_paths(hass, enable_custom_integrations):
    """Slow coordinator maps transport and address errors to UpdateFailed."""
    entry = _demo_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is True
    await hass.async_block_till_done()

    coordinator = entry.runtime_data.slow_coordinator
    coordinator.data_manager = SimpleNamespace(
        poll_slow=AsyncMock(side_effect=ModbusConnectionException("dead gateway")),
    )
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False

    coordinator.data_manager = SimpleNamespace(
        poll_slow=AsyncMock(side_effect=ModbusInvalidAddressException("no block")),
    )
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False


async def test_options_listener_applies_read_only_live():
    """Enabling read-only applies immediately and stops a running heat-up."""
    import custom_components.ha_daikin_altherma4_modbus as integration

    manager = SimpleNamespace(read_only=False, set_read_only=AsyncMock())
    entry = SimpleNamespace(
        entry_id="entry-id",
        options={"read_only": True},
        runtime_data=SimpleNamespace(manager=manager),
    )

    with mock.patch.object(
        integration, "async_cancel_single_heatup", new=AsyncMock()
    ) as cancel:
        await integration._async_options_updated(SimpleNamespace(), entry)

    manager.set_read_only.assert_awaited_once_with(True)
    cancel.assert_awaited_once_with("entry-id")


async def test_options_listener_disabling_read_only_keeps_heatup():
    """Disabling read-only applies immediately and retries pending recovery."""
    import custom_components.ha_daikin_altherma4_modbus as integration

    manager = SimpleNamespace(read_only=True, set_read_only=AsyncMock())
    entry = SimpleNamespace(
        entry_id="entry-id",
        options={"read_only": False},
        runtime_data=SimpleNamespace(manager=manager),
    )

    with (
        mock.patch.object(
            integration, "async_cancel_single_heatup", new=AsyncMock()
        ) as cancel,
        mock.patch.object(
            integration, "async_recover_dhw_single_heatup", new=AsyncMock()
        ) as recover,
    ):
        await integration._async_options_updated(SimpleNamespace(), entry)

    manager.set_read_only.assert_awaited_once_with(False)
    cancel.assert_not_awaited()
    recover.assert_awaited_once_with(mock.ANY, entry)


async def test_options_listener_other_change_does_not_run_recovery():
    """A regular options change does not trigger DHW recovery."""
    import custom_components.ha_daikin_altherma4_modbus as integration

    manager = SimpleNamespace(read_only=False, set_read_only=AsyncMock())
    entry = SimpleNamespace(
        entry_id="entry-id",
        options={"read_only": False},
        runtime_data=SimpleNamespace(manager=manager),
    )

    with (
        mock.patch.object(
            integration, "async_cancel_single_heatup", new=AsyncMock()
        ) as cancel,
        mock.patch.object(
            integration, "async_recover_dhw_single_heatup", new=AsyncMock()
        ) as recover,
    ):
        await integration._async_options_updated(SimpleNamespace(), entry)

    manager.set_read_only.assert_awaited_once_with(False)
    cancel.assert_not_awaited()
    recover.assert_not_awaited()


async def test_options_listener_reloads_on_imposed_limit_change():
    """A changed imposed-power-limit max reloads so the entity picks it up."""
    import custom_components.ha_daikin_altherma4_modbus as integration

    manager = SimpleNamespace(
        read_only=False,
        set_read_only=AsyncMock(),
        imposed_power_limit_max=20.0,
    )
    entry = SimpleNamespace(
        entry_id="entry-id",
        options={"read_only": False, "imposed_power_limit_max": 30},
        data={},
        runtime_data=SimpleNamespace(manager=manager),
    )
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(async_reload=AsyncMock(return_value=True))
    )

    await integration._async_options_updated(hass, entry)

    hass.config_entries.async_reload.assert_awaited_once_with("entry-id")
    assert manager.imposed_power_limit_max == 30.0


async def test_options_listener_no_reload_when_imposed_limit_unchanged():
    """Same imposed-power-limit max as applied -> no reload."""
    import custom_components.ha_daikin_altherma4_modbus as integration

    manager = SimpleNamespace(
        read_only=False,
        set_read_only=AsyncMock(),
        imposed_power_limit_max=30.0,
    )
    entry = SimpleNamespace(
        entry_id="entry-id",
        options={"read_only": False, "imposed_power_limit_max": 30},
        data={},
        runtime_data=SimpleNamespace(manager=manager),
    )
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(async_reload=AsyncMock(return_value=True))
    )

    await integration._async_options_updated(hass, entry)

    hass.config_entries.async_reload.assert_not_awaited()


@pytest.mark.parametrize("reload_outcome", ["false", "raises"])
async def test_options_listener_keeps_old_max_when_reload_fails(reload_outcome):
    """A failed reload keeps the applied max so the manager stays
    consistent with the running entity and the next update retries."""
    import custom_components.ha_daikin_altherma4_modbus as integration

    manager = SimpleNamespace(
        read_only=False,
        set_read_only=AsyncMock(),
        imposed_power_limit_max=20.0,
    )
    entry = SimpleNamespace(
        entry_id="entry-id",
        options={"read_only": False, "imposed_power_limit_max": 30},
        data={},
        runtime_data=SimpleNamespace(manager=manager),
    )
    reload_mock = (
        AsyncMock(return_value=False)
        if reload_outcome == "false"
        else AsyncMock(side_effect=RuntimeError("reload boom"))
    )
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_reload=reload_mock))

    await integration._async_options_updated(hass, entry)

    reload_mock.assert_awaited_once_with("entry-id")
    assert manager.imposed_power_limit_max == 20.0
