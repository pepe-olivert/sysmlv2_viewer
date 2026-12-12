"""Extraction and resolution on small multi-file fixtures."""

import json

from backend_support import kind, FIXTURES, index, rels, requires_library
from sysml_ir.config import load_config
from sysml_ir.pipeline import build_ir


def test_packages_and_imports(multi_ir):
    els = index(multi_ir)
    for pkg in ("Lib", "Sys", "P1", "P2", "User", "Beh", "Reqs"):
        assert els[pkg]["category"] == "package"
        assert els[pkg]["owner"] is None
    imp = rels(multi_ir, "Import", source="Sys")[0]
    assert imp["target"] == "Lib" and imp["status"] == "resolved"
    assert imp["attributes"]["importKind"] == "namespace"
    assert imp["attributes"]["visibility"] == "public"
    priv = rels(multi_ir, "Import", source="User")
    assert {r["attributes"]["visibility"] for r in priv} == {"private"}


def test_definitions_are_distinguished_from_usages(multi_ir):
    els = index(multi_ir)
    assert els["Sys::Vehicle"]["kind"] == "PartDefinition"
    assert els["Sys::Vehicle"]["category"] == "definition"
    assert els["Sys::car"]["kind"] == "PartUsage"
    assert els["Sys::car"]["category"] == "usage"
    assert els["Sys::car"]["derived"]["typedBy"] == ["Sys::Vehicle"]


def test_nested_parts_preserve_ownership_and_multiplicity(multi_ir):
    els = index(multi_ir)
    wheels = els["Sys::Vehicle::wheels"]
    assert wheels["owner"] == "Sys::Vehicle"
    assert wheels["multiplicity"]["lower"] == "4" and wheels["multiplicity"]["upper"] == "4"
    assert "Sys::Vehicle::engine" in els["Sys::Vehicle"]["ownedElements"]
    assert els["Sys::Vehicle"]["owningPackage"] == "Sys"


def test_ports_belong_to_the_correct_parts(multi_ir):
    els = index(multi_ir)
    assert els["Lib::Engine::fuelIn"]["owner"] == "Lib::Engine"
    assert els["Lib::Engine::fuelIn"]["kind"] == "PortUsage"
    fuel = els["Lib::FuelPort::fuel"]
    assert fuel["kind"] == "ItemUsage" and fuel["modifiers"]["direction"] == "in"
    typing = rels(multi_ir, "FeatureTyping", source="Sys::Tank::fuelOut")[0]
    assert typing["targetRef"]["conjugated"] is True and typing["target"] == "Lib::FuelPort"


def test_connections_have_correct_endpoints_across_files(multi_ir):
    conn = rels(multi_ir, "Connection", owner="Sys::Vehicle::@ConnectionUsage[1]")[0]
    assert conn["status"] == "resolved"
    assert conn["sourcePath"] == ["Sys::Vehicle::tank", "Sys::Tank::fuelOut"]
    assert conn["targetPath"] == ["Sys::Vehicle::engine", "Lib::Engine::fuelIn"]  # Engine is in another file
    flow = rels(multi_ir, "Flow")[0]
    assert flow["source"] == "Sys::Tank::fuelOut" and flow["target"] == "Lib::Engine::fuelIn"
    payload = rels(multi_ir, "PayloadTyping")[0]
    assert payload["target"] == "Lib::Fuel"
    iface = rels(multi_ir, "Interface")[0]
    assert iface["status"] == "resolved"


def test_redefinitions_and_aliases(multi_ir):
    redef = rels(multi_ir, "Redefinition", source="Sys::car::engine")[0]
    assert redef["target"] == "Sys::Vehicle::engine"
    els = index(multi_ir)
    assert els["Sys::car::engine"]["derived"]["effectiveTypes"] == ["Lib::Engine"]
    eff = [f["id"] for f in els["Sys::car"]["derived"]["effectiveFeatures"]]
    assert "Sys::car::engine" in eff and "Sys::Vehicle::engine" not in eff  # redefined feature replaced
    assert "Sys::Vehicle::tank" in eff  # inherited feature kept
    m_typing = rels(multi_ir, "FeatureTyping", source="Sys::car::m")[0]
    assert m_typing["target"] == "Lib::Engine"  # through 'alias Motor for Engine'


def test_unresolved_references_are_reported_not_guessed(multi_ir):
    unresolved = rels(multi_ir, "FeatureTyping", source="Sys::Broken::x")[0]
    assert unresolved["status"] == "unresolved" and unresolved["target"] is None
    q = rels(multi_ir, "FeatureTyping", source="Sys::Broken::y")[0]
    assert q["status"] == "unresolved" and "not a member of Lib" in q["message"]
    codes = [d["code"] for d in multi_ir["diagnostics"]]
    assert codes.count("UNRESOLVED_REFERENCE") >= 3
    broken_conn = rels(multi_ir, "Connection", owner="Sys::Broken::@ConnectionUsage[1]")[0]
    assert broken_conn["source"] is None and broken_conn["target"] is None


def test_ambiguous_references_are_not_resolved(multi_ir):
    amb = rels(multi_ir, "FeatureTyping", source="User::d")[0]
    assert amb["status"] == "ambiguous" and amb["target"] is None
    assert amb["candidates"] == ["P1::Dup", "P2::Dup"]
    qualified = rels(multi_ir, "FeatureTyping", source="User::q")[0]
    assert qualified["target"] == "P1::Dup"


@requires_library
def test_library_name_without_import_is_a_missing_import(multi_ir):
    # Lib uses 'Real' without importing ScalarValues: reported, not resolved implicitly
    real = rels(multi_ir, "FeatureTyping", source="Lib::Engine::power")[0]
    assert real["status"] == "missing-import" and real["target"] is None
    assert real["candidates"] == ["ScalarValues::Real"]
    assert "private import ScalarValues::Real;" in real["message"]


def test_missing_import_between_model_packages(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(
        "package A { part def X; }\npackage B { part y : X; part z : A::X; }", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path), no_library=True), adapter)
    y = rels(ir, "FeatureTyping", source="B::y")[0]
    assert y["status"] == "missing-import" and y["target"] is None and y["candidates"] == ["A::X"]
    assert rels(ir, "FeatureTyping", source="B::z")[0]["target"] == "A::X"  # qualified: no import needed
    assert [d["code"] for d in ir["diagnostics"] if d["stage"] == "resolution"] == ["MISSING_IMPORT"]


def test_requirements_satisfy_verify_and_dependency(multi_ir):
    els = index(multi_ir)
    req = els["Reqs::MassReq"]
    assert req["kind"] == "RequirementDefinition" and req["shortName"] == "R1"
    assert req["documentation"] == ["The vehicle mass shall be below 1500 kg."]
    assert els["Reqs::MassReq::v"]["kind"] == "SubjectUsage"
    sat = rels(multi_ir, "Satisfy")[0]
    assert (sat["source"], sat["target"]) == ("Reqs::v1", "Reqs::massReq")
    ver = rels(multi_ir, "Verify")[0]
    assert (ver["source"], ver["target"]) == ("Reqs::MassTest", "Reqs::massReq")
    dep = rels(multi_ir, "Dependency")[0]
    assert (dep["source"], dep["target"]) == ("Reqs::v1", "Reqs::massReq")


def test_behaviour_successions_and_transitions(multi_ir):
    succ = {(r["source"], r["target"]) for r in rels(multi_ir, "Succession")}
    assert ("Beh::Fly::takeoff", "Beh::Fly::cruise") in succ
    assert ("Beh::Fly::cruise", "Beh::Fly::land") in succ
    first = rels(multi_ir, "Succession", target="Beh::Fly::takeoff")[0]
    # 'start' is the feature of Actions::Action that every action definition inherits through its implicit
    # specialization (resolved like the Pilot does, for lookup only: no Subclassification is added)
    assert first["sourceRef"]["text"] == "start" and first["status"] == "resolved"
    assert first["source"] == "Actions::Action::start"
    assert not rels(multi_ir, "Subclassification", source="Beh::Fly")
    trans = {(r["source"], r["target"], r["attributes"].get("trigger")) for r in rels(multi_ir, "Transition")}
    assert trans == {("Beh::Modes::Off", "Beh::Modes::On", "StartSignal"),
                     ("Beh::Modes::On", "Beh::Modes::Off", "StopSignal")}
    entry = rels(multi_ir, "EntryTransition")[0]
    assert entry["target"] == "Beh::Modes::Off"
    assert index(multi_ir)["Beh::Modes::onToOff"]["kind"] == "TransitionUsage"


def test_ids_are_deterministic(adapter):
    cfg = load_config(model_dir=str(FIXTURES / "multi"))
    a = json.dumps(build_ir(cfg, adapter), sort_keys=True)
    b = json.dumps(build_ir(cfg, adapter), sort_keys=True)
    assert a == b


def test_anonymous_elements_get_owner_relative_ids(multi_ir, adapter):
    ids = {e["id"] for e in multi_ir["elements"]}
    assert "Sys::Vehicle::@ConnectionUsage[1]" in ids
    # the anonymous id carries the metaclass of the parsed release (2026-08 renamed FlowConnectionUsage -> FlowUsage)
    assert f"Sys::Vehicle::@{kind(adapter, 'FlowConnectionUsage')}[1]" in ids


def test_unsupported_constructs_are_reported(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(
        "package M { metadata def Tag; #Tag part def A; action def B { action a; then merge m; } }",
        encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    assert not [d for d in ir["diagnostics"] if d["code"] == "PARSE_ERROR"]
    codes = {d["code"] for d in ir["diagnostics"]}
    assert "UNSUPPORTED_CONSTRUCT" in codes
    assert ir["summary"]["unsupportedConstructs"] >= 1


def test_duplicate_names_get_distinct_ids(adapter, tmp_path):
    (tmp_path / "a.sysml").write_text("package Dup { part def X; }", encoding="utf-8")
    (tmp_path / "b.sysml").write_text("package Dup { part def Y; }", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    ids = {e["id"] for e in ir["elements"]}
    assert {"Dup", "Dup#2"} <= ids
    assert any(d["code"] == "DUPLICATE_NAME" for d in ir["diagnostics"])


def test_body_expression_parameters_are_scoped_per_body(adapter, tmp_path):
    # each '{ ... }' is its own anonymous Expression: the same parameter name in two bodies is not a duplicate
    (tmp_path / "m.sysml").write_text(
        "package M { part def P; part def Q :> P; part s : P[*];\n"
        "  calc def C { return x = s->select { in v : P; v istype Q }->collect { in v : Q; v }; } }",
        encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    assert not [d for d in ir["diagnostics"] if d["code"] in ("PARSE_ERROR", "DUPLICATE_NAME")]
    els = index(ir)
    params = [e for e in ir["elements"] if e["name"] == "v"]
    assert len(params) == 2
    bodies = [els[p["owner"]] for p in params]
    assert [b["kind"] for b in bodies] == ["Expression", "Expression"]
    assert bodies[0]["id"] != bodies[1]["id"]
    assert all(b["owner"] == "M::C::x" for b in bodies)
    param_ids = {p["id"] for p in params}
    typing = {r["source"]: r for r in ir["relationships"] if r["type"] == "FeatureTyping" and r["source"] in param_ids}
    assert {typing[p["id"]]["target"] for p in params} == {"M::P", "M::Q"}
    assert all(r["status"] == "resolved" for r in typing.values())


@requires_library
def test_prefix_metadata_on_dependency_is_extracted(adapter, tmp_path):
    # '#refinement dependency': an anonymous MetadataUsage typed by ModelingMetadata::Refinement annotates it
    (tmp_path / "m.sysml").write_text(
        "package M { private import ModelingMetadata::*;\n"
        "  requirement def R1; requirement def R2;\n"
        "  #refinement dependency R2 to R1;\n"
        "  dependency R1 to R2; }", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    assert not [d for d in ir["diagnostics"] if d["code"] in ("PARSE_ERROR", "UNSUPPORTED_CONSTRUCT")]
    els = index(ir)
    dep = els["M::@Dependency[1]"]
    assert dep["details"]["metadataKeywords"] == ["refinement"]
    meta = els["M::@Dependency[1]::@MetadataUsage[1]"]
    assert meta["kind"] == "MetadataUsage" and meta["keyword"] == "#" and meta["owner"] == dep["id"]
    typing = rels(ir, "FeatureTyping", source=meta["id"])[0]
    assert typing["status"] == "resolved" and typing["target"] == "ModelingMetadata::Refinement"
    refined = rels(ir, "Dependency", source="M::R2", target="M::R1")[0]
    assert refined["attributes"]["metadata"] == ["refinement"]
    plain = rels(ir, "Dependency", source="M::R1", target="M::R2")[0]
    assert "metadata" not in plain.get("attributes", {})
    assert "metadataKeywords" not in els["M::@Dependency[2]"].get("details", {})


def test_redefinition_without_declared_name_takes_redefined_name(adapter, tmp_path):
    # KerML effective name: 'attribute :>> c = 1.0;' is named 'c' and replaces the inherited 'c'
    (tmp_path / "m.sysml").write_text(
        "package P { part def B { attribute c : Real; attribute d : Real; }\n"
        "  part b : B { attribute :>> c = 1.0; attribute redefines d = 2.0; } }", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    els = index(ir)
    assert els["P::b::c"]["name"] == "c" and els["P::b::c"]["details"]["nameSource"] == "redefinition"
    assert els["P::b::d"]["value"]["literal"] == {"type": "Real", "value": 2.0}
    assert rels(ir, "Redefinition", source="P::b::c")[0]["target"] == "P::B::c"
    eff = [f["id"] for f in els["P::b"]["derived"]["effectiveFeatures"]]
    assert eff == ["P::b::c", "P::b::d"]  # inherited c and d are replaced, not duplicated
    codes = {d["code"] for d in ir["diagnostics"]}
    assert "NAME_HIDES_INHERITED_FEATURE" not in codes and "IMPLICIT_NAME_MISMATCH" not in codes


def test_same_named_feature_without_redefinition_is_still_reported(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(
        "package P { part def B { attribute c : Real; } part b : B { attribute c = 1.0; } }", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    hits = [d for d in ir["diagnostics"] if d["code"] == "NAME_HIDES_INHERITED_FEATURE"]
    assert len(hits) == 1 and hits[0]["elementId"] == "P::b::c"


def test_metadata_usage_is_extracted_with_typing_and_redefined_features(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(
        "package M { private import ScalarValues::*;\n"
        "  metadata def Method { attribute kind : Integer; }\n"
        "  part def A { @Method { kind = 2; } } }", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    els = index(ir)
    meta = els["M::A::@MetadataUsage[1]"]
    assert meta["kind"] == "MetadataUsage" and meta["keyword"] == "@"
    assert rels(ir, "FeatureTyping", source=meta["id"])[0]["target"] == "M::Method"
    kind = els["M::A::@MetadataUsage[1]::kind"]
    assert kind["value"]["literal"] == {"type": "Integer", "value": 2}
    assert rels(ir, "Redefinition", source=kind["id"])[0]["target"] == "M::Method::kind"
    assert "UNSUPPORTED_CONSTRUCT" not in {d["code"] for d in ir["diagnostics"]}


VIEWS_MODEL = """package M {
    private import Views::*;
    part def Sys;
    action def A {
        in x : ScalarValues::Real;
        action a1;
        action a2 { action a21; }
        state s1;
        part p;
        first a1 then a2;
        view actions {
            expose A::*;
            render asInterconnectionDiagram;
            filter @SysML::ActionUsage;
        }
    }
    view nested { expose A::**; filter @SysML::ActionUsage and not (@SysML::StateUsage); }
    view whole { expose A; }
    view wholeTree { expose A::**; filter @SysML::PartUsage | @SysML::StateUsage; }
    view everything { expose M::*; }
    view def PartsOnly { filter @SysML::PartUsage; }
    view typed : PartsOnly { expose A::*; }
    view unsupported { expose A::*; filter @Sys; filter x > 1; }
}
"""


@requires_library
def test_view_expose_render_and_filter_are_extracted(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(VIEWS_MODEL, encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    assert not [d for d in ir["diagnostics"] if d["code"] in ("PARSE_ERROR", "UNSUPPORTED_CONSTRUCT")]
    assert ir["summary"]["relationshipsUnresolved"] == 0
    els = index(ir)
    view = els["M::A::actions"]
    expose = rels(ir, "Expose", source=view["id"])[0]
    assert expose["target"] == "M::A" and expose["status"] == "resolved"
    assert expose["attributes"]["importKind"] == "namespace" and not expose["attributes"]["recursive"]
    assert expose["attributes"]["importAll"] is True
    render = els["M::A::actions::@RenderingUsage[1]"]
    assert render["kind"] == "RenderingUsage" and render["keyword"] == "render"
    assert rels(ir, "ReferenceSubsetting", source=render["id"])[0]["target"] == "Views::asInterconnectionDiagram"
    assert view["details"]["filters"][0]["text"] == "@SysML::ActionUsage"
    v = view["details"]["view"]
    assert v["rendering"] == "Views::asInterconnectionDiagram"
    assert v["exposes"] == [expose["id"]]
    assert v["filters"] == [{"text": "@SysML::ActionUsage", "declaredIn": view["id"], "supported": True}]
    # a state is an action (StateUsage specializes ActionUsage); parameters, parts and the view itself are not
    assert v["members"] == ["M::A::a1", "M::A::a2", "M::A::s1"]
    # an expose is not an import: names exposed by a view are not visible in it
    assert not rels(ir, "Import", source=view["id"])


@requires_library
def test_view_members_follow_expose_kind_recursion_and_filters(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(VIEWS_MODEL, encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    els = index(ir)

    def members(view_id):
        return els[view_id]["details"]["view"]["members"]

    assert members("M::nested") == ["M::A::a1", "M::A::a2", "M::A::a2::a21"]
    assert members("M::whole") == ["M::A"]
    # views and renderings are part usages too (ViewUsage and RenderingUsage specialize PartUsage)
    assert members("M::wholeTree") == ["M::A::s1", "M::A::p", "M::A::actions", "M::A::actions::@RenderingUsage[1]"]
    # unfiltered: every member of M except the view itself (definitions, usages, other views)
    everything = members("M::everything")
    assert "M::everything" not in everything and {"M::Sys", "M::A", "M::nested", "M::PartsOnly"} <= set(everything)
    # the filter of the view definition applies to the views it types
    typed = els["M::typed"]["details"]["view"]
    assert typed["filters"] == [{"text": "@SysML::PartUsage", "declaredIn": "M::PartsOnly", "supported": True}]
    assert typed["members"] == ["M::A::p", "M::A::actions"]  # a view usage is a part usage


@requires_library
def test_unsupported_view_filters_are_reported_and_not_applied(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text(VIEWS_MODEL, encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    v = index(ir)["M::unsupported"]["details"]["view"]
    assert [f["supported"] for f in v["filters"]] == [False, False]
    assert "not a SysML/KerML metaclass" in v["filters"][0]["reason"]
    assert len(v["members"]) == 7  # x, a1, a2, s1, p, the succession, the 'actions' view
    notes = [d for d in ir["diagnostics"] if d["code"] == "UNSUPPORTED_DETAIL" and "View filter" in d["message"]]
    assert [d["line"] for d in notes] == [23, 23]


def test_filter_in_a_package_body_is_still_reported(adapter, tmp_path):
    (tmp_path / "m.sysml").write_text("package M { import N::*; filter true; } package N;", encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path), no_library=True), adapter)
    assert [d for d in ir["diagnostics"] if d["code"] == "UNSUPPORTED_CONSTRUCT" and "filter" in d["message"]]


@requires_library
def test_views_in_the_multi_fixture(multi_ir):
    els = index(multi_ir)
    fly = els["Beh::flyView"]["details"]["view"]
    assert fly["rendering"] == "Views::asInterconnectionDiagram"
    assert fly["members"] == ["Beh::Fly::takeoff", "Beh::Fly::cruise", "Beh::Fly::land"]
    assert els["Beh::modesView"]["details"]["view"]["members"] == ["Beh::Modes::Off", "Beh::Modes::On"]


@requires_library
def test_nested_view_in_a_render_block_resolves(adapter, tmp_path):
    # the render usage owns its body, so ':>> columnView' is looked up in Views::asElementTable
    (tmp_path / "m.sysml").write_text(
        "package T { private import Views::*;\n"
        "  part def Vehicle;\n"
        "  view table { expose T::*; render asElementTable { view :>> columnView[1] { render asTextualNotation; } } } }",
        encoding="utf-8")
    ir = build_ir(load_config(model_dir=str(tmp_path)), adapter)
    assert ir["summary"]["relationshipsUnresolved"] == 0
    column = index(ir)["T::table::@RenderingUsage[1]::columnView"]
    assert rels(ir, "Redefinition", source=column["id"])[0]["target"] == "Views::asElementTable::columnView"
    table = index(ir)["T::table"]["details"]["view"]
    assert table["rendering"] == "Views::asElementTable" and table["members"] == ["T::Vehicle"]
