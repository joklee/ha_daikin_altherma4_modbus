"""Custom exceptions for Daikin Altherma 4 Modbus integration."""

import logging

_LOGGER = logging.getLogger(__name__)


class DaikinModbusException(Exception):
    """Base exception for Daikin Modbus operations."""

    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__(message)
        self.original_error = original_error
        if original_error:
            _LOGGER.debug(
                f"Original error: {type(original_error).__name__}: {original_error}"
            )


class ModbusConnectionException(DaikinModbusException):
    """Exception raised when Modbus connection fails."""


class ModbusReadException(DaikinModbusException):
    """Exception raised when Modbus read operation fails."""


class ModbusWriteException(DaikinModbusException):
    """Exception raised when Modbus write operation fails."""


class ReadOnlyModeError(DaikinModbusException):
    """Exception raised when a write is attempted in read-only mode."""


class ModbusTimeoutException(DaikinModbusException):
    """Exception raised when Modbus operation times out."""


class ModbusInvalidAddressException(DaikinModbusException):
    """Exception raised when invalid Modbus address is used."""


class ModbusDeviceException(DaikinModbusException):
    """Exception raised when Modbus device reports an error."""


class NestedModbusIOError(RuntimeError):
    """Public Modbus I/O was entered while a transaction owns the lock.

    This is a programming error: the lock is intentionally not reentrant.
    Composite operations must use one explicit ``ModbusIO.atomic()`` block
    and call the ``*_locked`` internals instead of public entry points.
    """

    def __init__(self, attempted: str, active: str):
        super().__init__(
            f"Nested Modbus I/O: {attempted!r} requested inside "
            f"active transaction {active!r}. Use the *_locked variant "
            "inside an existing atomic() block."
        )
        self.attempted = attempted
        self.active = active
