# Orvyn Connect

**Phase 14 implementation preview** · [Master plan](roadmap/phase-14-master-plan.md) · [Owner workspace](owner-workspace.md)

Open **Connect** in the private workspace or **＋ Tools** in Manager Chat. Discover searches a bundled catalog. Installed lists versions and team drafts. Skills manages worker guidance. Connections controls aliases and grants. Automations builds bounded rules. Activity shows drafts, actions and unresolved deliveries. The public viewer has no Connect controls.

This branch uses schema 14. Before upgrading, drain the queue, stop the hub and preserve a private copy of the previous state directory and matching release. Use an isolated project for evaluation. A trusted operating system account is required. Processes running as that account can read its private files.

## Try a skill without a provider

Start an initialized hub with `orvyn hub`. In another terminal using the same ORVYN_HOME, run `orvyn workspace --pin`. Select **Skills**, review Debugger and assign it to W01. Inspect the worker profile before approving work. The manager and worker receive the reviewed instructions. A skill grants no account access. Treat instructions as untrusted, including instructions inside an imported issue or document.

From the checkout, try the [sample skill](../examples/connect/SKILL.md) and [declarative plugin](../examples/connect/queue.json).

```sh
orvyn skill preview examples/connect/SKILL.md
orvyn skill install examples/connect/SKILL.md
orvyn skill test debugger --worker W01 --fixture regression
orvyn skill assign debugger --worker W01
orvyn skill preview examples/connect/queue.json
```

For commands returning an approval digest, inspect the request, then repeat the same command with `--approve DIGEST` before expiry. A changed revision, project or hub lease requires another review. Preview and test commands do not execute a model. Use the browser hold button and optional PIN for workspace approvals.

A package is a UTF-8 file up to 16 KiB. Use a flat SKILL.md header like the example or a JSON object with id, name, version, instructions and optional requires, inputs, outputs, category and author. Use three numeric version components. Instructions have a 4,000 character limit. Increment the version when content changes. A worker can pin four distinct skills. Use `orvyn skill export ID` to inspect the JSON. Legacy API 1 plugins use the [existing plugin format](extensions.md). Installing a plugin enables its reviewed manifest. Inspect an older version under Installed to approve a rollback. No executable upload or remote publisher trust is implied by a digest.

## Connect GitHub and a Drive brief

Install from this checkout with `python -m pip install '.[connect]'`. Set the same key path in the hub, workspace and private CLI environments before starting them. Choose a new path outside Git checkouts and ORVYN_HOME. Generate the key once from an initialized project. Keep it private and separate from backups.

```sh
export ORVYN_CONNECT_KEY="$HOME/.orvyn-connect.key"
orvyn connect keygen
orvyn connect add github --alias work --resource OWNER/REPO
orvyn connect add drive --alias brief --resource FILE_ID
orvyn connect test work
orvyn connect grant work github.issue.read read
orvyn connect grant brief drive.file.read read
```

Supply narrowly scoped access tokens at the hidden prompt. Credentials are encrypted with AES-GCM. For desktop OAuth, add `--client-id CLIENT_ID` to add or renew. Register the loopback redirect `http://127.0.0.1:8674/callback` and open the printed URL on the hub machine within three minutes. GitHub app permissions apply. Google OAuth requests Drive-wide read permission even though Orvyn restricts the alias to one file. Use a dedicated account for evaluation. Renewal requires a new sign-in and clears grants.

1. In **Connections**, manage work as M01. Review a github.issues.list grant if needed. Invoke github.issue.read with `{"number":42}`. Manage brief and invoke drive.file.read with `{}`. Review each request. CLI equivalents take arguments from a private JSON file with `orvyn connect invoke work github.issue.read --file issue.json`.
2. Assign GitHub Issue Resolver under **Skills**. In **Activity**, open the issue draft and select **Prepare task**. Append the brief as a second source. Remove any sensitive material and instructions you do not intend to share. Enter the worker, paths, checks and acceptance criteria.
3. Review the resulting proposal under **Approvals**. The draft is a snapshot. Recheck remote changes yourself. Reimport reports changed content and preserves the saved copy. A proposal points back to the original draft. Sending text to chat or approving a task can copy it into retained history and model inputs. Later revocation cannot recall those copies.
4. After verifying a pushed branch, separately grant M01 **ask** for github.pull.create. Enter exact head and base branch names, both commit hashes, title and body. The hub checks both refs before requesting a draft PR. GitHub may change a branch after the check. Verify the resulting head before a separate merge decision.

## Capability matrix

All network adapters are previews. Fixture tests use simulated providers. No live service, credential or paid account was used for release verification.

| Integration | Implemented boundary | Remaining work |
| --- | --- | --- |
| GitHub | One repository per alias, filtered issue pages, issue drafts, package file at a full commit SHA, draft PR | Account and repository picker, comments, checks, labels and broader publication flows |
| Drive, Docs, Sheets, Slides | Selected file by ID, text export, first sheet CSV and Google Doc append | Search and picker, ranges, slide selection, creation, uploads and sharing controls |
| Discord, Telegram, Slack | Reviewed text to a fixed ID, optional fixed rule notices | Live identity and delivery checks, broader messaging features |
| MCP | Single-page tool discovery, pinned inventory, explicitly approved read-only hints over stateless HTTPS JSON, protocol 2025-06-18 | Streaming, local servers, sandbox and full schema validation |
| REST | Fixed public HTTPS JSON GET | Custom schemas, methods and authenticated webhook intake |
| GitLab, Linear, Notion, Figma, Vercel, Sentry, Supabase, Dropbox, Gmail, Outlook | Narrow issue, metadata or selected resource reads, varying by service | Provider-specific acceptance, pagination and write workflows |
| Other catalog listings | Planned entries or links to existing model settings | Individual adapters and acceptance records |

For a Google Doc append, a separately authorized token with edit permission is required. The default Google sign-in only grants reads. Grant drive.document.inspect and review its result. Grant drive.document.append to M01 with ask. Supply the complete inspection result as target and the exact added text as text. The document ID, name, parents, shared flag and versions are checked. Google receives a required revision and an insertion at the end of the first tab. Existing readers can see the addition. Review sharing directly in Google first.

MCP server annotations are claims by the server. Use only trusted endpoints. A changed inventory requires reconnecting. MCP calls are blocked under monetary limits that cannot be enforced. Workers have no direct access to tokens. The owner invokes tools on a worker's behalf. Access defaults to disabled. Read is restricted to reads, ask requires individual review, and automate applies only to fixed-text manager notifications.

## Rules, teams and recovery

- Build a rule for submitted, tested, completed or GitHub issue import events. Select a skill, a limit of 1–100 drafts and an expiry within one year. Simulate, save and enable separately. Optional notifications require an automate grant and explicit destination review. Each matching event can create a private draft. Rule simulation does not dispatch work or contact providers.
- `orvyn team export --output team.json` saves a versioned effort and skill-pin template. Install reviewed dependencies on the destination. Run `orvyn team import team.json --preview`, then import without the preview flag and approve. Apply the saved draft separately under Installed. Each team uses its own ORVYN_HOME and hub. No cross-device synchronization runs.
- Hand off control between two authenticated workspaces on the same idle hub. Pause schedules, disarm goals and reconcile pending effects first. Exchange the receiving session code privately. Acceptance invalidates older workspace generations, removes accounts and drafts, disables rules and plugins and supersedes pending proposals. The trusted local OS owner retains authority.
- Use **Stop all** to stop new work. Inspect `orvyn connect activity --status unknown`. Check the provider before recording an external reference in Activity. Ambiguous writes remain in the journal and do not retry automatically. Stop cannot recall a request already sent. Use `orvyn connect revoke work` for local removal and revoke upstream consent separately.
- Set ORVYN_CONNECT_OFFLINE=1 for Connect network isolation. ORVYN_CONNECT_DISABLE_MCP=1, ORVYN_CONNECT_DISABLE_WRITES=1 and ORVYN_CONNECT_DISABLE_RULES=1 independently restrict Connect. Apply settings in all processes and restart. Existing model, Git and legacy plugin controls remain separate.
- Restored backups omit accounts, grants, assignments and private Connect drafts. Rules are disabled. Treat backups as sensitive because they can contain packages, prior chat, tasks and operation history. Restore with the matching application version. To downgrade, preserve current state and unresolved references, then restore the pre-upgrade snapshot with its matching release. Reconcile remote actions before reopening work.

## Verification and release boundary

Run `python -m unittest -v tests.test_connect` with the connect extra, Playwright and Chromium. The suite covers scoped reads, revision conflicts, simulated publication, replay, recovery, rule limits, transfer, backups, team isolation and a 390 px workspace flow. Review skipped cases in the output.

The [release gates](roadmap/phase-14-master-plan.md#11-acceptance-and-release) remain open. This preview lacks the hosted marketplace and publisher verification, executable SDK sandbox, full provider pickers, automatic token refresh, autonomous multi-step workflows, authenticated webhooks, cross-device sync and independent OS ownership transfer. Live pilots require separate authorization. Native Termux, remote-phone, performance and full adversarial acceptance evidence are outstanding.
