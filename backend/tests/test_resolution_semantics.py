"""Name-resolution rules added in stabilization S1, each checked with a positive and a negative case.

Every expected target below was confirmed with the pinned SysML v2 Pilot (0.62.0) on the same model text (S1 oracle,
problems/stabilization-s1/harness/oracle). The rules are generic; none refers to an official example.
"""

from backend_support import index, rels, requires_library
from sysml_ir.config import load_config
from sysml_ir.pipeline import build_ir

pytestmark = requires_library


def model(adapter, tmp_path, text):
    (tmp_path / "m.sysml").write_text(text, encoding="utf-8")
    return build_ir(load_config(model_dir=str(tmp_path)), adapter)


def one(ir, rtype, source):
    found = rels(ir, rtype, source=source)
    assert len(found) == 1, found
    return found[0]


def resolution_codes(ir):
    return sorted(d["code"] for d in ir["diagnostics"] if d["stage"] == "resolution")


# --- implicit specialization (Family A) -------------------------------------------------------------------------

def test_definition_inherits_from_its_implicit_library_supertype(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        part def Car { item box :> boundingShapes; }
        attribute def Speed { attribute s :> boundingShapes; }
    }""")
    # part def -> Parts::Part -> Items::Item, which owns boundingShapes
    assert one(ir, "Subsetting", "P::Car::box")["target"] == "Items::Item::boundingShapes"
    # attribute def -> Base::DataValue has no such feature: still unresolved, nothing invented
    assert one(ir, "Subsetting", "P::Speed::s")["status"] == "unresolved"
    # the implicit supertype is used for lookup only: no relationship is fabricated
    assert not rels(ir, "Subclassification", source="P::Car")


def test_definition_with_explicit_non_conforming_general_still_gets_its_default_supertype(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        private import Objects::Body;
        item def Spatial :> Body { item :>> shape; }
    }""")
    # Objects::Body is a KerML structure that does not reach Items::Item; an item def still inherits 'shape'
    assert one(ir, "Redefinition", "P::Spatial::shape")["target"] == "Items::Item::shape"


def test_start_and_done_resolve_only_where_inherited(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        state def Modes { first start then off; state off; }
        action def Run { first start; then a; action a; then done; }
        attribute def Value { attribute v :> start; }
    }""")
    ends = {}  # owner of the succession -> element the 'start' end resolved to
    for r in ir["relationships"]:
        for side in ("source", "target"):
            if (r.get(f"{side}Ref") or {}).get("text") == "start" and r["type"] in ("Succession", "InitialSuccession"):
                assert r["status"] == "resolved", r
                ends.setdefault(r["owner"].split("::")[1], set()).add(r[side])
    # a state definition inherits the start that States::StateAction redefines, an action definition Action's
    assert ends == {"Modes": {"States::StateAction::start"}, "Run": {"Actions::Action::start"}}
    done = [r for r in rels(ir, "Succession") if (r.get("targetRef") or {}).get("text") == "done"]
    assert done and done[0]["target"] == "Actions::Action::done"
    # an attribute does not inherit start: not resolved globally
    assert one(ir, "Subsetting", "P::Value::v")["status"] == "unresolved"


# --- imports, aliases and visibility (Family E) -------------------------------------------------------------------

def test_membership_import_of_a_library_alias(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        private import ShapeItems::Box;
        part def Car { item b : Box { :>> length; } }
    }""")
    typing = one(ir, "FeatureTyping", "P::Car::b")
    assert typing["status"] == "resolved" and typing["target"] == "ShapeItems::RectangularCuboid"
    assert one(ir, "Redefinition", "P::Car::b::length")["target"] == "ShapeItems::RectangularCuboid::length"


def test_private_import_is_not_reexported(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package A { private import ShapeItems::Box; }
    package B { private import A::*; item y : Box; }""")
    assert one(ir, "FeatureTyping", "B::y")["status"] == "missing-import"


def test_import_target_visible_through_another_import(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package L { package Inner { enum def E { enum a; } } }
    package M { private import L::*; private import Inner::*; attribute v : E; }
    package N { private import Inner::*; attribute w : E; }""")
    assert one(ir, "FeatureTyping", "M::v")["target"] == "L::Inner::E"
    # without the import that makes Inner visible, the import itself fails and nothing is guessed
    assert next(r for r in rels(ir, "Import") if r["source"] == "N")["status"] in ("unresolved", "missing-import")
    assert one(ir, "FeatureTyping", "N::w")["status"] != "resolved"


def test_import_all_ignores_visibility(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P1 { part def A; }
    package P2 { private import P1::*; }
    package P4 { public import all P2::*; part z1 : A; }
    package P5 { public import P2::*; part z2 : A; }""")
    assert one(ir, "FeatureTyping", "P4::z1")["target"] == "P1::A"
    assert one(ir, "FeatureTyping", "P5::z2")["status"] == "missing-import"


# --- ambiguity and hiding (Family D) -------------------------------------------------------------------------------

def test_redefined_inherited_feature_is_not_an_ambiguity(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        part def V { attribute m; }
        part vv : V { attribute :>> m; }
        part x : V :> vv { attribute :>> m; }
    }""")
    # V::m and vv::m are both inherited, but vv::m redefines V::m: only vv::m is an inherited member
    assert one(ir, "Redefinition", "P::x::m")["target"] == "P::vv::m"


def test_unrelated_inherited_features_remain_ambiguous(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        part def A { attribute m; }
        part def B { attribute m; }
        part y : A, B { attribute :>> m; }
    }""")
    r = one(ir, "Redefinition", "P::y::m")
    # the Pilot links the first candidate in its scope order without a diagnostic; the viewer does not choose
    assert r["status"] == "ambiguous" and set(r["candidates"]) == {"P::A::m", "P::B::m"}


def test_feature_redefined_by_an_owned_feature_is_not_inherited(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package U { action act; }
    package P {
        private import U::*;
        part def D { action act; }
        part d : D { perform act :>> D::act; }
    }""")
    perform = next(e for e in ir["elements"] if e["kind"] == "PerformActionUsage")
    # D::act is redefined by the perform usage itself, so the unqualified 'act' is the imported U::act
    assert one(ir, "ReferenceSubsetting", perform["id"])["target"] == "U::act"


# --- scopes (Family C) ---------------------------------------------------------------------------------------------

def test_portion_sees_the_features_of_its_occurrence(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        action t;
        part def S { action t; }
        part s : S { timeslice ts { perform action :>> t; } }
    }""")
    perform = next(e for e in ir["elements"] if e["kind"] == "PerformActionUsage")
    assert one(ir, "Redefinition", perform["id"])["target"] == "P::S::t"


def test_perform_usage_is_named_by_the_performed_action(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        action act;
        part ctx { perform act; }
        part ctx2 :> ctx { perform action :>> act; }
    }""")
    els = index(ir)
    performed = els["P::ctx::@PerformActionUsage[1]"]  # the id stays anonymous (stable)
    assert performed["details"]["effectiveName"] == "act"
    redef = [r for r in rels(ir, "Redefinition") if r["source"].startswith("P::ctx2::")][0]
    assert redef["target"] == "P::ctx::@PerformActionUsage[1]"


def test_verify_usage_does_not_resolve_to_itself(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        requirement r;
        verification def V { objective { verify r; } }
    }""")
    assert rels(ir, "Verify")[0]["target"] == "P::r"


# --- feature chains (Family B) -------------------------------------------------------------------------------------

def test_chain_through_a_message_reaches_its_library_feature(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        occurrence def O { event occurrence e; }
        part s {
            occurrence a : O; occurrence b : O;
            message m from a.e to b.e;
            ref occurrence x :> m.sourceEvent;
        }
    }""")
    r = one(ir, "Subsetting", "P::s::x")
    assert r["status"] == "resolved" and r["targetPath"][0] == "P::s::m"
    assert r["target"] == "Flows::Message::sourceEvent"


def test_chain_member_that_does_not_exist_is_still_partial(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        part def W { attribute w; }
        part s { part a : W; ref attribute x :> a.nothere; }
    }""")
    assert one(ir, "Subsetting", "P::s::x")["status"] == "partial"


def test_connector_ends_are_not_captured_by_library_link_features(adapter, tmp_path):
    ir = model(adapter, tmp_path, """package P {
        part def T { port source; port target; }
        part s : T { connect source to target; }
    }""")
    conn = rels(ir, "Connection")[0]
    assert conn["status"] == "resolved"
    assert (conn["source"], conn["target"]) == ("P::T::source", "P::T::target")
    assert resolution_codes(ir) == []
