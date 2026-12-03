# Test Execution Summary - <scenario> (<run-id>)

| | |
|---|---|
| Target | <base URL> (<environment>) |
| Started / finished (UTC) | |
| Mode | smoke / load |
| Workload | <N> VUs, rate cap <R> req/s, ramp-up <s>, steady state <s> |
| Approval | <who, when> / n/a (smoke) |
| Outcome | Completed / Stopped by stop condition: <reason> / Failed: <reason> |
| JMeter exit code | |

## Result

| Scenario | Samples | Throughput | Average | p95 | p99 | Error % | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| | | req/s | ms | ms | ms | | PASS / FAIL / INCONCLUSIVE / OBSERVATIONAL |

Target rate <R> req/s, achieved <r> req/s (<%>). Steady-state window: <s> s (ramp-up excluded: yes/no).

## Checks

| Check | Result |
|---|---|
| All requests returned expected status and body | |
| Authentication and correlation worked (no `NOT_FOUND`) | |
| Achieved load close to target | |
| Load generator healthy (CPU, memory, `jmeter.log` clean) | |
| No unexpected side effects | |
| Stop conditions | not triggered / triggered at <time>: <reason> |

## Errors

| Category | Request | Code | Count |
|---|---|---|---:|
| | | | |

## Observations

- <symptoms with numbers; each marked Confirmed / Suspected / Observed symptom / Insufficient evidence>

## Next step

<Proceed to <scenario> after approval / fix <x> and repeat / investigate <y> with <evidence needed>.>

## Artifacts

- Results: `performance-testing/results/<run-id>/` (results.jtl, jmeter.log, console.log, run-manifest.txt, analysis.md)
- Dashboard: `performance-testing/reports/<run-id>/index.html`
