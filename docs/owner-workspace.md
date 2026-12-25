# Owner workspace

See [Develop](develop.md) for private project drafts, the Linux runner, preview annotations and recovery.

See [Phase 8 collaboration](collaboration.md) for specialist profiles, recommendations, questions, memory and conflict review.

## Install the branch

Stop all writers first and follow the [upgrade and rollback procedure](parallel.md#install-or-upgrade). Keep a private copy of the entire state directory including attachments. With a Python 3.10+ virtual environment active, install from the branch.

```sh
python -m pip install --upgrade 'git+https://github.com/BlitzBiteYT/Orvyn.git@main'
```

From the target Git checkout run `orvyn init --target main` once for a new connected hub. For a new offline project follow the [offline runbook](extensions.md) instead. Keep the same private ORVYN_HOME for both terminals. Start `orvyn hub` and leave it running. In another terminal run

```sh
orvyn workspace --pin
```

Choose a temporary approval PIN of 6–128 characters. Omit the flag for gesture-only confirmation. Open the exact one-time URL printed by the command. The server binds to 127.0.0.1. For SSH forwarding use a fixed port such as `orvyn workspace --port 8790 --pin` and `ssh -N -L 127.0.0.1:8790:127.0.0.1:8790 HOST`. Open the original link on the client. Keep it private. Do not expose this port through a public proxy.

The link expires after ten minutes. Login exchanges the fragment for an in-memory bearer and CSRF token. The server checks the host, origin, expiry, request rate and local owner lock. Reloading the page loses browser credentials. Restart the command for a new link. Sign out or stop the command to revoke access. Five bad PIN entries expire the session. A trusted local OS account and browser are required. A hold is an intentional UI action backed by a timed challenge. It cannot prove human presence to a compromised client. The PIN protects this browser session. The owner terminal remains a separate trusted control path. No viewer token or remote worker key grants access.

## Configure the team

1. Use **Refresh models** in Manager Chat or Worker Models. Connected projects use the local Codex App Server and the signed-in ChatGPT account. Offline projects use the local Ollama inventory with cloud disabled. Refresh again after an account or model change.
2. Set the default for M01 Atlas, then configure W01 Orbit, W02 Pixel, W03 Vector and W04 Echo. R01 Pip requires an activated paired reserve for execution. Save each slot or use **Apply to workers** to copy just model, effort and speed across worker slots. Roles, auto-suggestion, usage cap and retry allowance are independent. A positive cap requires fresh account readings. A retry allowance counts extra attempts after the initial one.
3. **Team Presets** applies defaults together or saves configured slots under a custom name. Built-ins use the current model or the first discovered model on unconfigured slots. Frontend and Backend match role names. Fully offline requires an offline project. Unsupported combinations fail the whole change. The fallback suggestion is advisory. For a local Codex worker, enter an ordered list of alternatives and turn off **Lock model** to allow substitution at dispatch. Review the exact list and potential charges before approving.
4. Choose the manager model, effort and speed per conversation. Available levels depend on the catalog. Default inherits the provider configuration. Fast is a service-tier request and may affect cost. Local interactive Codex gets model and configuration arguments. The paired worker receives requested values in its handoff. An SSH or tmux launch does not attest to the effective remote model, effort or billing tier. Manual and Ollama slots use provider defaults for effort and speed. Pairing and permissions stay under the account and permission commands. Worker Models can lower the context threshold or restore it to 90%. The stop button for an individual slot persists a hold. Clear it only after reconciliation using the existing stop controls.

### Model availability and approval

The default lock prevents substitutions. For an unlocked local Codex assignment the hub tries the preferred ID first, then up to eight alternatives in the approved order against the last refreshed catalog. A match must support the approved effort and speed. Refresh the catalog when availability changes. An empty eligible list blocks dispatch. A new lock can prevent a fallback after approval. Substitution is recorded with the attempt, and does not authorize a retry after a provider error. Manual, paired and Ollama workers never use this automatic substitution path.

For example, replace the uppercase names with IDs returned by `orvyn models refresh` before creating a proposal.

```sh
orvyn models set W01 --model PRIMARY --alternates SECOND THIRD --no-locked
orvyn models set W02 --locked --budget 85 --retry 1
```

## Plan and approve

Use Chat to discuss the task, Plan to generate a pending proposal and Review to critique it. Brainstorm compares alternatives. Research is limited to supplied evidence. It cannot browse the web. Choose Quick, Standard or Detailed depth and optionally insert a planning template into the message. The same modes are available through `/brainstorm`, `/research`, `/plan` and `/review` in chat. Use `/status` without attachments to inspect the queue locally without calling a model. For example, run `orvyn chat --depth Detailed '/plan Add a search field'`.

Search conversation titles, rename or archive a thread, copy replies, edit and resend a message, or regenerate. These actions preserve prior messages. The workspace displays the latest 100 messages and 100 proposals, plus the active revision and latest proposal in the selected conversation. The manager receives bounded recent history, prior plan text, task status and selected references. Codex runs in an ephemeral read-only thread with automatic approvals disabled. Ollama returns a complete response. Stop discards a cancelled response, although a blocking provider call can continue until it returns. The global **Stop all** control asserts the existing persistent emergency stop.

An invalid model response stays in chat. Use **Write plan** to create a proposal manually. Relay allows one task. Parallel accepts independent assignments and dependencies. Use short unique task IDs, literal repository paths, named checks, priority and explicit acceptance criteria. Empty paths permit the entire checkout. Declare file sharing separately for each task. Check risks, rollback and scope before approving.

- Open **Approvals**. Expand **Compare** on a revision to inspect changes against the previous proposal when both are loaded. Request changes to return feedback to Atlas, reject the proposal, or save edits as a new revision. Archiving a conversation supersedes its pending proposal.
- Select **Approve plan**, enter the optional PIN and hold for two seconds with the pointer, Space or Enter. Releasing early cancels. The server binds the single-use challenge to the current hub process, expires it after 90 seconds and rechecks the plan digest, files, project head, queue, selected profiles, permissions, budgets and holds. Stale plans require a new revision.
- Approval creates queue entries atomically. A chat message cannot approve a plan. Choose the eligible worker's action to launch Codex, reserve manual work, offer an SSH task or prepare an Ollama worktree. Continue Ollama execution with [local generate and save](extensions.md#complete-a-local-assignment). Refresh the queue to check status. Schedules remain subject to worker and model bindings, dependencies, capacity, permissions, recovery, stops and context holds.
- Approved settings are frozen. Close and replan work that needs a new binding. A flagged worker finishes its assignment at the default 90% threshold. Refresh waits for the active team and verified handoffs. Existing review, test, integration and merge approvals still apply.

## Files and privacy

Drop, paste or select files. Each file may contain 1–500,000,000 bytes. The project quota is 2,000,000,000 declared bytes including partial uploads and duplicate references. Chunks are at most 1 MiB. Resume with the original file of the same name and size. The browser sends existing chunks for byte comparison before continuing. A mismatch stops the upload. Check the full SHA-256 in Files, particularly after resuming. Completed content is deduplicated locally. Delete incomplete or unused entries under Files. Active assignments pin their references. Chat messages retain source names, digests and the type of excerpt provided. This records the input. Model comprehension remains unverified.

Up to six files can be selected per message or assignment. Review the preview before sharing. Text uses the first 8 KiB. DOCX uses a bounded XML excerpt. ZIP and TAR show names without extraction, with entry and size guards. TAR preview is limited to 16 MB expanded. PDF and other binary files receive metadata only. Supported images up to 10 MB can be previewed and sent to a compatible Codex manager with confirmation. Workers receive excerpts only. Potential credentials in excerpts block sharing. Screening is heuristic. Never include secrets in messages, images or files. A reply can quote shared data and become part of later chat history.

Schema 8 adds conversations, messages, uploads, proposals and assignment bindings. Chat history and file metadata are private SQLite records. Encrypted database snapshots include these records but exclude attachment bytes. Retain the private attachments directory separately. Missing or changed content blocks use. Deleting a file leaves prior messages and backup copies intact. Owner session keys and challenges disappear on restart.

## Terminal equivalents

The guided menu includes Project → Manager workspace, Live Hub → Manager chat and Plan approvals, and Workers & Accounts → Worker models and Team presets.

```sh
orvyn models refresh
orvyn models list
orvyn models set M01 --model MODEL --effort high --speed default
orvyn models set W01 --model MODEL --effort medium --speed default
orvyn presets save 'My team'
orvyn presets apply 'My team'
orvyn chat --attach brief.md 'Discuss the requirements'
orvyn chat --resume 1 --plan 'Plan the change for W01'
orvyn approvals list
orvyn approvals review 1
orvyn approvals approve 1
orvyn approvals dispatch 1
```

Replace MODEL and numbers with your available model and actual identifiers. Review, approve and reject take a proposal number. Dispatch takes a task number from status. Terminal approval requires an interactive TTY and the displayed revision-specific phrase. Continue using `orvyn watch` for the read-only dashboard.
