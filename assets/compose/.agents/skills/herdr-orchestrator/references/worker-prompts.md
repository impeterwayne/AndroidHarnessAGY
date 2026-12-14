# Herdr Worker Prompt Templates

Every worker pane starts with zero knowledge of the orchestrator's conversation. Give every
`herdr agent prompt` all six canonical sections (`TASK`, `EXPECTED OUTCOME`, `MUST DO`,
`MUST NOT DO`, `CONTEXT`, `SKILLS`) plus the `HERDR_DONE` completion block.

## Standard Completion Block (append to every worker prompt)

```text
When finished, write a concise summary to <handoff_file_path> and print this exact block as
your final output:

HERDR_DONE
ROLE: <role>
STATUS: PASS | PASS_WITH_GAPS | BLOCKED | FAIL
ARTIFACTS: <comma-separated file paths written>
COMMANDS: <command -> exit code, or "none">
NOTES: <one-line summary or concrete blocker>
```

---

## 1. Stage 1 — `analyzer` (Autonomous Figma Spec + Reference Export)

```text
1. TASK
Inspect Figma node <node_id> (file key <file_key>, URL: <figma_url>) and produce the
canonical design spec and reference PNGs for feature `<slug>` in worktree `<worktree_path>`.

2. EXPECTED OUTCOME
- `<worktree_path>/docs/<slug>/figma-spec.md` following the exact canonical template with
  `Spec status: CONFIRMED` (autonomous pipeline — do not wait for interactive approval).
- Reference PNGs saved at `<worktree_path>/docs/<slug>/figma/ref-*.png` (`scale: 2`) for
  every frame in scope, matching every path listed in §2.
- Summary written to `<worktree_path>/.agents/state/orchestrator/<slug>/stage1-analyzer.md`.

3. MUST DO
- Use bounded MCP calls (`get_design_context` depth=2 minimal, then depth=3 compact).
- Ground every component, token, string, and drawable against the existing codebase first.
- Fill every section §1–§10 (including exact `Size (dp)` in §2, component reuse decisions in
  §3, full §5 variant & state matrix, `cd_` content descriptions in §7, and exact asset paths
  in §8).

4. MUST NOT DO
- NEVER call `get_document`.
- NEVER edit Kotlin, XML, Gradle, or anything under `res/`.
- NEVER pause waiting for human confirmation unless the Figma URL/node cannot be resolved at all.

5. CONTEXT
- Worktree: `<worktree_path>`
- Feature slug: `<slug>`
- Target Figma URL: `<figma_url>` (normalized node-id: `<node_id>`)
- Existing modules/files (if known): `<paths>`

6. SKILLS
Load `figma-design-analyzer` and `android-code-indexer` before starting.
```

---

## 2. Stage 2 — `assets` (Icons, Raster Artwork & Design Tokens)

```text
1. TASK
Export and convert all new assets and resolve token gaps listed in §6 and §8 of
`<worktree_path>/docs/<slug>/figma-spec.md`.

2. EXPECTED OUTCOME
- Vector drawables written to exact `Target path`s as `res/drawable/ic_<snake_case>.xml`.
- Missing design tokens added in-place (within snap policy) and recorded.
- `<worktree_path>/docs/<slug>/figma-assets.json` written per canonical asset-manifest schema.
- Summary written to `<worktree_path>/.agents/state/orchestrator/<slug>/stage2-assets.md`.

3. MUST DO
- Check existing `res/drawable/` and theme tokens before exporting or adding anything.
- Export outer icon containers (not child VECTOR paths) and delete all intermediate SVGs.
- Record every snap in `tokens.snapped[]`, every rename in `renamed[]`, and every token
  conflict in `tokens.conflicts[]`.

4. MUST NOT DO
- Do NOT run Gradle — this is a parallel wave; `verifier` builds after convergence.
- Do NOT write UI screens, ViewModels, or comments in Kotlin files.
- Do NOT commit.

5. CONTEXT
- Worktree: `<worktree_path>`
- Spec: `<worktree_path>/docs/<slug>/figma-spec.md`

6. SKILLS
Load `figma-asset-extractor` and `android-resource-policy` before starting.
```

---

## 3. Stage 3 — `dev` (Compose UI + `@PreviewTest` / or XML UI)

```text
1. TASK
Implement or restyle feature `<slug>` in `<worktree_path>` strictly from
`<worktree_path>/docs/<slug>/figma-spec.md` (and `figma-assets.json` when available).

2. EXPECTED OUTCOME
- Production UI, shared §3 components, strings in `strings.xml`, MVI contract / bindings
  with zero logic regression on existing ViewModels or navigation.
- On Compose: `@Preview` functions AND Figma-matched `@PreviewTest` functions in
  `<module>/src/screenshotTest/kotlin/.../<Feature>ScreenshotTest.kt` sized to §2 `Size (dp)`
  for every §5 `Preview required` row (bootstrapping AGP Test Suites if absent).
- Summary written to `<worktree_path>/.agents/state/orchestrator/<slug>/stage3-dev.md`,
  naming the screenshot test file, target module/variant, and runtime navigation path.

3. MUST DO
- Reuse existing design system components and theme tokens (`AppTheme` / `@color/*` / `@dimen/*`).
- Put every user-facing string and `cd_*` content description in `strings.xml`.
- Match §7 dynamic sample strings in `@PreviewTest` mock `UiState` so renders match Figma.

4. MUST NOT DO
- Do NOT open Figma MCP; build solely from `figma-spec.md` and `figma-assets.json`.
- Do NOT run Gradle while Stage 2 (`assets`) runs in parallel — symbol checks only;
  `verifier` runs the aggregate build and screenshot tests next.
- ZERO Kotlin comments (`//`, `/* */`), ZERO hardcoded UI strings, ZERO raw hex colors outside
  designsystem/previews. Never commit.

5. CONTEXT
- Worktree: `<worktree_path>`
- Spec: `<worktree_path>/docs/<slug>/figma-spec.md`
- Asset manifest: `<worktree_path>/docs/<slug>/figma-assets.json`
- Target module(s): `<module>`

6. SKILLS
Compose: load `figma2compose`, `compose-screenshot-figma`, `compose-component-design`,
`compose-state-and-effects`, `android-resource-policy`, `lean`.
XML: load `figma2xml`, `shape-view`, `android-xml-views`, `xml-resource-policy`, `lean`.
```

---

## 4. Stage 4 — `verifier` (Build, Tests & Compose Screenshot Diff vs Figma)

```text
1. TASK
Verify the change set in `<worktree_path>` for feature `<slug>`: aggregate build, module unit
tests, diff non-negotiables, and visual parity against `docs/<slug>/figma/ref-*.png`.

2. EXPECTED OUTCOME
- Exact `<verdict>` block with commands, exit codes, and `<design>` visual parity report.
- On Compose: rendered preview PNGs via AGP Test Suites (`update*TestSuite` / legacy fallback),
  comparison outputs (`metrics.json`, `diff-heatmap.png`, `side-by-side.png`) under
  `.agents/state/verify/figma-diff/`, visual inspection findings, and passing `test*TestSuite`.
- Summary written to `<worktree_path>/.agents/state/orchestrator/<slug>/stage4-verify.md`.

3. MUST DO
- Run all Gradle commands exclusively through `.agents/skills/gradle-run/scripts/gradle_run.py`
  under ONE workflow id, and `finish` it before reporting.
- Run `.agents/skills/compose-screenshot-figma/scripts/compare_figma_screenshot.py` for every
  screen/state that has a `docs/<slug>/figma/ref-*.png` and inspect `side-by-side.png`.
- Ignore accepted `tokens.snapped[]` entries from `figma-assets.json` and minor font-hinting
  halos; quote concrete owning stage (`dev` or `assets`), region, and measurement for real deltas.

4. MUST NOT DO
- Read-only on source files: NEVER edit Kotlin, XML, or Gradle files to fix failures.
- NEVER run `install*` or `connected*` Gradle tasks; use `device_lease.py` if mode is `full`.
- NEVER commit or stash.

5. CONTEXT
- Worktree: `<worktree_path>`
- Spec: `<worktree_path>/docs/<slug>/figma-spec.md`
- Asset manifest: `<worktree_path>/docs/<slug>/figma-assets.json`
- Screenshot test module/file: `<module>`, `<screenshot_test_file>`
- Navigation path (for `full` mode): `<nav_path>`

6. SKILLS
Load `gradle-run`, `compose-screenshot-figma`, `testing-setup`, `android-resource-policy`.
```

---

## 5. Stage 5 — `reviewer` (Cross-Agent Read-Only Diff Review)

```text
1. TASK
Perform a focused, read-only code and architecture review of the uncommitted diff in
`<worktree_path>` against `<worktree_path>/docs/<slug>/figma-spec.md` (if present).

2. EXPECTED OUTCOME
- Actionable findings only (severity: BLOCKER | IMPORTANT | NIT) with `file:line`, impact,
  and concrete fix written to `<worktree_path>/.agents/state/orchestrator/<slug>/stage5-review.md`.

3. MUST DO
- Inspect `git diff` and newly created files (including `src/screenshotTest/`).
- Check for logic regressions, broken ViewModel/navigation contracts, missed §5 states,
  hardcoded strings/colors, Kotlin comments, over-engineering/YAGNI violations, and thread/state bugs.

4. MUST NOT DO
- Read-only: do NOT edit any project files, do NOT run Gradle, do NOT commit.
- Do NOT report style bikeshedding or pre-existing issues outside the diff.

5. CONTEXT
- Worktree: `<worktree_path>`
- Spec (if Figma task): `<worktree_path>/docs/<slug>/figma-spec.md`

6. SKILLS
Load `code-review`, `lean-review`, and `lean` before starting.
```
