# SysML v2 Viewer backend: model API (ANTLR parser + extraction), official Pilot validation, standard library.
# Build context: repository root (see compose.yaml). Pins: base images by digest, Python packages in
# docker/backend/requirements.txt, and the SysML v2 toolchain (Pilot, ANTLR parser, standard library) in
# toolchain/release.json and the files it references (no version is repeated here).

FROM eclipse-temurin:21.0.12_8-jdk@sha256:92a2a4d7a928d057e7bd999c418d66c26a34eb9a0442f3ab67721c3f88110b2d AS jdk

FROM python:3.12.14-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
# git: sparse checkout of the pinned grammar sources (at their pinned commit) and commit verification.
# Debian package versions are not pinned (old point releases leave the archive); they are recorded in
# /opt/sysml-viewer/build-info.json.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && git config --system safe.directory '*'
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
COPY docker/backend/requirements.txt /opt/sysml-viewer/requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /opt/sysml-viewer/requirements.txt

# -- the pinned toolchain (network only in this stage) ----------------------------------------------------------------
# toolchain/install.py: the ANTLR parser generated from the pinned Pilot grammar sources and ANTLR jar and reproduced
# byte for byte against the pinned artifact hashes, the Pilot distribution (sha256 of the archive and of the jar), the
# bundled standard library (verified against its manifest) and the compiled runner, then a release-line consistency
# check. Any mismatch fails the build.
FROM base AS toolchain-install
WORKDIR /opt/sysml-viewer/setup
COPY toolchain/ toolchain/
COPY parser/ parser/
COPY validation/ validation/
COPY backend/sysml_ir/stdlib_manifests/ backend/sysml_ir/stdlib_manifests/
RUN python toolchain/install.py --prefix /opt/sysml-viewer/toolchain > /opt/sysml-viewer/toolchain-install.log 2>&1 \
      || { cat /opt/sysml-viewer/toolchain-install.log; exit 1; } \
 && tail -1 /opt/sysml-viewer/toolchain-install.log \
 # test input only: the pinned grammar sources of the other release the generator and extractor support (verified
 # against their pinned hashes and commit), so the generator tests can regenerate and compare both grammars
 && python parser/generator/generate.py fetch --release 2024-04.1 \
      --dest /opt/sysml-viewer/toolchain/generator-inputs/sources/2024-04.1 \
 # the downloaded Pilot archive is not needed at runtime (the verified jar and library are extracted)
 && rm -rf /opt/sysml-viewer/toolchain/downloads

# -- final image ---------------------------------------------------------------------------------------------------
FROM base AS backend
ARG VIEWER_UID=1000
ARG VIEWER_GID=1000
COPY --from=toolchain-install /opt/sysml-viewer/toolchain/ /opt/sysml-viewer/toolchain/
COPY --from=toolchain-install /opt/sysml-viewer/toolchain-install.log /opt/sysml-viewer/toolchain-install.log
RUN groupadd -g ${VIEWER_GID} viewer && useradd -m -u ${VIEWER_UID} -g ${VIEWER_GID} -s /bin/bash viewer \
 && chmod -R a+rX /opt/sysml-viewer/toolchain
ENV SYSML_TOOLCHAIN_HOME=/opt/sysml-viewer/toolchain \
    SYSML_TOOLCHAIN_INSTALLED=/opt/sysml-viewer/toolchain/installed.json \
    SYSML_VALIDATOR_PATH=/opt/sysml-viewer/toolchain/parser \
    SYSML_PILOT_HOME=/opt/sysml-viewer/toolchain/pilot \
    SYSML_LIBRARY_PATH=/opt/sysml-viewer/toolchain/stdlib/sysml.library \
    SYSML_LIBRARY_INDEX=/opt/sysml-viewer/cache/sysml-library-index \
    GRAMMARGEN_WORK=/opt/sysml-viewer/toolchain/generator-inputs \
    HOME=/tmp

# Source snapshot (backend, toolchain definitions, validation runner, tests, bundled example). The model directory
# sysml/ is bind-mounted read-only over the copy at runtime, so model edits need no rebuild.
WORKDIR /opt/sysml-viewer/src
COPY backend/ backend/
COPY toolchain/ toolchain/
COPY parser/ parser/
COPY validation/ validation/
COPY examples/ examples/
COPY sysml/ sysml/
COPY viewer.config.json ./
RUN python toolchain/install.py verify --prefix /opt/sysml-viewer/toolchain > /opt/sysml-viewer/toolchain-verify.txt \
      || { cat /opt/sysml-viewer/toolchain-verify.txt; exit 1; } \
 # the official Pilot validation runs in this image: a minimal valid file must be VALID (both canaries fired)
 && python validation/validate.py pilot parser/generator/tests/data/valid_minimal.sysml --json /tmp/pilot-smoke.json \
      || { cat /tmp/pilot-smoke.json; exit 1; } \
 # parse the standard library once at build time (fails the build if the parser or library is unusable or mixed)
 && cd backend && python -m sysml_ir report > /opt/sysml-viewer/build-extraction-report.txt \
 && mkdir -p /opt/sysml-viewer/cache && mv /opt/sysml-viewer/src/.cache/sysml-library-index /opt/sysml-viewer/cache/ \
 && chmod -R a+rX /opt/sysml-viewer/cache \
 && rm -rf /opt/sysml-viewer/src/.cache /tmp/pilot-smoke.json \
 && python - <<'PY'
import json, platform, subprocess
pkgs = subprocess.run(["dpkg-query", "-W", "-f", "${Package}=${Version}\n", "git", "ca-certificates"],
                      capture_output=True, text=True).stdout.split()
java = subprocess.run(["java", "-version"], capture_output=True, text=True).stderr.splitlines()[0]
installed = json.load(open("/opt/sysml-viewer/toolchain/installed.json"))
info = {"image": "sysmlv2-viewer/backend", "python": platform.python_version(), "java": java, "debianPackages": pkgs,
        "toolchainRelease": installed["release"], "toolchainInstalled": installed}
json.dump(info, open("/opt/sysml-viewer/build-info.json", "w"), indent=2)
PY

USER ${VIEWER_UID}:${VIEWER_GID}
WORKDIR /opt/sysml-viewer/src/backend
EXPOSE 8765
CMD ["python", "-m", "sysml_ir", "serve", "--host", "0.0.0.0", "--port", "8765"]
