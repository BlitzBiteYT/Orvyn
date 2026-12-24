# Relay pilot runbook

Relay is the default. See [Parallel Mode](parallel.md) for concurrent tasks.

Use a test project where you have permission to create a branch. Phase 1 uses one task per plan revision. Run all commands as one trusted OS user. The CLI and foreground hub share SQLite on local disk. The hub holds an exclusive process lock. CLI actions check that lock, the hub generation and the recovery flag inside a database transaction.

## 1. Start the hub

Run these commands in a clean checkout on the current target commit. Replace main if needed.

```sh
orvyn init --target main
orvyn hub
```

Leave this terminal running. A second hub for the same state is rejected. Ctrl+C stops the hub. Closing the menu alone does not stop a separate hub. Android can suspend Termux. For continuous operation use an always-on host with SSH.

State defaults to `~/.local/state/orvyn`. To isolate a different project, set an absolute `ORVYN_HOME` outside the checkout in every terminal **before** initialization. Choose a new private directory on local disk. State and reports can include test output, prompts, Git paths and provider references. They are not encrypted. Do not commit or share them.

## 2. Approve one task

In terminal B, run the following example. Use the numeric revision shown by the hub.

```sh
orvyn plan "Print the release version for --version and keep the greeting"
orvyn status
orvyn reject 1 --reason "Add a regression test for the greeting"
orvyn plan "Print the release version for --version and keep the greeting"
orvyn approve plan 2
orvyn brief
```

M01 runs `codex exec --sandbox read-only`. Review and planning send project context to the configured provider. You can specify `--model`. Without model access, import your own text with `orvyn plan "Your goal" --file /private/plan.md`. This records the author as operator. If the target has moved, reject the draft or close an approved inactive task, update the checkout and replan.

## 3. Choose one worker path

The brief contains a generated branch and start commit. Replace the sample values below with those shown by your hub. The hub stores the model name you request. Verify the actual model with the provider.

**A. Local interactive Codex.** Sign in before mirroring. On the registered checkout, create the task branch from the exact approved commit. On a later attempt, switch to the existing branch at the verified checkpoint instead.

```sh
git switch -c "$TASK_BRANCH" "$START_COMMIT"
orvyn start --codex --worker W01 --model "$MODEL"
```

Orvyn starts a dedicated tmux session with Codex in workspace-write mode. Attach using the printed command. Check the prompt and inspect any requests for permissions. Use Ctrl+B then D to detach. Detaching leaves the process running. Exit the Codex TUI before confirming the worker stopped.

**B. Operator-assisted Cloud.** Inspect the approved brief first. In the authorized Cloud environment, start the task on the correct repository and base. Record its non-secret reference with `orvyn start --cloud "$RUN_ID" --worker W01 --model "$MODEL"`. Confirm progress and stop state in the provider UI. Publish the result to the assigned task branch, or export and inspect it before committing and pushing from an authorized checkout. The local state does not control an independent Cloud task.

**C. Manual.** Use `orvyn start --manual --worker W01 --model operator` and follow the brief in a separate terminal. Use the same task branch and evidence flow.

**D. Provider automation.** Follow the [Phase 4 runbook](provider-automation.md) for a managed local turn or an automated Cloud task. A verified result already has a checkpoint. Continue with the test and owner review steps.

## 4. Open the private monitor

In another terminal, run `orvyn watch` for Overview or `orvyn watch --codex` for [Codex Live](dashboard.md#codex-live), or `orvyn watch --status-only` without tmux. To select panes explicitly, check their IDs first.

```sh
tmux -L orvyn list-panes -a -F '#{session_name} #{pane_id}'
orvyn watch --terminal W01=%0 Hub=%1
```

Use your own IDs. For the default tmux server use `--socket default`. View only panes you are authorized to observe. Never mirror the terminal printing the viewer link or a shell used for sign-in. Stop the viewer before repurposing a pane.

Open the printed private link. The server binds to 127.0.0.1. Access from another device with a private tunnel such as `ssh -N -L 8765:127.0.0.1:8765 user@host` and use the same link on that device. Anyone with the key and network access can read those screens. The page removes the key from the address bar. Reopen the original link after reload. Restart the viewer to revoke access. Never expose it publicly.

The page renders selected visible tmux screens about every 800 ms while visible. It preserves common text styles, not every terminal feature. Fast changes may be missed. There is no keyboard forwarding or shell API. [Encrypted recording](dashboard.md) requires explicit opt-in.

## 5. Save and verify

Inspect the work before committing. A typical task checkout uses the following commands after committing. The SHA must match the remote branch tip and descend from the previous checkpoint, or from the approved base for the first checkpoint.

```sh
git push -u origin HEAD
SHA=$(git rev-parse HEAD)
orvyn checkpoint "$SHA" --next "Run the version and greeting tests"
orvyn check -- python -m unittest discover -v
```

Choose a suitable **trusted** test command. Local checks run in the registered checkout, which must be clean at that SHA before and after. The last 24,000 output bytes are saved with the exit result. For a remote runner, import a trusted report instead.

```sh
orvyn check --file /private/test-report.txt --sha "$SHA" --outcome pass
```

Operator evidence is labeled separately. Use `fail` when applicable. A failed check blocks submission. Save another checkpoint after any new commit and repeat tests. The hub never sees unsaved changes on a remote machine. Checkpoint before a limit or long interruption.

## 6. Interrupt and recover

For planned interruption, confirm the worker stopped and run `orvyn pause --stopped --reason usage`. A new start is a new attempt. It uses the same approved task and latest verified checkpoint. Without a checkpoint the base is the only guaranteed recovery point. Preserve local edits before switching branches.

After an unexpected shutdown restart `orvyn hub`. The hub also holds work when a clean shutdown left an active run. Inspect `orvyn status` and confirm the real state in tmux or the provider. **If unknown, wait.** Pick exactly one applicable command.

```sh
orvyn recover --approve --run "$RUN_ID" --outcome running
orvyn recover --approve --run "$RUN_ID" --outcome stopped
orvyn recover --approve
```

The first keeps the same active attempt. The second records a stopped attempt and pauses it. The last applies only when there is no active attempt. No recovery command launches a new worker. If launch was interrupted, check the recorded tmux session name before proceeding. If the old process is still running, reconnect to it. Never assume absence of a pane proves a remote job stopped.

## 7. Review and merge

Once the worker has exited and tests pass, submit the result. Choose Codex review or an imported operator review.

```sh
orvyn submit --stopped
orvyn review
```

For a manual review use `orvyn review --file /private/review.txt --sha "$SHA"`. The first line must be `PASS` or `CHANGES`, followed by findings on subsequent lines. M01 receives the brief, diff and test evidence. Review those for secrets before using a hosted model. If changes are requested, start a repair attempt, save a revised commit and repeat checks and review.

```sh
orvyn approve merge "$SHA" --target main
```

Approval verifies both remote heads and records the decision. It does not merge. Verify the exact head on your Git host before merging. Keep the source branch at the approved SHA until completion. The target must equal that SHA or have exactly the previous target and approved source as its ordered parents, with the approved source tree unchanged. Run `orvyn complete` before the next push to the target. Disable automatic branch deletion for the pilot. Squash and rebase merges cannot be verified by this pilot. If the source moves, checkpoint the new SHA and repeat checks and review. If the target moves before approval, close the inactive task with `orvyn close 2 --reason "Target changed"` and replan.

```sh
orvyn complete
orvyn status --json
(umask 077 && orvyn report > "$HOME/orvyn-report.json")
```

Completion verifies that the approved commit is in target history. It cannot enforce external branch permissions or attest to unrelated commits. Switch back to the updated target before another plan.

## Private workspace and monitor settings

[Planning files and templates](planning.md) describes the seven revision files, attachment handling and manual edits. The interactive menu fits 40 columns. Select a shortcut with arrows followed by Enter, cancel with Esc, search with `?word` or enter a command. A dumb terminal uses line input. Status remains readable with `NO_COLOR=1`.

In a terminal view, **Local view** toggles stacking and can save fit, stack and focused pane position in this browser for the same viewer origin. A changed port uses a separate origin. Reordering the selected panes changes which pane occupies that position. **Forget view** removes the preference. Storage is optional. The saved settings contain no labels, bearer link or screen contents. Every new visit still needs the original private link.
