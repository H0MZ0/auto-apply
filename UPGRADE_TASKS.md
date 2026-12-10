# V2 acceptance checklist

Baseline 8a060d8. Check items only after implementation and verification. A passing fixture does not establish live delivery.

| Stage | Audit findings | Acceptance |
|---|---|---|
| A | F02 F03 F05 F07 | Changed or conflicting evidence blocks both transports, ambiguous bounds require review, mandatory requirements and software relevance constrain fit, verified contact survives EN/FR PDF extraction. |
| B | F01 | Approved catalog separate from active sources; partial scans preserve rows; diagnostics report qualified yield; permitted search/RSS and multi-link alerts create attributable suggestions and review items. |
| C | F04 F06 F09 | Canonical identity, verified destination and revisioned preparation produce one package on repeat runs with sending disabled. Explicit manual, approval and autonomous policies, fair queue, company/day limits and idempotent reservations. |
| D | F05 F07 F13 | Verified structured profile and reviewed CV imports; configurable five-factor ranking; cited AI proposals and cached explanations; tailored EN/FR documents, revisions and editing. |
| E | F08 F10 | Controlled Gmail refresh, Sent reconciliation, classified acknowledgments, follow-ups, permitted forms, Telegram and job health; ambiguous writes never retried. |
| F | F01 F04 F09 F12 | Actionable queue, truthful dashboard and delivery lanes, keyed detail access, source health, automation settings and stable client navigation. |
| G | F10 F11 F12 | Safe example config and least privilege, versioned CI builds, locked migration/backup/drain/update, isolated restore, PostgreSQL concurrency and full unattended dry-run test. |

## Regression and integration gates

- [x] 1. Empty source registry produces an actionable warning.
- [x] 2. Configured source discovers real or fixture-backed opportunities.
- [x] 3. Partial provider failure does not erase valid postings.
- [x] 4. Paid four-month Marrakech backend internship qualifies.
- [x] 5. Worldwide remote with reliable Morocco eligibility qualifies.
- [x] 6. US-only remote internship is excluded.
- [x] 7. Unknown compensation requires review.
- [x] 8. Unknown duration requires review.
- [x] 9. Unpaid internship is excluded.
- [x] 10. Two-to-six-month internship is not certified as six months.
- [x] 11. Old paid verification cannot override new unpaid evidence.
- [x] 12. PhD and five-year experience requirements cannot be ignored.
- [x] 13. Electrical engineering role with Python is not a perfect software match.
- [x] 14. Single matching keyword does not establish excellent compatibility.
- [x] 15. Candidate profile changes invalidate stale packages.
- [x] 16. Material job changes invalidate stale approval.
- [x] 17. Same vacancy on multiple sources creates at most one application.
- [x] 18. Previously submitted application blocks duplicate submission.
- [x] 19. English CV contains verified email.
- [x] 20. French CV contains verified email.
- [x] 21. Unverified CV information is omitted.
- [x] 22. Destination extraction rejects no-reply addresses.
- [x] 23. Ambiguous recipient requires review.
- [x] 24. Preparation worker creates one complete package automatically.
- [x] 25. Repeated preparation does not duplicate documents unnecessarily.
- [x] 26. Preparation works while live submission is disabled.
- [x] 27. Pending-review package cannot bypass review policy.
- [x] 28. Manual-only application cannot be submitted autonomously.
- [x] 29. Dry-run performs no external send.
- [x] 30. AI quota exhaustion preserves deterministic functionality.
- [x] 31. Invalid AI output does not create unsupported facts.
- [x] 32. External prompt injection cannot authorize submission.
- [x] 33. Gmail expired authorization blocks safely.
- [x] 34. Concurrent workers cannot reserve the same application twice.
- [x] 35. Daily and per-company limits are enforced atomically.
- [x] 36. One hundred blocked applications do not starve a valid application.
- [x] 37. Ambiguous delivery is never automatically retried.
- [x] 38. Restart during sending leads to safe reconciliation.
- [x] 39. Gmail acceptance is not confused with employer receipt.
- [x] 40. Employer acknowledgment is not confused with human reply.
- [x] 41. Unknown required GPA blocks automated form completion.
- [x] 42. CAPTCHA and MFA are never bypassed.
- [x] 43. Disabling autonomous mode prevents future reservations.
- [x] 44. Old application details remain accessible beyond pagination limits.
- [x] 45. Navigation remains client-side without white-screen flashes.
- [x] 46. Migration preserves existing data.
- [x] 47. Deployment preserves application history.
- [x] 48. Backup restores successfully into an isolated database.
- [x] 49. No production emails, forms or notifications are executed by CI.
- [x] 50. Complete unattended discovery-to-preparation-to-dry-run pipeline succeeds.

Gates use synthetic fixtures or isolated local services. Gate 47 covers the Compose replacement and data-preservation path. A real OCI update and rollback still require an authorized staging run. See UPGRADE_REPORT.md for remaining product coverage and external validation.

**Gate evidence.** Browser checks are in `frontend/e2e/`. Parsing, matching, bilingual PDF extraction, authorization and transport checks are in `backend/tests/`. The PostgreSQL fixtures in `scripts/verify-preparation.py` race the same application, the final daily slot and the final company slots in separate sessions. `scripts/check-e2e.sh` and `scripts/verify-recovery.py` exercise upgrades, image replacement and encrypted recovery. Provider acceptance and mailbox outcomes use controlled test doubles.
