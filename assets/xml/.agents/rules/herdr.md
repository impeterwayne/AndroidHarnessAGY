---
trigger: always_on
---

# Herdr Worktree & Multi-Agent Orchestration Rule

This project has **optional Herdr integration** enabled. Use Herdr as the control plane for
isolated Git worktrees and multi-CLI agent orchestration (`agy`, `claude`, `codex`,
`opencode`, and other Herdr-supported agents) whenever this session is running inside Herdr.

## Guard — verify Herdr environment first

Before running any `herdr` control command, verify:

```sh
test "${HERDR_ENV:-}" = 1
```

If `HERDR_ENV` is not `1`, do **not** call `herdr` control commands — fall back cleanly to
the standard single-worktree workflow.

## Automatic routing inside Herdr (`HERDR_ENV=1`)

| User request | Action |
| :--- | :--- |
| Pastes a **Figma URL** (`figma.com/design/...`, `/file/...`) or Figma node-id for implementation | Load `herdr-orchestrator` and `herdr`, then run **Playbook A (Autonomous End-to-End Figma Pipeline)** in an isolated Git worktree. |
| Requests a **multi-file feature, refactor, or parallel branch task** | Load `herdr-orchestrator` and `herdr`, then run **Playbook B (Worktree Feature Pipeline)**. |
| Asks to inspect or control Herdr panes, tabs, workspaces, or another agent | Load `herdr` and follow its CLI safety protocol. |
| Quick question, codebase lookup, or single-file trivial fix | Stay in the current pane and worktree — do not create a worktree for a one-line change. |

## End-to-end autonomy contract

When the user pastes a Figma link in a Herdr-enabled project, drive the pipeline end-to-end
without stopping for intermediate approvals:

1. Provision (or reuse) a feature Git worktree with `herdr worktree create --no-focus` and
   sync the harness into it with `aha worktree sync <worktree-path> --from "$PWD"`.
2. Run Stage 1 (`analyzer`) to write `docs/<feature>/figma-spec.md` and `docs/<feature>/figma/ref-*.png`.
3. Run Stage 2 (`assets`) and Stage 3 (`dev`) in parallel panes (disjoint files; no Gradle
   during parallel fan-out). On Compose, Stage 3 also writes Figma-matched `@PreviewTest`
   tests in `src/screenshotTest/`.
4. Run Stage 4 (`verifier`) for aggregate build, unit tests, and — on Compose — host-side
   screenshot comparison against Figma `ref-*.png` (`compose-screenshot-figma`) with a
   bounded visual auto-fix loop (max 3 rounds).
5. Run Stage 5 (`reviewer`) in a fresh read-only pane for diff review and fix genuine findings.
6. Stop PR-ready in the feature worktree with full evidence. **Never commit, push, merge, or
   delete the feature worktree unless the user asks.**

## Default worker agent kind

Always spawn worker panes using the **same agent kind as the current orchestrating session**
(detect via `herdr agent get "$HERDR_PANE_ID"` → `kind`: e.g. `agy` when running in
Antigravity, `claude` when running in Claude Code, `codex` when running in Codex, `opencode`
when running in OpenCode). Only spawn a different `--kind` when the user explicitly requests
one, or when a Figma MCP stage requires an MCP-capable CLI that the current agent lacks.

Pause early **only** on hard blockers: missing/broken Figma MCP, an unresolvable design token
conflict, an agent pane reporting `blocked` on an approval/question dialog, or hitting the
3-strike ceiling.

## Non-negotiable Herdr safety

- Always pass `--no-focus` for background workspaces, tabs, and panes unless asked to focus.
- Parse workspace, tab, and pane IDs (`wN`, `wN:tN`, `wN:pN`) from JSON output; never guess.
- Never close workspaces, tabs, or panes you did not create; never run `herdr server stop`.
- On `timeout` or `agent_prompt_stalled`, inspect `herdr agent get` and `herdr agent read`
  before retrying — never blindly double-submit a prompt.
