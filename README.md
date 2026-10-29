# SysML v2 Viewer

An interactive, browser-based viewer for SysML v2 textual models, with three separate layers of validation:
a project-owned ANTLR 4 parser, the viewer's own extraction and name-resolution diagnostics, and the official
[SysML v2 Pilot Implementation](https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation).

Put your `.sysml` files in `sysml/`, start the application with Docker, and inspect the model at
`http://localhost:3000`.

> **Status:** the viewer has been tested with the bundled example, its test fixtures and the standard library of the
> pinned release. It is not a complete SysML v2 implementation and does not claim conformance to the specification.

## Features

**Diagrams** (React Flow, automatic layout with ELK):

- **Structure**: part decomposition (usages, redefinitions, inherited features, attribute values, ports; expand and
  collapse) and part definitions with their compositions.
- **Connections**: connections, interfaces and flows between ports inside a part or part definition, with port
  directions.
- **Requirements**: requirement definitions and usages, `satisfy` and `verify` relationships, and a requirements table.
- **Behavior**: actions and states with their modeled successions and transitions.
- **Packages**: packages, nesting, imports and the cross-package references that resolved.

**Navigation**: model element explorer with name and kind filters, search, element and relationship inspector,
navigation across files, source view of model and standard-library files at the referenced location, SVG/PNG export
of the current diagram, and model reload.

Every diagram is built from elements and relationships that the parser and extractor found in the source files.
Nothing is inferred or added. A reference that cannot be resolved is reported as a diagnostic, not guessed.

## Validation architecture

| Layer | Engine | What it checks | Where it appears |
|---|---|---|---|
| 1. Syntax | **ANTLR parser**: ANTLR 4 grammar generated at build time from the Pilot's own Xtext grammar (`parser/generator`) | Lexing and parsing of each file on its own | Diagnostics drawer, engine *ANTLR parser* (`PARSE_ERROR`, with file, line and column) |
| 2. Extraction | **Viewer extraction** (`backend/sysml_ir`) | Cross-file name resolution against the model and the standard library: unresolved, ambiguous and missing-import references, constructs the viewer does not extract, standard library problems | Diagnostics drawer, engine *Viewer extraction* |
| 3. Official | **SysML v2 Pilot Implementation** (`validation/`) | Xtext parsing, linking of all files together with the standard library, and every `@Check` constraint the Pilot release implements | Diagnostics drawer, engine *SysML v2 Pilot*, and the *Pilot* status in the toolbar |

Each diagnostic is labeled with the engine that produced it. These results are not interchangeable:

- A file that the ANTLR parser accepts is only **syntactically** acceptable. Successful parsing does not mean the
  model is semantically valid.
- The viewer's extraction diagnostics come from the viewer's own resolver. It is not an official validator.
- A Pilot result of `VALID` means only that the Pilot's implemented checks reported no errors. It is not a proof of
  conformance to the SysML v2 specification.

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

- Docker Engine with Docker Compose v2 (Docker Desktop on Windows and macOS)
- Network access during the first `docker compose build` only, to download base images, Python and npm packages, the
  Pilot distribution and the grammar sources
- About 1.5 GB of disk space for the images (backend about 0.93 GB, web about 56 MB, the optional frontend test image
  about 0.35 GB), plus the Docker build cache

No local Java, Node.js, Python or ANTLR installation is needed.

## Installation and startup

```bash
git clone <repository-url>   # placeholder: the public repository URL is not yet defined
cd sysmlv2_viewer
docker compose build
docker compose up -d
```

Then open **http://localhost:3000**.

The first build takes several minutes. It generates the ANTLR parser and checks that the result is byte-identical to
the pinned artifacts, downloads and verifies the Pilot, and parses the standard library once. `docker compose up -d`
returns when the backend is healthy, and the example model loads automatically.

To use another port or interface, set `SYSML_VIEWER_PORT=3100` or `SYSML_VIEWER_BIND=0.0.0.0`, either in the shell or
in a `.env` file next to `compose.yaml`.

## Working with your own model

1. Put your `.sysml` files in `sysml/`. Subdirectories are allowed. All files are loaded together as one project, so
   packages in different files can import and reference each other. You can delete or replace the example files. No
   configuration change is needed.
2. Click **⟳ Reload model** in the viewer, or reload the page. Edits to files, and added or removed files, are picked
   up without a rebuild. The Pilot validation then runs again for the changed files.

The backend mounts `sysml/` read-only and never writes to it. To view a directory elsewhere, start the application
with `SYSML_MODEL_PATH=/path/to/model docker compose up -d`.

References to the SysML v2 standard library, for example `private import ScalarValues::Real;`, are resolved against
the bundled library of the pinned release.

## Viewing diagnostics

Click **Diagnostics** in the toolbar. The drawer contains:

- a summary: files, elements, resolved and unresolved relationships, parse errors;
- the **official validation** status: Pilot version, result, reason, a *Re-run* button and, for `TOOL_ERROR`, the
  runner output;
- one table with the diagnostics of all three engines. Filter it by engine and by severity, and click a row to open
  the element, the relationship or the source location.

The drawer opens by itself when the model has syntax errors.

## Stopping

```bash
docker compose down
```

## Running the tests

```bash
scripts/test.sh          # backend, validation and parser-generator tests (pytest) and frontend tests (vitest + typecheck)
scripts/acceptance.sh    # Docker acceptance test through http://localhost:3000 (builds, starts, checks, leaves the stack running)
```

Both scripts need only Docker. `scripts/acceptance.sh` makes its edits on a scratch copy of the example in
`acceptance-output/` (git-ignored). It loads your `sysml/` but never modifies it.

To run single suites:

```bash
docker run --rm sysmlv2-viewer/backend:0.1.0 python -m pytest -p no:cacheprovider -q ../backend/tests
docker run --rm sysmlv2-viewer/backend:0.1.0 python -m pytest -p no:cacheprovider -q ../validation/tests
docker run --rm sysmlv2-viewer/backend:0.1.0 python -m pytest -p no:cacheprovider -q ../parser/generator/tests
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

At runtime the backend is connected only to an internal Docker network and has no outbound network access.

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

## SysML v2 Language Coverage

The viewer supports a documented subset of SysML v2, not the whole language. For each construct family (packages and
imports, structure, connections and flows, behavior, requirements and cases, specialization and features, variability,
metadata, the standard library), [`docs/SYSML_V2_COVERAGE.md`](docs/SYSML_V2_COVERAGE.md) classifies parsing,
extraction, name resolution, visualization and diagnostics separately as `FULL`, `PARTIAL`, `NOT_SUPPORTED` or
`NOT_APPLICABLE`. Each classification cites the tests and official examples it is based on. The document also lists
the known differences from the Pilot and explains how unsupported constructs are reported.

Measured on the 83 example projects of the official release 2026-08: every project parses with the ANTLR parser, is
extracted and renders all six views in a real browser, and the Pilot reports it VALID. The viewer's own resolver
still reports 61 references, all on Pilot-valid models. They involve constructs that the viewer supports only partially
(see the coverage document).

## Limitations

- The extractor covers the SysML v2 constructs used for the five diagram types. Every other element-producing grammar
  rule is either kept as data of its owner or reported as `UNSUPPORTED_CONSTRUCT` / `UNSUPPORTED_DETAIL` at each
  occurrence. Semantics that have no grammar rule of their own are documented in the coverage document but not
  reported per occurrence: expressions, the implicit trigger, effect and payload features, and semantic metadata.
- The resolver models the implicit specializations of the standard library (taken from the Pilot) for name lookup
  only. It does not apply semantic metadata (`#keyword` with `baseType`), variant scoping, or named connector ends, and
  it reports a name visible through two candidates as ambiguous where the Pilot silently uses the first one. The
  Pilot result remains the reference for validity.
- Expressions, constraints and calculations are shown as text and are not evaluated.
- Only `.sysml` files in the model directory are loaded. `.kerml` is supported for the standard library only.
- Only one toolchain release (2026-08) is installed. A different Pilot release needs a new release definition, a
  regenerated parser and a library manifest.
- Large models: the IR is rebuilt in full on every change, and an official validation run takes several seconds or
  more.

## License

The source code of this project is licensed under the [Apache License 2.0](LICENSE).

The build downloads third-party components, including the SysML v2 Pilot Implementation and its standard library
(EPL-2.0), and generates the parser from the Pilot's grammar. These components are not part of this repository, but
they are included in the Docker images that you build. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before
redistributing images.
