# Reporting standards

Reports are written in English unless the user asks otherwise, from
`templates/performance-report.md`, and saved to
`performance-testing/documentation/performance-report.md` (add a date or run id to the file name
when several reports exist; never overwrite an earlier report without being asked).

## Principles

1. **Traceable.** Every number comes from a named results file and can be regenerated with a command
   in the report. Copy figures from `analysis.md` / `analysis.json`; do not retype from memory.
2. **Honest about what was done.** State plainly which scenarios ran, which were aborted, which were
   planned and not run. If nothing was executed, the document is a test plan and is titled as one.
3. **Decision first.** A reader who stops after the executive summary knows the verdict, the
   biggest risk and the next action.
4. **Facts, then interpretation.** Keep measured values, inferences and assumptions visibly apart.
5. **No invented judgment.** PASS and FAIL exist only relative to criteria the user approved before
   the run.

## Required sections

| # | Section | Must contain |
|---|---|---|
| 1 | Executive Summary | verdict per scenario, three to five key findings in plain language, top recommendation; no jargon |
| 2 | Testing Objective | the decision this test supports and the questions it answers |
| 3 | Scope and Exclusions | journeys and endpoints tested; what was excluded and why (side effects, authorization, time) |
| 4 | Environment Information | target URL and environment, build/version, sizing if known, data volume, shared or dedicated, load generator (host, CPU, JMeter and Java versions), network position, test window |
| 5 | Application and API Overview | short description, endpoint inventory of in-scope operations, auth mechanism (no secrets) |
| 6 | Workload Model | users, rate, think time, mix, open/closed model, how the numbers were obtained (confirmed, derived, assumed) |
| 7 | Test Scenarios | the test matrix with the reason for each row |
| 8 | Acceptance Criteria | approved thresholds and who approved them; or the statement that none exist |
| 9 | Execution Details | per run: run id, date/time (UTC), profile, duration, approval note, completed or stopped and why, deviations from plan |
| 10 | Performance Results | summary table plus achieved versus target throughput |
| 11 | Endpoint-Level Analysis | per-request and per-transaction tables; commentary on the slowest and the most important ones |
| 12 | Error Analysis | counts by category, by request, by time; root failure versus cascade; script-caused versus system-caused |
| 13 | Bottleneck Investigation | generator health check; server-side observations; each finding with its evidence level |
| 14 | Identified Issues | numbered issues with severity, evidence, impact |
| 15 | Recommendations | prioritized, actionable, tied to issue numbers |
| 16 | Risks and Limitations | what the test does not show |
| 17 | Re-testing Recommendations | which runs to repeat after which change, and what result would close each issue |
| 18 | Reproduction Commands | exact commands, with secret names only |
| 19 | Generated Artifacts | paths of plans, profiles, caps, criteria, results, dashboards, analyses |

## Summary table

| Scenario | Samples | Throughput | Average | p95 | p99 | Error % | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| Load - expected (run-002) | 54,210 | 30.1 req/s | 182 ms | 410 ms | 780 ms | 0.12 | PASS |

Always include units, the run id, and whether ramp-up was excluded. State under the table: the
percentile method (nearest-rank from raw samples), that overall figures cover request samples and
transactions are listed separately, and the steady-state window used.

## Status rules

| Status | Use when |
|---|---|
| PASS | every approved criterion was met in steady state and the run was valid |
| FAIL | at least one approved criterion was not met |
| INCONCLUSIVE | run invalid or insufficient: aborted, too few samples, target load not reached, generator saturated, script errors dominate, criterion not evaluable |
| OBSERVATIONAL | no approved criteria; exploratory measurement |
| BASELINE | no approved criteria; the run establishes the reference for later comparisons |
| NOT EXECUTED | planned but not run; give the reason |

A run stopped by a stop condition is normally FAIL for the criterion that was breached (if that
criterion was approved) or INCONCLUSIVE otherwise, with the stop reason quoted from the run
directory.

## Writing findings

Each finding has: what was observed (numbers, run id, time window), at what load, the evidence
level (Confirmed / Suspected / Observed symptom / Insufficient evidence), and the impact.

Good: "At 80 virtual users (run-003, 14:10-14:30 UTC) p95 for `POST /orders` was 2,410 ms against a
1,000 ms limit, while at 40 users (run-002) it was 380 ms. Server metrics were not available, so
the cause is undetermined (observed symptom)."

Avoid: "The system is slow under load due to database issues." (no numbers, no load level, an
unproven cause).

Words to keep precise: *users* versus *requests per second*; *average* versus *median*;
*throughput achieved* versus *throughput targeted*; *errors* (failed samples) versus *slow*
(successful and over a threshold).

## Issues and severity

| Severity | Meaning |
|---|---|
| Critical | criteria failed at expected load, data corruption, or the service became unavailable |
| High | criteria failed at peak load, or errors above the limit |
| Medium | criteria met with little headroom, degradation over time, single endpoint outlier |
| Low | minor inefficiency or observation |

Give each issue an id (PERF-01 ...), the evidence, the affected journeys, and a link to the
recommendation.

## Recommendations

Each recommendation states: priority (P1-P3), the action, the issue it addresses, the owner type
(dev, ops, QA), the expected effect, and how to verify it (which run to repeat and what result
closes it). Order by priority.

- Actionable: "Enable the slow query log (threshold 200 ms) on staging and repeat run-003 to
  identify which statements dominate `POST /orders` at 80 users."
- Not actionable: "Optimize the database." / "Consider scaling."

When evidence is missing, the first recommendation is to obtain it. Do not recommend specific
tuning (pool sizes, instance types, indexes) without evidence pointing there.

## Risks and limitations: always consider

- Environment differs from production (size, data volume, topology, network): results do not
  transfer linearly.
- Protocol-level test: no browser rendering or client-side time.
- Workload is a model: mix, think time and data distribution are approximations; list the assumed
  ones.
- Closed-model load underestimates latency under overload.
- Single load generator and its network position.
- Server-side metrics missing or partial.
- Short duration: slow leaks and periodic jobs not exercised.
- Excluded endpoints and third parties (stubbed or skipped).
- Single run per scenario: run-to-run variance not measured.
- Caches warm or cold; test data reused across runs.

## Reproduction and artifacts

Reproduction commands are the exact `run-jmeter.sh` and `analyze-results.py` invocations (available
in `run-manifest.txt`), with environment variable *names* for secrets and a note on which variables
must be exported. List artifact paths relative to the workspace. Raw JTLs are kept; say where and
how large.

## Before delivering: checklist

- [ ] Every number matches the analysis output for the stated run id
- [ ] Verdicts follow the status rules; no thresholds introduced after the fact
- [ ] Executed, aborted and not-executed scenarios are clearly distinguished
- [ ] Each finding carries an evidence level; no unproven root causes
- [ ] Recommendations are prioritized, specific, and tied to issues
- [ ] Assumptions are listed and marked
- [ ] No secrets, tokens, passwords or personal data anywhere in the report
- [ ] Reproduction commands and artifact paths are present and correct
