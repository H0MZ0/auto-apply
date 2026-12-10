#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
umask 077
temp_dir=$(mktemp -d)
root=$PWD
project="internship-test-$$"
export E2E_ORIGIN="http://localhost:${E2E_PORT:-8098}"
export E2E_OWNER_PASSWORD
E2E_OWNER_PASSWORD=$(openssl rand -hex 24)
export APP_ORIGIN="$E2E_ORIGIN" AUTO_APPLY_ENABLED=false DRY_RUN=true
export GMAIL_CLIENT_ID='' GMAIL_CLIENT_SECRET='' GMAIL_OWNER_EMAIL='' CREDENTIAL_ENCRYPTION_KEY=''
export REMOTIVE_SEARCH_ENABLED=false APPROVED_RSS_FEEDS='' BACKUP_AGE_RECIPIENT=''
export OPENROUTER_API_KEY='' GEMINI_API_KEY='' LOCAL_INFERENCE_URL='' TELEGRAM_BOT_TOKEN=''
export POSTGRES_PASSWORD OWNER_PASSWORD_HASH
POSTGRES_PASSWORD=$(openssl rand -hex 32)
OWNER_PASSWORD_HASH=$(cd backend && uv run python -c 'import os; from app.auth import password_hash; print(password_hash(os.environ["E2E_OWNER_PASSWORD"]))')

cat > "$temp_dir/ports.yaml" <<YAML
services:
  web:
    ports: !override
      - "127.0.0.1:${E2E_PORT:-8098}:8080"
YAML
touch "$temp_dir/test.env"
compose() {
  docker compose --env-file "$temp_dir/test.env" -p "$project" -f "$root/compose.yaml" -f "$temp_dir/ports.yaml" "$@"
}
cleanup() {
  compose down -v >/dev/null 2>&1 || true
  rm -rf "$temp_dir"
}
trap cleanup EXIT
compose up --build -d --wait || { compose logs --tail 35 migrate backend worker; exit 1; }
compose exec -T backend alembic check
(cd frontend && npm run test:e2e)
compose exec -T db createdb -U internship legacy_upgrade_fixture
compose exec -T -e POSTGRES_DB=legacy_upgrade_fixture backend alembic upgrade 0019_ai_claims
compose exec -T db psql -v ON_ERROR_STOP=1 -U internship -d legacy_upgrade_fixture -c   "INSERT INTO applications (url_hash,url,company,title,status) VALUES (repeat('a',64),'https://jobs.ashbyhq.com/fixture/previous','Legacy fixture','Backend internship','submitted')"
compose exec -T -e POSTGRES_DB=legacy_upgrade_fixture backend alembic upgrade head
compose exec -T db psql -U internship -d legacy_upgrade_fixture -Atc   "SELECT a.status FROM applications a JOIN vacancy_claims v ON v.application_id=a.id WHERE v.identity='ashby:fixture:previous'" | grep -qx submitted
compose exec -T db createdb -U internship v2_pipeline_fixture
compose exec -T -e POSTGRES_DB=v2_pipeline_fixture backend alembic upgrade head
compose exec -T -e POSTGRES_DB=v2_pipeline_fixture backend python - < scripts/verify-preparation.py
compose exec -T -e POSTGRES_DB=v2_pipeline_fixture backend python - < scripts/verify-recovery.py
# Recreate application images against the same fixture volumes. Compare data without exposing document bytes.
fixture_fingerprint() {
  compose exec -T db psql -U internship -d v2_pipeline_fixture -Atc     "SELECT (SELECT count(*) FROM applications),(SELECT count(*) FROM application_events),(SELECT md5(string_agg(md5(content),',' ORDER BY id)) FROM documents)"
}
before_update=$(fixture_fingerprint)
compose stop -t 30 web worker backend
compose up --no-build --no-deps --force-recreate -d --wait worker backend web
[[ "$before_update" == "$(fixture_fingerprint)" ]]
compose restart db worker
compose up -d --wait
compose exec -T db psql -U internship -d internship -Atc   "SELECT status FROM applications WHERE company='Example'" | grep -qx dry_run
compose exec -T db psql -U internship -d internship -Atc   "SELECT count(*) FROM apscheduler_jobs WHERE id='discovery'" | grep -qx 1
