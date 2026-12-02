# SysML v2 Viewer v0.1.1

Patch release of the SysML v2 Viewer. Large models load faster, and two problems are fixed. The supported language
subset, the toolchain (Pilot 0.62.0, standard library and grammar 2026-08) and the IR schema are unchanged.

## Faster diagrams for large models

Measured on a 28-file model with about 3,900 elements and 3,950 relationships:

| View | v0.1.0 | v0.1.1 |
|---|---|---|
| Packages, with cross-package references | 27 s | 1.7 s |
| Packages, without references | 2.8 s | 0.35 s |
| Requirements | 6–9 s | 1.6–3.1 s |

- Diagrams with more than 150 nodes and edges together use a faster node placement (Brandes-Köpf instead of network
  simplex). Smaller diagrams are laid out exactly as before.
- The layout runs in a Web Worker, so the page stays responsive while a large diagram is laid out.
- The last 8 layouts are cached: switching back to a view is immediate.
- Large diagrams render only what is inside the viewport.
- API responses and static assets are compressed with gzip. The IR of the model above drops from 7.4 MB to 485 KB.

## Fixes

- **False `DUPLICATE_NAME` warning.** The same parameter name in two body expressions, as in
  `s->select { in x : T; ... }->collect { in x : U; ... }`, was reported as a duplicate. Each `{ ... }` is now
  extracted as an anonymous `Expression` element that owns its parameters.
- **Python tests in one session.** The backend, validation and parser-generator suites can now run in one pytest
  session (the combined command in `compose.yaml`).

## Upgrading

```bash
git pull
docker compose build
docker compose up -d
```

The images are now tagged `0.1.1`. The `0.1.0` images can be removed with `docker image rm`.

## Verification

- Automated suites: 119 backend, 33 validation, 42 parser-generator and 51 frontend tests, the TypeScript typecheck,
  and 33 Docker acceptance checks.
- Official examples: the 83 test projects of SysML v2 release 2026-08 (and all files together) were re-extracted with
  the v0.1.1 backend and compared with the v0.1.0 results. No diagnostic was added and no reference changed status;
  71/83 projects still have no unresolved reference. One false `DUPLICATE_NAME` warning, in
  `validation/07-Variant Configuration`, is gone. The Pilot and real-browser runs were not repeated: the Pilot
  integration is unchanged in this release.

## Known limitations

Unchanged from v0.1.0. See `RELEASE_NOTES_v0.1.0.md` and `docs/SYSML_V2_COVERAGE.md`.

## License

Unchanged: Apache License 2.0 for the project's own code, with the exceptions listed in `THIRD_PARTY_NOTICES.md`.
No Docker images are published with this release.
