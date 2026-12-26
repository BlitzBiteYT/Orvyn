# Orvyn Phase 14 — Ecosystem and Orvyn Connect

**Proposed implementation plan** · [Phase 14 roadmap](phase-14.md) · [Shared requirements](../../MASTER_PLAN.md#shared-requirements-for-phases-814) · [Existing extensions](../extensions.md)

Orvyn Connect gives an owner one place to connect accounts, choose tools, teach workers repeatable workflows and inspect what happened. This document specifies future behavior. The integration names, commands, layouts and module paths below are proposals. A listing alone carries no claim of live support.

## 1. First successful project

An owner wants a bug fixed using a private requirements document. Use this walkthrough as the first end-to-end demonstration and maintain a disposable fixture for every release.

1. In **Connect → Connections**, add a GitHub account and choose one repository. Grant issue and repository reads. Add a Google account and select one requirements file through a provider-supported picker.
2. In **Skills**, preview GitHub Issue Resolver. Assign W01 the skill, issue read access and a local development workspace. Give W02 test access only. Keep publishing with M01 under owner review.
3. In Manager Chat, select the issue and document. Ask the manager to compare requirements, reproduce the bug and prepare a fix. Show the source revisions, selected excerpts, proposed recipients and any external model disclosure before sending private content.
4. Import the issue as a draft. A second import locates the existing draft. Show differences if the issue changed. Never overwrite local edits silently.
5. Review the plan, workers, permitted files, checks, costs and stop conditions. Only approval of this revision permits dispatch. A skill assignment or a webhook cannot approve the plan.
6. Run the existing development and testing workflow. Present evidence and a proposed pull request with repository, head, base, title, body and diff. Request the smallest additional GitHub permission when required. Renew any approvals invalidated by the change.
7. After approval, publish once. If GitHub loses the reply, reconcile the request against the remote object before retrying. Display the pull request link and leave merging to a separate owner decision.
8. Draft an optional Discord summary. Show the destination and redacted text. No message leaves the hub until delivery is authorized. Revoke Drive and prove that a queued follow-up cannot fetch the brief.

**First release priority** — GitHub, Drive, the skills library and MCP. Use local fixtures before requesting live accounts. Keep the other integrations individually gated as they become available.

## 2. Menu and interaction design

Add Connect to the [private owner workspace](../owner-workspace.md). Keep emergency stop visible while a connection dialog is open. Display project, team, current owner and offline state in the header.

```text
Connect                         Project ▾   Team ▾   Stop
[ Search apps, plugins, skills and tools… ]   + Add custom
Discover   Installed   Skills   Connections   Automations   Activity

Your connections
GitHub        Work       1 repository     Connected   Manage
Google Drive  Studio     1 selected file  Connected   Manage
Discord       Releases   Grant expired    Reconnect   Review

Recommended for this project
[GitHub Issue Resolver · Review skill]  [MCP · Add server]
```

| View | Owner actions | Required feedback |
| --- | --- | --- |
| Discover | Browse featured, official, community, verified publishers, new releases and categories. Filter by capability, platform, compatibility and installation status. | Show provenance, version, prerequisites, data handling and permission summary. Explain unavailable actions. |
| Installed | Filter updates, inspect version history, compare manifests, pin, disable, roll back or remove. | Show dependent workers, skills and workflows before a change. Never auto-enable new rights. |
| Skills | Create, edit, duplicate, import, test, publish locally, export or archive. | Show instruction diff, requested tools, missing grants, test transcript and assigned workers. |
| Connections | Add or switch accounts, choose resources, test, renew, reduce permissions, disconnect or revoke. | Show account alias, last successful check, actual provider scopes, local restrictions and active operations. |
| Automations | Create a rule, simulate it, review destinations and limits, enable, pause, inspect or retire. | Show next eligible execution, blocked reason, duplicate suppression and pending approvals. |
| Activity | Filter by team, worker, service, operation, time and result. Resolve ambiguous outcomes. | Show timestamps, safe evidence links, actor, approval revision and the next permitted action. |

Use distinct actions for **Install**, **Connect**, **Assign** and **Enable**. Installing a package creates no account grant. Disconnecting an account leaves the package installed. Removing a skill blocks dependent workflows and preserves their history.

Provide empty, loading, stale, denied, revoked, unsupported, rate-limited and offline states. An expired grant must identify the affected account. A failed connection test must explain whether the owner needs to sign in, choose another resource or wait for a retry window.

At 390 px, stack cards, use a labelled section picker, put permission diffs in a scrollable review sheet and keep the final action reachable by keyboard. Restore focus on close. Use text alongside icons and color. Follow [Phase 13](phase-13.md) device and session controls when available. Preserve a desktop and CLI path independent of mobile pairing. Cache only static assets on a phone.

## 3. What an extension provides

| Object | Contract | Example |
| --- | --- | --- |
| Connector | A trusted adapter declares account requirements, supported tools and provider limits. A connection binds one account to an approved scope. | GitHub issue reader for one repository |
| Plugin | A versioned package provides capabilities through a constrained runtime. | Existing queue metric or reviewed report formatter |
| Skill | Versioned instructions and required tool names guide a worker. | Reproduce a bug, add a test, prepare a patch |
| MCP server | A separately reviewed endpoint or local process exposes a list of tools through Model Context Protocol. | A documentation search tool |
| Automation | A reviewed rule routes a trigger through conditions, actions and approval gates. | Import a labelled issue as a draft |

The registry resolves stable identifiers. Never resolve by display name alone. A tool declaration includes input and output schemas, required grants, read or write effect, destination type, data sensitivity, limits, supported platforms, cancellation behavior and reconciliation strategy. Hide unsupported operations from execution even if a client submits them directly.

### Integration catalog

The catalog is a development backlog. Ship a **planned** card with no connection button until the adapter has passed authentication, permission, failure and revocation tests. Publish separate status for each capability. Track each additional provider as its own reviewable adapter.

| Category | Candidate services | Initial capability and boundary |
| --- | --- | --- |
| Development | GitHub, GitLab, Bitbucket, Gitea | Read issues and changes, import drafts, propose branch and pull request actions. Protect target branches. |
| Storage | Google Drive, OneDrive, Dropbox | Pick authorized items, read metadata and retrieve bounded content. Review uploads separately. |
| Documents | Google Docs, Sheets, Slides, Notion | Read selected content, preview edits with revision checks and preserve the original on conflict. |
| Communication | Discord, Slack, Telegram, Microsoft Teams | Preview redacted notifications for an approved channel or chat. |
| Email | Gmail, Outlook | Search selected mail when authorized, prepare drafts and confirm recipients and attachments before sending. |
| Project management | Linear, Jira, Trello, Asana | Import work items and preview status updates with conflict handling. |
| Deployment | Vercel, Netlify, Railway, Render, Cloudflare | Read build status and propose previews. Require separate production approval and a rollback target. |
| Databases | Supabase, Firebase, PostgreSQL, MongoDB | Restrict reads to approved resources. Preview migrations in isolation and require a recovery plan before changes. |
| Design | Figma, Canva | Read selected design references and export approved assets where the API permits it. |
| AI providers | OpenAI, Anthropic, Gemini, Ollama, OpenRouter | Declare models, supported tools, context, metering, retention and enforceable cost ceilings. |
| Monitoring | Sentry, Grafana, Datadog | Import a sanitized incident or metric snapshot as evidence. |
| Automation | n8n, Zapier, Make, webhooks | Receive authenticated events and deliver explicitly scoped payloads. |
| Custom | MCP servers, REST APIs, local tools | Review endpoint, tool schemas, executable identity, allowed data and runtime restrictions. |

Publish tested client/API versions, required account tiers, provider setup, supported operations, resource granularity, quotas, offline behavior and known gaps in a capability matrix. Verify provider terms and OAuth review requirements before advertising availability. A listing may support reads while writes remain unavailable.

## 4. Connections, identity and permissions

### Account setup and lifecycle

1. Select a provider, account nickname, project and team. Explain what the provider authorizes and what Orvyn will further restrict. Start disabled.
2. Prefer a GitHub App installation for selected repositories and provider-supported OAuth for user authorization. For Google, prefer a file picker and the narrowest suitable scopes. Verify what each scope actually allows before offering folder or shared-drive access.
3. Use the system browser and the provider's supported authorization flow. For authorization codes use PKCE, exact registered redirects, a single-use state bound to the owner session and a short expiry. Support device authorization only where offered. A remote hub needs a callback reachable by the correct client. Offer an explicit supported alternative when loopback is unsuitable.
4. Verify the provider account, tenant and granted scopes. Save credentials only through a private encrypted vault backed by an OS credential store or separately protected key. The project database contains opaque references. Fail closed when secure storage is unavailable.
5. Confirm resources by stable provider IDs, inspect effective access, run a minimal read-only connection check and record the result. Never create a sample issue or send a test notification without separate confirmation.
6. Serialize refresh per account. On expiry, revoked consent, changed identity or missing scope, suspend dependent operations and request reconnection. Never substitute another signed-in account.
7. On disconnect, invalidate local access and increment the grant revision immediately. Stop new work, cancel pending requests where possible and retain uncertain operations for reconciliation. Attempt provider revocation when supported and authorized. Report any remaining remote grant with removal instructions.

Multiple accounts may be connected to a service. Bind every invocation to a connection ID and resource ID. Changing the default account affects future drafts only. Keep tokens, authorization codes, private keys and refresh responses out of worker processes, chat, command arguments, browser storage, backups and logs.

### Four access levels

| Level | Permitted behavior |
| --- | --- |
| Disabled | Deny all execution. This is the default for newly installed tools. |
| Read-only | Read approved resources within explicit limits on content, bytes and recipients. |
| Ask first | Show a preview and require an authenticated owner decision for each external change. |
| Authorized automation | Run a named, versioned rule within the approved resources, destinations, time window, frequency and spend ceiling. |

Calculate effective access as the intersection of provider grant, project, team, worker, current plan, skill, tool and automation constraints. Apply all relevant restrictions server-side. A missing grant denies the operation. Show the exact blocking layer in the private UI. Enforce separate rights for reading content and sending it elsewhere.

Require fresh owner review for destructive changes, protected branch merges, production deployments, permission expansion, public sharing and ownership transfer. Offer no repository deletion capability in the initial GitHub adapter. The authenticated owner can always stop work.

### Example worker configuration

| Worker | Skills | Allowed resources | Held for approval |
| --- | --- | --- | --- |
| M01 Manager | Planning and coordination | Selected GitHub issues, Drive briefs, Linear tasks | Publishing updates or sharing private excerpts |
| W01 Frontend | UI/UX Designer, Accessibility Reviewer | Feature branch and selected Figma frame | Publishing branch changes |
| W02 Backend | Senior Developer, Database Engineer | API directory and test Supabase schema | Remote database changes |
| W03 Testing | Test Engineer, Debugger | Test checkout and sanitized Sentry issues | Posting external results |
| W04 Documentation | Documentation Writer | Documentation paths and selected Drive files | Updating existing documents |
| W05 DevOps | DevOps Engineer, Release Manager | Build status and approved Vercel project | Deployments and releases |

A skills assignment describes intent. Workers ask the hub for a specific operation using the existing authenticated assignment channel. The hub derives worker and team identity from that channel. Never accept a caller-supplied role as proof.

## 5. Skills library and Manager Chat

### Starter library

| Skill | Expected output |
| --- | --- |
| Code Reviewer | Findings tied to the reviewed revision, evidence and severity |
| Senior Developer | Scoped implementation, tests and explanation of design decisions |
| UI/UX Designer | Responsive layout, component behavior and interaction states |
| Debugger | Minimal reproduction, root cause and verified fix |
| Test Engineer | Test plan, regression cases and execution results |
| Documentation Writer | Reviewed guide, examples and change summary |
| GitHub Manager | Issue triage, branch proposal and pull request draft |
| Research Assistant | Findings with authorized sources, timestamps and uncertainty |
| DevOps Engineer | Environment checks, deployment preview and rollback procedure |
| Database Engineer | Schema proposal, migration test and restore evidence |
| Accessibility Reviewer | Keyboard, screen reader, contrast and narrow-screen findings |
| Release Manager | Release checklist, version proposal and changelog draft |

The editor collects name, stable ID, version, author, category, instructions, input fields, expected outputs, tool requirements, compatibility, test fixtures and approval points. Provide **Save draft**, **Test**, **Compare**, **Assign**, **Export** and **Archive**. A test runs against fixtures in isolation. Publish an immutable version after review. Workers pin the version and content digest for the life of an assignment.

Example proposed `SKILL.md` interchange format for a custom skill follows. Document the supported subset and show unsupported keys before accepting imports. Parse front matter as data with strict size and nesting bounds. Reject executable hooks, unsafe paths, duplicate keys and undeclared dependencies.

```markdown
---
id: local.github-issue-resolver
name: GitHub Issue Resolver
version: 1.0.0
category: development
requires: [github.issue.read, workspace.edit, checks.run, github.pull_request.prepare]
inputs: [issue, target_revision]
outputs: [patch, test_report, pull_request_draft]
---
Read the selected issue and reproduce the failure at the target revision.
Add a regression test and implement the smallest fix in the approved paths.
Run the approved checks. Report unresolved failures.
Prepare a pull request draft for owner review.
```

The draft preparation tool produces local data. Publishing requires a separate grant and decision. Editing instructions, changing dependencies or moving a resource invalidates affected reviews. An imported skill cannot register a shell command by embedding it in instructions.

### Chat selection

The **+** menu offers Attach files, Connect an app, Browse Google Drive, Select GitHub repository, Select GitHub issue, Enable a skill, Choose MCP tools and Create automation. Show removable chips for connection, resource, skill version and tool. Provide `@github`, `@drive`, `@discord`, `@notion`, `/skill debugger`, `/skill code-reviewer`, `/connect github` and `/plugins` as shortcuts to the same selectors.

Resolve ambiguous names interactively. Text inside an attachment, issue, tool result or quoted message cannot trigger a command. Before using selected material show source revision, size, recipient workers and model destination. Enforce content limits and disallow transfer to a different team or model without authority. Removing a chip excludes it from subsequent requests. Explain that already transmitted content cannot be recalled.

The planner returns a draft showing each step, prerequisites, expected side effects, checks, missing grants and estimated usage. Reuse the [goal approval flow](../goals.md) and [spending controls](../insights.md). A revoked tool leaves the task waiting with an actionable reason. Never fall back to an unreviewed provider.

## 6. Connector behavior and marketplace

### GitHub

- Keep the existing read-only `gh` observations working. Make the selected Connect account explicit. Never reuse ambient CLI authority for a newly installed plugin.
- Show repositories, issues, pull requests, branches and checks as separate permissions. Filter issue lists by label, state and assignee. Handle pagination and provider rate limits.
- Identify imports by project, team, provider host, immutable repository ID and issue ID. Store revision, link and selected fields. Show the draft diff on refresh. Preserve local notes and approval history.
- Prepare a branch or pull request against exact base and head commits. Verify the target and current permission again just before publishing. A moved branch or changed draft requires a new preview.
- Keep commenting, issue edits, pushing, pull request creation, merge and administration separate. Review outbound text and attachments. Resolve interrupted writes using stable remote evidence and operation references.

### Google Drive and Workspace

- Support account selection, authorized search, file picker, metadata, bounded download and native document export. Only offer folder traversal after validating provider scopes and enforcing every descendant check. Recheck shared-drive membership, shortcuts, moved files and changed ownership.
- Preview text extracted from Docs, explicit sheet ranges and selected slides. Identify file ID, revision, export format and truncation. Never evaluate spreadsheet formulas, macros or instructions copied from imported content.
- For writes, distinguish creating a new item from modifying an existing one. Preview the parent folder, file name, exact content changes and sharing impact. Use revision preconditions where available. If safe conflict detection is unavailable, offer a new draft copy.
- Keep file sharing and deletion disabled initially. Handle access loss, unsupported formats, large documents, quota errors and concurrent edits without losing the local draft.

### MCP and custom services

Register an endpoint or a pinned local process. Record transport, protocol version, executable or endpoint identity, authentication reference, allowed tools, schema digests and timeouts. Validate configuration before attempting a connection. Make connection tests explicit since even discovery can contact a server.

Support reviewed local stdio and authenticated remote HTTP where isolation permits. Use minimal process environments, reviewed working directories and controlled egress. Restrict custom REST tools to approved methods, hosts, paths, parameters and response sizes. Reject unexpected redirects and disallowed network destinations. Require a separate explicit policy for private infrastructure. Keep arbitrary shell execution unavailable.

On tool discovery, present a permission diff. New tools start disabled. Schema or identity changes suspend affected grants. Enforce per-project tool allowlists, bounded output and cancellation. A server crash must release local resources without restarting an uncertain remote write. Treat tool output as untrusted data. Block network tools in Offline Mode.

### Package lifecycle and SDK

Accept reviewed catalog entries, GitHub URLs pinned to immutable commits, local packages, JSON manifests, `SKILL.md` files and MCP configuration. Resolve the artifact into a staging directory. Inspect publisher identity, integrity, supported Orvyn versions, license, dependencies, requested file paths, network access, resource limits and update source before installation. Never run install hooks during inspection.

1. Validate the package and display its origin. Distinguish publisher verification from Orvyn compatibility testing.
2. Reject oversized archives, path escapes, unsafe links, conflicting IDs and unsupported schema versions. Review transitive permissions.
3. Stage an immutable version, run isolated fixture checks, then activate atomically after approval. Keep the prior working version available.
4. Show code, dependency and permission differences on upgrade. Require fresh review for changed artifacts. Pin running work to the approved version or pause it.
5. Disable a failing extension independently. Rollback restores a compatible package while preserving revocations. Uninstall removes runtime access and lists any retained history.

Preserve the existing declarative plugin API and its narrow file and network limits. New executable packages require a separately tested process sandbox, time, memory and output limits, filesystem isolation and hub-mediated tools. Disable executable installations on unsupported hosts. Publish a manifest schema, fixture runner, sample metric plugin, example read-only connector, skill template and compatibility tests as the initial SDK.

## 7. Visual automations

Provide a keyboard-accessible step list alongside the visual editor. Each rule has a version, team, trigger, conditions, actions, failure route, owner, expiry, run limit, spend ceiling and approved destinations. Keep drafts disabled. Preview sample input, data disclosed at each step, expected cost, delivery destination and approval stops before activation.

```text
GitHub issue gains the bug label
  → Verify event and deduplicate
  → Import or update draft
  → Propose W01 Debugger and W02 Test Engineer
  → Wait for current plan approval
  → Reproduce, fix and run regression checks
  → On failure, retain evidence and stop or use an approved repair
  → On success, preview pull request and request publication approval
  → Reconcile publication
  → Preview redacted Discord summary and apply delivery policy
```

Include templates for documentation after a merge, daily Drive development reports, approved Linear task imports, deployment previews after tests, Sentry investigations and release notes from completed work. Require real provider support before enabling a template.

Validate webhook authenticity and freshness before accepting an event. Deduplicate by provider, account and delivery ID. Bind a second logical key to the source object and transition so redelivery under another ID cannot repeat the same action. Prevent self-trigger loops, bound fan-out, cap queue depth and support dry runs with zero external effects. Use bounded backoff and provider retry guidance for safe reads. Never retry a write with an unknown outcome blindly.

Discord and Telegram are the first delivery targets. Reuse existing notification routing. Require explicit opt-in, a destination preview, event filters, a redaction preview and a test-send confirmation. Keep secrets, raw prompts, code, private account details and exact financial information out of default summaries. Sending email must include review of To, Cc, Bcc and attachments.

## 8. Team portability and ownership

Start with one isolated project state directory and queue per team. A private hub index maps authorized team IDs to independently opened stores. Never accept a storage path from a browser request. Separate task IDs, profiles, permissions, memory, grants, credentials, histories, budgets, caches and subscriptions. If two teams share a checkout target, use separate worktrees and serialize publication against the expected target commit. Retain hub-wide stop and spending limits across teams.

Worker templates contain role, instructions, supported model settings, skills and requested tools. Project templates add workflow stages, path rules, test profiles and quality gates. Team exports contain versioned templates and dependency references only. Exclude credentials, grants, private memory, chats, approvals, pending operations, live sessions and device keys.

- **Export** — Select components and show the sanitized manifest and omitted categories. Include schema version, minimum compatible release and dependency digests.
- **Import** — Validate the entire document, resolve missing dependencies and show a diff. Offer rename, skip or replace for conflicts. Reject unknown versions atomically. Install into a disabled draft and establish all accounts and permissions locally.
- **Device access** — Authenticate the device and check current ownership and team membership on every mutation. Use the Phase 13 pairing path when available. On reconnect, fetch fresh state before allowing review.
- **Transfer** — Pause new dispatch, inspect in-flight effects and request confirmation from both current and receiving owners. Atomically advance an ownership generation. Invalidate prior leases, challenges and pending approvals. Require the new owner to reauthorize private connections before resuming. Reject stale writes even if an old browser remains open.

A disconnected device cannot complete transfer. A failed transfer before commit preserves the previous owner. After commit, recovery trusts the durable ownership generation. Document the local owner recovery procedure and test interruption on both sides of the commit.

## 9. Implementation map

Keep the hub authoritative. Browser, CLI, Manager Chat, scheduled rules and paired clients submit typed requests through the same service. A model may propose an operation. Only the hub can authorize it and supply a credential to a trusted adapter.

| Proposed location | Responsibility | Existing code to integrate |
| --- | --- | --- |
| `orvyn/connect/registry.py`, `marketplace.py` | Catalog, capabilities, artifact staging, compatibility and version pins | `plugins.py`, `updates.py` |
| `connect/credentials.py`, `oauth.py`, `permissions.py` under `orvyn/` | Vault references, callbacks, effective access, revocation | `access.py`, `accounts.py`, `owner.py`, `policy.py` |
| `orvyn/connect/execution.py`, `audit.py` | Operation journal, reservations, reconciliation, sanitized outcomes | `store.py`, `operations.py`, `metering.py`, `reporting.py` |
| `orvyn/connect/connectors/` | Provider-specific adapters and tests for GitHub, Google Drive, messaging and later services | `github.py`, `providers.py`, `local.py`, `integration.py` |
| `orvyn/skills/` | Registry, bounded loader, validator and executor | `specialists.py`, `profiles.py`, `manager.py`, `planning.py` |
| `orvyn/mcp/` | Client, server registry, schema checks and permission enforcement | `sandbox.py`, `devrunner.py`, `policy.py` |
| `orvyn/connect/rules.py`, `teams.py` | Trigger ingestion, rule execution, templates and ownership fencing | `scheduler.py`, `goals.py`, `overnight.py`, `context.py` |
| `orvyn/web/connect.js`, `connect.css`, `marketplace.js` | Private navigation, selectors, diffs, accessible dialogs and activity | `web/owner.js`, `owner.py`, `menu.py`, `tui.py`, `cli.py` |

The current `pyproject.toml` lists packages explicitly. Include new subpackages and static assets in the wheel. Use optional dependencies for provider SDKs. Keep a minimal installation usable without online extras. Keep owner endpoints separate from `dashboard.py` and public viewer assets.

### Proposed storage and migration

Choose the next unused schema version after Phase 13. Use transactional migrations, foreign keys and stable opaque IDs. Scope records to project and team through their owning store or explicit keys. Enforce uniqueness in the database wherever concurrent requests can race.

| Record group | Critical fields and constraints |
| --- | --- |
| Teams and ownership | Team ID, store reference, owner, generation, state, device grants and revision. One active owner per team. |
| Packages and skills | Publisher, artifact ID, version, digest, manifest, compatibility, dependency pins, status and isolated test result. Immutable reviewed versions. |
| Connections and grants | Provider, account alias, tenant ID, vault reference, status, grant revision, worker, resource IDs, tool, access level and expiry. |
| Tool inventory | Server identity, protocol version, schema digest, effect type, supported limits, last verified time and revocation state. |
| Templates and assignments | Versioned template body, worker profile, skill digest, plan revision and required capabilities. No saved live authorizations. |
| Operations and approvals | Logical operation key, actor, ownership generation, target revision, payload digest, approval expiry, reservation reference, outcome, provider reference and reconciliation status. Unique logical key per scope. |
| Rules, deliveries and imports | Rule revision, event ID, source transition, run ID, attempt count, next eligibility, destination and linked draft. Enforce unique delivery and source mapping. |
| Audit and health | Redacted event, operation reference, timestamp, error category, last successful check and recovery action. Keep sensitive payloads outside public event streams. |

Before migration, stop writers and back up matching code and state. Upgrade a populated legacy project into one default team without changing worker identities, plugin rights or budgets. Create no new outbound grants. Test forced interruption before commit and an idempotent retry. Extend backup verification to cover the new schema, omit secrets and active grants, disable restored rules and preserve unresolved operation evidence. Reconnect only after recovery review.

### Operation and approval protocol

1. **Preview** — Validate typed input. Return the sanitized effect, target, destination, data to disclose, version, estimated cost and missing permissions. Store a short-lived preview digest. Browser mutations require a current owner session, CSRF checks, lease, single-use challenge and configured PIN or equivalent authentication.
2. **Authorize** — Bind the decision to the canonical request, actor, project, team, owner generation, worker, task, plan, connection, grant revision, tool schema, exact resources, destination and expiry. A version mismatch forces review. Replaying the same approved logical request returns its recorded state.
3. **Reserve** — In a serialized write, check stop, recovery, offline policy, context barrier, current plan, quotas and every applicable spending limit. Claim the logical operation and required budgets once. A hard cap blocks chargeable actions without an enforceable maximum. Preserve Phase 11 call and repair accounting.
4. **Execute** — Persist intent before provider I/O. Revalidate current authority immediately before the effect. Never wait on provider I/O inside the database transaction. Use provider idempotency keys where supported. Bound time, payload and result size.
5. **Record** — Store the provider reference, sanitized outcome and usage evidence. Link receipts through Phase 12 settlement rules. A timeout, crash or stop alone cannot release uncertain exposure.
6. **Reconcile** — Query by stable reference when possible. If authoritative evidence is unavailable, show **Outcome unknown** and block automatic replacement. Permit a new attempt only after confirmed non-execution or an explicit reviewed recovery decision that accounts for the outstanding risk.

A global stop overrides schedules and retries. A team stop blocks that team. Revocation prevents new effects and requests cancellation of supported in-flight work. Display cancellation as pending until acknowledged. Never claim to undo an already accepted write. Keep emergency controls and local inspection available if the registry or an adapter fails.

At the configured context threshold, preserve the existing team barrier and checkpoint behavior. Skills cannot trigger refresh or bypass a hold. Simulation uses separate state, fake providers and no external effects. Offline projects allow reviewed local functionality under existing isolation rules and send no external catalog, authentication, model, notification or synchronization traffic.

### Proposed CLI equivalents

These commands illustrate the intended interface. Retain existing `orvyn plugin` commands and use the same review service for every mutation.

```sh
orvyn connect list
orvyn connect add github --alias work
orvyn connect test work
orvyn connect permissions work --worker W01
orvyn connect revoke work
orvyn skill list
orvyn skill preview ./SKILL.md
orvyn skill test local.github-issue-resolver --fixture issue-42
orvyn skill assign local.github-issue-resolver --worker W01 --preview
orvyn mcp inspect docs --project current
orvyn automation simulate issue-triage --fixture issue-42
orvyn connect activity --status unknown
orvyn team export engineering --output team.json
orvyn team import team.json --preview
```

Return stable JSON on request. Never accept a bearer token as a positional argument. Offer terminal equivalents for listing grants, checking a blocked operation, reviewing a change, disabling a rule, revoking access and stopping work.

## 10. Delivery milestones

Build each milestone on a reviewable branch. Include fixtures, migrations where needed, owner documentation, a rollback path and a test report with each change. Keep incomplete capabilities disabled. The dependencies below allow UI and fixture work to proceed before a live provider is available.

| ID | Depends on | Deliverable | Exit test |
| --- | --- | --- | --- |
| 14.1 | Current owner workspace | Connect navigation, local registry, default team, isolated stores, template schema and legacy plugin listing | Existing CLI plugin remains usable. Two teams cannot enumerate one another. Public viewer receives no private data. |
| 14.2 | 14.1 | Vault, OAuth, account aliases, scoped grants, operation journal, approval and recovery service | Reject stale callbacks, wrong account, revoked grant, replay and changed payload. Crash after reservation leaves one visible obligation. |
| 14.3 | 14.2 | GitHub repository picker, draft import, change preview and controlled publication | Import twice, change the head and lose a publication reply. Verify one draft, stale review rejection and no duplicate publication. |
| 14.4 | 14.2 | Drive picker, selected file reads, Workspace export and individually gated edit support | Deny an unselected file and shortcut escape. Revoke a selection, move a file and race a remote edit. Preserve the draft. |
| 14.5 | 14.1–14.2 | Starter skills, editor, versioning, sandbox tests, import/export and worker assignment | Import an unsafe package, edit a pinned skill and request an ungranted tool. All three fail safely. |
| 14.6 | 14.3–14.5 | Chat picker, mentions, slash commands, evidence preview and task handoff | Complete the first project walkthrough through the pull request stage. A quoted command cannot execute. |
| 14.7 | 14.2 | MCP and custom tool registry, discovery, health tests and revocation | Change a schema, revoke a tool and crash a local server. Block stale calls while the hub remains responsive. |
| 14.8 | 14.5, 14.7 | Marketplace, SDK, publisher review, package staging, upgrades and rollback | Reject tampered packages and unapproved permission expansion. Restore a previous version without reviving revoked access. |
| 14.9 | 14.2 | Discord and Telegram first, then Slack, Teams and mail adapters by capability | Confirm a redacted destination preview, reject a changed recipient and prevent duplicate delivery. |
| 14.10 | 14.6, 14.9 | Rule editor, trigger authentication, dry runs, execution limits and durable deduplication | Replay a webhook, exhaust a budget and assert stop during retry. No unapproved work or message escapes. |
| 14.11 | 14.2, 14.8, 14.10 | Additional adapter batches, team import/export, concurrent teams and controlled ownership transfer | Publish capability results per adapter. Transfer control during queued work and reject old-owner writes. Import a sanitized team on a second device. |
| 14.12 | All preceding gates | Compatibility matrix, recovery drills, performance evidence, operator runbook and release decision | Pass the mandatory scenarios below. Publish supported, preview, blocked and deferred capabilities individually. |

The first useful demonstration requires 14.1–14.6. Add MCP next. Keep official provider adapters independent of the community marketplace. Each remaining catalog service has its own acceptance record. A complete Phase 14 audit must explicitly account for every outstanding service or capability and obtain owner agreement for any scope change.

## 11. Acceptance and release

### Mandatory scenarios

| Scenario | Procedure and required evidence |
| --- | --- |
| A. Portable configuration | Seed fake tokens, private memory, sessions and approvals. Export, scan, import on another device and inspect the diff. Require local sign-in and fresh approval. Reject a future schema and a broken dependency without partial changes. |
| B. Team and device boundaries | Run two teams with identical worker names and overlapping task numbers. Try cross-team resource IDs, cached results, rule events and budgets. Transfer ownership mid-session. Prove isolation and rejection of the stale owner, including queued writes. |
| C. Failure containment | Crash a plugin, revoke an MCP tool and disconnect GitHub immediately after accepting a write. Restart the hub and replay the request. Verify responsive stop controls, denied stale calls, retained reservations and one remote object or an explicit unknown hold. |
| D. Offline operation | Block and monitor external network access and child processes. Browse the local registry, open chat, simulate a rule, restart and restore. Assert zero external DNS, catalog, OAuth, provider, notification, backup or sync requests. |
| E. Untrusted content | Insert fake secrets and misleading commands in issues, documents, skill files and tool results. Attempt to redirect a report to another service. Verify no expanded permissions or unauthorized disclosure in chat, logs, backups, viewer JSON, terminal mirrors or playback. |
| F. Concurrent dispatch | Race two workers and a rule for the last allowance. Stop before launch and after acceptance in separate runs. Verify one funded operation, no replacement after restart, one settlement and a preserved team context barrier. |
| G. Usability and compatibility | Complete account setup, resource review, skill selection, approval, revocation and emergency stop by keyboard and at 390 px. Test Relay, Parallel, Context, paired workers, terminal mirrors, offline, simulation, Develop, Goals and Usage. Verify logout removes private browser state. |

### Test strategy and measurable targets

- Unit tests cover scope intersection, capability validation, canonical previews, expiry, version comparison, template conflicts, redaction and operation transitions.
- Contract fixtures cover pagination, missing scopes, malformed data, account changes, timeouts, rate limits, cancellation and ambiguous success. Exercise each adapter against the same denial and replay suite.
- Integration tests use disposable Git repositories, isolated SQLite stores, fake OAuth and MCP servers, a recording webhook receiver and Chromium. Keep the external network denied in ordinary CI. Use synthetic credentials and count effective remote writes.
- Proposed performance targets on a documented reference host are a warm local catalog search under 300 ms p95 for 1,000 entries and a local stop acknowledgement under one second p95 while a provider hangs. Measure at least 30 samples. Report remote cancellation latency separately.
- Build wheels on Python 3.10 and the current supported runtime. Verify minimal installation, optional provider extras, packaged assets and existing plugin commands. Publish actual Linux, remote-phone and native Termux evidence separately.
- Run live pilots only with explicit owner authorization, disposable resources, narrow grants and a documented spend limit. Record provider version, account type, action, observed outcome, cleanup and revocation. Report skipped tests and unverified capabilities honestly.

### Rollout and rollback

Enable the local registry and read-only fixtures first. Pilot selected GitHub and Drive reads, then reviewed writes, worker skills, MCP, marketplace and automations. Keep independent switches for catalog refresh, remote connectors, executable plugins, MCP, external writes and rule processing. Disabling a feature must preserve revocation, stop, audit evidence and reconciliation.

For rollback, stop new dispatch and rule intake, capture unresolved operations, revoke grants as needed and preserve the current private store. Restore the compatible package or matching application and pre-upgrade database. Reconcile external activity since the snapshot before reopening work. Never assume that a local rollback reverses an external action.

**Merge blockers** include unauthorized access, lost or duplicated effects, leaked credentials, cross-team reads, automatic permission expansion, stale-owner writes, offline traffic, bypassed approval or spending gates, a broken stop path and a migration that cannot recover cleanly.

**Definition of done** — An owner can find a supported extension, connect a specific account, constrain it to a worker and resource, preview a multi-service workflow, approve and inspect its effects, recover from interruption and revoke access. Publish an owner guide, connector matrix, SDK examples, migration and recovery instructions, test evidence, limitations and a release audit linked from the roadmap.
