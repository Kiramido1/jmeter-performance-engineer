# Result analysis

Analysis starts from the raw samples in the JTL, never from a summary line and never from numbers
remembered from the console.

## The JTL

CSV, one row per sample. Columns used by `scripts/analyze-results.py`:

| Column | Meaning |
|---|---|
| `timeStamp` | epoch milliseconds at which the sample started (JMeter default) |
| `elapsed` | total response time, ms: request sent until last byte received |
| `label` | sampler or Transaction Controller name |
| `responseCode` | HTTP status, or a `Non HTTP response code: <exception>` text |
| `responseMessage` | reason phrase, exception message, or `Number of samples in transaction : n, ...` for transaction rows |
| `success` | `true`/`false` after assertions |
| `failureMessage` | first failed assertion's message |
| `bytes` / `sentBytes` | response / request size |
| `grpThreads` / `allThreads` | active threads in the group / in the test at that moment |
| `Latency` | time to first byte, ms |
| `Connect` | connection establishment (TCP + TLS), ms; 0 on a reused connection |
| `IdleTime` | time spent in timers inside a transaction |

Transaction Controller rows duplicate the time of their children. The analyzer reports them in a
separate table and keeps them out of the overall request statistics. If transactions were run in
"generate parent sample" mode only parents exist and the analysis is per transaction.

## Running the analyzer

```bash
python3 scripts/analyze-results.py results.jtl \
  --criteria config/criteria.properties \   # approved thresholds only
  --exclude-rampup 120 \                    # judge steady state
  --target-rps 15 \                         # report achieved vs intended rate
  --scenario "Load - expected" --md analysis.md --json analysis.json
```

Exit code 0 PASS/OBSERVATIONAL, 1 FAIL, 3 INCONCLUSIVE, 2 bad input. It refuses to overwrite output
files. Produce the HTML dashboard separately (`-e -o` during the run, or `jmeter -g results.jtl -o dir`).

## Metrics and how to read them

| Metric | Read it as | Caveat |
|---|---|---|
| Samples | how much evidence there is | p95 needs hundreds of samples, p99 thousands |
| Error % | failed / total | always break down by type and by time |
| Average | total cost; sensitive to outliers | a few 30 s timeouts move it a lot; never use it alone |
| Median (p50) | the typical request | hides the slow tail |
| p90 / p95 / p99 | what the slowest 10 / 5 / 1% experienced or worse | the usual SLA metrics |
| Min / Max | best case / single worst case | max is one sample; do not build conclusions on it |
| Throughput | completed requests per second over the window | a result of the system and the workload together |
| Latency vs elapsed | first byte vs full response | a large gap means big payloads or slow streaming |
| Connect | connection setup cost | non-trivial averages mean connections are not reused |
| Bytes | payload size | a sudden drop often means error pages instead of data |

### Percentiles: the rules

- Compute from raw samples. **Never average percentiles** across endpoints, time buckets or load
  generators; the result is not a percentile of anything. The overall p95 comes from all samples
  together. For multi-generator runs, concatenate the JTLs and analyze the combined file.
- The analyzer uses nearest-rank. JMeter's dashboard uses an interpolating estimator, so small
  differences between the two are expected; state which source a number came from.
- An overall percentile across very different requests (5 ms health check + 2 s report) is a blend
  that describes neither. Lead with per-request and per-transaction figures.
- Failed requests distort timing in both directions: fast failures (instant 500s, connection
  refused) lower the percentiles, timeouts raise them. When the error rate is material, say so next
  to every latency figure.

### Throughput

`throughput = samples / (last timestamp - first timestamp)` over the analyzed window. With
`--exclude-rampup` it is the steady-state rate. Compare with the target:

- Achieved near target: the scenario ran as designed.
- Achieved well below target: either the server could not keep up (latency rose, so each thread
  completed fewer iterations) or the generator could not produce the load (too few threads for the
  response + think time, or generator CPU saturated). Check the generator before blaming the server.

## Steady state and time behaviour

- Judge criteria on steady state; report ramp-up separately.
- Read the time series: is latency flat, stepping up with threads (expected in ramp-up), or
  climbing at constant threads (degradation)?
- The analyzer compares the first and last third of the window. A rise in p95 at the same thread
  count and throughput is a degradation signal (leak, growing data, cache or pool exhaustion). If
  thread counts differ between the thirds, the comparison reflects load and the tool says so.
- Periodic spikes at regular intervals suggest scheduled work (GC, cron, cache refresh, autoscaling)
  and need server-side timestamps to confirm.

## Error analysis

The analyzer classifies each failed sample:

| Category | Typical `responseCode` / message | First questions |
|---|---|---|
| HTTP 4xx client error | 400, 404, 409, 422 | script or data problem? ids valid? payload valid? duplicates? |
| Authentication/authorization | 401, 403 | token expired mid-run? shared account logged out? WAF block? |
| Rate limited | 429 | limiter in front of the API; in scope or should the generator be allow-listed? |
| HTTP 5xx server error | 500, 502, 503, 504 | application exception vs. gateway timeout vs. overload shedding; read server logs |
| Assertion / application-level | 200 with `success=false` | wrong body under load, error payload with 200, failed correlation (`NOT_FOUND`) |
| Connection timeout | `ConnectTimeoutException`, "connect timed out" | accept queue full, SYN drops, firewall, server down |
| Read (response) timeout | `SocketTimeoutException: Read timed out` | server too slow for `RESPONSE_TIMEOUT`; elapsed equals the timeout |
| Connection refused | `HttpHostConnectException` | process down or restarting, port wrong, LB has no backends |
| Connection reset / dropped | `SocketException: Connection reset`, `NoHttpResponseException` | server or LB closed the connection: keep-alive mismatch, crash, max connections |
| DNS resolution error | `UnknownHostException` | resolver, wrong host, DNS rate limits |
| TLS/SSL error | `SSLHandshakeException`, `SSLException` | certificate, protocol mismatch, handshake overload |
| Load generator resource exhaustion | `BindException`, "Cannot assign requested address", "Too many open files" | the *client* failed; results beyond this point are invalid |

Then look at:

- **When**: from the first second (script/config problem), from a certain load level (capacity), at
  a point in time (incident, restart, expiry), or evenly spread (flaky dependency).
- **Where**: one request or all of them.
- **What follows**: a failed login makes every later request of that user fail. Count the root
  failure once and describe the cascade.

4xx errors in a load test are usually defects in the script or the data, and they invalidate the
measurement of the affected requests. Fix and re-run instead of reporting them as server behaviour.

## Verdicts

| Status | When |
|---|---|
| PASS | approved criteria exist and all were met in steady state, with a valid run |
| FAIL | approved criteria exist and at least one was not met |
| INCONCLUSIVE | the run cannot support a verdict: too few samples, aborted early, target load not achieved, generator saturated, script errors, criteria not evaluable |
| OBSERVATIONAL / BASELINE | no approved criteria; results describe behaviour only |

Never invent thresholds after seeing results to produce a PASS or FAIL. A run stopped by a stop
condition is evidence that the system did not sustain that load, and is reported as such together
with the point at which it was stopped.

## Comparing runs

Compare only when all of these hold, and write the check into the report:

- same plan (hash in `run-manifest.txt`), same data volume and data set
- same workload profile (threads, rate, think time, duration) and same analysis window
- same environment, size and configuration, with no other load at the time
- exactly one intended difference (the build, a setting)
- similar achieved throughput; otherwise latency differences mix load and performance

`--compare` flags mismatched request sets and thread counts as NOT COMPARABLE and warns on
throughput or duration differences. Run-to-run noise is real: differences of a few percent on a
single pair of runs are not evidence. For a regression claim, repeat each side (three runs is a
common minimum) or show a difference well beyond the spread between identical runs.

## Sanity checks from theory

Apply the quick checks in `performance-theory.md` to every result: Little's Law consistency between
users, throughput and response time; the number of samples behind each percentile; throughput trend
across load steps (flat means a ceiling, falling means retrograde scaling); and the ratio of p99 to
median (a large ratio points to a second mode such as cache misses or timeouts).

## What client-side data cannot tell you

A JTL shows *that* responses were slow or failed, at which load, for which requests. It does not
show *why*. Attribution requires server-side evidence; see `bottleneck-investigation.md`. Without
it, word findings as observed symptoms and list what evidence would settle the question.
