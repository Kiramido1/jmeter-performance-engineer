# jmeter-performance-engineer

A [Claude Code](https://claude.com/claude-code) skill that makes Claude work as a senior performance
test engineer with Apache JMeter. It covers the whole lifecycle, from the first question to the
final report:

requirements interview → API discovery → workload design → `.jmx` generation → static validation →
smoke test → approved CLI execution behind safety caps → analysis from raw samples → professional
report.

**New to performance testing?** Read the
[Performance Testing Field Guide (PDF, 14 pages)](docs/performance-testing-field-guide.pdf): what
Apache JMeter is and how it works, the concepts that matter (users versus requests per second, percentiles, test types, realistic
workloads, Little's Law and saturation, valid results) and what to prepare to get the best results from this skill.

العربية: [README.ar.md](README.ar.md)

## Contents

- [Why this skill](#why-this-skill)
- [Install](#install)
- [Requirements](#requirements)
- [Use](#use)
- [How it works](#how-it-works)
- [Safety model](#safety-model)
- [Repository layout](#repository-layout)
- [Scripts](#scripts)
- [Configuration files](#configuration-files)
- [Try it safely with the mock API](#try-it-safely-with-the-mock-api)
- [Example conversation](#example-conversation)
- [How it was verified](#how-it-was-verified)
- [Known limitations](#known-limitations)

## Why this skill

Asking an assistant for "a JMeter script" usually produces a file full of guessed numbers and
hardcoded values, with no check that the target may be tested at all. This skill changes the order
of work:

- It **interviews first**, one question at a time, and reads the project's OpenAPI specs and Postman
  collections before asking for anything it can find itself.
- It **never invents workload numbers or thresholds**. Values come from the user, from evidence, or
  are proposed as labelled assumptions that need approval.
- It **sends no traffic without authorization** and **no load without explicit approval** of the
  exact workload.
- It **keeps secrets out** of the chat, the plan, the logs, the reports and the command line.
- It **analyzes raw samples** and separates confirmed bottlenecks from suspicions and symptoms.

## Install

The repository root is the skill directory, so cloning it into a skills folder installs it.

```bash
# For all your projects
git clone https://github.com/Kiramido1/jmeter-performance-engineer.git \
  ~/.claude/skills/jmeter-performance-engineer

# Or for one project (shareable with the team through that project's git)
git clone https://github.com/Kiramido1/jmeter-performance-engineer.git \
  <project>/.claude/skills/jmeter-performance-engineer
```

Start a new Claude Code session afterwards so the skill is picked up. Update later with
`git pull` inside the skill directory.

## Requirements

| Tool | Needed for | Notes |
|---|---|---|
| Apache JMeter 5.6.x | running tests, HTML dashboards | not needed to generate and lint plans |
| Java 8+ (17 or 21 recommended) | JMeter | |
| Python 3.8+ | lint, watchdog, result analysis | standard library only |
| bash, awk | wrapper scripts | Linux and macOS; on Windows use WSL or Git Bash |
| xmllint (optional) | extra XML check | |

### Configure JMeter

1. Download the binary archive from <https://jmeter.apache.org/download_jmeter.cgi> and unpack it,
   for example to `~/tools/apache-jmeter-5.6.3`.
2. Make it discoverable, in any one of these ways:
   ```bash
   export JMETER_HOME=~/tools/apache-jmeter-5.6.3
   export PATH="$HOME/tools/apache-jmeter-5.6.3/bin:$PATH"
   export JMETER_BIN=~/tools/apache-jmeter-5.6.3/bin/jmeter
   ```
3. Optional, for larger tests: `export JVM_ARGS="-Xms1g -Xmx1g"`.
4. Check: `scripts/validate-jmeter.sh --env`.

No JMeter plugins are required. The skill never installs anything without asking. Without JMeter it
still produces the plan, the configuration and the exact commands, and marks execution as not
performed.

## Use

**Automatic:** ask Claude for a performance, load, stress, spike, soak or capacity test, a JMeter
script, a benchmark, a performance regression check, or an analysis of a `.jtl` file.

**Manual:**

```text
/jmeter-performance-engineer load test the staging orders API
```

**On an existing API project:** start Claude Code in the project root and invoke the skill. It looks
for OpenAPI specs, Postman collections and existing tests, interviews you for what it could not find
(authorization, limits, workload, criteria), and writes everything under `performance-testing/`.
Application code is not modified.

**Secrets** never go into the chat or into files. Export them in your own shell and tell Claude only
the variable name:

```bash
read -rs API_TOKEN && export API_TOKEN
```

## How it works

Ten phases, each with a gate that must be passed before the next one starts:

| # | Phase | Output | Gate |
|---|---|---|---|
| 0 | Inspect | what already exists: specs, collections, tests, JMeter install | none |
| 1 | Interview | `documentation/test-requirements.md` | authorization confirmed; unknowns recorded as assumptions |
| 2 | Discovery | endpoint inventory and user journeys | user confirms journeys and exclusions |
| 3 | Strategy | `documentation/performance-test-plan.md` with the test matrix | user approves scenarios, numbers, criteria |
| 4 | Build | `.jmx`, workload profiles, safety caps, criteria, data files | static validation passes |
| 5 | Smoke | 1 user, about 20 s; correlation and side effects verified | zero failed samples |
| 6 | Approval | workload approval summary | explicit "yes" for this scenario |
| 7 | Execute | run directory: JTL, logs, manifest, HTML dashboard | completed, or stopped by a stop condition |
| 8 | Analyze | statistics, errors, time series, verdict | none |
| 9 | Report | `documentation/performance-report.md` (19 sections) | none |

The interview covers the application, authorization and safety, the objective, the workload,
authentication and test data, acceptance criteria, and observability. Whenever the user's numbers mix
up users and request rate, Claude explains the difference:

```text
RPS = virtual users / (response time + think time)
100 users with 200 ms responses and 2 s think time  ->  about 45 requests per second, not 100
```

Supported test types: baseline, load, stress, spike, soak and capacity, each with its shape, entry
conditions and stop criteria, presented as a matrix:

| Scenario | Virtual Users / RPS | Ramp-up | Duration | Expected Results |
|---|---|---|---|---|

Each run writes to its own directory in a per-session workspace:

```text
performance-testing/
├── test-plans/      api-load-test.jmx
├── config/          <scenario>.properties, safety-caps.properties, criteria.properties
├── data/            users.csv (git-ignored)
├── results/         run-001/ ... (JTL, jmeter.log, console.log, run-manifest.txt, analysis)
├── reports/         run-001/ (HTML dashboard)
└── documentation/   test-requirements.md, performance-test-plan.md, performance-report.md
```

## Safety model

| Risk | How it is handled |
|---|---|
| Testing a system without permission | No request is sent until the user confirms ownership or permission; the host must be listed in `ALLOWED_HOSTS` or the run script refuses |
| Accidental high load | `MAX_THREADS`, `MAX_RPS`, `MAX_DURATION_SEC` in the caps file; an uncapped rate is refused |
| Load without consent | Only a smoke run may follow authorization; every other run needs `--approved "<who, when>"`, given only after an explicit yes in the conversation |
| Production | Requires `PRODUCTION_AUTHORIZED=yes`, a stop condition, and the watchdog |
| Runaway test | The watchdog stops JMeter when error rate or p95 breaches the agreed limit; Ctrl-C shuts down gracefully |
| Leaked credentials | Secrets are read from environment variables into a temporary private file passed with `-q`, never `-J`; the lint rejects hardcoded credentials; profiles with secret-looking values are refused |
| Lost evidence | Run ids are never reused; analysis output is never overwritten |
| Harmful side effects | Endpoints are classified (safe read, reversible write, external effect, destructive); payments, e-mail, SMS and third parties are excluded until confirmed |
| Wrong conclusions | PASS/FAIL only against approved criteria; findings labelled Confirmed, Suspected, Observed symptom or Insufficient evidence |

## Repository layout

```text
jmeter-performance-engineer/
├── SKILL.md                              workflow, gates and rules (loaded when the skill triggers)
├── README.md / README.ar.md              this documentation
├── docs/performance-testing-field-guide.pdf   concepts and preparation guide for users
├── references/                           loaded on demand
│   ├── workload-modeling.md              interview, VU/RPS arithmetic, open vs closed, pacing, data volume
│   ├── performance-testing-types.md      baseline, load, stress, spike, soak, capacity; test matrix
│   ├── api-performance-testing.md        discovery, endpoint inventory, journeys, REST/GraphQL/web
│   ├── jmeter-fundamentals.md            JMX structure, scoping, element XML, CLI, generator hygiene
│   ├── authentication-and-correlation.md secrets, bearer/JWT/OAuth2/cookies, refresh, extractors, CSV
│   ├── result-analysis.md                JTL columns, metrics, percentiles, errors, verdicts, comparisons
│   ├── bottleneck-investigation.md       monitoring, stop conditions, evidence levels, symptom map
│   ├── reporting-standards.md            report sections, status rules, findings, recommendations
│   ├── performance-theory.md             Little's Law, utilization, Amdahl/USL, tail latency, coordinated omission
│   ├── slo-and-acceptance-criteria.md    SLI/SLO/SLA, writing testable criteria, Apdex, error budgets
│   ├── diagnostics-cookbook.md           USE/RED methods, read-only commands per stack (host, JVM, DB, k8s)
│   ├── ci-and-regression.md              baselines, noise, thresholds, pipeline stages, GitHub Actions example
│   ├── troubleshooting-jmeter.md         symptom-to-fix tables for plan, request, load and generator problems
│   ├── professional-practice.md          readiness review, risk register, communication, self-review, anti-patterns
│   └── sources.md                        link-checked bibliography behind every rule
├── templates/
│   ├── test-requirements.md              output of the interview (confirmed vs assumed)
│   ├── performance-test-plan.md          strategy, scenarios, criteria, approvals
│   ├── performance-report.md             the 19-section final report
│   └── test-execution-summary.md         short note after a single run
├── scripts/
│   ├── init-workspace.sh                 creates performance-testing/ with a protective .gitignore
│   ├── validate-jmeter.sh                environment check + static validation (no traffic)
│   ├── jmx_lint.py                       JMX structural / safety / secrets / correlation lint
│   ├── run-jmeter.sh                     guarded CLI execution: caps, approvals, secrets, run ids
│   ├── watchdog.py                       stops JMeter when a stop condition is breached
│   └── analyze-results.py                statistics, errors, time series, verdict, run comparison
└── examples/
    ├── sample-api-test.jmx               REST template: login, correlation, mix, pacing, rate cap
    ├── sample-test.properties            workload profile
    ├── sample-safety-caps.properties     authorized hosts, ceilings, stop conditions
    ├── sample-criteria.properties        acceptance criteria format
    ├── sample-users.csv                  mock accounts for the mock API only
    └── mock-api.py                       localhost API matching the sample plan
```

## Scripts

The scripts work on their own, without Claude.

```bash
S=~/.claude/skills/jmeter-performance-engineer

$S/scripts/init-workspace.sh performance-testing

$S/scripts/validate-jmeter.sh --plan P.jmx --profile load.properties --caps safety-caps.properties

$S/scripts/run-jmeter.sh --smoke --plan P.jmx --profile load.properties --caps safety-caps.properties

$S/scripts/run-jmeter.sh --plan P.jmx --profile load.properties --caps safety-caps.properties \
    --approved "name, date, scenario"

python3 $S/scripts/analyze-results.py performance-testing/results/run-002/results.jtl \
    --criteria criteria.properties --exclude-rampup 60 --target-rps 15 \
    --md analysis.md --json analysis.json
```

### `validate-jmeter.sh` and `jmx_lint.py`

Static checks that send no traffic: XML well-formedness and element/`hashTree` pairing, functional
mode, endless loops, missing HTTP timeouts, enabled GUI listeners, hardcoded hosts and credentials,
samplers without assertions, extractors without defaults, undefined variables, properties with no
default and no profile value, missing data files, plugin dependencies, BeanShell, and profile values
against the caps. `--strict` turns warnings into errors. `--env` only checks Java, JMeter and Python.

### `run-jmeter.sh`

Splits `BASE_URL` into protocol, host, port and base path; forces CSV results with the columns the
analysis needs; writes `results/<run-id>/` with the JTL, `jmeter.log`, `console.log`, a manifest
(versions, plan hash, effective workload, approval note, exact command) and copies of the profile and
caps; generates the HTML dashboard for non-smoke runs. `--dry-run` prints the command without running.

| Exit code | Meaning |
|---:|---|
| 0 | run completed |
| 2 | usage error |
| 3 | Java or JMeter missing |
| 4 | invalid input (plan, profile, data file, secret variable unset) |
| 5 | safety cap or authorization violation |
| 6 | run id already exists |
| 7 | JMeter failed |
| 8 | no results produced |
| 9 | stopped by a stop condition |
| 10 | smoke run had failed samples |

### `analyze-results.py`

Reads the CSV JTL and reports: samples, successes, failures, error %, average, median, p90, p95,
p99, min, max, throughput, response sizes, latency and connect time; the same per request and per
transaction; errors by category (HTTP 4xx, 5xx, authentication, rate limiting, assertion, connect
and read timeouts, refused or reset connections, DNS, TLS, load-generator exhaustion); a time series;
and a first-third versus last-third degradation check. Percentiles are nearest-rank values from the
raw samples and are never averaged. Transaction Controller rows are reported separately so they do
not double-count their children.

Verdict and exit code: PASS or OBSERVATIONAL (0), FAIL (1), INCONCLUSIVE (3), bad input (2).
`--compare baseline.jtl` adds deltas and flags runs that are not comparable.

## Configuration files

**Workload profile** (`config/<scenario>.properties`), one per scenario, no secrets:

```properties
BASE_URL=https://staging.example.com/api
THREADS=50
RAMP_UP=120
# steady-state seconds after ramp-up
DURATION=1200
# request-rate cap for the whole thread group
TARGET_RPS=20
THINK_TIME_MS=1000
THINK_TIME_JITTER_MS=500
WRITE_PERCENT=10
CONNECT_TIMEOUT=5000
RESPONSE_TIMEOUT=30000
DATA_FILE=../data/users.csv
# names only; values come from the environment
SECRET_ENV_VARS=API_TOKEN
```

**Safety caps** (`config/safety-caps.properties`), the approved envelope:

```properties
ALLOWED_HOSTS=staging.example.com
ENVIRONMENT=staging
PRODUCTION_AUTHORIZED=no
MAX_THREADS=100
MAX_RPS=40
MAX_DURATION_SEC=3600
STOP_ERROR_PCT=5
STOP_P95_MS=5000
STOP_WINDOW_SEC=30
STOP_CONSECUTIVE=2
```

**Acceptance criteria** (`config/criteria.properties`), approved values only:

```properties
max_p95_ms=500
max_p99_ms=1000
max_error_pct=1.0
min_throughput_rps=18
label.POST /orders.max_p95_ms=1000
```

With no criteria file the analysis is reported as OBSERVATIONAL instead of PASS or FAIL.

## Try it safely with the mock API

```bash
S=~/.claude/skills/jmeter-performance-engineer
python3 $S/examples/mock-api.py --port 8089 &          # binds to 127.0.0.1 only

cd $S/examples
../scripts/validate-jmeter.sh --plan sample-api-test.jmx \
    --profile sample-test.properties --caps sample-safety-caps.properties
../scripts/run-jmeter.sh --smoke --plan sample-api-test.jmx \
    --profile sample-test.properties --caps sample-safety-caps.properties --workspace /tmp/perf-demo
python3 ../scripts/analyze-results.py /tmp/perf-demo/results/run-001-smoke/results.jtl
```

`mock-api.py --latency-ms 400` or `--error-pct 30` lets you watch the stop conditions and the error
analysis work.

## Example conversation

> **User:** I need to load test our orders API before Friday's release.
>
> **Claude:** I found `docs/openapi.yaml` (14 operations, bearer auth) and no existing load tests.
> First question: which environment should I target, and do you own it or have explicit permission
> to load test it?
>
> **User:** Staging, https://staging.shop.example/api. It's ours, but QA shares it.
>
> **Claude:** Since it is shared: what is the most I may generate (concurrent users and requests per
> second), and in which time window?
>
> **User:** Up to 100 users, tonight after 20:00. No idea about RPS.
>
> **Claude:** Users and requests per second are different things: 100 users pausing 3 s between
> actions produce roughly 30 req/s, not 100. How many requests do you see in a busy production hour?
>
> **User:** About 6,000 sessions in the peak hour, around 12 calls each.
>
> **Claude:** That is 6,000 × 12 / 3,600 = 20 req/s, which I will treat as expected peak (derived
> from your figures). `POST /orders` creates data and the spec mentions a confirmation e-mail. Is
> e-mail stubbed on staging, and may I create test orders?
>
> **User:** E-mail is stubbed. Orders are fine, keep them identifiable. Payments must not be touched.
>
> **Claude:** `/payments` is excluded, and orders will carry a `perf-` reference. How many test
> accounts can I use, and what response time and error rate count as acceptable?
>
> **User:** 50 accounts. No formal targets.
>
> **Claude:** Proposed, as assumptions for you to approve: p95 ≤ 500 ms for reads, p95 ≤ 1 s for
> order creation, errors ≤ 1%. Do you accept these as pass/fail criteria?
>
> **User:** Yes.
>
> **Claude:** Proposed matrix:
>
> | Scenario | Virtual Users / RPS | Ramp-up | Duration | Expected Results |
> |---|---|---|---|---|
> | Baseline | 2 VU / cap 2 req/s | 10 s | 5 min | reference latency, 0 errors |
> | Load, expected peak | 50 VU / cap 20 req/s | 2 min | 20 min | criteria met |
> | Stress, steps | 50 VU / cap 25 to 40 req/s | 1 min each | 5 min each | find the knee; stop at 5% errors |
>
> Please put the accounts in `performance-testing/data/users.csv` with the header
> `USERNAME,PASSWORD`. The plan is generated and static validation passes. May I run the smoke test
> (1 user, 20 s)?
>
> **User:** Accounts are in. Go.
>
> **Claude:** Smoke `run-001-smoke`: 27 requests, 0 errors, token and order ids extracted correctly.
>
> ```text
> WORKLOAD APPROVAL REQUEST
> Target   : https://staging.shop.example/api (staging, shared)
> Scenario : Load, expected peak
> Load     : 50 virtual users, rate capped at 20 req/s
> Shape    : ramp-up 120 s, steady 1200 s
> Stop if  : error rate > 5% or p95 > 5000 ms over 30 s
> Proceed? (yes / change / no)
> ```
>
> **User:** yes
>
> **Claude:** Load `run-003` completed: 23,940 samples, 19.9 req/s achieved of 20, p95 412 ms,
> p99 890 ms, errors 0.08%. **PASS** on all three criteria. One observation: p95 of `POST /orders`
> rose from 610 ms in the first third to 840 ms in the last third at constant load. Server metrics
> were not shared, so this is an observed symptom and not a diagnosed cause. The report is in
> `performance-testing/documentation/performance-report.md`.

The figures in this conversation are illustrative.

## How it was verified

Checked on Linux with Apache JMeter 5.6.3, OpenJDK 21 and Python 3.13, against the bundled localhost
mock API only.

| Check | Result |
|---|---|
| `bash -n` on the shell scripts, `py_compile` on the Python files | pass |
| Sample JMX: `xmllint` and lint | 0 errors, 0 warnings |
| Lint against a deliberately bad plan | 6 errors and 7 warnings, all expected |
| `run-jmeter.sh` refusals (host, caps, uncapped rate, no approval, production, secrets, run id) | pass |
| Analyzer percentiles against an independent calculation | identical |
| JMeter smoke run, 1 user | 0 errors; login and correlation work |
| Write path at 100% | orders created and read back, 0 errors |
| 5 users with a 5 req/s cap, with dashboard | 5.0 req/s achieved; HTML report generated |
| Failed login | that user stops; smoke exits with code 10 |
| Stop condition on a slowed mock | JMeter shut down gracefully; exit code 9 |

Not checked: `shellcheck` was not available; Windows was not tested.

## Known limitations

- HTTP(S) APIs and protocol-level web testing. No browser rendering or JavaScript execution.
- The sample plan is a closed model with a rate cap. True arrival-rate tests need the Precise
  Throughput Timer or Open Model Thread Group, which are documented but not templated.
- The token-refresh, OAuth2 and cookie/CSRF snippets in the references were not executed; the bearer
  login flow in the sample plan was.
- The standard Thread Group has no ramp-down; step and spike shapes are built from several profiles
  or thread groups.
- The watchdog enforces client-side stop conditions (error rate, p95) with a few seconds of lag.
  Server-side limits must be watched by a person or existing alerting.
- Single load generator. Distributed mode is described in the references but not automated.
- The lint is static: it cannot prove a plan works against a given API. The smoke run does that.
- Bottleneck attribution needs server-side metrics that the user provides.
- The `--approved` note records an approval in the run manifest; it cannot prove one was given.
- Result analysis reads CSV JTLs with a header row, in memory; very large files need enough RAM.
