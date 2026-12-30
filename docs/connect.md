# Orvyn Connect

**Phase 14 implementation preview** · [Release audit](roadmap/phase-14-audit.md) · [Master plan](roadmap/phase-14-master-plan.md) · [Owner workspace](owner-workspace.md)

Open **Connect** in the private workspace or **＋ Tools** in Manager Chat. Discover searches a bundled catalog and optional signed releases. Filter by publisher, platform and availability. Installed lists versions and team drafts. Skills manages worker guidance. Connections controls aliases and grants. Automations builds bounded rules. Activity shows drafts, actions and unresolved deliveries. The public viewer has no Connect controls.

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

For commands returning an approval digest, inspect the request, then repeat the same command with `--approve DIGEST` before expiry. A changed revision, project or hub lease requires another review. CLI skill previews and requirement checks do not execute a model. The separate workspace trial requires an offline project and a pinned Ollama model. It sends the skill and synthetic input to that model with no tools. Use the browser hold button and optional PIN for workspace approvals.

A package is a UTF-8 file up to 16 KiB. Use a flat SKILL.md header like the example or a JSON object with id, name, version, instructions and optional requires, dependencies, inputs, outputs, category and author. Use three numeric version components. Instructions have a 4,000 character limit. Increment the version when content changes. A worker can pin four distinct skills. Use `orvyn skill export ID` to inspect the JSON. Legacy API 1 plugins use the [existing plugin format](extensions.md). Installing a plugin enables its reviewed manifest. Inspect an older version under Installed to approve a rollback. No executable upload or remote publisher trust is implied by a digest.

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

Supply narrowly scoped access tokens at the hidden prompt. Credentials are encrypted with AES-GCM in owner-only credential files in ORVYN_HOME. SQLite stores opaque references. If upgrading from the initial Phase 14 preview, renew or revoke each legacy connection. Losing the key or a credential file requires reconnection. In the GitHub and Drive add commands, replace the resource argument with `--pick` to search accessible repository or file names locally in the terminal. This lists metadata beyond the eventual selection. Use an exact ID to avoid browsing. For a local browser picker, pass `--browser-pick` in place of `--resource`, enter a filter in the terminal and open the one-time loopback link on the hub computer. Each page expires after three minutes. Only names and resource IDs are displayed. For desktop OAuth, add `--client-id CLIENT_ID` to add or renew. Register the loopback redirect `http://127.0.0.1:8674/callback` and open the printed URL on the hub machine within three minutes. GitHub app permissions apply. Google OAuth requests Drive-wide read permission even though Orvyn restricts the alias to one file. Use a dedicated account for evaluation. When the provider supplies a refresh token, Orvyn encrypts it and the refresh client configuration, including any required client secret. Refresh checks identity and scope before replacing credentials. Manual renewal clears grants. Local revocation remains available offline. Google OAuth aliases also offer a separate consent revocation request. Confirm the result at Google, particularly when several aliases share the same consent. Remove GitHub consent at GitHub.

1. In **Connections**, manage work as M01. Review a github.issues.list grant if needed. Invoke github.issue.read with `{"number":42}`. Manage brief and invoke drive.file.read with `{}`. Review each request. CLI equivalents take arguments from a private JSON file with `orvyn connect invoke work github.issue.read --file issue.json`.
2. Assign GitHub Issue Resolver under **Skills**. In **Activity**, open the issue draft and select **Prepare task**. Append the brief as a second source. Remove any sensitive material and instructions you do not intend to share. Enter the worker, paths, checks and acceptance criteria.
3. Review the resulting proposal under **Approvals**. The draft is a snapshot. Recheck remote changes yourself. Reimport shows a comparison of the first 500 lines and preserves the saved copy. A proposal points back to the original draft. Sending text to chat or approving a task can copy it into retained history and model inputs. Later revocation cannot recall those copies.
4. After verifying a pushed branch, grant M01 **read** for github.compare.read and **ask** for github.pull.create. Invoke the comparison with base, head, base_sha and head_sha. Both hashes must be 40 lowercase hex characters. Review the returned patches and enter a title and description. Select **Review publication** and approve the exact request. CLI users include the returned comparison digest as `comparison` alongside the same four fields, title and body. A comparison expires after ten minutes or on a hub or configuration change.
5. Check the resulting draft PR link. GitHub can move refs between the final check and publication. An unexpected response leaves an unresolved operation. Review the actual PR and reconcile before considering a separate merge decision.

For a lost GitHub draft response, grant M01 `github.pull.verify` and supply `{"number":12}` on the original alias. This resolves only an unknown publication with matching repository, title, body, branch names and commit IDs. If the draft has changed, inspect provider history and record evidence manually. To comment, edit or add labels, read the issue first and pass its current revision with the number and exact new fields. GitHub can still change between inspection and write.

For a spreadsheet use `{"range":"Sheet1!A1:B4"}` with `drive.file.read`. For slides use `{"slides":[1,3]}`. To save an independent text copy after an editing conflict, connect a separate unshared folder you own using an appropriately scoped write token. Review `drive.folder.inspect`, then use its full result as `target` for `drive.text.create` with `name` such as `review.txt` and inline `text` up to 8,000 UTF-8 bytes. This does not overwrite a file or alter sharing. Recheck access at Google after upload.

In Skills choose **Use in chat**, or open an Activity draft and attach an excerpt. Remove unwanted chips before sending. The confirmation identifies the model destination, selected content and an approximate size. The model can repeat supplied content in its answer. In Parallel Mode a draft plan can include a dependent testing worker with its own reviewed file scope. A plan stays pending until approved.

## Share one snapshot with a running worker

Give M01 and the chosen worker read access to the same alias and read tool. Before planning, assign the worker a skill that lists the tool under requires. After launching an approved task, review the saved draft in Activity, select the exact running attempt and choose **Review worker access**. This discloses the complete saved draft. Remove sensitive material at the source before importing. Each share is valid for up to 15 minutes. A subsequent Connect configuration change, including another share, invalidates it.

The worker may request the snapshot over the existing authenticated task inbox. For example, send `{"op":"connect","tool":"github.issue.read"}` through `orvyn task-inbox KEY_FILE` on standard input. The hub checks the attempt, profile, skill pin and grants. It returns untrusted text and a revision. Workers cannot select a different resource or contact a provider through this operation.

## Review packages and publisher keys

Run `python -m scripts.connect_fixture` in the checkout to stage the two samples and exercise a [fixed GET fixture](../examples/connect/read-only.json). The [API 1 schema](../examples/connect/manifest.schema.json) checks the plugin format. The Python validator also enforces execution policy and file restrictions.

For signed local packages, set `ORVYN_CONNECT_PUBLISHERS` to an absolute owner-controlled JSON keyring outside the checkout. Map each publisher name to its trusted base64-encoded raw Ed25519 public key. Confirm the key independently. A signed JSON envelope contains format `orvyn-1`, publisher, license, manifest and signature. The detached signature is base64 over the UTF-8 bytes of the other four fields encoded with `json.dumps(body, sort_keys=True, separators=(",", ":"))`. Review the signer, digest and field changes during installation. Once pinned, the same publisher key must sign updates. A valid signature identifies the local key holder. It does not certify safety, compatibility or a marketplace listing.

A catalog is a JSON array of up to 100 signed envelopes. Run `orvyn connect catalog /absolute/path/releases.json` and review before repeating with the approval digest. A public HTTPS source is also supported in connected projects. Refreshing the cache installs nothing. Remove a key from the trusted keyring to quarantine associated signed versions. Detach unavailable assignments under Installed. Skill dependencies are exact installed digests. Review and assign dependencies before their dependants. Four pins total fit per worker.

For a local MCP example on a Linux hub with working isolation and vault setup, set `ORVYN_CONNECT_STDIO=1` in the hub and owner processes. Run `orvyn mcp local sample examples/connect/local_mcp.py` and review the exact source before approving. The hub runs a single pinned Python file under bubblewrap and seccomp with an empty environment, no network, a 256 MiB address space, four CPU seconds, eight elapsed seconds and 512 KiB output. Discovery runs code. Use only inspected files. Each call still requires a grant and review. Unsupported hosts refuse execution. Connect offline mode currently blocks MCP registration and invocation, including local servers.

## Receive a GitHub bug label

Add or renew a GitHub alias with `--webhook-secret` and provide a dedicated random webhook secret at the hidden prompt. Renewal clears tool grants. Grant M01 read access to github.issue.read. In Automations choose github.issue.labeled, the matching source and a reviewed skill. Save, then separately enable the rule.

Use a trusted local receiver to preserve the exact raw GitHub issues event and headers. Run `orvyn automation ingest work event.json --delivery DELIVERY_ID --signature SHA256_HEADER` with the X-GitHub-Delivery and X-Hub-Signature-256 values. The CLI verifies the HMAC, selected repository, human sender, bug label and issue timestamp. It rejects events older than five minutes or more than 30 seconds ahead. Both delivery ID and issue transition are deduplicated. The draft references the issue number. Review and import the issue separately. Alternatively run `orvyn automation listen work --port 8675` and forward signed GitHub issues events to `http://127.0.0.1:8675/github` through a trusted local proxy. Preserve the raw body and GitHub event, delivery and signature headers. The receiver is loopback-only. Restart it after alias renewal or hub restart. A 204 response can indicate a duplicate.

## Capability matrix

All network adapters are previews. Fixture tests use simulated providers. No live service, credential or paid account was used for release verification.

| Integration | Implemented boundary | Remaining work |
| --- | --- | --- |
| GitHub | Terminal and loopback browser selection, issues, branches, open PRs, checks, bounded comparisons, pinned package read and reviewed draft PR, exact receipt verification, issue edits, comments and label additions | Live account and write checks, broader publication flows |
| Drive, Docs, Sheets, Slides | Selected file by ID, text export, Sheet ranges, selected slides, Google Doc append and private folder text copy | Shared-drive verification, arbitrary uploads and sharing controls |
| Discord, Telegram, Slack, Teams | Reviewed text to a fixed ID, optional fixed rule notices | Live identity and delivery checks, broader messaging features |
| MCP | Single-page tool discovery, pinned inventory, explicitly approved read-only hints over stateless HTTPS JSON or bounded SSE, isolated Linux stdio, protocol 2025-06-18 | Session streams, private endpoints and full schema validation |
| REST | Fixed public HTTPS JSON GET | Additional methods, custom schemas and general webhook intake |
| GitLab, Linear, Notion, Figma, Vercel, Sentry, Supabase, Dropbox | Narrow issue, metadata or selected resource reads, varying by service | Provider-specific acceptance, pagination and write workflows |
| Bitbucket, Gitea.com | Repository name and privacy for a selected owner/repository | Issue and branch operations |
| OneDrive, Canva | Selected item or design metadata | Asset retrieval and writes |
| Jira Cloud, Asana, Trello | Selected issue, task or card draft | Status updates and conflict handling |
| Netlify, Render, Cloudflare | Selected site, service or zone metadata | Build history, preview and production operations |
| Gmail, Outlook | Message metadata or a separate mailbox alias for search and reviewed sends | Live scopes, recipient and mail receipt checks |
| Other catalog listings | Planned entries or links to existing model settings | Individual adapters and acceptance records |

Use an OAuth bearer token at the hidden prompt where supported. Trello takes `APP_KEY:USER_TOKEN` at that prompt. For Jira use `CLOUD_ID/ISSUE_KEY`. Use the full selected ID elsewhere. For mail search and send use a separate `--resource mailbox` alias. Confirm each To, Cc and Bcc address and each inline text attachment. A submission receipt does not establish delivery.

For a Google Doc append, a separately authorized token with edit permission is required. The default Google sign-in only grants reads. Grant drive.document.inspect and review its result. Grant drive.document.append to M01 with ask. Supply the complete inspection result as target and the exact added text as text. The document ID, name, parents, shared flag and versions are checked. Google receives a required revision and an insertion at the end of the first tab. Existing readers can see the addition. Review sharing directly in Google first.

MCP server annotations are claims by the server. Use only trusted endpoints. A changed inventory requires reconnecting. MCP calls are blocked under monetary limits that cannot be enforced. Workers have no direct access to tokens. The owner invokes provider tools on a worker's behalf. A worker may read a separately approved snapshot through the task inbox. Access defaults to disabled. Read is restricted to reads, ask requires individual review, and automate applies only to fixed-text manager notifications.

## Spending and shared hubs

Activity links outgoing writes to Phase 12 reservations. Review the policy and reserve before approval. A provider with no guaranteed maximum is blocked by hard budgets. Estimates can be exceeded. A lost reply leaves an obligation. Resolve the outcome first, then settle the actual cents using a unique provider receipt reference, including zero only with evidence. Provider reads, authentication and discovery can consume quota outside this journal.

Optionally set `ORVYN_TEAM_INDEX` to the same absolute JSON file in every participating local process. Use a dedicated private directory (0700) and file (0600) outside all repositories and state directories. Collect each ID from `orvyn team index` before configuring it. Use separate worktrees and stores. Replace the example keys with actual IDs.

```json
{"teams":{"TEAM_ID_A":"/private/a","TEAM_ID_B":"/private/b"},"paused":false,"limit_cents":500}
```

The owner CLI shows team names, IDs, aggregate committed cents and unpriced obligations. The optional lifetime limit counts recorded actuals or outstanding reservations across registered stores. An unpriced obligation or missing team blocks new chargeable claims. Use null for no aggregate limit. Set paused to true to block new guarded work across teams. Keep the directory stable and replace the file atomically. Use **Stop all** in each hub to stop work already running. Indexed Connect draft publication waits for outstanding GitHub submissions in other stores. This arrangement assumes a trusted owner and shared local filesystem. Separate machines and unregistered processes do not coordinate.

## Rules, teams and recovery

- Build a rule for submitted, tested, completed or GitHub issue import events. Select a skill, a limit of 1–100 drafts and an expiry within one year. Simulate, save and enable separately. Optional notifications require an automate grant and explicit destination review. Each matching event can create a private draft. Simulation advances synthetic events one second apart through the same interval and cooldown checks, without dispatch, counters or provider contact. Review optional fallback drafts. Temporary destination verification failures can retry up to three times within two minutes. Sends never retry automatically. Templates for issue triage, incident investigation, tests, reports, documentation and releases prepare drafts only.
- `orvyn team export --output team.json` saves a versioned effort and skill-pin template. Install reviewed dependencies on the destination. Run `orvyn team import team.json --preview`, then import without the preview flag and approve. Apply the saved draft separately under Installed. Each team uses its own ORVYN_HOME and hub. With `--project`, export also includes requested skill tools and local draft recipes. Import with `--name NAME` or repeat `--skip W01` for roles you want to keep. Review the proposed replacement. Applying imports recipes disabled with a seven-day review window. No grants, notifications or remote source aliases transfer. No cross-device synchronization runs.
- Hand off control between two authenticated workspaces on the same idle hub. Pause schedules, disarm goals and reconcile pending effects first. Exchange the receiving session code privately. Acceptance invalidates older workspace generations, removes accounts and drafts, disables rules and plugins and supersedes pending proposals. The trusted local OS owner retains authority.
- Use **Stop all** to stop new work. Inspect `orvyn connect activity --status unknown`. Check the provider before recording an external reference in Activity. Ambiguous writes remain in the journal and do not retry automatically. Stop cannot recall a request already sent. Use `orvyn connect revoke work` for local removal and revoke upstream consent separately.
- Set ORVYN_CONNECT_OFFLINE=1 for Connect network isolation. ORVYN_CONNECT_DISABLE_CATALOG=1, ORVYN_CONNECT_DISABLE_EXECUTABLES=1, ORVYN_CONNECT_DISABLE_MCP=1, ORVYN_CONNECT_DISABLE_WRITES=1 and ORVYN_CONNECT_DISABLE_RULES=1 independently restrict Connect. Apply settings in all processes and restart. The offline and write switches also apply to outbound legacy plugin requests. Git and model settings remain separate.
- Restored backups omit accounts, grants, assignments and private Connect drafts. Rules are disabled. Treat backups as sensitive because they can contain packages, prior chat, tasks and operation history. Restore with the matching application version. To downgrade, preserve current state and unresolved references, then restore the pre-upgrade snapshot with its matching release. Reconcile remote actions before reopening work.

## Verification and release boundary

### Local Phase 14 report

From an Orvyn checkout with the Phase 14 branch available locally, run the following command.

```bash
bash scripts/test-phase14.sh
```

The script tests the committed tip of `codex/phase-14` in a temporary snapshot, falling back to the cached `origin/codex/phase-14` ref. It never switches branches, fetches updates or includes working tree edits. Compare the recorded commit with the revision you intend to test.

Each run writes a private folder under `.orvyn/reports/` with `report.md`, `report.json`, per-case timings and step logs. Use `--out DIR` to choose another parent folder. The default covers the Connect suite, seven related regression cases, SDK fixtures, syntax and style checks, wheel assets and performance targets. Use `--full` for the remaining source test modules on the first interpreter. This can take considerably longer. Some regression cases require a provisioned model or an opt-in large upload and may skip.

For a two-version run with enforced Linux network isolation, supply both installed interpreters.

```bash
bash scripts/test-phase14.sh --python python3.12 --python python3.10 --require-isolation
```

Use `--help` for prerequisites. Install the Connect and preview extras in each interpreter beforehand. The first interpreter builds a single pure Python wheel using local tools. Tests run with a fresh home and without inherited provider credentials. Bubblewrap restricts networking to loopback where available. Without it the script reports the missing isolation and uses the same mocked providers unless `--require-isolation` is set. Only run trusted code. The network namespace does not isolate host files.

Exit code 0 means all requested checks passed, 1 indicates a failed check or timeout, and 2 indicates incomplete coverage or a setup problem. Check the logs before sharing them. A local pass leaves live provider and device gates open.

### Recover a run on Android

In the existing Debian PRoot checkout with its virtual environment active, use the following command. It needs no Android root access. Use `--out /mnt` if you bound a private Termux reports directory to `/mnt` at login.

```bash
bash scripts/test-phase14.sh --recheck
```

This adds the nine cases that errored in the recovery report, the stalled collaboration browser case and tests of the recovery code. Each test prints its name and result and writes a checkpoint. Browser cases have 90 seconds each and other cases have 240 seconds. A browser timeout stops further browser launches for that runtime. The stop benchmark runs independently of Chromium.

To resume an interrupted run, repeat the same command with `--resume PATH_TO_REPORT_FOLDER`. Use the folder printed at startup, even if it contains no final Markdown file. The runner requires the same revision, mode, Python runtimes and network isolation. It reuses passing cases only, repeats probes and build checks, and writes a new report. Reports from before checkpoint support require a fresh run.

Run `orvyn doctor` to inspect tmux and isolation. A PTY permission error means tmux could not start a pane inside Debian. Check that the container has working `/dev/ptmx` and `/dev/pts`. Use manual tasks or a Linux hub if the host blocks PTYs. Isolated project execution requires kernel support for the nested sandbox. The owner UI can run independently. When Chromium cannot start, the report identifies blocked checks. Use `--no-browser` for an explicitly incomplete run. Keep missing device capabilities open for verification.

### Individual checks

Run `python -m unittest -v tests.test_connect` with the connect extra, Playwright and Chromium. The suite covers scoped reads, revision conflicts, simulated publication, replay, recovery, rule limits, transfer, backups, team isolation and a 390 px workspace flow. Review skipped cases in the output.

The [release audit](roadmap/phase-14-audit.md) lists outstanding capabilities and verification gaps. All live provider gates remain open. Keep this branch out of main until the applicable requirements have been met or the owner has explicitly changed the release scope.
