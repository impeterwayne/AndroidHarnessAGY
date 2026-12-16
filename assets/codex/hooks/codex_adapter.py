#!/usr/bin/env python3
"""Translate Codex lifecycle events for the shared Android gates."""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HOOKS = Path(__file__).resolve().parent
ROOT = HOOKS.parent.parent


def patch_files(patch):
    """Yield each affected path and its added lines. Never lint removed lines."""
    path, added = None, []
    for line in patch.splitlines():
        header = re.match(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", line)
        if header:
            if path:
                yield path, "\n".join(added)
            path, added = header[1], []
        elif line.startswith("+"):
            added.append(line[1:])
    if path:
        yield path, "\n".join(added)


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def check_patch(payload, patch):
    import rule_gate

    for path, added in patch_files(patch):
        target = str(Path(payload.get("cwd") or ROOT) / path)
        violations = rule_gate.check(target, added)
        if violations:
            details = "\n".join(f"  +{line}: [{rule}] {detail}"
                                for rule, line, detail in violations[:rule_gate.MAX_REPORTED])
            return deny(f"Workspace rule violation in {path} (added lines)\n{details}")
    return {}


def on_event(payload):
    event = payload.get("hook_event_name")
    session = payload.get("session_id") or ""
    if event == "UserPromptSubmit":
        import intent_gate

        prompt = payload.get("prompt") or ""
        if (not intent_gate.OFF_SWITCH.exists() and intent_gate.MARKER not in prompt
                and intent_gate.TRIGGER.search(prompt) and (ROOT / intent_gate.SKILL_PATH).is_file()):
            return {"hookSpecificOutput": {"hookEventName": event,
                                           "additionalContext": intent_gate.DIRECTIVE}}
        return {}

    data = {"conversationId": session, "workspacePaths": [str(ROOT)],
            "transcriptPath": payload.get("transcript_path")}
    if event == "PreToolUse":
        name = payload.get("tool_name")
        args = payload.get("tool_input") or {}
        if name == "apply_patch":
            return check_patch(payload, args.get("command", ""))
        import device_gate

        if device_gate.OFF_SWITCH.exists():
            return {}
        shell = name == "Bash"
        data["toolCall"] = ({"name": "run_command", "args": {"CommandLine": args["command"]}}
                            if shell else {"name": name, "args": args})
        verdict = device_gate.on_pretooluse(data)
        if verdict.get("decision") == "deny":
            return deny(verdict["reason"])
        rewrite = verdict.get("overwrite")
        if rewrite:
            if shell:
                rewrite = {"command": rewrite["CommandLine"]}
            return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "allow",
                                           "updatedInput": {**args, **rewrite}}}

    if event == "Stop":
        import device_gate

        # Codex supplies the parent session ID for subagent tool calls. Keep
        # the lease until the main session stops, including across loop retries.
        data.update(terminationReason="NO_TOOL_CALL", fullyIdle=True)
        result = subprocess.run([sys.executable, "-B", str(HOOKS / "stop_verifier.py")],
                                cwd=HOOKS.parent, input=json.dumps(data), text=True,
                                stdout=subprocess.PIPE, check=True)
        verdict = json.loads(result.stdout)
        if verdict.get("decision") == "continue":
            return {"decision": "block", "reason": verdict["reason"]}
        if not device_gate.OFF_SWITCH.exists():
            device_gate.on_stop(data)
    return {}


if __name__ == "__main__":
    try:
        print(json.dumps(on_event(json.load(sys.stdin))))
    except Exception as exc:
        print(f"codex_adapter: {exc}", file=sys.stderr)
        print("{}")
