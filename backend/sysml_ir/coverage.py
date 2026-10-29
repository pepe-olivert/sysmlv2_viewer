"""How the extractor handles every element-producing grammar rule.

``grammar_coverage/<release>.json`` lists, for each supported grammar release, the rules whose parse-tree node is
one contained model element. The lists are derived from the official Pilot grammars (parser/generator,
``generate.py producers``), not written by hand. Every listed rule must be either extracted as an element (the
rule tables and handlers of ``extractor.py``) or classified in ``NOT_ELEMENT`` below. A rule that is neither is a
silent extraction loss; ``unclassified()`` finds it and the tests fail.

Categories of ``NOT_ELEMENT``:
  detail        kept as data of the owning element or relationship (ends, multiplicities, payloads, parameters)
  relationship  recorded as an IR relationship, not as an element (successions, transitions)
  reference     a reference as written (feature chains); resolved, not an element of its own
  expression    expression internals; the owner keeps the source text where it uses one
  implicit      no source text of its own (``Empty*``, ``LifeClass``, the root namespace)
  unsupported   relevant but not represented: the extractor reports ``UNSUPPORTED_CONSTRUCT`` at each occurrence
"""

from __future__ import annotations

import json
from pathlib import Path

from .extractor import (DEFINITION_RULES, KERML_UNSUPPORTED_RULES, PACKAGE_RULES, UNSUPPORTED_RULES, USAGE_RULES)

COVERAGE_DIR = Path(__file__).resolve().parent / "grammar_coverage"
RELEASES = ("2024-04.1", "2026-08")

# rules turned into elements by a dedicated handler instead of the rule tables
HANDLED_ELEMENTS = {
    "ruleDependency": "on_dependency (Dependency element + relationships)",
    "ruleComment": "on_comment (attached to the owner, or Annotation relationships)",
    "ruleDocumentation": "on_doc (attached to the owner)",
    "ruleStateActionUsage": "on_state_action (entry/do/exit ActionUsage)",
}

NOT_ELEMENT = {
    # ends, multiplicities, payloads, parameters
    "ruleConnectorEnd": ("detail", "connector/binding/succession end: details.ends + the connector relationship"),
    "ruleInterfaceEnd": ("detail", "interface end: details.ends + the Interface relationship"),
    "ruleFlowEnd": ("detail", "flow end: details.ends + the Flow relationship"),
    "ruleFlowFeature": ("detail", "redefined feature of a flow end, part of the end reference"),
    "ruleItemFlowEnd": ("detail", "KerML 2024-04.1 flow end (KerML flows are extracted without ends, as before)"),
    "ruleItemFlowFeature": ("detail", "KerML 2024-04.1 flow end feature"),
    "ruleMessageEvent": ("detail", "message end: details.ends + the Message relationship"),
    "ruleEmptySourceEnd": ("implicit", "implicit source end of a target succession"),
    "ruleEmptyTargetEnd": ("implicit", "implicit target end"),
    "ruleMultiplicitySourceEnd": ("detail", "source end of a 'first [n]' succession"),
    "ruleMultiplicityRange": ("detail", "element.multiplicity of the owner"),
    "ruleOwnedMultiplicityRange": ("detail", "KerML: element.multiplicity of the owner"),
    "ruleOwnedCrossMultiplicity": ("detail", "2026-08 cross multiplicity of a connector end: details.ends[].multiplicity (cross)"),
    "ruleOwnedCrossingMultiplicity": ("detail", "KerML 2026-08 cross multiplicity of a connector end"),
    "ruleEmptyMultiplicity": ("implicit", "2026-08 placeholder multiplicity of 'individual' definitions"),
    "ruleItemFeature": ("detail", "2024-04.1 payload of a flow/message: details.payload + PayloadTyping"),
    "rulePayloadFeature": ("detail", "2026-08 payload of a flow/message: details.payload + PayloadTyping"),
    "rulePayloadParameter": ("detail", "payload of an accept node (partially extracted node, UNSUPPORTED_DETAIL)"),
    "ruleNodeParameter": ("detail", "parameter of an action node (partially extracted node, UNSUPPORTED_DETAIL)"),
    "ruleActionBodyParameter": ("detail", "branch body of if/while/for nodes (partially extracted node)"),
    "ruleForVariableDeclaration": ("detail", "loop variable of a for node (partially extracted node)"),
    "ruleTargetParameter": ("detail", "assignment target of an assignment node (partially extracted node)"),
    "ruleTargetFeature": ("detail", "assignment target feature (partially extracted node)"),
    "ruleSatisfactionParameter": ("detail", "subject of a satisfy: Satisfy relationship source"),
    "ruleTriggerAction": ("detail", "transition trigger: Transition relationship attribute"),
    "ruleEffectBehaviorUsage": ("detail", "transition effect: Transition relationship attribute"),
    "rulePrefixMetadataUsage": ("detail", "prefix metadata (#M): metadataKeywords; rulePrefixMetadataAnnotation reported"),
    "rulePrefixMetadataFeature": ("detail", "KerML prefix metadata (#M)"),
    "ruleMetadataBodyFeature": ("detail", "KerML feature inside a metadata body; the metadata feature itself is reported"),
    "ruleConjugatedPortDefinition": ("implicit", "the implicit '~' conjugated port definition of a port definition"),
    # relationships
    "ruleTransitionSuccession": ("relationship", "target of a Transition relationship"),
    "ruleGuardedSuccession": ("relationship", "Succession relationship (first ... if ... then)"),
    "ruleGuardedTargetSuccession": ("relationship", "Succession relationship (if ... then)"),
    "ruleActionTargetSuccession": ("relationship", "Succession relationship (then ...)"),
    "ruleEmptySuccession": ("relationship", "Succession relationship of a body item ('then' before an item)"),
    # references
    "ruleOwnedFeatureChain": ("reference", "feature chain of a reference (Ref.chain)"),
    "ruleFeatureChainPrefix": ("reference", "feature chain prefix of a flow end reference"),
    "ruleTypeReference": ("reference", "type reference inside an expression"),
    # expressions
    **{r: ("expression", "expression internals (owner keeps the source text where it uses one)") for r in (
        "ruleArgument", "ruleArgumentExpression", "ruleConditionalExpression", "ruleEqualityExpression",
        "ruleExpressionBody", "ruleFeatureReferenceExpression", "ruleFunctionReference", "ruleImpliesExpression",
        "ruleLiteralBoolean", "ruleLiteralInfinity", "ruleLiteralInteger", "ruleLiteralReal", "ruleLiteralString",
        "ruleNamedArgument", "ruleOrExpression", "ruleXorExpression", "ruleOwnedExpressionReference",
        "ruleSatisfactionReferenceExpression", "ruleTargetExpression", "ruleTriggerExpression",
        "ruleConstructorResult")},
    # implicit
    "ruleEmptyFeature": ("implicit", "no source text (Xtext {Feature})"),
    "ruleEmptyUsage": ("implicit", "no source text (Xtext {ReferenceUsage})"),
    "ruleLifeClass": ("implicit", "2024-04.1 implicit life class of an individual definition"),
    "ruleRootNamespace": ("implicit", "the file's root namespace (its members are the IR roots)"),
    # relevant, not represented: reported at every occurrence
    "ruleFilterPackage": ("unsupported", "filtered import: UNSUPPORTED_CONSTRUCT"),
    "ruleTextualRepresentation": ("unsupported", "rep/language: UNSUPPORTED_CONSTRUCT"),
    "ruleViewRenderingUsage": ("unsupported", "view render: UNSUPPORTED_CONSTRUCT via ruleViewRenderingMember"),
    "ruleVariantReference": ("unsupported", "variant reference ('variant x;'): UNSUPPORTED_CONSTRUCT"),
    "ruleSpecialization": ("unsupported", "KerML standalone 'specialization ... subtype ...' declaration"),
    "ruleSubclassification": ("unsupported", "KerML standalone 'subclassifier ... specializes ...' declaration"),
    "ruleFeatureTyping": ("unsupported", "KerML standalone 'typing ... typed by ...' declaration (SysML ruleFeatureTyping is ordinary typing)"),
    "ruleSubsetting": ("unsupported", "KerML standalone 'subset ... subsets ...' declaration"),
    "ruleRedefinition": ("unsupported", "KerML standalone 'redefinition ... redefines ...' declaration"),
    "ruleConjugation": ("unsupported", "KerML standalone 'conjugate ... conjugates ...' declaration"),
    "ruleDisjoining": ("unsupported", "KerML standalone 'disjoint ... from ...' declaration"),
    "ruleFeatureInverting": ("unsupported", "KerML standalone 'inverse ... of ...' declaration"),
    "ruleTypeFeaturing": ("unsupported", "KerML standalone 'featuring ... by ...' declaration"),
    "ruleMultiplicitySubset": ("unsupported", "KerML 'multiplicity m subsets ...' declaration"),
    "ruleMetadataFeature": ("unsupported", "KerML metadata feature ('metadata M;', '@M')"),
}
CATEGORIES = {"detail", "relationship", "reference", "expression", "implicit", "unsupported"}


def load_producers(release: str) -> dict:
    return json.loads((COVERAGE_DIR / f"{release}.json").read_text(encoding="utf-8"))


def handling(rule: str, dialect: str) -> tuple[str, str]:
    """(category, explanation) of an element-producing rule; category 'UNCLASSIFIED' is a silent loss."""
    if rule in PACKAGE_RULES or rule in DEFINITION_RULES or rule in USAGE_RULES:
        kind = PACKAGE_RULES.get(rule) or DEFINITION_RULES.get(rule) or USAGE_RULES.get(rule)
        return "element", f"extracted as {kind}"
    if rule in HANDLED_ELEMENTS:
        return "element", HANDLED_ELEMENTS[rule]
    if rule in NOT_ELEMENT:
        category, note = NOT_ELEMENT[rule]
        if category == "unsupported":
            reported = rule in UNSUPPORTED_RULES or (dialect == "kerml" and rule in KERML_UNSUPPORTED_RULES) or (
                rule == "ruleViewRenderingUsage" and "ruleViewRenderingMember" in UNSUPPORTED_RULES)
            if not reported:
                return "UNCLASSIFIED", f"declared unsupported but no diagnostic is emitted: {note}"
        return category, note
    return "UNCLASSIFIED", "element-producing rule the extractor neither extracts nor classifies (silent loss)"


def report(release: str) -> dict:
    """Per dialect: rule -> (category, note), plus the unclassified rules."""
    doc = load_producers(release)
    out = {"release": release, "source": doc["source"], "dialects": {}, "unclassified": []}
    for dialect, rules in doc["producers"].items():
        rows = {r: handling(r, dialect) for r in rules}
        out["dialects"][dialect] = rows
        out["unclassified"] += [f"{dialect}:{r}" for r, (c, _) in rows.items() if c == "UNCLASSIFIED"]
    return out


def unclassified(release: str) -> list[str]:
    return report(release)["unclassified"]
