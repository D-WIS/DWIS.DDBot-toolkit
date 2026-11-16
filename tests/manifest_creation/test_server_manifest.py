"""Regression contracts for manifests consumed by the OPC UA server."""

import importlib.util
import json

import pytest

from .support import FIXTURES, ROOT, manifest_creation, run_cli


def pressure_config():
    return (FIXTURES / "server/standpipe_pressure.txt").read_text()


def test_standpipe_config_creates_unique_nodes_and_a_writable_signal():
    result = manifest_creation.create_manifest(pressure_config(), "P", "C")
    assert result["ManifestName"] == "P signals"
    assert result["InjectedVariables"] == []
    assert result["ProvidedVariables"] == [
        {
            "VariableID": "pressureDrilling_Signal",
            "DataType": "double",
            "Rank": 0,
            "Dimensions": None,
        }
    ]
    nodes = result["InjectedNodes"]
    assert [n["UniqueName"] for n in nodes] == [
        "standpipePressureSensor",
        "standpipePressureRaw",
        "standPipe#01",
    ]
    assert nodes[1]["TypeDictionaryURI"] == "SPP"
    assert all(n["BrowseName"] == n["UniqueName"] and n["Fields"] is None for n in nodes)
    refs = result["InjectedReferences"]
    dynamic = next(r for r in refs if r["VerbURI"].endswith("/HasDynamicValue"))
    assert dynamic["Subject"] == {"NameSpace": "Nodes", "ID": "standpipePressureRaw"}
    assert dynamic["Object"] == {"NameSpace": "ProvidedVariables", "ID": "pressureDrilling_Signal"}
    unit = next(r for r in refs if r["VerbURI"].endswith("/HasUnitOfMeasure"))
    assert unit["Subject"] == dynamic["Object"]
    assert unit["Object"] == {"NameSpace": "http://ddhub.no/", "ID": "http://ddhub.no/Megapascal"}
    assert not any(r["VerbURI"].endswith("/HasValue") for r in refs)


def test_dynamic_multityping_routes_all_references_to_the_actual_variable():
    text = (
        "DrillingSignal:s\nDynamicDrillingSignal:s\nDrillingDataPoint:p\n"
        "p HasDynamicValue s\ns HasUnitOfMeasure Megapascal\n"
        "s BelongsToClass DrillingSignal\np HasDynamicValue s\n"
    )
    result = manifest_creation.create_manifest(text, "P", "C")
    assert [n["UniqueName"] for n in result["InjectedNodes"]] == ["p"]
    assert len(result["ProvidedVariables"]) == 1
    refs = result["InjectedReferences"]
    assert len(refs) == 3
    for ref in refs:
        for endpoint in (ref["Subject"], ref["Object"]):
            if endpoint["ID"] == "s":
                assert endpoint["NameSpace"] == "ProvidedVariables"


def test_static_signal_values_are_preserved():
    result = manifest_creation.create_manifest(
        "DrillingDataPoint:p\nDrillingSignal:s\ns.Value = 2\np HasValue s", "P", "C"
    )
    assert result["ProvidedVariables"] == []
    assert result["InjectedNodes"][1]["Fields"] == [{"FieldName": "Value", "FieldValue": "2"}]
    assert result["InjectedReferences"][0]["VerbURI"] == "http://ddhub.no/HasValue"


def test_dynamic_signal_with_static_value_fails_instead_of_losing_data():
    with pytest.raises(ValueError, match="cannot be converted.*without losing values"):
        manifest_creation.create_manifest(
            "DrillingSignal:s\ns.Value = 2\nDynamicDrillingSignal:s", "P", "C"
        )


def test_attributes_from_additional_types_are_merged():
    result = manifest_creation.create_manifest(
        "DrillingDataPoint:p\np.IsValid = true\nSPP:p", "P", "C"
    )
    assert len(result["InjectedNodes"]) == 1
    assert result["InjectedNodes"][0]["Fields"] == [{"FieldName": "IsValid", "FieldValue": "true"}]
    assert any(
        r["Object"]["ID"] == "http://ddhub.no/DrillingDataPoint"
        for r in result["InjectedReferences"]
    )


def test_cli_default_is_server_format_and_preserves_input(tmp_path):
    source = tmp_path / "pressure.dwis"
    text = pressure_config()
    source.write_text(text)
    result = run_cli(str(source), "P", "C", "--data-type", "float")
    assert result.returncode == 0, result.stderr
    converted = json.loads(source.with_suffix(".json").read_text())
    assert converted["ProvidedVariables"][0]["DataType"] == "float"
    assert source.read_text() == text


def test_skill_and_standalone_scripts_match_and_default_to_server_format():
    path = ROOT / "model-dwis-config/scripts/manifest-tools/manifest_creation.py"
    assert (
        path.read_bytes()
        == (ROOT / "modules/manifest-creation/python/manifest_creation.py").read_bytes()
    )
    spec = importlib.util.spec_from_file_location("bundled_converter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.create_manifest("DynamicDrillingSignal:s", "P", "C")
    assert result["ProvidedVariables"][0]["VariableID"] == "s"
