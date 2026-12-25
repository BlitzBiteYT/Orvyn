# Phase 9 development validation

See the [pre-merge audit](phase-9-audit.md) for the expanded regression runs, fixes and device limits.

## Initial implementation

[Living Hub 2.0 guide](dashboard.md#session-replay) · [Implementation plan](roadmap/phase-9-master-plan.md) · [Acceptance criteria](roadmap/phase-9.md)

The phase-9 branch builds on `e0493aa`. On Linux x86_64 with Python 3.12, Git, tmux, Playwright and Chromium, all **144 discovered tests** passed across development runs. The four original regression groups ran 72, 13, 6 and 47 cases. New coverage adds five timeline cases and a Parallel evidence case. Affected cases were rerun after fixes. The large upload and offline model tests ran with `ORVYN_LARGE_UPLOAD=1` and `ORVYN_TEST_MODEL=qwen2.5-coder:1.5b` on a local Ollama instance with cloud disabled.

| Check | Observed result |
|---|---|
| Replay | Two passes over a real local assignment with a failing test, corrected checkpoint and review. Keyboard seek and jump controls worked. Worker, task version, attempt, job count, Git refs and local position stayed unchanged. |
| Access | Audit-only links could not read timeline routes. Separate viewers could not reuse session handles. Private checkpoint text and raw run IDs were absent. Two authenticated Parallel workers produced one question and reply pair even with a retried question. |
| Checks | A failing Relay check produced no live celebration. The first pass produced one and the repeated pass produced none. Two Parallel tasks required passing tests, build and candidate CI before a success event. |
| Recovery and retention | Restart preserved the prior session. A schema 9 fixture kept its assignment through migration. Portable export removed replay data and changed the layout identifier. Rollback of an uncommitted transaction and bounded retention were checked. |
| Interface | Verified 320, 390, 768 and 1440 CSS pixel widths and reduced motion. The gallery exercised desktop and phone replay, real local tmux screens, recording playback, stops and recovery. The installed wheel served the script and authenticated sessions endpoint. |
| Performance | A local Chromium run over 10,000 synthetic one-task checkpoints measured 69.4 ms p95 across 50 distributed seeks, from slider input to the matching event label. This is a development-host measurement. |

The gallery fixture checks the Parallel launch reservation before the running state. Browser tests use visible locators so the viewer retains its strict script policy. Run `python -m unittest discover -v`, `ruff check orvyn tests`, `ruff format --check orvyn tests` and `node --check` on the modified viewer scripts. For a focused run use `python -m unittest tests.test_timeline tests.test_living tests.test_live tests.test_parallel.Parallel.test_timeline_all_required_evidence -v`. Follow the [gallery procedure](dashboard.md#repeat-the-visual-checks) to regenerate the synthetic screenshots.

Physical Termux performance, long-running device power use, production SSH and live connected Codex sessions remain field checks. The automated tests use a simulated paired transport and controlled CLI progress for those paths. The history uses one compressed snapshot per visible transaction instead of the proposed periodic baseline plus deltas. Each retained position is independently seekable. The replay starts at the first observation after upgrade.

# Phase 8 validation

See the [pre-merge audit](phase-8-audit.md) for the latest regression results, live Ollama review and remaining field checks.

## Initial development validation

[Collaboration guide](collaboration.md) · Implementation at [279edb5](https://github.com/BlitzBiteYT/Orvyn/commit/279edb5f48625f253dfef441dcd70d54fb275d3f)

Linux x86_64, Python 3.12.14, Git 2.56.1, tmux 3.5a and headless Chromium 156. The unmodified Phase 7 baseline passed 122 tests and skipped two. During implementation the four regression groups ran 42, 23, 39 and 29 cases. The additional paired-device test and the optional 500 MB upload test passed separately. Across 134 discovered tests, 133 passed and the real Ollama test remained unrun. The nine collaboration cases passed again after the final inbox and UI changes. Ruff lint and formatting checks and the owner JavaScript syntax check passed.

- Migrated a disposable schema 8 hub from commit 3c8fd3a with a conversation and an approved task. Checked foreign keys, exported a capability-scrubbed snapshot and confirmed the previous client refused schema 9.
- Exercised task blocking and recovery, a 390-pixel-wide owner workspace, project separation, deleted memory after restoring old rows, and worker messaging through a local socket and a simulated SSH transport with separate device keys.
- Used real Git commits and worktrees with a controlled AI response. Checked rejection, changed target, changed reviewer, wrong PIN, an interruption after ref creation, idempotent recovery, Parallel candidate parents and Relay re-checkpointing.
- Live AI review, a production SSH host, protected-branch landing and physical Termux behavior still need field verification. No live model was provisioned for the Ollama test.

Reproduce the regular checks with `python -m unittest discover -v`, `ruff check orvyn tests`, `ruff format --check orvyn tests` and `node --check orvyn/web/owner.js`. Use `ORVYN_LARGE_UPLOAD=1` for the large disk test. Only set `ORVYN_TEST_MODEL` for a provisioned offline model.

# Living Hub validation

- Linux x86_64, headless Chromium, Python 3.12 and tmux. All 106 existing tests passed across four test groups, including the local Ollama check with smollm2:135m. The additional Living Hub browser test passed separately. After UI fixes, all six tests in `python -m unittest tests.test_living tests.test_dashboard -v` passed.
- `PYTHONPATH=. python scripts/dashboard_gallery.py /tmp/orvyn-gallery` visited 17 pages on desktop and mobile, checked intermediate widths, opened the worker inspector, checked the general mirror, and exercised emergency and recovery holds. The standard gallery uses manual workers. It does not require live Codex accounts.
- A separate disposable Parallel project exercised the 90% context flag with a 93.75% sample, a project stop, custom nicknames and accessories, pause and resume, drag, zoom and reset. The browser test used controlled frame responses to check the progress label, sensitive frame removal, motion preferences, safe text rendering and stop priority.
- A local test provider drove real Codex CLI sessions in tmux. The inspector showed a real CLI edit and a separately authorized checkpoint comparison with signed green and red lines. The motion demo used scripted status transitions in the dashboard, including a team hold, session replacement and Relay handoff. Its silent H.264 MP4 decoded successfully at 1280 × 800, 24 fps, 600 frames. The gallery rendered 15 images in an offline Chromium context.

The animation is a visual projection. It does not authenticate a worker's activity or confirm cancellation. Physical phones, Termux, live paid accounts, new remote hardware and non-Chromium browsers were not tested for this change. Reduced and full motion were exercised. Battery savings were not measured. See the [Living Hub guide](dashboard.md#living-hub).

---

# Codex Live validation

See [Codex Live setup](dashboard.md#codex-live). No migration or additional browser dependencies are required.

- Linux x86_64, Python 3.12, tmux and headless Chromium. The full suite ran in four groups with `ORVYN_TEST_MODEL=smollm2:135m`. All 105 tests in those groups passed. An additional relay expiry and filtering test passed separately, for 106 distinct tests. The local model check used Ollama. The targeted terminal and live tests were repeated after adding the optional standalone Codex launch.
- The local run began with an empty dashboard, then discovered a newly launched W01. Codex CLI 0.172.0-alpha.2 displayed the startup screen but did not send the assignment to the loopback provider in the shared-server trial. With `--no-daemon`, the provider received the brief instruction and the dashboard displayed its scripted response. No production account was used.
- The Codex Live gallery used dedicated interactive Codex processes attached to four manual assignments and an optional M01 in disposable workspaces. Scripted loopback responses exercised real CLI patch operations in two directories. Both files changed and the CLI rendered red deletions and green additions. Context and usage are sample readings. Chromium exercised grid, focus, selectable split, manager pinning, Usage navigation and phone widths. The 13 PNGs were checked in an offline HTML document and the ZIP passed an integrity check.
- A separate installed wheel and a loopback OpenSSH server exercised the restricted key, claim, live screen transfer and disappearance after disconnect. The account check was simulated. Tests also rejected another worker’s key, a revoked binding, remote recording and stale frames. The gateway suppressed a sensitive frame with embedded formatting. A manually reported Cloud job displayed status without a CLI.
- `scripts/dashboard_gallery.py` separately exercised all 16 views and nine terminal menu groups with the general mirror, saved presets, split selection, Git colors, playback, holds, and exclusion of unrelated manual shells from Codex Live.

No physical Termux phone, separate remote machine, paid provider account or actual Cloud execution was tested for this change. Process inspection needs readable Linux /proc metadata. Sensitive-content detection is heuristic and sampling can miss short-lived output. Remote senders control their devices.

---

# Dashboard redesign validation

See the [dashboard runbook](dashboard.md) for activation, rollback and the reproducible screenshot fixture.

- Tested on Linux x86_64 with Python 3.12.14, Git 2.56.1, tmux 3.5a and Chromium 156.
- All 101 tests passed with no skips in 315.558 seconds using `ORVYN_TEST_MODEL=smollm2:135m python -m unittest discover -v`. The local inference check used Ollama with the installed smollm2:135m model. The distribution test built local wheels and exercised a test signer, upgrades, migration and rollback.
- The targeted dashboard, terminal, status-only and private-theme checks passed again after the final viewer edits. Ruff lint and formatting, JavaScript syntax and Git whitespace checks passed. A locally built wheel contained the current viewer assets and the new Python modules.
- A disposable schema 6 database upgraded to 7, preserving the draft task and passing SQLite integrity checks. A status-only viewer denied ungranted event history, Git blobs, trees, playback and an invalid history range. Unauthenticated requests failed on each private endpoint.
- Tests covered filtered Git paths, symlinks, sensitive screens, encrypted frame tampering, low-space refusal, recording deletion, missing readings, interval clipping, 40-column menus, real tmux, emergency stops, scheduling conflicts, crash recovery, backup restore and team context refresh.
- Chromium selected all 16 views at 1366 and 390 pixels, checked additional widths of 320, 768 and 1920 pixels for horizontal overflow, opened task details, restored a preset and played recorded frames. The Changes page showed signed green additions and red deletions at both capture widths. The fixture captured four real local panes, an expanded pane, a context hold, a stop and a recovery hold. A separate tmux session exercised the main menu, nine submenus and Escape navigation.
- The gallery contains 46 PNGs. The ZIP passed integrity checks. The self-contained HTML rendered all 46 images in an offline browser context. The project, manual context samples, account windows, example checkpoint and budget are disposable fixtures.

Physical Termux devices, live Business telemetry, external backup destinations and other browsers were not exercised here. Sensitive-screen detection is heuristic. Keep sign-in and secret material out of mirrored panes. Historical durations describe observed task states and can include downtime. Snapshot comparisons use explicitly authorized immutable commits. Playback uses sampled screens and cannot reconstruct missed changes.

---

# Six-phase audit

[Scope and remaining gaps](final-audit.md) · [Master plan](../MASTER_PLAN.md) · [Reproduction](#reproduction)

**92 tests passed with zero skips or failures** on Linux x86_64 with Python 3.12.14, Git 2.56.1 and tmux 3.5a. The final run used five unittest processes and compared the total against discovery. It included the real-model test with `ORVYN_TEST_MODEL=smollm2:135m`.

| Suite group | Passed |
|---|---:|
| Automation and cross-phase audit | 21 |
| Extensions and distribution | 17 |
| Operations and Relay | 30 |
| Parallel | 9 |
| Shared Relay and terminal | 15 |

The initial run caught a missing planning input in the simulation fixture. A new 40-column tmux test also caught loss of the first search character. Both were corrected before the full rerun. Ruff lint and format, JavaScript syntax, installer and build script syntax, Git whitespace checks and local Markdown file references passed.

## Independent checks

- The rebuilt Linux x86_64 executable passed diagnostics, isolated simulation and the Relay demo. Its SHA-256 was `99129387fd34fe5b810a88560ec7b372380ffa62b0c0b81c5e56a5f60b0ff9d6`.
- The executable ran in a temporary Git repository with no remote. Ollama 0.40.25 reported cloud disabled and used preinstalled `smollm2:135m`. The operator supplied the plan and review. The harness confirmed the model wrote exactly `print(42)` before running it, then observed 42. Both local checks passed and the approved work reached DONE at `0ab74112be2a8bc0a66a65d65b39339d8ad75259` in that disposable project. Separate `strace -f` logs for the workflow and Ollama showed only loopback IP destinations for `connect` and `sendto`. This observation covers these processes, their children and those two calls.
- A killed Phase 5 hub from [eeb370c](https://github.com/BlitzBiteYT/Orvyn/commit/eeb370c53b3a48d8762cad1063a5c2d979e553d2) retained the original run and passing checkpoint after installing this build. Owner recovery, submission, review, schema 6, SQLite integrity and foreign keys passed. Distribution tests exercised signed local upgrade fixtures, tamper rejection, rollback and a forward-only migration.
- A temporary loopback OpenSSH server with a dedicated test key exercised installed mobile status, stop, rejection of an unsupported command and revocation. The disposable fixture disabled StrictModes for its temporary path. Production installations should retain normal ownership checks. A real rclone process delivered and authenticated a snapshot through a **local backend**.
- Headless Chromium at 390 and 1366 pixels displayed real tmux text, the paper theme, a stop and an approval notice. Selecting a dependency focused its queue entry. A saved stacked layout survived reopening the original private link. The separate terminal tests covered unauthenticated requests, rejected input and two real panes.

These results cover local software. Account-specific telemetry, live hosted execution and remote services remain subject to the [deployment checks](final-audit.md#delivery-milestones). The historic reports below describe earlier builds.

# Phase 6 audit

This audit starts at [168a0b2](https://github.com/BlitzBiteYT/Orvyn/commit/168a0b21feaa2030e3220155cd4c07fcba626918). The scope is the Phase 6 delivery row, sections 19–21 and applicable safety and acceptance checks in the [master plan](../MASTER_PLAN.md). The [offline runbook](extensions.md) and [managed install procedure](distribution.md) describe the revised behavior. The database remains at schema 6.

**82 tests passed without skips.** All discovered tests ran in five unittest processes. Automation passed 13, Parallel 9, Operations and Relay 28, Shared Relay and terminal 15, and Extensions and Distribution 17. Ruff lint and formatting, JavaScript and shell syntax checks and local documentation targets passed. The Linux x86_64 host used Python 3.12.14, tmux 3.5a and Git 2.56.1.

The rebuilt executable passed diagnostics, simulation and the scripted Relay demo. In a separate repository without a remote, the executable completed a project using cloud-disabled Ollama 0.40.25 and the preinstalled `smollm2:135m` model. The operator fixture supplied planning and review. The generated program and output passed both checks, and the exact approved commit `ba4730a07c7de9e1714496ae2251980d40f313ea` reached DONE in the disposable project. Separate traces of the executable workflow and Ollama with their child processes captured only loopback IPv4/IPv6 destinations for `connect` and `sendto`. This observation is limited to those processes and system calls. The audit build's executable SHA-256 was `5ebf8182c0b3ef0a1f3bf547e4e413a15339d0b65f1a719a0b4086de449594ee`.

| Requirement | Finding and regression evidence |
|---|---|
| Offline execution and approval | Imported evidence could satisfy a local check, and a Relay target could advance beyond the approved commit. Offline checks and builds now require actual commands. The hub checks the attempt, target, source and approved commit before completion. The new test adds a further target commit and confirms the task remains authorized but incomplete. Connected evidence imports remain available. |
| Runner and model boundaries | Offline commands must be explicitly allowed. Each filtered helper checks that IPv4 socket creation returns EPERM. Ollama results with interruption, truncation or a remote model are rejected. The real local model test checks the generated statement before executing it. |
| Checkpoints and recovery | Assignment bases are pinned in addition to explicit checkpoints. The owner can inspect test results and the patch by SHA. A changed worktree parent stops a save until it has been verified. An offline schedule waited through a global stop and a killed hub. Clearing the stop left recovery in effect until owner approval. |
| Plugin permissions | Duplicate manifest fields and wrong-project file access are rejected. File metrics use bounded, local-only Git reads. Mixed public and loopback DNS answers failed before opening a socket in a mocked resolver test. Failures disable the grant and keep diagnostics local. No live public webhook was contacted. |
| Simulation and earlier modes | The scenario tests preserve live refs and hub state, exercise failed and disconnected workers and verify that the team waits at 90%. The read-only dashboard displayed real tmux output, stop status and notifications in Chromium at 390 and 1366 pixels. |
| Installation and rollback | The installer refused a linked launcher directory. Signed upgrade tests use local keys and temporary release fixtures. The activation record moves with the new version. Substitution of a different valid snapshot and changes to the old application each blocked rollback. The tests cover both unchanged and forward-only schemas. |

The results below from the original implementation are retained for comparison. The deployment checks under [Open checks](#open-checks) remain outstanding.

# Initial Phase 6 validation

[Offline runbook](extensions.md) · [Install and update](distribution.md) · [Operations](operations.md)

**76 tests passed without skips** across five unittest groups. The 11 Phase 6 tests passed on rerun after the changes described below. The test host was Linux x86_64 with glibc 2.41, Python 3.12.14, Git 2.56.1, tmux 3.5a, libseccomp and cryptography 50.0.0. The local inference service was Ollama 0.40.25 with cloud disabled. No production provider credentials or publisher signing keys were used.

## Reproduction

Use a clean source checkout with Git, tmux, OpenSSH tools, zone data, Linux libseccomp, Python with venv and pip, setuptools 77.0.3+, wheel and the backup extra. Preinstall the model and [start Ollama with cloud disabled](extensions.md#prepare-a-private-checkout) before the test. The real inference test skips unless the model variable is set.

```sh
export ORVYN_TEST_MODEL=smollm2:135m
python -m unittest discover -v
ruff check orvyn tests scripts
ruff format --check orvyn tests scripts
node --check orvyn/web/view.js
sh -n install.sh
sh -n scripts/build-linux.sh
```

## Local evidence

The [GitHub bootstrap](distribution.md#managed-installer) fetched the exact [Phase 6 implementation commit](https://github.com/BlitzBiteYT/Orvyn/commit/94b9901a6c8984f055609730a17f6b953c56591e) and installed 0.6.0.dev0 in a fresh prefix. From outside the checkout, the installed launcher passed diagnostics, the example simulation and the scripted demo. The source archive included the installer, tests, runbooks, license and examples. The wheel included the runtime, dashboard assets and licenses. Ruff checks, shell syntax, JavaScript syntax and local documentation link targets passed.

- **Real model.** In a new repository without an origin, Orvyn loaded the installed tag `smollm2:135m` with manifest digest `9077fe9d2ae1a4a41a868836b56b8163731a8fe16621397028c2c76f838c6907`. An approved file-based plan requested a script printing 42. Ollama generated the single statement `print(42)`. The operator fixture inspected the code, saved a private checkpoint, checked the source and output, imported a passing review, approved the exact SHA, fast-forwarded the disposable target and verified DONE. A traced source run used checkpoint `495b9e882f651fbf2680595a9ec84435f731a21c` in that temporary repository. Its traced IPv4/IPv6 connect and sendto calls only targeted 127.0.0.1 port 11434. This exercises a constrained inference task. Planning and review were supplied by the fixture.
- **Failure handling.** Under build load a 30-second test harness deadline expired. The harness now accommodates the connector timeout. A separate open-ended small-model prompt hit the generation limit and the incomplete output was rejected. The reproducible test specifies the expected JSON and checks the exact single statement before execution. Model compliance is not guaranteed.
- **Isolation and recovery.** A test command received a kernel permission error opening a socket. The offline CLI rejected remote providers, SSH, network plugins, external alerts, remote storage, PR retrieval and updates. A killed hub retained its checkpoint and emergency hold. Approved recovery produced a separate branch. The offline snapshot retained its offline policy and recovery hold and omitted plugin grants. A Parallel Mode run checked the source and candidate locally and reached completion with an unreachable configured origin.
- **Extensions and simulation.** Wrong hashes, unsupported APIs, unsafe paths and invalid permissions were refused. A missing file disabled both manually invoked and completion-triggered extensions in separate cases. The hub dispatched subsequent work. Simulated rate limits, failed outcomes, a disconnected worker and a 90% team barrier used virtual time. Live refs and the hub report stayed unchanged.
- **Phase 5 migration.** A separate run started the audited [Phase 5 code](https://github.com/BlitzBiteYT/Orvyn/commit/eeb370c53b3a48d8762cad1063a5c2d979e553d2), wrote an encrypted snapshot and killed that hub. The new code migrated the original database and independently restored the legacy snapshot into a fresh directory. Both opened on recovery hold with the draft intact.
- **Regression coverage.** The previous 65 tests passed across automation (13), Parallel (9), Operations and Relay (28), and Shared Relay and terminal tests (15). These cover scheduling conflicts, emergency stops, authorization, the team refresh barrier, account controls, crash recovery and real tmux panes. A separate Chromium check at widths of 390 and 1366 pixels showed actual tmux output, the selected theme, stop status and inbox without horizontal overflow.
- **Installation and updates.** A wrong bootstrap digest failed before installation. The valid local wheel installed in a new managed prefix. Temporary Ed25519 keys authenticated two fixture releases. Checking alone left the active version unchanged. Tampered metadata, wrong approval, altered wheels and mismatched migrations all failed. The same-schema update retained state through rollback. The forward-only fixture added a marker table and advanced the schema. Its first rollback exposed an older verifier opening newer state. Verification now runs in an empty home. The regression confirmed that rollback restores a new directory on hold and leaves the upgraded database intact.
- **Standalone build.** PyInstaller 6.22.3 produced the Linux x86_64 executable. Its diagnostics detected Git, cryptography and the runner filter. The scripted Relay demo and the four-worker example scenario passed. The demo uses external python3 for its project script. After enabling reuse of the extracted runtime in helper processes, a separate executable run reached DONE at disposable checkpoint `c56bcf0570c489701fe96146f6ff8ac48871ab56`. It verified the generated script and its output. The test subprocess also checked that private PyInstaller environment variables were removed. Separate `strace -f -e trace=connect,sendto` runs covered the executable workflow and the temporary Ollama daemon with its child processes. All observed IPv4 and IPv6 destinations were loopback. That earlier executable's SHA-256 was `d6d50d258025059b36a75993aa8b02ab5fa1df3b6592b2757d8a60b5bf52887c`.

## Open checks

Physical Android/Termux, other CPU architectures, macOS, native Windows, WSL and older Linux runtimes have no Phase 6 validation here. The Python minimum is a packaging target. Live Business and Cloud jobs, remote backup transports, external plugin deliveries, a production signed feed, public package ownership and release distribution remain unverified. No model is shipped. No release was published. Tracing on the test host is scoped to the observed processes and window. It is not a whole-device air-gap certification. Use trusted local storage, source, tools and a dedicated cloud-disabled Ollama instance.

# Phase 5 validation

See the [operations runbook](operations.md) for the supported policies, controls and restore procedure. Reproduce the Linux checks from the project root with Git 2.38+, OpenSSH tools, tmux, Python 3.10+, IANA zone data and the backup extra.

```sh
python -m pip install '.[backup]'
python -m unittest discover -v
python -m orvyn demo
```

The final Linux run passed **65 tests with no skips** across four unittest processes. Automation passed 13, Parallel passed 9, operations and Relay passed 28, and shared and terminal passed 15. The environment used Python 3.12.14, Git 2.56.1 and tmux 3.5a. Ruff lint and format checks and the JavaScript syntax check passed.

The test projects use private temporary state and local bare Git origins. No Cloud or external notification credentials are required. The backup tests skip without cryptography. Install tmux to include the real terminal tests.

| Area | Evidence |
|---|---|
| Scheduling and recovery | A recurring occurrence blocked by both a worker and global stop survives a killed hub. Clearing stops leaves recovery intact. A consumed occurrence cannot start twice. A missed window stays missed. Sleeping through an expired SSH offer leaves only one fresh ticket in the next window. A paired worker can read a stop and return a verified result during recovery. The owner must reconcile the run and clear the stop separately. Additional cases cover conflicting schedules, DST gaps and folds, both stop policies and overlapping duration caps. |
| Team refresh | A 90% reading holds dispatch without stopping the worker. A worker pause, window pause or stopped recovery outcome keeps the flag until the owner resolves a verified handoff. The four-worker regression checks two sticky flags, compaction, a restart and a queued fifth task. |
| Emergency stop | A scheduled managed turn uses the local Codex fixture and a real controller. The matching turn receives an interrupt. A stop during Git preparation prevents the test command from starting. An unclaimed SSH ticket is withdrawn. A running attempt prevents premature clearance. |
| Backups | The tests remove pairing and PIN material, combine pending triggers, authenticate ciphertext and reject altered bytes, incomplete schemas and misplaced recovery keys. Interrupted writers and preparation failures leave delivery records. A failed destination leaves other copies usable. Recovery from the second copy retains a checkpoint, stop and repair count. Another failed repair produces one escalation. |
| Authorization | Tests use generated SSH keys with a local forced-command transport fixture. Coverage includes rejected worker actions, expiry, revocation, scoped file inspection, expired and consumed grants, invalidation of elevation on task changes, rate-limited local unlock and a mobile command allowlist. |
| Reports and delivery | Tests check stale readings, explicit spending, grouped and disabled notification routes, independent stop alerts, scheduled and event reports, revision-bound documentation, missing score inputs, rounding, audit redaction and data-only theme round trips. |

## Additional local exercises

- Created a project with the [Phase 4 source](https://github.com/BlitzBiteYT/Orvyn/commit/dba468b72fe239f166c4b78a6ffb9cada3a15b2d), published a checkpoint to a disposable origin, recorded a passing check and killed the hub. Installed the new package, upgraded the database and verified the original run ID and checkpoint, recovery approval, review, schema version 5, SQLite integrity and foreign keys.
- Checked a 40-column pseudo-terminal with NO_COLOR and both stop shortcuts. Headless Chromium at 390 and 1366 pixels displayed live tmux text, the paper theme, a stop and grouped inbox entries. Verified the mirror retained its original foreground color and the page fit each viewport.
- Used a disposable loopback OpenSSH daemon, an installed package, a dedicated Ed25519 key and a pinned test host key. Mobile status and emergency stop worked. An out-of-scope command and a revoked key were denied. The disposable daemon required StrictModes off because of the sandbox's root directory ownership. Production SSH permissions and normal StrictModes still need deployment verification.
- Exercised the actual rclone copy, download and independent authentication path using a local test remote. Verified a scheduled local snapshot under a global stop and checked that the stop remained in place.

## Deployment checks still open

Use a disposable project and authorized accounts before enabling unattended work. Repeat on the intended Termux device, including sleep and wake. Verify OpenSSH restrictions and phone key revocation over the deployed network. Exercise a real Business workspace, provider sandbox, Cloud cancellation and publication, provider billing limits, private Drive and SFTP destinations, and each opted-in notification channel. Test recovery from a second host with the old writer retired. Local fixtures cannot establish these deployment properties.

# Phase 4 validation

Run the following from the checkout with Python 3.10+, Git 2.38+, OpenSSH tools and tmux installed. No signed-in account is needed.

```sh
python3 -m unittest tests.test_automation tests.test_shared.Shared.test_cloud_automation_stays_on_assigned_device -v
python3 -m unittest discover -v
python3 -m orvyn demo
```

The Phase 4 Linux run passed **40 tests with no skips** and the offline demo. The Python tests use a local stand-in for Codex, disposable Git remotes and a simulated SSH transport. They make no billable calls.

| Scenario | Evidence |
|---|---|
| Independent execution | Two local App Server stand-ins must both reach running in distinct worktrees before either can stop. Interrupting the first leaves the second active. |
| Dispatch and identity | Concurrent Cloud requests produce one launch. Wrong workspace, another paired key, an owner acting as the paired user and duplicate dispatches are rejected. A lost receipt survives restart and binds once. |
| Retrieval and cancellation | The fixture returns pending, ready and unknown responses, an out-of-scope patch, a changed provider diff and a mismatched published tree. Only the matching tree checkpoints. Cancellation holds the assignment until confirmation. Reconnect reads the original turn. |
| Context | Four active workers, W01 at 90%, a lower reading and W03 over a worker override. Recovery holds the fifth task. Only W01 and W03 get new IDs, once. Separate tests exercise matched compaction, unrelated thread and turn events, a missing checkpoint, manual refresh and explicit closure. A turn that finishes while the hub is offline retains its threshold crossing and waits for recovery approval. |
| Access and usage | The authenticated status-only response includes provider state without a fabricated pane, private references or task title. Only the explicit usage request invokes the limit method. Relay check evidence follows the verified commit. |

A foreground watch against the Cloud fixture went from pending to verified across a 15-second polling interval, recorded the published SHA and paused without granting approval.

A separate migration exercise used the Phase 3 source at [47f4510](https://github.com/BlitzBiteYT/Orvyn/commit/47f45105d22e3f630bee4749b0a8e61ada104d81), killed the hub with a verified checkpoint and passing check and installed the 0.4.0.dev0 wheel. The upgraded hub preserved task, revision, worker, attempt, SHA and check IDs. Owner recovery, review, approval and integration succeeded against a disposable local origin. Schema 4 passed SQLite integrity and foreign key checks, with no invented jobs. The installed offline demo also passed. A separate Chromium check exercised two real tmux panes, focus and the status-only layout at 390 and 1366 pixels.

## Client capabilities and live pilot

Local inspection used `codex-cli 0.172.0-alpha.2`. We checked the installed CLI help, the generated App Server v2 schema and an unauthenticated stdio initialization. The [official App Server reference](https://developers.openai.com/codex/app-server/), [CLI reference](https://developers.openai.com/codex/cli/reference/) and [matching Cloud CLI source](https://github.com/openai/codex/blob/rust-v0.172.0-alpha.2/codex-rs/cloud-tasks/src/lib.rs) document the interfaces and output. The experimental Cloud commands inspected were `exec`, `list`, `status` and `diff`. This client exposed no Cloud cancel command or explicit Cloud model option. A signed-in environment probe is required on each deployment. Unknown response formats need manual inspection.

**Still to verify live.** Follow the [provider runbook](provider-automation.md) in a disposable repository with authorized Business users. Record the actual client versions, workspaces, environment isolation and starting commits. Confirm two independent Cloud IDs and overlapping timestamps, lost-response reconciliation, UI cancellation, published tree equality, real checks on the combined candidate and one on-demand account reading. For managed turns verify sandbox settings, model, interrupt, thread read/resume and occupancy against the client before and after compaction. Repeat on the intended Termux device or SSH host. This exercise did not use real Business accounts, provider jobs, observed quotas, live context telemetry, hosted CI or physical Android hardware.

# Phase 3 validation

From the source checkout, with Python 3.10+, Git 2.38+, OpenSSH tools and tmux available, run

```sh
python3 -m unittest tests.test_parallel.Parallel.test_acceptance -v
python3 -m unittest tests.test_shared.Shared.test_parallel_claim_race_and_revocation tests.test_shared.Shared.test_schema_two_upgrade_with_pending_and_interrupted_work -v
python3 -m unittest discover -v
python3 -m orvyn demo
```

Local Linux validation used Python 3.12.14, Git 2.56.1 and tmux 3.5a. The full suite passed 26 tests with no skips. The Relay demo passed. A separate headless Chromium run checked the parallel queue at 390 and 1366 pixels, with two local panes, pane focus and status-only mode. See [setup and rollback](parallel.md#install-or-upgrade).

| Evidence | What the local fixture verifies |
|---|---|
| Overlap and blocking | Two independent Python processes reach a file barrier in different Git worktrees and branches before either proceeds. Three slots are configured. W03 stays free, C reports a path conflict with A, and D waits on A and B. |
| Crash | The foreground hub is killed while both workers run. A finishes and publishes to the local bare remote while the hub is down. The owner reconciles A as stopped and B as running. The hold persists until both decisions. The same attempts survive. |
| Integration | Both branches pass independent tests. A merges first. B loses its approval, refreshes its target and repeats verification. A failing build blocks approval. A passing build reads both files at the combined SHA. Completion unlocks D at that SHA. |
| Stale evidence | Moving the external target, missing required checks, stale CI, a delayed check, out-of-scope files and obsolete run IDs cannot authorize progress. The GitHub reader uses simulated API responses. PR reports use local fixture data marked as simulated. |
| Shared work | Distinct Ed25519 pairings, a simulated SSH transport and simulated Business profiles exercise simultaneous claims for one ticket, cross-worker denial, revocation, late-report quarantine and reserve controls. Exactly one racing claim succeeds. |
| Storage and visibility | Version 2 schema fixtures preserve an unclaimed offer and an interrupted claimed run across upgrades. Two real tmux panes run a stand-in CLI. The authenticated viewer includes blocked reasons and excludes private task fields. A simulated lost launch response reconnects the original pane. Existing Relay and read-only viewer tests still run. |

A separate upgrade exercise ran the original v0.2.0 source at `5d75f1b`, killed the local hub after a verified checkpoint and passing test, then resumed with the installed 0.3.0.dev0 wheel. The existing run completed through owner approval and a local merge. SQLite reported schema 3, a successful integrity check and no foreign key violations.

**Live pilot outstanding.** Use a disposable protected repository and two separately authorized Business users. Follow the [runbook](parallel.md) with two Cloud jobs. Check exact starting commits, isolation and workspace permissions in each provider session. Keep private records of two real task IDs, overlapping provider timestamps, C's file-conflict reason, each pushed SHA and PR, owner approvals, and the remote CI run URL and passing build on the combined candidate SHA. Verify recovery and export on the intended hosts, including Termux and mobile access. Record provider and client versions. No live Cloud work, account usage, GitHub Actions build or Android behavior is established by these local tests.

# Phase 2 validation

Run `python3 -m unittest discover -v` with Git, OpenSSH tools and tmux available. The shared tests use temporary keys, local Git and deterministic substitutes for the SSH transport and Codex account API. They cover the Phase 1 database upgrade, rejected claims, revocation, workspace mismatch, restricted owner operations, reserve activation, usage timeouts, interruption and stale results.

A separate local run used a temporary loopback OpenSSH server and two distinct Ed25519 keys with the installed gateway. It exercised the two-worker flow against a local bare Git remote. The sandbox root directory has nonstandard ownership, so this isolated fixture skipped sshd's filesystem ownership check. Keep normal server checks enabled in production. Browser checks used 390 and 1366 pixel widths and simulated rate windows.

**Outstanding live check.** Follow [Shared Relay](shared-relay.md) with two authorized Business users and a disposable Cloud project. Confirm workspace names, fresh quota windows, actual stop state, export, exact commit selection and a resumed Cloud task. The local tests do not establish those provider capabilities or physical Android compatibility.

# Phase 1 evidence

The CLI demo and tests use temporary repositories, local Git remotes and separate owner state. No provider credentials are needed. Run `python3 -m orvyn demo` and `python3 -m unittest discover -v` from the source checkout.

| Acceptance step | Local verification | Still needed for a live deployment |
|---|---|---|
| Plan | Reject a draft and approve its replacement. A CLI stand-in also exercises the manager subprocess. | Verify model output in an authorized project. |
| Assign | Two simultaneous requests produce one assignment. | Confirm Cloud task identity and model in the provider. |
| Watch | Real tmux pane, authenticated frames, rejected browser POST and terminated pane. | Check signed-in TUI fidelity on the intended device. |
| Save | Verify a pushed SHA, reject incorrect evidence and record a failing test. | Check export and push from a real Cloud task. |
| Recover | Force-stop the demo hub. Reconcile a run, reject duplicate starts and preserve its checkpoint. | Confirm externally running jobs after an actual disconnect. |
| Review | Check both verdicts, stale approvals, failing evidence and target ancestry. | Compare the M01 review with human review and host branch rules. |

The viewer browser checks use a local Chromium instance at 390 and 1366 pixels with real tmux output and a test CLI. They are separate from the Python test suite. Live Codex calls, physical Android testing and unattended Cloud orchestration are outside this local validation.

## Phase 7 owner workspace

Linux validation used disposable Git repositories and separate private state directories. The 107 existing tests passed across four groups. All 11 workspace tests passed with the large upload enabled, for 118 total. To repeat with Chromium, Playwright, tmux, the existing test dependencies and a local cloud-disabled Ollama serving smollm2:135m, run

```sh
ORVYN_LARGE_UPLOAD=1 ORVYN_TEST_MODEL=smollm2:135m python -m unittest discover -v
ruff check .
ruff format --check .
```

The new tests cover authenticated access, origin and CSRF checks, link reuse, logout, model flags, presets, reserve activation, short vs completed browser holds, PIN rejection, tampering, replay, stale profiles, manual dispatch and stop priority. Upload tests include 500,000,000 bytes with an independent checksum, oversize rejection, resume, corruption, unsafe paths and credential screening. Existing coverage includes migrations, upgrade rollback, restore, crash holds, schedule conflicts, team context refresh, viewer and terminal behavior.

A separate offline CLI chat returned a real Ollama response with smollm2:135m. This checks connectivity and the local model path only. The connected manager and screenshot walkthrough used a scripted Codex App Server and disposable worker process. The walkthrough included an edited revision with a worker attachment, approval and dispatch. The browser gallery and ten terminal views were captured in Chromium, with tmux screens rendered through xterm.js. No live paid Codex run, remote Business account, provider billing behavior, hardware passkey, Android device or Termux installation was validated. See [owner workspace limits](owner-workspace.md).

### Phase 7 audit

The follow-up audit covered the owner workflow and its interactions with master plan sections 4–6, 8–10, 14–16 and 19–22. The baseline was commit `331fe3c`. The development branch remains separate from main.

| Area | Findings and verification |
|---|---|
| Approvals | A pending browser challenge could outlive the hub lease. Confirmation now rechecks lease, authorization and expiry at commit. Tests cover restart, logout, early release, replay, changed profiles, altered proposal content, emergency holds and delayed manager replies. A draft created before this audit needs a fresh revision to include the project binding. Existing approved tasks retain their frozen profiles. |
| Controls | Authenticated stop and sign-out remain available during request throttling. Per-worker stops, context limits and local status are available in the owner interface. New proposal and model availability events route through the existing inbox. Audit entries identify browser-originated owner decisions and retain revision digests. |
| Planning | Added slash commands, planning depth, template insertion, evidence-limited research, brainstorming, revision comparison and file provenance. A manager reply cannot replace an intervening owner decision. Reserve selection remains explicit. |
| Worker routing | Added ordered, opt-in alternatives for local Codex, a default lock, capability checks and fallback events. Unit tests use a controlled catalog and verify ordering, refusal and locking. Remote tier enforcement remains unverified. |
| Files | Resume compares existing bytes, refuses mismatched contents and handles interrupted finalization. Tests cover links, corruption, unsafe archive paths and the exact 500 MB boundary. Local and SSH dispatch prepare excerpts outside the database writer so large file reads cannot monopolize that lock. |
| Compatibility | The original 107 tests passed in four groups of 24, 14, 31 and 38. All 17 workspace tests passed with the large upload enabled. The combined result was 124 passed with no skips. The suite includes Chromium approval, live tmux, restore, update rollback, scheduling, context and offline Ollama tests. Ruff checks and JavaScript syntax validation passed. |

An additional offline project using cloud-disabled Ollama and smollm2:135m ran model discovery, the offline preset, local status and a Quick chat. The model returned a short response and no work was queued. This exercises the local path only. Connected tests use the scripted Codex fixture. Live Business accounts, actual Fast billing, remote model attestation, physical mobile devices and Termux remain unverified. The browser gesture and optional PIN do not provide hardware-backed user presence. The wider roadmap for multi-project coordination, autonomous debate and full document ingestion remains open.
