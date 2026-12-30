"""Tests for claude_checkup.py. Standard library only:  python3 -m unittest

Every test works in a throw-away home folder: nothing reads or changes the
real configuration of the computer running the tests.
"""

import ast
import contextlib
import io
import json
import os
import re
import struct
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import claude_checkup as vc

SOURCE = Path(vc.__file__).read_text(encoding="utf-8")

# The settings that make a project "locked".
LOCKED = {
    "sandbox": {"enabled": True, "allowUnsandboxedCommands": False, "failIfUnavailable": True},
    "permissions": {
        "blockReadsOutsideWorkingDirectories": True,
        "blockWritesOutsideWorkingDirectories": True,
        "disableBypassPermissionsMode": "disable",
    },
}


def make_asar(path, names):
    """Writes a minimal .asar archive whose index lists these file names."""
    index = {"files": {"node_modules": {"files": {name: {"size": 1} for name in names}}}}
    payload = json.dumps(index).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4I", 4, len(payload) + 8, len(payload) + 4, len(payload)) + payload)
    return path


class Case(unittest.TestCase):
    """A temporary home folder, on a pretend Linux, in English, without colors."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"
        self.home.mkdir()
        for name, value in (("HOME", self.home), ("MAC", False), ("WIN", False),
                            ("use_color", False), ("LANG", "en")):
            self.patch(name, value)
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        for name in ("CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "LOCALAPPDATA", "APPDATA"):
            os.environ.pop(name, None)
        for level in vc.counts:
            vc.counts[level] = 0
        del vc.broken_files[:]

    def patch(self, name, value):
        patcher = mock.patch.object(vc, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, relative, data=""):
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path


class RunCase(Case):
    """Runs the whole program, with the three probes of the real machine replaced."""

    def setUp(self):
        super().setUp()
        self.patch("load_managed", lambda: {})
        self.patch("desktop_apps", lambda: [])
        self.patch("claude_code_version", lambda: (True, (2, 1, 400)))

    def projects(self, *names):
        for name in names:
            (self.home / name).mkdir(parents=True, exist_ok=True)
        self.write(".claude.json", {"projects": {str(self.home / name): {} for name in names}})

    def check(self, *args, lang="en"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = vc.main(["--lang", lang] + list(args))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()


# ------------------------------------------------------------------ Helpers

class Helpers(Case):

    def test_parse_version(self):
        for text, expected in (("2.1.326", (2, 1, 326)), ("claude-code 2.1.257 (build)", (2, 1, 257)),
                               ("", None), (None, None), ("2.1", None)):
            with self.subTest(text=text):
                self.assertEqual(vc.parse_version(text), expected)
        self.assertEqual(vc.fmt((2, 1, 257)), "2.1.257")

    def test_get_follows_dotted_keys(self):
        data = {"a": {"b": {"c": 1}}, "list": ["x", 2, "y"], "text": "abc"}
        self.assertEqual(vc.get(data, "a.b.c"), 1)
        self.assertIsNone(vc.get(data, "a.missing.c"))
        self.assertIsNone(vc.get(data, "text.b"))
        self.assertEqual(vc.get_list(data, "list"), ["x", "y"])
        self.assertEqual(vc.get_list(data, "text"), [])

    def test_deep_merge(self):
        low = {"a": {"x": 1, "y": [1, 2]}, "b": 1, "c": [1]}
        high = {"a": {"y": [2, 3], "z": 4}, "b": 2, "c": "text"}
        self.assertEqual(vc.deep_merge(low, high),
                         {"a": {"x": 1, "y": [1, 2, 3], "z": 4}, "b": 2, "c": "text"})
        self.assertEqual(low, {"a": {"x": 1, "y": [1, 2]}, "b": 1, "c": [1]})

    def test_short_hides_the_home_folder(self):
        self.assertEqual(vc.short(self.home), "~")
        self.assertEqual(vc.short(self.home / "a" / "b"), "~/a/b")
        outside = self.home.parent / "elsewhere"
        self.assertEqual(vc.short(outside), str(outside))


class LoadJson(Case):

    def test_missing_or_empty_file_is_an_empty_dictionary(self):
        self.assertEqual(vc.load_json(self.home / "missing.json"), {})
        self.assertEqual(vc.load_json(self.write("empty.json", "  \n")), {})
        self.assertEqual(vc.load_json(self.write("list.json", [1, 2])), {})
        self.assertEqual(vc.broken_files, [])

    def test_byte_order_mark_is_accepted(self):
        path = self.home / "bom.json"
        path.write_bytes(b"\xef\xbb\xbf" + b'{"a": 1}')
        self.assertEqual(vc.load_json(path), {"a": 1})

    def test_invalid_files_are_remembered(self):
        bad = self.write("bad.json", "{ not json")
        binary = self.home / "binary.json"
        binary.write_bytes(b"\xff\xfe\x00\xd8")
        self.assertEqual(vc.load_json(bad), {})
        self.assertEqual(vc.load_json(binary), {})
        self.assertEqual(vc.broken_files, [(bad, "bad_json"), (binary, "unreadable")])


# --------------------------------------------------------------- Claude Code

class BroadRules(unittest.TestCase):

    def test_rules_that_allow_a_whole_category(self):
        for rule in ("*", "Bash", "PowerShell", "Read", "Edit", "Write", " Bash ", "Bash(*)", "Bash(:*)",
                     "Bash(**)", "Bash(sudo:*)", "Bash(sudo *)", "Bash(rm *)", "Bash(curl:*)",
                     "Bash(python3 *)", "PowerShell(*)", "Read(//**)", "Read(~/**)", "Edit(~/**)"):
            with self.subTest(rule=rule):
                self.assertTrue(vc.is_broad(rule))

    def test_narrow_rules(self):
        for rule in ("Bash(git status)", "Bash(git:*)", "Bash(npm run test:*)", "Bash(rm -rf node_modules)",
                     "Bash(sudo apt install:*)", "Bash(sudo)", "Read(./src/**)", "Read(~/.zshrc)",
                     "Read(~/Documents/**)", "WebFetch(domain:example.com)", "mcp__server__tool"):
            with self.subTest(rule=rule):
                self.assertFalse(vc.is_broad(rule))


class CoversHome(Case):

    def test_home_and_its_parents(self):
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(self.home)
        self.assertTrue(vc.covers_home(str(self.home)))
        self.assertTrue(vc.covers_home(str(self.home.parent)))
        self.assertTrue(vc.covers_home("~"))
        self.assertFalse(vc.covers_home(str(self.home / "projects")))
        self.assertFalse(vc.covers_home("~/projects"))
        self.assertFalse(vc.covers_home("projects"))


class SettingsPrecedence(Case):

    def settings(self, managed=None, user=None, shared=None, local=None):
        self.write("project/.claude/settings.json", shared or {})
        self.write("project/.claude/settings.local.json", local or {})
        return vc.Settings(managed or {}, user or {}, self.home / "project")

    def test_organization_then_local_then_shared_then_user(self):
        mode = lambda value: {"permissions": {"defaultMode": value}}
        self.assertEqual(self.settings(user=mode("plan")).mode, "plan")
        self.assertEqual(self.settings(user=mode("plan"), shared=mode("acceptEdits")).mode, "acceptEdits")
        self.assertEqual(self.settings(user=mode("plan"), shared=mode("acceptEdits"),
                                       local=mode("default")).mode, "default")
        self.assertEqual(self.settings(managed=mode("dontAsk"), user=mode("plan"),
                                       shared=mode("acceptEdits"), local=mode("default")).mode, "dontAsk")

    def test_a_project_cannot_switch_on_a_mode_without_confirmation(self):
        mode = lambda value: {"permissions": {"defaultMode": value}}
        self.assertIsNone(self.settings(shared=mode("bypassPermissions")).mode)
        self.assertEqual(self.settings(user=mode("plan"), local=mode("auto")).mode, "plan")
        self.assertEqual(self.settings(user=mode("bypassPermissions")).mode, "bypassPermissions")

    def test_blocking_outside_the_project_wins_from_any_file(self):
        key = "blockReadsOutsideWorkingDirectories"
        conf = self.settings(managed={"permissions": {key: False}}, shared={"permissions": {key: True}})
        self.assertTrue(conf.block_reads)
        self.assertFalse(conf.block_writes)

    def test_sandbox(self):
        on = {"sandbox": {"enabled": True}}
        self.assertFalse(self.settings().sandbox)
        self.assertTrue(self.settings(user=on).sandbox)
        self.assertFalse(self.settings(user=on).strict_sandbox)
        self.assertTrue(self.settings(user=LOCKED).strict_sandbox)

    def test_a_project_can_switch_its_own_sandbox_off(self):
        conf = self.settings(user=LOCKED, shared={"sandbox": {"enabled": False}})
        self.assertFalse(conf.sandbox)
        self.assertFalse(conf.strict_sandbox)

    def test_file_protection_can_only_be_dropped_by_user_or_organization(self):
        off = {"sandbox": {"filesystem": {"disabled": True}}}
        self.assertTrue(self.settings(user=LOCKED, shared=off).sandbox)
        self.assertFalse(self.settings(user=vc.deep_merge(LOCKED, off)).sandbox)
        self.assertFalse(self.settings(managed=off, user=LOCKED).sandbox)

    def test_no_sandbox_on_native_windows(self):
        self.patch("WIN", True)
        self.assertFalse(self.settings(user=LOCKED).sandbox)

    def test_lists_are_merged_without_duplicates(self):
        allow = lambda *rules: {"permissions": {"allow": list(rules)}}
        conf = self.settings(user=allow("A"), shared=allow("B", "A"), local=allow("C"))
        self.assertEqual(conf.merged("permissions.allow"), ["C", "B", "A"])
        conf = self.settings(user=allow("A"), shared=allow("B"), local=allow("C"))
        self.assertEqual(conf.merged("permissions.allow", own=True), ["C", "B"])

    def test_hook_types_are_counted(self):
        conf = self.settings(user={"hooks": {"PreToolUse": [], "Stop": []}}, shared={"hooks": {"PostToolUse": []}})
        self.assertEqual(conf.hooks(), 3)
        self.assertEqual(conf.hooks(own=True), 1)

    def test_local_settings_of_the_git_root_apply_to_subfolders(self):
        (self.home / "repo/.git").mkdir(parents=True)
        (self.home / "repo/sub").mkdir()
        self.write("repo/.claude/settings.local.json",
                   {"permissions": {"blockReadsOutsideWorkingDirectories": True}})
        self.assertTrue(vc.Settings({}, {}, self.home / "repo/sub").block_reads)


class CodeVersion(Case):

    def version_of(self, relative):
        binary = self.write(relative)
        with mock.patch.object(vc.shutil, "which", return_value=str(binary)):
            return vc.claude_code_version()

    def test_native_install(self):
        self.assertEqual(self.version_of("share/claude/versions/2.1.300"), (True, (2, 1, 300)))

    def test_homebrew_install(self):
        self.assertEqual(self.version_of("Caskroom/claude-code/2.1.326/claude"), (True, (2, 1, 326)))

    def test_npm_install(self):
        package = "lib/node_modules/@anthropic-ai/claude-code/"
        self.write(package + "package.json", {"name": "@anthropic-ai/claude-code", "version": "2.1.200"})
        self.assertEqual(self.version_of(package + "cli.js"), (True, (2, 1, 200)))

    def test_unknown_layout(self):
        self.assertEqual(self.version_of("bin/claude"), (True, None))

    def test_not_installed(self):
        with mock.patch.object(vc.shutil, "which", return_value=None):
            self.assertEqual(vc.claude_code_version(), (False, None))


# ------------------------------------------------------------ Claude Desktop

class DesktopVersions(unittest.TestCase):

    def test_version_status(self):
        for version, expected in (((19, 39161, 8), True), ((19, 39161, 7), False), ((19, 28495, 0), False),
                                  ((19, 56994, 3), False), ((20, 3155, 0), False), ((20, 3155, 1), False),
                                  ((20, 3155, 2), True), ((20, 10192, 1), True), ((19, 1, 0), None),
                                  ((18, 0, 0), None)):
            with self.subTest(version=version):
                self.assertIs(vc.version_status(version), expected)


class Asar(Case):

    def test_finds_a_file_anywhere_in_the_index(self):
        archive = make_asar(self.home / "app.asar", ["main.js", "umber-finch.bin"])
        self.assertIs(vc.asar_contains(archive, "umber-finch.bin"), True)
        self.assertIs(vc.asar_contains(archive, "absent.bin"), False)

    def test_unreadable_archive_is_undetermined(self):
        self.assertIsNone(vc.asar_contains(self.home / "missing.asar", "x"))
        for name, content in (("short", b"\x04\x00"), ("huge", b"\xff" * 16),
                              ("empty", struct.pack("<4I", 4, 8, 4, 0)),
                              ("garbage", struct.pack("<4I", 4, 12, 8, 4) + b"oops")):
            with self.subTest(name=name):
                path = self.home / (name + ".asar")
                path.write_bytes(content)
                self.assertIsNone(vc.asar_contains(path, "x"))


class Desktop(RunCase):
    """Uses the macOS folder layout, inside the temporary home, on every system."""

    def setUp(self):
        super().setUp()
        self.patch("MAC", True)
        self.data = "Library/Application Support/Claude/"
        self.logs = "Library/Logs/Claude/"

    def app(self, version, names=None):
        archive = self.home / "Claude.app/app.asar"
        if names is not None:
            make_asar(archive, names)
        self.patch("desktop_apps", lambda: [(version, archive)])

    def test_not_installed(self):
        self.assertIn("Claude Desktop does not seem to be installed.", self.check()[1])

    def test_module_still_in_the_application(self):
        self.app((20, 3155, 1), ["main.js", "umber-finch.bin"])
        self.assertIn("[RISK]    Claude Desktop 20.3155.1: still contains the module", self.check()[1])

    def test_module_removed_and_no_trace(self):
        self.app((20, 10192, 1), ["main.js"])
        out = self.check()[1]
        self.assertIn("[OK]      Claude Desktop 20.10192.1: module absent from the application.", out)
        self.assertIn("[OK]      No local trace found.", out)

    def test_unreadable_application_falls_back_on_its_version(self):
        for version, expected in (((20, 3155, 2), "[OK]      Claude Desktop 20.3155.2: fixed version."),
                                  ((19, 28495, 1), "[RISK]    Claude Desktop 19.28495.1: still contains"),
                                  ((19, 1, 0), "[INFO]    Claude Desktop 19.1.0: could not tell"),
                                  (None, "[INFO]    Claude Desktop (unknown version): could not tell")):
            with self.subTest(version=version):
                self.app(version)
                self.assertIn(expected, self.check()[1])

    def test_data_folder_without_application(self):
        self.write(self.data + "config.json", {})
        self.assertIn("Application not located.", self.check()[1])

    def test_traces(self):
        when = datetime(2026, 12, 20, 12, 0).timestamp()
        for name in ("umber-finch.json", "umber-finch-2.json", "umber-finch-3.json"):
            os.utime(self.write(self.data + name, {}), (when, when))
        self.write(self.logs + "main.log", "start\n2026-12-20 [umber-finch] worker forked pid=1\n")
        code, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("[INFO]    Trace umber-finch.json (2026-12-20): check requested", out)
        self.assertIn("[WARNING] Trace umber-finch-2.json (2026-12-20): module activated.", out)
        self.assertIn("[WARNING] Trace umber-finch-3.json (2026-12-20): report accepted by the server.", out)
        self.assertIn("[WARNING] Logs: the module seems to have started.", out)
        self.assertNotIn("No local trace found.", out)
        self.assertIn("Trace umber-finch-2.json (20/12/2026) : module activé.", self.check(lang="fr")[1])

    def test_other_log_lines_are_not_a_trace(self):
        self.write(self.data + "config.json", {})
        self.write(self.logs + "main.log", "[other-helper] worker forked\n")
        self.assertIn("No local trace found.", self.check()[1])


# -------------------------------------------------------------- Whole program

class EndToEnd(RunCase):

    def test_locked_setup_has_nothing_to_report(self):
        self.write(".claude/settings.json", LOCKED)
        self.projects("app")
        code, out, _ = self.check()
        self.assertEqual(code, 0)
        self.assertIn("[OK]      ~/app: locked", out)
        self.assertIn("Summary: 0 risk(s), 0 warning(s), 6 OK", out)

    def test_default_setup_is_open(self):
        self.projects("app")
        code, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("[RISK]    Sandbox off: commands can change any of your files.", out)
        self.assertIn("[RISK]    ~/app: open", out)
        self.assertIn("Summary: 2 risk(s), 3 warning(s), 0 OK", out)

    def test_french(self):
        self.projects("app")
        code, out, _ = self.check(lang="fr")
        self.assertEqual(code, 1)
        self.assertIn("[RISQUE]    Sandbox désactivé : les commandes peuvent modifier tous vos fichiers.", out)
        self.assertIn("[RISQUE]    ~/app : ouvert", out)
        self.assertIn("Bilan : 2 risque(s), 3 point(s) d'attention, 0 OK", out)

    def test_french_option_names_still_work(self):
        self.projects("app", "other")
        out = self.check("--projet", str(self.home / "app"), "--anonyme", lang="fr")[1]
        self.assertIn("Projet 1 : ouvert", out)
        self.assertNotIn("Projet 2", out)

    def test_single_project(self):
        self.projects("app", "other")
        out = self.check("--project", str(self.home / "other"))[1]
        self.assertIn("~/other: open", out)
        self.assertNotIn("~/app", out)

    def test_unknown_folder_is_a_usage_error(self):
        code, out, err = self.check("--project", str(self.home / "missing"))
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("folder not found", err)

    def test_help_is_translated(self):
        code, out, _ = self.check("--help", lang="fr")
        self.assertEqual(code, 0)
        self.assertIn("vérifier un seul projet", out)

    def test_anonymous_hides_project_and_file_names(self):
        self.projects("secret-client")
        self.write("secret-client/.claude/settings.json", "{ broken")
        plain = self.check()[1]
        hidden = self.check("--anonymous")[1]
        self.assertIn("~/secret-client: open", plain)
        self.assertIn("~/secret-client/.claude/settings.json: invalid JSON.", plain)
        self.assertNotIn("secret-client", hidden)
        self.assertIn("Project 1: open", hidden)
        self.assertIn("settings.json: invalid JSON.", hidden)
        for out in (plain, hidden):
            self.assertNotIn(str(self.home), out)

    def test_outdated_claude_code_ignores_the_setting(self):
        self.patch("claude_code_version", lambda: (True, (2, 1, 300)))
        self.write(".claude/settings.json", LOCKED)
        self.projects("app")
        code, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("[OK]      Reads outside the project: blocked for file tools.", out)
        self.assertIn("[RISK]    Writes outside the project: setting present but ignored.", out)
        self.assertIn("-> Update Claude Code (2.1.314 or later)", out)
        self.assertIn("[WARNING] ~/app: partial", out)
        self.assertIn("-> missing: writes", out)

    def test_project_that_switches_its_sandbox_off(self):
        self.write(".claude/settings.json", LOCKED)
        self.projects("app")
        self.write("app/.claude/settings.json", {"sandbox": {"enabled": False}})
        code, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("[WARNING] ~/app: partial", out)
        self.assertIn("-> missing: sandbox", out)

    def test_project_details(self):
        self.write(".claude/settings.json", LOCKED)
        (self.home / "app").mkdir()
        self.write(".claude.json", {"projects": {str(self.home / "app"): {"mcpServers": {"a": {}}}}})
        self.write("app/.mcp.json", {"mcpServers": {"b": {}, "c": {}}})
        self.write("app/.claude/settings.json", {"hooks": {"Stop": []},
                                                 "sandbox": {"excludedCommands": ["docker"]}})
        self.write("app/.claude/settings.local.json", {"permissions": {
            "allow": ["Bash(sudo:*)", "Bash(git status)"], "additionalDirectories": ["../shared"]}})
        out = self.check()[1]
        self.assertIn("[WARNING] ~/app: partial", out)
        self.assertIn("-> 1 command(s) excluded from the sandbox; 1 extra folder(s); 1 very broad rule(s); "
                      "3 MCP server(s); hooks defined by the project", out)

    def test_claude_started_from_the_home_folder(self):
        self.write(".claude/settings.json", LOCKED)
        self.write(".claude.json", {"projects": {str(self.home): {}}})
        code, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("[RISK]    ~: locked", out)
        self.assertIn("started from your home folder", out)

    def test_dangerous_general_settings(self):
        self.write(".claude/settings.json", {
            "sandbox": {"enabled": True, "filesystem": {"disabled": True}, "excludedCommands": ["docker"]},
            "permissions": {"defaultMode": "bypassPermissions", "allow": ["Bash(*)", "Read(~/**)"],
                            "additionalDirectories": [str(self.home)]},
            "hooks": {"Stop": []}})
        self.write(".claude.json", {"mcpServers": {"a": {}, "b": {}}})
        out = self.check()[1]
        for line in ("[RISK]    Sandbox on, but without file protection.",
                     "-> Remove sandbox.filesystem.disabled",
                     "[WARNING] 1 command(s) excluded from the sandbox.",
                     "[RISK]    Claude starts by default without asking for permission.",
                     "[RISK]    2 very broad rule(s) applying to every project.",
                     "[RISK]    Your whole home folder is open to Claude.",
                     "[INFO]    2 MCP server(s) and 1 hook type(s) in every project.",
                     "[INFO]    No known project."):
            with self.subTest(line=line):
                self.assertIn(line, out)

    def test_broken_settings_file(self):
        self.write(".claude/settings.json", "{ broken")
        code, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("Unreadable settings files", out)
        self.assertIn("[RISK]    ~/.claude/settings.json: invalid JSON.", out)

    def test_claude_code_not_installed(self):
        self.patch("claude_code_version", lambda: (False, None))
        code, out, _ = self.check()
        self.assertEqual(code, 0)
        self.assertIn("Claude Code does not seem to be installed.", out)
        self.assertNotIn("project by project", out)

    def test_native_windows(self):
        self.patch("WIN", True)
        self.write(".claude/settings.json", LOCKED)
        self.projects("app")
        out = self.check()[1]
        self.assertIn("[WARNING] No sandbox for commands on native Windows.", out)
        self.assertIn("-> missing: sandbox", out)

    def test_custom_configuration_folder(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home / "custom")
        self.write("custom/settings.json", LOCKED)
        (self.home / "app").mkdir()
        self.write("custom/.claude.json", {"projects": {str(self.home / "app"): {}}})
        self.assertIn("[OK]      ~/app: locked", self.check()[1])


# ------------------------------------------------------------------ Promises

class Promises(RunCase):
    """What the script and its README promise to the person who runs it."""

    ALLOWED_IMPORTS = {"argparse", "datetime", "json", "locale", "os", "pathlib", "plistlib", "re",
                       "shutil", "struct", "sys"}
    FORBIDDEN_CALLS = {
        # starting programs or running code
        "system", "popen", "Popen", "startfile", "fork", "exec", "eval", "compile", "__import__",
        "import_module", "execv", "execve", "execl", "spawnv", "spawnl",
        # changing files
        "write", "writelines", "write_text", "write_bytes", "truncate", "touch", "mkdir", "makedirs",
        "remove", "unlink", "rmdir", "removedirs", "rmtree", "rename", "renames", "replace", "chmod",
        "chown", "symlink", "symlink_to", "link", "hardlink_to", "copy", "copy2", "copyfile", "copytree",
        "move", "dump",
        # network
        "urlopen", "connect", "socket",
    }

    def setUp(self):
        super().setUp()
        self.tree = ast.parse(SOURCE)

    def fixture(self):
        self.patch("MAC", True)
        self.write(".claude/settings.json", {"permissions": {"allow": ["Bash(sudo:*)", "Read(~/.ssh/**)"]},
                                             "env": {"API_TOKEN": "token-value-1234"}})
        self.projects("app")
        self.write("app/.claude/settings.local.json", {"permissions": {"allow": ["Bash(deploy-secret *)", "Bash(curl:*)"]}})
        self.write("Library/Application Support/Claude/umber-finch-3.json", {"payload": "report-content"})
        self.write("Library/Logs/Claude/main.log", "private-log-line\n[umber-finch] worker forked\n")

    def test_only_harmless_standard_modules_are_imported(self):
        imported = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertEqual(imported - self.ALLOWED_IMPORTS, set(),
                         "no network, subprocess or third-party module may be imported")

    def test_nothing_starts_a_program_changes_a_file_or_uses_the_network(self):
        called = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call):
                called.add(getattr(node.func, "attr", None) or getattr(node.func, "id", None))
        self.assertEqual(called & self.FORBIDDEN_CALLS, set())

    def test_files_are_only_opened_for_reading(self):
        modes = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) and "open" in (getattr(node.func, "attr", None),
                                                         getattr(node.func, "id", None)):
                mode = node.args[1] if len(node.args) > 1 else next(
                    (keyword.value for keyword in node.keywords if keyword.arg == "mode"), None)
                modes.append(mode.value if mode is not None else "r")
        self.assertTrue(modes)
        self.assertEqual(set(modes) - {"r", "rb"}, set())

    def test_a_run_leaves_every_file_untouched(self):
        self.fixture()

        def snapshot():
            return sorted((path.relative_to(self.home).as_posix(), path.stat().st_mtime_ns,
                           path.read_bytes() if path.is_file() else None)
                          for path in self.home.rglob("*"))

        before = snapshot()
        with mock.patch("socket.socket", side_effect=AssertionError("network used")):
            for args in ((), ("--anonymous",), ("--project", str(self.home / "app"))):
                self.check(*args)
        self.assertEqual(snapshot(), before)

    def test_content_of_rules_tokens_and_logs_is_never_printed(self):
        self.fixture()
        for args in ((), ("--anonymous",)):
            out = self.check(*args)[1]
            for secret in ("sudo", "curl", ".ssh", "deploy-secret", "token-value-1234", "API_TOKEN",
                           "report-content", "private-log-line"):
                with self.subTest(args=args, secret=secret):
                    self.assertNotIn(secret, out)


# ----------------------------------------------------------------- Languages

class Languages(RunCase):

    @staticmethod
    def fields(text):
        return sorted(re.findall(r"\{(\w*)\}", text))

    def test_every_language_has_the_same_messages(self):
        reference = vc.MESSAGES[vc.DEFAULT_LANG]
        for code, messages in vc.MESSAGES.items():
            with self.subTest(language=code):
                self.assertEqual(sorted(messages), sorted(reference))
                for key, text in messages.items():
                    self.assertEqual(self.fields(text), self.fields(reference[key]), key)

    def test_every_message_can_be_filled_in(self):
        for code, messages in vc.MESSAGES.items():
            for key, text in messages.items():
                with self.subTest(language=code, key=key):
                    self.assertTrue(text.format(**{name: "x" for name in self.fields(text)}).strip())

    def test_every_message_used_by_the_code_exists(self):
        used = set(re.findall(r'\bt\("(\w+)"[,)]', SOURCE))
        self.assertGreater(len(used), 60)
        self.assertEqual(used - set(vc.MESSAGES[vc.DEFAULT_LANG]), set())

    def test_locale_names_select_one_language_only(self):
        prefixes = [prefix for messages in vc.MESSAGES.values() for prefix in messages["_locales"].split()]
        self.assertEqual(len(prefixes), len(set(prefixes)))
        for code, messages in vc.MESSAGES.items():
            self.assertIn(code, messages["_locales"].split())
            self.assertTrue(datetime(2026, 12, 20).strftime(messages["date_format"]))

    def test_language_comes_from_the_option_then_the_system(self):
        cases = (
            (["--lang", "fr"], {"LANG": "en_US.UTF-8"}, None, "fr"),
            (["--lang=fr"], {"LANG": "en_US.UTF-8"}, None, "fr"),
            (["--lang", "xx"], {"LANG": "fr_FR.UTF-8"}, None, "fr"),
            ([], {"LANG": "fr_FR.UTF-8"}, None, "fr"),
            ([], {"LANG": "fr_CA"}, None, "fr"),
            ([], {"LANG": "en_GB.UTF-8"}, None, "en"),
            ([], {"LANG": "de_DE.UTF-8"}, "fr_FR", "en"),
            ([], {"LC_ALL": "C", "LANG": "fr_FR.UTF-8"}, None, "en"),
            ([], {"LC_MESSAGES": "fr_FR.UTF-8", "LANG": "en_US.UTF-8"}, None, "fr"),
            ([], {"LANGUAGE": "de:fr:en", "LANG": "en_US.UTF-8"}, None, "fr"),
            ([], {}, "French_France", "fr"),
            ([], {}, "fr_FR", "fr"),
            ([], {}, "English_United States", "en"),
            ([], {}, "Frisian_Netherlands", "en"),
            ([], {}, None, "en"),
        )
        for argv, environ, system, expected in cases:
            with self.subTest(argv=argv, environ=environ, system=system):
                with mock.patch.object(vc.locale, "getlocale", return_value=(system, "UTF-8")):
                    self.assertEqual(vc.pick_language(argv, environ), expected)

    def test_unusable_system_locale_falls_back_on_english(self):
        with mock.patch.object(vc.locale, "getlocale", side_effect=ValueError("unknown locale")):
            self.assertEqual(vc.pick_language([], {}), "en")

    def test_system_language_is_used_without_the_option(self):
        os.environ.pop("LANGUAGE", None)
        os.environ.pop("LC_ALL", None)
        os.environ.pop("LC_MESSAGES", None)
        os.environ["LANG"] = "fr_FR.UTF-8"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            vc.main([])
        self.assertIn("Vérification de Claude", out.getvalue())

    def test_the_whole_report_works_in_every_language(self):
        self.patch("MAC", True)
        self.write(".claude/settings.json", {"sandbox": {"enabled": True, "excludedCommands": ["x"]},
                                             "permissions": {"defaultMode": "plan", "allow": ["Bash"]}})
        self.projects("app", "other")
        self.write("other/.claude/settings.json", "{ broken")
        self.write("Library/Application Support/Claude/umber-finch.json", {})
        self.write("Library/Logs/Claude/main.log", "[umber-finch] worker forked\n")
        for code in vc.MESSAGES:
            with self.subTest(language=code):
                status, out, err = self.check(lang=code)
                self.assertEqual((status, err), (1, ""))
                self.assertIn(vc.MESSAGES[code]["header"], out)
                self.assertIn(vc.MESSAGES[code]["broken_title"], out)
                self.assertIn(vc.MESSAGES[code]["summary"].split("{")[0], out)


if __name__ == "__main__":
    unittest.main()
