# Workload modeling

How to turn what the user says into numbers a JMeter plan can run, and how to check those numbers
make sense before anything is sent.

## Contents

1. The four quantities people mix up
2. The arithmetic
3. Closed and open models in JMeter
4. Interview: what to ask and how
5. Deriving a workload when the user has no numbers
6. Request mix
7. Think time and pacing
8. Test data volume
9. Sanity checks before presenting a workload

## 1. The four quantities people mix up

| Term | Meaning | JMeter knob |
|---|---|---|
| Registered / daily users | people who use the system at all | none; an input to estimates |
| Concurrent users | users inside a session at the same moment, mostly idle between clicks | threads (`THREADS`) plus think time |
| Virtual users (VUs) | JMeter threads; each runs the journey in a loop | `THREADS` |
| Throughput (RPS/TPS) | requests the system completes per second | a result; capped by `TARGET_RPS` |
| Arrival rate | new requests or sessions *starting* per second, regardless of how the system copes | Open Model Thread Group / throughput timers |

100 virtual users is not 100 requests per second. With a 200 ms response and 2 s think time, 100
VUs produce about 45 req/s. With no think time and 50 ms responses they produce about 2000 req/s.
The same "100 users" differs by a factor of 40, so always pin down which quantity the user means.

Say it to the user like this when needed: "Users is how many people are logged in at once. Requests
per second is how hard they hit the server. One user who clicks every 5 seconds generates 0.2
requests per second. Which of the two do you have a target for?"

## 2. The arithmetic

For one request type inside a loop:

```text
RPS  =  VUs / (avg response time + avg think time)          (times in seconds)
VUs  =  RPS x (avg response time + avg think time)
```

For a journey of k requests per iteration, with iteration time T = sum of response times + sum of
think times:

```text
iterations/s = VUs / T          RPS = k x VUs / T
```

From business figures:

```text
sessions per hour  = daily sessions x share of traffic in the peak hour      (often 10-20%)
concurrent users   = sessions per hour x avg session length (s) / 3600
RPS                = sessions per hour x requests per session / 3600
```

Example: 40,000 sessions/day, 15% in the peak hour, 6-minute sessions, 12 requests each.
Peak hour = 6,000 sessions; concurrency = 6,000 x 360 / 3,600 = 600 users; rate = 6,000 x 12 / 3,600
= 20 req/s. Present such a derivation as an assumption to be approved, with every input visible.

Thread count needed to *reach* a target rate (JMeter cannot create requests without free threads):

```text
THREADS >= TARGET_RPS x (expected p95 response time + think time)   then add 20-30% headroom
```

If responses slow down during the test, a closed model's rate falls with them. Report achieved
versus target throughput every time (`analyze-results.py --target-rps`).

## 3. Closed and open models in JMeter

**Closed model** (standard Thread Group): a fixed number of users; each waits for its response before
sending the next request. When the server slows, the load drops. That is realistic for a logged-in
population (internal tools, B2B apps) and unrealistic for public traffic. It hides overload: this
effect is called coordinated omission, and it makes latency under saturation look better than it is.

**Open model** (arrivals independent of responses): requests or sessions start at a set rate whether
or not earlier ones finished. Realistic for public APIs and anything behind a queue or gateway.
Options, all native:

- Thread Group + Constant Throughput Timer: a rate *cap*. Approximates an open model only while
  there are idle threads. Used by `sample-api-test.jmx` (`TARGET_RPS`), calc mode "all active
  threads in current thread group".
- Precise Throughput Timer: Poisson arrivals at a target rate, better statistical shape.
- Open Model Thread Group (JMeter 5.5+): true open model, threads created as needed. Schedule
  expression example: `rate(0/sec) random_arrivals(60 sec) rate(20/sec) random_arrivals(10 min) rate(20/sec)`
  (ramp from 0 to 20 arrivals/s over a minute, then hold for ten).
  It is marked experimental in the JMeter docs; verify on the installed version before relying on it.

Which to pick: if the user gives a user count and think time, use closed with a rate cap for safety.
If the user gives a request rate (RPS, "orders per minute"), drive the rate and size the thread pool
with the formula above. State the choice and its limitation in the test plan.

## 4. Interview: what to ask and how

One question per turn, most important first. Offer options so the user can answer in a few words.
Skip what discovery already answered. Suggested wording:

| Topic | Question | If the user does not know |
|---|---|---|
| Objective | "What decision will this test support: a release go/no-go, sizing the infrastructure, or checking a change did not slow things down?" | propose baseline + load |
| Target | "Which environment and base URL should I target?" | never guess a URL |
| Authorization | "Do you own this environment, or have explicit permission to load test it? Is anyone else using it right now?" | stop until answered |
| Limits | "What is the most load I am allowed to generate: maximum concurrent users and requests per second?" | propose a low cap (e.g. 10 VUs, 10 req/s) and ask |
| Window | "When may tests run?" | assume "only while you are present" |
| Side effects | "Do any of these endpoints charge cards, send e-mail or SMS, call third parties, or create data that cannot be removed?" | exclude all writes until confirmed |
| Volume | "At a busy time, roughly how many users are active at once, or how many requests per second do you see?" | derive (section 5) |
| Shape | "How fast does traffic build up, and how long does the busy period last?" | 10% of duration as ramp-up; 10-15 min steady |
| Think time | "How long does a user pause between actions?" | 1-5 s for UI-driven APIs, 0 for machine clients |
| Mix | "Out of 100 requests, how many are reads vs. writes? Which flows dominate?" | derive from logs/analytics, else ask to approve 90/10 |
| Auth | "How do clients authenticate, and how long does a token live?" | read the spec's security schemes |
| Accounts | "How many separate test accounts can I use? Can several virtual users share one?" | flag as a risk if fewer than VUs |
| Criteria | "What response time and error rate would you consider acceptable at peak?" | propose provisional values |
| Observability | "During the run, can you watch CPU, memory, database and logs on the server side?" | record that attribution will be limited |

Provisional criteria you may propose (always labelled as assumptions, always needing approval):
interactive API reads p95 <= 500 ms and p99 <= 1 s; writes p95 <= 1 s; error rate <= 1% (<= 0.1%
for payment-like flows); throughput >= the target rate. Never apply them silently.

Inconsistencies to challenge:

- More virtual users than unique test accounts when sessions are exclusive.
- A rate the environment cannot be expected to serve (staging at a tenth of production size).
- A p99 target lower than the network round trip to the target.
- A soak test of 10 minutes, a stress test with a hard cap at expected load, a spike with a
  5-minute ramp.
- Production as the target with no window, no stop conditions, or writes enabled.

## 5. Deriving a workload when the user has no numbers

In order of preference:

1. Production evidence: access logs, APM, gateway or analytics dashboards. Ask for peak-hour request
   counts per endpoint. Requests in the peak hour / 3600 = average peak RPS; multiply by 1.5-2 for
   the peak minute if only hourly data exists (say so).
2. Business forecast: use the section 2 derivation with stated inputs.
3. No data at all: do not pick a "typical" number. Propose a **baseline** (1-5 VUs) to learn
   response times, then a stepped capacity test that finds what the system sustains, and report
   capacity instead of pass/fail.

## 6. Request mix

Express the mix per journey, then implement it:

- Throughput Controller (percent executions) for optional branches (`WRITE_PERCENT` in the sample).
- Separate thread groups per persona when user types differ in behaviour (browsers vs. API
  integrators), each with its own thread count.
- Weighted random choice inside a journey: Random Controller or a Switch Controller driven by
  `${__Random(...)}`.

Verify the achieved mix after the smoke and after each run from the per-request sample counts.

## 7. Think time and pacing

- Think time is the pause between a user's actions. Use a Uniform Random Timer (constant +
  random range) under the sampler it precedes; never a fixed delay, which synchronises users.
- Pacing fixes the iteration rate regardless of response time: a Constant Throughput Timer does
  this for the group.
- Zero think time turns every VU into a tight loop. Only correct for machine-to-machine clients, and
  then a rate cap is mandatory.
- Ramp-up: threads start evenly over `RAMP_UP` seconds. Too short a ramp is an accidental spike
  test; use at least 1 s per 1-2 threads for realistic tests unless testing spikes on purpose.
- Ramp-down: the standard Thread Group has none; threads stop at the end of the duration. If a
  gradual ramp-down matters (connection draining, autoscaling scale-in), use the Open Model Thread
  Group schedule or chained thread groups, and say so in the plan.

## 8. Test data volume

Estimate before the run and tell the user:

```text
records created = write iterations/s x duration            (e.g. 2 orders/s x 1800 s = 3,600 orders)
CSV rows needed = distinct users required (>= THREADS when sessions are exclusive)
```

Agree on cleanup (delete by a `perf-` reference prefix, reset the database, or accept the data).
Data that is too small or too uniform (every user reads product 1) makes caches look better than
production; parameterise ids from a realistic range.

## 9. Sanity checks before presenting a workload

The formulas above are Little's Law; `performance-theory.md` explains it together with the
utilization law, which tells you whether the target system can plausibly serve the rate at all.

- Does `THREADS` support `TARGET_RPS` with the expected response and think times?
- Is every number at or below the authorized caps, with headroom?
- Is the total duration inside the approved window?
- Is the load generator able to produce this load (rule of thumb: a few hundred to low thousands of
  threads per generator; check CPU below ~70% during the run)?
- Are there enough unique accounts and data rows?
- How much data will be written, and is the cleanup agreed?
- Is each number tagged as confirmed, derived (with inputs) or assumed?
