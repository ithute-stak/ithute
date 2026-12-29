# Next actions on draft PR #609

1. Verify the open draft, head SHA, single writer and workflow triggers. Read the [tracker](PHASE_TRACKER.md) and [master plan](MASTER_PLAN.md).
2. Check all 16 workflows for the private services changes, including all 20 Product architecture jobs. Confirm the product_login regression runs in both modes. Inspect failures before proceeding. Do not repeat verified phases.
3. Phase 59 needs opt-in integration contracts with explicit scope and bounded failure handling. Phase 60 needs durable local worker retries, concurrency and safe recovery. Keep native workers and delivery paths compatible. Use simulated providers only.
4. Continue in plan order with exact-SHA evidence. No merge, deployment, production changes, external delivery or payment.
