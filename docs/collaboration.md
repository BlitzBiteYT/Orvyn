# Phase 8 · Intelligent Collaboration

[Owner setup](owner-workspace.md) · [Parallel workflow](parallel.md) · [Restore](operations.md) · [Phase 8 goals](roadmap/phase-8.md)

## Upgrade and first run

Stop writers, save the complete private state directory and preserve local refs and worktrees. Use a separate private ORVYN_HOME for each project. Upgrade every client together. From a checkout of main containing Phase 8 with a Python 3.10+ virtual environment active, run `python -m pip install --upgrade .`. The first connection adds the collaboration, timeline, development, goal and metering tables through schema 13 in one transaction. Existing tasks and profile snapshots retain their IDs and old proposals can still be reviewed. To downgrade, stop all writers and restore the pre-upgrade backup with the matching code. Never lower user_version manually.

Start `orvyn hub` and `orvyn workspace --pin` in separate terminals in your initialized project. Open the private one-time link. The public watch dashboard has no collaboration controls. Run `orvyn collab --help` for terminal actions. The examples use synthetic data. For real questions and memory use private JSON on stdin and avoid terminal mirrors, history and logs.

## Pick specialists

In **Worker Models**, select a worker and open **Specialist**. Start from Architect, Developer, Designer, Tester or Security Reviewer. Edit the capability tags, name, instructions and communication preferences. These settings are project-specific. They grant no permissions. Reusable model presets remain separate.

```sh
orvyn collab overview
orvyn collab specialist --json <<'JSON'
{"slot":"W02","preset":"Designer","version":0,"name":"UI","capabilities":["accessibility","layout"]}
JSON
orvyn collab recommend 1
```

Version 0 creates the profile. For edits send the version shown in overview. Manager Chat can request preferred tags. In the draft editor enter comma-separated required and preferred tags. **Approvals → Compare workers** shows the saved proposal-time comparison. The CLI recomputes it. Enabled workers need a supported profile, development permission, a valid reserve or device status and every required tag. Ready workers rank before busy or held workers. Preferred matches, comparable first-pass history and slot ID break ties. History counts at most 20 project assignments with a matching specialty and applicable capabilities. A tie group needs at least three observations per worker to use history. Readiness is provisional. Dispatch enforces the actual gates.

Use **Edit as revision** to override the recommendation. Review file scope, role, model, memory sharing and dependencies. Changing a bound specialty or selected lesson requires a fresh plan. Approval and launch are separate. Finish or close obsolete work before approving a replacement.

## Work through a dependency

Assign T1 to W02 for the UI and T2 to W03 for the API, with independent paths. Have both workers reach the point where the empty-result contract matters. In **Collaboration → T1**, open a blocking question for W03 with related task 2. The owner can also relay a message, which is recorded as owner-authored.

```sh
orvyn collab ask --task T1 --json <<'JSON'
{"recipient":"W03","related":2,"blocking":true,"request":"contract-1","body":"Empty results always return an array?"}
JSON
orvyn collab thread --task T1
```

### Worker access

For a running local assignment, the owner runs `orvyn collab issue --task T2` and supplies the returned private key file path to the intended local worker. A new issue replaces the previous capability. Use `orvyn collab revoke-inbox --task T2` to revoke it immediately. The key stops working when the attempt ends or the hub restarts. Remove expired files from the private directory after use. Workers need access to that file and the adjacent Unix socket. This transport assumes a trusted OS owner account. A process with unrestricted access to the owner's filesystem could read the database directly. For untrusted operators use separate accounts with paired SSH. Use owner relay when a local socket is unavailable, including paths too long for the platform.

```sh
orvyn task-inbox "$KEY" <<'JSON'
{"op":"thread","after":0}
JSON
orvyn task-inbox "$KEY" <<'JSON'
{"op":"reply","id":1,"version":1,"request":"contract-reply-1","body":"Yes, items is always an array. See the empty-search test."}
JSON
```

On a paired worker send the same JSON via `orvyn remote HOST collaborate RUN`. The hub checks the device and active run. Workers can read their assigned task and the questions addressed to them. The response includes post IDs and question IDs. Use the question ID and latest version for replies. Read ten posts at a time with the last post ID as `after`. Use `{"op":"ack","post":1}` to acknowledge an individual post. This changes the seen indicator only. Waiting and escalated requests older than 24 hours are marked overdue. Use `{"op":"context"}` for explicitly shared task memory and `{"op":"whiteboard"}` for confirmed project entries. No background worker launch or implicit prompt injection occurs.

Reuse a request key only for an identical retried action. The author or owner can resolve an answer, reopen it, cancel with a reason or escalate to a new M01 conversation. Escalation creates no assignment. A blocking question holds dispatch and submission. It does not stop a running process. Checkpoint and pause it normally. In Relay, leave a nonblocking question for the next approved turn or involve the owner to avoid a wait between turns. A hard task dependency still requires completion.

```sh
orvyn collab resolve 1 --json <<'JSON'
{"version":2,"body":"UI accepts the array contract."}
JSON
```

## Record and forget a decision

Use **Cite** on the reply to start a whiteboard entry. Owners can confirm, revise or archive it. A board revision can also cite a verified checkpoint using `"checkpoint":{"task":1,"sha":"FULL_CURRENT_SHA"}`. Workers may only cite their own checkpoint or a message they can read. Confirmed entries are project-wide. Do not include secrets or private source text. Editing a confirmed decision returns the changed text to pending status. Check **History** and **Source** to follow the original exchange after restart.

```sh
orvyn collab board --json <<'JSON'
{"category":"Decision","state":"confirmed","source":2,"body":"Search returns an array even when empty."}
JSON
orvyn collab history 1
orvyn collab remember --json <<'JSON'
{"entry":1,"revision":1,"kind":"Lesson","pinned":true,"body":"Test empty results as an array."}
JSON
orvyn collab memory
```

**Promote** saves a private lesson, preference or decision. Search and edit in **Project memory**. Use epoch seconds for an optional expiry. The draft editor lists current entries for explicit sharing. Each selected ID and version is bound to the approved task. Review the exact text and size at confirmation. Use `orvyn collab revoke-memory --task T1` to withdraw the grant without changing the historical approval. The worker can continue without the lesson. For more than 100 results, pass a JSON offset to the memory command or use Next page. A source revision marks previous entries stale. Promote the corrected decision again. To update a lesson send its ID, version, kind and body with remember. To remove it use forget with the ID and version.

Keep the current `deletions-<project ID>` file outside replaceable encrypted database snapshots. Back it up independently after every deletion or task grant revocation. Keep this ledger private. The hub replays it at startup. Backup export also removes deleted lessons when the ledger is available. Restored lessons remain quarantined without the ledger. Before using a restored project, supply the latest authentic ledger from the retired hub under its exact name. A stale copy cannot prove the most recent deletions. Deleting a lesson does not remove independent source messages, board history, copies already delivered to workers or old backups.

## Resolve conflicting checkpoints

1. Use `orvyn collab overlap --task T1` for unfinished siblings. Shared files require inspection. Keep the normal scheduler reservations. Choose integration order and land the first task independently. For a moved target use `orvyn refresh --task T1 --target-sha "$TARGET"`. Relay requires a stopped checkpoint. Repeat checks and submission.
2. In **Collaboration** inspect the submitted task before ordinary review. Alternatively run `orvyn collab inspect --task T1`. This compares committed inputs only. Git must support merge-tree --write-tree. Review the paths and three versions of each conflicting file. Never send sensitive material to a model. Binary, structural, non-regular, oversized and ambiguous conflicts need manual replanning.
3. Choose an enabled local AI reviewer who has never authored this task. The workspace can send the conflicting files to M01 for a proposal. The owner CLI can also provide complete text for exactly the conflicted files. Replace the example path and slot below. The temporary Git index touches neither worktree.
4. Review the proposed target-relative patch and request independent review. The reviewer receives the preview and original conflicting texts, scope and acceptance criteria in an isolated session. Local Codex slots use a separate read-only turn through the configured local account. Slot separation does not imply separate provider accounts. Offline projects use the pinned local Ollama model. No manual pass substitutes for a missing reviewer.
5. A blocking finding requires a fresh proposal. Rejection preserves both originals. To accept advisory findings and stage the exact result use the private two-second confirmation with optional PIN, or the interactive CLI phrase. A stale digest, changed head, superseding version or changed reviewer requires a fresh proposal. After an interrupted application inspect the recorded candidate and repeat confirmation for that same version following recovery. No automatic push occurs.

```sh
orvyn collab propose --task T1 --json <<'JSON'
{"reviewer":"W04","files":{"ui/search/result":"resolved text\n"}}
JSON
orvyn collab resolution 1
orvyn collab review-resolution 1 --json <<'JSON'
{"digest":"REPLACE_WITH_FULL_DIGEST"}
JSON
orvyn collab apply-resolution 1
```

A completed review returns a **new digest** that binds the exact findings, scope, acceptance checks, reviewer, original heads, preview and version. Use `reject-resolution` with the ID and current digest to decline. The old proposal digest cannot authorize a reviewed result. Pre-audit development previews use a different review policy. Regenerate them and repeat review before application. An unexpected candidate ref is left untouched and requires inspection. In Parallel, rerun build and CI on the new candidate, review and authorize the merge separately. Only land the verified tree with the approved parents. Replan if the host cannot preserve them. In Relay, the result is a staged source revision. Inspect the returned commit, fast-forward the assigned branch to that exact commit under owner control and publish it if connected. Checkpoint it, repeat tests, submit and review the new source before merge authorization. Preserve private preview and candidate refs during backup.

Candidate staging starts disabled. Verify that the integration host preserves the approved parents and tree before using **Enable candidate staging** or `orvyn collab enable-application`. Run `orvyn collab disable-application` to return to preview and review only. Neither switch grants approval.

Use `orvyn collab disable-resolutions` to suspend proposal generation, review and application. Inspection and rejection remain available. Use `orvyn collab enable-resolutions` to restore them. Emergency stops, context holds and recovery still take precedence.

## Validation

Run `python -m unittest tests.test_collaboration -v` in a disposable development environment. The tests use real Git repos, separate state directories, a local socket and a controlled model response. The browser check uses Chromium with Playwright. Set `ORVYN_TEST_MODEL` to an installed Ollama model with cloud disabled to run the live offline reviewer case. See [audit evidence and rollout limits](phase-8-audit.md) before enabling real providers.
