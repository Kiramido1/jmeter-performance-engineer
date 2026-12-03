#!/usr/bin/env bash
# validate-jmeter.sh - Phase 1 static validation. Sends no traffic.
#
#   validate-jmeter.sh --env                      check Java / JMeter / Python only
#   validate-jmeter.sh --plan P.jmx [--profile F.properties] [--caps C.properties] [--strict]
#
# Exit codes: 0 valid, 1 validation errors, 2 usage error.
# A missing JMeter install is reported but is not a validation error: plans can
# still be generated and linted, they just cannot be executed on this machine.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLAN="" PROFILE="" CAPS="" STRICT=0 ENV_ONLY=0
FAILS=0

usage() { sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }
ok()   { echo "  [ok]   $*"; }
bad()  { echo "  [FAIL] $*"; FAILS=$(( FAILS + 1 )); }
note() { echo "  [note] $*"; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --plan)    PLAN="${2:-}"; shift 2 ;;
    --profile) PROFILE="${2:-}"; shift 2 ;;
    --caps)    CAPS="${2:-}"; shift 2 ;;
    --strict)  STRICT=1; shift ;;
    --env)     ENV_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *)         usage >&2; echo "ERROR: unknown argument: $1" >&2; exit 2 ;;
  esac
done
if [[ "$ENV_ONLY" -eq 0 && -z "$PLAN" ]]; then usage >&2; echo "ERROR: --plan or --env is required" >&2; exit 2; fi

prop_get() {
  awk -v k="$2" '
    /^[[:space:]]*[#!]/ { next }
    { i = index($0, "="); if (i == 0) next
      key = substr($0, 1, i - 1); val = substr($0, i + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", key); gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      if (key == k) { found = val; seen = 1 } }
    END { if (seen) print found }' "$1"
}

echo "== Environment"
HAVE_JAVA=0
if command -v java >/dev/null 2>&1; then
  HAVE_JAVA=1
  JV="$(java -version 2>&1 | head -n 1)"
  MAJOR="$(echo "$JV" | sed -E 's/.*version "([0-9]+)(\.([0-9]+))?.*/\1 \3/' | awk '{ print ($1 == 1) ? $2 : $1 }')"
  if [[ "$MAJOR" =~ ^[0-9]+$ && "$MAJOR" -ge 8 ]]; then ok "Java: $JV"; else note "Java version not recognised or older than 8: $JV"; fi
else
  note "java not found - JMeter cannot run here (install a JDK 17 or 21)"
fi
JMETER=""
if   [[ -n "${JMETER_BIN:-}" && -x "${JMETER_BIN}" ]]; then JMETER="$JMETER_BIN"
elif [[ -n "${JMETER_HOME:-}" && -x "${JMETER_HOME}/bin/jmeter" ]]; then JMETER="${JMETER_HOME}/bin/jmeter"
elif command -v jmeter >/dev/null 2>&1; then JMETER="$(command -v jmeter)"
fi
if [[ -n "$JMETER" && "$HAVE_JAVA" -eq 1 ]]; then
  VER="$("$JMETER" --version 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -n 1 || true)"
  ok "JMeter: $JMETER (version ${VER:-unknown})"
elif [[ -n "$JMETER" ]]; then
  note "JMeter found at $JMETER but Java is missing"
else
  note "jmeter not found on PATH and JMETER_HOME/JMETER_BIN are not set - execution is NOT possible on this machine"
fi
if command -v python3 >/dev/null 2>&1; then ok "Python: $(python3 --version 2>&1)"; else note "python3 not found - lint, watchdog and result analysis are unavailable"; fi
[[ "$ENV_ONLY" -eq 1 ]] && exit 0

echo "== Test plan: $PLAN"
if [[ ! -f "$PLAN" ]]; then bad "file not found"; echo "Result: INVALID"; exit 1; fi
if command -v xmllint >/dev/null 2>&1; then
  if xmllint --noout "$PLAN" 2>/dev/null; then ok "well-formed XML (xmllint)"; else bad "not well-formed XML: $(xmllint --noout "$PLAN" 2>&1 | head -n 2 | tr '\n' ' ')"; fi
fi
if command -v python3 >/dev/null 2>&1; then
  LINT_ARGS=("$PLAN")
  [[ -n "$PROFILE" && -f "$PROFILE" ]] && LINT_ARGS+=(--profile "$PROFILE")
  [[ "$STRICT" -eq 1 ]] && LINT_ARGS+=(--strict)
  set +e
  python3 "$SCRIPT_DIR/jmx_lint.py" "${LINT_ARGS[@]}" | sed 's/^/  /'
  LINT_RC=${PIPESTATUS[0]}
  set -e
  if [[ "$LINT_RC" -eq 0 ]]; then ok "plan lint passed"; else bad "plan lint reported problems (see above)"; fi
else
  note "python3 missing: structural lint skipped"
fi

if [[ -n "$PROFILE" ]]; then
  echo "== Workload profile: $PROFILE"
  if [[ ! -f "$PROFILE" ]]; then
    bad "file not found"
  else
    for k in BASE_URL THREADS RAMP_UP DURATION TARGET_RPS; do
      v="$(prop_get "$PROFILE" "$k")"
      if [[ -z "$v" ]]; then bad "$k is not set"; else ok "$k=$v"; fi
    done
    url="$(prop_get "$PROFILE" BASE_URL)"
    if [[ -n "$url" && ! "$url" =~ ^https?://[^/@?#]+(/[^?#]*)?$ ]]; then bad "BASE_URL must be http(s)://host[:port][/path] with no credentials or query"; fi
    for k in THREADS RAMP_UP DURATION; do
      v="$(prop_get "$PROFILE" "$k")"
      [[ -z "$v" || "$v" =~ ^[0-9]+$ ]] || bad "$k must be an integer (got '$v')"
    done
    df="$(prop_get "$PROFILE" DATA_FILE)"
    if [[ -n "$df" ]]; then
      if [[ -f "$df" || -f "$(dirname "$PROFILE")/$df" ]]; then ok "DATA_FILE exists: $df"; else bad "DATA_FILE not found: $df"; fi
    fi
    secrets="$(prop_get "$PROFILE" SECRET_ENV_VARS)"
    if [[ -n "$secrets" ]]; then
      IFS=',' read -r -a names <<< "$secrets"
      for n in "${names[@]}"; do
        n="$(echo "$n" | tr -d '[:space:]')"; [[ -n "$n" ]] || continue
        if [[ -n "${!n:-}" ]]; then ok "secret env var $n is set"; else note "secret env var $n is NOT set in this shell (required at run time)"; fi
      done
    fi
    if grep -Ei '^[[:space:]]*[A-Za-z0-9_.]*(password|passwd|secret|token|api_?key|authorization)[A-Za-z0-9_.]*[[:space:]]*=[[:space:]]*[^[:space:]]' "$PROFILE" \
       | grep -Evq '^[[:space:]]*SECRET_ENV_VARS[[:space:]]*='; then
      bad "profile seems to contain a secret value; move it to an environment variable"
    fi
  fi
fi

if [[ -n "$CAPS" ]]; then
  echo "== Safety caps: $CAPS"
  if [[ ! -f "$CAPS" ]]; then
    bad "file not found"
  else
    for k in ALLOWED_HOSTS ENVIRONMENT MAX_THREADS MAX_RPS MAX_DURATION_SEC; do
      v="$(prop_get "$CAPS" "$k")"
      if [[ -z "$v" ]]; then bad "$k is not set"; else ok "$k=$v"; fi
    done
    if [[ -z "$(prop_get "$CAPS" STOP_ERROR_PCT)" && -z "$(prop_get "$CAPS" STOP_P95_MS)" ]]; then
      note "no STOP_ERROR_PCT / STOP_P95_MS: no automatic stop condition will be active"
    fi
    if [[ -n "$PROFILE" && -f "$PROFILE" ]]; then
      t="$(prop_get "$PROFILE" THREADS)"; mt="$(prop_get "$CAPS" MAX_THREADS)"
      [[ "$t" =~ ^[0-9]+$ && "$mt" =~ ^[0-9]+$ && "$t" -gt "$mt" ]] && bad "THREADS=$t exceeds MAX_THREADS=$mt"
      r="$(prop_get "$PROFILE" TARGET_RPS)"; mr="$(prop_get "$CAPS" MAX_RPS)"
      if [[ -n "$r" && -n "$mr" ]] && awk -v a="$r" -v b="$mr" 'BEGIN { exit !(a > b) }'; then bad "TARGET_RPS=$r exceeds MAX_RPS=$mr"; fi
      ru="$(prop_get "$PROFILE" RAMP_UP)"; d="$(prop_get "$PROFILE" DURATION)"; md="$(prop_get "$CAPS" MAX_DURATION_SEC)"
      if [[ "$ru" =~ ^[0-9]+$ && "$d" =~ ^[0-9]+$ && "$md" =~ ^[0-9]+$ && $(( ru + d )) -gt "$md" ]]; then
        bad "RAMP_UP+DURATION=$(( ru + d ))s exceeds MAX_DURATION_SEC=$md"
      fi
    fi
  fi
fi

echo
if [[ "$FAILS" -eq 0 ]]; then echo "Result: VALID (static checks only - a smoke run is still required)"; exit 0; fi
echo "Result: INVALID ($FAILS problem(s))"; exit 1
