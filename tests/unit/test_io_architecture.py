"""Static architecture guards for the single integration-wide Modbus I/O.

These tests do not exercise hardware; they protect the ownership boundary
that makes physical I/O serialization possible:

* one :class:`ModbusIO` per config entry, injected into both data managers;
* only the data manager (and the modbus package) may touch the transport;
* coordinators, services, diagnostics, entities and the manager only compose
  public data-manager operations;
* the config-flow probe is an explicit, documented exclusion.

The checks are AST-based so they protect the actual access paths rather than
relying on naming conventions or string matches. They are the executable
counterpart of the binding rule in ``.clinerules/10-architecture.md`` and
``.clinerules/20-modbus.md``.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import re
from pathlib import Path

from custom_components.ha_daikin_altherma4_modbus.core.data_manager import (
    ModbusDataManager,
)
from custom_components.ha_daikin_altherma4_modbus.modbus.io import ModbusIO

ROOT = (
    Path(__file__).resolve().parents[2]
    / "custom_components"
    / "ha_daikin_altherma4_modbus"
)

DATA_MANAGER = "core/data_manager.py"
COORDINATOR_MANAGER = "integration/coordinator_manager.py"
MODBUS_LAYER = "modbus/"

# Transport internals that must not be reached from above the data manager.
TRANSPORT_MODULES = {
    "transport_session",
    "register_repository",
    "modbus_connection_client",
    "mock_client",
    "client_interface",
}
TRANSPORT_SYMBOLS = {
    "ModbusTransportSession",
    "ModbusRegisterRepository",
    "ModbusConnectionClient",
    "MockModbusTcpClient",
    "ModbusClientInterface",
}
TRANSPORT_ATTRIBUTES = {"_session", "_repository", "client"}
RAW_CLIENT_METHODS = {
    "read_input_registers",
    "read_holding_registers",
    "read_discrete_inputs",
    "read_coils",
}
IO_PRIMITIVE_METHODS = {"atomic", "execute"}
IO_RECEIVER_NAMES = {"io", "_io", "modbus_io"}

PLATFORM_WRAPPERS = {
    "binary_sensor.py",
    "climate.py",
    "number.py",
    "select.py",
    "sensor.py",
    "switch.py",
}


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _parse(relative: str) -> ast.Module:
    return ast.parse(_source(relative), filename=relative)


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _production_files():
    return sorted(ROOT.rglob("*.py"))


def _attribute_offenders(tree: ast.Module, names: set[str]) -> list[str]:
    return [
        f"line {node.lineno}: .{node.attr}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr in names
    ]


def _raw_call_offenders(tree: ast.Module) -> list[str]:
    offenders = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in RAW_CLIENT_METHODS
        ):
            offenders.append(f"line {node.lineno}: .{node.func.attr}()")
    return offenders


def _io_primitive_offenders(tree: ast.Module) -> list[str]:
    """Calls of ``<io>.atomic()`` / ``<io>.execute()`` in a module."""
    offenders = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in IO_PRIMITIVE_METHODS
        ):
            continue
        receiver = node.func.value
        is_io_receiver = (
            isinstance(receiver, ast.Name) and receiver.id in IO_RECEIVER_NAMES
        ) or (
            isinstance(receiver, ast.Attribute) and receiver.attr in IO_RECEIVER_NAMES
        )
        if is_io_receiver:
            offenders.append(f"line {node.lineno}: .{node.func.attr}()")
    return offenders


def _import_offenders(tree: ast.Module) -> list[str]:
    """Imports of transport modules or transport implementation classes."""
    offenders = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.rsplit(".", 1)[-1] in TRANSPORT_MODULES:
                offenders.append(f"line {node.lineno}: from {module}")
            for alias in node.names:
                if alias.name in TRANSPORT_SYMBOLS:
                    offenders.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.rsplit(".", 1)[-1] in TRANSPORT_MODULES:
                    offenders.append(f"line {node.lineno}: import {alias.name}")
    return offenders


def _imports_name(tree: ast.Module, name: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if any(alias.name == name for alias in node.names):
                return True
        elif isinstance(node, ast.Import) and any(
            alias.name.rsplit(".", 1)[-1] == name for alias in node.names
        ):
            return True
    return False


def _calls_named(tree: ast.Module, name: str) -> list[ast.Call]:
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (isinstance(func, ast.Name) and func.id == name) or (
            isinstance(func, ast.Attribute) and func.attr == name
        ):
            calls.append(node)
    return calls


def _attribute_names(tree: ast.Module) -> set[str]:
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}


def _class_init_args(relative: str, class_name: str) -> list[str]:
    tree = _parse(relative)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if (
                    isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and item.name == "__init__"
                ):
                    return [arg.arg for arg in item.args.args if arg.arg != "self"]
    raise AssertionError(f"{class_name} has no __init__ in {relative}")


def _data_manager_io_expressions() -> list[str]:
    """Return the ``io`` expression passed to each ModbusDataManager call."""
    tree = _parse(COORDINATOR_MANAGER)
    expressions = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ModbusDataManager"
        ):
            continue
        io_arg = node.args[2] if len(node.args) >= 3 else None
        for keyword in node.keywords:
            if keyword.arg == "io":
                io_arg = keyword.value
        assert io_arg is not None, "ModbusDataManager must receive an io argument"
        expressions.append(ast.unparse(io_arg))
    return expressions


# ---------------------------------------------------------------------------
# Primitive and wiring invariants
# ---------------------------------------------------------------------------


def test_modbus_io_public_api_is_only_atomic_and_execute():
    public = {
        name
        for name, member in inspect.getmembers(ModbusIO, callable)
        if not name.startswith("_")
    }
    assert public == {"atomic", "execute"}


def test_data_manager_requires_an_injected_shared_io():
    signature = inspect.signature(ModbusDataManager)
    assert "io" in signature.parameters
    assert signature.parameters["io"].default is inspect.Parameter.empty

    io_field = next(f for f in dataclasses.fields(ModbusDataManager) if f.name == "io")
    assert io_field.default is dataclasses.MISSING
    assert io_field.default_factory is dataclasses.MISSING


def test_only_coordinator_manager_constructs_modbus_io():
    constructions = []
    for path in _production_files():
        relative = _relative(path)
        for node in _calls_named(_parse(relative), "ModbusIO"):
            constructions.append(f"{relative}:{node.lineno}")

    assert len(constructions) == 1
    assert constructions[0].startswith(f"{COORDINATOR_MANAGER}:")


def test_modbus_io_imports_are_limited_to_owner_layers():
    allowed = {DATA_MANAGER, COORDINATOR_MANAGER}
    offenders = []
    for path in _production_files():
        relative = _relative(path)
        if relative.startswith(MODBUS_LAYER) or relative in allowed:
            continue
        if _imports_name(_parse(relative), "ModbusIO"):
            offenders.append(relative)
    assert offenders == []


def test_only_data_manager_and_modbus_layer_call_the_io_primitive():
    offenders = []
    for path in _production_files():
        relative = _relative(path)
        if relative.startswith(MODBUS_LAYER) or relative == DATA_MANAGER:
            continue
        offenders.extend(
            f"{relative}:{item}" for item in _io_primitive_offenders(_parse(relative))
        )
    assert offenders == []


def test_transport_internals_are_private_to_data_manager_and_modbus_layer():
    offenders = []
    for path in _production_files():
        relative = _relative(path)
        if relative.startswith(MODBUS_LAYER) or relative == DATA_MANAGER:
            continue
        tree = _parse(relative)
        offenders.extend(
            f"{relative}:{item}"
            for item in _attribute_offenders(tree, TRANSPORT_ATTRIBUTES)
        )
        offenders.extend(f"{relative}:{item}" for item in _raw_call_offenders(tree))
    assert offenders == []


def test_no_transport_imports_outside_data_manager_and_modbus_layer():
    offenders = []
    for path in _production_files():
        relative = _relative(path)
        if relative.startswith(MODBUS_LAYER) or relative == DATA_MANAGER:
            continue
        offenders.extend(
            f"{relative}:{item}" for item in _import_offenders(_parse(relative))
        )
    assert offenders == []


def test_only_data_manager_constructs_the_transport_session():
    constructions = []
    for path in _production_files():
        relative = _relative(path)
        for node in _calls_named(_parse(relative), "ModbusTransportSession"):
            constructions.append(f"{relative}:{node.lineno}")

    assert len(constructions) == 1
    assert constructions[0].startswith(f"{DATA_MANAGER}:")


def test_no_legacy_io_lock_remains_in_production():
    pattern = re.compile(r"\b_?io_lock\b")
    offenders = [
        _relative(path)
        for path in _production_files()
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# ---------------------------------------------------------------------------
# Layer-specific access paths
# ---------------------------------------------------------------------------


def test_coordinators_accept_ready_data_managers():
    for class_name in (
        "DaikinAlthermaNormalCoordinator",
        "DaikinAlthermaSlowCoordinator",
    ):
        args = _class_init_args("integration/coordinator.py", class_name)
        assert "data_manager" in args
        assert "io_lock" not in args
        assert "host" not in args
        assert "port" not in args


def test_manager_constructs_exactly_one_modbus_io():
    source = _source(COORDINATOR_MANAGER)
    assert source.count("ModbusIO()") == 1
    assert "ModbusDataManager(" in source


def test_manager_injects_the_same_io_into_both_data_managers():
    """Both data managers must receive the exact same ``self.io``.

    Passing two different instances would compile and run but silently
    reintroduce unsynchronized physical I/O between the fast and slow
    poll groups.
    """
    expressions = _data_manager_io_expressions()
    assert len(expressions) == 2
    assert expressions == ["self.io", "self.io"]


def test_coordinator_manager_only_owns_and_injects_the_io():
    """The manager creates the lock but never acquires it itself."""
    tree = _parse(COORDINATOR_MANAGER)
    assert _attribute_offenders(tree, TRANSPORT_ATTRIBUTES) == []
    assert _raw_call_offenders(tree) == []
    assert _io_primitive_offenders(tree) == []
    assert _import_offenders(tree) == []
    assert len(_calls_named(tree, "ModbusIO")) == 1


def test_coordinator_source_has_no_physical_io():
    tree = _parse("integration/coordinator.py")
    assert _attribute_offenders(tree, TRANSPORT_ATTRIBUTES | IO_RECEIVER_NAMES) == []
    assert _raw_call_offenders(tree) == []
    assert _io_primitive_offenders(tree) == []
    assert _import_offenders(tree) == []
    assert not _imports_name(tree, "ModbusIO")
    assert {"poll_normal", "poll_slow"} <= _attribute_names(tree)


def test_diagnostics_uses_manager_snapshot_only():
    tree = _parse("integration/diagnostics.py")
    assert _attribute_offenders(tree, TRANSPORT_ATTRIBUTES | IO_RECEIVER_NAMES) == []
    assert _raw_call_offenders(tree) == []
    assert _io_primitive_offenders(tree) == []
    assert _import_offenders(tree) == []
    assert not _imports_name(tree, "ModbusIO")

    attributes = _attribute_names(tree)
    assert "data_manager" not in attributes
    assert "read_raw_snapshot" not in attributes
    # The snapshot seam is resolved via getattr(manager, "diagnostics_snapshot").
    assert "diagnostics_snapshot" in _source("integration/diagnostics.py")


def test_services_do_not_touch_transport_or_io_primitive():
    tree = _parse("integration/services.py")
    assert _attribute_offenders(tree, TRANSPORT_ATTRIBUTES | IO_RECEIVER_NAMES) == []
    assert _raw_call_offenders(tree) == []
    assert _io_primitive_offenders(tree) == []
    assert _import_offenders(tree) == []
    assert not _imports_name(tree, "ModbusIO")

    # Logical operation locks are not physical Modbus I/O and stay allowed.
    assert "_single_heatup_lock" in _source("integration/services.py")


def test_entities_do_not_touch_transport_or_io_primitive():
    relatives = [
        _relative(path)
        for path in _production_files()
        if _relative(path).startswith("entities/")
        or _relative(path) in PLATFORM_WRAPPERS
    ]
    assert relatives, "expected entity/platform modules"

    offenders = []
    for relative in relatives:
        tree = _parse(relative)
        offenders.extend(
            f"{relative}:{item}"
            for item in _attribute_offenders(
                tree, TRANSPORT_ATTRIBUTES | IO_RECEIVER_NAMES
            )
        )
        offenders.extend(f"{relative}:{item}" for item in _raw_call_offenders(tree))
        offenders.extend(f"{relative}:{item}" for item in _io_primitive_offenders(tree))
        offenders.extend(f"{relative}:{item}" for item in _import_offenders(tree))
        if _imports_name(tree, "ModbusIO"):
            offenders.append(f"{relative}: imports ModbusIO")

    assert offenders == []


def test_config_flow_probe_is_an_explicit_exclusion():
    config_flow = _source("integration/config_flow.py")
    assert "async_test_connection_with_temporary_unit" in config_flow
    assert "ModbusIO(" not in config_flow
    assert "modbus.io" not in config_flow

    connection_manager = _source("modbus/connection_manager.py")
    assert "outside" in connection_manager
    assert "ModbusIO" in connection_manager
