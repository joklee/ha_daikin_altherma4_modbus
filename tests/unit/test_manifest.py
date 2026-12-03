import json
from pathlib import Path


def test_manifest_has_version():
    manifest_path = Path("custom_components/ha_daikin_altherma4_modbus/manifest.json")
    data = json.loads(manifest_path.read_text())

    assert "version" in data
    assert isinstance(data["version"], str)
    assert len(data["version"]) > 0


def test_manifest_installs_tmodbus_for_ha_modbus_component():
    """The HA modbus component imports ``modbus_connection.tmodbus``.

    ``[pymodbus]`` alone does not install the ``tmodbus`` extra, so the
    requirement must include it and the component must be a dependency.
    """
    manifest_path = Path("custom_components/ha_daikin_altherma4_modbus/manifest.json")
    data = json.loads(manifest_path.read_text())

    assert "modbus" in data["dependencies"]
    requirements = " ".join(data["requirements"])
    assert "modbus-connection[" in requirements
    assert "tmodbus" in requirements
