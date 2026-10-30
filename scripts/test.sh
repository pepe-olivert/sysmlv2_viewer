#!/usr/bin/env bash
# Run every automated test suite in Docker (no Python, Java or Node.js needed on the host).
#
#   scripts/test.sh              build the images, then run backend, validation, parser-generator and frontend tests
#   scripts/test.sh --no-build   use the images already built
#
# The Python suites run in the backend image (its source snapshot and installed toolchain, read-only root filesystem,
# no network); they use the bundled example (examples/), not your sysml/ directory. The frontend suite runs vitest and
# the TypeScript typecheck in the frontend build image.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "${1:-}" != "--no-build" ]]; then
  docker compose build backend
  docker compose --profile test build frontend-tests
fi

IMAGE="$(docker compose config --images backend | head -1)"
status=0
for suite in backend/tests validation/tests parser/generator/tests; do
  echo "== pytest ${suite}"
  docker run --rm --read-only --network none --tmpfs /tmp \
    --tmpfs /opt/sysml-viewer/src/.cache:uid=1000,gid=1000 \
    "$IMAGE" python -m pytest -p no:cacheprovider -q -ra "../${suite}" || status=1
done
echo "== frontend (vitest + typecheck)"
docker compose --profile test run --rm frontend-tests || status=1
exit "$status"
