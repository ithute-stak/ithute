# Independent product readiness review

**Keep the draft open.** The 99% target requires 159/160 points per product. All 14 remain below the original 152/160 milestone. The gap column uses the new target. The [criterion 14 review](#browser-evidence-at-89a0dad) compares with [the extension baseline](https://github.com/ithute-stak/ithute/tree/d5c7b5fefecc383e3ea16bb944a66670859d5f0d). These are engineering assessments of evidence, not automatically measured compliance percentages. A successful build, host regression or simulated exchange cannot establish production readiness. The same missing evidence receives the same deduction across products.

## Scores and highest-priority gaps

| Product | Points / 160 | Readiness | Points to 159 | Evidence and next acceptance task |
| --- | ---: | ---: | ---: | --- |
| [imail](../../products/imail/README.md) | 137 | 85.6% | 22 | Hosted mail, compose, search and inbox workflows. A local restore recovered queued message bodies, attachments and encrypted delegated credentials. Simulated inbox and event recovery passed locally. The corrected archive and offline Dovecot restore passed at 19542b8. Interrupted send recovery passed locally with two independent schedulers. A scoped older-snapshot comparison passed with simulated acceptance records. The offline tenant inventory detects one-sided records and changed messages. The reviewed local path detects identical corruption against separately supplied expected message and attachment bytes. A disposable owner-bound Maildir replay verified folder metadata and attachment content. A local signed approval rehearsal rejected altered receipts and replayed hosted and relay cases. A two-mailbox rehearsal held back both directories on owner drift and rejected a same-size attachment change during replay. Independent transport acceptance, real reviewer trust and unresolved jobs still block restart. Exact 9e228b2 composite synthetic recovery proved; C12 now 9, no production recovery claim. Exact 150d6a4 C7 8→9: explicit service settings and database separation, configured restored/restarted mailbox and connected-account scope, optional simulated Office adapter disabled/enabled/disabled with balanced lifecycle and zero dispatch; isolated configured operation only. Exact ef8c410 [C9 8→9](#exact-ef8c410-accounting-and-imail-acceptance): actual optional Office database refusal and deliberate recovery while native iMail account, queue body and attachment remained usable; no real transport or external provider acceptance. |
| [accounting](../../products/accounting/README.md) | 137 | 85.6% | 22 | The ledger, receivables, payables, cash and stock engines have independent migrations and tenant controls. Standalone company selection is narrower than the backend. Restricted viewer access passed after restore at 621e1db. Chart selection, switching and revocation passed at 84df185. Statement access, precision and restored viewer totals passed at 40746d5. Clerk statement totals, role and tenant isolation and revoked grants passed after restore at b704bc1. Known grant discrepancies are detected under runtime row security at 976ba70. Local tests cover a second reader and a revoked subject with residual access. Local chart checks now detect changed account names and parent links, and the synthetic corporate projection preserved account IDs and audit state after restore. A disposable deferred commit failure reproduced an open connection. The cleanup fix passed three local retries. At e71ac91 both rejection cases passed with no open-connection warning in the Accounting job. The [offline privilege check](ISOLATED_OPERATIONS.md#accounting-runtime-permissions-after-restore) rejected excess write rights on empty tables locally. The new routine check also covers command delegation, helper access and missing signatures on synthetic fixtures. The offline inventory and journal checks still require independently approved evidence for every company and review of changes after capture. At [0b0b5b2](#exact-0b0b5b2-accounting-manual-journal-acceptance), the substantial local manual journal editor, separate reviewer and exact recovered receipts passed with disposable restored PostgreSQL and compiled Chromium. Exact a98ca69 C2 8→9: compiled native local registration, account recovery, scoped sign-in/out, session revocation, configured MFA and optional simulated HTTPS issuer redirects in both Security configurations, native exact local authority binding; isolated synthetic evidence only. Exact 150d6a4 C7 8→9: product-specific TOML catalog/authority settings, isolated source and restored restricted runtime, same-database collision refusal, exact compiled manual journal and local auth evidence; isolated configured operation only. Exact ef8c410 [C13 7→8](#exact-ef8c410-accounting-and-imail-acceptance): four source-free installed native mixed-load modes with actual separately restored restricted books and authority; no production capacity evidence. |
| [office](../../products/office/README.md) | 135 | 84.4% | 24 | The nine-row synthetic restore reopened three formats for two owners with a separately wrapped key. The restored PostgreSQL race rejects a stale removal locally. A separate synthetic manifest checks expected owners and retained revisions before decryption. Office owner switching and first-save compatibility passed at 12886d3. The local encrypted history digest check detects matching substitutions. The [hosted mailbox rehearsal](PHASE_71_SEEDS.md#hosted-office-mailbox-evidence-v1) checks tenant and mailbox continuity using two synthetic projections. Separate DNS and mailbox creator roles passed a two-tenant rehearsal locally. The [hosted key change](PHASE_71_SEEDS.md#hosted-office-key-change-with-authority-review) passed an isolated encrypted restore, post-restore save and lost-reply retry. Independent authority and key custody are still unverified. Cloud access remains opt-in. The full standalone offline and authenticated private editor now supports owner-scoped Word, Excel and PowerPoint edit and exact lost-reply recovery ([82683ad acceptance](#exact-82683ad-private-office-frontend-acceptance)). Exact d388d67 standalone compiled opt-in SSO and independent lifecycle acceptance in both security modes passed; criterion 2 now 9. Exact 9e228b2 composite synthetic recovery proved; C12 now 9, no production recovery claim. Exact 0675298 native migration history C4 8→9 (six encrypted documents, thirty retained revisions, two indexes); synthetic only. Exact 150d6a4 C7 8→9: explicit encryption and dedicated V1/V2 store, empty/mixed/foreign schema refusal with unchanged contents, exact both-mode restored operations and preserved pinned V1 history; isolated configured operation only. Exact 5cf2cfb C13 7→8: four actual source-free installed mixed-load modes on independently restored synthetic stores; zero unexpected errors, exact receipts and bounded latency/RSS. No production capacity or independent operator acceptance. |
| [business_documents](../../products/business_documents/README.md) | 133 | 83.1% | 26 | Document numbering and ownership are local. Five encrypted formats reopened locally with owner, key and PDF checks. The delivery editor passed CI. The quotation editor passed CI. The local delivery creation race and replay after restore passed. The standalone delivery client passed its 17 widget tests. The isolated delivery import preserves original numbers and event IDs. The offline delivery preview rejects stale issuer status. The earlier delivery drill matched seven restored tables and 35 rows. The local [Business Documents revision check](ISOLATED_OPERATIONS.md#check-a-correction-after-a-lost-reply) added a separate owner and two corrected documents, with 42 rows in seven tables. The keyboard correction and uncertain-save tests passed at 89a0dad. Independently verify historical issuer mappings. The local [delivery note receipt](ISOLATED_OPERATIONS.md#compare-a-saved-delivery-note-after-a-lost-reply) compared the original exact note after a committed unavailable reply in a restored encrypted archive without another write. The local [issuer-group rehearsal](PHASE_71_SEEDS.md#business-documents-complete-issuer-group-v3) matched two inactive issuers, three notes and three annual counters with rollback, race and restored replay. The 512-note receipt fixture passed local timing. Compiled browser, independently approved issuer membership, mixed history and representative load remain open. Exact 76bff22 independently usable multi-item editor has native correction, scoped failures and exact persisted receipts; compiled keyboard review and lost-reply readback passed. C6 at 8. Exact 9bfe685 full synthetic modeled recovery verified; C12 now 9. Exact 23e2136 C4 8→9: both Security profiles; seven service tables, three native indexes, two exact recovered deliveries per profile, complete auth recovery; synthetic only. Exact fd62c2e C1 8→9: reviewed delivery with exact receipt plus complete encrypted document and authority restore in two Security profiles; explicitly product-owned document-engine wheel; installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact f70f5f8 C5 8→9: complete local priced quotation, exact review, receipt and restricted restored store, complementing reviewed delivery and document/archive API; broader business and operator acceptance remain open. Exact e5f3bc7 installed lifecycle [job 165009186101](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186101) supports C15 8→9. Exact 441175a [C13 7→8](#exact-441175a-four-installed-native-workload-reviews): bounded source-free installed native workload and exact restricted synthetic recovery; no production capacity evidence. |
| [billing](../../products/billing/README.md) | 133 | 83.1% | 26 | The standalone plan preview passed the Billing job. Subscriptions, invoices and usage snapshots work with simulated records. The hidden legacy plan rehearsal matched 52 fields per plan locally. Five simulated meter failure cases passed. Offline plan import now checks keys and conflicting codes. The cancelled manual subscription rehearsal denied resource access after restore. Unbilled usage and closed subscription rehearsals reject stale activation evidence locally. A read-only public plan comparison passed local tenant and outage tests. The local trial check denied nine resource types after expiry and preserved the policy across restore. Local signed-in trial reads survived a meter outage and Billing-only restore. Ten widget cases passed at 752ebef. Managers can save and withdraw a local plan draft in an explicitly configured store. The local [Billing receipt check](ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) verified a saved choice and withdrawal without a meter and withheld the result on a changed or hidden plan. Verify the full signed-in keyboard workflow, catalog administration and authoritative plan history. Keep all payment rails disabled. Exact standalone non-applying private proposal and independent decision with lost-reply restoration passed on 43854f5; frontend criterion 6 at 8. Commercial application and historical plan authority remain open. Exact 8d22f0a four-mode actual reviewed restored workload passed; C13 now 7, not production capacity. Exact 9039e43 full synthetic modeled recovery verified; C12 now 9.  Exact cf2cd14 local evaluation start, cancellation, entitlements and recovered receipts accepted: C10 7. Exact 23e2136 C4 8→9: 2,064 unchanged synthetic rows across 9 tables, three native indexes; both reviewed CHECKs still reject widened definitions and invalid values on source and restore; synthetic only. Exact a98ca69 C1 8→9: wheel-only local trial enrollment/cancellation in both optional Security modes, exact restricted restored history and entitlement, no invoice/payment; isolated synthetic evidence only. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact d6ead52 installed workload earned C13 7→8; remaining capacity acceptance external. |
| [customer_operations](../../products/customer_operations/README.md) | 135 | 84.4% | 24 | The [profile rehearsal](PHASE_71_SEEDS.md) passed locally, including inactive ownership, replay and restore. Support thread ownership and internal-note filtering passed locally after restore. Pending application staging and tenant-specific trial rules passed locally. The review UI passed at a9483c2. Audit conflicts blocked all three local import replays. One staff claim survived a four-way race and restore locally. Ten widget tests passed at 2472a77. The assigned thread fixture validated distinct note authors locally. Two overlapping logins exceeded two seconds, with a 2,089.51 ms maximum. The repeat peaked at 571.18 ms for this product. Retain the timing flag and verify historical staff roles. An isolated rejection with two original audit events passed locally. The local [Customer Operations decision check](ISOLATED_OPERATIONS.md#verify-a-customer-operations-decision-after-an-interrupted-reply) reconciled two restored approvals. The [approved trial review](PHASE_71_SEEDS.md#approved-application-review-v1) matched an original manual trial in a disposable source at 93544ca. The [inactive trial archive](PHASE_71_SEEDS.md#inactive-approved-trial-history-v1) preserved one original approval, both events and 52 plan fields in a disposable destination. Repeated decisions, independent authority and later subscription changes still lack verified coverage.  Exact standalone support claim, committed unavailable reply and fresh read-only historical receipt passed in the compiled client at 4ed09ca; criterion 6 is now 8. Independent directory authority and human accessibility remain open. Exact 8d22f0a four-mode actual reviewed restored workload passed; C13 now 7, not production capacity. Exact 438c234 full synthetic modeled recovery verified; C12 now 9. Exact 8ce32ee requester ticket creation and historical receipt acceptance passed; full interactive customer/staff lifecycle and broader profile/onboarding remain open, C6/C8 8. Exact 0675298 native migration history C4 8→9 (2,050 unchanged rows across ten tables, two indexes); synthetic only. Exact a98ca69 C1 8→9: wheel-only independent requester creation and staff claim, both optional Security modes, one-winner rollback/replay and restored receipt; isolated synthetic evidence only. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact 81c574f C5 8→9: additive durable public support lifecycle, 52-message paging, separate requester/staff transitions, rollback, concurrency and exact receipts in both restored Security profiles; compiled accessible review and recovery passed. C6/C8 remain 8. Exact 856f95d C6/C8 8→9: standalone applicant, independent local trial review, licensed profile and support conversation lifecycle with exact lost-reply recovery, optional Security on/off and compiled offline UI; real activation, external operator/historical acceptance remain open. Exact d6ead52 installed workload earned C13 7→8; remaining capacity acceptance external. |
| [developer](../../products/developer/README.md) | 133 | 83.1% | 26 | The package owns access requests and revocation. The broader developer portal remains hosted. The standalone access review passed API, PostgreSQL and Flutter checks. The local registration race created one scoped client with no new credential. Seven narrow registration scenarios passed in CI. A [disabled client rehearsal](PHASE_71_SEEDS.md#disabled-developer-client-v1) retained one original ID and rejected changed membership on replay. A local two-client restore preserved both disabled clients and rejected conflicting operator history. Verify independent owner evidence and policy integration. Exact reviewed local creation, interrupted confirmation and restored receipt passed on 1736972; criteria 6 and 8 reviewed at 8. External historical mapping and operator acceptance remain open. Exact 8d22f0a four-mode actual reviewed restored workload passed; C13 now 7, not production capacity. Exact 438c234 full synthetic modeled recovery verified; C12 now 9. Exact 0675298 native migration history C4 8→9 (1,026 unchanged rows across six tables, two indexes); synthetic only. Exact a98ca69 C1 8→9: wheel-only independent applicant request and disabled-client staging, both optional Security modes, exact restored append-only history, no credential or live integration; isolated synthetic evidence only. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact d6ead52 installed workload earned C13 7→8; remaining capacity acceptance external. |
| [security](../../products/security/README.md) | 133 | 83.1% | 26 | Local controls and optional aggregate oversight preserve product ownership. Scoped audit recovery passed locally. The paginated history viewer passed CI. Two distinct reviewers raced successfully after a synthetic restore. The narrow requester UI passed nine widget tests including stale and foreign responses. All 14 synthetic adapter rehearsals rejected stale copies that still granted a withdrawn role and confirmed its absence on the newer restore. The [role policy timeline](ISOLATED_OPERATIONS.md#verify-roles-across-policy-changes) verified withdrawal and fresh approval after a catalog change at e9fd112. The [pending role check](ISOLATED_OPERATIONS.md#check-a-pending-role-proposal) passed at 1bdd927 without reviewer access. The exact 1346c40 compiled workflow now verifies an independently reviewed role, an unavailable committed reply, fresh historical receipt and subsequent withdrawal; the restricted restored race and rollback compare all store state. Reconcile newer decisions and independently verify authority before any restart. Exact 7a0c525 representative restored operator workload passed; C13 now 7, not production capacity. Exact 9bfe685 full synthetic modeled recovery verified; C12 now 9. Exact 23e2136 C4 8→9: four independent native profiles (core/full optional registry, with/without Security), 2–6 indexes, five/ten authority inventory and three full extension tables; synthetic only. Exact fd62c2e C1 8→9: scoped local role decision, one-winner rollback/receipt and extension-disabled denial; both profiles; installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact 9a32bec [C15 8→9](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600466): complete local installed and compiled evidence as reviewed below; no external acceptance. Exact 441175a [C13 7→8](#exact-441175a-four-installed-native-workload-reviews): bounded source-free installed native workload and exact restricted synthetic recovery; no production capacity evidence. |
| [operations](../../products/operations/README.md) | 132 | 82.5% | 27 | Server inventory, incidents and review history are local. The incident view passed shared widget tests. Local simulated failures retained incident state. The reviewed threshold race and legacy update conflict passed locally. Threshold editing, stale responses and confirmation passed at b704bc1. The local acknowledgement race and restored replay checks passed. Fourteen Operations widgets passed at af68bee. A local session exercise with and without MFA checked the stored incident after a lost reply, restore and logout. The native six-table restore and 15 backend tests passed locally. All 16 Operations Flutter cases passed at f52c1c6, including keyboard recovery from a lost response. Review the complete signed-in flow and independently reconcile incident history before increasing the score. Exact d388d67 real compiled reviewed disabled server registration, committed unavailable reply and stored recovery passed with restricted restored PostgreSQL and no provider calls; criteria 6 and 8 now 8. Exact 438c234 full synthetic modeled recovery verified; C12 now 9. Exact 0675298 native migration history C4 8→9 (1,030 unchanged rows across six tables, three indexes); synthetic only. Exact fd62c2e C1 8→9: local inventory and threshold review, receipt recovery in both Security profiles; no remote execution; installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact 441175a [C13 7→8](#exact-441175a-four-installed-native-workload-reviews): bounded source-free installed native workload and exact restricted synthetic recovery; no production capacity evidence. |
| [hardware](../../products/hardware/README.md) | 133 | 83.1% | 26 | Equipment and telemetry are product-owned. Embedded incident history passed shared widget tests. Synthetic failed and mismatched readings passed local checks. CI passed. Maintenance races and expiry passed locally. UTC controls and equipment lookup passed at a9483c2. Local retirement review, concurrency and restore checks passed. Fifteen Hardware widget cases passed at af68bee. A local incident acknowledgement race and restored actor check passed. A local two-account drill verified licensing, separate logout and stored status during directory failure. A five-table restore retained the resolved incident. After the 914f981 import failure, the local PostgreSQL rehearsal enforced licensed read access on both saved reviews before the valid concurrent confirmations. Verify keyboard access through the full signed-in flow and independent site ownership. Exact reviewed local creation, interrupted confirmation and restored receipt passed on 1736972; criteria 6 and 8 reviewed at 8. External historical mapping and operator acceptance remain open. Exact 8d22f0a four-mode actual reviewed restored workload passed; C13 now 7, not production capacity. Exact 9039e43 full synthetic modeled recovery verified; C12 now 9. Exact 0675298 native migration history C4 8→9 (1,030 unchanged rows across five tables, two indexes); synthetic only. Exact fd62c2e C1 8→9: local reviewed device registration and restored receipt without central service; no device commands (plain installed profile; prior native secured regression retained); installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact e5f3bc7 installed lifecycle [job 165009186115](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186115) supports C15 8→9. Exact 9a32bec [C5 8→9](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600457): complete local installed and compiled evidence as reviewed below; no external acceptance. Exact d6ead52 installed workload earned C13 7→8; remaining capacity acceptance external. |
| [hosting](../../products/hosting/README.md) | 132 | 82.5% | 27 | The service stores project and database requests and checks quotas. The earlier login delay did not recur across 15 timed logins. Initial database receipts passed replay and conflict checks on disposable PostgreSQL. The reservation lookup passed CI. Local cancellation and quota release passed in an isolated queue. CI verified cancellation and stale receipts. One suspended unplaced project passed offline staging and metering after restore. The offline source checks reject ambiguous project dependencies. Synthetic placed reservations passed restored replay and changed placement checks. The local project rehearsal also blocks changes to the target product during import. The local restored project rejected edits, resumption, database attachment and preview by a simulated manager. The [v2 inventory](PHASE_71_SEEDS.md#hosting-suspended-inventory-v2) adds a combined capacity check. The [v3 roster check](PHASE_71_SEEDS.md#hosting-suspended-inventory-v3) reconciled two creators locally and retained inactive accounts after restore. Independent node authority and provider evidence remain open. The local direct-service settings regression rejects explicit missing required values and retains the optional repository clear behavior; API contract unchanged, verified at 1436cd3. The local cancellation recovery now holds the reviewed request until receipt reconciliation; the HTTP-only fixture passed and the exact 305d880 compiled browser check passed. The exact ec56371 compiled creation and receipt workflow, 17 installed service cases and 11 native/11 Chrome widgets passed, including review/edit, deliberate save, committed unavailable reply, exact GET-only readback, restored state, quota and roles. See the exact acceptance review below. Exact 76bff22 compiled local status lookup, suspension and restoration to configured, quota protection and read-only receipt passed. C8 at 8; no infrastructure operation. Exact 3b568f8 bounded actual reviewed local status workloads ran all four security/order modes and restricted restores with 1024 prior projects each. C13 at 7; not live infrastructure load. Exact 9039e43 full synthetic modeled recovery verified; C12 now 9. Exact 44395ee native migration history C4 8→9 (1,030 rows across 5 tables, 3 indexes); synthetic only. Exact a98ca69 C1 8→9: wheel-only exact reviewed local reservation and cancellation, restricted restore, uncertainty and read-only receipts; unsecured local profile, earlier secured checks retained; isolated synthetic evidence only. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact d6ead52 installed workload earned C13 7→8; remaining capacity acceptance external. |
| [domains](../../products/domains/README.md) | 133 | 83.1% | 26 | Claims and zone validation are local. Registrar receipts and independent TXT verification passed with simulated records. Order lookup passed CI. Local draft lifetime races and closed manual registration import passed. The draft lifetime editor passed CI. Missing ownership links now fail the local order rehearsal. The restored unpublished zone and order passed local read-only review. The local import blocks a competing product insert while validating the owner. A [two-order restore](PHASE_71_SEEDS.md#complete-closed-registration-history-v1) preserved both IDs. An audit failure on the second order rolled back the group. A local review matched eight expected IDs from 512 eligible orders before and after restore. The [multi-creator rehearsal](PHASE_71_SEEDS.md#complete-closed-registration-history-v2) checks exact roles at capture. [Customer cancellations](PHASE_71_SEEDS.md#customer-cancellations-v3) matched two sequential attempts on the same name in a disposable restore and rejected late fulfillment. The [exact lifetime comparison](ISOLATED_OPERATIONS.md#compare-an-uncertain-domains-lifetime-edit) retains the reviewed record after a lost reply. A local disposable restore reconciled the actual edit without another write. The 20 native and 20 Chrome widget cases passed at 1c2e5dc; matching metadata does not authenticate historical authorship. Verify the complete signed-in interaction and historical owner authority separately. Do not publish records. The reviewed order and exact fresh-session receipt passed the full isolated compiled gate at a718fa0; simulated manual request only, no registrar dispatch. Exact 76bff22 compiled pending local certificate renewal review, exact fresh receipt and restored scoped history passed. C8 at 8; no registrar, DNS or issuance action. Exact 3b568f8 bounded actual reviewed local renewal workloads ran four modes on restricted restored 1024 synthetic claims each. C13 at 7; no registrar or certificate issuance. Exact 9039e43 full synthetic modeled recovery verified; C12 now 9. Exact 44395ee native migration history C4 8→9 (1,034 rows across 8 tables, 2 indexes); synthetic only. Exact fd62c2e C1 8→9: manual order and certificate review/recovery with both Security states; local simulated registrar/DNS only; installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact 9a32bec [C15 8→9](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600434): complete local installed and compiled evidence as reviewed below; no external acceptance. Exact 3632042 C5 8→9: native reviewed existing unpublished IPv4 draft order, certificate and replacement API with atomic historical receipt, compiled exact reviewed values and restricted restored native transaction/replay/rollback acceptance in both Security modes; no public DNS or live registrar acceptance. Exact d6ead52 installed workload earned C13 7→8; remaining capacity acceptance external. |
| [mail_operations](../../products/mail_operations/README.md) | 132 | 82.5% | 27 | Mailboxes and routing reviews are scoped. Concurrent independent approvals and an uncertain simulated transport reply passed locally. The reviewer screen passed CI. The requester race, confirmation and separate grants passed CI. Two synthetic decisions reconciled after restore without dispatch. Offline reconciliation refused a shared legacy event across two snapshots on either side of recovery. Filtered or same-store decision replays now fail locally. Two local logins verified a separate reviewer can check a lost reply without contacting the queue. Duplicate or backdated decisions block confirmation. The local [complete history exercise](ISOLATED_OPERATIONS.md#complete-mail-operations-queue-review-history) restored both decisions while retaining a pending request with a reused queue ID. The [requester receipt](ISOLATED_OPERATIONS.md#requester-receipt-after-an-interrupted-response) matched the original approved retry and the later pending deletion offline in a local restore. The [acknowledged pending follow-up](ISOLATED_OPERATIONS.md#follow-an-acknowledged-mail-operations-request) now preserves the original review selection after a successful request. The local HTTP fixture passed with separate actors and the queue provider disconnected after approval. Compiled browser and native widget checks await CI. Evidence provenance and unknown transport outcomes remain open. Never flush a live queue or install live keys. Distinct requester and decision-maker, exact committed unavailable replies, fresh-session receipt and restored history passed at a718fa0 without dispatch. Exact 3b568f8 bounded local queue review/decision and recovery workloads ran all four modes with 1024 prior request records each. C13 at 7; transport not executed. Exact 8d22f0a composite service/auth store restore passed in both modes with all service tables, restricted roles and new sign-in; C12 now 9 only in synthetic scope. Trusted capture/routing history and real transport remain external.  Exact 69773d8 reviewed desired-state UI and historical receipt accepted: C8 8. Exact 44395ee native migration history C4 8→9 (2,314 rows across 9 tables, 3 indexes); synthetic only. Exact fd62c2e C1 8→9: local mailbox desired state review and exact restricted restored receipts in two Security profiles; transport disconnected; installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact e5f3bc7 installed lifecycle [job 165009186154](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186154) supports C15 8→9. Exact 5cf2cfb C13 7→8: four actual source-free installed mixed-load modes on independently restored synthetic stores; zero unexpected errors, exact receipts and bounded latency/RSS. No production capacity or independent operator acceptance. |
| [identity](../../products/identity/README.md) | 133 | 83.1% | 26 | The product owns session and policy checks. Recovery covered scoped audit history, MFA and revoked tokens locally. Trusted logout and unlink hooks passed local checks with a simulated issuer. Concurrent sign-out of other active sessions passed locally after restore. The independent review screen passed at a522077. The local [Identity status check](ISOLATED_OPERATIONS.md#check-identity-sign-out-after-an-interrupted-reply) verified the remaining device after selective revocation. A production event adapter is still outside the evidence boundary. Exact standalone invitation/recovery and compiled lost-reply fresh login passed on 43854f5 in addition to restricted restored both-mode rollback/race; criteria 5 and 6 at 8, 8 at 7. Real issuer and consent remain open. Exact 7a0c525 representative restored operator workload passed; C13 now 7, not production capacity. Exact 9bfe685 full synthetic modeled recovery verified; C12 now 9. Exact 8ce32ee reviewed optional local binding withdrawal accepted, C8 8; no live issuer or independently approved consent evidence. Exact 23e2136 C4 8→9: four independent native profiles (core/full optional registry, with/without Security), 3–7 indexes, six/eleven authority inventory and four full extension tables; synthetic only. Exact fd62c2e C1 8→9: local registration/recovery, restored account boundaries and scoped withdrawal in both Security profiles with no actual issuer; installed-only, no live providers. Exact 150d6a4 C7 8→9: explicit installed product-specific configuration, lifecycle, isolated restore and local core workflow; isolated configured operation only. Exact 9a32bec [C15 8→9](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600500): complete local installed and compiled evidence as reviewed below; no external acceptance. Exact 441175a [C13 7→8](#exact-441175a-four-installed-native-workload-reviews): bounded source-free installed native workload and exact restricted synthetic recovery; no production capacity evidence. |

## Evidence matrix

The column numbers follow the [agreed criteria](MASTER_PLAN.md). Each criterion has the same weight. Scores represent demonstrated capability in the tested scope. A score of ten requires complete acceptance evidence with no unresolved dependency in that category. The absence of live provider or customer evidence is intentional. Do not use live infrastructure to increase these scores.

| Product | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| imail | 9 | 8 | 8 | 9 | 9 | 9 | 9 | 9 |
| office | 9 | 9 | 8 | 9 | 8 | 9 | 9 | 8 |
| accounting | 9 | 9 | 8 | 9 | 9 | 8 | 9 | 9 |
| business_documents | 9 | 9 | 8 | 9 | 9 | 8 | 9 | 8 |
| billing | 9 | 9 | 8 | 9 | 8 | 8 | 9 | 8 |
| hosting | 9 | 9 | 8 | 9 | 8 | 8 | 9 | 8 |
| domains | 9 | 9 | 8 | 9 | 9 | 8 | 9 | 8 |
| mail_operations | 9 | 9 | 8 | 9 | 8 | 8 | 9 | 8 |
| hardware | 9 | 9 | 8 | 9 | 9 | 8 | 9 | 8 |
| customer_operations | 9 | 9 | 8 | 9 | 9 | 9 | 9 | 9 |
| developer | 9 | 9 | 8 | 9 | 9 | 8 | 9 | 8 |
| identity | 9 | 9 | 8 | 9 | 8 | 8 | 9 | 8 |
| security | 9 | 9 | 8 | 9 | 8 | 8 | 9 | 8 |
| operations | 9 | 9 | 8 | 9 | 8 | 8 | 9 | 8 |

| Product | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| imail | 9 | 7 | 8 | 9 | 8 | 8 | 9 | 9 |
| office | 9 | 7 | 8 | 9 | 8 | 8 | 9 | 8 |
| accounting | 9 | 7 | 8 | 9 | 8 | 8 | 9 | 9 |
| business_documents | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| billing | 8 | 7 | 8 | 9 | 8 | 8 | 9 | 8 |
| hosting | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| domains | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| mail_operations | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| hardware | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| customer_operations | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| developer | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |
| identity | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 9 |
| security | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 9 |
| operations | 8 | 6 | 8 | 9 | 8 | 8 | 9 | 8 |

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
11. **Deployment** — 7 for source package verification and separate CI builds; 8 for the independently reviewed unpublished compiled first-party package installation evidence defined in the existing closure register. Complete third-party dependency closure, independently accepted release artifacts, rollback and live cutover/operating history are not established.
12. **Backup and recovery** — 9 for full synthetic Accounting table comparison in CI. 8 for service table comparisons, encrypted document or queue reopening, or scoped security audit reads after restore. 7 for metadata-only datasets. No external recovery or production volume test.
13. **Performance** — 6 for measured local session latency on a small fixture. 5 where the single password login exceeded two seconds under contention. This is a review flag, not a contractual threshold.
14. **UI and UX** — 8 for native workflows with focused browser coverage. 7 for a smaller native task. 6 for the shared responsive sign-in and overview. Manual keyboard, screen-reader and device evaluation remains open.
15. **Automated testing** — 9 for native and service regressions plus product integration coverage. 8 when standalone tests and shared integration checks cover narrower workflows. Skipped cases stay separate.
16. **Documentation** — 9 for extensive native setup, migration and workflow guidance. 8 for product-specific setup plus the common operations and evaluation guides. There is no signed operator acceptance.

## What would change the current scores

Use the [criterion closure register](GAP_REGISTER.md) for one proposed acceptance definition per reviewed cell and the product-specific priorities. It is generated from this matrix by `python -m scripts.independence.criterion_gaps`; `--check` rejects stale coverage. Proposed local, mixed and external next steps do not assign points. The register retains all 224 reviewed values and distinguishes the 152 milestone from the 159 completion gate.

The checker verifies arithmetic, coverage and the raw 159-point gate. It does not award points for elapsed time, commits or a successful workflow. Reassess the affected criteria from the exact revision after each change. Record the old value, new value, test and remaining limitation. The 152-point milestone and all prior failures remain visible. The historical highest examples before the compiled kit review totaled 134/160 (9, 9, 8, 9, 9, 9, 8, 9, 9, 7, 7, 9, 6, 8, 9, 9 in criterion order). That historical comparison left 25 points between those examples and the 159-point target. The scale remains 160. Higher ratings require additional independently reviewed evidence. Never treat undocumented increments as earned.

The following tasks address identified gaps. Passing one task does not establish overall readiness. The browser review below addresses criterion 14 only. The existing automated tests use synthetic responses. They cannot establish device or human accessibility acceptance.

- **iMail** — Recover a message, attachments and pending send after a lost response. Further evidence must cover independent mailbox provenance, recipient acceptance and queue reconciliation without resending.
- **Office** — Reopen edited encrypted documents after recovery under the correct owner. Further evidence must cover historical delegation, key custody and rotation evidence.
- **Accounting** — Reconcile a restored ledger using restricted roles and profile slow company reads. Further evidence must cover approved historical chart and journal ownership, drift and opening balances.
- **Business Documents** — Correct a delivery and resolve an uncertain save without duplicate numbering. Further evidence must cover historical issuer, series and revision continuity.
- **Billing** — Check trial dates, capacity and plan alternatives with a failed meter. Further evidence must cover plan administration, authoritative subscription history and reconciliation.
- **Customer Operations** — Claim a ticket and resolve a conflicting application review. Further evidence must cover prior staff authority, approved and repeated decisions and attachments.
- **Developer** — Review access and register a scoped client with a failed dependency. Further evidence must cover independently complete owner inventory and grant policy history.
- **Security** — Request and independently approve a role, then verify withdrawal after restore. Further evidence must cover policy history, complete decision authority and centrally revoked sessions.
- **Operations** — Recheck an incident after losing the reply to an acknowledgement. Further evidence must cover server ownership and durable historical incident decisions.
- **Hardware** — Verify maintenance, retirement and acknowledgement against the chosen device. Further evidence must cover site authority and historical telemetry attribution.
- **Hosting** — Check and cancel a reservation while quotas change. Further evidence must cover independent node ownership, suspended placement and provider reconciliation.
- **Domains** — Verify an order and change a draft zone lifetime without publishing. Further evidence must cover historical claims, changes in creator authority over time and renewals.
- **Mail Operations** — Request and separately confirm a queue decision after a lost reply. Further evidence must cover trusted capture, unknown transport outcomes and historical routing authority.
- **Identity** — Review sessions and revoke only the other sessions. Further evidence must cover link consent, revocation history and independently validated issuer events.

## Browser evidence at 89a0dad

At [89a0dad](https://github.com/ithute-stak/ithute/commit/89a0dadb1acff2c1ad8b178c3e9d25a63b0151d7) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52751705949) passed. The eleven additional standalone suites passed 142 product-specific widget tests on each platform. The shared login suite also passed all eight Chrome cases, including both security modes, failed requests and cross-product cancellation. The focused browser tests exercise the same product screens and interactions as the native tests. This meets the existing 8-point description for criterion 14. The earlier 7-point rating reflected narrower native coverage. iMail, Accounting and Office already held 8 and remain unchanged. No other criterion changed. Simulated responses do not establish live delivery, manual accessibility or device acceptance.

- [billing](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423574) — Trial date boundaries and keyboard plan comparison with a failed meter. 10 native and 10 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [business_documents](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423613) — Keyboard correction, delivery receipt validation and explicit retry after an uncertain save. 19 native and 19 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [customer_operations](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423696) — Keyboard ticket claim and application review bound to the selected plan and period. 10 native and 10 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [developer](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423864) — Client registration and reviewer confirmation with stale-response handling. 12 native and 12 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [domains](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423694) — Keyboard order lookup, strict order years and a narrow draft lifetime edit. 12 native and 12 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [hardware](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423714) — Device maintenance, retirement confirmation and incident acknowledgement. 30 native and 30 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [hosting](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423617) — Narrow reservation cancellation and conflicting receipts. 7 native and 7 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [identity](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423807) — Review and revocation of other sessions with current-session protection. 5 native and 5 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [mail_operations](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423661) — Separate queue review and rejection of mixed snapshots. 12 native and 12 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [operations](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423716) — Threshold edits and recovery after a lost incident response. 16 native and 16 Chrome tests passed. Criterion 14 moved from 7 to 8.
- [security](https://github.com/ithute-stak/ithute/actions/runs/52751705949/job/163271423724) — Audit pagination and scoped role proposals at 320 pixels. 9 native and 9 Chrome tests passed. Criterion 14 moved from 7 to 8.

The [tenant repeat](PERFORMANCE.md#tenant-isolation-repeat-at-89a0dad) covered 84 logins. Earlier timing flags remain. The Accounting directory replacement, conflict and search cases passed at 7ffe272.

## Cross-browser corrections under review

At [b78cc48](https://github.com/ithute-stak/ithute/commit/b78cc4838652e8566506847e076cc7212d00ba68), [18 of 20 architecture jobs passed](https://github.com/ithute-stak/ithute/actions/runs/52750373325). The new browser checks caught two false confirmations despite green native tests. [Business Documents](https://github.com/ithute-stak/ithute/actions/runs/52750373325/job/163266572776) passed 19 native cases and 18 of 19 Chrome cases. [Domains](https://github.com/ithute-stak/ithute/actions/runs/52750373325/job/163266572840) passed 12 native cases and 11 of 12 Chrome cases. Chrome represents the JSON numbers `1.0` and `1` identically once decoded. Both contracts now check the source tokens and the test fixtures retain literal `1.0` on the wire. Fractional fields on unrelated routes stay supported. Both failures were resolved in the 89a0dad rerun.

Both shared keyboard paths passed on Chrome. The additional failed-login cases exercise a product change during a pending request and an explicit retry after a 401, 429 or 503. The retry tests confirmed that credentials, provider errors and previous product state stay cleared.

## Verification record
- At [1c2e5dc](https://github.com/ithute-stak/ithute/commit/1c2e5dcb26168b62ee231f8ee0312deaa85bdc5e), 15 of 16 exact-SHA workflows and 19 of 20 architecture jobs succeeded; the sole failure is detailed here. The [Domains standalone job](https://github.com/ithute-stak/ithute/actions/runs/52921748019/job/163843919498) passed 17 backend, 20 native and 20 Chrome tests. The [host regression job](https://github.com/ithute-stak/ithute/actions/runs/52921748019/job/163843273466) reported 1 failed, 1,167 passed and three warnings. The existing payslip test failed because the substring `6000` appeared in a synthetic opaque employee ID. The listing returned only ID, revision, timestamp and caption, not the salary. Preserve this failure. The correction deliberately chooses a synthetic mailbox whose stable employee UUID contains those digits and asserts the exact public metadata shape and values. The standalone document-store regression additionally verifies owner isolation and that salary remains available only in the owned detail. There is no change to application privacy behavior. The direct encrypted SQLite archive fixture reproduced the collision and passed the corrected checks. All 13 Business Documents backend tests passed locally. The full host regression requires CI because the local reconstructed workspace lacks the host service tree. Keep Business Documents at 123/160 and Domains at 120/160; no score increase based on this testing correction.
- [305d880](https://github.com/ithute-stak/ithute/commit/305d8800189f0574d0e21284335f03d2cc09f9e5) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52919736861) on the exact draft SHA. The [compiled narrow Chromium check](https://github.com/ithute-stak/ithute/actions/runs/52919736861/job/163836731938) verified one committed cancellation, a synthetic 503 reply, a matching offline receipt, sign-out and unchanged audit history. The standalone Hosting job passed all 15 backend tests and native and Chrome widgets. The previous local pending checks are now verified; retain 120/160.
- The [exact Domains lifetime comparison](ISOLATED_OPERATIONS.md#compare-an-uncertain-domains-lifetime-edit) passed the local backend and restored response-loss tests. The [larger synthetic read fixture](PERFORMANCE.md#exact-domains-draft-lifetime-comparison) verified 1,000 exact metadata reads. The expanded standalone widget tests await CI; all 224 scores remain unchanged.
- [1436cd3](https://github.com/ithute-stak/ithute/commit/1436cd3c1c57671dc9d9514e3ba832b621549c99) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52915120111). The Identity recovery job confirmed the 14 stale receipt restores and signed logout checks. The Hosting direct-service setting checks also passed.
- The cancellation panel now preserves an unresolved request while the result is uncertain or its receipt conflicts. It disables the request field and blocks a new review until a matching queued or cancelled receipt, or an access denial, resolves the outstanding comparison. A fresh review of a matching queued reservation remains available and still requires confirmation. The narrow widget checks cover changed ownership, storage, extra fields and repeated receipt reads. The new compiled browser exercise restores a queued reservation, cancels it through the real local HTTP service, replaces the successful reply with a synthetic 503, then reads its receipt with the plan provider unavailable. The fixture checks that the second operator cannot read the receipt, quota returns to its prior baseline, exactly two audit events remain, and the original source and committed target are unchanged by subsequent reads. The HTTP-only fixture and all 15 local Hosting backend tests passed. The compiled Flutter browser and widget checks await CI. Keep Hosting at 120/160 under the existing rubric. Browser automation uses synthetic accounts and an isolated service. Historical placement ownership, operational provider validation, manual assistive technology acceptance and production-volume timings remain open.
- [4eede05](https://github.com/ithute-stak/ithute/commit/4eede05a427ae3f78a3f103d568596a2bb265b87) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52897954345). The [Identity recovery job](https://github.com/ithute-stak/ithute/actions/runs/52897954345/job/163766150362) confirmed 14 link and withdrawal exercises and 14 signed logout checks with security off and on, including concurrent delivery and replay.
- The old comparison accepted an Identity copy that was missing a signed logout receipt. A redelivery was accepted as new because the original event had no active session to revoke and left no logout audit entry. The [receipt comparison](ISOLATED_OPERATIONS.md#recover-signed-logout-receipts) now requires an independent inventory when the extension exists. Locally `python -m scripts.independence.test_identity_recovery` passed 14 stale receipt rehearsals, 14 restored link histories and 14 signed logout exercises with disposable PostgreSQL and a simulated issuer. Each older copy retained one receipt. The [v1 rehearsal](PHASE_71_SEEDS.md#signed-logout-receipts-v1) added only the missing second receipt, rejected conflicting records and source changes, verified rollback and refused a competing writer. Replaying the event preserved a pending exchange and the subsequent signed-in session. A fresh revocation succeeded. Keep Identity and Security at 8/10 each on criteria 3 and 12. This covers retained receipts on security-enabled copies. Original consent, unaudited legacy stores, provider ordering and independent capture remain unresolved.
- [30e2e14](https://github.com/ithute-stak/ithute/commit/30e2e14762984bec4e3f7432c1dfff16db3de00f) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52895863282). The [offline recovery job](https://github.com/ithute-stak/ithute/actions/runs/52895863282/job/163759221061) verified Office split creators, concurrent changes, rotation and replay. It checked a shared iMail domain, two mailbox events, four multipart messages and eight files.
- [Signed Identity logout](ISOLATED_OPERATIONS.md#verify-signed-identity-logout-in-isolation) now validates the product and tenant in each signed event before the existing local revocation. The disposable PostgreSQL test covers all 14 products with security off and on. It checks the other tenant, password access, pending and completed SSO, duplicate delivery, conflicting claims, a failed audit, expiry and a new sign-in after revocation. Retain criterion 3 at 8/10 and criterion 9 at 8/10 for Identity and Security. The new receiver is an optional local component. Simulated delivery leaves provider propagation, key rotation and post-restore receipt continuity unverified. Keep all other scores unchanged.
- [b55d0d7](https://github.com/ithute-stak/ithute/commit/b55d0d7d7403f8128e1cc10125168fabb718989c) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52892343374). The [Hosting job](https://github.com/ithute-stak/ithute/actions/runs/52892343374/job/163747865589) passed 14 backend, eight native and eight Chrome tests. [Recovery checks](https://github.com/ithute-stak/ithute/actions/runs/52892343374/job/163747865256) verified four Hosting receipts after restore and rejected a changed actor.
- Run the [hosted creation checks](ISOLATED_OPERATIONS.md#hosted-office-and-imail-creation-checks) with synthetic data. The optional [v3 projection](PHASE_71_SEEDS.md#hosted-creation-evidence-v3) reconciles the original domain and internal mailbox creation events against the respective creators. A second writer changed a membership after the first Office insert. The previous rehearsal accepted it. Hosted preview, copy, replay and key changes now recheck the sealed history, both directories and any authority evidence through fresh snapshots before releasing the savepoint. Local Office tests covered two tenants, four original events, separate creators, concurrent changes, rollback, restored replay and key rotation. The iMail rehearsal checked a shared domain, two mailboxes, four multipart messages and eight files, including rejection of a duplicate event and changes during the copy. Keep iMail at 131 and Office at 127 out of 160. Matching creation records and recovery checks still leave historical grants, independent source custody, iMail transport acceptance and Office key custody unresolved.
- [c9eeefc](https://github.com/ithute-stak/ithute/commit/c9eeefcf5afcb6a1df72366270f1f19f4dd5adfa) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52890393728). The [compiled Customer Operations check](https://github.com/ithute-stak/ithute/actions/runs/52890393728/job/163740742303) verified the second reviewer won, a stale approval returned 409 and an offline receipt identified the recorded decision. The [standalone job](https://github.com/ithute-stak/ithute/actions/runs/52890393728/job/163741286838) passed 19 backend, 18 native Flutter and 18 Chrome tests. [Production Safety CI](https://github.com/ithute-stak/ithute/actions/runs/52890393684) passed on the second attempt after Docker Hub returned 502 while downloading PostgreSQL for the disposable Auth test.
- The [Hosting cancellation receipt](ISOLATED_OPERATIONS.md#hosting-cancellation-after-restore) matched the original requester and both events after an interrupted reply. Four parallel local reads matched an independently restored copy without contacting the plan or placement services. A second manager received 404. A conflicting cancellation actor returned 409. All product tables remained unchanged during reads. The native recovery matched five tables and 16 rows. All 14 backend tests and the v1, v2 and v3 suspended-project drills passed locally. Hosting stays at 120/160. Recovery remains 8 because a synthetic cancellation does not establish historical node ownership or external placement. UI stays at 8 pending manual acceptance. The narrow-screen receipt test still requires CI evidence. Customer Operations stays at 123/160 pending independent staff history, attachments and broader operator coverage. All 224 scores remain unchanged.
- [32be064](https://github.com/ithute-stak/ithute/commit/32be064d909caf9949181470b59ddb4e3a5d56a3) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52888175691). The [compiled Billing check](https://github.com/ithute-stak/ithute/actions/runs/52888175691/job/163733414328) recovered a committed save after a simulated 503, read the receipt without another save and withdrew the draft with the meter offline. Accounting and Hardware passed in the same job. [Delivery v1 and v2](https://github.com/ithute-stak/ithute/actions/runs/52888175691/job/163734021839) passed replay, concurrency, rollback and restore including three annual counters. Billing and Business Documents remain at 123/160 pending broader administration, independent issuer evidence and manual acceptance.
- The Customer Operations tests reproduced three incorrect 200 responses before the fix. A reviewer without current read access could submit a decision, inconsistent history allowed a write and a different reviewer could claim an identical rejection. The [reviewed path](ISOLATED_OPERATIONS.md#verify-a-customer-operations-decision-after-an-interrupted-reply) now checks both grants and licences, original events and decision attribution. The legacy decision API is unchanged. All 19 local backend tests passed. Original and alternate reviewers racing a replay received 200 and 409 respectively with a simulated outage. One trial and one review notice remained. A competing approval and offline status read also passed over loopback HTTP. A disposable restore matched ten tables and 19 rows. Both application receipts reopened without a provider. The pending, approved and rejected mapping rehearsals passed separately, as did the support assignment race. The updated load fixture retains the applicant on a real creation event. Across all products 420 sequential and 5,600 concurrent reads passed locally. The Customer Operations concurrent p95 was 108.72 ms with a 388.15 ms maximum. This test uses small local datasets. Customer Operations remains at 123/160. Security stays at 8 because one corrected review path leaves central revocation and historical decision authority open. Recovery stays at 8 because the drill covered two synthetic decisions without an independently sourced history of repeated reviews or attachments. UI remains at 8 pending human keyboard, device and screen-reader acceptance. The [compiled competing approval test](ISOLATED_OPERATIONS.md#competing-customer-operations-reviewers-in-chromium) needs its own CI result. No points were added for test counts.
- [75de040](https://github.com/ithute-stak/ithute/commit/75de040dd8969b312976326470e9162d48641778) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52884317025). The [mixed workload](https://github.com/ithute-stak/ithute/actions/runs/52884317025/job/163721210926) verified 400 sign-ins and 3,200 reads in four products with security enabled. The largest times were 504.51 ms for a Domains sign-in and 110.99 ms for a Hardware read. The [compiled browser checks](https://github.com/ithute-stak/ithute/actions/runs/52884317025/job/163720466573) passed Accounting recovery and Hardware maintenance. The local and CI measurements keep performance at 5 in the four previously flagged products. These samples do not establish a representative load.
- The local [annual delivery rehearsal](PHASE_71_SEEDS.md#business-documents-annual-delivery-counters-v2) rejected deferred keys after the old preview accepted a deferrable series primary key. Both v1 and v2 passed. Two writers produced one three-note insertion and one replay. The restored counter for a year with no note preserved its reservation. Business Documents recovery remains 8. Several years for one issuer do not establish historical authority, handling of deleted documents or key custody.
- The [Billing draft fixture](ISOLATED_OPERATIONS.md#compiled-billing-draft-recovery) passed over local HTTP. A simulated 503 after commit left an independently readable decision. The meter was offline during the receipt check and withdrawal. Only draft history changed. Draft and trial tests passed with MFA off and on. The compiled browser sequence requires separate CI evidence. Keep Billing frontend at 7 and UI at 8 pending broader catalog administration and manual accessibility evidence. Billing and Business Documents both remain at 123/160. No scores changed.
- [2081192](https://github.com/ithute-stak/ithute/commit/2081192e9ed8af23ab88d3a72fe31edf7e11cf95) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52882149997). The [compiled Hardware browser test](https://github.com/ithute-stak/ithute/actions/runs/52882149997/job/163713243047) signed in, cancelled, received a conflict, cleared the refreshed window once and signed out. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52882149997/job/163714053743) passed concurrent Hardware reviews and the Accounting chart drift, conflict and restore tests. Hardware retains frontend 7 and UI 8. The focused workflow does not demonstrate a complete inventory editor or manual device acceptance. The unused flat chart rehearsal leaves Accounting recovery at 9. Historical balances remain unverified.
- The [mixed workload](PERFORMANCE.md#concurrent-operator-reads-during-sign-in) completed locally in both product orders with security off and on. None of 1,600 timed sign-ins or 12,800 reads exceeded two seconds. The tests checked tenant data, product read permissions, post-logout denial, revocation and expiry cleanup. With security enabled they reconciled devices and actor-specific login and logout counts. Retain performance at 5 for Hosting, Domains, Hardware and Mail Operations. The small synthetic workloads cannot settle the prior contention results on different machines. No changes to earned points or thresholds.
- [2ef7867](https://github.com/ithute-stak/ithute/commit/2ef7867c8953abfc15e26ce2b860d93d33847da0) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52879722520). [Accounting in Chromium](https://github.com/ithute-stak/ithute/actions/runs/52879722520/job/163705195359) verified both simulated SSO modes, invitation without grants, recovery with prior session revocation, retained MFA, company scope and logout. [Office recovery](https://github.com/ithute-stak/ithute/actions/runs/52879722520/job/163706176136) rejected foreign dependencies and deferred identity before decryption and passed isolated and hosted key rotation. Retain Accounting authentication at 8 and total at 131/160. The native UI now has direct lifecycle evidence, but independent review of the complete native integration remains open. The Office source checks strengthen recovery at 8 and leave its total at 127/160. They cannot establish historical ownership or key custody.
- The local [reviewed maintenance](ISOLATED_OPERATIONS.md#reviewed-hardware-maintenance) test rejected an old confirmation after a clear and restart with the same deadline. The local [chart check](PHASE_71_SEEDS.md#accounting-corporate-chart-v1) refused an unmapped company identifier. Hardware retains frontend 7, business functionality 7, UI 8 and 121/160. These checks cover a focused editor and an unused chart. Neither proves complete inventory operations, assistive technology acceptance or historical accounting authority. All 224 scores are unchanged.
- [61381d9](https://github.com/ithute-stak/ithute/commit/61381d9beccbe87263d6b155a091c325a45298b9) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52876599739). The [compiled Accounting test](https://github.com/ithute-stak/ithute/actions/runs/52876599739/job/163694834244) passed both simulated Identity flows, including pending access denial, the submitted factor, company isolation, replay rejection and sign-out. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52876599739/job/163695611525) passed all 14 retained role rehearsals and the disabled Developer inventory for two owners. The browser used a local synthetic issuer. External provider acceptance and independent review of the full account lifecycle remain open. Retain Accounting authentication at 8, UI at 8 and total at 131/160.
- The Office rehearsal reproduced acceptance of a foreign cascade dependency on a disposable target. After the fix the isolated test rejected incoming and outgoing links and deferred identity before decoding, including a linked copy with matching encrypted content. Office recovery remains 8 and the total remains 127/160. The test provides no evidence of historical delegation or independent key custody.
- The [8ffdc63 compiled test](https://github.com/ithute-stak/ithute/actions/runs/52874808189/job/163688884649) verified that the pending handoff could not resolve, then timed out comparing the obscured field after typing. The browser never submitted a code in that run. The local event and HTTPS checks support the revised test only. Retain Accounting authentication at 8 and UI at 8 pending independent assessment of the compiled workflow. No score changes.
- [3e14345](https://github.com/ithute-stak/ithute/commit/3e143458d938d92b69b9ef5bf020f285a28554a2) reached both redirects with the complete company ID. The [browser job](https://github.com/ithute-stak/ithute/actions/runs/52872916722/job/163682548086) failed after the expected 401 challenge because the test counted an unfinished SSO exchange as an authenticated session. The local HTTPS test now checks pending state, resolver refusal, device registration, rotation and logout directly. Accounting stays at 131/160 pending compiled lifecycle and independent evidence review. Developer stays at 122/160 after the [multi-owner inventory step](https://github.com/ithute-stak/ithute/actions/runs/52872916722/job/163683502126) passed. Completeness before capture remains unverified. All matrix values are unchanged.
- [b46d213](https://github.com/ithute-stak/ithute/commit/b46d213b1b284fb11ceae127cc21780889d5bfb4) passed 262 native and 269 Chrome standalone tests. The [compiled Accounting check](https://github.com/ithute-stak/ithute/actions/runs/52871102862/job/163676494877) passed the first simulated sign-in, replay rejection and logout. The second pass timed out before another methods request. This leaves the compiled MFA flow unverified at that revision. The follow-up checks real focus and the full input value before submission and requires zero sessions while the second factor is pending. Authentication remains 8 for Accounting pending separate evaluation.
- [Developer inventory v2](PHASE_71_SEEDS.md#developer-inventory-across-owners-v2) locally reconciled three disabled registrations across two owners after concurrent apply, rollback and restore. This proves neither the completeness of an original capture nor an external operator's authority. Developer recovery remains 8 and its total remains 122/160. No product was rescored.
- [80b8529](https://github.com/ithute-stak/ithute/commit/80b85299be65e65700fe8eeff2403f244ce970c1) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52868022146). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52868022146/job/163666624135) passed 45 native, 45 Chrome and 117 service cases. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52868022146/job/163666623781) verified Accounting registration, recovery and simulated Identity with MFA off and on, plus Customer Operations approval and profile reconciliation after restore. Standalone Flutter passed 262 native and 269 Chrome tests across the catalog. Those results predate the new [compiled browser check](ISOLATED_OPERATIONS.md#accounting-compiled-browser-check) and [retained grant review](ISOLATED_OPERATIONS.md#retained-role-assignments-across-policies).
- In disposable local tests, HTTPX completed Accounting's loopback HTTPS exchange with and without MFA. The compiled app and its accessible controls require separate browser verification in CI. Accounting stays at 131/160 with authentication at 8 pending evidence review. All 14 products passed the three-period role rehearsal, including missing approval, changed rights and unresolved requests. It cannot prove the authority of an actual historical reviewer. Security stays at 123/160 with security and recovery both at 8. No matrix entries changed.
- [8f87346](https://github.com/ithute-stak/ithute/commit/8f87346d3b826cd4bd65e8b0de7dcc19d7ee7742) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52865666898). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52865666898/job/163659082471) passed 38 native, 38 Chrome and 117 service tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52865666898/job/163659082003) verified invitation and recovery replay in both security modes. Standalone Flutter passed 255 native and 262 Chrome cases. The backend passed 1,168 cases with three warnings. This revision precedes the optional Identity browser changes.
- Accounting remains at 131/160, with authentication at 8. The [Identity exercise](ISOLATED_OPERATIONS.md#accounting-identity-return) tested a simulated callback and actual membership checks locally. Verify the new UI and a complete browser redirect separately. Customer Operations stays at 123/160, with recovery at 8. The [inactive history exercise](PHASE_71_SEEDS.md#inactive-approved-trial-history-v1) rejected profile drift in the initial and restored stores. This does not establish historical authority or coverage of repeated decisions.
- [86118e5](https://github.com/ithute-stak/ithute/commit/86118e53142a5df0d6ff7e8645150e9739d46108) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52862860880). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52862860880/job/163649296259) verified all 14 backend installations, clean-account checks, reverse HTTP samples and delivery recovery. The [sustained local HTTP sample](PERFORMANCE.md#sustained-local-http-at-86118e5) passed all 1,400 logins. Developer peaked at 1,714.08 ms. Criteria 11 and 13 retain their scores for each product pending release installation evidence and representative load review. The backend passed 1,168 cases with three warnings. Standalone Flutter passed 246 native and 253 Chrome tests.
- Accounting authentication remains 8/10 and the reviewed total stays 131/160. The [one-use code checks](ISOLATED_OPERATIONS.md#accounting-invitation-and-recovery) exercise registration and reset locally with both security settings. Check the Flutter UI separately on the new head. Optional Identity still lacks an integrated Accounting flow. Company permissions and trusted code issuance remain independent.
- [e23c995](https://github.com/ithute-stak/ithute/commit/e23c995c4fbe603e8d480f1fed1c447eaad26c51) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52861118560). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52861118560/job/163643727812) verified the three closed Billing periods, Hosting cancellation and both Mail Operations restore formats. The 1,400 sustained and 84 short in-process sign-ins peaked at 373.35 and 362.66 ms. Backend regression passed 1,168 with three warnings. Standalone Flutter passed 246 native and 253 Chrome tests. These results predate the clean-account change.
- Local [backend wheel verification](ISOLATED_OPERATIONS.md#offline-installed-backend-verification) checked each product in a separate temporary installation. The [HTTP comparison](PERFORMANCE.md#paired-sign-ins-over-local-http) covered 168 sign-ins across the 14 product identities. Criteria 11 and 13 retain their previous ratings. These checks cover development wheels and loopback requests. Release installation, operating history and representative device and load evidence remain outstanding.
- [2f97b2b](https://github.com/ithute-stak/ithute/commit/2f97b2b90442b0d391870e28dbe22a607c411208) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52857363251). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52857363251/job/163630921889) passed 29 native and 29 Chrome tests, including password and MFA access, plus 117 backend tests with services. Backend regression passed 1,168 tests with three warnings. The 1,400 sustained and 84 short sign-ins peaked at 548.59 and 418.64 ms respectively. Retain earlier exceptions. Accounting criterion 2 stays at 8 until the lifecycle and optional Identity workflows have integrated evidence.
- Local [chronology challenges](ISOLATED_OPERATIONS.md#time-checks-after-a-mail-operations-or-hosting-restore) and [delivery](PHASE_71_SEEDS.md#business-documents-delivery-notes-v1) and [Billing](PHASE_71_SEEDS.md#billing-ownership-checks-for-usage-and-closed-subscriptions) staging checks, including [three closed periods](PHASE_71_SEEDS.md#billing-complete-closed-periods-v3), strengthen criteria 4 and 12 within the current scope. No additional points. Recorded history cannot prove external queue delivery, node placement, historical issuer authority or entitlement to charge. All 14 scores remain below both milestones.
- [eb5e607](https://github.com/ithute-stak/ithute/commit/eb5e60724ec5ab0c0e0d14bb800d88ec3bc02e7b) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52855503703). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52855503703/job/163624248241) verified the 18 dependency vetoes and the two-creator inventory rollback, concurrent replay and restore for Hardware and Operations. The subsequent [Accounting session drill](ISOLATED_OPERATIONS.md#accounting-password-session-verification) tests password access with and without MFA and tenant-specific membership. Independent browser acceptance, lifecycle and optional Identity UI coverage remain open. Accounting stays at 131/160 with authentication at 8/10. All 224 criterion values remain unchanged.
- [4449f3d](https://github.com/ithute-stak/ithute/commit/4449f3daaaa7599bf853245785cf738a43b41a45) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52853395208). The standalone jobs ran 15 Office, nine Billing and 17 Domains backend tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52853395208/job/163617249145) exercised restored stores and tenant isolation. The [complete inventory rehearsal](PHASE_71_SEEDS.md#complete-retired-inventory-v2) covers two synthetic creators and partial restores. Hardware stays at 121/160 and Operations at 122/160. No independent equipment ownership or historical provider evidence was supplied. The [repeat measurements](PERFORMANCE.md#product-reads-with-verified-domains-fixtures) exercise specific reads and leave all 224 criterion values unchanged.
- [5f7db12](https://github.com/ithute-stak/ithute/commit/5f7db1264053da9660a5b1a5ce5eecd5f3a43293) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52850965282). The [backend job](https://github.com/ithute-stak/ithute/actions/runs/52850965282/job/163608221703) passed 1,168 host tests with three warnings and seven standalone iMail tests, including concurrent Dovecot paging and attachment isolation. The subsequent local [Office restore](ISOLATED_OPERATIONS.md#restored-office-revision-and-format-checks), [Billing replay](ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) and [Domains guard](ISOLATED_OPERATIONS.md#domains-ownership-checks-after-restore) checks improve correctness within existing evidence levels. Office stays at 127/160, Billing at 123/160 and Domains at 120/160. Independent key custody, historical commercial terms and previous claim authority remain unverified. All 224 criterion values stay unchanged.
- [6207099](https://github.com/ithute-stak/ithute/commit/6207099458c3b4b98db36fdd7fb65b87ab6cf3d6) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52847332622). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52847332622/job/163596972907) verified read-only reconciliation of approved applications and preserved both events, terms and dates of an inactive trial through concurrent import, rollback and restore. The subsequent [iMail page measurements](PERFORMANCE.md#standalone-imail-inbox-paging) cover synthetic access, isolation and request counts. The short samples leave sustained capacity, independent mailbox provenance and transport acceptance open. iMail remains at 131/160. All 224 criterion scores are unchanged.
- [5bd8427](https://github.com/ithute-stak/ithute/commit/5bd8427a6e2141a9d8ba7a11e5cc61686ec4089c) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52845513795). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52845513795/job/163590891281) ran 117 tests with database services, rejected seven routine changes and reverified reader coverage. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52845513795/job/163590890866) checked pending and rejected applications and both support thread versions. The subsequent local archive rehearsal added a single original approval without creating a new trial. Customer Operations remains 123/160, with database and recovery both 8/10. It still needs independent historical authority and broader mapping coverage. Billing remains 123/160. The archive never activates a plan.
- [41d42b6](https://github.com/ithute-stak/ithute/commit/41d42b655a018adb8dae81a7db0df3c20c984af1) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52842867456). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52842867456/job/163581517371) verified locked-row cleanup for all products with security off and on. The [shared job](https://github.com/ithute-stak/ithute/actions/runs/52842867456/job/163581517390) verified 1,400 sign-ins across 14 disposable stores. See the [timing comparison](PERFORMANCE.md#bounded-cleanup-repeat-at-41d42b6). The subsequent [Accounting checks](ISOLATED_OPERATIONS.md#accounting-runtime-permissions-after-restore) compare permissions on 23 routines before selecting any company. Database and recovery stay at 9/10 each, security at 8/10 and Accounting at 131/160. Customer Operations remains at 123/160. The new [participant checks](PHASE_71_SEEDS.md#customer-operations-destination-evidence) detect local access records, while historical authority and the mapping for prior approved decisions remain open. Full source ownership, function integrity and operational approval require independent evidence.
- [2153d91](https://github.com/ithute-stak/ithute/commit/2153d911ce99eebcdec35aaa2c0b9c7e67c4eca9) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52838664399). The [Mail Operations client](https://github.com/ithute-stak/ithute/actions/runs/52838664399/job/163567499110) passed 15 native and 15 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52838664399/job/163567498541) checked requester and reviewer reads after restore with the queue disconnected. The 40 reviewer reads had a p95 of 41.92 ms. This verifies local receipts and leaves external action and independent reviewer evidence open. The new [expiry drill](ISOLATED_OPERATIONS.md#expired-invitations-and-sign-in-state) passed locally in both security modes across all 14 products. The [paired sign-in samples](PERFORMANCE.md#sustained-paired-sign-ins) exercise two concurrent tenants. Existing performance exceptions and all 224 scores stand pending representative workloads and independent review.
- [93544ca](https://github.com/ithute-stak/ithute/commit/93544cac1565226f2f4a324a5b01eae47448134b) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52836559019). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52836559019/job/163560148390) verified the [source trial review](PHASE_71_SEEDS.md#approved-application-review-v1), including the split transaction, terms changes, concurrent replay and restored copy. The subsequent local Mail Operations checks isolated the requester's saved review from the separate approval flow. Mail Operations retains 8/10 for recovery and 6/10 for business functionality, or 120/160 overall. A local decision cannot prove an external outcome.
- [1bdd927](https://github.com/ithute-stak/ithute/commit/1bdd92715d7ae63dd6d6c639493de252ccd19d27) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52834479013). The [Security client](https://github.com/ithute-stak/ithute/actions/runs/52834479013/job/163553178888) passed 14 native and 14 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52834479013/job/163553178366) verified pending receipt isolation across all 14 products. The local [approved trial review](PHASE_71_SEEDS.md#approved-application-review-v1) checked one customer application, two original audit events, all 52 plan fields and one unchanged trial. Destination history and independent evidence of authority remain open. Customer Operations and Billing retain 8/10 for database ownership and 8/10 for recovery. Both remain at 123/160. Security retains 8/10 for UI and UX and 123/160 overall. No historical authority or accessibility acceptance was inferred.
- [e9fd112](https://github.com/ithute-stak/ithute/commit/e9fd1120d0bd566a5f5872ee138730885c51e9cb) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52832335580). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52832335580/job/163545748826) confirmed both single-policy and two-period recovery for all 14 products. The subsequent local [pending role check](ISOLATED_OPERATIONS.md#check-a-pending-role-proposal) matched a new proposal in all 14 adapters without creating an extra audit event or request. The isolated requester lacked reviewer rights. The Security panel still needs browser verification at the new head. Criteria 3, 6, 8, 14 and 15 for Security remain at 8, 7, 7, 8 and 8. The change covers one step in access administration. Historical permissions, central revocation and independently observed end-to-end operator flows remain open.
- [a009576](https://github.com/ithute-stak/ithute/commit/a00957629ec14a0d3340461742c40ff9c7f85392) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52828841305). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52828841305/job/163534080303) verified 42 rows across seven Business Documents tables and 19 rows across ten Customer Operations tables, including exact original and restored responses. All six previously skipped steps passed. The host passed 1,168 backend tests with three warnings, 18 native and 117 browser tests. The standalone suites passed 228 native and 235 browser tests. The shared backend passed 68 tests. Accounting passed 116 tests on PostgreSQL after 71 were skipped in the lightweight run. The lightweight iMail run skipped 32 cases. The service jobs ran separate sets of 10, 20 and six tests. Both security modes passed 196 audience checks each. All 84 backlog logins stayed below two seconds with a maximum of 361.58 ms. Retain prior performance exceptions.
- The local [role policy timeline](ISOLATED_OPERATIONS.md#verify-roles-across-policy-changes) passed on all 14 adapters using two synthetic policy periods. Both copies had to match a separate synthetic review of the catalog, reviewer roster, requester roster and decision history. Each product rejected a grant crossing a policy change, a decision split across periods, an older restored grant and matching changes to the reviewer roster on both sides. The original single-policy check still rejects mixed definitions. Criteria 3, 12, 15 and 16 retain their existing ratings for every product. The rehearsal stops at frozen stores and synthetic authority. Independent provenance, historical role imports, central revocation, production-scale recovery and operator acceptance remain open. Security stays at 123/160.
- [c31333b](https://github.com/ithute-stak/ithute/commit/c31333ba0497e3cedd4322ed95e87ae76aaed169) passed 15 of 16 workflows and 19 of 20 architecture jobs. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52827052168/job/163527669407) matched the archive constraint and restored all 42 Business Documents rows. The Customer Operations response then differed from a hand-built expectation. The assertion did not isolate a field. Six subsequent recovery and session checks were skipped. [Billing](https://github.com/ithute-stak/ithute/actions/runs/52827052168/job/163527669687) passed 28 native and 28 Chrome tests and [Customer Operations](https://github.com/ithute-stak/ithute/actions/runs/52827052168/job/163527669662) passed 16 on each platform. The 14 standalone suites passed 228 native and 235 browser cases. Local comparison of original and restored application responses passed in UTC and Maseru time. The API still uses synthetic decisions. Customer Operations and Billing remain at 123/160 with historical authority, catalog reconciliation and manual accessibility review outstanding. The correction affects test evidence only.
- [ef38791](https://github.com/ithute-stak/ithute/commit/ef387912996be4ebf678ef0ab20a5a4b297ccf3c) passed 15 of 16 workflows and 19 of 20 architecture jobs. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52825045432/job/163521205616) failed in the new combined restore step. The database refused deletion through the archive mailbox constraint, but the fixture expected only foreign key violation 23503 and received RESTRICT violation 23001. Six later verification steps were skipped. The corrected local comparison checked the precise constraint, intact owner and original document IDs before restoring both stores. The [Billing receipt check](ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) passed locally with both security modes. Verify the new browser cases and all recovery steps on the next revision. Billing, Customer Operations and Business Documents each retain 123/160. Criteria 5, 6, 8, 12, 14 and 15 remain 8, 7, 8, 8, 8 and 8. The checks cover specific operations and synthetic recovery. Broader standalone administration, independently reviewed historical records and end-to-end operator acceptance remain open.
- [c8e1170](https://github.com/ithute-stak/ithute/commit/c8e1170646b32f62da63560acabe9c19d579a948) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52822854935). The [Business Documents job](https://github.com/ithute-stak/ithute/actions/runs/52822854935/job/163514213828) passed 12 backend tests and 25 Flutter tests each on native and Chrome, including keyboard recovery from a lost save reply. Standalone Flutter passed 212 native and 219 browser tests. The host passed 1,168 backend tests with three warnings and 18 native and 117 browser tests. Shared backend tests passed 68 cases. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52822854935/job/163514213187) confirmed both 196-pair authentication runs. The maximum of 84 backlog logins was 383.12 ms. Preserve prior exceptions. The Business Documents restore comparison at that revision ran locally. The next change adds it to CI with the [Customer Operations decision check](ISOLATED_OPERATIONS.md#verify-a-customer-operations-decision-after-an-interrupted-reply). Both products remain at 123/160. Criteria 5, 6, 8, 12 and 14 stay at 8, 7, 8, 8 and 8 pending broader workflow, recovery and operator acceptance evidence.
- [d1395fe](https://github.com/ithute-stak/ithute/commit/d1395fe3c21dad90bdafccfc0612b0eb06201118) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52819258752). The [Identity job](https://github.com/ithute-stak/ithute/actions/runs/52819258752/job/163501393618) passed 10 native and 10 Chrome Flutter tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52819258752/job/163501392908) verified the remaining session after selective revocation and both 196-pair authentication runs. Standalone Flutter runs passed 206 native and 213 browser tests. Shared backend tests passed 68 cases. The host passed 1,168 backend tests with three warnings and 18 native and 117 browser Flutter tests. The lightweight jobs skipped 71 Accounting and 32 iMail cases. The full Accounting run passed 116 tests and dedicated jobs exercised iMail storage, identity and Dovecot. All 84 backlog logins finished within 472.88 ms on this runner. Preserve earlier timing exceptions. Identity remains at 121/160. The new local [Business Documents revision check](ISOLATED_OPERATIONS.md#check-a-correction-after-a-lost-reply) adds recovery evidence for two existing business workflows. Business Documents stays at 123/160 with criteria 6, 8, 12 and 14 at 7, 8, 8 and 8. Historical issuer authority, complete version continuity and human accessibility evaluation remain open.
- [4a8c9e8](https://github.com/ithute-stak/ithute/commit/4a8c9e8354bf0200f706a445b811d780414e757e) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52817438881). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52817438881/job/163495204301) confirmed three canceled Domains registrations, two attempts on one name, six original audit records, denial of late fulfillment, rollback, concurrency and replay after restore. The 1,024-order and draft address tests passed. Both 196-pair login checks passed. The host backend passed 1,168 tests with three warnings. The 14 standalone products passed 204 native and 211 Chrome Flutter tests. The host passed 18 native and 117 browser tests. Lightweight runs skipped 71 Accounting and 32 iMail tests. The service-backed Accounting job ran 116 tests. iMail service checks ran separately. The 84 sign-ins with the expired-session backlog took at most 318.68 ms on this runner. Keep earlier performance exceptions. Domains remains at 120/160. Identity remains at 121/160. The new local [Identity status check](ISOLATED_OPERATIONS.md#check-identity-sign-out-after-an-interrupted-reply) extends the existing session review. Criteria 5, 6, 8, 12 and 14 remain at 7, 7, 6, 8 and 8 until further evidence covers broader account operations, independent link history and operator acceptance.
- [76bc0e2](https://github.com/ithute-stak/ithute/commit/76bc0e2886f8d3efb7d8b4a8c6a2b755ae385e81) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52815480005). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52815480005/job/163488583833) restored the suspended Hosting inventory with two reviewed creators and Mail Operations history with two decisions and one pending request. Both 196-pair authentication runs passed. The host backend passed 1,168 tests with three warnings. The 14 standalone products passed 204 native and 211 Chrome Flutter tests. The host passed 18 native and 117 browser tests. Lightweight runs skipped 71 Accounting and 32 iMail cases. The service-backed Accounting run passed 116 tests. Dedicated jobs exercised iMail persistence, identity and Dovecot. All 84 sign-ins with an expired-session backlog succeeded with a maximum of 384.29 ms on this runner. Historical performance exceptions remain open. Hosting, Mail Operations and Domains remain at 120/160 each. The new [local Domains rehearsal](PHASE_71_SEEDS.md#customer-cancellations-v3) improves historical reconciliation within the existing recovery score of 8. Independent source provenance, historical authority, provider outcomes and representative load remain unresolved.
- [be91555](https://github.com/ithute-stak/ithute/commit/be915557413bfce03aad936f422ecb92e1caa31f) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52810712997). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52810712997/job/163472649032) passed 116 tests, rejected five temporary permission changes and restored 216 synthetic companies. It verified 211 companies with approved readers. Three had no memberships and two had only inactive memberships. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52810712997/job/163472648762) rejected 13 permission changes and a missing table, confirmed both 196-pair login runs and preserved the hosted Office edits. Standalone products passed 204 native and 211 Chrome Flutter tests. The host regression passed 1,168 tests with three warnings. Local and [CI login results](PERFORMANCE.md#two-order-sign-in-check-at-be91555) leave the earlier performance flags open. New local Hosting and Mail Operations recovery tests cover suspended owners and terminal and pending queue reviews. Both products remain at 120/160 with recovery at 8/10 pending independent source and operating evidence.
- [6f7116a](https://github.com/ithute-stak/ithute/commit/6f7116a5bfd287c52c2a867662674bb26024a046) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52808603967). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52808603967/job/163465199346) confirmed hosted Office authority checks, encrypted restore, replay and isolated edits. All 84 synthetic sign-ins passed on the runner with 7,424 expired sessions remaining per product and a maximum of 374.87 ms. All 14 standalone jobs passed 204 native and 211 Chrome Flutter tests in total. The host regression passed 1,168 tests with three warnings. The frontend regression passed 18 native and 117 browser tests. Standalone runs skipped 71 Accounting and 32 iMail cases without services. The dedicated Accounting job ran all 115 tests. Separate jobs ran the iMail persistence, identity and Dovecot suites. The new local Accounting permission checks cover 25 company tables plus migration history. Accounting recovery stays at 9/10 and 131/160 overall pending independent source and recovery evidence. Office stays at 127/160. The short sign-in sample leaves performance scores and historical exceptions unchanged.
- [f0cfe3c](https://github.com/ithute-stak/ithute/commit/f0cfe3cf0c4d954de07750b7f919fdb7f16ca9b0) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52806594853). The [Hardware job](https://github.com/ithute-stak/ithute/actions/runs/52806594853/job/163458167389) passed 17 backend tests and 34 Flutter tests on each of native and Chrome. The backend regression passed 1,168 tests with three warnings. The frontend regression passed 18 native and 117 browser tests. The local hosted Office rehearsal checked mixed creator authority before decryption and protected the first edit after restore from stale migration replay. Office recovery remains 8/10 and the total remains 127/160. The new test covers two synthetic owners and does not establish historical authority or custody. Hardware UI remains 8/10 and the total remains 121/160 pending broader operator and accessibility acceptance. The local sign-in backlog repeat had 84 successful attempts across 14 products and a maximum of 1,689.29 ms. Historical performance exceptions remain open.
- [17411c4](https://github.com/ithute-stak/ithute/commit/17411c4a44780c1cfa4c3a7a26be1a4b66b13b79) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52803229697). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52803229697/job/163446631978) passed all seven operator replay exercises. The parent backend regression passed 1,168 cases with three warnings. The native and browser Flutter regression counts were 18 and 117. The subsequent local [Hardware retirement status](ISOLATED_OPERATIONS.md#hardware-retirement-after-a-lost-reply) check passed 17 backend tests and reopened the single retirement reference after restore. Hardware criteria 5, 6, 8, 12, 14 and 15 remain 8, 7, 7, 8, 8 and 8. The additional read covers an existing operation. The complete signed-in accessibility review, independent site evidence and operating history remain open. Retain the prior performance flags for all products after the [paired synthetic reads](PERFORMANCE.md#expired-session-backlog).
- [4c541e3](https://github.com/ithute-stak/ithute/commit/4c541e3c64423091f6f3be19d927cc10acc0f8d0) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52801130325). The [persistence log](https://github.com/ithute-stak/ithute/actions/runs/52801130325/job/163439495577) confirms 28 inactive mappings across 14 products and restored replay of three closed registrations. The backend regression reported 1,168 passes and three warnings. Flutter regression reported 18 native and 117 browser passes. The subsequent local [operator retry checks](PHASE_71_SEEDS.md#operator-checks-on-retry) rejected substituted actors across Hardware, Operations, Hosting, Domains and Customer Operations. Criteria 3, 12 and 15 remain unchanged for these products. These checks enforce local receipt consistency within existing recovery tests. They cannot authenticate operators or prove historical permission and source completeness. Verify CI for the correction separately.
- [1af6205](https://github.com/ithute-stak/ithute/commit/1af62058d6e0ba71088d0fb258f4b1eebca02250) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52797247526), including the corrected [Billing MFA repeat](https://github.com/ithute-stak/ithute/actions/runs/52797247526/job/163426662506). The subsequent local [inactive owner rehearsal](PHASE_71_SEEDS.md#inactive-member-mappings-v1) verified inactive records and denied sign-in on 14 restored login stores. Domains also recovered three closed registrations for two reviewed creators. Criteria 2, 3, 4 and 12 stay at their existing values for each product. These exercises extend synthetic mapping coverage within the current levels. They do not demonstrate active enrolment, consent, production drift or independent recovery at scale. The new CI step needs verification on the resulting commit.

- At [090bca2](https://github.com/ithute-stak/ithute/commit/090bca28ecb07990f6e5e859bcca6d956426b0a4) 15 of 16 workflows and 19 of 20 architecture jobs passed. [Hardware](https://github.com/ithute-stak/ithute/actions/runs/52795016242/job/163418631483) passed 15 backend, 30 native and 30 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52795016242/job/163418630704) passed the authenticated Hardware outage exercise, then failed at an MFA login in the Billing draft test. The local [factor boundary checks](ISOLATED_OPERATIONS.md#factor-timing-in-disposable-sessions) passed in Billing and Operations. The isolated clock tests leave application authentication and the evidence scores unchanged. Results after the failing step require a complete repeat.

- At [91914e8](https://github.com/ithute-stak/ithute/commit/91914e86af6e20e5409121a1d7c5c3813634121c) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52792588264) passed. [Mail Operations](https://github.com/ithute-stak/ithute/actions/runs/52792588264/job/163410466677) passed 16 backend, 12 native and 12 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52792588264/job/163410466218) verified competing reviewer denial, rollback and offline replay. The [Hardware repeat](ISOLATED_OPERATIONS.md#hardware-directory-changes) rejected changed directory evidence before writes and during a simulated observation. Existing history remained readable during an outage. Hardware stays at 121/160. This reinforces the existing scoped backend score of 8/10. The test does not independently establish site ownership, provenance of historical observations or production throughput.

- At [c216bff](https://github.com/ithute-stak/ithute/commit/c216bffa3a9b0675721dde557d6decc09b54e10f) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52790346461) passed. [Hosting](https://github.com/ithute-stak/ithute/actions/runs/52790346461/job/163402698385) passed 13 backend, seven native and seven Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52790346461/job/163402697556) confirmed conflicting creator denial, retained quota and clean cancellation after restore. In the local [Mail Operations repeat](ISOLATED_OPERATIONS.md#queue-request-evidence), two competing reviewers could not decide a request with conflicting creator history. The list checked 32 requests in at most four statements on SQLite. This is a bounded query count, without a production load claim. Mail Operations remains 120/160. These synthetic decisions reinforce the existing 8/10 recovery evidence. They do not prove trusted queue capture or final delivery.

- At [34c6c8f](https://github.com/ithute-stak/ithute/commit/34c6c8f8c496297c5e794fd9d380e138b139ab49) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52787845108) passed. [Domains](https://github.com/ithute-stak/ithute/actions/runs/52787845108/job/163393918943) passed 17 backend, 17 native and 17 Chrome tests. The [persistence drill](https://github.com/ithute-stak/ithute/actions/runs/52787845108/job/163393918321) passed competing address inserts, readback, audit and restore. Verified draft insertion and review give Domains a focused native task. Its frontend stays at 7/10 until a broader zone editor is verified. The [Hosting restore comparison](ISOLATED_OPERATIONS.md#hosting-cancellation-after-restore) passed locally with two isolated copies, two operators and no provider. Hosting remains at 120/160. The existing recovery level (8/10) covers synthetic service tables. It does not establish independent placement provenance, external recovery or production volume.

- At [b786def](https://github.com/ithute-stak/ithute/commit/b786defda50dd2644c3f313775659dfcef082f5c) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52783994309) passed. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52783994309/job/163380767787) verified Identity withdrawal, stale restores and the unaffected tenant across all 14 login stores. The [84 local sign-ins](PERFORMANCE.md#two-tenant-repeat-at-b786def) did not reproduce the earlier delays under contention. Keep criterion 13 unchanged. The new [Domains draft exercise](ISOLATED_OPERATIONS.md#domains-address-drafts) passed locally including 17 backend cases, a competing insert, audit rollback and restored readback. Domains remains at 120/160. Its focused IPv4 editor (7/10 frontend) leaves broader zone administration open, and provider execution remains outside this request workflow (6/10 business functionality). Check native and Chrome results on the exact change before reassessment.

- At [12991f8](https://github.com/ithute-stak/ithute/commit/12991f8798e832150a4f56b1522fd4412f5add74) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52781851828) passed. [Developer](https://github.com/ithute-stak/ithute/actions/runs/52781851828/job/163373237025) passed 14 backend, 21 native and 21 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52781851828/job/163373236622) verified reviewed client disablement and the Office key change with two owners, three formats and seven revisions. The new [Identity history comparison](ISOLATED_OPERATIONS.md#identity-links-after-restore) passed locally across all 14 product login stores. One tenant withdrew a link while another retained the same issuer subject. An old snapshot and two identically incorrect copies failed review. A separate restored copy refused the withdrawn binding and still accepted the other tenant's simulated issuer. No password was copied. The original fixture retained its local sign-in. Historical consent and external issuer authority remain unverified. No rating change.

- At [ab01641](https://github.com/ithute-stak/ithute/commit/ab016415a543060ee43c0435b9ac568f497a7a2b) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52778732125) passed. The [persistence log](https://github.com/ithute-stak/ithute/actions/runs/52778732125/job/163362620236) confirmed the four Customer Operations rehearsals, both Billing paths and tenant session checks with security off and on. The local [Developer client review](../../products/developer/README.md#review-and-disable-a-local-client) passed 14 backend cases and a PostgreSQL race. A failed audit rolled back both the client and webhook change. A second submission conflicted and a fresh read confirmed the first result during a simulated policy outage. The [Office key change](PHASE_71_SEEDS.md#office-key-change-rehearsal) reopened seven retained revisions across three formats and two owners using an isolated replacement key. It rejected stale seals, wrong keys and conflicting copies. The original and hosted Office drills still passed. Keep both ratings unchanged pending broader workflow, historical authority and key custody evidence.

- At [15d3a00](https://github.com/ithute-stak/ithute/commit/15d3a006acddbabdc051b53d5d895371544ee7c3) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52776563511) passed. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52776563511/job/163355554095) verified the separate Billing histories and the new paired final reading, including rollback, replay and restore. The [rejected application rehearsal](PHASE_71_SEEDS.md#customer-operations-rejected-application-v1) preserved both source event IDs and the reviewer separately from the operator. Synthetic conflicts, a failed audit insert, two concurrent writers, a stale target and a separate restore passed locally. No trial, notification or access was created. This does not establish historical reviewer authority or cover approved applications. No increase in the reviewed scores.

- At [abbcb89](https://github.com/ithute-stak/ithute/commit/abbcb89493a036e2cc4b84152d2c6ded36998d42) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52774553366) passed. The [Billing job](https://github.com/ithute-stak/ithute/actions/runs/52774553366/job/163348851076) passed 18 native and 18 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52774553366/job/163348850396) covered trial expiry and draft recovery. This clears the bc65bcc boundary failure with the original rule intact. The new [paired Billing rehearsal](PHASE_71_SEEDS.md#billing-closed-subscription-and-usage-v2) passed locally. Two concurrent imports wrote two rows in total. A failed second insert and failed reconciliation each rolled back both changes. Invoices belonging to other tenants but referencing either original ID blocked import. After restore, replay matched both rows, wrote neither and the cancelled subscription still denied access. Retain the scores pending independent review of the source pairing, full plan administration and meter authority. See [workflow timings](PERFORMANCE.md#sustained-workflow-repeat-at-abbcb89). The latency samples include unrelated test load.

- The [bc65bcc architecture run](https://github.com/ithute-stak/ithute/actions/runs/52773701038) stopped at the boundary check. SQLAlchemy imports in the new plan draft module prevented the shared, persistence and standalone jobs from running. Draft transactions, catalog row locks and revision inserts now belong to Billing's database adapter. The package and source checks passed locally with the original boundary rule. Verify the corrected SHA for all 16 workflows and 20 architecture jobs, including the previously skipped Billing and persistence tests. Billing remains at 123/160.

- At [9e3058c](https://github.com/ithute-stak/ithute/commit/9e3058cbcf8d056298f0cb4230454041e039e506) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52770676559) passed. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52770676559/job/163335361926) confirmed role recovery and catalog drift checks for all 14 adapters. The [Billing draft rehearsal](ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) passed locally with MFA disabled and enabled. Two concurrent choices created one revision. A stale price, changed usage, mismatched operator, different tenant and missing entitlement each blocked a save. An injected write failure left the first revision intact. A Billing-only restore preserved the second revision and allowed withdrawal with the meter offline. The draft API left subscriptions, plans, usage snapshots, invoices and payment events untouched. Billing stays at 123/160 pending independent review. Verify the Billing draft, trial, Flutter and Chrome cases on the new SHA and confirm 16 workflows and 20 architecture jobs.

- At [a84bbdd](https://github.com/ithute-stak/ithute/commit/a84bbdd346bee98fe204aa55c62dbd4f436c5ad1) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52768776273) passed. [Identity](https://github.com/ithute-stak/ithute/actions/runs/52768776273/job/163329169764) passed the native Flutter and Chrome selection tests, including a narrow screen, matching device details and a mismatched receipt. The [shared API job](https://github.com/ithute-stak/ithute/actions/runs/52768776273/job/163329169239) passed 66 tests. The [policy recovery rehearsal](ISOLATED_OPERATIONS.md#verify-the-restored-role-catalog) checked all 14 product adapters locally against separate pending, granted and withdrawn snapshots. Both copies must match an independent revision and role catalog even when an added role was never assigned. A configuration change during review failed. This covers one synthetic policy version. Historical authority, policy transitions and independent operator acceptance remain open. No criterion changed. See also the [84 local concurrent login results](PERFORMANCE.md#concurrent-tenant-repeat-at-a84bbdd). Verify the new policy checks on all 14 adapters in the persistence job, then check every workflow and architecture job against the new head.

- At [fd5c8cd](https://github.com/ithute-stak/ithute/commit/fd5c8cd807106a624ea8fa28cf37fcccaa05a1f8) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52766144804) passed. The [iMail persistence job](https://github.com/ithute-stak/ithute/actions/runs/52766144804/job/163320034512) ran both signed approval versions for hosted and relay messages, including incomplete recipient evidence, rollback and replay. The local [Identity session review](ISOLATED_OPERATIONS.md#verify-the-identity-session-review) preserved the current and unchecked sessions. A concurrent decision based on an outdated list failed after restore. A forced second audit failure in the API test rolled back both selections. The two disposable restores covered nine tables each with 117 Identity and 129 Security rows. Identity remains at 121/160. This expands a local review but adds no external issuer, consent or historical ownership evidence. Verify Identity widget and Chrome coverage, the shared API suite and the restored selection race on the next SHA.

- At [6f7c189](https://github.com/ithute-stak/ithute/commit/6f7c18995b52d8ce2321a5cf3aacbdf0a40c9c51) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52764542217) passed. The [PostgreSQL job](https://github.com/ithute-stak/ithute/actions/runs/52764542217/job/163314732144) confirmed the two-project Hosting inventory, all 11 v1 dependency vetoes, rollback, concurrent import and restored replay. The local [iMail recipient rehearsal](ISOLATED_OPERATIONS.md#per-recipient-imail-acceptance-v2) checked two primary recipients, one copy and one blind copy for hosted and relay mail. Each route rejected 13 inconsistent or incomplete signed decisions before reconciliation and again on replay. Expiry rolled back the change. Two simultaneous approvals produced one reconciliation and one match. These synthetic results leave provider acceptance, mailbox provenance and delivery unverified. iMail stays at 131/160. Confirm the signed iMail v1 and v2 rehearsals in the persistence job and verify all 16 workflows and 20 architecture jobs on the new SHA.

- At [724c62e](https://github.com/ithute-stak/ithute/commit/724c62eef3df436eea5178d115411306f7a4b1e3) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52761885216) passed. The [PostgreSQL job](https://github.com/ithute-stak/ithute/actions/runs/52761885216/job/163305523773) confirmed consistent Hosting usage across a concurrent cancellation and session cleanup with both security modes on all 14 products. The local [Hosting capacity rehearsal](PHASE_71_SEEDS.md#hosting-suspended-inventory-v2) staged two projects totalling 1,536 MB, rejected a 1,535 MB limit and rolled back both after a second audit failure. Competing imports inserted two rows in total. Restored replay inserted none. Independent historical authority and provider placement remain unverified. Hosting stays at 120/160.

- At [f7ac53c](https://github.com/ithute-stak/ithute/commit/f7ac53c9258dade0b5e5ee93376d3b931e67e84d) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52759739667) passed. The [session expiry checks](https://github.com/ithute-stak/ithute/actions/runs/52759739667/job/163298031302) passed for all 14 product stores with security off and on. Their locked-row logins ranged from 399.72 to 420.06 ms. These samples cannot establish sustained capacity. Local Hosting checks reproduced a database count and storage discrepancy during cancellation. The [single statement](PERFORMANCE.md#hosting-usage-during-reservation-cancellation) preserved a consistent view during the same race. The new disposable restore matched five tables and 16 rows. The unplaced project still counted toward storage and stayed suspended. Provider reconciliation, independent placement and historical ownership remain open. No points changed.

- At [717963a](https://github.com/ithute-stak/ithute/commit/717963a6021a99d3419e5b915415584ba8ae7003) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52758005020) passed. The [PostgreSQL job](https://github.com/ithute-stak/ithute/actions/runs/52758005020/job/163292099653) verified the three-order Domains history with two creators, rollback, concurrent import and restore. It also confirmed the 1,024-order review with 40 restored lookups at p95 50.86 ms. A sign-in on a different tenant timed out when a transaction held an expired session. The shared login now skips busy rows and removes at most 128 expired sessions per issue. The [local regression](PERFORMANCE.md#session-cleanup-under-contention) passed on all 14 product databases with security off and on. Two Hardware logins exceeded two seconds during overlapping tests. All 84 sign-ins in the separate repeat stayed below two seconds. The cause of earlier latency remains open. No performance points changed.

- At [3a17b84](https://github.com/ithute-stak/ithute/commit/3a17b846b5ada8b1bf334a95f0ee7389c1dd5a7e) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52755392975) passed, including 115 Accounting PostgreSQL tests. The local [Domains v2 rehearsal](PHASE_71_SEEDS.md#complete-closed-registration-history-v2) preserved three orders across two creators. A second audit failure left zero rows and competing imports inserted three orders in total. The separate signed-in review exercised 1,024 orders, licence denial, logout and 40 restored lookups with four readers (p95 149.44 ms). The fixtures cannot prove historical authority or independent acceptance. Domains remains at 120/160.

- At [7ffe272](https://github.com/ithute-stak/ithute/commit/7ffe272142e361efc50b413b1946bf4dc9acb790) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52753553003) passed. The Accounting suite passed 19 native and 19 Chrome checks, including directory replacement during a pending response, lost access during refresh and a 21-account filter. All 114 PostgreSQL tests passed. The new offline checks passed chart mapping, two-owner Office recovery, separate domain and mailbox approvals, two Maildirs and disconnected queue recovery. The draft summary reports the two point gaps from the current matrix. See the [larger fixture results](PERFORMANCE.md#extended-product-reads-and-accounting-directory-review). They are local samples with four active readers. Earlier performance flags remain and no extra points have been awarded.

- At `b6f3915` all 16 workflows and 20 architecture jobs passed. Only iMail, Office and Accounting had dedicated standalone Chrome test steps. The shared keyboard change and the other eleven products require new browser results before any score adjustment.

- [752ebef](https://github.com/ithute-stak/ithute/commit/752ebef1c304c870f1bfd246f1ebd718b79ba3fd) passed 16 workflows and 20 architecture jobs. The [local two-order run](PERFORMANCE.md#workflow-repeat-at-752ebef) recorded 1,960 fixture reads and variable Accounting latency. The subsequent local Developer rehearsal checked two disabled clients, one operator, late audit rollback, concurrent import and restored replay. No active credentials, key material or grants were imported. Independent source completeness and owner authority are unresolved. All 224 criterion scores are unchanged.

- Billing trial evidence after `3d57b7f` covers a disposable password session with and without MFA, a failed meter, a tenant-scoped read after restore, licence withdrawal and sign-out. Reproduce with `python -m scripts.independence.test_trial_session`. Flutter widget checks use simulated responses. Independent operator review and full browser evidence are still required. No scores changed.

- The separate Mail Operations receipt drill with four readers recorded a p95 of 633.03 ms alongside the seed, login and backend suites. Three consecutive repeats without those local suites recorded 176.76, 234.94 and 111.40 ms. Each run compared 40 responses and the audit count. Retain the slower sample for review on a dedicated runner.

- [Trial eligibility](ISOLATED_OPERATIONS.md#restored-trial-eligibility) previously allowed a simulated metered mailbox 30 days after expiry. Seven assertions reproduced out-of-period grants. Seven Billing unit tests now pass, including the exact trial boundaries and separate payment grace handling. Two concurrent PostgreSQL clients received 18 denials across nine resource types without affecting the active tenant. The five-table, 20-row native restore passed. Independently approved dates, trial administration and wider compatibility evidence are still needed. No points changed.

- The [Domains lookup rehearsal](ISOLATED_OPERATIONS.md#local-domains-order-review) passed twice with one synthetic operator and four concurrent readers. For 40 restored lookups per run the observed p95 was 229.44 ms and 155.89 ms. This covers isolated in-process requests against loopback PostgreSQL. DNS authority, operator acceptance and dedicated performance measurements remain open.
- Cross-product checks on the Mail Operations revision included 84 concurrent sign-ins in 14 products with the same username in two tenants per product. The slowest was 1,055.23 ms. Two orders of `python -m scripts.independence.measure_workflows` covered 1,960 reads in all. The highest parallel p95 was 313.06 ms for Customer Operations in the first run and 409.48 ms for Billing with `--reverse`. The separate iMail test added 210 reads using local Redis and simulated IMAP. Each product also passed `python -m scripts.independence.test_role_recovery --catalog`. These local results leave earlier timing flags and all scores intact.

- Mail Operations used four threads to read the same local decision 40 times after discarding its reply. In one disposable run alongside other tests the median was 62.8 ms, p95 141.95 ms and maximum 155.33 ms. This used one tenant, one review, two local accounts, an in-process client and loopback PostgreSQL. See the [isolated drill](ISOLATED_OPERATIONS.md#mail-operations-review-receipts). These are small fixture measurements. Larger histories, independent operator acceptance and actual transport evidence remain open. No points changed.

- [Paired measurements](PERFORMANCE.md#paired-local-samples-through-9dfda9a) cover all 14 products in both orders. All 84 login samples in this repeat were under two seconds. The Business Documents notification page p95 fell to 170.35 ms on repeat. Retain the earlier 556.26 ms sample and the existing scoring until capacity and workflow evidence is independently reviewed.

- The shared job on [f0e8539](https://github.com/ithute-stak/ithute/commit/f0e85396737f1f75d5bd33cd957992ba3755caf3) passed 64 backend and 42 Flutter tests, including the new preference cases. A separate local four-client repeat covered 1,176 pages across 14 products. Per-product p95 ranged from 92.95 to 556.26 ms on a shared test runner. Keep the slower Business Documents result for comparison on an isolated runner. No service target or score change follows from synthetic in-process traffic.

- At [43ff1c7](https://github.com/ithute-stak/ithute/commit/43ff1c711597048942b16ffd5a34ff4711893e6d), all 16 workflows and 20 architecture jobs passed, including 64 shared backend and 39 shared Flutter tests. The subsequent [inbox rehearsal](PHASE_71_SEEDS.md#private-product-inbox-v1) tested separate account bindings, opt-out recovery, silent event replay and a 501-event rollback in disposable databases. It adds no native client, live delivery or independent authority evidence. Scores remain unchanged.
- Shared notification paging passed local account, tenant, revocation, same-time ordering and ambiguous-ID checks. A simulated login rehearsal traversed 51 notices per product with security off and on. Only the opt-in product inbox and shared panel are in scope. Native client support and manual accessibility acceptance remain separate. No score increase.
- At [e71ac91](https://github.com/ithute-stak/ithute/commit/e71ac91488837321900091656bdbea1b51d1e916) all 16 workflows and 20 architecture jobs passed, including verification of all 14 source kits. The local catalog role and grouped mailbox checks extend recovery evidence. They do not establish independent provider acceptance, actual historical authority, screen-reader coverage or sustained production capacity.
- The arithmetic check validated 224 entries. The separate `python scripts/independence/check_readiness.py --require-target` check returned 1 for all 14 products below 152. Relative to the [opening Phase 70 matrix](https://github.com/ithute-stak/ithute/blob/02825e17f938a016c2ad71ca8ced9369b4f43e20/docs/product-independence/READINESS.md), Identity and Security have gained three points each, iMail and Accounting one each, Office none and the remaining nine products two each. No additional points were assigned for this rehearsal.

Offline tests staged a disabled Operations asset and retired Hardware equipment only with separate synthetic approvals. Neither test proves real ownership or establishes safe activation. The full Accounting database tests passed at 6058d53 but a later injected policy exposed an incorrect test expectation. Keep restore acceptance pending the corrected job.

At 02df523 all 16 workflows passed, including all 20 architecture jobs. Local negative tests on the next revision blocked a second product identity during organisation, catalog, delivery, application, profile and thread staging. These fixtures cannot verify prior owner approvals, historical grants or real source provenance. Scores remain unchanged.

At [6ff6127](https://github.com/ithute-stak/ithute/commit/6ff6127e48e33f8d830ce4ad88b1dde8e7580516) all 16 workflows and 20 architecture jobs passed. Accounting passed 108 PostgreSQL cases and rejected unscoped account and same-company clerk audit leaks on restore. All 34 shared widgets passed, including wrong-tenant local login with and without security. The backend passed 1,168 tests with three warnings. Frontend regression recorded 18 native and 117 Chrome passes. The next [local exercises](ISOLATED_OPERATIONS.md) use ephemeral reviewer keys and synthetic usage. The [Office membership projection](PHASE_71_SEEDS.md) cannot establish historical authority. Scores remain unchanged.

At [2472a77](https://github.com/ithute-stak/ithute/commit/2472a779cb20f486416ea42e697b6ba891ba5e98), all 16 workflows and 20 architecture jobs passed, including both Customer Operations number-edit cases. The [restore probes](ISOLATED_OPERATIONS.md) checked 25 synthetic Accounting tables and both iMail queue transaction modes locally. The stricter [support mapping](PHASE_71_SEEDS.md) validates current staff flags and independent message attribution. Source provenance, historical roles and policy verification remain separate obligations.

At 7477091 the Customer Operations number-edit case failed in Flutter. Eight other widget tests passed. Keep the score unchanged pending the corrected test and valid-number switch case.

All 16 workflows and 20 architecture jobs passed at [fdef6e7](https://github.com/ithute-stak/ithute/commit/fdef6e7d72c40d4774ae7a3b4b180c413987b8a0). The corrected import passed the dependency rules. The host backend reported 1,168 passes and three warnings. Both Dovecot cases ran, including the Maildir reopen. The separate persistence and identity groups ran 10 and 20 tests respectively. Accounting ran 106 PostgreSQL tests. Its restricted-role check reconciled 205 of 208 companies, identified one with no memberships and two with inactive memberships only, and rejected the injected revoked-reader leak.

The [Customer Operations assignment rehearsal](ISOLATED_OPERATIONS.md) used local sign-in and a simulated directory. One audit receipt survived restore, three competing requests were rejected and a deferred database failure rolled back the claim. Browser coverage and authoritative historical staff links are pending. The [paired timings](PERFORMANCE.md) cover synthetic reads only. All 224 component scores remain unchanged.

At [cc652f8](https://github.com/ithute-stak/ithute/commit/cc652f8b7bb729cc4ff95ad4619d75f34f8104f9), all 16 workflows and 20 architecture jobs passed. Logs confirm 1,168 backend passes with three warnings, both Dovecot cases and 104 Accounting PostgreSQL tests with 208 companies, 126 journals, 285 lines, 205 covered companies and three without a reader. These figures precede the expanded reader and archive checks.

At [9070d8a](https://github.com/ithute-stak/ithute/commit/9070d8a302cd3238a6e5676357047b2aa74a65cb) 16 workflows and 20 architecture jobs passed. Subsequent local drills rejected stale ownership checks on all five customer, domain and hosting previews. Office rejected an invalid transaction before decoding. The iMail denial and revocation tests passed 40 executions with disposable stores after reproducing a TestClient cancellation. These results do not establish source authority or change the scores.

At [5a97a5b](https://github.com/ithute-stak/ithute/commit/5a97a5b2c55af76d0e32ad73531b461a32bd84a4) all 20 architecture jobs passed, including 32 shared Flutter tests, 104 PostgreSQL Accounting tests, 1,168 backend regressions with three warnings and 117 browser Flutter tests. The local paired login exercise covered 84 logins across 14 products. No timing or readiness thresholds changed.


[Accounting checks at e8fc844](https://github.com/ithute-stak/ithute/commit/e8fc844d469f1a27382950cfbf304c7546ef72f9) passed 104 PostgreSQL tests. The three companies without readers were accounted for by absent or inactive memberships. Backend regression passed 1,168 tests with three warnings. Flutter passed 18 native and 117 Chrome tests. The new local Office ownership, iMail queue and attachment exercises use synthetic records. They cannot establish live authority, provider acceptance, key custody or production performance. Paging is limited to returned records. No score increase.


At [53a3cae](https://github.com/ithute-stak/ithute/commit/53a3cae0432e3daff6eaae9bf707946a87ca37e2) all 16 workflows and 20 architecture jobs passed. Accounting ran 103 PostgreSQL tests. The restore reconciled all 208 synthetic companies, with 205 verified through restricted readers and three without a reader. iMail passed ten persistence tests. Backend regression passed 1,168 with three warnings and Flutter passed 18 native and 117 browser tests. The stricter reader exclusions and offline Billing ownership checks require separate verification. No score increase.


At [6b8fb7a](https://github.com/ithute-stak/ithute/commit/6b8fb7a4b7f15d557317ee1abc0eda288bf5b893) all 16 workflows and 20 architecture jobs passed. Backend regression recorded 1,168 passes with three warnings. Flutter recorded 18 native and 117 browser passes. Accounting ran 101 tests with PostgreSQL. Authentication covered 196 audience pairs in each mode. The new Accounting portfolio and iMail sender checks need separate head verification. Synthetic history cannot establish completeness of future source records or provider receipts. Scores unchanged.

- [92636b1](https://github.com/ithute-stak/ithute/commit/92636b130b904363d048053eacb9054ca523bb53) passed 16 workflows and 20 architecture jobs. The later Hardware and Billing exercises use isolated data. They do not verify a live directory or customer history. Scores remain unchanged.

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

The exact [3e46f97 regression correction](https://github.com/ithute-stak/ithute/actions/runs/52924237008) passed all 16 workflows and 20 architecture jobs, including the 1,168 host backend tests. No evidence thresholds or scores changed.

- [75b13dd](https://github.com/ithute-stak/ithute/actions/runs/52926609121) passed all 16 exact-SHA workflows and 20 architecture jobs, with 16 native and 16 Chrome Mail Operations widgets and the compiled pending-review receipt check. Mail Operations remains 120/160: no independent historical or operator authority established.

- The new [delivery receipt comparison](ISOLATED_OPERATIONS.md#compare-a-saved-delivery-note-after-a-lost-reply) and [complete issuer group](PHASE_71_SEEDS.md#business-documents-complete-issuer-group-v3) support local recovery and isolation; none establishes independent historical source authority or operator acceptance. Business Documents remains 123/160; no criterion score changes.


- At [0771524](https://github.com/ithute-stak/ithute/commit/07715242dcaad72d0958f1830c93be8ef5573fe3), the Business Documents v3 rehearsal and 15 backend, 36 native and 36 Chrome cases passed in CI. The [signed-in compiled delivery-note browser step](https://github.com/ithute-stak/ithute/actions/runs/52929274206/job/163867843430) failed before save because the focused field's mirrored input was not visible. The keyboard exercise correction is pending exact-SHA CI; independent issuer authority, representative performance and accessibility evidence remain unresolved. All 224 scores are unchanged.

- At [05e5ba9](https://github.com/ithute-stak/ithute/actions/runs/52934306695), all 15 non-architecture workflows and the standalone Business Documents job (15 backend, 37 native and 37 Chrome) passed. The compiled delivery browser failed before saving, awaiting the actual focused HTML editing control. Persistence was still in progress at review. The correction focuses a form heading before a user activates the first input; local receipt and backend checks passed but hosted interaction remains pending. Keep Business Documents at 123/160 and all other scores unchanged. No claim of independent operator acceptance or historical issuer authority.

- At [e140773](https://github.com/ithute-stak/ithute/actions/runs/52936159370), 15/16 workflows and 19/20 architecture jobs passed. The 15 Business Documents backend and 37 native and 37 Chrome widget cases passed. The [compiled frontend regression](https://github.com/ithute-stak/ithute/actions/runs/52936159370/job/163890731191) reached and typed the issuer, but the Recipient click was intercepted by Sign out before any delivery POST. The correction traverses the remaining fields from real editing focus using Tab, preserving every exact posted value, saved receipt, no-replay and restored audit assertion. Local HTTP rehearsal and 15 backend tests passed; compiled interaction must still pass on the next exact SHA. No score change.

- At [0a8d27e](https://github.com/ithute-stak/ithute/actions/runs/52942406253), 15/16 workflows and 19/20 architecture jobs succeeded. The [actual compiled delivery browser](https://github.com/ithute-stak/ithute/actions/runs/52942406253/job/163911601985) typed issuer, recipient and address using real click/Tab, then timed out waiting for the editing control at Issue date before a delivery POST. All six preceding compiled browser exercises, persistence and every standalone job passed. The new product form groups traversal in stable widget order and retains the actual focused field in the Flutter scroll area after layout; the browser continues real Tab through the default quantity and deliberate Review, with non-value focus diagnostics on failure. The narrow widget regression now checks backward/forward traversal and keyboard review. No weakened data, receipt, replay or restore assertions. Local HTTP receipt rehearsal, 15 Business Documents backend tests, 10 dependency-free independence tests, 14 architecture tests and Dart syntax passed. The broader local sources reported 324/398 product cases passed (74 service skips), 68 shared tests plus five subtests, product login/security/196 audience pairs and product/session scopes passed. Hosted compiled interaction and updated widgets remain pending; do not award readiness points.


### Delivery quantity interaction at 90b6441

The exact [Business Documents standalone](https://github.com/ithute-stak/ithute/actions/runs/52944439042/job/163919457020) passed 15 backend, 37 native and 37 Chrome widget cases. The [compiled browser](https://github.com/ithute-stak/ithute/actions/runs/52944439042/job/163918404979) actually typed the five required text fields but timed out at the prefilled quantity before a delivery submission. The next correction adds the ordinary keyboard Next action and requires a real edit of quantity, visible review and exact submitted/returned content without changing the authorization, restore or read-only receipt checks. Local static and backend regressions passed; the updated compiled browser and disposable PostgreSQL exercise remain to be verified on the exact corrective SHA. Business Documents remains at 123/160; no criterion point is earned from the partial browser interaction.

### Reviewed delivery line at 76d06c1

At [76d06c1](https://github.com/ithute-stak/ithute/commit/76d06c1d172525777123976683a8e5757893ec30), all 16 workflows were terminal, with 15 successful and 19 of 20 architecture jobs successful (including persistence and all 14 standalone jobs). Business Documents passed 15 backend and 37 native and 37 Chrome widget cases. The [compiled frontend job](https://github.com/ithute-stak/ithute/actions/runs/52947273822/job/163927856171) entered all five text values, explicitly changed the quantity to two, and successfully performed the keyboard review GET (200). It then timed out while finding the reviewed item in the compiled accessibility tree, before any delivery POST. The correction preserves keyboard traversal and gives each reviewed line a separate accessibility node with its exact visible quantity and description. The narrow widget test now checks the visible and semantic quantity, and the compiled browser requires the exact semantic line before saving. POST body, unavailable reply, read-only receipt, denial, no replay, numbering and unchanged source comparisons remain unchanged. No score changes. Reviewed receipt and compiled accessibility remain pending.

### Review heading and semantics handle correction

At [959250c](https://github.com/ithute-stak/ithute/commit/959250c50fd0799082377ab909cac88cc0b8a2d2), all 15 non-architecture workflows passed. The [Business Documents standalone job](https://github.com/ithute-stak/ithute/actions/runs/52950908199/job/163940765457) passed the backend and analysis but failed one of 37 native widgets because the new semantics handle was disposed after Flutter's invariant check; Chrome/build in that job was skipped. The [compiled frontend job](https://github.com/ithute-stak/ithute/actions/runs/52950908199/job/163940054388) built the actual web app, entered all five text values, changed quantity and completed the review GET, but still could not find the visible reviewed line; no delivery POST occurred. The remaining persistence job passed; all 16 workflows were terminal, 15 successful, and 18 of 20 architecture jobs passed. The corrective code disposes the semantics handle in a finally block before the widget exits, focuses and scrolls the review heading (instead of the edit button below the summary), and keeps keyboard order and Escape correction available from the review. The compiled browser accepts the exact same reviewed content when represented as accessible text or aria-label and permits ordinary viewport scrolling. It still requires the exact new quantity and rejects the old one before sending, then checks the exact POST body, unavailable reply, read-only first-revision receipt, no replay, restored counts and unaffected source. The edited Flutter widgets and compiled browser require exact corrective-SHA CI; no points awarded.


### Business Documents exact review gate — 31 December

At exact head [755b564](https://github.com/ithute-stak/ithute/commit/755b5640b8fabaa62983ec235af7e481ff0968d9), standalone backend/native/Chrome/build and persistence passed, but the compiled Chromium delivery review check failed before a save. The reviewed accessibility boundary and actual browser diagnostics are awaiting corrected-head CI. No criterion has earned additional evidence or points; the original 152/160 milestone and 159/160 individual completion target are unchanged.


### Business Documents font-rendering evidence

The compiled diagnostic at [8c276e9](https://github.com/ithute-stak/ithute/actions/runs/52959730301/job/163969357565) shows real colored action controls without text, with no accessible review heading or exact item despite successful preparation. Local-font packaging is a corrective candidate, not passed compiled evidence. The original 224 scores and thresholds remain unchanged.

### Criterion 11 candidate installation (non-production)

The first shared closure exercise is an unpublished paired first-party wheel and compiled frontend candidate. The build, exact content manifest, candidate product/revision, archive integrity, fresh install, three actual served entry assets and source-independent first-party runtime checks are separate from the source-kit and ordinary Flutter build checks. The installed package also runs its unchanged standalone backend test suite from an empty working directory with the first-party import boundary active. Review criterion 11 **per product only after its complete exact-head CI gate passes**; no automatic increment from a green build.

The local rehearsal compared all 379 reviewed backend/engine/shared source and package manifests to both draft trees 0a8d27e and 90b6441, then built and installed 27 first-party wheels across 14 candidates and compared 653 installed files. The repeat at the latter base also verified the direct base requirements' installed versions, retained each candidate archive SHA-256, rejected a wrong revision using the actual package and rechecked every preserved file. The local static assets were explicitly synthetic fixtures because Flutter is absent in this workspace. All 14 installed unit suites completed: 398 cases, 294 passed and 104 skipped (33 iMail and 71 Accounting service-dependent cases). Existing local dependency warnings remain. Four candidate archive integrity and three register cases passed. The actual compiled frontend artifacts, hosted full suite, and independent acceptance review remain pending. Third-party wheels are not bundled, configured provider-backed runtime/real rollout is not established, and prior-version cutover or live rollback has not been performed. Keep all reviewed scores unchanged pending sufficient exact-head evidence.


### Representative mixed performance acceptance candidate

The [reviewed-workflow workload](PERFORMANCE.md#representative-reviewed-workflows-with-concurrent-reads-and-sign-ins) expands the four historically flagged products to 1,024 synthetic records each, real product mutation and receipt paths, concurrent login and read lanes and full row/audit reconciliation. Local sequential SQLite fixture cases passed (192 reviewed workflows and 1,536 checked read batches total), not concurrent PostgreSQL timing or real account-authentication evidence. Required security-off/on measurements and exact-SHA CI are pending. The four existing 5/10 performance scores remain unchanged until achieved evidence is independently assessed against the existing rubric.


### Identity local lifecycle and selective recovery acceptance candidate

The product can explicitly compose local registration and recovery with its
own configured verifier; this does not enable public issuance or create
privileged registrations. Seven local backend cases passed, including the
actual product API in both security modes and an enrolled-factor reset
exercise with replay rejection. The expanded selective sign-out/lifecycle
browser and restored PostgreSQL checks remain required on the exact code SHA.
This is not live registration, issuer acceptance or independently approved
historical authority. Identity remains at 121/160 until a complete criterion
acceptance package has been reviewed.


### Accounting restore performance acceptance candidate

The restricted concurrent statement package compares exact source and restored financial data under current approved runtime grants, including explicit denials and predeclared fixture latency bounds. Local harness tests and the available Accounting suite passed, but 71 PostgreSQL-only tests were skipped and the actual six-lane source/restore acceptance has not run locally. See PERFORMANCE.md. Retain the existing Accounting Performance score (6/10) pending exact hosted evidence and independent review.


### Office restored content performance candidate

The local temporary SQLite backup exercise passed 180 exact encrypted source/restore revision comparisons and 360 four-lane content/history/foreign-denial batches, plus synthetic lost-reply recovery and retention/replay checks. Native authentication is simulated in this mode. The separate PostgreSQL archive/native-login evidence remains pending. No additional criterion points until the actual isolated hosted gate and independent review.

### Integrated candidate local PostgreSQL evidence (31 December)

On the candidate based on [bf22deb](https://github.com/ithute-stak/ithute/commit/bf22deb1cbd8a11288ffd37657ab767a390cfe04), actual PostgreSQL 16.2 disposable fixtures superseded the earlier fixture-only limitation for the representative mixed workloads, Operations and Office. The exact [delivery failure at dcf6b74](https://github.com/ithute-stak/ithute/actions/runs/52965432545/job/163988247489) was after exact accessible review, one committed lost reply, read-only receipt and sign-out: the final comparison received a font Path instead of the source database. The focused bf22deb correction preserves all original assertions. The local HTTP-only source/restore receipt check passed. At bf22deb, [frontend-regression](https://github.com/ithute-stak/ithute/actions/runs/52968355014/job/163997941311) passed: loopback fonts loaded, the actual visible accessible heading and 2 × Parcel were present (not 1 × Parcel), the exact submitted request survived the simulated 503 without a duplicate write, the read-only receipt and source/restored snapshot reconciliation passed, and sign-out was verified. The [standalone Business Documents job](https://github.com/ithute-stak/ithute/actions/runs/52968355014/job/163998710758) also passed backend, native widgets, Chrome widgets and build. This closes the two red acceptance jobs, not the broader Business Documents frontend, independent issuer/history or accessibility criteria.

The integrated work ran the existing fourteen-product Identity recovery suite (security off/on, stale restore, race and replay), the new seven Identity and fifteen Operations backend cases, both Operations role/threshold/session restore modes, fifteen Office backend cases and the full encrypted PostgreSQL content restore. Both representative mixed workload passes reconciled all records and events; Mail Operations retained 25/48 and 27/48 over-two-second workflow flags. See [measured timings](PERFORMANCE.md#integrated-candidate-disposable-postgresql-162-prepublication-repeat-31-december-2026). Accounting's four workload harness cases passed; its disposable PostgreSQL test command failed during initialization of six classes because the local runtime does not provide btree_gist. No test was weakened or reclassified as passed. Actual hosted package installation, complete compiled UI, Accounting restricted PostgreSQL and independent criterion review remain gates. The 224 scored cells and thresholds remain unchanged.

In the integrated candidate's isolated local prepublication run, all fourteen source backend suites completed 405 cases (331 passed, 74 explicit skips: three iMail and 71 Accounting). All fourteen actual first-party wheel kits installed from disposable offline archives; the install integrity tests served three explicitly synthetic static fixture assets per product, compared 653 installed first-party package files and executed the installed backend suite: 405 cases (301 passed, 104 explicit database-dependent skips, including 33 iMail and 71 Accounting). No local Flutter compilation was performed. The 224-cell consistency check and five archive/font, three gap-register, four Accounting harness and fourteen architecture Python tests passed. None of this is an actual compiled release candidate on the exact hosted SHA; the fourteen standalone hosted installation steps will establish that evidence or expose a failure.

The local disposable integration regression also passed the catalog login/optional SSO and security-enabled audience checks, product security policy, product session isolation and product API scope scripts. Explicit product test skips and the Accounting extension failure remain recorded above.

The entire exact bf22deb baseline gate was verified terminal on 31 December: 16/16 workflows and 20/20 Product architecture jobs in [run 52968355014](https://github.com/ithute-stak/ithute/actions/runs/52968355014), including both Business Documents checks. The integrated six-package draft update may now proceed to its own exact CI; the baseline green build does not confer additional points.

### Integrated candidate exact hosted regression gate

[af5e987fbf000ef997ba82588ff61572fec0c0ef](https://github.com/ithute-stak/ithute/commit/af5e987fbf000ef997ba82588ff61572fec0c0ef) completed 15/16 workflows; Product architecture [run 52971138006](https://github.com/ithute-stak/ithute/actions/runs/52971138006) passed backend-regression and imail-desktop, failed boundaries and frontend-regression, and skipped standalone, shared and imail-persistence before their actual cases ran. The compiled Business Documents receipt **passed again** within the frontend job, including all four loopback font faces, exact accessible review heading and 2 × Parcel, committed 503, receipt and restored reconciliation. The subsequent Identity browser completed selective session sign-out and read-only recovery with one committed action, but its redemption test counted the prior secured sign-in form before establishing the new mode's accessibility tree; the trace proves a field-count mismatch, not the reason for that mismatch or a successful registration. The correction requires the new save action and three distinct named visible editors, rechecks the exact count after rendering and compares the actual submitted payload without logging secrets. Exact hosted browser proof remains required.

The Python boundary gate rejected private Identity runtime imports and specific test-only Identity/Accounting fixture imports. The repair exposes the opt-in Lifecycle composition class through the supported shared API and allows only the expressly listed fixture imports in those exact two test paths (Identity also requires its declared shared dependency); negative tests deny those same imports from runtime, other tests and arbitrary modules. Identity's isolated CI explicitly installs the shared security and test extras. Local candidate: 15 architecture unit tests, inspected Python boundary checks on both product trees, 68 shared backend tests, 4 Accounting workload unit tests, and 3 Identity lifecycle integration tests passed. Hosted full architecture and acceptance evidence still pending. No readiness point awarded. The independent review gate remains unchanged.

The actual disposable PostgreSQL HTTP-only Identity selective revocation, lost-reply comparison, invitation and recovery also passed with the repaired shared composition API; this does not replace compiled Chromium acceptance.

### Integrated offline kit and Operations malformed-response corrections (31 December)

The exact [19bfd97](https://github.com/ithute-stak/ithute/commit/19bfd97b486e7e566132f09ef6b9806acdb62642) [architecture run 52976236820](https://github.com/ithute-stak/ithute/actions/runs/52976236820) passed boundaries, backend-regression, imail-desktop, imail-persistence and shared. Thirteen standalone jobs completed native widget checks and actual web builds, then failed at the offline candidate path guard. The old error omitted the rejected pathname. Flutter 3.32.8's build system creates root-only `.last_build_id` incremental metadata (a bare 32-character lowercase hexadecimal build ID). The candidate assembler now excludes only a regular root file of this precise shape, documents the exclusion in output, rejects malformed markers, links, directories with hidden names, nested markers and all other unexpected paths, and preserves the complete runtime manifest/digest/install checks. The new diagnostic identifies other rejected paths. This is a source-supported explanation to confirm in hosted CI, not a claim that the old trace included the name. Seven local synthetic package/font tests pass, including identical archive digest with or without the build marker. Actual compiled installation and installed regressions still have to pass separately for each product.

The Operations standalone job 164024690261 passed 25 widget cases and failed two malformed wire-number cases before its build. The shared decoder correctly throws FormatException for the decimal token; the compare view used a generic unavailable message, rather than the test's valid-but-nonmatching response message. A distinct invalid-response state now preserves the reviewed values, keeps form editing/resending disabled, permits comparison or dismissal only, and maintains exact save-count, focus and dismissal assertions. Local Dart syntax parsing passed; actual native/Chrome widget and compiled-browser execution remain hosted requirements.

The same exact Accounting standalone job 164024690193 passed the extension-backed restricted database rehearsal before its unrelated package error. The four measured source/restored forward/reverse runs each compared 224 batches (896 total), zero exceeded two seconds, p95 ranged 39.44–41.93 ms and worst observed batch was 59.56 ms. Restored coverage included 216 companies and 294 accounts; five privilege and seven routine changes were rejected and coverage reverified. These are actual disposable PostgreSQL results, not proof of complete commercial or historical acceptance. Review criterion 13 against the existing acceptance definition once the integrated regression gate and independent evidence review are complete. No score award in this correction.

Exact frontend job 164024080308 then passed all preceding compiled workflows including [Business Documents and Identity](https://github.com/ithute-stak/ithute/actions/runs/52976236820/job/164024080308) (the actual selective sign-out, invitation and recovery completed, not merely the widget tests). Operations loaded all four loopback fonts but timed out on the old selector requiring an input's own aria-label to begin with Server hostname, before the threshold read. The revised browser drives the real ordered Flutter editing controls, consistent with the already-passing Hardware/Hosting drivers; the associated widget check pins all five labels and order, and the real GET query and exact POST payload, saved value, 503, read-only comparison, scope and snapshot assertions remain. Explicitly register the threshold route for the shared integer wire decoder in the actual Operations app (not just the direct widget fixture). Native and compiled evidence is still required.

All 14 actual first-party wheel kits built and installed locally again using the corrected verifier and three explicitly synthetic static assets plus the synthetic Flutter-marker-shaped file. Each archive excluded the exact root marker and served the retained fixture assets; 405 installed test cases, 301 passed and 104 explicit database-dependent skips (Accounting 71 and iMail 33); all source package/test paths used were checked against the exact draft tree. This is real wheel install integrity but not a compiled frontend release candidate or waived skip.

The repaired Operations browser harness also passed its independent disposable PostgreSQL HTTP-only variant, including committed unavailable reply, restored snapshot and audit/tenant checks. Local Python/Dart syntax checks passed; direct compiled Chromium/native Flutter are unavailable in this runner.

Exact 19bfd97 ended with 15/16 workflows and 5/20 architecture jobs passing; 15 architecture jobs failed as described above. Persistence job 164024690095 passed the representative domain, hosting, hardware and mail-operations workloads with both security modes and reversed order: per workload/mode 1,024 records across two tenants, 48 reviewed writes, 384 concurrent read batches and 48 logins. No measured reviewed workflow, read batch or login exceeded two seconds on the hosted runner; the worst reviewed-workflow maximum was 914.78 ms. Four hundred logins and 3,200 mixed reads also stayed below two seconds. Earlier local timing flags remain recorded; these results are bounded synthetic evidence, not live capacity proof. The Office source/restored encrypted workload reconciled 180 exact ciphertext rows in three formats for two owners, 180 source revision reads, and 180 batches in each order (p95 95.45/96.05 ms, maximum 131.11 ms, zero above two seconds). Review criterion 13 and the encrypted-ownership/recovery evidence against the existing rubric after the integrated gate; no point change without independent review.

### Actual compiled offline candidate gate — exact draft ad1c0dd

The [architecture run 52985551187](https://github.com/ithute-stak/ithute/actions/runs/52985551187) is associated with draft head ad1c0ddce98a5abc1835fa9ae632bd9434aa52f8. The checkout is GitHub's ephemeral PR test commit f1dc6f88ba9054f93b1271b94eb2c6b2e6a3894e, whose second parent is that head and whose **entire Git tree** fb9656374083d322c8a2bf072d659e598eacedea is identical to the head (both complete trees checked, zero differing file blobs or modes). This is exact source evidence and not an actual PR merge. The manifest accurately records the checkout SHA.

The actual root-only Flutter metadata exclusion succeeded. Eleven standalone jobs passed native and Chrome tests, real web builds and offline installed-candidate verification. Each checked all manifest assets/digests and served three actual compiled files via the installed API, rejected a foreign revision, and ran the installed product tests. Their exact archive digests and explicit skips follow:

- developer: [164055836156](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836156); installed backend 14/14, skipped 0; first-party wheels 2, web assets 21; archive SHA-256 `eae8cfb89018f0d6deeb6d89edab392f34641062d551eaa621cbf0cab2ee8758`.
- customer_operations: [164055836177](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836177); installed backend 19/19, skipped 0; first-party wheels 2, web assets 21; archive SHA-256 `08c3ed223865f78313bb9e10c46d18ff7bb9e99b4444952da0f77922ded1ebfe`.
- hosting: [164055836196](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836196); installed backend 15/15, skipped 0; first-party wheels 2, web assets 21; archive SHA-256 `6e2ef662a314c0b67f09c85cab735ff1122ef48c0bf220501635e1c452102a5e`.
- mail_operations: [164055836230](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836230); installed backend 16/16, skipped 0; first-party wheels 2, web assets 21; archive SHA-256 `34a9065756c2e7d49a774a6cdcbce9ae2959f64757a1d3a6ccaefd5dd5f29312`.
- imail: [164055836247](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836247); installed backend 85/118, skipped 33; first-party wheels 2, web assets 56; archive SHA-256 `649697e7a658c88a2cf807dc7ec76436f190dfb6a8e179f1851561228494c185`.
- identity: [164055836250](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836250); installed backend 7/7, skipped 0; first-party wheels 2, web assets 26; archive SHA-256 `a7475839e4267884412b10a70904ac65eda3cec81d0329250c26896410b2bb3e`.
- business_documents: [164055836252](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836252); installed backend 15/15, skipped 0; first-party wheels 3, web assets 26; archive SHA-256 `99fb2595630f2cb864752a02d01a2f55f252d052e79772eb6ba11789616e044b`.
- operations: [164055836289](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836289); installed backend 15/15, skipped 0; first-party wheels 2, web assets 26; archive SHA-256 `2a93307d0656bd83ab61edd801f4885847afeaa23bec966a2051aa65bff27708`.
- hardware: [164055836326](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836326); installed backend 18/18, skipped 0; first-party wheels 2, web assets 21; archive SHA-256 `40f0095cc9e7704fc8f96cbec165c5b6ce7906fbb5745ac3550767fffe6165be`.
- domains: [164055836331](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836331); installed backend 17/17, skipped 0; first-party wheels 2, web assets 21; archive SHA-256 `3cfe244c38a4a8fc0e601b08fe5520085d8bf0df0fb36f495fac22c487e86710`.
- accounting: [164055836258](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055836258); installed backend 50/121, skipped 71; first-party wheels 1, web assets 22; archive SHA-256 `6f391faae65a7656592c57945d39ecdecf400683ff8541f36d0ac0b514c6333d`.

Total 375 installed test cases, 271 passed, 104 explicit database-dependent skips (iMail 33, Accounting 71); those require their separate disposable database gates and are not passed cases. Billing (164055836210), Security (164055836336) and Office (164055836199) all got past the old artifact path guard, but the probe imported FastAPI TestClient before the product tests and failed because the clean runner had no HTTP test transport. Their native backend/widget and web build steps passed; the subsequent Chrome step was skipped by the failure. The logs show FastAPI 0.170.8 / Starlette 1.11.2; the successful Operations kit uses exactly the repository's existing httpx 0.28.1 compatibility path (Starlette emits a deprecation warning proposing httpx2). Install that already-reviewed pin as a **test-only** runner dependency for every standalone product, not as a new product runtime dependency or a change to any inspection/test. Keep the warning visible and evaluate the newer transport separately rather than silently dropping any installed test. All previous workflow triggers, permissions and test steps remain. No score award before independent review of the whole applicable criterion and integrated gate.

Accounting's separate restricted database statement workload repeated 896 batches, p95 49.89–53.51 ms, max 65.62 ms, zero over two seconds; measured restricted subset of 48 companies, 119 posted journals, 271 posted lines and 109 approved grants, six lanes, three negative cases, no posted company lacking a reader, peak Python process RSS 65,408 KiB. This is bounded disposable evidence, distinct from the complete restored company/account inventory. No live capacity claim.

The exact frontend job [164055051290](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055051290) passed all preceding compiled workflows, again including Business Documents and Identity lifecycle, and loaded all four bundled Operations fonts. Unlike the previous hostname locator failure, the actual threshold GET returned 200 and the exact initial body; the next attempted click on the fifth semantics input timed out waiting for the expected prefilled value in the real editable control. The log does not identify the actual focused value or prove whether DOM order, scrolling or editing-control attachment caused it. Replace the implicit index assumption with an actual product-owned keyboard flow: focus the first reviewed limit after a successful load, provide explicit focus nodes/Next actions and verify each old numeric value in order by genuine keyboard traversal, then verify a separate accessible exact changed-limit summary before confirming the real POST. The new narrow widget test checks the actual focus nodes, all original numbers, exact proposed value and explicit save; dispose the semantics handle in the body. The browser retains the POST, committed 503, read-only GET comparison, restored table/audit, tenant scope and sign-out assertions. Bounded failure diagnostics record known-label/value-match booleans only, not raw values or secrets. Local Python compilation and packaging/boundary/register unit checks pass; no Flutter SDK or Chromium available in this runner. Hosted native/Chrome/compiled evidence is mandatory before claiming the workflow passed.

The final exact ad1c0dd persistence job [164055835819](https://github.com/ithute-stak/ithute/actions/runs/52985551187/job/164055835819) passed all steps, including the isolated restore-heavy and wheel/HTTP gates. The four reviewed-write products (Domains, Hardware, Hosting, Mail Operations) each completed two fresh 1,024-record, two-tenant cohorts, security off and on/reversed order, with 48 writes, 384 concurrent reads and 48 logins per cohort, exact audit verification and no operation exceeding two seconds (worst of all measured reviewed changes 772.07 ms, Mail Operations). All 14 isolated loopback sign-in wheel checks completed, too. Final exact-head aggregate: 15/16 workflows green, 16/20 architecture jobs green, four failures identified above, no pending. These corrections do not convert this still-red gate to acceptance. 

### All fourteen actual installed-candidate checks — exact draft 0a5a41c

The [architecture run 52988718852](https://github.com/ithute-stak/ithute/actions/runs/52988718852) is associated with draft head 0a5a41cab2d2b7451d04dcfbc5dfcf12c20fa053. Hosted test checkout bc81b77c32200768542e273c9a3c412e1868f978 has second parent that exact draft and the **identical entire tree** 0666b3ecdd910eca9d37d2c25a51402c687983ef. No actual merge. All fourteen standalone jobs now passed native and Chrome checks, actual Flutter compiled asset build, verified package installation into a disposable target and installed product regressions. The three former missing HTTP test transport jobs passed with the retained repository pin. 27 first-party wheels, 405 installed cases, 301 passed, 104 explicit DB skips (Accounting 71 and iMail 33); separate persistence and Accounting database steps passed. Starlette's httpx compatibility deprecation warning remains visible, as do the existing Flutter dependency-version notices. Nothing published as a release.

- accounting: [164066393838](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393838); installed 50/121, skipped 71; 1 wheels, 57 verified package files, 22 compiled assets; archive SHA-256 `477e9970fc2422a5b4efb49be84ccff1dcceef407fade250d4d79dd35da4049d`.
- business_documents: [164066393860](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393860); installed 15/15, skipped 0; 3 wheels, 43 verified package files, 26 compiled assets; archive SHA-256 `9c35b42e2b656f1259930aa83be996e67ab525f7e901aeddd78fb297eb308873`.
- office: [164066393869](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393869); installed 15/15, skipped 0; 1 wheels, 8 verified package files, 23 compiled assets; archive SHA-256 `88dc1e3253a62593affd044a76f1106d58705596a11a83423962eb0b90c7d401`.
- developer: [164066393888](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393888); installed 14/14, skipped 0; 2 wheels, 38 verified package files, 21 compiled assets; archive SHA-256 `046b85664566ac5b6aace352a842643ebb4e670ec6ca0e4dbc8b5e48c245dfe2`.
- imail: [164066393889](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393889); installed 85/118, skipped 33; 2 wheels, 156 verified package files, 56 compiled assets; archive SHA-256 `9ed812d89505d11abb5f248bdda85e951bbd9cda4463ef75d02b8c4056541617`.
- hosting: [164066393890](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393890); installed 15/15, skipped 0; 2 wheels, 40 verified package files, 21 compiled assets; archive SHA-256 `7e4afbc5da7dd3babc3b6aee132b0a75feaa3bd8e19598f1772c68f898850326`.
- domains: [164066393904](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393904); installed 17/17, skipped 0; 2 wheels, 41 verified package files, 21 compiled assets; archive SHA-256 `4fafb52af96fd40901ff7cf3b385d836e04689b7d4960f16442275c1bff714e7`.
- mail_operations: [164066393918](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393918); installed 16/16, skipped 0; 2 wheels, 43 verified package files, 21 compiled assets; archive SHA-256 `b69fcf2f415a770e9a67e6ee20eb871771d37620425c0974faf539ec1e362527`.
- operations: [164066393919](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393919); installed 15/15, skipped 0; 2 wheels, 38 verified package files, 26 compiled assets; archive SHA-256 `77191f4820dea4e8fb6afc6a30129757a273237c8357a0b6a2a630aaa323d917`.
- billing: [164066393933](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393933); installed 9/9, skipped 0; 2 wheels, 40 verified package files, 21 compiled assets; archive SHA-256 `5bb87a724e8570bce6ced4f9597d49e6596416bf07f3dd4e6d1e1985c8768bba`.
- customer_operations: [164066393935](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393935); installed 19/19, skipped 0; 2 wheels, 38 verified package files, 21 compiled assets; archive SHA-256 `b3a05e0620353e515b2462a24028a5c7ff85934a7bd31a323a6997b99cf9c427`.
- security: [164066393955](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393955); installed 6/6, skipped 0; 2 wheels, 37 verified package files, 21 compiled assets; archive SHA-256 `e0040ad69087c6396055c257fc1bb0af22ede71e8182d7d969acebec8bcdc190`.
- hardware: [164066393970](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066393970); installed 18/18, skipped 0; 2 wheels, 43 verified package files, 21 compiled assets; archive SHA-256 `c1e9b07b2417c89d9d7c2c1d8d17af0a2346eb41e00455089cfdc1c137620cf1`.
- identity: [164066394003](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164066394003); installed 7/7, skipped 0; 2 wheels, 31 verified package files, 26 compiled assets; archive SHA-256 `57b34274309650629b17f9af48c5b53d68383cacfef9beb5e642efdc5c32cfeb`.

Criterion 11's next-level installability package has substantial direct evidence across all 14; it still requires the integrated regression and separate evidence review before an award. Third-party dependency closure and real operation/approved cutover are not established. No change in scores.

Exact architecture status: 19/20 succeeded; 15/16 workflows, all terminal. The only red job [frontend-regression 164065597033](https://github.com/ithute-stak/ithute/actions/runs/52988718852/job/164065597033) passed preceding compiled Business Documents and Identity workflows and the Operations real threshold GET, all four focused numeric values in order, and stable replacement to 13. It subsequently timed out locating the exact change as a standalone aria-label, before any threshold write. The trace does not show whether the review action committed, whether the summary was outside the viewport, or how Chromium grouped static AX text. Apply the proven Business Documents review pattern to Operations: deliberate Tab/Enter from the real final editor, explicit focused and live review heading with child semantics boundary, verify both visible exact heading and exact changed-limit text via actual rendered DOM or nonignored AX with viewport geometry, and bounded real wheel scrolling from Confirm. Native narrow test now asserts the review-button primary focus, Enter action, heading focus, exact text and semantics, no save until explicit confirmation. Keep the exact POST and 503/read-only receipt, isolation, restore and sign-out assertions. Capture bounded label-match/geometry diagnostics if the next gate fails; never bypass the exact summary or assume a 200 GET proves review. Local Flutter and actual compiled Chromium are unavailable; hosted evidence pending. No readiness point awarded.



### Exact post-review compiled acceptance (326a70d)

The exact draft [326a70dbd46d9236436fb6ad387fffde65f990df](https://github.com/ithute-stak/ithute/commit/326a70dbd46d9236436fb6ad387fffde65f990df) ran [Product architecture 52994198553](https://github.com/ithute-stak/ithute/actions/runs/52994198553). Its ephemeral CI checkout 39000cc5bc471ba414b2e92228072cdfc9d6f2ef has this draft as second parent and its entire Git tree 4a415fff6e5a83c3a498b0d524d94afbee81022c is identical. The actual [frontend-regression 164084092613](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084092613) passed: real compiled DOM and nonignored accessibility tree exposed both “Check threshold changes” and “Offline (minutes) from 5 to 13”; the exact change then survived restore and a committed synthetic unavailable reply. The same job independently passed the prior Business Documents exact quantity, lost-reply readback, Identity selective revocation/invitation/recovery and earlier compiled paths. All fourteen native/build/Chrome/installed-candidate jobs passed.

Re-review of criterion 11 against the pre-existing 7→8 acceptance: inspected the earlier verifier source, including actual foreign-revision negative case, retained archive and entry hashes, exact first-party package-file comparison, isolated install, installed API serving three actual compiled entry assets and installed product regressions. Compared the exact checkout tree and each hosted independent job's retained candidate results below, rather than inferring acceptance from workflow status. These results total 27 first-party wheels, 653 verified installed files, 347 compiled assets and 405 installed-suite cases: 301 passed, 104 explicitly database-dependent skips (Accounting 71, iMail 33); the separate hosted database gates remain required. This is a technical evidence review against the existing next-level acceptance, not independent human release approval or live acceptance.
- accounting: [job 164084876291](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876291); 50/121 installed cases passed, 71 skipped; 1 wheels, 57 verified package files, 22 compiled assets; archive SHA-256 `ba8ad35a8adb176194cbf0402a572617618c437d6421cbf91437aa3649e5eccf`.
- billing: [job 164084876273](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876273); 9/9 installed cases passed, 0 skipped; 2 wheels, 40 verified package files, 21 compiled assets; archive SHA-256 `a14f40061b47d8739ccece763fad3ac48369c09a978b7b6266c16b286698395b`.
- business_documents: [job 164084876255](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876255); 15/15 installed cases passed, 0 skipped; 3 wheels, 43 verified package files, 26 compiled assets; archive SHA-256 `c4dab1b54ccc112e829f2b25a7c07cafab553b17d9ea460c67a113a37444f044`.
- customer_operations: [job 164084876215](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876215); 19/19 installed cases passed, 0 skipped; 2 wheels, 38 verified package files, 21 compiled assets; archive SHA-256 `e05a00087751d87ab38d4e45d30fd4eb7522ea9e7bdd4f187ec3a892d24f29b3`.
- developer: [job 164084876181](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876181); 14/14 installed cases passed, 0 skipped; 2 wheels, 38 verified package files, 21 compiled assets; archive SHA-256 `ae69dbcfef91d5db9c40c8a07629ffc480def5bd15df55b53cedbddd64074446`.
- domains: [job 164084876193](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876193); 17/17 installed cases passed, 0 skipped; 2 wheels, 41 verified package files, 21 compiled assets; archive SHA-256 `0bed8c3872752a6830096f191570d62735ca1ea0ab7caa458690b2375ecfec67`.
- hardware: [job 164084876208](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876208); 18/18 installed cases passed, 0 skipped; 2 wheels, 43 verified package files, 21 compiled assets; archive SHA-256 `2d8f3a437f7adf5d437471cdb056abcef288549782ed0b9cec2e52edebd1f4c0`.
- hosting: [job 164084876195](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876195); 15/15 installed cases passed, 0 skipped; 2 wheels, 40 verified package files, 21 compiled assets; archive SHA-256 `15af2b19aa349ed113f080d7e13d6411d1432c14c38503cdcac43c6386739428`.
- identity: [job 164084876186](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876186); 7/7 installed cases passed, 0 skipped; 2 wheels, 31 verified package files, 26 compiled assets; archive SHA-256 `a2f5be2dd8e91c8957c23d95f9821c7f2b1b4d486b03b4f8a82fd63a09407ab4`.
- imail: [job 164084876246](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876246); 85/118 installed cases passed, 33 skipped; 2 wheels, 156 verified package files, 56 compiled assets; archive SHA-256 `eb86317bf0b9bd7a49a6a96395d084448c8ad35c827a423921b0b5d7e9f9770e`.
- mail_operations: [job 164084876287](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876287); 16/16 installed cases passed, 0 skipped; 2 wheels, 43 verified package files, 21 compiled assets; archive SHA-256 `3f0b79beaa52eea0771aa27871d6f1f6179481cc9585f71ae1ee37977096c57d`.
- office: [job 164084876249](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876249); 15/15 installed cases passed, 0 skipped; 1 wheels, 8 verified package files, 23 compiled assets; archive SHA-256 `9600f35e6f6c112c04dde1c8ec12d0cf5e87bb9dcaa1986d15f77f8e91f25c02`.
- operations: [job 164084876363](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876363); 15/15 installed cases passed, 0 skipped; 2 wheels, 38 verified package files, 26 compiled assets; archive SHA-256 `fbfe5b38b0b43997910750175df46bf1ce4f111973894df4d6327c4c143b1b33`.
- security: [job 164084876300](https://github.com/ithute-stak/ithute/actions/runs/52994198553/job/164084876300); 6/6 installed cases passed, 0 skipped; 2 wheels, 37 verified package files, 21 compiled assets; archive SHA-256 `9462b55c9f630fac39d437ca55c9f304c91313fd509f0ed8d852edf7cba895f1`.

**Criterion 11 (Deployment) 7→8 is accepted for all fourteen products.** Exact 326a70d completed all 16 workflows and all 20 architecture jobs with no failed or pending required jobs. The pre-existing first-party compiled-kit acceptance definition is met on the independent hosted runner and the evidence was reviewed per product as above. This closes 14 points, one per product, rather than assigning points for a green build. All other 210 reviewed criterion cells remain unchanged. The complete first-party candidate proof is distinct from the pending base third-party wheel closure on clean venvs, optional provider/dependency profiles, version rollback and independent release or operator acceptance. Do not count skipped tests as passing. No production cutover, artifact publishing, migration or live provider action occurred.

### Next acceptance batch: isolated full dependency closure and mixed reviewed workloads

This batch keeps every old workflow check and adds fresh acceptance exercises: derive exact active base and explicit test-only dependencies from installed metadata, stage reviewed pinned public wheels on the disposable CI runner only, verify compatible wheel/manifest identity and full closure, replay the installed archive into empty non-system-site venvs using no index, check exact inventory and dependencies, serve the compiled assets and API over real loopback from the base-only runtime, then run the unchanged product suite in its explicit probe/test profile. The product's base runtime does not inherit test-only transport. The shared synthetic tests exercise active extras/cycles, version/metadata drift, missing/surplus/duplicate/incompatible inputs, actual archive installation and absence of a staged test-only package in the base environment. Seven local tests passed, including actual offline venv creation. Real all-product third-party wheel and compiled runtime evidence requires the new exact CI.

The independent Operations and Business Documents mixed PostgreSQL workload exercises 512 synthetic records per product, 48 reviewed writes and 384 checked reads per mode/order, in both security modes, with precise row/audit/series/encrypted payload reconciliation, explicit role/tenant and replay denials, sign-out and bounded process RSS and latency. Business Documents exercises one actual committed save followed by a simulated unavailable reply and exact read-only receipt, alongside same-owner separate sessions and independent owners. Operations compares the resulting thresholds and exact revision/audit change. The four previous mixed workloads also record a predeclared process RSS bound, without weakening existing latency or functional checks. Six harness tests passed locally; actual isolated PostgreSQL exercises await hosted CI. Local Flutter, real compiled Chromium and PostgreSQL executables/dependencies are unavailable in this invocation. No new performance or higher installability score is awarded by these candidate changes.

### Corrective gate after 5aa0565

Exact 5aa0565e4f2a99b9f3f5b0471a0d170728b00fce completed 15/16 workflows. Product architecture run 52997102469: frontend-regression, backend-regression and imail-desktop passed; boundaries 164093820599 failed in the existing broad Python discovery because test_reviewed_workload used a relative import when loaded as a top-level test module (27 other cases ran). The dependent persistence, shared and standalone matrix did not run, so neither the new complete-wheel replay nor the mixed PostgreSQL workloads is accepted. The correction uses an absolute package import and an explicit unittest entry point: the existing broad discovery runs all 33 tests locally, and the exact dedicated module command now executes all six tests instead of merely importing them. The 15 local architecture Python tests, 224-cell checker and gap register also pass. No workflow, runtime, score or test requirements are relaxed. Hosted Dart/Flutter, actual full wheel closures and persistence need the next exact CI. The independently reviewed first-party installation evidence from green 326a70d remains the basis of the earned criterion-11 points.

- [Mixed Accounting and Office restoration acceptance](PERFORMANCE.md#mixed-post-restore-accounting-and-office-workflow-acceptance) extends the earlier read-only performance runs to independently reviewed journal writes and encrypted version changes while other lanes read under actual restricted scope. The new exact-revision reconciliation helper has focused negative cases; complete native PostgreSQL mixed performance and recovery evidence is pending the new revision's hosted jobs. Both product criterion 13 scores stay unchanged pending evidence and review.

### Complete dependency closure — exact 77d5617 standalone job evidence

All fourteen standalone jobs succeeded on architecture run [53003134744](https://github.com/ithute-stak/ithute/actions/runs/53003134744). The PR-head run is `77d56172ab0a1ce3ae17a323d4834ae8ba3da3a2`; the actual checkout was GitHub's temporary merge-test commit `89f33196db139070d11166ef61c942ee3eaaaab7`. Its tree is byte-identical to the draft head (`d9d2f6ea20a2f8ddda22813846b5643179c66ca1`), with that draft head as a parent. The output records a real base-only loopback API/compiled asset probe, exact closure metadata and wheel digests, isolated no-index install and the existing installed unit suite. The totals are 303 runtime distributions and 319 wheel instances across product-specific candidates; 405 installed cases (301 pass and 104 explicit database-dependent skips: 33 iMail, 71 Accounting). The native Accounting PostgreSQL standalone suite and restore also passed. Preserve the test-only HTTP transport and optional extra boundary; no release was published.

- [accounting](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738875): 17 / 3 base/probe-only distributions; 121 (71) installed cases (skipped); archive `8470329d879a583a5e24ff4520f8adb7007de5b2103a3073246b79bbfef06732`.
- [billing](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738814): 19 / 3 base/probe-only distributions; 9 (0) installed cases (skipped); archive `d6cd9006ab6fd773815e8440e070d5f56d9b21fb4352c3017ff612611b0b7bdc`.
- [business_documents](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738852): 29 / 0 base/probe-only distributions; 15 (0) installed cases (skipped); archive `bd7711004b6b4b782b5934a5c2ddaab9f7940607d856400c144b57c2d43cd49d`.
- [customer_operations](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738787): 24 / 0 base/probe-only distributions; 19 (0) installed cases (skipped); archive `02df73f5373523fffe9192e9e69afe52e7efaf1b2f9eb9d5f6d32b7739eeb9da`.
- [developer](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738818): 22 / 0 base/probe-only distributions; 14 (0) installed cases (skipped); archive `19626c24e8af04174092d71bd7fda49611e25a84cb6aa03c670a0a7d4f0e83e9`.
- [domains](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738861): 22 / 0 base/probe-only distributions; 17 (0) installed cases (skipped); archive `747699e4ef18eb1bdaee3697d776ed799911c55792b8183fbf05a71d3fa3e0ce`.
- [hardware](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738948): 22 / 0 base/probe-only distributions; 18 (0) installed cases (skipped); archive `f9271b65f7b208ee68560382cec9030bd623cac2276b00c08e1c95ddeb38bd7c`.
- [hosting](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738889): 22 / 0 base/probe-only distributions; 15 (0) installed cases (skipped); archive `045b81bbc3a709a5509de7bc77aec5a4a8e9700ef651db0183541a02d80ee4f8`.
- [identity](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738867): 17 / 4 base/probe-only distributions; 7 (0) installed cases (skipped); archive `527f52d0a6abd9431ae58c58d825d53696f1b6359d8f3ff3113f46a3a0c2dc31`.
- [imail](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738793): 32 / 0 base/probe-only distributions; 118 (33) installed cases (skipped); archive `543794da6600d232a7db517dac35a652ff3e9d882300b6a142f37502f3303ce6`.
- [mail_operations](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738866): 22 / 0 base/probe-only distributions; 16 (0) installed cases (skipped); archive `bfbe03b950fbc4d9ac22a427bfc5ce202d3c8ffccdfd4b0f844b5f2801abf4ef`.
- [office](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738857): 16 / 3 base/probe-only distributions; 15 (0) installed cases (skipped); archive `221ac14ad480944f82a1cddd15ba155e6e1da730c2884606b5c8e1b198f12a83`.
- [operations](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738860): 22 / 0 base/probe-only distributions; 15 (0) installed cases (skipped); archive `204077bf0d9a3e29c92777c1d12864c5a7efe066964419527435e296871d3fef`.
- [security](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738913): 17 / 3 base/probe-only distributions; 6 (0) installed cases (skipped); archive `31d2926d3f0b11dfcac1319147e641c0c2dc8585d181a574baf46063d9cce0eb`.

These are real disposable release-candidate dependency checks, not an independently signed release, prior-version rollback, live cutover or operator acceptance. Criterion 11 stays at 8/10 for each product; the 9/10 acceptance package remains incomplete. Full integrated terminal status is recorded in the exact terminal review below. Retain the recorded deprecation warnings and explicit database-only test exclusions.


The exact 77d5617 [compiled frontend job](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114084987) succeeded. Business Documents exposed the precise accessible `2 × Parcel` (and not the prefilled `1 × Parcel`), deliberately saved and matched the receipt after a committed unavailable reply and restore. Identity selective revocation, invitation and recovery and Operations exact visible and accessibility-tree 5→13 review also passed. The standalone Business Documents job succeeded independently. The integrated persistence job subsequently passed; see the exact terminal review below.

Office's optional explicit licensing boundary is now enforced before owner lookup; unconfigured standalone compatibility is retained, and licence permission never substitutes for a role. The two local application tests (one new) passed. An initial test-client run emitted the existing HTTP transport deprecation warning; the final direct ASGI regression also passed without adding a test transport dependency. The exact candidate Office first-party wheel was built and installed locally without an index or dependencies, into a temporary target; both application tests also passed against those installed files using the existing runner FastAPI. That is a focused package regression, not the full clean dependency closure or native storage acceptance. The new native ProductLicenses/expired subscription and recovery checks await hosted confirmation. No criterion point is claimed from that local test.

### Exact 77d5617 terminal integrated review — criterion 13

All [16 workflows and 20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53003134744) passed, including both previously red Business Documents checks and the fully terminal persistence gate. [Detailed hosted measurements and reconciliation](PERFORMANCE.md#reviewed-exact-77d5617-mixed-workflow-and-login-gate) support six independently reviewed points under the existing next-level register: Business Documents criterion 13 6→7 (124→125 total), Operations 6→7 (123→124), Domains 5→6 (121→122), Hosting 5→6 (121→122), Hardware 5→6 (122→123), Mail Operations 5→6 (121→122). No other cell changed. The prior 5→6 flags are retained historically; the repeat under the actual hosted contention conditions had no new flags. Operations and Business Documents met all four measured mixed configurations with exact receipt and audit reconciliation, not just a green build. No release approval, real customer/operator/provider acceptance or live capacity is asserted. Total gap to 159 per product is now 479 points; no product has reached 152 or 159. Office and Accounting mixed native recovery acceptance is pending on the next exact revision; no points are awarded from its local test evidence. All 104 installed service-dependent skips remain explicit and are not counted as passes.


- **iMail atomic reviewed recovery candidate:** [disposable batch workflow](ISOLATED_OPERATIONS.md#atomic-approved-imail-queue-batch--disposable-rehearsal-only) adds explicit bounded all-or-nothing reconciliation of independently approved queue receipts, source snapshot consistency, deterministic locks, exact replay and late-conflict rollback. It preserves the single-receipt API and existing Maildir/content tests. The focused pure full-row reconciliation checks passed locally; actual restricted native source/restore, full product regressions and mixed timing evidence require hosted CI. This candidate does not establish actual transport acceptance, historical owner mappings, authenticated production operation or worker restart. No iMail criterion score is changed by the proposed code.

### Exact a7d78b4 terminal acceptance review — Accounting and Office

[All 16 workflows and 20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53012235638) passed on exact `a7d78b4f6efdf22caa6f936ebb7b0434fe703feb`; both Business Documents gates remain green. The [actual mixed restored workflow evidence](PERFORMANCE.md#exact-a7d78b4-mixed-post-restore-acceptance-review) meets the existing criterion 13 next-level checks in both orders: Accounting 6→7 (132→133 total), Office 6→7 (128→129 total). Two cells only; other 222 scores unchanged. Exact post-restore records, audit events or encrypted revisions, recovery/receipt and replay assertions, and concurrent reads met all declared latency, error and memory bounds. This is a bounded synthetic exercise, not historical mapping, independent key custody, live capacity, or real operator/provider acceptance. The former installed offline suite's 104 service-dependent skips are retained as skips; they do not establish native service evidence. Total deficit to 159 is now 477 points across 14 products, all individually below both 152 and 159. The new iMail approved batch still needs hosted native PostgreSQL and regression evidence before any point review.

### Hosting new reservation acceptance candidate

The [reviewed standalone creation and receipt workflow](ISOLATED_OPERATIONS.md#hosting-reviewed-creation-and-exact-unavailable-reply-receipt) adds an operator-visible create/review/confirm/reconcile path beyond the previous read-only receipt and cancellation panel. Explicit role/licence checks, canonical request, unavailable provider, duplicate race, no automatic resubmission, exact post-restore state and immutable audit evidence are required. Review Hosting criterion 6 (7→8) and criterion 8 (6→7) only upon actual exact-SHA native, Chrome widget, narrow compiled Chromium and PostgreSQL acceptance, all applicable regression gates, and independent evidence review. The prior 201 API and all cancellation tests remain. No score is changed by this candidate; historical placement/provider evidence is not claimed.

### Exact 74fadfa terminal gate — iMail mixed workload

All [16 workflows and 20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53020382602) succeeded; both Business Documents checks remain green. [Reviewed measurements](PERFORMANCE.md#exact-74fadfa-mixed-imail-queue-acceptance-review) from the actual native restricted PostgreSQL exercise close criterion 13 6→7 for iMail (132→133). Other 223 scores remain unchanged. Both execution orders verified 96 prior queued/sending records, exact 48 approved and 48 preserved, 48 replays, 24 committed and 24 replayed batches plus 384 concurrent reads, full modeled state and rollback. Maximum measured operation was 129.50 ms, maximum process RSS 164.79 MiB, zero over-bound samples and zero dispatches. Current deficit to 159 per product is 476 points. All fourteen remain below 152 and 159. The exact checkout tree matched the draft. All fourteen standalone offline closures succeeded: 303 base/319 total wheel instances, 407 installed test cases (303 passed and 104 explicitly skipped: Accounting 71, iMail 33). Accounting separately passed all 121 native cases; backend 1168 passed with 3 warnings. Skips are not native successes; independent real provider, operator, physical accessibility, historical ownership, prior-version rollback and live operating evidence remain outside this acceptance.

### Hosting boundary regression correction — exact 2c69549

The isolated [architecture boundary job](https://github.com/ithute-stak/ithute/actions/runs/53028559786/job/164199025987) rejected a private shared licensing import in the new Hosting test at exact `2c69549f3943d0cd2f0456fbd7319812f901fdd8`. The correction keeps product tests on the public access contract, retaining denied read/write, no placement, no inserted records and verifying actual policy calls. It exercises the original real expired-product-licence denial in the disposable composition browser fixture instead, where both exact routes must reject an otherwise authorized actor without plan or placement calls or any table change. An active licence must likewise not grant missing read or manage roles, nor allow another tenant. No import exceptions or checks are weakened. The independent [frontend job](https://github.com/ithute-stak/ithute/actions/runs/53028559786/job/164199026002) built Hosting and passed the previous cancellation test; the new creation workflow entered the reviewed fields and received the exact 404 preflight, demonstrating the submitted name/engine/size were correct, but timed out waiting for the review's single exact aria-label before any browser creation POST. This does not distinguish a clipped summary from an alternate or missing accessibility-tree representation. The product now gives both review and receipt explicit heading/child boundaries, and moves focus and the actual Flutter scroll viewport after a deliberate result. The browser accepts only the exact visible review and receipt labels, using the real DOM and Chromium accessibility-tree names with bounded wheel navigation and synthetic-only diagnostics; adds a separate exact heading requirement and retains the original exact preflight, POST body, 503/GET receipt, records and sign-out assertions. The native widget test also requires primary heading focus. Local actual Python boundary/package checks over all 14 products (384 files) and shared manifests pass; full hosted exact-SHA boundary, native and compiled browser regression verification remains required. The iMail evidence and all 224 reviewed scores stay unchanged.

### Exact e354393 terminal Hosting regression and offline font correction

The [exact e354393 architecture run](https://github.com/ithute-stak/ithute/actions/runs/53030213533) completed with 15/16 workflows and 19/20 architecture jobs successful (no pending). The boundary and all fourteen standalone jobs, including Hosting's 17 native/installed tests, analyzer, native and Chrome widgets and compiled build, succeeded. Backend regression: 1168 passed, three warnings. Actual installed regressions: 409 cases, 305 passed and 104 explicitly skipped (Accounting 71, iMail 33). Persistence and shared completed successfully. The [frontend job](https://github.com/ithute-stak/ithute/actions/runs/53030213533/job/164204503745) passed the old Hosting cancellation, then the new exact 404 receipt preflight, but observed neither exact review heading nor name/engine/size in visible DOM or AX. Diagnostics included an in-viewport dialog and group with the two review buttons but no known reviewed text; no browser creation POST took place. Mail Operations, Business Documents delivery, Identity and Operations subsequent browser steps were skipped by the failure, not passed. The Hosted source tree matched exact draft e354393ca52d1af4bf1785f141798bb954c57fd7.

Compare the prior green [compiled delivery job](https://github.com/ithute-stak/ithute/actions/runs/53020382602/job/164171862864): all four local Roboto faces actually returned over loopback, no external font host, and both exact review labels in visible DOM and AX. Hosting had no local font assets or explicit family while this isolated Chromium intentionally rejects all external resources. This is a concrete offline rendering dependency gap, not yet a proven sole cause of the missing text. Bundle the identical already-licensed local faces and licence in Hosting, select the family from the actual product session, verify compiled file digests and require real loopback font loads before review and after receipt. The exact helper now also checks exact text inside the real accessibility DOM when Chromium aggregates its accessible name, excluding aria-hidden or off-viewport nodes; retains exact visible aria-label/AX checks and both exact heading/summary assertions. The exact 404, explicit POST body, committed 503, only-GET receipt, one stored reservation, authorization, rollback, full state and sign-out requirements remain unchanged. Native and compiled regressions on the corrected SHA must establish whether the correction is sufficient. No points awarded; all 224 scores preserved.

### Domains reviewed manual order acceptance candidate

The [new complete local order request and exact receipt path](ISOLATED_OPERATIONS.md#domains-reviewed-manual-order-and-exact-unavailable-reply-receipt) addresses the selected standalone business workflow, preserving the previous 202 API and all draft/ownership/renewal checks. Review criteria 6 (7→8) and 8 (6→7) only after exact native, narrow compiled Chromium, restored state, duplicate/rollback, authorization and all applicable regression evidence passes and is independently reviewed. The candidate additionally uses a separate disposable non-superuser restored-store login, proves no UPDATE/DELETE/TRUNCATE on order/audit/claim/draft tables and no source/auth connection, and makes the required account-row-lock column grant explicit. This does not establish all runtime privileges or approved historical owners. The local pure comparator tests do not substitute for native database or browser evidence. No score change or external registrar acceptance is claimed.

Domains also carries the same known local-font prerequisite and exact byte/loopback loading checks for the new compiled review and fresh-session receipt, preserving exact content and no external resources. No new point before native and browser evidence.

### Mail Operations standalone request/decision history acceptance candidate

The [complete reviewed request, decision and exact history recovery package](ISOLATED_OPERATIONS.md#mail-operations-independent-reviewed-request-decision-and-history-recovery) adds a fresh sign-in recovery surface beyond the earlier single-session request and separate API approval. Exact role-appropriate reference, actual distinct actors, explicit deliberate review and confirmation, both unavailable-reply recoveries, full native restored state, immutable audit history and concurrent conflicting terminal replay must pass the isolated compiled/browser suite as well as native, Chrome widget and all applicable regression gates. Review criterion 6 (frontend) and 8 (business functionality) against the existing gap register only after actual exact-SHA acceptance and independent evidence review; no criterion or total changes in this candidate. This remains a simulated local administrative review, not provider execution or human operator acceptance.


### Exact ec56371 terminal acceptance review — Hosting reviewed reservation

[Exact Product architecture run 53036095829](https://github.com/ithute-stak/ithute/actions/runs/53036095829) on draft `ec56371600b885b2abdfe9d7d9f2971ad11dce3f`: all 16 workflow results and 20 architecture jobs successful. The hosted checkout `f4881a2aa42842ac2c2c12d6385c60804522137e` has the identical tree `c718e083ec0411a2115e41884aa2465c7c1da5f6`. [Actual Hosting standalone job 164224719684](https://github.com/ithute-stak/ithute/actions/runs/53036095829/job/164224719684) passed analysis, 17 installed/backend cases without skips, 11 native and 11 Chrome widget tests and compiled build. Its explicit review/edit, exact semantics, no write before confirmation, constrained one-time credential, mismatched receipt, unavailable reply and read-only recovery assertions passed. [Actual frontend job 164224012200](https://github.com/ithute-stak/ithute/actions/runs/53036095829/job/164224012200) loaded all four licensed Roboto faces via loopback, no external fallback, rendered the exact review heading and `reviewed · postgresql · 512 MB`, sent the deliberate exact reservation body, then recovered the exact receipt headline and summary. Recorded browser methods/statuses: GET 200, sign-in POST 200, GET 200, preflight GET 404, creation POST 503 (committed fixture response), receipt GET 200, sign-out POST 200. No other browser creation or provisioning. The same exercise verified the original cancellation workflow, synthetic provider failures, late audit rollback, competing duplicate refusal, roles and expired licence, original tenant/requester scope, exact restored reservations/audit/usage and unchanged source/foreign state. All previously skipped Mail Operations, Business Documents delivery, Identity and Operations frontend steps completed successfully.

Review against the unchanged rubric, not CI count: criterion 6 **7 → 8** (substantial local editor with reviewed editable state, error recovery and actual compiled readback), criterion 8 **6 → 7** (product-owned partial business workflow from local creation through durable exact receipt, validation, scoped authorization and audit). Hosting **122 → 124/160**; other 222 cells unchanged. Total deficit to the individual 159 target decreases from 476 to 474. All 14 products remain below 152 and 159. No provider execution/placement acceptance, real operator/device acceptance, authoritative historical node/creator mapping, production workload or complete runtime least privilege is claimed. All 14 installed offline closures had 409 service cases (305 passed; 104 explicitly skipped: Accounting 71, iMail 33). The host backend separately passed 1168 with three warnings. The installed skips are not service proof; the dedicated native/persistence gates remain part of the evidence. No production access, release or provisioning.

- [15cf42e](https://github.com/ithute-stak/ithute/commit/15cf42ece73e51854effc5aa584518c316a7b3e5) [frontend job 164236081260](https://github.com/ithute-stak/ithute/actions/runs/53039762945/job/164236081260) failed after the Domains compiled build and five delta tests succeeded; the synthetic broad late-audit CHECK rejected legitimate previously restored history during constraint creation. Correct the injection to target only the new fixture UUID; preserve earlier history and the strict rollback/no-receipt assertions. No Domains or Mail Operations score change. Native/compiled acceptance remains pending.

### Developer disabled staging candidate (unscored)

The [isolated disabled staging workflow](ISOLATED_OPERATIONS.md#disabled-developer-client-staging-and-exact-receipt) adds explicit review, confirmation, persisted disabled client and exact read-only recovery after a lost response, without issuing credentials or activating a client. The planned proof is actual restricted restored PostgreSQL and a compiled standalone narrow browser, plus existing widget and backend regression. Reassess criteria 6 and 8 only after the full exact-SHA gate and review; no earned score is changed by this candidate. The independent owner inventory, historical grant authority, real product integration and external accessibility acceptance remain open.

### Hardware reviewed inventory registration and interrupted confirmation candidate

The registration review, exact operator-bound receipt, preserved legacy IDs, and append-only registration/audit transaction complete a standalone local inventory creation path. The new isolated gate is intended to exercise exact review and one committed confirmation after a synthetic unavailable response, fresh sign-in receipt recovery, restricted restored runtime, same-tenant and cross-tenant denials, duplicate/replay and late audit rollback. Run `python -m unittest scripts.independence.test_hardware_registration_delta` and `python -m scripts.independence.hardware_registration_browser` after the existing offline Hardware web build in the disposable architecture workflow. The native API and Flutter widget suites remain required. **No matrix cell changes until exact-head end-to-end evidence and review are verified.** The fixture is not physical inventory ownership, an independently approved historical source mapping, a live provider check, or human accessibility acceptance.

### Exact a718fa0 terminal acceptance review — Domains and Mail Operations

[Exact Product architecture run 53043266553](https://github.com/ithute-stak/ithute/actions/runs/53043266553) on draft `a718fa09aff114edadce0507dbe9d74038645045`: 16/16 workflows and 20/20 architecture jobs succeeded. [Frontend job 164247629585](https://github.com/ithute-stak/ithute/actions/runs/53043266553/job/164247629585) completed the prior red Domains fixture and the full actual compiled browser suite, requiring local Roboto faces with no external font fallback, exact visible review/receipt labels and actual network actions. [Persistence 164248337915](https://github.com/ithute-stak/ithute/actions/runs/53043266553/job/164248337915) completed the full restored-state regressions. [Domains standalone 164248338020](https://github.com/ithute-stak/ithute/actions/runs/53043266553/job/164248338020): 18 backend tests, 22 native and 22 Chrome widget tests, analyzer, compiled web build and unpublished offline wheel closure. [Mail Operations standalone 164248338063](https://github.com/ithute-stak/ithute/actions/runs/53043266553/job/164248338063): 16 backend, 20 native and 20 Chrome widget tests, analyzer, compiled web build and offline closure.

- Domains criterion 6 **7 → 8**: substantial local order editor, corrected reviewed fields, explicit confirmation and fresh read-only recovery, verified actual compiled visible “Registration · reviewed.invalid · 2 years” and exact receipt. Criterion 8 **6 → 7**: local partial business workflow with validation/authorization, targeted late-audit rollback, concurrent exact replay, earlier/foreign history preserved, one committed unavailable reply and exact owner-bound readback after restored restricted runtime. No DNS change, registrar dispatch or real purchase.
- Mail Operations criterion 6 **7 → 8**: complete standalone request/independent decision/recovery UI, actual visible “retry · AB123” and “approved · retry · AB123,” exact fresh-session recorded receipt, stale/malformed/corrected values and keyboard recovery tests. Criterion 8 **6 → 7**: product-owned partial queue request/decision workflow with authorization and separate actors, both committed synthetic unavailable responses, complete receipt/history comparison on restored restricted store, no dispatch or actual transport approval.
- **Domains 122 → 124/160; Mail Operations 122 → 124/160.** Other 220 cells unchanged; 152 milestone and 159 target unchanged. The point review uses actual tested workflows and the existing criterion-closure definitions, not successful-build counts. Real registrar/provider/commercial acceptance, independently approved historical mappings, physical device and human accessibility acceptance remain open.
- Business Documents standalone 15 backend, 37 native and 37 Chrome tests; compiled browser proves exact visible and AX “2 × Parcel,” not prefilled “1 × Parcel,” one committed 503, exact read-only restored receipt and sign-out. Host regression 1,168 passed with three warnings, plus seven additional tests. Fourteen offline source-free installed suites each repeated; count one repeat only: 410 cases, 306 passed and 104 explicit service skips (Accounting 71; iMail 33). All 121 Accounting tests also ran with disposable PostgreSQL. No new score from these build/regression counts.

### Exact ebce0cb registration boundary correction

Product architecture run 53051738460 boundary job 164275531753 rejected the
new Hardware test module's cross-test import `test_workflows` under the
existing product import policy. The approved fix consolidates the two
registration cases into the original Hardware workflow fixture class, rather
than weakening or bypassing that policy. The old 17 and new two test bodies
are identical by AST comparison, with the original shared fixture retained.
The exact local Python architecture import scanner accepted all Hardware and
Developer backend files after consolidation. No Developer or Hardware point
is assigned; all exact gates, standalone native/Chrome tests and actual
database/browser evidence must pass. The prior reviewed Domains and Mail
Operations evidence remains intact.

The same exact run ended with 15/16 workflows passing. Frontend job
164275531658 failed during the Developer late-rollback fixture before the
compiled Developer browser could perform a write: psycopg interpreted the
literal SQL LIKE percent character as an invalid driver placeholder. The
fixture now uses an exact prefix comparison with PostgreSQL left/length,
retaining the tenant scope, earlier foreign staging audit, injected late
rejection, 409/404 and complete state assertions. The real Hardware compiled
registration step passed, including exact accessible reviewed station/tag,
one committed unavailable reply, restored receipt and fresh sign-in. The
boundary failure prevented standalone and persistence expansion; the frontend
failure skipped the subsequent Business Documents, Identity and Operations
browser checks. Exact architecture 2 successful of 20 expected (2 failed,
16 dependent jobs not run). Re-run the complete corrective SHA and review
both product criteria only on actual terminal evidence. No score change.


### Developer registration standalone analyzer correction (1 January 2027)

Exact `2bfdd6650073e045aabfa0e3ce9d6c8520a79c37`, [Product architecture 53053643476](https://github.com/ithute-stak/ithute/actions/runs/53053643476), completed 15/16 workflows and 19/20 architecture jobs. Boundary, backend, persistence, shared and compiled frontend jobs succeeded. The actual compiled frontend [164281712552](https://github.com/ithute-stak/ithute/actions/runs/53053643476/job/164281712552) confirmed Hardware's exact visible reviewed registration and stored receipt and Developer's exact visible staged client receipt, fresh session, restored append-only history and isolated races after the prior rollback fixture fix. Hardware standalone [164282384149](https://github.com/ithute-stak/ithute/actions/runs/53053643476/job/164282384149) passed 47 native and 47 Chrome widgets, 20 installed service tests, analyze and build. Business Documents standalone and its compiled browser regression passed. However Developer standalone [164282384103](https://github.com/ithute-stak/ithute/actions/runs/53053643476/job/164282384103) failed analysis at `test/staged_client_test.dart:16:5` with `equal_keys_in_const_map` after 15 installed backend cases passed; the subsequent native/Chrome/build cases did not execute. The corrective test uses one immutable identity binding and separate approved/requested scope lists, preserving every widget assertion and all application code. No score changes: rerun all required workflows/jobs and review the full acceptance evidence before closing criteria 6 or 8. No production, release, deployment, credentials, payments or real communications.

### Billing internal catalog proposal acceptance candidate

The next local candidate targets criterion 6 (substantial standalone editor)
and the broader business workflow gap in criterion 8, not commercial or
operator acceptance. It adds an opt-in tenant-private versioned proposal and
independent decision workflow, exact read-only receipt, recoverable unavailable
reply, validated source/terms binding and append-only reconciliation. These
operations never alter public plan terms, create charges or affect existing
subscription or financial history. The [acceptance rehearsal](ISOLATED_OPERATIONS.md#billing-private-catalog-proposal-rehearsal)
must actually pass on the exact integrated revision, including restored
restricted PostgreSQL, security off/on, prior/foreign state, conflicting
decisions, stale source, late rollback and compiled narrow browser. **No
Billing readiness score change from candidate preparation.** The four-point Domains
and Mail Operations decision is not repeated. Human/physical accessibility,
commercial agreement, external metering/payment and authoritative historical
catalog mapping remain distinct.

### Identity uncertain redemption and outstanding-code restore acceptance candidate

The previous selective sign-out and normal invitation/recovery browser exercise
remains required. A committed password change can lose its reply; the shared
opt-in lifecycle client now gives an explicit unconfirmed notice and clears
credentials, requiring deliberate fresh sign-in instead of replay. Storage
failure returns a private unavailable response. The new restricted restored
Identity rehearsal additionally starts with already issued, unused synthetic
codes, verifies expiration and scope, late rollback, exact one-winner
concurrent redemption and whole-table reconciliation in both security modes.
It preserves owner IDs, permissions, existing audit history, unrelated
sessions/tenants and enrolled factor continuity, including explicit fresh
sign-in. The [disposable exercise](ISOLATED_OPERATIONS.md#identity-restored-outstanding-invitation-and-recovery-receipts)
requires both real compiled browser modes, actual restricted PostgreSQL,
shared native/Chrome regression and the exact full gate. No score is assigned
from candidate preparation. Real issuer, independently reconciled code
inventory at recovery, historic consent and operator authority remain open.

### Exact 1736972 terminal acceptance review — Hardware and Developer

[Product architecture run 53057987699](https://github.com/ithute-stak/ithute/actions/runs/53057987699) for exact draft 1736972c9a9b93b7d31e58c3d51e44a7a0cd0a3d completed 16/16 workflows and 20/20 architecture jobs, checked 1 January 2027 02:16 Maseru. [Persistence 164296580376](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164296580376) succeeded including all restored workloads, restricted offline comparisons, all fourteen Identity link/withdrawal rehearsals and disposable wheel sign-ins.

[Frontend 164295777209](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164295777209) completed the real compiled Chromium steps. Hardware exact visible review “Reviewed station · LAB-NEW” and fresh-session “Stored registration for LAB-NEW.” appeared with all four local Roboto faces and no external font host. Developer exact visible “Check disabled client details”, “Name · Synthetic stage”, “fixture.stage · email · mail.read” and “Staged client receipt: fixture.stage · email · mail.read” appeared together across review and fresh receipt. Both completed the actual synthetic unavailable-response and restricted PostgreSQL append-only restoration and actor/tenant isolation checks, including prior rows, replay/concurrent single commit and late rollback tests. Business Documents explicitly confirmed DOM and accessibility tree “2 × Parcel” and not “1 × Parcel”, exact reviewed delivery after one committed unavailable reply and restore; Identity and Operations later browser steps also passed.

[Hardware standalone 164296580574](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164296580574): analyzer clean, 20 installed backend cases (zero skipped), 47 native and 47 Chrome widgets, compiled web build and first-party offline closure. [Developer standalone 164296580652](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164296580652): analyzer clean after the duplicate const map correction, 15 installed backend cases (zero skipped), 23 native and 23 Chrome widgets, compiled web build and offline closure. Business Documents standalone also passed (15 installed backend, 37 native, 37 Chrome, analyze/build).

- Hardware criterion 6 **7 → 8**: substantial standalone registration editor with reviewed corrected input, accessible visible description, explicit save and fresh receipt recovery; criterion 8 **7 → 8**: existing product-owned equipment/telemetry/maintenance plus actual standalone inventory creation, exact restricted restored history, operator and tenant isolation, conflict/replay and rollback, without external device effects.
- Developer criterion 6 **7 → 8**: substantial standalone disabled client staging editor with separately reviewed intent and approved binding, accessible visible reviewed name and scopes, exact fresh receipt; criterion 8 **7 → 8**: existing access approval/revocation plus actual scoped disabled client inventory workflow, conflict/replay/rollback and restored local product-owned history, without issuing client credentials or executing a provider operation.
- **Hardware 123 → 125/160; Developer 123 → 125/160.** Exactly four of 224 matrix cells change; other 220 unchanged. This is local workflow evidence, not physical inventory acceptance, credential issuance, independent historical source mapping, human accessibility or live operator/provider acceptance. All 14 remain below 152 and 159.
- Backend host regression 1,168 passed with three warnings plus seven additional tests. Shared backend ran 68 and shared frontend ran 50 native and 8 Chrome cases. Across all 14 source-free installed backend suites, one identical repeat counted: 413 cases, 309 passed, 104 explicit service-dependent skips (Accounting 71; iMail 33). Accounting's separate disposable PostgreSQL suite ran all 121. These build/test counts do not independently award points. Existing Node.js action deprecation, Starlette/httpx and punycode warnings remain visible in the exact logs.

### Exact 927e967 discovery correction (1 January 2027)

Exact draft 927e9676c00efa4672f3e42478426b7c3a7d80a9 ended 15/16 workflows. [Product architecture run 53060998402](https://github.com/ithute-stak/ithute/actions/runs/53060998402) had three successful jobs (frontend-regression 164305703404, imail-desktop 164305703618, backend-regression 164305703651), one failing boundaries job 164305703737 and skipped shared 164306257083, persistence 164306257063 and standalone matrix 164306255698 (14 product jobs not expanded). The architecture boundary unit tests passed all 15 cases before broad independence discovery failed: test_identity_lifecycle_delta imported its oracle using a package-relative import while unittest discover -s scripts/independence imports tests as top-level modules. This produced one import error among 76 discovered cases. Correct only the import to the existing absolute scripts.independence namespace; preserve test bodies, oracle, app code, conditions, workflow triggers and permissions. The exact failure was reproduced locally, then all three oracle tests passed both discovery and module invocation, and the entire exact 78-test independence discovery passed (including existing offline dependency-closure checks). The 224-cell checker and gap register also passed without changing scores. A local architecture fixture invocation could not run in the partial source workspace because products/imail was absent; the previous hosted architecture unit tests had passed. Hosted full gates must rerun.

The actual compiled frontend job succeeded, including the new Billing reviewed terms (“4 mailboxes · 2 domains · 12 months”, “Reviewed internal plan · LSL 12500 minor units”), synthetic whole-table reconciliation and receipt, and both new Identity committed-redemption unavailable-response notices with deliberate fresh login. Business Documents remained green, including DOM/AX “2 × Parcel” and absence of “1 × Parcel”. No score change yet: the full restored Identity lifecycle fixture, shared, native/Chrome and offline packaging suites were skipped downstream of the discovery error. Require 16 workflows and 20 architecture jobs on the corrective SHA before reviewing new points. No production migration, deployment or provider/commercial/physical acceptance.

### Exact 43854f5 terminal acceptance review — Billing and Identity

On 1 January 2027 the exact draft [43854f5c4bcfef7c4fd8d899f980573073350e71](https://github.com/ithute-stak/ithute/commit/43854f5c4bcfef7c4fd8d899f980573073350e71) passed all **16/16 workflows and 20/20 architecture jobs** in [Product architecture run 53064585289](https://github.com/ithute-stak/ithute/actions/runs/53064585289). The prior discovery failure at 927e967 is retained above. The corrected [boundaries job 164317420758](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317420758) actually ran 78 independence discovery cases and 15 architecture tests. The [frontend job 164317420912](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317420912) passed Billing private catalog proposal lifecycle twice (HTTP-only and compiled Chromium), restricted whole-table reconciliation, actual isolated actor/tenant and licensing checks, immutable decisions and rollback/race exercises. Actual exact visible labels “4 mailboxes · 2 domains · 12 months” and “Reviewed internal plan · LSL 12500 minor units” were matched before the proposal, after the committed synthetic 503 and in a fresh session; a separate decision also committed once with a simulated unavailable reply. The existing draft withdrawal path also passed. These internal proposals are deliberately non-applying: no public catalog change, subscription, invoice, provider payment or commercial approval was executed.

The same compiled job ran Identity invitation and recovery normally and again with both successful redemption replies replaced by synthetic 503s. It verified the visible exact notice “Password result unconfirmed. Sign in with the new password before requesting another code. Do not resubmit the same code.” twice, followed by fresh sign-in, separate session sign-out and unchanged unrelated state. The [persistence job 164317917672](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917672) explicitly passed the new **restricted restored** invitation/recovery exercise in both security modes (rollback, one-winner race, exact whole-table reconciliation, separate tenant and fresh sign-in). The existing fourteen-product locked invitation/reset/simulated SSO and recovery regressions passed. These are local issued synthetic codes, not provider or real issuer acceptance.

[Billing standalone 164317917949](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917949) ran 13 installed backend cases, 33 native and 33 Chrome widgets, analysis and build. [Identity standalone 164317917945](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917945) ran 7 installed backend cases, 11 native and 11 Chrome widgets, analysis and build. All fourteen offline candidate jobs passed: one installed-source-free repeat totaled 417 cases, 313 passed and 104 explicit service-dependent skips (Accounting 71, iMail 33; the repeated identical installation is not double-counted). Accounting separately ran all 121 disposable PostgreSQL native tests. [Host backend 164317420561](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317420561) passed 1168 tests with 3 warnings and another 7 targeted tests; [shared 164317917714](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917714) passed 69 backend, 54 native Flutter and 8 Chrome cases. Both Business Documents red gates remain closed: exact visible DOM/AX “2 × Parcel”, not “1 × Parcel”, one committed unavailable reply and restored receipt in frontend; [standalone 164317917992](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917992) 15 backend, 37 native and 37 Chrome passed. No failed or pending job in this exact gate.

Criterion review, not a CI-based score increase:

- Billing criterion 6 Frontend **7 → 8**: substantial independently usable tenant-private catalog proposal review, correction, deliberate submission, independent decision and exact persisted recovery in the compiled standalone client. Billing **124 → 125**. Criterion 8 stays 8: a non-applying proposal does not complete actual catalog administration, commercial lifecycle or authoritative prior plan evidence. No other Billing cell changes.
- Identity criterion 5 Backend **7 → 8**: actual independently configured local account lifecycle API in both security modes, including persisted outstanding codes on restricted restored stores, validation, one-winner redemption, rollback, replay and exact unrelated-state reconciliation. Criterion 6 Frontend **7 → 8**: complete compiled standalone selective sign-out, invitation and recovery, explicit uncertain-result feedback and successful fresh authentication after the committed unavailable response. Criterion 8 Business functionality **6 → 7**: locally usable invitation and password recovery lifecycle with preserved accounts, enrolled factor continuity, selective session handling, failure recovery and durable state; real issuer/policy administration and historical consent are still outside the proof. Identity **122 → 125**. No other Identity cell changes.
- Exactly four earned cells changed; all 220 other cells, sixteen criteria, weights, evidence standards, 152 milestone and 159 target remain. Aggregate engineering evidence 1760 → 1764/2240, 48 points above d5c7b5f (1716); 462 points below the sum of individual 159 thresholds. None of the 14 products reaches either 152 or 159. Independent human, provider, commercial and historical authority reviews remain separate; no real payment, communication, production infrastructure, data or migration, release, deployment or merge.

### Security historical decision receipt acceptance candidate

The existing explicit tenant-local role proposal and independent review are preserved. A lost decision response previously discarded the reviewed selection and required reloading the queue, which cannot tell a reviewer whether their own decision committed. Security now opts into a historical GET-only receipt for the exact request ID. Only a currently authenticated MFA-verified independent reviewer with direct review permission (and the applicable configured licence) can recover their own approved/rejected history. Request ownership, version, role/rights, original requester, independent reviewer, tenant, two ordered append-only role events, exact reference and time are checked; pending, cancelled, missing, contradictory and other-reviewer history is not a receipt. The receipt never asserts current permissions, contacts an issuer or changes an assignment. No new shared surface is enabled for other products and the legacy decision POST is unchanged.

The standalone Security reviewer keeps the reviewed ID, subject, requester, role and permissions during an unavailable reply, checks the stored receipt explicitly without repeating the decision, and allows a fresh signed-in historical lookup. The complete acceptance gate is in [the disposable rehearsal](ISOLATED_OPERATIONS.md#security-historical-decision-receipt-after-an-unavailable-reply). Targets are criteria 6 and 8 (currently 7/10 each); **no Security point is awarded** pending actual exact hosted restricted PostgreSQL, native and Chrome widget tests and compiled browser. Physical accessibility, independently approved historical source/actor authority and real operator acceptance remain open.



### Exact 1346c40 terminal acceptance review — Security

On 1 January 2027 the exact draft [1346c40f9257d199610231bbcaaaed08153dad0f](https://github.com/ithute-stak/ithute/commit/1346c40f9257d199610231bbcaaaed08153dad0f) completed **16/16 workflows and 20/20 architecture jobs** in [run 53072250977](https://github.com/ithute-stak/ithute/actions/runs/53072250977). [Frontend 164342215269](https://github.com/ithute-stak/ithute/actions/runs/53072250977/job/164342215269) actually ran the Security HTTP-only restricted restored decision race, late rollback, exact scoped receipt and whole-store comparison, then the full compiled standalone MFA operator workflow on separate fixtures. It verified visible reviewed account, original requester, exact role and rights, request ID, unavailable-result notice, submitted approval, independent reviewer, and stored historical receipt. Fresh sign-in retrieved the same exact historical receipt; subsequent withdrawal revoked the effective grant while retaining the original decision evidence. The synthetic unavailable reply followed a committed approval and no approval replay; neither source nor foreign state changed. The receipt is explicitly historical, not proof of current permission. Real issuer and independent historical authority remain unverified.

[Security standalone 164342929077](https://github.com/ithute-stak/ithute/actions/runs/53072250977/job/164342929077) passed 6 installed backend cases without skips, 14 native and 14 Chrome widgets, analysis and build. [Shared 164342928815](https://github.com/ithute-stak/ithute/actions/runs/53072250977/job/164342928815) passed 73 backend, 56 native, 8 pre-existing Chrome and 2 new exact approval/denial receipt Chrome cases. [Boundaries 164342215388](https://github.com/ithute-stak/ithute/actions/runs/53072250977/job/164342215388) passed 81 independence discovery and 15 architecture tests. [Host backend 164342215074](https://github.com/ithute-stak/ithute/actions/runs/53072250977/job/164342215074) passed 1168 tests with 3 warnings and another 7 focused tests. Fourteen standalone installed-kit jobs passed: 417 cases, 313 passed and 104 explicit service-dependent skips (Accounting 71, iMail 33; identical source-free repeat not counted twice). [Persistence 164342928770](https://github.com/ithute-stak/ithute/actions/runs/53072250977/job/164342928770) passed the existing native and restored regressions, including role recovery across fourteen isolated product stores. Business Documents standalone 164342928941 (15 installed, 37 native and 37 Chrome) and the actual compiled delivery step passed again.

Criterion review against the existing rubric, not an automatic CI-based award:

- Security criterion 6 Frontend **7 → 8**: substantial standalone, interactive role request, independent review/decision, explicit uncertain-result handling and fresh exact historical lookup, with actual compiled accessible review and readback. Independent manual accessibility is still open; this is not a full operator portal.
- Security criterion 8 Business functionality **7 → 8**: the complete local owned role lifecycle now has independent approval/rejection, a durable exact stored decision, one-winner race, late rollback, fresh recovery and withdrawal with scope, licence and MFA checks after restricted restore. This does not establish independently approved historic policy/actor provenance, live issuer or physical/operator acceptance.
- Security **124 → 126/160**; only these two of 224 cells change. Aggregate evidence 1764 → 1766/2240, +50 from original d5c7b5f (1716). Individual gap sum 460. All 14 remain below 152 and 159. No rubric, gate, production migration, communications or provider activity.

### Customer Operations recoverable support claim — acceptance candidate

A complete standalone new support assignment review now has an explicit exact read-only receipt after an uncertain save. Prior IDs and APIs are preserved, with no schema change. New audited claims bind the exact reviewed scope, priority, revision and message count; only the same authorized actor in the same licensed tenant can recover the unchanged open claim, without calling the directory or repeating the claim. It cannot assert historical source authority or current directory authorization. The [isolated gate](ISOLATED_OPERATIONS.md#verify-a-new-support-ticket-claim-after-an-unavailable-reply) includes the real compiled operator flow, restored PostgreSQL and read-only whole-store comparison, negative permissions, replay/race and injection of a synthetic late audit failure. Four pure reconciliation cases pass locally; native/Chrome widgets, restored service and compiled acceptance await exact hosted proof. **No Customer Operations criterion is raised in advance**; the 224-cell matrix and the two thresholds are unchanged.


### Exact d430211 Customer Operations compiled receipt accessibility regression

The Customer Operations [standalone job 164363130829](https://github.com/ithute-stak/ithute/actions/runs/53078560502/job/164363130829) passed on exact draft [d4302119534a6e49a1ecda594db407be2bf81cec](https://github.com/ithute-stak/ithute/commit/d4302119534a6e49a1ecda594db407be2bf81cec). The [frontend regression 164362595662](https://github.com/ithute-stak/ithute/actions/runs/53078560502/job/164362595662) passed all four pure reconciliation cases, the restricted restored PostgreSQL HTTP-only support-claim exercise (race, rollback, scoped receipt and entirety of stored data), and the prior conflicting approval browser exercise. The actual compiled app verified the exact urgent ticket and revision 2 / two messages, deliberately submitted the exact claim, received the synthetic committed 503, displayed the unconfirmed notice, and read the stored receipt with GET 200. The visible/AX evidence matched the receipt heading, ticket and priority/revision/messages; the **exact immutable assignment reference** did not have an accessible label. Its existing selectable text occupied a visible two-line node without semantic text in the bounded diagnostic. The job failed before fresh sign-in, and the later frontend steps did not run. No Customer Operations point is earned.

The corrective candidate keeps the original selectable visible reference and adds one explicit, exact semantic label with a separate native/Chrome semantics assertion and explicit handle disposal. The existing compiled exact-reference assertion, whole-store reconciliation, replay/negative cases and fresh sign-in remain unchanged. Local compiled Flutter/Chromium are unavailable; the new exact native/Chrome/build and hosted compiled proof must pass before criterion review. The current 1766 total and all 224 cells remain unchanged. No production action.



### Exact 4ed09ca terminal acceptance review — Customer Operations

The exact draft [4ed09ca0af9464a40e3aaaa6772d2ba0ec6bdf29](https://github.com/ithute-stak/ithute/commit/4ed09ca0af9464a40e3aaaa6772d2ba0ec6bdf29) passed **16/16 workflows and 20/20 architecture jobs** in [Product architecture run 53080317458](https://github.com/ithute-stak/ithute/actions/runs/53080317458). The prior d430211 frontend failure remains recorded; its persistence job subsequently completed successfully (19/20 architecture jobs, 15/16 workflows). The corrected [frontend job 164368281518](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368281518) passed four reconciliation tests, the restricted restored PostgreSQL HTTP-only exercise and the actual compiled customer support claim. The visible exact assignment reference, exact ticket, urgent priority, reviewed revision 2 and two messages were observed both immediately after the unavailable committed reply and after deliberate fresh sign-in. One exact claim POST committed and returned synthetic 503; the read-only receipt was GET 200, directory unavailability, distinct actor/tenant/role/licence denial, one-winner race, rolled-back late audit and unchanged whole-store data were asserted. No second claim POST was sent. The [standalone job 164368764183](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368764183) passed 22 installed API cases (0 skipped), 20 native and 20 Chrome widgets, clean analysis, compiled web build and offline dependency-closure verification. Both Business Documents gates remain green, including actual DOM/AX “2 × Parcel” (not “1 × Parcel”), one committed 503 and read-only recovery in the frontend, and [standalone 164368764090](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368764090) 15 backend, 37 native and 37 Chrome cases. Downstream Identity, Security and Operations compiled steps and [persistence 164368763896](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368763896) passed; no overall job failed, was pending or skipped on this gate.

Criterion review: Customer Operations criterion 6 Frontend **7 → 8**, consistent with the rubric's substantial independently usable local editor and existing application review, new support ticket workflow with deliberate review, accessible exact persisted receipt and independent scoped recovery. Customer Operations **124 → 125/160**. Criterion 8 remains 8: the workflow is a current open assignment with a synthetic directory, not a full commercial support lifecycle, authoritative historical assignment proof or independently signed operator review. The other 223 cells are unchanged. Aggregate engineering evidence **1766 → 1767/2240**, 51 points above the original d5c7b5f (1716); the sum of individual 159 gaps is 459. All 14 remain below 152 and 159. The existing rubric and evidence requirements are unchanged.

Regression detail: [boundaries 164368281890](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368281890) ran 15 architecture unit and 85 independence discovery tests and checked all 224 entries. [Backend 164368281981](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368281981) 1,168 tests passed with 3 warnings plus 7 targeted cases. [Shared 164368763930](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368763930) passed 73 backend, 56 native and 8 + 2 Chrome cases. Across the 14 source-free installed backend packages, one repeat counted 420 cases, 316 passed and 104 explicitly skipped for unavailable dependent services (Accounting 71; iMail 33); Accounting independently ran its 121 disposable PostgreSQL cases. Repeated package installs are not double counted. Existing runner Node action deprecation and Starlette/httpx warnings remain visible in exact logs. No production data, deployments, migration, outside providers, real payments or communication. Independent source mappings, operator/human/physical acceptance and commercial/provider evidence remain open.

### Accounting manual-journal standalone acceptance candidate

The previously read-only Accounting UI now has an explicitly opted-in, local two-line journal preparation and independent approval/rejection workspace, default disabled. It preserves the original directory and statements APIs, SQL migrations, role ownership and existing native ledger callers; no production composition is changed. Current local session, direct product permission, active database membership, distinct reviewer and optional explicit licensing mappings are required. The operator may search and page the configured chart in the draft, selecting exact account codes without discarding other reviewed fields. The exact minor-unit strings, reference, account IDs, posting date and review actor are verified before displaying an immutable receipt. Both unavailable submission and decision replies require a deliberate GET-only reconciliation; no POST retry. The [disposable rehearsal](ISOLATED_OPERATIONS.md#accounting-restricted-standalone-manual-journal-review) exercises native restricted restored PostgreSQL in both security modes, exact whole-store reconciliation, rollback, one-winner races, conflicting retries, live fixture permission withdrawal, invalid scopes and licence, closed periods, rejected entries excluded from statements and real compiled separate-actor preparation, decision and fresh receipt. No production connection or migration.

Criterion 6 is currently 7/10 and Accounting remains 133/160. Genuine hosted proof, including all existing required regressions, is pending. No provisional score. Multi-line entry, source/reversal, receivables/payables and inventory UI, independent chart/opening balance/owner authority, human accessibility and actual operator acceptance remain outside the narrow scope. The Customer Operations correction is now fully green at 4ed09ca; this independent candidate may enter the new draft-only CI gate. Accounting's own criterion remains unchanged pending its exact hosted proof.

### Exact f465718 Accounting architecture boundary regression

The [Product architecture boundaries job 164377206641](https://github.com/ithute-stak/ithute/actions/runs/53083101154/job/164377206641) rejected exact [f46571856bdeefad2a40ea4ff7c91e25a3180c67](https://github.com/ithute-stak/ithute/commit/f46571856bdeefad2a40ea4ff7c91e25a3180c67): the new Accounting API directly imported four psycopg exception types, contrary to the existing product boundary. Standalone, shared and persistence jobs were skipped downstream of that failure; the independent frontend regression was still running at diagnosis. Move these exact expected database rejections into the existing Accounting persistence adapter and translate only the specified permission, check, foreign-key and uniqueness cases to domain errors around the entire new journal transaction, including deferred commit. Preserve the same API 403/409 outcomes, original ledger and connection contracts and generic unexpected outage propagation. Add a source-free targeted mapping test and retain all original architecture checks, tests, workflow conditions and acceptance assertions. No new Accounting point, no production actions. The previously verified Customer Operations point belongs to the fully green 4ed09ca gate and is retained.
The actual repository architecture import checker was run locally against exact original and corrected paths: it reproduced all five original forbidden-import diagnostics and reports zero for the corrected API, persistence adapter and existing PostgreSQL test module. The new test exercises expected business rejection mapping and verifies an unexpected connection failure is propagated unchanged, including no exposure of internal error detail in the mapped exception. Local Python syntax passed; psycopg, PostgreSQL and Flutter are unavailable in this executor, so actual native and browser proof requires the corrective hosted run. Keep all workflow definitions unchanged and the 224 matrix entries intact.

### Exact 0b0b5b2 Accounting manual journal acceptance

Exact [0b0b5b2bd88ff5010c6ed6ba7b96b2a62ba68383](https://github.com/ithute-stak/ithute/commit/0b0b5b2bd88ff5010c6ed6ba7b96b2a62ba68383) passed all **16/16 workflows and 20/20 architecture jobs** ([architecture 53083478671](https://github.com/ithute-stak/ithute/actions/runs/53083478671)). The direct database-driver API import failure at f465718 remains recorded; no failed or pending job at the corrected exact SHA. The [compiled frontend job 164378417752](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164378417752) ran the restricted restored manual journal gate with security disabled and enabled (two decided journals, four lines, eight audit records; original source unchanged in both modes). In real isolated Chromium at 03:46–03:47 UTC, the native review showed literal amount 9007199254740993 minor units on both selected debit and credit accounts, date, reference and description; an exact pending journal was recovered by GET after a committed synthetic 503 and independently approved by a separate local reviewer. A second committed unavailable reply was recovered by GET, followed by a fresh clerk sign-in, exact posted receipt, preserved original journal ID, and visible independently computed Assets 18014398509482086 and Profit 18014398509481986. Both scopes retained current permissions, foreign records, rollback and concurrency/replay gates. The actual compiled local fonts loaded without external font requests; Business Documents exact 2 × Parcel stayed green. These are disposable loopback rehearsals, not real postings or customer transactions.

Criterion review: Accounting criterion 6 Frontend **7 → 8** for a substantial independently usable local editor, from focused company/chart and statements selection to complete two-line journal preparation, deliberate review, independent decision, and immutable exact receipt recovery even after two lost write responses. Accounting **133 → 134/160** (83.8%, 25 short of 159). Criterion 8 was already 9 and is unchanged; no other criterion, product, rubric, weight, or evidence threshold changes. Multi-line and source/reversal workflows, full receivables/payables, stock UI, real operator acceptance, human/physical accessibility and independently approved historical chart and opening balances remain separate unmet evidence.

Regression evidence: [Accounting standalone 164379088574](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164379088574) passed native analysis, 50 native widgets, 45+5 Chrome widgets, compiled release build, 126 actual disposable PostgreSQL cases and offline package dependency closure. Across one exact source-free repeat of the 14 installed suites, 425 cases = 321 passed + 104 explicit dependent-service skips (71 Accounting, 33 iMail; other products 0); the Accounting disposable PostgreSQL run had no skips. Repeat installs were not counted twice. [Boundaries 164378418186](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164378418186) passed 15 architecture and 86 independence discovery, all 224 entries, and targeted 3+7+7+2 checks. [Backend 164378417978](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164378417978) passed 1168 tests with three warnings and seven separate tests. [Shared 164379088363](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164379088363) passed 73 backend, 56 native and 8+2 Chrome cases, with paired tenant sessions. [Persistence 164379088374](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164379088374) also passed the full isolated restores, restricted iMail queue rehearsal, bounded seeded loads and 14 kit checks. Retain dependency, font-family, Starlette/httpx and action runtime warnings; do not count service skips as passes. The scope remains synthetic; no production data, migration, deployment, integration delivery or payments.

### Private Office standalone encrypted editor — acceptance candidate

The existing local file editor and hosted Office APIs remain compatible. An explicitly configured, default-disabled standalone private session now supports a product-owner-bound library and real editing of documents, sheets and slides without an iMail host. Every read uses the verified tenant and trusted owner, permission and configured licence; the new version-save route does not expose deletion. Uncertain saves preserve their exact attempted content until a GET-only stored version confirms all fields. Sign-out clears decrypted editor/navigation state; pending later edits are distinct and never automatically replay the uncertain save. The [disposable acceptance gate](ISOLATED_OPERATIONS.md#private-office-standalone-ownership-and-exact-version-recovery) adds native API/Chrome widgets and native restored PostgreSQL in both security modes, actual compiled local sign-in, three encrypted format saves with a committed synthetic unavailable reply, fresh read-only recovery and another owner's retained library. Historical owner/key authority, human usability and live operation are separate. Criterion 1, 6 and 8 evidence requires exact hosted inspection against the existing rubric; no provisional point is awarded. The matrix is unchanged by this candidate.

Local candidate checks against exact corrective parent 0b0b5b2: all 43 reference blobs match the parent, new paths are absent, original workflow triggers/jobs/named steps and gap register are unchanged, and all 224 scores remain identical. The actual repository Office backend architecture/package checks pass, including the existing recovery module. A no-network, no-dependency wheel build from the complete candidate Office backend succeeds and contains both the new standalone API and existing encrypted store. Separately, 22 strict route/model assertions pass with simulated storage and owner resolution (existing Starlette/httpx deprecation warning). These are not proof of installed dependency closure, restricted PostgreSQL, encryption, native/Chrome widgets or compiled operator acceptance; those still require the exact hosted gate.

Candidate review also found that the existing Office app-hide autosave could send a newer pending edit immediately after reconciling an uncertain reply, contrary to the new explicit-save contract. The private mode now keeps that draft disarmed across further edits and app hide until its separate deliberate “Save now” action; the existing host autosave path is unchanged. The Chrome widget acceptance asserts zero intervening requests through continued editing and hide/resume, then an explicit save at the next exact revision with the newer title. This widget is staged, not claimed as locally executed.

### Exact d8f4250 integrated iMail packaging regression

[Private Office standalone job 164402569155](https://github.com/ithute-stak/ithute/actions/runs/53090958553/job/164402569155) on [d8f425097db2042d150bd2517bc3e4c1c36742ae](https://github.com/ithute-stak/ithute/commit/d8f425097db2042d150bd2517bc3e4c1c36742ae) passed analysis, native and Chrome tests, restored restricted encrypted owner and version receipt checks, actual compiled local sign-in/three committed synthetic unavailable save replies with GET-only recovery, fresh sign-in and offline package closure. However, [iMail Flutter validation job 164402136638](https://github.com/ithute-stak/ithute/actions/runs/53090958527/job/164402136638) failed at the existing integrated Docker build (Flutter dependency resolution exit 66): the Office package now references the shared frontend, which was excluded from the narrow Docker context and not copied into the build stage. Earlier integrated analysis, tests and direct Flutter web build had succeeded. The corrective change adds only the shared frontend allowlist and matching workspace COPY to the existing iMail mobile Docker build; final-stage public assets, cache and environment exclusions, validation steps and workflow triggers are unchanged. Local exact dependency/context paths and exclusions were verified; Docker and Flutter are unavailable locally, so the real integrated image build and browser health/route/offline-reader checks must pass on the new exact hosted revision. The original failure remains visible. No Office point is awarded until the complete 16-workflow/20-architecture-job gate passes. All 224 earned cells and the 1768 total are unchanged. No release, deployment or production actions.

### Operations disabled inventory registration — acceptance candidate

The next focused Operations acceptance package adds a complete reviewed local
disabled inventory workflow beyond the existing threshold and incident editors.
A canonical name, hostname, region and one role are explicitly reviewed and
saved once to the existing product tables using an actor/tenant-scoped reference
and atomic audit. An uncertain committed response can only be checked by GET;
the same owner can look up the receipt after fresh local sign-in. The package
does not contact the observation provider, provision a server, change legacy
APIs, or require a schema migration. A later audited metadata change prevents
misrepresenting the current record as the original registration. The
[disposable rehearsal](ISOLATED_OPERATIONS.md#operations-disabled-inventory-registration-and-exact-receipt)
covers exact data and audit reconciliation, two tenant inventories, restricted
runtime, duplicate and one-winner race, late audit rollback, both security
modes, cross-product/tenant/role/actor/licence and revoked grants, actual compiled
review and one synthetic unavailable committed reply with fresh GET-only
recovery. The new workflow adds one Operations-only step without deleting or
changing existing jobs, steps or triggers. Local pure contract and whole-store
delta tests, exact Python boundary checking and offline source wheel build
with the new API and contract verified inside the archive passed; actual PostgreSQL,
Dart/Flutter build and compiled browser tests require the hosted gate.
Operations criteria 6 and 8 remain **7/10** and its earned score **124/160**
until actual exact-SHA acceptance is reviewed. No provisional points or
production actions. Historical ownership, incident attribution, independently
accepted provider/physical review and wider operator workflows remain open.

The Operations registration requires the operator to enter the region explicitly; it is not prefilled with a geographic or provider assumption. A missing region is rejected in the added narrow widget test. The compiled test enters the actual region before reviewing the resulting canonical metadata.


### Exact 82683ad private Office frontend acceptance

**Verified terminal gate (1 January 2027):** exact 82683ada257142490fddf66c4ef8d66c9b6d9d26 passed all 16 PR workflows and all 20 jobs of [Product architecture 53091841879](https://github.com/ithute-stak/ithute/actions/runs/53091841879). Corrected mobile push 53091832646 also passed; exact head and draft checked before the conditional point review.

[Office standalone job 164405795108](https://github.com/ithute-stak/ithute/actions/runs/53091841879/job/164405795108) on [82683ad](https://github.com/ithute-stak/ithute/commit/82683ada257142490fddf66c4ef8d66c9b6d9d26) passed clean analysis, one native and fifteen Chrome Office widget tests, actual compiled web build, nineteen source-free installed API cases with no skips, and actual native restricted restored PostgreSQL with security enabled. The real compiled local-owner editor checked new Word, Excel and PowerPoint documents, deliberately saved each once, recovered all three committed synthetic 503 responses by GET only with exact reference, scope, title and content; fresh local sign-in reopened all three formats and checked actual editing control values, separate owner library stayed isolated, sign-out revoked local sessions. Exact encrypted rows matched the restored source, concurrency yielded a single winning revision, rollback/replay preserved history and unrelated owners, licence and role checks remained active. Four actual bundled Roboto font files loaded from loopback with no outside font fallback. The existing offline editing mode and downstream iMail mobile integration were preserved: [mobile PR validation 164404910261](https://github.com/ithute-stak/ithute/actions/runs/53091841775/job/164404910261) and [mobile push 164404879662](https://github.com/ithute-stak/ithute/actions/runs/53091832646/job/164404879662) both succeeded including actual Docker Flutter dependency resolution, image-local health and offline reader/routing; export and upload skipped by the existing branch guard. No artifact publication, deployment or live action. The previous exact d8f4250 packaging failure remains recorded.

**Rubric review after complete gate passed:** criterion 6 Frontend, **8→9** (from substantial local editor to a complete independent standalone application for the three supported document editor workflows, with offline operation and independently authenticated private ownership, editable values, exact persisted readback and recoverable error rather than a host mailbox/portal). Office 129→130/160 (81.3% displayed, 29 more points to 159); the other 223 cells unchanged. This is not an increase for a generic green build, and does not award criterion 2, 8, 14, or any other criterion. Optional SSO root handoff usability/lifecycle is staged separately; independently approved historical ownership/key custody, manual physical and accessibility evaluation, full operator/feature acceptance, release and live provider/commercial evidence remain unresolved. The 152 milestone, exact 159 completion floor and all risk/evidence standards remain unchanged. No production evidence claimed.

Exact correction regressions: all fourteen standalone jobs passed; one installed dependency-closure pass 428 cases, 324 passed and 104 explicitly skipped service-dependent cases (Accounting 71, iMail 33), not double-counting repeated installs. Accounting independently ran 126 PostgreSQL tests, all passed. [Frontend 164404910735](https://github.com/ithute-stak/ithute/actions/runs/53091841879/job/164404910735) terminal success, actual Business Documents DOM and AX exact `2 × Parcel`, not `1 × Parcel`, reviewed committed unavailable reply, restored receipt, standalone Business Documents 164405795005 15 backend + 37 native + 37 Chrome. Accounting exact integer 9007199254740993, two committed unavailable replies and independently posted statements, both restricted security modes, 2 decided journals/4 lines/8 audits each with unchanged source. Customer, Hardware, Billing, Hosting, Domains, Mail Operations, Developer, Identity, Security and Operations compiled steps passed. Host 1168 passed, three warnings, another seven targeted tests; boundaries 15 architecture +86 independence discovery, 224 cells, 3+7+7+2 targeted; shared 73 backend +56 native +8+2 Chrome and paired 100 synthetic sign-ins per product with reported p95 and zero over two seconds. Runner Node action and Starlette/httpx warnings retained. [Persistence 164405794801](https://github.com/ithute-stak/ithute/actions/runs/53091841879/job/164405794801) passed; exact Office encrypted source/restore included 180 rows across three formats and two owners and 180 revision reads. Four bounded workload combinations each performed 48 writes/384 reads with zero unexpected failures; reviewed maximum p95 184.43 ms, peak RSS 251.03 MiB (512 MiB bound). Other persistence, restricted runtime, simulated identity lifecycle and representative workloads passed. Runner warnings include isolated initdb trust and Redis memory settings; no real provider or production evidence. 

### Office optional authentication and local lifecycle acceptance candidate

The Office shell now opts into private mode on the exact Office callback marker only, so the existing one-use, server-validated SSO handoff actually finishes in compiled Office. Other product markers and ordinary offline starts do not activate private session code. The new isolated HTTPS Chromium step uses generated certificates, keys, synthetic accounts and disposable PostgreSQL; the issuer exchange is simulated. It checks both security modes, callback rejection/replay, same-owner private Word library and sign-out, then local invitation and recovery forms, no inherited permissions, replay denial, password replacement, old-session revocation and retained enrolled security. External requests are prohibited by the fixture. Run after the standalone Office web build with `python -m scripts.independence.office_sso_browser`. Python syntax checked locally; actual compiled/service acceptance is pending on this integrated draft. C2 stays unchanged; independent linked-account lifecycle, expiry/revocation and human review are still required. No live provider or migration evidence.


### Integrated candidate discovery correction (88e5357)

[Product architecture 53097187800, boundaries 164421732876](https://github.com/ithute-stak/ithute/actions/runs/53097187800/job/164421732876) ran 15 architecture tests successfully, then 87 independence discovery cases with one import error: the new Operations delta test used a package-relative import while discovery loads it as a top-level module. Shared, standalone and persistence jobs were consequently skipped by their existing dependencies. Use the repository-root absolute import, retaining all assertions. Both `python -m unittest discover -s scripts/independence -p 'test_operations_inventory_delta.py'` and `python -m unittest scripts.independence.test_operations_inventory_delta` pass locally (three tests each). Exact new hosted regressions are required; no Operations or Office authentication point is awarded by this correction. The earlier Office frontend point remains tied to the terminal green 82683ad revision.

### Operations Flutter analyzer correction (5046dec)

[Product architecture 53097604615, standalone (operations) 164423590087](https://github.com/ithute-stak/ithute/actions/runs/53097604615/job/164423590087) passed all 19 installed backend cases, then Flutter 3.32.8 rejected two non-const Semantics constructor invocations at inventory.dart:253 and :270. Remove only the invalid outer const qualifiers, retaining both header/focus and live-region semantics and constant Text children. No keyboard, review, payload, receipt, rollback or isolation assertions are changed. The exact prior boundary job 164423047569 passed after the discovery correction. Actual native/Chrome widgets, compiled build and restored Chromium acceptance had not run for Operations on that revision; they remain required on the corrected head. Flutter is unavailable locally, so no point is claimed before actual hosted proof.

### Office optional authentication test dependency correction (5046dec)

[Product architecture 53097604615, standalone (office) 164423590112](https://github.com/ithute-stak/ithute/actions/runs/53097604615/job/164423590112) passed standalone API, Flutter analysis/native build, Chrome editor, unpublished candidate and restored private three-format compiled receipt. The new optional SSO acceptance stopped at import before any browser/provider request: `ModuleNotFoundError: No module named 'jwt'`. Install the repository's existing `shared/backend[sso,security]` extras in the Office SSO-only step (the declared SSO extra supplies PyJWT[crypto] and httpx). No runtime dependency, trigger, prior step, assertion, timeout or permission changes. Actual compiled authentication/lifecycle acceptance and complete wheel closure are still required. No new Office C2 points.

### Operations narrow review accessibility correction

Exact 50531c38bc0430dd7639c0a5666490a1c961b0e6 Product architecture run 53098160577, standalone Operations job 164425655297: analysis passed; 36 native widgets passed and one failed at inventory_test.dart:71. The visible exact review Text assertion passed, but the individually named semantics node was missing. The other eight new inventory receipt/recovery tests passed. Give every displayed review value an explicit, non-duplicating semantics container, as already used for exact references; the narrow-screen test scrolls each value into view and retains all exact value, semantics, focus, cancellation, reference and payload assertions. Also retain the exact receipt label assertions after scrolling. No test removed, no timeout change. Actual native/Chrome/compiled PostgreSQL workflow and full exact CI are required; no score awarded. The Office SSO optional-extra fix at 3e5cf37 remains pending hosted acceptance.


### Operations compiled exact-reference review correction (a5de998)

Exact draft a5de998b398fb9bb9893a874c84571bfbd7c02dd finished 15/16 pull-request workflows and 19/20 Product architecture jobs (run 53098993896). Business Documents standalone 164428425751 (15 installed backend, 37 native and 37 Chrome) and compiled frontend-regression 164427440204 passed. Office standalone 164428425787 passed, including the actual isolated compiled optional SSO and local account lifecycle, three-format recovery and unpublished package; independent rubric/full gate review remains required.

Operations standalone 164428425857 passed 19 installed backend cases, analysis, 37 native and 37 Chrome widgets, web build, offline kit, three exact-delta tests, and the real restricted PostgreSQL restore, one-winner race, audit rollback and zero-provider-call checks. The compiled Chromium flow entered all fields and proved the exact visible review heading/name/hostname/region/role/disabled state, but failed before any inventory POST while waiting for a visible flt-semantics aria-label beginning with "Reference · ". This establishes the narrow selector failure, not that the accessible reference is missing everywhere. Discover a complete canonical UUIDv4 from the rendered accessible DOM or Chromium AX name/value, rejecting ambiguous or malformed references, then require the exact discovered label to be visibly accessible using the existing review helper and real scrolling before confirmation. Preserve exact POST body, unavailable-after-commit response, read-only receipt, replay, isolation, restricted restore and sign-out assertions. Three pure reference-matcher cases pass both module and discovery; Python syntax passes. Local actual Chromium launch fails because the installed launcher lacks its executable, and Flutter/PG are unavailable; the full compiled proof remains required, not skipped in CI. Existing 35 workflows and all triggers remain unchanged. No points awarded pending actual exact full green gate; 1769/2240 and 457-point deficit unchanged.


### Operations exact live-region notice after committed unavailable response (d7b134e)

[Exact d7b134eab693abde7f45756bacd33ca7e6c1f1f7 Product architecture 53103512852, Operations standalone 164441990986](https://github.com/ithute-stak/ithute/actions/runs/53103512852/job/164441990986) passed native backend, Flutter native and Chrome tests, build and package steps, exact delta and restricted PostgreSQL security-enabled rollback/race. Actual compiled Chromium passed all five exact reviewed values and the canonical UUIDv4 reference (visible and in AX), then sent the intended exact POST and received the deliberate committed synthetic 503. The next required assertion failed: the exact unconfirmed-registration warning was not separately visible in the actual accessibility sources; the reference remained visible and AX-confirmed. No browser receipt GET or later steps ran on that revision. The page had the accessible "Check stored registration" control; the warning's existing plain Text under a non-container live region was not separately labeled. Expose the actual visible full warning in an explicit, uniquely named live-region semantics container, and the stored receipt heading in an equivalent header/live-region container. Keep all original display, focus, exact reference, exact POST, loss recovery, restore, isolation and sign-out assertions. Extend native/Chrome widgets across every exact, mismatched and unavailable receipt case to require the full visible, individually named live region, disposing the semantics handle before framework verification. The original compiled exact warning assertion is unchanged; no timeout or workflow edit. Local Flutter/Chromium are unavailable, so actual corrected full hosted evidence is required. No points awarded. Hosting and Domains independent packages remain prepared pending a green gate.


### Hosting local project lifecycle acceptance candidate

Add an independent end-to-end local project lookup and reviewed metadata
suspension/resumption workflow without provisioning or dispatch. The
actor/tenant-bound review includes canonical identity, placement, resource
allocation, versioned state and audit history. A single project-status write
and unique receipt audit commit atomically; source, unrelated projects,
reservation data and quotas remain unchanged. Exact stale or conflicting
reviews, duplicate creation history, unassigned placement and foreign scope
are rejected. Suspension works during synthetic billing/domain outage;
resumption revalidates both without allocating again. A lost response keeps the
reference and permits GET-only exact receipt recovery, including after a fresh
local sign-in. The legacy project and database APIs remain intact.

The dedicated non-production acceptance script
`python -m scripts.independence.hosting_project_status_browser` rehearses a
restricted restored PostgreSQL copy with explicit role/tenant/licence checks,
database rollback, a one-winner race, replay denial, both configured-security
modes, actual compiled browser review and exact saved payload, two committed
synthetic 503 replies, same-actor readback and source/other-table reconciliation.
Narrow widget tests retain exact visible labels, focus, receipt-only recovery
and lookup. Pure exact delta tests (three) and direct-file Pydantic review
contract test (one) passed locally, including the discovery invocation. Full
SQLAlchemy/PostgreSQL, native/Chrome Flutter and compiled Chromium require the
hosted gate; no acceptance points assigned pending actual execution and review.
Historical placement/ownership, commercial/operator, real provider and
independent physical accessibility evidence remain separate. This changes no
actual workload state outside disposable local control-plane tables.


### Domains local certificate renewal review (acceptance candidate)

Add an independent local workflow for a verified existing domain (platform or external DNS): explicit read-only canonical claim and ownership snapshot; immutable reviewed actor/tenant/domain/verification/zone revision/reference; deliberate pending-only write with one renewal row and exact audit; no DNS write, TLS probe, ACME, issuance, registrar or payment. Same-actor scoped and matching-audit GET recovery after committed unavailable response, including fresh local login during simulated package outage. No overwrite, no fabricated legacy receipt, no retry on uncertain outcome. Existing routes retained. A changed claim, orphaned pending history or conflicting reference requires independent reconciliation.

Reproduce with standalone source-free backend tests, all native and Chrome Flutter tests, compiled web build, and `python -m scripts.independence.domains_certificate_browser` in the Domains-only architecture job. Fixture uses dedicated synthetic source/auth/restore/cross-product stores and restricted runtime, actual PostgreSQL atomic rollback/failure and one-winner race, exact full-table snapshot delta, role/licence/actor/tenant/cross-product checks, compiled narrow review and one committed 503, GET-only exact receipt/fresh login/sign-out, no real provider or production action. Security-enabled native simulation and local compiled browser mode remain explicitly distinct. Local actual contract two tests and pure snapshot delta three tests passed; service and compiled evidence pending hosted CI. Do not award criteria points without complete exact-SHA acceptance and independent rubric review.


### Combined Hosting and Domains acceptance refinement

Both prepared packages are reconciled against the exact Operations accessible-notice correction d388d676473f6ed9bbd08576109ad48443e106c4. Two product-specific standalone acceptance steps only; no changed triggers, job names, prior steps or permissions. Hosting review now binds the actual optional domain UUID as well as hostname and existing project ownership/revision; it exposes all reviewed metadata, limits, time, audit count and exact reference as individually accessible labels, and the compiled/narrow tests require those actual values before submission and on readback. Domains exact delta checks the verified source claim itself, ownership timestamp, zone revision, scope, strict multisets, required tables and duplicate/changed rows; hosted entry point now runs the security-enabled native HTTP exercise before the separate compiled local-sign-in exercise. Both panels also expose individually named live recovery notices and receipt headings, with exact narrow widget assertions and explicit semantics disposal. No new data sources or provider calls.

Local isolated Pydantic contract tests (3), pure Hosting delta (3), Domains delta (4) and exact browser reference matcher (3) pass. Standard backend test discovery cannot import the full package in this worker (shared backend dependencies unavailable); pure contracts were deliberately loaded in isolation. Full backend discovery is still required in CI. All Python syntax, YAML additive-equality, exact blob/patch and 224-cell register checks are required. These are not native Flutter, Chromium, PostgreSQL or live acceptance; those hosted checks remain required before any score change. The two packages themselves earn no points pending their own exact proof; the separately reviewed parent Office/Operations gate below establishes 1772/2240.


### Exact d388d67 Office authentication and Operations inventory criterion review

Exact draft d388d676473f6ed9bbd08576109ad48443e106c4, architecture run [53104305134](https://github.com/ithute-stak/ithute/actions/runs/53104305134). The GitHub temporary PR checkout 858e86fc10c23a7af5523f3028514b425e9104f1 has the exact draft as second parent and tree 81715b3fa4751ef3782c869f8ed750a53008380b identical to the draft. Actual [Operations standalone job 164444670360](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164444670360) ran 19 installed backend cases, 37 native, 37 Chrome, 3 pure exact-delta cases; restricted real disposable PostgreSQL security-enabled native and local-login compiled exercises. Chromium displayed all exact name/hostname/region/role/disabled status, real accessible UUID4, sent the exact reviewed payload once with a committed synthetic 503, exposed the exact live warning and recovered the original disabled registration and audit reference by GET 200. Fresh local sign-in recovered the same receipt without another registration; source/restore complete tables, scope, one-winner race and rollback matched, no provider call. This directly closes the original red reference/warning gates at a5de998 and d7b134e. [Office standalone 164444670303](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164444670303) passed 19 installed backend cases, widgets/compiled web, restored three-format owner's private receipt workflow, simulated opt-in identity callback, independent local invitation/reset lifecycle, exact owner, replay rejection, sign-out and offline return both with and without enrolled security. Both products' actual loopback fonts loaded with no external font requests. All 14 standalone jobs passed; 432 unique installed discovery cases (328 passed/104 service-dependent skips: Accounting 71, iMail 33), separately all 126 Accounting PostgreSQL cases passed. Both Business Documents gates are required. All 16 exact pull-request runs and all 20 Product architecture jobs completed successfully on 1 January 2027 (09:34 Maseru); every raw workflow head and matching architecture job ID were reviewed, with zero failed or pending jobs. Previously rejected Standalone CI at d7b134e due transient Docker Hub 502 was resolved on the new exact revision, not ignored.

Rubric review after confirmed full gate: Office criterion 2 Authentication 8→9, total 130→131/160, because local sign-in, optional SSO, lifecycle API and shared UI are independently usable with compiled proof, with simulated identity still explicitly distinguished from live issuer acceptance. Operations criterion 6 Frontend 7→8 and criterion 8 Business functionality 7→8, total 124→126/160, because the partial threshold/incident workflows now include independently usable local reviewed disabled inventory registration, exact audit-linked recovery and restored actor/tenant scope; no external monitoring or command is claimed. All other 221 cells remain unchanged, 1772/2240 reviewed (56 above d5c7b5f baseline 1716), sum of separate deficits 454. All fourteen remain below 152 and 159. No new score for the Hosting/Domains package or workload yet. Actual external operator acceptance, historical server and incident authority, real issuer events/authority, full physical accessibility, Office key custody and production release/provider evidence remain outside this rehearsal's proof.

Exact d388d676473f6ed9bbd08576109ad48443e106c4 frontend-regression
[164443929061](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164443929061)
terminal success. Actual Node suites 17/17 and 18/18 (zero skipped),
Chrome 18/18, Flutter 117/117. The compiled 360x1500 Business Documents
form entered six actual keyboard fields, reviewed actual DOM and AX
`2 × Parcel` (explicitly not `1 × Parcel`), matched the reviewed original
receipt after one committed unavailable reply, compared the restored state,
and signed out; the standalone companion 164444670312 ran 15 installed
API, 37 native and 37 Chrome, no application-test skips, build and closure.
The Accounting compiled flow verified independently approved exact two-line
journal, both committed 503 replies, recovered immutable receipts and
posted statements in both modes; source unchanged. Further compiled Hardware,
Billing, Customer Operations, Hosting, Domains, Mail Operations, Developer,
Identity and Security acceptance steps passed including original scope,
exact receipt and replay checks. Retain Node typeless-module/punycode and
runner Node 20 deprecation warnings, Flutter undeclared test-tag notices,
Starlette/httpx deprecation and initial loopback startup connection retries;
no final failed test from these warnings. Workflow setup/cache condition skips
do not count as tests.
Boundaries ran 15 architecture, 92 independence discovery and 3+7+7+2 focused
cases plus the 224-cell score/register checks; host backend ran 1168 cases
(three warnings) plus seven targeted. Shared ran 73 backend and the existing
native/Chrome regressions plus 1400 paired synthetic login samples with no
two-second flag. All fourteen offline compiled closures used the exact
synthetic merge checkout and verified first-party package/assets; counts
recorded in CURRENT_d388d67_STANDALONE.json. Separate Accounting restricted
PostgreSQL 126/126. All prior 104 service-dependent installed skips
(71 Accounting and 33 iMail) remain explicit; do not count those as passes.

Actual persistence [164444670183](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164444670183) terminal success, all 40 main steps and cleanup successful (no skipped job). All fourteen restored role stores passed MFA, independent approval/rejection/cancellation/withdrawal, policy drift, pending receipt isolation; all fourteen Identity link/logout/withdrawal/stale-restore suites passed, including signed logout in both security modes. Exact inactive directory rehearsal preserved 28 owner mappings across 14 rosters; disabled Operations and retired Hardware passed 18 dependency vetoes, concurrent replay, rollback and restore. iMail two distinct restricted restored orders each reconciled 48 approved receipts, exact replay 48, retained 48 unapproved of 96 jobs, 0 dispatch attempts, full-store comparison and atomic batch rollback. Office 180 source/restored ciphertext revision rows across three formats/two owners and 180 read batches per order, all under two seconds. Operations, Business Documents and Office each completed four real PostgreSQL security/order configurations with 48 reviewed writes and 384 checked concurrent reads per mode (576 writes, 4608 reads across 12 modes); zero above-two-second flags, all memory ceilings met, largest reviewed max 285.12 ms and peak RSS 253.08 MiB. Eight further representative mixed modes across Domains, Hardware, Hosting and Mail Operations (1024 records, 48 writes, 384 reads and 48 logins per mode) all reconciled exact audits (8480 comparisons) and had zero two-second flags; slowest reviewed maximum 1067.56 ms, peak RSS 394.20 MiB. Short 84 signed-in loopback checks passed, each product six logins, max 480.88 ms, no two-second flags. These are repeat synthetic results, not additional readiness points or actual provider/physical evidence. Retain the prior local performance exceptions, setup-java and runner Node deprecation, disposable initdb local trust and Redis default-config/memory-overcommit warnings; no failed or pending job on this parent. iMail mobile validation skipped only staging image export/upload on the intentionally non-staging branch. Applicable per-product conditional matrix steps are not counted as executed tests.

Raw exact PR run IDs (16): 53104305195, 53104305234, 53104305232, 53104305165, 53104305276, 53104305155, 53104305189, 53104305157, 53104305192, 53104305210, 53104305153, 53104305133, 53104305127, 53104305261, 53104305160, 53104305134. Architecture job IDs (20): 164443928992, 164443929061, 164443929131, 164443929197, 164444670111, 164444670183, 164444670256, 164444670285, 164444670290, 164444670297, 164444670303, 164444670312, 164444670316, 164444670323, 164444670331, 164444670357, 164444670360, 164444670364, 164444670367, 164444670413.


### Exact 5b81f9b Hosting compiled lookup regression (1 January)

The [Domains standalone job](https://github.com/ithute-stak/ithute/actions/runs/53107992437/job/164455870181) completed successfully: 23 installed API cases, 25 native/25 Chrome widget cases, analyzer/build, four exact delta cases, actual restricted PostgreSQL rollback, one-winner race and compiled local sign-in with eight exact review values, committed synthetic 503, exact warning and read-only receipt including requested timestamp, fresh session receipt and sign-out. Four licensed Roboto fonts loaded over loopback; no real certificate or provider operation. The separate [Hosting standalone job](https://github.com/ithute-stak/ithute/actions/runs/53107992437/job/164455870190) passed native backend, widget/analyzer/build, three strict delta tests and the native restricted PostgreSQL rollback/race/quota/ownership check. The compiled browser successfully entered the project lookup value and obtained actual GET 200, but failed on the exact visible project name/status, ID and slug/reserved-storage labels before a review or any browser status-change POST. The diagnostics exposed no exact matching DOM/AX label. Existing native lookup coverage confirms the component renders a single newline-joined Text result; absence of separately named fields is a concrete accessibility issue, but not proof the compiled data was correct. The focused correction opts this one Hosting lookup into explicit individually labeled visible result nodes within the existing live-region component, leaving other callers on identical default presentation. The browser now checks exact actual listed project name, ID, slug, status, storage, node and optional domain before retaining all original exact visible/AX review, two deliberate committed-503, read-only receipt/fresh login/restore/scope and sign-out assertions. Native tests preserve all five exact displayed lookup lines, independent accessible labels, no source configuration and default/opt-in/empty-result behavior; semantics handles disposed in test bodies. Actual Flutter/Chromium are unavailable here; hosted retest is mandatory, not an inferred pass. No workflow trigger or assertion relaxation, no new score before complete exact hosted gate; Domains evidence preserved.

### Exact e642d3c Hosting offline glyph regression (1 January)

The [Hosting standalone gate](https://github.com/ithute-stak/ithute/actions/runs/53108961743/job/164458925224) passed 20 installed backend, 16 native and 16 Chrome widgets, Flutter analyzer/build, three exact delta cases and native restricted restored rollback/race/quota/ownership. The prior lookup correction succeeded in real compiled Chromium: exact actual GET project metadata and all three named visible/AX lookup values matched. Both transitions then displayed every exact review value, deliberately submitted the reviewed payload once per action with a committed synthetic 503, displayed the exact unconfirmed warning, recovered the full original receipt via GET, checked the first receipt again after a fresh login, checked exact restricted table deltas and signed out. The job nonetheless failed at the existing no-external-font gate: all four bundled Roboto faces loaded but the browser attempted a blocked fonts.gstatic.com fallback. The final source/restore and aggregate check after that assertion were not reached. Do not count the job as passed. The other 19 architecture jobs and 15 other workflows passed, including both Business Documents gates and Domains.

The exact four licensed font blobs were examined with their actual cmap tables: all four lack U+2192 (right arrow), which appears in the new visible Hosting transition label and was actually exposed in the failed browser log. All four include the characters in the replacement English transition phrase, so express the same ordered from/to status with the word "to", including the accessible label. This removes the identified missing-glyph dependency without changing backend fields, stored status, payload, or any scope; the browser continues to require the full exact ordered transition in review and receipt, all other visible/AX fields, exact request body, committed-503/read-only recovery, source/restore comparisons, and actual bundled-font/no-external-fallback assertion. Preserve the font gate and block external requests. Native widgets additionally cover the reverse ordered transition, both review and receipt accessibility, exact payload, one save and no additional submission. Local font cmap and Python syntax checks are not compiled Flutter/Chromium proof. The exact new hosted full gate is required before scoring or integrating the dependent workload package. No points awarded.

### Exact 76bff22 acceptance and criterion review (1 January 2027)

The actual draft `76bff224f0f284f7e84d8cf05c1d738f611151dc` was tested by architecture [53115619527](https://github.com/ithute-stak/ithute/actions/runs/53115619527), checkout `7d652d521ea3c7b3dd27b9dce2403584735a7309` with parents `d78b7c766800af99b099c27d7991cecadd243acb` and the exact draft, identical tree `a7bb77d8153cd5a527b2d93dded79ff27ec7d0bb`.

[Hosting standalone 164479959185](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479959185): 20 installed API cases, 17 native and 17 Chrome widgets, analyzer/build, three strict delta cases, restricted disposable PostgreSQL native gate (scope, rollback, one-winner race, rights and quota), actual compiled narrow Chromium with exact individually visible and accessible lookup fields, 13 exact ordered review labels and deliberate status changes in both directions. Each returned a committed synthetic 503, exposed the exact unconfirmed warning/reference, and recovered the original read-only receipt by GET 200. Fresh sign-in recovered the same first receipt; full source/restore equality except declared exact deltas, no additional write on replay, sign-out, complete installed wheel closure and repeated original 20 tests passed. Actual four loopback Roboto faces loaded; external fallback hosts empty. The legacy U+2192 font failure and earlier combined multiline lookup label failure are closed, not bypassed.

[Domains standalone 164479959115](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479959115): 23 installed API cases, 25 native and 25 Chrome, analyzer/build, four strict delta cases, restricted native rollback/one-winner race and exact durable pending local review; actual compiled local sign-in with eight exact review fields, deliberate POST committed synthetic 503, exact live warning/reference, authenticated GET-only receipt (including original requested timestamp), same exact fresh-session readback and sign-out. Full source/restore exact checks in both security modes and original 23 cases repeated in full isolated wheel closure. Four licensed loopback font faces, no blocked external fallback. Neither product contacted a live provider, changed public DNS, issued a certificate, allocated hardware, or touched infrastructure.

[Business Documents standalone 164479959085](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479959085): 15 installed API cases, 37 native and 37 Chrome widget tests, analyzer/build and actual unpublished wheel closure repeated. Narrow multi-item editor tests specifically cover correction before save; missing, changed, denied, foreign-tenant/owner, wrong reference/revision/company/item/quantity receipts retain the original reviewed note. Invalid date/quantity and denied review prevent confirm; no app-test skip. The prior semantics-handle teardown failure is not present.

All fourteen standalone jobs on this exact revision ran a first installed discovery total of 440 unique cases, 336 passed and 104 explicitly skipped (71 Accounting, 33 iMail, service-dependent). Separately the full Accounting PostgreSQL suite passed 126/126. All repeated installed/wheel closure runs remained separate evidence, not additional unique tests. Shared job [164479958830](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479958830) passed all 1400 synthetic paired login samples, no two-second flags. Retain upstream runner Node 20/punycode and Starlette/httpx warnings; existing package update notifications and workflow conditional setup/cache skips are not test passes.

[Frontend-regression 164479088310](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479088310) terminal success. Actual 360×1500 compiled Business Documents form used real keyboard traversal and input, correct amended quantity 2, observed exact visible DOM and AX `2 × Parcel` and rejected `1 × Parcel`; exact reviewed form posted once, simulated committed 503, GET 200 same read-only receipt, full restored state and sign-out. The actual browser log explicitly states “Reviewed delivery note matched after committed lost reply and restore; compiled Chromium.” All other original frontend gates passed, including 18 and 117 Flutter cases and original standalone API/browser cases. The existing Flutter expected-MaterialIcons-family build notices, Starlette/httpx and upstream Node warnings remain recorded; the actual Business Documents loopback fonts all loaded and blocked font host list was empty.

Review against the existing rubric (to be applied ONLY after the full 16/20 exact parent gate): Business Documents C6 Frontend 7→8, 125→126, because its local multi-item editor, correction, error preservation, actual accessible reviewed quantity and persisted exact receipt form one substantial standalone operator workflow. Hosting C8 Business functionality 7→8, 124→125, for independently usable local reviewed project status lifecycle in addition to existing local reservation and cancellation tools. Domains C8 Business functionality 7→8, 124→125, for its independent pending certificate renewal review and receipt in addition to order and draft-zone tools. This is a limited local capability, not broad end-to-end live service delivery or 9/10. All other 221 cells remain unchanged. 1775/2240 reviewed (59 above d5c7b5f baseline 1716), aggregate of individual deficits 451, still 0/14 meet 152 or 159. Historical owner/issuer/numbering, signed node/placement/claim provenance, provider issuance/transport, real operator/device accessibility and release evidence remain open.

Next integrated acceptance package (Hosting, Domains and Mail Operations C12/C13 candidates; NO POINTS for this batch until actual proof): four modes per product; 1024 deterministic prior synthetic rows, exact earlier audit histories, 48 actual reviewed writes and 384 concurrent verified reads per mode; restricted actual restored PostgreSQL, deliberate audit-only incomplete restore quarantined, exact source and correct restore table reconciliation, no extra replay write, role/license/tenant/product/actor scope, enrolled MFA omission and replay denial. Mail Operations remains simulated queue review/decision only, with no transport. Enforce reviewed 2s/512MiB process limits; independent recovery/volume and external provider proof still required. 20 local pure comparator/negative/delta tests passed, Python compilation and exact YAML additive named steps checked. Local runtime attempts blocked by absent SQLAlchemy, psycopg, pyotp, PostgreSQL, Flutter and Chromium binary, not counted as passes. Next: run actual hosted package gate then review C12/C13 only with reproducible exact results; follow with independently staged Customer Operations and Developer acceptance package after reconciling dependencies. Keep the draft branch open and preserve all original checks, criteria, milestones, skips and no-production constraints.

Terminal gate verified on 1 January 2027: exact PR head 76bff224f0f284f7e84d8cf05c1d738f611151dc, all 16 pull-request workflows and 20 architecture jobs succeeded. Temporary CI checkout tree a7bb77d8153cd5a527b2d93dded79ff27ec7d0bb is identical to draft; its parents are d78b7c766800af99b099c27d7991cecadd243acb and 76bff224f0f284f7e84d8cf05c1d738f611151dc. All workflow IDs: Webmail Authentication CI 53115619739; Project Readiness CI 53115619454; Infrastructure Telemetry CI 53115619475; Platform Mail CI 53115619443; Production Safety CI 53115619645; Production Readiness CI 53115619523; Backup Assurance CI 53115619518; Hosting Operations CI 53115619503; Commercial Catalog CI 53115619508; Auth Browser E2E 53115619457; Multi-Engine CI 53115619555; iMail Flutter validation 53115619531; Ithute Standalone CI 53115619524; Adversarial Security CI 53115619502; Security CI 53115619551; Product architecture 53115619527. Architecture jobs: frontend-regression 164479088310; boundaries 164479088528; imail-desktop 164479088560; backend-regression 164479088724; shared 164479958830; imail-persistence 164479958851; standalone (accounting) 164479959060; standalone (hardware) 164479959078; standalone (business_documents) 164479959085; standalone (billing) 164479959108; standalone (domains) 164479959115; standalone (customer_operations) 164479959120; standalone (developer) 164479959143; standalone (imail) 164479959167; standalone (hosting) 164479959185; standalone (identity) 164479959186; standalone (security) 164479959192; standalone (mail_operations) 164479959213; standalone (office) 164479959240; standalone (operations) 164479959245.

Persistence job 164479958851 also passed; 12 modes of Operations, Business Documents and Office exercised 48 reviewed writes and 384 concurrent reads per mode, all within the reviewed bounds, greatest measured write 204.21 ms, peak RSS 251.32 MiB. iMail's two orders each exercised 96 jobs, 48 approved with exact replay and 48 unapproved untouched, batch rollback and full reconciliation, zero dispatch, and 384 concurrent reads. Actual 84 loopback sign-ins all below two seconds (maximum 394.83 ms). These measurements prove restricted disposable fixtures and not production workloads.

### Exact 3b568f8 restored representative workload acceptance

Exact head 3b568f8bd60ef2073581ed8a0a71e641852c86ed, Product architecture [53121387457](https://github.com/ithute-stak/ithute/actions/runs/53121387457). The three terminal standalone jobs ran the new actual disposable PostgreSQL workloads in four security/order modes each. Their checkout 7d887a5e3f9c8584a69fbd12b24038a037ae1852 has the same tree 1dbe5cab9c3f21223998ad8e5dde453fc32c9119 as the draft, not a different tested source. Each mode used two tenants × 512 prior rows, two concurrent writers and two readers, 48 reviewed writes with exact receipts, and 384 checked historical reads. Every mode completed within the predeclared 2-second latency and 512 MiB Python-process peak RSS limits with zero errors; incomplete history archives were rejected and quarantined, scoped restricted restore and complete source/restore table reconciliation and replay assertions all executed. Measurements are local test workloads, not contractual or physical/production capacity.

Worst per-mode p95 and max (ms); peak Python runner RSS (MiB), not total database/container memory:

- hosting: job 164497797379, 4 modes, 192 writes, 1536 reads, write p95/max 179.74/218.10 ms, read p95/max 65.31/98.24 ms, peak RSS 245.14 MiB.
- domains: job 164497797315, 4 modes, 192 writes, 1536 reads, write p95/max 164.15/329.78 ms, read p95/max 64.44/120.39 ms, peak RSS 234.95 MiB.
- mail_operations: job 164497797453, 4 modes, 192 writes, 1536 reads, write p95/max 277.45/350.45 ms, read p95/max 65.97/227.56 ms, peak RSS 235.77 MiB.

The actual Mail Operations modes separately confirm 48 verified new review decisions and exact recovered receipts each, prior terminal decisions retained, two isolated simulated provider outage attempts per mode, separate requester/reviewer and no mail dispatch. Hosting and Domains recovered 48 exact reviewed receipts each per mode. Secured modes actually enrolled five actors for Hosting/Domains and seven for Mail Operations; other modes used local sign-in without Security. Existing unrelated product workflow/API, native/Chrome, compiled and offline package closure steps remain intact. No production provider, purchase, DNS/infra change, certificate issuance, transport or real transaction.

Review under the existing C13 gap-register definition: Hosting C13 6→7 (125→126), Domains C13 6→7 (125→126), Mail Operations C13 6→7 (124→125) only. The new evidence demonstrates representative bounded real local workflows, not only session timing. Retain C12 at 8: prior product-owned service records and history are reconciled, but the exercises provision their authentication stores separately and do not yet prove composite historical account/security/source provenance and all state classes. No live recovery or operator acceptance claimed. Retain all other scores and the original 152 and 159 milestones; resulting 1778/2240, +62 above d5c7b5f baseline 1716, 448 individual target deficits. All fourteen still below 152 and 159.

Next coherent package covers Customer Operations, Developer, Billing and Hardware actual restored workloads under the same rubric. Customer claims and disabled developer registrations, catalog proposals with separate decisions, and local reviewed equipment registrations each run 4 security/order modes with exact source and restore comparison, scoped denials, explicit incomplete archive quarantine, bounded actual loopback measurements and replay. Billing and Hardware include deliberate committed unavailable replies recovered by exact GET-only receipts, no payment or device action. Customer and Developer cover unrelated internal notes/disabled-client history and no external dispatch. The four-workload 12-code/doc-path candidate has 107 exact references/absences, two additive standalone steps preserving all prior YAML and triggers, 33 local pure tests and Python syntax, exact patch application passed. Real local PostgreSQL runs cannot start here because SQLAlchemy/PG and security dependencies are absent; hosted proof pending, no points for candidate yet.

Integrated mailbox composite acceptance adds a separate Mail Operations standalone step and a two-tenant complete service/authentication restore with optional enrolled Security, rejection of a partial pending-sync archive, fresh scoped sign-in, rollback after synthetic audit failure, committed unavailable reply, GET-only desired-state readback and one-winner quota contention. All 36 combined local pure cases passed; tests requiring installed SQLAlchemy/PostgreSQL could not start in the current cloud container and must run in hosted CI. This is a candidate, not additional earned C8/C12 or production evidence. Existing workflow triggers and steps unchanged.

The exact-parent gate is terminal: all 16 pull-request workflows and all 20 architecture jobs passed, including frontend-regression 164497221127 (real compiled exact quantity/description, committed 503, GET-only receipt) and persistence 164497797042 (all 14 inactive roster/owner mappings, locked invitation/reset/simulated SSO with Security disabled/enabled, restored Identity lifecycle, signed logout race/replay, and complete first-party wheel closure). The latest persistence job completed at 10:17 UTC on 1 January. All fourteen standalone jobs passed; installed suites reported 336 passed and 104 explicit skips (71 Accounting, 33 iMail), with 126 separate PostgreSQL Accounting cases passing. Backend regression 1168 plus 7 additional hosted authentication cases and shared 73 passed. Existing warnings remain visible: Starlette/httpx, OpenTelemetry and passlib/crypt deprecations, Node 20/24 and punycode warnings, disposable Redis overcommit and PostgreSQL init trust notice. Negative integrity violations in the disposable database logs are expected assertions, not silently skipped cases. Exact gate and measurements reviewed before this update. No failure or pending job on that parent, no production migration and no new package score until the successor's exact verification.

### 5817f49 acceptance discovery correction

Exact Product architecture run [53127705795](https://github.com/ithute-stak/ithute/actions/runs/53127705795), boundaries job [164516976419](https://github.com/ithute-stak/ithute/actions/runs/53127705795/job/164516976419) failed after 115 discovered tests: the three newly added test modules for Hardware workload, reviewed business workload and Mail Operations mailbox recovery used relative imports. The repository's existing top-level discovery command loads those test files without a package context. The direct named suite had passed but was insufficient; dependent standalone, shared and persistence jobs were skipped by the existing gate. This correction uses repository-root absolute test imports only, preserves every test and existing workflow, and runs the actual discovery command locally against exact current script blobs plus the correction: 123 tests passed with no skips or errors. The broader hosted matrix must run on the corrected exact SHA, and the five acceptance packages earn no additional points until their actual workload/recovery evidence passes. Previously verified C13 points from 3b568f8 remain intact. No production or external provider action.

### Exact 8d22f0a acceptance review — terminal full gate, 1 January 2027

Head 8d22f0a6e00230784cbffab0083665dfa340a001, architecture run 53128628207, checkout f9bac6654fd091d54d3931fa3f427f1537b41866 shares tree adcdfd1359dc977c96cafb35ae345e78814b9e07. All four complete restored workload steps and the composite mailbox recovery step passed in the respective terminal standalone jobs. The complete exact gate passed: 16/16 pull-request workflows and 20/20 architecture jobs, including compiled frontend 164519835309 (actual visible 2 × Parcel review, committed unavailable response and read-only receipt) and persistence 164520387535. Standalone Business Documents 164520387783 passed. Conditional unrelated product steps are skipped by the original matrix; no required job skipped or failed. The earlier 5817f49 discovery failure remains recorded; corrected exact gate is green.

- billing C13 6→7 earned (125→126): job 164520387907, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 172.77/229.97 ms, read p95/max 55.90/67.72 ms, peak Python RSS 238.77 MiB.
- customer_operations C13 6→7 earned (125→126): job 164520387811, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 138.45/184.91 ms, read p95/max 60.24/95.52 ms, peak Python RSS 244.07 MiB.
- developer C13 6→7 earned (125→126): job 164520387829, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 168.93/226.93 ms, read p95/max 67.68/111.51 ms, peak Python RSS 238.39 MiB.
- hardware C13 6→7 earned (125→126): job 164520387920, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 156.02/212.97 ms, read p95/max 52.08/89.00 ms, peak Python RSS 235.99 MiB.

All 16 new actual workload modes covered 1024 prior records, two writers and two readers, 768 checked writes and 6144 checked historical reads across the four products, zero unexpected errors, no measured sample above 2000 ms, all process RSS below 512 MiB. Billing and Hardware read exact receipts after two committed unavailable replies per mode, with no extra writes or external actions. Customer Operations and Developer checked exact new receipts, unrelated history, incomplete archive rejection and two simulated outage checks per mode. These are representative local workload measurements, not production capacity or human acceptance.

- mail_operations C12 8→9 earned (125→126). Job 164520387843 passed both complete composite service/auth store exercises, withheld pending-sync archive rejection, all populated service tables, restricted service and login credentials, fresh local sign-in, exact after-state and source comparison, late audit rollback, two committed unavailable replies per mode and one-winner same-tenant quota contention. Active sessions/flows are deliberately absent from archived state, security factors are simulated in-memory, no raw credentials exported. The local criterion definition for complete disposable store is covered; trusted historical source mappings, real transport/no actual communications, operator/provider and production-scale recovery remain external. C8 remains 7; no production migration, no actual provider acceptance claimed.

For the next batch, actual Identity account lifecycle workloads and Security role-review/receipt workloads are staged with two additive standalone steps, eight new pure tests, and full 131-case discovery passed locally. These are not new earned points: the actual hosted restricted SQL/loopback workloads and complete successor gate have not yet run. Preserve all existing checks and the original 152 and 159 thresholds.

### Complete Office/iMail composite recovery acceptance candidate

Add an opt-in reviewed, versioned local Office directory and complete disposable
two-store recovery through the actual standalone application in security-off
and security-on configurations, with separately restricted login, directory
and version roles. Extend the existing iMail batch restore using every modeled
SQL table, exact scope/content and separate restricted inventory reads before
and after queue reconciliation; reject an incomplete disposable inventory.
Existing browser, standalone, receipt, queue and persistence checks remain.
Candidate evidence is pending exact hosted PostgreSQL and complete regression
results; no C8/C12 (or other) score change is earned by writing the candidate.
Previously approved historical mappings, real provider/operator acceptance,
release review and production-equivalent key custody remain unverified.

### Exact 7a0c525 representative Identity and Security workload acceptance

At [7a0c525](https://github.com/ithute-stak/ithute/commit/7a0c525a3d31f07c864a93996ecf070716cc3af7), all sixteen pull-request workflows and all twenty [architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53134764797) passed. The tested pull-request merge checkout a0f35829d36448442f63382a5cb665fd2c65a7d8 has identical tree 21ee32a98e9de481ba48b06709826c6b813ee5dd and includes the exact draft head as second parent. The compiled frontend and persistence regressions remain successful.

- identity C13 6→7 (125→126): [standalone 164539660963](https://github.com/ithute-stak/ithute/actions/runs/53134764797/job/164539660963) tested 512 historical accounts and eight historical tickets per tenant, two tenants, two writers and two readers across four ordered/security modes; 96 invitations, 96 recoveries, 192 checked writes, 1536 concurrent reads, eight committed unavailable replies reconciled without duplicate writes. Worst per-mode write p95/max 331.48/338.77 ms, read p95/max 50.66/60.73 ms, peak Python RSS 383.75 MiB.
- security C13 6→7 (126→127): [standalone 164539660929](https://github.com/ithute-stak/ithute/actions/runs/53134764797/job/164539660929) tested 512 requests per tenant, two tenants and two orders with Security enabled; unsecured controls explicitly fail closed, rather than simulating successful policy mutation without Security. 48 approvals, 48 rejections, 24 grants, 24 withdrawals, 96 checked writes and 768 concurrent reads, four committed unavailable replies reconciled. Worst per-mode write p95/max 102.56/105.12 ms, read p95/max 63.85/110.91 ms, peak Python RSS 249.03 MiB.

The six modes used actual isolated restored PostgreSQL/loopback operator requests, with incomplete-archive rejection and exact reconciliation, zero unexpected errors, all samples within two seconds and under the 512 MiB process bound. This evidence closes only the next representative local workload step of C13 for these two products; production capacity, hardware/operator acceptance and independently reviewed historical mappings remain unverified. No live action or production migration. 1785/2240 points, 441 points short across individual targets; no product at 152 or 159. No other criterion or threshold changes. The complete Office and iMail composite recovery candidate is not yet awarded points.

### Composite Billing and Hardware recovery acceptance candidate

The already verified representative workload (C13 at 7/10) measures local
review/write/receipt paths, but its login database was independent and not
restored, and Billing's optional plan-draft history was absent. This candidate
extends the same four order/Security modes without changing the timing bounds
or the original workload assertions. It requires a complete nonempty inventory
of eight Billing service tables (including actual scoped plan-draft save and
read-only status receipt) and five Hardware service tables (including the
real local synthetic reading and associated incident). It archives both the
dedicated service and separate product-login schemas only in a private
temporary disposable cluster. The login snapshot contains generated synthetic
accounts, hashed synthetic passwords and factor references only; sessions,
flows and device sessions are retired before capture. The factor provider stays
ephemeral and is never included in the archive. Two separate authenticated
policy actors create and independently approve each synthetic reviewer's role
before capture. Their exact scope, policy history, identity, counters and
permissions must survive recovery.

Require complete table comparisons, intentionally omitted service audit and
login-account archives quarantined independently, independent restricted
service/login runtime roles, newly issued local tokens, rejection of previous
tokens and consumed factors, failure with absent factor provider, exact role and
prior security-audit reconciliation and final sign-out. Reopen Billing draft
status during meter prohibition and Hardware's historical reading/incident
detail without observations or commands; preserve the original loaded review
and replay, expired license, read-only, cross-tenant/product and synthetic 503
assertions. No live/financial/provider action or real historical authority
asserted. C12 remains at its existing scores pending exact hosted proof and
rubric review; green tests or code preparation alone do not increase readiness.

### Composite Hosting and Domains recovery acceptance candidate

Extend the previous representative Hosting and Domains workloads using the same
separately restored login/Security fixture and explicit complete service table
inventory. Hosting must recover all five modeled tables, prior queued local
database reservation (encrypted synthetic credential verified in memory only,
no actual provisioning or access password export), project and source-storage
usage and exact scoped database metadata. Domains must recover all eight
modeled tables, retained verification event, local draft zone, reviewed
undispatched renewal order and exact pending certificate review. Source
ancillary state is outside the original 1,024 measured projects/domains.
Restore each under restricted runtime, compare every declared table, reopen
exact ancillary receipts through the real local HTTP API while no external
provider is allowed and repeat the original bounded review/reset/replay
assertions. Domains' synthetic product-local role grant (`domains.review`)
does not grant DNS authority; actual DNS workflow authorization remains
`dns.read`/`dns.manage`. No new C12 points before exact hosted evidence and
criterion review; historical placement/claim, provider and key custody
authority, DNS publication and commercial acceptance remain unavailable.

### Exact 9e228b2 complete disposable Office/iMail recovery review

At [9e228b2](https://github.com/ithute-stak/ithute/commit/9e228b26bef8034f90c8361462d4a02faa695a44) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53140615651) passed. Tested merge checkout 1126bec13bf022e2a6020f8f187fec0b7c90be4b includes the exact draft as its second parent and has identical tree 3174360b070bc3b308a916e8238f6f79d7b23786.

- Office C12 8→9 (131→132): [standalone 164557859568](https://github.com/ithute-stak/ithute/actions/runs/53140615651/job/164557859568) completed both actual restored modes, with separate product-login and encrypted document stores, two owners, six documents in three formats, 30 retained revisions, two committed unavailable replies and two conflicting races per mode. The new explicit owner directory and separate restricted roles, scoped identity/owner and exact stored bytes, encrypted content and login stores, failed/incomplete recovery, rollback, fresh local authentication and sign-out matched the reviewed rubric. Earlier browser and encrypted receipt acceptance retained. Source unchanged; independently approved historical delegation and real key custody are not established.
- iMail C12 8→9 (133→134): [persistence 164557859377](https://github.com/ithute-stak/ithute/actions/runs/53140615651/job/164557859377) exercised all 15 populated modeled SQL tables and four mailboxes, 96 scheduled jobs per order, 48 approved reconciliations/replays and 48 unchanged unapproved jobs in each of forward and reverse. Full-store reconciliation, distinct restricted inventory and queue roles, exact owner/content and attachment reopening and incomplete snooze-copy quarantine, atomic rollback and zero dispatch attempts passed. Both orders retained prior Maildir/content/queue evidence. Authoritative real recipient/provider outcomes, custody and historical account mapping remain unavailable.

These are complete synthetic modeled recovery rehearsals, not production data migration or real-volume recovery. The rubric gives C12 9 for full synthetic table recovery; remaining external evidence is not silently awarded. Both Business Documents original red checks remain green on this exact revision. No other criterion, weight or threshold changed. The aggregate is 1787/2240 and the individual shortfalls total 439 points; all fourteen remain below 152 and 159. The staged next composite products have no points pre-awarded.

### Exact 9039e43 complete disposable Billing, Hardware, Hosting and Domains recovery

At [9039e43](https://github.com/ithute-stak/ithute/commit/9039e43b6464f25bc6b8eb8196aafae6ed146d2d) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53143374944) passed. Tested checkout 657eb9fc53697309412ac02a890d45209a9d28f5 includes the exact draft as its second parent and has identical tree aa4acb5c0c9b7707958416b253f1bdc1c21c7bc3. Compiled frontend 164565957859 and Business Documents standalone 164566582959 passed.

- Billing C12 8→9 (126→127): [standalone 164566583012](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566583012) passed four modes, all 8 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 285.01/102.51 ms; peak process RSS 244.40 MiB.
- Hardware C12 8→9 (126→127): [standalone 164566583001](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566583001) passed four modes, all 5 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 206.54/93.30 ms; peak process RSS 240.28 MiB.
- Hosting C12 8→9 (126→127): [standalone 164566582970](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566582970) passed four modes, all 5 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 204.69/136.38 ms; peak process RSS 259.68 MiB.
- Domains C12 8→9 (126→127): [standalone 164566583007](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566583007) passed four modes, all 8 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 197.22/134.71 ms; peak process RSS 240.64 MiB.

Full synthetic modeled table and auth recovery meets the same C12 9 evidence precedent as prior complete synthetic store reviews. This is not a production recovery, historical source validation or real commercial/provider acceptance. No external billing, hardware, hosting or DNS action was performed. All four retained their existing C13 workload bounds and C14 acceptance. No other criterion, weight, or threshold changed. Aggregate 1791/2240, 435 points short across the individual targets (75 points above the 1716 extension baseline). All fourteen still below both 152 and 159. The next Customer Operations, Developer and Operations complete modeled recovery candidates are unscored until their own exact hosted evidence and full regression gate.

Next recovery acceptance package (unscored): complete Customer Operations,
Developer and Operations modeled stores with separate restricted local login
and optional Security restore. See [composite acceptance commands](ISOLATED_OPERATIONS.md#composite-customer-operations-developer-and-operations-recovery).
Retain their prior earned points until real disposable PostgreSQL API assertions
and the full exact-SHA gate pass; then independently review C12 for each.

Business Documents complete modeled archive recovery candidate (unscored):
see [seven-table encrypted restore and atomic first-save acceptance](ISOLATED_OPERATIONS.md#complete-business-documents-encrypted-product-archive-recovery).
The first-save database failure now rolls back and returns a non-cacheable
unconfirmed-save response, allowing exact receipt check before retry. Review
the two actual PostgreSQL modes, both Business Documents browser/widget gates
and all workflows before considering the next C12 point. Historical issuer
and operator acceptance remain unresolved.

### Exact 438c234 complete disposable Customer Operations, Developer and Operations recovery

At [438c234](https://github.com/ithute-stak/ithute/commit/438c2349e7c8bd1691136b6401dcce87a9bfe885) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53148494068) passed. Checkout 04f2bfab8fb06ae84b68ab2ae6e7766fabf5f463 includes the exact draft as its second parent and has identical tree f952f9147221b86c2452025911f0fe2ced7cd57f. Compiled frontend 164582112460 and Business Documents standalone 164582619700 passed.

- Customer Operations C12 8→9 (126→127): [standalone 164582619644](https://github.com/ithute-stak/ithute/actions/runs/53148494068/job/164582619644) passed complete synthetic recovery of 10 service tables and distinct restricted login; four modes, 48 writes/384 reads per mode, complete historical inventory and two ancillary receipts, six or ten actors and 42 reconciled Security events with Security. Worst write/read 161.35/101.07 ms; peak RSS 249.84 MiB. No external actions.
- Developer C12 8→9 (126→127): [standalone 164582619617](https://github.com/ithute-stak/ithute/actions/runs/53148494068/job/164582619617) passed complete synthetic recovery of 6 service tables and distinct restricted login; four modes, 48 writes/384 reads per mode, complete historical inventory and two ancillary receipts, six or ten actors and 42 reconciled Security events with Security. Worst write/read 179.28/103.69 ms; peak RSS 244.54 MiB. No external actions.
- Operations C12 8→9 (126→127): [standalone 164582619671](https://github.com/ithute-stak/ithute/actions/runs/53148494068/job/164582619671) passed complete synthetic recovery of 6 service tables and distinct restricted login; both Security modes, four exact incident/threshold audit changes per mode, constrained audit rollback, one committed unavailable reply and one conflicting acknowledgement race, two historical receipts, 5/9 actors and 38 Security events. Disabled inventory, stored pending (not executed) review, observations and incident histories reconciled. No provider action.

Full synthetic model reconciliation, incomplete archive quarantine, fresh scoped login, prior evidence and source preservation meet the existing C12 9 precedent. Historical authority, independently approved mapping, external provider/operator acceptance and production-volume recovery remain unverified. No other scores or thresholds changed; aggregate 1794/2240, 432 points short across the individual targets (78 points above extension baseline). No product at 152 or 159. Business Documents next candidate is unscored until its own full exact hosted gate.


The next unscored complete recovery batch covers Business Documents'
encrypted seven-table store, transactional first-delivery rollback and exact
receipt reconciliation, and Identity/Security's optional authority registry,
historical roles, paused-tenant session/device retirement and rejected
abandoned SSO callback. Run the new bounded disposable standalone gates with
the existing full regression suite. Verify exact hosted results before any
further award. Native Business Documents review/accounting engine assertions
do not substitute for standalone browser workflows or external acceptance.

### Reviewed Mail Operations local mailbox lifecycle (candidate; unscored)

The standalone operator can now explicitly confirm a versioned active/suspended
local mailbox desired-state review and recover the exact historical receipt
without repeating the write. Reuses the existing tenant lock, audited
pending sync and domain checks; does not dispatch anything. Preserve all
earlier queue and mailbox tests. The next review concerns C8 (partial
business workflow → substantial product-owned workflow) only once actual
compiled Chromium, restored PostgreSQL, strict reconciliation, negative
cases, replay/race, Security modes and all mandatory workflows are verified.
See [reproducible acceptance](ISOLATED_OPERATIONS.md#review-local-mailbox-desired-state-and-recover-the-exact-saved-reference).
No points awarded by implementation, mocks or local syntax tests. Real
transport/provider operation and approved historical authority still unverified.

### Exact 9bfe685 complete disposable Business Documents, Identity and Security recovery

At [9bfe685](https://github.com/ithute-stak/ithute/commit/9bfe6850b9951f2217df342f0ac37e82392cb44f) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53154820849) passed. Checkout 2f438dcb9461c2d0ed1e3a8a1a5533ddec5e8276 includes the exact draft as its second parent and has identical tree f8a15b1d49a5860b9ad021f5936b4fe6453ce14c. Compiled frontend 164601957132 and Business Documents standalone 164602837683 passed.

- Business Documents C12 8→9 (126→127): [standalone 164602837683](https://github.com/ithute-stak/ithute/actions/runs/53154820849/job/164602837683) passed. Both optional Security modes: all seven encrypted service tables and separate restricted authentication restored, 5/9 fresh actors and 38 reconciled Security events. Source and independent expected inventory unchanged, incomplete archive rejected, two provider-outage checks, rollback after a failed first save, two simultaneous same-request saves, one committed lost reply, two exact deliveries and two prior historical receipts per mode. No extra replay writes or external actions.
- Identity C12 8→9 (126→127): [standalone 164602837682](https://github.com/ithute-stak/ithute/actions/runs/53154820849/job/164602837682) passed. Both optional Security modes: all 6/11 modeled authority tables including organisation registry, prior local accounts and Security history when enabled; two active and one paused synthetic tenant; prior sessions and devices retired, abandoned SSO callback denied before exchange, incomplete registry rejected, source untouched. Restricted fresh login and exact scope/history checked. This complements the earlier verified complete local registration/recovery restore workload; no provider calls.
- Security C12 8→9 (127→128): [standalone 164602837660](https://github.com/ithute-stak/ithute/actions/runs/53154820849/job/164602837660) passed. Both optional Security modes: all 5/10 modeled authority tables including organisation registry, prior local accounts and Security history when enabled; two active and one paused synthetic tenant; prior sessions and devices retired, abandoned SSO callback denied before exchange, incomplete registry rejected, source untouched. Restricted fresh login and exact scope/history checked. This complements the earlier verified complete local role request/decision restore workload; no provider calls.

Full modeled data and authentication recovery, restricted restart, immutable history reconciliation and incomplete-store quarantine meet the existing C12 9 precedent. For Identity/Security this supplements the earlier scoped lifecycle/review recovery with the otherwise missing optional organisation/SSO registry and session/device retirement. There is no claim of real issuer availability, historical authority, independently approved mappings, production-volume recovery or operator acceptance. No other points changed: aggregate 1797/2240, 429 points short across individual 159 targets (+81 vs extension baseline); none at 152 or 159. Mail Operations review is the next unscored candidate.

### Billing explicit local evaluation trial acceptance (unscored pending exact gate)

The next commercial-readiness acceptance package adds a tenant-approved, free,
non-renewing local evaluation offer, real versioned reviewed enrollment,
entitlement checks and explicit cancellation through the standalone Billing
client/API. It preserves all previous subscriptions, source authority,
licensing/roles, existing API and separate paid plan proposal/decision paths;
no account license, invoice, payment, provider action or real onboarding is
issued. The new standalone acceptance includes native/Chrome widgets, actual
restricted restored PostgreSQL in both optional Security modes, one-winner
race and late rollback, exact receipts, unchanged complete tables, source
drift and outage, and compiled loopback Chromium with two committed synthetic
unavailable replies. See the explicit product and isolated operator procedure.

Review C10 and related C5/C6/C8 criteria only after the complete exact hosted
evidence and the 16-workflow/20-job regression gate. Existing C10 is 6; no
new earned scores from this candidate. Specifically withhold commercial
operator/provider/historical authority, real offering selection and paid
conversion acceptance; do not count synthetic local trial as live proof.

### Exact 69773d8 Mail Operations reviewed local state acceptance

All sixteen pull-request workflows and twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53162823648) passed on [69773d8](https://github.com/ithute-stak/ithute/commit/69773d86cc5f9b2e0b7e6856a1b3956454af64fd). Checkout 402d8c512d1be62dfddf1c3ec777d5c76777e448 has the exact draft as its second parent and the same tree bf439328b6bbf26f14c33517ff49e6b83bd2c855. [Mail Operations standalone job 164627583277](https://github.com/ithute-stak/ithute/actions/runs/53162823648/job/164627583277) exercised actual isolated PostgreSQL with and without optional Security: two tenants, two rolled-back attempts, two concurrent exact replays, one committed lost reply, two historical receipts, separate full modeled restricted service/login recovery with two exact lost replies per mode, no transport activation. Native/Chrome and compiled loopback Chromium recorded exact reviewed mailbox desired state suspended at revision 8, committed synthetic POST 503, read-only GET 200, historical receipt after fresh sign-in and all four bundled Roboto fonts with zero external hosts. No delivery, provider synchronization or production activity. Together with the earlier independent receipt, queue review, quota and separate decision workflow, this is substantial product-owned functionality with limited delivery/provider dependencies under the existing criterion 8 rubric: C8 7→8, product 126→127. Not a broad live-provider workflow or C8=9; no other score changed. Program total 1798/2240, 428 points short of individual 159 gates; 152 milestone retained. Browser and runtime warnings (Node action/punycode and Starlette test-client deprecations) remain visible in the hosted logs. Billing evaluation package is not scored pending its own full acceptance.

### Identity criterion 8 reviewed optional binding withdrawal candidate

Current Identity 127/160, C8=7, unchanged pending actual acceptance. Existing
local account invitation/recovery and selective sign-out remain compatible.
An explicitly opted-in local manager can review and withdraw only their own
existing optional Identity binding while preserving local password sign-in,
ownership, other product accounts and other tenants. A versioned bounded
exact review prevents changed-state confirmation; a local transaction reuses
the existing trusted unlink operation and inserts an immutable receipt.
The compiled standalone panel requires an explicit review and confirmation,
supports keyboard focus, and resolves an unavailable committed reply through
a read-only exact receipt, then independently reads history after fresh sign-in.
No issuer call, cross-product grant, real contact, production or historical
consent mapping is authorized. This candidate must demonstrate exact restored
whole-table comparison with restricted roles and both Security modes, denied
scope/license/current-session cases, late failure rollback, concurrent replay,
actual native and Chrome widgets and actual compiled loopback Chromium.
The C8 7→8 decision requires terminal exact CI plus evidence review; a
candidate, pure tests or passing build alone earns no point.

### Candidate: standalone Customer Operations requester ticket creation

The previously staff-focused customer client gains a reviewed, requester-scoped
local support ticket creation workflow, exact idempotent receipt recovery and
reconciliation with existing claim/priority/status operations, while retaining
all existing permissions and routes. Proposed review is C8 (business
functionality) 8→9 and C6 (frontend) 8→9, but only if the complete broad workflow
and rubric evidence actually justify the point after exact hosted acceptance.
No point is awarded by this candidate. Real support/operator acceptance and
approved historical mappings remain external evidence.

### Exact cf2cd14 Billing local trial enrollment and cancellation acceptance

All sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53171667112) passed on [cf2cd14](https://github.com/ithute-stak/ithute/commit/cf2cd141f49c8fee62756938f7ac5e9df003c217). The temporary checkout 14864e980c76eeac326a135160a2f26c1b9d8ffa has the exact draft as its second parent and the same tree f71aa0bcffa155db12325dec12dd5802d46d24f9. [Billing standalone 164655611305](https://github.com/ithute-stak/ithute/actions/runs/53171667112/job/164655611305) passed all 20 backend tests, Flutter analysis, native and Chrome widgets, compiled web build, both unpublished offline installation checks (20 cases, zero skips), the existing verified representative workload, and the new restricted restored PostgreSQL trial start/cancel acceptance with and without optional Security. Exact CI exercised tenant/licensing and cross-product denials, prior trial and paid subscription history, missing archive history, failed meter, stale review/entitlement, rollback and competing enrollment requests; one new local trial and cancellation, with other tables unchanged and no invoices or payments. Actual compiled Chromium exercised the exact visible synthetic 14-day evaluation and limits, two committed synthetic 503 replies (start and cancel), exact read-only 200 receipts and historical receipts after fresh sign-in. All four bundled Roboto fonts loaded and no external fallback hosts. The prior d879551 immediate-interaction failure was resolved by waiting for the real receipt control and detached confirmation controls; no requirement skipped or weakened. Product-specific unrelated matrix steps remained explicitly conditional skips, and the Node/punycode and Starlette TestClient deprecation warnings remain visible in hosted logs.

This completes the existing C10 6→7 criterion (identifiable standalone offering with trial controls) for Billing, from 127→128/160. The trial is local, explicitly configured, free and nonrenewing, with a verified cancellation and entitlement lifecycle; it is not real commercial conversion, independent customer/operator acceptance, real subscription/payment/provider interoperability or approved historical migration. C8, C6 and other cells remain unchanged pending evidence meeting their broader rubric. Program total 1799/2240 (+83 vs d5c7b5f), 427 points short across individual 159 completion gates. No product has reached the original 152 milestone or 159 target.

### Exact 5359fb5 Identity and Customer Operations browser acceptance corrections

[5359fb5](https://github.com/ithute-stak/ithute/commit/5359fb5d65d12b4d4e20b50ca664d64dcdf06841) completed 15/16 workflow and 18/20 architecture successes, including frontend-regression and Business Documents standalone. Checkout a3869af9443ef07792c79f08ef75feb063136477 has the exact draft as second parent and the identical tree. The two failing product jobs were [Identity 164668122290](https://github.com/ithute-stak/ithute/actions/runs/53175634088/job/164668122290) and [Customer Operations 164668122275](https://github.com/ithute-stak/ithute/actions/runs/53175634088/job/164668122275). Both actual restricted PostgreSQL restore modes, prior workloads, native and Chrome widgets, builds and offline packaging passed before their compiled acceptance steps failed. Identity's compiled flow displayed the exact two-session review, sent one exact POST with synthetic committed 503, and got exact read-only 200 receipt, then failed the combined snapshot/POST-history assertion. The middleware also records eight explicit preflight denied/malformed POSTs; it cannot legitimately contain only the successful browser mutation. The correction requires the exact preflight status sequence, the full sequence plus exactly one 200 underlying committed save, and separately checks the unchanged full snapshot with bounded table-name-only diagnostics. Customer Operations reached the visible confirmation but timed out selecting an aria-label specifically on a flt-semantics element for selectable request-reference text. The correction reuses the existing successfully exercised Operations exact visible UUIDv4 discovery from actual rendered DOM/AX with bounded real scroll and exact visible-label checks; it does not assume where Flutter puts selectable text, read a reference from API data, weaken the exact reviewed fields or POST/recovery/sign-out assertions, change timeouts or inject DOM. Added pure customer-prefix discrimination test. These are targeted test corrections; no product permissions, runtime, workflow triggers, scores, production or provider actions changed. Full exact new hosted CI including both compiled acceptance steps is required before scoring.


### Developer applicant-side reviewed request candidate
Applicant-side creation was missing from the standalone interface. This
candidate adds a deliberate exact review, immutable historical creation
receipt, uncertain-save recovery, and fresh-session read-only lookup. It
retains existing policy and conventional approval audit evidence, and adds a
v1 digest audit scoped to the requester and tenant; no external activation or
new credential. The isolated test package requires restricted restored
PostgreSQL in both Security modes, exact complete model comparison, independent
historical approval and preview compatibility, late rollback, concurrent
exact replay, actual visible compiled Chromium and fresh login. Existing
Developer C6=8 and C8=8, 127/160 remain unchanged. Evaluate broader criterion
coverage after verified exact hosted evidence, not test count or a green build;
operator, commercial and historical authority gaps remain.

### Exact 8ce32ee Identity and Customer Operations reviewed request acceptance

All sixteen pull-request workflows and twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53183085957) passed on [8ce32ee](https://github.com/ithute-stak/ithute/commit/8ce32ee2b13fff3ce0c6b4fa44bec22a5bc86399). The temporary checkout 116be35d392f313f228f0fdf91f4225726eaad10 has that exact draft as second parent and the same tree 948b3e838a4c130c0199358e03920ff3fc71d70f.

- [Identity standalone 164691672503](https://github.com/ithute-stak/ithute/actions/runs/53183085957/job/164691672503): restricted actual disposable PostgreSQL with both Security modes; local sign-in, separate tenant, scope/license/current-session denials, stale review, late audit rollback, concurrent exact replay, complete after-state/source comparison, and fresh receipt. Compiled Chromium reviewed the exact two optional sessions, deliberately submitted one exact mutation with a committed synthetic 503, read the exact 200 receipt, compared the complete database after read and verified receipt after fresh local sign-in. The application no longer depends on the optional issuer to retire this product-owned local binding; local account and other tenant/product state are preserved. Earlier local invitation/recovery and selective sign-out also passed. Native/Chrome analysis/tests and unpublished offline runtime (7 backend cases, zero skipped) passed.
- [Customer Operations standalone 164691672443](https://github.com/ithute-stak/ithute/actions/runs/53183085957/job/164691672443): actual restricted restored PostgreSQL in both Security modes; exact original request receipt survives legacy priority/status change, separate tenant/actor, permission/license and cross-product denials, incomplete audit quarantine, late rollback and concurrent exact replay. Each accepted creation adds exactly one ticket, internal local notification and audit; no communication dispatched. Compiled Chromium exposed the exact fields and actual generated reference, one committed synthetic 503 and exact read-only 200 receipt, then fresh local login and same receipt. Native/Chrome and unpublished offline install (23 backend cases, zero skipped) passed. All four bundled Roboto fonts loaded on loopback in both browser exercises; no external fallback hosts. Node action/punycode and Starlette TestClient deprecation warnings remain visible, as do unrelated conditional matrix skips. The fourteen initial standalone backend suites reported 456 cases, with 104 explicit environment-dependent skips (Accounting 71, iMail 33). Accounting then ran all 126 actual PostgreSQL cases without skips; the separate mandatory iMail persistence job also passed. Do not count initial skipped cases as passes; retain the individual reports and conditional steps.

Rubric review: Identity C8 7→8, 127→128/160. This is a substantial local product-owned optional binding withdrawal workflow integrated with verified independent local invitation/recovery and session lifecycle, not a broad live-provider workflow; C8=9 and all other Identity criteria remain unearned. Customer C6 and C8 remain at 8 and 127/160: the newly accepted requester creation/receipt is meaningful and complements independently verified claim/decision workflows, but not yet a complete full standalone app or broad interactive customer/staff support lifecycle with replies, profile/onboarding and trial follow-through. Do not count simulated issuer/directory/support as live evidence. Total 1800/2240, +84 over extension baseline, 426 individual points to 159. No product has reached 152 or 159. The Developer applicant package is separately unscored pending its exact full hosted gate.

### Exact 7031b86 Developer compiled receipt regression

[7031b86](https://github.com/ithute-stak/ithute/commit/7031b8676e9e7aaad6444bbaf3980f3d5b70c2b1)
[Developer standalone job 164701228910](https://github.com/ithute-stak/ithute/actions/runs/53186088467/job/164701228910)
passed native/Chrome widget suites, analysis, build, offline installation,
restored representative workloads and the applicant restricted disposable
PostgreSQL acceptance with Security both disabled and enabled. Actual compiled
Chromium displayed the exact requested product, reason and generated reference,
sent the exact reviewed POST (committed synthetic 503), then fetched exact
receipt GET 200. The subsequent receipt screen did not appear. The rendered
diagnostics still showed the pending review fields. The shared HTTP exchange
validated every response's `product` as the issuer, but the Developer v1
application creation/receipt contract uses that field for the requested
product (`email` in this fixture), not `developer`. Consequently the actual
transport rejected the valid receipt before the widget could render it,
although the isolated widget tests with direct callbacks passed.

The repair retains the established API and exact compiled acceptance. Only
Developer's two exact POST creation and GET receipt routes interpret that
field as the requested product. They now require the full original v1 shape,
verified tenant and subject, exact submitted/recovered reference, pending
historical state, no credential issuance, and (on a creation reply) the
reviewed product and reason. All other routes and products retain the original
transport discriminator, including list and nested item validation. New
shared session tests exercise the real transport contract with a fixture HTTP
client, including wrong tenant, subject, reference, version, product syntax,
audit, state, credential flag, missing/extra fields, changed reviewed values,
unrelated paths/products and cleared session. No browser assertion, time
limit, backend permission, approval state, receipt contract or scoring
criterion was relaxed. Actual compiled Chromium and the complete exact
hosted regression gate are still required; no new readiness points.

The checked-out synthetic merge revision was
229e96397c2bb20426aff78f78280334d805eb4a, with exact draft 7031b86 as
its second parent and identical tree ff9794062a3bab1e08c02381d75a2ca554ad3e28.
Both the frontend-regression delivery-note step and the Business Documents
standalone job passed again on that exact draft. Keep the separate Developer
receipt gate red until the repair is verified.

Terminal exact gate: 15/16 workflows, 19/20 Product architecture jobs;
Developer standalone alone failed at the compiled applicant receipt step.
Frontend-regression, both Business Documents checks, iMail persistence and
all other standalone jobs passed. Conditional inapplicable steps remain
explicitly skipped; the failed browser case is not counted as a pass.
Existing deprecation warnings remain. Patch replay and exact source
verification are available locally; Flutter, Dart and a working Chromium
binary are unavailable in this execution environment, so the new shared
Flutter regression and compiled receipt must be proved on hosted CI.

### Five native schema version/history acceptance candidate (criterion 4)

Developer, Customer Operations, Hardware and Operations currently have dedicated native stores
and additive upgrade checks but lack explicit reviewed native version history. The
[versioned schema rehearsal](NATIVE_SCHEMA_MIGRATION_REHEARSAL.md) adds pinned
V1 source, independently generated structural references, useful V2 scoped
index definitions, owner-controlled transactional adoption/upgrade/rollback,
exact ordered replay, conflict and drift checks, two concurrent migration
attempts, complete populated row/grant comparison, actual restricted native API
reads and complete restored history. There are no startup migrations, external
actions or production records. C4 remains unchanged pending actual exact hosted
acceptance and original criterion review; no performance or production claim.


- Office C4 candidate extends the explicit native migration package to the existing encrypted revision store without changing the original public-table recovery guard or adding a mandatory shared runtime dependency. A separate owner-only migration history namespace preserves Office ciphertext, exact original ACLs, reviewed owner bindings and all existing restore tests in both optional Security modes. Native reference preparation rejects a populated source and genuine autocommit; journal ownership, schema and column grants are fail-closed. Verify the actual full composite PostgreSQL acceptance including all retained versions, concurrent migration, rollback/replay and restored history, then review C4 under the unchanged rubric. No score change or production migration is claimed.

### Exact f51a75e Developer requester and Business Documents regression evidence

[Developer standalone 164713080139](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164713080139) passed on [f51a75e](https://github.com/ithute-stak/ithute/commit/f51a75ed9f4b7f8746a0868fa9111e905a9a02f0). The actual synthetic checkout db01de3b442ad21251dde63e60713ab96f7acdce has that exact draft as second parent and identical tree d62220b450ec911e6060b6774d679c4a4df1428b. The narrow shared reviewed-request envelope validation repaired the HTTP-200 exact historical receipt following the committed synthetic 503; the subsequent explicit Dart branches corrected the analysis error without broadening the transport contract. Actual restricted restored PostgreSQL passed with Security off and on. The real compiled Chromium exercise also passed (Security off), including exact reviewed request, historical receipt, independent approval and fresh sign-in. Four bundled Roboto fonts loaded on loopback; no external fallback host. Developer passed 17 backend cases, 26 native and 26 Chrome widgets, analysis and compiled build, 17/17 installed candidate cases in each offline installation, plus existing restored workload tests. No real client activation, key issue, provider action or communications. C6 and C8 remain 8: the requester workflow is substantial and complements the earlier independent review and disabled registration, but the broader complete standalone developer application/lifecycle (including independently accepted provider/credential workflows) is not yet established.

[Frontend-regression 164712421748](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164712421748) passed every step (zero skipped), including the real delivery note browser rendered DOM/AX exact `2 × Parcel` (not `1 × Parcel`), deliberate save, synthetic committed POST 503 followed by GET 200, read-only receipt and existing restored/isolation/sign-out assertions. [Business Documents standalone 164713080011](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164713080011) passed 15 backend, 37 native/37 Chrome widgets, compiled build and both 15-case offline installation suites with zero skips; unrelated matrix steps remain explicitly conditional. Shared backend 76, shared native 59 and shared Chrome 8 passed; host backend 1,168 passed with three warnings. Retain Node action/punycode, Starlette TestClient and Pydantic alias warnings in their exact logs. No weakened test, artificial score, production action or new point claims.


Terminal exact f51a75e baseline: all 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53189838493) succeeded, including [iMail persistence 164713079815](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164713079815), the corrected Developer job and both Business Documents checks. No failing or pending job; conditional unrelated matrix steps and existing warnings remain in logs. The verified baseline clears publication of the five-product C4 candidate. The candidate scores remain unchanged until its own exact hosted acceptance, including all retained checks and restored native migration histories. Total remains 1800/2240, 426 individual points to 159; original 152 milestone and completion gate unchanged.


### Native migration acceptance correction on 166e697

Exact [166e697](https://github.com/ithute-stak/ithute/commit/166e6973817475f3f3ccc795dc6b518b81c08ea3), [architecture 53193537335](https://github.com/ithute-stak/ithute/actions/runs/53193537335): Customer Operations 164725054148, Hardware 164725054149, Developer 164725054191 and Operations 164725054203 failed in the pure contract because the Office source is not in their intended sparse checkouts; their new PostgreSQL migration exercise had not executed. Move the unchanged Office-only pinned plan test into its own module and run it in the Office matrix job before the composite. Local sparse common (4 tests) and sparse Office (5 tests) passed. Office 164725054201 reached the full archive/replay ACL assertion at line 375, then failed because the existing participant permissions list shadowed the migration ACL helper. Use an explicit helper alias; preserve the exact ACL equality, ciphertext, migration history and all original recovery checks. Actual complete PostgreSQL checks in both Security modes and all 16/20 hosted gates remain required on the correction. No score, criterion, test bypass or production action.


### C4 continuation: Hosting, Domains, Mail Operations

The existing versioned native schema acceptance is extended to three further dedicated stores without startup migration or mandatory integration. Each pins the actual V1 source and adds only explicit non-unique native indexes tied to the scoped product query shapes. The shared disposable migration/replay/rollback/restore exercise retains all of its original assertions, local login in both optional Security modes, restricted grants and exact history. Additional fixtures check real tenant-scoped Hosting project status review and project/database FK, Domains local order review and exact historical order validator, and Mail Operations mailbox/node/alias/group/pending-sync links and exact queue audit reconciliation. Foreign and duplicate native constraints are checked in savepoints. Neither external provider nor live credential operation can execute; no API compatibility change. See [native schema rehearsal](NATIVE_SCHEMA_MIGRATION_REHEARSAL.md). Hosted exact PostgreSQL proof and complete regression required before C4 review. No new scores for these three products and no production action.


### Exact 0675298 accepted native migration histories (C4)

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53194820928) passed on exact [0675298](https://github.com/ithute-stak/ithute/commit/067529801e97ebfa21a3c7571c1d331d4a221805). Hosted checkout 11ca57b57b1c642671c295c9c45ed8df7e9d3fca has the exact draft as second parent and identical tree 178572967b32b51e3a95b38ffc58d4b342b55eb8. Each of the following standalone jobs passed the real disposable PostgreSQL versioned V1→V2 migration, source/reference rejection, concurrent one-winner application, exact repeat, transactional rollback and reapplication, independent archive restore, scoped runtime grants, and local authenticated reads with and without optional Security. The original Office encrypted composite keeps exact ciphertext, ownership, ACL and restricted restored reads; no new native startup behavior. Four journal events record adopt/apply/revert/apply.

- office: [standalone job 164728867381](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867381), six encrypted documents, thirty retained revisions, two indexes; C4 8→9, total 132→133/160.
- developer: [standalone job 164728867402](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867402), 1,026 unchanged rows across six tables, two indexes; C4 8→9, total 127→128/160.
- customer_operations: [standalone job 164728867319](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867319), 2,050 unchanged rows across ten tables, two indexes; C4 8→9, total 127→128/160.
- hardware: [standalone job 164728867408](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867408), 1,030 unchanged rows across five tables, two indexes; C4 8→9, total 127→128/160.
- operations: [standalone job 164728867557](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867557), 1,030 unchanged rows across six tables, three indexes; C4 8→9, total 127→128/160.

This meets the existing criterion 4 level 9 (versioned native migrations with history checks), not level 10 or historical source approval. Exactly five cells changed; the other 219 and rubric, weights, 152 milestone and 159 completion target remain intact. Aggregate accepted evidence 1800→1805/2240; 426→421 total points short of the individual targets. The prior exact 166e697 sparse-checkout and Office ACL-shadow failures were corrected without removing assertions; all named tests and the full corrected gate now pass. No failing/pending architecture job; unrelated conditional matrix steps remain skipped by design (see exact job logs). Existing framework/action warnings are not acceptance waivers; this was synthetic isolated data only, no production migration or independently approved historical mapping. The three further Hosting, Domains and Mail Operations native migrations in this batch remain unscored pending their exact hosted acceptance.


### Four remaining versioned native acceptance candidates

See [the exact opt-in native rehearsal](NATIVE_SCHEMA_MIGRATION_REHEARSAL.md#remaining-four-native-history-acceptance-packages-c4-evidence-pending). Billing, Business Documents, Identity and Security have product-owned explicit V1/V2 history acceptance prepared; no scores assigned pending exact hosted regression and evidence. Original matrix, recovery and runtime checks remain mandatory.


### Exact 44395ee accepted native migration histories (C4)

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53205357557) passed on exact [44395ee](https://github.com/ithute-stak/ithute/commit/44395ee4e7a8a220fa528ef0a9accc9dcbe3cdc5). Hosted checkout e0296416ac8280741aecdc0f46fc1213a0f8140a has this exact draft as second parent and identical tree 5f6950c580541292539604440a62482e98226e8e. Actual separately provisioned PostgreSQL fixtures proved independent reference, native V1→V2, concurrent one-winner application, replay, exact rollback/reapply history, restricted runtime ACLs, both optional Security modes and exact archive restore. Four journal events: adopt/apply/revert/apply.

- domains: [standalone job 164762305758](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305758), 1,034 unchanged rows across 8 tables, 2 native indexes; C4 8→9; total 127→128/160.
- hosting: [standalone job 164762305786](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305786), 1,030 unchanged rows across 5 tables, 3 native indexes; C4 8→9; total 127→128/160.
- mail_operations: [standalone job 164762305798](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305798), 2,314 unchanged rows across 9 tables, 3 native indexes; C4 8→9; total 127→128/160.

This meets the unchanged C4 level-nine versioned native history requirement. Exactly three of 224 cells changed. Earned aggregate 1805→1808/2240; sum of individual deficits 421→418. Approved historical source mappings, real privileges, real provider execution and operational acceptance are still unverified. No production data or connection, live action or deployment. All 14 installed-wheel product regressions: 458 distinct cases, 354 passed and 104 explicit service-dependent skips (71 Accounting, 33 iMail). The separate Accounting native 126-case run passed and backend regression reported 1,168 passed with three warnings. Business Documents standalone and compiled frontend passed, including actual DOM and accessibility tree with exactly two Parcel units and not one. All previous scoped checks remain required. No points assigned to the four subsequently prepared candidates.


### Exact de9a08d native gate corrections (2 January; no new score)

Exact [de9a08d](https://github.com/ithute-stak/ithute/commit/de9a08dd1e16baf0c49a9241cca59f9f7d0a7c0f), [Product architecture 53208417360](https://github.com/ithute-stak/ithute/actions/runs/53208417360), rejected Billing's restored native schema fingerprint ([job 164772106847](https://github.com/ithute-stak/ithute/actions/runs/53208417360/job/164772106847)) after the initial concurrent upgrade/rollback/reapply checks. The next isolated rehearsal emits bounded definition-only catalog differences from the two disposable databases on that failure; it keeps exact fingerprint, journal, row, ACL and API assertions intact. Do not approve Billing C4 on diagnostic output or normalize an unexplained difference.

Identity [job 164772106949](https://github.com/ithute-stak/ithute/actions/runs/53208417360/job/164772106949) and Security [job 164772106930](https://github.com/ithute-stak/ithute/actions/runs/53208417360/job/164772106930) each passed their unsecured core/full and secured core native exercises, then rejected the full-profile inbox write with HTTP 401. The real role approval invalidates the target session, including local devices by design. The corrected fixture asserts that revocation over the actual API, completes a fresh MFA sign-in with the newly approved exact grant, and replays the later authenticator step after restore. No application permission or lifecycle checks changed. The Business Documents standalone job passed, but the whole exact gate is not green. All four C4 points remain unawarded and the preceding 1808/2240 reviewed values remain unchanged. Run the complete exact gate, resolve Billing's measured catalog difference and verify all optional profiles before reviewing these cells. No production access or migration.


### Exact 30b2228 Billing restore diagnostic and constraint-equivalence correction (2 January; no score)

[Product architecture 53209539852, Billing job 164775917633](https://github.com/ithute-stak/ithute/actions/runs/53209539852/job/164775917633) on exact [30b2228](https://github.com/ithute-stak/ithute/commit/30b22282e0d78fe09d4a23e782aa29286137fa30) recorded 142 constraints before and after restore. The only catalog differences emitted were the validated Billing CHECKs named `catalog_proposal_outcome` and `local_trial_operation`: PostgreSQL deparsed the original cast of a varchar literal array to text[] as casts of each identical varchar literal to text on restored DDL. The two allowed sets and exact column, relation, constraint name, type and validation flag remain unchanged. Both earlier Identity and Security failures passed their exact composite authority recovery step on this head, as did Business Documents standalone; these are partial gate observations, not point awards.

The correction binds only these two explicitly reviewed, exact alternative catalog rows to the original fingerprint spelling in the Billing plan. No general SQL normalization, ignored constraint, altered source DDL, discarded metadata or changed journal identity. Other products retain the original catalog behavior; other constraint definitions, literal values, names, operators, types, validation, columns, or unexpected objects still fail the exact reference. New pure tests reproduce the exact recorded definitions and negative near misses. The real disposable Billing source and restored rehearsal additionally requires both constraints to be present and validated, rejects a widened allowed-value set at migration replay, and rejects invalid row values with the exact PostgreSQL CHECK violation; all test modifications roll back and the complete rows/history are reconciled. The original V1/V2, concurrent replay, rollback, ACL, licensing, tenant/operator and archive recovery tests remain mandatory.

Local 12 focused pure contracts and 181 independence discovery tests passed; the actual installed PostgreSQL/compiled browser proof still requires the next exact hosted gate. Keep all four pending C4 cells unchanged at the previously reviewed 1808/2240 until the complete 16-workflow/20-job gate and actual acceptance metrics are verified. No production connection, schema or data change.


### Exact 9192ce7 architecture boundary correction (2 January; no score)

[Product architecture 53210669783, boundaries job 164778547811](https://github.com/ithute-stak/ithute/actions/runs/53210669783/job/164778547811) on exact [9192ce7](https://github.com/ithute-stak/ithute/commit/9192ce7b64e9a42078af73dbc4cb8d53a6490277) rejected the newly introduced explicit shared migration descriptor import `ithute_shared.schema_migrations.VarcharAnyCheck` in Billing migrations.py. The dependent persistence, shared and standalone jobs were skipped by the gate; there is no Billing PostgreSQL result on this revision. The boundary contract now permits precisely that symbol only in Billing's opt-in migrations.py with a declared shared dependency. The new architecture test checks all 14 product packages and denies the symbol to every other product, every runtime main/service module, and every undeclared dependency. Private catalog/shape routines remain forbidden even in the Billing migration module. No wildcard authorization, runtime import, workflow condition, or existing boundary rule is removed. Run the full next exact gate, retaining all native CHECK and restoration assertions. No changes to the matrix or production state.


### Exact 23e2136 approved remaining native migration histories (C4)

All 16 [workflows and 20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53211019013) succeeded on exact [23e2136](https://github.com/ithute-stak/ithute/commit/23e213693957a86df5574a3e1579eab46d877356). Hosted checkout c15e98a3c1b56265b4b1caf5daf9fd3df1cb5d8c has matching tree 2acc2a1714a29d32e2198177d8c4cede5cb3c48c. Reviewed the actual four migration acceptance packages with independent reference, native V1→V2, concurrent one-winner replay, rollback/reapply, restricted ACLs, exact restore and four journal events.

- billing: [standalone job 164780737254](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737254), 2,064 unchanged synthetic rows across 9 tables, three native indexes; both reviewed CHECKs still reject widened definitions and invalid values on source and restore. C4 8→9, total 128→129/160.
- business_documents: [standalone job 164780737260](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737260), both Security profiles; seven service tables, three native indexes, two exact recovered deliveries per profile, complete auth recovery. C4 8→9, total 127→128/160.
- identity: [standalone job 164780737364](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737364), four independent native profiles (core/full optional registry, with/without Security), 3–7 indexes, six/eleven authority inventory and four full extension tables. C4 8→9, total 128→129/160.
- security: [standalone job 164780737278](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737278), four independent native profiles (core/full optional registry, with/without Security), 2–6 indexes, five/ten authority inventory and three full extension tables. C4 8→9, total 128→129/160.

Exactly four of 224 reviewed cells earned one point each; aggregate 1808→1812/2240, individual deficits 418→414. Original 152 and 159 targets remain unchanged. Installed tests 354/458 passed, 104 explicit skipped cases: accounting: 71 (installed suite lacks disposable PostgreSQL service; separate native PostgreSQL run passed all 126); imail: 33 (installed suite lacks PostgreSQL/Redis/Dovecot service fixtures; separate backend and persistence jobs passed). Accounting native and backend suite passed; actual compiled Business Documents quantity, committed unavailable response, read-only recovery and scoped assertions passed. No real historical mapping, external operator, provider or production-scale evidence assumed. No production action.


### Installed operator workflows and native Accounting lifecycle — next acceptance

Four C1 packages explicitly reuse existing synthetic end-to-end fixtures from
a sealed, exact-Git-blob operator capsule, executed outside the checkout from
the product and shared wheels only. Customer Operations requester and support
claim, Developer requester and disabled client staging, Billing reviewed trial
start/cancel, and Hosting disconnected reservation/cancellation use temporary
local PostgreSQL and real loopback HTTP. Customer Operations, Developer and
Billing include both optional Security profiles on their requester/trial
workflows; Hosting reservation/cancellation use the unsecured local profile.
Existing independent secured Hosting tests remain required. The capsule
rejects unexpected source and first-party packages, and constrains Python HTTP
to numeric loopback; it is not an OS network sandbox. No external provider,
credentials issuance, provisioning, payment or communication is performed.

Run the existing "Verify complete unpublished wheel closure in a fresh offline runtime"
step for each of these four products. In a fresh disposable checkout after the
existing wheel and compiled web steps, run
`python scripts/independence/verify_offline_closure.py <product>`.
It must retain the original runtime-only probe, installed regressions and
compiled assets, then report the exact fixture manifest hash, installed
operator profiles, selected workflows, actual HTTP and exact restore/replay
receipts. Observe the existing step timeout; do not omit cases.

Accounting's optional account-lifecycle composition explicitly binds the same
configured local Accounting login, accepts no withdrawal adapter, and leaves
legacy routes, company grants and default configuration unchanged. The new
compiled local workflow adds a no-Security profile, scoped registration/reset,
replay denial and newcomer company-access isolation alongside the existing
secured workflow. Run the existing Accounting native tests and compiled
Accounting company-selection workflow in both profiles. No startup seeding,
migration of historical accounts or production credential use.

These five acceptance packages are **pending hosted exact-revision verification**.
No C1 or C2 points are awarded yet. The previously reviewed four C4 changes are
supported by the separate exact 23e2136 green gate above. Preserve the 224-cell
rubric, the 152 milestone and the 159 individual target, and continue evidence
review only after all 16 workflows and 20 architecture jobs pass.


### Exact a98ca69 installed operator independence and Accounting local authentication review

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53218891360) passed on exact [a98ca69](https://github.com/ithute-stak/ithute/commit/a98ca697306de53296e1385a8c1d1883d9464326); hosted checkout 41f6aa6cf471a0619649a36eecf25c2a2d80a966 includes that draft and has identical tree 5e4c4c32499977367945fee2c417deb73eae361e. The actual independent selected operator workflow, not a build or a mocked test, was replayed with installed verified first-party wheels only. The separate native, compiled and original runtime-only checks remain required.

- billing: [verified job 164805229103](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229103), wheel-only local trial enrollment/cancellation in both optional Security modes, exact restricted restored history and entitlement, no invoice/payment. C1 8→9, total 129→130/160. Exact fixture manifest SHA-256 `2dd3031f3b71f2fe92e302e73d9f94848c3108669e738ea237a6b6a580bfb53f`.
- customer_operations: [verified job 164805229102](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229102), wheel-only independent requester creation and staff claim, both optional Security modes, one-winner rollback/replay and restored receipt. C1 8→9, total 128→129/160. Exact fixture manifest SHA-256 `5bfa06228e0ba6af28ced7ee8a7d6a890454c4f51c93fd1e1072ced0c82fdf87`.
- developer: [verified job 164805229113](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229113), wheel-only independent applicant request and disabled-client staging, both optional Security modes, exact restored append-only history, no credential or live integration. C1 8→9, total 128→129/160. Exact fixture manifest SHA-256 `4a192a141bef09c1086bc5ec7d1a6eccee30a1bab600ad0a8284bcb711083f4c`.
- hosting: [verified job 164805229183](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229183), wheel-only exact reviewed local reservation and cancellation, restricted restore, uncertainty and read-only receipts; unsecured local profile, earlier secured checks retained. C1 8→9, total 128→129/160. Exact fixture manifest SHA-256 `f49964a80a3c0a26a9aecbc1f52eafb3dedac706eec963491f34e9bcd158d3d0`.
- accounting: [verified job 164804585161](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164804585161), compiled native local registration, account recovery, scoped sign-in/out, session revocation, configured MFA and optional simulated HTTPS issuer redirects in both Security configurations, native exact local authority binding. C2 8→9, total 134→135/160.

Exactly five of 224 cells earned one point each; aggregate 1812→1817/2240, deficit to individually reach 159 is 414→409. Historical 152 milestone unchanged. One installed pass: 355/459 successful, 104 explicit skipped service-dependent cases (accounting: 71 native PostgreSQL unavailable in installed fixture; separate actual 127 native cases passed; imail: 33 disposable service dependencies unavailable in installed fixture; actual persistence gate separately required). Accounting actual disposable PostgreSQL 127/127 passed; backend 1168 passed, 3 warnings. Exact compiled Business Documents review and receipt, other native and compiled regressions passed. No live/physical/commercial acceptance, historical provenance or production capacity assumed. No production action.


### Sealed installed operator acceptance for seven remaining C1 candidates (pending)

The same unpublished offline wheel-closure gate now repeats actual existing
standalone lifecycle/recovery workflows for Domains, Hardware, Mail Operations,
Operations, Identity, Security and Business Documents. Domains exercises
manual order and both Security certificate profiles; Hardware exercises
local registration; Mail Operations exercises both local mailbox-state
profiles; Operations exercises local inventory both modes and threshold
review. Identity exercises both Security profiles for local registration,
recovery and withdrawal. Security exercises local scoped review, one-winner
decision, exact historical receipt, rollback and disabled-extension rejection.
Business Documents exercises the delivery receipt and both encrypted
document/content/authority restore profiles, including its catalogued owned
document-engine wheel only. Other products cannot import that engine as
an undeclared dependency.

Run the existing `Verify complete unpublished wheel closure in a fresh offline runtime`
gate on each product after existing native/compiled checks;
`python scripts/independence/verify_offline_closure.py <product>`.
Verify the exact installed module provenance, fixture-manifest hash, explicit
test-only dependency closure, actual numeric loopback transport, no suite
portal or sibling imports, exact restored state and original negative and
replay assertions. No production provider actions. Local syntax, 187
independence discovery tests, 17 architecture tests and 13 focused offline
closure discovery tests passed. Actual PostgreSQL/Flutter/installed application
acceptance remains pending on the new exact hosted commit. No C1 point awarded
for any of these seven candidates until the full gate and evidence review.


### iMail explicit configuration collision and independent restored restart (C7 candidate)

A direct, connection-free reproduction on the previous version accepted an
iMail database URI whose database name matched the explicitly configured
Accounting database. The existing platform comparison already refuses
matching database names even if connection labels differ. Apply the same
rule to the actual Accounting configuration contract before constructing
any provider/resource; do not scan arbitrary unrelated environment or
change valid separate product settings. The normal local iMail config
loader remains mandatory and never falls back to either sibling or host.
The actual existing native persistence fixture now loads the isolated
target through that same configuration loader, checks rejection before
provider construction, recreates a distinct connection pool without
startup seeding, and verifies exact restored owner, other tenant and queue
IDs plus scoped queue read/denial. Existing PostgreSQL schema ownership,
migration prerequisites, APIs and provider contracts remain unchanged.

Three actual connection-free configuration assertions and syntax passed
in the local environment. Hosted full composition, persistence and prior
regressions are required on the successor SHA. No C7 point or real-provider
acceptance is awarded from these local checks. No production connection,
credential, record, communication or migration.

### Installed operator and iMail restart gate corrections (2 January 2027)

Draft exact head `f6982bf44dab486c559337a831ca095bf85da0c6`
(Product architecture run 53225667711) has two diagnosed regressions. The
Customer Operations installed runtime job 164827138257 reached its deliberate
synthetic transaction failure, returned the required HTTP 500 and verified
the unchanged database, but its immediate independent receipt GET hit a
connection reset after Uvicorn closed the preceding failed request's socket.
The fixture now makes each actual HTTP request on a fresh connection, with
no automatic retry of any read or write. The exact status, rollback, denied
receipt, concurrent/replay and restoration assertions remain. A real local
six-request HTTP regression fails against the former pooling policy (4
distinct connections instead of 6), passes with the repair, and records
exactly three writes and three reads, retaining HTTP 500 and 404 responses. The
boundary runner now explicitly installs the same pinned HTTPX 0.28.1
dependency already used by the offline runtime; no workflow trigger or
job definition changes.

The iMail persistence job 164827138099 did preserve all three restored IDs
but the new restart assertion used the hosted/default stream for a job owned
by a connected account. The established scope contract correctly returned
no row. The restart test now requires a positive exact connected-account
ID, mailbox ID and attachment metadata, and denies the hosted stream,
same-tenant peer, other tenant and foreign connected-account binding.
The production scope rules, migration and schema are unchanged.

Seven newly integrated installed operator packages completed their own
actual hosted offline closure jobs (Business Documents, Operations, Domains,
Security, Mail Operations, Hardware and Identity). Their checkout
`8fe12b421cbf0ccaa1012d13defc8191c81bb4df` has the exact draft tree
`bd8fee93fe2c4d79f05cecd5b0712ce7bcab4845`; all copied fixture blob IDs
and child/parent manifests match. Preserve this as partial evidence, not
full acceptance: neither those seven prospective C1 points nor iMail C7
may be counted until the required entire successor gate passes and the
rubric is reviewed. The matrix remains 1817/2240, and 409 points remain
to the individual 159/160 thresholds. Local lightweight tests: 188
independence, 17 architecture, 224 gap entries verified, with the actual
PostgreSQL and compiled tests to be rerun on the successor revision.
No workflow changes, live services, production action or score inflation.


### Exact fd62c2e sealed operator acceptance and configuration repair review

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53227764490) passed on exact [fd62c2e](https://github.com/ithute-stak/ithute/commit/fd62c2e4683b7d2d72a93136c544c80d0ab3a774). The hosted checkout a3ed088bca1d8d0a6a96eb15788e1f9f28675a69 has that exact parent and identical tree e36b086e7b258eefd58a8d65a62b7950f7daae02. The eleven installed actual numeric-loopback operator capsules completed; verified all child/parent product, optional profile, exact selected workflow, installed first-party package inventory, zero external-provider count and source Git blob lists against this tree, and recomputed all 11 fixture manifest SHA-256s. The standalone native/compiled and normal installation checks also passed.

- Business Documents: [standalone job 164833842053](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842053), reviewed delivery with exact receipt plus complete encrypted document and authority restore in two Security profiles; explicitly product-owned document-engine wheel. C1 8→9, 128→129/160. Fixture manifest SHA-256 `e6faa166a17c117fe6b97e37397f836d0553fbe4ba53fa6a53afc6a820cbcc7e`.
- Domains: [standalone job 164833842088](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842088), manual order and certificate review/recovery with both Security states; local simulated registrar/DNS only. C1 8→9, 128→129/160. Fixture manifest SHA-256 `092c6a6d5adf86e6c297711ea5f5be5dc9f9bd79863051423b0234a5de0add3b`.
- Mail Operations: [standalone job 164833842073](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842073), local mailbox desired state review and exact restricted restored receipts in two Security profiles; transport disconnected. C1 8→9, 128→129/160. Fixture manifest SHA-256 `a4f6ac8bd7ab79f8eaa709ea35967e216d33ffc28df453d95b68449234c3d88b`.
- Hardware: [standalone job 164833842069](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842069), local reviewed device registration and restored receipt without central service; no device commands (plain installed profile; prior native secured regression retained). C1 8→9, 128→129/160. Fixture manifest SHA-256 `6ba93dfb043e8fe2b0ac02f671be7e2c8c091dab4d300330b46576a49967b573`.
- Identity: [standalone job 164833842057](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842057), local registration/recovery, restored account boundaries and scoped withdrawal in both Security profiles with no actual issuer. C1 8→9, 129→130/160. Fixture manifest SHA-256 `60ca6d0ff8b39b69ea2c6f7c955235527623975fa342e03d10a8effb27d4d032`.
- Security: [standalone job 164833842066](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842066), scoped local role decision, one-winner rollback/receipt and extension-disabled denial; both profiles. C1 8→9, 129→130/160. Fixture manifest SHA-256 `870981b9a56f3a481d55cb1b07a5ad01c2c7acfdcdefc6104719f09812ab203b`.
- Operations: [standalone job 164833842059](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842059), local inventory and threshold review, receipt recovery in both Security profiles; no remote execution. C1 8→9, 128→129/160. Fixture manifest SHA-256 `2fe98d4af27e9b51f13cecf9445ad5fc42ba0c80ac54893ab90b16769e2449c4`.

These seven newly reviewed installed product-only workflows finish the C1 8-to-9 local architecture acceptance for the remaining products, supplementing the existing native and compiled operator evidence. Exactly seven cells increase by one; aggregate 1817→1824/2240, remaining individual threshold gap 409→402. All fourteen C1 scores are now 9, not 10: actual independent customer operations and accepted ownership/dependency evidence remain external. No other scores are changed.

Customer Operations [164833842029](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842029) passed the repaired real installed HTTP rollback/read-after-failure workflow without retry, and iMail persistence [164833841905](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833841905) passed the exact restored connected-account scope and all other named main steps. The iMail C7 collision/restart evidence is verified but the explicit enabled/disabled optional composition across recreated configurations is included in the next acceptance package rather than awarding a point early. Business Documents [native/Chrome 164833842053](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842053) passed 37 native and 37 Chrome widget cases, build and installed workflow. [Compiled frontend 164833352900](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833352900) passed exact visible DOM and AX label 2 × Parcel (not 1 × Parcel), synthetic committed 503 then read-only GET 200 receipt and retained scope/reconciliation/sign-out. Both original Business Documents red gates are resolved on this revision.

One installed pass represents 356/461 successful named API regressions with 105 explicit service-dependent skips (Accounting 71, iMail 34); the separate Accounting actual disposable PostgreSQL gate passed 127/127 and iMail actual persistence/independent service gates passed. The skip count is not zero and repeated installed passes are not new distinct cases. Host backend 1,168 passed, 3 warnings. Boundary: 17 architecture, 188 lightweight independence, 14 offline-closure and other focused suites passed; frontend shared 18 native and 117 Chrome widget cases, plus compiled product workflows. Preserve conditional matrix steps and other skip/warning evidence; no live provider, commercial, physical-accessibility, historical-source approval, production-volume or independent operator acceptance is implied.

### Explicit isolated configuration acceptance package (C7, pending actual gate)

The next acceptance package tests configuration against the actual installed
product and its independently configured stores, not merely parsed
environment values. Eleven standard standalone app capsules load local
settings, explicitly bind optional simulated providers, reject mismatched and
missing providers and foreign login databases, refuse ambient compatibility
files only when explicitly opted out, retain default and explicit-adapter
compatibility, require separate ticket provisioning, exercise exact configured
invitation/session lifetimes, deny replay and cross-tenant account redemption,
restart a new app with the same configuration, then revoke the original
session. The original native/compiled workflow and its exact reconciliation,
permission and entitlement checks still execute using explicitly loaded
settings. No account or schema is auto-created on application startup.

Accounting's existing restricted restored manual journal workflow now uses
the product's actual configuration loader before source/restore, with only
generated catalog/access metadata in the ephemeral work directory and
same-database collision refusal. Office has opt-in explicit storage settings
for the existing encrypted V1/V2 store and actual source, restricted native
migration and restored runtime; empty and mixed schemas are refused without
changes. The pinned V1 source files and existing host embedding remain
unchanged. iMail's verified collision/restart gate retains its connected-account scope and exact attachment and ownership assertions. A new explicit factory configuration test repeats setup with a simulated read-only Office adapter disabled, enabled, then disabled, checks an exact configured core response and optional route absence/presence, and requires balanced lifecycle closure and zero event dispatch. This checks configuration only, not live Office/transport interoperability.

Local evidence comprises 189 lightweight independence tests, 17 architecture
tests, the 224-cell register, three Office connection-free settings tests,
actual Accounting pure catalog and access parser exercise with synthetic
inputs and exact patch replay; the new iMail composition test also passed locally using the actual configuration, factory, MailBackend, lifecycle and route implementation (unrelated standalone runtime import omitted from the focused harness because Redis/email-validator are unavailable); local PostgreSQL, SQLAlchemy, Flutter and
working Chromium were unavailable. These are not proof of native PostgreSQL,
compiled, provider or operator acceptance. Verify every actual child and
parent fixture manifest and full gate on the publication SHA before reviewing
C7, and do not change historic earned points until a supported criterion
review. No production data, provider dispatch, live infrastructure, migration
or deployment.

### Explicit configuration gate correction (2 January 2027)

Exact draft `61eb82c28b4d41f967e5940f976b596ec057fa71`, architecture
run `53232065778`, boundaries job `164847213672`, passed its 17
architecture unit tests and Dart analysis but failed the existing Python
ownership policy: Office configuration imported SQLAlchemy outside
`ithute_office/cloud`. Move the identical Office-only schema validation
and connection lifecycle to a new cloud persistence adapter; the public
settings entry point delegates to it only on explicit open. Preserve
the pinned V1 database and store sources, existing V1/V2 schema checks,
encryption requirements, failure closure and no-startup-mutation contract.
Do not relax the architecture policy. Local exact `python_errors` checks
pass on both changed source modules and Python syntax passes. The pinned
database source SHA-256 remains
`bc3cc79ab978e9b8d2413513aae8be901721671560ec1d373f90d13ff8409dea`.
Rerun the full exact-SHA hosted matrix, including configured rejection,
restored database and installed capsule evidence, before considering C7.
No new scores awarded; all 224 cells remain as previously reviewed.


### Exact 150d6a4 configuration criterion acceptance (2 January 2027)

All sixteen pull-request workflows and twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53232746611) passed on exact [150d6a4](https://github.com/ithute-stak/ithute/commit/150d6a4245237619107178090a78df8d606a0c10). The hosted checkout ce7041d7943dfaabcfddb93a3092b03dac55ef41 has that exact draft parent and identical tree 51fca9f2f9b87d3bbfd37cfdd6e64c0614a90b4d. The prior 61eb82c boundary failure was corrected without changing the dependency policy, V1 sources or schema/recovery assertions. The newly reviewed criterion is configuration (C7), not live provider acceptance.

Eleven installed actual local-HTTP product-specific capsules passed all explicit configuration assertions: clean product namespace, refusal of host defaults and foreign database, disabled/missing provider checks, default legacy compatibility and strict opt-out, no implicit schema provision, exact 120-second session/240-second ticket lifetimes, registration/replay/restart/logout. Exact native/compiled core operator regressions remain intact. All eleven child/parent manifest SHA-256s and fixture Git blobs were reconciled against the exact tested tree. No external dispatch.

- iMail: C7 8→9, 134→135/160; explicit service settings and database separation, configured restored/restarted mailbox and connected-account scope, optional simulated Office adapter disabled/enabled/disabled with balanced lifecycle and zero dispatch; [job 164849873472](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873472), [job 164849873457](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873457).
- Office: C7 8→9, 133→134/160; explicit encryption and dedicated V1/V2 store, empty/mixed/foreign schema refusal with unchanged contents, exact both-mode restored operations and preserved pinned V1 history; [job 164849873499](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873499), [job 164849873457](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873457).
- Accounting: C7 8→9, 135→136/160; product-specific TOML catalog/authority settings, isolated source and restored restricted runtime, same-database collision refusal, exact compiled manual journal and local auth evidence; [job 164849873496](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873496), [job 164849407029](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849407029).
- Business Documents: C7 8→9, 129→130/160; [standalone 164849873502](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873502), configured capsule SHA-256 `1bf64a7c59dfb2b18e2d0822a7dfd0ac9723a82d02dd3d070012e27f84b66d56`.
- Billing: C7 8→9, 130→131/160; [standalone 164849873447](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873447), configured capsule SHA-256 `06b8c661c3ab4f591ce4238719950d482740584314b875ab1f6d2924c97e4c99`.
- Hosting: C7 8→9, 129→130/160; [standalone 164849873504](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873504), configured capsule SHA-256 `8395434f816be8731da591cfa5d8dba9d89a3c0735512a53796df83fb197812d`.
- Domains: C7 8→9, 129→130/160; [standalone 164849873401](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873401), configured capsule SHA-256 `67a9d82963e0abfdc34ebb157633707669694f0e5fe295bbf56646258ddcd43f`.
- Mail Operations: C7 8→9, 129→130/160; [standalone 164849873464](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873464), configured capsule SHA-256 `fb7bd43212075336c6044f27968add616dfc49848b73e2cae1b917e72be211fd`.
- Hardware: C7 8→9, 129→130/160; [standalone 164849873584](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873584), configured capsule SHA-256 `b12410cde994b2f8e4b529cb903aa1e4cca1a5d8a2cbdbecd13f77ce23f7c977`.
- Customer Operations: C7 8→9, 129→130/160; [standalone 164849873432](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873432), configured capsule SHA-256 `861ccca113b1d86f2613f897904322da9332fe3cc76a2d1549a3ca7c415668f1`.
- Developer: C7 8→9, 129→130/160; [standalone 164849873547](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873547), configured capsule SHA-256 `2f9f63ac8b696810954849f7cb401626586d0174d46cd74028b3fedcbe58556e`.
- Identity: C7 8→9, 130→131/160; [standalone 164849873535](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873535), configured capsule SHA-256 `7693c2640588800e9bbbe4fc65b9a78ad01e78bd304a18e58b710ca1604c0de9`.
- Security: C7 8→9, 130→131/160; [standalone 164849873467](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873467), configured capsule SHA-256 `ea4f9f2046c21450c74d56fe65ea899b8f6927b54dca781db7586e9a06d48ce4`.
- Operations: C7 8→9, 129→130/160; [standalone 164849873520](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873520), configured capsule SHA-256 `f6a99941a01a6f92ce69d24c4af5a3ebc2450d0560ef7347050002e18ec5d3e8`.

Exactly fourteen cells rise by one: total 1824→1838/2240; sum of per-product gaps to 159 falls 402→388. All 14 configuration cells are now 9. C7 10 still requires actual operator-approved provider/transport and independent configuration acceptance. No other cells or criteria changed. Installed API regression pass: 360/465 successful with 105 explicit service-dependent skips. Accounting actual disposable PostgreSQL and iMail actual persistence regressions are separate; do not count installed skips as live proof. Hosted backend 1,168 passed with 3 warnings; preserve all conditional skips and named job logs. No live/provider/commercial/physical-accessibility or historical-production acceptance inferred.

### Customer Operations support conversation acceptance candidate

The additive standalone requester/assigned licensed staff workflow provides public discussion paging, explicit reply/resolve/reopen, exact local message and audit transaction, stale and duplicate detection, immutable historical receipt and recovery after unavailable reply; legacy routes and schema unchanged. No provider dispatch. Local actual source policy and syntax, four identity contract tests, six invalid Pydantic model cases, 193 lightweight independence and 17 architecture tests passed, and the workflow adds only one disposable acceptance step without changing the existing jobs/triggers/permissions/checks. Four Flutter widget cases and the restricted PostgreSQL (Security disabled/enabled) and compiled Chromium exact review/503/fresh receipt tests are included but cannot be executed in this local toolchain. All require actual hosted testing on the publication SHA; do not award C5/C6/C8 before review. Onboarding/trial acceptance and external operator evidence remain separate.


### Customer conversation Dart parser gate correction (2 January 2027)

Exact [c2d5ff0](https://github.com/ithute-stak/ithute/commit/c2d5ff0420b018e41b431c5aaa43d6b1ef9455ae)
[architecture run 53238473825 / boundaries job 164867934259](https://github.com/ithute-stak/ithute/actions/runs/53238473825/job/164867934259)
passed 17 Python architecture tests and analyzed the Dart checker, then
the actual Dart analyzer reported EXPECTED_TOKEN and MISSING_IDENTIFIER
at 125:56 of the newly added conversation widget: the ternary condition
contained a nullable index expression as its true branch. Express the
same prior-map guard explicitly (older and prior non-null), then index
the promoted map; preserve the exact offset, page validation, review,
receipt and all test assertions. No architecture check changes or skips.
Full standalone/compiled acceptance remains pending; all 224 scores
stay at the reviewed 1838/2240 (388 points to individual 159 targets).


### Customer Operations exact receipt accessibility correction (2 January)

The exact `9118692b4f39b7bfc46f91732041b51ed97caf84` Product architecture
[standalone Customer Operations job 164870609363](https://github.com/ithute-stak/ithute/actions/runs/53239116000/job/164870609363)
passed Flutter analysis, native and Chrome conversation widgets and the
restricted restored PostgreSQL lifecycle in both Security profiles (52-message
paging, reply/resolve/reopen, rollback, replay, concurrency and full reconciliation).
The actual compiled narrow Chromium entered and reviewed the exact action,
submitted the exact payload once, received the committed synthetic 503 and
read back the exact receipt by GET 200. The visible/accessibility-tree checks
passed all six other receipt labels, but the plain selectable audit reference
was unlabeled in the rendered semantics. The audit ID is present in the real
receipt, not absent from the data. Apply the already proven selectable action
reference's explicit semantic boundary also to the audit reference; retain
selectable text, exact data, all browser checks and both fresh and in-session
read-only receipt assertions. Native and Chrome widgets now independently
require the full audit label and selectable text. Exact hosted retest pending;
no readiness points for the new lifecycle until its full gate passes. No
production data, provider dispatch, merge, release or deployment.


### Exact Customer Operations conversation acceptance — criterion review (2 January 2027)

The exact draft [81c574f](https://github.com/ithute-stak/ithute/commit/81c574f881db79e4254da64345183ad728f0c3bf)
passed all 16 workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53240336360).
The actual runner checkout `6f79f571af30d9713b8230a637312a072a415272` has that
draft as second parent and identical tree `73a80ad8789db438d278de03312cdf8c681b1c4f`.
Both original Business Documents regressions passed: [standalone 164874503472](https://github.com/ithute-stak/ithute/actions/runs/53240336360/job/164874503472)
with 15 backend, 37 native and 37 Chrome widget cases; [frontend 164873880427](https://github.com/ithute-stak/ithute/actions/runs/53240336360/job/164873880427)
confirmed the real DOM and AX exact 2 × Parcel (not 1), committed unavailable reply and read-only receipt.
[Customer Operations standalone 164874503498](https://github.com/ithute-stak/ithute/actions/runs/53240336360/job/164874503498)
passed 23/23 backend and installed regressions, 27/27 native and 27/27 Chrome
widgets, four conversation identity contract tests and both restricted restored
PostgreSQL profiles (Security off/on): 52-message paging, exact reply/resolve/reopen,
rollback, replay, concurrent stale review, licence/tenant/actor restriction and
whole-store reconciliation. Actual compiled Chromium (Security off) passed
the exact accessible review including both references, one committed synthetic
503, GET-only receipt, fresh sign-in, sign-out and whole-store reconciliation.
The previous exact audit-label failure remains recorded above.

Under unchanged criterion 5, the standalone native Customer Operations API
is now substantial (9): it combines existing scoped applications and
separate decisions, profile, support creation and assignment, notifications
and incidents with the newly verified complete public support conversation
lifecycle including paged history, transitions, transactional review/replay
and immutable exact recovery. It no longer offers merely scoped individual
support operations. C5 **8→9**, Customer Operations **130→131/160**.
C6 remains 8 (substantial editor, not a full independently accepted application);
C8 remains 8 (broader onboarding/profile/trial follow-through, attachments
and real support/operator acceptance not established). All other 223 cells,
rubric, weights and 152/159 gates are unchanged. Aggregate **1838→1839/2240**,
387 points remain to the individual 159 targets. Installed regressions
360/465 passed with 105 explicit service-dependent skips (71 Accounting,
34 iMail); separate Accounting native 127/127 and iMail persistence gates
passed. Host backend 1168 passed with three warnings. Conditional
product-matrix steps are intentionally inapplicable, not waived tests.
This is synthetic isolated operation, not live customer, commercial,
provider, historical source or physical accessibility acceptance.

### Offline prior-version rollback and priced quotation acceptance candidate

Following the exact `81c574f881db79e4254da64345183ad728f0c3bf` draft checkpoint,
prepare two coherent acceptance packages. The fourteen-product offline
package builds a second exact previously verified checkout at `d5c7b5f`,
validates version-specific first-party source bytes, complete offline wheel
closure, independent installations, exact local runtime/compiled assets and
four checked version selections. A local two-real-wheel fixture tests switching
without reinstall, rejected changed archives or extracted files, immutable
reviewed identity, stale CAS, concurrency and failed selected artifact recovery.
All rollback proof is disposable and unpublished; independent release and live
cutover acceptance remain external. No C11 increase is assigned preemptively.

Business Documents gains a complete priced quotation workflow rather than a
read-only editor. It preserves the original independent totals worker check
on save, confines uncertain first-revision receipt recovery to read-only
local calculation, protects exact ownership, reference, quantity, price, tax
and totals, and preserves existing routes. The restored native acceptance
extends the existing both-Security-profile delivery fixture with quote-specific
worker outage, atomic series/audit rollback, two same-request concurrent saves,
committed 503, receipt during worker outage, replay, licence and tenant denial,
and complete encrypted-table reconciliation. The compiled browser deliberately
reviews exact line/total labels, writes once, reads an exact receipt after 503,
and checks restored restricted records and sign-out. Native and Chrome widget
tests check actual exact user-visible quote review and lost-reply recovery;
all original delivery, migration and provider checks remain mandatory.

Local Python syntax, pure quote amounts and reconciliation tests and isolated
real synthetic-wheel tests pass; actual Business Documents native PostgreSQL,
Flutter/Chrome, compiled Chromium and all 14 actual prior-version artifact
rehearsals require the exact hosted gate. Review the existing 224-cell rubric
only after the full 16-workflow/20-job gate; do not award points for preparation,
mocked provider results, or a green build alone. The comparison remains
1839/2240, 387 points short of individual target scores; the preceding
Customer Operations criterion review is separate from these unscored candidates. No production data, real payment, real email,
release, deployment or migration.

### Quotation analyzer correction — exact 627b383 acceptance gate

Architecture run 53244733688 standalone Business Documents job 164888446874
passed 21 backend tests, then Flutter 3.32.8 analysis rejected two non-const
Semantics constructors in create_quotation.dart (250:40, 285:52); native,
Chrome, compiled receipt and prior-version installation steps remain unverified
on this head. Move const to the immutable Text children, preserving both
heading, focus, live-region and exact-review assertions. Re-run the entire
draft regression gate; no score is changed. Flutter/Chromium are unavailable
in the preparation environment. Prior verified 81c574f evidence remains
unchanged; no production or external action.



### Verified Business Documents priced quotation and prior-version rollback — f70f5f8

Exact draft `f70f5f8682bd858a56ac29dafc87b3fa5638e7ba`, checkout
`55b89bbb8be18d0d78e6ce589ac933671153ec6f` (same tree
`b48bf7440408b9ed3039c9efaad7b3179fc7b170`), passed all 16 workflows
and all 20 jobs in [Product architecture run 53245242005](https://github.com/ithute-stak/ithute/actions/runs/53245242005).
Both previously failing gates now independently passed, not just compilation:
[frontend-regression 164889641586](https://github.com/ithute-stak/ithute/actions/runs/53245242005/job/164889641586)
and [standalone Business Documents 164891153295](https://github.com/ithute-stak/ithute/actions/runs/53245242005/job/164891153295).
The compiled delivery review exposed exact `2 × Parcel` in DOM and AX
(the stale `1 × Parcel` was absent); the actual keyboard-reviewed submission
committed once despite synthetic 503, then matched a read-only GET and sign-out.
The compiled quotation exposed `2 × Synthetic wrapping · LSL 12.50 each`,
`Quoted total LSL 28.75` and `Tax LSL 3.75 (15.00%)`, committed one
reviewed quote (503), matched the original QTN-2026-000002 in a read-only
receipt (200), and compared restored records. Standalone analysis, 21 API
tests, 41 native and 41 Chrome widget tests passed. The complete encrypted
native restore passed both optional Security profiles, seven tables, two
deliveries and two quotations per profile, tenant/role/licence denial,
same-request races, atomic rollback, worker outage, exact receipt/replay
and audit reconciliation; original synthetic source remained unchanged.

C5 **8→9**, Business Documents **130→131/160**: the native backend now
offers substantial independent reviewed delivery and priced quotation
workflows, including totals validation, versioning, immutable archive,
PDF/report reads, durable first-save recovery and existing document
management endpoints. This closes the scoped-endpoints limitation under
the unchanged C5 rubric, not all business functionality. C6 and C8 stay
8 pending broader independent invoices, receipts, payroll and
receivables, operator acceptance and approved historical issuer mappings.
Other 223 cells unchanged. Aggregate **1839→1840/2240**; 386 points to
the individual 159 targets. Original 152 milestone and 159 gate unchanged.

All 14 unpublished current/prior installation and rollback checks
passed: 341 wheels per revision, 56 actual compiled assets and local HTTP
selection probes across the prior/current rollback sequences; 20 existing
optional Security operator profiles. Prior rollback installed tests:
244/347 passed, 103 explicit service-dependent skips (71 Accounting,
32 iMail). Current installed tests: 366/471 passed, 105 explicit
service-dependent skips (71 Accounting, 34 iMail); the separate native
Accounting and iMail persistence gates passed. Host backend 1168 passed,
three warnings. Product-inapplicable matrix steps remain visible as
conditional skips. C11 stays 8 because independently reviewed release
artifact/operator acceptance and operational cutover remain unavailable;
the rollback is unpublished and synthetic, not a release or deployment.

### Applicant onboarding and company profile acceptance package (pending)

The exact 627b383 frontend-regression job 164887966754 subsequently failed
during compilation at the same two non-const quotation Semantics constructors
already corrected on f70f5f8; it did not reach the original delivery browser
assertions. Both repaired exact-head gates and the offline previous/current
rollback acceptance must pass before scoring that package.

Complete the next Customer Operations local operator workflow: an independently
signed-in applicant reviews a company/plan request, explicitly accepts the
required prior-reviewed terms, deliberately submits one local application,
recovers the exact original submission after an unavailable reply, then
observes a separate reviewer's recorded trial request or rejection. Legacy
applications remain readable without asserting exact new-review evidence.
A licensed profile editor reviews only explicit changes, preserves existing
IDs and omitted values, handles nullable clearing, rejects stale changes
(including legacy change/revert), and recovers an exact unchanged current
receipt by reference after an unavailable response. Both paths keep the
existing application/profile and review APIs and storage shape; an actor-bound
response is also checked against the signed-in subject.

The new native restore and compiled Chromium exercises cover full local
workflow, optional Security on/off, synthetic plan outage, permissions,
licensing, product/tenant/actor denial, incomplete audit, atomic rollback,
two first-submission writers, competing profile writers, stale terms,
committed 503, read-only receipt, fresh session and sign-out; preserve complete
restored table reconciliation and the original legacy source. All prior
workflow commands, triggers and jobs remain intact. The local 209 independence
and 17 architecture tests, four new connection-free identity cases (included
in the 209), 224-cell register/checker and three quotation amount tests passed.
An initial local register test rejected an appended note in its generated
output; restored the exact generated register and reran all checks successfully.
The
actual PostgreSQL, installed and compiled browser/native/Chrome tests need
hosted CI; no points are assigned before exact evidence and full regression
review. C6/C8/C10 remain unchanged, with real human terms, provider activation,
external operator/accessibility and historical mapping evidence still open.
No production data, communications, payments, migration or deployment.

The reviewed profile client also retains the unresolved request after a transport failure,
with no replacement or reload route until a definitive 404 or 409 receipt response.
The explicit reload opens current values read-only, does not attest the previous write,
and never auto-submits. Added a narrow widget regression for this distinction;
hosted Flutter acceptance remains required.


### Native iMail installed cookie and restricted restore acceptance (pending)

The current fourteen-product unpublished rollback gate proves the native
iMail wheel and compiled runtime install, but no iMail native operator
workflow ran in its sealed current kit. Do not count the 34 service-dependent
installed skips as native PostgreSQL evidence. Extend the current candidate
only, preserving the exact previously verified d5c7b5f artifact scope, all
existing installed/native/full regression steps and the 224-point matrix.

Build a wheel-only iMail capsule from exact reviewed fixture blobs, allowing
only the declared iMail and document-engine distributions, no shared login
authority or sibling application. Keep the PostgreSQL extra explicitly
test-only, separate from the base runtime graph. Run the existing hosted
session, signature, rich body, exact 64 KiB attachment and same-UID archive
exercise over actual certificate-verified ephemeral HTTPS, so real Secure,
HttpOnly and SameSite cookie traffic is checked, not merely a TestClient
scheme. Four private synthetic mailboxes, 257 archive messages each, and all
64 unique attachments are compared. Actual private Redis, simulated IMAP,
401/403 scope and origin denials, provider and Redis outage, readback and
sign-out remain mandatory. No actual outbound mail, network provider,
live credential, or shared login module is used.

In the same installed-only native runner, measure two signature writers
against two simultaneous independent mailbox readers, 24 barrier rounds
per forward/reverse order: 48 exact mutation/readback pairs and 384 checked
private signature/body/attachment/page reads per order. Use the unchanged
2000 ms all-samples and 512 MiB Python peak RSS fixture bounds, report
median/p95/max, exact counts and any unexpected error; compare all four
final signature values, including unchanged reader mailboxes. These
measurements are synthetic local workload evidence, not production
capacity or provider acceptance. Preserve the prior serial/parallel reads
and provider outage/recovery assertions, and separately run the existing
complete native restricted SQL recovery (four mailboxes, 96 queued jobs,
complete modeled tables, both reconciliation orders, quarantined partial
copy, exact replay, rollback and attachment bytes; zero dispatch).
The PostgreSQL restore uses its own disposable cluster and role grants,
not a supplied or service URL. No historical ownership or real transport
acceptance is claimed.

The preparation environment lacks Redis, PostgreSQL and the native
iMail dependencies and cannot perform the full product exercise.
Real synthetic TLS fixture tests verify trusted ephemeral HTTPS, rejection
of an untrusted certificate, Secure/HttpOnly/SameSite cookies, independent
client sessions, sign-out and the sealed numeric-loopback guard with
non-loopback lookup refusal. The full installed product workload is
mandatory in hosted standalone iMail CI; verify both exact-SHA full
regression gates and timing/restore evidence before reviewing C9/C13.
C11 still requires independent release/operator acceptance; no point is
awarded from this preparation.

Extend the installed-only exercise to the two other native products whose
previous wheel closure had no operator profiles. Office uses the existing
full encrypted document/revision recovery exercise over real loopback HTTP,
in local and optional Security modes, preserving owner, encrypted content,
lost-response replay, races, migrations and restricted restored tables.
Accounting uses the existing reviewed manual journal, decision, statement
and restricted runtime recovery exercise over real loopback HTTP in both
Security modes. The original compiled-browser and native tests remain.
All three now require their actual installed operator workload, not just
application/asset/version probes. Office and Accounting explicitly add
the shared authority and its optional Security dependencies as test-only
wheels; the base runtime dependency closure must exclude that authority,
and the prior rollback package remains unchanged. The capsule verifies
exact staged first-party wheel sets, actual installed versions, physical
isolation of fixture sources, and audited loopback-only networking.
These tests remain synthetic, disposable, and do not submit real money,
messages, provider actions or production records. Current hosted
wheel-only acceptance and the existing full regressions must pass before
reviewing any additional C9/C13 or related points; none awarded here.

### Developer reviewed disabled webhook acceptance candidate (unscored)

This additive standalone local metadata and exact receipt workflow is a candidate for C5/C6/C8 and related security/integration review. Native API tests, actual restricted PostgreSQL in both Security profiles and real compiled browser acceptance (including exact accessible fields, one committed unavailable reply and fresh receipt) remain required on the exact published SHA. Pure contract and syntax checks alone earn no points. No production connection, webhook dispatch, key issuance or approved live commercial/operator evidence.

### Customer Operations analyzer repair checkpoint

On exact draft `e8d4aaca424d725bd8a6dd1bf7c7a30190955634`,
[architecture run 53248792761](https://github.com/ithute-stak/ithute/actions/runs/53248792761)
ended 15/16 workflows and 19/20 jobs successful, including frontend-regression,
Business Documents standalone and iMail persistence. [Customer standalone job
164901605774](https://github.com/ithute-stak/ithute/actions/runs/53248792761/job/164901605774)
passed 28 native backend cases, then failed eight `equal_keys_in_const_map`
analyzer diagnostics in the two synthetic application/profile fixture maps.
Required widget/build, native application/profile acceptance, compiled Chromium
and offline closure after the failure did not run. The exact two-path fast-forward
repair `9eaced86f99b847009904f364244b8a1780dda6e` changes only the map construction
to explicit copies and overlays; no expected values, checks, workflows or
scoring criteria are removed. Full hosted exact-head checks are required before
this integrated candidate can be published. Local integrated 215 independence
and 17 architecture cases passed, all 224 next-step entries checked; strict
159 gate remains correctly unmet. No new readiness points or production action.

The wire contract names the underlying client product `requested_product`, not the standalone issuer discriminator; an additive shared session contract test verifies the exact preview/save/receipt routes, unchanged tenant and issuer rejection, and scope expiry. Existing shared implementation is untouched.


### Customer Operations exact compiled review repair (90017f0)

Exact `9eaced86f99b847009904f364244b8a1780dda6e`
[Product architecture 53251815329](https://github.com/ithute-stak/ithute/actions/runs/53251815329)
completed 15/16 workflows successful and 19/20 architecture jobs successful.
The original Business Documents standalone job 164911257983 and
frontend-regression job 164910599546 both passed; iMail persistence and
Identity standalone also passed. The sole failed job was Customer
Operations 164911257947: analyzer, native widget tests, web build, Chrome
operator widgets, the previous support/conversation scenarios and both
native onboarding Security modes succeeded. The new compiled applicant
review exposed the exact company, plan and accepted terms but failed to
expose the exact review heading before the application POST. This failure
is not evidence of a completed browser workflow. The later profile
browser and installed closure steps were not executed.

Exact fast-forward correction `90017f07a623f32b20d124f2ed32fe0d821d844b`
provides explicit accessible text and independent header containers for the
real application/profile review and receipt headings, and four exact native
semantic assertions. It preserves every existing reviewed field, keyboard
and persisted-receipt assertion; no browser timeout, workflow trigger or
permission changed. All 35 workflow blobs and 2683 other leaves were
verified unchanged on publication and exact draft/ref readback. The
required architecture run is 53256672829. Until all 16 workflows and
20 architecture jobs are verified on that exact SHA, do not award Customer
points or publish the following combined package. Continue to distinguish
simulated local trial request/decision, actual trial activation, and
independent commercial/operator evidence.

Developer's wheel-only acceptance now additionally requires the exact
disabled webhook restore/receipt fixture in both optional Security
profiles. Preserve the prior applicant and client-stage cases, exact
fixture seal, runtime-only probe, previous-revision rollback and existing
compiled browser gate. The isolation check must reject the new fixture
from every other product capsule. Actual hosted verification pending;
no readiness point from dispatch metadata tests or simulation alone.


### Exact Customer acceptance gate recovery — 2 January

The older pending check named above is superseded by a newer exact draft
revision, not waived. Revisions `90017f07a623f32b20d124f2ed32fe0d821d844b`
and `ddcad7def0ef6809f119ceecf0d16e6be91555be` each finished 15/16
workflows and 19/20 architecture jobs; the only failing job was Customer
Operations (164926552669 and 164934316773 respectively). Both Business
Documents jobs, full frontend regression and persistence passed. On the
first revision actual compiled applicant exact company, plan, terms and
review heading, one committed synthetic 503 and read-only receipt passed;
the reviewer failed on three exact accessible values before the decision
POST. The next revision made reviewer company, plan, submitted date and
trial duration independently exposed exact real semantics, preserving
the visible text and selectable applicant. Exact native/Chrome tests,
analysis, web build and both Security native onboarding/profile modes
passed. The compiled applicant reached the exact review and POST 503;
then a transient locator detachment between wait-for-visible and
bounding-box lookup failed before receipt GET. The real diagnostic
showed the exact unconfirmed warning in both visible rendered DOM and
actual AX. This is not complete browser acceptance.

Revision `3fc9a144560e9a0d5815a4d06b36c2189ea20681`
[Product architecture 53262161596](https://github.com/ithute-stak/ithute/actions/runs/53262161596)
re-resolves the exact anchor on rendered frames, requires two consecutive
positive identical boxes, and refuses disappearance or movement after a
bounded six observations. Reference lookup uses the same stability
contract. No timeout extension, changed selector, synthetic DOM mutation,
skipped test or weakened visible exact label, payload, receipt, restore,
isolation or sign-out assertion. Four existing reference tests and three
new test-mechanics regressions passed locally; those unit tests do not
substitute for actual compiled Chromium. The new exact full 16/20 gate is
required before integrated publication and score review. Both prior
Customer jobs did not reach later compiled profile and installed closure
steps; Starlette/TestClient and Pydantic warnings and Node.js 20 action
deprecation remain visible in hosted logs. No score changed for these
repairs, no production actions.

The installed-only operator package now also seals and executes Customer's
complete reviewed conversation and applicant/profile workflows in both
optional Security modes, retaining the existing request and claim cases.
The native fixture defaults remain the existing TestClient; the capsule
explicitly injects actual loopback HTTP using the existing isolated fresh
connection factory, without changing assertions or compiled browser
execution. Its exact per-product manifest excludes these two fixtures
from every other product and excludes the browser-only modules from the
Customer capsule. The new installed HTTP acceptance requires the entire established
restricted restored stores, concurrent submit/profile review, stale and
legacy behavior, synthetic provider outage, independent reviewer,
licence/actor/product/tenant denial, exact receipt, rollback, replay and
original-source reconciliation; evidence from the new installed tests is
pending, not claimed. Trial request remains local and never activates
an entitlement. Independent historical source mappings, operator/provider
and manual accessibility review remain outside the current scope.

The integrated rebase passed 218 connection-free independence unit/fixture
checks across the same 48 modules (211 then the seven Accounting
delta tests in the initially misparsed discovery pattern), 17 architecture
checks, the 224-entry register and the actual strict checker refusal of
all 14 below 159. The first direct-file register invocation had an import
error; the documented module invocation passed. The 15 focused offline
closure tests include exact seal/dispatch checks for the new Customer
fixtures. Local PostgreSQL, Redis service dependencies, actual Flutter
and Chromium are unavailable, so the installed product and full hosted
regressions remain mandatory. No criterion point assigned from these
local tests.


#### Exact-head correction and publication gate (2 January, 09:08 Maseru)

The separate shared review anchor repair 3fc9a144560e9a0d5815a4d06b36c2189ea20681
advanced exact Chromium Customer applicant and profile acceptance through
the exact pending/approval and before/after review labels, committed 503,
read-only receipt, fresh session and sign-out. Its Customer job
164944189047 in architecture run 53262161596 then failed the unchanged
offline-font gate (fonts.gstatic.com requested). Both original Business
Documents jobs are green: frontend-regression 164943431690 (including
delivery and quotation receipt browser checks) and standalone
164944188985 (analysis, build, native and Chrome operator tests).
Exactly 15 other workflows and 18 architecture jobs green, one failed
and persistence 164944188936 still running at the 09:08 observation;
all terminal outcomes must be retained.

The separate focused repair 856f95de32b26bc10bb4ccc3264ccd4cf7bdc4e2 uses
explicit from/to wording for the old/new values; each of the four exact
bundled Roboto faces lacks the former U+2192 and contains the new fixture
label glyphs. Exact text and accessible label, payload, one-write and
receipt checks and the external font gate are preserved. Actual compiled
proof and full exact 16-workflow / 20-job baseline are required before
this combined acceptance batch can be published. Both branch and draft
PR read back the repair SHA; 35 workflow files unchanged, no release or
production action. The combined 30 paths have no overlaps with the
repair; all 22 existing and eight absent paths match that exact tree.
No new criterion point is supported yet.


### Exact 856f95d baseline acceptance and criterion review (2 January 2027)

The draft `856f95de32b26bc10bb4ccc3264ccd4cf7bdc4e2` passed all 16 workflows
and all 20 jobs of [Product architecture 53264248736](https://github.com/ithute-stak/ithute/actions/runs/53264248736).
The hosted checkout `5dc3bbce69927e9d8ed1ce37885016ffc60c2dcf` is a
synthetic PR merge whose tree `72a72fee0ba75dd5eeb97a6333571da312dad038`
equals the draft head tree; both parents were verified. The preceding
3fc9a14 terminal result was 15/16 workflows and 19/20 jobs, Customer
164944189047 failed the external font guard, persistence 164944188936
passed. No prior failure is erased.

[Customer standalone 164950672780](https://github.com/ithute-stak/ithute/actions/runs/53264248736/job/164950672780)
passed native API (28) and Flutter native/Chrome profile and application
regressions, restricted PostgreSQL optional Security off/on request and
conversation lifecycle (52-message paging, reply/resolve/reopen, exact
fresh receipts, stale review, replay, concurrent writers and rollback),
applicant review and independent trial decision, profile previous/new
values, exact current read-only receipt, fresh-session sign-out and
whole-store/original source reconciliation. Real compiled Chromium used
only the four bundled Roboto faces, no blocked external font hosts; it
displayed exact City: from Maseru to Hlotse, committed the exact POST
despite the synthetic 503, and reopened the exact read-only receipt.
It retained original profile fields, rejected mismatched scope,
stale/unconfirmed changes, and never activated a trial or sent a real
message. 28 current installed backend cases, zero skips, and 14 prior
installed cases, zero skips; existing installed support request/claim
profiles ran real loopback. The new installed conversation/onboarding
coverage in the combined batch is still pending hosted execution.

Both original Business Documents gates passed at exact head:
[frontend-regression 164949979209](https://github.com/ithute-stak/ithute/actions/runs/53264248736/job/164949979209)
(delivery and quotation exact review/receipt) and [standalone
164950672807](https://github.com/ithute-stak/ithute/actions/runs/53264248736/job/164950672807)
(native and Chrome tests, analysis, build and encrypted restore).
All 14 current and prior unpublished offline installation/rollback checks
passed. Current installed backend: 371/476 cases passed, 105 explicit service-dependent
skips (71 Accounting, 34 iMail). Prior: 244/347 passed, 103 explicit
skips (71 Accounting, 32 iMail); separate native restoration jobs passed.
The host backend passed 1168 cases with three warnings. Matrix-inapplicable
steps stayed skipped, not counted as tests or evidence.

Rubric review of the completed exact Customer acceptance package:
C6 Frontend **8→9**: the product's standalone compiled application covers
the applicant, independent staff decision, licensed profile editor,
requester/assigned staff conversation and claim with deliberate
review, correction, recovered errors and stored readback, not simply
the previous focused editor. C8 Business functionality **8→9**: the broad
local customer lifecycle joins application/approval and safe local
trial request, profile ownership and full reviewed support conversation
with persisted audit/receipts, scope and transaction tests. These are
product-owned local workflows; not live commercial, provider or human
acceptance. C10 remains 6 (actual entitlement activation, plan changes
and full simulated onboarding/billing lifecycle acceptance still open);
C9, C14 and C15 remain unchanged pending broader integration,
independent accessibility and complete installed operator coverage.
Only these two reviewed cells change: Customer **131→133/160**,
aggregate **1840→1842/2240**; 384 points to individual thresholds.
The original 152 milestone, 159 gate and all other 222 criteria
remain as before. No points are awarded for the new combined code
before its own exact hosted regression and evidence review.
No production actions, release, migration or deployment.

### Exact 34d4527 integrated operator acceptance and next closure package (2 January 2027)

The exact draft `34d452723d9d29852c553b537e9d70d9301242e6` passed all
16 workflows and all 20 jobs of [Product architecture 53270090350](https://github.com/ithute-stak/ithute/actions/runs/53270090350).
The hosted synthetic PR merge `482a68ed9457485036f08cdecdcd6582923bea34`
has tree `56f9470974f015345c289c2157be76b69b5ea9a8`, identical to the
draft, with parents `d78b7c766800af99b099c27d7991cecadd243acb`
and the exact draft. Corrected the earlier 91b2da0 boundary dependency
failure by declaring FastAPI, Pydantic, Uvicorn and cryptography in the
architecture test environment; no test removed. That earlier revision
ended 15/16 workflows; the boundary failed and downstream
shared/standalone/persistence were skipped. The current actual
[boundary 164968439465](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968439465)
passed 218 independence, 17 architecture tests and 224-cell register
validation. Hosted backend 1168 passed, three warnings. Current installed
backend regressions: 374/479 passed, 105 explicit service-dependent
skips (71 Accounting, 34 iMail); prior 244/347 passed, 103 explicit
skips (71 Accounting, 32 iMail). All 14 separate installed/rollback
checks passed; native service-only scenarios ran in the corresponding
actual service jobs, not counted as installed unit passes. Matrix
inapplicable steps remain skipped. The original Business Documents
[frontend 164968439558](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968439558)
and [standalone 164968933704](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933704)
are green including review, exact order lines, committed unavailable
reply, read-only receipt, native/Chrome tests, analysis and build.
Persistence 164968933452 passed the separate disposable rehearsals
including all fourteen inactive rosters, restoration, logout and
optional Identity/Security profiles. No production mappings accepted.

**Reviewed criterion changes (only four cells, exact hosted evidence):**

- **iMail C13 7→8 (135→136).** [164968933650](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933650)
  adds a separate source-free installed native HTTPS/Secure-cookie
  and private Redis workload to the prior source mixed queue evidence.
  Four synthetic accounts, 257 mailbox messages each, 16 64-KiB files
  each, two writers/two readers, 24 rounds per order. Both forward and
  reverse ran 48 verified signature writes and 384 verified private
  reads each; write p50/p95/max 133.84/202.34/213.95 ms and
  131.91/210.17/219.32 ms, read 50.84/120.09/166.95 and
  50.88/128.27/204.70 ms. Zero unexpected errors or over 2-second
  results, maximum Python RSS 110.26 MiB (512 MiB bound). Separate
  installed restricted PostgreSQL queue runs each reconciled 48/96
  approved rows, preserved 48 unapproved, 48 replays, 24 committed
  and 24 replayed batches, 384 concurrent reads; forward/reverse
  batch readback p50/p95/max 88.49/102.41/106.33 and
  90.20/101.37/103.73 ms for replays, read 4.79/22.54/46.41 and
  4.77/22.85/88.90 ms, peak RSS 210.27 MiB, no dispatch or
  unexpected errors. This materially broadens the earlier bounded
  database-only performance scope to independent actual installed
  authenticated content, attachment and signature workloads, with
  repeated order and reconciliation, not live mailbox capacity.
- **Developer C5 8→9 and C15 8→9 (130→132).**
  [164968933754](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933754)
  exercises a substantial standalone API: applicant reviewed access
  and independent historical approval, disabled client staging and
  disabled webhook metadata on the selected owner/client/event,
  exact review and retained reference, unavailable reply, read-only
  recovered receipt, append-only PostgreSQL state, concurrent/replay
  scope checks and sign-out. Actual compiled Chromium validates the
  same owner/product/organisation/endpoint/event/receipt values with
  no delivery or credential issuance. Both source and sealed installed
  HTTP workflows passed optional Security off/on, all 20 current
  installed tests (prior 11) with zero skips, and all applicable
  native/Chrome, boundary, host and persistence regressions.
  This closes the broad selected local API and testing packages;
  C6/C8 remain 8 for limited operator flows and disabled execution,
  C9 remains 8; no provider acceptance or real credential actions.
- **Customer Operations C15 8→9 (133→134).**
  [164968933639](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933639)
  now demonstrates the entire previously reviewed requester/staff
  claim and conversation (52-message paging, reply, resolve, reopen),
  application/independent trial request and profile workflow in
  actual sealed installed HTTP plus source native/Chrome/compiled
  tests. Both optional Security modes pass restricted PostgreSQL
  restoration and whole-store/source comparisons, separate actor
  and tenant/role/licence, one-winner/stale review, exact receipt,
  replay, injected audit rollback and fresh readback. The synthetic
  constraint failure in the log is intentional and reconciled, not
  a swallowed failing test. 28 current and 14 prior installed tests,
  zero skips. The explicit Pydantic alias and Starlette TestClient
  deprecation warnings remain visible. No trial activation or real
  communication. C9/C10/C14 unchanged: wider integration, full
  commercial lifecycle and human/device acceptance not established.

Accounting 164968933701 and Office 164968933718 add actual source-free
native installed restore proofs in both optional Security modes:
Accounting two independent posted manual-journal decisions, four
lines, eight audit rows, exact statements and immutable source;
Office six private documents/30 revisions, two owners, two lost
replies and two version conflicts per mode, V1→V2 replay and
rollback/reapply with ciphertext, indexes, ACL and original state
preserved. These strengthen evidence for existing scores, not
automatic new points. Independent approved historical mappings,
operator/device/provider acceptance and broader frontend scope remain
open. Only four reviewed cells move; aggregate **1842→1846/2240**,
380 points to the individual 159 targets. No product reaches 152.
All criteria and both required thresholds stay intact.

**Next candidate in this same change (unscored pending exact CI):**
extend the existing source-free product-only installed operator
capsules for Billing (private catalog proposal/independent review,
exact non-applying receipt), Hosting (suspend/resume with quota
and exact historical receipt), and Operations (complete six-table
restricted recovery, local authority, threshold/incident receipts).
Keep the prior trial, disconnected reservation/cancellation, inventory
and thresholds, native and compiled source cases. Run both modes over
actual loopback HTTP, preserve scope/denials, lost replies, concurrency,
rollback, exact full-table and unchanged-source checks; no real
payment, placement or remote action. Current-only Hosting optional
Security fixture extra does not change the base or pinned prior graph.
The fixture-seal test verifies direct import-time dependencies for
all 14 products including a deliberately removed Operations support
module. Existing workflow triggers and all gates unchanged. The
34d4527 offline step took Billing 46.35s, Hosting 51.74s and
Operations 60.14s before additions; retain existing time limits,
420-second capsule and 15-minute job step. Local composition tests
are not actual PostgreSQL installed proof. Review C9/C15 against
the actual new exact hosted gate, not the presence of new calls.
No merge, deployment, production credential/data, migration or release.

### Exact 4f8da54 closure review — 2 January 2027

[Draft head 4f8da540e5530d1991687537c42d75f06f02a171](https://github.com/ithute-stak/ithute/commit/4f8da540e5530d1991687537c42d75f06f02a171)
passed all 16 workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53275346851).
The hosted synthetic merge 6b6fd6ed401a6a53a1738cffe188532d1cc62cb6
has the same tree c98d34a696ec193cb0c65229a0a2a1ef7f4edfc2,
and the exact draft and d78b7c7 base parents. All fourteen
standalone jobs passed. The formerly failing Business Documents
standalone and compiled browser checks are still green. Frontend
164985403631 and persistence 164986115258 completed successfully,
including Identity lifecycle/selective revocation and separate Security
decision recovery. The current installed suites passed 374/479 cases
(105 explicit service-dependent skips: iMail 34, Accounting 71);
the pinned prior suites passed 244/347 (103 skips: iMail 32,
Accounting 71). The other twelve products had zero installed skips.
Native service jobs remain separately required; these skips do not
earn acceptance credit.

**Reviewed changes (three criterion 15 cells, not a build-based award):**

- **Billing C15 8→9 (131→132).** [164986115701](https://github.com/ithute-stak/ithute/actions/runs/53275346851/job/164986115701)
  adds actual source-free installed POST and read-only receipt behavior
  for the previously source-tested private plan proposal and independent
  review, with exact whole-table reconciliation, prespecified scope,
  rejection/replay, outage, concurrency and rollback, in both standalone
  Security profiles, alongside the existing reviewed trial start/cancel.
  The compiled Chromium and native source tests retained the same
  selected business workflows. 20 current and five prior installed
  tests passed with zero skips. No invoice or payment action.
- **Hosting C15 8→9 (130→131).** [164986115447](https://github.com/ithute-stak/ithute/actions/runs/53275346851/job/164986115447)
  adds actual installed reviewed project suspension/resumption and
  restricted restored reservation/cancellation. In both Security
  profiles the local API checks separate actor/tenant/role/licence,
  exact historical receipts, rollback, competing reviews, quota and
  readback with simulated placement unavailable. The prior source
  native and compiled workflows also pass, including narrow Chromium
  cancellation. 20 current and eight prior installed tests, zero skips.
  No placement or workload changed.
- **Operations C15 8→9 (130→131).** [164986115445](https://github.com/ithute-stak/ithute/actions/runs/53275346851/job/164986115445)
  exercises the complete restricted six-table restored service,
  with separately restored local authority, incomplete service/auth
  archive rejection, one committed unavailable reply, one conflicting
  race, atomic rollback, four exact audit changes and two ancillary
  history receipts per optional Security mode. Five/nine actors restored
  respectively; 38 reconciled Security events in enabled mode,
  unchanged source and zero external actions. Prior source, native
  and compiled tests were retained. The source-free installed native
  API now checks the full selected workflow with the same assertions;
  19 current and 13 prior installed tests passed, zero skips.

This broadens the narrower standalone and shared integration cases
to independent installed service regressions plus prior actual compiled
client and optional profile coverage. No other cell moves: the new
evidence does not close broader backend, commercial, performance,
human accessibility or optional provider interoperability gaps.
Aggregate 1846→1849/2240; 377 points remain to individual targets.
No product reaches 152; the 159 threshold and all criteria remain.

**Next integrated candidate (pending its own exact full CI, unscored):**
Mail Operations' already-reviewed queue request and independent
decision/receipt are exercised over actual installed loopback HTTP
in both optional Security modes, including withheld provider,
late rollback, replay/concurrent conflict, exact whole-store state
and unchanged source. Business Documents adds the reviewed quotation
to the existing product-only capsule in both modes: explicit totals
outage before commit reserves no number and changes no rows/audit;
successful retry, one masked committed reply, exact read-only
receipt, encrypted archive, concurrent replay and conflicting
reference, and retained delivery and composite tests. Existing compiled
entry, review and receipt assertions are unchanged.

Hardware adds a restricted restored operator lifecycle: maintenance
start/clear with stale review refusal and audit rollback, separate
reviewers competing for one acknowledgement, retirement receipt
with unavailable replies and no directory dependency on readback.
The fixture verifies all updated rows and exact appended audit
references, rejects foreign, unlicensed and insufficiently privileged
sessions, and preserves readings, unrelated tenants and source.
The deliberate injected audit failure still returns HTTP 500;
the existing maintenance audit does not store immutable historical
old/new deadline values, so the fixture does not claim that receipt.
A later additive reviewed historical receipt contract is still needed.

The sealed helper uses real local HTTP sessions and explicit optional
synthetic MFA, with no external network. The existing workflow files,
prior rollback graph, limits and native/compiled assertions are
unchanged. Local pure and dependency-closure tests are not proof of
the new actual PostgreSQL/installed/compiled paths. Require the full
exact hosted gate, including all previously green checks, before
reviewing any additional point. No migration, merge, cutover,
production data or infrastructure, real payment or communication.

### Exact b94cdff recovery acceptance correction (2 January 2027; verification pending)

The [exact b94cdff architecture run](https://github.com/ithute-stak/ithute/actions/runs/53281147492)
identified three installed-closure failures. Business Documents
([job 165004692714](https://github.com/ithute-stak/ithute/actions/runs/53281147492/job/165004692714))
and Mail Operations
([job 165004692747](https://github.com/ithute-stak/ithute/actions/runs/53281147492/job/165004692747))
reached the independent replay workers but sign-in returned 429:
the unchanged native route admits two simultaneous password validations.
Serialize fixture sign-in in both Security profiles, then rendezvous
three/four distinct authenticated sessions before concurrent replays.
Keep every exact response, conflict, MFA, authorization, logout and
reconciliation assertion. The unit transport regression models bounded
admission and proves four overlapping independent sessions. No product
rate limit or authentication policy is changed.

Hardware ([job 165004692743](https://github.com/ithute-stak/ithute/actions/runs/53281147492/job/165004692743))
reached the deliberate audit check-constraint violation, HTTP 500 and
snapshot rollback; the same HTTP client's next request encountered a
connection reset. Explicitly close only the intentionally failed
request's transport, then assert the original reviewed state over a new
connection with the same authenticated session before deliberate
resubmission. The HTTP 500, exact rollback, subsequent success,
stale/conflicting review, independent acknowledgement and retirement
assertions remain; no automatic retry or production API change.
No score is changed by these corrections. Require exact new 16-workflow/
20-job results and real compiled/installed evidence before evaluating
any of the three candidate criterion points.

## Exact e5f3bc7 installed lifecycle gate and reviewed historical maintenance candidate

The draft [e5f3bc7369cf168bd5676e3a61ef9fed7d9a9748](https://github.com/ithute-stak/ithute/commit/e5f3bc7369cf168bd5676e3a61ef9fed7d9a9748)
passed all 16 pull-request workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53282580851).
The three installed lifecycle failures at b94cdff (Business Documents 165004692714, Hardware 165004692743 and Mail Operations 165004692747) are resolved on the exact tested revision.
The prior Business Documents native and compiled browser regressions both passed. Reviewed log evidence:

- Business Documents [165009186101](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186101): installed native HTTP quotation creation, precommit totals failure and rollback, committed unavailable reply followed by exact read-only receipt, concurrent replay and conflict, encrypted archive and unchanged source; both standalone Security profiles, 21 current and 12 prior installed cases passed with zero skips in this job. Source composite and [compiled delivery and quotation browser 165008459566](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165008459566) passed. C15 Automated testing 8→9, total 131→132.
- Hardware [165009186115](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186115): installed native restricted restored maintenance start/clear, stale conflict, deliberate audit failure and rollback, one-winner acknowledgement and retirement receipt, preserved source and readings; both Security profiles, 20 current and 10 prior installed cases passed with zero skips in this job. 47 native and 47 Chrome product widget tests, compiled maintenance and registration passed. C15 8→9, total 130→131.
- Mail Operations [165009186154](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186154): installed native HTTP queue request and independent decision, provider withheld, rollback/replay/conflict, restricted source/target reconciliation in both Security profiles; retained compiled mailbox receipt and source composite; 20 current and 12 prior installed cases passed with zero skips in this job. C15 8→9, total 130→131.

These three cells satisfy native and service regressions plus installed product integration, not independent live acceptance. No other criterion changes. Aggregate 1849→1852/2240; 374 points remain to the separate 159/160 targets; all products remain below 152. The other test cases, security profiles, warnings and previously documented unavailable evidence remain in scope. The three job-level zero-skip statements are not suite-wide skip counts; in particular the earlier recorded Accounting/iMail installation and historical review exclusions are not cleared by these results.

This change also prepares an explicit optional Hardware reviewed-maintenance historical receipt v1 feature. The existing native V1/V2 schema and default reviewed POST response are retained. The separate product-owned receipt table has pinned schema, owner and grant validation, explicit staging (caller-owned transaction), no startup migration, atomic state, original old/new deadline and audit persistence, and a scoped read-only operator receipt. A pending uncertain Flutter submission is recovered only by read, matching tenant/device/reference/action/original and new deadline and audit; editing/sign-out discards the attempt, and old activity is not reconstructed. New isolated integration exercises both Security profiles, deliberate rollback, unprepared schema refusal, concurrent replay and stale reference, origin/foreign denial, later state change, backup and restricted restore, unchanged source, and genuine compiled browser receipt. No new score for this feature until exact revision CI and criterion review. Local syntax, discovery and package replay are supplementary, not PostgreSQL or browser proof. No deployment, production credentials/data, release, real communication or purchase.

### Exact 624dbd0 architecture-boundary correction

[Boundary job 165023412898](https://github.com/ithute-stak/ithute/actions/runs/53287252504/job/165023412898)
on [624dbd0661b3f5abbb695940a1244151879ea3d9](https://github.com/ithute-stak/ithute/commit/624dbd0661b3f5abbb695940a1244151879ea3d9)
rejected the new Hardware receipt runtime's imports of private shared
migration helpers. The architecture rule is correct. Standalone/shared
jobs depending on that gate did not run; no new Hardware acceptance
point. The correction keeps only runtime append/read in
maintenance_receipts.py, puts owner-operated staging in the existing
product migrations.py module, and adds explicit public MigrationPlan
verification and product-prefixed extension fingerprint methods. Both
guard the private PostgreSQL transaction; verification locks and checks
exact unjournaled V1 or valid journaled V1/V2 without adopting/mutating it.
The fresh reference is staged under the original native migration lock.
No architecture allowlist, workflow trigger, base schema or grant
standard is changed. Local contract tests verify drift, wrong-plan,
journal validation, invalid extension schema and transaction rejection,
plus actual-path import checks. Full exact hosted checks remain required.

The same 624dbd0 run also completed with frontend-regression
[job 165023412889](https://github.com/ithute-stak/ithute/actions/runs/53287252504/job/165023412889)
red in the added compiled Hardware receipt flow, before a new receipt POST.
The prior Hardware compiled maintenance workflow still passed, and the
new flow received the exact reviewed GET 200. The bounded actual
accessibility diagnostic found all three exact synthetic review labels
inside one merged role=group (not three independently accessible labels).
Expose each review/receipt value as a separate, visible Semantics
container with the original rendered text and live announcement for
confirmation/status. Keep the compiled exact label assertions, original
payload/503/recovery checks, and local fixture state unchanged. The narrow
widget adds the same exact review and receipt semantic labels and disposes
the semantics handle in-body. No browser DOM injection or relaxed selector.
The corrected revision needs actual compiled proof. The exact failed run
finished 15/16 workflows: backend-regression and iMail desktop passed,
boundaries and frontend-regression failed, dependent standalone matrix,
shared and iMail persistence were skipped.

### Exact 9a32bec criterion closure review — 2 January 2027

The open draft [9a32bec681a9fa6ead8f9bed7d84f024c057d797](https://github.com/ithute-stak/ithute/commit/9a32bec681a9fa6ead8f9bed7d84f024c057d797)
passed all 16 pull-request workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53288722945).
The actual CI merge checkout `594ded50d8a371df1882e982b778e7fcfe1b86ab`
has an identical tree (zero changed files compared with the draft head).
Both prior Hardware architecture and compiled exact-semantic failures
are resolved; [boundaries 165028010339](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028010339)
and [frontend 165028010363](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028010363)
passed, retaining both Business Documents delivery and quotation regression paths.

Review of concrete acceptance under the unchanged rubric, not of build status:

- Hardware C5 (Backend) 8→9, total 131→132. The [installed Hardware job 165028600457](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600457)
  verifies the substantial standalone native equipment registration, retirement,
  maintenance, incident acknowledgement and now separately staged immutable
  reviewed maintenance receipt API. Explicit staging and unprepared-schema
  refusal, exact previous/new deadlines and revision/actor/audit, atomic rollback,
  competing confirmations, restored restricted store, historical read-only
  receipt after a committed unavailable reply and later changes, fresh-session
  recovery, Security off/on, and preserved source/peer records all passed.
  Compiled Chromium independently exposed exact reviewed values, submitted
  the intended operation, recovered the original receipt without a new write,
  and checked stored state. All 48 native and 48 Chrome widgets passed.
  This closes substantial local native backend behavior, not physical equipment,
  remote operation or broader UI/business acceptance; C6/C8 remain 8.
- Domains C15 (Automated testing) 8→9, total 130→131.
  [Standalone 165028600434](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600434)
  verifies native 25 and Chrome 25 widgets, compiled exact certificate review
  and receipt/no issue, installed-only native manual order receipt and
  certificate workflow in both Security profiles, actual restricted restoration,
  optional/local behavior, and source-preserving representative mixed load.
  23 current and 11 prior installed cases passed with zero skips in that job.
  External registrar, DNS operation and actual certificate/provider acceptance
  remain open; the newly added A replacement below is a separate unscored gate.
- Identity C15 8→9, total 131→132.
  [Standalone 165028600500](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600500)
  verifies 13 native and 13 Chrome widgets, installed native restricted restored
  invitation and recovery, rollback and racing operators, exact tenant-scoped
  binding withdrawal receipt and isolation in both Security profiles. Compiled
  real local lifecycle and selective sign-out, invitation/recovery and withdrawal
  evidence is retained. Seven current and four prior installed cases passed,
  zero skips in this job. Actual issuer/operator acceptance and historical
  consent/identity authority remain open.
- Security C15 8→9, total 131→132.
  [Standalone 165028600466](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600466)
  verifies 14 native and 14 Chrome widgets, installed actual restored restricted
  decision race, deliberate transaction failure and rollback, exact separate
  actor/receipt scope and full-store reconciliation in both optional Security
  profiles. Compiled independent decision, read-only historical confirmation
  after the unavailable committed reply, fresh session and withdrawal passed.
  Six current and six prior installed cases passed, zero skips in that job.
  Historical authority, independent security/operator review and external
  issuer integration remain open.

The three C15 changes satisfy native/service regressions plus product
integration coverage; no higher testing level is claimed. C5 is limited
to substantial native API capability. All 16 criteria/weights, historical
evidence and both targets (152 milestone and 159 individual completion)
remain unchanged. Four points earned: aggregate 1852→1856/2240; 370 points
remain to the fourteen individual 159-point targets, all below 152.
Exact 9a32bec installed counts: current 374/479 passed, 105 explicit service
exclusions (iMail 34, Accounting 71); pinned prior 244/347 passed, 103
explicit exclusions (iMail 32, Accounting 71). Twelve other products had
zero installed skips. The separate service suites and historical warnings,
skips and failures remain visible; these job-level counts do not imply
zero exclusions across the whole project. No live acceptance, deployment,
merge, migration, release, provider action or production inputs.


### Domains reviewed replacement of existing unpublished IPv4 draft (acceptance pending)

Domains now has a separate local workflow to review and replace an existing
verified managed A set, retain its TTL and owner and preserve all other
records. Confirming a complete scoped prior snapshot and new distinct IPv4
set is atomic with the recorded historical receipt (existing append-only
audit action `dns.draft.address.replace.reviewed.v1`), under the same
account lock as the legacy draft PUT/insert/TTL paths. No DDL or startup
seed; no public DNS, provider action or new integrations. The standalone
Flutter operator sees the original and new values, exact revision/reference,
and can recover an uncertain committed result by read only, including
after a later legitimate draft edit and a fresh sign-in. If no receipt is
returned, a fresh review is explicitly selected, never automatic replay.

Acceptance requires the new exact installed/standalone and compiled
loopback fixture with real isolated PostgreSQL: both Security profiles,
current permission/licensing/owner and cross-tenant checks, conflicting
concurrent reviews, stale/duplicate/invalid data, synthetic package outage
and forced transaction rollback, exact reviewed browser labels and POST,
committed 503, historical read-only receipt and sign-out, later legacy TTL
edit, all table reconciliation and second restricted restore. The sealed
offline kit must run both HTTP profiles. Preserve all existing checks.
Local syntax, pure contracts, discovery, closure and exact replay are
supplementary; this is not production migration, public registrar or DNS
acceptance, nor a new scored point. Review the prioritized C8 workflow, C5 backend / C6 frontend and C15 installed
test evidence against the existing rubric; also consider C3, C9 and C12 if
the complete existing next-level definitions are satisfied. Do so only after
exact full CI; external provider/operator evidence remains unavailable.

### Exact 3632042 Domains native reviewed replacement gate — 2 January 2027

[36320424733803c3bea58cf675cc2c0561656634](https://github.com/ithute-stak/ithute/commit/36320424733803c3bea58cf675cc2c0561656634)
passed all 16 pull-request workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53292075696).
The hosted merge checkout `ace53cbcad697cc4324a35b625c7626807080118`
has an identical tree (zero changed paths vs the exact draft).
The [compiled frontend regression 165038583525](https://github.com/ithute-stak/ithute/actions/runs/53292075696/job/165038583525)
and [Business Documents standalone job 165039444671](https://github.com/ithute-stak/ithute/actions/runs/53292075696/job/165039444671) both passed.

The [Domains standalone job 165039444706](https://github.com/ithute-stak/ithute/actions/runs/53292075696/job/165039444706)
passed 29 native and 29 Chrome widgets, four address replacement contracts,
and actual compiled narrow review / confirmation / historical read-only
receipt. The real reviewed synthetic original 192.0.2.19 and distinct
replacements 192.0.2.24 and .25, retained 600-second lifetime, revision 3
and saved revision 4 were separately exposed and matched. The new native
API accepts reviewed existing unpublished managed A sets only, enforces
licence/role/tenant/owner, protects against stale and conflicting reviews,
locks the same native account, and atomically records an immutable versioned
receipt. Both local Security profiles, deliberate rollback, conflicting
concurrent review, one committed synthetic unavailable response recovered
by GET without a second save, later legitimate TTL edit, fresh sign-in
and second restricted restore, source/table reconciliation and no public
DNS activity passed. The sealed installed wheel acceptance repeated native
HTTP in both profiles alongside the existing order and certificate workflows.
23 current and 11 prior installed cases passed, no skips in that job.

Criterion 5 Backend 8→9 (Domains 131→132): existing order, certificate
and now substantial standalone reviewed draft-edit API collectively meet
the local functional API, ownership, validation, recoverability and exact
persisted state requirement. C6 and C8 remain 8: the new compiled path is
a narrowly scoped existing A set edit, not complete wider zone/claim,
renewal, transfer or full disconnected order lifecycle UI/business
functionality. C3/C9 remain open for distinct authority and optional
composition across the broader selected workflows; C12 is already 9
and needs independent recovery evidence to reach 10. No further points
awarded based on the green gate alone.

Aggregate 1856→1857/2240; 369 individual target points remain, all below
152 and 159. Exact 3632042 current installed cases 374/479 passed with
105 explicit service exclusions (iMail 34; Accounting 71); pinned prior
244/347 passed with 103 exclusions (iMail 32; Accounting 71). Other 12
products zero installed skips; backend 1168 passed with 3 warnings.
These are scoped counts, not a removal of the separately recorded service
exclusions, conditional non-applicable steps or historical limitations.
The current actual native and compiled tests are reproducible in the
existing Product architecture jobs. No live registrar, production data,
deploy, merge, release or communication; original evidence and all scoring
criteria remain intact.

### Native installed Office encrypted mixed workload (C13 candidate)

Extend the existing complete composite restore, without replacing the
original six-document acceptance or the separate legacy source workload.
Populate 120 generated Word/spreadsheet/presentation documents, each with
five retained revisions, over the real native standalone tenant API before
freezing the complete source manifest and backup. Restore the complete
authority and document stores and use the original separate read-only
owner-directory, restricted local login and document roles in both Security
profiles. Same subject/address and document IDs, different actual ownership
and content. Execute both forward and reverse disjoint 48-edit sets with
two writers, two readers, 384 timed exact native read/history pairs per
order; stable read coordinates never overlap changed documents. Prove one
new encrypted version after each simulated committed 503, exact read-only
receipt before explicit identical replay, rejected conflicting edit, exact
retained/new ciphertext and native list/head reconciliation, no cross-tenant
access or changed source. Retain prior forced rollback, provider/license
denial, distinct authority and logout checks. Seal the extra module and
its dependencies by Git blob; run the native exercise outside the checkout
on verified product wheels with optional shared authority separated from
the base runtime. The existing bounds (2 seconds per sample, 512 MiB Python
runner peak RSS, 0 unexpected errors), stage/step timeouts and other suites
remain unchanged. Candidate requires all four actual mode/order timing
reports, source/restore reconciliation, exact hosted full regression and
independent criterion review. No production capacity, physical-device,
operator or key custody acceptance; no score in advance.

### Installed Mail Operations native queue workload (C13 candidate)

Repeat the existing full synthetic restricted queue decision workload on
source-free product wheels, adding the actual HTTP login/session/logout
sequence for all seven locally provisioned actors per mode. Retain the
original direct-service source acceptance and both installed mailbox and
queue review/decision fixtures. Reuse the existing measured source code
and exact fixture standards, 1,024 original reviews, distinct tenant
snapshots, 48 new reviewed decisions and 384 exact concurrent reads per
order, both forward/reverse and Security profiles. Six native actor
clients plus a limited reader use genuine product session resolution;
separate scoped roles and denied foreign-product/tenant/license requests,
exact source, exact synthetic audit state, incomplete archive
quarantine and restricted runtime, replay/conflict and offline historical
receipts remain tested. Synthetic transport is never dispatched. Native
HTTP logout and denial must succeed for every actor before fixture
cleanup. Four exact installed timing reports and all full regressions
required before review of C13 (existing 2s sample / 512 MiB Python
process bound / 0 unexpected errors); no live-provider, commercial,
operator or production capacity acceptance.

### Exact 790069a installed Mail Operations native fixture correction

[Product architecture run 53299567913](https://github.com/ithute-stak/ithute/actions/runs/53299567913),
[standalone Mail Operations job 165062905158](https://github.com/ithute-stak/ithute/actions/runs/53299567913/job/165062905158),
failed the new complete unpublished wheel closure at the start of the
native queue workload. The actual installed ProductLogin rejected the
newly created auth database because `product_login.deployment` had not
yet been explicitly initialized before the ReviewedHttpSessions
constructor. Existing source FixtureLogin initializes its own synthetic
store; the native HTTP helper deliberately expects its caller to have
initialized one. Explicitly initialize only the fresh numeric-loopback
`queue_recovery_auth` fixture from the disposable cluster before the new
native branch. No automatic application startup initialization or
production connection. Existing Security modes, native HTTP login/logout,
exact receipts, 1,024 records, both orders, all latency/memory/count
bounds, source and installed assertions are unchanged.

Local Python compilation, three existing real-loopback synthetic
fixture-transport tests, 233 independence and 17 architecture cases
passed; actual PostgreSQL package/runtime acceptance remains hosted-only.
The failed step is not an awarded criterion. Keep the existing 1857/2240
matrix and 369 points to individual targets unchanged until exact
corrected CI and complete workload evidence pass. Do not integrate the
prepared six-product installed workload acceptance while this red gate
remains open. No deployment, real actions or production migration.

### Exact 5cf2cfb installed Office and Mail Operations workload review (C13 7→8 each)

[5cf2cfbe27923060d858dc57ca9ee0c0d2b83afb](https://github.com/ithute-stak/ithute/commit/5cf2cfbe27923060d858dc57ca9ee0c0d2b83afb)
passed all 16 workflows and all 20 Product architecture jobs in
[53301461384](https://github.com/ithute-stak/ithute/actions/runs/53301461384);
hosted checkout e20c4845b177bfc937f7b0d12e473121c07307a5 compared to the draft
has zero changed files. Both Business Documents standalone and compiled
frontend regression passed. The prior Mail Operations failed installed
fixture initialization is corrected on this exact revision; actual
native loopback sessions and four installed workload runs all succeeded.
Office and Mail Operations each performed 192 reviewed writes and
1,536 exact concurrent reads across both Security profiles and
forward/reverse orders. Two writers, two readers, 24 rounds per mode;
predeclared 2,000 ms per sample, 512 MiB Python process RSS and zero
unexpected errors. Reports below are milliseconds (median/p95/max)
and MiB, not production capacity.

- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security False, forward: write 152.60/167.94/199.15 ms, read 88.12/97.63/144.69 ms, peak RSS 261.79 MiB.
- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security False, reverse: write 152.68/162.64/200.75 ms, read 88.05/97.19/146.14 ms, peak RSS 261.79 MiB.
- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security True, forward: write 154.10/169.28/213.83 ms, read 89.09/98.11/113.68 ms, peak RSS 291.86 MiB.
- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security True, reverse: write 153.77/166.21/209.27 ms, read 88.13/98.29/151.50 ms, peak RSS 291.86 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security False, forward: write 166.68/174.70/223.36 ms, read 52.90/69.75/139.95 ms, peak RSS 252.38 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security False, reverse: write 164.88/173.51/190.05 ms, read 51.88/71.58/113.97 ms, peak RSS 256.44 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security True, forward: write 173.50/185.05/197.16 ms, read 53.97/72.73/78.12 ms, peak RSS 256.44 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security True, reverse: write 173.77/201.03/254.07 ms, read 54.05/74.44/124.71 ms, peak RSS 256.44 MiB.

All eight actual installed reports satisfied declared bounds and zero
unexpected errors. Office: per mode 120 synthetic documents, 630 prior
ciphertext rows, 48 exact new revisions and 48 historical lost-reply
readbacks/replay conflicts, independent restored restricted roles and
unchanged source. Mail Operations: per mode 1,024 historical queue
reviews, 48 exact decisions/recovered receipts, incomplete-archive
rejection, exact restored owner/tenant isolation and seven native local
actor sessions (seven enrolled with Security enabled), simulated outage
and no dispatch. Both source and complete installed regressions passed.
This substantiates the next representative non-production performance
point, not actual capacity acceptance. Office 134→135, Mail Operations
131→132; aggregate 1857→1859/2240; 367 points remain to all individual
159 thresholds. Every product remains below 152 and 159; no other
criterion changed.

Baseline full hosted backend 1,168 passed, 3 warnings. Current native
candidate regressions 374/479 passed, 105 explicit service-dependent
skips (34 iMail; 71 Accounting); prior-version installed 244/347 passed,
103 explicit service-dependent skips (32 iMail; 71 Accounting). Other
12 product installed tests had zero skips. Conditional unrelated steps
remain visible in exact job logs. No live provider/human accessibility,
production data, historical authority or capacity proof claimed.

### Installed Billing, Hardware, Hosting, Domains, Customer Operations and Developer representative workloads (C13 candidate)

The existing exact source-tree mixed workloads retain every prior assertion and
the unchanged 2-second sample / 512 MiB Python-process limits. Run the six
selected workloads again inside their own sealed, fresh, unpublished
wheel-only runtime; no sibling product package or source checkout is
available. The original offline operator and version rollback gates are
preserved. A separate 420-second bounded subprocess uses the same sealed
fixture hashes, exact installed distribution inventory, and numeric IPv4
loopback-only network guard; the workflow’s existing 15-minute step remains
unchanged. Previous exact closure steps measured 71–132 seconds, before this
additional independently bounded test, based on the 3632042 hosted job logs.

For each product, both optional Security profiles and both workload orders
must succeed. Each run restores complete service and separate login stores,
rejects deliberately incomplete archives, holds restricted runtime roles,
and reconciles the exact synthetic inventory and prior auxiliary histories.
Then retire the freshly recovered direct tokens through actual native HTTP
logout, require 401 on their session read, and issue new native login sessions
for every scoped synthetic actor. Check actual MFA missing-factor and
same-step replay denials when enabled; exact tenant/product/subject/rights,
expiry, no-store and native session response; no authority or credential
leak. Login establishment remains serial to respect the actual two-slot
admission gate; workload operations remain concurrent. Native logout must
revoke the same tokens and yield 401, with exact append-only Security events,
factor counters, source and both restored store inventories reconciled.

Each of the twenty-four new installed modes requires 1,024 historical service
records (512 per tenant), 48 reviewed writer operations, 384 concurrent
historical reader checks, and exact receipt, isolation, denial, replay,
source immutability and recovery assertions from the previously reviewed
workload. Billing and Hardware preserve committed synthetic unavailable-reply
receipt reconciliation. Hosting and Domains preserve exact local configured
and pending synthetic states without dispatch. Customer Operations and Developer
retain exact claimed support tickets and disabled client metadata, prior owner
receipts and provider-outage denials without issuance or dispatch. No external provider calls, production
capacity claims, or real licensing/commercial acceptance. Source tests remain
in place; synthetic protocol negatives only verify fixture assertions, not
installed product/runtime acceptance.

Run the full exact hosted 16 workflows / 20 architecture jobs, inspect all
twenty-four measured installed reports (including p50/p95/max, errors, RSS,
native actor count and exact state reconciliation), and review C13 7→8
individually only if the existing rubric and evidence support it. No score
award in this candidate.

The four focused fixture-protocol tests (including real loopback socket
transport with a synthetic authority) additionally run within the existing
boundaries offline-closure step. Its original commands, triggers, jobs and
limits are preserved. This fixture test is not product or live evidence.


### Exact a2bebdc Office acceptance timeout and scheduling correction

Draft a2bebdc460ff11e811e47ffb6b2e2754215b020d, Product architecture
53306975642, standalone Office job 165086024707 failed its existing
420-second sealed operator subprocess. The hosted PR checkout
a381822752598e5dc2375682cbeb7bddec7628fb has zero changed files relative
to that draft. Three actual installed, restored mixed modes completed
with 48 checked edits and 384 exact concurrent reads each, zero
unexpected errors and within the existing latency/RSS ceilings:
Security disabled forward (max edit/read 185.26/174.03 ms, RSS 261.52 MiB);
disabled reverse (233.88/112.01 ms, 261.52 MiB); enabled forward
(200.10/133.09 ms, 290.71 MiB). The fourth enabled reverse report did
not complete before the process deadline. This is a failed acceptance
gate, not a capacity or score claim; the earlier independently verified
C13 evidence remains unchanged.

Run the full existing Office composite fixture and both workload orders
for each Security profile in separate sealed 420-second processes.
Require both to succeed, with the exact same assertions, isolated
installed distributions, archive checks, real native HTTP, latency/RSS
ceilings and 15-minute parent CI step. No timer is extended, no test or
mode skipped, no retry or relaxed result assertion. Tests prove both
profile dispatches, one-profile capsule invocation and fail-closed
timeout behavior. Other product operator/representative gates remain
unchanged. Verify the new exact draft in all 16 workflows / 20 jobs;
do not award six-product C13 candidate points until the actual full
gate and individual installed workload evidence are reviewed. This
corrects an observed orchestration timeout only; no production action.


### Exact d6ead52 installed representative workload review (six C13 7→8 points)

Exact draft [d6ead52a333fdf21c3dbc5c1c1c080e4201e22cb](https://github.com/ithute-stak/ithute/commit/d6ead52a333fdf21c3dbc5c1c1c080e4201e22cb) passed all 16 workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53309142544). Hosted checkout d237a05547eb5a21507c8959a28b8f4374a62135 compares ahead one merge checkout, behind zero, zero changed files. Both previously failing Business Documents checks passed; standalone job 165092849644 passed native/Chrome narrow keyboard and receipt widgets and build; compiled frontend job 165092116420 logged actual DOM and AX exact '2 × Parcel', no stale '1 × Parcel', deliberate POST 503, subsequent GET 200, matched reviewed note after restore, sign-out and existing denials. Office job 165092849693 completed both isolated Security profile capsules and all four exact mixed orders, with no timeout, no extension or skipped workload.

Each of the six independently installed product wheels and declared shared wheel ran both Security profiles and both orders, 1,024 historical rows across two tenants per mode, 48 reviewed writes / 384 checked concurrent reads (192 / 1,536 per product). Both incomplete store and auth archives rejected/quarantined, exact restored authority and service histories reconciled, prior source sessions retired, native HTTP actors signed in with enrolled Security where enabled, exact tenant/role/license and MFA replay assertions, zero unexpected errors, zero real provider actions, and the predeclared 2,000 ms/sample and 512 MiB Python-process RSS bounds met. Source and installed tests passed. Milliseconds median/p95/max and peak process MiB per mode (not production capacity):

- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security False, forward: write 164.64/184.19/227.64 ms, read 46.04/54.89/58.96 ms, RSS 231.11 MiB, native actors 5.
- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security False, reverse: write 164.57/178.31/202.18 ms, read 46.00/55.19/61.83 ms, RSS 241.67 MiB, native actors 5.
- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security True, forward: write 167.88/212.58/223.25 ms, read 46.91/54.86/109.73 ms, RSS 244.62 MiB, native actors 9.
- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security True, reverse: write 167.73/172.43/203.20 ms, read 46.98/55.87/60.60 ms, RSS 247.04 MiB, native actors 9.
  C13 7→8, 132→133/160.

- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security False, forward: write 120.27/129.13/188.00 ms, read 47.99/59.04/90.09 ms, RSS 228.33 MiB, native actors 5.
- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security False, reverse: write 120.83/129.92/230.47 ms, read 47.95/58.98/100.74 ms, RSS 237.54 MiB, native actors 5.
- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security True, forward: write 124.23/128.44/219.65 ms, read 49.02/60.81/98.98 ms, RSS 239.89 MiB, native actors 9.
- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security True, reverse: write 123.87/131.76/195.92 ms, read 48.06/60.27/74.26 ms, RSS 241.05 MiB, native actors 9.
  C13 7→8, 132→133/160.

- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security False, forward: write 129.72/146.11/197.52 ms, read 50.74/62.03/69.27 ms, RSS 239.15 MiB, native actors 5.
- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security False, reverse: write 128.82/140.55/159.46 ms, read 50.09/63.48/99.96 ms, RSS 256.57 MiB, native actors 5.
- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security True, forward: write 132.17/172.65/182.01 ms, read 50.17/65.09/106.96 ms, RSS 260.29 MiB, native actors 9.
- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security True, reverse: write 132.18/197.28/208.78 ms, read 50.74/66.10/79.69 ms, RSS 262.16 MiB, native actors 9.
  C13 7→8, 131→132/160.

- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security False, forward: write 121.67/125.61/187.81 ms, read 48.00/59.61/80.16 ms, RSS 230.38 MiB, native actors 5.
- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security False, reverse: write 122.55/172.12/179.35 ms, read 48.86/59.11/103.70 ms, RSS 240.29 MiB, native actors 5.
- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security True, forward: write 126.76/173.98/184.46 ms, read 49.92/62.46/67.21 ms, RSS 242.86 MiB, native actors 9.
- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security True, reverse: write 127.42/131.87/244.08 ms, read 49.99/63.08/110.86 ms, RSS 244.71 MiB, native actors 9.
  C13 7→8, 132→133/160.

- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security False, forward: write 114.16/141.01/145.39 ms, read 46.17/55.30/85.49 ms, RSS 237.38 MiB, native actors 6.
- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security False, reverse: write 116.01/120.66/135.90 ms, read 47.04/58.69/62.52 ms, RSS 249.54 MiB, native actors 6.
- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security True, forward: write 116.70/141.71/166.39 ms, read 46.09/57.94/71.02 ms, RSS 251.45 MiB, native actors 10.
- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security True, reverse: write 118.47/127.59/142.43 ms, read 48.99/59.16/66.76 ms, RSS 252.92 MiB, native actors 10.
  C13 7→8, 134→135/160.

- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security False, forward: write 125.15/154.75/162.84 ms, read 50.94/62.77/66.81 ms, RSS 235.25 MiB, native actors 6.
- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security False, reverse: write 124.89/127.43/188.25 ms, read 50.00/63.21/95.20 ms, RSS 242.98 MiB, native actors 6.
- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security True, forward: write 129.11/130.81/158.94 ms, read 51.90/64.86/70.33 ms, RSS 246.55 MiB, native actors 10.
- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security True, reverse: write 129.25/159.33/174.06 ms, read 51.70/64.87/67.20 ms, RSS 248.05 MiB, native actors 10.
  C13 7→8, 132→133/160.

Office repair confirmation (no additional point): four actual installed modes, 192/1,536 checked writes/reads total, worst per-mode write max 220.51 ms, read max 146.86 ms, peak RSS 261.68 MiB. Both explicit profile capsule completion records observed; all retained ciphertext and newly written revisions reconciled.

Exactly six of 224 cells earn one point each under the existing C13 local next-level definition; aggregate 1859→1865/2240, 367→361 points remain to the individual 159 targets. All 14 remain below 152 and 159, no other rubric change. Baseline d5c7b5f: 1716/2240, growth 149 points after this review. Independent human/operator, physical accessibility, production capacity, historical provenance and real provider evidence remain external.

Exact backend job 165092116559: 1,168 passed, 3 warnings. Current installed regression 374/479 passed, 105 explicit service-dependent skips (iMail 34, Accounting 71); prior-version installed 244/347 passed, 103 explicit service-dependent skips (iMail 32, Accounting 71). Other 12 zero installed-test skips. Conditional non-applicable steps visible in job logs; Node 20 action deprecation warnings remain. No production actions.


### Installed Identity, Security, Operations and Business Documents representative workloads (C13 candidate)

Repeat the original source-tree Identity and Security restored workload tests
inside each product's own sealed wheel-only runtime. Retain the existing
standalone operator, runtime and rollback gates and unchanged time/latency/RSS
limits. Identity checks registration/recovery, source and restored lifecycle
inventory, native fresh recovered account sign-in/revocation, two Security
profiles and both record orders. Security checks real loopback source proposals,
licensed and unlicensed review, unavailable/rollback cases, native approved
target sign-in, exact historical decision receipts, and explicit disabled
Security role-decision refusal in each of its two ordered enabled workloads.
These do not assert commercial or real privileged-operator acceptance.

Operations adds a 1,024-server (512 per tenant) threshold workload to the full
existing synthetic incident, observation, inventory and pending local review
history. Restore service and separate authority stores, reject/quarantine
incomplete archives, enforce restricted database roles, use fresh native
HTTP sessions for all scoped actors and actual enrolled MFA when enabled.
Check exact role/tenant/product/license denials, late database audit failure
and rollback, 48 committed unavailable replies reconciled with independent
read-only receipts, stale replay refusal, 384 concurrent historical reads,
full exact threshold and audit deltas and source immutability in each of the
four modes. No remote agent, observation, command execution or live workflow.

Business Documents adds a complete independently restored encrypted archive
with 512 prior delivery notes across two tenants and four owners, preserving
existing synthetic customer/supplier entries, delivery, invoice, quotation,
assignment and payable state. The previously verified document engine remains
the declared product-owned wheel. Restore the seven service tables and
independent restricted authority; reject incomplete archives and stale
sessions. All scoped actors receive two distinctly authenticated native
sessions (enrolled MFA and consumed-factor replay denial when enabled).
The original 48 deliberate committed lost replies, exact receipt, conflict
and idempotent replay, 384 concurrent reads including genuine same-owner
session and independent-owner contention, and selective then complete
sign-out assertions remain; exact prior ciphertext, activity, unrelated
series and source unchanged. Verify denied cross-product/tenant/owner and
expired license, inactive owner, simulated totals unavailability and late
activity rollback before the measured workload. Four ordered profiles in
the bounded installed subprocess; the source workload is unchanged.

These are candidates for review of the next non-production performance point;
no score increments until exact hosted actual results and complete regressions
are reviewed. No deployed capacity, historical provenance, physical device,
human operator or real commercial/provider evidence. Report actual p50/p95/max,
RSS, checked counts, error/skip/warning and remaining gaps from the hosted gate.

An additional pure Operations delta acceptance command tests exact tenant,
prior limit and audit reconciliation including malformed/repeated/foreign
reviews and unrelated state changes. The existing fixture protocol tests gain
independent secondary-session logout coverage. Synthetic protocol assertions
are not installed-product evidence.

The actual d6ead52 Identity source workload step ran from 14:21:07 to
14:27:46 UTC (including its setup), near the single 420-second installed
capsule deadline. As with Office, require two independent installed
Identity Security profile processes, each performing both original orders,
with unchanged 420-second per-process bound and unchanged 15-minute parent
CI step. No mode dropped, no timer extended, no retry. Focused tests
verify dispatch and fail-closed timeout for Identity and unchanged dispatch
for all other products. Review both profile completion records.

### 2 January 2027 — Operations installed workload receipt authorization repair

Exact draft `ebcde12c46a58eb33ce638bc292924d1cfb24417`, Product
architecture run 53314487780, standalone (operations) job 165109583507:
the existing complete operator restore passed, but the additional installed
representative workload stopped on its first unsecured forward-mode
historical inventory receipt request (HTTP 404). The product's
`recover_inventory` lookup deliberately binds the registration audit to
the original actor even for a same-tenant peer with identical management
permissions. The fixture had incorrectly asked that peer for the owner's
receipt. Retain the production-independent API and authorization contract;
use the original actor for exact committed receipt comparison, positively
require the equal-permission observer's 404 and the foreign tenant's 403,
and retain independent observer reads of samples, review and incident
history before/after restore and after workload. Existing complete-table,
rollback, replay, performance and native session assertions stay intact.
Focused pure tests pass (14); compiled installed/PostgreSQL evidence still
requires the next exact architecture run. No readiness points awarded.
The last fully verified gate remains d6ead52 (16/16 workflows, 20/20 jobs);
the other newly added workloads are candidates until the full exact gate
and criterion review. No production actions or workflow trigger changes.


## Native Accounting mixed load and iMail optional Office fault containment — candidate

The separate installed Accounting acceptance extends the restricted books and
authority restore using two synthetic companies, 128 prior journals per
company, independently restored local identities, and both optional Security
profiles and both orderings. In each mode six scoped core actors verify 48
reviewed journal writes and 384 concurrent exact statement or receipt reads,
including large precise amounts, independent approval, committed unavailable
replies and read-only recovery, late rollback, incomplete archive refusal,
foreign/cross-product and revoked session denial, and exact journal, line,
audit, statement and authority reconciliation. Each explicit profile has the
existing 420-second child limit; the complete 15-minute operator budget and
both orders remain unchanged. The acceptance refuses failed or missing modes.
The independent statement oracle has targeted tests.

iMail now checks mandatory native database/Redis readiness separately from
its explicitly configured optional Office adapter. A temporary optional Office
connection failure no longer prevents core startup. Authenticated Office
requests resolve the mailbox owner before rechecking readiness and return a
private no-store 503 until recovery. There is no automatic document replay,
schema repair or provider dispatch. Invalid store configuration still fails
startup or remains unavailable until a corrected restart. The existing
Business/Office composition fixture adds an actual disposable local database
connection refusal and recovery, native sign-in, encrypted connected account
ownership, exact future queued body and attachment, tenant and unauthenticated
denials, cancellation, deliberately retried original scoped Office save,
receipt and sign-out. All provider calls remain simulated.

Local bounded checks: 248 independence tests, 17 architecture tests and five
Office availability state-machine tests passed (the latter use the actual
module with mock adapters, not installed mail service). Python syntax,
unchanged Workflow triggers and the 224-cell register were checked. The
cloud workspace lacks PostgreSQL, Redis, SQLAlchemy/psycopg and Flutter;
the actual installed mixed load and database-outage acceptance remain
pending the exact hosted candidate gate. No C13 Accounting or C9 iMail point
is awarded until the respective complete evidence and full regression are
verified. No production activity, migration or real provider acceptance.


## Exact 441175a four installed native workload reviews

Verified [draft 441175aa95f89e623a3c8b166841fece6562ae7b](https://github.com/ithute-stak/ithute/commit/441175aa95f89e623a3c8b166841fece6562ae7b)
with all 16 workflows and 20 Product architecture jobs successful in
[run 53316644711](https://github.com/ithute-stak/ithute/actions/runs/53316644711).
Hosted checkout 9e13a471e6bcbd7509ead12f969ba16cf8640bf9 had zero changed files relative to the draft.
The compiled frontend job 165115616201 positively observed DOM and AX
"2 × Parcel" and not "1 × Parcel"; the exact unavailable reply and recovered
receipt check passed. The standalone Business Documents job passed.

Observed actual installed modes, not duplicate source-run measurements:
all met the existing 2,000 ms/512 MiB bounds, with both orderings and explicit
Security configuration. P50/p95/max milliseconds and peak Python RSS follow.

- [business_documents job 165116597139](https://github.com/ithute-stak/ithute/actions/runs/53316644711/job/165116597139): C13 7→8, 132→133/160; 192 writes, 1536 concurrent reads, zero unexpected errors.
  - Security False, forward: write 128.49/132.73/138.39 ms, read 47.75/56.36/95.99 ms, RSS 249.63 MiB.
  - Security False, reverse: write 127.13/144.65/234.21 ms, read 47.97/56.01/114.28 ms, RSS 260.44 MiB.
  - Security True, forward: write 132.62/136.66/147.72 ms, read 48.91/58.02/75.03 ms, RSS 265.63 MiB.
  - Security True, reverse: write 132.43/138.56/148.81 ms, read 48.97/58.46/63.51 ms, RSS 266.67 MiB.

- [identity job 165116597147](https://github.com/ithute-stak/ithute/actions/runs/53316644711/job/165116597147): C13 7→8, 132→133/160; 192 writes, 1536 concurrent reads, zero unexpected errors.
  - Security False, forward: write 430.56/439.35/446.14 ms, read 47.52/49.97/52.99 ms, RSS 363.54 MiB.
  - Security False, reverse: write 434.64/448.91/486.41 ms, read 48.99/51.60/61.27 ms, RSS 372.41 MiB.
  - Security True, forward: write 435.47/490.48/525.07 ms, read 50.01/53.04/66.86 ms, RSS 367.75 MiB.
  - Security True, reverse: write 433.85/443.94/446.55 ms, read 49.98/52.69/58.49 ms, RSS 382.44 MiB.

- [security job 165116597208](https://github.com/ithute-stak/ithute/actions/runs/53316644711/job/165116597208): C13 7→8, 132→133/160; 96 writes, 768 concurrent reads, zero unexpected errors.
  - Security True, forward: write 80.71/87.74/90.71 ms, read 48.02/57.42/60.64 ms, RSS 251.49 MiB.
  - Security True, reverse: write 81.60/84.54/86.84 ms, read 48.57/57.90/61.45 ms, RSS 266.52 MiB.

- [operations job 165116597175](https://github.com/ithute-stak/ithute/actions/runs/53316644711/job/165116597175): C13 7→8, 131→132/160; 192 writes, 1536 concurrent reads, zero unexpected errors.
  - Security False, forward: write 103.19/142.59/143.36 ms, read 48.27/61.08/94.64 ms, RSS 233.48 MiB.
  - Security False, reverse: write 106.99/117.79/144.29 ms, read 48.29/60.93/73.07 ms, RSS 251.48 MiB.
  - Security True, forward: write 112.60/120.67/180.52 ms, read 49.82/62.33/88.15 ms, RSS 260.11 MiB.
  - Security True, reverse: write 110.19/118.32/120.76 ms, read 49.10/63.34/109.00 ms, RSS 265.33 MiB.

Business Documents: 512 prior records and 522 encrypted archive rows,
eight numbering series, exact 48 committed unavailable responses, replays
and conflicting replays per mode, complete native actor and restricted role
restore, unchanged source and no external action. Operations: 512 prior
servers per tenant, 48 exact threshold audits and committed unavailable
replies per mode, two historical actor-bound receipts per mode, original
actor accepted, equal-permission observer denied and foreign tenant denied;
source unchanged, restricted roles and no external action. Identity: 512
prior accounts per tenant, eight historical recovery tickets per tenant,
24 invitations and 24 recoveries per mode, exact state reconciliation and
two separate authenticated profile completions. Security: two measured
**secured** orderings (not four); separate explicit disabled control refusal,
512 prior requests and 488 historical rejections per tenant, exact approvals,
rejections, grants and withdrawals, incomplete archive refusal.
These are synthetic independent local installed workflows; not representative
production capacity, actual external provider operation or human approval.

Exactly four existing C13 cells earn one point each. Aggregate 1865→1869/2240;
remaining individual points 361→357. Extension baseline 1716/2240, growth 153.
All 14 remain below both 152 and 159. Preserve all other criteria and scores.
Exact backend job 165115615995: 1168 passed, 3 warnings. Current installed
regression 374/479 passed (105 explicit service-dependent skips, iMail 34,
Accounting 71); prior 244/347 passed (103 skips, iMail 32 and Accounting 71).
Other 12 zero installed-test skips. Existing Node 20 deprecation warnings and
conditional non-applicable steps remain visible. No production actions.


## Exact ef8c410 Accounting and iMail acceptance

Verified [draft ef8c4101f2b2a061d831c34a5dffa92a8a97d47d](https://github.com/ithute-stak/ithute/commit/ef8c4101f2b2a061d831c34a5dffa92a8a97d47d)
with all 16 workflows and all 20 Product architecture jobs successful in
[run 53320537052](https://github.com/ithute-stak/ithute/actions/runs/53320537052).
The actual hosted checkout ac4767ee71edda48c793568d4b7c40997d3a9c87
compares with zero changed files against this draft. Both earlier Business
Documents red jobs are now verified successful; no checks bypassed.

- Accounting [job 165128831728](https://github.com/ithute-stak/ithute/actions/runs/53320537052/job/165128831728):
  **C13 7→8, product 136→137/160.** Separate installed native HTTP completion
  markers for each explicit Security profile, two orders each. Six scoped
  actors, 128 prior journals per tenant, 192 reviewed writes and 1,536
  concurrent exact reads over the four measured modes. Each mode recovered
  four committed unavailable replies and two late rollbacks, attested all
  service tables and statements/receipts with restricted restored books
  and separately restored authority, quarantined incomplete data, retired
  source sessions and left source state unchanged. Worst observed write
  387.34 ms, read 133.81 ms, peak process RSS 263.59 MiB; no unexpected errors,
  all within existing 2 s/512 MiB bounds. Excludes the separate earlier
  database-only timings. No independent production workload or capacity
  acceptance.
- iMail [job 165128831353](https://github.com/ithute-stak/ithute/actions/runs/53320537052/job/165128831353):
  **C9 8→9, product 136→137/160.** Actual isolated loopback Office database
  connection refusal, successful native iMail initialization and login,
  owner-bound encrypted connected account, exact future queue body and
  attachment through cancellation, scoped unauthenticated and cross-tenant
  denials, Office unavailable response, recovery in the same process and
  deliberate original owner-bound write with version/replay/three-format
  checks. Explicit marker confirms independent account and canceled
  queue/body/attachment through actual optional Office connection outage
  and recovery. No transport dispatch in the added outage case. Existing
  provider composition remains synthetic; no real provider acceptance.

Exactly two cells earn one point each. Aggregate 1869→1871/2240, remaining
individual points 357→355; extension baseline 1716/2240, growth 155.
All 14 below both 152 and 159. Backend [job 165128036973](https://github.com/ithute-stak/ithute/actions/runs/53320537052/job/165128036973):
1168 passed, 3 warnings. Current installed regression 379/484 passed
with 105 explicit service-dependent skips (iMail 34, Accounting 71);
prior-version 244/347 passed with 103 skips (iMail 32, Accounting 71).
Other 12 have zero installed-test skips. Accounting separately ran all 127
tests with PostgreSQL, and the dedicated persistence/restore tests ran as
separate gates. Existing conditional non-applicable steps and deprecation
warnings remain visible. No production actions.


## Explicit disconnected Billing, Mail Operations and Hosting core workflows — candidate

The local C9 next-step acceptance is provider absence as well as provider
transport failures. Billing retains the strict default factory, with an
explicit storage-only configuration that never supplies fake usage.
Licensing, history, trial cancellation and actor-bound receipts remain local;
summary, comparison, new start and entitlement decisions require a real
usage adapter. Verify both Security modes in the actual restricted restored
native workflow, including committed unavailable cancellation reply, exact
receipt/replay with absent meter, safe re-composition, scoped denials and
complete table comparisons. Existing compiled browser and race/rollback
checks remain.

Mail Operations accepts explicit omitted domain and package adapters and
returns safe 503 for missing/unreachable fresh proof, without changing valid
negative-provider responses. Local reviewed suspension, exact historical
receipt and pending state survive; activation, quota increase and
DNS/routing dependent operations fail closed. Unit coverage includes absent
and failing adapters, signing-key and queue unavailable states. Actual
restricted restored two-tenant fixture tests disconnected suspension with
lost reply, exact actor-bound receipt, no partial legacy update, deliberate
activation after simulated recovery, existing concurrent replay/rollback and
full-table comparisons in both Security modes. No transport action.

Hosting accepts explicit omitted billing/domain/placement callbacks.
Same restored scope and local authority: exact prior current-state receipt,
listing/usage, reviewed suspension without providers, refused reviewed
resume and new reservation without package evidence, deliberate resume
after simulated package recovery, superseded receipt denial and full-table
reconciliation outside the existing timed workload. Both Security modes,
both orderings, installed native HTTP package and existing historical
scope, workload limits and negative cases remain. No workload dispatch.

All three are unearned candidate C9 8→9 cells. Require exact installed,
disposable PostgreSQL and compiled existing regressions, 16 workflows,
20 architecture jobs, proof of each new marker and criterion review before
changing any score. Explicit local contracts do not establish real
provider, commercial, physical device or operator acceptance. No source
mappings, schemas, deployment workflows or live services changed.

Local candidate verification: 248 independence tests, 17 architecture tests,
224 exact next-step entries, strict patch replay and Python syntax passed.
The target checker still rejects completion. This sparse cloud workspace
has no local SQLAlchemy/psycopg, PostgreSQL/Redis or Flutter SDK; the new
installed product HTTP, restricted restore and compiled tests remain
pending hosted CI, not locally passed. All 35 workflow definitions were
read at the parent; release/deploy workflows retain main-only guards,
and none of the workflow files is changed by this candidate.
