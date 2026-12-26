# Orvyn dashboard and terminal menus

The workspace follows a single hub. Use the terminal or the [separate owner workspace](owner-workspace.md) for commands and decisions. The browser monitors that hub through a private, read-only link.

## Install Living Hub 2.0

Use Python 3.10+, Git and tmux on Linux. On Termux install python, git, tmux and python-cryptography with pkg and use a virtual environment with system site packages. The viewer has no JavaScript build step or external assets. Install the backup extra for encrypted recordings and backup support.

```sh
git clone --branch main --single-branch https://github.com/BlitzBiteYT/Orvyn.git
cd Orvyn
python -m venv .venv
. .venv/bin/activate
python -m pip install '.[backup]'
orvyn doctor
```

For an existing installation, follow the [upgrade procedure](parallel.md#install-or-upgrade) **before opening the database**. Stop the hub, viewers and other writers, preserve a private copy of state and Git worktrees, and update all clients together. Use a clean checkout for the code. For a new installation follow [project setup](../README.md) inside your target Git checkout. Use the same ORVYN_HOME for both terminals.

```sh
# Terminal A
orvyn hub
# Terminal B
orvyn watch --codex
```

Open the full printed link, including its private fragment. Use Ctrl+C to close the viewer. Reopen the original link to authenticate a refreshed tab. The token is held in memory. For a phone or another computer, run the following on the client and open the private link on that client.

```sh
ssh -N -L 8765:127.0.0.1:8765 user@hub-host
```

Do not expose the viewer publicly. Anyone with the link and network access can read everything granted to that viewer. Never use a browser link for privileged approval or shell input.

## Living Hub

Run `orvyn watch` and open the private link. Overview includes a team map. Choose **Living Hub** to work with the map alone. The status-only link also supports the map, without screen capture. This view is local, read-only and bundled with Orvyn.

- Orbit, Pixel, Vector and Echo represent W01–W04. Atlas is manager M01 and Pip is reserve R01. The avatars identify slots across sessions. An idle slot does not imply an authenticated account. Labels and activity reflect the last dashboard sample.
- Select a robot to inspect its assigned task, model, context, account readings and any authorized Codex screen. Swipe the inspector to change workers. Session history uses abbreviated IDs and timestamps from up to 200 recent project sessions. The inspector shows up to six archived sessions and six checkpoints per worker. To compare the latest checkpoint with another commit, grant both full IDs using `--files`. The comparison covers the shared snapshots, so other work in the same revisions can appear. Working-tree files stay private.
- Atlas starts at the center. Live activity hints expire after five seconds without a new matching CLI observation. A static screen may still be connected. Check the task and provider timestamps separately. A status-only link cannot infer work from a screen. A lost screen never releases a task. Hidden tabs clear screens. A five-second timeout clears stale terminal images when updates stop.
- Select **Worker list** to navigate using Tab and Enter. Choose **Hide map** in the list to suspend the animated scene. Press Alt and an arrow key on a focused robot to reposition it. Reset view restores the zoom. Customize offers separate resets for appearance and position. Browser-local settings are scoped by project and origin. Each viewer uses its own layout during replay.
- A flagged worker keeps working. A pulsing ring marks the context threshold, normally 90%. A worker that finishes waits for the captured team. The footer reports active participants in the batch. The refresh animation appears when the viewer observes a replacement session. Emergency stops and recovery holds freeze affected activity. A stop request requires separate confirmation in the hub. No animation sends control input or grants permission.
- Drag robots to reposition them. Use the zoom buttons, pinch the dedicated map on touchscreens, or drag empty space while zoomed. Select the percentage to reset zoom. The fullscreen control uses browser support when available. Use **Customize** to change names, faces, eyes, accessories, animation speed, particle count, cables and the central rings. Positions and preferences save locally and follow the browser origin. Three layout slots are available. Use non-sensitive nicknames on shared devices.
- Pause freezes the scene while the dashboard keeps polling. Auto follows the operating system’s reduced-motion preference. Reduced disables motion. Battery reduces updates and removes a ring. Full enables normal animation. Offscreen and hidden maps suspend animation. These settings do not affect scheduling, execution or capture.

## Session replay

Open a second terminal on the hub and run one of these commands. Each creates a private read-only viewer.

| Command | Access |
|---|---|
| `orvyn watch --status-only` | Current project metadata without screens or session replay |
| `orvyn watch --status-only --share-timeline` | Current metadata and recorded team activity without screens |
| `orvyn watch --share-timeline --workers W01 W02` | Project-wide timeline plus authorized live screens for these two slots |
| `orvyn watch --share-audit` | Recent audit summaries and default live screen access. Timeline access requires its own flag. |

1. Open **Living Hub**. With timeline access, watch for directional message particles and task handoffs. W02 asking W03 for help keeps the task with W02. A reply and resolution appear separately. Pending offers label the proposed recipient. Task ownership changes on claim. The history also distinguishes an owner relay from a worker message. The live indicator shows a summary even with motion reduced. Simulated CI results are labelled in the history.
2. Choose **Session replay**. Select a hub lifetime. Use Previous, Next, Play session or the keyboard slider. Choose 0.25× through 4×. Uncheck **Compress waits over 5s** to retain long intervals. A task number narrows the details and jumps while the full scene stays intact.
3. **Next handoff** finds assignments, submissions and resolution reviews. **Next failure** finds failing test, build and CI observations. Inspect a recorded avatar for its historical state. Missing or trimmed intervals and interrupted sessions are labelled. Playback pauses when the tab is hidden. During replay the viewer polls only for hub availability, emergency stops and recovery holds. A live stop never moves the historical cursor.
4. **Return to live** waits for a newly polled snapshot before restoring the current scene. New live events are excluded from the replay already in progress. Reopen the session to include them. Live screen pixels are cleared during replay. An independently authorized recording can continue. Use **Playback** for encrypted terminal recordings.

![Recorded Parallel assignment in Living Hub](images/desktop-session-replay.png)

[Phone layout](images/mobile-session-replay.png)

**Privacy and retention.** The hub automatically maintains a private rolling history even when no viewer is connected. The timeline opt-in shares all retained sessions, including prior attempts, task IDs, timing, worker identities, assistance routing, holds and check status. It excludes message bodies, private project memory, prompts, terminal text, Git paths and credentials. Other viewer features have separate grants. Stop the viewer to end access. Treat downloaded data as a separate copy.

The hub keeps up to 10,000 observations with a 16 MiB accounting limit on compressed history plus estimated row overhead. SQLite indexes, free pages and other project data use additional disk. Each observation holds up to 500 current revision tasks. An incomplete scene cannot celebrate success. Each database transaction can contribute multiple labels to one observation. A complete snapshot at every position supports direct seeking without re-executing commands.

**Check status.** A new passing set can trigger a short live celebration. The hub considers open approved tasks in the current revision. Relay needs passing tests for the current attempt, checkpoint and target. Parallel also needs passing build and required CI evidence on the exact candidate. Pending decisions, blocking assistance, stale inputs, stops, recovery and uncertainty suppress success. A task's latest recorded evidence cannot establish the current state of a remote branch. Repeat checks after target changes. Review and merge approval remain separate.

## Codex Live

Use a dedicated tmux session. Sign in **before** sharing, away from all mirrored screens. Start interactive workers using the existing approved workflow with `orvyn start --codex --model "$MODEL"`. The viewer can start before the workers.

If the CLI stays on its welcome screen, check the actual session and the worker’s local Codex configuration. On versions that list `--no-daemon` in `codex --help`, you can use `orvyn start --codex --no-daemon --model "$MODEL"` for a new approved assignment. This skips the shared Codex background server and leaves the Orvyn hub running. For a paired worker add the same option to the direct Codex invocation below. Check the existing attempt before starting another one.

| Command | What the link grants |
|---|---|
| `orvyn watch` | Overview plus current and future interactive assignments |
| `orvyn watch --codex --workers W01 W03` | Open Codex Live with only those screen slots. Task and usage metadata remain project-wide. |
| `orvyn watch --attach M01=%5 --attach W02=%6` | Also include a dedicated interactive manager and the current manual W02 assignment. Replace the example pane IDs. |
| `orvyn watch --status-only` | Dashboard metadata without live screen capture |
| `orvyn watch --terminal W01=%0` | General local mirror for an explicitly authorized pane. Positional pane mappings still select this mode for compatibility. |

Use `tmux -L orvyn list-panes -a` to find IDs. Use `--socket NAME` for explicitly chosen panes on another server. Automatically launched assignments always use Orvyn’s server. Automatic capture verifies the assigned run, pane, tmux server and process identity before and after reading. A replacement process requires a fresh selection. The host needs Linux-style access to its own process metadata in /proc and the same Codex launcher on PATH. A shell running Codex as a child is unsupported. Start the executable directly in tmux. General mirror mode can expose arbitrary shell output and bypasses Codex identification.

The viewer samples visible text, cursor and colors about every 800 ms in a foreground tab. Background tabs poll less frequently. Unchanged frames reuse the last rendering. The age reports time since this tab saw the screen change. A paused or lost stream clears the image on the next check. Fast output can be missed. The dashboard cannot send keys, answer Codex prompts or start a worker. Native Codex warnings and approval prompts belong to that CLI. Cloud, App Server, Ollama and unconnected manual jobs have status cards. Noninteractive manager commands have no CLI to display.

### Paired worker sharing

Follow [Shared Relay](shared-relay.md) to pair and claim the task. On the worker device, in the approved checkout at the assigned branch and commit, set RUN to the claimed relay run ID, HOST to the restricted SSH alias, WORKSPACE to the paired workspace and MODEL to the assigned model.

```sh
tmux -L orvyn new-session -d -s "$RUN" codex --model "$MODEL" --sandbox workspace-write
tmux -L orvyn attach -t "$RUN"
# After checking the screen and entering the assigned brief, detach with Ctrl+B then D.
orvyn remote share "$HOST" --run "$RUN" --workspace "$WORKSPACE"
```

The host-first form `orvyn remote "$HOST" share` accepts the same options. Use `--pane %3` to select a specific dedicated Codex pane within that run. Ctrl+C ends sharing without stopping work. Usage listening and screen sharing are separate. The owner runs `orvyn watch --codex`. Never expose tmux sockets or authorize general shell access to the hub.

The restricted SSH gateway checks the paired key, workspace and current claim. Only the newest sanitized frame is available through a private local socket. A missing heartbeat expires it after four seconds. Revocation, recovery, disconnect and task completion invalidate the stream. Reconnect explicitly after interruption. Offline projects cannot share remotely. Remote shares are live only. A viewer can still take screenshots. The gateway authenticates the sender, who controls their own device and can misrepresent content. Never treat a screen as proof of work or approval.

## Terminal navigation

Run `orvyn` interactively. Select a group with its number and Enter or use arrows and Enter. Esc returns to the top. Press Q and Enter to leave the menu. A separately running hub stays online. Type direct commands without the orvyn prefix at either menu level. Search with `?checkpoint`. A trailing ellipsis opens command help and an argument prompt. Supply only the remaining arguments. Enter cancels, and a single dot accepts defaults where the command allows them.

| Key | Group | Typical work |
|---|---|---|
| 1 | Project | Status, initialization, select an existing state directory, review assignments, change modes or run a simulation |
| 2 | Tasks & Planning | Create plans with dependencies, start or offer work, approve decisions, review and retry |
| 3 | Live Hub | Open the console, inspect assignments and check holds and messages |
| 4 | Dashboard | Select panes, launch a status page, inspect SSH instructions, record, play or delete |
| 5 | Workers & Accounts | Pair devices, choose the model at launch, activate reserves and inspect connectivity |
| 6 | Usage & Context | Request readings, inspect sessions and handoffs, set thresholds and review recent history |
| 7 | Git & Recovery | Inspect tracked changes, branches and checkpoints, reconcile runs and restore backups |
| 8 | Operations | Schedules, budgets, notifications, backup delivery, stops, audit and health |
| 9 | Settings & Tools | Themes, compact mode, permissions, models, plugins, diagnostics and updates |

Use `!` for all workers, `!1` through `!4` for one worker or `w` to select a slot. During a foreground command use another terminal for `orvyn stop all`. Verify provider cancellation separately. Restart the CLI before moving between connected and offline projects. Selecting a state directory applies to the current menu process. Run commands that require a checkout in that checkout.

Use `ORVYN_MENU=legacy orvyn` for the old shortcuts, `ORVYN_COMPACT=1 orvyn` for the short grid or `TERM=dumb orvyn` for line input. Direct CLI commands are unchanged.

## Browser views

- **Overview, Tasks and Dependencies** show counts, queue filters, a board or list, task details and linked prerequisites. Select a task for checks, checkpoint, approvals and any matching terminal. A blocked task retains its workflow stage.
- **Workers and Usage** separate manager, workers and reserves. Context measures occupied tokens. Account limits come from the last requested provider windows. Run `orvyn usage --all` on a connected hub to refresh. Five-minute-old readings may be stale. A reset countdown does not prove a new allowance. Missing data stays unknown.
- **Codex Live** follows interactive workers. Grid shows the team. Split compares two selectable workers. Open an individual screen from Tasks, Workers or Usage. Cloud observations stay separate. Drag pane headers to swap tiles. Resize vertically using the lower corner on desktop, pin a manager, focus one pane or expand fullscreen where supported. Swipe a header to cycle on phones. Layout can stack panes or save named presets. Presets use pane positions, so restore with the original selection order.
- **Changes, Files and Checkpoints** show the selected immutable commits and the latest verified session checkpoints. Choose a base and target to compare, then select a file. Added lines have a green background and a plus sign. Deleted lines have a red background and a minus sign. Launch again with new commits to change the authorized snapshots.
- **Analytics** offers one day, seven days, thirty days and all available history. Active and blocked time use recorded task transitions. Utilization divides active wall time by the tracked period within the selection. Average active time groups attempts by task. Retries count subsequent attempts and pass rates use recorded test events. Time is approximate across interrupted runs and gaps. Spending uses explicit readings. Charts show the last 80 points per series from up to 2,000 recent samples. No historical account data is inferred. `orvyn inspect history` prints the last seven days.
- **Playback** shows only explicitly shared recording IDs. Seek by captured frame. Playback advances one changed screen every 800 ms, with original capture times and dimensions displayed. Fast changes can be missed and idle time is compressed.
- **Activity and Inbox** show up to 250 permitted event summaries and grouped notifications. Use `--share-audit` to include event names, timestamps and task IDs. Use the owner CLI to respond.
- **Operations and Health** show schedules, backup delivery, budgets, stops, project scoring, database size, disk space and provider observations. Follow the [operations runbook](operations.md) to clear holds.
- **Preferences** controls spacing, contrast and type size in this browser. Browser storage contains display options and named layouts. Avoid sensitive names. Use `orvyn theme use --preset mono` for a monochrome hub.

The default context threshold remains 90%. A flagged worker finishes its assignment and waits for the full captured team. Stops and recovery holds retain priority over scheduling and refresh. Browsing never dispatches a task.

## Share trusted Git snapshots

```sh
orvyn watch --status-only --share-audit \
  --files "$(git rev-parse HEAD^)" --files "$(git rev-parse HEAD)"
```

Run in the registered checkout. Only grant reviewed full commit IDs. The viewer serves selected regular source blobs through Git object lookup, never a working-tree path. It skips hidden paths, symlinks, submodules, non-source formats, common sensitive names and files above 128 KiB. The tree is capped at 10,000 eligible files. Diffs require fewer than 5,000 combined lines. Content screening is heuristic and can miss secrets or withhold safe files. Review every snapshot before sharing it. No Git permissions are granted by default.

## Record and play a dedicated pane

Never select login screens, credentials or private output. Common sign-in and secret patterns suppress entire frames before live display and capture. This cannot guarantee redaction. Use a dedicated non-sensitive pane even for live-only use. The example requires an active local W01 Codex assignment. Recording stops when the selected assignment disappears or changes. Use `orvyn watch --terminal --record W01 W01=%0` for an explicitly authorized general terminal.

```sh
tmux -L orvyn list-panes -a
export ORVYN_BACKUP_KEY="$HOME/.orvyn-recording-key"
# Create once if no key exists. Keep it outside Git and the state directory.
orvyn backup keygen
orvyn watch --codex --record W01
# Stop watch with Ctrl+C, then list IDs and explicitly authorize one.
orvyn recordings
orvyn watch --status-only --playback "$RECORDING_ID"
```

Capture only runs during that viewer process. Changed frames use authenticated AES-GCM encryption with per-frame random nonces and recording ID and frame number as associated data. Use the same protected 32-byte key file for playback. Preserve the original key. Never regenerate over a needed key. Recording pauses on detected sensitive screens and stops on disconnect, write failure, the frame cap or less than 32 MiB free. Check the terminal and dashboard warnings. A crash can leave an incomplete pending frame. Completed frames remain seekable.

Stop capture before running `orvyn recordings --delete "$RECORDING_ID"`. This permanently removes the directory and index. The hub excludes recording files, indexes and usage samples from portable snapshots. Full private filesystem copies may retain these data. Track and remove those copies separately. The application does not manage third-party copies.

## Migration and rollback

The first upgraded client migrates through schema 13. Stop every writer and [back up the full private home](parallel.md#install-or-upgrade) before upgrading. Update all clients together. On restart the hub captures current assignments and recovery flags. Historical states before this upgrade are unavailable. Portable snapshots exclude replay observations. A restored project gets a new local layout identifier and begins fresh history. Full filesystem copies may retain older history.

To withdraw sharing, close the viewer and restart without `--share-timeline`. To downgrade, stop writers and restore the complete pre-upgrade state with matching code in a separate home. Reconcile worktrees, remote changes, revoked credentials and the latest deletion ledger before resuming. Never edit the schema number.

## Repeat the visual checks

From a development checkout with Chromium, Playwright for Python, Git, tmux and cryptography installed, choose a fresh output directory and run the following.

```sh
PYTHONPATH=. python scripts/dashboard_gallery.py /tmp/orvyn-gallery
```

Open index.html in the resulting directory. The adjacent ZIP includes the gallery and images. The fixture uses disposable local Git history, sample accounts and real tmux captures. The menu images render tmux text through bundled xterm.js.
