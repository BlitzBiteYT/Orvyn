# Phase 10 — Built-in Development Environment

[Owner guide](../develop.md) · [Implementation plan](phase-10-master-plan.md) · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Let an owner inspect a worker’s change, try it in a preview and send targeted feedback from the same workspace.

## Workspace

- Add a project file explorer and browser code editor with create, rename, save and confirmed deletion. Respect worktree ownership, reject paths outside the project and check for concurrent edits before saving.
- Run live application previews in an isolated origin without hub credentials. Let owners select a rendered element, annotate it and send the location, revision and comment to Manager Chat for planning.
- Capture before-and-after screenshots at matching viewport sizes and show them side by side with the corresponding diff.
- Offer a separate interactive project terminal to authorized owners. Keep worker mirrors read-only. Provide a test centre with approved commands, output, duration, revision and failure details.
- Display a Git graph of branches, commits and worker contributions. Offer one-click checkpoint rollback with a change summary, explicit confirmation and a recovery copy of current work.

## Acceptance checks

- Attempt to save over a newer worker edit and follow a symlink outside the workspace. Verify neither operation overwrites data.
- Verify preview content cannot invoke owner controls. Confirm a viewer cannot edit, execute commands or restore a checkpoint.
- Annotate a changed button, inspect the manager draft, run a failing test and restore the previous checkpoint. Verify the restored files and the recovery copy.
