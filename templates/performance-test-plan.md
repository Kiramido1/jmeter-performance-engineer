# Performance Test Plan - <application>

| | |
|---|---|
| Version / date | |
| Author | |
| Requirements document | `documentation/test-requirements.md` |
| Approval | <name, date> / pending |

## 1. Objective and questions

<The decision this test supports and the questions each scenario answers.>

## 2. Scope

**In scope (journeys):**

| Journey | Steps | Share of traffic | Creates data? |
|---|---|---|---|
| J1 <name> | Login -> ... -> ... | <%> | <what, how much> |

**Out of scope:**

| Item | Reason |
|---|---|
| <endpoint / flow> | <side effect, not authorized, low value> |

## 3. Environment and authorization

| Item | Value |
|---|---|
| Target | <base URL>, <environment>, shared / dedicated |
| Build / version | |
| Authorized by | |
| Window | |
| Caps | <max VUs>, <max req/s>, <max duration> (see `config/safety-caps.properties`) |
| Load generator | <host, CPU/RAM, network position, JMeter and Java versions> |

## 4. Endpoint inventory (in scope)

| Method | Endpoint | Purpose | Auth | Params / body | Expected response | Depends on | Side effects | Priority |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |

## 5. Workload model

- Load model: <closed users with think time and rate cap / arrival rate>, because <reason>.
- Think time: <value and source>.
- Mix: <percentages and source>.
- Arithmetic check: `<THREADS>` threads x 1 / (<resp> + <think>) s = <rps> req/s per request step;
  target <TARGET_RPS> req/s needs >= <n> threads.

| Parameter | Value | Confirmed / derived / assumed |
|---|---|---|
| | | |

## 6. Test scenarios

| Scenario | Virtual Users / RPS | Ramp-up | Duration | Expected Results |
|---|---|---|---|---|
| Smoke | 1 VU / cap 2 req/s | 1 s | 20 s | script correct, 0 errors |
| Baseline | | | | |
| Load - expected | | | | |
| Load - peak | | | | |
| <Stress / Spike / Soak / Capacity> | | | | |

Reasoning per scenario:

- **Baseline** - <why this level; what it will be used for>
- **Load - expected** - <source of the number; what confirms or refutes the expectation>
- ...

Profile files: `config/<scenario>.properties` for each row.

## 7. Acceptance criteria

| Metric | Threshold | Scope | Approved by |
|---|---|---|---|
| | | | |

<Or: "No criteria approved; results are observational.">

## 8. Test data and authentication

| Item | Detail |
|---|---|
| Accounts | <n> unique test accounts in `data/users.csv` (git-ignored) |
| Secrets | environment variables: <NAMES> |
| Correlated values | <token, ids, ...> |
| Data written per scenario | <estimates> |
| Cleanup | <how, by whom> |

## 9. Monitoring and stop conditions

| What | Who / tool | Stop when |
|---|---|---|
| Client error rate, p95 | watchdog (`safety-caps.properties`) | > <x>% / > <y> ms over <w> s |
| <Server CPU, memory, DB, ...> | <user / dashboard> | <limit> |
| Load generator CPU | `vmstat` on the generator | > 80% (results invalid) |

## 10. Execution order and approvals

| # | Scenario | Entry condition | Approval needed |
|---|---|---|---|
| 1 | Static validation | - | none |
| 2 | Smoke | authorization recorded | none |
| 3 | Baseline | smoke clean | explicit, per scenario |
| 4 | ... | previous run reviewed | explicit, per scenario |

## 11. Risks

| Risk | Mitigation |
|---|---|
| <e.g. shared environment impact> | <off-hours window, caps, stop conditions> |

## 12. Deliverables

- `test-plans/<name>.jmx`, `config/*.properties`
- `results/<run-id>/` per run (JTL, logs, manifest, analysis)
- `reports/<run-id>/` HTML dashboards
- `documentation/performance-report.md`
