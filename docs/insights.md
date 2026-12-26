# Usage and Cost Intelligence

[Release audit](phase-12-audit.md) · [Phase 12 requirements](roadmap/phase-12.md) · [Implementation plan](roadmap/phase-12-master-plan.md) · [Legacy limits](operations.md#budgets-and-repair-limits) · [Overnight runs](goals.md)

## Start here

Use `orvyn workspace` and open **Usage**. The owner page refreshes visible local data every ten seconds while idle. Apply filters for a worker, model, account alias, source, cohort, date and IANA zone. The active project is shown in the header. **Export page** saves the current private JSON page, with totals for the full selection. Keep it outside shared folders. The viewer has no finance endpoint.

```sh
orvyn insights summary --period month --zone Europe/London --json
orvyn insights workers --period week --worker W01
orvyn insights costs --period all --run "$RUN"
orvyn insights reconcile --list
orvyn insights forecast --period all
```

These views return a common JSON report. Use `--at` with UTC epoch seconds, `--period day|week|month|all`, `--project` with the active checkout name, or `--goal`, `--account`, `--model`, `--source` and `--family`. Weeks begin Monday. Operation pages contain up to 50 rows. Advance `--offset` by 50. For long streams select one run and advance `--event-offset` by 50. Reconciliation lists unsettled operations across all periods. Current caps, alerts, live quota and context stay project-wide.

Read **known tokens** alongside missing operations and origin counts. A broken feed leaves a gap. A priced subtotal excludes missing prices. Historical usage follows the observation time. Owner charges follow settlement time. Open exposure carries across period boundaries. A run may appear in multiple periods. Never add operation counts or outstanding reservations across periods.

## What the hub measures

| Source | Evidence | Limits |
| --- | --- | --- |
| Managed Codex and owner App Server turns | Last matching monotone cumulative input, cached input and output on a new thread at return | Resumed threads, incomplete counters and unsupported client versions may lack a reading. Compare against the installed client before relying on estimates. Current occupancy stays separate. |
| Local Ollama | Returned prompt and evaluation counts on successful calls | Local compute and electricity have no API charge in this ledger. No inference is triggered by viewing reports. |
| Manual, tmux, paired, Cloud and one-shot CLI | Assignment history and explicit owner imports | No terminal scraping or guessed provider totals. No automatic provider receipts. |
| Account windows | Existing authorized account requests | Run `orvyn usage W01` or `orvyn usage --all` on a connected hub. Refresh after a reset, error, disconnect or five minutes. Unknown account IDs remain unallocated. |

Workspace and quota bucket labels in Usage are opaque. Use the account command to inspect authorized account details. An opaque account alias appears only where identity evidence is available. A paired alias identifies the binding. Several unknown accounts cannot be distinguished. Keep a separate private home per project. Orvyn cannot enforce spending from other clients or hubs.

To fill a gap, import a private JSON array with `orvyn insights import readings.json`. Use a real operation ID and an epoch timestamp from the source.

```json
[{"run":"RUN_ID","seq":1,"stamp":1738367999,"kind":"delta","counts":[10000,2000,1000],"origin":"owner"}]
```

Counts are total input, included cached input and output. Use one stream type per run. A delta needs a stable unique sequence per addition. Cumulative totals must start from a known zero baseline with increasing sequence numbers. Use final for a single authoritative total. Label estimates with `"origin":"estimate"`. Repeating an identical row is harmless. Conflicts, counter resets and mixed origins reject the import. Late cumulative samples update the neighboring difference. Keep financial evidence and secrets outside the project.

## Configure prices before recording work

Use **Add price** or save the following fictional rate in a private file. Time bounds are inclusive start and exclusive end in UTC seconds. Prices are **millionths of one currency unit per million tokens**. USD 2 per million tokens is 2000000. The reference is a short label for your source.

```json
{"model":"fixture","source":"managed","currency":"USD","start":1735689600,"end":1767225600,"input":2000000,"cached":500000,"output":8000000,"reference":"example-2025"}
```

```sh
orvyn rates preview rate.json
orvyn rates approve "$DIGEST"
orvyn rates list
```

Review the exact preview digest. Use distinct intervals for price changes. Overlaps are rejected. Previously recorded entries retain their original rate or unpriced status. The example reading costs USD 0.025. Detail amounts are exact trillionths of the currency unit, with units ordered as uncached input, cached input and output. The summary displays decimal currency values. Use the exact source and model ID. Manager Fast turns use `codex-fast`. For an all-time run, compare the original USD receipt to a fully priced estimate in `original_minus_estimate_usd`. The `cost_by_origin` breakdown separates measurements reported by the provider, owner imports and estimates. Omit a rate when tiered fees or category rules cannot be expressed by this schedule.

## Authorize spending

Start with warnings. In **Review limit** or a local JSON file, choose `project` or `hub`. Both scopes apply to this single-project hub. The example uses USD cents.

```json
{"scope":"project","mode":"warn","cents":500,"reserve":50,"period":"month","zone":"UTC","currency":"USD","warnings":[50,80,95,100]}
```

```sh
orvyn budget preview limit.json
orvyn budget approve "$DIGEST"
```

Review the previous policy and replacement. Changing a policy invalidates launch approval for pending assignments. Check the provider before resolving them. Draft a fresh goal if the policy changes after drafting. The owner browser requires the hold and configured PIN. Disarm active goals before policy changes. Existing `budget set`, `budget spent`, usage, duration, context and stop checks remain independent. A legacy clear does not clear a Phase 12 policy.

- **warn** records reservations and sends local threshold notices without blocking starts.
- **estimate** reserves at least the configured amount per external assignment or manager turn. The largest applicable reserve wins, including any higher goal estimate. Actual charges can exceed this allowance. Review any work already in progress before enabling it.
- **hard** refuses external connectors without an enforceable maximum. Reconcile outstanding external operations first. Currently only local Ollama has a known zero API ceiling. A subscription percentage, estimate or owner attestation cannot guarantee an external cap.
- **off** deactivates this scope after review. History remains available.

A managed context compaction is a separate request named `compact-RUN_ID`. If the budget cannot fund it, the client skips the request. The threshold flag stays in effect. Check unresolved work under `insights reconcile`. An operation without a reservation amount appears as an unknown charge. Legacy reading-only caps still require positive headroom. Their checks include unsettled reservations and charges settled since the last reading. Keep owner readings and receipts consistent.

Warnings appear under Usage and in the local terminal inbox. Use the revision, period start in UTC seconds and threshold from the warning history with `orvyn insights acknowledge "$REVISION" "$START" 80`. Acknowledging a warning leaves all limits and reservations intact.

Use `orvyn goal settle "$RUN" 32 "$REFERENCE"` for an original goal turn, or `orvyn insights settle "$RUN" 32 "$REFERENCE"` for other reconciled work. One opaque reference covers one operation. Verify the provider outcome first, including interrupted manager turns. Use zero only with evidence. Never submit credentials. A late correction uses `orvyn insights adjust "$RUN" -10 "$CREDIT_REF" --reason refund`. The adjustment is a new entry and cannot refund more than the original net charge. Goal call and repair allowances remain unchanged. Keep provider-side billing controls enabled.

## Comparisons and forecasts

Before dispatch, run `orvyn insights classify 1 regression-small`. Choose a shared label only for genuinely comparable tasks with the same size band, gates, execution mode and effort. Inspect `orvyn insights compare --family regression-small --period all`. Unclassified tasks, incomplete chains and mixed models cannot support a recommendation. The recorded outcome is the first check result per attempt. Latency includes operator and publication waits through that check. Reviewed receipts cover cost comparisons. Adjustments appear separately in financial reports and contribute to the original task’s net cost and goal balance.

The report includes sample size, first-pass and eventual success, repair fraction, Wilson intervals and p10/median/p90 times. Recommendations need at least 20 priced tasks per model, 90% receipt coverage and conservative resampled savings and success bounds. Choose any changes manually through Worker Models and repeat required approvals.

The completion estimate uses comparable project history even when a goal filter hides earlier tasks. Next-wave simulation uses 500 deterministic samples and stops at dependencies or publication boundaries. Time ranges require 20 observations. Treat results with fewer than 50 held-out cases as experimental. Context ranges require six fresh, stable samples covering two minutes. Uncertainty ranges have no dispatch or refresh authority. Check the live queue for binding holds.

## Upgrade, recovery and limits

If you tested an unreleased Phase 12 build, preserve that private state before upgrading. Preview and approve policies again if their old review digests cannot be verified. Use the matching build for historical backup verification.

Stop all writers, back up the entire private state directory and preserve worktrees before upgrading every client together. Schema 13 links earlier goal reservations and receipts by run. Earlier attempts have no reconstructed token counts. Verify balances and restored holds on a disposable copy. Backups retain financial history and strip unapproved policy reviews. Recheck external activity after restoration before resuming.

Set `ORVYN_INSIGHTS_DISABLE` to a comma-separated list of `capture,presentation,recommendations` on relevant clients for a restricted rollout. These switches leave the spending gate active. Original measurements persist in the private database. To reduce chart storage for a settled run, use `orvyn insights compact "$RUN" --days 90`. Repeat while `repeat` is true. This combines older minute summaries into 15-minute intervals, retaining at least 90 days of minute history. Original sequences, category counts, price references and receipts remain available for late data and reconciliation. Monitor file size and the existing backup limit. For downgrade, stop and reconcile all work, preserve the upgraded database and restore the matching earlier code and pre-upgrade snapshot. Never lower the schema version manually.

## Validation scope

The implementation tests use disposable SQLite databases, local Git origins, protocol fixtures and Chromium. Run `python -m unittest tests.test_metering tests.test_automation.Automation.test_metered_turn tests.test_develop.Develop.test_usage_browser` from the checkout. The browser test requires the optional preview tooling. Repeat the Phase 11 recovery and budget tests before widening access.

The provider fixture covers a fresh managed thread. It cannot establish live provider billing, account-wide headroom, client-specific token semantics or native Android behavior. Validate those separately on each deployment. External hard limits remain unavailable until a connector can enforce a maximum. Prices use one flat schedule per source and model. Split unsupported service tiers into separate model identifiers only when the connector actually returns distinct identifiers.

The initial dashboard reads a consistent local snapshot on each refresh. It uses minute summaries and paginated evidence. Detailed history is retained until the owner archives the project. There is no automatic pruning, provider invoice sync or cross-project pooling. Cohort matching depends on the owner's labels. Forecasts stop at the next independently verifiable wave. Use a disposable project and warnings before applying limits to active work.
