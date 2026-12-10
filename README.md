# Internship Hunter AI

Private internship discovery, matching, and application tracking.

## Run locally

Set a strong, unique `POSTGRES_PASSWORD` in a local `.env` copied from `.env.example`, and set `OWNER_PASSWORD_HASH` using the output of `(cd backend && uv run python -m app.auth)`. Start the loopback-only Compose stack and open [the application](http://localhost:8080).

```sh
docker compose up --build -d --wait
```

For frontend development, use Node.js 24 and uv. Run `uv run uvicorn app.main:app --reload` in `backend/` and `npm ci && npm run dev` in `frontend/`.

For the local HTTP setup, either `http://localhost:8080` or `http://127.0.0.1:8080` can be used to sign in. A public deployment accepts the host configured in `APP_ORIGIN`.

## Verify changes

```sh
(cd backend && uv run python -m pytest -q && uv run ruff check)
(cd frontend && npm ci && npm run build)
docker compose config --quiet
```

For the full local dry-run check, install Chromium and its OS dependencies with `(cd frontend && npx playwright install --with-deps chromium)` and run `./scripts/check-e2e.sh`. It creates and removes its own Compose stack and uses fresh synthetic data.

## Deploy to Oracle Cloud

1. On an Ubuntu OCI VM, install Docker Engine with the Compose plugin. Allow SSH only from your management network and inbound TCP 80 and 443 in the VM firewall and OCI Network Security Group. UDP 443 is optional for HTTP/3. Keep the PostgreSQL and FastAPI ports private. Point your DNS name to the instance. [Docker installation](https://docs.docker.com/engine/install/ubuntu/) · [OCI network security](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/securityrules.htm)
2. Clone the repository on the VM and prepare `.env` with mode `0600`. Set `APP_DOMAIN`, a new `POSTGRES_PASSWORD`, and your generated `OWNER_PASSWORD_HASH`. Set Gmail and Telegram values only when you are ready to connect them. The Gmail Web OAuth client must register `https://YOUR_DOMAIN/api/integrations/gmail/callback` and permit the owner mailbox.
3. Run the configuration check, then deploy.

   ```sh
   ./scripts/deploy-oci.sh --check
   ./scripts/deploy-oci.sh --deploy
   curl --fail "https://YOUR_DOMAIN/api/ready"
   ```

Caddy requests and renews HTTPS certificates. The stack keeps the database and Caddy state in named volumes and bounds container resources and log sizes. Re-run the deployment script for updates after backing up the database. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

### Backups and recovery

Generate an age identity on a trusted machine with `age-keygen -o recovery.key`. Keep the private key offline and set `BACKUP_AGE_RECIPIENT` to the printed public recipient. The worker creates encrypted PostgreSQL archives at 03:15 Casablanca time and keeps the latest 14 by default. Copy archives from the private backup volume to independent storage and back up the credential encryption key separately.

```sh
docker compose -p internship-hunter -f compose.yaml -f compose.oci.yaml exec -T worker python -m app.backup create
./scripts/restore-backup.sh ./snapshot.dump.age ./recovery.key internship_recovery
```

Restore creates a separate database on the existing PostgreSQL service. Review the restored data, set `POSTGRES_DB=internship_recovery`, and run the deployment command to switch after you have confirmed the restore. The restored database clears browser sessions, pauses application delivery, disables autonomous authorization and preserves uncertain deliveries for manual review.

## Discovery sources

Configure a public company board under **Sources**. Supported providers are Greenhouse, Lever, Lever EU, Ashby, and SmartRecruiters. **SmartRecruiters Morocco** limits results to Morocco and queries in French and English. For example, the Morocco board identifier `Mazars` and international identifiers `Devoteam` (SmartRecruiters) and `linear` (Ashby) returned live listings during verification. The eligibility rules still govern what enters the matching and review queues. [SmartRecruiters public Posting API](https://developers.smartrecruiters.com/docs/posting-api) · [Ashby public Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api)

Greenhouse form inspection is available from a tracked Greenhouse application. Live submission requires written employer authorization to use that board’s Job Board API, `GREENHOUSE_AUTHORIZED_BOARD`, and its `GREENHOUSE_BOARD_API_KEY`. Keep `DRY_RUN=true` until that is confirmed. Mandatory questions outside verified candidate identity and CV fields, along with compliance fields, require manual completion. [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html)

## Application safety

Delivery starts in dry-run mode. Create a candidate profile with verified facts, configure a source, and work through the review queue. From an application card, choose the CV and email versions, verify the recruiting address against its source, and run the dry run. Review the exact recipient, draft and attachment in the preview.

To enable owner-approved Gmail sending, connect Gmail, set `DRY_RUN=false`, restart the stack, then approve and use **Send live email** on the specific application. To also authorize autonomous delivery, set `AUTO_APPLY_ENABLED=true`, restart, and enter **ENABLE AUTONOMOUS APPLICATIONS** on the Automation page. It requires owner-verified eligibility, a published recruitment destination, current documents, a score of at least 90, and available daily attempts. Emergency pause applies to future attempts. Check Gmail Sent after uncertain delivery and resolve it manually.

Optional inference is limited to configured free providers. Gemini requires an API key and a Google OAuth token with permission to look up the key and verify billing is disabled for its project. OpenRouter uses its free router. To opt in to scheduled analysis, set `AI_BACKGROUND_ENABLED=true`. Check `.env.example` for request budgets and job schedules. ChatGPT subscription inference remains disabled pending verified access for the private deployment.
