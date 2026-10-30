# SysML v2 Viewer v0.1.0

A lightweight, open-source, Docker-based viewer for textual SysML v2 models, with interactive diagrams, cross-file
resolution, source-linked diagnostics and validation against the official SysML v2 Pilot Implementation.

This is the first public release. It supports a documented subset of SysML v2 and does not claim conformance to the
specification.

## Main capabilities

- **Five interactive views**: Structure (decomposition and definitions), Connections, Requirements (diagram and
  table), Behavior and Packages, with automatic ELK layout, a model explorer, an inspector, search, a source view and
  SVG/PNG export.
- **One model, many files**: every `.sysml` file in `sysml/` is loaded as one project, with cross-file name
  resolution and the pinned SysML v2 standard library (release 2026-08).
- **Three validation layers, reported separately**:
  1. syntax, checked by an ANTLR 4 parser generated from the official Pilot grammar;
  2. extraction and reference-resolution diagnostics from the viewer itself;
  3. official validation with the SysML v2 Pilot Implementation 0.62.0.
- **Source-linked diagnostics**: every diagnostic names its engine, file and line, and opens the element or source
  location.
- **Reproducible toolchain**: the Pilot, standard library, grammar sources, ANTLR, base images and packages are all
  pinned by hash, digest or commit.

## Requirements

- Docker Engine with Docker Compose v2 (or Docker Desktop). No local Java, Node.js, Python or ANTLR.
- Network access for the first build only.
- About 1.5 GB of disk space.

## Installation

```bash
git clone <repository-url>
cd sysmlv2_viewer
docker compose build
docker compose up -d
```

Open http://localhost:3000. Replace the example in `sysml/` with your own `.sysml` files and click **⟳ Reload model**.

## Compatibility evidence

Tested against the 83 example projects (252 `.sysml` files) of the official
[SysML v2 release 2026-08](https://github.com/Systems-Modeling/SysML-v2-Release) (commit `fb97b754f295`):

| Measure | Result |
|---|---|
| ANTLR parsing | 83/83 |
| Extraction | 83/83 |
| Pilot `VALID` | 83/83 |
| Frontend (automated) and real browser | 83/83 |
| No unresolved reference in the viewer's resolver | 71/83 |

The 12 remaining projects are valid according to the Pilot. They use constructs the viewer supports only partially,
and their remaining diagnostics are documented in `docs/SYSML_V2_COVERAGE.md`. These results show that the official
examples load and render. They are not a statement of language conformance.

The automated suites passed for this release: 118 backend, 33 validation, 42 parser-generator and 51 frontend tests,
the TypeScript typecheck, and 33 Docker acceptance checks. The installation was verified from a fresh clone.

## Known limitations

- A documented subset of SysML v2. Unsupported constructs are reported as `UNSUPPORTED_CONSTRUCT` /
  `UNSUPPORTED_DETAIL`.
- Expressions, constraints and calculations are shown as text and not evaluated.
- The resolver does not apply semantic metadata (`baseType`), variant scoping or named connector ends, and it reports
  names visible through two candidates as ambiguous. The Pilot result is the reference for validity.
- No sequence, use case, timeline or view-rendering diagrams.
- Only `.sysml` files are loaded as model files (`.kerml` is used for the standard library only).
- One toolchain release (2026-08).
- The generated parser carries its historical identifier `generated-2026-08`, which is part of its byte-pinned
  artifacts. It is a name only.

## License

Apache License 2.0 for the project's own code. A few files with material derived from the SysML v2 Pilot
Implementation and standard library remain under the Eclipse Public License 2.0. The Docker build downloads further
third-party components under their own licenses. See `THIRD_PARTY_NOTICES.md`. No
Docker images are published with this release.
