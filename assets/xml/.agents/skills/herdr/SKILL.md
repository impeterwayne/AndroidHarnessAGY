---
name: herdr
description: "Control Herdr, an agent-native terminal workspace manager and multiplexer. Use when running inside Herdr (`HERDR_ENV=1`) to create or inspect Git worktree workspaces, tabs, panes, commands, and coding agents (`agy`, `claude`, `codex`, `opencode`, etc.). Always check `HERDR_ENV=1` before issuing control commands."
---

# Herdr Control Reference

Herdr organizes terminals into **workspaces**, **tabs**, and **panes**, manages Git
worktree-backed workspaces, recognizes coding agents running inside panes, and exposes live
session control through the `herdr` CLI over a local socket API.

## 1. Environment Gate & Caller Context

Before issuing any control command, confirm you are inside a Herdr-managed pane:

```sh
test "${HERDR_ENV:-}" = 1
```

If this check fails, report that the session is not running inside Herdr and stop. Do not
inspect or control a Herdr session from outside Herdr.

Inspect caller context injected by Herdr:

```sh
printf '%s\n' "$HERDR_WORKSPACE_ID" "$HERDR_TAB_ID" "$HERDR_PANE_ID"
```

Public IDs are opaque stable handles (`w1`, `w1:t1`, `w1:p1`). Never guess or derive IDs from
sidebar order — parse them from JSON command output.

## 2. Discovery Commands

The installed binary is the authority for flags and supported agent kinds:

```sh
herdr status
herdr workspace list
herdr worktree list
herdr tab list --workspace "$HERDR_WORKSPACE_ID"
herdr pane current --current
herdr pane list --workspace "$HERDR_WORKSPACE_ID"
herdr agent list
```

Do **not** run bare `herdr` (it launches/attaches the TUI), and do not probe mutating
subcommands without arguments (e.g. `herdr workspace create` executes with defaults). Inspect
command syntax safely with `--help` (e.g. `herdr worktree create --help`, `herdr agent start --help`).

## 3. Git Worktree Workspaces

Create, open, or remove Git worktree-backed workspaces:

```sh
# Create a new branch + worktree + Herdr workspace without stealing focus
herdr worktree create \
  --branch feat/home-redesign \
  --base HEAD \
  --path ../my-app-home-redesign \
  --label "figma:home-redesign" \
  --no-focus

# Open an existing worktree directory as a Herdr workspace
herdr worktree open --path ../my-app-home-redesign --label "figma:home-redesign" --no-focus

# Remove a finished worktree (only when the user explicitly requests cleanup)
herdr worktree remove --workspace <workspace-id>
```

Read the returned workspace ID, tab ID, root pane ID, and resolved checkout path from the
JSON response before issuing follow-up commands.

## 4. Layout & Pane Control

Use pane commands for layout and ordinary shell commands (Gradle, scripts, git):

```sh
# Inspect pane geometry before splitting (split wide -> right, tall/narrow -> down)
herdr pane layout --pane "$HERDR_PANE_ID"

# Split an explicit pane or --current while preserving cwd and focus
herdr pane split --pane <pane-id> --direction right --cwd <dir> --no-focus

# Run an ordinary command in a shell pane, wait for output, and read logs
herdr pane run <pane-id> "./gradlew :app:testDebugUnitTest"
herdr pane wait-output <pane-id> --match "BUILD SUCCESSFUL" --timeout 300000
herdr pane read <pane-id> --source recent-unwrapped --lines 120
```

Read sources:
- `recent-unwrapped` — default for logs and agent transcripts (joins soft wraps).
- `recent` — rendered lines including soft wraps.
- `visible` — currently rendered viewport only.
- `detection` — bottom buffer used for agent state detection.

## 5. Agent Lifecycle Control

Use agent commands whenever a pane hosts a recognized coding agent (`agy`, `claude`, `codex`,
`opencode`, `gemini`, `pi`, etc.). Agent names must match `[a-z][a-z0-9_-]{0,31}` and be
unique across live agents on the server.

```sh
# Detect the current pane's agent kind so spawned workers match by default
herdr agent get "$HERDR_PANE_ID"

# Start an agent in an existing available shell pane (at its interactive shell prompt)
# Match the current session's agent kind (e.g. `agy` in Antigravity, `claude` in Claude Code)
# unless the user explicitly asks for a different `--kind`:
herdr agent start dev-home --kind "$CURRENT_KIND" --pane <pane-id>
# Pass native CLI arguments only after `--`:
herdr agent start rev-home --kind "$CURRENT_KIND" --pane <pane-id> -- <agent-args...>

# Submit a prompt and wait for settled state (idle, done, or blocked)
herdr agent prompt dev-home "Implement the spec..." --wait --timeout 300000

# Wait for a specific state on an already-running agent
herdr agent wait dev-home --timeout 300000
herdr agent wait dev-home --until blocked --timeout 120000

# Inspect status and output
herdr agent get dev-home
herdr agent read dev-home --source recent-unwrapped --lines 120

# Send logical UI keys (validated before writing)
herdr agent send-keys dev-home esc
herdr agent send-keys dev-home ctrl+c
```

### Agent State Semantics

- **`idle` / `done`**: agent appears ready for input. **Caveat**: `agy` (Antigravity) and
  `grok` can report `idle` while internal subagents or background tasks are still running —
  always verify the expected output file or explicit completion marker on disk before
  treating work as finished.
- **`working`**: active turn in progress.
- **`blocked`**: Herdr recognized an approval or question prompt. `agent prompt` refuses
  with `agent_blocked`. Inspect `agent get` and `agent read` before deciding what to do;
  ask the user before approving unexpected/destructive prompts.
- **`unknown`**: agent present but state is unclassified; does not prove completion.

### Wait & Retry Rules

- `agent prompt --wait` requires observed `working` or `blocked` activity within 5s when sent
  from a non-working state; otherwise it returns `agent_prompt_stalled`.
- A `timeout` or `agent_prompt_stalled` does **not** prove the prompt was not delivered.
  Always inspect `herdr agent get <name>` and `herdr agent read <name>` before re-sending.
- If long agent output overflows scrollback or alternate-screen buffers, instruct the worker
  to write its full report to a markdown/JSON file and print only the file path + a short
  status block.

## 6. Remote Machines (`--machine`)

For saved SSH machines (`herdr machine list --json`), apply the same `--machine <label-or-id>`
prefix to discovery and every subsequent command. Never mix local IDs or `--current` with
`--machine`, and never combine `--machine` with `--session` or `--remote`.

## 7. Safety Rules

- Always use `--no-focus` for background operations unless the user asks to switch view.
- Target `--current`, an explicit pane ID, or a unique live agent name — never rely on
  another client's focused pane.
- Never close workspaces, tabs, panes, or sessions you did not create unless explicitly
  asked. Never add `workspace close --group` merely to bypass `workspace_group_close_required`.
- Never pass `--trust-repository` routinely as a retry; only use it after the user has
  verified the repository.
- Never run `herdr server stop` or kill the Herdr server from inside an active session.
- CLI server errors return JSON on stderr (exit 1); CLI syntax errors exit 2.
