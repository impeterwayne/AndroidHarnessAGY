import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_aha import run_aha
from test_devices import fake_adb


@unittest.skipUnless(sys.version_info >= (3, 11), "Codex MCP needs tomllib")
class TestCodexPlatform(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "Android App"
        self.target.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.target, check=True)
        self.codex = self.target / ".codex"
        self.skills = self.target / ".agents/skills"
        self.guide = self.target / "AGENTS.md"

    def aha(self, *args):
        result = run_aha(*args, cwd=self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def init(self, *args):
        return self.aha("init", "--platform", "codex", *args)

    def toml(self, rel):
        import tomllib
        return tomllib.loads((self.codex / rel).read_text(encoding="utf-8"))

    def test_layout_and_agent_conversion(self):
        self.init("--dry-run")
        self.assertEqual(list(self.target.iterdir()), [self.target / ".git"])
        self.init()
        self.assertTrue((self.codex / "rules/xml.md").is_file())
        self.assertTrue((self.skills / "shape-view/SKILL.md").is_file())
        self.assertFalse((self.codex / "plugins").exists())
        self.assertFalse((self.codex / "mcp_config.json").exists())
        self.assertIn(".codex/rules/", self.guide.read_text())
        agents = list((self.codex / "agents").iterdir())
        self.assertEqual(len(agents), 8)
        for path in agents:
            self.assertEqual(path.suffix, ".toml")
            role = self.toml(path)
            self.assertEqual(role["name"], path.stem)
            self.assertTrue(role["description"])
            self.assertNotIn("model", role)
            self.assertNotIn("invoke_subagent", role["developer_instructions"])
        verifier = self.toml("agents/verifier.toml")["developer_instructions"]
        self.assertIn(".codex/state/verifier_mode", verifier)
        self.assertIn("Active Mode: compact", verifier)
        self.assertIn("0 edited locally, 0 deleted, 0 stale", self.aha("status"))
        self.aha("update", "--track", "compose")
        self.assertTrue((self.codex / "rules/android.md").is_file())
        self.assertFalse((self.codex / "rules/xml.md").exists())
        self.assertFalse((self.codex / "agents/figma-xml-developer.toml").exists())

    def test_merge_toggle_and_undo(self):
        self.codex.mkdir()
        original = '# keep this comment\n[mcp_servers."figma-mcp-android"]\ncommand = "mine"\n'
        config = self.codex / "config.toml"
        config.write_text(original)
        hooks = self.codex / "hooks.json"
        user = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        hooks.write_text(json.dumps(user))
        self.guide.write_text("# Project guidance\n")
        local = self.skills / "lean/SKILL.md"
        local.parent.mkdir(parents=True)
        local.write_text("private skill")
        self.init("--track", "compose", "--subagent-model", "my-model")
        installed_hooks = hooks.read_text()
        self.aha("update")
        self.assertEqual(hooks.read_text(), installed_hooks)
        self.assertEqual(local.read_text(), "private skill")
        self.assertEqual(config.read_text(), original)
        self.assertEqual(self.toml("agents/figma-compose-developer.toml")["model"], "my-model")
        self.aha("verifier", "full")
        self.assertIn("mobilerun", self.toml(config)["mcp_servers"])
        self.aha("mcp", "off", "figma")
        self.assertEqual(self.toml(config)["mcp_servers"]["figma-mcp-android"]["command"], "mine")
        self.aha("verifier", "--reset")
        self.assertEqual(config.read_text(), original)
        self.aha("verifier", "full")
        self.guide.write_text(self.guide.read_text() + "\n# Team notes\n")
        self.aha("undo", "--dry-run")
        self.assertIn("mobilerun", self.toml(config)["mcp_servers"])
        self.aha("undo")
        self.assertEqual(self.guide.read_text(), "# Project guidance\n\n# Team notes\n")
        self.assertEqual(local.read_text(), "private skill")
        self.assertEqual(config.read_text(), original)
        self.assertEqual(json.loads(hooks.read_text()), user)

    def test_worktree_and_herdr(self):
        self.init("--track", "compose", "--profile", "minimal", "--no-hooks", "--no-mcp")
        self.aha("herdr", "on")
        self.aha("update")
        other = self.target.parent / "other"
        other.mkdir()
        self.aha("worktree", "sync", str(other))
        self.assertTrue((other / ".agents/skills/herdr/SKILL.md").exists())
        self.assertTrue((other / ".codex/rules/herdr.md").exists())
        self.assertFalse((other / ".codex/hooks.json").exists())
        self.aha("verifier", "full", str(other))
        self.assertFalse((other / ".codex/config.toml").exists())
        self.aha("herdr", "off")
        self.assertFalse((self.skills / "herdr").exists())
        self.aha("mcp", "on", "figma")
        self.assertIn("figma-mcp-android", self.toml("config.toml")["mcp_servers"])
        self.aha("mcp", "off", "figma")
        self.assertFalse((self.codex / "config.toml").exists())

    def test_config_round_trip_and_hook_opt_out(self):
        self.codex.mkdir()
        config = self.codex / "config.toml"
        config.write_bytes(b'model = "mine"')
        self.init("--no-hooks")
        self.assertIn("figma-mcp-android", self.toml(config)["mcp_servers"])
        self.aha("update")
        self.assertFalse((self.codex / "hooks.json").exists())
        self.aha("update", "--hooks")
        self.assertTrue((self.codex / "hooks/codex_adapter.py").is_file())
        self.aha("update", "--no-hooks")
        self.assertFalse((self.codex / "hooks").exists())
        self.aha("undo")
        self.assertEqual(config.read_bytes(), b'model = "mine"')

    def test_invalid_toml_stops_before_writing(self):
        self.codex.mkdir()
        config = self.codex / "config.toml"
        config.write_text("bad = [")
        result = run_aha("init", "--platform", "codex", cwd=self.target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot merge MCP", result.stderr)
        self.assertEqual(config.read_text(), "bad = [")
        self.assertFalse(self.guide.exists())
        self.assertFalse(self.skills.exists())

    def test_update_prune_and_local_edits(self):
        self.init()
        path = self.skills / "lean/SKILL.md"
        path.write_text("mine")
        self.assertIn("kept local", self.aha("update", "--profile", "minimal", "--prune"))
        self.assertEqual(path.read_text(), "mine")
        self.assertFalse((self.skills / "shape-view").exists())
        self.assertNotEqual(run_aha("undo", cwd=self.target).returncode, 0)
        self.aha("update", "--overwrite-local")
        self.aha("undo")
        for directory in (self.codex, self.skills.parent, self.guide):
            self.assertFalse(directory.exists())

    def test_side_by_side(self):
        for first, second in (("antigravity", "codex"), ("codex", "antigravity")):
            self.aha("init", "--platform", first, "--track", "compose")
            self.aha("init", "--platform", second)
            self.assertTrue((self.codex / "rules/android.md").is_file())
            self.assertTrue((self.target / ".agents/rules/android.md").is_file())
            self.assertNotEqual(run_aha("status", cwd=self.target).returncode, 0)
            self.aha("undo", "--platform", first)
            self.assertIn("0 edited locally, 0 deleted, 0 stale", self.aha("status"))
            self.assertTrue((self.skills / "lean/SKILL.md").is_file())
            self.assertIn("Delegation", self.guide.read_text())
            self.aha("undo")
            self.assertFalse(self.guide.exists())

    def hook(self, event, **payload):
        hooks = json.loads((self.codex / "hooks.json").read_text())["hooks"]
        command = hooks[event][0]["hooks"][0]["command"]
        module = self.target / "app"
        module.mkdir(exist_ok=True)
        data = {"session_id": "example", "cwd": str(module), "hook_event_name": event, **payload}
        result = subprocess.run(command, shell=True, cwd=module, text=True, capture_output=True,
                                input=json.dumps(data), env=self.env, check=True)
        self.assertNotIn("codex_adapter:", result.stderr)
        return json.loads(result.stdout)

    def test_hook_events(self):
        self.init()
        adb, _ = fake_adb(self.target, ["S9"])
        self.env = {**os.environ, "AHA_ADB": str(adb), "AHA_HOME": str(self.target / "home")}

        def tool(name, **args):
            result = self.hook("PreToolUse", tool_name=name, tool_input=args)
            return result.get("hookSpecificOutput", {})

        patch = ("*** Begin Patch\n*** Update File: A.kt\n@@\n-// old\n+val x = 1\n"
                 "*** Add File: src/main/res/layout/test.xml\n+<TextView android:text=\"Hello\"/>\n"
                 "*** End Patch")
        denied = tool("apply_patch", command=patch)
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("xml-hardcoded-string", denied["permissionDecisionReason"])
        self.assertEqual(tool("apply_patch", command=patch.replace("Hello", "@string/hello")), {})
        self.assertEqual(tool("Bash", command="./gradlew :app:installDebug")["permissionDecision"], "deny")
        self.assertEqual(tool("Bash", command="adb shell ls")["updatedInput"]["command"], "adb -s S9 shell ls")
        tap = tool("mcp__mobilerun__tap_text", text="Login", device="wrong")
        self.assertEqual(tap["updatedInput"], {"text": "Login", "device": "S9"})
        self.assertEqual(self.hook("Stop"), {})
        self.assertFalse(list(self.codex.rglob("__pycache__")))
        context = self.hook("UserPromptSubmit", prompt="ultrawork: fix login")
        self.assertIn(".codex/scripts/loop.py", context["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.hook("UserPromptSubmit", prompt="fix login"), {})

        goals = [{"id": "g1", "objective": "The app compiles", "deliverables": ["app/A.kt"],
                  "stop_when": "the debug build exits with code 0",
                  "criteria": [{"id": "c1", "scenario": "./gradlew :app:assembleDebug",
                                "pass_condition": "the app compiles with exit code 0",
                                "expected_evidence": "exit code 0 recorded"}]}]
        (self.target / "goals.json").write_text(json.dumps(goals))
        subprocess.run([sys.executable, str(self.codex / "scripts/loop.py"), "create-goals",
                        "--brief", "Make the app compile", "--goals-json", "goals.json"],
                       env={**self.env, "CODEX_THREAD_ID": "example"}, cwd=self.target,
                       stdout=subprocess.PIPE, check=True)
        self.assertEqual(self.hook("Stop")["decision"], "block")
