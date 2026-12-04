"""Static architecture guards for the single integration-wide Modbus I/O.

These tests do not exercise hardware; they protect the ownership boundary
that makes physical I/O serialization possible:

* one :class:`ModbusIO` per config entry, injected into both data managers;
* only the data manager (and the modbus package) may touch the transport;
* coordinators, services, diagnostics and the manager only compose public
  data-manager operations;
* the config-flow probe is an explicit, documented exclusion.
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


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _python_files():
    return sorted(ROOT.rglob("*.py"))


def _class_init_args(relative: str, class_name: str) -> list[str]:
    tree = ast.parse(_source(relative))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if (
                    isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and item.name == "__init__"
                ):
                    return [arg.arg for arg in item.args.args if arg.arg != "self"]
    raise AssertionError(f"{class_name} has no __init__ in {relative}")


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


def test_no_legacy_io_lock_remains_in_production():
    pattern = re.compile(r"\b_?io_lock\b")
    offenders = [
        str(path.relative_to(ROOT))
        for path in _python_files()
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_transport_is_private_to_data_manager_and_modbus_layer():
    pattern = re.compile(r"\._session\b|\._repository\b")
    offenders = []
    for path in _python_files():
        relative = path.relative_to(ROOT).as_posix()
        if relative.startswith("modbus/") or relative == "core/data_manager.py":
            continue
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(relative)
    assert offenders == []


def test_no_direct_client_io_outside_modbus_layer():
    pattern = re.compile(r"\.client\.(read_|write_)")
    offenders = []
    for path in _python_files():
        relative = path.relative_to(ROOT).as_posix()
        if relative.startswith("modbus/"):
            continue
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(relative)
    assert offenders == []


def test_only_manager_constructs_the_transport_session():
    offenders = [
        str(path.relative_to(ROOT))
        for path in _python_files()
        if "ModbusTransportSession(" in path.read_text(encoding="utf-8")
        and path.relative_to(ROOT).as_posix()
        not in {"core/data_manager.py", "modbus/transport_session.py"}
    ]
    assert offenders == []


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


def _data_manager_io_expressions() -> list[str]:
    """Return the ``io`` expression passed to each ModbusDataManager call."""
    tree = ast.parse(_source("integration/coordinator_manager.py"))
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


def test_manager_constructs_exactly_one_modbus_io():
    source = _source("integration/coordinator_manager.py")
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


def test_coordinator_source_has_no_physical_io():
    source = _source("integration/coordinator.py")
    assert "._repository" not in source
    assert "._session" not in source
    assert "io.atomic" not in source
    assert "io.execute" not in source
    assert "io_lock" not in source


def test_diagnostics_uses_manager_snapshot_only():
    source = _source("integration/diagnostics.py")
    assert "data_manager" not in source
    assert "read_raw_snapshot" not in source
    assert "io_lock" not in source
    assert "diagnostics_snapshot" in source


def test_services_do_not_touch_transport_or_io_primitive():
    source = _source("integration/services.py")
    assert "ModbusIO" not in source
    assert "._session" not in source
    assert "._repository" not in source


def test_config_flow_probe_is_an_explicit_exclusion():
    config_flow = _source("integration/config_flow.py")
    assert "async_test_connection_with_temporary_unit" in config_flow
    assert "ModbusIO(" not in config_flow
    assert "modbus.io" not in config_flow

    connection_manager = _source("modbus/connection_manager.py")
    assert "outside" in connection_manager
    assert "ModbusIO" in connection_manager
