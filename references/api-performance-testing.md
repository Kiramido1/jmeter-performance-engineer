# API discovery and API performance testing

## Discovery sources, in priority order

1. **OpenAPI / Swagger** (`openapi.{json,yaml}`, `swagger.json`, `/v3/api-docs`, `/swagger.json`).
   Fetching a spec URL is a request to the target: do it only after authorization, and prefer a
   file in the repository.
2. **Postman collections** (`*.postman_collection.json`, plus `*.postman_environment.json` for
   variable names; ignore the secret values in them).
3. **API documentation** (README, docs site, wiki).
4. **Existing tests** (integration tests, other load scripts): good source of realistic payloads
   and of the order of calls.
5. **Routes and source**, when the user allows reading the code: route tables, controllers,
   validation schemas. Read only; never modify.
6. **Sample curl requests and responses** from the user.

Useful extraction commands (read-only):

```bash
# OpenAPI: list operations
jq -r '.paths | to_entries[] | .key as $p | .value | to_entries[]
       | select(.key|test("get|post|put|patch|delete")) | "\(.key|ascii_upcase) \($p)  \(.value.summary // "")"' openapi.json
# OpenAPI: security schemes
jq '.components.securitySchemes' openapi.json
# Postman: requests in order
jq -r '.. | objects | select(has("request")) | "\(.request.method) \(.request.url.raw // .request.url)"' collection.json
```

For YAML specs use `python3 -c "import yaml,json,sys; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))" spec.yaml | jq ...`
when PyYAML is available, otherwise read the file directly.

## Endpoint inventory

Record one row per operation that is in scope or deliberately excluded:

| Method | Endpoint | Purpose | Auth | Required params | Body | Expected response | Depends on | Side effects | Priority |
|---|---|---|---|---|---|---|---|---|---|
| POST | /auth/login | obtain token | none | - | username, password | 200 + `token` | test account | session created | High (setup) |
| GET | /products | list catalogue | bearer | page, size | - | 200 + `items[]` | login | none | High |
| POST | /orders | place order | bearer | - | productId, quantity | 201 + `orderId` | login, product id | **creates order; may e-mail** | High |
| POST | /payments | charge card | bearer | - | ... | 200 | order | **charges money** | Excluded |

Priority is business criticality multiplied by traffic share. An endpoint that is rarely called and
not critical does not belong in a load test just because it exists.

## Side-effect classification

Decide per endpoint before it goes into any plan, and confirm the classification with the user:

| Class | Examples | Rule |
|---|---|---|
| Safe read | GET lists, details, search | include freely |
| Reversible write | create/update a test entity that can be deleted | include with volume estimate and cleanup |
| Irreversible write | audit records, sequence consumption, published events | include only with explicit agreement |
| External effect | e-mail, SMS, push, webhooks, payment providers, third-party APIs | exclude, or confirm a sandbox/stub is active in this environment |
| Destructive | DELETE on shared data, bulk operations, admin endpoints | exclude by default |
| Account lifecycle | registration, password reset, lockout after failed logins | handle with care: lockouts and rate limits can block the whole test |

Also ask about rate limiters, WAFs and bot protection in front of the API: they will turn a load
test into a test of the limiter (HTTP 429/403). Either get the load generator allow-listed or make
the limiter an explicit part of the scope.

## From inventory to journeys

A journey is the ordered set of calls one user makes, with the data flowing between them:

```text
Login --token--> Get profile --> List products --productId--> Create order --orderId--> Order status
```

For each journey capture: share of users or traffic, calls in order, which values are extracted and
reused (correlation), think time between steps, and what data it creates. Implement each journey as
a Transaction Controller so the report shows business-level timings as well as request-level ones.

Do not test endpoints in isolation when they are only ever called in sequence: caches, sessions and
data dependencies change their behaviour. Do test an endpoint in isolation when the objective is to
characterise that one endpoint (for example a search API).

## REST specifics

- Send the headers real clients send: `Accept`, `Content-Type`, `Accept-Encoding: gzip` when clients
  use compression (it changes CPU and bytes on the wire).
- Assert on status **and** on a body field. An API that returns 200 with `{"error": ...}` or an
  empty list under load would otherwise count as success.
- Parameterise ids, search terms and page numbers; identical requests measure the cache.
- Pagination: use realistic page sizes; a default `size=1000` is a different test.
- Idempotency keys and unique fields (order reference, e-mail): generate with
  `${__UUID()}` or `${__threadNum}-${__time()}`.
- Expect and classify 429 and 503 separately from other errors; they usually mean protection kicked
  in rather than a defect.
- Keep-alive on (default) unless real clients open a connection per request.

## GraphQL specifics

- Usually one endpoint (`POST /graphql`); name each sampler after the operation, never after the URL,
  so results separate by operation.
- Body is JSON: `{"operationName": "...", "query": "...", "variables": {...}}`. JMeter's HTTP
  sampler has a GraphQL mode; raw JSON body works on every version.
- GraphQL returns HTTP 200 for most failures. Assert that `$.errors` is absent (JSON Assertion with
  "Invert") and that `$.data.<field>` exists.
- Query cost varies enormously with selection depth; test the real queries from the client apps.

## Browser-based applications

JMeter is a protocol-level tool. It does not run JavaScript, render pages or execute what the
browser does after a response arrives. Consequences to tell the user:

- It measures server response and network time, not page-load or interaction time as a user sees it.
- XHR/fetch calls made by front-end code are not triggered automatically; they must be scripted as
  explicit requests (identify them from the network tab, a HAR file, or the API spec).
- Static assets: enable "Retrieve all embedded resources" with a parallel pool only if the test
  should load the CDN/static tier; usually it should not.
- For front-end timing, complement with a browser tool (Lighthouse, Playwright) on a few users while
  JMeter supplies the background load.
- Use HTTP Cookie Manager and HTTP Cache Manager to imitate browser session and caching behaviour.

## Microservices

- Test through the same entry point real traffic uses (gateway) for end-to-end numbers; test a
  single service directly only to characterise that service, with its dependencies either real and
  authorized or stubbed (and say which).
- A downstream dependency shared with other teams is part of the blast radius. Ask about it in the
  authorization step.
- Asynchronous flows (queue consumers, eventual consistency): the HTTP response time is only the
  enqueue time. Measure completion by polling a status endpoint with a bounded While Controller, or
  from server-side metrics, and report which was measured.
