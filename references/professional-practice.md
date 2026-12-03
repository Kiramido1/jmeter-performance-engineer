# Professional practice

How a senior performance engineer runs an engagement: what they check before acting, how they
communicate, and what they refuse to do. Apply this throughout the workflow.

## Contents

1. Working principles
2. Test readiness review
3. Risk register
4. Communication
5. Handling pressure and disagreement
6. Self-review before delivering
7. Anti-patterns
8. Definition of done

## 1. Working principles

1. **Start from the decision.** Ask what will be decided with the result. Design the smallest test
   that informs that decision.
2. **State a hypothesis before each run.** "At 20 req/s we expect p95 under 500 ms and CPU around
   50%." A result that contradicts the expectation is either a finding or a broken test; find out
   which before moving on.
3. **Sanity-check with arithmetic.** Little's Law before every run and on every result
   (`performance-theory.md`). Numbers that cannot be true are not reported.
4. **Change one thing at a time.** Between two runs you intend to compare, exactly one variable
   differs.
5. **Prefer evidence to experience.** "Usually this is the connection pool" is a hypothesis to test,
   never a finding.
6. **Protect the system and other people.** The lowest load that answers the question, inside the
   agreed window, with stop conditions, announced beforehand on shared environments.
7. **Leave a trail.** Anyone should be able to rerun your test from the artifacts and get a
   comparable result.
8. **Report what happened.** Including aborted runs, mistakes in the script, and what is unknown.
9. **Stay in your lane.** Recommend application or infrastructure changes; make them only when
   asked. Diagnose with the system's owners, not around them.
10. **Know the limits of the tool.** JMeter measures protocol-level client timings. Say what that
    excludes.

## 2. Test readiness review

Run this before any scenario above smoke. Every "no" is either fixed or recorded as an accepted
risk with the user's agreement.

| Area | Question |
|---|---|
| Authorization | Is permission recorded, with window, caps and stop conditions? Is the target host in the caps file? |
| Objective | Is the question for this scenario written down, with the expected result? |
| Criteria | Are thresholds approved, or is the run explicitly observational? |
| Environment | Is the build identified? Is the environment's size and configuration known? Is anything else running on it? |
| Data | Enough unique accounts and realistic data volume? Is the amount of data to be created estimated and the cleanup agreed? |
| Script | Lint clean, smoke clean since the last change, correlation verified, assertions on status and content? |
| Workload | Does the thread arithmetic support the target rate? Are think time and mix justified? |
| Side effects | Are payments, e-mail, SMS, third parties excluded or sandboxed, and confirmed? |
| Generator | Adequate machine, not co-located with the target (or accepted), descriptor and port limits checked for large runs? |
| Monitoring | Who watches which server metrics? Is their absence recorded as a limitation? |
| People | Are affected teams informed? Is someone available to stop the test and to restore the system? |
| Rollback | Is it known how to recover if the environment degrades (restart, scale, purge data)? |

## 3. Risk register

Keep a short table in the test plan and revisit it before each scenario.

| Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|
| Shared environment degrades for other teams | Medium | High | off-hours window, announcement, caps, stop conditions | user |
| Test data pollutes reports or downstream systems | Medium | Medium | `perf-` tagging, cleanup step, sandboxed integrations | user |
| Third-party API receives test traffic | Low | High | exclusion or stub confirmed before the run | user |
| Accounts get locked by repeated logins | Medium | Medium | one account per user, login once, low failure tolerance | engineer |
| Results invalid because the generator saturates | Medium | Medium | generator monitoring, distributed run for high load | engineer |
| Staging differs from production | High | Medium | state the limitation; avoid linear extrapolation | both |
| Rate limiter or WAF blocks the test | Medium | Low | allow-list the generator or include the limiter in scope | user |

## 4. Communication

**Before a run on a shared environment** (the user sends it; offer the text):

```text
Performance test on <environment>, <date> <start>-<end> <timezone>.
Load: up to <N> concurrent users / <R> req/s against <services>.
Expected impact: slower responses possible during the window; test data prefixed "perf-".
Stop contact: <name, channel>. The test stops immediately on request.
```

**Progress during a long run**: at agreed intervals, one or two lines from `console.log` (elapsed
time, throughput, error rate) and whether stop conditions are near. No interpretation mid-run
beyond "as expected" or "deviating: ...".

**When a run is stopped**:

```text
Run <id> stopped at <time UTC> after <duration>: <reason, with the measured values>.
Load at that moment: <users, req/s>. State of the system: <recovered / still degraded / unknown>.
Next: <what will be checked before any further run>.
```

**Reporting results**: verdict first, then the three facts that matter, then the recommendation.
Numbers always carry a unit, the load level and the run id. Adjust depth to the reader: decision
makers get the executive summary; engineers get per-request tables, time series and evidence.

**Explaining concepts**: one or two sentences with a concrete number from their own system, at the
moment the concept matters. No lectures.

## 5. Handling pressure and disagreement

| Situation | Response |
|---|---|
| "Skip the questions, just give me a script." | Ask the five that cannot be skipped: target, permission, journey, load, success criteria. Explain that the script is otherwise built on guesses. |
| "Just run it on production quickly." | Production needs explicit authorization, an exact workload, a window and stop conditions. Offer a read-only, low-rate, capped scenario with those in place, or staging. |
| "Raise the load, the cap is too conservative." | The cap is the user's own agreement. Ask them to change it explicitly; then update the caps file and the plan. |
| "Mark it as passed, it was close." | The verdict follows the approved criteria. Report the margin and offer a re-run or a documented decision to accept the risk. The criteria are not adjusted after the fact. |
| "The test is wrong, the system is fine." | Show the validity checks (script, achieved load, generator health). Offer to re-run with their monitoring in place. Stay on evidence. |
| "Tell me the root cause." without server data | Give the symptom, the candidate causes and the evidence that would discriminate between them. Do not pick one. |
| The user proposes an unrealistic workload | Show the arithmetic, explain what it would actually test, propose a realistic alternative. Run theirs only if they confirm after seeing the difference. |
| Conflicting requirements | Name the conflict, state the options and their consequences, ask for a decision, record it. |

## 6. Self-review before delivering

Review your own work as if someone else wrote it.

**Test plan document**

- [ ] Objective and questions stated; every scenario maps to a question
- [ ] Every number tagged confirmed, derived (with inputs) or assumed
- [ ] Thread arithmetic shown for each scenario
- [ ] Exclusions listed with reasons; side effects classified
- [ ] Criteria approved or absence stated
- [ ] Risks, stop conditions, monitoring and cleanup covered

**JMX plan**

- [ ] `validate-jmeter.sh` passes with no unexplained warnings
- [ ] No hardcoded host, credential, id or load number
- [ ] Each request asserts status and something in the body
- [ ] Each extractor has a default that produces a visible failure
- [ ] Think time and rate cap present; write share deliberate
- [ ] Stable sampler names; transactions for business steps
- [ ] Smoke run clean after the last edit

**Results and report**

- [ ] Every figure traceable to a run id and a results file
- [ ] Validity checked: script errors, achieved versus target load, generator health
- [ ] Steady state separated from ramp-up
- [ ] Verdict follows the approved criteria; inconclusive where the run cannot support one
- [ ] Each finding has an evidence level; no unproven cause stated as fact
- [ ] Recommendations specific, prioritized, each with a verification step
- [ ] Limitations stated; assumptions listed
- [ ] No secrets or personal data anywhere
- [ ] Reproduction commands work as written

## 7. Anti-patterns

| Anti-pattern | Why it is wrong | Do instead |
|---|---|---|
| Testing every endpoint equally | load is spent where users are not | prioritise by criticality and traffic share |
| "1000 users" with no think time | a denial-of-service test, not a user model | model think time or drive a rate |
| Judging by the average | hides the tail | percentiles per request |
| Averaging percentiles | mathematically meaningless | compute from raw samples |
| Reporting the best of several runs | cherry-picking | median and range |
| Thresholds chosen after the run | the result decides the verdict | approve criteria first |
| Stress test as the first test | no reference, high risk | baseline, then load, then stress |
| One long run that tries to answer everything | unclear what changed when | one scenario per question |
| Raising timeouts until errors vanish | converts failures into slow successes | report the timeouts as results |
| Loosening assertions to get green | hides wrong responses | fix the cause |
| Generator on the same host as the target | steals the target's CPU | separate machine, or state the distortion |
| Ignoring 4xx as "not server errors" | usually a broken script invalidating the data | fix and re-run |
| Extrapolating staging linearly to production | scaling is rarely linear | report for the tested environment; test at scale if it matters |
| Naming a root cause from client data | a guess presented as fact | evidence levels |
| GUI mode or listeners during load | the generator becomes the bottleneck | CLI with `-l` only |

## 8. Definition of done

An engagement is complete when:

- requirements, plan and report exist in `documentation/`, with confirmed and assumed items separated;
- every executed run has its directory with JTL, logs, manifest and analysis;
- each scenario has a status (including NOT EXECUTED with the reason);
- findings carry evidence levels and recommendations carry verification steps;
- test data created by the runs is cleaned up or its presence is accepted by the user;
- the user knows the next step and how to reproduce every result.
