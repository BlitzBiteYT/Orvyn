# Phase 12 pre-merge audit

[Roadmap](roadmap/phase-12.md) · [Master plan](roadmap/phase-12-master-plan.md) · [Owner guide and recovery](insights.md)

Reviewed `de7ffd8` against the Phase 11 base `023f8d9`. Corrections are in `9b81b4f` and the report optimization is in `9bc37b4`.

**Release decision** — Merge the owner tools and conservative spending gates. Keep external hard-budget dispatch blocked. No live paid pilot, provider billing certification or native Termux validation was performed.

## Findings and fixes

| Risk | Change and evidence |
| --- | --- |
| A changed preview, a missing policy or removal of a scope could leave an obsolete launch authorized | Bind the stored review to its nonce, body, kind and parent. Compare the full set of active policy revisions at launch. Include revisions in goal approval. Test a changed body, stale parent, removed scope and missing approval. |
| Legacy readings missed manager reservations and late settlements | Count all outstanding operations and settlements since the reading. Check the final goal reservation without counting it twice. Require prior reconciliation before enabling hard mode. Exercise two scopes, the final allowance and a late bill over the limit. |
| Optional compaction could issue another provider request | Reserve a distinct operation before requesting compaction. Skip it if authorization fails. The managed fixture verifies the outstanding entry. Goal turns retain the existing compaction restriction. |
| A running manager or unknown provider job could be reconciled prematurely | Use the manager lock for imports and settlement. Require a terminal job state and reject duplicate receipt references after trimming. Test uncertain Cloud submission through restart, bind, stop and one settlement. |
| Corrections could leave goal balances and recommendations stale | Include linked adjustments in goal commitments, net actuals and cost per success. Show estimates by origin, original USD variance, requested and resolved model fields and separate Fast pricing. Keep unknown exposure visible. |
| Sparse, interrupted or mixed evidence could produce misleading advice | Exclude incomplete chains and require 20 priced tasks per model plus 90% coverage. Use project history for the next wave, check remaining allowances and suppress forecasts during holds or stale context. Test a disconnected job, compaction and insufficient coverage. |
| Private labels could reach an export | Project only permitted quota fields and opaque workspace and bucket labels. Test viewer denial, expired owner access, changed confirmation data, nonce replay and planted sensitive metadata. |
| Old chart samples and repeated scans increased report cost | Allow bounded compaction of settled chart summaries after 90 days. Preserve the original ledger, rate identity and replay keys. Aggregate each operation once. Test mixed currencies and origins, late cumulative data and duplicate replay after compaction. |

## Roadmap acceptance

**A. Calendar replay** — Two workers reconcile across UTC and New York local month boundaries. The restart drill inserts a late cumulative reading and replays duplicates. March and November days span 23 and 25 hours. Dated prices preserve the original USD 0.025 example. Project totals equal worker sums.

**B. Offline and disconnect** — All six local report selections serialize with process and socket creation denied. Missing prices and expired or disconnected quota stay unavailable. A managed fixture exercises reconnect. A 390-pixel Chromium session opens Usage and confirms a reviewed policy. Browser export uses the same local report endpoint.

**C. Last allowance** — Two SQLite writers compete for 50 cents from 60 available. One wins. After reopening, 10 cents remain available. A 32-cent settlement restores 18 cents, leaving 28 available. The bounded maximum in this race is synthetic. Separate Cloud and goal fixtures exercise lost acknowledgement, stop before a repair turn and stop before its receipt. The Cloud fixture records one effective launch.

## Verification

- The eight-group regression rerun covered 200 tests with large uploads enabled. 198 passed and two live Ollama tests skipped because no model was provisioned. A previously timed-out demo hub shutdown passed on rerun and on both installed wheels.
- The audit added 12 metering tests, bringing discovery to 212. Across the regression and focused runs, 210 distinct tests passed and two skipped. The full regression ran during the audit. The final changes received targeted reruns.
- Python 3.10.22 and 3.12.14 each passed 34 installed-wheel checks including repair barriers, recovery, backup, Cloud, managed turns and Chromium. After optimizing aggregation, both rebuilt installations passed all 25 selected checks, including all 23 metering tests. CLI help also worked with site packages disabled.
- Schema tests cover populated schema 12, transactional interruption and retry, export, disarmed restoration and retained uncertain obligations. Session tests cover context holds and stop boundaries. Ruff formatting and lint, JavaScript syntax and Git whitespace checks passed.
- On the four-CPU Linux Cloud workspace, 100 operations contained 100,000 unpriced delta events spaced 26 seconds apart within January 2025. A local UTC month report returned 2,000,000 tokens every time. With wheel checks running, the nearest-rank p95 of 20 warm reads after one cold read fell from 622 ms to 360 ms, below the proposed 500 ms target. This measures local report computation. Browser rendering and low-end device latency remain unmeasured.

## Operational limits

Start with warning mode on a disposable project and reconcile against independent evidence. Keep provider-side billing controls enabled. No external connector proves a maximum. Manual and paired usage can require imports, and receipts are owner attestations. Rates cover flat categories. Context predictions and next-wave estimates are advisory. Classification depends on owner-supplied comparable labels.

The owner page refreshes local snapshots and exports one detail page at a time. The implementation retains original accounting evidence and uses explicit chart compaction. It does not automatically purge 24-month history. For downgrade, preserve the upgraded database, stop writers, restore matching pre-upgrade code and state, then reconcile subsequent external effects before dispatch. See the [connector matrix and runbook](insights.md).
