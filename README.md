# SysML v2 Viewer

A lightweight, open-source, Docker-based viewer for textual SysML v2 models, with interactive diagrams, cross-file
resolution, source-linked diagnostics and validation against the official SysML v2 Pilot Implementation.

Put your `.sysml` files in `sysml/`, start the application with Docker, and inspect the model at
`http://localhost:3000`.

> **Scope:** the viewer supports a documented subset of SysML v2, not the whole language, and does not claim
> conformance to the specification. See [Coverage](#coverage) and [Limitations](#limitations).

## Features

**Diagrams** (React Flow, automatic layout with ELK):

- **Structure**: part decomposition of a chosen root usage (usages, redefinitions, inherited features, attribute
  values, ports; expand and collapse), and a *Definitions* mode with part definitions, specializations and typed
  compositions.
- **Connections**: connections, interfaces, bindings and flows between ports inside a part or part definition, with
  port directions.
- **Requirements**: requirement definitions and usages, `satisfy` and `verify` relationships, and a requirements
  table.
- **Behavior**: actions and states with their modeled successions and transitions.
- **Packages**: packages, nesting, imports and the cross-package references that resolved.
- **Views**: each SysML `view` of the model as a diagram of exactly what it exposes (`expose`) and keeps (`filter`
  on metaclasses such as `@SysML::ActionUsage`), drawn as its `render` asks (interconnection or tree).

**Navigation**: a model explorer with name and kind filters, search, an element and relationship inspector,
navigation across files, a source view of model and standard-library files at the referenced location, SVG/PNG export
of the current diagram, and model reload.

Every diagram is built from elements and relationships that the parser and extractor found in the source files.
Nothing is inferred or added. A reference that cannot be resolved is reported as a diagnostic, not guessed.

## Validation

The viewer checks a model in three separate layers. Each diagnostic is labeled with the engine that produced it.

| Layer | Engine | What it checks | Where it appears |
|---|---|---|---|
| 1. Syntax | **ANTLR parser**: an ANTLR 4 parser that the project's own generator (`parser/generator`) produces at build time from the Pilot's Xtext grammar of the pinned release. The generated grammar is reproduced byte for byte against pinned hashes | Lexing and parsing of each file on its own | Diagnostics drawer, engine *ANTLR parser* (`PARSE_ERROR`, with file, line and column) |
| 2. Extraction and resolution | **Viewer extraction** (`backend/sysml_ir`) | Cross-file name resolution against the model and the standard library: unresolved, ambiguous and missing-import references, constructs the viewer does not extract, standard-library problems | Diagnostics drawer, engine *Viewer extraction* |
| 3. Official validation | **SysML v2 Pilot Implementation** 0.62.0 (`validation/`) | Xtext parsing, linking of all files together with the standard library, and every `@Check` constraint the pinned Pilot release implements | Diagnostics drawer, engine *SysML v2 Pilot*, and the *Pilot* status in the toolbar |

The three results answer different questions:

- A file that the ANTLR parser accepts is only **syntactically** acceptable. Parsing does not make a model
  semantically valid.
- The extraction diagnostics come from the viewer's own resolver. It is not an official validator.
- A Pilot result of `VALID` means only that the checks the Pilot implements reported no errors. It is not a proof of
  conformance to the SysML v2 specification. It also says nothing about whether the modeled system meets its
  requirements: the viewer shows `satisfy` and `verify` relationships as modeled claims and plans, not as evidence.

The Pilot runs in the background whenever the model files change, or when you click *Re-run*. A run takes a few
seconds. While it runs, any earlier result stays on screen marked *re-running*/*outdated*. The possible results are:

| Result | Meaning |
|---|---|
| `VALID` | Every phase completed, both built-in canaries fired, and the Pilot reported no errors |
| `INVALID` | One or more errors, each categorized as `SYNTAX`, `NAME_RESOLUTION` or `SEMANTIC` (with the constraint name) |
| `VALIDATION_NOT_COMPLETED` | The Pilot ran, but an input, a phase or a canary did not complete (for example, a timeout) |
| `TOOL_ERROR` | Infrastructure failure: Java, the Pilot jar, the standard library or the runner is missing, modified or crashed. The reason and the runner output are shown |
| `NOT_RUN` | No `.sysml` files in the model directory |

A failure is never shown as success. If the parser, Pilot and standard library do not all belong to the pinned
release, the backend health check fails and the stack does not report itself healthy.

## Requirements

- Docker Engine with Docker Compose v2 (Docker Desktop on Windows and macOS). Nothing else: no local Java, Node.js,
  Python or ANTLR installation is used.
- Network access during the first `docker compose build`, to download the base images, Python and npm packages, the
  Pilot distribution and the grammar sources. Every download is pinned by digest, hash or commit.
- About 1.5 GB of disk space for the images (backend about 0.93 GB, web about 56 MB, the optional frontend test image
  about 0.35 GB), plus the Docker build cache.

## Quick start

```bash
git clone git@github.com:pepe-olivert/sysmlv2_viewer.git
cd sysmlv2_viewer
docker compose build
docker compose up -d
```

Then open **http://localhost:3000**.

The first build takes a few minutes, depending on the network. It generates the ANTLR parser and checks that the
result is byte-identical to the pinned artifacts. It also downloads and verifies the Pilot, and parses the standard
library once. `docker compose up -d` returns when the backend is healthy, and the example model in `sysml/` loads
automatically.

Once built, the viewer needs no network access. The backend is attached only to an internal Docker network with no
outbound route, and the frontend loads nothing from outside the local origin.

To use another port or interface, set `SYSML_VIEWER_PORT=3100` or `SYSML_VIEWER_BIND=0.0.0.0`, either in the shell or
in a `.env` file next to `compose.yaml`. By default the port is bound to `127.0.0.1` only.

To stop the viewer:

```bash
docker compose down
```

## Loading models

1. Put your `.sysml` files in `sysml/`. Subdirectories are allowed. All files are loaded together as **one project**,
   so packages in different files can import and reference each other. You can delete or replace the bundled example
   (a small weather station model, also kept in `examples/weather-station/`). No configuration change is needed.
2. Click **⟳ Reload model** in the viewer, or reload the page. Edited, added and removed files are picked up without
   a rebuild or a restart. The Pilot validation then runs again on the changed model.

The backend mounts `sysml/` read-only and never writes to it. To view a directory elsewhere, start the application
with `SYSML_MODEL_PATH=/path/to/model docker compose up -d`.

References to the SysML v2 standard library, for example `private import ScalarValues::Real;`, are resolved against
the bundled library of the pinned release.

## Diagnostics

Click **Diagnostics** in the toolbar. The drawer contains:

- a summary: files, elements, resolved and unresolved relationships, parse errors;
- the **official validation** status: Pilot version, result, reason, a *Re-run* button and, for `TOOL_ERROR`, the
  runner output;
- one table with the diagnostics of all three engines. Each row names its engine (*ANTLR parser*, *Viewer
  extraction*, *SysML v2 Pilot*), severity, code, location and message. Filter by engine and by severity. Click a row to
  open the element, the relationship or the source location.

The drawer opens by itself when the model has syntax errors. Elements with unresolved references carry a status badge
in the diagrams and the inspector.

How to read the results: fix `PARSE_ERROR`s first, because elements in an error region may be incomplete
(`ELEMENT_IN_ERROR_REGION`). An extraction error that the Pilot does not report usually points to a construct the
viewer supports only partially (see the coverage document). In that case the Pilot result is the reference for
validity. `UNSUPPORTED_CONSTRUCT` and `UNSUPPORTED_DETAIL` (info) mark valid constructs the viewer does not extract or
interpret.

## Compatibility

The viewer was tested against the 83 example projects (252 `.sysml` files) of the official SysML v2 release
[`2026-08`](https://github.com/Systems-Modeling/SysML-v2-Release), commit
`fb97b754f29588b8e9c7a35f370880cd15eb29e7`. Each project was loaded with its cross-directory dependencies.

| Measure | Result |
|---|---|
| ANTLR parsing without errors | 83/83 |
| Extraction | 83/83 |
| Pilot `VALID` | 83/83 |
| Frontend: all views built and laid out (automated) | 83/83 |
| Real browser: all views rendered, source navigation | 83/83 |
| No unresolved reference in the viewer's own resolver (strict pipeline) | 71/83 |
| Layout crashes / silently dropped import edges | 0 / 0 |

In the 12 remaining projects, the viewer's resolver still reports 61 references, all in models the Pilot accepts.
They involve constructs the viewer supports only partially: semantic metadata, variant scoping, `expose`/`render`,
named comments and connector ends, and names that are visible through two candidates. All 61 are documented in the
coverage document.

These results show that the official examples load and render. They are **not** a statement of conformance to the
SysML v2 language: the examples do not exercise every construct, and passing them does not mean every construct is
supported. The benchmark was recorded during stabilization S1 and repeated for this release with the same pinned dataset.

## Coverage

[`docs/SYSML_V2_COVERAGE.md`](docs/SYSML_V2_COVERAGE.md) assesses 48 construct categories (packages and imports,
structure, connections and flows, behavior, requirements and cases, specialization and features, variability,
metadata, the standard library). It classifies five dimensions separately for each: parsing, extraction, name
resolution, visualization and diagnostics. The values are `FULL`, `PARTIAL`, `NOT_SUPPORTED` or `NOT_APPLICABLE`.
Each classification cites the tests and official examples it is based on. The document also lists the known
differences from the Pilot and explains how unsupported constructs are reported.

## Tests

All test suites run in Docker:

```bash
scripts/test.sh          # backend, validation and parser-generator tests (pytest), frontend tests (vitest) and typecheck
scripts/acceptance.sh    # Docker acceptance test through http://localhost:3000 (builds, starts, checks, leaves the stack running)
```

`scripts/test.sh --no-build` and `scripts/acceptance.sh --no-build` reuse images that are already built.
`scripts/acceptance.sh` makes its edits on a scratch copy of the example in `acceptance-output/` (git-ignored). It
loads your `sysml/` but never modifies it. It checks the containers' health, the three validation layers (including a
syntax error, an unresolved reference and a semantic error that only the Pilot detects), source navigation, reload, an
empty model, a missing Pilot installation and that the backend has no outbound network.

To run single suites:

```bash
docker run --rm sysmlv2-viewer/backend:0.1.1 python -m pytest -p no:cacheprovider -q ../backend/tests
docker run --rm sysmlv2-viewer/backend:0.1.1 python -m pytest -p no:cacheprovider -q ../validation/tests
docker run --rm sysmlv2-viewer/backend:0.1.1 python -m pytest -p no:cacheprovider -q ../parser/generator/tests
docker compose --profile test run --rm frontend-tests
```

The official validation can also be run from the command line, for example to validate a set of files in CI:

```bash
docker compose run --rm backend sh -c 'cd .. && python validation/validate.py pilot sysml/*.sysml'
```

`validate.py pilot` exits with 0 = `VALID`, 1 = `INVALID`, 2 = `VALIDATION_NOT_COMPLETED`, 3 = `TOOL_ERROR`.

## Toolchain versions

All versions are pinned in [`toolchain/release.json`](toolchain/release.json) and the files it references. Every
download is checked against a SHA-256 hash or an immutable commit.

| Component | Version | Pin |
|---|---|---|
| SysML v2 Pilot Implementation | 0.62.0 (tag `2026-08`, commit `692170b`) | conda package `jupyter-sysml-kernel-0.62.0`, SHA-256 of the archive and of the jar ([`toolchain/pilot.lock.json`](toolchain/pilot.lock.json)) |
| SysML v2 standard library | release `2026-08` (SysML-v2-Release `fb97b75`), 94 files | SHA-256 of every file ([`backend/sysml_ir/stdlib_manifests/2026-08.json`](backend/sysml_ir/stdlib_manifests/2026-08.json)) |
| ANTLR parser | generated from the Pilot `2026-08` grammar with ANTLR 4.13.2 | grammar sources (SHA-256 and commit), ANTLR jar (SHA-256), 19 generated artifacts reproduced byte for byte ([`parser/generator/releases/2026-08.json`](parser/generator/releases/2026-08.json)) |
| ANTLR Python runtime | 4.13.2 | [`docker/backend/requirements.txt`](docker/backend/requirements.txt) |
| Java | Eclipse Temurin 21.0.12 | base image digest |
| Python | 3.12.14 | base image digest |
| Node.js (build) / nginx (runtime) | 22.23.2 / 1.28.2 | base image digests; npm packages from `frontend/package-lock.json` |

## Project layout

```
sysml/                 your model (initially a copy of the example)
examples/              the bundled example model (used by the tests)
backend/               model API and extraction pipeline (Python, standard library + ANTLR runtime)
frontend/              React viewer
parser/generator/      ANTLR 4 grammar generator (Pilot Xtext grammar -> ANTLR 4)
validation/            Pilot runner (Python driver + Java runner) and its CLI
toolchain/             pinned release definition, installer, consistency checks
docker/                Dockerfiles and nginx configuration
scripts/               test and acceptance scripts
docs/                  SysML v2 language coverage
```

## Limitations

- **Language subset.** The extractor covers the constructs used by the five diagram types. Every other
  element-producing grammar rule is either kept as data of its owner or reported as `UNSUPPORTED_CONSTRUCT` /
  `UNSUPPORTED_DETAIL` at each occurrence (for example `expose`, `render`, element filters, `variant x;`, textual
  representations, and the details of send, accept, assignment, if, while, for and terminate actions).
- **Expressions are not evaluated.** Expressions, constraints and calculations are shown as text. Names inside
  expressions are not resolved, and no diagnostic is emitted per expression.
- **Resolver.** The resolver applies the implicit specializations of the standard library (taken from the Pilot) for
  name lookup only. It does not apply semantic metadata (`#keyword` with `baseType`), variant scoping or named
  connector ends. It reports a name visible through two candidates as ambiguous where the Pilot silently uses the
  first one. Semantics without a grammar rule of their own (the implicit trigger, effect and payload features) are
  documented but not reported per occurrence. The Pilot result remains the reference for validity.
- **No specialized diagrams** for sequences and messages, use cases, occurrences and timelines, analysis and
  verification cases, or views and viewpoints. These elements are extracted and shown in the explorer and the
  inspector. Views are not rendered. Allocations are drawn only between parts and ports of one context (for example,
  not from an action to a part), and flows between action parameters are listed in a notice, not drawn.
- **Files.** Only `.sysml` files in the model directory are loaded. `.kerml` is supported for the standard library
  only.
- **One toolchain release** (2026-08) is installed. A different Pilot release needs a new release definition, a
  regenerated parser and a library manifest.
- **Large models.** The model is rebuilt in full on every change, and an official validation run takes several seconds
  or more.

## License

The source code of this project is licensed under the [Apache License 2.0](LICENSE).
Copyright 2026 Jose Olivert-Iserte and Universidad Carlos III de Madrid (see [NOTICE](NOTICE)).

A few files contain material derived from the SysML v2 Pilot Implementation and standard library. They remain under
the [Eclipse Public License 2.0](LICENSES/EPL-2.0.txt) and are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The Docker build downloads further third-party components (the Pilot,
the standard library, the grammar sources, npm and Python packages, base images). These are not part of this
repository, but they are included in the images you build. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before
you redistribute images or host the viewer for others.
