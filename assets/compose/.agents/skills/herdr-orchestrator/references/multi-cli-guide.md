# Multi-CLI Guide for Herdr Workers ("Beside Antigravity")

Herdr lets the orchestrator mix coding agent CLIs across panes inside the same feature
worktree. Use this reference to pick the right `--kind` for each role and avoid platform
surprises.

## 1. Supported Worker CLIs & Capabilities

| `--kind` | Harness / instructions loaded | Figma MCP support | Best suited roles |
| :--- | :--- | :--- | :--- |
| `agy` | Antigravity harness (`AGENTS.md`, rules, skills) | Yes (via Antigravity MCP config & Figma plugin) | Orchestrator, `analyzer`, `assets`, `dev`, `verifier` |
| `claude` | Claude harness (`CLAUDE.md`, rules, skills) | Yes (via `.mcp.json` when installed with `--platform claude`) | Orchestrator, `analyzer`, `assets`, `dev`, `verifier`, `reviewer` |
| `codex` | `AGENTS.md` + skill files pointed to in prompt | Only if configured in `~/.codex/config.toml` | `dev`, `verifier`, `reviewer` (strong independent diff reviewer) |
| `opencode` | `AGENTS.md` + skill files pointed to in prompt | Only if configured in OpenCode config | `dev`, `verifier`, `reviewer` |

Discover which CLIs are installed on the host before selecting worker kinds:

```sh
for bin in agy claude codex opencode; do
  command -v "$bin" >/dev/null 2>&1 && echo "$bin"
done
```

## 2. Mixing Antigravity and Claude Workers in One Worktree

`aha` supports installing both platforms side by side in the same worktree if you want `agy`
and `claude` workers to both load project hooks, rules, and MCP configs:

- Sync the primary harness into the new worktree:
  `aha worktree sync <worktree-path> --from "$PWD"`
- If both Antigravity and Claude harnesses are installed side by side, sync each platform with
  `--platform antigravity` / `--platform claude`.
- For `codex` and `opencode` workers, point them directly at the installed skill paths (for
  example `.agents/skills/figma2compose/SKILL.md`) inside Section 6 (`SKILLS`) of the prompt.

## 3. Role-to-CLI Selection Defaults

**Primary rule — mirror the current agent:**
Always inspect the calling pane first (`herdr agent get "$HERDR_PANE_ID"`) and use its
detected `kind` (`$CURRENT_KIND`) for **every** spawned worker pane by default:
- Running in Antigravity → spawn `--kind agy` panes.
- Running in Claude Code → spawn `--kind claude` panes.
- Running in Codex → spawn `--kind codex` panes.
- Running in OpenCode → spawn `--kind opencode` panes.

Only deviate from `$CURRENT_KIND` in two cases:

1. **User-requested override**: The user explicitly names another CLI for a role (e.g.
   *"review with codex"*, *"implement with claude"*).
2. **Figma MCP fallback (`analyzer` & `assets`)**: If `$CURRENT_KIND` has no
   `figma-mcp-android` server configured (for example when orchestrating from a bare `codex`
   or `opencode` session without Figma MCP), fall back to an installed MCP-capable CLI
   (`agy` or `claude`) configured in the synced worktree (`aha mcp --target <worktree-path>`)
   and note the fallback in your report.

Never silently switch `dev`, `verifier`, or `reviewer` to a different CLI behind the user's
back. A fresh `--kind "$CURRENT_KIND"` pane already gives `reviewer` an uncontaminated
context window.

## 4. State-Detection & Startup Caveats

- **`herdr agent start` requires an idle interactive shell prompt**: Never call `agent start`
  on a pane already running an agent, editor, or foreground command. Split a fresh pane first.
- **Startup approval dialogs (`agent_not_ready`)**: Some CLIs prompt for directory trust on a
  brand-new worktree path. If `agent start` returns `agent_not_ready`, inspect with
  `herdr agent read <name> --source visible --lines 40` and ask the user before approving if
  unexpected.
- **Antigravity (`agy`) / Grok `idle` caveat**: Herdr may classify an `agy` pane as `idle`
  while its own subagent children or background commands are still executing. Always check for
  the expected output artifact and `HERDR_DONE` block before advancing to the next stage.
- **Interactive approval prompts (`blocked`)**: If a worker pauses on a tool confirmation
  dialog, `herdr agent prompt --wait` returns `blocked`. Read the pane before deciding whether
  to escalate to the user.
- **Long responses in alternate-screen TUIs**: Always require workers to write structured
  handoffs to `.agents/state/orchestrator/<slug>/<stage>.md` so you can read the full result
  directly from disk without relying on terminal scrollback.
