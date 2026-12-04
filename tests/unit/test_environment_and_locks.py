"""Regression tests for test-environment and per-entry lock lifecycle."""

import gc
from unittest.mock import patch

import pytest

from custom_components.ha_daikin_altherma4_modbus.integration import services
from tests import conftest


def test_old_home_assistant_is_rejected() -> None:
    """The suite must fail fast with setup instructions on HA < 2026.11."""
    with (
        patch.object(conftest, "version", return_value="2026.10.4"),
        pytest.raises(pytest.UsageError, match="2026.11.0"),
    ):
        conftest.pytest_configure(None)


def test_idle_single_heatup_lock_is_not_retained() -> None:
    """Per-entry locks must not accumulate after the caller releases them."""
    lock = services._single_heatup_lock("test-entry")
    assert services._SINGLE_HEATUP_LOCKS["test-entry"] is lock

    del lock
    gc.collect()

    assert "test-entry" not in services._SINGLE_HEATUP_LOCKS
