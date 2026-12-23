# Private planning and review

Use a separate private `ORVYN_HOME` for each repository. Review the material before passing it to Orvyn. The plan and its references become private project data, can appear in approved worker briefs and can be sent to the selected manager for model-assisted planning or review. Only supply material that those participants may read. Remove credentials first. A small set of credential patterns is rejected as a precaution.

## Create and revise a plan

Start the hub in a separate terminal. This Relay example uses operator-authored files. Replace the paths with local files.

```sh
orvyn plan "Add a version endpoint" --file ./plan.md \
  --template api --reference ./requirements.txt --reference ./wireframe.png
orvyn documents
orvyn status
```

Choose one of `web`, `android`, `api` and `game`, or supply `--template-file PATH` for a custom text outline. Omit both options to start blank. The templates supply planning prompts only. Inspect the actual draft before approval. Without `--file` the configured manager creates the draft. In an offline project supply an installed model with `--model NAME:TAG` or use a local file. [Parallel Mode](parallel.md) also requires `--tasks PATH`.

Up to twelve regular references of at most 8 MiB each are supported. Orvyn records the filename and SHA-256. UTF-8 TXT, Markdown, CSV and JSON files up to 64 KiB can include their text. Other formats, including screenshots and PDFs, are explicitly labeled metadata only. Add a reviewed text description for information the manager should use. The combined template and references are limited to 128,000 bytes. No attachment is executed.

Use the revision number printed by the hub. Reject a draft with `orvyn reject 1 --reason "Clarify compatibility"` and submit another plan. Approve the exact draft with `orvyn approve plan 2` if the new identifier is P2. Task IDs can cause revision numbers to skip in Parallel Mode. Finish or explicitly close work on an approved revision before starting a new one. Merge approval always remains separate.

## Inspect the seven files

Orvyn generates the files under `$ORVYN_HOME/P<revision>/.orvyn/` outside Git. The hub refreshes the active projection in the background. Run `orvyn documents` to refresh immediately or `orvyn documents --revision 1` to reconstruct an older revision from the database. The JSON result gives the full path, conflicts and proposed content for any conflicts.

| File | Source |
|---|---|
| requirements.md | Owner goal, task goals and acceptance criteria |
| architecture.md | Supplied design notes, manager plan and reference inventory |
| roadmap.md | Task priorities and prerequisite IDs |
| tasks.json | Versioned task, assignment, branch and checkpoint metadata |
| decisions.md | Revision state, major decisions and current merge authorizations |
| testing.md | Acceptance criteria, required checks and observed evidence IDs and outcomes |
| progress.md | Task states, current blockers, checkpoints and next actions |

These files reflect supplied information. Missing design decisions and test outcomes are never inferred. The private `.generated` manifest stores hashes of generated files. If a file differs from the previous output, Orvyn preserves the edit. Compare the proposed text with your copy. To regenerate one file, move the edited copy aside and run `orvyn documents` again. Never add credentials to the workspace. Treat Markdown as untrusted plain text and disable external previews.

Manual edits do not change approvals or the SQLite queue. Portable backups include the database and exclude these derived files. Preserve manual edits separately before moving hosts. Nothing in this workflow publishes files or changes the target repository.
