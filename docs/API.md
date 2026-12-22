# API

Interactive documentation: `/api/docs` (OpenAPI schema: `/api/openapi.json`), on the API host or through the web application's proxy. All paths below start with `/api/v1`.

## Sign in

```bash
TOKEN=$(curl -s $API/api/v1/auth/token -H 'content-type: application/json' \
  -d '{"email":"analyst@zippto.example","password":"..."}' | jq -r .access_token)
curl -s -H "Authorization: Bearer $TOKEN" "$API/api/v1/dashboard/kpis?city=Mumbai&period=night"
```

Browsers use `/auth/login`, which sets a cookie. With the cookie, requests that change something also need the header `X-Requested-With`.

## Responses

* Analytics results have the form `{"analysis": "...", "data": ...}`.
* Errors have the form `{"error": {"code": "...", "message": "...", "details": {}}}`.

| Status | Meaning |
|---|---|
| 401 | Not signed in, or the session has ended |
| 403 | The role does not include this area |
| 404 | Unknown city, store, week, report and so on |
| 409 | Conflict, for example a pipeline run already in progress |
| 422 | Invalid input, or SQL that is not allowed |
| 429 | Too many failed sign-ins |
| 503 | The warehouse is not built yet or is being replaced |

## Dashboard (area: overview)

All take the same filters: `city`, `store`, `week`, `cohort` (repeatable), `date_from`, `date_to`, `period` (`night`, `day`), `hour_from`, `hour_to`, `group` (`free_delivery`, `control`).

| Endpoint | Returns |
|---|---|
| `GET /dashboard/options` | Values for each filter |
| `GET /dashboard/kpis` | KPIs with numerator, denominator and the previous period |
| `GET /dashboard/breakdown?by=city&by=week` | All metrics by one or two of `city`, `store`, `week`, `day`, `hour`, `period`, `group` |
| `GET /dashboard/heatmap?rows=store&columns=week&metric=margin_per_order` | Grid |
| `GET /dashboard/orders?limit=25&offset=0&sort=gmv` | Single orders |
| `GET /dashboard/export?dataset=orders` | CSV, at most 50,000 orders |

**Night store cost under filters.** City, store, date and week select whole store-nights, so their full cost counts, also for nights without orders. Hour, group and cohort cut through a night. Then only the selected orders' share counts. The field `cost_basis` says which applies.

## Other endpoints

| Area | Endpoints |
|---|---|
| overview | `GET /insights/detected`, `/insights/anomalies`, `/analytics/orders/{dimension}` |
| finance | `GET /analytics/insights`, `/analytics/unit-economics/*`, `/analytics/scenarios/*`; `POST /analytics/scenarios/simulate`, `/scenarios/compare` |
| experiment | `GET /analytics/experiment/validation`, `/results`, `/novelty` |
| customers | `GET /analytics/customers/*` |
| forecast | `GET /analytics/forecast`, `/analytics/forecast/evaluation` |
| assistant | `GET /assistant/status`, `POST /assistant/ask` |
| reports | `GET /reports`, `/reports/executive-summary`, `/reports/{key}`, `/reports/{key}/download?format=pdf`; `/schedules` |
| reports or data | `GET /analytics/questions[/{id}]` |
| data | `GET /sql/schema`, `/sql/examples`, `POST /sql/run`; `/data-quality/*`; `/pipeline/runs`, `POST /pipeline/runs` |
| admin | `GET`, `POST /users`, `PATCH /users/{id}` |
| admin or data | `GET /audit` |
| any signed-in user | `/auth/me`, `/auth/password`, `/views`, `/glossary`, `/freshness` |
