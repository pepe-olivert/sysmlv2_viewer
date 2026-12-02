"""Integration tests against the bundled example model (examples/weather-station, a small weather station).

Expected values below are taken from the example's source files; the tests also check that every extracted element
really occurs in its source file, so the IR cannot contain invented components. They replace the integration tests of
the original project's own model, with the same kinds of checks.
"""

import json

import jsonschema

from backend_support import BACKEND, LIBRARY_INSTALLED, MODEL_DIR, index, library_release, rels, requires_library

FILES = ("01_Types.sysml", "02_Interfaces.sysml", "03_Structure.sysml", "04_Behavior.sysml",
         "05_Requirements.sysml", "06_System.sysml")


def test_all_model_files_are_processed(example_ir):
    paths = [f["path"] for f in example_ir["files"]]
    assert paths == sorted(p.name for p in MODEL_DIR.glob("*.sysml")) == list(FILES)
    assert example_ir["summary"]["filesDiscovered"] == example_ir["summary"]["filesParsed"] == 6
    assert all(f["status"] == "parsed" for f in example_ir["files"]), [
        d for d in example_ir["diagnostics"] if d["code"] == "PARSE_ERROR"]


def test_packages_are_the_real_ones(example_ir):
    pkgs = {e["id"] for e in example_ir["elements"] if e["category"] == "package"}
    assert pkgs == {"StationTypes", "StationInterfaces", "StationStructure", "StationBehavior",
                    "StationRequirements", "StationSystem"}


def test_system_root_is_identified(example_ir):
    assert example_ir["summary"]["systemRoots"] == ["StationSystem::station"]
    station = index(example_ir)["StationSystem::station"]
    assert station["derived"]["typedBy"] == ["StationStructure::WeatherStation"]
    assert station["location"]["file"] == "06_System.sysml"


def test_parts_are_visible_through_inheritance(example_ir):
    els = index(example_ir)
    eff = [els[f["id"]] for f in els["StationSystem::station"]["derived"]["effectiveFeatures"]]
    parts = {e["name"]: e for e in eff if e["kind"] == "PartUsage"}
    assert set(parts) == {"power", "controller", "temperature", "humidity", "pressure", "display", "enclosure"}
    # redefining usages in StationSystem replace the inherited ones from WeatherStation
    assert parts["temperature"]["id"] == "StationSystem::station::temperature"
    assert parts["controller"]["id"] == "StationStructure::WeatherStation::controller"
    assert els["StationSystem::station::temperature"]["derived"]["effectiveTypes"] == [
        "StationStructure::TemperatureSensor"]


def test_specialization_and_inherited_features(example_ir):
    els = index(example_ir)
    for sensor in ("TemperatureSensor", "HumiditySensor", "PressureSensor"):
        sub = rels(example_ir, "Subclassification", source=f"StationStructure::{sensor}")
        assert [(r["target"], r["status"]) for r in sub] == [("StationStructure::Sensor", "resolved")]
    assert els["StationStructure::Sensor"]["modifiers"].get("abstract") is True
    inherited = {f["id"]: f.get("inheritedFrom") for f in els["StationStructure::HumiditySensor"]["derived"]["effectiveFeatures"]}
    assert inherited == {"StationStructure::Sensor::samplingPeriod_s": "StationStructure::Sensor",
                         "StationStructure::Sensor::supply": "StationStructure::Sensor",
                         "StationStructure::Sensor::output": "StationStructure::Sensor"}


def test_ports_connections_interfaces_and_flows(example_ir):
    conns = rels(example_ir, "Connection")
    assert len(conns) == 7 and {c["status"] for c in conns} == {"resolved"}
    pairs = {(c["sourceRef"]["text"], c["targetRef"]["text"]) for c in conns}
    assert ("power.outlet", "display.supply") in pairs and ("controller.displayOut", "display.frameIn") in pairs
    c = next(c for c in conns if c["sourceRef"]["text"] == "power.outlet" and c["targetRef"]["text"] == "controller.supply")
    assert c["sourcePath"] == ["StationStructure::WeatherStation::power", "StationStructure::PowerSupply::outlet"]
    assert c["targetPath"] == ["StationStructure::WeatherStation::controller", "StationStructure::Controller::supply"]
    # inherited port of the abstract Sensor reached through a specialized part
    c = next(c for c in conns if c["sourceRef"]["text"] == "pressure.output")
    assert c["sourcePath"] == ["StationStructure::WeatherStation::pressure", "StationStructure::Sensor::output"]
    interfaces = rels(example_ir, "Interface")
    assert {(r["sourceRef"]["text"], r["targetRef"]["text"], r["status"]) for r in interfaces} == {
        ("temperature.output", "controller.temperatureIn", "resolved"),
        ("humidity.output", "controller.humidityIn", "resolved")}
    link = index(example_ir)["StationStructure::WeatherStation::temperatureLink"]
    assert link["kind"] == "InterfaceUsage" and link["derived"]["typedBy"] == ["StationInterfaces::SensorLink"]
    flows = rels(example_ir, "Flow")
    assert [(r["sourceRef"]["text"], r["targetRef"]["text"], r["status"]) for r in flows] == [
        ("pressure.output.reading", "controller.pressureIn.reading", "resolved")]
    port = index(example_ir)["StationStructure::PowerSupply::outlet"]
    assert port["kind"] == "PortUsage" and port["owner"] == "StationStructure::PowerSupply"


def test_package_imports_are_navigable(example_ir):
    imports = {(r["source"], r["target"]) for r in rels(example_ir, "Import")}
    lib = lambda name: name if LIBRARY_INSTALLED else None  # noqa: E731
    assert imports == {
        ("StationInterfaces", "StationTypes"),
        ("StationStructure", "StationTypes"),
        ("StationStructure", "StationInterfaces"),
        ("StationBehavior", "StationTypes"),
        ("StationRequirements", "StationStructure"),
        ("StationSystem", "StationStructure"),
        ("StationSystem", "StationRequirements"),
        ("StationSystem", "StationBehavior"),
        ("StationTypes", lib("ScalarValues::Real")),
        ("StationTypes", lib("ScalarValues::String")),
        ("StationStructure", lib("ScalarValues::Real")),
        ("StationStructure", lib("ScalarValues::String")),
    }
    model_imports = [r for r in rels(example_ir, "Import") if not r["targetRef"]["text"].startswith("ScalarValues")]
    assert {r["status"] for r in model_imports} == {"resolved"}


def test_behavior_successions_and_transitions(example_ir):
    els = index(example_ir)
    cycle = [els[i]["name"] for i in els["StationBehavior::MeasurementCycle"]["ownedElements"]
             if els[i]["kind"] == "ActionUsage"]
    assert cycle == ["wakeUp", "acquire", "publish", "sleep"]
    transitions = rels(example_ir, "Transition")
    pairs = {(r["sourceRef"]["text"], r["targetRef"]["text"], r["status"]) for r in transitions}
    assert pairs == {("Off", "Measuring", "resolved"), ("Measuring", "Off", "resolved"),
                     ("Measuring", "Fault", "resolved"), ("Fault", "Off", "resolved")}
    states = [els[i]["name"] for i in els["StationBehavior::StationModes"]["ownedElements"]
              if els[i]["kind"] == "StateUsage"]
    assert states == ["Off", "Measuring", "Fault"]
    assert rels(example_ir, "Succession")  # first start; then ...


def test_requirements_and_satisfaction_claims(example_ir):
    els = index(example_ir)
    defs = {e["name"]: e for e in example_ir["elements"] if e["kind"] == "RequirementDefinition"}
    assert set(defs) == {"MeasuredQuantities", "SamplingPeriod", "LocalDisplay", "MassLimit"}
    assert defs["MassLimit"]["shortName"] == "WS-004"
    assert defs["MassLimit"]["documentation"][0].startswith("The mass of the station shall not exceed")
    uses = [e for e in example_ir["elements"] if e["kind"] == "RequirementUsage"]
    assert {e["id"] for e in uses} == {"StationSystem::measuredQuantities", "StationSystem::localDisplay",
                                       "StationSystem::massLimit"}
    sat = rels(example_ir, "Satisfy")
    assert {(r["source"], r["target"], r["status"]) for r in sat} == {
        ("StationSystem::station", f"StationSystem::{u}", "resolved") for u in ("measuredQuantities", "localDisplay",
                                                                                 "massLimit")}
    assert all(els[r["target"]]["kind"] == "RequirementUsage" for r in sat)


def test_no_fictional_elements(example_ir):
    """Every named element must occur, by name, at its recorded source location."""
    sources = {p.name: p.read_text(encoding="utf-8").splitlines() for p in MODEL_DIR.glob("*.sysml")}
    for e in example_ir["elements"]:
        loc = e["location"]
        span = "\n".join(sources[loc["file"]][loc["line"] - 1: loc["endLine"]])
        if e["name"]:
            assert e["name"] in span, e["id"]
    part_defs = {e["name"] for e in example_ir["elements"] if e["kind"] == "PartDefinition"}
    assert part_defs == {"Sensor", "TemperatureSensor", "HumiditySensor", "PressureSensor", "PowerSupply",
                         "Microcontroller", "RealTimeClock", "Controller", "Display", "Enclosure", "WeatherStation"}
    part_usages = {e["name"] for e in example_ir["elements"] if e["kind"] == "PartUsage"}
    assert part_usages == {"power", "controller", "temperature", "humidity", "pressure", "display", "enclosure",
                           "mcu", "clock", "station"}


@requires_library
def test_no_unresolved_or_semantic_findings(example_ir):
    codes = example_ir["summary"]["diagnosticsByCode"]
    for code in ("PARSE_ERROR", "MISSING_IMPORT", "LIBRARY_REFERENCE", "UNRESOLVED_REFERENCE", "AMBIGUOUS_REFERENCE",
                 "NAME_HIDES_INHERITED_FEATURE", "IMPLICIT_NAME_MISMATCH", "DUPLICATE_NAME"):
        assert codes.get(code, 0) == 0, (code, [d for d in example_ir["diagnostics"] if d["code"] == code])
    assert example_ir["summary"]["relationshipsUnresolved"] == 0


CONFIGURATION_VALUES = {
    "StationSystem::station::mass_kg": ("StationStructure::WeatherStation::mass_kg", {"type": "Real", "value": 1.8}),
    "StationSystem::station::power::capacity_Wh": ("StationStructure::PowerSupply::capacity_Wh",
                                                   {"type": "Real", "value": 40.0}),
    "StationSystem::station::temperature::samplingPeriod_s": ("StationStructure::Sensor::samplingPeriod_s",
                                                              {"type": "Real", "value": 10.0}),
    "StationSystem::station::humidity::samplingPeriod_s": ("StationStructure::Sensor::samplingPeriod_s",
                                                           {"type": "Real", "value": 30.0}),
    "StationSystem::station::pressure::samplingPeriod_s": ("StationStructure::Sensor::samplingPeriod_s",
                                                           {"type": "Real", "value": 60.0}),
    "StationSystem::station::temperature::maximum_C": ("StationStructure::TemperatureSensor::maximum_C",
                                                       {"type": "Real", "value": 60.0}),
}


def test_configuration_values_redefine_inherited_attributes(example_ir):
    els = index(example_ir)
    for fid, (inherited, literal) in CONFIGURATION_VALUES.items():
        el = els[fid]
        assert el["kind"] == "AttributeUsage" and el["value"]["operator"] == "="
        assert el["value"]["literal"] == literal, fid
        redef = rels(example_ir, "Redefinition", source=fid)
        assert len(redef) == 1 and redef[0]["target"] == inherited and redef[0]["status"] == "resolved", fid
        owner_eff = [f["id"] for f in els[el["owner"]]["derived"]["effectiveFeatures"]]
        assert fid in owner_eff and inherited not in owner_eff  # replaced, not duplicated


@requires_library
def test_references_resolve_to_the_standard_library(example_ir):
    typings = [r for r in rels(example_ir, "FeatureTyping") if r["targetRef"]["text"] in ("Real", "String")]
    assert {(r["status"], r["target"]) for r in typings} == {("resolved", "ScalarValues::Real"),
                                                            ("resolved", "ScalarValues::String")}
    assert len(typings) == 10  # 8 Real + 2 String attribute typings in 01_Types and 03_Structure
    lib = {e["id"]: e for e in example_ir["libraryElements"]}
    real = lib["ScalarValues::Real"]
    assert real["kind"] == "DataType" and real["origin"] == "library"
    assert real["location"]["file"] == "sysml.library/Kernel Libraries/Kernel Data Type Library/ScalarValues.kerml"
    assert example_ir["libraries"][0]["status"] == "loaded" and example_ir["libraries"][0]["release"] == library_release()
    assert not [e for e in example_ir["elements"] if e["id"].startswith(("ScalarValues", "Base"))]
    # redefining attributes inherit the library type through their redefinition
    assert index(example_ir)["StationSystem::station::mass_kg"]["derived"]["effectiveTypes"] == ["ScalarValues::Real"]


def test_ir_matches_json_schema(example_ir, multi_ir):
    schema = json.loads((BACKEND / "schema" / "ir.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(example_ir, schema)
    jsonschema.validate(multi_ir, schema)


def test_element_and_relationship_ids_are_unique(example_ir):
    ids = [r["id"] for r in example_ir["relationships"]]
    assert len(ids) == len(set(ids))
    eids = [e["id"] for e in example_ir["elements"]]
    assert len(eids) == len(set(eids))
