# Product independence master plan

The fourteen entries in `products/catalog.toml` are the release units. Each must operate with product-owned accounts, storage, configuration and policy when other services are unavailable. Suite customers may enable explicit integrations. Existing native entry points, credentials, entitlements, tenant boundaries and accounting history must remain compatible.

## Acceptance sequence

| Phase | Evidence required |
| --- | --- |
| 47 | Product login and optional SSO, local revocation, expiry, explicit linking, legacy compatibility and all 196 audience pairs |
| 48 | Separate approvals, MFA with both sign-in paths, role and audit isolation, optional aggregate oversight |
| 49 | Scoped registration and reset, replay protection, account lifecycle and preserved enrolment |
| 50 | Cross-tenant denial, scoped organisation status and revocation |
| 51 | Data ownership, migration rehearsal, rollback and repeatability |
| 52 | Independent business APIs with unavailable providers and scoped sessions |
| 53 | Standalone clients including native Accounting, iMail and Office |
| 54 | Product-owned configuration with validated defaults and no cross-product inheritance |
| 55 | Product subscriptions, licensing, optional bundles and billing boundaries without real payment activity |
| 56 | Local notification preferences, delivery state and simulated providers |
| 57 | Scoped document and file access, isolation and lifecycle |
| 58 | Product-owned reporting and export boundaries |
| 59 | Versioned optional integrations and failure behaviour |
| 60 | Independent background work with retries, idempotency and cancellation |
| 61 | Isolated build and deployment packaging, no releases or deployments |
| 62 | Monitoring, readiness and safe diagnostics |
| 63 | Backup and restore exercises with disposable data |
| 64 | Measured performance and reproducible baselines |
| 65 | Responsive interfaces and accessibility checks |
| 66 | Commercial documentation and standalone onboarding |
| 67 | Fourteen standalone isolation regressions |
| 68 | Optional suite integration regressions |
| 69 | Quality review, regression remediation and clean reruns |
| 70 | Per-product audit, remediation, limitations and staged rollout recommendations |

See [the tracker](PHASE_TRACKER.md) for executed evidence and [next actions](NEXT_ACTIONS.md) for the current checkpoint. Verify the exact branch head and the draft state before changing it. A pending, skipped or failed check is not a pass. Do not substitute local mocks for live-provider evidence.

## Final scoring

Score each category out of ten for each product. The original milestone is 152/160 (95%). Completion requires at least 99% for each individual product. With whole points this requires 159/160, since 158/160 is 98.75%. Compare raw points before rounding. A high score on another product cannot offset a shortfall. Report the supporting tests, limitations and unmet conditions for each score. Keep the full evidence matrix even when an aggregate threshold is met.

1. Independent architecture
2. Authentication
3. Security
4. Database
5. Backend
6. Frontend
7. Configuration
8. Business functionality
9. Integration flexibility
10. Commercial readiness
11. Deployment
12. Backup and recovery
13. Performance
14. UI and UX
15. Automated testing
16. Documentation

## Operating limits

Work only on the open draft PR #609 branch `architecture/product-independence`. Preserve other contributors' work. Use synthetic accounts and disposable services only. No production credentials, data migration, external communication, purchases, real payments, merge, release or deployment. Deployment readiness is a packaging and rehearsal assessment. There is no permission to cut over.
