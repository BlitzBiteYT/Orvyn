# Develop in the owner workspace

[Phase 10 roadmap](roadmap/phase-10.md) · [Design](roadmap/phase-10-master-plan.md) · [Pre-merge audit](phase-10-audit.md) · [Workspace authentication](owner-workspace.md)

## Set up

Back up the full private state directory and stop all writers before [upgrading together](parallel.md#install-or-upgrade) to schema 11. Use a trusted checkout, a private OS account and a private browser. Start the hub in one terminal and run the workspace in another under the same project configuration.

```sh
orvyn hub
# In the other terminal
orvyn workspace --pin
```

Open the one-time link and select **Develop**. Never forward that link to a worker or expose the port publicly. The dashboard, replay and worker terminal mirrors have no development controls. The workspace checks owner credentials, origin, CSRF and local unlock status. Sensitive actions require the existing two-second hold and the configured PIN.

Editing and history need Git and the Python core. For execution use a Linux host with unprivileged nested user, PID, mount and network namespaces, Bubblewrap at `/usr/bin/bwrap`, Bash, util-linux prlimit, Python 3 and a merged /usr layout. The tested preview host also has Chromium at `/usr/lib/chromium/chromium` and the Playwright Python package with its Node driver. Install the optional dependencies from a reviewed checkout in a virtual environment before going offline.

```sh
python -m pip install '.[preview,backup]'
```

Supply the OS packages separately. The owner browser requires no build step. Missing sandbox support disables execution. Missing Chromium or Playwright disables preview and image capture. Termux users should expect file and history tools only. The one-file Linux build does not bundle Playwright. Never disable the browser sandbox to work around a launch failure.

## Follow a worker change

1. In **History**, inspect the branch graph and commit details. Choose **Open** for a local ref or historical commit. The hub uses locally available Git objects. Refresh remote evidence through the normal project workflow first. Remote-tracking refs reflect the last fetch. A worker checkpoint with a locally available base gets a separate baseline revision. A detached historical draft cannot create an owner branch unless tied to a verified task.
2. In **Edit**, open folders or filter by path, select a file and press Ctrl/Cmd+S to save. Use **＋ File**, **Rename** and **Delete** for individual paths. New paths can introduce directories. Use **Syntax view** to inspect highlighted text. Every save creates a private revision. Unsaved edits live in the browser. Save before switching sources, restoring, signing out or closing the page.
3. If the draft, task attempt or selected branch advanced, inspect **History** and open the newer source. Save is blocked on conflicting live files in the selected local worktree. For a concurrent save on the same source, inspect the original and newer text, choose **Keep buffer and resolve** and manually combine your changes before saving again. If the source itself moved, copy any desired buffer changes before opening the new source. A draft never overwrites a worker checkout. Only verified local commits are opened. Remote uncommitted work cannot be observed.
4. Use **Review branch** to review the full change and create a local `owner/draft-N` branch with that revision as a new commit. An existing unrelated ref blocks publication. After interruption, check the publication record and repeat on the same revision to reconcile the exact ref. Use **Draft review in Manager Chat** next to the published commit to request a review plan. Use the normal project review process for integration. No push, approval, worker verdict, dispatch or shared branch update occurs here.
5. **Checkpoint** adds a named point in history by revision number. **Restore** shows the complete list of changed files, with bounded text patches. Close active jobs and save or discard pending edits. Hold to confirm. The old tree and its private files are retained as a verified **recovery** revision. Compare or restore this revision through History. To propose a shared rollback, first open the current branch tip. Choose **Prepare revert** beside an older revision to copy its entire tree onto that current base, including deletions. Confirm the diff. Use **Review branch** to create a separate commit for review. This can affect unrelated changes since the selected revision, so check all paths. Restore never resets a shared branch.

Draft storage uses content-addressed SQLite blobs and immutable manifests. The newest revision is the active draft for this hub. Restoring a revision inserts the recovery and restored manifests in one transaction. A failed verification or aborted transaction leaves the old revision active. Limits are 10,000 regular files and 32 MiB per tree, 1 MiB per editable UTF-8 file and 96 MiB of unique draft content. Keep a backup before reaching these limits. No automatic pruning removes recovery content. Symlinks and submodules block opening the tree. Use a compatible project snapshot. The UI shows the first 250 matching paths, so narrow searches for large projects.

## Preview a change and request feedback

In **Preview**, approve a JSON argument list once. For a static site with index.html at the root, accept the suggested command.

```json
["python3", "-m", "http.server", "8000"]
```

For a live application, use an installed executable with project-relative arguments that serves HTTP on port 8000 inside the sandbox. Dependencies must already be available in the system runtime or project tree. The working directory is /work. The project cannot access host package caches or install from the network. Use fixture data and keep credentials out of project files and command arguments.

Set a path and viewport, then start the selected revision. A separate Chromium process renders the site in a disposable network namespace. Only PNG frames and bounded interaction data reach the owner page. Click, type or scroll in the frame. Use **Update frame** after asynchronous changes or enable **Refresh each second**. Inspection pauses automatic refresh. If the page navigates or its pixels change before a click, the browser refreshes the frame and discards that click. After saving, start the new revision to switch. Inspect coordinates remain tied to the displayed frame. Select **Inspect element**, click the button and add a comment. **Draft in Manager Chat** prepares editable text for planning. Review all page-derived labels, paths and comments before sending. M01 receives no image automatically. For a screenshot, choose **Mask a region** and select opposite corners over sensitive content. Repeat as needed. Check the image option and confirm to store the displayed PNG in private Files. The image remains in Files until separately deleted, even if you cancel the draft. Confirm sharing again at send time. Sending and approval are separate.

**Compare** renders two revisions with the same command, viewport, route, scale, locale, time zone and colour scheme. Scroll or zoom the pair beside the source diff. Inputs are masked. Text and custom controls can contain sensitive data. Use clean fixtures, especially for time-dependent pages. Captures stay in browser memory. Use **Clear images** or close the workspace to discard the comparison. An image explicitly uploaded to Files has its own lifetime.

## Test and use the shell

In **Tests**, approve an argument array such as `["python3","-m","unittest","discover"]`. Review the exact command before launching. Results retain revision, elapsed seconds, exit code, status and bounded output. Rerun uses the original revision. Select **Revoke** to stop jobs using that command and disable future launches and reruns. Reapprove any needed commands after backup recovery. A local result cannot clear an integration gate. Output filtering is best effort. Keep secrets out of tests.

**Terminal** opens a dedicated writable copy for up to ten minutes. Treat a shell grant as permission to execute any project command inside that copy. Type `exit`, select changes, inspect the diff and confirm import before closing. An advanced draft blocks the import. Forced teardown, expiry or closing without importing loses disposable changes. Terminal input and scrollback stay out of run history.

Each job gets a new environment, a private loopback network, a bounded writable project filesystem and a separate process namespace. Project commands use per-process limits. Test timeout is two minutes. Preview and shell sessions last up to ten minutes. There are at most four simultaneous project jobs. Stop, hub loss and expired access revoke active jobs. If the workspace process crashes, restart the hub to mark orphaned rows interrupted. Use a dedicated resource-limited host for untrusted projects. Per-process limits do not impose an aggregate host memory ceiling.

## Back up, disable and recover

Standard portable snapshots omit Develop content. With a private recovery key configured per the [operations guide](operations.md), run `orvyn backup run --private` to create a local encrypted snapshot in `ORVYN_HOME/updates`. It includes saved draft content and test results. Verify the returned file with `orvyn verify-backup FILE`. Restore under the original Git identity to an empty private home with `orvyn restore FILE --approve` after retiring the old writer. Reconcile the recovery hold. Approve commands again after restoration. Preserve the original repository separately. Snapshots do not contain full Git history. The encrypted database limit is 128 MiB.

For a restricted pilot, set `ORVYN_DEV_DISABLE=run,terminal,preview` before starting the owner workspace. Other switches are `edit`, `restore` and `inspect`. Disabling inspection blocks the whole Develop API. To downgrade, stop writers, preserve schema 11 separately and restore a matching earlier backup with the previous version.
