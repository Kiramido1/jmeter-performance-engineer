# Monitoring, safety during execution, and bottleneck investigation

## Before the run: agree on observability

Ask what the user can see on the server side and who will watch it during the run. Record the answer
in the test plan. If the answer is "nothing", the test can still run, and the report must state:
"Server-side metrics were not available; bottleneck attribution is limited to client-observed
symptoms."

| Layer | Metrics worth having | Typical sources |
|---|---|---|
| Host / container | CPU (user, system, iowait, steal), memory, swap, disk I/O, network throughput, container CPU throttling and memory limit | `vmstat`, `iostat`, `sar`, `top`, `docker stats`, `kubectl top`, cloud monitoring |
| Application runtime | request rate, latency, error rate, thread/worker pool usage, queue length, GC pauses and heap, event-loop lag | APM, Prometheus/Grafana, JMX, actuator endpoints |
| Database | active connections vs. pool and server limits, slow queries, lock waits, CPU, I/O, replication lag | slow query log, `pg_stat_activity`, `pg_stat_statements`, `SHOW PROCESSLIST`, performance schema |
| Dependencies | cache hit rate, queue depth and consumer lag, outbound call latency, circuit-breaker state | broker and cache dashboards, tracing |
| Edge | load balancer / gateway 5xx split by origin, connection counts, rate-limiter and WAF hits | LB and gateway logs |
| Logs | exceptions, timeouts, pool-exhaustion messages, OOM kills, restarts | application and system logs |
| Load generator | CPU, memory, network, JMeter heap, `jmeter.log` errors | local `vmstat`/`top`, `jmeter.log` |

Concrete commands per stack are in `diagnostics-cookbook.md`. Read-only commands may be offered to
the user to run on systems they control. Do not log in to
servers, install agents, or change configuration unless the user explicitly asks for that.

Collecting generator-side metrics alongside a run is cheap and always allowed:

```bash
vmstat 5 > performance-testing/results/<run-id>/loadgen-vmstat.log &   # stop it after the run
```

Align everything on timestamps: `run-manifest.txt` records start and end in UTC; the time series in
the analysis uses seconds from the first sample.

## During the run: safety

- Stop conditions are agreed beforehand and written in `safety-caps.properties`. The watchdog
  enforces error-rate and p95 limits from the JTL (with a few seconds of lag, since JMeter buffers
  writes). Server-side limits (CPU, memory, replica lag, queue depth) must be watched by a person
  or the user's alerting, and the user tells you to stop.
- Stop immediately when: the user asks; a stop condition fires; errors indicate the wrong target or
  unintended side effects; another team reports impact; the load generator is saturated.
- Stopping: Ctrl-C / SIGTERM on `run-jmeter.sh` (graceful shutdown), or JMeter's `bin/shutdown.sh`
  and `bin/stoptest.sh`.
- After any abort: record why, at what load and time, and what state the system was left in. Check
  with the user that the system recovered before running anything else.
- Shared environments: announce the window to other users first (the user does this), keep to it,
  and prefer off-hours.

## Client-side or server-side? Check the generator first

High response times measured by a struggling load generator are not server behaviour.

| Sign | Points to |
|---|---|
| Generator CPU above ~80%, or one core pinned | generator saturation |
| `OutOfMemoryError` or long GC pauses in `jmeter.log` | generator saturation |
| "Address already in use", "Cannot assign requested address", "Too many open files" | generator out of ports / descriptors |
| Server-side latency (APM, access log) much lower than JMeter's `elapsed` | time lost in the client or the network between them |
| Throughput flat as threads rise while the server is idle | generator or network limit, or a limiter in front |
| Results improve when the same load is split over two generators | generator limit |
| Server CPU/pools saturated, server-side latency matches JMeter's | server-side bottleneck |

Network between generator and target (bandwidth, VPN, NAT table, proxy) is a third place to lose
time: compare `Connect` time and bytes/s with link capacity.

## Evidence levels

Every finding in a report carries one of these labels:

| Label | Requirement | Example wording |
|---|---|---|
| **Confirmed bottleneck** | the limiting resource was observed saturated at the time latency rose, the timing correlates, and ideally relieving it changed the result | "The DB connection pool (max 20) was fully in use from 14:12; requests waited on average 1.8 s for a connection (APM). Raising it to 50 in run-006 removed the wait." |
| **Suspected bottleneck** | partial server-side evidence consistent with one cause, alternatives not excluded | "App CPU reached 95% as p95 rose; GC and thread-pool data were not available, so CPU saturation is suspected, not confirmed." |
| **Observed symptom** | client-side observation only | "p95 for POST /orders rose from 310 ms to 2.4 s between 60 and 80 users while throughput stayed at 41 req/s." |
| **Insufficient evidence** | the data cannot support a statement | "No server metrics were collected; the cause of the 504s cannot be determined from this run." |

Do not upgrade a label by reasoning alone. "Latency rose, therefore the database" is not a finding.

## From symptom to hypotheses

Use this to decide what to look at next and what to ask the user for. Each row lists candidates to
check, never a conclusion.

| Client-side symptom | Candidate causes | Evidence that would confirm |
|---|---|---|
| Latency rises steadily with load, throughput keeps rising | normal queueing as utilisation grows | resource utilisation climbing proportionally |
| Throughput plateaus while latency climbs (the knee) | a saturated resource: CPU, worker threads, connection pool, DB, downstream call, lock | which pool/CPU hits its limit first at that load |
| Latency high but server CPU low | waiting, not working: pool exhaustion, lock contention, slow downstream, synchronous I/O, too few workers | pool wait time, thread dumps showing blocked threads, slow outbound calls in traces |
| One endpoint slow, others fine | that endpoint's query or dependency, missing index, N+1 queries, large payload | slow query log, trace for that endpoint, payload size |
| All endpoints slow together | shared resource: CPU, GC, DB, network, shared pool | host and runtime metrics |
| Latency grows over time at constant load | memory leak with growing GC, connection leak, unbounded cache, table/index growth from test writes, log or disk filling | heap after GC trending up, open connections trending up, table sizes |
| Periodic latency spikes | GC pauses, scheduled jobs, cache expiry stampede, autoscaling events, checkpoints | timestamps of those events on the server |
| Sudden 5xx above a load level | pool exhaustion, timeouts to dependencies, OOM kill and restart, load shedding | logs at that timestamp, restart counts |
| 502/503/504 from the gateway | backend unhealthy or slower than the gateway timeout, too few healthy instances | LB target health and timeout config, backend logs |
| Connection timeouts / refused | accept backlog full, max connections, instance down, firewall or security-group limits | listen queue overflow counters, connection counts |
| Connection resets | keep-alive timeout mismatch between client/LB/server, crashes, max requests per connection | LB idle timeout vs server keep-alive, crash logs |
| Read timeouts equal to `RESPONSE_TIMEOUT` | requests stuck: deadlock, exhausted workers, dependency hung | thread dump, worker pool metrics |
| 429 | rate limiter or quota | limiter logs; decide whether it is in scope |
| 401/403 appearing mid-run | token expiry, session eviction, shared account re-login, WAF | token TTL vs elapsed time, auth service logs |
| High `Connect` time share | no connection reuse, TLS handshake cost, exhausted LB connections | keep-alive headers, handshake counts |
| First minutes slow, then fine | cold start: JIT, cache warm-up, connection pool fill, autoscaling | compare with a warmed-up run; exclude or report warm-up separately |
| Errors only on writes | unique-constraint collisions from test data, lock contention, validation | error bodies, DB lock waits |
| Good numbers, suspiciously small responses | error pages or empty results counted as success | body assertions, bytes per request |

## Investigation procedure

1. Establish validity: script errors, achieved versus target load, generator health.
2. Locate in time and in the request set: when did the change start, at what load, which requests.
3. Collect server-side evidence for that time window from whatever the user has.
4. Form the smallest set of hypotheses from the table above and name the evidence each needs.
5. Test one hypothesis at a time: a targeted run (single endpoint, a step above and below the
   knee), or a single configuration change made by the user, re-run with everything else equal.
6. Label the finding with its evidence level and state what was not checked.

## Recommendations that follow from findings

Tie every recommendation to a finding and its evidence level. For a confirmed bottleneck recommend
the fix and the re-test that would verify it. For a suspected one, recommend the measurement that
would confirm it first (enable the slow query log, export pool metrics, capture a thread dump at
load). For symptoms without server data, the first recommendation is to add the missing
observability and repeat the run. Never recommend "add more servers" or "tune the database" without
evidence that this is where the time goes.
