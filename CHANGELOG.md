# Changelog

All notable changes to this project are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Prefix metadata on dependencies** (`#refinement dependency A to B;`). The annotation is extracted as an anonymous
  `MetadataUsage` owned by the dependency and typed by the metadata definition (`ModelingMetadata::Refinement`),
  instead of being recorded by name with an `UNSUPPORTED_CONSTRUCT` diagnostic. The Requirements view labels such
  edges «refinement», and the inspector shows the metadata of an element. On a 28-file model with 369 refinements this
  removes all 369 diagnostics; in the official examples it removes one (`Vehicle Example`).
- **Views: `expose`, `render` and `filter` are extracted and evaluated** (backend). `expose` is a new `Expose`
  relationship type (IR schema 1.2.0), `render` an anonymous `RenderingUsage` referencing the rendering
  (`Views::asInterconnectionDiagram`), and `filter` conditions are kept as written. Each view usage gets
  `details.view`: its rendering, exposes, filters and the exposed members that pass its filters (and those of its
  view definitions). Filters built from metaclass tests (`@SysML::ActionUsage`, with `and`/`or`/`not`) are evaluated
  against the metamodel in the standard library, so `@SysML::ActionUsage` also keeps states; other filters are not
  applied and are reported. Inherited members are not exposed. On a 28-file model with 29 views this removes all 84
  view diagnostics. A nested view inside a `render` block (`view :>> columnView`) now resolves.
- **Views tab** (frontend). Every view usage of the model can be opened as a diagram of exactly the elements it
  exposes and keeps: nested by ownership, with ports on parts and the modeled connections, flows, successions,
  transitions and dependencies between them (connector usages are edges). `asTreeDiagram` is drawn as a tree; other
  renderings and filters that are not applied are listed as notices. Double-clicking a view in the explorer opens it;
  the inspector shows its exposes, rendering and filters, and views have their own kind group and color.

### Fixed

- **Pilot validation no longer depends on the order of the input files.** The runner validated the files one at a
  time, and the Pilot adds a file's implicit relationships only when that file is validated, so a check could see
  another file with or without them. A model could be VALID in one order and INVALID in another: on a 28-file model
  the same files gave 16 or 68 errors. The runner (version 1.1.0) now transforms every input before validating any of
  them, and reports this as a `transform-inputs` phase. Both orders now give the complete result (68 errors).
- **Standard-library cache entries are written atomically.** An entry is written to a private temporary file and then
  renamed, so a build that shares the cache never reads a truncated entry; a failed write (disk full, read-only cache)
  leaves the extraction unchanged and no file behind.
- **A slow earlier answer no longer replaces a later one** in the frontend: a reload of the model, or the source view
  of a file, ignores the answer of a request that a newer one replaced (its result and its error).

### Changed

- **The diagram is fitted again when its area changes size** (a panel opened, closed or resized, or the window
  resized), unless the person has zoomed, panned or focused an element since the last layout. "Fit" resets this.

## [0.1.1] - 2026-12-02

Patch release: performance of large models and two fixes. No change to the supported language subset, the
toolchain or the IR schema.

### Changed

- **Faster layout of large diagrams.** Diagrams with more than 150 nodes and edges together use Brandes-Köpf node
  placement instead of network simplex. On a 28-file model (about 3,900 elements) the requirements diagram lays out
  in 1.6–3.1 s instead of 6–9 s, and the packages diagram in 1.7 s instead of 27 s. Smaller diagrams are laid out as
  before.
- ELK runs in a Web Worker in the browser, so laying out a large diagram no longer freezes the page.
- The last 8 layouts are cached: switching back to a view that was already laid out is immediate.
- Large diagrams render only the nodes and edges inside the viewport.
- The web server compresses the API responses and static assets with gzip (the model of the example above drops
  from 7.4 MB to 485 KB).

### Fixed

- **False `DUPLICATE_NAME` warning for body expression parameters.** In `s->select { in x : T; ... }->collect { in x :
  U; ... }` each `{ ... }` is its own namespace, but both `x` parameters were attached to the enclosing feature and
  reported as a duplicate. A body expression is now extracted as an anonymous `Expression` element that owns its
  parameters. This also removes the false warning in the official example `validation/07-Variant Configuration` and
  the one duplicate recorded for the standard library (`extractionNotes`).
- **The three Python test suites can run in one pytest session** (the combined command in `compose.yaml`). Their
  constants and helpers were imported with `from conftest import ...`, and only one `conftest` module can exist per
  session. They now live in `backend_support.py`, `validation_support.py` and `generator_support.py`.

## [0.1.0] - 2026-12-02

First public release.

### Added

- **Generic SysML v2 visualization** of textual models: Structure (decomposition and definitions), Connections,
  Requirements (diagram and table), Behavior and Packages views, with ELK automatic layout, a model explorer,
  an element and relationship inspector, search, source view and SVG/PNG export.
- **ANTLR parsing**: an ANTLR 4 parser generated at build time by the project's generator from the Xtext grammar of
  the SysML v2 Pilot Implementation `2026-08`. The 19 generated artifacts are reproduced byte for byte against pinned
  hashes.
- **Pilot validation**: official validation with the SysML v2 Pilot Implementation 0.62.0 (Xtext parsing, linking,
  every implemented `@Check` constraint). It runs in the background on every model change, and the results are
  `VALID`, `INVALID`, `VALIDATION_NOT_COMPLETED`, `TOOL_ERROR` or `NOT_RUN`. A failure is never reported as `VALID`.
- **Cross-file symbol resolution**: every `.sysml` file in `sysml/` is loaded as one project. Imports (namespace,
  membership, recursive, `all`, aliases), qualified names, inherited and implicitly inherited members, redefinitions
  and feature chains are resolved without guessing.
- **Standard-library integration**: the SysML v2 standard library of release `2026-08` (94 files), verified against a
  per-file SHA-256 manifest. References into the library are resolved and can be opened in the source view.
- **Diagnostic reporting**: one Diagnostics drawer for three engines (ANTLR parser, viewer extraction, SysML v2
  Pilot), with file and line, severity and engine filters, and navigation to the element or source location.
  Unsupported constructs are reported per occurrence (`UNSUPPORTED_CONSTRUCT`, `UNSUPPORTED_DETAIL`).
- **Official example compatibility testing**: against the 83 example projects of SysML-v2-Release `2026-08`
  (`fb97b75`): ANTLR, extraction, Pilot `VALID`, frontend and real-browser rendering 83/83; no unresolved reference
  in the viewer's resolver in 71/83.
- **Documented coverage and limitations**: `docs/SYSML_V2_COVERAGE.md` classifies 48 construct categories across
  parsing, extraction, resolution, visualization and diagnostics.
- Docker Compose deployment (`docker compose build && docker compose up -d`). The backend runs on an internal network
  without outbound access. The containers run read-only with health checks.
- Test suites (`scripts/test.sh`) and a Docker acceptance test (`scripts/acceptance.sh`).
- Licensing documentation: `THIRD_PARTY_NOTICES.md` and the EPL-2.0 text for derived
  material (`LICENSES/EPL-2.0.txt`).

### Fixed (stabilization before the first release)

- ELK layout crash on edges that cross the diagram hierarchy (13 official projects).
- Packages view: import edges owned by non-package namespaces were dropped silently (7 official projects).
- Resolver: implicit specializations from the standard library, KerML lookup rules (redefined features are not
  inherited, connector-end scope, portions, effective names of `perform`/`exhibit`, alias imports, import cycles,
  `import all`). False unresolved references on Pilot-valid official examples went from 249 to 61.
- A failed layout now clears the diagram and shows an explicit error instead of a stale diagram.
- `scripts/test.sh` and `scripts/acceptance.sh` are executable in a fresh clone.

### Changed

- Parser generator 1.0.1: neutral identifiers for the generated parser (package `sysml_parser`, manifest
  `parser-manifest.json`, provider `generated-2026-08`). The generated lexer, parser and listener code is
  byte-identical; only the grammar header changed, and the pinned hashes were updated.
