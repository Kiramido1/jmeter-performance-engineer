# SLIs, SLOs and writing testable acceptance criteria

Acceptance criteria decide the verdict, so they have to be measurable, agreed before the run, and
tied to something the business cares about. Sources: [sources.md](sources.md).

## Vocabulary

| Term | Meaning | Example |
|---|---|---|
| SLI (indicator) | a measured ratio of good events to all events | share of `POST /orders` requests answered in under 800 ms |
| SLO (objective) | the target for an SLI over a period | 99% over 28 days |
| SLA (agreement) | a contractual promise with consequences, usually looser than the SLO | 98.5% monthly, with service credits |
| Error budget | `1 - SLO`: the failure the service may spend | 1% of requests |
| NFR | non-functional requirement: the engineering statement a test verifies | see template below |

A load test does not verify an SLO directly (an SLO covers weeks of production traffic). It verifies
that at a defined load the system has enough margin to meet it. Test criteria are therefore usually
stricter than the SLO, and the margin is a decision the user makes.

## A testable criterion has five parts

```text
<metric> of <scope> is <comparison> <value> at <load> measured <where and over what window>
```

| Vague | Testable |
|---|---|
| "The API should be fast." | "p95 of `GET /products` is at most 300 ms at 20 req/s, measured at the client over a 20-minute steady state." |
| "Support 1,000 users." | "With 1,000 concurrent users at 5 s average think time (about 190 req/s), p95 of each journey step is at most 1 s and the error rate at most 0.5%." |
| "Average response under 2 seconds." | "p95 at most 2 s and p99 at most 4 s per transaction; averages are reported but not judged." |
| "No errors." | "Error rate at most 0.1% of requests, with zero HTTP 5xx on `POST /payments`." |
| "Handles Black Friday." | "Sustains 3x the measured peak of 40 req/s for 30 minutes within the criteria above, and recovers to baseline latency within 2 minutes after the load drops." |

Check each proposed criterion:

- **Metric**: a percentile, an error ratio or a throughput. Averages only as supplementary figures.
- **Scope**: overall, per request, or per transaction. Per-request criteria for the critical few;
  one overall criterion hides them.
- **Load**: the workload it applies to. A latency target without a load level is meaningless.
- **Measurement point**: at the load generator (includes the network), at the gateway, or in the
  application. The same request differs by tens of milliseconds between these.
- **Window**: steady state, and how long.

## Choosing values when the user has none

In order of preference:

1. **Existing commitments**: SLAs, SLOs, product requirements, contractual figures.
2. **Current production behaviour**: "no worse than today" is a legitimate criterion. Take p95 and
   p99 at peak from APM or access logs.
3. **A measured baseline plus tolerance**: run the baseline, then agree "at peak load, p95 within
   1.5x of baseline".
4. **Provisional values** proposed by you, labelled as assumptions, approved before use. Typical
   starting points for interactive APIs: reads p95 at most 500 ms and p99 at most 1 s; writes p95 at
   most 1 s; error rate at most 1% (0.1% for money-moving flows); throughput at least the target.

Human-perception anchors, useful when explaining a proposal: around 100 ms feels instant, around
1 s keeps the user's flow, beyond about 10 s attention is lost. They justify a range; they are not
requirements.

Never choose or change a threshold after seeing results.

## Resource and behaviour criteria

Latency and errors are not the only criteria worth agreeing:

| Type | Example |
|---|---|
| Headroom | "At peak load, application CPU stays at or below 70% and DB connections at or below 80% of the pool." |
| Stability (soak) | "Over 4 hours at expected load, heap after GC grows by less than 5% and p95 drifts by less than 10%." |
| Recovery (spike, stress) | "Within 2 minutes of the load returning to normal, p95 is back within 10% of its pre-spike value with no manual action." |
| Degradation mode | "Beyond capacity the service sheds load with HTTP 429 or 503 and does not crash or corrupt data." |
| Scalability | "Doubling instances from 2 to 4 raises sustainable throughput by at least 1.7x." |

Resource criteria need server-side metrics; record who provides them.

## Apdex

Apdex condenses latency into one score from a threshold `T`:

```text
Apdex_T = (satisfied + tolerating / 2) / total
satisfied: response <= T       tolerating: T < response <= 4T       frustrated: > 4T or failed
```

Offer it when stakeholders want a single number or already use it in their APM; always quote `T`
with it (an Apdex without its threshold cannot be interpreted) and keep the percentiles alongside.

## Encoding criteria for the analyzer

Approved values go into `config/criteria.properties`:

```properties
max_p95_ms=500
max_p99_ms=1000
max_error_pct=1.0
min_throughput_rps=18
label.POST /orders.max_p95_ms=1000
label.TX02 Place order.max_p95_ms=2000
```

`analyze-results.py --criteria` evaluates them on the analyzed window and returns PASS, FAIL or
INCONCLUSIVE. Resource, recovery and stability criteria are evaluated by hand from server metrics
and the time series, and reported in the same criteria table with their evidence.

## NFR template

```text
ID            NFR-PERF-03
Statement     p95 of the "Place order" transaction is at most 2 s at 20 req/s overall load.
Rationale     Checkout abandonment rises when order placement exceeds 2 s (product requirement PR-112).
Load          Expected peak: 50 concurrent users, mix 90% browse / 10% order.
Measurement   Client side (JMeter), 20-minute steady state, staging.
Verification  Scenario "Load - peak", profile config/load-peak.properties.
Source        Product owner, approved <date>.
```

## Reporting against criteria

- One row per criterion: limit, actual, status, run id.
- PASS with little margin is worth a sentence: "p95 was 480 ms against 500 ms; a 4% margin is
  within run-to-run variation."
- A criterion that could not be evaluated (no metrics, too few samples) is INCONCLUSIVE, never
  silently omitted.
