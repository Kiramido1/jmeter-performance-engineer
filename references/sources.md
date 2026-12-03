# Sources and further reading

The authorities behind this skill's guidance. Cite them when the user asks why a rule exists, and
consult the primary documentation whenever a detail matters (JMeter element behaviour in particular:
check the manual for the installed version before relying on memory).

All links were reachable when this file was last reviewed (December 2026), except where noted.

## Apache JMeter (primary documentation)

| Topic | Link |
|---|---|
| Getting started, CLI options, non-GUI mode, stopping a test | <https://jmeter.apache.org/usermanual/get-started.html> |
| Elements of a test plan, scoping rules, execution order | <https://jmeter.apache.org/usermanual/test_plan.html> |
| Component reference (every sampler, controller, timer, assertion, extractor) | <https://jmeter.apache.org/usermanual/component_reference.html> |
| Functions and variables (`__P`, `__Random`, `__groovy`, ...) | <https://jmeter.apache.org/usermanual/functions.html> |
| Best practices (CLI mode, listeners, resource use, scripting) | <https://jmeter.apache.org/usermanual/best-practices.html> |
| HTML dashboard report generation | <https://jmeter.apache.org/usermanual/generating-dashboard.html> |
| Distributed (remote) testing | <https://jmeter.apache.org/usermanual/remote-test.html> |
| Properties reference (save service, HTTP client, engine ports) | <https://jmeter.apache.org/usermanual/properties_reference.html> |
| Listeners and the results file format | <https://jmeter.apache.org/usermanual/listeners.html> |
| Real-time results (Backend Listener, InfluxDB, Grafana) | <https://jmeter.apache.org/usermanual/realtime-results.html> |
| Building a web test plan | <https://jmeter.apache.org/usermanual/build-web-test-plan.html> |
| Glossary (elapsed time, latency, connect time, throughput definitions) | <https://jmeter.apache.org/usermanual/glossary.html> |
| Downloads and checksums | <https://jmeter.apache.org/download_jmeter.cgi> |

## Standards and professional syllabi

| Source | Used for |
|---|---|
| ISO/IEC 25010 (product quality model): performance efficiency = time behaviour, resource utilization, capacity. <https://www.iso.org/standard/78176.html> | vocabulary for non-functional requirements |
| ISTQB Certified Tester, Performance Testing (CT-PT) syllabus. <https://www.istqb.org/certifications/certified-tester-performance-testing-ct-pt/> | test types, activities, roles, terminology |
| Apdex (Application Performance Index) specification. <https://www.apdex.org/> | single-score satisfaction metric |

## Reliability engineering and methodology

| Source | Used for |
|---|---|
| Google SRE Book, "Monitoring Distributed Systems" (the four golden signals: latency, traffic, errors, saturation). <https://sre.google/sre-book/monitoring-distributed-systems/> | what to monitor |
| Google SRE Book, "Service Level Objectives". <https://sre.google/sre-book/service-level-objectives/> | SLI, SLO, SLA definitions |
| Google SRE Workbook, "Implementing SLOs". <https://sre.google/workbook/implementing-slos/> | error budgets, writing SLOs |
| Google SRE Book, "Handling Overload". <https://sre.google/sre-book/handling-overload/> | load shedding and graceful degradation |
| Brendan Gregg, the USE method (utilization, saturation, errors). <https://www.brendangregg.com/usemethod.html> | resource-level diagnosis |
| Brendan Gregg, Linux performance tools. <https://www.brendangregg.com/linuxperf.html> | host commands |
| Tom Wilkie, the RED method (rate, errors, duration). <https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/> | service-level diagnosis |
| Brendan Gregg, *Systems Performance: Enterprise and the Cloud*, 2nd ed., Addison-Wesley, 2020 | methodology, operating-system analysis |

## Theory

| Source | Used for |
|---|---|
| J. D. C. Little, "A Proof for the Queuing Formula: L = λW", *Operations Research* 9(3), 1961 | Little's Law |
| P. J. Denning and J. P. Buzen, "The Operational Analysis of Queueing Network Models", *ACM Computing Surveys* 10(3), 1978 | utilization law, response-time law for closed systems |
| G. M. Amdahl, "Validity of the Single Processor Approach to Achieving Large Scale Computing Capabilities", AFIPS 1967 | Amdahl's Law |
| N. J. Gunther, Universal Scalability Law. <http://www.perfdynamics.com/Manifesto/USLscalability.html>; *Guerrilla Capacity Planning*, Springer, 2007 | contention and coherency, retrograde scaling |
| J. Dean and L. A. Barroso, "The Tail at Scale", *Communications of the ACM* 56(2), 2013. <https://research.google/pubs/the-tail-at-scale/> | tail latency and fan-out |
| Gil Tene, "How NOT to Measure Latency" (talk); HdrHistogram <https://hdrhistogram.org/>; wrk2 README <https://github.com/giltene/wrk2> | coordinated omission, percentile measurement |
| B. Schroeder, A. Wierman, M. Harchol-Balter, "Open Versus Closed: A Cautionary Tale", NSDI 2006 | open and closed workload models |
| R. Jain, *The Art of Computer Systems Performance Analysis*, Wiley, 1991 | experimental design, statistics for measurements |

## Protocols and specifications

| Source | Used for |
|---|---|
| RFC 9110, HTTP Semantics. <https://www.rfc-editor.org/rfc/rfc9110> | methods, status codes, idempotency |
| RFC 6585, Additional HTTP Status Codes (429 Too Many Requests). <https://www.rfc-editor.org/rfc/rfc6585> | rate-limit responses |
| RFC 6749, OAuth 2.0 Authorization Framework. <https://www.rfc-editor.org/rfc/rfc6749> | grant types |
| RFC 7519, JSON Web Token. <https://www.rfc-editor.org/rfc/rfc7519> | token structure and expiry claims |
| OpenAPI Specification. <https://spec.openapis.org/oas/latest.html> | API discovery |
| Postman collections. <https://learning.postman.com/docs/collections/collections-overview/> | API discovery |

## Platform documentation for diagnostics

| Source | Used for |
|---|---|
| PostgreSQL, monitoring statistics (`pg_stat_activity`). <https://www.postgresql.org/docs/current/monitoring-stats.html> | session and wait analysis |
| PostgreSQL, `pg_stat_statements`. <https://www.postgresql.org/docs/current/pgstatstatements.html> | statement-level timing |
| MySQL Reference Manual, slow query log and Performance Schema (dev.mysql.com; not link-checked, the site blocks automated requests) | statement-level timing |
| JDK `jcmd` tool reference. <https://docs.oracle.com/en/java/javase/21/docs/specs/man/jcmd.html> | thread dumps, JFR, heap information |
| Kubernetes, Horizontal Pod Autoscaling. <https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/> | autoscaling behaviour in spike tests |

## Claude Code

| Source | Used for |
|---|---|
| Claude Code skills documentation. <https://code.claude.com/docs/en/skills> | skill structure and invocation |

## How to use these sources

- Cite the specific source when justifying a rule to the user ("the JMeter best-practices page says
  to run load in CLI mode without listeners").
- When a JMeter behaviour is in doubt, read the component reference for the installed version
  instead of assuming; element properties differ between versions.
- The theory sources justify the checks in `performance-theory.md`; the reliability sources justify
  the monitoring and criteria guidance. They are background, not a replacement for evidence from the
  system under test.
