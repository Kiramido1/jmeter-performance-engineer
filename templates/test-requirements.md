# Performance Test Requirements - <application>

| | |
|---|---|
| Prepared | <date> |
| Requested by | <name / role> |
| Status | Draft / Confirmed by <name> on <date> |

Legend: **[C]** confirmed by the user, **[D]** discovered from project files (source named),
**[A]** assumption awaiting approval. Every line below carries one of these tags.

## 1. Application

| Item | Value | Tag |
|---|---|---|
| Name | | |
| Type (REST / GraphQL / web / microservices) | | |
| Environment (local / dev / staging / production) | | |
| Base URL | | |
| API specification (OpenAPI, Postman, docs) | | |
| Build / version under test | | |
| Critical business workflows | | |
| Critical endpoints | | |

## 2. Authorization and safety

| Item | Value | Tag |
|---|---|---|
| Ownership / permission to test | <who authorized, how> | |
| Environment shared or dedicated | | |
| Approved testing window | | |
| Maximum concurrent users allowed | | |
| Maximum request rate allowed (req/s) | | |
| Maximum test duration | | |
| Endpoints that must not be tested | | |
| Side effects (payments, e-mail, SMS, third parties, irreversible writes) | | |
| Rate limiters / WAF / bot protection in the path | | |
| Stop conditions | error rate > <x>% or p95 > <y> ms for <w> s; <server-side limits> | |
| Production authorization (if applicable) | <exact workload, window, approver> | |

## 3. Objective

- Decision this test supports: <release gate / capacity plan / regression check / baseline>
- Questions to answer:
  1. <...>

## 4. Workload

| Item | Value | Source / tag |
|---|---|---|
| Expected concurrent users | | |
| Peak concurrent users | | |
| Target request rate (req/s) | | |
| Ramp-up | | |
| Steady-state duration | | |
| Ramp-down | | |
| Think time | | |
| Request / journey mix | | |
| Traffic pattern (steady, daily peak, bursts) | | |
| Load model (closed users / arrival rate) | | |

Derivations (show inputs and arithmetic for any derived number):

```text
<e.g. 6,000 peak-hour sessions x 12 requests / 3600 s = 20 req/s>
```

## 5. Authentication and test data

| Item | Value | Tag |
|---|---|---|
| Mechanism (bearer/JWT, API key, OAuth2, cookie) | | |
| Token lifetime / refresh | | |
| Secret environment variable names (no values) | | |
| Unique test accounts available | | |
| Dynamic values to correlate | | |
| CSV data files and required rows | | |
| Data created per run (estimate) | | |
| Cleanup approach | | |

## 6. Acceptance criteria

| Metric | Threshold | Scope (overall / request / transaction) | Tag |
|---|---|---|---|
| Average response time | | | |
| p95 response time | | | |
| p99 response time | | | |
| Error rate | | | |
| Minimum throughput | | | |
| Infrastructure limits (CPU, memory, ...) | | | |

If no criteria are approved, results will be reported as OBSERVATIONAL / BASELINE.

## 7. Observability

| Layer | Available? | Tool / who watches |
|---|---|---|
| Host / container metrics | | |
| Application metrics / APM | | |
| Database metrics | | |
| Logs | | |

## 8. Open questions and assumptions awaiting approval

| # | Item | Proposed value | Reasoning | Approved? |
|---|---|---|---|---|
| A1 | | | | |
