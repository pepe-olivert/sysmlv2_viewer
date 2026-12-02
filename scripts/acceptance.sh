#!/usr/bin/env bash
# Docker acceptance test of the SysML v2 Viewer (API level, through the published port, like the browser).
#
#   scripts/acceptance.sh            build, start, check; leaves the stack running with the default ./sysml model
#   scripts/acceptance.sh --no-build use the images already built
#
# Requires only Docker (Compose v2) and curl on the host. Model-specific checks and edits use a scratch copy of the
# bundled example (examples/weather-station) in acceptance-output/ (git-ignored), mounted through SYSML_MODEL_PATH;
# your sysml/ directory is only loaded, never modified.
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${SYSML_VIEWER_PORT:-3000}"
BASE="http://localhost:${PORT}"
OUT="acceptance-output"
MODEL="./${OUT}/model"  # "./": a bind mount, not a named volume
PASS=0
FAIL=0

log() { printf '%s\n' "$*"; }
ok() { PASS=$((PASS + 1)); log "PASS  $*"; }
bad() { FAIL=$((FAIL + 1)); log "FAIL  $*"; }

# JSON assertions are evaluated by the backend container's Python (no Python needed on the host).
# usage: check "description" URL PYTHON_EXPRESSION   (the parsed JSON is 'r'; the expression must be truthy)
check() {
  local desc="$1" url="$2" expr="$3" body
  if ! body="$(curl -fsS --max-time 300 "${BASE}${url}")"; then bad "${desc} (request ${url} failed)"; return; fi
  if printf '%s' "$body" | docker compose exec -T backend python -c "import json,sys; r=json.load(sys.stdin); sys.exit(0 if (${expr}) else 1)"; then
    ok "$desc"
  else
    bad "$desc"; printf '%s\n' "$body" | head -c 1500; echo
  fi
}

# wait until the official validation of the current model files has finished, then check its result
pilot() {
  local desc="$1" expr="$2" i
  for i in $(seq 1 120); do
    if curl -fsS "${BASE}/api/validation/pilot" | docker compose exec -T backend python -c \
        "import json,sys; r=json.load(sys.stdin); sys.exit(0 if r['state']=='done' and r['current'] else 1)" 2>/dev/null; then
      check "$desc" "/api/validation/pilot" "$expr"; return
    fi
    sleep 2
  done
  bad "$desc (official validation did not finish)"
}

start() {
  SYSML_MODEL_PATH="${1:-./sysml}" docker compose up -d --wait >/dev/null 2>&1
}

reload() { curl -fsS "${BASE}/api/model?refresh=1" >/dev/null; }

if [[ "${1:-}" != "--no-build" ]]; then
  log "== docker compose build"
  docker compose build
fi

rm -rf "$OUT" && mkdir -p "$MODEL" && cp examples/weather-station/*.sysml "$MODEL/"
USER_FILES="$(find sysml -name '*.sysml' | wc -l | tr -d ' ')"

log "== your model (./sysml, ${USER_FILES} .sysml files)"
docker compose up -d
docker compose up -d --wait >/dev/null 2>&1
for s in backend web; do
  if [[ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q "$s")")" == healthy ]]; then ok "container $s healthy"; else bad "container $s not healthy"; fi
done
if curl -fsS "${BASE}/" | grep -q '<title>SysML v2 Viewer</title>'; then ok "viewer page served at ${BASE}"; else bad "viewer page at ${BASE}"; fi
js="$(curl -fsS "${BASE}/" | grep -o '/assets/[^"]*\.js' | head -1)"
if [[ -n "$js" ]] && curl -fsS "${BASE}${js}" -o "${OUT}/bundle.js"; then ok "frontend bundle served (${js})"; else bad "frontend bundle"; fi
for view in Structure Connections Requirements Behavior Packages; do
  if grep -q "label:\"${view}\"" "${OUT}/bundle.js"; then ok "diagram view '${view}' present in the frontend"; else bad "diagram view '${view}' missing"; fi
done
if grep -Eiq '/api/agent|/api/cad|/api/sim' "${OUT}/bundle.js"; then
  bad "frontend bundle contains excluded features"; else ok "frontend bundle has no excluded features (CAD, simulation, agent)"; fi
check "deep health: parser, library and Pilot of the pinned toolchain" "/api/health?deep=1" \
  "r['ok'] and r['toolchain']['consistent'] and r['library']['status']=='loaded' and r['library']['verifiedFiles']==94 and r['pilot']['ok'] and r['pilot']['version']=='0.62.0' and r['parser']['release']=='2026-08'"
check "model of ./sysml loaded through the published port" "/api/model" "r['summary']['filesDiscovered']==${USER_FILES}"
if docker compose exec -T backend python -c "import urllib.request; urllib.request.urlopen('https://repo1.maven.org', timeout=5)" >/dev/null 2>&1; then
  bad "backend has outbound network access"; else ok "backend has no outbound network access (internal network only)"; fi

log "== bundled example (scratch copy, SYSML_MODEL_PATH=${MODEL})"
start "$MODEL"
check "example model loaded: 6 files, no syntax errors, every relationship resolved" "/api/model" \
  "r['summary']['filesDiscovered']==6 and r['summary']['parseErrors']==0 and r['summary']['relationshipsUnresolved']==0 and r['summary']['systemRoots']==['StationSystem::station']"
check "diagram content: parts, connections, requirements, behavior, packages" "/api/model" \
  "len([e for e in r['elements'] if e['kind']=='PartDefinition'])==11 and r['summary']['relationshipsByType']['Connection']==7 and r['summary']['relationshipsByType']['Satisfy']==3 and r['summary']['relationshipsByType']['Transition']==4 and len([e for e in r['elements'] if e['category']=='package'])==6"
check "cross-file reference resolves (06_System -> 03_Structure)" "/api/model" \
  "any(x['type']=='FeatureTyping' and x['source']=='StationSystem::station' and x['target']=='StationStructure::WeatherStation' and x['status']=='resolved' and x['location']['file']=='06_System.sysml' for x in r['relationships'])"
check "source navigation: a model file is served" "/api/source?file=03_Structure.sysml" "'part def WeatherStation' in r['text']"
pilot "official Pilot validation of the example: VALID, both canaries fired" \
  "r['result']['status']=='VALID' and r['result']['pilot']['version']=='0.62.0' and all(c['passed'] for c in r['result']['canaries']) and r['result']['counts']['errors']==0"

# 1. a syntax error: visible ANTLR diagnostic with location, Pilot INVALID (SYNTAX)
printf 'package Broken {\n    part def A {\n        attribute x : ;\n    }\n}\n' > "${MODEL}/99_Broken.sysml"
reload
check "syntax error reported by the ANTLR parser with file and line" "/api/model" \
  "[(d['file'],d['line'],d['stage']) for d in r['diagnostics'] if d['code']=='PARSE_ERROR'][:1]==[('99_Broken.sysml',3,'parse')]"
pilot "syntax error reported by the Pilot" \
  "r['result']['status']=='INVALID' and r['result']['counts']['errorsByCategory']['SYNTAX']>=1"
rm "${MODEL}/99_Broken.sysml"

# 2. an unresolved reference: extraction diagnostic and Pilot NAME_RESOLUTION error
printf 'package Extra {\n    part def Holder {\n        part thing : UndefinedThing;\n    }\n}\n' > "${MODEL}/98_Unresolved.sysml"
reload
check "unresolved reference reported by the viewer extraction" "/api/model" \
  "any(d['code']=='UNRESOLVED_REFERENCE' and d['file']=='98_Unresolved.sysml' and d['line']==3 for d in r['diagnostics'])"
pilot "unresolved reference reported by the Pilot" \
  "r['result']['status']=='INVALID' and r['result']['counts']['errorsByCategory']['NAME_RESOLUTION']>=1"
rm "${MODEL}/98_Unresolved.sysml"

# 3. a semantic error the parser cannot see
sed -i 's/port output : MeasurementOutPort;/port output : Display;/' "${MODEL}/03_Structure.sysml"
reload
check "semantic error: ANTLR parse stays clean" "/api/model" "r['summary']['parseErrors']==0"
pilot "semantic error reported only by the Pilot (validatePortUsageType)" \
  "r['result']['status']=='INVALID' and r['result']['counts']['semanticConstraints'].get('validatePortUsageType',0)>=1"
cp examples/weather-station/03_Structure.sysml "${MODEL}/03_Structure.sysml"

# 4. an edit is picked up by reload
sed -i 's/attribute :>> mass_kg = 1.8;/attribute :>> mass_kg = 2.2;/' "${MODEL}/06_System.sysml"
reload
check "edited value visible after reload" "/api/model" \
  "next(e for e in r['elements'] if e['id']=='StationSystem::station::mass_kg')['value']['literal']['value']==2.2"
pilot "edited model re-validated by the Pilot" "r['result']['status']=='VALID'"

# 5. another model: the example removed, two files referencing each other
rm -f "${MODEL}"/*.sysml
cp validation/tests/data/cross_file/*.sysml "${MODEL}/"
reload
check "another model loads (no example-specific configuration)" "/api/model" \
  "sorted(e['id'] for e in r['elements'] if e['category']=='package')==['Assembly','Definitions'] and r['summary']['relationshipsUnresolved']==0 and r['summary']['systemRoots']==['Assembly::skid']"
pilot "another model validated by the Pilot" "r['result']['status']=='VALID' and len(r['result']['files'])==2"

# 6. an empty model directory: reported, Pilot not run (never VALID)
rm -f "${MODEL}"/*.sysml
reload
check "empty model directory reported" "/api/model" \
  "r['summary']['filesDiscovered']==0 and any(d['code']=='NO_MODEL_FILES' for d in r['diagnostics'])"
pilot "empty model: Pilot NOT_RUN" "r['result']['status']=='NOT_RUN'"
check "empty model: stack stays healthy" "/api/health?deep=1" "r['ok']"

# 7. infrastructure failure of the Pilot (installation not found): TOOL_ERROR and an unhealthy backend
if docker compose run --rm --no-deps -T -e SYSML_PILOT_HOME=/tmp/no-pilot backend python - <<'PY'
import json, sys
from pathlib import Path
from sysml_ir.config import load_config
from sysml_ir.official import run_official
from sysml_ir.server import ModelService
cfg = load_config()
r = run_official(sorted(Path(cfg.model_dir).glob("*.sysml")), cfg.model_dir)
h = ModelService(cfg).health()
print(r["status"], r["reason"][:60], "| health ok:", h["ok"], h["pilot"]["problems"][:1])
sys.exit(0 if r["status"] == "TOOL_ERROR" and "PILOT_NOT_INSTALLED" in r["reason"] and not h["ok"] else 1)
PY
then ok "missing Pilot installation is a TOOL_ERROR and fails the health check"; else bad "missing Pilot installation"; fi

log "== restoring your model (./sysml)"
start ./sysml
check "./sysml active again" "/api/model" "r['summary']['filesDiscovered']==${USER_FILES}"

log ""
log "acceptance: ${PASS} passed, ${FAIL} failed"
[[ "$FAIL" -eq 0 ]]
