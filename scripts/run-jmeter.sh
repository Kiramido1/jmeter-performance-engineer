#!/usr/bin/env bash
# run-jmeter.sh - guarded, reproducible Apache JMeter CLI execution.
#
# Runs a JMX plan in non-GUI mode with a workload profile, enforces a safety-caps
# file, keeps secrets out of argv/logs, never overwrites earlier results, and can
# stop the run when agreed stop conditions are crossed.
#
# Exit codes:
#   0 run completed            5 safety cap / authorization violation
#   2 usage error              6 output collision (run id already exists)
#   3 missing dependency       7 JMeter execution failed
#   4 input validation failed  8 no usable results produced
#                              9 stopped by a safety stop condition
#                             10 smoke run completed but had failed samples
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PLAN="" PROFILE="" CAPS="" WORKSPACE="performance-testing" RUN_ID=""
SMOKE=0 APPROVED="" REPORT="auto" DRY_RUN=0 WATCHDOG=1
EXTRA_ARGS=()

usage() {
  cat <<'EOF'
Usage: run-jmeter.sh --plan FILE.jmx --profile FILE.properties --caps FILE.properties [options]

Required:
  --plan FILE        JMeter test plan (.jmx)
  --profile FILE     Workload profile (BASE_URL, THREADS, RAMP_UP, DURATION, TARGET_RPS, ...)
  --caps FILE        Safety caps (ALLOWED_HOSTS, ENVIRONMENT, MAX_THREADS, MAX_RPS, MAX_DURATION_SEC, ...)

Mode (one of):
  --smoke            1 virtual user, short duration, low rate. No approval note needed.
  --approved "NOTE"  Required for any non-smoke run. NOTE records who approved the
                     workload and when; it is written to the run manifest.

Options:
  --workspace DIR    Session directory (default: ./performance-testing)
  --run-id ID        Run identifier (default: next free run-NNN[-smoke])
  --report           Generate the HTML dashboard (default for non-smoke runs)
  --no-report        Skip the HTML dashboard
  --no-watchdog      Do not start the stop-condition watchdog
  --dry-run          Validate everything and print the command; run nothing
  -h, --help         This help
  -- ARGS...         Extra arguments passed to JMeter verbatim

Environment:
  JMETER_BIN / JMETER_HOME   Locate JMeter when it is not on PATH
  JMETER_SHUTDOWN_PORT       UDP shutdown port for this run (default 4445)
  <names in SECRET_ENV_VARS> Secrets named by the profile; read from the environment only
EOF
}

die()  { local code="$1"; shift; echo "ERROR: $*" >&2; exit "$code"; }
warn() { echo "WARN:  $*" >&2; }
info() { echo "INFO:  $*"; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --plan)        PLAN="${2:-}"; shift 2 ;;
    --profile)     PROFILE="${2:-}"; shift 2 ;;
    --caps)        CAPS="${2:-}"; shift 2 ;;
    --workspace)   WORKSPACE="${2:-}"; shift 2 ;;
    --run-id)      RUN_ID="${2:-}"; shift 2 ;;
    --approved)    APPROVED="${2:-}"; shift 2 ;;
    --smoke)       SMOKE=1; shift ;;
    --report)      REPORT="yes"; shift ;;
    --no-report)   REPORT="no"; shift ;;
    --no-watchdog) WATCHDOG=0; shift ;;
    --dry-run)     DRY_RUN=1; shift ;;
    -h|--help)     usage; exit 0 ;;
    --)            shift; EXTRA_ARGS=("$@"); break ;;
    *)             usage >&2; die 2 "unknown argument: $1" ;;
  esac
done

[[ -n "$PLAN" && -n "$PROFILE" && -n "$CAPS" ]] || { usage >&2; die 2 "--plan, --profile and --caps are required"; }
[[ -f "$PLAN" ]]    || die 4 "test plan not found: $PLAN"
[[ -f "$PROFILE" ]] || die 4 "workload profile not found: $PROFILE"
[[ -f "$CAPS" ]]    || die 4 "safety caps file not found: $CAPS"
[[ "$PLAN" == *.jmx ]] || die 4 "test plan must be a .jmx file: $PLAN"
if [[ -n "$RUN_ID" && ! "$RUN_ID" =~ ^[A-Za-z0-9._-]+$ ]]; then
  die 2 "--run-id may only contain letters, digits, dot, underscore and dash"
fi

abspath() { (cd "$(dirname "$1")" && printf '%s/%s\n' "$(pwd)" "$(basename "$1")"); }

# prop_get FILE KEY -> prints the value of the last KEY=VALUE line ('#'/'!' comments ignored)
prop_get() {
  awk -v k="$2" '
    /^[[:space:]]*[#!]/ { next }
    { i = index($0, "="); if (i == 0) next
      key = substr($0, 1, i - 1); val = substr($0, i + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", key)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      if (key == k) { found = val; seen = 1 } }
    END { if (seen) print found }' "$1"
}
is_uint()   { [[ "$1" =~ ^[0-9]+$ ]]; }
is_number() { [[ "$1" =~ ^[0-9]+([.][0-9]+)?$ ]]; }
num_gt()    { awk -v a="$1" -v b="$2" 'BEGIN { exit !(a > b) }'; }
num_min()   { awk -v a="$1" -v b="$2" 'BEGIN { print (a < b) ? a : b }'; }

# ---------------------------------------------------------------- workload profile
BASE_URL="$(prop_get "$PROFILE" BASE_URL)"
THREADS="$(prop_get "$PROFILE" THREADS)"
RAMP_UP="$(prop_get "$PROFILE" RAMP_UP)"
DURATION="$(prop_get "$PROFILE" DURATION)"
TARGET_RPS="$(prop_get "$PROFILE" TARGET_RPS)"
DATA_FILE="$(prop_get "$PROFILE" DATA_FILE)"
SECRET_ENV_VARS="$(prop_get "$PROFILE" SECRET_ENV_VARS)"

[[ -n "$BASE_URL" ]] || die 4 "BASE_URL is missing in $PROFILE"
for v in THREADS RAMP_UP DURATION; do
  is_uint "${!v}" || die 4 "$v must be a non-negative integer in $PROFILE (got '${!v}')"
done
TARGET_RPS="${TARGET_RPS:-0}"
is_number "$TARGET_RPS" || die 4 "TARGET_RPS must be a number in $PROFILE (got '$TARGET_RPS')"
[[ "$THREADS" -ge 1 ]]  || die 4 "THREADS must be >= 1"
[[ "$DURATION" -ge 1 ]] || die 4 "DURATION (steady-state seconds) must be >= 1"

# The profile travels with the run and is copied into the run directory: no secrets in it.
if grep -Ei '^[[:space:]]*[A-Za-z0-9_.]*(password|passwd|secret|token|api_?key|authorization)[A-Za-z0-9_.]*[[:space:]]*=[[:space:]]*[^[:space:]]' "$PROFILE" \
   | grep -Evq '^[[:space:]]*SECRET_ENV_VARS[[:space:]]*='; then
  die 4 "profile $PROFILE appears to contain a secret value (key named like password/secret/token/api_key). Keep secrets in environment variables and list their NAMES in SECRET_ENV_VARS."
fi

# ---------------------------------------------------------------- BASE_URL -> parts
[[ "$BASE_URL" != *"@"* ]] || die 4 "BASE_URL must not contain credentials (user@host)"
if [[ "$BASE_URL" =~ ^(https?)://([A-Za-z0-9._-]+|\[[0-9A-Fa-f:]+\])(:([0-9]+))?(/[^?#]*)?$ ]]; then
  PROTOCOL="${BASH_REMATCH[1]}"; HOST="${BASH_REMATCH[2]}"
  PORT="${BASH_REMATCH[4]}"; BASE_PATH="${BASH_REMATCH[5]:-}"
else
  die 4 "BASE_URL must look like http(s)://host[:port][/base-path] without query string (got '$BASE_URL')"
fi
if [[ -z "$PORT" ]]; then [[ "$PROTOCOL" == "https" ]] && PORT=443 || PORT=80; fi
BASE_PATH="${BASE_PATH%/}"

# ---------------------------------------------------------------- safety caps
ALLOWED_HOSTS="$(prop_get "$CAPS" ALLOWED_HOSTS)"
ENVIRONMENT="$(prop_get "$CAPS" ENVIRONMENT | tr '[:upper:]' '[:lower:]')"
MAX_THREADS="$(prop_get "$CAPS" MAX_THREADS)"
MAX_RPS="$(prop_get "$CAPS" MAX_RPS)"
MAX_DURATION_SEC="$(prop_get "$CAPS" MAX_DURATION_SEC)"
PRODUCTION_AUTHORIZED="$(prop_get "$CAPS" PRODUCTION_AUTHORIZED | tr '[:upper:]' '[:lower:]')"
STOP_ERROR_PCT="$(prop_get "$CAPS" STOP_ERROR_PCT)"
STOP_P95_MS="$(prop_get "$CAPS" STOP_P95_MS)"
STOP_WINDOW_SEC="$(prop_get "$CAPS" STOP_WINDOW_SEC)"
STOP_CONSECUTIVE="$(prop_get "$CAPS" STOP_CONSECUTIVE)"
STOP_MIN_SAMPLES="$(prop_get "$CAPS" STOP_MIN_SAMPLES)"

[[ -n "$ALLOWED_HOSTS" ]] || die 5 "ALLOWED_HOSTS is missing in $CAPS - the target must be explicitly authorized"
case "$ENVIRONMENT" in
  local|dev|development|staging|test|qa|uat|production|prod) ;;
  *) die 5 "ENVIRONMENT in $CAPS must be one of local|dev|staging|test|qa|uat|production (got '$ENVIRONMENT')" ;;
esac
is_uint "$MAX_THREADS"      || die 5 "MAX_THREADS must be an integer in $CAPS"
is_number "$MAX_RPS"        || die 5 "MAX_RPS must be a number in $CAPS"
is_uint "$MAX_DURATION_SEC" || die 5 "MAX_DURATION_SEC must be an integer in $CAPS"
num_gt "$MAX_RPS" 0         || die 5 "MAX_RPS must be > 0 in $CAPS"
[[ -z "$STOP_ERROR_PCT" ]] || is_number "$STOP_ERROR_PCT" || die 5 "STOP_ERROR_PCT must be a number"
[[ -z "$STOP_P95_MS" ]]    || is_uint "$STOP_P95_MS"      || die 5 "STOP_P95_MS must be an integer"

host_allowed=0
IFS=',' read -r -a _hosts <<< "$ALLOWED_HOSTS"
for h in "${_hosts[@]}"; do
  h="$(echo "$h" | tr -d '[:space:]')"
  [[ -n "$h" ]] || continue
  if [[ "$h" == "$HOST" || "$h" == "$HOST:$PORT" ]]; then host_allowed=1; fi
done
[[ "$host_allowed" -eq 1 ]] || die 5 "target host '$HOST' (port $PORT) is not listed in ALLOWED_HOSTS of $CAPS"

if [[ "$ENVIRONMENT" == "production" || "$ENVIRONMENT" == "prod" ]]; then
  [[ "$PRODUCTION_AUTHORIZED" == "yes" ]] \
    || die 5 "ENVIRONMENT=production requires PRODUCTION_AUTHORIZED=yes in $CAPS (explicit written authorization)"
  [[ -n "$STOP_ERROR_PCT" || -n "$STOP_P95_MS" ]] \
    || die 5 "production runs require a stop condition (STOP_ERROR_PCT and/or STOP_P95_MS) in $CAPS"
  [[ "$WATCHDOG" -eq 1 ]] || die 5 "--no-watchdog is not allowed for production runs"
fi

# ---------------------------------------------------------------- mode
if [[ "$SMOKE" -eq 1 ]]; then
  [[ -z "$APPROVED" ]] || die 2 "--smoke and --approved are mutually exclusive"
  THREADS=1; RAMP_UP=1
  [[ "$DURATION" -le 20 ]] || DURATION=20
  if num_gt "$TARGET_RPS" 0; then TARGET_RPS="$(num_min "$TARGET_RPS" 2)"; else TARGET_RPS=2; fi
  TARGET_RPS="$(num_min "$TARGET_RPS" "$MAX_RPS")"
  MODE="smoke"
else
  [[ -n "$APPROVED" ]] || die 5 "non-smoke runs require --approved \"<who approved this exact workload, and when>\""
  MODE="load"
fi

TOTAL_DURATION=$(( RAMP_UP + DURATION ))
[[ "$THREADS" -le "$MAX_THREADS" ]] \
  || die 5 "THREADS=$THREADS exceeds MAX_THREADS=$MAX_THREADS"
[[ "$TOTAL_DURATION" -le "$MAX_DURATION_SEC" ]] \
  || die 5 "RAMP_UP+DURATION=${TOTAL_DURATION}s exceeds MAX_DURATION_SEC=$MAX_DURATION_SEC"
num_gt "$TARGET_RPS" 0 \
  || die 5 "TARGET_RPS=0 means an unbounded request rate; set TARGET_RPS (<= MAX_RPS=$MAX_RPS) so the rate is capped"
if num_gt "$TARGET_RPS" "$MAX_RPS"; then
  die 5 "TARGET_RPS=$TARGET_RPS exceeds MAX_RPS=$MAX_RPS"
fi

# ---------------------------------------------------------------- data file
DATA_FILE_ABS=""
if [[ -n "$DATA_FILE" ]]; then
  if   [[ -f "$DATA_FILE" ]]; then DATA_FILE_ABS="$(abspath "$DATA_FILE")"
  elif [[ -f "$(dirname "$PROFILE")/$DATA_FILE" ]]; then DATA_FILE_ABS="$(abspath "$(dirname "$PROFILE")/$DATA_FILE")"
  else die 4 "DATA_FILE not found: '$DATA_FILE' (looked in the current directory and next to the profile)"
  fi
  [[ -s "$DATA_FILE_ABS" ]] || die 4 "DATA_FILE is empty: $DATA_FILE_ABS"
fi

# ---------------------------------------------------------------- secrets (names only)
SECRET_NAMES=()
if [[ -n "$SECRET_ENV_VARS" ]]; then
  IFS=',' read -r -a _names <<< "$SECRET_ENV_VARS"
  for n in "${_names[@]}"; do
    n="$(echo "$n" | tr -d '[:space:]')"
    [[ -n "$n" ]] || continue
    [[ "$n" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || die 4 "invalid name in SECRET_ENV_VARS: '$n'"
    [[ -n "${!n:-}" ]] || die 4 "required secret environment variable is not set: $n (export it in your shell; do not put it in a file)"
    SECRET_NAMES+=("$n")
  done
fi

# ---------------------------------------------------------------- dependencies
JMETER=""
if   [[ -n "${JMETER_BIN:-}" && -x "${JMETER_BIN}" ]]; then JMETER="$JMETER_BIN"
elif [[ -n "${JMETER_HOME:-}" && -x "${JMETER_HOME}/bin/jmeter" ]]; then JMETER="${JMETER_HOME}/bin/jmeter"
elif command -v jmeter >/dev/null 2>&1; then JMETER="$(command -v jmeter)"
fi
JAVA_VERSION="not found"
if command -v java >/dev/null 2>&1; then JAVA_VERSION="$(java -version 2>&1 | head -n 1)"; fi
JMETER_VERSION="not found"
if [[ -n "$JMETER" && "$JAVA_VERSION" != "not found" ]]; then
  JMETER_VERSION="$("$JMETER" --version 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -n 1 || true)"
  JMETER_VERSION="${JMETER_VERSION:-unknown}"
fi
if [[ "$DRY_RUN" -eq 0 ]]; then
  [[ "$JAVA_VERSION" != "not found" ]] || die 3 "java not found on PATH (JMeter 5.6.x needs Java 8+; 17 or 21 recommended)"
  [[ -n "$JMETER" ]] || die 3 "jmeter not found. Install Apache JMeter and put it on PATH, or set JMETER_HOME / JMETER_BIN."
fi

# ---------------------------------------------------------------- run directories
RESULTS_ROOT="$WORKSPACE/results"; REPORTS_ROOT="$WORKSPACE/reports"
if [[ -z "$RUN_ID" ]]; then
  n=0
  if [[ -d "$RESULTS_ROOT" ]]; then
    for d in "$RESULTS_ROOT"/run-*; do
      [[ -e "$d" ]] || continue
      num="$(basename "$d" | sed -E 's/^run-0*([0-9]+).*$/\1/')"
      if is_uint "$num" && [[ "$num" -gt "$n" ]]; then n="$num"; fi
    done
  fi
  RUN_ID="$(printf 'run-%03d' $(( n + 1 )))"
  [[ "$SMOKE" -eq 1 ]] && RUN_ID="${RUN_ID}-smoke"
fi
RUN_DIR="$RESULTS_ROOT/$RUN_ID"; REPORT_DIR="$REPORTS_ROOT/$RUN_ID"
[[ ! -e "$RUN_DIR" ]]    || die 6 "results for '$RUN_ID' already exist: $RUN_DIR (choose another --run-id; results are never overwritten)"
[[ ! -e "$REPORT_DIR" ]] || die 6 "report for '$RUN_ID' already exists: $REPORT_DIR"

if [[ "$REPORT" == "auto" ]]; then [[ "$SMOKE" -eq 1 ]] && REPORT="no" || REPORT="yes"; fi
SHUTDOWN_PORT="${JMETER_SHUTDOWN_PORT:-4445}"
is_uint "$SHUTDOWN_PORT" || die 2 "JMETER_SHUTDOWN_PORT must be an integer"

PLAN_ABS="$(abspath "$PLAN")"; PROFILE_ABS="$(abspath "$PROFILE")"

# ---------------------------------------------------------------- command
CMD=("${JMETER:-jmeter}" -n -t "$PLAN_ABS" -q "$PROFILE_ABS")
JPROPS=(
  "PROTOCOL=$PROTOCOL" "HOST=$HOST" "PORT=$PORT" "BASE_PATH=$BASE_PATH"
  "THREADS=$THREADS" "RAMP_UP=$RAMP_UP" "DURATION=$DURATION" "TARGET_RPS=$TARGET_RPS"
  "jmeterengine.nongui.port=$SHUTDOWN_PORT" "jmeterengine.nongui.maxport=$SHUTDOWN_PORT"
  "jmeter.save.saveservice.output_format=csv"
  "jmeter.save.saveservice.print_field_names=true"
  "jmeter.save.saveservice.timestamp_format=ms"
  "jmeter.save.saveservice.successful=true"
  "jmeter.save.saveservice.label=true"
  "jmeter.save.saveservice.response_code=true"
  "jmeter.save.saveservice.response_message=true"
  "jmeter.save.saveservice.assertion_results_failure_message=true"
  "jmeter.save.saveservice.thread_counts=true"
  "jmeter.save.saveservice.latency=true"
  "jmeter.save.saveservice.connect_time=true"
  "jmeter.save.saveservice.bytes=true"
  "jmeter.save.saveservice.sent_bytes=true"
  "jmeter.save.saveservice.url=true"
  "summariser.interval=10"
)
[[ -n "$DATA_FILE_ABS" ]] && JPROPS+=("DATA_FILE=$DATA_FILE_ABS")
for p in "${JPROPS[@]}"; do CMD+=("-J$p"); done

print_cmd() { # prints the command; the secrets file path is abstracted
  local out="" a
  for a in "$@"; do out+="$(printf '%q' "$a") "; done
  echo "${out% }"
}

echo "=================================================================="
echo " JMeter run: $RUN_ID   mode: $MODE   environment: $ENVIRONMENT"
echo "------------------------------------------------------------------"
echo " Target         : $PROTOCOL://$HOST:$PORT$BASE_PATH"
echo " Test plan      : $PLAN_ABS"
echo " Profile        : $PROFILE_ABS"
echo " Threads (VUs)  : $THREADS            (cap $MAX_THREADS)"
echo " Ramp-up        : ${RAMP_UP}s"
echo " Steady state   : ${DURATION}s       (total ${TOTAL_DURATION}s, cap ${MAX_DURATION_SEC}s)"
echo " Rate cap       : $TARGET_RPS req/s  (cap $MAX_RPS)"
echo " Data file      : ${DATA_FILE_ABS:-none}"
echo " Secrets        : ${SECRET_NAMES[*]:-none} (names only; values read from the environment)"
echo " Stop conditions: error%>${STOP_ERROR_PCT:-off}  p95>${STOP_P95_MS:-off}ms  window ${STOP_WINDOW_SEC:-30}s x ${STOP_CONSECUTIVE:-2}"
echo " Approval       : ${APPROVED:-n/a (smoke)}"
echo " Java           : $JAVA_VERSION"
echo " JMeter         : ${JMETER:-not found} ($JMETER_VERSION)"
echo " Results        : $RUN_DIR/results.jtl"
echo " HTML report    : $([[ "$REPORT" == "yes" ]] && echo "$REPORT_DIR" || echo "not requested")"
echo "=================================================================="

FULL_CMD=("${CMD[@]}")
[[ ${#SECRET_NAMES[@]} -gt 0 ]] && FULL_CMD+=(-q "<secrets-file>")
FULL_CMD+=(-l "$RUN_DIR/results.jtl" -j "$RUN_DIR/jmeter.log")
[[ "$REPORT" == "yes" ]] && FULL_CMD+=(-e -o "$REPORT_DIR")
[[ ${#EXTRA_ARGS[@]} -gt 0 ]] && FULL_CMD+=("${EXTRA_ARGS[@]}")

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "DRY RUN - nothing executed. Command that would run:"
  print_cmd "${FULL_CMD[@]}"
  [[ -n "$JMETER" ]] || warn "jmeter was not found; install it before a real run"
  exit 0
fi

# ---------------------------------------------------------------- execute
mkdir -p "$RUN_DIR" "$REPORTS_ROOT"
SECRETS_FILE=""
JMETER_PID=""; WATCHDOG_PID=""
cleanup() {
  [[ -n "$SECRETS_FILE" && -f "$SECRETS_FILE" ]] && rm -f "$SECRETS_FILE"
  [[ -n "$WATCHDOG_PID" ]] && kill "$WATCHDOG_PID" 2>/dev/null || true
}
request_shutdown() {
  warn "signal received - asking JMeter to shut down gracefully (UDP $SHUTDOWN_PORT)"
  (echo -n "Shutdown" > "/dev/udp/127.0.0.1/$SHUTDOWN_PORT") 2>/dev/null || true
  sleep 10
  if [[ -n "$JMETER_PID" ]] && kill -0 "$JMETER_PID" 2>/dev/null; then
    (echo -n "StopTestNow" > "/dev/udp/127.0.0.1/$SHUTDOWN_PORT") 2>/dev/null || true
    sleep 5
    pkill -TERM -P "$JMETER_PID" 2>/dev/null || true
    kill -TERM "$JMETER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap request_shutdown INT TERM

if [[ ${#SECRET_NAMES[@]} -gt 0 ]]; then
  SECRETS_FILE="$(umask 077 && mktemp "${TMPDIR:-/tmp}/jmeter-secrets.XXXXXX")"
  for n in "${SECRET_NAMES[@]}"; do
    v="${!n}"; v="${v//\\/\\\\}"       # escape backslashes for .properties syntax
    printf '%s=%s\n' "$n" "$v" >> "$SECRETS_FILE"
  done
  CMD+=(-q "$SECRETS_FILE")
fi
CMD+=(-l "$RUN_DIR/results.jtl" -j "$RUN_DIR/jmeter.log")
[[ "$REPORT" == "yes" ]] && CMD+=(-e -o "$REPORT_DIR")
[[ ${#EXTRA_ARGS[@]} -gt 0 ]] && CMD+=("${EXTRA_ARGS[@]}")

cp "$PROFILE_ABS" "$RUN_DIR/profile.properties"
cp "$CAPS" "$RUN_DIR/safety-caps.properties"
PLAN_SHA="$( (sha256sum "$PLAN_ABS" 2>/dev/null || shasum -a 256 "$PLAN_ABS" 2>/dev/null || echo "unavailable") | awk '{print $1}')"
START_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
{
  echo "run_id=$RUN_ID"
  echo "mode=$MODE"
  echo "environment=$ENVIRONMENT"
  echo "started_utc=$START_ISO"
  echo "target=$PROTOCOL://$HOST:$PORT$BASE_PATH"
  echo "plan=$PLAN_ABS"
  echo "plan_sha256=$PLAN_SHA"
  echo "threads=$THREADS"
  echo "ramp_up_sec=$RAMP_UP"
  echo "steady_state_sec=$DURATION"
  echo "target_rps_cap=$TARGET_RPS"
  echo "data_file=${DATA_FILE_ABS:-}"
  echo "secret_env_vars=${SECRET_NAMES[*]:-}"
  echo "approval=${APPROVED:-smoke (no approval required)}"
  echo "java=$JAVA_VERSION"
  echo "jmeter=$JMETER ($JMETER_VERSION)"
  echo "load_generator=$(uname -srm) cpus=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo '?')"
  echo "command=$(print_cmd "${FULL_CMD[@]}")"
} > "$RUN_DIR/run-manifest.txt"

info "starting JMeter ..."
"${CMD[@]}" > >(tee "$RUN_DIR/console.log") 2>&1 &
JMETER_PID=$!

if [[ "$WATCHDOG" -eq 1 && ( -n "$STOP_ERROR_PCT" || -n "$STOP_P95_MS" ) ]]; then
  if command -v python3 >/dev/null 2>&1; then
    WD_ARGS=(--jtl "$RUN_DIR/results.jtl" --pid "$JMETER_PID" --port "$SHUTDOWN_PORT"
             --flag-file "$RUN_DIR/STOPPED_BY_WATCHDOG"
             --window "${STOP_WINDOW_SEC:-30}" --consecutive "${STOP_CONSECUTIVE:-2}"
             --min-samples "${STOP_MIN_SAMPLES:-20}")
    [[ -n "$STOP_ERROR_PCT" ]] && WD_ARGS+=(--error-pct "$STOP_ERROR_PCT")
    [[ -n "$STOP_P95_MS" ]]    && WD_ARGS+=(--p95-ms "$STOP_P95_MS")
    python3 "$SCRIPT_DIR/watchdog.py" "${WD_ARGS[@]}" &
    WATCHDOG_PID=$!
  else
    warn "python3 not found - stop-condition watchdog NOT running; monitor the run manually"
  fi
elif [[ "$WATCHDOG" -eq 1 ]]; then
  warn "no STOP_ERROR_PCT / STOP_P95_MS in caps - no automatic stop condition is active"
fi

set +e
wait "$JMETER_PID"; JM_EXIT=$?
# A trapped signal interrupts 'wait'; wait again until JMeter is really gone.
while kill -0 "$JMETER_PID" 2>/dev/null; do wait "$JMETER_PID"; JM_EXIT=$?; done
set -e
echo "finished_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$RUN_DIR/run-manifest.txt"
echo "jmeter_exit_code=$JM_EXIT" >> "$RUN_DIR/run-manifest.txt"

# ---------------------------------------------------------------- outcome
SAMPLES=0
if [[ -f "$RUN_DIR/results.jtl" ]]; then
  SAMPLES=$(( $(wc -l < "$RUN_DIR/results.jtl") - 1 )); [[ "$SAMPLES" -ge 0 ]] || SAMPLES=0
fi
LOG_ERRORS=0
[[ -f "$RUN_DIR/jmeter.log" ]] && LOG_ERRORS="$(grep -c ' ERROR ' "$RUN_DIR/jmeter.log" || true)"
FAILED=0
[[ -f "$RUN_DIR/results.jtl" ]] && FAILED="$(grep -c ',false,' "$RUN_DIR/results.jtl" || true)"

echo "------------------------------------------------------------------"
echo " Run $RUN_ID finished. JMeter exit code: $JM_EXIT"
echo " Result rows (approx.) : $SAMPLES"
echo " Failed rows (approx.) : $FAILED"
echo " ERROR lines in log    : $LOG_ERRORS   ($RUN_DIR/jmeter.log)"
grep -E '^summary =' "$RUN_DIR/console.log" 2>/dev/null | tail -n 1 || true
echo " Artifacts             : $RUN_DIR"
echo " Analyze with          : python3 $SCRIPT_DIR/analyze-results.py $RUN_DIR/results.jtl"
echo "------------------------------------------------------------------"

if [[ -f "$RUN_DIR/STOPPED_BY_WATCHDOG" ]]; then
  echo "STOPPED BY SAFETY STOP CONDITION: $(cat "$RUN_DIR/STOPPED_BY_WATCHDOG")" >&2
  echo "stopped_by_watchdog=yes" >> "$RUN_DIR/run-manifest.txt"
  exit 9
fi
[[ "$JM_EXIT" -eq 0 ]] || die 7 "JMeter exited with code $JM_EXIT - see $RUN_DIR/jmeter.log"
[[ "$SAMPLES" -ge 1 ]] || die 8 "no samples were recorded - see $RUN_DIR/jmeter.log (plan may have no enabled thread group, or failed to load)"
if [[ "$LOG_ERRORS" -gt 0 ]]; then
  warn "jmeter.log contains $LOG_ERRORS ERROR line(s); review them before trusting the results"
fi
if [[ "$SMOKE" -eq 1 && "$FAILED" -gt 0 ]]; then
  die 10 "smoke run has $FAILED failed sample row(s) - fix the plan, data or authentication and smoke again before any load"
fi
exit 0
