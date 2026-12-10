# Internship Hunter AI

Private internship discovery, matching, and application tracking.

## Run locally

Set a strong, unique `POSTGRES_PASSWORD` in a local `.env` copied from `.env.example`, and set `OWNER_PASSWORD_HASH` using the output of `(cd backend && uv run python -m app.auth)`. Start the loopback-only Compose stack and open [the application](http://localhost:8080).

```sh
docker compose up --build -d --wait
```

For frontend development, use Node.js 24 and uv. Run `uv run uvicorn app.main:app --reload` in `backend/` and `npm ci && npm run dev` in `frontend/`.

## Verify changes

```sh
(cd backend && uv run python -m pytest -q && uv run ruff check)
(cd frontend && npm ci && npm run build)
docker compose config --quiet
```

For the full local dry-run check, install Chromium with `(cd frontend && npx playwright install chromium)` and run `./scripts/check-e2e.sh`. It creates and removes its own Compose stack and uses fresh synthetic data.
