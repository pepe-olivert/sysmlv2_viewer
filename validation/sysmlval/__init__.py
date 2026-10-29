"""Official SysML v2 Pilot validation and ANTLR syntax validation of a set of files.

Independent from the viewer's extraction pipeline: nothing here imports
``sysml_ir``. The only shared artefact is the read-only standard-library
SHA-256 manifest of the pinned SysML-v2-Release (backend/sysml_ir/stdlib_manifests).
"""

SCHEMA_VERSION = "1.0.0"
