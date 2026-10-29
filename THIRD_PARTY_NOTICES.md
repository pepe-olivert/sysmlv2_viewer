# Third-party components and notices

This file lists facts about third-party material. It is not legal advice.

The project's own source code is licensed under the Apache License 2.0 ([LICENSE](LICENSE)). The repository does not
vendor third-party code. Third-party components are downloaded at build time, verified against pinned hashes, and
included only in the Docker images you build locally.

## Material in this repository derived from third-party sources

| File(s) | Content | Origin and license |
|---|---|---|
| `parser/generator/patches/P-0001-SL_NOTE-excludes-ML_NOTE.json` | One lexer rule body (`RULE_SL_NOTE`), as found upstream and as patched | Derived from the Xtext grammar of the SysML v2 Pilot Implementation (2026-08: EPL-2.0; 2024-04.1: LGPL-3.0) |
| `backend/sysml_ir/grammar_coverage/*.json` | Lists of grammar rule names | Derived from the same grammars |
| `backend/sysml_ir/stdlib_manifests/*.json` | File names and SHA-256 hashes of the standard library files | Facts about SysML-v2-Release / Pilot `sysml.library` |
| `parser/generator/releases/*.json`, `toolchain/*.json` | URLs, commit ids and hashes of the upstream artifacts | Facts about the upstream releases |

Everything else, including the test models, the example model and the generator itself, is original to this
project.

## Components downloaded at build time (included in the Docker images)

| Component | Version | License (as stated upstream) | Used for |
|---|---|---|---|
| [SysML v2 Pilot Implementation](https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation), conda package `jupyter-sysml-kernel` | 0.62.0 (tag `2026-08`) | EPL-2.0 (repository `LICENSE` at the pinned commit). The fat jar also bundles third-party libraries under their own licenses, for example Apache-2.0 (`META-INF/LICENSE.txt`) and PlantUML classes | Official validation (Java) |
| SysML v2 standard library (`sysml.library`) | release `2026-08` | Shipped in the Pilot repository and conda package (EPL-2.0) | Name resolution in the viewer and the Pilot |
| Pilot grammar sources (`InternalSysML.g`, `InternalKerML.g`, `*.xtext`) | Pilot `2026-08` (also `2024-04.1`, test input only) | EPL-2.0 (2026-08), LGPL-3.0 (2024-04.1) | Input of the parser generator |
| Generated ANTLR parser (`sysml_parser`, the package name written by the generator) | generated from the Pilot `2026-08` grammar | A derivative of the EPL-2.0 grammar. It exists only inside the image | Syntax validation and extraction |
| ANTLR tool | 4.13.2 | BSD-3-Clause | Parser generation (build time) |
| `antlr4-python3-runtime` and other Python packages (`docker/backend/requirements.txt`) | pinned | BSD-3-Clause, MIT, Apache-2.0 and others; see each package | Backend, tests |
| npm packages (`frontend/package-lock.json`): React, @xyflow/react, elkjs, html-to-image and their dependencies | pinned | runtime dependencies: MIT (21), ISC (8), BSD-3-Clause (1), **EPL-2.0 (elkjs)** | Frontend (bundled into the web image) |
| Base images: `python:3.12-slim-bookworm` (Debian), `eclipse-temurin:21` (GPL-2.0 with Classpath Exception), `node:22`, `nginxinc/nginx-unprivileged` (nginx: BSD-2-Clause) | pinned by digest | as stated by each image | Runtime and build environments |

## Redistributing images

Building and running the images on your own machine does not redistribute anything. If you publish an image, for
example by pushing it to a registry, you also distribute the components above. Before you do that, review at least:

- the EPL-2.0 conditions for the Pilot, the standard library, the generated parser and elkjs (source availability,
  license notices);
- the licenses of the libraries bundled in the Pilot fat jar and conda package;
- the licenses of the base images and of the Python and npm packages.

No images are published by this project.
