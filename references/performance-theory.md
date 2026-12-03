# Performance theory for sanity-checking plans and results

A professional checks numbers against a model before trusting them. These few laws catch most
impossible workloads and most misread results. Sources are listed in [sources.md](sources.md).

## Contents

1. Little's Law
2. Utilization and why latency explodes near saturation
3. Scalability: Amdahl and the Universal Scalability Law
4. Tail latency
5. Coordinated omission
6. Statistics: how much to trust a number
7. Warm-up and steady state
8. Quick checks to run on every result

## 1. Little's Law

For any stable system: `N = X x R` (average number of requests in the system = throughput x average
time in the system). It holds regardless of distributions. In a closed load test with think time `Z`:

```text
N = X x (R + Z)          N virtual users, X requests/s, R avg response (s), Z avg think time (s)
X = N / (R + Z)          the throughput this test can produce
R = N / X - Z            response time implied by users and throughput
```

Uses:

- **Before a run**: can `THREADS` produce `TARGET_RPS`? 50 users, R = 0.3 s, Z = 2 s gives at most
  50 / 2.3 = 21.7 req/s. Asking for 40 req/s from that plan is impossible.
- **After a run**: do the reported figures agree? 50 users, 20 req/s and R = 0.3 s imply
  Z = 50 / 20 - 0.3 = 2.2 s of idle time per request. If the script has 1 s of think time, the
  remaining 1.2 s is the rate cap pacing the threads, or time lost in the load generator. If the
  implied Z is negative, the numbers are inconsistent: check the thread count and the window.
- **On the server**: concurrency inside a tier = its throughput x its response time. 200 req/s at
  50 ms keeps 10 requests in flight; a pool of 8 workers will queue.

## 2. Utilization and why latency explodes near saturation

Utilization Law: `U = X x S / m` (throughput x service time per request / number of servers or
cores). For a single queue, average response time behaves roughly like:

```text
R = S / (1 - U)
```

| Utilization | Response time relative to an idle system |
|---:|---:|
| 50% | 2x |
| 70% | 3.3x |
| 80% | 5x |
| 90% | 10x |
| 95% | 20x |

The model is idealised (M/M/1), and multi-server systems hold up longer before the curve turns, but
the shape is universal: latency is flat, then bends, then goes vertical. Consequences:

- Latency is a poor early warning; utilization is a good one. Ask for resource metrics.
- "It worked at 80% CPU" leaves almost no headroom. A common planning target is steady peak at or
  below 60-70% of the limiting resource.
- The limiting resource is often not CPU: a connection pool of 20 with 100 ms queries saturates at
  200 queries/s whatever the CPU shows.

Capacity of a pool or worker set: `max throughput = size / service time`.

## 3. Scalability: Amdahl and the Universal Scalability Law

Amdahl's Law, speed-up from N parallel units when a fraction `p` of the work can be parallelised:
`speedup = 1 / ((1 - p) + p / N)`. With 5% serial work the ceiling is 20x, however many units.

Universal Scalability Law (Gunther), relative capacity at load or node count N:

```text
C(N) = N / (1 + a(N - 1) + b N (N - 1))
a = contention (queueing for shared resources)     b = coherency (cost of keeping things consistent)
```

- `a > 0` alone: throughput flattens towards a ceiling.
- `b > 0`: throughput peaks at `N* = sqrt((1 - a) / b)` and then **falls** as load rises
  (retrograde scaling: lock convoys, cache-line bouncing, chatty cluster protocols).

How to use it: after a stepped test, tabulate throughput per step. Linear, flattening or falling
tells you which regime the system is in. Falling throughput under rising load is a finding in its
own right and should be reported as such. Fitting `a` and `b` needs at least five or six clean
steps; do not extrapolate far beyond the tested range.

## 4. Tail latency

- Users experience many requests. If a page or session makes 20 calls, the chance that at least one
  is slower than the p99 is `1 - 0.99^20 = 18%`. With 100 calls it is 63%. This is why p99 matters
  even when "only 1%" are slow.
- Fan-out amplifies tails the same way: a request that waits for 10 backends is as slow as the
  slowest one.
- Averages hide bimodal behaviour (cache hit versus miss, fast path versus lock wait). Look at the
  distribution or at least median against p95 against p99; a p99 many times the median signals a
  second mode.
- Timeouts shape the tail: a visible step at exactly 30 s means requests hit a timeout, and the
  true latency is unknown beyond it.

## 5. Coordinated omission

A closed-model generator sends a thread's next request only after the previous response. When the
server stalls for 10 s, each thread records one slow sample, and the requests that *would* have been
sent during the stall are never issued or measured. Reported percentiles then understate what an
open stream of users would have seen, sometimes by orders of magnitude.

What to do:

- For public-traffic systems, drive an arrival rate (Precise Throughput Timer, Open Model Thread
  Group) with enough threads that the rate is held even when responses slow.
- Always report achieved against target throughput. A shortfall during slow periods is the
  fingerprint of omission.
- State the load model in the report and its consequence for the latency figures.

## 6. Statistics: how much to trust a number

- A percentile rests on the samples above it. p99 from 1,000 samples is decided by 10 observations;
  p99.9 from 1,000 samples is one observation and should not be quoted. Rule of thumb for a stable
  figure: at least 100 samples above the percentile (2,000 samples for p95, 10,000 for p99).
- Samples within a run are correlated (the same users, the same cache state), so more samples from
  one run do not replace more runs.
- Run-to-run variation exists even with nothing changed. Measure it: repeat the same run three to
  five times and report the median and the range. A difference between two builds is evidence only
  when it clearly exceeds that range.
- Report the window: results from the first minutes differ from results after an hour.
- Do not remove "outliers" from performance data. Slow requests are the subject of the test. Exclude
  only what is invalid (ramp-up when judging steady state, a documented environment incident) and
  say so.
- Prefer the median of several runs over the best run. Quoting the best run is cherry-picking.

## 7. Warm-up and steady state

Systems start cold: JIT compilation, empty caches, unfilled connection pools, lazy initialisation,
autoscaling not yet triggered. Early samples are slower and unrepresentative of steady operation,
unless cold-start behaviour is the question (deployments, scale-out events), in which case measure
it deliberately and separately. Steady state means constant offered load and stable throughput,
latency and resource usage. Judge criteria there.

## 8. Quick checks to run on every result

| Check | How | If it fails |
|---|---|---|
| Little's Law consistency | `N / X - R` should be about the think time plus pacing | wrong thread count, generator delay, mis-set timers |
| Achieved versus target rate | `--target-rps` in the analyzer | scenario did not run as designed; verdict may be inconclusive |
| Throughput against a known pool limit | `size / service time` | you found the pool, not the application |
| Latency shape against load | flat, bending or vertical across steps | locate the knee; report the regime |
| Throughput trend across steps | rising, flat or falling | falling means retrograde scaling |
| Sample count behind each percentile | samples x (1 - p) | drop the percentile or run longer |
| Median against p99 ratio | large ratio means a second mode | split by request, look for timeouts and cache misses |
