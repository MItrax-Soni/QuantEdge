# Deployment

QuantEdge deploys as three pieces:

- **PostgreSQL**
- **The API**: a FastAPI Docker image
- **The web app**: a Next.js standalone Docker image, or Vercel

The browser only talks to the web origin. The Next.js server forwards `/api/v1/*` to the API, so the session cookie is first-party and the API does not need to be public.

## Constraints to respect

| Constraint | Why |
|---|---|
| **Exactly one API instance**, one uvicorn worker | Background jobs (backtests, training, refreshes) run on an in-process thread pool, and the rate limiter is in-process. Several instances would each have their own jobs and limits |
| **Persistent disk** for `ARTIFACT_DIR` | Trained model files live there. Without a disk, the registry survives a redeploy but `predict` fails for models trained before it. Retraining fixes this |
| **~1–1.5 GB RAM** for the API | PyTorch, XGBoost and pandas while training. Smaller plans are OOM-killed during LSTM/TCN training |
| **Outbound HTTPS** to Yahoo Finance | Market data. Some cloud IP ranges are throttled by Yahoo, so watch `/health/data-providers` |
| `API_INTERNAL_URL` at **build time** for the web image | Next.js resolves rewrites during `next build` |

The `ENVIRONMENT=production` startup guard refuses to boot unless both of these hold:

- `JWT_SECRET` is at least 32 characters and not a placeholder.
- `COOKIE_SECURE=true`.

## Docker Compose (single host)

```bash
cp .env.example .env
# set: ENVIRONMENT=production, JWT_SECRET=<python -c "import secrets;print(secrets.token_urlsafe(48))">,
#      COOKIE_SECURE=true (only behind HTTPS), POSTGRES_PASSWORD=<strong>
docker compose up -d --build
```

- **Ports.** Defaults are web 3000, API 8010 and Postgres 5433, set by `WEB_PORT`, `API_PORT` and `POSTGRES_PORT`. In production, put a TLS-terminating reverse proxy (Caddy, nginx, Traefik) in front of **web only**, and do not publish the API or DB ports.
- **Volumes.** `pgdata` holds the database and `artifacts` holds model files. Back up `pgdata` with `pg_dump`.
- **Migrations.** The API container runs `alembic upgrade head` on every start.
- **Test database.** `infrastructure/postgres/init/01-test-db.sql` creates `quantedge_test` on first DB start. It is used only by `pytest` when `TEST_DATABASE_URL` is set.

## Render (Blueprint)

`render.yaml` defines everything. In the Render dashboard, choose **New → Blueprint** and select the repository.

| Resource | Type | Notes |
|---|---|---|
| `quantedge-db` | Managed PostgreSQL 17 | Private network only. Render's `postgresql://` URL is normalised to the psycopg 3 driver by the app |
| `quantedge-api` | Docker web service (`backend/`) | `standard` plan, 1 instance, 2 GB disk at `/data/artifacts`, health check `/api/v1/health`, `JWT_SECRET` generated |
| `quantedge-web` | Docker web service (`frontend/`) | `API_INTERNAL_URL` = the API's private `host:port`. Render passes env vars to Docker builds as build args |

After the first deploy:

1. Open the web URL and register. Then go to **Markets → Refresh** for each market. The first refresh downloads up to 12 years of history per instrument and takes several minutes.
2. Check **Settings → System health** and the provider popover in the header.
3. Optionally set `CORS_ORIGINS` on the API. This is only needed if a browser will call the API origin directly.

The API service can be private (a Render *private service*) if nothing else needs it. The web service reaches it over the private network.

## Vercel (web) + Render, Fly.io or Railway (API)

The front end can run on Vercel. The API needs a long-running container with a disk, so it cannot run as a serverless function.

1. Deploy the API and database as above, or on any Docker host. The API must be reachable over **HTTPS** from Vercel.
2. In Vercel, import the repository with **Root Directory** `frontend`. The framework (Next.js) is auto-detected.
3. Set the environment variable `API_INTERNAL_URL=https://<your-api-host>` for **Production** and **Preview**. Redeploy whenever it changes, because rewrites are baked in at build time.
4. On the API, set `COOKIE_SECURE=true`. `CORS_ORIGINS` is not needed for the proxied flow. Set it to the Vercel domain only if you call the API from the browser directly.

Cookies work because Vercel proxies `/api/v1/*` to the API. The `Set-Cookie` header arrives on the Vercel domain, so the session stays first-party.

## Production checklist

- [ ] `ENVIRONMENT=production`, a strong `JWT_SECRET`, `COOKIE_SECURE=true`, HTTPS everywhere.
- [ ] Strong database password. The DB is not reachable from the internet.
- [ ] One API instance, with a persistent disk on `ARTIFACT_DIR`.
- [ ] `EXPENSIVE_RATE_LIMIT_PER_MINUTE` suited to your audience.
- [ ] Database backups scheduled.
- [ ] Logs collected. The API logs one line per request with a request id; errors include it.
- [ ] The disclaimer is visible. By default, the full text is on the sign-in and register pages. Contextual notes appear on Overview, Backtest results, Model Lab, Forecasting and Portfolio, and paper-trading screens carry a *Simulation* label.
- [ ] Yahoo Finance's terms reviewed for your use. yfinance is unofficial and intended for personal and research use.

## Scaling beyond one instance

These are not implemented. They are the intended upgrade path.

1. Replace `app/jobs/runner.py` with a durable queue such as RQ, Arq or Celery with Redis, and run it as a separate worker. The `job_runs` table and the UI polling stay the same.
2. Move rate limiting to Redis, or to the reverse proxy.
3. Store model artifacts in object storage, such as S3 or R2, instead of a local disk.
4. After that, the API can run several instances behind a load balancer.
