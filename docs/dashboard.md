# Orvyn dashboard and terminal menus

The workspace follows a single hub. Use the terminal for commands and decisions. The browser monitors that hub through a private, read-only link.

## Install the review branch

Use Python 3.10+, Git and tmux on Linux. On Termux install python, git, tmux and python-cryptography with pkg and use a virtual environment with system site packages. The viewer has no JavaScript build step or external assets. Install the backup extra for encrypted recordings and backup support.

```sh
git clone --branch dashboard-redesign --single-branch https://github.com/BlitzBiteYT/Orvyn.git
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
orvyn watch --status-only
```

Open the full printed link, including its private fragment. Use Ctrl+C to close the viewer. Reopen the original link to authenticate a refreshed tab. The token is held in memory. For a phone or another computer, run the following on the client and open the private link on that client.

```sh
ssh -N -L 8765:127.0.0.1:8765 user@hub-host
```

Do not expose the viewer publicly. Anyone with the link and network access can read everything granted to that viewer. Never use a browser link for privileged approval or shell input.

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
- **Terminals** mirrors selected local tmux screens. Cloud observations stay separate. Drag pane headers to swap tiles. Resize vertically using the lower corner on desktop, pin a manager, focus one pane or expand fullscreen where supported. Swipe a header to cycle on phones. Layout can stack panes or save named presets. Presets use pane positions, so restore with the original selection order.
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

Never select login screens, credentials or private output. Common sign-in and secret patterns suppress entire frames before live display and capture. This cannot guarantee redaction. Use a dedicated non-sensitive pane even for live-only use. The example assumes the default orvyn tmux socket and pane %0. Inspect actual IDs first.

```sh
tmux -L orvyn list-panes -a
export ORVYN_BACKUP_KEY="$HOME/.orvyn-recording-key"
# Create once if no key exists. Keep it outside Git and the state directory.
orvyn backup keygen
orvyn watch --record W01 W01=%0
# Stop watch with Ctrl+C, then list IDs and explicitly authorize one.
orvyn recordings
orvyn watch --status-only --playback "$RECORDING_ID"
```

Capture only runs during that viewer process. Changed frames use authenticated AES-GCM encryption with per-frame random nonces and recording ID and frame number as associated data. Use the same protected 32-byte key file for playback. Preserve the original key. Never regenerate over a needed key. Recording pauses on detected sensitive screens and stops on disconnect, write failure, the frame cap or less than 32 MiB free. Check the terminal and dashboard warnings. A crash can leave an incomplete pending frame. Completed frames remain seekable.

Stop capture before running `orvyn recordings --delete "$RECORDING_ID"`. This permanently removes the directory and index. The hub excludes recording files, indexes and usage samples from portable snapshots. Full private filesystem copies may retain these data. Track and remove those copies separately. The application does not manage third-party copies.

## Migration and rollback

Schema 7 adds samples, task intervals and recording metadata under a transaction. Existing task IDs, sessions, permissions, holds and approvals remain intact. New observations start accumulating after upgrade. Older schema 5 and 6 portable backups migrate during verification or restore. Maintain sufficient private disk space for history. To roll back a manual upgrade, stop all writers, retain the new state separately, restore the complete pre-upgrade copy and matching clients, then review outstanding runs and revocations before resuming. Never point older code at schema 7.

## Repeat the visual checks

From a development checkout with Chromium, Playwright for Python, Git, tmux and cryptography installed, choose a fresh output directory and run the following.

```sh
PYTHONPATH=. python scripts/dashboard_gallery.py /tmp/orvyn-gallery
```

Open index.html in the resulting directory. The adjacent ZIP includes the gallery and images. The fixture uses disposable local Git history, sample accounts and real tmux captures. The menu images render tmux text through bundled xterm.js.
