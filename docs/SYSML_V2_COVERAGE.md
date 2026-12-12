# SysML v2 language coverage

This document records which SysML v2 constructs the viewer supports, construct by construct, and the evidence for
each statement. It describes the implementation after stabilization S1 (October 2026) for the one toolchain release
the viewer pins: SysML v2 release **2026-08** (SysML-v2-Release commit `fb97b754f29588b8e9c7a35f370880cd15eb29e7`,
Pilot Implementation 0.62.0).

The viewer supports a documented **subset** of SysML v2. This is not a conformance statement, and the list of construct
families below is the set assessed here, not a complete inventory of the language. A construct that the official
examples use without an error is not counted as supported for that reason alone.

## 1. What is assessed

The viewer processes a model in five steps. Each construct is assessed separately for each of them:

| Dimension | Question | Implementation |
|---|---|---|
| **Parsing** | Does the ANTLR parser accept syntactically valid instances? | ANTLR 4 grammar generated from the Pilot's Xtext grammar (`parser/generator`), byte-reproducible |
| **Extraction** | Is the construct represented in the intermediate representation (IR)? | `backend/sysml_ir/extractor.py`, IR schema `backend/schema/ir.schema.json` |
| **Resolution** | Are the construct's references resolved according to the semantics the viewer supports? | `backend/sysml_ir/resolution.py` with the pinned standard library (`stdlib.py`) |
| **Visualization** | Is the construct shown meaningfully in a diagram or in the inspector? | `frontend/src/diagrams/*.ts`, `frontend/src/components/*` |
| **Diagnostics** | Does the viewer report unsupported or incomplete handling of the construct explicitly? | `UNSUPPORTED_CONSTRUCT`, `UNSUPPORTED_DETAIL`, resolution diagnostics, diagram notices |

Each dimension is independent. A construct can be parsed and not extracted, and it can be extracted and still have no
diagram of its own. The Pilot validation (the third validation layer of the viewer) is not a dimension of this matrix.
It is reported separately and does not depend on the viewer's extraction.

### Classification

| Value | Meaning |
|---|---|
| `FULL` | Implemented for the cases the language defines for this construct, and verified by focused automated tests |
| `PARTIAL` | Implemented for some cases. The limitations are listed |
| `NOT_SUPPORTED` | Not implemented |
| `NOT_APPLICABLE` | The dimension does not apply to the construct |
| `NOT_VERIFIED` | An implementation exists, but there is not enough evidence to classify it |

For **Parsing**, `FULL` means the construct is accepted by the generated grammar and occurs in the official examples,
which parse without errors (269 of 269 example file instances, see §3), and in parser tests. For **Visualization**,
`FULL` requires a dedicated diagram representation. A construct that is visible only in the model explorer and the
inspector (kind, name, owner, relationships, documentation, values and source location) is `PARTIAL`. Every extracted
element can be found in the explorer and inspected.

### Evidence notation

| Prefix | Meaning |
|---|---|
| `be:` | Backend test `backend/tests/<file>.py::<test>` (pytest, in the backend image) |
| `fe:` | Frontend test, file and title (vitest, in the `web-test` image) |
| `val:` | Validation test `validation/tests/<file>.py::<test>` |
| `OE:` | Official example project of release 2026-08 (`sysml/src/<path>`) |
| `S1:` | Evidence from stabilization S1 (`problems/stabilization-s1/`). The *Pilot oracle* compares every typing, specialization, subsetting, redefinition, import, alias and connector or succession end that the viewer resolves with the element the Pilot links it to, in all 83 official projects |

`be:`, `fe:` and `val:` evidence is part of this repository. `OE:` refers to the pinned official dataset (§6).
`S1:` evidence, the S1 harness and the CSV reports named below (`problems/…`) were produced during development and
are **not** included in the published repository. The `S1:` statements therefore record the results of that work and
cannot be re-checked from this repository alone. The parts that can be repeated with the pinned dataset are described in §6.

## 2. Coverage matrix

### Packages, namespaces and imports

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Packages, nested packages, library packages | FULL | FULL | FULL | FULL | FULL | Packages view with nesting. Qualified names (`A::B`) and global names (`$::A`) are resolved. Duplicate names get distinct IDs and a `DUPLICATE_NAME` warning. `be:test_extraction::test_packages_and_imports`, `be:test_example_integration::test_packages_are_the_real_ones`, `be:test_stdlib::test_qualified_reference_needs_no_import`, `be:test_extraction::test_duplicate_names_get_distinct_ids`, `fe:diagrams.test.ts 'shows the example packages and the imports'`. OE: every project (496 packages) |
| Namespace, membership and recursive imports | FULL | FULL | FULL | FULL | FULL | The IR keeps the import kind, visibility, `all`, recursion and filter flag. Private imports are visible inside the importing namespace and not re-exported. `import all` imports members regardless of visibility. An import whose target becomes visible through another import of the same namespace is resolved (S1). The Packages view draws every import from the actual importing namespace, also when that namespace is not a package (S1), or lists it in a notice. `be:test_stdlib::test_private_import_is_not_re_exported`, `be:test_resolution_semantics::{test_private_import_is_not_reexported, test_import_target_visible_through_another_import, test_import_all_ignores_visibility}`, `fe:stabilization.test.ts 'Packages view keeps every import'`. OE: `examples/Import Tests` |
| Filtered imports (`import X::*[@M]`) | FULL | PARTIAL | PARTIAL | PARTIAL | FULL | The filter condition is not evaluated. The import is treated as unfiltered and each occurrence is reported as `UNSUPPORTED_CONSTRUCT` (12 occurrences in 4 official projects). OE: `training/40. Filtering` |
| Aliases and imports of aliases | FULL | FULL | FULL | PARTIAL | FULL | `alias A for B` is an `Alias` element with an `Alias` relationship. A membership import of an alias (`import ShapeItems::Box;`) makes the aliased element visible under the alias name (S1). Aliases are not diagram nodes. The import edge keeps the import text. `be:test_extraction::test_redefinitions_and_aliases`, `be:test_resolution_semantics::test_membership_import_of_a_library_alias`. OE: `examples/Simple Tests/AliasTest.sysml`, `examples/Geometry Examples` |
| Element filters (`filter`) | FULL | PARTIAL | PARTIAL | PARTIAL | FULL | In a view or view definition the condition is kept as written (`details.filters`) and evaluated when it is built from metaclass classification tests (`@SysML::ActionUsage`) with `and`/`or`/`not`: an element passes `@T` when its metaclass is `T` or specializes it in the library metamodel (`SysML.sysml`), so `@SysML::ActionUsage` also keeps states. Other conditions (user metadata `@M`, comparisons) are not applied and are reported as `UNSUPPORTED_DETAIL`. A `filter` in a package body (filtering its imports) is still reported as `UNSUPPORTED_CONSTRUCT`. `be:test_extraction::{test_view_members_follow_expose_kind_recursion_and_filters, test_unsupported_view_filters_are_reported_and_not_applied, test_filter_in_a_package_body_is_still_reported}` |

### Structure

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Part definitions and part usages | FULL | FULL | FULL | FULL | NOT_APPLICABLE | Structure view (usage decomposition and definitions), Connections view. `be:test_extraction::{test_definitions_are_distinguished_from_usages, test_nested_parts_preserve_ownership_and_multiplicity}`, `fe:diagrams.test.ts 'structure diagram (example)'`. OE: 71 of 83 projects |
| Attributes, attribute definitions and values | FULL | FULL | FULL | PARTIAL | PARTIAL | Values are kept as source text, with a typed literal when the value is a single literal. Expressions are not evaluated. Attributes are shown as compartment rows, not as nodes. `be:test_example_integration::test_configuration_values_redefine_inherited_attributes`, `fe:diagrams.test.ts 'shows attribute values and ports from the model'` |
| Enumerations | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | `EnumerationDefinition` and `EnumeratedValue` elements. No enumeration diagram. Values appear in compartments and in the inspector. `be:test_resolution_semantics::test_import_target_visible_through_another_import`. OE: `training/06. Enumeration Definitions` |
| Items | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | Item usages are nodes in the Structure and Connections views. Item definitions are not nodes of their own. OE: `training/08. Items` |
| Ports, port definitions, conjugated ports, directions | FULL | FULL | FULL | FULL | NOT_APPLICABLE | Ports with modeled direction in the Connections view. `~P` typing keeps `conjugated`. The Pilot oracle accepts the viewer's `P` + conjugated as the Pilot's implicit `P::'~P'`. `be:test_extraction::test_ports_belong_to_the_correct_parts`, `fe:diagrams.test.ts 'attaches ports to the correct parts with modeled directions'` |
| Multiplicity | FULL | FULL | NOT_APPLICABLE | FULL | NOT_APPLICABLE | Text and bounds in the IR. Shown in node subtitles and rows. `be:test_extraction::test_nested_parts_preserve_ownership_and_multiplicity` |
| Occurrences, individuals, snapshots and time slices | FULL | FULL | PARTIAL | PARTIAL | NOT_APPLICABLE | `portionKind` and `individual` modifiers are extracted. Lookup inside a portion sees the features of the occurrence it is a portion of (S1). There is no occurrence or timeline diagram. `be:test_resolution_semantics::test_portion_sees_the_features_of_its_occurrence`. OE: `training/27. Occurrences`, `training/28. Individuals` |
| Cross subsetting (`crosses`, 2026-08) | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | Recorded as `CrossSubsetting` and resolved. It is deliberately not treated as a source of inherited features. Inspector only. 2 occurrences in 1 official project |

### Connections, interfaces and flows

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Connections (`connect`, n-ary connections) | FULL | FULL | FULL | FULL | FULL | Binary connections are edges, n-ary connections hub nodes. End references are resolved in the namespace that owns the connector, as the Pilot does (S1 corrected `connection : AB connect a to b`, which the viewer had resolved to the ends of `AB`). Ends that are not parts or ports of the context are listed in a notice. `be:test_extraction::test_connections_have_correct_endpoints_across_files`, `be:test_resolution_semantics::test_connector_ends_are_not_captured_by_library_link_features`, `fe:diagrams.test.ts 'draws exactly the modeled connections, interfaces and flows between ports'` |
| Interfaces and interface definitions | FULL | FULL | FULL | FULL | FULL | Interface edges and interface ends. `be:test_example_integration::test_ports_connections_interfaces_and_flows`. OE: `training/11. Interfaces` |
| Binding connectors (`bind`) | FULL | FULL | FULL | FULL | FULL | A binding from a context's own boundary port to a nested part's port crossed the diagram hierarchy and crashed the layout before S1. It is now laid out and kept. `fe:stabilization.test.ts 'Connections: binding from the context boundary port to a nested part port is kept and laid out'`. OE: `training/12. Binding Connectors` |
| Flows, succession flows, messages, payloads | FULL | FULL | PARTIAL | PARTIAL | FULL | `Flow`, `SuccessionFlow`, `Message` and `PayloadTyping` relationships. Chains through a message (`m.sourceEvent`) are resolved through its implicit library type (S1). Flows between action parameters or events are not drawn in the port-based Connections view, which lists them in a notice. There is no sequence diagram. A redefined `source`/`target` end of a typed flow is linked to a more general feature of the same redefinition chain than the Pilot uses (12 references). `be:test_resolution_semantics::test_chain_through_a_message_reaches_its_library_feature`, `fe:diagrams.test.ts 'renders flows of either metamodel release'`. OE: `training/13. Flows`, `training/21. Asynchronous Messaging` |
| Allocations | FULL | FULL | FULL | PARTIAL | PARTIAL | `Allocation` relationships. Drawn in the Connections view only when both ends are parts or ports of the context. Other allocations, for example of an action to a part, are listed in a notice. OE: `training/38. Allocation` |

### Behavior

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Actions and action definitions | FULL | FULL | FULL | FULL | NOT_APPLICABLE | Behavior view with nesting. `be:test_extraction::test_behaviour_successions_and_transitions`, `fe:diagrams.test.ts 'behavior diagram'` |
| Control flow: successions (`first`, `then`), guarded successions, fork, join, merge, decide | FULL | FULL | FULL | FULL | PARTIAL | `Succession`, `InitialSuccession` relationships and control-node elements. `start` and `done` are resolved to the inherited library features (S1) and drawn as pseudo nodes of the enclosing action or state. A `then` without a preceding occurrence is reported (`UNRESOLVED_SUCCESSION_SOURCE`). Guards are kept as text. `be:test_resolution_semantics::test_start_and_done_resolve_only_where_inherited`, `fe:stabilization.test.ts 'Behavior: start/done of an action or state are pseudo nodes of that action or state'`. OE: `training/16. Conditional Succession`, `training/17. Control` |
| Send, accept, assignment, if, while, for and terminate actions | FULL | PARTIAL | PARTIAL | PARTIAL | FULL | Name, kind and nesting are extracted. Payloads, conditions, receivers and assignment targets are not interpreted, and each occurrence is reported as `UNSUPPORTED_DETAIL` (83 occurrences). A reference to the action's own `payload` resolves to the library feature it redefines. Shown as Behavior nodes |
| States, state definitions, entry/do/exit actions | FULL | FULL | FULL | FULL | NOT_APPLICABLE | Nested states and state actions. A `first start then off;` inside a nested state crashed the layout before S1. `be:test_extraction::test_behaviour_successions_and_transitions`, `fe:stabilization.test.ts`. OE: `training/23. State Definitions`, `training/24. States` |
| Transitions (`accept`, `if`, `do`) | FULL | PARTIAL | PARTIAL | FULL | PARTIAL | `Transition` and `EntryTransition` relationships with source, target, and trigger, guard and effect as text. The trigger and effect features are not extracted as elements. A chain that ends in a transition's `accepter` or `effect` is linked to the library feature they redefine (3 references in the official examples). Not reported per occurrence. OE: `training/25. Transitions` |
| Perform and exhibit | FULL | FULL | FULL | FULL | NOT_APPLICABLE | `perform x;`, `exhibit x;` and `include x;` carry the effective name `x` (`details.effectiveName`, S1) and keep their stable anonymous ID. A feature redefined by an owned perform is not an inherited member (S1). Perform/exhibit edges in the Behavior view. `be:test_resolution_semantics::{test_perform_usage_is_named_by_the_performed_action, test_feature_redefined_by_an_owned_feature_is_not_inherited}` |
| Calculations | FULL | FULL | FULL | PARTIAL | PARTIAL | Calculation definitions and usages are Behavior nodes. Parameters are features. Result expressions are not evaluated. OE: `training/30. Calculations` |
| Constraints and `assert` | FULL | FULL | FULL | PARTIAL | PARTIAL | Constraint elements with typing. Constraint expressions are not evaluated. Inspector only. OE: `training/31. Constraints` |

### Requirements, cases and views

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Requirements, subjects, `assume`/`require`, concerns, `frame`, stakeholders | FULL | FULL | FULL | FULL | NOT_APPLICABLE | Requirements view (flat or grouped) and requirements table. `be:test_example_integration::test_requirements_and_satisfaction_claims`, `fe:diagrams.test.ts 'requirements diagram'`. OE: `training/32. Requirements`, `validation/08-Requirements` |
| Satisfaction (`satisfy`) | FULL | FULL | FULL | FULL | NOT_APPLICABLE | `Satisfy` relationships, shown as design claims, never as verification evidence. `be:test_extraction::test_requirements_satisfy_verify_and_dependency`, `fe:diagrams.test.ts 'draws explicit satisfy and verify relationships separately'`, `fe:components.test.tsx 'lists satisfaction claims of a requirement, and no evidence'` |
| Verification (`verify`, verification cases) | FULL | FULL | FULL | FULL | NOT_APPLICABLE | `Verify` relationships from the verification case. Shown as planned verification. Before S1, a `verify r` resolved to itself once it had an effective name. `be:test_resolution_semantics::test_verify_usage_does_not_resolve_to_itself`, `fe:components.test.tsx 'marks verification cases as planned and satisfy relationships as claims'` |
| Use cases, `include`, actors, objectives | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | Elements and references are extracted and resolved. There is no use case diagram. Actors appear as parts. OE: `training/35. Use Cases`, `validation/18-Use Case` |
| Analysis cases and trade studies | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | Inspector only. OE: `training/33. Analysis`, `validation/10-Analysis and Trades` |
| Views, viewpoints, renderings, `expose`, `render` | FULL | FULL | PARTIAL | PARTIAL | FULL | View, viewpoint and rendering elements are extracted. `expose` is an `Expose` relationship (import kind, recursion; it takes no part in name resolution). `render` is an anonymous `RenderingUsage` (keyword `render`) owned by the view and referencing the rendering (`Views::asInterconnectionDiagram`). Each view usage gets `details.view` with its rendering, exposes, filters and the exposed members that pass the supported filters, including the filters of its view definitions. Exposed members are the owned members (`X::*`), the element (`X`) and, with `::**`, all descendants; inherited members are not exposed (deviation: the standard includes them), and the view never exposes itself. A nested view inside a `render` block (`render asElementTable { view :>> columnView ... }`) now resolves to the rendering's feature (`Views::asElementTable::columnView`). The Views tab draws each view usage with exactly those members: `asInterconnectionDiagram` (and no render) nests members in the member that owns them, puts ports on parts and draws the modeled connections, interfaces, flows, bindings, allocations, successions, transitions (with initial/start/done pseudo nodes) and dependencies between shown members; connector usages are edges, not boxes. `asTreeDiagram` draws composition edges. Other renderings (`asElementTable`, `asTextualNotation`) are drawn as interconnection with a notice; n-ary connectors, viewpoints and nested views (`subviews`) are not drawn. The inspector shows a view's exposes, rendering, filters and member count. `be:test_extraction::{test_view_expose_render_and_filter_are_extracted, test_view_members_follow_expose_kind_recursion_and_filters, test_views_in_the_multi_fixture, test_nested_view_in_a_render_block_resolves}`, `fe:diagrams.test.ts 'view diagrams'`, `fe:components.test.tsx 'shows a SysML view as a diagram'`. OE: `training/42. Views`, `validation/11-View and Viewpoint`; Apollo 11 v1.0.0 (29 views) |
| Dependencies | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | `Dependency` element and relationships. Shown in the Packages view only as part of the aggregated cross-package references, including from a package to its own nested package (crashed the layout before S1), and in the Requirements view when one end is a requirement. Prefix metadata (`#refinement dependency A to B;`) is an anonymous `MetadataUsage` (keyword `#`) owned by the dependency and typed by the metadata definition (`ModelingMetadata::Refinement`); its name is in `details.metadataKeywords` of the dependency and in `attributes.metadata` of its relationships, and the Requirements view labels the edge «refinement». Dependencies between non-requirement elements (e.g. action to action) are not drawn. `be:test_extraction::test_prefix_metadata_on_dependency_is_extracted`, `fe:diagrams.test.ts 'labels a dependency with its prefix metadata (#refinement dependency)'`. OE: `training/37. Dependencies`, `examples/Vehicle Example` |

### Specialization and features

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Specialization (subclassification) | FULL | FULL | FULL | FULL | NOT_APPLICABLE | Specialization edges in the definitions view, inherited features in nodes. `be:test_example_integration::test_specialization_and_inherited_features`, `fe:diagrams.test.ts 'definition mode shows part definitions and typed compositions'` |
| Feature typing | FULL | FULL | FULL | FULL | NOT_APPLICABLE | 2670 typings in the official examples, all resolved. All 2612 that the Pilot oracle could match agree with the Pilot. `be:test_stdlib::test_unqualified_reference_through_import` |
| Subsetting | FULL | FULL | FULL | PARTIAL | NOT_APPLICABLE | Resolved and listed in the inspector. Subsetting has no diagram edge of its own |
| Redefinition, including implicitly named redefinitions (`:>> mass`) | FULL | FULL | FULL | PARTIAL | FULL | An inherited feature that is redefined by another inherited feature, or by an owned feature, is not an inherited member (S1). This removes false ambiguities. Shown as `:>>` in rows and subtitles. A same-named feature that does not redefine is reported (`NAME_HIDES_INHERITED_FEATURE`). `be:test_extraction::{test_redefinition_without_declared_name_takes_redefined_name, test_same_named_feature_without_redefinition_is_still_reported}`, `be:test_resolution_semantics::{test_redefined_inherited_feature_is_not_an_ambiguity, test_unrelated_inherited_features_remain_ambiguous}` |
| Feature chains (`a.b.c`) | FULL | FULL | PARTIAL | PARTIAL | FULL | Each segment is resolved in the namespace of the previous one, including inherited and implicitly inherited members, never by global name lookup. The IR keeps the resolved path. A segment that is not a feature is reported as `PARTIALLY_RESOLVED_REFERENCE` and names the segment. Remaining limits: members that only exist as non-extracted implicit features (a transition's trigger, a send action's payload). `be:test_resolution_semantics::{test_chain_through_a_message_reaches_its_library_feature, test_chain_member_that_does_not_exist_is_still_partial}` |
| Inherited features | NOT_APPLICABLE | FULL | FULL | PARTIAL | FULL | `derived.effectiveFeatures` lists owned and inherited features from explicit generals. Features inherited from library types are used for name resolution but deliberately not drawn. `be:test_example_integration::test_parts_are_visible_through_inheritance`, `fe:diagrams.test.ts 'distinguishes definitions from usages and marks inherited features'` |
| Implicit specializations | NOT_APPLICABLE | NOT_APPLICABLE | PARTIAL | NOT_APPLICABLE | NOT_APPLICABLE | Used for name lookup only (S1). The default library supertype of each element kind is taken from the Pilot's `ImplicitGeneralizationMap` (`backend/sysml_ir/implicit_generalizations/2026-08.json`). No relationship is added to the IR or the diagrams. Not modeled: the context-dependent variants (for example a binary connection definition specializing `BinaryConnection`, 1 reference in the official examples) and the implicit subsetting of usages that already have an explicit specialization. `be:test_resolution_semantics::{test_definition_inherits_from_its_implicit_library_supertype, test_definition_with_explicit_non_conforming_general_still_gets_its_default_supertype}` |
| Expressions | FULL | PARTIAL | NOT_SUPPORTED | PARTIAL | NOT_SUPPORTED | Expressions are kept as source text (single literals are typed). Names inside expressions are not resolved and expressions are not evaluated. No diagnostic is emitted per expression. A body expression (`{ in x : T; ... }`, e.g. after `->select`) is an anonymous `Expression` element that owns its parameters, so the same parameter name in two bodies is not a duplicate. This limitation is documented here and in the README. `be:test_extraction::test_metadata_usage_is_extracted_with_typing_and_redefined_features`, `be:test_extraction::test_body_expression_parameters_are_scoped_per_body`. OE: `training/29. Expressions`, `validation/15-Properties-Values-Expressions` |

### Variability, metadata and annotations

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Variations and variants | FULL | PARTIAL | PARTIAL | PARTIAL | PARTIAL | `variation` and variant usages are flagged. `variant x;` references are reported as `UNSUPPORTED_CONSTRUCT` (15 occurrences). Names that are visible only through variant scoping stay unresolved and are reported (3 references in `examples/Variability Examples`). Inspector only. OE: `training/36. Variability`, `validation/07-Variant Configuration` |
| Metadata definitions and usages (`metadata`, `@M`) | FULL | FULL | PARTIAL | PARTIAL | FULL | `MetadataUsage` with typing and redefined features. `be:test_extraction::test_metadata_usage_is_extracted_with_typing_and_redefined_features`. OE: `examples/Metadata Examples`, `training/39. Metadata` |
| Prefix metadata and user-defined keywords (`#M`), semantic metadata | FULL | PARTIAL | NOT_SUPPORTED | PARTIAL | FULL | Before `dependency` (`#refinement dependency`): extracted as a typed `MetadataUsage`, see Dependencies. Elsewhere: recorded by name (`details.metadataKeywords`, shown in the inspector) and reported as `UNSUPPORTED_CONSTRUCT` (106 occurrences in v0.1.0, one of them a `#refinement dependency` that is now extracted). The specialization that semantic metadata implies (`baseType`) is not applied. Names inherited only through it stay unresolved and are reported (for example `severity` in `training/41. Language Extension`, most of the 22 remaining references in the Arrowhead example). OE: `training/41. Language Extension`, `validation/14-Language Extensions` |
| Comments, documentation, `comment ... about` | FULL | PARTIAL | PARTIAL | PARTIAL | PARTIAL | `doc` and comments are attached to their owner and shown in the inspector. `comment about X` is an `Annotation` relationship. Named comments are not elements, so `about cmt` (a comment that annotates a comment) stays unresolved and is reported (2 references). OE: `examples/Comment Examples` |
| Textual representations (`rep`, `language`) | FULL | NOT_SUPPORTED | NOT_APPLICABLE | NOT_SUPPORTED | FULL | Reported as `UNSUPPORTED_CONSTRUCT` (3 occurrences) |

### Standard library and KerML

| Construct | Parsing | Extraction | Resolution | Visualization | Diagnostics | Evidence and limitations |
|---|---|---|---|---|---|---|
| Standard-library types and features | FULL | FULL | FULL | PARTIAL | FULL | The pinned library (94 files) is verified against its manifest and parsed. It is resolved like model files, but nothing is imported implicitly. Library packages appear in the Packages view only where the model imports or references them. The inspector shows library origin and release. A missing, modified or unknown library is reported. `be:test_stdlib::*` (14 tests), `be:test_example_integration::test_references_resolve_to_the_standard_library`, `fe:components.test.tsx 'shows library elements as external, with origin, release and source'` |
| KerML files (`.kerml`) | FULL | PARTIAL | PARTIAL | NOT_APPLICABLE | FULL | `.kerml` files are loaded only as standard library. The 58 KerML example files parse with the KerML grammar and are Pilot VALID. Standalone KerML relationship declarations (`specialization`, `subset`, `disjoint`, ...) are reported as `UNSUPPORTED_CONSTRUCT` |

## 3. Quantitative summary

All counts are reproducible with the commands in §6.

### By construct category (denominator: the 48 rows of §2)

Each row has five classifications, 240 in total (counted with `problems/stabilization-s1/harness/count_matrix.py`).

| Dimension | FULL | PARTIAL | NOT_SUPPORTED | NOT_APPLICABLE | NOT_VERIFIED |
|---|---|---|---|---|---|
| Parsing | 46 | 0 | 0 | 2 | 0 |
| Extraction | 36 | 9 | 2 | 1 | 0 |
| Resolution | 31 | 12 | 2 | 3 | 0 |
| Visualization | 18 | 26 | 2 | 2 | 0 |
| Diagnostics | 19 | 8 | 1 | 20 | 0 |
| **Total** | **150** | **55** | **7** | **28** | **0** |

`NOT_VERIFIED` is 0, but the evidence is not equally strong in every row. For items, use cases, analysis cases,
calculations, constraints, dependencies and allocations, `FULL` extraction and resolution rest on the 83-project
benchmark: every reference there was compared with the Pilot oracle. No focused unit test of their own exists for
these constructs. This is the weakest evidence in the matrix.

These are counts of assessed categories. They are **not** a percentage of the SysML v2 language. The 48 categories do
not have equal weight, and the list is not a complete inventory of the language.

### By instance in the official examples (denominator: 83 projects, 252 files of release 2026-08)

| Measure | Value |
|---|---|
| Construct categories of §2 that occur in the official examples | 48 of 48 |
| Element kinds extracted from the official examples | 84 (8114 elements) |
| Relationship types extracted | 25 (6230 relationships) |
| Element kinds that are not a node in any diagram (shown as compartment rows, ports, edges or in the inspector only) | 54 of 84 |
| Unsupported-construct notices (`UNSUPPORTED_CONSTRUCT` + `UNSUPPORTED_DETAIL`) | 256 in 26 projects, of 15 construct types (identical before and after S1) |
| Viewer resolution diagnostics on Pilot-valid examples | 249 before S1, 61 after S1 (no new diagnostic; classification of each in `problems/stabilization-s1/resolver_diagnostics_before_after.csv`) |
| References compared with the Pilot oracle | 5,373 declarative references (5,307 matched to a Pilot link) and 728 connector, succession or flow relationships (580 matched) |
| Matched references whose resolved target agrees with the Pilot | 5,249 declarative + 570 ends (S1); 5,106 + 515 before S1. No reference that agreed before S1 changed |
| Resolved references whose target differs from the Pilot's | 18 (S1); 41 before S1. All 18 are listed in `problems/stabilization-s1/resolver_diagnostics_before_after.csv` and §5 |

Element-producing grammar rules of the pinned grammar (`backend/sysml_ir/grammar_coverage/2026-08.json`, derived from
the official grammar). SysML: 154 rules, of which 95 are extracted as elements, 55 are kept as detail, relationship,
reference, expression or implicit data, and 4 are reported as unsupported. KerML: 72 rules (29, 30 and 13). No rule is
unclassified (`be:test_grammar_coverage::test_every_element_producing_rule_is_classified`).

## 4. Unsupported constructs and how they are reported

| Situation | What the viewer does | Where it appears |
|---|---|---|
| 1. Valid construct that is not extracted (filters outside views, `variant x;`, textual representations, KerML standalone relationship declarations) | `UNSUPPORTED_CONSTRUCT` (info) at each occurrence, with the source text | Diagnostics drawer, engine *Viewer extraction* |
| 1b. Extracted element whose details are not interpreted (send, accept, assignment, if, while, for, terminate) | `UNSUPPORTED_DETAIL` (info) at each occurrence | Diagnostics drawer |
| 1c. Prefix metadata (`#M`) on definitions and usages | Recorded by name, `UNSUPPORTED_CONSTRUCT` at each occurrence (on a dependency it is extracted, without diagnostic) | Diagnostics drawer, inspector |
| 2. Extracted construct with an unresolved reference | `UNRESOLVED_REFERENCE`, `MISSING_IMPORT`, `AMBIGUOUS_REFERENCE` (error) or `PARTIALLY_RESOLVED_REFERENCE` (warning). The relationship keeps its status, and nothing is guessed. The element gets a status badge | Diagnostics drawer, node badges, inspector |
| 3. Extracted construct without a graphical representation | No diagnostic. The element is listed in the model explorer and in the inspector. Edges that a view cannot draw are listed in the view's notices | Explorer, inspector, view notices |
| 4. Invalid syntax | `PARSE_ERROR` with file, line and column. Elements extracted from the error region are flagged (`ELEMENT_IN_ERROR_REGION`) | Diagnostics drawer, engine *ANTLR parser* |
| 5. Model rejected by the Pilot | `INVALID` with every Pilot issue, categorized as `SYNTAX`, `NAME_RESOLUTION` or `SEMANTIC` | Pilot badge and Diagnostics drawer, engine *SysML v2 Pilot* |
| 6. Valid construct whose support is not verified | None is known. The matrix contains no `NOT_VERIFIED` classification | — |

**Silent omissions.** S1 checked the claim that unsupported element-producing constructs are never dropped silently:

- *Holds at the grammar-rule level.* Every element-producing rule of the pinned grammar is extracted, kept as data or
  reported (`be:test_grammar_coverage::test_every_element_producing_rule_is_classified`), and the 256 notices on the
  official examples are identical before and after S1.
- *Not covered by that test:* semantics without an element-producing rule of its own. These are not reported per
  occurrence: expression evaluation and names inside expressions, the implicit trigger, effect and payload features of
  transitions and send/accept actions, the `baseType` of semantic metadata, and the context-dependent implicit
  specializations. They are documented in §2.
- *Two silent drops in the frontend were found and fixed in S1.* The Packages view lost import edges owned by
  non-package namespaces (7 official projects). The layout skipped any edge whose end node was missing. Both are now
  drawn or reported (`fe:stabilization.test.ts 'every Import relationship becomes an edge or a notice, never nothing'`,
  `LayoutResult.skippedEdges`).

## 5. Known differences from the Pilot

The viewer's resolver is not the Pilot. On the 83 official projects, the Pilot oracle finds these differences after S1.
None of them makes the viewer report an error that the Pilot does not report.

| Difference | References | Reason |
|---|---|---|
| Redefined `source`/`target` of a typed flow resolves to `Transfers::transfers::source` instead of `Flows::flows::source` | 12 | The Pilot also adds the implicit `Flows::flows` subsetting to flows that have an explicit redefinition. The viewer adds an implicit supertype to a usage only when it has no explicit specialization. Same redefinition chain |
| Chain ends in a transition's `accepter`/`effect` or a send action's `payload` | 4 | These features are not extracted. The viewer links the library feature that they redefine |
| `payload` of a binary flow definition | 1 | The binary variant `Flows::Message` of the implicit supertype is not modeled. The viewer uses the base `Flows::MessageAction` |
| Chain through an interface end (`lugNutCompositePort.lugNutPort`, both ends of one interface) | 1 | The Pilot links the redefining feature of the usage. The viewer links the definition's feature it redefines |
| Names visible through two candidates (a recursive import, or two imported packages) | 14 diagnostics | The Pilot silently links the first candidate in its scope order. The viewer reports `AMBIGUOUS_REFERENCE` and does not choose |

## 6. Reproducing the numbers

```bash
# official dataset (pinned)
git clone --depth 1 --branch 2026-08 https://github.com/Systems-Modeling/SysML-v2-Release.git release-2026-08
git -C release-2026-08 rev-parse HEAD     # fb97b754f29588b8e9c7a35f370880cd15eb29e7
# harness and reports of stabilization S1 (outside the published tree)
problems/stabilization-s1/harness/README.md
```

The harness runs the viewer's own images and CLIs. It runs no other tool except the pinned Pilot, which it also uses
as the oracle. See `problems/stabilization-s1/regression_results.md` for the exact commands and results. The harness
and reports are not part of the published repository.

The per-project results can be repeated with the published images and CLIs alone, one project at a time (a project's
dependency files from other directories must be added to the model directory):

```bash
docker run --rm --network none --tmpfs /opt/sysml-viewer/src/.cache:uid=1000,gid=1000 \
  -v "$PWD/release-2026-08/sysml/src:/data:ro" sysmlv2-viewer/backend:0.1.1 sh -c '
    cd .. && python validation/validate.py pilot "/data/training/08. Items"/*.sysml           # Pilot result
    cd backend && python -m sysml_ir extract --model-dir "/data/training/08. Items" --out /tmp/ir.json  # ANTLR + extraction
    python -c "import json; print(json.load(open(\"/tmp/ir.json\"))[\"summary\"])"'
```
