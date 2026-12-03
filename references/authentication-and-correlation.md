# Authentication, secrets, test data and correlation

## Secrets: the rules

- Never ask the user to type a password, token, client secret or API key into the conversation.
  Ask for the *mechanism* and the *name* of the environment variable they will export.
- Never write a secret into a `.jmx`, a profile, a report, a log, or a `-J` argument (`-J` values
  show up in the process list and in `jmeter.log`).
- Reports and manifests mention secret names only.
- If a secret appears in the conversation or a file anyway, tell the user it should be rotated and
  do not copy it anywhere.

How a secret reaches JMeter with this skill:

```text
user's shell:   export API_TOKEN=...            (typed by the user, outside the chat)
profile:        SECRET_ENV_VARS=API_TOKEN       (name only)
run-jmeter.sh:  writes API_TOKEN=<value> to a 0600 temp file, passes it with -q, deletes it on exit
plan:           ${__P(API_TOKEN)}
```

Ask the user to set it without echoing, for example `read -rs API_TOKEN && export API_TOKEN`, or
from their secret manager (`export API_TOKEN="$(vault kv get -field=token ...)"`).

Test-account credentials in a CSV are data, kept in `performance-testing/data/` which is
git-ignored. The user creates that file; give them the header and the row count needed. Use
dedicated test accounts only, never real users' credentials.

## Mechanisms

### Static bearer token or API key

The simplest case; no login request in the test. Header Manager at plan or thread-group level:

```xml
<elementProp name="" elementType="Header">
  <stringProp name="Header.name">Authorization</stringProp>
  <stringProp name="Header.value">Bearer ${__P(API_TOKEN)}</stringProp>
</elementProp>
```

API key: header `X-API-Key: ${__P(API_KEY)}` (or the query parameter the API defines). Check the
token lifetime against the test duration, and remember that one token for all virtual users means
one identity: per-user rate limits and per-user caches behave unlike production.

### Login returning a JWT / session token (per virtual user)

Pattern used by `examples/sample-api-test.jmx`:

1. CSV Data Set supplies `USERNAME,PASSWORD`, one row per virtual user.
2. Once Only Controller: `POST /auth/login`, JSON Extractor to `AUTH_TOKEN` with default
   `NOT_FOUND`, assertions on status and token presence, Result Status Action Handler "stop thread"
   so a user who cannot log in stops.
3. Authenticated requests sit under a controller that has a Header Manager with
   `Authorization: Bearer ${AUTH_TOKEN}`. Keeping the header out of scope of the login request
   avoids sending a literal `${AUTH_TOKEN}`.

Decide deliberately whether login is part of the measured load. Logging in once per user matches
long sessions. If real users log in per visit, put the login inside the loop (and expect the
password-hashing cost to dominate CPU, which is a genuine finding).

### Token expiry and refresh (soak and long runs)

If the token lives for less than the test, refresh it. Store the expiry at login and re-login when
it is near:

```xml
<!-- child of the login sampler -->
<JSR223PostProcessor guiclass="TestBeanGUI" testclass="JSR223PostProcessor" testname="Remember token expiry" enabled="true">
  <stringProp name="scriptLanguage">groovy</stringProp>
  <stringProp name="cacheKey">true</stringProp>
  <stringProp name="script">def ttl = (vars.get("EXPIRES_IN") ?: "3600") as long
vars.put("TOKEN_EXPIRES_AT", String.valueOf(System.currentTimeMillis() + (ttl - 60) * 1000))</stringProp>
</JSR223PostProcessor>
```

Then replace the Once Only Controller with an If Controller around the login. Initialise both
variables in User Defined Variables (`AUTH_TOKEN=NOT_FOUND`, `TOKEN_EXPIRES_AT=0`) so the first
iteration logs in, and use this condition with "interpret condition as variable expression" on:

```text
${__jexl3(${__time()} > ${TOKEN_EXPIRES_AT})}
```

Extract `EXPIRES_IN` from the login response with a
second JSON Extractor (`$.expiresIn`, default `3600`). When the API has a refresh-token endpoint,
call that inside the If Controller instead of logging in again.

### OAuth2

- **Client credentials** (machine to machine): one `POST` to the token endpoint, form-encoded
  `grant_type=client_credentials`, `client_id`, `client_secret` (from `${__P(CLIENT_ID)}` and
  `${__P(CLIENT_SECRET)}`, the latter via `SECRET_ENV_VARS`), optional `scope`. Extract
  `$.access_token` and `$.expires_in`. To share one token across all threads, fetch it in a setUp
  Thread Group and publish it with `props.put("ACCESS_TOKEN", vars.get("ACCESS_TOKEN"))` in a JSR223
  PostProcessor, then use `${__P(ACCESS_TOKEN)}`.
- **Password grant** (legacy): like a login request per user, against the token endpoint.
- **Authorization code / PKCE** (browser redirects, consent screens): scripting the identity
  provider's login pages is brittle and load-tests the IdP, which is usually out of scope and often
  not yours to test. Preferred: ask for a test-only token-issuing path (client credentials, a
  long-lived test token, or a pre-generated token CSV). Script the redirect flow only when the IdP is
  explicitly in scope and authorized.
- The identity provider is a separate system. Confirm it is authorized and can take the login rate,
  or keep logins rare (once per user, staggered by the ramp-up).

### Cookie sessions and CSRF

- Add an HTTP Cookie Manager; each thread then keeps its own cookies automatically.
- Form login: `POST` with form parameters, `follow_redirects` true. Assert on something only a
  logged-in page contains, since a failed login often returns 200 with the login form again.
- CSRF tokens: extract from the form page or a cookie before each state-changing request (Regex
  or Boundary Extractor; or `${COOKIE_XSRF-TOKEN}` after setting
  `CookieManager.save.cookies=true`), and send it back in the header or field the app expects.

### Basic and mutual TLS

- Basic auth: HTTP Authorization Manager with username/password from variables or properties, or an
  `Authorization: Basic ${__base64Encode(${USERNAME}:${PASSWORD})}` header.
- Client certificates: keystore configured through system properties
  (`javax.net.ssl.keyStore`, `javax.net.ssl.keyStorePassword`) supplied by the user in their
  environment, never committed.

## Correlation

Correlation is carrying a dynamic value from one response into later requests: tokens, ids, CSRF
values, ETags, pagination cursors. A value that changes per session or per run and is replayed
literally is the usual reason a script works once and fails under load.

Procedure:

1. List every dynamic value in the journey: where it first appears (which response, which field or
   header) and where it is used.
2. Add an extractor as a child of the sampler that returns it. JSON Extractor for JSON bodies,
   Regex Extractor with "response headers" for headers such as `Location`, Boundary Extractor for
   simple delimited text.
3. Always set a default (`NOT_FOUND`) and make the miss visible: an assertion on the variable, or a
   JSON Assertion on the same path. Combined with `startnextloop`, a miss ends the iteration cleanly
   instead of sending `/orders/NOT_FOUND`.
4. Reference it as `${NAME}` in paths, bodies and headers of later requests.
5. Verify in the smoke run: zero errors, and the per-request sample counts show the dependent
   requests ran.

Useful details:

- Match number: `1` first match, `0` random match (spreads users across items), `-1` all
  (`NAME_1..NAME_n`, count in `NAME_matchNr`); iterate with a ForEach Controller.
- JSON path examples: `$.token`, `$.items[*].id`, `$.items[?(@.stock > 0)].id`,
  `$.data.user.id`.
- Header example: regex `Location: .*/orders/(\d+)` with "response headers" selected.
- Variables are per thread. To pass a value between thread groups use a property
  (`props.put` / `${__P()}`) and be aware it is then shared by all threads.
- Do not correlate what is constant (API version, static ids); do parameterise what should vary
  (search terms, product ids) from CSV or random functions.

## Test data with CSV

- Header row + `ignoreFirstLine` true + explicit `variableNames` keeps the plan readable.
- Rows needed: at least the number of threads when one account cannot hold several sessions, or
  when per-user state (cart, rate limit, lockout) would otherwise collide.
- Distributed runs: each generator needs its own slice of the file, or accounts collide.
- Unique values per request: `${__UUID()}`, `${__threadNum}-${__time()}`, a Counter element.
- Realistic distribution: not every user should read the same record. Use id ranges or CSVs
  exported from the environment (non-sensitive ids only).
- Personal data: do not export real customer data into test CSVs without the user's explicit
  decision; prefer synthetic records.

## Dependencies and cleanup

- Order requests so each has what it needs; use setUp Thread Groups to seed data that the measured
  journey consumes (and keep setUp out of the measured numbers by filtering its labels).
- Tag created data so it can be found afterwards (a `perf-` prefix in a reference field).
- Agree on cleanup before the run: tearDown Thread Group, a database reset, or an API cleanup
  script the user runs. Record in the report what was created and what was removed.
