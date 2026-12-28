# Phase 14 release audit

**Decision — hold the merge.** The owner requested local testing and left unverified release gates open. This review covers the preview at `35759cf` and corrections through `5235535` on `codex/phase-14`. The baseline on main was `3524e99`. No provider account was connected, no live pilot ran and no external publication was attempted through Connect.

[Master plan](phase-14-master-plan.md) · [Setup, examples and recovery](../connect.md) · [Connect tests](../../tests/test_connect.py)

## Findings and fixes

| Risk or gap | Change and local evidence |
| --- | --- |
| Stored instructions could change under an approved pin | Verify the stored digest, ID and version before using a skill. A corrupted dependency blocks its worker while unrelated workers retain access. |
| A second alias could bypass an unresolved write | Serialize external effects across the team store. A new write waits until prior sending or unknown records are resolved. A late response cannot overwrite reconciliation after restart. |
| A PR could be requested without comparing the exact heads | Require a recent authenticated comparison, bind it to the connection, lease and configuration, recheck both refs and verify returned draft refs. A moved branch fails before publication. A mismatched receipt leaves an unknown result. |
| Local state could retain active capabilities after restore | Verify package integrity and reject queued or sending operations, temporary shares, comparisons, transfer offers and tool inventories in backups. Store new credentials as encrypted private files with opaque database references. |
| Worker access lacked an authenticated path | A worker can request an explicitly shared snapshot through its live task inbox. Spoofed worker fields and revoked access fail in the disposable project test. |
| Setup checks did not always verify a destination | Check the account and selected channel or chat before delivery. Validate the destination on the returned receipt. Scope failures and revocation use the common authorization path. |
| Catalog layout exceeded the search target | Page matching results in groups of 48. Keep the total match count and previous and next navigation. |

## Milestone coverage

Each row records the local implementation and the outstanding acceptance work. A successful fixture establishes behavior for its inputs only.

| Milestone | Implemented and locally exercised | Open work |
| --- | --- | --- |
| 14.1 Registry | Private six-view menu, 13 starter skills, isolated project stores, schema 13 upgrade rollback and retry, legacy plugin access | Publisher, platform and compatibility filtering, complete viewer and playback disclosure sweep |
| 14.2 Accounts | AES-GCM file vault, PKCE loopback state check, aliases, grants, journal, lease and recovery checks | Provider-specific consent and scope verification, automatic refresh, upstream revocation, end-to-end cost settlement |
| 14.3 GitHub | Terminal repo selection, filtered issues, checks, branch and PR lists, source comparison, draft PR and replay | Live GitHub App installation, comments and edits, remote reconciliation after lost replies, end-to-end project walkthrough |
| 14.4 Google | Terminal file selection, bounded exports, saved draft diff and revision-bound Doc append | Browser picker, explicit Sheet ranges and selected slides, uploads and copy fallback, live shared-drive membership and movement tests |
| 14.5 Skills | Versioned data packages, assignment pins, requirement checks and template import | Full editor, model-backed isolated skill trials and resource-limit enforcement |
| 14.6 Chat | Tools menu, standalone mentions and slash commands, editable draft text, two-source task approval and scoped inbox sharing | Removable source chips, complete disclosure and estimate preview, multi-worker planning from attached evidence |
| 14.7 MCP and REST | Pinned HTTPS inventory, bounded input schema subset, approved calls and fixed GET | Stdio sandbox, streaming, private endpoint policy, full schema support, identity and cancellation evidence |
| 14.8 Packages | Local Ed25519 keyring, manifest and permission differences, rollback, API 1 schema, offline fixture runner | Hosted catalog, publisher governance and revocation, transitive dependency resolution, executable sandbox |
| 14.9 Messaging | Discord, Telegram and Slack identity, destination and acknowledgement fixtures | Live provider verification, Teams, mail search and delivery with recipient and attachment review |
| 14.10 Automations | Bounded rules, local simulation, signed GitHub label file ingestion, double deduplication, redacted notifications | Hosted receiver, general conditions and branching, persistent retry schedules, spend reservations, remaining workflow templates |
| 14.11 Teams | Sanitized effort and skill templates, disabled import, two-session workspace transfer and stale-session rejection | Multi-team index, shared-target publication lock, aggregate budgets, project templates, cross-device pairing and ownership recovery drills |
| 14.12 Release | Linux wheel checks, browser smoke test, migration rollback, stop and search timings, runbook | Remaining scenarios below, native Termux, remote phone and separately authorized live pilots |

## Provider scope

The common denial suite covers 17 registered adapters. Provider-specific identity fixtures exercise expected responses or failures. They cannot confirm real API versions, granted scopes, quotas, provider terms or account tiers.

- GitHub, Google Drive and Workspace exports, Discord, Slack, Telegram, MCP and REST have the boundaries in the [connector matrix](../connect.md#capability-matrix).
- GitLab reads project metadata and issues. Linear reads a selected issue. Notion reads page metadata. Figma reads file metadata. Sentry reads issue metadata. Vercel and Supabase read selected project metadata. Dropbox reads file metadata. Gmail and Outlook read selected message metadata. Broader workflows for each remain open.
- Bitbucket, Gitea, OneDrive, Microsoft Teams, Jira, Trello, Asana, Netlify, Railway, Render, Cloudflare, Firebase, PostgreSQL, MongoDB, Canva, Grafana, Datadog, n8n, Zapier, Make, general webhooks and executable local tools remain planned. The GitHub label file importer is limited to that event.
- OpenAI and Ollama retain existing Worker Models paths. Connect-specific support for those providers, Anthropic, Gemini and OpenRouter remains open.

## Mandatory scenarios

| Scenario | Evidence | Remaining acceptance condition |
| --- | --- | --- |
| A · Portability | Separate stores, digest pins, unknown schema rejection, backup capability checks | Complete private-data scan across project templates and second-device import |
| B · Isolation | Independent team IDs, post-transfer stale workspace denial, idle transfer gate | Shared-target concurrency and device interruption at each transfer boundary |
| C · Failure containment | Unknown write replay, stale lease, worker-specific damaged skill, MCP schema change, plugin failure | Full process crash and provider-side outcome reconciliation |
| D · Offline | Local registry and blocked connection tests, existing offline suites | Instrument every connector flow across restart, simulation and restore for zero egress |
| E · Untrusted data | Scoped snapshots, rejected signatures, untrusted instructions, revocation and logout | Exhaustive redaction checks on mirrors, viewers, recordings and private model disclosures |
| F · Concurrency | Serialized write claims, stop during blocked delivery and duplicate transition tests | Race two workers and a rule against a final budget allowance and verify settlement |
| G · Usability | 390 px Chromium skill assignment, package review, rule simulation and logout | End-to-end keyboard setup, revocation and stop on physical remote clients |

## Test evidence

During the audit, eight Python 3.12 regression groups ran 213 tests. 211 passed. The two optional Ollama inference and review tests skipped because there was no provisioned model. The final wheel was installed in clean target directories on Python 3.10 and 3.12. All 44 tests passed on each runtime, covering 37 Connect tests and seven targeted workspace, stop, backup and plugin tests. These overlap the broader regression groups. The full regression run preceded the last adapter edits.

The local SDK check runs with `python -m scripts.connect_fixture`. It stages the sample skill and metric plugin and tests the fixed GET example with a mocked response. The sample manifest also passed JSON Schema validation. Ruff and JavaScript syntax checks passed.

Run `python -m scripts.connect_benchmark` from the checkout with Chromium, Playwright and the Connect extra. The Linux host reported a Xeon Platinum 8573C and four CPUs of quota. Chromium was 156.0.8078.79. Each measurement excludes one warm-up and uses 30 samples. Other regression jobs were active.

| Measurement | p95 | Target |
| --- | ---: | ---: |
| Search 1,000 matching names, render all results before pagination | 779.8 ms | 300 ms |
| Search 1,000 matching names, count all and lay out the first 48 | 98.9 ms | 300 ms |
| Local stop commit with a simulated delivery held open | 30.0 ms | 1,000 ms |

The stop measurement ends at the local acknowledgement. It does not measure provider cancellation. A request in flight can still succeed. Retain the operation journal and follow the [recovery procedure](../connect.md#rules-teams-and-recovery) before retrying or rolling back.
