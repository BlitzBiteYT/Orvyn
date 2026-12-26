# Orvyn Phase 12 — Usage and Cost Intelligence

**Implementation master plan · Proposed for review**

Baseline [main at 023f8d9](https://github.com/BlitzBiteYT/Orvyn/tree/023f8d93e7c77246d9d1e4ed280030576039771b) after the Phase 11 audit. Sources include the [Phase 12 roadmap](https://github.com/BlitzBiteYT/Orvyn/blob/023f8d9/docs/roadmap/phase-12.md), [shared requirements](https://github.com/BlitzBiteYT/Orvyn/blob/023f8d9/MASTER_PLAN.md), [operations](https://github.com/BlitzBiteYT/Orvyn/blob/023f8d9/docs/operations.md), [provider contract](https://github.com/BlitzBiteYT/Orvyn/blob/023f8d9/docs/provider-automation.md) and [goal controls](https://github.com/BlitzBiteYT/Orvyn/blob/023f8d9/docs/goals.md).

The roadmap defines the outcomes and three mandatory acceptance checks. The schema, commands, thresholds, effort estimates and rollout sequence below are proposed implementation decisions. None of the new commands are available on this baseline.

## 1. Owner outcome and first walkthrough

An owner should be able to answer four questions from one private Usage page.

1. What did each worker consume, and which readings are missing?
2. How much has been charged, estimated and reserved? What can safely start next?
3. Which models performed well on comparable work, and how strong is the evidence?
4. When might this work finish or reach its context threshold? What needs my decision?

**First end-to-end demonstration.** Use a disposable Parallel project with W01, W02 and a simulated clock. Approve two independent tasks. Supply fixture pricing and an enforceable test allowance of USD 5.00. Record USD 3.40 in verified spend and USD 1.00 in outstanding authorizations for different work. Both workers request a maximum of USD 0.50. Exactly one starts, leaving USD 0.10 available. The second worker sees the binding scope and shortfall of USD 0.40.

Restart after the winning reservation. Show the same operation under recovery. Replay its measurements, including a duplicate across midnight. Settle the winner once at USD 0.32. The available balance becomes USD 0.28. Disconnect the provider. Historical numbers remain inspectable with dates, live quota becomes unavailable and no new work needing fresh readings starts. The owner can inspect alternatives without dispatching anything.

**Release scope.** One active project and writer per hub. Support project, worker, account, model, period and source filters inside that boundary. A project selector identifies the active project and can filter explicitly imported, read-only history if supported later. Cross-hub pooling, automatic model changes, continuous account polling and a billing service are outside this release. Do not advertise a global account balance when other clients can spend independently.

## 2. What already exists and where to extend it

| Baseline | Phase 12 integration |
| --- | --- |
| `native.reading`, `flush`, `monitor`, `context.py` | Preserve exact thread/turn occupancy and the 90% team barrier. Add a separate consumption parser before occupancy samples are coalesced. |
| `manager.py`, `local.py`, `cloud.py`, `automation.py`, paired returns | Attribute supported operations including M01 and repair turns. Record explicit gaps for connectors without a reliable meter. |
| `accounts.windows`, `orvyn account usage`, `orvyn usage W01` | Keep authorized, on-demand quota reads. Store minimal observation metadata and invalidate live readings on disconnect or identity change. |
| `metrics.history`, dashboard, `reporting.py`, `timeline.py` | Reuse task intervals and outcomes. Add true calendar periods independently of existing rolling 1/7/30-day views. |
| `operations.gate`, `ops_cli.budget`, `workflow.start`, `windows.py`, `scheduler.py` | Preserve worker, duration, usage, spend and stop checks. Add a single transactional spending decision shared by all chargeable paths. |
| `overnight.funding`, `goals.ledger`, `goal_actions`, `goal settle` | Link the existing run reservation once. Preserve the goal's approved call and repair allowances. Route settlement through one accounting service. |
| `owner.py`, `orvyn/web/owner.js`, `viewer.py`, `tui.py` | Add private controls and compact terminal summaries. Keep viewer data separately allowlisted and read-only. |
| `migrations.py`, `store.py`, `backup.py`, `policy.py`, `simulation.py` | Upgrade schema 12, protect recovery, isolate synthetic data and provide local-only analytics. |

**First engineering gate.** Write a connector capability matrix from installed client fixtures. For each client version identify operation ID, counter scope, category meaning, event identity, timestamps, finality, receipt support, enforceable maximum and cancellation behavior. Unknown capabilities stay disabled. Confirm the owner can still run the existing workflow with analytics off.

## 3. Measurements and attribution

Keep these facts separate in storage, reports, charts and dispatch decisions.

| Fact | Authority | Permitted use |
| --- | --- | --- |
| Current context | Validated current occupancy and effective window for one session | Context display, existing measured threshold behavior and advisory forecasts |
| Subscription quota | Latest authorized provider bucket and reset observation | Quota display and configured usage checks |
| Consumption | Validated provider counters or a clearly labeled local estimate | Token history and eligible pricing calculations |
| Estimated cost | Categorized quantities and a versioned rate | Planning, comparisons and warnings |
| Confirmed or attested spend | Unique provider billing evidence or separately labeled owner entry | Reconciliation within the proven scope and coverage period |
| Reserved exposure | Durable authorization for a specific operation | Dispatch capacity until reconciliation or verified non-execution |

Never convert subscription percentages, context readings, elapsed time or a subscription fee into API token charges. A measured token count can still have an unknown price. A missing value is null with a reason. Zero requires evidence.

### Capture contract

- Mint an operation ID before a chargeable action. Link to the project, task revision, attempt/run, goal, worker, session, provider, workspace/account alias, actual resolved model/version and action type. M01 work can have no task. Keep unassigned spend visible in its own group.
- Store an opaque account key independent of the worker slot. Preserve the original attribution when a worker changes accounts or models. Show requested and resolved models separately. Never combine two unknown accounts into a purported single account.
- Managed App Server events must match the job, thread and turn. The current `tokenUsage.last.totalTokens` occupancy path cannot establish incremental billing. Validate cumulative counters separately. A resumed thread needs a known baseline or a turn-specific final reading.
- For Ollama, accept only validated local inference counters. Show hardware or electricity assumptions separately if ever added. For Cloud, SSH, manual and tmux, require a supported returned measurement or scoped import. Never scrape terminal text. A handoff only verifies existing work and creates no new charge.
- Account reads remain explicit. Deduplicate identical bucket observations shared by workers. Preserve provider reset time and time zone. On reset display “Refresh to verify”. Revoke live status on disconnect, stale data, changed workspace or invalid account evidence.

### Idempotency and time

1. Validate source identity, bounded integer counts, timestamp, unit and counter semantics. Reject inconsistent category subsets. Quarantine contradictory duplicates with an audit reason.
2. Deduplicate using provider namespace, account, operation and stable event ID, or an adapter-defined sequence and epoch. Never use arrival time or token count alone. Without reliable identity, accept a single authoritative final total or mark a gap.
3. For deltas, count unique events once. For cumulative streams, order by source sequence and subtract the preceding validated baseline in the same epoch. A late sample replaces the adjacent derived intervals atomically. Counter decreases require verified epoch changes. A final summary reconciles earlier samples without adding a second total.
4. Record occurred and received UTC times. Use effective event time for attribution. If only a final total exists, book to the completion period and mark the granularity. Keep uncertain cross-period allocation explicit. Never distribute charges evenly by guesswork.
5. Build day, ISO Monday week and calendar month boundaries in the selected IANA zone, then query half-open UTC intervals. Handle 23/25-hour days, year changes and repeated local hours. Display-zone changes never change the budget calendar.
6. Return totals with measured, estimated, unpriced and missing operation counts. Worker groups plus M01 and unassigned must reconcile to the same filtered project total. Do not add overlapping groupings together.

## 4. Durable storage and upgrade

Use schema 13 if still available. Keep normalized facts authoritative and rebuild summaries from them. Proposed tables follow.

| Record | Key fields and invariants |
| --- | --- |
| `meter_operations` | Unique logical action, run or manager reference, immutable attribution, source capabilities, start/end, coverage and status |
| `usage_events` | Unique source event key, operation, epoch, sequence, observed/received timestamps, counter kind, categories, provenance and correction reference |
| `quota_observations` | Account alias, bucket/window, used percentage, reset, observed time and validity. Separate transient live identity from historical aggregates. |
| `rate_versions` | Provider, model/version, tier, currency, effective interval, unit denominator, decimal prices, source reference and approval identity |
| `cost_entries` | Operation, covered event interval, rate version, quantities, amount, currency, kind, receipt identity or correcting entry |
| `budget_policies` | Scope, currency, calendar, limit, mode, thresholds, revision, approver and activation time |
| `budget_reservations` and scope links | One logical exposure, unique operation, covered scopes and periods, maximum, state and settlement reference |
| `budget_alerts` | Unique policy revision, period, threshold and crossing, delivery status and acknowledgement |
| `usage_rollups` | Rebuildable period summaries keyed by dimensions, zone and source watermark. Never authoritative for a hard dispatch decision. |

Index operation/time, account/model/time, outstanding scope reservations and receipt identity. Keep transactions short. No provider I/O while holding SQLite writes. Use existing hub lease and write helpers. Bound queries and paginate operation detail. Avoid adding raw prompts, account emails, device tokens, terminal output or provider response bodies.

**Migration sequence**

1. Stop writers and verify a private schema-12 backup. Test clean, populated, interrupted and restored databases.
2. Import existing goal reservations and settlements by run ID exactly once. Convert cents exactly, requiring a declared currency before combining with new amounts. Keep existing owner readings as scoped observations. Preserve unknown and pending states. Verification-only handoffs have no exposure.
3. Retain legacy commands and limits. Show “history unavailable before upgrade” for absent telemetry. Never reconstruct usage from context samples. Compare old and new balances in a read-only reconciliation report.
4. Extend backup validation, schema manifests and restore tests. Strip live grants and credentials. Preserve audit evidence, price history and unresolved obligations. Recovery starts held with stale live readings. Reconcile external activity since the snapshot before any release.

## 5. Pricing and reconciliation

Use owner-reviewed, dated rate files with source and currency. Provide import preview, validation, approval and history. Disable automatic web lookups. Match exact provider, model/version, tier, category and effective timestamp. Reject overlapping active rates for the same key. Missing or ambiguous prices leave affected amounts incomplete.

Normalize disjoint billable categories. When cached input is included in total input, subtract it once before pricing uncached input. Apply the same rule to reasoning included in output. Under unsupported tier rules, display quantities without a fabricated total. Use exact decimal or integer arithmetic and explicit currency precision. Round only at the documented billing boundary. Round reservations upward. Keep currencies separate.

**Illustrative fixture rates per million tokens** — USD 2 uncached input, USD 0.50 cached input and USD 8 output. For 10,000 input including 2,000 cached plus 1,000 output, the estimate is USD 0.016 + 0.001 + 0.008 = **USD 0.025**. The UI must preserve sub-cent precision. A later price change leaves this entry unchanged.

Preserve the original estimate after settlement. Show billed amount and variance beside it. Each receipt can settle its covered operation only once. A cumulative statement needs an explicit coverage cutoff and mapping to included charges. Never count the same receipt, owner reading and reservation three times. Keep unmatched amounts in reconciliation. Record corrections as new linked entries with actor and reason. Treat refunds as confirmed adjustments.

## 6. Budget enforcement and warnings

Offer warning-only monitoring, estimated dispatch allowances and enforceable hard limits as distinct choices. Preserve legacy `budget spent` freshness and the existing five-minute quota checks. A hard limit requires a defensible maximum for every permitted effect, compatible units, known prior exposure and enforceable provider controls or equivalent bounded execution. A predicted spend, token average or best-effort cancellation cannot guarantee that maximum.

**Binding rule** — For every applicable scope and period, calculate available funds as cap minus covered spend minus other committed charges minus unresolved exposure. Use disjoint coverage. A request must fit every scope. Show the most restrictive reason. An account-wide guarantee needs control over external spend or an enforceable provider-side ceiling. Otherwise block hard mode for that scope.

### One authorization path

1. Resolve the current plan, approval, policy revisions, worker, model, operation identity and expected maximum on the hub. Cover direct starts, scheduled work, goal repairs, paired claims, Cloud submissions, manager requests, reviews, fallbacks and any other chargeable continuation.
2. In one serialized write, recheck lease, stops, recovery, context hold, task eligibility, caps and fresh readings. Claim the operation, task and all scope allowances together. Return an existing reservation on replay. Roll back all claims if any scope fails.
3. Commit intent before launch. Immediately before the external effect, revalidate the same identity and approval, excluding its own reservation exactly once. Deny changed or unavailable conditions. Never silently select a different model.
4. Persist acceptance and result against that operation. If the process dies between dispatch and receipt, retain the maximum as uncertain. Query by original reference where supported. Prevent a second launch until reconciliation.
5. Settle once using matching evidence. Release unused funds only after a verified final charge or proof of non-execution. A stop, timeout, expired window or restart alone never releases a reservation. On excessive actual spend, record the full charge, pause affected work and alert the owner.
6. At a period boundary, retain unresolved prior obligations. Reserve against every period that could bear the charge or defer the action until allocation is known. A reset never erases uncertainty. Policy reductions below committed exposure block new work. Relaxing an approved goal limit requires fresh review.

If authoritative telemetry disappears, pause new affected actions immediately and request safe interruption where required. Preserve checkpoints, ongoing evidence collection and recovery access. An emergency stop always wins. Keep Phase 11 call and repair counters independent of money. If a hard limit cannot be enforced, explain the missing capability and wait for the owner.

Default warning proposals are 50%, 80%, 95% and 100% of committed exposure. Let the owner customize them. Show projected warnings separately. Deduplicate across restart and repeated ticks. Deliver to the private inbox first. External summaries require existing opt-in and contain no account identity, source text or exact financial details by default.

## 7. Model comparisons and recommendations

Start with transparent cohort statistics. Freeze the comparison attributes before dispatch so outcomes cannot change the difficulty classification.

- Match project, task family, predeclared size band, acceptance profile, execution mode and comparable time range. Split by actual model version and effort. Keep manager planning, implementation, review and repair separate.
- Use one original task as the primary unit. Report first-pass verified success, eventual verified success, repair rate, median and p90 execution time and cost per verified success including failed attempts. Display waiting time separately from provider time. Define success by the same required gates for both models.
- Show counts of completed, failed, canceled, open, unpriced and mixed-model tasks. Count timeouts caused by the model as failures. Separate owner cancellations and incomplete observations. Attribute mixed-model chains to a separate group so the final worker never receives sole credit.
- Present billed and estimated comparisons separately. Require comparable pricing coverage and currencies for cost claims. Show sample size, period, coverage and a 95% Wilson interval for success. Show descriptive statistics below the recommendation threshold.
- Proposed initial gate for a recommendation is at least 20 comparable completed tasks per model, at least 90% usable observations for the recommended metric, and a meaningful improvement under a stated uncertainty test. For a cost recommendation, require a lower 95% bootstrap bound for savings above 10% and evidence that success falls by no more than five percentage points. Use task-level resampling with reproducible seeds. Suppress the suggestion if the evidence is inconclusive.
- Explain the recommendation in plain language, including disadvantages and missing evidence. Opening Worker Models is the only shortcut. A changed assignment or goal requires normal review and authorization. A recommendation can never launch, retry or change a model.

## 8. Forecasts that can decline to predict

**Completion time.** Begin with historical task durations for the same cohort. For running tasks sample remaining time conditional on elapsed time. Simulate ready waves respecting dependencies, path conflicts, slots, test capacity, current holds, window deadlines and bounded repairs. Use 500 deterministic samples initially. Report a median and p10–p90 range, sample count, assumptions and probability of missing the window. Avoid adding parallel durations serially. An unresolved publication, manual approval or provider outage limits the forecast to the next reachable stage.

**Context.** Use only current occupancy samples from the same thread, model, effective window and compaction epoch. Start with at least six fresh, distinct observations over two minutes, a latest sample under five minutes old and a stable positive trend. Estimate a range for occupancy at the next checkpoint and time to the configured threshold, capped at 90%. Reset on compaction, refresh, model/window change, discontinuity or disconnect. Hide unstable or stale predictions with a reason. Preserve the existing measured or manual flag as the sole trigger for context action.

**Validation.** Require at least 20 comparable completed tasks for initial time forecasts. Backtest chronologically using only history available at each prediction. Publish median absolute error and interval coverage against a simple cohort median baseline. If fewer than 50 held-out examples exist, label the feature experimental. If the proposed 80% range covers fewer than 70% of held-out outcomes, withhold that cohort's forecast pending recalibration. Never feed predicted costs or context into hard authorization.

## 9. Owner experience and commands

### Usage page

| View | Contents | Owner decision |
| --- | --- | --- |
| Overview | Current period, time zone, known spend, unconfirmed estimates, reservations, available allowance and coverage | Continue, inspect a hold or pause |
| Workers | Stacked token categories and per-worker history, M01 and unassigned rows, last measurement and source | Inspect a task or session |
| Accounts | Alias, workspace, returned buckets, observed time, reset and stale state | Request an authorized refresh |
| Costs | Rate version, category arithmetic, estimate, receipt, variance and unmatched entries | Review a rate or reconcile a charge |
| Models | Comparable tasks, distributions, success intervals, tradeoffs and exclusions | Review model settings |
| Forecasts | Next stage, completion range, context trajectory and missing prerequisites | Review scheduling or scope |
| Budgets | Scope, period, warning levels, binding limits, open reservations and policy diff | Confirm a policy revision or inspect recovery |

Use one filter state for charts, accessible tables and exports. Display the selected zone and currency prominently. Show gaps as gaps. Provide text equivalents for colors and keyboard navigation. At 390 px stack summaries and provide scrollable tables. Add compact TUI rows and a morning report section with verified spend, pending exposure, missing measurements and the next owner decision.

Refresh from a local sequence cursor every few seconds while visible. Pause background refresh on hidden pages. Resynchronize from a consistent snapshot if the cursor expires. A repaint must never request provider data. Cap chart points and paginate details. Proposed performance gate on a documented reference host is a warm 31-day overview under 500 ms at p95 over 100,000 usage events, with no dropped stops or stalled dispatch under concurrent reads. Measure lower-end clients separately.

### Proposed CLI examples

```sh
orvyn insights summary --period month --zone Europe/London --json
orvyn insights workers --period week --account studio --model MODEL
orvyn insights costs --run RUN
orvyn insights compare --family regression --period month
orvyn insights forecast --goal 12
orvyn insights reconcile --list
orvyn rates preview rates.json
orvyn rates approve DIGEST
orvyn budget preview policy.json
orvyn budget approve DIGEST
```

Preserve existing `usage`, `account usage`, `budget set`, `budget spent`, `budget list`, `budget clear` and `goal settle` behavior where compatible. Route every mutation through the same policy service. Legacy commands cannot bypass a newer hard limit. Provide stable JSON fields for value, unit, provenance, coverage, observation time and reason. Keep exports private and opt-in. Sanitize spreadsheet formulas and use opaque identifiers.

### Authority and privacy

- Authenticated local owners can inspect private financial history. Browser mutations require a valid session, CSRF validation, exact payload confirmation, lease check and configured PIN. Audit changes and actor identity.
- Public viewers receive only explicitly permitted aggregate operational status. Exclude account IDs, balances, billing references, rates and private history from viewer JSON, DOM, playback, diagnostics, notifications and plugins. Reject mutations on the server.
- Paired workers can submit only scoped measurements for a verified assignment. They cannot set prices, attest project spend or see other workers' financial data. Keep existing mobile restrictions.
- Offline dashboards, comparisons, reports, rates and forecasts read local data only. Bundle chart assets. Disable network refresh, remote pricing, external notifications and background sync. Simulation uses a separate database with obvious labels and no live billing effects.
- Propose 90 days of detailed chart samples and 24 months of daily summaries by default. Preserve the minimum event identities, attribution, rates, correction history and outstanding evidence needed for reconciliation. Never delete an unresolved obligation. Make retention changes explicit and test late replay after compaction.

## 10. Build order

Estimates assume one engineer, existing connector contracts and no new hosted service. Re-estimate after the capability review. Live provider validation is separate.

| Milestone | Depends on | Engineer-days | Exit evidence |
| --- | --- | ---: | --- |
| M0. Connector inventory and fixtures | Existing main | 2–3 | Capability matrix, event replay fixtures, simulated clock, baseline checks |
| M1. Ledger and migration | M0 | 4–6 | Schema upgrade, unique operations, goal balance parity, verified restore |
| M2. Telemetry and calendars | M1 | 5–7 | Exact attribution, duplicate and late replay, quota freshness, time-zone tests |
| M3. Rates and reconciliation | M2 | 4–6 | Dated pricing, partial coverage, receipts and immutable historical estimates |
| M4. Shared budget authorization | M1–M3 | 6–9 | All chargeable entry points guarded, crash and contention drills, spend warnings |
| M5. Owner analytics | M2–M4 | 5–7 | Live charts, filters, CLI, TUI, exports, reports and permission tests |
| M6. Comparisons and forecasts | M2, M3, M5 | 5–8 | Matched cohorts, uncertainty, suppression, reproducible backtests |
| M7. Release audit and pilot | All | 4–6 | Installed builds, mode matrix, performance evidence, recovery and owner runbook |

**Total planning estimate — 35–52 engineer-days**, approximately 7–10½ full-time weeks before live pilot scheduling. The main uncertainty is whether each provider exposes reliable billable categories and a provable maximum. A connector with no such evidence can ship analytics with explicit gaps and hard dispatch disabled.

**First three changes to implement**

1. Add a scripted provider and clock replay harness in `tests/test_metering.py`. Include counter resets, account changes, cumulative and delta sources, ambiguous launches and missing receipts. Record existing goal balances before touching the schema.
2. Add proposed `orvyn/metering.py` and the schema migration behind a disabled capture switch. Import goal obligations and run old/new balance comparison during upgrade tests.
3. Add a single managed turn with validated consumption, one dated fixture rate and an owner-only CLI breakdown. Verify duplicate replay and a real backup/restore before expanding to additional providers or introducing enforcement.

## 11. Pre-merge acceptance plan

### Mandatory roadmap scenarios

| ID | Procedure | Required proof |
| --- | --- | --- |
| A. Month boundary and rate change | Replay W01 and W02 events immediately before and after local midnight on the first of a month. Duplicate and reorder the stream, restart, then publish a new price. Repeat in UTC and a DST zone. | Identical totals after replay, every event counted once, worker and project sums reconcile, correct period boundaries, prior estimate and original rate unchanged |
| B. Disconnect and offline | Disconnect telemetry during a turn and let the last quota expire. Open every analytics view, export and forecast in Offline Mode with network calls monitored and denied. | Historical facts retain timestamps, unknown current quota and unpriced cost remain unavailable, forecast suppressed, required caps hold, zero external requests |
| C. Last allowance race | Synchronize two independent dispatch transactions against the walkthrough's final allowance. Crash after claim, before launch and after acceptance in separate runs. Retry messages and settlement. | Exactly one funded operation, at most one effective launch, no automatic replacement, durable reservation after restart, one settlement and correct balances |

### Additional release gates

- **Accounting** — Verify partial categories, cached input, nested reasoning, fractional cents, month-end rates, currency mismatch, mixed accounts, uncertain allocation, negative corrections, duplicate receipts, unmatched external spend and old events after retention.
- **Authority** — Exercise viewer and expired owner credentials against every endpoint. Change the approval payload and replay an old nonce. Seed fake secrets in provider metadata and check all export, playback and notification surfaces.
- **Dispatch** — Race hub and project caps, manual and scheduled starts, repairs and manager calls. Test policy changes during launch, stop followed by immediate clear, stale readings, unknown provider ceilings and an over-limit receipt.
- **Continuity** — Repeat the Phase 11 two-worker barrier while accounting is delayed. Verify a forecast cannot refresh a session, interrupt work, approve a plan or change a worker model. Preserve emergency controls even if analytics storage fails.
- **Forecast quality** — Include sparse cohorts, zero successes, canceled work, compaction, changing context windows and parallel dependencies. Verify estimates disappear under invalid evidence and show sample counts when present.
- **Compatibility** — Run Relay, Parallel, Context, Offline, simulation, scheduled work, paired returns, real terminal mirrors, replay and Develop tests. Build and install wheels on Python 3.10 and a current supported version. Validate CLI operation without optional dependencies. Record native Termux and live-provider limitations separately.
- **Recovery** — Rehearse schema-12 upgrade, interrupted migration, backup, restore, stale live readings, reconciliation and rollback. Confirm that restored credentials and execution grants cannot authorize dispatch.

### Release and rollback

Enable capture first in simulation, then run shadow accounting on a disposable project. Compare against independently verified receipts. Enable owner views and warnings next. Activate hard limits only after connector-specific maximums and crash recovery are proven. Enable forecasting by cohort after backtesting. Require explicit approval for any live paid pilot.

Keep capture, presentation, recommendations and enforcement independently controllable. Disabling analytics must never remove an active hard limit. If authorization is unavailable, stop affected launches and leave inspection and reconciliation accessible. For a downgrade, stop all writers, export outstanding obligations, preserve the current database and restore matching code and pre-upgrade state. Reconcile every post-backup provider effect before reopening dispatch.

**Merge blockers** include duplicate charges or releases, lost reservations, monetary unknowns displayed as zero, silent rate rewrites, unguarded chargeable paths, offline traffic, unauthorized financial disclosure, automatic model switching and context actions driven by predictions.

**Definition of done.** The owner can trace a displayed total to its source and rate, understand exactly why work is waiting, compare models with visible evidence and recover from interrupted spending without guessing. Publish the owner guide, connector support matrix, migration and rollback instructions, test results, skips and release decision alongside the implementation.
