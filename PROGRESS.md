# Project Progress

Current phase: Phase 2

Current task: T30

Next task: Final-verification

## Completed and implemented
- T00 feasibility review and zero-fee local inference proof of concept.
- T01 FastAPI and Vite foundations with locked dependencies, Tailwind CSS and loopback Compose through Caddy.
- T02 Configure PostgreSQL and Alembic
- T03 Persist candidate facts and internship preferences
- T04 Define normalized internship data and source adapter contract
- T05 Implement Greenhouse and Lever public board discovery
- T06 Store configurable ATS boards and import recruitment alerts
- T07 Filter eligibility and deduplicate listings by canonical URL
- T08 Run discovery in a persistent scheduler worker
- T09 Enforce free inference routing, budgets, caching and provider health
- T10 Score verified skill fit and provide an eligibility review workflow
- T11 Generate versioned searchable one-page CVs in English and French
- T12 Create versioned English and French application drafts
- T13 Track application state and import historical submissions
- T14 Implement encrypted Gmail OAuth with live authorization pending
- T15 Prepare, approve and preview real application email without sending
- T16 Gate live application delivery and prevent retries after uncertainty
- T17 Sync Gmail alerts and classify employer replies
- T18 Protect private data with owner authentication and add a live dashboard
- T19 Add audited emergency pause and Telegram notifications
- T20 Verify the MVP with a clean Compose and Chromium dry-run workflow
- T21 Prepare OCI Compose deployment with Caddy HTTPS
- T22 Back up and restore encrypted PostgreSQL data and monitor worker health
- T23 Build a responsive dashboard with live analytics and theme controls
- T24 Build searchable discovery, internship details and eligibility review
- T25 Build application Kanban, recruitment inbox and CV Studio
- T26 Add source management, automation controls and integration diagnostics
- T27 Expand authorized Moroccan and international discovery sources
- T28 Inspect and prepare employer-authorized Greenhouse forms
- T29 Prepare persistent follow-up drafts and daily summaries

## Architecture decisions

### T00 findings (2026-12-10)

- **Eligibility and billing.** Sign in with ChatGPT (SIWC) lets eligible Plus and Pro accounts use their included allowance for supported requests without an API key or separate API billing. OpenAI documents access for open-source tools and personal projects that run locally, with access limited to selected private clients. The overview directs remotely hosted apps to the interest form. This private Oracle Cloud deployment has no confirmed access. [Overview](https://developers.openai.com/siwc/token-sharing-open-source) · [Quickstart](https://developers.openai.com/siwc/quickstart) · [Cookbook](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt) · [Interest form](https://openai.com/form/sign-in-with-chatgpt-interest/)
- **OAuth registration.** The documented public-client flow uses `dynamic_agent_client` for initial registration, the actual app name, a stable opaque host ID, and browser consent with a `127.0.0.1` callback, state, nonce and S256 PKCE. It needs no client secret or partner API key. Save the issued client ID for the selected user and workspace and use it for code exchange and later sign-ins. Verify the ID token signature and claims and require the granted `chatgpt.tokens.use.direct` scope before inference. [Registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- **Models and requests.** Discover the current account-specific model catalog with the OAuth bearer token via `GET https://api.openai.com/v1/models`. Use a listed model slug in `POST https://api.openai.com/v1/responses` with an input array, `store: false` and `stream: true`. Require `response.completed`. Example model IDs are illustrative. The preview excludes HTTP background mode, persisted conversations, file search, Code Interpreter and hosted MCP. [Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) · [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- **Refresh.** Access tokens last one hour and rotating refresh tokens last 30 days. With `offline_access`, refresh near expiry at the documented OAuth token endpoint using the issued client ID, current refresh token and resource, omitting scope. Serialize refreshes and atomically replace the protected tokens and expiry. Reauthorize if the grant expires or is revoked. [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions) · [Token reference](https://developers.openai.com/siwc/token-sharing-open-source/token-reference)
- **Self-hosted VMs.** The open-source VM guide calls for a separate persistent VM host ID, OAuth on the browser's machine and secure transfer of the same app's protected registration and token metadata. Preserve the VM host ID and give the VM sole ownership of subsequent refreshes. Transferred sessions lack host-specific attribution and revocation. The SIWC Terms separately require persistent token storage to be local and user-controlled while allowing requests from a remote runtime under the user's sole control. Confirm with OpenAI how the storage requirement applies to the proposed private Oracle VM before transferring tokens. [Self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms) · [SIWC Terms](https://openai.com/policies/sign-in-with-chatgpt-terms/)
- **Usage restrictions.** Use the plan only for the connected app and authenticated owner, obtain express consent before scheduled inference, and respect plan and app limits. Plus has a shared five-hour allowance across connected apps. Keep app credit use off and stop at the applicable limit to enforce the zero-spend requirement. [SIWC Terms](https://openai.com/policies/sign-in-with-chatgpt-terms/) · [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions) · [Usage settings](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)

## Blockers

- **ChatGPT Plus on Oracle Cloud remains unverified.** The private deployment lacks confirmed OpenAI access and has no issued OAuth registration or plan-use consent for this app. The owner's account-specific model catalog, token refresh and live inference require an eligible registration and owner sign-in. SIWC remains disabled.
- **Hosted free tiers remain unverified.** No Gemini or OpenRouter API key was available. The proof of concept uses the Apache-2.0 Qwen2.5 0.5B Instruct Q4_K_M model with llama.cpp on the local CPU. It uses synthetic data, needs no credentials and incurs no inference API fee. [Qwen model](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) · [llama.cpp](https://github.com/ggml-org/llama.cpp)

## Required credentials

Greenhouse form submission needs a Job Board API key issued or explicitly authorized by the employer for the configured board. Public form inspection is live-tested. Live form submission remains unverified.


Telegram delivery requires a bot token and the owner’s private chat ID. Emergency pause and audit storage passed locally. Telegram API behavior was tested with simulated responses.


Live Gmail OAuth needs an authorized Google Cloud Web OAuth client, registered callback URL, owner mailbox, and a Fernet encryption key. The callback, refresh path, account binding and encrypted storage are implemented. No account grant was available to verify live.


Optional hosted AI requires an OpenRouter key or a Gemini key plus a Google OAuth token permitted to look up that key and read its project billing status. Gemini checks that billing is disabled before inference. Hosted routes remain unverified against owner credentials.


Gmail automatic alert sync requires owner OAuth authorization when T14 is integrated. T06 accepts owner-imported RFC822 messages and has verified live ATS scanning.


No external credentials are needed for the foundation.

## Known bugs

None identified in completed tasks.

## Deployment status

Local AMD64 Compose and HTTPS tested. OCI configuration and AMD64/ARM64 base image manifests were validated. Live OCI deployment requires a VM, DNS, and explicit deployment authorization.

## Test results

- T29 Thirty-seven backend tests and Vite build passed. PostgreSQL generated one eligible draft, blocked duplicates and suppressed uncertain or replied applications. No message was sent.

- T28 Thirty-six backend tests and Vite build passed. Live Greenhouse GET exposed required questions and blocked unsupported fields. No form was submitted without an authorized employer key.

- T27 Thirty-four backend tests and Vite build passed. Live Ashby and SmartRecruiters returned 31 international Ashby, 18 international SmartRecruiters and 3 Morocco-filtered postings.

- T26 Backend tests, Vite production build and Chromium workflow passed. Browser verified persisted emergency pause, AI usage panel and operational audit log.

- T25 TypeScript and production build passed. Chromium verified real Kanban audit history and versioned PDF preview through the CV Studio.

- T24 TypeScript and production build passed. Chromium navigated from the real review queue to the matching and evidence screen within the clean Compose workflow.

- T23 Backend checks, production Vite build and Chromium passed, including responsive layout, theme switching and the real dry-run workflow.

- T22 Compose created an age-encrypted backup and restored it to a separate database. Restored data persisted, owner sessions were cleared, and live delivery was paused. Backend tests and Alembic passed.

- T21 Production Compose and Caddy validated. Local TLS, secure cookies, and AMD64 and ARM64 base image manifests passed. No OCI resources were created.

- T20 Thirty-two backend tests, Ruff, TypeScript, production images, Alembic, one Chromium workflow, and PostgreSQL and worker restart persistence passed. No email was sent.

- T19 Thirty backend tests passed. Live Compose verified authenticated pause and audit persistence and matched Alembic. Telegram delivery was tested with a simulated response.

- T18 Backend tests, frontend typecheck and production build passed. Compose verified unauthenticated and cross-origin denial, owner sign-in, authenticated access, logout and Alembic schema.

- T17 Twenty-nine backend tests passed, including conservative bilingual reply classification and allowlisted email alert URLs. Live mailbox sync requires owner OAuth.

- T16 Twenty-seven backend tests passed. Live PostgreSQL with a mocked Gmail timeout recorded one attempt and blocked a retry. No real Gmail submission was attempted.

- T15 Twenty-five backend tests passed. Compose verified persisted document selection, owner approval, stable MIME preview and audit history. No email was sent.

- T14 Twenty-four backend tests passed. OAuth account binding, single-use state and encrypted tokens passed with simulated Google responses. No real OAuth exchange or email send was performed.

- T13 Twenty-three backend tests passed. Live PostgreSQL import prevented duplicates across tracked URL variants and existing postings. Alembic check passed.

- T12 Twenty-two backend tests passed, including bilingual PDF extraction and grounding application drafts in verified facts.

- T11 Twenty-one backend tests passed. Production Compose generated and downloaded a one-page French PDF with extractable text. Host WeasyPrint reports a HarfBuzz subset deprecation warning; the image includes that library.

- T10 Eighteen backend tests passed. Live Compose returned review status, recorded evidence, enabled eligible analysis and passed Alembic check.

- T09 Seventeen backend tests passed. Live local llama.cpp and PostgreSQL concurrent budget and caching checks passed. Gemini and OpenRouter are awaiting credentials for live testing.

- T08 Fifteen backend tests passed. Local Compose migrated the job store and preserved the discovery next-run time across a worker restart.

- T07 Fourteen backend tests passed. AMD64 Compose migrated and backfilled 547 existing postings. PostgreSQL and Alembic schema matched.

- T06 Eleven backend tests passed. Compose verified a live board scan, email import, source identity deduplication and Alembic metadata.

- T05 Nine backend tests passed. Live feeds normalized 546 Greenhouse postings and 309 Lever postings. Lever EU parsing and pagination were tested locally.

- T04 Seven backend tests passed, including unknown eligibility and source URL validation. Offline migration generation passed.

- T03 Three backend tests passed. A live PostgreSQL API round-trip and Alembic metadata check passed.

- T02 Live AMD64 Compose migration, readiness, and PostgreSQL restart persistence passed. Backend tests, lint and offline migration generation passed.

- T01 backend health test, Ruff, TypeScript, Vite production build and AMD64 Compose build/start passed. Caddy served the HTML and proxied the real health endpoint.

- `python3 -m unittest -v experiments.test_t00_local_match` passed all five tests.
- A live CPU run with llama.cpp build `b13145` returned valid JSON with score 85, matching skills Docker and Python, and missing skill Git. The score is illustrative and has no production calibration. Reproduce with `python3 experiments/t00_local_match.py /path/to/llama-completion /path/to/qwen2.5-0.5b-instruct-q4_k_m.gguf`. [llama.cpp build](https://github.com/ggml-org/llama.cpp/releases/tag/b13145) · [Qwen model](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)
