# Performance testing types

Pick scenarios from the question the user needs answered. Every number below is a *shape*; the
magnitudes come from the approved workload, never from this file.

## Choosing

| The user wants to know | Test type |
|---|---|
| "How fast is it when nothing else is going on?" / a reference for later runs | Baseline |
| "Will it cope with normal and peak traffic?" / release gate | Load |
| "Where does it break, and how does it fail?" | Stress |
| "What happens when traffic jumps suddenly (campaign, cron, retry storm)?" | Spike |
| "Does it stay healthy for hours (leaks, pool exhaustion, disk growth)?" | Soak (endurance) |
| "How much can this environment sustain within our SLA?" | Capacity |
| "Did this change make it slower?" | Regression: repeat an earlier baseline or load run unchanged |

Typical sequence: smoke, baseline, load at expected, load at peak, then stress or spike or soak as
the objective requires. Later tests reuse the baseline as their reference, so do not skip it.

## Scenario definitions

### Baseline

- Purpose: reference response times with negligible contention; validates the script at low risk.
- Shape: 1-5 VUs (or about 5-10% of expected load), short ramp, 5-10 minutes steady.
- Expect: flat latency, zero errors. Errors here are functional or script problems; fix them first.
- Output: per-request median/p95 that later runs are compared against.

### Load

- Purpose: verify the acceptance criteria at expected load and at peak load.
- Shape: ramp over roughly 10-20% of the steady time, steady state long enough for stable
  percentiles and at least several GC and cache cycles: 15-30 minutes minimum, 60 for a release gate.
- Expect: latency and error rate inside the criteria; throughput equal to the target; resources
  with headroom (commonly CPU under 70-75%).
- Verdict: PASS / FAIL against approved criteria, steady state only (`--exclude-rampup`).

### Stress

- Purpose: find the knee (where latency rises faster than load) and the failure mode, and check the
  system recovers.
- Shape: steps. Start at expected load and add 10-25% per step, holding each step 3-5 minutes so it
  stabilises. Implement as one profile per step run in sequence (cleanest for analysis and for
  approval), or as several thread groups with staggered start delays.
- Stop conditions are mandatory and agreed in advance: error rate above a limit, p95 above a limit,
  resource limit on the server, or the cap of authorized load reached. Configure them in
  `safety-caps.properties`; the watchdog enforces the client-side ones.
- Expect: a point where throughput stops rising while latency and errors climb. Report the last
  step that met the criteria and the first that did not, plus what failed first (if server metrics
  were available) and whether the system recovered after load dropped.
- Never run a stress test on a shared or production environment without explicit agreement that
  degradation is acceptable.

### Spike

- Purpose: behaviour under a sudden jump, and recovery/elasticity afterwards.
- Shape: steady low load, jump to the spike level within seconds (ramp-up of 5-15 s), hold 1-5
  minutes, drop back, and keep observing for several minutes. Implement with two thread groups: a
  background group for the whole test and a spike group with a start delay, short ramp-up and
  limited duration.
- Expect: possibly errors or queueing during the jump; what matters is how fast latency and errors
  return to the pre-spike level, whether autoscaling triggered and how long it took.
- Report: time to recover, error count during the spike, whether post-spike latency equals pre-spike.

### Soak (endurance)

- Purpose: defects that need time: memory and connection leaks, unbounded caches, log or disk
  growth, token expiry, scheduled jobs colliding with traffic.
- Shape: expected (not peak) load, 2-8 hours or longer; overnight when the environment allows.
- Requirements: token refresh handled in the script (tokens will expire), enough unique data to
  avoid exhausting it, cleanup agreed for the volume of data written, disk space for the JTL
  (roughly 150-250 bytes per sample in CSV).
- Expect: flat latency and error rate, flat memory after warm-up. `analyze-results.py` compares the
  first and last third of the run; a rise at constant load is the signal. Server-side memory and
  connection graphs are needed to confirm a leak.

### Capacity

- Purpose: the highest load that still meets the acceptance criteria in this environment.
- Shape: like stress but the criteria define the stop: step up until a criterion fails, then
  optionally bisect between the last good and first bad step.
- Report: maximum sustainable load, the criterion that fails first, the resource that saturates
  first (if observed), and headroom relative to expected peak. State clearly that the figure belongs
  to the tested environment and data set and does not transfer linearly to production.

## The test matrix

Present the strategy in this form, one row per run, with the reasoning underneath each row:

| Scenario | Virtual Users / RPS | Ramp-up | Duration | Expected Results |
|---|---|---|---|---|
| Baseline | 2 VUs / cap 2 req/s | 10 s | 5 min | reference latency, 0 errors |
| Load - expected | 40 VUs / cap 15 req/s | 2 min | 20 min | p95 <= 500 ms, errors <= 1% |
| Load - peak | 80 VUs / cap 30 req/s | 3 min | 20 min | criteria still met |
| Stress - steps | 80 to 160 VUs in 5 steps | 1 min per step | 5 min per step | identify knee; stop at 5% errors |

(The numbers in this example are illustrative. Use the user's.) For each row state: why this level
(source of the number), what result would confirm or refute the expectation, what the stop
conditions are, how much data it writes, and which profile file implements it.

## Entry criteria for any run above smoke

- Authorization and caps recorded; scenario approved.
- Smoke passed after the last change to plan, data or environment.
- Environment state known: build/version, data volume, other activity on it.
- Monitoring agreed (who watches what), or its absence recorded as a limitation.
- Load generator adequate and not sharing a machine with the system under test, unless that is
  accepted and stated (a co-located generator steals CPU from the target).

## Validity checks after any run

- Achieved throughput near the target; otherwise the scenario did not run as designed.
- Load generator healthy: CPU below about 70%, no JMeter `OutOfMemoryError`, no "address already in
  use" errors.
- Error rate in ramp-up and steady state looked at separately.
- Enough samples per request for the percentiles quoted (hundreds for p95, thousands for p99).
- Nothing else changed in the environment during the run.
