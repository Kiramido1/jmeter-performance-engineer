# Troubleshooting JMeter runs

Start with `results/<run-id>/jmeter.log` and `console.log`. Fix the cause; never work around a
failure by loosening an assertion or deleting results.

## The plan does not load or start

| Symptom | Likely cause | Fix |
|---|---|---|
| `Error in NonGUIDriver ... Problem loading XML from: '...jmx'` | malformed XML or an element without its `hashTree` | run `scripts/validate-jmeter.sh`; compare with `examples/sample-api-test.jmx` |
| `CannotResolveClassException: kg.apc...` (or another package) | the plan uses a plugin that is not installed | replace with a native element, or install the plugin with the user's agreement on every generator |
| `Results file ... is not empty` / `Cannot write to '...' as folder is not empty` | `-l` or `-o` target already exists | use a new run id; never `-f` |
| `File ... must exist and be readable` | CSV path wrong or relative to another directory | pass an absolute `DATA_FILE` (the run script does this) |
| `Could not find the TestPlan class` / nothing happens | wrong root structure, or every thread group disabled | lint the plan; check `enabled` attributes |
| Test ends immediately with 0 or very few samples | thread stopped on first error, CSV exhausted with `stopThread`, duration evaluated to 0 | read `jmeter.log`; check the login step, the CSV row count, and the property values in `run-manifest.txt` |
| `Address already in use` on start-up, port 4445 | another JMeter is running on the shutdown port | set `JMETER_SHUTDOWN_PORT` to a free port; do not stop someone else's test |
| `Unrecognized option` / usage text | flag order or quoting problem | use `run-jmeter.sh --dry-run` to see the exact command |

## Requests fail

| Symptom | Likely cause | Fix |
|---|---|---|
| Literal `${VAR}` in the URL or body | variable never defined: failed extraction, wrong CSV column, typo | the lint reports undefined variables; give extractors a default and assert on it |
| `/orders/NOT_FOUND` requests | extraction failed and the journey continued | assert on the variable; set the thread group to start the next loop on error |
| All requests 401 after login | header manager out of scope, wrong token path, token type prefix missing | smoke with 1 user; inspect the login response and the JSON path |
| 401/403 appearing after N minutes | token expired | implement refresh (see `authentication-and-correlation.md`) |
| 403 or 429 from the first request | WAF, bot protection or rate limiter | get the generator allow-listed, or make the limiter part of the scope |
| 400/415/422 on POST | wrong `Content-Type`, body not sent raw, invalid JSON after variable substitution | check `postBodyRaw`, headers, and quoting of string versus numeric variables |
| 404 on every request | base path duplicated or missing | compare the URL column in the JTL with a working curl |
| 409 or unique-constraint errors under load | generated values collide | add `${__UUID()}` or thread number plus time to unique fields |
| Works with 1 user, fails with many | shared account, hardcoded session value, server-side per-user limits | one account per user; correlate everything dynamic |
| `Non HTTP response code: javax.net.ssl.SSLHandshakeException` (`PKIX path building failed`) | server certificate not trusted by the JVM | import the CA into a truststore and pass `-Djavax.net.ssl.trustStore=...` (user decision); do not disable verification on shared environments |
| `java.net.UnknownHostException` | DNS, wrong host, VPN not connected | resolve the host from the generator first |
| `ConnectTimeoutException` / `connect timed out` | firewall, wrong port, server not accepting | test connectivity; later in a run it indicates a full accept queue |
| `SocketTimeoutException: Read timed out` with elapsed equal to `RESPONSE_TIMEOUT` | server slower than the timeout | this is a result, not a script bug; do not simply raise the timeout to hide it |
| `NoHttpResponseException: ... failed to respond` | stale keep-alive connection closed by server or balancer | align timeouts; consider `httpclient4.time_to_live` and `httpclient4.retrycount` (count retries as a deviation in the report) |
| `SocketException: Connection reset` | server, proxy or balancer dropped the connection | check server logs and max-connection limits at that time |

## The load is not what was planned

| Symptom | Likely cause | Fix |
|---|---|---|
| Throughput below `TARGET_RPS` | too few threads for response + think time (Little's Law) | recompute `THREADS`; see `performance-theory.md` |
| Throughput far above expectation | no think time and no rate cap | add timers; the run script refuses `TARGET_RPS=0` for this reason |
| Throughput halves unexpectedly | a timer at the wrong scope applies to every sampler | make think timers children of the sampler they follow |
| Write share differs from `WRITE_PERCENT` | Throughput Controller set to total executions, or per-user mode | style "percent executions", per user off |
| Users all log in at once | ramp-up too short | lengthen `RAMP_UP`; logins are expensive |
| Load keeps running after the duration | long timeouts on hung requests | threads finish their current sample; lower `RESPONSE_TIMEOUT` or stop the test |
| Every user uses the same data row | CSV sharing mode or a single row | sharing mode "all threads" with enough rows |

## The load generator struggles

| Symptom | Likely cause | Fix |
|---|---|---|
| `java.lang.OutOfMemoryError: Java heap space` | heap too small, a listener keeping results, response bodies saved | raise heap (`JVM_ARGS="-Xms2g -Xmx2g"`); remove listeners; do not save response data |
| `OutOfMemoryError: unable to create native thread` | OS thread or process limit | raise `ulimit -u`; fewer threads per generator |
| `BindException: Address already in use` / `Cannot assign requested address` | ephemeral ports exhausted | keep-alive on; widen `ip_local_port_range` (user decision); more generators |
| `Too many open files` | descriptor limit | raise `ulimit -n` for the session |
| Generator CPU above 80% | script too heavy: regex on large bodies, BeanShell, too many assertions, embedded resources | simplify; use JSR223 Groovy with caching; distribute |
| Response times in JMeter far above server-side timings | generator or network saturation | split the load over two generators and compare |

A run in which the generator was the limit is invalid above that point. Say so and repeat it.

## Results and dashboard

| Symptom | Likely cause | Fix |
|---|---|---|
| Dashboard generation fails (`Consumer failed`, timestamp parse errors) | JTL not CSV, missing header, mixed formats, or a non-millisecond timestamp format | the run script forces CSV with header and `timestamp_format=ms`; regenerate with `jmeter -g results.jtl -o <new dir>` |
| Analyzer says the JTL is XML or has no header | results saved with other settings | re-run through `run-jmeter.sh`, or set the save-service properties it uses |
| Transactions and requests seem double-counted | Transaction Controller rows summed with their children | the analyzer separates them; in other tools filter by label |
| Analyzer and dashboard percentiles differ slightly | different estimators (nearest-rank versus interpolated) | expected; name the source next to each figure |
| Dashboard shows a different sample count | it counts transaction rows as samples | compare like with like |
| JTL is very large | long soak at high rate | expected (roughly 150-250 bytes per sample); check disk space before the run |

## Debugging method

1. Reproduce with one user (`--smoke`). Never debug at load.
2. Read `jmeter.log` top to bottom for the first ERROR; later errors are often consequences.
3. Compare one failing request with a working `curl` for the same call: URL, headers, body.
4. For deeper inspection the user can open the plan in the JMeter GUI with a View Results Tree on
   1 thread, then remove the listener again. GUI mode is for debugging only.
5. Change one thing, smoke again, and validate with `validate-jmeter.sh` before any load run.
