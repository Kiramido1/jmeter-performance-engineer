# JMeter fundamentals for writing and reviewing plans

Target: Apache JMeter 5.6.x (latest release 5.6.3, Java 8+; Java 17 or 21 recommended). Native
components only unless a plugin is justified.

## Contents

1. JMX file structure
2. Scoping and execution order
3. Properties, variables, functions
4. Element reference with XML
5. CLI
6. Load-generator hygiene
7. Review checklist

## 1. JMX file structure

A `.jmx` is XML. Every test element is immediately followed by a `<hashTree>` holding its children
(`<hashTree/>` when it has none). Getting this pairing wrong is the most common reason a
hand-written plan fails to load.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
  <hashTree>
    <TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="..."> ... </TestPlan>
    <hashTree>
      <ConfigTestElement .../> <hashTree/>            <!-- plan-level config -->
      <ThreadGroup ...> ... </ThreadGroup>
      <hashTree>
        <HTTPSamplerProxy ...> ... </HTTPSamplerProxy>
        <hashTree>
          <ResponseAssertion ...> ... </ResponseAssertion> <hashTree/>
        </hashTree>
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>
```

Rules: `testclass` must be the real class short name; `guiclass` should match (needed to open the
plan in the GUI); `enabled="false"` disables an element and its subtree; XML-escape `&`, `<`, `>` in
values. Start from `examples/sample-api-test.jmx` and edit, then run `scripts/validate-jmeter.sh`.

## 2. Scoping and execution order

- **Config elements, header/cookie managers, timers, assertions, pre/post-processors and listeners
  apply to every sampler at their level and below.** A timer placed in a thread group delays every
  sampler in it. To apply something to one sampler, make it that sampler's child.
- All timers in scope of a sampler run before it and their delays add up.
- Several Header Managers in scope are merged; the closest one wins on a name clash.
- Order per sampler: config elements, pre-processors, timers, sampler, post-processors, assertions,
  listeners. Post-processors run before assertions, so an assertion can check an extracted variable.
- Controllers decide which samplers run: Once Only (first iteration of each thread), Throughput
  (percentage of iterations), If, While, Loop, Random, Transaction (groups samplers into one
  measured unit).
- User Defined Variables are evaluated once at test start, wherever they sit in the tree. Do not use
  them for per-request values.

## 3. Properties, variables, functions

| | Scope | Set by | Read with |
|---|---|---|---|
| Property | whole JVM, all threads | `-Jname=value`, `-q file.properties`, `user.properties` | `${__P(name,default)}` |
| Variable | one thread | CSV Data Set, extractors, UDV, `vars.put` | `${name}` |

Externalise everything tunable as a property with a safe default (`1` thread, short duration,
localhost): `${__P(THREADS,1)}`. Properties used by this skill:

```text
PROTOCOL HOST PORT BASE_PATH      split from BASE_URL by run-jmeter.sh
THREADS RAMP_UP DURATION          DURATION = steady-state seconds after ramp-up
TARGET_RPS                        rate cap, requests/second, whole thread group
CONNECT_TIMEOUT RESPONSE_TIMEOUT  milliseconds
DATA_FILE                         CSV path (made absolute by run-jmeter.sh)
THINK_TIME_MS THINK_TIME_JITTER_MS WRITE_PERCENT MAX_ELAPSED_MS
```

Handy native functions: `${__P()}`, `${__intSum(a,b)}`, `${__Random(lo,hi)}`, `${__UUID()}`,
`${__time()}`, `${__threadNum}`, `${__jexl3(expr)}`, `${__groovy(expr)}`,
`${__RandomString(len,chars)}`, `${__urlencode(text)}`. A comma inside a function argument must be
escaped as `\,`. Numeric fields that contain a function must be saved as `stringProp`.

## 4. Element reference with XML

Complete, working versions of all of these are in `examples/sample-api-test.jmx`.

**Thread Group** (closed model, duration-bound):

```xml
<ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="API users" enabled="true">
  <stringProp name="ThreadGroup.num_threads">${__P(THREADS,1)}</stringProp>
  <stringProp name="ThreadGroup.ramp_time">${__P(RAMP_UP,1)}</stringProp>
  <boolProp name="ThreadGroup.same_user_on_next_iteration">true</boolProp>
  <boolProp name="ThreadGroup.scheduler">true</boolProp>
  <stringProp name="ThreadGroup.duration">${__intSum(${__P(RAMP_UP,1)},${__P(DURATION,30)})}</stringProp>
  <stringProp name="ThreadGroup.delay">0</stringProp>
  <stringProp name="ThreadGroup.on_sample_error">startnextloop</stringProp>
  <elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController">
    <boolProp name="LoopController.continue_forever">false</boolProp>
    <intProp name="LoopController.loops">-1</intProp>
  </elementProp>
</ThreadGroup>
```

Loops `-1` with the scheduler on means "run until the duration ends". Loops `-1` without a scheduler
never ends. `on_sample_error`: `continue`, `startnextloop`, `stopthread`, `stoptest`, `stoptestnow`.
`startnextloop` avoids running the rest of a journey on broken state. `ThreadGroup.delay` is the
start delay in seconds (used for spike and step shapes with several groups).
`setUp Thread Group` / `tearDown Thread Group` (`SetupThreadGroup`, `PostThreadGroup`) run before and
after the others: use them for data seeding and cleanup.

**HTTP Request Defaults** carry host, port, protocol and timeouts once; samplers leave those empty:

```xml
<ConfigTestElement guiclass="HttpDefaultsGui" testclass="ConfigTestElement" testname="HTTP Request Defaults" enabled="true">
  <stringProp name="HTTPSampler.domain">${__P(HOST,localhost)}</stringProp>
  <stringProp name="HTTPSampler.port">${__P(PORT,8080)}</stringProp>
  <stringProp name="HTTPSampler.protocol">${__P(PROTOCOL,http)}</stringProp>
  <stringProp name="HTTPSampler.connect_timeout">${__P(CONNECT_TIMEOUT,5000)}</stringProp>
  <stringProp name="HTTPSampler.response_timeout">${__P(RESPONSE_TIMEOUT,30000)}</stringProp>
  <stringProp name="HTTPSampler.implementation">HttpClient4</stringProp>
  <elementProp name="HTTPsampler.Arguments" elementType="Arguments"><collectionProp name="Arguments.arguments"/></elementProp>
</ConfigTestElement>
```

Timeouts are mandatory: without them a hung server blocks threads indefinitely and the test never
ends. Defaults have no base-path field, so prefix sampler paths with `${__P(BASE_PATH,)}`.

**HTTP Request** with JSON body (`postBodyRaw` true and one unnamed argument holding the body):

```xml
<HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="POST /orders" enabled="true">
  <stringProp name="HTTPSampler.path">${__P(BASE_PATH,)}/orders</stringProp>
  <stringProp name="HTTPSampler.method">POST</stringProp>
  <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
  <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
  <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
  <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
    <collectionProp name="Arguments.arguments">
      <elementProp name="" elementType="HTTPArgument">
        <boolProp name="HTTPArgument.always_encode">false</boolProp>
        <stringProp name="Argument.value">{"productId":${PRODUCT_ID},"quantity":1}</stringProp>
        <stringProp name="Argument.metadata">=</stringProp>
      </elementProp>
    </collectionProp>
  </elementProp>
</HTTPSamplerProxy>
```

Query or form parameters: `postBodyRaw` false and one named `HTTPArgument` per parameter
(`Argument.name`, `Argument.value`, `HTTPArgument.use_equals` true, `always_encode` true for values
that need URL encoding). Name samplers `METHOD /path/{id}` with the placeholder, never the resolved
id, or every id becomes its own row in the results.

**Header Manager**: `HeaderManager` with a `collectionProp name="HeaderManager.headers"` of
`elementProp elementType="Header"` entries (`Header.name`, `Header.value`).

**Cookie Manager** (`CookieManager`): needed for cookie sessions; one cookie jar per thread.
`clearEachIteration` true makes each iteration a new visitor. **Cache Manager** (`CacheManager`,
guiclass `CacheManagerGui`, `useExpires` true): imitates browser caching with conditional requests;
use it for web apps, rarely for APIs.

**CSV Data Set Config**:

```xml
<CSVDataSet guiclass="TestBeanGUI" testclass="CSVDataSet" testname="CSV test accounts" enabled="true">
  <stringProp name="filename">${__P(DATA_FILE,users.csv)}</stringProp>
  <stringProp name="fileEncoding">UTF-8</stringProp>
  <stringProp name="variableNames">USERNAME,PASSWORD</stringProp>
  <boolProp name="ignoreFirstLine">true</boolProp>
  <stringProp name="delimiter">,</stringProp>
  <boolProp name="quotedData">false</boolProp>
  <boolProp name="recycle">true</boolProp>
  <boolProp name="stopThread">false</boolProp>
  <stringProp name="shareMode">shareMode.all</stringProp>
</CSVDataSet>
```

One line is read per thread per iteration, and `shareMode.all` hands the lines out across all
threads in turn. A CSV Data Set is a config element, so a controller such as Once Only cannot
restrict when it reads. With `recycle` true and `same_user_on_next_iteration` plus a Once Only
login, each thread logs in with the row it read on its first iteration and keeps that session, which
is what the sample plan does; make sure rows >= threads so no two users share an account. To
guarantee a row is never reused, set `recycle` false and `stopThread` true.

**Extractors** (post-processors, children of the sampler whose response they read):

```xml
<JSONPostProcessor guiclass="JSONPostProcessorGui" testclass="JSONPostProcessor" testname="Extract ORDER_ID" enabled="true">
  <stringProp name="JSONPostProcessor.referenceNames">ORDER_ID</stringProp>
  <stringProp name="JSONPostProcessor.jsonPathExprs">$.orderId</stringProp>
  <stringProp name="JSONPostProcessor.match_numbers">1</stringProp>   <!-- 0 = random, -1 = all (ORDER_ID_1..n) -->
  <stringProp name="JSONPostProcessor.defaultValues">NOT_FOUND</stringProp>
</JSONPostProcessor>

<RegexExtractor guiclass="RegexExtractorGui" testclass="RegexExtractor" testname="Extract CSRF" enabled="true">
  <stringProp name="RegexExtractor.useHeaders">false</stringProp>      <!-- true = response headers -->
  <stringProp name="RegexExtractor.refname">CSRF_TOKEN</stringProp>
  <stringProp name="RegexExtractor.regex">name="csrf" value="([^"]+)"</stringProp>
  <stringProp name="RegexExtractor.template">$1$</stringProp>
  <stringProp name="RegexExtractor.default">NOT_FOUND</stringProp>
  <stringProp name="RegexExtractor.match_number">1</stringProp>
</RegexExtractor>
```

Always set a default such as `NOT_FOUND` and assert on it; otherwise a failed extraction silently
reuses the previous value. Prefer JSON Extractor for JSON, Boundary Extractor for simple delimiters
(fastest), Regex for headers and HTML fragments.

**Assertions**:

```xml
<ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="Status is 200" enabled="true">
  <collectionProp name="Asserion.test_strings"><stringProp name="49586">200</stringProp></collectionProp>
  <stringProp name="Assertion.test_field">Assertion.response_code</stringProp>
  <boolProp name="Assertion.assume_success">false</boolProp>
  <intProp name="Assertion.test_type">8</intProp>
</ResponseAssertion>
```

`Asserion.test_strings` is spelled that way in JMeter. `test_type`: 1 matches (regex), 2 contains
(regex), 8 equals, 16 substring; add 4 for "not" (12 = not equals), add 32 for "or".
`test_field`: `Assertion.response_code`, `Assertion.response_data`, `Assertion.response_headers`,
`Assertion.response_message`. To accept a 4xx as success (negative tests) set `assume_success` true.
To assert on a variable add `Assertion.scope` = `variable` and `Scope.variable` = name.

JSON Assertion (`JSONPathAssertion`): `JSON_PATH`, `EXPECTED_VALUE`, `JSONVALIDATION` (compare the
value), `ISREGEX`, `EXPECT_NULL`, `INVERT` (path must be absent, for GraphQL `$.errors`).

Duration Assertion (`DurationAssertion`, `DurationAssertion.duration` in ms) fails samples slower
than a limit. Use it as a hard ceiling only: SLA evaluation belongs in the analysis of percentiles,
and turning slow responses into errors blurs the error rate.

Keep assertions cheap: status plus one field. Avoid XPath/HTML parsing and large regexes on big
bodies at high load.

**Timers**:

```xml
<UniformRandomTimer guiclass="UniformRandomTimerGui" testclass="UniformRandomTimer" testname="Think time" enabled="true">
  <stringProp name="ConstantTimer.delay">${__P(THINK_TIME_MS,1000)}</stringProp>   <!-- fixed part -->
  <stringProp name="RandomTimer.range">${__P(THINK_TIME_JITTER_MS,500)}</stringProp> <!-- + random 0..range -->
</UniformRandomTimer>

<ConstantThroughputTimer guiclass="TestBeanGUI" testclass="ConstantThroughputTimer" testname="Rate cap" enabled="true">
  <intProp name="calcMode">2</intProp>   <!-- 0 this thread, 1 all active threads, 2 all active threads in current thread group -->
  <stringProp name="throughput">${__jexl3(${__P(TARGET_RPS,0)} &gt; 0 ? ${__P(TARGET_RPS,0)} * 60.0 : 6000000.0)}</stringProp>
</ConstantThroughputTimer>
```

The Constant Throughput Timer works in samples per **minute** and can only delay. It never makes
threads faster, so the target needs enough threads. A throughput of 0 would stall the threads, which
is why the expression above substitutes a very large value when `TARGET_RPS` is 0. Alternatives:
Precise Throughput Timer (Poisson arrivals), Open Model Thread Group (true arrival-rate model).
A timer placed as a child of a sampler applies to that sampler only: that is how think time is
attached between steps.

**Controllers**:

```xml
<TransactionController guiclass="TransactionControllerGui" testclass="TransactionController" testname="TX01 Browse products" enabled="true">
  <boolProp name="TransactionController.parent">false</boolProp>          <!-- true: only the parent sample is recorded -->
  <boolProp name="TransactionController.includeTimers">false</boolProp>   <!-- keep think time out of the timing -->
</TransactionController>

<ThroughputController guiclass="ThroughputControllerGui" testclass="ThroughputController" testname="10% of iterations" enabled="true">
  <intProp name="ThroughputController.style">1</intProp>                   <!-- 1 = percent executions, 0 = total executions -->
  <boolProp name="ThroughputController.perThread">false</boolProp>
  <intProp name="ThroughputController.maxThroughput">1</intProp>
  <stringProp name="ThroughputController.percentThroughput">${__P(WRITE_PERCENT,10)}</stringProp>
</ThroughputController>

<OnceOnlyController guiclass="OnceOnlyControllerGui" testclass="OnceOnlyController" testname="Login once" enabled="true"/>
<GenericController guiclass="LogicControllerGui" testclass="GenericController" testname="Group" enabled="true"/>

<IfController guiclass="IfControllerPanel" testclass="IfController" testname="If token expired" enabled="true">
  <stringProp name="IfController.condition">${__jexl3(${__time()} &gt; ${TOKEN_EXPIRES_AT})}</stringProp>
  <boolProp name="IfController.evaluateAll">false</boolProp>
  <boolProp name="IfController.useExpression">true</boolProp>
</IfController>
```

Despite its name the Throughput Controller does not control throughput; it controls how often its
children execute. Name transactions with a prefix (`TX01 ...`) so they sort together and are easy to
tell from requests.

**Result Status Action Handler** (`ResultAction`, `OnError.action`: 0 continue, 1 stop thread,
2 stop test, 3 stop test now, 4 start next loop) as a child of a sampler: used under login so a user
that cannot authenticate stops instead of flooding the API with 401s.

**JSR223 elements** (Groovy only; never BeanShell): tick "cache compiled script" (`cacheKey` true),
and read values with `vars.get("X")` / `props.get("X")` inside the script. Embedding `${X}` in the
script text defeats the compilation cache and can inject data into code.

**Backend Listener** (`BackendListener` with `InfluxdbBackendListenerClient` or
`GraphiteBackendListenerClient`): live metrics to InfluxDB/Grafana. Add it only when the user has
that backend running and reachable from the load generator; it is the one listener worth having in
a load run.

**Listeners**: none of the GUI listeners (View Results Tree, Aggregate Report, Summary Report,
graphs) may be enabled in a load run; they hold results in memory and slow the generator. Results
come from `-l results.jtl`. A View Results Tree may be used in the GUI on 1 thread while debugging,
then removed.

## 5. CLI

```bash
jmeter -n -t plan.jmx -l results.jtl -j jmeter.log                 # run
jmeter -n -t plan.jmx -l results.jtl -j jmeter.log -e -o report/   # run + HTML dashboard
jmeter -g results.jtl -o report/                                   # dashboard from an existing JTL
```

| Flag | Meaning |
|---|---|
| `-n` | non-GUI (CLI) mode; mandatory for load |
| `-t` | test plan |
| `-l` | results file (JTL); must not already exist with old data |
| `-j` | JMeter run log |
| `-e` / `-o` | generate dashboard after the run / into this folder (must be empty or absent) |
| `-q` | additional properties file (repeatable) |
| `-J name=value` | define a JMeter property |
| `-G name=value` | define a property on remote servers (distributed mode) |
| `-p` | alternative `jmeter.properties` |
| `-f` | force-delete existing results/report. **Do not use**: it destroys earlier evidence |

`scripts/run-jmeter.sh` wraps this: derives `PROTOCOL/HOST/PORT/BASE_PATH` from `BASE_URL`, forces
CSV output with the columns the analysis needs, enforces caps, isolates secrets, and refuses to
reuse a run id. Stopping a CLI run: `bin/shutdown.sh` (graceful: threads finish their current
sample) or `bin/stoptest.sh` (abrupt). They send `Shutdown` / `StopTestNow` over UDP to the port
set by `jmeterengine.nongui.port` (default 4445). Ctrl-C on `run-jmeter.sh` does the graceful
variant.

Values passed with `-J` appear in the process list and in `jmeter.log`, so never pass secrets that
way. `run-jmeter.sh` writes them to a private temporary properties file passed with `-q` and
deletes it afterwards.

## 6. Load-generator hygiene

- Heap: `JVM_ARGS="-Xms1g -Xmx1g"` or `HEAP` env var before starting; raise it for thousands of
  threads or large responses. An `OutOfMemoryError` in `jmeter.log` invalidates the run.
- Watch generator CPU (keep below about 70%), memory and network during the run. A saturated
  generator produces high response times that the server never caused.
- Do not co-locate the generator with the system under test unless the user accepts the distortion.
- File descriptors and ports: for many connections check `ulimit -n`; errors like "Address already
  in use" / "Cannot assign requested address" mean the generator ran out of ephemeral ports (keep
  keep-alive on, widen the port range, or add generators).
- Do not save response data in the JTL for load runs (the defaults used by `run-jmeter.sh` do not).
- Thousands of threads on one machine: prefer more generators (distributed mode, `-r`/`-R`) or an
  arrival-rate design. Distributed runs multiply the load by the number of servers: `THREADS` is per
  server. Adjust caps accordingly and say so.
- Network position matters: testing over a VPN or from another region measures that path too.

## 7. Review checklist for a plan

- [ ] One Test Plan, at least one Thread Group, functional mode off
- [ ] Threads, ramp-up, duration, rate, host, timeouts, data file all from properties with safe defaults
- [ ] Scheduler on with a duration (or finite loops)
- [ ] HTTP Request Defaults with connect and response timeouts
- [ ] No hardcoded hosts, credentials, tokens or environment-specific ids
- [ ] Every request has a status assertion and, where it matters, a body assertion
- [ ] Every extractor has a default and something fails when it is hit
- [ ] Think time and/or a rate cap present; nothing loops unthrottled by accident
- [ ] Write operations are deliberate, proportioned, uniquely parameterised
- [ ] Sampler names stable (placeholders, no ids); transactions named `TXnn ...`
- [ ] No GUI listeners, no Debug Samplers, no BeanShell, no undeclared plugins
- [ ] `scripts/validate-jmeter.sh` passes
