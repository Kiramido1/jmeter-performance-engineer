# Diagnostics cookbook: evidence to collect on the server side

Concrete commands to offer the user when a result needs explaining. They are for systems the user
controls and is allowed to inspect. Do not log in to servers, change settings or install tools
yourself unless the user explicitly asks. Commands marked **(changes config)** alter the system and
need the user's decision. Everything else is read-only.

Method first: for every resource check **U**tilization, **S**aturation and **E**rrors (the USE
method); for every service check **R**ate, **E**rrors and **D**uration (RED). See
[sources.md](sources.md).

## Contents

1. Capture plan for a run
2. Linux host
3. Containers and Kubernetes
4. JVM
5. Node.js, Python, .NET, Go
6. PostgreSQL
7. MySQL / MariaDB
8. Redis
9. Web servers and proxies
10. Load generator
11. Reading the evidence

## 1. Capture plan for a run

Agree before the run who records what, and start collectors a minute before the load:

| When | Collect |
|---|---|
| Before | build/version, instance count and size, DB size, pool and timeout settings, baseline metrics at idle |
| During | host and container metrics every 5-10 s, application and DB dashboards, logs |
| At the knee or on an incident | thread dump, active DB sessions, lock waits, a profile if available |
| After | error log excerpt for the window, restart/OOM events, metrics export, time to recover |

Record timestamps in UTC so they line up with `run-manifest.txt` and the analysis time series.

## 2. Linux host

```bash
vmstat 5                 # r = run queue (saturation when > cores), us/sy/wa/st CPU split, si/so swapping
mpstat -P ALL 5          # per-core usage: one core pinned means a single-threaded hot spot
iostat -xz 5             # per-device: %util, await (ms), aqu-sz (queue)
pidstat -u -r -d 5 -p <pid>   # CPU, memory and disk for one process
sar -n DEV 5             # network throughput per interface
free -m                  # memory and swap
ss -s                    # socket summary: connections by state
ss -ltn                  # listen sockets: Recv-Q close to Send-Q (backlog) means accept queue is full
nstat -az TcpExtListenOverflows TcpExtListenDrops TcpRetransSegs   # dropped connections, retransmits
dmesg -T | grep -i -E 'out of memory|killed process'               # OOM killer
ulimit -n ; cat /proc/<pid>/limits | grep 'open files'             # descriptor limits
ls /proc/<pid>/fd | wc -l                                          # descriptors in use
```

| Reading | Suggests |
|---|---|
| `us` high, run queue above core count | CPU saturation by the application |
| `sy` high | kernel work: syscalls, network stack, context switching |
| `wa` high, device `%util` near 100, `await` rising | storage bottleneck |
| `st` high | noisy neighbour or burst-credit exhaustion on a virtual machine |
| swap activity (`si`/`so`) | memory pressure; latency becomes erratic |
| CPU low while latency is high | waiting: locks, pools, downstream calls |
| listen overflows increasing | accept backlog too small or the process is too slow to accept |

## 3. Containers and Kubernetes

```bash
docker stats --no-stream
cat /sys/fs/cgroup/cpu.stat            # inside the container (cgroup v2): nr_throttled, throttled_usec
kubectl top pods -n <ns> ; kubectl top nodes
kubectl get pods -n <ns> -o wide       # restarts column
kubectl describe pod <pod> -n <ns>     # Last State: OOMKilled, probe failures, events
kubectl get hpa -n <ns> -w             # autoscaler decisions during the run
kubectl get events -n <ns> --sort-by=.lastTimestamp | tail -30
```

CPU throttling is the classic hidden limit: usage looks moderate on average while the container is
paused every period because of its CPU limit. Rising `nr_throttled` during the run confirms it.
Restarts during a run invalidate the measurements around them; report the times.

## 4. JVM

```bash
jcmd <pid> VM.flags                      # heap and GC settings actually in effect
jstat -gcutil <pid> 5000                 # heap occupancy and GC counts/time every 5 s
jcmd <pid> GC.heap_info
jcmd <pid> Thread.print > threads-$(date +%H%M%S).txt     # take 3 dumps 10 s apart at load
jcmd <pid> JFR.start duration=120s filename=run.jfr       # low-overhead profile (changes nothing persistent)
```

- Thread dumps: many threads `BLOCKED` on the same monitor means lock contention; many `WAITING` in
  a pool's `getConnection`/`borrow` means pool exhaustion; all workers `RUNNABLE` in the same frames
  means a CPU hot spot.
- GC: old-generation occupancy that keeps rising after each full collection indicates a leak;
  frequent long pauses align with latency spikes. GC logging (`-Xlog:gc*:file=gc.log`) **(changes
  config: startup flag)**.
- Pools to check: HTTP worker threads (Tomcat `maxThreads`), JDBC pool (HikariCP
  `maximumPoolSize`, look for "Connection is not available, request timed out"), outbound HTTP
  client pools, executor queues.

## 5. Node.js, Python, .NET, Go

| Runtime | What to look at | Tools |
|---|---|---|
| Node.js | event-loop delay (one busy callback blocks everything), heap, number of processes versus cores | `perf_hooks.monitorEventLoopDelay`, `--cpu-prof`, `clinic` |
| Python | worker count (Gunicorn/uWSGI) versus concurrency, GIL-bound CPU, sync calls in async code | `py-spy top --pid <pid>`, `py-spy dump --pid <pid>` |
| .NET | thread-pool queue length and starvation, GC time, exceptions per second | `dotnet-counters monitor -p <pid>`, `dotnet-trace` |
| Go | goroutine count growth, GC pause, blocked goroutines | `net/http/pprof` endpoints, `go tool pprof` |

For single-threaded or worker-based runtimes, capacity is `workers / service time`; a pinned single
core in `mpstat` with idle others is the tell-tale sign.

## 6. PostgreSQL

```sql
-- sessions by state and what they wait for
SELECT state, wait_event_type, wait_event, count(*)
FROM pg_stat_activity WHERE backend_type = 'client backend'
GROUP BY 1, 2, 3 ORDER BY 4 DESC;

-- connections in use against the limit
SELECT count(*) AS in_use, current_setting('max_connections')::int AS max_connections
FROM pg_stat_activity;

-- longest-running active statements
SELECT pid, now() - query_start AS runtime, wait_event_type, wait_event, left(query, 80) AS query
FROM pg_stat_activity WHERE state <> 'idle' ORDER BY runtime DESC LIMIT 10;

-- who blocks whom
SELECT pid, pg_blocking_pids(pid) AS blocked_by, left(query, 60) AS query
FROM pg_stat_activity WHERE cardinality(pg_blocking_pids(pid)) > 0;

-- top statements by total time (needs the pg_stat_statements extension; PostgreSQL 13+ column names)
SELECT calls, round(mean_exec_time::numeric, 1) AS mean_ms,
       round(total_exec_time::numeric) AS total_ms, rows, left(query, 80) AS query
FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 10;
```

`SELECT pg_stat_statements_reset();` before a run isolates that run's statements **(changes
state: clears statistics)**. `idle in transaction` sessions holding connections point to the
application not committing promptly. Many sessions waiting on `Lock` point to contention; on
`IO` to storage; on `Client` to the application being slow to read results.

## 7. MySQL / MariaDB

```sql
SHOW FULL PROCESSLIST;
SHOW GLOBAL STATUS LIKE 'Threads_connected';
SHOW GLOBAL STATUS LIKE 'Max_used_connections';
SHOW VARIABLES LIKE 'max_connections';
SHOW ENGINE INNODB STATUS\G                 -- lock waits, deadlocks, buffer pool
SELECT digest_text, count_star, round(sum_timer_wait/1e9) AS total_ms, round(avg_timer_wait/1e9, 1) AS avg_ms
FROM performance_schema.events_statements_summary_by_digest
ORDER BY sum_timer_wait DESC LIMIT 10;
```

Slow query log: `SET GLOBAL slow_query_log = ON; SET GLOBAL long_query_time = 0.2;` **(changes
config)**.

## 8. Redis

```bash
redis-cli info stats | grep -E 'instantaneous_ops_per_sec|keyspace_hits|keyspace_misses|evicted_keys'
redis-cli info memory | grep -E 'used_memory_human|maxmemory_human'
redis-cli slowlog get 10
redis-cli --latency            # round-trip latency from this host
```

Hit rate = hits / (hits + misses). A falling hit rate or rising evictions during the run explains
latency growth on cached reads. Redis is single-threaded for commands: one slow command delays all.

## 9. Web servers and proxies

- **nginx**: `stub_status` (active, reading, writing, waiting connections). Error log messages:
  `upstream timed out`, `no live upstreams`, `worker_connections are not enough`,
  `upstream prematurely closed connection`. Log `$request_time` and `$upstream_response_time`: a gap
  between them is time spent in the proxy or sending to a slow client.
- **Load balancers**: split 5xx into those generated by the balancer (502/503/504) and those
  returned by the backend; check target health history, idle timeout against the backend's
  keep-alive timeout (the backend's should be longer), and surge-queue or spillover counters.
- **API gateways and WAFs**: throttling and bot-rule hit counts. A wall of 429 or 403 is the
  gateway, not the application.

## 10. Load generator

```bash
vmstat 5 > performance-testing/results/<run-id>/loadgen-vmstat.log &    # stop after the run
grep -E ' ERROR | WARN ' performance-testing/results/<run-id>/jmeter.log | sort | uniq -c | sort -rn | head
cat /proc/sys/net/ipv4/ip_local_port_range ; ss -s
```

JMeter's own state on demand: send `ThreadDump` or `HeapDump` to the shutdown port
(`bin/threaddump.sh`, `bin/heapdump.sh`). Generator CPU above about 70-80%, long JMeter GC pauses,
or port exhaustion mean the client was the limit and the run must be repeated with a lighter script
or more generators.

## 11. Reading the evidence

- Correlate by time: the resource that saturates **when** latency bends is the candidate. One that
  was already high before, or rose afterwards, is a consequence or a coincidence.
- One confirming observation makes a suspicion. Confirmation needs the saturated resource, matching
  timing, and preferably a controlled change (raise the pool, add the index, re-run) that moves the
  result. Label findings accordingly; see `bottleneck-investigation.md`.
- Save raw outputs into the run directory next to the JTL. Evidence that is not kept cannot be cited.
