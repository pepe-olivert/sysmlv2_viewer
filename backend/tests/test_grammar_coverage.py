"""Every element-producing rule of the supported grammar releases is handled, and nothing is lost silently.

These tests use the committed producer lists (derived from the official grammars) and the installed parser.
"""

import pickle

import pytest

from sysml_ir import coverage, extractor
from sysml_ir.extractor import extract
from sysml_ir.stdlib import ENV_SEED_INDEX, load_standard_library
from backend_support import parser_release, requires_library


@pytest.mark.parametrize("release", coverage.RELEASES)
def test_every_element_producing_rule_is_classified(release):
    assert coverage.unclassified(release) == []


def test_producer_lists_come_from_the_pinned_official_grammars():
    for release in coverage.RELEASES:
        doc = coverage.load_producers(release)
        assert doc["release"] == release and len(doc["source"]["commit"]) == 40
        assert set(doc["producers"]) == {"sysml", "kerml"}
    p24, p26 = (coverage.load_producers(r)["producers"]["sysml"] for r in coverage.RELEASES)
    assert "ruleFlowConnectionUsage" in p24 and "ruleFlowConnectionUsage" not in p26
    assert "ruleFlowUsage" in p26 and "ruleOwnedCrossFeature" in p26


def test_no_stale_or_invalid_classification():
    producers = set()
    for release in coverage.RELEASES:
        for rules in coverage.load_producers(release)["producers"].values():
            producers |= set(rules)
    assert set(coverage.NOT_ELEMENT) <= producers, set(coverage.NOT_ELEMENT) - producers
    assert {c for c, _ in coverage.NOT_ELEMENT.values()} <= coverage.CATEGORIES
    tables = set(extractor.PACKAGE_RULES) | set(extractor.DEFINITION_RULES) | set(extractor.USAGE_RULES)
    assert not tables & set(coverage.NOT_ELEMENT)


@pytest.mark.parametrize("table, rule", [
    ("USAGE_RULES", "ruleFlowUsage"),
    ("USAGE_RULES", "ruleOwnedCrossFeature"),
    ("DEFINITION_RULES", "ruleFlowDefinition"),
    ("USAGE_RULES", "ruleFlowConnectionUsage"),
])
def test_removing_a_handler_is_detected_as_silent_loss(monkeypatch, table, rule):
    reduced = {k: v for k, v in getattr(extractor, table).items() if k != rule}
    monkeypatch.setattr(coverage, table, reduced)
    assert any(u.endswith(":" + rule) for r in coverage.RELEASES for u in coverage.unclassified(r))


def test_unsupported_without_diagnostic_is_detected(monkeypatch):
    monkeypatch.setattr(coverage, "KERML_UNSUPPORTED_RULES", {})
    assert "kerml:ruleSubsetting" in coverage.unclassified("2024-04.1")


def _extract(adapter, text, dialect="sysml"):
    res = adapter.parse_text(text, dialect)
    assert res.ok, res.errors
    return extract(res, "t." + dialect, adapter.listener_for(dialect))


def test_kerml_only_diagnostics_never_fire_on_sysml(adapter):
    ex = _extract(adapter, "package P { part def A; part a : A; attribute x : ScalarValues::Real; }")
    assert not [d for d in ex.diagnostics if d.code == "UNSUPPORTED_CONSTRUCT"]
    assert [r.type for r in ex.relationships].count("FeatureTyping") == 2


def test_kerml_relationship_declaration_is_reported_not_dropped(adapter):
    ex = _extract(adapter, "package K { classifier A; classifier B; subclassifier A specializes B; "
                           "feature f; feature g; subset f subsets g; }", "kerml")
    msgs = [d.message for d in ex.diagnostics if d.code == "UNSUPPORTED_CONSTRUCT"]
    assert len(msgs) == 2 and "subclassification declaration" in msgs[0] and "subsetting declaration" in msgs[1]
    assert {e.name for e in ex.elements} == {"K", "A", "B", "f", "g"}  # nothing fabricated for the declarations


def test_variant_reference_is_reported(adapter):
    ex = _extract(adapter, "package P { part def A; part a : A; part def V { variation part v : A { variant a; } } }")
    assert any("Variant reference" in d.message for d in ex.diagnostics)


def test_nonunique_and_ordered_modifiers_2024(adapter):
    ex = _extract(adapter, "package P { attribute x[0..*] ordered nonunique : ScalarValues::Real; }")
    x = next(e for e in ex.elements if e.name == "x")
    assert x.modifiers.get("ordered") and x.modifiers.get("nonunique") and x.multiplicity["text"] == "[0..*]"


def test_connector_end_multiplicity_of_each_release(adapter):
    """2024-04.1 end multiplicity 'a.p [1]' is extracted unchanged; 2026-08 writes it in front of the end as a cross
    multiplicity '[1] a.p' (the 2024-04.1 form is a syntax error there). Runs under the stable and historical images."""
    if parser_release(adapter) == "2024-04.1":
        ex = _extract(adapter, "package P { part def A { port p; } part a : A; part b : A; "
                               "connection c connect a.p [1] to b.p; }")
        expected = {"text": "[1]"}
    else:
        ex = _extract(adapter, "package P { part def A { port p; } part a : A; part b : A; "
                               "connection c connect [1] a.p to b.p; }")
        expected = {"text": "[1]", "cross": True}
    c = next(e for e in ex.elements if e.name == "c")
    assert c.details["ends"][0]["multiplicity"] == expected and "multiplicity" not in c.details["ends"][1]


@requires_library
def test_library_extraction_diagnostics_are_kept(adapter):
    from sysml_ir.config import load_config
    load = load_standard_library(load_config().standard_library, adapter)
    unsupported = [d for d in load.extraction_diagnostics if d.code == "UNSUPPORTED_CONSTRUCT"]
    # KerML standalone relationship declarations of each official library release (reported, not represented)
    expected = {"2024-04": 7, "2026-08": 15}[load_config().standard_library.release]
    assert len(unsupported) == expected and all(d.file.startswith("sysml.library/Kernel Libraries/") for d in unsupported)


@requires_library
def test_prebuilt_seed_index_is_used_when_the_cache_is_stale(adapter, tmp_path, monkeypatch):
    from sysml_ir.config import load_config
    cfg = load_config().standard_library
    seed = tmp_path / "seed"
    cfg.cache_dir = seed
    monkeypatch.delenv(ENV_SEED_INDEX, raising=False)  # the Docker image sets it: build the seed from scratch here
    first = load_standard_library(cfg, adapter)
    assert first.info["cacheHits"] == 0
    stale = tmp_path / "stale-volume"
    stale.mkdir()
    (stale / "0000-unrelated.pickle").write_bytes(pickle.dumps(None))
    cfg.cache_dir = stale
    monkeypatch.setenv(ENV_SEED_INDEX, str(seed))
    again = load_standard_library(cfg, adapter)
    assert again.info["cacheHits"] == first.info["files"] and again.info["elements"] == first.info["elements"]
