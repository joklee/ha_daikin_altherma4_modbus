"""Simplified coordinator classes for Daikin Altherma 4 Modbus integration."""

import asyncio
import logging
import time

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from ..core.const import DOMAIN, NORMAL_SCAN_INTERVAL, SLOW_SCAN_INTERVAL
from ..core.data_manager import ModbusDataManager
from ..core.exceptions import (
    ModbusConnectionException,
    ModbusDeviceException,
    ModbusInvalidAddressException,
    ModbusReadException,
    ModbusTimeoutException,
)
from ..core.retry_utils import DEFAULT_JITTER, add_jitter
from .repair import (
    async_create_connection_issue,
    async_delete_connection_issue,
    connection_issue_id,
)

_LOGGER = logging.getLogger(__name__)
_COORDINATOR_IO_EXCEPTIONS = (
    ModbusReadException,
    ModbusTimeoutException,
    ModbusDeviceException,
    ModbusConnectionException,
    ModbusInvalidAddressException,
    asyncio.TimeoutError,
    OSError,
    ConnectionError,
)

# Outage classification: a single failed poll is transient (error counters
# and one log line, no repair issue). Only this many *consecutive* failures
# mark the outage as persistent and raise a repair issue. A wrong
# host/port/unit id fails every poll, so misconfiguration still surfaces
# quickly without flagging normal TCP blips.
REPAIR_ISSUE_CONSECUTIVE_FAILURES = 3


class DaikinAlthermaNormalCoordinator(DataUpdateCoordinator):
    """Normal interval coordinator for input and discrete registers."""

    def __init__(
        self,
        hass,
        data_manager: ModbusDataManager,
        scan_interval: int = NORMAL_SCAN_INTERVAL,
    ):
        # Add jitter to scan interval
        update_interval = add_jitter(scan_interval, DEFAULT_JITTER)

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_normal",
            update_interval=update_interval,
        )
        _LOGGER.info(
            f"NormalCoordinator initialized with interval: {scan_interval}s (with jitter: {update_interval.total_seconds():.1f}s)"
        )
        # The manager owns all physical I/O; the coordinator only polls.
        self.data_manager = data_manager

        # Monotonic timestamp of the last successful poll. Consumers that
        # make decisions from cached values (e.g. the DHW heat-up run) must
        # check this instead of trusting arbitrarily old coordinator data.
        self.last_successful_poll: float | None = None

        self.data = {}
        self._connection_issue_created = False
        # Tracks whether the outage was already logged so a dead device
        # logs once when going down and once when recovering (Silver:
        # log-when-unavailable) instead of on every poll.
        self._unavailable_logged = False
        # Consecutive failed polls; reset by any successful poll. Only a
        # persistent outage (see REPAIR_ISSUE_CONSECUTIVE_FAILURES) raises
        # a repair issue - single TCP blips stay transient.
        self._consecutive_failures = 0

    def _find_config_entry(self):
        """Find the config entry for this coordinator."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if (
                hasattr(entry, "runtime_data")
                and entry.runtime_data
                and entry.runtime_data.normal_coordinator is self
            ):
                return entry
        return None

    async def _async_update_data(self):
        """Coordinate input and discrete input data fetching."""
        _LOGGER.debug("NormalCoordinator _async_update_data called")
        try:
            # The data manager runs the whole input + discrete poll as one
            # atomic transaction under the shared I/O lock.
            self.data = await self.data_manager.poll_normal()
            self.last_successful_poll = time.monotonic()

            # Success resets the outage classification: a later failure
            # starts over as transient.
            self._consecutive_failures = 0
            # Connection recovered - log once and delete repair issue if created
            if self._unavailable_logged:
                _LOGGER.info("NormalCoordinator connection re-established")
                self._unavailable_logged = False
            if self._connection_issue_created:
                entry = self._find_config_entry()
                if entry:
                    async_delete_connection_issue(self.hass, entry)
                self._connection_issue_created = False

            return self.data

        except _COORDINATOR_IO_EXCEPTIONS as err:
            self._consecutive_failures += 1
            # Log only the transition to unavailable, not every failed poll.
            if not self._unavailable_logged:
                _LOGGER.error(f"Error updating normal data: {err}")
                self._unavailable_logged = True
            # A single failed poll is transient (counters already record it
            # at the facade). Only a persistent outage raises a repair issue.
            if (
                self._consecutive_failures >= REPAIR_ISSUE_CONSECUTIVE_FAILURES
                and not self._connection_issue_created
            ):
                entry = self._find_config_entry()
                if entry:
                    async_create_connection_issue(
                        self.hass, entry, f"Polling failed: {err}"
                    )
                    self._connection_issue_created = True
            raise UpdateFailed(f"Error communicating with Modbus: {err}") from err


class DaikinAlthermaSlowCoordinator(DataUpdateCoordinator):
    """Slow interval coordinator for coil and holding registers."""

    def __init__(
        self,
        hass,
        data_manager: ModbusDataManager,
        scan_interval: int = SLOW_SCAN_INTERVAL,
    ):
        # Add jitter to scan interval
        update_interval = add_jitter(scan_interval, DEFAULT_JITTER)

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_slow",
            update_interval=update_interval,
        )
        _LOGGER.info(
            f"SlowCoordinator initialized with interval: {scan_interval}s (with jitter: {update_interval.total_seconds():.1f}s)"
        )
        # The manager owns all physical I/O; the coordinator only polls.
        # Writes are routed here via UnifiedWriteProxy, so the data manager
        # keeps a reference to update coordinator.data after confirmed writes.
        self.data_manager = data_manager
        self.data_manager.coordinator = self

        # Monotonic timestamp of the last successful poll. Consumers that
        # make decisions from cached values (e.g. the DHW heat-up run) must
        # check this instead of trusting arbitrarily old coordinator data.
        self.last_successful_poll: float | None = None

        self.data = {}
        self._connection_issue_created = False
        # See normal coordinator: log the outage once, not on every poll.
        self._unavailable_logged = False
        self._consecutive_failures = 0

    def _find_config_entry(self):
        """Find the config entry for this coordinator."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if (
                hasattr(entry, "runtime_data")
                and entry.runtime_data
                and entry.runtime_data.slow_coordinator is self
            ):
                return entry
        return None

    async def _async_update_data(self):
        """Coordinate coil and holding register data fetching."""
        _LOGGER.debug("SlowCoordinator _async_update_data called")
        try:
            _LOGGER.debug("Updating slow data")
            # The data manager runs the whole coil + holding poll as one
            # atomic transaction under the shared I/O lock.
            self.data = await self.data_manager.poll_slow()
            self.last_successful_poll = time.monotonic()

            # Success resets the outage classification (see normal coordinator).
            self._consecutive_failures = 0
            # Connection recovered - log once and delete repair issue if created
            if self._unavailable_logged:
                _LOGGER.info("SlowCoordinator connection re-established")
                self._unavailable_logged = False
            if self._connection_issue_created:
                entry = self._find_config_entry()
                if entry:
                    async_delete_connection_issue(self.hass, entry)
                self._connection_issue_created = False

            return self.data

        except _COORDINATOR_IO_EXCEPTIONS as err:
            self._consecutive_failures += 1
            # Log only the transition to unavailable, not every failed poll.
            if not self._unavailable_logged:
                _LOGGER.error(f"Error updating slow data: {err}")
                self._unavailable_logged = True
            # Only a persistent outage raises a repair issue (only if not
            # already created by normal coordinator)
            if (
                self._consecutive_failures >= REPAIR_ISSUE_CONSECUTIVE_FAILURES
                and not self._connection_issue_created
            ):
                entry = self._find_config_entry()
                if entry:
                    # Only create if no issue exists yet (normal coordinator may have created one)
                    from homeassistant.helpers.issue_registry import (
                        async_get as async_get_issue_registry,
                    )

                    issue_registry = async_get_issue_registry(self.hass)
                    if connection_issue_id(entry) not in issue_registry.issues:
                        async_create_connection_issue(
                            self.hass, entry, f"Polling failed: {err}"
                        )
                    self._connection_issue_created = True
            raise UpdateFailed(f"Error communicating with Modbus: {err}") from err
