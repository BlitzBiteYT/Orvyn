# Phase 14 — Ecosystem

**Implementation preview** · [Release audit and open gates](phase-14-audit.md) · [Setup, connector matrix and open gates](../connect.md) · [Detailed master plan](phase-14-master-plan.md) · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Reuse a team across devices and connect external tools without sharing credentials or expanding permissions silently.

## Orvyn Connect

Add **Connect** to the private owner workspace. Start with one complete workflow. Select a GitHub issue and a Google Drive brief, attach the GitHub Issue Resolver skill, review the resulting draft task, then approve the current plan. Review the exact pull request before publication. Leave merge approval separate.

- **Discover** searches official, verified and community listings by category, compatibility and publisher. Distinguish available releases, previews and planned services.
- **Installed** manages versions, updates, rollback, disabling, removal and custom packages. Review changes to code and permissions together.
- **Skills** creates, tests, versions, imports and exports reusable instructions. Assign skills and resource limits per worker. Support reviewed `SKILL.md` files.
- **Connections** manages multiple accounts, OAuth, authorized resources, MCP servers, connection tests and revocation. Keep credentials on the hub.
- **Automations** links events, conditions, actions and approvals. Preview a dry run, set limits, inspect history and pause or stop.
- **Activity** shows which worker used which tool, the approval, outcome, pending reconciliation and redacted errors. Keep the public viewer read-only.

Manager Chat offers a **+** picker, mentions and slash commands. Resolve explicit resources and display the selected account and scope before use. Every route shares the same authorization checks.

## Templates and teams

- Provide custom worker templates and reusable project templates for roles, model settings, workflows and quality gates.
- Import and export versioned team configurations with validation, a preview of changes and conflict handling. Exclude credentials, private memory, active sessions and approvals.
- Support multiple independent AI teams with separate queues, permissions, budgets and histories. Allow authorized cross-device project management with explicit ownership transfer and stale-write protection.

## Integrations

- Build a plugin marketplace on the [extension system](../extensions.md). Show provenance, compatibility and requested permissions before installation. Review permission changes on upgrade and isolate plugin failures.
- Add AI provider adapters with explicit capability reporting. Manage Model Context Protocol (MCP) servers through per-project tool permissions, connection checks and revocation.
- Import GitHub issues as draft tasks. Require authorization for outbound updates and avoid duplicate writes on retry.
- Offer opt-in Discord and Telegram notifications with destination previews, event filters and redaction. Keep external integrations disabled in offline projects.

## Delivery order

| Milestone | Reviewable result |
| --- | --- |
| 14.1 | Private Connect menu, registry, isolated team and template foundations |
| 14.2 | Credential vault, account authorization, grants and safe operation recovery |
| 14.3 | GitHub issue import, draft changes and approved outbound updates |
| 14.4 | Drive selection and scoped Docs, Sheets and Slides operations |
| 14.5 | Skill library, editor, imports and worker assignments |
| 14.6 | Manager Chat selection, planning and approval flow |
| 14.7 | Project-scoped MCP tools and custom connections |
| 14.8 | Marketplace, extension SDK, version review and rollback |
| 14.9 | Messaging, email and destination controls |
| 14.10 | Visual automation builder and bounded execution |
| 14.11 | Additional providers, deployment and data integrations, team portability and ownership transfer |
| 14.12 | Cross-platform audit, recovery drills, published support matrix and release decision |

See the [master plan](phase-14-master-plan.md) for the complete service catalog, built-in skills, proposed interfaces, data model, dependencies and release tests.

## Acceptance checks

- Export a team, import it on a second device and verify that credentials and approvals must be established locally. Reject unsupported versions without partial changes.
- Run two teams concurrently and verify each can access only its own tasks and memory. Transfer control and reject actions from the former owner session.
- Simulate a plugin crash, revoked MCP tool and interrupted GitHub update. Confirm the hub stays available, the tool is blocked and the retry creates no duplicate.
- Verify an offline project sends no marketplace, provider, sync or notification traffic.
- Connect two accounts, restrict one worker to one repository and one Drive file, then revoke access during a queued action. Verify the worker cannot widen scope through chat, a skill or an automation.
- Replay a webhook and interrupt an outbound write. Show one effective operation or an explicit reconciliation hold. Prove stop, recovery, context and spending controls still apply.
- Inspect exports, backups, browser storage, logs and playback for seeded secrets. Reject a plugin upgrade that requests new access until the owner reviews it.
