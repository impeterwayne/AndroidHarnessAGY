---
name: herdr-orchestrator
description: "Orchestrate isolated Git worktrees and multi-CLI coding agents (`agy`, `claude`, `codex`, `opencode`) through Herdr. Provides two complete workflows: (1) Autonomous end-to-end Figma-URL-to-PR pipeline (worktree -> spec -> assets + UI + Compose `@PreviewTest` -> host-side screenshot diff vs Figma with 3-round auto-fix loop -> cross-agent review), and (2) General worktree-isolated feature/refactor/parallel implementation. Requires `HERDR_ENV=1` and the `herdr` skill."
---

# Herdr Worktree & Multi-CLI Orchestrator

Use Herdr as an agent-agnostic orchestration plane **beside Antigravity**: isolate each
feature or Figma flow in its own Git worktree workspace, sync the Android harness into it,
dispatch specialist worker CLIs (`claude`, `codex`, `opencode`, `agy`) across panes, prove
UI parity with host-side Compose Preview Screenshot Testing against Figma, run cross-agent
review, and hand back a clean, PR-ready worktree.

Load [`herdr`](../herdr/SKILL.md) alongside this skill. For prompt templates and CLI-specific
flags/capabilities, see:
- [references/worker-prompts.md](./references/worker-prompts.md)
- [references/multi-cli-guide.md](./references/multi-cli-guide.md)

---

## Core Architecture & Guardrails

1. **One worktree per feature / Figma flow**:
   - Create isolated Git checkouts via `herdr worktree create --no-focus`, keeping the user's
     primary checkout clean and allowing parallel features to run Gradle concurrently in
     separate directories without `.gradle` lock contention.
2. **Immediate harness sync**:
   - Right after `herdr worktree create`, run:
     ```sh
     aha worktree sync <worktree-path> --from "$PWD"
     ```
     This copies the exact platform, track (`compose` / `xml`), profile, verifier mode, MCP
     servers, and Herdr settings into the new worktree (idempotent; handles both untracked
     `.agents/` and committed `.claude/` installs).
3. **One Gradle holder per worktree**:
   - Parallel worker panes inside the **same** worktree must touch disjoint files and carry
     **"symbol checks only, do not run Gradle — verifier builds this wave"** in `MUST NOT DO`.
   - A single verification pane/agent holds Gradle through `gradle-run` after the parallel
     wave converges.
4. **Device safety**:
   - Physical devices are leased automatically per worktree by `.agents/scripts/device_lease.py`
     and `.agents/hooks/device_gate.py`.
   - On the Compose track, visual verification against Figma runs **on the JVM** via
     `compose-screenshot-figma` (AGP Test Suites `@PreviewTest`) with zero device contention.
5. **File-backed handoffs (never rely on scrollback alone)**:
   - Every worker writes its primary deliverable to disk (`docs/<feature>/figma-spec.md`,
     `docs/<feature>/figma-assets.json`, `.agents/state/orchestrator/<run-id>/<role>.md`) and
     prints a compact `HERDR_DONE` block at the end of its turn.
   - Always verify the deliverable file on disk after `herdr agent prompt --wait` returns —
     especially for `agy`/`grok` panes where `idle` can precede internal subagent completion.
6. **Default worker kind — match the current agent**:
   - Detect the orchestrating session's own agent kind first via Herdr:
     ```sh
     herdr agent get "$HERDR_PANE_ID"
     ```
     Read its `kind` field (e.g. `agy` when running in Antigravity, `claude` in Claude Code,
     `codex` in Codex, `opencode` in OpenCode).
   - **Always pass `--kind "$CURRENT_KIND"` to `herdr agent start` for every worker role**
     (`analyzer`, `assets`, `dev`, `verifier`, `reviewer`) by default. If you are running in
     Antigravity, spawn `agy` panes; if you are running in Claude Code, spawn `claude` panes;
     and so on — so every worker inherits the same harness, hooks, MCP config, and auth.
   - Only switch `--kind` for a specific pane when:
     - The user explicitly asks for another CLI (e.g. "review with codex", "code with claude"), or
     - A Figma MCP stage (`analyzer`/`assets`) needs `figma-mcp-android` and the current CLI
       does not have Figma MCP configured (report the fallback clearly).
   - See [references/multi-cli-guide.md](./references/multi-cli-guide.md) for per-CLI details.

---

## Playbook A — Autonomous End-to-End "Paste a Figma Link" Pipeline

Trigger: User pastes a Figma URL (`https://www.figma.com/design/...` or `/file/...`) or
node-id while `HERDR_ENV=1`. Run end-to-end autonomously; pause **only** on hard blockers
(missing Figma MCP, unresolvable token conflict, `blocked` approval dialog, or 3-strike limit).

### Phase 0: Parse, Provision Worktree & Register Goals

1. Verify `test "${HERDR_ENV:-}" = 1` and resolve `$CURRENT_KIND` via
   `herdr agent get "$HERDR_PANE_ID"` (e.g. `agy` in Antigravity, `claude` in Claude Code).
2. Parse file key and `node-id` from the URL (convert `-` or `%3A` to `:`, e.g. `123-456` → `123:456`).
3. Derive a clean feature slug (`<slug>`, e.g. `home-redesign`) and branch `feat/<slug>`.
4. Check `herdr worktree list`:
   - If a worktree for `feat/<slug>` already exists, reuse its `workspace_id`, path, and pane.
   - Otherwise create it:
     ```sh
     herdr worktree create \
       --branch "feat/<slug>" \
       --base HEAD \
       --path "../$(basename "$PWD")-<slug>" \
       --label "figma:<slug>" \
       --no-focus
     ```
   - Parse `workspace_id`, `root_pane_id`, and `worktree_path` from the JSON response.
5. Sync the harness into `<worktree_path>` and confirm `figma` MCP is enabled:
   ```sh
   aha worktree sync "<worktree_path>" --from "$PWD"
   aha mcp --target "<worktree_path>"
   ```
   (If `figma` is `off`, enable it in the new worktree with `aha mcp on figma --target "<worktree_path>"`.)
6. Initialize a durable run directory `<worktree_path>/.agents/state/orchestrator/<slug>/`
   and register goals via `loop.py create-goals` inside `<worktree_path>` so progress survives
   context compaction.

### Phase 1: Stage 1 — Figma Spec & Reference PNGs (`analyzer`)

1. Start the analyzer agent in the worktree's root pane using the current session's agent
   kind (`$CURRENT_KIND`, or an MCP-capable fallback only if `$CURRENT_KIND` has no Figma MCP):
   ```sh
   herdr agent start "analyzer-<slug>" --kind "$CURRENT_KIND" --pane <root_pane_id>
   ```
2. Prompt it using the **Analyzer** template in [references/worker-prompts.md](./references/worker-prompts.md):
   - Passes the exact Figma URL / file key / normalized `node-id`, feature slug, and worktree path.
   - Instructs it to run `figma-design-analyzer` + `android-code-indexer` in **autonomous mode**:
     export `docs/<slug>/figma/ref-*.png` (`scale: 2`), ground against existing code, write
     `docs/<slug>/figma-spec.md` with `Spec status: CONFIRMED` (do NOT pause for human spec
     approval unless the target frame is completely unidentifiable), and write a short report to
     `.agents/state/orchestrator/<slug>/stage1-analyzer.md`.
   - Wait with `herdr agent prompt "analyzer-<slug>" "<prompt>" --wait --timeout 300000`.
3. **Orchestrator gate**: Read `docs/<slug>/figma-spec.md` yourself and verify every
   `docs/<slug>/figma/ref-*.png` path in §2 exists on disk, §3 component inventory is filled,
   and §5 variant matrix lists all states. If thin or missing a reference PNG, send Stage 1
   back once before continuing.

### Phase 2: Stage 2 (`assets`) & Stage 3 (`dev`) in Parallel Panes

1. Inspect `<worktree_path>/docs/<slug>/figma-spec.md` §6 and §8:
   - If there are new icons, raster assets, or token gaps, Stage 2 runs. Otherwise skip Stage 2.
2. Create a sibling shell pane in the feature worktree workspace:
   ```sh
   herdr pane split --pane <root_pane_id> --direction right --cwd "<worktree_path>" --no-focus
   ```
   Read `<dev_pane_id>` from `.result.pane.pane_id`.
3. Start workers with `--kind "$CURRENT_KIND"` (unless the user requested an override),
   reusing `<root_pane_id>` or splitting a clean shell pane if `analyzer` is still running:
   - **Pane A (`assets-<slug>`)**: `--kind "$CURRENT_KIND"` (or MCP-capable fallback if needed)
     running `figma-asset-extractor` against §6/§8, writing `res/drawable/ic_*.xml`,
     `:core:designsystem` tokens, and `docs/<slug>/figma-assets.json`.
     **`MUST NOT DO`: do not run Gradle** (parallel wave).
   - **Pane B (`dev-<slug>`)**: `--kind "$CURRENT_KIND"` running:
     - **Compose track**: `figma2compose` + `compose-screenshot-figma` — builds/restyles screens,
       shared components, MVI contract, `@Preview`s, AND Figma-matched `@PreviewTest` functions
       in `{module}/src/screenshotTest/kotlin/...` sized to §2 `Size (dp)` for every §5 `Preview required`
       row (bootstrapping AGP Test Suites if not yet configured).
     - **XML track**: `figma2xml` + `shape-view` + `android-xml-views`.
     - **`MUST NOT DO`: do not run Gradle** (parallel wave).
4. Submit prompts to both panes without blocking the second behind the first (send Pane A
   without `--wait` or launch both, then `herdr agent wait assets-<slug> --timeout 300000` and
   `herdr agent wait dev-<slug> --timeout 420000`).
5. **Orchestrator gate**: Verify `docs/<slug>/figma-assets.json` exists, check `tokens.conflicts[]`
   (pause and surface to the user if blocking token conflicts exist!), and confirm any
   `renamed[]` / `reused[]` asset names match what `dev-<slug>` referenced (if mismatched,
   send one quick alignment prompt to `dev-<slug>` before verification).

### Phase 3: Stage 4 — Build, Tests & Compose Screenshot Parity Loop (Max 3 Rounds)

1. Split a dedicated verification pane (or reuse an idle shell pane) in `<worktree_path>`:
   ```sh
   herdr pane split --pane <dev_pane_id> --direction down --cwd "<worktree_path>" --no-focus
   ```
2. Start `verify-<slug>` (or run the verifier agent) in `<verify_pane_id>` with the **Verifier**
   prompt template from [references/worker-prompts.md](./references/worker-prompts.md).
3. Inside `<verify_pane_id>`, execute sequentially through **one** `gradle-run` workflow:
   - **Floor 1 & 2**: Aggregate compile/assemble (`:app:assembleDebug` or `:app:compileDebugKotlin`)
     and unit tests (`:<module>:testDebugUnitTest`) for every touched module + diff grep check
     for non-negotiables (no comments in `.kt`, no hardcoded strings, no raw hex).
   - **Floor 4A (Compose track — Host-Side Compose Screenshot Testing vs Figma)**:
     1. Run `update{SuiteName}{Target}{Variant}TestSuite` (or legacy `update{Variant}ScreenshotTest`).
     2. For every screen/state with a Figma reference in `docs/<slug>/figma/ref-*.png`, run:
        ```sh
        python .agents/skills/compose-screenshot-figma/scripts/compare_figma_screenshot.py \
          --figma "docs/<slug>/figma/ref-<screen>.png" \
          --compose "<module>/src/<suiteDir>/reference/*<TestName>*.png" \
          --out ".agents/state/verify/figma-diff/<screen>" \
          --json
        ```
     3. Inspect `side-by-side.png`, `diff-heatmap.png`, and `metrics.json` against `figma-spec.md`
        and `figma-assets.json` (`tokens.snapped[]`).
   - **Floor 3 & 4B (Optional on-device)**: If the worktree verifier mode is `full` and a device
     is attached, run `device_lease.py install --launch` + `mobilerun` verification.
4. **Auto-fix loop (hard cap: 3 rounds)**:
   - On compile/test failure or real visual deltas (excluding sub-pixel font rasterization and
     recorded `tokens.snapped[]`):
     - Route layout/spacing/color/typography/text/code defects → `dev-<slug>` (quoting exact
       compiler error or visual hotspot + `side-by-side.png` path + expected §4/§6/§7 value).
     - Route missing/broken vector drawable or token gaps → `assets-<slug>`.
     - Wait for the fix worker to settle, then re-run verification.
   - At **round 3** with unresolved failures or deltas: **stop looping**, record the remaining
     evidence + `side-by-side.png` paths, and surface to the user.
5. **Lock baselines (Compose track)**: Once visual parity holds, run
   `test{SuiteName}{Target}{Variant}TestSuite` (or `validate{Variant}ScreenshotTest`) via
   `gradle-run` and confirm exit code `0`.

### Phase 4: Stage 5 — Independent Code Review

1. Start a fresh read-only `review-<slug>` pane in `<worktree_path>` using `--kind "$CURRENT_KIND"`
   (or a different `--kind` if the user explicitly requested cross-CLI review).
2. Prompt `review-<slug>` with `code-review` + `lean-review` over `git diff` + `git status`
   + `figma-spec.md`.
3. If `review-<slug>` finds genuine blocking defects (logic regression, ViewModel contract
   break, rule violation, missing state handling):
   - Route one targeted fix to `dev-<slug>` and re-run `verify-<slug>` (Floors 1, 2, and
     `test*TestSuite`) to keep evidence current.
   - Ignore purely stylistic bikeshedding.

### Phase 5: Finish & Report (Stop PR-Ready)

1. Close only temporary worker panes you created if they are idle and no longer needed — keep
   the feature worktree and its primary pane intact for inspection.
2. Checkpoint completed goals in `loop.py` and run `loop.py reconstruct --check --json`.
3. Present a dense final report to the user:
   - **Worktree**: `<worktree_path>`, branch `feat/<slug>`, Herdr workspace ID `<workspace_id>`
   - **Workers used**: role → CLI kind (e.g. `analyzer/assets/dev/verify/review: agy`, or any user-requested overrides)
   - **Changes**: modules and files added/modified
   - **Verification evidence**: exact Gradle commands + exit codes
   - **Figma screenshot parity**: table per screen/state (`verdict`, `ssim`, `diff_pixel_pct`,
     `side-by-side.png` path, accepted `tokens.snapped[]`, any remaining deltas)
   - **Review summary**: findings addressed or noted
   - **Next steps**: inspect diff (`git -C <worktree_path> status`), commit/open PR, or remove
     worktree (`herdr worktree remove --workspace <workspace_id>`).

---

## Playbook B — Worktree Feature / Refactor / Parallel Task Pipeline

Trigger: Non-Figma multi-file feature, bug fix, refactor, or parallel branch task while
`HERDR_ENV=1`.

1. **Provision worktree**: `herdr worktree create --branch <type>/<slug> --base HEAD --path ../<repo>-<slug> --label "<slug>" --no-focus`, then `aha worktree sync <worktree_path> --from "$PWD"`.
2. **Explore & Plan**: Inspect impacted modules (using an `explore` worker or fast discovery pane) and decompose into disjoint file scopes if parallelizing.
3. **Execute**:
   - Single scope → one `dev-<slug>` worker pane (holds Gradle uncontended and proves its own module compile/tests).
   - Disjoint multi-module scopes → N parallel worker panes (`dev-a`, `dev-b`) with **"symbol checks only, do not run Gradle"**, followed by one `verify-<slug>` pane running aggregate build + unit tests via `gradle-run`.
   - Independent features → separate `herdr worktree create` workspaces running fully in parallel (each worktree has its own Gradle build dir; devices are arbitrated by `device_lease.py`).
4. **Independent Review**: Spawn a fresh read-only `review-<slug>` worker (`--kind "$CURRENT_KIND"`, or a user-requested CLI) for `code-review` + `lean-review`. Fix real findings and re-verify.
5. **Stop PR-Ready**: Report worktree path, branch, evidence, and next-step commands. Never push, merge, or delete the worktree without user confirmation.

---

## Recovery & Blocked-Agent Protocol

| Failure | Required Action |
| :--- | :--- |
| `agent_blocked` or wait returns `blocked` | Run `herdr agent get <name>` and `herdr agent read <name> --source recent-unwrapped --lines 60`. Read the exact prompt. Never blindly approve destructive/untrusted actions — escalate to the user with the pane ID and question. |
| `agent_prompt_stalled` or `timeout` | Run `herdr agent get <name>` and `herdr agent read <name>`. Check whether the worker actually started or wrote its handoff file before deciding to nudge or re-prompt. Never double-submit blindly. |
| Worker idle without output file (`agy`/`grok`) | Check `herdr agent read <name> --lines 80` for running subagents or missing `HERDR_DONE`; wait again with `herdr agent wait` or poll file presence briefly before escalating. |
| 3 consecutive failed attempts on same problem | Stop dispatching fixes. Revert broken partial edits if needed, consult an `oracle`/`reviewer` pane with the full failure log, and surface to the user. |
| `herdr` command returns exit 1 JSON error | Read the JSON `error` code on stderr (e.g. `workspace_group_close_required`, `agent_not_ready`, `pane_busy`); fix the precondition rather than retrying blindly. |
