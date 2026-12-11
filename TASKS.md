# Implementation Tasks

Complete tasks in order. Do not begin another task without instruction.

## Phase 0 — Feasibility

- [x] T00: Review official ChatGPT subscription inference eligibility. Private Oracle Cloud access remains unverified. Live zero-fee local inference passed. See [PROGRESS.md](PROGRESS.md).

## Phase 1 — Foundation

- [x] T01: Initialize FastAPI, uv, React, Vite and Docker Compose.
- [x] T02: Configure PostgreSQL, SQLAlchemy and Alembic.
- [x] T03: Implement candidate profile, preferences and verified facts.

## Phase 2 — Discovery

- [x] T04: Implement normalized internship schema and source adapter interface.
- [x] T05: Implement real Greenhouse and Lever public job discovery adapters.
- [x] T06: Implement recruitment email alerts and configurable company sources.
- [x] T07: Implement deterministic filtering and duplicate detection.
- [x] T08: Implement persistent discovery scheduler.

## Phase 3 — AI and documents

- [x] T09: Implement interchangeable AI provider interface, usage budgets and caching.
- [x] T10: Implement structured internship matching and scoring.
- [x] T11: Implement truthful ATS CV generation with searchable PDF output.
- [x] T12: Implement application email and cover letter generation.

## Phase 4 — Applications

- [x] T13: Implement application tracking state machine and application history import.
- [ ] T14 (live OAuth validation pending): Implement secure Gmail OAuth integration.
- [x] T15: Implement dry-run email submission and manual approval workflow.
- [ ] T16 (live Gmail send validation pending): Implement autonomous application policy, daily limits and idempotency.
- [ ] T17 (live mailbox validation pending): Implement reply and interview detection.

## Phase 5 — Usable MVP

- [x] T18: Implement owner-only authentication and minimal dashboard.
- [ ] T19 (live Telegram validation pending): Add Telegram notifications and emergency pause.
- [x] T20: Validate security, persistence, failure handling and complete end-to-end dry-run.
- [ ] T21 (OCI deployment authorization pending): Deploy the MVP to Oracle Cloud using Docker Compose.
- [x] T22: Validate backups, monitoring and restart recovery.

## Phase 6 — Professional frontend

- [x] T23: Build professional dashboard and analytics. Verified persistent client-side navigation across all eleven sidebar pages.
- [x] T24: Build discovery feed, internship detail pages and review queue.
- [x] T25: Build application Kanban, inbox and CV studio.
- [x] T26: Build settings, automation controls and source management.

## Phase 7 — Improvements

- [x] T27: Expand authorized Moroccan and international discovery sources.
- [ ] T28 (live employer-authorized submission pending): Implement permitted online form automation.
- [x] T29: Implement follow-up automation.
- [x] T30: Optimize performance, coverage, security and AI usage.

- [x] Publish the Moroccan Darija owner guide with verified RTL rendering and account setup instructions.

## Task completion rules

Each task must include working implementation, relevant tests, acceptance checks and a concise progress update.

External integration blockers must be recorded explicitly. Do not mark an integration as verified without a successful real test.

Never send real applications during automated testing.

## Local operations

- [x] Add discoverable Makefile commands for local Compose operations and volume-preserving removal.

## ChatGPT plan connection

- [x] Add owner-only local ChatGPT sign-in, encrypted registration and refresh, model selection, explicit analysis permissions and worker integration.
- [ ] Verify this owner's live consent and one included-plan analysis. Private OCI plan use remains blocked pending confirmed eligibility.

## Dashboard scrolling

- [x] Keep desktop sidebar navigation visible while page content scrolls.

## Job alert discovery

- [x] Configure the Gmail alert label in Sources and import recognized LinkedIn, Indeed and Stagiaires.ma vacancies as discovery suggestions.
- [ ] Verify delivery of a real platform alert through the owner's selected Gmail label.
