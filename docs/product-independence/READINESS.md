# Independent product readiness review

**Keep the draft open.** No product reaches the 152/160 acceptance target. These are engineering assessments of evidence, not automatically measured compliance percentages. A successful build, host regression or simulated exchange cannot establish production readiness. The same missing evidence receives the same deduction across products.

## Scores and highest-priority gaps

| Product | Points / 160 | Readiness | Points to target | Evidence and next acceptance task |
| --- | ---: | ---: | ---: | --- |
| [imail](../../products/imail/README.md) | 131 | 81.9% | 21 | Hosted mail, compose, search and inbox workflows. A local restore recovered queued message bodies, attachments and encrypted delegated credentials. Simulated inbox and event recovery passed locally. The corrected archive and offline Dovecot restore passed at 19542b8. Interrupted send recovery passed locally with two independent schedulers. A scoped older-snapshot comparison passed with simulated acceptance records. The offline tenant inventory detects one-sided records and changed messages. The reviewed local path detects identical corruption against separately supplied expected message and attachment bytes. Verify complete source coverage, authenticate receipts and resolve every outstanding job before any restart. |
| [accounting](../../products/accounting/README.md) | 131 | 81.9% | 21 | The ledger, receivables, payables, cash and stock engines have independent migrations and tenant controls. Standalone company selection is narrower than the backend. Restricted viewer access passed after restore at 621e1db. Chart selection, switching and revocation passed at 84df185. Statement access, precision and restored viewer totals passed at 40746d5. Clerk statement totals, role and tenant isolation and revoked grants passed after restore at b704bc1. Known grant discrepancies are detected under runtime row security at 976ba70. The offline inventory and journal checks still require independently approved evidence for every company and review of changes after capture. |
| [office](../../products/office/README.md) | 127 | 79.4% | 25 | The nine-row synthetic restore reopened three formats for two owners with a separately wrapped key. The restored PostgreSQL race rejects a stale removal locally. A separate synthetic manifest checks expected owners and retained revisions before decryption. Office owner switching and first-save compatibility passed at 12886d3. The local encrypted history digest check detects matching substitutions. The [hosted mailbox rehearsal](PHASE_71_SEEDS.md#hosted-office-mailbox-evidence-v1) checks tenant and mailbox continuity using two synthetic projections. Independent authority and key custody are still unverified. Cloud access remains opt-in. |
| [business_documents](../../products/business_documents/README.md) | 122 | 76.3% | 30 | Document numbering and ownership are local. Five encrypted formats reopened locally with owner, key and PDF checks. The delivery editor passed CI. The quotation editor passed CI. The local delivery creation race and replay after restore passed. The standalone delivery client passed its 17 widget tests. The isolated delivery import preserves original numbers and event IDs. Verify keyboard navigation and historical issuer mappings. |
| [billing](../../products/billing/README.md) | 122 | 76.3% | 30 | The standalone plan preview passed the Billing job. Subscriptions, invoices and usage snapshots work with simulated records. The hidden legacy plan rehearsal matched 52 fields per plan locally. Five simulated meter failure cases passed. Offline plan import now checks keys and conflicting codes. Complete independent plan and trial administration. Keep all payment rails disabled. |
| [customer_operations](../../products/customer_operations/README.md) | 122 | 76.3% | 30 | The [profile rehearsal](PHASE_71_SEEDS.md) passed locally, including inactive ownership, replay and restore. Support thread ownership and internal-note filtering passed locally after restore. Pending application staging and tenant-specific trial rules passed locally. The review UI passed at a9483c2. Audit conflicts blocked all three local import replays. Exercise staff assignment. Decided cases remain unmapped. |
| [developer](../../products/developer/README.md) | 121 | 75.6% | 31 | The package owns access requests and revocation. The broader developer portal remains hosted. The standalone access review passed API, PostgreSQL and Flutter checks. The local registration race created one scoped client with no new credential. Seven narrow registration scenarios passed in CI. Verify the independent policy integration. |
| [security](../../products/security/README.md) | 122 | 76.3% | 30 | Local controls and optional aggregate oversight preserve product ownership. Scoped audit recovery passed locally. The paginated history viewer passed CI. Two distinct reviewers raced successfully after a synthetic restore. The narrow requester UI passed nine widget tests including stale and foreign responses. Reconcile newer decisions before any restart. |
| [operations](../../products/operations/README.md) | 121 | 75.6% | 31 | Server inventory, incidents and review history are local. The incident view passed shared widget tests. Local simulated failures retained incident state. The reviewed threshold race and legacy update conflict passed locally. Threshold editing, stale responses and confirmation passed at b704bc1. The local acknowledgement race and restored replay checks passed. Fourteen Operations widgets passed at af68bee. Verify keyboard navigation and the incident lifecycle through the standalone UI. |
| [hardware](../../products/hardware/README.md) | 120 | 75.0% | 32 | Equipment and telemetry are product-owned. Embedded incident history passed shared widget tests. Synthetic failed and mismatched readings passed local checks. CI passed. Maintenance races and expiry passed locally. UTC controls and equipment lookup passed at a9483c2. Local retirement review, concurrency and restore checks passed. Fifteen Hardware widget cases passed at af68bee. Check the full session flow with keyboard navigation. |
| [hosting](../../products/hosting/README.md) | 119 | 74.4% | 33 | The service stores project and database requests and checks quotas. The earlier login delay did not recur across 15 timed logins. Initial database receipts passed replay and conflict checks on disposable PostgreSQL. The reservation lookup passed CI. Local cancellation and quota release passed in an isolated queue. CI verified cancellation and stale receipts. One suspended unplaced project passed offline staging and metering after restore. The offline source checks reject ambiguous project dependencies. Synthetic placed reservations passed restored replay and changed placement checks. Independent node authority and provider evidence remain open. |
| [domains](../../products/domains/README.md) | 119 | 74.4% | 33 | Claims and zone validation are local. Registrar receipts and independent TXT verification passed with simulated records. Order lookup passed CI. Local draft lifetime races and closed manual registration import passed. The draft lifetime editor passed CI. Missing ownership links now fail the local order rehearsal. The restored unpublished zone and order passed local read-only review. Verify operator workflows separately. Do not publish records. |
| [mail_operations](../../products/mail_operations/README.md) | 119 | 74.4% | 33 | Mailboxes and routing reviews are scoped. Concurrent independent approvals and an uncertain simulated transport reply passed locally. The reviewer screen passed CI. The requester race, confirmation and separate grants passed CI. Two synthetic decisions reconciled after restore without dispatch. Offline reconciliation refused a shared legacy event across two snapshots on either side of recovery. Evidence provenance and unknown transport outcomes remain open. Never flush a live queue or install live keys. |
| [identity](../../products/identity/README.md) | 120 | 75.0% | 32 | The product owns session and policy checks. Recovery covered scoped audit history, MFA and revoked tokens locally. Trusted logout and unlink hooks passed local checks with a simulated issuer. Concurrent sign-out of other active sessions passed locally after restore. The independent review screen passed at a522077. A production event adapter is still outside the evidence boundary. |

## Evidence matrix

The column numbers follow the [agreed criteria](MASTER_PLAN.md). Each criterion has the same weight. Scores represent demonstrated capability in the tested scope. A score of ten requires complete acceptance evidence with no unresolved dependency in that category. The absence of live provider or customer evidence is intentional. Do not use live infrastructure to increase these scores.

| Product | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| imail | 9 | 8 | 8 | 9 | 9 | 9 | 8 | 9 |
| office | 9 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| accounting | 9 | 8 | 8 | 9 | 9 | 7 | 8 | 9 |
| business_documents | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 8 |
| billing | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 8 |
| hosting | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 6 |
| domains | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 6 |
| mail_operations | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 6 |
| hardware | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 7 |
| customer_operations | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 8 |
| developer | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 7 |
| identity | 8 | 9 | 8 | 8 | 7 | 7 | 8 | 6 |
| security | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 7 |
| operations | 8 | 9 | 8 | 8 | 8 | 7 | 8 | 7 |

| Product | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| imail | 8 | 7 | 7 | 8 | 6 | 8 | 9 | 9 |
| office | 9 | 7 | 7 | 8 | 6 | 8 | 9 | 8 |
| accounting | 9 | 7 | 7 | 9 | 6 | 8 | 9 | 9 |
| business_documents | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 8 |
| billing | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 8 |
| hosting | 8 | 6 | 7 | 8 | 5 | 7 | 8 | 8 |
| domains | 8 | 6 | 7 | 8 | 5 | 7 | 8 | 8 |
| mail_operations | 8 | 6 | 7 | 8 | 5 | 7 | 8 | 8 |
| hardware | 8 | 6 | 7 | 8 | 5 | 7 | 8 | 8 |
| customer_operations | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 8 |
| developer | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 8 |
| identity | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 9 |
| security | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 9 |
| operations | 8 | 6 | 7 | 8 | 6 | 7 | 8 | 8 |

## How each score was assigned

1. **Independent architecture** — 9 for a standalone application with clear package and service ownership. 8 for an isolated service whose wider operator workflow still uses host adapters.
2. **Authentication** — 9 for local sign-in, opt-in SSO, lifecycle API and shared UI. 8 when the native UI needs separate API integration. Provider responses are simulated.
3. **Security** — 8 for verified MFA, revocation, approvals and local auditing with explicit provisioning. Native policies and immediate central logout remain separate.
4. **Database** — 9 for versioned native migrations with history checks. 8 for a dedicated store with additive or policy-specific upgrade checks. Grants and all production drift have not been reviewed.
5. **Backend** — 9 for a substantial standalone native API. 8 for verified scoped service endpoints. 7 for a narrower policy or session service.
6. **Frontend** — 9 for a full standalone application. 8 for a substantial local editor. 7 for a focused native selector, editor, paginated audit viewer or capacity preview. 6 for the shared session and read-only overview.
7. **Configuration** — 8 for a validated product namespace with explicit local settings. Operator-supplied providers and transport policies remain necessary.
8. **Business functionality** — 9 for broad tested business workflows. 8 for substantial product-owned workflows with limited delivery or provider dependencies. 7 for partial workflows. 6 for request, policy or observation capabilities with an external execution boundary.
9. **Integration flexibility** — 9 for local core workflows operable without central services and tested optional composition. 8 for scoped provider contracts requiring operational adapters.
10. **Commercial readiness** — 7 for an identifiable standalone offering with trial controls. 6 when substantial workflow or portal gaps limit onboarding. No real subscription, payment, support or contract acceptance.
11. **Deployment** — 7 for source package verification and separate CI builds. No release artifact installation, live cutover or operating history.
12. **Backup and recovery** — 9 for full synthetic Accounting table comparison in CI. 8 for service table comparisons, encrypted document or queue reopening, or scoped security audit reads after restore. 7 for metadata-only datasets. No external recovery or production volume test.
13. **Performance** — 6 for measured local session latency on a small fixture. 5 where the single password login exceeded two seconds under contention. This is a review flag, not a contractual threshold.
14. **UI and UX** — 8 for native workflows with focused browser coverage. 7 for a smaller native task. 6 for the shared responsive sign-in and overview. Manual keyboard, screen-reader and device evaluation remains open.
15. **Automated testing** — 9 for native and service regressions plus product integration coverage. 8 when standalone tests and shared integration checks cover narrower workflows. Skipped cases stay separate.
16. **Documentation** — 9 for extensive native setup, migration and workflow guidance. 8 for product-specific setup plus the common operations and evaluation guides. There is no signed operator acceptance.

## Verification record

- At [7b13255](https://github.com/ithute-stak/ithute/commit/7b132551f4336b14da0455398b654e2ec2c046e7) all 16 workflows and 20 architecture jobs passed. The Accounting job ran 101 PostgreSQL tests and verified restored journal evidence, clerk revocation and rejection of an unlisted grant. Hosted Office identity checks are a separate local exercise. No readiness scores changed.

- [9c711f6](https://github.com/ithute-stak/ithute/commit/9c711f6c34269908763b16f7d85897612dc87769) passed 16 workflows and 20 architecture jobs. Subsequent [grant, journal and queue checks](ISOLATED_OPERATIONS.md#review-restored-grants-journals-and-queue-visibility) used synthetic fixtures. Independent source authority and reconciliation of changes after capture remain outstanding. No ratings changed.

- [0ae5a28](https://github.com/ithute-stak/ithute/commit/0ae5a28bc0cb7ec96b26cf8a8d3c1830369e69d6) passed 16 workflows and 20 architecture jobs. The later local [Hosting and Domains rehearsals](ISOLATED_OPERATIONS.md#reopen-placed-reservations-and-domain-orders) and [customer evidence checks](PHASE_71_SEEDS.md#customer-operations-destination-evidence) cover synthetic database consistency. External authority, live providers and source completeness remain unverified. Scores are unchanged.

- Mail Operations rejected ambiguous legacy requests in separate source and destination drills. The exact-tenant, exact-time checks, concurrent replay and offline decisions passed locally. This supplies no external transport evidence. Scores are unchanged.

- [af68bee](https://github.com/ithute-stak/ithute/commit/af68bee4a8f7d4500dcf7e96fa6d691d17dd026b) passed all 16 workflows and 20 architecture jobs including the keyboard and session tests. Local [Domains and Hosting import checks](PHASE_71_SEEDS.md#order-and-project-target-checks) rejected an unmapped source reference, 15 altered target schemas and conflicting write locks. Restored replay passed. No change to scores, placement, DNS, provider or device evidence.


- [976ba70](https://github.com/ithute-stak/ithute/commit/976ba7053f6be067f803e1e766eb3e0efc8b7742) passed all 16 workflows and 20 architecture jobs including the new Accounting database test and the Office backend and Flutter jobs. New Hardware and Operations keyboard tests require hosted execution. The separate shared session cases use a simulated transport. Manual device and assistive technology checks remain outstanding. Scores are unchanged.

- [eee7a61](https://github.com/ithute-stak/ithute/commit/eee7a6153d2df339a6a372417feb077a0dd029df) passed all 16 workflows and 20 architecture jobs. Local [Office checks](ISOLATED_OPERATIONS.md#check-encrypted-history-against-a-retained-digest) rejected matching substitutions using pre-incident evidence. Accounting adds a read-only check of known membership changes. Independent custody, complete grant history and post-snapshot ledger reconciliation remain open. Scores are unchanged.

- [623b89b](https://github.com/ithute-stak/ithute/commit/623b89b2fab265a99662277bc155ab6faff0ba1e) passed all 16 workflows and 20 architecture jobs, including the corrected denied-review regression with 17 Business Documents widget cases. The subsequent local [independent content comparison](ISOLATED_OPERATIONS.md#independently-check-scheduled-message-bytes) and [delivery-only seed](PHASE_71_SEEDS.md#business-documents-delivery-notes-v1) passed with synthetic records. No independently authenticated source or operational sign-off is available. Recheck the new commit in CI.

- [3683b5f](https://github.com/ithute-stak/ithute/commit/3683b5f4d19f7d037bcd576bdc6efd4b830cde9f) failed one denied-review widget assertion in [Business Documents](https://github.com/ithute-stak/ithute/actions/runs/52650402837/job/162934704506). The remaining 19 architecture jobs passed, including 1,168 hosted backend tests with three warnings and 18 native and 117 Chrome frontend tests. Recheck the input-specific assertion on the next commit. No score changes.

- [5fd97bb](https://github.com/ithute-stak/ithute/commit/5fd97bb06fec5266b6448816dbc87d551226d9bc) passed all 16 workflows and 20 architecture jobs, including ten Office backend tests. The subsequent standalone delivery note creation checks passed locally. The widget cases await CI. Scores remain unchanged.

- [5d1059b](https://github.com/ithute-stak/ithute/commit/5d1059b95215d79a3583731c6040bbd12c619c32) passed 16 workflows and 20 architecture jobs. Ten iMail persistence cases, 20 identity cases, both 196-pair matrices, 14 MFA flows, the 92-case Accounting database run, restricted runtime after restore, 18 native and 117 Chrome frontend regressions passed. Hosted backend regression passed 1,168 tests with three warnings. The separate Office library and seed checks passed locally. Check the next head for ten Office backend tests. No scores changed.

- [16b31dd](https://github.com/ithute-stak/ithute/commit/16b31dd89519bf38843b594626f91e9cc2978f4c) passed all 16 workflows and 20 architecture jobs, including eight Hardware backend tests, 13 Hardware Flutter tests and the retirement race. The subsequent source and attachment checks have disposable local evidence in the tracker. Verify ten persistence cases on the next head. No scores changed.

- [da467ad](https://github.com/ithute-stak/ithute/commit/da467ad8ac587ff67a8b3879c3dcf67cbc0f21f0) passed 16 workflows and 20 architecture jobs. The subsequent Hardware retirement rehearsal passed locally with an unavailable directory, ownership mismatches, stale revisions, a four-writer race and replay after restore. Widget execution on the new head is pending. No scores changed.

- [75bc1ec](https://github.com/ithute-stak/ithute/commit/75bc1ec3ff30e81f028a6972b9933e049d39ca7c) passed 16 workflows and 20 architecture jobs. The independent Operations review now has disposable PostgreSQL race and restore evidence. Widget execution on the updated head and end-to-end accessibility checks remain outstanding. No scores changed.

- [a7c3d86](https://github.com/ithute-stak/ithute/commit/a7c3d86bf105c2e544bbdedeb6d7b5a3f94604e8) passed all 16 workflows and 20 architecture jobs after the sanitizer change. Local disposable checks now cover three customer source schemas and a reviewed iMail mailbox, account and queue relationship set. These tests cannot attest to source completeness, mailbox content or live delivery. Scores unchanged.

- At 6c6c37a Security CI failed on the Bleach dependency despite 20 passing architecture jobs. The replacement passed the local backend requirements audit and standalone rendering tests. Keep scores unchanged pending full CI and representative compatibility checks.

- [859994d](https://github.com/ithute-stak/ithute/commit/859994daacf96585476d0bf694b67c207fb42d92) passed 16 workflows and 20 architecture jobs. Developer registration passed backend, concurrency and Flutter checks. The separate iMail inventory and authenticated settings drill use disposable services. No production delivery or scale evidence and no score changes.

- [1615b0e](https://github.com/ithute-stak/ithute/commit/1615b0ec15f0a841d32b2372a14cf55a671b2519) passed 16 workflows and 20 architecture jobs. Queue conflicts were rejected in the disposable PostgreSQL regression. Developer registration and the suspended Hosting rehearsal add local evidence only. Scores remain unchanged pending broader workflow acceptance.

- [9940f71](https://github.com/ithute-stak/ithute/commit/9940f7154f5a60e685125824fac41f40366c337b) passed 16 workflows and 20 architecture jobs. Local Mail Operations recovery now compares pending and decided snapshots, including competing writes and rollback. The existing service recovery score already covers queue reopening. No production or external transport evidence was added.

- [1a8bee2](https://github.com/ithute-stak/ithute/commit/1a8bee27b24d176ee585e1e66feb5469486b3078) passed 16 workflows and 20 architecture jobs. Security passed six backend and nine Flutter cases. Seven iMail persistence tests and the Accounting restricted restore checks passed. [Workflow measurements](PERFORMANCE.md) now cover 13 local HTTP paths and a separate iMail persistence lookup. Accounting reads the configured directory. The session-latency rubric and all scores remain unchanged.

- [3097d81](https://github.com/ithute-stak/ithute/commit/3097d81788e78fd62c597872df3ee6d022034bc1) passed 16 workflows and 20 architecture jobs. Domains passed 11 backend and ten Flutter cases including stale, mismatched and denied edits. The PostgreSQL job confirmed the outage and competing draft edits. Security role recovery and iMail receipt checks use disposable databases. No new production evidence or score change.

- [283322b](https://github.com/ithute-stak/ithute/commit/283322b8a08103226511ecc684fcd83023682d0b) passed 16 workflows and 20 architecture jobs. Business Documents passed nine backend and eight widget tests including four quotation cases at 320 pixels. The PostgreSQL job preserved a single winning quotation edit. Domains draft TTL and historical order tests use synthetic data only. No rubric changes or additional points for these focused tasks.

- [d5b52fe](https://github.com/ithute-stak/ithute/commit/d5b52fe5a23f9903132fa1bab183ee6c97376e54) passed 16 workflows and 20 architecture jobs. Hosting passed eight backend and seven widget tests, Mail Operations twelve backend and ten widget tests, and Billing five backend tests. The 26 shared Flutter checks include separate editor permissions. The new recovery and editor work stays within existing rubric bands. No score change.

- [a522077](https://github.com/ithute-stak/ithute/commit/a5220771b957841416cdf9d163f53fbe44f1446f) passed 16 workflows and 20 architecture jobs. Identity moves from 118 to 120 under criteria 6 and 14 for a dedicated session review and tested narrow-screen confirmation, cancellation and stale response handling. Four Identity backend, five Identity widget, 60 shared backend and 25 shared Flutter cases passed. Both 196-pair audience checks, 14 MFA flows and the Accounting recovery and Office ownership regressions passed. Billing catalog rehearsal and synthetic timings do not change scores.

- [b704bc1](https://github.com/ithute-stak/ithute/commit/b704bc18bf6bb5f9945ee823207cd77e4cc94ed6) passed all 16 workflows and 20 architecture jobs. Operations moves from 119 to 121 on criteria 6 and 14 for a scoped threshold editor and its narrow review, stale update and mismatched receipt checks. Ten backend and four widget tests passed. Accounting passed 92 PostgreSQL cases, full table comparison, restored clerk and viewer statements, grant isolation and 12 tests on each Flutter platform. Both 196-pair authentication runs, 14 MFA flows, 58 shared Python and 25 shared Flutter tests, 1,168 host backend cases with three warnings, 18 native and 117 Chrome cases passed. No increase for the unverified Identity screen or the limited Billing catalog exercise.

- [a9483c2](https://github.com/ithute-stak/ithute/commit/a9483c298f000c73a5a0f9122631ffe76d8ba0bd) passed 16 workflows and 20 architecture jobs. Customer Operations moves from 120 to 122 and Hardware from 118 to 120. Each gains one point in criterion 6 for a product-owned editor with permission checks and one in criterion 14 for the tested narrow-screen review, cancellation and conflict handling. Customer Operations passed 12 backend and five widget tests. Hardware passed six backend and four widget tests. The PostgreSQL races, both 196-pair authentication checks, all 14 MFA flows, 1,168 host backend tests with three warnings, 18 native and 117 Chrome tests passed. Full accessibility, untested workflows and external dependencies remain open. No credit for live migration, external communication or provider availability.

- [12886d3](https://github.com/ithute-stak/ithute/commit/12886d3ca0db13c7854b9fc0f88967e96c6d2234) passed all 16 workflows and 20 architecture jobs. Both iMail browser runs passed the original private autosave and conflict case. Five Office backend and ten Office Chrome tests passed, including owner switching, legacy scope resolution and rejection of mismatched document identities. Keep the matrix unchanged pending CI evidence for the next Customer Operations and Hardware workflows. Application staging and local timings cannot establish commercial readiness.

- [19542b8](https://github.com/ithute-stak/ithute/commit/19542b878e1d97df2012f5f588ef0976f15ca99a) passed all 16 workflows and all 20 architecture jobs after the iMail dependency correction. Developer moves from 119 to 121 on criteria 6 and 14 for the focused, independently authorised access review. Nine backend and five widget tests passed, including narrow-screen confirmation, cancellation and stale responses, plus PostgreSQL replay and isolation checks. No credit for real client provisioning. Office scores await further evidence.

- [40746d5](https://github.com/ithute-stak/ithute/commit/40746d50192d7369e70a9d13268400b54c445437) passed all 16 workflows and 20 architecture jobs. Accounting moves from 130 to 131 on criterion 14. The native statement workflow now has focused browser coverage for period selection, precision and mismatched results. Twelve tests passed on each of native and Chrome. PostgreSQL ran 92 tests and the restricted viewer matched statement totals and company scope after restore. No additional recovery credit. The new iMail and Developer changes await their own CI results.

- [977ed2f](https://github.com/ithute-stak/ithute/commit/977ed2f04b366ee0fb929e6b703d2696e3e97b93) passed all 16 workflows and 20 architecture jobs. Hosting and Domains each passed three widget tests, Mail Operations six and shared Flutter 25. Each of these three products moves from 117 to 119. Each earns one frontend and one UI point for a focused native task beyond the generic overview. The reservation check compares placement and receipt status, the domain lookup separates ownership and registration, and the independent reviewer can confirm or reject a scoped request. No increase for live service integration or provider operations. The new Accounting work is pending its own checks.

- [1ccc7a1](https://github.com/ithute-stak/ithute/commit/1ccc7a111fed6fab18fde73cda86a9fb42708c4f) passed all 16 workflows and 20 architecture jobs. Provider receipt and approval tests used synthetic data. The three new client workflows await their own CI evidence. Keep the earlier matrix pending verification.

- [a428df6](https://github.com/ithute-stak/ithute/commit/a428df6311c266872e6cbc3831fd9318a41cb428) passed all 16 workflows and 20 architecture jobs, including 23 shared widget tests. A common role decision control does not replace product-specific client workflows. The new provider rehearsals use disposable fixtures and trusted internal callers. Keep scores unchanged pending product workflow evidence.

- [ca81e9b](https://github.com/ithute-stak/ithute/commit/ca81e9b7d136cc3ed4be9755cf177a8dd6b92cda) passed all 16 workflows, including the targeted issuer logout and unlink checks. No live logout adapter was exercised. [Repeat measurements](PERFORMANCE.md) cover the common HTTP login and account paths. The existing performance points still reference the original post-restore test. The new HTTP samples have different setup and scope, so no performance score has been raised on their basis.

- [84df185](https://github.com/ithute-stak/ithute/commit/84df1852901750118cc987514ea4a702c4122b19) passed 16 workflows and 20 architecture jobs. Evidence for product UI and recovery adjustments is recorded below. The maximum is 131/160. No product is cleared for rollout.

- [621e1db](https://github.com/ithute-stak/ithute/commit/621e1dbd4949142b009b8a3d80d912fa1e51c20e) passed 16 workflows and 20 architecture jobs. Billing earns one additional frontend and one UI point for the tested capacity workflow. The read-only incident lists still receive partial client credit. Host backend passed 1,168 tests with three warnings. Shared Flutter passed 17 tests. Use `python -I scripts/independence/check_readiness.py` to check the matrix.

- Evidence baseline [999388e](https://github.com/ithute-stak/ithute/commit/999388e30e390d21e8532bd94af6e3a1bb7312c9) passed all 16 workflows and all 20 Product architecture jobs. The host backend reported 1,168 passes and 56 warnings. Shared libraries passed 56 backend and 13 Flutter tests. Frontend regressions passed 18 native and 117 Chrome tests. The source kit checks and 14 standalone jobs passed.
- Product login checks ran with security off and on. Both verified all 196 product and audience combinations, simulated Identity outage, ticket replay, local session survival, inbox and private file access, reports, licensing and concurrent recovery of worker leases. The security-enabled run also verified SSO MFA. Neither mode used real Identity credentials.
- Office revision recovery and the restored Accounting permissions are described in the operations guide. The Business Documents and Security clients receive one additional point each for frontend and UI following focused widget tests at 84df185. Identity and Security each gain one recovery point for paginated audit access with MFA after restore. iMail gains one recovery point for the simulated queue and attachment replay. These three recovery improvements were exercised locally with disposable PostgreSQL. Real provider recovery and key escrow remain unverified.

- The [phase tracker](PHASE_TRACKER.md) links phase history to the preceding verified commits. Use the [operations guide](ISOLATED_OPERATIONS.md) for per-product timing, package assembly and recovery methods. Run the [evaluation tasks](ONBOARDING.md) to distinguish interface coverage from API-level support.
- The isolated local backend runs yielded 164 passes and 94 skips across the 14 product suites. Skips comprised 67 Accounting and 27 iMail service-dependent cases. Separate database and integration jobs have their own evidence. Counts are not additive.
- The common recovery drill verified local accounts and rights, revoked sessions, notices, document handles and pending events in 14 independent databases. Native restore comparisons covered 13 products locally. The local server lacks btree_gist. The Accounting comparison runs in the separate CI cluster.
- The ten database ownership rehearsals checked rollback, reapplication and rejection of mismatched ownership or history. The ten HTTP scope exercises verified denial before provider access and local session survival after a simulated outage. iMail, Office and Accounting use native integration contracts. Identity owns the sign-in details endpoint.
- The 11 common product interfaces support product-local sessions. Most product workflows remain read-only. A product with a usable API but no independent write workflow receives only partial client credit. iMail, Accounting and Office retain native interfaces with product login integration at API level.
- Production migration, release building for distribution, live delivery, real payment activity and live Identity verification were outside the test boundary. There is no assertion that a particular customer environment can be switched over safely.

## Rollout gates

1. Keep the current host, integrations, data and permissions unchanged. Resolve each product's listed workflow gap and repeat functional, accessibility and isolated restore checks before accepting an individual product.
2. In a disposable environment, install a clean build with dedicated data stores and keys. Demonstrate account recovery, least privilege, tenant denial, audited role changes, revocation and access with every optional upstream unavailable.
3. Rehearse one synthetic tenant and replay controlled test traffic against the candidate and previous versions. Compare API responses, history and permissions. Agree per-product throughput and recovery targets before representing any timing as a service level.
4. Verify the optional suite configuration separately. Simulate loss and return of each provider. Reconcile duplicate and delayed events before enabling further integration. Never allow a bundle to replace tenant checks.
5. Require separate release approval, a rehearsed rollback, agreed support ownership and an audited migration plan. Stop on permission drift, unreconciled data, delivery duplication or functional regression. Retain the previous compatible application and database recovery point. Do not reverse schema changes by deleting records.
