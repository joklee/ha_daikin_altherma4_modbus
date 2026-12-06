"""Common patterns and utilities for Daikin Altherma 4 Modbus integration."""

from __future__ import annotations

import copy
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.typing import ConfigType

from ..core.data_types import EntityStatePayload, StateMapping
from ..core.exceptions import ReadOnlyModeError
from .const import (
    DOMAIN,
    SCALED_SPECIAL_REGISTER_VALUES,
    SPECIAL_REGISTER_VALUES,
)

_LOGGER = logging.getLogger(__name__)


def get_coordinator_from_entry(hass: HomeAssistant, entry: ConfigType) -> Any:
    """Get coordinator from config entry runtime data."""
    runtime_data = entry.runtime_data
    coordinator = runtime_data.coordinator

    if coordinator is None:
        _LOGGER.error("Coordinator not found in runtime data")
        return None

    return coordinator


def validate_register_value(value: Any) -> bool:
    """Validate that a register value is available.

    Primary check is the raw 16-bit value; scaled equivalents
    (327.65/327.66/327.67 for 0.01-scaled types) are treated as
    unavailable as a defensive guard. Returns False for None or any
    special Daikin HomeHub return value:
      - 32767: Register not supported
      - 32766: Register not available in current configuration
      - 32765: Waiting for value (not yet loaded)
    """
    return not is_unavailable_value(value)


def is_unavailable_value(value: Any) -> bool:
    """Check if a register value indicates unavailability.

    Handles raw ints, already-scaled floats (327.65/327.66/327.67),
    numeric strings and None without int() truncation. Returns True for
    None or any special Daikin HomeHub return value:
      - 32767: Register not supported
      - 32766: Register not available in current configuration
      - 32765: Waiting for value (not yet loaded)
    """
    if value is None:
        return True

    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("", "unknown", "unavailable", "none"):
            return True
        try:
            value = float(text) if "." in text else int(text)
        except (ValueError, TypeError):
            return True

    if isinstance(value, bool):
        return False

    if isinstance(value, int):
        return value in SPECIAL_REGISTER_VALUES

    if isinstance(value, float):
        if value in SPECIAL_REGISTER_VALUES:
            return True
        # Defensive guard for already-scaled specials (0.01 types).
        # round() avoids binary float artefacts (e.g. 327.659999).
        # Note: integer-valued floats (e.g. 32766.0) are already caught
        # above via numeric equality, no separate is_integer check needed.
        return round(value, 2) in SCALED_SPECIAL_REGISTER_VALUES

    try:
        return int(value) in SPECIAL_REGISTER_VALUES
    except (ValueError, TypeError):
        return True


class BaseEntityMixin:
    """Common functionality for all Daikin entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry):
        """Initialize base entity."""
        super().__init__(coordinator)
        self.coordinator = coordinator
        self._entry = entry


REGISTER_VERSION_UNKNOWN_LABEL = "Register unbekannt"


def resolve_register_version(coordinator: Any) -> str | None:
    """Return the detected Modbus register-map version or None if unknown.

    The version ("v2/v3" for MMI v2/v3, "v4" for MMI v4.x) is detected once
    per connection by probing version-discriminating registers and cached on
    the repository behind ``data_manager``.
    """
    data_manager = getattr(coordinator, "data_manager", None)
    return getattr(data_manager, "register_version", None)


def device_info_with_register_version(
    base_device_info: DeviceInfo | None, register_version: str | None
) -> DeviceInfo:
    """Copy base device info with the register-map version as sw_version.

    Shows "Register v2/v3" / "Register v4" once detected and
    "Register unbekannt" while the map is still unknown.

    ``DeviceInfo`` is a dataclass as of Home Assistant 2026.11 but a
    ``TypedDict`` in older releases, so both attribute and item access are
    supported here.
    """
    info = copy.copy(base_device_info) if base_device_info is not None else DeviceInfo()
    sw_version = (
        f"Register {register_version}"
        if register_version
        else REGISTER_VERSION_UNKNOWN_LABEL
    )
    if isinstance(info, dict):
        info["sw_version"] = sw_version
    else:
        info.sw_version = sw_version
    return info


class RegisterVersionDeviceInfoMixin:
    """Merge the detected register-map version into the device info.

    Reads the static ``_attr_device_info`` assigned by the entity and
    returns a copy carrying the detected Modbus register map as
    ``sw_version`` (visible under Geräte-Informationen), or
    "Register unbekannt" while the map is still unknown.
    """

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info enriched with the register-map version."""
        return device_info_with_register_version(
            getattr(self, "_attr_device_info", None),
            resolve_register_version(getattr(self, "coordinator", None)),
        )


def update_value_if_changed(
    unique_id: str,
    raw_value: Any,
    previous_data: StateMapping,
    register_type: str = "register",
    **kwargs,
) -> EntityStatePayload:
    """Update value if changed and return data dictionary.

    Args:
        unique_id: Unique identifier for the register
        raw_value: New value read from register
        previous_data: Previous cycle data
        register_type: Type description for logging
        **kwargs: Additional fields for the data dictionary (input_type, address, etc.)

    Returns:
        EntityStatePayload: Complete data payload for the register (new or unchanged)
    """
    # Get previous value
    prev_data = previous_data.get(unique_id)
    previous_value = prev_data.value if prev_data else None

    # Always update if no previous value exists
    if previous_value is None:
        _LOGGER.debug(f"{register_type} {unique_id} first read: {raw_value}")
        return EntityStatePayload(value=raw_value, **kwargs)

    # Check if value changed
    if raw_value != previous_value:
        _LOGGER.debug(
            f"{register_type} {unique_id} changed: {previous_value} -> {raw_value}"
        )
        return EntityStatePayload(value=raw_value, **kwargs)

    return prev_data


def get_register_value(data: Any) -> Any:
    """Get value from register data, supporting both dataclass and dictionary formats.

    Args:
        data: Register data (dataclass instance or dictionary)

    Returns:
        The value field or None if not found
    """
    if data is None:
        return None

    if hasattr(data, "value"):
        return data.value
    elif isinstance(data, dict):
        return data.get("value")
    else:
        return None


def get_register_scale(data: Any) -> int | float:
    """Get scale from register data, supporting both dataclass and dictionary formats.

    Args:
        data: Register data (dataclass instance or dictionary)

    Returns:
        The scale field or 1 if not found
    """
    if data is None:
        return 1

    if hasattr(data, "scale"):
        return data.scale
    elif isinstance(data, dict):
        return data.get("scale", 1)
    else:
        return 1


def is_entity_available(coordinator_data: dict, register_name: str) -> bool:
    """Check if an entity is available based on coordinator data.

    Args:
        coordinator_data: The coordinator's data dictionary
        register_name: The register name to check

    Returns:
        bool: True if entity is available, False otherwise
    """
    data = coordinator_data.get(register_name)
    val = get_register_value(data)
    return validate_register_value(val)


async def safe_write_register(
    write_func,
    register_name: str,
    value: Any,
    operation_name: str = "write",
    register_type: str = "register",
    coordinator: Any = None,
) -> None:
    """Safely write to a register with standardized error handling.

    Args:
        write_func: Async function to perform the write operation
        register_name: Name of the register being written
        value: Value to write
        operation_name: Description of the operation for logging (e.g., "turn on", "set temperature")
        register_type: Type of register for error messages
        coordinator: Optional coordinator to refresh on error to sync entity state

    Raises:
        HomeAssistantError: If the write operation fails
    """
    from homeassistant.exceptions import HomeAssistantError

    # Enhanced debug logging for troubleshooting holding_58 write issues
    _LOGGER.debug(
        f"Attempting {operation_name} {register_type} {register_name} with value {value}"
    )
    if register_name == "holding_58":
        _LOGGER.debug(
            f"DEBUG: holding_58 write details - value: {value} (type: {type(value)})"
        )

    try:
        await write_func(register_name, value)
        _LOGGER.debug(f"Successfully {operation_name} {register_type} {register_name}")
    except ReadOnlyModeError as e:
        # No device state changed, so no coordinator refresh is needed.
        _LOGGER.error(f"Rejected {operation_name} {register_type} {register_name}: {e}")
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="read_only_mode",
        ) from e
    except (ValueError, ConnectionError) as e:
        _LOGGER.error(f"Error {operation_name} {register_type} {register_name}: {e}")
        # Enhanced error logging for holding_58
        if register_name == "holding_58":
            _LOGGER.error(
                f"DEBUG: holding_58 failed - value: {value}, error type: {type(e).__name__}, error: {e}"
            )
        # Refresh coordinator to ensure entity state matches actual device state
        if coordinator is not None:
            try:
                await coordinator.async_request_refresh()
            except Exception as refresh_err:
                _LOGGER.debug(f"Failed to refresh after write error: {refresh_err}")
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="write_failed",
            translation_placeholders={
                "operation_name": operation_name,
                "register_type": register_type,
                "register_name": register_name,
                "error": str(e),
            },
        ) from e
    except Exception as e:
        _LOGGER.error(f"Error {operation_name} {register_type} {register_name}: {e}")
        # Enhanced error logging for holding_58
        if register_name == "holding_58":
            _LOGGER.error(
                f"DEBUG: holding_58 failed - value: {value}, error type: {type(e).__name__}, error: {e}"
            )
        # Refresh coordinator to ensure entity state matches actual device state
        if coordinator is not None:
            try:
                await coordinator.async_request_refresh()
            except Exception as refresh_err:
                _LOGGER.debug(f"Failed to refresh after write error: {refresh_err}")
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="write_failed_no_detail",
            translation_placeholders={
                "operation_name": operation_name,
                "register_type": register_type,
                "register_name": register_name,
            },
        ) from e


def get_coordinator_register_data(
    coordinator: Any, register_name: str
) -> dict[str, Any]:
    """Get register data from coordinator without DOMAIN prefix.

    Args:
        coordinator: The coordinator instance with data attribute
        register_name: The register name (may include DOMAIN prefix)

    Returns:
        Dict containing register data or empty dict if not found
    """
    # Optimize: Cache DOMAIN length to avoid repeated string operations
    domain_prefix_len = len(DOMAIN) + 1  # +1 for underscore
    if (
        len(register_name) > domain_prefix_len
        and register_name.startswith(DOMAIN)
        and register_name[len(DOMAIN)] == "_"
    ):
        address_name = register_name[domain_prefix_len:]
    else:
        address_name = register_name
    return coordinator.data.get(address_name, {})


def to_signed_16bit(value: int) -> int:
    """
    Convert unsigned 16-bit integer to signed integer.

    Args:
        value: Unsigned 16-bit integer (0-65535)

    Returns:
        Signed 16-bit integer (-32768 to 32767)

    Examples:
        >>> to_signed_16bit(65535)  # -1 in 2's complement
        -1
        >>> to_signed_16bit(32767)   # Maximum positive value
        32767
        >>> to_signed_16bit(32768)   # Minimum negative value
        -32768
    """
    if not (0 <= value <= 65535):
        _LOGGER.warning(f"Value {value} is outside 16-bit range (0-65535)")
        return value

    # If the most significant bit is set (value >= 32768), it's a negative number
    if value >= 32768:
        return value - 65536
    return value


def to_unsigned_16bit(value: int) -> int:
    """
    Convert signed integer to unsigned 16-bit integer.

    Args:
        value: Signed integer (-32768 to 32767)

    Returns:
        Unsigned 16-bit integer (0-65535)

    Examples:
        >>> to_unsigned_16bit(-1)     # 65535 in 2's complement
        65535
        >>> to_unsigned_16bit(32767)  # Maximum positive value
        32767
        >>> to_unsigned_16bit(-32768) # Minimum negative value
        32768
    """
    if not (-32768 <= value <= 32767):
        _LOGGER.warning(
            f"Value {value} is outside signed 16-bit range (-32768 to 32767)"
        )
        return value

    # For negative numbers, convert to 2's complement
    if value < 0:
        return value + 65536
    return value


def scaled_value_to_register(value: float, scale: float) -> int:
    """Convert a scaled engineering value to a raw register integer.

    Uses ``round()`` instead of ``int()`` truncation so binary float
    artefacts cannot lose one register unit: ``48.29 / 0.01`` evaluates to
    ``4828.999...`` and ``int()`` would write 4828 instead of 4829. Works
    for negative offsets as well.
    """
    if scale == 0:
        scale = 1.0
    return round(value / scale)


def clamp_16bit(value: int) -> int:
    """
    Clamp value to valid 16-bit unsigned range.

    Args:
        value: Any integer

    Returns:
        Value clamped to 0-65535 range
    """
    return max(0, min(65535, value))


def get_register_config(register_name: str, register_list=None):
    """
    Get register configuration dynamically from register lists.

    Args:
        register_name: Name of the register to find
        register_list: List of registers to search (defaults to HOLDING_REGISTERS)

    Returns:
        Register configuration object or None if not found
    """
    if register_list is None:
        from ..core.register_constants import HOLDING_REGISTERS

        register_list = HOLDING_REGISTERS

    for register in register_list:
        if (
            hasattr(register, "register_name")
            and register.register_name == register_name
        ):
            return register
    return None
