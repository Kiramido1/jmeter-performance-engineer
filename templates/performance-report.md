# Performance Test Report - <application>

| | |
|---|---|
| Report date | |
| Test period | <start - end, UTC> |
| Author | |
| Build / version tested | |
| Overall status | PASS / FAIL / INCONCLUSIVE / OBSERVATIONAL |

## 1. Executive Summary

<Three to six sentences for a non-specialist: what was tested, at what load, the verdict, the most
important finding, the most important next step.>

| Scenario | Samples | Throughput | Average | p95 | p99 | Error % | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| <name (run-id)> | | req/s | ms | ms | ms | | |

Key findings:

1. <finding with numbers and load level>
2. <...>

Top recommendation: <one sentence>.

## 2. Testing Objective

<Decision supported and questions answered.>

## 3. Scope and Exclusions

**Tested:** <journeys and endpoints>

**Excluded:**

| Item | Reason |
|---|---|
| | |

## 4. Environment Information

| Item | Value |
|---|---|
| Target URL / environment | |
| Shared or dedicated | |
| Build / version | |
| Infrastructure (if known) | |
| Data volume at test time | |
| Load generator | <host, CPU/RAM, OS, network position> |
| Tooling | Apache JMeter <version>, Java <version> |
| Authorization | <who, window, caps> |

## 5. Application and API Overview

<Short description. Authentication mechanism (no secrets).>

| Method | Endpoint | Purpose | Side effects |
|---|---|---|---|
| | | | |

## 6. Workload Model

| Parameter | Value | Confirmed / derived / assumed |
|---|---|---|
| Load model | | |
| Virtual users | | |
| Target rate | | |
| Think time | | |
| Mix | | |

<Derivations and assumptions.>

## 7. Test Scenarios

| Scenario | Virtual Users / RPS | Ramp-up | Duration | Expected Results | Executed? |
|---|---|---|---|---|---|
| | | | | | Yes (run-id) / Stopped / Not executed |

## 8. Acceptance Criteria

| Metric | Threshold | Scope | Approved by |
|---|---|---|---|
| | | | |

<If none: "No acceptance criteria were approved. Results are observational and carry no pass/fail judgment.">

## 9. Execution Details

| Run id | Scenario | Start (UTC) | Duration | Profile | Approval | Outcome |
|---|---|---|---|---|---|---|
| | | | | `config/....properties` | <who, when> | Completed / Stopped: <reason> |

Deviations from the plan: <none / list>.
Pre-checks: static validation <result>; smoke <run-id, result>.

## 10. Performance Results

Steady-state figures (ramp-up of <n> s excluded). Percentiles are nearest-rank values computed from
raw samples; overall figures count request samples, transactions are listed separately.

| Scenario | Samples | Throughput | Average | p95 | p99 | Error % | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| | | | | | | | |

| Scenario | Target rate | Achieved rate | Achieved % | Peak threads |
|---|---:|---:|---:|---:|
| | | | | |

Criteria evaluation:

| Scenario | Criterion | Limit | Actual | Status |
|---|---|---:|---:|---|
| | | | | |

Behaviour over time: <flat / rising with load / degrading at constant load; reference the time
series in `results/<run-id>/analysis.md`>.

## 11. Endpoint-Level Analysis

### <Scenario (run-id)>

| Request | Samples | Error % | Avg | Median | p90 | p95 | p99 | Max | Req/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| | | | | | | | | | |

| Transaction | Samples | Error % | Avg | p95 | p99 |
|---|---:|---:|---:|---:|---:|
| | | | | | |

<Commentary: slowest requests, most business-critical ones, anything that differs between scenarios.>

## 12. Error Analysis

| Scenario | Category | Request | Code | Count | Share | When |
|---|---|---|---|---:|---:|---|
| | | | | | | |

<Root failures versus cascades. Script/data-caused versus system-caused. Errors in ramp-up versus
steady state.>

## 13. Bottleneck Investigation

Load generator check: <CPU, memory, jmeter.log errors; conclusion: generator was / was not a limit>.

Server-side evidence available: <list, or "none - attribution limited to client-observed symptoms">.

| # | Observation | Evidence | Level |
|---|---|---|---|
| 1 | | | Confirmed / Suspected / Observed symptom / Insufficient evidence |

## 14. Identified Issues

| ID | Severity | Issue | Evidence (run, numbers) | Impact |
|---|---|---|---|---|
| PERF-01 | Critical / High / Medium / Low | | | |

## 15. Recommendations

| Priority | Action | Addresses | Owner | Expected effect | Verification |
|---|---|---|---|---|---|
| P1 | | PERF-01 | dev / ops / QA | | <run to repeat, result that closes it> |

## 16. Risks and Limitations

- <environment versus production>
- <protocol-level test; no browser rendering>
- <modelled workload; assumed values: ...>
- <server-side metrics availability>
- <single run per scenario; variance not measured>
- <excluded endpoints / stubbed dependencies>

## 17. Re-testing Recommendations

| After | Repeat | Expected result |
|---|---|---|
| <fix / change> | <scenario, same profile> | <criterion met / issue closed> |

## 18. Reproduction Commands

Secrets are read from environment variables: <NAMES> (export before running).

```bash
# Static validation
<skill>/scripts/validate-jmeter.sh --plan performance-testing/test-plans/<plan>.jmx \
  --profile performance-testing/config/<scenario>.properties \
  --caps performance-testing/config/safety-caps.properties

# Execution (requires fresh approval of the workload)
<skill>/scripts/run-jmeter.sh --plan performance-testing/test-plans/<plan>.jmx \
  --profile performance-testing/config/<scenario>.properties \
  --caps performance-testing/config/safety-caps.properties \
  --workspace performance-testing --approved "<who, when>"

# Analysis
python3 <skill>/scripts/analyze-results.py performance-testing/results/<run-id>/results.jtl \
  --criteria performance-testing/config/criteria.properties --exclude-rampup <s> --target-rps <n>
```

## 19. Generated Artifacts

| Artifact | Path |
|---|---|
| Test plan (JMX) | `performance-testing/test-plans/` |
| Workload profiles, caps, criteria | `performance-testing/config/` |
| Raw results, logs, manifests, analyses | `performance-testing/results/<run-id>/` |
| HTML dashboards | `performance-testing/reports/<run-id>/index.html` |
| Requirements, test plan, this report | `performance-testing/documentation/` |
