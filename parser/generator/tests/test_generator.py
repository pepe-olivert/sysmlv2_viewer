"""Tests of the ANTLR 4 grammar generator.

Unit tests need nothing but Python. Tests marked ``requires_inputs`` need the pinned grammar sources of both
supported releases, the pinned ANTLR jar and java (all present in the backend Docker image, GRAMMARGEN_WORK).
"""

import copy
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from generator_support import DATA, GENERATOR, JAR, REPO, requires_inputs, sources

from grammargen import build, emit
from grammargen.compat import run_worker
from grammargen.convert import ConversionError, convert
from grammargen.grammar import (Action, GrammarSyntaxError, Literal, Not, Range, RuleRef, SubBlock, SynPred,
                                      TokenRef, parse_grammar)
from grammargen.patches import PatchError, apply_patch, load_patch
from grammargen.sources import (SourceError, hidden_terminals, load_release, verify_sources,
                                      xtext_declaration)

PATCH = "P-0001-SL_NOTE-excludes-ML_NOTE"

# A miniature Xtext-generated ANTLR 3 grammar with every construct the converter handles.
MINI = r"""
grammar InternalMini;
options { superClass=AbstractInternalAntlrParser; }
@parser::members {
    @Override
    protected String getFirstRuleName() { return "Root"; }
}
@rulecatch { catch (RecognitionException re) { recover(input,re); } }

// Entry rule entryRuleRoot
entryRuleRoot returns [EObject current=null]:
	{ newCompositeNode(grammarAccess.getRootRule()); }
	iv_ruleRoot=ruleRoot
	{ $current=$iv_ruleRoot.current; }
	EOF;

// Rule Root
ruleRoot returns [EObject current=null]
@init { enterRule(); }
@after { leaveRule(); }:
	(
		( { $current = forceCreateModelElement(grammarAccess.getRootAccess().getRootAction_0(), $current); } )
		(
			{ newCompositeNode(grammarAccess.getRootAccess().getItemParserRuleCall_1()); }
			lv_item_1_0=ruleItem[$current]
			{ add($current, "item", lv_item_1_0, "Mini.Item"); afterParserOrEnumRuleCall(); }
		)*
	)
;

// Entry rule entryRuleItem
entryRuleItem returns [EObject current=null]:
	{ newCompositeNode(grammarAccess.getItemRule()); }
	iv_ruleItem=ruleItem
	{ $current=$iv_ruleItem.current; }
	EOF;

// Rule Item
ruleItem[EObject in_current] returns [EObject current=in_current]
@init { enterRule(); }
@after { leaveRule(); }:
	(
		(
			otherlv_0='item'
			{ newLeafNode(otherlv_0, grammarAccess.getItemAccess().getItemKeyword_0_0()); }
			(
				(':' | 'of')=>
				this_Name_1=ruleName
			)?
			otherlv_2=';'
		)
		|
		(
			( { $current = forceCreateModelElement(null, $current); } )
			( 'null' | '(' ')' )
		)
		|
		ruleEmpty
	)
;

// Rule Empty
ruleEmpty returns [EObject current=null]:
	( { $current = forceCreateModelElement(grammarAccess.getEmptyAccess().getEmptyAction(), $current); } )
;

// Rule Name
ruleName returns [AntlrDatatypeRuleToken current=new AntlrDatatypeRuleToken()]:
	this_ID_0=RULE_ID { $current.merge(this_ID_0); }
;

RULE_ID : ('a'..'z'|'A'..'Z'|'_') ('a'..'z'|'A'..'Z'|'_'|'0'..'9')*;

RULE_ML_NOTE : '//*' ( options {greedy=false;} : . )*'*/';

RULE_SL_NOTE : '//' (~(('\n'|'\r')) ~(('\n'|'\r'))*)? ('\r'? '\n')?;

RULE_WS : (' '|'\t'|'\r'|'\n')+;
"""

MINI_EXPECTED = r"""grammar Mini;

entryRuleRoot: ruleRoot EOF;

ruleRoot: ruleItem*;

ruleItem:
  'item' ruleName? ';' #ruleItem1
  | ('null' | '(' ')') #ruleItem2
  | ruleEmpty #ruleItem3;

ruleEmpty: ;

ruleName: RULE_ID;

RULE_ID: ('a'..'z' | 'A'..'Z' | '_') ('a'..'z' | 'A'..'Z' | '_' | '0'..'9')*;

RULE_ML_NOTE: '//*' .*? '*/' -> channel(HIDDEN);

RULE_SL_NOTE: '//' (~('\n' | '\r') ~('\n' | '\r')*)? ('\r'? '\n')? -> channel(HIDDEN);

RULE_WS: (' ' | '\t' | '\r' | '\n')+ -> channel(HIDDEN);
"""


def mini(text: str = MINI, name: str = "Mini"):
    return convert(parse_grammar(text), name, ["WS", "ML_NOTE", "SL_NOTE"])


# -- grammar reader ------------------------------------------------------------------------------------------------------

def test_reader_builds_structured_ast():
    g = parse_grammar(MINI)
    assert g.name == "InternalMini" and g.options == {"superClass": "AbstractInternalAntlrParser"}
    item = g.rule("ruleItem")
    assert item.args == "EObject in_current" and set(item.actions) == {"init", "after"}
    first_alt = item.block.alts[0].elements[0].block.alts[0].elements[0].block.alts[0].elements
    assert isinstance(first_alt[0], Literal) and first_alt[0].label == "otherlv_0"
    assert isinstance(first_alt[1], Action)
    pred_group = first_alt[2]
    assert isinstance(pred_group, SubBlock) and pred_group.suffix == "?"
    assert isinstance(pred_group.block.alts[0].elements[0], SynPred)
    sl = g.rule("RULE_SL_NOTE")
    assert isinstance(sl.block.alts[0].elements[1].block.alts[0].elements[0], Not)
    assert isinstance(g.rule("RULE_ID").block.alts[0].elements[0].block.alts[0].elements[0], Range)


@pytest.mark.parametrize("text, message", [
    ("grammar G; r : 'a' ", "expected ';'"),
    ("grammar G; tokens { A; } r : 'a';", "tokens"),
    ("grammar G; r : 'a'; r : 'b';", "duplicate rule"),
    ("grammar G; r : 'a' # lbl ;", "alternative label"),
    ("grammar G; r : 'unterminated ;", "unterminated literal"),
    ("grammar G; r : x=( 'a' )=> 'b' ;", "label on an action or predicate"),
])
def test_reader_rejects_unsupported_or_malformed_input(text, message):
    with pytest.raises(GrammarSyntaxError, match=message):
        parse_grammar(text)


# -- conversion --------------------------------------------------------------------------------------------------------

def test_conversion_of_every_supported_construct():
    out, report = mini()
    assert emit.grammar(out, []) == MINI_EXPECTED
    r = report.as_dict()
    assert r["entryRule"] == "entryRuleRoot" and r["removedEntryRules"] == 1
    assert r["removedSyntacticPredicates"] == 1 and r["syntacticPredicatesByRule"] == {"ruleItem": 1}
    assert r["nongreedyBlocks"] == 1 and r["emptyRules"] == ["ruleEmpty"]
    assert r["hiddenTerminals"] == ["RULE_ML_NOTE", "RULE_SL_NOTE", "RULE_WS"]
    assert r["removedLabels"] >= 4 and r["removedActions"] >= 8 and r["removedRuleArguments"] == 1


def test_conversion_is_deterministic():
    assert emit.grammar(mini()[0], ["h"]) == emit.grammar(mini()[0], ["h"])


@pytest.mark.parametrize("mutate, message", [
    (lambda t: t.replace("(':' | 'of')=>", "{ input.LT(1) != null }?=>"), "semantic predicate"),
    (lambda t: t.replace("options {greedy=false;}", "options {k=2;}"), "unsupported block options"),
    (lambda t: t.replace("superClass=AbstractInternalAntlrParser;", "superClass=X; backtrack=true;"),
     "unsupported grammar options"),
    (lambda t: t.replace("iv_ruleItem=ruleItem\n", "iv_ruleItem=ruleName\n"), "is not an Xtext entry rule"),
    (lambda t: t.replace("this_Name_1=ruleName", "this_Name_1=ruleNome"), "undefined rule ruleNome"),
    (lambda t: t.replace('return "Root";', 'return "Rot";'), "entry rule entryRuleRot"),
    (lambda t: t.replace("getFirstRuleName", "getOtherName"), "getFirstRuleName"),
    (lambda t: t.replace("this_ID_0=RULE_ID", "this_ID_0=RULE_IDENT"), "undefined token RULE_IDENT"),
    (lambda t: t.replace("'item'", "'it\\qem'"), "unsupported escape"),
])
def test_conversion_fails_on_unknown_or_unsupported_constructs(mutate, message):
    with pytest.raises(ConversionError, match=message):
        mini(mutate(MINI))


def test_hidden_terminal_must_exist():
    with pytest.raises(ConversionError, match="hidden terminals not defined"):
        convert(parse_grammar(MINI), "Mini", ["WS", "COMMENT"])


def test_xtext_declarations_and_hidden_inheritance():
    base = xtext_declaration("/* c */\ngrammar a.b.Expr hidden(WS, ML_NOTE, SL_NOTE)\nimport 'x'\n")
    child = xtext_declaration("grammar a.b.Lang with a.b.Expr\n")
    assert base["hidden"] == ["WS", "ML_NOTE", "SL_NOTE"] and child == {"name": "a.b.Lang", "with": ["a.b.Expr"], "hidden": None}
    assert hidden_terminals("a.b.Lang", {"a.b.Expr": base, "a.b.Lang": child}) == ["WS", "ML_NOTE", "SL_NOTE"]
    with pytest.raises(SourceError, match="rule-level hidden"):
        xtext_declaration("grammar a.b.X hidden(WS)\nR hidden(): 'r';\n")
    with pytest.raises(SourceError, match="not among the pinned sources"):
        hidden_terminals("a.b.Other", {"a.b.Lang": child})


# -- patches -----------------------------------------------------------------------------------------------------------

def test_patch_definition_is_complete_and_reviewed():
    p = load_patch(PATCH)
    assert p["sourceReleases"] == ["2024-04.1", "2026-08"]
    assert {r["release"] for r in p["reviews"]} == set(p["sourceReleases"])
    for test in p["tests"]:
        assert test.split("::")[1] in Path(__file__).read_text(encoding="utf-8")


def test_patch_applies_to_the_expected_upstream_rule():
    assert not apply_patch(mini()[0], load_patch(PATCH), "2024-04.1")["applied"]  # grammar not targeted
    out, _ = mini(name="SysMLv2")
    rec = apply_patch(out, load_patch(PATCH), "2024-04.1")
    assert rec["applied"] and rec["after"].startswith("'//' (~('*' | '\\n' | '\\r')")


def test_patch_rejects_changed_upstream_rule():
    out, _ = mini(MINI.replace("('\\r'? '\\n')?;", "('\\r'? '\\n');"), name="KerMLv2")
    with pytest.raises(PatchError, match="differs from the expected upstream form"):
        apply_patch(out, load_patch(PATCH), "2024-04.1")


def test_patch_requires_review_for_each_release():
    out, _ = mini(name="SysMLv2")
    with pytest.raises(PatchError, match="not declared for source release 2099-01"):
        apply_patch(out, load_patch(PATCH), "2099-01")


# -- pinned inputs -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("release", ["2024-04.1", "2026-08"])
def test_release_definitions_are_immutably_pinned(release):
    cfg = load_release(release)
    assert re.fullmatch(r"[0-9a-f]{40}", cfg["pilot"]["commit"])
    assert all(re.fullmatch(r"[0-9a-f]{64}", m["sha256"]) for m in cfg["sources"].values())
    assert {m["role"] for m in cfg["sources"].values()} == {"antlr3", "xtext", "license"}
    assert re.fullmatch(r"[0-9a-f]{64}", cfg["antlr"]["jarSha256"]) and "4.13.2" in cfg["antlr"]["jarUrl"]
    assert cfg["antlr"]["pythonRuntime"] == "antlr4-python3-runtime==4.13.2"
    assert len(cfg["expectedArtifacts"]) == 19 and cfg["patches"] == [PATCH]
    assert build.tree_sha256(cfg["expectedArtifacts"]) == cfg["expectedArtifactTreeSha256"]


def test_source_verification_detects_tampering(tmp_path):
    cfg = load_release("2024-04.1")
    for rel_path in cfg["sources"]:
        (tmp_path / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel_path).write_text("not the pinned file", encoding="utf-8")
    res = verify_sources(cfg, tmp_path)
    assert not res["ok"] and len(res["problems"]) == len(cfg["sources"])
    (tmp_path / next(iter(cfg["sources"]))).unlink()
    assert any(p.startswith("missing") for p in verify_sources(cfg, tmp_path)["problems"])


def _fake_inputs(tmp_path, grammar_text: str):
    """A self-consistent release definition whose sources are MINI-style grammars (no network, no java)."""
    src = tmp_path / "src"
    files = {"g/InternalMini.g": grammar_text, "x/Mini.xtext": "grammar t.Mini hidden(WS, ML_NOTE, SL_NOTE)\n"}
    for rel_path, text in files.items():
        (src / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (src / rel_path).write_text(text, encoding="utf-8")
    jar = tmp_path / "antlr.jar"
    jar.write_bytes(b"not really a jar")
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    cfg = {"release": "2024-04.1", "pilot": {"repository": "r", "tag": "t", "commit": "0" * 40, "license": "l"},
           "sources": {"g/InternalMini.g": {"role": "antlr3", "sha256": sha(src / "g/InternalMini.g")},
                       "x/Mini.xtext": {"role": "xtext", "sha256": sha(src / "x/Mini.xtext")}},
           "grammars": [{"name": "SysMLv2", "dialect": "sysml", "source": "g/InternalMini.g", "xtext": "t.Mini"}],
           "patches": [PATCH], "antlr": {"version": "4.13.2", "jarSha256": sha(jar), "pythonRuntime": "x==1"}}
    return cfg, src, jar


def test_failed_generation_leaves_no_parser_behind(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "_antlr_version", lambda java, jar: "4.13.2")
    cfg, src, jar = _fake_inputs(tmp_path, MINI.replace("(':' | 'of')=>", "{ true }?=>"))
    out = tmp_path / "out"
    with pytest.raises(build.GenerationError) as e:
        build.generate(cfg, src, jar, out, log=lambda *_: None)
    assert e.value.code == build.CONVERSION_FAILED and e.value.stage == "convert:SysMLv2"
    assert not out.exists()
    failure = json.loads((tmp_path / "out.FAILED.json").read_text(encoding="utf-8"))
    assert failure["status"] == "FAILED" and "semantic predicate" in failure["error"]
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".out.")]  # temporary build dir removed


def test_dependency_mismatches_are_detected(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "_antlr_version", lambda java, jar: "4.13.1")
    cfg, src, jar = _fake_inputs(tmp_path, MINI)
    with pytest.raises(build.GenerationError, match="reports '4.13.1'"):
        build.generate(cfg, src, jar, tmp_path / "o1", log=lambda *_: None)
    bad = copy.deepcopy(cfg)
    bad["antlr"]["jarSha256"] = "0" * 64
    with pytest.raises(build.GenerationError, match="does not match the pinned ANTLR jar"):
        build.generate(bad, src, jar, tmp_path / "o2", log=lambda *_: None)
    (src / "g/InternalMini.g").write_text(MINI + "\n", encoding="utf-8")
    with pytest.raises(build.GenerationError, match="sha256 mismatch"):
        build.generate(cfg, src, jar, tmp_path / "o3", log=lambda *_: None)


def test_existing_output_is_never_overwritten(tmp_path):
    cfg, src, jar = _fake_inputs(tmp_path, MINI)
    (tmp_path / "out").mkdir()
    with pytest.raises(build.GenerationError, match="already exists"):
        build.generate(cfg, src, jar, tmp_path / "out", log=lambda *_: None)


def test_runtime_mismatch_is_reported(tmp_path):
    manifest = {"interface": {"modules": {}, "dialects": {}, "entryRule": "entryRuleRootNamespace"},
                "antlr": {"pythonRuntime": "antlr4-python3-runtime==0.0.1"}}
    (tmp_path / build.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    assert any("generated for 0.0.1" in p for p in build.check_interface(tmp_path, manifest))


# -- generation from the pinned official sources ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    if not JAR.is_file():
        pytest.skip("pinned inputs not available")
    out = {}
    for release in ("2024-04.1", "2026-08"):
        root = tmp_path_factory.mktemp(release) / "parser"
        build.generate(load_release(release), sources(release), JAR, root, log=lambda *_: None)
        out[release] = root
    return out


def _parse(root: Path, files):
    return run_worker(root, [Path(f) for f in files])


@requires_inputs
@pytest.mark.parametrize("release", ["2024-04.1", "2026-08"])
def test_generation_reproduces_pinned_artifacts(generated, release):
    root = generated[release]
    manifest = json.loads((root / build.MANIFEST).read_text(encoding="utf-8"))
    assert manifest["reproducibility"]["status"] == "REPRODUCED"
    assert build.verify_output(root, load_release(release), check_import=True) == []
    assert manifest["provider"]["kind"] == "generated" and "Not an OMG or Pilot artifact" in manifest["$comment"]
    report = json.loads((root / build.REPORT).read_text(encoding="utf-8"))
    assert all(not s.get("messages") for s in report["stages"] if s["name"].startswith("antlr:"))  # zero warnings


@requires_inputs
def test_verify_detects_modified_generated_file(generated, tmp_path):
    import shutil
    copy_root = tmp_path / "p"
    shutil.copytree(generated["2024-04.1"], copy_root)
    f = copy_root / "sysml_parser/SysMLv2/SysMLv2Parser.py"
    f.write_text(f.read_text(encoding="utf-8") + "#x\n", encoding="utf-8")
    (copy_root / "extra.py").write_text("", encoding="utf-8")
    problems = build.verify_output(copy_root, load_release("2024-04.1"))
    assert any("sha256 mismatch" in p for p in problems) and any("not in the manifest" in p for p in problems)


@requires_inputs
@pytest.mark.parametrize("release", ["2024-04.1", "2026-08"])
def test_valid_and_invalid_sysml_and_kerml(generated, release):
    res = _parse(generated[release], [DATA / n for n in ("valid_minimal.sysml", "invalid_minimal.sysml",
                                                          "valid_minimal.kerml", "invalid_minimal.kerml")])
    by = {Path(k).name: v for k, v in res.items()}
    assert by["valid_minimal.sysml"]["errors"] == [] and by["valid_minimal.kerml"]["errors"] == []
    assert by["invalid_minimal.sysml"]["errors"] and by["invalid_minimal.kerml"]["errors"]
    assert by["valid_minimal.kerml"]["dialect"] == "kerml"
    assert "rulePartDefinition" in by["valid_minimal.sysml"]["rulesUsed"]
    assert "ruleClassifier" in by["valid_minimal.kerml"]["rulesUsed"]


@requires_inputs
def test_patch_sl_note_does_not_swallow_ml_note(generated, tmp_path):
    """'//* note */ part def Wheel;' on one line: Wheel must be parsed (the Pilot accepts and resolves it)."""
    res = run_worker(generated["2024-04.1"], [DATA / "ml_note_one_line.sysml"], keep_trees=True)
    entry = next(iter(res.values()))
    wheel_def = lambda tree: "3:47:Wheel" in tree  # the 'Wheel' declared after the note on line 3
    assert entry["errors"] == [] and wheel_def(entry["tree"])
    eof = next(iter(run_worker(generated["2024-04.1"], [DATA / "sl_note_at_eof.sysml"]).values()))
    assert eof["errors"] == []  # Pilot-consistent: a bare '//' at end of file is accepted
    # without the patch, ANTLR 4's longest match makes SL_NOTE swallow the rest of the line
    cfg = load_release("2024-04.1")
    cfg["patches"], cfg["expectedArtifacts"] = [], None
    unpatched = tmp_path / "unpatched"
    build.generate(cfg, sources("2024-04.1"), JAR, unpatched, log=lambda *_: None)
    raw = next(iter(run_worker(unpatched, [DATA / "ml_note_one_line.sysml"], keep_trees=True).values()))
    assert not wheel_def(raw["tree"])


@requires_inputs
def test_rule_names_cover_the_extractor_and_entry_rule(generated):
    text = "".join((REPO / f).read_text(encoding="utf-8") for f in (
        "backend/sysml_ir/extractor.py", "backend/sysml_ir/resolution.py"))
    used = set(re.findall(r'"(rule[A-Z]\w*)"', text))
    names = {}
    for release in ("2024-04.1", "2026-08"):
        names[release] = set()
        for g in ("SysMLv2", "KerMLv2"):
            names[release] |= set(re.findall(r"^(rule\w+|entryRule\w+):", (generated[release] / f"sysml_parser/{g}/{g}.g4")
                                             .read_text(encoding="utf-8"), re.M))
        assert "entryRuleRootNamespace" in names[release]
    # every rule the extractor names exists in at least one supported release (no typos, no stale names)
    assert used <= names["2024-04.1"] | names["2026-08"], sorted(used - names["2024-04.1"] - names["2026-08"])
    assert "ruleFlowConnectionUsage" in used & names["2024-04.1"] and "ruleFlowUsage" in used & names["2026-08"]


def test_cli_reports_conversion_failure_exit_code(tmp_path):
    r = subprocess.run([sys.executable, "-B", str(GENERATOR / "generate.py"), "info", "--release", "1999-01"],
                       capture_output=True, text=True)
    assert r.returncode == build.TOOL_ERROR and "no release definition" in r.stderr


# -- element-producing rules (viewer coverage) -------------------------------------------------------------------------

PRODUCER_GRAMMAR = r"""
grammar InternalP;
ruleRootNamespace returns [EObject current=null]: ( lv_ownedRelatedElement_0_0=ruleElement )* ;
ruleElement returns [EObject current=null]: ( this_Part_0=rulePart | this_Item_1=ruleItem ) ;
rulePart returns [EObject current=null]: 'part' ( lv_ownedRelationship_1_0=ruleTyping )? ( this_Body_2=ruleBody[$current] ) ;
ruleItem returns [EObject current=null]: 'item' ( lv_ownedRelatedElement_1_0=ruleExpr )? ;
ruleTyping returns [EObject current=null]: ':' 'T' ;
ruleExpr returns [EObject current=null]: 'x' ;
ruleBody[EObject in_current] returns [EObject current=in_current]: ';' ;
"""


def test_producer_derivation_follows_dispatch_rules():
    from grammargen.elements import producer_rules
    prod = producer_rules(parse_grammar(PRODUCER_GRAMMAR))
    # ruleElement only dispatches; rulePart/ruleItem build objects; ruleTyping is a relationship (ownedRelationship),
    # ruleBody a fragment ([EObject in_current]); ruleExpr is an owned related element of ruleItem
    assert prod == {"ruleRootNamespace": ["<root>"], "rulePart": ["ruleRootNamespace"],
                    "ruleItem": ["ruleRootNamespace"], "ruleExpr": ["ruleItem"]}


@requires_inputs
@pytest.mark.parametrize("release", ["2024-04.1", "2026-08"])
def test_committed_producer_lists_match_the_pinned_sources(release):
    sys.path.insert(0, str(GENERATOR))
    import generate  # noqa: E402
    derived = generate.producers_document(load_release(release), sources(release))
    committed = json.loads((REPO / "backend/sysml_ir/grammar_coverage" / f"{release}.json")
                           .read_text(encoding="utf-8"))
    assert derived == committed
