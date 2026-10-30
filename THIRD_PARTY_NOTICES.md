# Third-party components and notices

This file lists facts about third-party material in this repository and in the Docker images it builds. It is not
legal advice.

The project's own source code is licensed under the Apache License 2.0 ([LICENSE](LICENSE)). The repository does not
vendor third-party source code or binaries. It contains a small amount of material derived from the SysML v2 Pilot
Implementation and the SysML v2 standard library, listed below. That material remains under its original license,
the Eclipse Public License 2.0, whose text is in [LICENSES/EPL-2.0.txt](LICENSES/EPL-2.0.txt).

## SysML v2 Pilot Implementation and SysML v2 Release

- SysML v2 Pilot Implementation: <https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation>
- SysML v2 Release (standard library `sysml.library`, example models): <https://github.com/Systems-Modeling/SysML-v2-Release>

At the pinned release `2026-08` (Pilot commit `692170b71867353b8f90341e61556f49a5beb0e5`, Release commit
`fb97b754f29588b8e9c7a35f370880cd15eb29e7`), both repositories are licensed under the **Eclipse Public License 2.0**.
The SysML v2 Release README states that "the Jupyter and Eclipse software and all included KerML and SysML v2 models in
this repository are licensed by the respective copyright holders [...] under the Eclipse Public License (EPL) v2.0",
and lists these copyright holders:

> Copyright © 2019-2021 California Institute of Technology (Jet Propulsion Laboratory)<br>
> Copyright © 2019-2026 DEKonsult<br>
> Copyright © 2019-2021 IncQuery Labs Ltd.<br>
> Copyright © 2019-2026 Intercax LLC<br>
> Copyright © 2019-2021 Itemis<br>
> Copyright © 2019-2026 Mgnite Inc.<br>
> Copyright © 2019-2026 Model Driven Solutions, Inc.<br>
> Copyright © 2019-2026 SAF Consulting<br>
> Copyright © 2022 Siemens AG<br>
> Copyright © 2021-2025 Twingineer LLC

The Pilot grammar sources carry the notice "SysML 2 Pilot Implementation, Copyright (c) 2018-2025 Model Driven
Solutions, Inc., Copyright (c) 2018 IncQuery Labs Ltd., Copyright (c) 2019 Mgnite Inc.", licensed under EPL-2.0.

The older release `2024-04` / Pilot `2024-04.1` was licensed under LGPL-3.0. This repository uses it only as pinned
test input of the parser generator: hashes, URLs and grammar rule names. No LGPL-3.0 text is stored in this
repository. The standard-library excerpts in the 2024-04.1 test fixture are also contained verbatim in the EPL-2.0
release 2026-08.

### Material in this repository derived from these projects (EPL-2.0)

| File(s) | Content | Derived from |
|---|---|---|
| `parser/generator/patches/P-0001-SL_NOTE-excludes-ML_NOTE.json` | One lexer rule body (`RULE_SL_NOTE`), as found upstream and as patched | Pilot grammar `InternalSysML.g` / `InternalKerML.g` |
| `backend/sysml_ir/grammar_coverage/*.json` | Lists of grammar rule names | Pilot grammars |
| `backend/sysml_ir/implicit_generalizations/2026-08.json` | Mapping from element kind to default library supertype | `org.omg.sysml.util.ImplicitGeneralizationMap` of Pilot 0.62.0 |
| `frontend/tests/fixtures/*.json`, `frontend/tests/fixtures/releases/2024-04.1/*.json` | Names, qualified names, source locations and 51 documentation comments (about 6,000 characters) of standard-library elements, as extracted by the viewer | SysML v2 standard library (`sysml.library`), release 2026-08 |
| `backend/sysml_ir/stdlib_manifests/*.json` | File names and SHA-256 hashes of the standard-library files | Facts about `sysml.library` |
| `parser/generator/releases/*.json`, `toolchain/*.json` | URLs, commit ids and hashes of the upstream artifacts | Facts about the upstream releases |

All other files in the repository were written for this project. This includes the parser generator, backend,
frontend, validation runner, test models, the example model and documentation.

## Components downloaded at build time (included in the Docker images you build)

| Component | Version | License (as verified) | Used for |
|---|---|---|---|
| SysML v2 Pilot Implementation, conda package `jupyter-sysml-kernel` (fat jar) | 0.62.0 (tag `2026-08`) | EPL-2.0. The fat jar also bundles third-party libraries under their own licenses, for example Eclipse EMF/Xtext (EPL), PlantUML (EPL-1.0 variant, as the jar reports), Google libraries and Apache components (Apache-2.0, `META-INF/LICENSE.txt`), ICU, JeroMQ and OkHttp. These bundled libraries have not been audited one by one | Official validation (Java) |
| SysML v2 standard library (`sysml.library`) | release `2026-08`, 94 files | EPL-2.0 | Name resolution in the viewer and the Pilot |
| Pilot grammar sources (`InternalSysML.g`, `InternalKerML.g`, `*.xtext`) with the repository `LICENSE` | Pilot `2026-08` (EPL-2.0); Pilot `2024-04.1` (LGPL-3.0, test input only, with `LICENSE` and `LICENSE-GPL`) | as stated | Input of the parser generator |
| Generated ANTLR grammar and parser (Python package `sysml_parser`, the historical package name written by the generator) | generated from the Pilot `2026-08` grammar | A derivative of the EPL-2.0 grammar. The generated grammar header states the source and its license. It exists only inside the image | Syntax validation and extraction |
| ANTLR tool (`antlr4-4.13.2-complete.jar`) | 4.13.2 | BSD-3-Clause. It bundles ANTLR 3 runtime, StringTemplate and abego TreeLayout (BSD-style) | Parser generation (build time). Kept in the image for the generator tests |
| `antlr4-python3-runtime` | 4.13.2 | BSD-3-Clause | Parser runtime |
| Other Python packages (`docker/backend/requirements.txt`) | pinned | MIT, BSD, Apache-2.0 OR BSD-2-Clause, PSF-2.0 | Backend tools and tests |
| npm runtime packages (`frontend/package-lock.json`): React, React DOM, @xyflow/react, d3 modules, zustand, html-to-image, elkjs | pinned | MIT (21), ISC (8), BSD-3-Clause (1), **EPL-2.0 (elkjs 0.9.3)** | Frontend, bundled into the web image |
| npm development packages (Vite, Vitest, TypeScript, jsdom, Testing Library, ...) | pinned | MIT, ISC, Apache-2.0, BSD-2/3-Clause, MIT-0, CC-BY-4.0 (`caniuse-lite` data) | Build and test images only |
| Base images: `eclipse-temurin:21.0.12_8-jdk` (only `/opt/java/openjdk` is copied: OpenJDK, GPL-2.0 with Classpath Exception, with its `legal/` notices), `python:3.12.14-slim-bookworm` (Python: PSF-2.0; Debian packages under their own licenses, `/usr/share/doc/*/copyright`), `node:22.23.2-bookworm-slim` (build and test images only), `nginxinc/nginx-unprivileged:1.28.2-alpine` (nginx: BSD-2-Clause; Alpine packages under their own licenses) | pinned by digest | as stated by each image | Runtime and build environments |

## Redistributing images or hosting the viewer for others

Building and running the images on your own machine does not redistribute anything. You do distribute the components
above if you publish an image (for example, push it to a registry) or serve the viewer to other people (the browser
receives the bundled JavaScript, including elkjs). Before you do that, review at least:

- EPL-2.0 §3 for the Pilot, the standard library, the generated parser and elkjs: tell recipients where the source code
  is available, keep the copyright and license notices, and include a copy of the license. The built images do not
  yet satisfy this on their own. The minified elkjs chunk does not keep its license notice, and the Pilot's EPL-2.0
  text is in the image only as part of the grammar sources (`/opt/sysml-viewer/toolchain/generator-inputs/sources/2026-08/LICENSE`).
- The licenses of the libraries bundled in the Pilot fat jar.
- The licenses of the base images and of the Python and npm packages.

This project does not publish images.
