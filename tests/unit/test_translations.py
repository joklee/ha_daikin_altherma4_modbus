"""Tests for translation key validation."""

import json
import re
from pathlib import Path

import pytest


def get_translation_keys_from_json(filepath: Path) -> set:
    """Extract all translation keys from a JSON translation file."""
    with open(filepath, encoding="utf-8") as f:
        data = json.load(f)

    keys = set()
    # Extract from entity section
    entity_section = data.get("entity", {})
    for entities in entity_section.values():
        if isinstance(entities, dict):
            for key in entities:
                keys.add(key)

    # Extract from device section (device translation keys)
    device_section = data.get("device", {})
    for key in device_section:
        keys.add(key)

    return keys


def get_state_keys_from_json(filepath: Path) -> dict:
    """Extract all state keys per entity from a JSON translation file.

    Returns a dict of {entity_key: set_of_state_keys}.
    """
    with open(filepath, encoding="utf-8") as f:
        data = json.load(f)

    state_keys = {}
    entity_section = data.get("entity", {})
    for platform, entities in entity_section.items():
        if isinstance(entities, dict):
            for entity_key, entity_value in entities.items():
                if isinstance(entity_value, dict) and "state" in entity_value:
                    full_key = f"{platform}.{entity_key}"
                    state_keys[full_key] = set(entity_value["state"].keys())

    return state_keys


def get_translation_keys_from_python(filepath: Path) -> set:
    """Extract all translation_key values from a Python file."""
    with open(filepath, encoding="utf-8") as f:
        content = f.read()

    # Match both formats:
    # - "translation_key": "value" (dict format in const.py)
    # - translation_key="value" (dataclass format in register_constants.py)
    pattern = r'["\']?translation_key["\']?\s*[:=]\s*["\']([^"\']+)["\']'
    return set(re.findall(pattern, content))


def extract_enum_map_values(filepath: Path) -> dict:
    """Extract enum_map values and their translation_keys from register_constants.py.

    Returns a dict of {translation_key: set_of_enum_values}.
    Handles both single-line and multi-line enum_map definitions.
    Skips complex dict comprehensions like {**{i: f"error_{i}" for i in range(100)}}.
    """
    with open(filepath, encoding="utf-8") as f:
        content = f.read()

    result = {}
    # Find enum_map={...} blocks using balanced brace matching
    i = 0
    while i < len(content):
        marker = "enum_map={"
        idx = content.find(marker, i)
        if idx == -1:
            break

        start = idx + len(marker)
        # Find matching closing brace
        depth = 1
        j = start
        while j < len(content) and depth > 0:
            if content[j] == "{":
                depth += 1
            elif content[j] == "}":
                depth -= 1
            j += 1

        enum_content = content[start : j - 1]

        # Extract all string values from the enum_map
        values = set(re.findall(r'"([^"]+)"', enum_content))

        # Skip dict comprehensions with f-strings (e.g., "error_{i}")
        values = {v for v in values if "{" not in v and "}" not in v}

        if not values:
            i = j
            continue

        # Find the corresponding translation_key after this enum_map
        rest = content[j:]
        tk_match = re.search(r'translation_key="([^"]+)"', rest[:200])
        if tk_match:
            tk = tk_match.group(1)
            if tk in result:
                result[tk] |= values
            else:
                result[tk] = values

        i = j

    return result


class TestTranslations:
    """Test that all translation keys are properly defined."""

    @pytest.fixture
    def component_dir(self):
        """Return the path to the custom component directory."""
        return (
            Path(__file__).parent.parent.parent
            / "custom_components"
            / "ha_daikin_altherma4_modbus"
        )

    @pytest.fixture
    def en_keys(self, component_dir):
        """Load all translation keys from en.json."""
        return get_translation_keys_from_json(
            component_dir / "translations" / "en.json"
        )

    @pytest.fixture
    def de_keys(self, component_dir):
        """Load all translation keys from de.json."""
        return get_translation_keys_from_json(
            component_dir / "translations" / "de.json"
        )

    @pytest.fixture
    def nl_keys(self, component_dir):
        """Load all translation keys from nl.json."""
        return get_translation_keys_from_json(
            component_dir / "translations" / "nl.json"
        )

    @pytest.fixture
    def const_keys(self, component_dir):
        """Extract translation keys from const.py."""
        return get_translation_keys_from_python(component_dir / "core" / "const.py")

    @pytest.fixture
    def register_constants_keys(self, component_dir):
        """Extract translation keys from register_constants.py."""
        return get_translation_keys_from_python(
            component_dir / "core" / "register_constants.py"
        )

    @pytest.fixture
    def all_python_keys(self, const_keys, register_constants_keys):
        """Return all translation keys from Python files."""
        return const_keys | register_constants_keys

    def test_all_python_keys_in_en_json(self, all_python_keys, en_keys):
        """Verify all translation keys from Python are in en.json."""
        missing = all_python_keys - en_keys
        assert not missing, f"Missing in en.json: {sorted(missing)}"

    def test_all_python_keys_in_de_json(self, all_python_keys, de_keys):
        """Verify all translation keys from Python are in de.json."""
        missing = all_python_keys - de_keys
        assert not missing, f"Missing in de.json: {sorted(missing)}"

    def test_all_python_keys_in_nl_json(self, all_python_keys, nl_keys):
        """Verify all translation keys from Python are in nl.json."""
        missing = all_python_keys - nl_keys
        assert not missing, f"Missing in nl.json: {sorted(missing)}"

    def test_no_orphaned_translations_in_en(self, en_keys, all_python_keys):
        """Warn about translations in en.json that don't exist in Python."""
        extra = en_keys - all_python_keys
        # These are expected extras (climate entities, calculated sensors, etc.)
        expected_extras = {
            "daikin_dhw_booster_thermostat",
            "daikin_dhw_manual_thermostat",
            "daikin_room_thermostat_main_climate",
            "daikin_thermostat_climate",
            "external_electric_power",
            "input_53",
            "input_54",
            "input_55",
            "input_56",
            "input_57",
        }
        unexpected = extra - expected_extras
        assert not unexpected, (
            f"Orphaned translations in en.json (not in Python): {sorted(unexpected)}"
        )

    def test_no_orphaned_translations_in_de(self, de_keys, all_python_keys):
        """Warn about translations in de.json that don't exist in Python."""
        extra = de_keys - all_python_keys
        expected_extras = {
            "daikin_dhw_booster_thermostat",
            "daikin_dhw_manual_thermostat",
            "daikin_room_thermostat_main_climate",
            "daikin_thermostat_climate",
            "external_electric_power",
            "input_53",
            "input_54",
            "input_55",
            "input_56",
            "input_57",
        }
        unexpected = extra - expected_extras
        assert not unexpected, (
            f"Orphaned translations in de.json (not in Python): {sorted(unexpected)}"
        )

    def test_no_orphaned_translations_in_nl(self, nl_keys, all_python_keys):
        """Warn about translations in nl.json that don't exist in Python."""
        extra = nl_keys - all_python_keys
        expected_extras = {
            "daikin_dhw_booster_thermostat",
            "daikin_dhw_manual_thermostat",
            "daikin_room_thermostat_main_climate",
            "daikin_thermostat_climate",
            "external_electric_power",
            "input_53",
            "input_54",
            "input_55",
            "input_56",
            "input_57",
        }
        unexpected = extra - expected_extras
        assert not unexpected, (
            f"Orphaned translations in nl.json (not in Python): {sorted(unexpected)}"
        )

    def test_translation_files_have_required_structure(self, component_dir):
        """Verify translation files have the required entity section."""
        for lang in ["en", "de", "nl"]:
            filepath = component_dir / "translations" / f"{lang}.json"
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            assert "entity" in data, f"Missing 'entity' section in {lang}.json"
            assert isinstance(data["entity"], dict), (
                f"'entity' must be a dict in {lang}.json"
            )

    def test_translation_consistency_between_languages(self, en_keys, de_keys, nl_keys):
        """Verify that en.json, de.json and nl.json have the same translation keys."""
        allowed_diff = set()

        en_only = en_keys - de_keys - allowed_diff
        de_only = de_keys - en_keys - allowed_diff
        nl_only = nl_keys - en_keys - allowed_diff

        if en_only or de_only or nl_only:
            msg = []
            if en_only:
                msg.append(f"Only in en.json: {sorted(en_only)}")
            if de_only:
                msg.append(f"Only in de.json: {sorted(de_only)}")
            if nl_only:
                msg.append(f"Only in nl.json: {sorted(nl_only)}")
            pytest.fail("Translation keys mismatch:\n" + "\n".join(msg))

    def test_all_translations_have_name_field(self, component_dir):
        """Verify all translation entries have a 'name' field."""
        for lang in ["en", "de", "nl"]:
            filepath = component_dir / "translations" / f"{lang}.json"
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            entity_section = data.get("entity", {})
            missing_name = []

            for platform, entities in entity_section.items():
                if isinstance(entities, dict):
                    for key, value in entities.items():
                        if isinstance(value, dict) and "name" not in value:
                            missing_name.append(f"{platform}.{key}")

            assert not missing_name, (
                f"Missing 'name' field in {lang}.json: {sorted(missing_name)}"
            )

    def test_state_consistency_between_languages(self, component_dir):
        """Verify that state keys are consistent between en.json, de.json and nl.json."""
        en_states = get_state_keys_from_json(component_dir / "translations" / "en.json")
        de_states = get_state_keys_from_json(component_dir / "translations" / "de.json")
        nl_states = get_state_keys_from_json(component_dir / "translations" / "nl.json")

        common_entities = (
            set(en_states.keys()) & set(de_states.keys()) & set(nl_states.keys())
        )

        mismatches = []
        for entity in sorted(common_entities):
            en_entity_states = en_states[entity]
            de_entity_states = de_states[entity]
            nl_entity_states = nl_states[entity]

            en_only = en_entity_states - de_entity_states - nl_entity_states
            de_only = de_entity_states - en_entity_states - nl_entity_states
            nl_only = nl_entity_states - en_entity_states - de_entity_states

            if en_only or de_only or nl_only:
                msg_parts = [f"{entity}:"]
                if en_only:
                    msg_parts.append(f"  only in en: {sorted(en_only)}")
                if de_only:
                    msg_parts.append(f"  only in de: {sorted(de_only)}")
                if nl_only:
                    msg_parts.append(f"  only in nl: {sorted(nl_only)}")
                mismatches.append("\n".join(msg_parts))

        assert not mismatches, (
            "State key mismatches between en.json, de.json and nl.json:\n"
            + "\n".join(mismatches)
        )

    def test_all_state_keys_match_lowercase_pattern(self, component_dir):
        """Verify all state keys in translations match HA pattern [a-z0-9-_]+."""
        pattern = re.compile(r"^[a-z0-9_\-]+$")
        invalid = []

        for lang in ["en", "de", "nl"]:
            filepath = component_dir / "translations" / f"{lang}.json"
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            entity_section = data.get("entity", {})
            for platform, entities in entity_section.items():
                if isinstance(entities, dict):
                    for entity_key, entity_value in entities.items():
                        if isinstance(entity_value, dict) and "state" in entity_value:
                            for state_key in entity_value["state"]:
                                if not pattern.match(state_key):
                                    invalid.append(
                                        f"{lang}.json/{platform}.{entity_key} → "
                                        f"'{state_key}'"
                                    )

        assert not invalid, "State keys must match [a-z0-9-_]+:\n" + "\n".join(
            sorted(invalid)
        )

    def test_all_enum_map_values_translated_in_en_json(self, component_dir):
        """Verify all enum_map values have state translations in en.json."""
        rc_path = component_dir / "core" / "register_constants.py"
        enum_map = extract_enum_map_values(rc_path)
        en_states = get_state_keys_from_json(component_dir / "translations" / "en.json")

        missing = []
        for entity_key, values in sorted(enum_map.items()):
            en_entry = set()
            for full_key, state_keys in en_states.items():
                if full_key.endswith(f".{entity_key}"):
                    en_entry = state_keys
                    break

            missing_states = values - en_entry
            if missing_states and en_entry:
                missing.append(
                    f"{entity_key}: missing in en.json: {sorted(missing_states)}"
                )

        assert not missing, (
            "enum_map values missing as state keys in en.json:\n" + "\n".join(missing)
        )

    def test_all_enum_map_values_translated_in_de_json(self, component_dir):
        """Verify all enum_map values have state translations in de.json."""
        rc_path = component_dir / "core" / "register_constants.py"
        enum_map = extract_enum_map_values(rc_path)
        de_states = get_state_keys_from_json(component_dir / "translations" / "de.json")

        missing = []
        for entity_key, values in sorted(enum_map.items()):
            de_entry = set()
            for full_key, state_keys in de_states.items():
                if full_key.endswith(f".{entity_key}"):
                    de_entry = state_keys
                    break

            missing_states = values - de_entry
            if missing_states and de_entry:
                missing.append(
                    f"{entity_key}: missing in de.json: {sorted(missing_states)}"
                )

        assert not missing, (
            "enum_map values missing as state keys in de.json:\n" + "\n".join(missing)
        )

    def test_all_enum_map_values_translated_in_nl_json(self, component_dir):
        """Verify all enum_map values have state translations in nl.json."""
        rc_path = component_dir / "core" / "register_constants.py"
        enum_map = extract_enum_map_values(rc_path)
        nl_states = get_state_keys_from_json(component_dir / "translations" / "nl.json")

        missing = []
        for entity_key, values in sorted(enum_map.items()):
            nl_entry = set()
            for full_key, state_keys in nl_states.items():
                if full_key.endswith(f".{entity_key}"):
                    nl_entry = state_keys
                    break

            missing_states = values - nl_entry
            if missing_states and nl_entry:
                missing.append(
                    f"{entity_key}: missing in nl.json: {sorted(missing_states)}"
                )

        assert not missing, (
            "enum_map values missing as state keys in nl.json:\n" + "\n".join(missing)
        )

    def test_config_flow_translation_structure(self, component_dir):
        """Verify config flow translations follow HA schema.

        config.step.<step_id> must have: title, description, data, data_description
        config.reauth and config.reconfigure must use step sub-key structure,
        not have data/data_description directly.
        """
        valid_step_keys = {
            "title",
            "description",
            "data",
            "data_description",
            "sections",
        }
        # Keys allowed at config.reauth / config.reconfigure level (no data/data_description)
        valid_section_keys = {"step"}

        for lang in ["en", "de", "nl"]:
            filepath = component_dir / "translations" / f"{lang}.json"
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            config = data.get("config", {})

            # Validate config.step
            steps = config.get("step", {})
            for step_id, step_data in steps.items():
                if isinstance(step_data, dict):
                    extra = set(step_data.keys()) - valid_step_keys
                    assert not extra, (
                        f"{lang}.json: config.step.{step_id} has extra keys: {extra}"
                    )

            # Validate config.reauth — must use step sub-key, not direct data
            reauth = config.get("reauth", {})
            if reauth:
                extra = set(reauth.keys()) - valid_section_keys
                assert not extra, (
                    f"{lang}.json: config.reauth has extra keys {extra} at top level. "
                    f"Use config.reauth.step.<step_id> structure instead."
                )
                # Validate nested steps
                for step_id, step_data in reauth.get("step", {}).items():
                    if isinstance(step_data, dict):
                        step_extra = set(step_data.keys()) - valid_step_keys
                        assert not step_extra, (
                            f"{lang}.json: config.reauth.step.{step_id} has extra "
                            f"keys: {step_extra}"
                        )

            # Validate config.reconfigure — must use step sub-key, not direct data
            reconfigure = config.get("reconfigure", {})
            if reconfigure:
                extra = set(reconfigure.keys()) - valid_section_keys
                assert not extra, (
                    f"{lang}.json: config.reconfigure.step.{step_id} has "
                    f"extra keys: {step_extra}"
                )
                for step_id, step_data in reconfigure.get("step", {}).items():
                    if isinstance(step_data, dict):
                        step_extra = set(step_data.keys()) - valid_step_keys
                        assert not step_extra, (
                            f"{lang}.json: config.reconfigure.step.{step_id} has "
                            f"extra keys: {step_extra}"
                        )

            # Every form with the collapsible section needs its label.
            section_steps = {
                "config.step.user": steps.get("user", {}),
                "config.step.reauth": steps.get("reauth", {}),
                "config.step.reconfigure": steps.get("reconfigure", {}),
                "options.step.init": data.get("options", {})
                .get("step", {})
                .get("init", {}),
            }
            for step_path, step_data in section_steps.items():
                section = step_data.get("sections", {}).get("advanced_options", {})
                assert section.get("name"), (
                    f"{lang}.json: {step_path}.sections.advanced_options.name missing"
                )
                assert section.get("description"), (
                    f"{lang}.json: {step_path}.sections.advanced_options.description "
                    "missing"
                )

    def test_icons_cover_entity_translation_keys(self, component_dir):
        """Every entity translation key needs an icons.json entry (Gold)."""
        from custom_components.ha_daikin_altherma4_modbus.core.register_constants import (
            DISCRETE_REGISTERS,
            HOLDING_REGISTERS,
            INPUT_REGISTERS,
        )
        from custom_components.ha_daikin_altherma4_modbus.core.register_types import (
            NumberRegister,
            SelectRegister,
        )

        with open(component_dir / "translations" / "icons.json", encoding="utf-8") as f:
            icons = json.load(f)

        def icon_keys(platform):
            section = icons.get(platform, {})
            return set(section) if isinstance(section, dict) else set()

        # Only running/problem input registers become binaries; every
        # discrete register does.
        expected_binary = (
            {
                r.translation_key
                for r in INPUT_REGISTERS
                if r.translation_key and str(r.device_class) in ("running", "problem")
            }
            | {r.translation_key for r in DISCRETE_REGISTERS if r.translation_key}
            | {"connection_active"}
        )
        expected_number = {
            r.translation_key
            for r in HOLDING_REGISTERS
            if isinstance(r, NumberRegister) and r.translation_key
        }
        expected_select = {
            r.translation_key
            for r in HOLDING_REGISTERS
            if isinstance(r, SelectRegister) and r.translation_key
        }

        for platform, expected in (
            ("binary_sensor", expected_binary),
            ("number", expected_number),
            ("select", expected_select),
        ):
            missing = expected - icon_keys(platform)
            assert not missing, f"icons.json [{platform}] missing: {sorted(missing)}"

        assert "daikin_thermostat_climate" in icon_keys("climate")
        assert "daikin_room_thermostat_main_climate" in icon_keys("climate")


def _load_services_yaml(component_dir):
    """Load services.yaml field structure: {service: {fields}}."""
    import yaml

    path = component_dir / "services.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data


def _load_translation_section(component_dir, lang, section):
    """Load a top-level section (services/selector) from a translation file."""
    with open(component_dir / "translations" / f"{lang}.json", encoding="utf-8") as f:
        data = json.load(f)
    return data.get(section, {})


class TestServiceTranslations:
    """Test that services.yaml and service translations stay in sync."""

    @pytest.fixture
    def component_dir(self):
        """Return the path to the custom component directory."""
        return (
            Path(__file__).parent.parent.parent
            / "custom_components"
            / "ha_daikin_altherma4_modbus"
        )

    def test_services_yaml_has_no_translatable_strings(self, component_dir):
        """services.yaml must follow the new translation pattern (HA 2023.7+).

        name/description live in translations/*.json under 'services',
        not in services.yaml.
        """
        services = _load_services_yaml(component_dir)
        offenders = []
        for service_name, definition in services.items():
            if "name" in definition or "description" in definition:
                offenders.append(service_name)
            for field_name, field in definition.get("fields", {}).items():
                if "name" in field or "description" in field:
                    offenders.append(f"{service_name}.{field_name}")
        assert not offenders, (
            "services.yaml must not contain name/description "
            f"(use translations): {sorted(offenders)}"
        )

    def test_select_selectors_use_translation_key(self, component_dir):
        """Every select selector in services.yaml needs a translation_key."""
        services = _load_services_yaml(component_dir)
        missing = []
        for service_name, definition in services.items():
            for field_name, field in definition.get("fields", {}).items():
                selector = field.get("selector", {})
                select = selector.get("select") if isinstance(selector, dict) else None
                if (
                    isinstance(select, dict)
                    and "options" in select
                    and not select.get("translation_key")
                ):
                    missing.append(f"{service_name}.{field_name}")
        assert not missing, (
            f"select selectors without translation_key: {sorted(missing)}"
        )

    def test_all_yaml_services_have_translations(self, component_dir):
        """Every service/field in services.yaml needs en/de/nl translations."""
        services = _load_services_yaml(component_dir)
        for lang in ["en", "de", "nl"]:
            translated = _load_translation_section(component_dir, lang, "services")
            missing_services = set(services) - set(translated)
            assert not missing_services, (
                f"{lang}.json missing services: {sorted(missing_services)}"
            )
            missing_fields = []
            for service_name, definition in services.items():
                yaml_fields = set(definition.get("fields", {}))
                tr_fields = set(translated.get(service_name, {}).get("fields", {}))
                for field in sorted(yaml_fields - tr_fields):
                    missing_fields.append(f"{service_name}.{field}")
            assert not missing_fields, (
                f"{lang}.json missing service fields: {missing_fields}"
            )

    def test_no_orphaned_service_translations(self, component_dir):
        """Translations must not define services/fields absent from services.yaml."""
        services = _load_services_yaml(component_dir)
        for lang in ["en", "de", "nl"]:
            translated = _load_translation_section(component_dir, lang, "services")
            extra_services = set(translated) - set(services)
            assert not extra_services, (
                f"{lang}.json orphaned services: {sorted(extra_services)}"
            )
            extra_fields = []
            for service_name, tr_definition in translated.items():
                if service_name not in services:
                    continue
                yaml_fields = set(services[service_name].get("fields", {}))
                tr_fields = set(tr_definition.get("fields", {}))
                for field in sorted(tr_fields - yaml_fields):
                    extra_fields.append(f"{service_name}.{field}")
            assert not extra_fields, (
                f"{lang}.json orphaned service fields: {extra_fields}"
            )

    def test_service_translations_have_name_and_description(self, component_dir):
        """Every service and field translation needs name + description."""
        for lang in ["en", "de", "nl"]:
            translated = _load_translation_section(component_dir, lang, "services")
            assert translated, f"Missing 'services' section in {lang}.json"
            missing = []
            for service_name, definition in translated.items():
                if not definition.get("name") or not definition.get("description"):
                    missing.append(service_name)
                for field_name, field in definition.get("fields", {}).items():
                    if not field.get("name") or not field.get("description"):
                        missing.append(f"{service_name}.{field_name}")
            assert not missing, (
                f"Missing name/description in {lang}.json: {sorted(missing)}"
            )

    def test_service_keys_consistent_between_languages(self, component_dir):
        """en/de/nl must expose the same services and fields."""
        en = _load_translation_section(component_dir, "en", "services")
        de = _load_translation_section(component_dir, "de", "services")
        nl = _load_translation_section(component_dir, "nl", "services")

        assert set(de) == set(en), (
            "de.json services mismatch: "
            f"only-en={sorted(set(en) - set(de))} "
            f"only-de={sorted(set(de) - set(en))}"
        )
        assert set(nl) == set(en), (
            "nl.json services mismatch: "
            f"only-en={sorted(set(en) - set(nl))} "
            f"only-nl={sorted(set(nl) - set(en))}"
        )
        for service_name in en:
            assert set(de[service_name].get("fields", {})) == set(
                en[service_name].get("fields", {})
            ), f"de.json fields mismatch for {service_name}"
            assert set(nl[service_name].get("fields", {})) == set(
                en[service_name].get("fields", {})
            ), f"nl.json fields mismatch for {service_name}"

    def test_selector_keys_match_yaml_translation_keys(self, component_dir):
        """selector sections must cover every translation_key used in services.yaml."""
        services = _load_services_yaml(component_dir)
        expected_keys = set()
        expected_options = {}
        for definition in services.values():
            for field in definition.get("fields", {}).values():
                selector = field.get("selector", {})
                select = selector.get("select") if isinstance(selector, dict) else None
                if isinstance(select, dict) and select.get("translation_key"):
                    key = select["translation_key"]
                    expected_keys.add(key)
                    expected_options[key] = list(select.get("options", []))

        for lang in ["en", "de", "nl"]:
            selector = _load_translation_section(component_dir, lang, "selector")
            missing = expected_keys - set(selector)
            assert not missing, f"{lang}.json selector missing keys: {sorted(missing)}"
            extra = set(selector) - expected_keys
            assert not extra, f"{lang}.json orphaned selector keys: {sorted(extra)}"
            for key, options in expected_options.items():
                tr_options = set(selector.get(key, {}).get("options", {}))
                assert set(options) == tr_options, (
                    f"{lang}.json selector.{key} options mismatch: "
                    f"yaml={sorted(options)} translated={sorted(tr_options)}"
                )

    def test_selector_options_consistent_between_languages(self, component_dir):
        """Selector option keys must be identical in en/de/nl."""
        en = _load_translation_section(component_dir, "en", "selector")
        de = _load_translation_section(component_dir, "de", "selector")
        nl = _load_translation_section(component_dir, "nl", "selector")
        assert set(de) == set(en) == set(nl), "selector keys differ between languages"
        for key in en:
            assert set(de[key].get("options", {})) == set(en[key].get("options", {})), (
                f"de selector.{key} options differ from en"
            )
            assert set(nl[key].get("options", {})) == set(en[key].get("options", {})), (
                f"nl selector.{key} options differ from en"
            )
