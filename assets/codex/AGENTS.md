<!-- aha:codex:start -->
# Android development in Codex

These instructions apply to Codex sessions. Use this section for Codex if the project also contains Antigravity instructions. In shared skills, resolve harness scripts, rules, hooks and state under `.codex/` and use the equivalent Codex tools.

Before working, read the installed rules in `.codex/rules/*.md`. They define this project's UI toolkit, architecture, resource policy, and any Figma or Herdr workflow. Load relevant skills from `.agents/skills/<name>/SKILL.md` on demand. You can invoke a skill explicitly with `$name`. Run harness scripts from the project root.

## Delegation

The main session plans, delegates, and reviews. This project explicitly requests subagents for implementation. A delegated worker follows its assigned role directly and reports back to the main session.

- Classify the current request. For questions and investigations, report findings without editing source. For an implementation request, establish the scope and expected result before dispatch.
- Use the named roles installed in `.codex/agents/*.toml`. Read the `orchestrator` instructions for complex work and staged Figma requests. The main session owns orchestration.
- Use `explore` for discovery when the affected files are unclear. Wait for discovery to finish before briefing workers. Use `oracle` for architecture, review, and repeated failures.
- Delegate source changes to `executor` or the relevant Figma specialist. The main session can write plans, notes and specs. When a named role is absent use the corresponding built-in explorer or worker. If delegation is unavailable, follow the installed role instructions directly.
- Use `spawn_agent` once per independent task. Give each agent the task, expected outcome, requirements, prohibited changes, file paths and context, and skills to read. Give parallel writers disjoint files.
- Use shell commands for inspection and `apply_patch` for edits. Inspect the actual changes before accepting a worker's report.

## Verification

Only one agent runs Gradle at a time. Use the `gradle-run` skill. A single executor verifies its own change. Parallel workers perform symbol checks only, then a single `verifier` builds and tests the combined work. Also dispatch verification after UI or cross-module changes. Include the user scenario and expected result for UI changes.

The worktree override in `.codex/state/verifier_mode` takes precedence over the project default. In full mode, use `.codex/scripts/device_lease.py` and pass the leased serial to mobilerun. Report commands, exit codes, and any checks that could not run. On failure send the specific evidence back to the worker. After three unsuccessful attempts, stop retrying and consult `oracle`.
<!-- aha:codex:end -->
