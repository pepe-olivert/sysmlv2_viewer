"""Listener-based extraction of SysML v2 elements from validator parse trees.

The extractor subclasses the validator's generated ``SysMLv2Listener`` and is
driven by ANTLR's ``ParseTreeWalker``. Rule contexts are dispatched by grammar
rule name (``parser.ruleNames``), so labeled alternatives (``#ruleX1``) are
handled uniformly. Element details are read from the parse tree with bounded
searches that never descend into nested bodies, nested elements or expressions.

Only constructs listed in ``DEFINITION_RULES`` / ``USAGE_RULES`` and the handlers
below are turned into elements; other semantically relevant constructs are
reported as ``UNSUPPORTED_CONSTRUCT`` diagnostics instead of being dropped.

Grammar releases. The tables cover the Pilot grammars of SysML v2 2024-04.1
and 2026-08 (the release installed by toolchain/release.json). Entries marked ``# 2026-08`` name rules that only
exist in the 2026-08 grammar, so they never match a 2024-04.1 tree; where a shared rule
changed shape, the code reads both shapes and gives the 2024-04.1 result unchanged.
Element kinds follow the metamodel of the release that was parsed (2024-04.1
``FlowConnectionUsage`` is 2026-08 ``FlowUsage``); ``KIND_EQUIVALENTS`` records these
renames for cross-release comparison. ``RELEASE_RULES`` lists, per release, every
element-producing rule and how it is handled (tests check it against the grammars).
"""

from __future__ import annotations

from typing import Any, Iterable, Optional

from antlr4 import ParseTreeWalker
from antlr4.tree.Tree import ErrorNode, TerminalNode

from .model import Diagnostic, Element, Location, Ref, Relationship

# --------------------------------------------------------------------------
# Grammar rule tables
# --------------------------------------------------------------------------

PACKAGE_RULES = {"rulePackage": "Package", "ruleLibraryPackage": "LibraryPackage",
                 "ruleNamespace": "Namespace"}  # ruleNamespace: KerML only

DEFINITION_RULES = {
    "ruleAttributeDefinition": "AttributeDefinition",
    "ruleEnumerationDefinition": "EnumerationDefinition",
    "ruleOccurrenceDefinition": "OccurrenceDefinition",
    "ruleIndividualDefinition": "OccurrenceDefinition",
    "ruleItemDefinition": "ItemDefinition",
    "ruleMetadataDefinition": "MetadataDefinition",
    "rulePartDefinition": "PartDefinition",
    "ruleConnectionDefinition": "ConnectionDefinition",
    "ruleFlowConnectionDefinition": "FlowConnectionDefinition",
    "ruleInterfaceDefinition": "InterfaceDefinition",
    "ruleAllocationDefinition": "AllocationDefinition",
    "rulePortDefinition": "PortDefinition",
    "ruleActionDefinition": "ActionDefinition",
    "ruleCalculationDefinition": "CalculationDefinition",
    "ruleStateDefinition": "StateDefinition",
    "ruleConstraintDefinition": "ConstraintDefinition",
    "ruleRequirementDefinition": "RequirementDefinition",
    "ruleConcernDefinition": "ConcernDefinition",
    "ruleCaseDefinition": "CaseDefinition",
    "ruleAnalysisCaseDefinition": "AnalysisCaseDefinition",
    "ruleVerificationCaseDefinition": "VerificationCaseDefinition",
    "ruleUseCaseDefinition": "UseCaseDefinition",
    "ruleViewDefinition": "ViewDefinition",
    "ruleViewpointDefinition": "ViewpointDefinition",
    "ruleRenderingDefinition": "RenderingDefinition",
    "ruleExtendedDefinition": "Definition",
    "ruleFlowDefinition": "FlowDefinition",  # 2026-08 (2024-04.1 ruleFlowConnectionDefinition)
}

# KerML (validator's KerMLv2 grammar), used for the .kerml standard library files.
# These rule names do not occur in the SysML grammar, so one dispatch table serves both.
KERML_DEFINITION_RULES = {
    "ruleType": "Type",
    "ruleClassifier": "Classifier",
    "ruleDataType": "DataType",
    "ruleClass": "Class",
    "ruleStructure": "Structure",
    "ruleAssociation": "Association",
    "ruleAssociationStructure": "AssociationStructure",
    "ruleBehavior": "Behavior",
    "ruleFunction": "Function",
    "rulePredicate": "Predicate",
    "ruleInteraction": "Interaction",
    "ruleMetaclass": "Metaclass",
}
KERML_USAGE_RULES = {
    "ruleFeature": "Feature",
    "ruleStep": "Step",
    "ruleExpression": "Expression",
    "ruleBooleanExpression": "BooleanExpression",
    "ruleInvariant": "Invariant",
    "ruleConnector": "Connector",
    "ruleBindingConnector": "BindingConnector",
    "ruleSuccession": "Succession",
    "ruleItemFlow": "ItemFlow",
    "ruleSuccessionItemFlow": "SuccessionItemFlow",
    "ruleFlow": "Flow",  # 2026-08 (2024-04.1 ruleItemFlow)
    "ruleSuccessionFlow": "SuccessionFlow",  # 2026-08 (2024-04.1 ruleSuccessionItemFlow)
    "ruleOwnedCrossingFeature": "Feature",  # 2026-08: crossing feature owned by an end feature ('end x [1] feature y')
}
DEFINITION_RULES.update(KERML_DEFINITION_RULES)

USAGE_RULES = {
    "ruleDefaultReferenceUsage": "ReferenceUsage",
    "ruleReferenceUsage": "ReferenceUsage",
    "ruleAttributeUsage": "AttributeUsage",
    "ruleEnumerationUsage": "EnumerationUsage",
    "ruleEnumeratedValue": "EnumeratedValue",
    "ruleOccurrenceUsage": "OccurrenceUsage",
    "ruleIndividualUsage": "OccurrenceUsage",
    "rulePortionUsage": "OccurrenceUsage",
    "ruleEventOccurrenceUsage": "EventOccurrenceUsage",
    "ruleItemUsage": "ItemUsage",
    "rulePartUsage": "PartUsage",
    "ruleViewUsage": "ViewUsage",
    "ruleRenderingUsage": "RenderingUsage",
    "rulePortUsage": "PortUsage",
    "ruleConnectionUsage": "ConnectionUsage",
    "ruleInterfaceUsage": "InterfaceUsage",
    "ruleAllocationUsage": "AllocationUsage",
    "ruleMessage": "Message",
    "ruleFlowConnectionUsage": "FlowConnectionUsage",
    "ruleSuccessionFlowConnectionUsage": "SuccessionFlowConnectionUsage",
    "ruleActionUsage": "ActionUsage",
    "ruleCalculationUsage": "CalculationUsage",
    "ruleStateUsage": "StateUsage",
    "ruleConstraintUsage": "ConstraintUsage",
    "ruleRequirementUsage": "RequirementUsage",
    "ruleConcernUsage": "ConcernUsage",
    "ruleCaseUsage": "CaseUsage",
    "ruleAnalysisCaseUsage": "AnalysisCaseUsage",
    "ruleVerificationCaseUsage": "VerificationCaseUsage",
    "ruleUseCaseUsage": "UseCaseUsage",
    "ruleViewpointUsage": "ViewpointUsage",
    "rulePerformActionUsage": "PerformActionUsage",
    "ruleExhibitStateUsage": "ExhibitStateUsage",
    "ruleIncludeUseCaseUsage": "IncludeUseCaseUsage",
    "ruleAssertConstraintUsage": "AssertConstraintUsage",
    "ruleSatisfyRequirementUsage": "SatisfyRequirementUsage",
    "ruleSubjectUsage": "SubjectUsage",
    "ruleActorUsage": "ActorUsage",
    "ruleStakeholderUsage": "StakeholderUsage",
    "ruleExtendedUsage": "Usage",
    "ruleDefaultInterfaceEnd": "InterfaceEnd",
    "ruleBindingConnectorAsUsage": "BindingConnectorAsUsage",
    "ruleSuccessionAsUsage": "SuccessionAsUsage",
    "ruleTransitionUsage": "TransitionUsage",
    "ruleTargetTransitionUsage": "TransitionUsage",
    "ruleRequirementVerificationUsage": "RequirementVerificationUsage",
    "ruleRequirementConstraintUsage": "RequirementConstraintUsage",
    "ruleFramedConcernUsage": "FramedConcernUsage",
    "ruleObjectiveRequirementUsage": "ObjectiveRequirementUsage",
    "ruleSendNode": "SendActionUsage",
    "ruleAcceptNode": "AcceptActionUsage",
    "ruleAssignmentNode": "AssignmentActionUsage",
    "ruleIfNode": "IfActionUsage",
    "ruleWhileLoopNode": "WhileLoopActionUsage",
    "ruleForLoopNode": "ForLoopActionUsage",
    "ruleMergeNode": "MergeNode",
    "ruleDecisionNode": "DecisionNode",
    "ruleJoinNode": "JoinNode",
    "ruleForkNode": "ForkNode",
    "ruleMetadataUsage": "MetadataUsage",
    "ruleMetadataBodyUsage": "ReferenceUsage",
    "ruleFlowUsage": "FlowUsage",  # 2026-08 (2024-04.1 ruleFlowConnectionUsage)
    "ruleSuccessionFlowUsage": "SuccessionFlowUsage",  # 2026-08 (2024-04.1 ruleSuccessionFlowConnectionUsage)
    "ruleTerminateNode": "TerminateActionUsage",  # 2026-08
    "ruleOwnedCrossFeature": "ReferenceUsage",  # 2026-08: cross feature owned by an end usage ('end x [1] item y')
}

USAGE_RULES.update(KERML_USAGE_RULES)

# Usages whose type is implied by the construct but whose details beyond
# name/typing (payloads, conditions, assignments) are not interpreted.
PARTIAL_DETAIL_RULES = {
    "ruleSendNode", "ruleAcceptNode", "ruleAssignmentNode", "ruleIfNode",
    "ruleWhileLoopNode", "ruleForLoopNode",
    "ruleTerminateNode",  # 2026-08
}
CROSS_FEATURE_RULES = {"ruleOwnedCrossFeature", "ruleOwnedCrossingFeature"}  # 2026-08
# Usages written as 'keyword QualifiedName' (perform x, exhibit x, include x, frame x, require/assume x, verify x and
# the state actions entry/do/exit x) without a declared name are named by the feature they reference (SysML
# namingFeature; checked against the Pilot, which names them so, while assert/satisfy/event usages stay anonymous).
# The effective name is used by name resolution and recorded in details; the element keeps its anonymous id.
REFERENCE_NAMED_KINDS = {"PerformActionUsage", "ExhibitStateUsage", "IncludeUseCaseUsage", "FramedConcernUsage",
                         "RequirementConstraintUsage", "RequirementVerificationUsage"}

# Element kinds renamed between grammar releases (2024-04.1 kind -> 2026-08 kind), for cross-release comparison.
KIND_EQUIVALENTS = {
    "FlowConnectionUsage": "FlowUsage",
    "SuccessionFlowConnectionUsage": "SuccessionFlowUsage",
    "FlowConnectionDefinition": "FlowDefinition",
    "ItemFlow": "Flow",
    "SuccessionItemFlow": "SuccessionFlow",
}

CONNECTOR_RELATIONSHIP = {
    "ConnectionUsage": "Connection",
    "InterfaceUsage": "Interface",
    "AllocationUsage": "Allocation",
    "BindingConnectorAsUsage": "Binding",
    "SuccessionAsUsage": "Succession",
    "FlowConnectionUsage": "Flow",
    "SuccessionFlowConnectionUsage": "SuccessionFlow",
    "Message": "Message",
    "FlowUsage": "Flow",  # 2026-08
    "SuccessionFlowUsage": "SuccessionFlow",  # 2026-08
}
FLOW_USAGE_RULES = {"ruleFlowConnectionUsage", "ruleSuccessionFlowConnectionUsage",  # 2024-04.1
                    "ruleFlowUsage", "ruleSuccessionFlowUsage"}  # 2026-08
FLOW_DECLARATION_RULES = ("ruleFlowConnectionDeclaration", "ruleFlowDeclaration")  # 2024-04.1, 2026-08
PAYLOAD_MEMBER_RULES = ("ruleItemFeatureMember", "rulePayloadFeatureMember")  # 2024-04.1, 2026-08

REFERENCE_RULES = {
    "ruleOwnedFeatureTyping": "FeatureTyping",
    "ruleMetadataTyping": "FeatureTyping",
    "ruleConjugatedPortTyping": "FeatureTyping",
    "ruleOwnedSubsetting": "Subsetting",
    "ruleOwnedReferenceSubsetting": "ReferenceSubsetting",
    "ruleOwnedRedefinition": "Redefinition",
    "ruleOwnedSubclassification": "Subclassification",
    "ruleOwnedsubclassification": "Subclassification",  # KerML ('specializes' on classifiers)
    "ruleOwnedSpecialization": "Subclassification",  # KerML ('specializes' on types)
    # 2026-08 'crosses'/'=>' (SysML Crosses, KerML Crossings). Recorded as written and resolved like any reference;
    # deliberately not a general type (resolution.GENERAL_TYPES_FOR_USAGE), so it adds no inherited features.
    "ruleOwnedCrossSubsetting": "CrossSubsetting",
}
SUBCLASSIFICATION_RULES = {"ruleOwnedSubclassification", "ruleOwnedsubclassification", "ruleOwnedSpecialization"}
DEFINITION_DECLARATION_RULES = {"ruleDefinitionDeclaration", "ruleClassifierDeclaration", "ruleTypeDeclaration"}

# Never descend into these while reading an element's own declaration.
BODY_RULES = {
    "rulePackageBody", "ruleDefinitionBody", "ruleUsageBody", "ruleEnumerationBody",
    "ruleInterfaceBody", "ruleActionBody", "ruleStateDefBody", "ruleStateUsageBody",
    "ruleCalculationBody", "ruleRequirementBody", "ruleCaseBody", "ruleViewDefinitionBody",
    "ruleViewBody", "ruleMetadataBody", "ruleActionNodeBody", "ruleActionBodyParameterMember",
    "ruleRelationshipBody",
    "ruleTypeBody", "ruleNamespaceBody", "ruleFunctionBody",  # KerML
}
DECLARATION_STOP_RULES = (
    BODY_RULES
    | set(PACKAGE_RULES) | set(DEFINITION_RULES) | set(USAGE_RULES)
    | {
        "ruleOwnedExpression", "ruleConnectorPart", "ruleInterfacePart", "ruleConnectorEndMember",
        "ruleFlowEndMember", "ruleItemFeatureMember", "ruleMessageEventMember",
        "ruleSatisfactionSubjectMember", "ruleTransitionSourceMember", "ruleTriggerActionMember",
        "ruleGuardExpressionMember", "ruleEffectBehaviorMember", "ruleTransitionSuccessionMember",
        "ruleEmptyParameterMember", "ruleAcceptParameterPart", "ruleNodeParameterMember",
        "ruleAssignmentTargetMember", "ruleExpressionParameterMember", "ruleForVariableDeclarationMember",
        "ruleMultiplicityPart", "ruleOwnedMultiplicity", "ruleValuePart", "rulePrefixMetadataMember",
        "rulePrefixMetadataAnnotation", "ruleAnnotatingElement", "ruleConjugatedPortDefinitionMember",
        "ruleMultiplicitySourceEndMember", "ruleIfNodeParameterMember",
        # 2026-08: payload member (renamed), cross multiplicity of a connector end, empty multiplicity placeholder
        "rulePayloadFeatureMember", "ruleOwnedCrossMultiplicityMember", "ruleOwnedCrossingMultiplicityMember",
        "ruleEmptyMultiplicityMember",
        # KerML relationship parts that are not extracted (conjugation, unioning, chaining, featuring, ...)
        "ruleTypeRelationshipPart", "ruleFeatureRelationshipPart", "ruleConjugationPart",
        "ruleFeatureConjugationPart", "ruleClassifierConjugationPart", "ruleItemFlowEndMember",
    }
)

# Never read modifiers from these parts of a prefix (metadata; the 2026-08 cross feature of an end feature, which is
# an element of its own: its 'derived', 'abstract', ... are not the end feature's modifiers).
PREFIX_STOP_RULES = {"rulePrefixMetadataMember", "ruleOwnedCrossFeatureMember", "ruleOwnedCrossingFeatureMember"}

MODIFIER_KEYWORDS = {
    "in": "direction", "out": "direction", "inout": "direction",
    "abstract": "abstract", "variation": "variation", "readonly": "readonly",
    "derived": "derived", "end": "end", "ref": "ref", "individual": "individual",
    "snapshot": "portionKind", "timeslice": "portionKind", "parallel": "parallel",
    "ordered": "ordered", "nonunique": "nonunique",
}

# Namespaces whose body may hold 'filter' conditions on what the view exposes
VIEW_KINDS = {"ViewUsage", "ViewDefinition"}

UNSUPPORTED_RULES = {
    # SysML: only before 'dependency', where it is extracted (on_dependency_metadata); KerML prefixes elsewhere
    "rulePrefixMetadataAnnotation": "Prefix metadata annotation (#Metadata) is recorded by name only",
    "rulePrefixMetadataMember": "Prefix metadata keyword (#Metadata) is recorded by name only",
    # only in a package body (filters the package's imports); in a view it is extracted (on_view_filter)
    "ruleElementFilterMember": "Element filter condition is not evaluated",
    "ruleFilterPackage": "Filtered import condition is not evaluated (import treated as unfiltered)",
    "ruleTextualRepresentation": "Textual representation ('rep'/'language') is not extracted",
    "ruleVariantReference": "Variant reference ('variant x;') is not extracted as an element",
}

# KerML only: these rule names mean something else in the SysML grammar (SysML ruleFeatureTyping is ': T').
# Standalone KerML relationship declarations are recorded as diagnostics, not as relationships, because the
# extractor does not interpret their two ends.
KERML_UNSUPPORTED_RULES = {
    "ruleSpecialization": "KerML specialization declaration ('subtype ... specializes ...') is not extracted",
    "ruleSubclassification": "KerML subclassification declaration ('subclassifier ... specializes ...') is not extracted",
    "ruleFeatureTyping": "KerML typing declaration ('typing ... typed by ...') is not extracted",
    "ruleSubsetting": "KerML subsetting declaration ('subset ... subsets ...') is not extracted",
    "ruleRedefinition": "KerML redefinition declaration ('redefinition ... redefines ...') is not extracted",
    "ruleConjugation": "KerML conjugation declaration ('conjugate ... conjugates ...') is not extracted",
    "ruleDisjoining": "KerML disjoining declaration ('disjoint ... from ...') is not extracted",
    "ruleFeatureInverting": "KerML inverting declaration ('inverse ... of ...') is not extracted",
    "ruleTypeFeaturing": "KerML featuring declaration ('featuring ... by ...') is not extracted",
    "ruleMultiplicitySubset": "KerML multiplicity subset declaration is not extracted",
    "ruleMetadataFeature": "KerML metadata feature is not extracted",
}


# --------------------------------------------------------------------------
# Generic parse-tree helpers
# --------------------------------------------------------------------------


class TreeTools:
    def __init__(self, rule_names: list[str]):
        self.rule_names = rule_names

    def rule(self, ctx) -> Optional[str]:
        if isinstance(ctx, TerminalNode):
            return None
        return self.rule_names[ctx.getRuleIndex()]

    @staticmethod
    def kids(ctx) -> list:
        return list(ctx.getChildren()) if getattr(ctx, "children", None) else []

    def child(self, ctx, name: str):
        for k in self.kids(ctx):
            if self.rule(k) == name:
                return k
        return None

    def children(self, ctx, name: str) -> list:
        return [k for k in self.kids(ctx) if self.rule(k) == name]

    def find(self, ctx, names: set[str] | str, stop: set[str] = frozenset()):
        names = {names} if isinstance(names, str) else names
        for k in self.kids(ctx):
            r = self.rule(k)
            if r is None:
                continue
            if r in names:
                return k
            if r in stop:
                continue
            hit = self.find(k, names, stop)
            if hit is not None:
                return hit
        return None

    def find_all(self, ctx, names: set[str] | str, stop: set[str] = frozenset()) -> list:
        names = {names} if isinstance(names, str) else names
        out = []
        for k in self.kids(ctx):
            r = self.rule(k)
            if r is None:
                continue
            if r in names:
                out.append(k)
                continue
            if r in stop:
                continue
            out.extend(self.find_all(k, names, stop))
        return out

    def terminals(self, ctx, stop: set[str] = frozenset()) -> list[str]:
        out: list[str] = []
        for k in self.kids(ctx):
            if isinstance(k, TerminalNode):
                if not isinstance(k, ErrorNode):
                    out.append(k.getText())
            elif self.rule(k) not in stop:
                out.extend(self.terminals(k, stop))
        return out

    @staticmethod
    def direct_terminals(ctx) -> list[str]:
        return [k.getText() for k in TreeTools.kids(ctx) if isinstance(k, TerminalNode) and not isinstance(k, ErrorNode)]

    @staticmethod
    def source_text(ctx) -> str:
        start, stop = ctx.start, ctx.stop
        if start is None or stop is None or stop.stop < start.start:
            return ""
        return start.getInputStream().getText(start.start, stop.stop)

    @staticmethod
    def has_error(ctx) -> bool:
        if isinstance(ctx, ErrorNode):
            return True
        if getattr(ctx, "exception", None) is not None:
            return True
        return any(TreeTools.has_error(k) for k in TreeTools.kids(ctx) if not isinstance(k, TerminalNode) or isinstance(k, ErrorNode))


def unquote_name(text: str) -> str:
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        body = text[1:-1]
        return body.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")
    return text


def comment_body(raw: str) -> str:
    """Strip ``/* */`` delimiters and per-line leading ``*`` from a comment token."""
    body = raw
    if body.startswith("/*"):
        body = body[2:]
    if body.endswith("*/"):
        body = body[:-2]
    lines = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("*"):
            stripped = stripped[1:].strip()
        lines.append(stripped)
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Listener
# --------------------------------------------------------------------------


def build_extractor_class(listener_base: type) -> type:
    """Create the extractor as a subclass of the validator's generated listener."""

    class ModelExtractor(listener_base):  # type: ignore[misc, valid-type]
        def __init__(self, file: str, rule_names: list[str]):
            super().__init__()
            self.file = file
            self.t = TreeTools(rule_names)
            self.kerml = "ruleClassifier" in rule_names  # KerML grammar (the rule does not exist in SysML)
            self.elements: list[Element] = []
            self.relationships: list[Relationship] = []
            self.diagnostics: list[Diagnostic] = []
            self.roots: list[Element] = []
            self._stack: list[Optional[Element]] = [None]
            self._ctx_elements: dict[int, Element] = {}
            # body item frames for successions / target transitions
            self._frames: list[dict] = []
            self._prev_item: dict[int, Any] = {}

        # ---------------------------------------------------------------- utils
        @property
        def owner(self) -> Optional[Element]:
            return self._stack[-1]

        def loc(self, ctx) -> Location:
            start = ctx.start
            stop = ctx.stop if ctx.stop is not None and ctx.stop.tokenIndex >= start.tokenIndex else start
            stop_text = stop.text or ""
            last_nl = stop_text.rfind("\n")
            if last_nl >= 0:
                end_line = stop.line + stop_text.count("\n")
                end_col = len(stop_text) - last_nl
            else:
                end_line = stop.line
                end_col = stop.column + len(stop_text) + 1
            return Location(self.file, start.line, start.column + 1, end_line, end_col)

        def make_ref(self, ctx, conjugated: bool = False) -> Ref:
            """Build a Ref from a ruleQualifiedName / feature-chain bearing context."""
            t = self.t
            r = t.rule(ctx)
            if r == "ruleQualifiedName":
                return Ref(t.source_text(ctx), [self.qn_segments(ctx)], conjugated, self.is_global(ctx))
            chain_ctx = ctx if r == "ruleFeatureChain" else t.find(ctx, "ruleFeatureChain", {"ruleOwnedExpression"})
            if chain_ctx is not None and (r != "ruleConjugatedPortTyping"):
                chainings = t.children(chain_ctx, "ruleOwnedFeatureChaining")
                segs = [self.qn_segments(t.child(c, "ruleQualifiedName")) for c in chainings]
                first = t.child(chainings[0], "ruleQualifiedName") if chainings else None
                return Ref(t.source_text(chain_ctx), segs, conjugated, self.is_global(first))
            qn = t.find(ctx, "ruleQualifiedName")
            if qn is None:
                return Ref(t.source_text(ctx), [], conjugated)
            return Ref(t.source_text(qn), [self.qn_segments(qn)], conjugated, self.is_global(qn))

        def is_global(self, qn_ctx) -> bool:
            """2026-08 '$::A::B': resolved from the global namespace only."""
            return qn_ctx is not None and self.t.child(qn_ctx, "ruleGlobalQualification") is not None

        def qn_segments(self, qn_ctx) -> list[str]:
            if qn_ctx is None:
                return []
            names = self.t.find_all(qn_ctx, "ruleName")
            return [unquote_name(n.getText()) for n in names]

        def name_of(self, ident_ctx) -> tuple[Optional[str], Optional[str]]:
            if ident_ctx is None:
                return None, None
            names = self.t.children(ident_ctx, "ruleName")
            terms = self.t.direct_terminals(ident_ctx)
            if "<" in terms:
                short = unquote_name(names[0].getText()) if names else None
                name = unquote_name(names[1].getText()) if len(names) > 1 else None
                return name, short
            return (unquote_name(names[0].getText()) if names else None), None

        def diag(self, severity, code, message, ctx=None, element=None, stage="extraction"):
            line = col = None
            if ctx is not None and getattr(ctx, "start", None) is not None:
                line, col = ctx.start.line, ctx.start.column + 1
            elif element is not None:
                line, col = element.location.line, element.location.column
            self.diagnostics.append(Diagnostic(severity, code, message, self.file, line, col, element, None, stage))

        def add_rel(self, rtype: str, ctx, owner: Optional[Element], **kw) -> Relationship:
            rel = Relationship(type=rtype, owner=owner, location=self.loc(ctx), **kw)
            if rel.scope is None and "scope" not in kw:
                rel.scope = owner
            self.relationships.append(rel)
            if owner is not None:
                owner.relationships.append(rel)
            return rel

        def new_element(self, ctx, kind: str, category: str, name=None, short=None, keyword=None) -> Element:
            owner = self.owner
            el = Element(kind=kind, category=category, name=name, short_name=short, owner=owner,
                         location=self.loc(ctx), keyword=keyword)
            el.in_error_region = self.t.has_error(ctx)
            vis = self.visibility(ctx)
            if vis:
                el.modifiers["visibility"] = vis
            if owner is None:
                self.roots.append(el)
            else:
                owner.owned.append(el)
            self.elements.append(el)
            self._ctx_elements[id(ctx)] = el
            if self._frames and self._frames[-1]["owner"] is owner and self._frames[-1]["first"] is None:
                self._frames[-1]["first"] = el
            return el

        def visibility(self, ctx) -> Optional[str]:
            node = ctx.parentCtx
            for _ in range(5):
                if node is None:
                    return None
                prefix = self.t.child(node, "ruleMemberPrefix")
                if prefix is not None:
                    terms = self.t.terminals(prefix)
                    return terms[0] if terms else None
                node = node.parentCtx
            return None

        def push(self, el: Element):
            self._stack.append(el)

        # ----------------------------------------------------- generic dispatch
        def enterEveryRule(self, ctx):  # noqa: N802
            r = self.t.rule(ctx)
            if r in PACKAGE_RULES:
                self.on_package(ctx, r)
            elif r in DEFINITION_RULES:
                self.on_definition(ctx, r)
            elif r in USAGE_RULES:
                self.on_usage(ctx, r)
            elif r == "ruleImport":
                self.on_import(ctx)
            elif r == "ruleAliasMember":
                self.on_alias(ctx)
            elif r == "ruleDependency":
                self.on_dependency(ctx)
            elif r == "ruleExpressionBody":
                self.on_expression_body(ctx)
            elif r == "ruleDocumentation":
                self.on_doc(ctx)
            elif r == "ruleComment":
                self.on_comment(ctx)
            elif r in ("ruleEntryActionMember", "ruleDoActionMember", "ruleExitActionMember"):
                self.on_state_action(ctx, r)
            elif r in ("ruleActionBodyItem", "ruleStateBodyItem", "ruleDefinitionBodyItem", "ruleInterfaceBodyItem"):
                self.on_body_item(ctx)
            elif r in ("ruleTargetSuccessionMember", "ruleEntryTransitionMember", "ruleGuardedSuccessionMember"):
                self.on_succession_member(ctx, r)
            elif r == "rulePrefixMetadataAnnotation" and self.t.rule(ctx.parentCtx) == "ruleDependency":
                self.on_dependency_metadata(ctx)
            elif r == "ruleExpose":
                self.on_expose(ctx)
            elif r == "ruleViewRenderingMember":
                self.on_view_render(ctx)
            elif r == "ruleElementFilterMember" and self.owner is not None and self.owner.kind in VIEW_KINDS:
                self.on_view_filter(ctx)
            elif r in UNSUPPORTED_RULES or (self.kerml and r in KERML_UNSUPPORTED_RULES):
                why = UNSUPPORTED_RULES.get(r) or KERML_UNSUPPORTED_RULES[r]
                self.diag("info", "UNSUPPORTED_CONSTRUCT", f"{why}: '{self.t.source_text(ctx)[:80]}'", ctx)

        def exitEveryRule(self, ctx):  # noqa: N802
            r = self.t.rule(ctx)
            if r in PACKAGE_RULES or r in DEFINITION_RULES or r in USAGE_RULES or r in (
                "ruleEntryActionMember", "ruleDoActionMember", "ruleExitActionMember", "ruleExpressionBody",
                "ruleViewRenderingMember",
            ):
                el = self._ctx_elements.get(id(ctx))
                if el is not None and self._stack[-1] is el:
                    self._stack.pop()
            elif r in ("ruleActionBodyItem", "ruleStateBodyItem", "ruleDefinitionBodyItem", "ruleInterfaceBodyItem"):
                self.exit_body_item(ctx)

        # ----------------------------------------------------------- expressions
        def on_expression_body(self, ctx):
            """A body expression '{ in x : T; ... }' (e.g. 'list->select { in x : T; ... }') is an anonymous Expression
            that owns its parameters. Each body is its own namespace, so the same parameter name in two bodies of one
            expression ('->select { in sys; ... }->collect { in sys; ... }') is not a duplicate."""
            frame_first = self._frames[-1]["first"] if self._frames else None
            el = self.new_element(ctx, "Expression", "usage")
            if self._frames and frame_first is None and self._frames[-1]["first"] is el:
                # an expression inside a body item is not the item's element (successions keep their source)
                self._frames[-1]["first"] = None
            self.push(el)

        # -------------------------------------------------------------- packages
        def on_package(self, ctx, r):
            decl = self.t.child(ctx, "rulePackageDeclaration") or self.t.child(ctx, "ruleNamespaceDeclaration")
            name, short = self.name_of(self.t.child(decl, "ruleIdentification") if decl else None)
            el = self.new_element(ctx, PACKAGE_RULES[r], "package", name, short,
                                  keyword="namespace" if r == "ruleNamespace" else "package")
            terms = self.t.direct_terminals(ctx)
            if "standard" in terms:
                el.modifiers["standard"] = True
            self.push(el)

        # ----------------------------------------------------------- definitions
        def on_definition(self, ctx, r):
            kind = DEFINITION_RULES[r]
            decl = self.t.find(ctx, DEFINITION_DECLARATION_RULES, DECLARATION_STOP_RULES)
            ident = self.t.child(decl, "ruleIdentification") if decl is not None else None
            name, short = self.name_of(ident)
            keyword = self.keyword_text(ctx)
            el = self.new_element(ctx, kind, "definition", name, short, keyword)
            self.read_modifiers(ctx, el)
            if r == "ruleExtendedDefinition":
                el.details["metadataKeywords"] = self.metadata_keywords(ctx)
            for sub in self.t.find_all(decl, SUBCLASSIFICATION_RULES) if decl is not None else []:
                self.add_rel("Subclassification", sub, el, source=el, target_ref=self.make_ref(sub),
                             scope=el.owner, exclude_self=el)
            self.push(el)

        def keyword_text(self, ctx) -> Optional[str]:
            for k in self.t.kids(ctx):
                r = self.t.rule(k)
                if r and (r.endswith("DefKeyword") or r.endswith("UsageKeyword") or r.endswith("Keyword")) and r not in (
                    "ruleDefinitionExtensionKeyword", "ruleUsageExtensionKeyword", "ruleDefinedByKeyword",
                ):
                    return " ".join(self.t.terminals(k))
            # KerML: the keyword is a direct terminal (e.g. 'datatype', 'feature', 'class')
            for term in self.t.direct_terminals(ctx):
                if term.isalpha() and term not in MODIFIER_KEYWORDS and term not in ("standard", "library"):
                    return term
            return None

        def metadata_keywords(self, ctx) -> list[str]:
            out = []
            for m in self.t.find_all(ctx, "rulePrefixMetadataMember", DECLARATION_STOP_RULES - {"rulePrefixMetadataMember"}):
                qn = self.t.find(m, "ruleQualifiedName")
                if qn is not None:
                    out.append(self.t.source_text(qn))
            return out

        def read_modifiers(self, ctx, el: Element):
            prefix_terms: list[str] = []
            for k in self.t.kids(ctx):
                r = self.t.rule(k)
                if r is None:
                    prefix_terms.append(k.getText())
                elif r.endswith("Prefix") or r in ("ruleBasicDefinitionPrefix", "ruleFeatureDirection", "rulePortionKind"):
                    prefix_terms.extend(self.t.terminals(k, PREFIX_STOP_RULES))
            for term in prefix_terms:
                key = MODIFIER_KEYWORDS.get(term)
                if key == "direction" or key == "portionKind":
                    el.modifiers[key] = term
                elif key in ("abstract", "variation", "readonly", "derived", "end", "ref", "individual"):
                    el.modifiers[key] = True

        # ---------------------------------------------------------------- usages
        def on_usage(self, ctx, r):
            t = self.t
            kind = USAGE_RULES[r]
            ident = t.find(ctx, "ruleIdentification", DECLARATION_STOP_RULES)
            name, short = self.name_of(ident)
            keyword = self.keyword_text(ctx)
            if r == "rulePerformActionUsage":
                keyword = "perform"
            elif r == "ruleExhibitStateUsage":
                keyword = "exhibit"
            elif r == "ruleSatisfyRequirementUsage":
                keyword = "satisfy"
            elif r == "ruleIncludeUseCaseUsage":
                keyword = "include"
            elif r == "ruleAssertConstraintUsage":
                keyword = "assert"
            elif r == "ruleRequirementVerificationUsage":
                keyword = "verify"
            elif r == "ruleFramedConcernUsage":
                keyword = "frame"
            elif r == "ruleSubjectUsage":
                keyword = "subject"
            elif r == "ruleActorUsage":
                keyword = "actor"
            elif r == "ruleStakeholderUsage":
                keyword = "stakeholder"
            elif r == "ruleRequirementConstraintUsage":
                kind_ctx = t.child(ctx.parentCtx, "ruleRequirementConstraintKind") if ctx.parentCtx else None
                keyword = " ".join(t.terminals(kind_ctx)) if kind_ctx is not None else None
            el = self.new_element(ctx, kind, "usage", name, short, keyword)
            self.read_usage_modifiers(ctx, el)
            if ctx.parentCtx is not None and t.rule(ctx.parentCtx) == "ruleVariantUsageElement":
                el.modifiers["variant"] = True

            # specializations (typing, subsetting, references, redefinition)
            for ref_ctx in t.find_all(ctx, set(REFERENCE_RULES), DECLARATION_STOP_RULES):
                rr = t.rule(ref_ctx)
                rtype = REFERENCE_RULES[rr]
                ref = self.make_ref(ref_ctx, conjugated=(rr == "ruleConjugatedPortTyping"))
                self.add_rel(rtype, ref_ctx, el, source=el, target_ref=ref, scope=el.owner, exclude_self=el)
            self.implicit_name_from_redefinition(el)
            if kind in REFERENCE_NAMED_KINDS:
                self.effective_name_from_reference(el)

            mult =t.find(ctx, "ruleMultiplicityPart", DECLARATION_STOP_RULES - {"ruleMultiplicityPart"})
            if mult is not None:
                el.multiplicity = self.multiplicity(mult)
                # 2024-04.1: direct terminals; 2026-08: 'nonunique' is the rule ruleNonunique
                for term in t.terminals(mult, {"ruleOwnedMultiplicity"}):
                    if term in ("ordered", "nonunique"):
                        el.modifiers[term] = True

            value = t.find(ctx, "ruleValuePart", DECLARATION_STOP_RULES - {"ruleValuePart"})
            if value is not None:
                el.value = self.feature_value(value)

            if kind in CONNECTOR_RELATIONSHIP:
                self.connector(ctx, r, el)
            if r in ("ruleTransitionUsage", "ruleTargetTransitionUsage"):
                self.transition(ctx, r, el)
            if r == "ruleSatisfyRequirementUsage":
                self.satisfy(ctx, el)
            if r == "ruleRequirementVerificationUsage":
                self.verify(ctx, el)
            if r in PARTIAL_DETAIL_RULES:
                el.details["sourceText"] = t.source_text(ctx)[:200]
                self.diag("info", "UNSUPPORTED_DETAIL",
                          f"{kind}: name and nesting are extracted; payload/condition/assignment semantics are not interpreted",
                          ctx, el)
            if r == "ruleExtendedUsage":
                el.details["metadataKeywords"] = self.metadata_keywords(ctx)
            if r in CROSS_FEATURE_RULES:
                el.modifiers["crossFeature"] = True
            self.push(el)

        def implicit_name_from_redefinition(self, el: Element):
            """KerML effective name: a feature without a declared name takes the name of the
            feature it (first) redefines, e.g. ``attribute :>> mass = 1.0;`` is named ``mass``.
            The name is taken from the reference as written and checked after resolution."""
            if el.name is not None or el.short_name is not None:
                return
            redef = next((r for r in el.relationships
                          if r.type == "Redefinition" and r.source is el and r.target_ref and r.target_ref.chain), None)
            if redef is not None and redef.target_ref.chain[-1]:
                el.name = redef.target_ref.chain[-1][-1]
                el.details["nameSource"] = "redefinition"

        def effective_name_from_reference(self, el: Element):
            """Effective name of an unnamed 'perform x' / 'exhibit x' / ... usage: the last name of the reference."""
            if el.name is not None or el.short_name is not None:
                return
            ref = next((r for r in el.relationships if r.type == "ReferenceSubsetting" and r.source is el
                        and r.target_ref and r.target_ref.chain and r.target_ref.chain[-1]), None)
            if ref is not None:
                el.details["effectiveName"] = ref.target_ref.chain[-1][-1]
                el.details["effectiveNameSource"] = "referencedFeature"

        def read_usage_modifiers(self, ctx, el: Element):
            terms: list[str] = []
            for k in self.t.kids(ctx):
                r = self.t.rule(k)
                if r is None:
                    terms.append(k.getText())
                elif r.endswith("Prefix") or r in ("ruleFeatureDirection", "rulePortionKind"):
                    terms.extend(self.t.terminals(k, PREFIX_STOP_RULES))
            for term in terms:
                key = MODIFIER_KEYWORDS.get(term)
                if key in ("direction", "portionKind"):
                    el.modifiers[key] = term
                elif key in ("abstract", "variation", "readonly", "derived", "end", "ref", "individual", "parallel"):
                    el.modifiers[key] = True
            if "not" in terms and el.kind in ("SatisfyRequirementUsage", "AssertConstraintUsage"):
                el.modifiers["negated"] = True
            if "assert" in terms and el.kind == "SatisfyRequirementUsage":
                el.modifiers["asserted"] = True

        def multiplicity(self, mult_ctx) -> dict:
            rng = self.t.find(mult_ctx, "ruleMultiplicityRange")
            if rng is None:
                return {"text": self.t.source_text(mult_ctx)}
            bounds = [self.t.source_text(b) for b in self.t.children(rng, "ruleMultiplicityExpressionMember")]
            out: dict[str, Any] = {"text": self.t.source_text(rng)}
            if len(bounds) == 1:
                out["lower"] = bounds[0] if bounds[0] != "*" else "0"
                out["upper"] = bounds[0]
            elif len(bounds) == 2:
                out["lower"], out["upper"] = bounds
            return out

        def feature_value(self, value_ctx) -> dict:
            fv = self.t.child(value_ctx, "ruleFeatureValue")
            op_terms = self.t.direct_terminals(fv) if fv is not None else []
            expr = self.t.child(fv, "ruleOwnedExpression") if fv is not None else None
            text = self.t.source_text(expr) if expr is not None else ""
            out: dict[str, Any] = {
                "operator": " ".join(op_terms) or "=",
                "isDefault": "default" in op_terms,
                "isInitial": ":=" in op_terms,
                "expression": text,
            }
            literal = self.literal_of(expr) if expr is not None else None
            if literal is not None:
                out["literal"] = literal
            return out

        def literal_of(self, expr_ctx) -> Optional[dict]:
            """Return a typed literal when the expression is a single (optionally negated) literal."""
            node = expr_ctx
            sign = 1
            while node is not None:
                rule = self.t.rule(node)
                if rule == "ruleLiteralExpression":
                    break
                if rule == "ruleUnaryExpression":
                    kids = self.t.kids(node)
                    if len(kids) == 2 and self.t.rule(kids[0]) == "ruleUnaryOperator":
                        op = kids[0].getText()
                        if op not in ("-", "+"):
                            return None
                        sign = -sign if op == "-" else sign
                        node = kids[1]
                        continue
                rule_kids = [k for k in self.t.kids(node)]
                if len(rule_kids) != 1 or isinstance(rule_kids[0], TerminalNode):
                    return None
                node = rule_kids[0]
            if node is None:
                return None
            lit = self.t.kids(node)[0]
            lr = self.t.rule(lit)
            text = self.t.source_text(lit)
            if lr == "ruleLiteralInteger":
                return {"type": "Integer", "value": sign * int(text)}
            if lr == "ruleLiteralReal":
                try:
                    return {"type": "Real", "value": sign * float(text)}
                except ValueError:
                    return None
            if lr == "ruleLiteralBoolean" and sign == 1:
                return {"type": "Boolean", "value": text == "true"}
            if lr == "ruleLiteralString" and sign == 1:
                return {"type": "String", "value": unquote_string(text)}
            if lr == "ruleLiteralInfinity":
                return {"type": "Infinity", "value": "*"}
            return None

        # ---------------------------------------------------------- connectors
        def end_ref(self, end_ctx) -> tuple[Optional[Ref], Optional[str], Optional[dict]]:
            """Ref of a connector/interface/flow/message end, plus optional end name and multiplicity."""
            t = self.t
            r = t.rule(end_ctx)
            if r in ("ruleConnectorEndMember", "ruleInterfaceEndMember"):
                end = t.kids(end_ctx)[0]
                sub = t.child(end, "ruleOwnedReferenceSubsetting")
                name_ctx = t.child(end, "ruleName")
                mult_ctx = t.child(end, "ruleOwnedMultiplicity")  # 2024-04.1: 'a [1]'
                mult = {"text": t.source_text(mult_ctx)} if mult_ctx is not None else None
                cross = t.child(end, "ruleOwnedCrossMultiplicityMember") or t.child(end, "ruleOwnedCrossingMultiplicityMember")
                if cross is not None:  # 2026-08: '[1] a', the end's cross multiplicity
                    mult_ctx = t.find(cross, "ruleOwnedMultiplicity")
                    mult = {"text": t.source_text(mult_ctx), "cross": True}
                return (self.make_ref(sub) if sub is not None else None,
                        unquote_name(name_ctx.getText()) if name_ctx is not None else None, mult)
            if r == "ruleFlowEndMember":
                end = t.child(end_ctx, "ruleFlowEnd")
                segs: list[list[str]] = []
                sub = t.child(end, "ruleFlowEndSubsetting")
                if sub is not None:
                    qn = t.child(sub, "ruleQualifiedName")
                    if qn is not None:
                        segs.append(self.qn_segments(qn))
                    else:
                        for ch in t.find_all(sub, "ruleOwnedFeatureChaining"):
                            segs.append(self.qn_segments(t.child(ch, "ruleQualifiedName")))
                feat = t.find(end, "ruleFlowRedefinition")
                if feat is not None:
                    segs.append(self.qn_segments(t.child(feat, "ruleQualifiedName")))
                return Ref(t.source_text(end), segs), None, None
            if r == "ruleMessageEventMember":
                sub = t.find(end_ctx, "ruleOwnedReferenceSubsetting")
                return (self.make_ref(sub) if sub is not None else None), None, None
            return None, None, None

        def connector(self, ctx, r, el: Element):
            t = self.t
            ends: list = []
            if r in ("ruleBindingConnectorAsUsage", "ruleSuccessionAsUsage"):
                ends = t.children(ctx, "ruleConnectorEndMember")
            elif r in FLOW_USAGE_RULES:
                decl = next((d for d in (t.child(ctx, n) for n in FLOW_DECLARATION_RULES) if d is not None), None)
                ends = t.children(decl, "ruleFlowEndMember") if decl is not None else []
                self.payload(decl, el)
            elif r == "ruleMessage":
                decl = t.child(ctx, "ruleMessageDeclaration")
                ends = t.children(decl, "ruleMessageEventMember") if decl is not None else []
                self.payload(decl, el)
            else:
                part = t.find(ctx, {"ruleConnectorPart", "ruleInterfacePart"}, BODY_RULES | {"ruleOwnedExpression"})
                if part is not None:
                    ends = t.find_all(part, {"ruleConnectorEndMember", "ruleInterfaceEndMember"})
            if not ends:
                return
            rtype = CONNECTOR_RELATIONSHIP[el.kind]
            end_info = []
            refs = []
            for e in ends:
                ref, end_name, mult = self.end_ref(e)
                refs.append((e, ref))
                info: dict[str, Any] = {"ref": ref.text if ref else None}
                if end_name:
                    info["name"] = end_name
                if mult:
                    info["multiplicity"] = mult
                end_info.append(info)
            el.details["ends"] = end_info
            # End references are resolved in the namespace that owns the connector, as the Pilot does: in
            # 'connection : AB connect a to b' the ends are the a and b of the enclosing part, not the ends of AB.
            if len(refs) == 2:
                (e1, r1), (e2, r2) = refs
                self.add_rel(rtype, ctx, el, source_ref=r1, target_ref=r2, scope=el.owner,
                             attributes={"via": True, "connectorKind": el.kind})
            else:
                for i, (e, ref) in enumerate(refs):
                    self.add_rel("ConnectorEnd", e, el, source=el, target_ref=ref, scope=el.owner,
                                 attributes={"index": i, "connectorKind": el.kind})

        def payload(self, decl, el: Element):
            if decl is None:
                return
            item = next((m for m in (self.t.child(decl, n) for n in PAYLOAD_MEMBER_RULES) if m is not None), None)
            if item is None:
                return
            feat = self.t.find(item, "rulePayloadFeature")
            ident = self.t.find(feat, "ruleIdentification", {"ruleOwnedExpression"}) if feat is not None else None
            pname, _ = self.name_of(ident)
            el.details["payload"] = {"text": self.t.source_text(item), "name": pname}
            for ref_ctx in self.t.find_all(item, {"ruleOwnedFeatureTyping"}, {"ruleOwnedExpression"}):
                self.add_rel("PayloadTyping", ref_ctx, el, source=el, target_ref=self.make_ref(ref_ctx), scope=el)

        # ----------------------------------------------------------- behaviour
        def transition(self, ctx, r, el: Element):
            t = self.t
            src = t.child(ctx, "ruleTransitionSourceMember")
            trig = t.find(ctx, "ruleTriggerActionMember", BODY_RULES)
            guard = t.find(ctx, "ruleGuardExpressionMember", BODY_RULES)
            effect = t.find(ctx, "ruleEffectBehaviorMember", BODY_RULES)
            succ = t.child(ctx, "ruleTransitionSuccessionMember")
            for key, c in (("trigger", trig), ("guard", guard), ("effect", effect)):
                if c is not None:
                    text = t.source_text(c)
                    for kw in ("accept ", "if ", "do "):
                        if text.startswith(kw):
                            text = text[len(kw):]
                            break
                    el.details[key] = text
            target_ref = None
            if succ is not None:
                end = t.find(succ, "ruleConnectorEndMember")
                target_ref, _, _ = self.end_ref(end) if end is not None else (None, None, None)
            kw: dict[str, Any] = {"target_ref": target_ref, "scope": el.owner, "attributes": {"via": True}}
            if r == "ruleTransitionUsage" and src is not None:
                kw["source_ref"] = self.make_ref(t.kids(src)[0])
            elif r == "ruleTargetTransitionUsage":
                frame = self._frames[-1] if self._frames else None
                if frame is not None and frame["first"] is not None and frame["first"] is not el:
                    kw["source"] = frame["first"]
                else:
                    kw["attributes"]["implicitSource"] = True
            for key in ("trigger", "guard", "effect"):
                if key in el.details:
                    kw["attributes"][key] = el.details[key]
            self.add_rel("Transition", ctx, el, **kw)

        def on_state_action(self, ctx, r):
            kind_word = {"ruleEntryActionMember": "entry", "ruleDoActionMember": "do", "ruleExitActionMember": "exit"}[r]
            performed = self.t.find(ctx, "rulePerformedActionUsage", BODY_RULES)
            if performed is None:
                return  # e.g. bare 'entry;'
            ident = self.t.find(performed, "ruleIdentification", DECLARATION_STOP_RULES)
            name, short = self.name_of(ident)
            el = self.new_element(ctx, "ActionUsage", "usage", name, short, kind_word)
            el.modifiers["stateAction"] = kind_word
            for ref_ctx in self.t.find_all(performed, set(REFERENCE_RULES), DECLARATION_STOP_RULES):
                rr = self.t.rule(ref_ctx)
                self.add_rel(REFERENCE_RULES[rr], ref_ctx, el, source=el, target_ref=self.make_ref(ref_ctx),
                             scope=el.owner, exclude_self=el)
            self.effective_name_from_reference(el)
            self.push(el)

        def on_body_item(self, ctx):
            owner = self.owner
            empty_succ = self.t.child(ctx, "ruleEmptySuccessionMember")
            frame = {"owner": owner, "first": None, "first_ref": None, "ctx": ctx,
                     "empty_succession": empty_succ, "prev": self._prev_item.get(id(owner))}
            initial = self.t.child(ctx, "ruleInitialNodeMember")
            if initial is not None:
                qn = self.t.child(initial, "ruleQualifiedName")
                frame["first_ref"] = self.make_ref(qn)
                self.add_rel("InitialSuccession", initial, owner, source=owner, target_ref=frame["first_ref"],
                             scope=owner, attributes={"keyword": "first"})
            self._frames.append(frame)

        def exit_body_item(self, ctx):
            frame = self._frames.pop()
            owner = frame["owner"]
            if frame["empty_succession"] is not None and frame["first"] is not None:
                prev = frame["prev"]
                if isinstance(prev, Ref):
                    self.add_rel("Succession", frame["empty_succession"], owner, source_ref=prev,
                                 target=frame["first"], scope=owner, attributes={"keyword": "then"})
                elif prev is not None:
                    self.add_rel("Succession", frame["empty_succession"], owner, source=prev,
                                 target=frame["first"], scope=owner, attributes={"keyword": "then"})
                else:
                    self.diag("warning", "UNRESOLVED_SUCCESSION_SOURCE",
                              "'then' succession has no preceding occurrence in the same body", frame["empty_succession"])
            if frame["first"] is not None:
                self._prev_item[id(owner)] = frame["first"]
            elif frame["first_ref"] is not None:
                self._prev_item[id(owner)] = frame["first_ref"]  # 'first X;' initial node

        def on_succession_member(self, ctx, r):
            t = self.t
            frame = self._frames[-1] if self._frames else None
            owner = self.owner
            if r == "ruleGuardedSuccessionMember":
                gs = t.child(ctx, "ruleGuardedSuccession")
                src = t.child(gs, "ruleTransitionSourceMember")
                guard = t.child(gs, "ruleGuardExpressionMember")
                end = t.find(t.child(gs, "ruleTransitionSuccessionMember"), "ruleConnectorEndMember")
                target_ref = self.end_ref(end)[0] if end is not None else None
                attrs = {"keyword": "first ... if ... then"}
                if guard is not None:
                    attrs["guard"] = t.source_text(guard)[3:].strip() if t.source_text(guard).startswith("if") else t.source_text(guard)
                self.add_rel("Succession", ctx, owner, source_ref=self.make_ref(t.kids(src)[0]),
                             target_ref=target_ref, scope=owner, attributes=attrs)
                return
            end = t.find(ctx, "ruleConnectorEndMember", {"ruleOwnedExpression"})
            target_ref = self.end_ref(end)[0] if end is not None else None
            attrs: dict[str, Any] = {"keyword": "then"}
            guard = t.find(ctx, "ruleGuardExpressionMember", {"ruleUsageBody"})
            if guard is not None:
                attrs["guard"] = t.source_text(guard)
            if t.find(ctx, "ruleDefaultTargetSuccession") is not None:
                attrs["keyword"] = "else"
            kw: dict[str, Any] = {"target_ref": target_ref, "scope": owner, "attributes": attrs}
            if r == "ruleEntryTransitionMember":
                self.add_rel("EntryTransition", ctx, owner, source=owner, **kw)
                return
            if frame is not None and frame["first"] is not None:
                kw["source"] = frame["first"]
            elif frame is not None and frame["first_ref"] is not None:
                kw["source_ref"] = frame["first_ref"]
            else:
                attrs["implicitSource"] = True
            self.add_rel("Succession", ctx, owner, **kw)

        # ------------------------------------------------- requirements traces
        def satisfy(self, ctx, el: Element):
            t = self.t
            target_ctx = t.child(ctx, "ruleOwnedReferenceSubsetting")
            subj = t.child(ctx, "ruleSatisfactionSubjectMember")
            kw: dict[str, Any] = {"scope": el.owner, "exclude_self": el, "attributes": {
                "negated": bool(el.modifiers.get("negated")), "asserted": bool(el.modifiers.get("asserted"))}}
            if target_ctx is not None:
                kw["target_ref"] = self.make_ref(target_ctx)
            else:
                kw["target"] = el  # 'satisfy requirement r : R' declares the requirement in place
            if subj is not None:
                chain = t.find(subj, "ruleFeatureChainMember")
                kw["source_ref"] = self.make_ref(t.kids(chain)[0]) if chain is not None else None
            else:
                kw["attributes"]["subjectNotSpecified"] = True
            self.add_rel("Satisfy", ctx, el, **kw)

        def verify(self, ctx, el: Element):
            target_ctx = self.t.child(ctx, "ruleOwnedReferenceSubsetting")
            verifier = el.owner
            node = el.owner
            while node is not None:
                if node.kind in ("VerificationCaseDefinition", "VerificationCaseUsage"):
                    verifier = node
                    break
                node = node.owner
            kw: dict[str, Any] = {"source": verifier, "scope": el.owner, "exclude_self": el,
                                  "attributes": {"verifierIsVerificationCase": verifier is node}}
            if target_ctx is not None:
                kw["target_ref"] = self.make_ref(target_ctx)
            else:
                kw["target"] = el
            self.add_rel("Verify", ctx, el, **kw)

        # ----------------------------------------------------- imports & misc
        def on_import(self, ctx):
            prefix = self.t.find(ctx, "ruleImportPrefix")
            pterms = self.t.terminals(prefix) if prefix is not None else []
            visibility = next((x for x in pterms if x in ("public", "private", "protected")), "public")
            if self.import_like(ctx, "Import", visibility, "all" in pterms) is not None and self.owner is None:
                self.diag("warning", "ROOT_IMPORT",
                          "Import at file root level applies to the file's root namespace", ctx, stage="extraction")

        def on_expose(self, ctx):
            """'expose X::*;' / 'expose X;' (with '::**' recursion) in a view: an Expose, which is an import of all
            members regardless of visibility (SysML: Expose::isImportAll = true, visibility protected). It is
            recorded as its own relationship type so that it takes no part in name resolution."""
            self.import_like(ctx, "Expose", "protected", True)

        def import_like(self, ctx, rtype: str, visibility: str, import_all: bool) -> Optional[Relationship]:
            t = self.t
            owner = self.owner
            mem = t.find(ctx, "ruleImportedMembership")
            ns = t.find(ctx, "ruleImportedNamespace")
            node = ns if ns is not None else mem
            if node is None:
                return None
            qn = t.child(node, "ruleQualifiedName")
            terms = t.direct_terminals(node)
            attrs = {
                "importKind": "namespace" if ns is not None else "membership",
                "recursive": "**" in terms,
                "visibility": visibility,
                "importAll": import_all,
                "filtered": t.find(ctx, "ruleFilterPackage") is not None,
                "text": t.source_text(ctx).rstrip(";").strip(),
            }
            return self.add_rel(rtype, ctx, owner, source=owner, target_ref=self.make_ref(qn),
                                scope=owner, attributes=attrs)

        def on_view_render(self, ctx):
            """'render asInterconnectionDiagram;' in a view: a RenderingUsage owned by the view (through a
            ViewRenderingMembership) that references the rendering, here the library's
            Views::asInterconnectionDiagram. 'render rendering r : R;' declares the rendering usage itself."""
            t = self.t
            usage = t.child(ctx, "ruleViewRenderingUsage")
            ident = t.find(usage, "ruleIdentification", DECLARATION_STOP_RULES) if usage is not None else None
            name, short = self.name_of(ident)
            el = self.new_element(ctx, "RenderingUsage", "usage", name, short, keyword="render")
            refs = t.find_all(usage, set(REFERENCE_RULES), DECLARATION_STOP_RULES) if usage is not None else []
            for ref_ctx in refs:
                self.add_rel(REFERENCE_RULES[t.rule(ref_ctx)], ref_ctx, el, source=el,
                             target_ref=self.make_ref(ref_ctx), scope=el.owner, exclude_self=el)
            self.push(el)

        def on_view_filter(self, ctx):
            """'filter <condition>;' in a view or view definition: the condition is recorded as written; the view
            step of the pipeline (views.py) interprets the supported subset (metaclass classification tests)."""
            expr = self.t.child(ctx, "ruleOwnedExpression")
            text = self.t.source_text(expr if expr is not None else ctx).strip().rstrip(";").strip()
            self.owner.details.setdefault("filters", []).append(
                {"text": text, "line": ctx.start.line, "column": ctx.start.column + 1})

        def on_alias(self, ctx):
            t = self.t
            names = t.children(ctx, "ruleName")
            terms = t.direct_terminals(ctx)
            short = name = None
            if "<" in terms and names:
                short = unquote_name(names[0].getText())
                name = unquote_name(names[1].getText()) if len(names) > 1 else None
            elif names:
                name = unquote_name(names[0].getText())
            el = self.new_element(ctx, "Alias", "relationship", name, short, "alias")
            qn = t.child(ctx, "ruleQualifiedName")
            self.add_rel("Alias", ctx, el, source=el, target_ref=self.make_ref(qn), scope=el.owner, exclude_self=el)

        def on_dependency(self, ctx):
            t = self.t
            ident = t.child(ctx, "ruleIdentification")
            name, short = self.name_of(ident)
            el = self.new_element(ctx, "Dependency", "relationship", name, short, "dependency")
            kids = t.kids(ctx)
            clients, suppliers, seen_to = [], [], False
            for k in kids:
                if isinstance(k, TerminalNode) and k.getText() == "to":
                    seen_to = True
                elif t.rule(k) == "ruleQualifiedName":
                    (suppliers if seen_to else clients).append(k)
            for c in clients:
                for s in suppliers:
                    self.add_rel("Dependency", ctx, el, source_ref=self.make_ref(c), target_ref=self.make_ref(s),
                                 scope=el.owner)

        def on_dependency_metadata(self, ctx):
            """'#refinement dependency A to B;': the prefix annotation is an anonymous MetadataUsage typed by the
            metadata definition (here ModelingMetadata::Refinement, short name 'refinement') that annotates the
            dependency. It is owned by the dependency, like '@M' inside the element it annotates."""
            dep = self._ctx_elements.get(id(ctx.parentCtx))
            typing = self.t.find(ctx, "ruleMetadataTyping")
            if dep is None or typing is None:
                return
            self.push(dep)
            meta = self.new_element(ctx, "MetadataUsage", "usage", keyword="#")
            self._stack.pop()
            self.add_rel("FeatureTyping", typing, meta, source=meta, target_ref=self.make_ref(typing),
                         scope=dep.owner, exclude_self=meta)
            written = self.t.source_text(typing)
            dep.details.setdefault("metadataKeywords", []).append(written)
            # also on each client -> supplier relationship of the dependency, for views and the inspector
            for rel in dep.relationships:
                if rel.type == "Dependency":
                    rel.attributes.setdefault("metadata", []).append(written)

        def on_doc(self, ctx):
            token = next((k for k in self.t.kids(ctx) if isinstance(k, TerminalNode) and k.getText().startswith("/*")), None)
            if token is not None and self.owner is not None:
                self.owner.documentation.append(comment_body(token.getText()))
            elif token is not None:
                self.diag("info", "ROOT_DOCUMENTATION", "Documentation at file root level is not attached to an element", ctx)

        def on_comment(self, ctx):
            token = next((k for k in self.t.kids(ctx) if isinstance(k, TerminalNode) and k.getText().startswith("/*")), None)
            if token is None:
                return
            about = self.t.children(ctx, "ruleAnnotation")
            text = comment_body(token.getText())
            if about:
                for a in about:
                    qn = self.t.child(a, "ruleQualifiedName")
                    rel = self.add_rel("Annotation", a, self.owner, source=self.owner, target_ref=self.make_ref(qn),
                                       scope=self.owner, attributes={"comment": text})
                    rel.attributes["comment"] = text
            elif self.owner is not None:
                self.owner.comments.append(text)

    return ModelExtractor


def unquote_string(text: str) -> str:
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text


def extract(parse_result, file: str, listener_base: type) -> Any:
    """Walk a parse tree and return the populated extractor."""
    cls = build_extractor_class(listener_base)
    ex = cls(file, parse_result.parser.ruleNames)
    ParseTreeWalker.DEFAULT.walk(ex, parse_result.tree)
    return ex


def iter_tree(elements: Iterable[Element]):
    for e in elements:
        yield e
        yield from iter_tree(e.owned)
