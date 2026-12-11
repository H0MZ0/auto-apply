# Internship Hunter AI

Private internship discovery, matching, and application tracking.

## Run locally

Set a strong, unique `POSTGRES_PASSWORD` in a local `.env` copied from `.env.example`, and set `OWNER_PASSWORD_HASH` using the output of `(cd backend && uv run python -m app.auth)`. Start the loopback-only Compose stack and open [the application](http://localhost:8080).

```sh
make rebuild
```

The shortcuts require GNU Make. On Ubuntu, install it once with `sudo apt install make`. Run `make help` to list commands. Use `make status` to see containers, `make logs SERVICE=worker` to follow one service, and `make remove` to take down the local stack while keeping the database and backup volumes.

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

Optional inference is limited to configured free providers. Gemini requires an API key and a Google OAuth token with permission to look up the key and verify billing is disabled for its project. OpenRouter uses its free router. To opt in to scheduled analysis, set `AI_BACKGROUND_ENABLED=true`. Check `.env.example` for request budgets and job schedules. On a personal installation running locally, you can also connect ChatGPT Plus for matching.

### Connect ChatGPT locally

1. Keep a stable Fernet key in `CREDENTIAL_ENCRYPTION_KEY` in your private `.env`. If this is a fresh setup, generate a key with `(cd backend && uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')`. Keep an existing key to preserve connected accounts. Run `make rebuild`.
2. On the same machine, open [local Settings](http://127.0.0.1:8080/settings), sign in as the owner and select **Continue with ChatGPT**. Use the port from your installation. OpenAI returns you to Settings with the models available to your account.
3. Open [ChatGPT usage settings](https://chatgpt.com/settings/usage), find Internship Hunter AI, and disable credit use after plan limits. The app cannot read this setting. Choose a model, confirm included-only usage, and save permissions.
4. Open an eligible internship under **Discover** and select **Analyze**. For scheduled analysis, also allow background work in Settings and set `AI_BACKGROUND_ENABLED=true` before rebuilding. Application delivery has its own authorization. Disconnecting ChatGPT stops new plan requests and attempts to revoke the renewable session.

The private OCI deployment has no verified plan-use approval. Its Settings screen explains that limitation. Local sign-in uses OpenAI’s documented public client with a loopback callback. [OpenAI eligibility](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt) · [Sign-in flow](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

## V2 operating workflow

1. Keep `DRY_RUN=true` and `AUTO_APPLY_ENABLED=false`. Open **Candidate profile**. Verify your name, primary email, relevant skills and project details. An uploaded original PDF proposes facts for review. Save only accurate facts. Set your cities, duration, languages and blacklist.
2. Open **Sources**, review the employer's own careers link, select its board and confirm the recruiting domain independently. A disabled board supports preview. Enable the approved board and select **Scan**. Scans have a 30-minute cooldown. Review the internship and eligible counts, the last successful scan and any skipped rows. Imported registry entries start disabled and require domain verification.
3. Enable **background preparation** in **Automation**. The dedicated worker assembles local packages even in dry-run mode. An eligible listing needs one published employer-domain recruiting address. **Applications** lists preparation results and blockers. Review the current PDF, draft, destination and evidence. Use the review queue for missing employer facts. A changed observation or profile can require regeneration and fresh approval.
4. For search suggestions, opt in to `REMOTIVE_SEARCH_ENABLED=true` or list permitted HTTPS RSS/Atom feeds in `APPROVED_RSS_FEEDS`. Employer identity and geographic eligibility need separate evidence. Use **Sources → Job alerts** to select a Gmail label for recruitment alerts. The dashboard's Discover search filters stored listings.
5. In **Settings**, connect the intended owner Gmail account and run its read-only connection check. Use a separate staging installation and owner-controlled mailbox to verify sending before enabling production delivery. Inspect Gmail Sent, the PDF and recipient, then check reply association. Application records distinguish Sent evidence, acknowledgments and human replies. **Reconcile** on an uncertain email checks Sent metadata. Leave the application uncertain when a unique matching copy cannot be confirmed.
6. Start with one owner-approved delivery. For unattended email the operator must additionally set `AUTO_APPLY_ENABLED=true`, `DRY_RUN=false`, a daily limit and `AUTO_APPLY_COMPANY_LIMIT` (default 2 per company per Casablanca day). Recreate the services, then authorize in **Automation**. The minimum autonomous score is 90. Explicitly mark exceptions manual-only. Emergency pause stops new reservations. A request already in flight requires reconciliation.

### Import job alerts

Enable email alerts for your searches on LinkedIn and Indeed. In Gmail, create a label such as `Internship Alerts` and apply it to the alert messages. Use Gmail filters to label future messages automatically. In **Sources → Job alerts**, choose the label and save. If you just created it, select **Refresh labels**. Use **Sync Gmail now** for the first import or let the worker sync every 15 minutes by default.

Direct vacancy links from LinkedIn, Indeed and Stagiaires.ma appear under **Discovery suggestions**. The worker reads the selected Gmail label and never follows the links. Open a suggestion to confirm the employer and offer details. Employer ATS scans and approved RSS feeds continue independently. Existing installations can keep using `GMAIL_ALERT_LABEL_ID` until a label or Disabled is saved in the UI.

## Updating and recovering an OCI installation

Use the same Compose project and persistent volumes for every release. Run `./scripts/deploy-oci.sh --check` then `make update` from the checked-out release. Updates lock locally, retain previous image tags, build and validate the new images, stop the writers and complete an encrypted snapshot before migrating. A failed post-drain backup or health check needs operator intervention. Retain the release revision, DB credential, app credential-encryption key and age private identity separately. An age identity decrypts the backup, while the credential-encryption key unlocks its Gmail grant.

For a separate runtime DB login, run `scripts/setup-runtime-role.sql` as the migration owner inside the application database with interactive psql. Set `RUNTIME_DB_USER=internship_runtime` and a distinct `RUNTIME_DB_PASSWORD` in the protected environment. Migrations and restore use the administrative login. Repeat grants after a restore before switching databases. When rotating an existing database password, change the PostgreSQL role interactively using psql's password prompt and coordinate the environment update with service recreation. Changing the Compose initialization variable alone does not rotate an existing role.

For an independent encrypted copy, mount owner-provided off-host storage, provide its absolute path as `BACKUP_COPY_MOUNT`, and export `OFFHOST_BACKUP_ENABLED=true` in the shell running deployment. Set mount permissions for the worker. Verify a checksum-matched copy and recover it on a separate system. Off-host capacity, retention and accessibility belong to the operator. For recovery use the separate-target restore command above, inspect history, documents and interrupted attempts, then reconnect integrations and explicitly authorize any future live delivery. Keep `DRY_RUN=true` throughout recovery.

`make rollback-images` uses the previous local app images against the current database. Use it only after verifying compatibility with the current schema and persistent scheduler jobs. It never rolls the database back. An older release may lack current safety gates. Pause delivery and set dry-run before invoking rollback. See [the V2 verification report](UPGRADE_REPORT.md).

An optional owner-only mailbox test is available on staging. Set `GMAIL_TEST_MAILBOX` equal to the authorized owner address, keep autonomous delivery disabled, explicitly enable live delivery and use **Settings → Send a test to my own mailbox**. This sends a synthetic message, verifies its Sent copy and permits one attempt per 24 hours. Inspect the inbox yourself. Clear the test setting after validation.

For historical applications, **Applications** accepts CSV and **Inbox** can verify one specified Gmail Sent message against the owner, exact role subject and published employer recipient. It reads only the selected message. For follow-ups, the default interval is seven business days. **Inbox** offers an owner-approved send after a fresh thread check. To additionally permit unattended follow-ups, an operator must set `AUTO_FOLLOWUP_ENABLED=true` on the worker, enable live autonomous applications and authorize the owner control. Follow-ups have independent attempt and Sent evidence. Inbound messages, uncertain submissions, no-follow-up instructions, stale evidence and changed drafts block delivery.
