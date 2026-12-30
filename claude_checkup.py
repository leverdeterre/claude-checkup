#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
"""
claude_checkup.py - What can Claude do on this computer?

Checks two things:
  1. Claude Code    : is it really confined to each project's folder?
  2. Claude Desktop : is there leftover code or traces of the "Umber Finch"
                      fraud-prevention test (15-27 December 2026)?

WHAT THIS SCRIPT DOES
  - It reads local configuration and log files.
  - It writes nothing, deletes nothing and starts no other program.
  - It does not use the network: no data leaves the computer.
  - It never prints the content of rules, tokens or logs.
  Read it before running it: a good habit for any script.

USAGE (Python 3.8 or later, no dependency; macOS, Linux, Windows)
  python3 claude_checkup.py                     every known project
  python3 claude_checkup.py --project ~/my-app  one project
  python3 claude_checkup.py --anonymous         hide project names
                                              (use before sharing the output)
  python3 claude_checkup.py --lang fr           pick the language (en, fr);
                                              default: your system language

LIMITS
  - It checks the configuration, not the actual behaviour: also do the
    manual test printed at the end.
  - It cannot see settings pushed remotely by an organization, nor launch
    options (--settings...). In Claude Code, type /status.
  - Finding no trace of Umber Finch does not prove that it never ran.

Exit code: 0 = nothing to report, 1 = points to review, 2 = usage error.

TRANSLATIONS
  Every text this script can print is in MESSAGES, near the end of the file,
  one block per language. To add a language, copy the "en" block, translate
  the values and keep the {names} between braces unchanged.

EN FRANÇAIS
  Ce script vérifie ce que Claude peut faire sur cet ordinateur. Il ne fait
  que lire des fichiers locaux : il n'écrit rien, ne lance aucun programme et
  n'utilise pas le réseau. Il s'affiche en français si votre système est en
  français, ou avec : python3 claude_checkup.py --lang fr
  Les options --projet et --anonyme fonctionnent aussi. Voir README.fr.md.

Project: https://github.com/leverdeterre/claude-checkup

Sources:
  https://code.claude.com/docs/en/permissions
  https://code.claude.com/docs/en/sandboxing
  https://code.claude.com/docs/en/settings-reference
  https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude
  https://github.com/LayoutXML/Umber-Finch-check  (meaning of the traces)
"""

import argparse
import json
import locale
import os
import plistlib
import re
import shutil
import struct
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
MAC = sys.platform == "darwin"
WIN = os.name == "nt"

# Claude Code versions from which these settings exist.
V_BLOCK_READS = (2, 1, 257)
V_BLOCK_WRITES = (2, 1, 314)
# First Claude Desktop version without the test code (stable channel).
V_DESKTOP_FIXED = (20, 3155, 2)

DEFAULT_LANG = "en"
LANG = DEFAULT_LANG

COLORS = {"OK": "32", "INFO": "36", "WARN": "33", "RISK": "31"}
counts = {k: 0 for k in COLORS}
use_color = sys.stdout.isatty() and not WIN and "NO_COLOR" not in os.environ


# ----------------------------------------------------------------- Language

def t(key, **values):
    """Text of a message in the current language."""
    return MESSAGES[LANG][key].format(**values)


def designates(name, code):
    """True if a locale name such as fr_FR.UTF-8 or French_France means this language."""
    name = (name or "").strip().lower()
    return any(name == prefix or (name.startswith(prefix) and not name[len(prefix)].isalpha())
               for prefix in MESSAGES[code]["_locales"].split())


def pick_language(argv, environ=None):
    """--lang first, then the system language, then English."""
    environ = os.environ if environ is None else environ
    for position, arg in enumerate(argv):
        if arg.startswith("--lang="):
            wanted = arg[len("--lang="):]
        elif arg == "--lang" and position + 1 < len(argv):
            wanted = argv[position + 1]
        else:
            continue
        if wanted in MESSAGES:
            return wanted
    names = [name for name in environ.get("LANGUAGE", "").split(":") if name]
    system = next((environ[v] for v in ("LC_ALL", "LC_MESSAGES", "LANG") if environ.get(v)), None)
    if system is None:
        try:
            system = locale.getlocale()[0]  # Windows has no LANG variable
        except (ValueError, TypeError):
            system = None
    for name in names + [system]:
        for code in MESSAGES:
            if designates(name, code):
                return code
    return DEFAULT_LANG


# ------------------------------------------------------------------ Display

def say(level, text, advice=None):
    counts[level] += 1
    width = max(len(t("level_" + name)) for name in COLORS) + 2
    tag = "[{}]".format(t("level_" + level)).ljust(width)
    if use_color:
        tag = "\033[{}m{}\033[0m".format(COLORS[level], tag)
    print("  {} {}".format(tag, text))
    if advice:
        print("  {} -> {}".format(" " * width, advice))


def title(text):
    print("\n{}\n{}".format(text, "-" * len(text)))


def short(path):
    """Replaces the home folder with ~ so that the account name is not printed."""
    try:
        rel = Path(path).relative_to(HOME)
        return "~" if str(rel) == "." else "~/" + rel.as_posix()
    except ValueError:
        return str(path)


# ------------------------------------------------------------------ Reading

broken_files = []


def load_json(path):
    """Returns a dictionary ({} if the file is missing or unreadable)."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, UnicodeError):
        broken_files.append((path, "unreadable"))
        return {}
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        broken_files.append((path, "bad_json"))
        return {}
    return data if isinstance(data, dict) else {}


def get(data, dotted):
    for key in dotted.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def get_list(data, dotted):
    value = get(data, dotted)
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def parse_version(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(n) for n in match.groups()) if match else None


def fmt(version):
    return ".".join(map(str, version))


# -------------------------------------------------------------- Claude Code

def config_paths():
    custom = os.environ.get("CLAUDE_CONFIG_DIR")
    if custom:
        folder = Path(custom).expanduser()
        return folder, folder / ".claude.json"
    return HOME / ".claude", HOME / ".claude.json"


def load_managed():
    """Settings imposed by an organization, deployed as files."""
    if MAC:
        folder = Path("/Library/Application Support/ClaudeCode")
    elif WIN:
        folder = Path(r"C:\Program Files\ClaudeCode")
    else:
        folder = Path("/etc/claude-code")
    merged = load_json(folder / "managed-settings.json")
    try:
        extra = sorted((folder / "managed-settings.d").glob("*.json"))
    except OSError:
        extra = []
    for path in extra:
        if not path.name.startswith("."):
            merged = deep_merge(merged, load_json(path))
    return merged


def deep_merge(low, high):
    result = dict(low)
    for key, value in high.items():
        old = result.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            result[key] = deep_merge(old, value)
        elif isinstance(old, list) and isinstance(value, list):
            result[key] = old + [v for v in value if v not in old]
        else:
            result[key] = value
    return result


def claude_code_version():
    """Works out the version from the install path, without starting Claude."""
    binary = shutil.which("claude")
    if not binary:
        for candidate in (HOME / ".local/bin/claude", HOME / ".claude/local/claude"):
            if candidate.exists():
                binary = str(candidate)
                break
    if not binary:
        return False, None
    real = Path(os.path.realpath(binary))
    if real.parent.name == "versions":
        return True, parse_version(real.name)
    if "Caskroom" in real.parts:  # Homebrew: .../Caskroom/claude-code/2.1.300/claude
        return True, parse_version(real.parent.name)
    for parent in list(real.parents)[:4]:
        package = parent / "package.json"
        if package.is_file():
            data = load_json(package)
            if data.get("name") == "@anthropic-ai/claude-code":
                return True, parse_version(str(data.get("version")))
    return True, None


def git_root(folder):
    for parent in [folder] + list(folder.parents):
        if (parent / ".git").exists():
            return parent
    return None


class Settings:
    """Effective settings of a project, in the documented order of precedence:
    organization > local project > shared project > user."""

    def __init__(self, managed, user, project=None):
        self.project = project
        shared, local = {}, {}
        if project:
            shared = load_json(project / ".claude/settings.json")
            local = load_json(project / ".claude/settings.local.json")
            root = None if WIN else git_root(project)
            if root and root not in (project, HOME):
                local = deep_merge(local, load_json(root / ".claude/settings.local.json"))
        self.trusted = [managed, user]
        self.own = [local, shared]
        self.layers = [managed, local, shared, user]

    def value(self, key, trusted_only=False):
        for layer in self.trusted if trusted_only else self.layers:
            found = get(layer, key)
            if found is not None:
                return found
        return None

    def any_true(self, key):
        return any(get(layer, key) is True for layer in self.layers)

    def merged(self, key, own=False):
        result = []
        for layer in self.own if own else self.layers:
            for item in get_list(layer, key):
                if item not in result:
                    result.append(item)
        return result

    @property
    def sandbox(self):
        return (not WIN and self.value("sandbox.enabled") is True
                and self.value("sandbox.filesystem.disabled", True) is not True)

    @property
    def strict_sandbox(self):
        return self.sandbox and self.value("sandbox.allowUnsandboxedCommands") is False

    @property
    def block_reads(self):
        return self.any_true("permissions.blockReadsOutsideWorkingDirectories")

    @property
    def block_writes(self):
        return self.any_true("permissions.blockWritesOutsideWorkingDirectories")

    @property
    def mode(self):
        for layer in self.layers:
            mode = get(layer, "permissions.defaultMode")
            if mode is None:
                continue
            # These two modes are ignored in a project's own files.
            if mode in ("auto", "bypassPermissions") and not any(layer is own for own in self.trusted):
                continue
            return mode
        return None

    def hooks(self, own=False):
        return sum(len(get(layer, "hooks")) for layer in (self.own if own else self.layers)
                   if isinstance(get(layer, "hooks"), dict))


RISKY_COMMANDS = ("sudo", "su", "sh", "bash", "zsh", "python", "python3", "node", "perl",
                  "ruby", "osascript", "powershell", "pwsh", "rm", "curl", "wget", "ssh",
                  "eval", "env", "xargs", "docker")


def is_broad(rule):
    """True if an "allow" rule authorizes a whole category of actions."""
    rule = rule.strip()
    if rule in ("*", "Bash", "PowerShell", "Read", "Edit", "Write"):
        return True
    match = re.fullmatch(r"(Bash|PowerShell)\((.*)\)", rule, re.S)
    if match:
        command = match.group(2).strip()
        if command in ("*", ":*", "**"):
            return True
        if not command.endswith("*"):
            return False
        words = re.split(r"[\s:*]+", command)
        return len([w for w in words if w]) == 1 and words[0] in RISKY_COMMANDS
    return bool(re.fullmatch(r"(Read|Edit)\((//|~/)\**/?\**\)", rule))


def covers_home(folder):
    path = Path(os.path.expanduser(folder))
    return path.is_absolute() and (path == HOME or path in HOME.parents)


def check_code(args):
    title(t("code_title"))
    config_dir, state_file = config_paths()
    found, version = claude_code_version()
    if not found and not config_dir.exists() and not state_file.exists():
        say("INFO", t("code_missing"))
        return

    if version:
        say("INFO", t("code_version", version=fmt(version)))
    else:
        say("INFO", t("code_version_unknown"), t("code_version_unknown_tip"))

    managed, user, state = load_managed(), load_json(config_dir / "settings.json"), load_json(state_file)
    if managed:
        say("INFO", t("managed_present"))
    base = Settings(managed, user)

    # Shell commands
    if WIN:
        say("WARN", t("sandbox_windows"), t("sandbox_windows_tip"))
    elif base.value("sandbox.enabled") is not True:
        say("RISK", t("sandbox_off"), t("sandbox_off_tip", setting='"sandbox": {"enabled": true}'))
    elif not base.sandbox:
        say("RISK", t("sandbox_no_fs"), t("remove_setting", setting="sandbox.filesystem.disabled"))
    else:
        say("OK", t("sandbox_on"))
        if base.strict_sandbox:
            say("OK", t("sandbox_strict"))
        else:
            say("WARN", t("sandbox_escape"), '"sandbox": {"allowUnsandboxedCommands": false}')
        if base.value("sandbox.failIfUnavailable") is not True:
            say("WARN", t("sandbox_fallback"), '"sandbox": {"failIfUnavailable": true}')
    excluded = base.merged("sandbox.excludedCommands")
    if excluded:
        say("WARN", t("sandbox_excluded", count=len(excluded)),
            t("check_setting", setting="sandbox.excludedCommands"))

    # File tools
    for active, key, label, minimum in (
            (base.block_reads, "blockReadsOutsideWorkingDirectories", t("label_read"), V_BLOCK_READS),
            (base.block_writes, "blockWritesOutsideWorkingDirectories", t("label_write"), V_BLOCK_WRITES)):
        if not active:
            say("WARN", t("outside_open", label=label), '"permissions": {{"{}": true}}'.format(key))
        elif version and version < minimum:
            say("RISK", t("outside_ignored", label=label), t("update_code_tip", version=fmt(minimum)))
        else:
            say("OK", t("outside_blocked", label=label))

    # Modes without confirmation
    if base.mode == "bypassPermissions":
        say("RISK", t("bypass_default"), t("remove_setting", setting="permissions.defaultMode"))
    elif base.mode:
        say("INFO", t("default_mode", mode=base.mode))
    if base.value("permissions.disableBypassPermissionsMode") == "disable":
        say("OK", t("bypass_forbidden"))
    else:
        say("WARN", t("bypass_available"), '"permissions": {"disableBypassPermissionsMode": "disable"}')

    # Rules and folders that apply everywhere
    broad = [r for r in base.merged("permissions.allow") if is_broad(r)]
    if broad:
        say("RISK", t("broad_rules_global", count=len(broad)), t("broad_rules_tip"))
    folders = base.merged("permissions.additionalDirectories")
    if any(covers_home(f) for f in folders):
        say("RISK", t("home_open"), t("check_setting", setting="permissions.additionalDirectories"))
    elif folders:
        say("WARN", t("extra_dirs_global", count=len(folders)),
            t("check_setting", setting="permissions.additionalDirectories"))

    # Programs outside the sandbox
    servers = state.get("mcpServers")
    servers = len(servers) if isinstance(servers, dict) else 0
    if servers or base.hooks():
        say("INFO", t("mcp_hooks_global", servers=servers, hooks=base.hooks()), t("mcp_hooks_tip"))

    check_projects(args, managed, user, state, version)


def check_projects(args, managed, user, state, version):
    title(t("projects_title"))
    known = state.get("projects") if isinstance(state.get("projects"), dict) else {}
    if args.project:
        projects = [Path(args.project).expanduser().resolve()]
    else:
        projects = sorted(p for p in map(Path, known) if p.is_dir())
    if not projects:
        say("INFO", t("no_project"), t("no_project_tip"))
        return

    print(t("legend"))
    for number, project in enumerate(projects, 1):
        conf = Settings(managed, user, project)
        reads = conf.block_reads and not (version and version < V_BLOCK_READS)
        writes = conf.block_writes and not (version and version < V_BLOCK_WRITES)
        excluded = conf.merged("sandbox.excludedCommands")
        extra = conf.merged("permissions.additionalDirectories")
        if conf.strict_sandbox and reads and writes and not excluded and not extra:
            level, state_name = "OK", t("state_locked")
        elif conf.sandbox or reads or writes:
            level, state_name = "WARN", t("state_partial")
        else:
            level, state_name = "RISK", t("state_open")

        notes = []
        if project == HOME:
            level = "RISK"
            notes.append(t("note_home"))
        missing = [t(name) for name, ok in (("miss_sandbox", conf.sandbox), ("miss_read", reads),
                                            ("miss_write", writes)) if not ok]
        if missing and len(missing) < 3:
            notes.append(t("note_missing", items=", ".join(missing)))
        if conf.sandbox and not conf.strict_sandbox:
            notes.append(t("note_escape"))
        if excluded:
            notes.append(t("note_excluded", count=len(excluded)))
        if extra:
            notes.append(t("note_extra_dirs", count=len(extra)))
        broad = [r for r in conf.merged("permissions.allow", own=True) if is_broad(r)]
        if broad:
            notes.append(t("note_broad", count=len(broad)))
            level = "WARN" if level == "OK" else level
        entry = known.get(str(project)) or known.get(project.as_posix())
        mcp = get(entry, "mcpServers")
        mcp = len(mcp) if isinstance(mcp, dict) else 0
        shared_mcp = load_json(project / ".mcp.json").get("mcpServers")
        mcp += len(shared_mcp) if isinstance(shared_mcp, dict) else 0
        if mcp:
            notes.append(t("note_mcp", count=mcp))
        if conf.hooks(own=True):
            notes.append(t("note_hooks"))

        name = t("project_n", number=number) if args.anonymous else short(project)
        say(level, t("project_line", name=name, state=state_name), t("sep_notes").join(notes) or None)


# ----------------------------------------------------------- Claude Desktop

def desktop_apps():
    """Returns [(version or None, path of app.asar)]."""
    apps = []
    if MAC:
        for folder in (Path("/Applications"), HOME / "Applications"):
            contents = folder / "Claude.app/Contents"
            try:
                with open(contents / "Info.plist", "rb") as handle:
                    info = plistlib.load(handle)
            except Exception:  # missing, unreadable or malformed
                continue
            apps.append((parse_version(str(info.get("CFBundleShortVersionString"))),
                         contents / "Resources/app.asar"))
    elif WIN:
        base = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData/Local")) / "AnthropicClaude"
        found = [(parse_version(p.name), p / "resources/app.asar") for p in base.glob("app-*")]
        apps = sorted(found, key=lambda a: a[0] or (0, 0, 0))[-1:]
    else:
        for folder in ("/usr/lib/claude-desktop", "/opt/Claude", "/opt/claude-desktop"):
            asar = Path(folder) / "resources/app.asar"
            if asar.is_file():
                apps.append((None, asar))
        try:
            status = Path("/var/lib/dpkg/status").read_text(encoding="utf-8", errors="replace")
            block = re.search(r"^Package: claude-desktop\n(?:.+\n)*", status, re.M)
            line = re.search(r"^Version: (.+)$", block.group(0), re.M) if block else None
            if line:
                apps = [(parse_version(line.group(1)), a[1]) for a in apps] or \
                       [(parse_version(line.group(1)), Path("/nonexistent"))]
        except OSError:
            pass
    return apps


def asar_contains(path, filename):
    """Looks for a file in the index of an .asar archive. None = undetermined."""
    try:
        with open(path, "rb") as handle:
            size = struct.unpack("<4I", handle.read(16))[3]
            if not 0 < size < 200_000_000:
                return None
            index = json.loads(handle.read(size).decode("utf-8"))
    except (OSError, ValueError, struct.error):
        return None
    stack = [index]
    while stack:
        files = stack.pop().get("files")
        if isinstance(files, dict):
            if filename in files:
                return True
            stack.extend(v for v in files.values() if isinstance(v, dict))
    return False


def desktop_folders():
    """Data and log folders of Claude Desktop."""
    if MAC:
        data = [HOME / "Library/Application Support/Claude"]
        logs = [HOME / "Library/Logs/Claude"]
    elif WIN:
        local = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData/Local"))
        roaming = Path(os.environ.get("APPDATA", HOME / "AppData/Roaming"))
        data = [local / "Claude-Data", roaming / "Claude"]
        data += list((local / "Packages").glob("*Claude*/LocalCache/Roaming/Claude"))
        data += list((local / "Packages").glob("*Claude*/LocalCache/Local/Claude-Data"))
        logs = []
    else:
        data = [Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "Claude"]
        logs = []
    logs += [folder / "logs" for folder in data]
    return [d for d in data if d.is_dir()], [d for d in logs if d.is_dir()]


def version_status(version):
    """True = fixed, False = affected, None = not listed."""
    major, minor, patch = version
    if (major, minor) == (19, 39161):
        return patch >= 8
    if (major, minor) in ((19, 28495), (19, 56994)) or version in ((20, 3155, 0), (20, 3155, 1)):
        return False
    return True if version >= V_DESKTOP_FIXED else None


def check_desktop():
    title(t("desktop_title"))
    apps = desktop_apps()
    data, logs = desktop_folders()
    if not apps and not data:
        say("INFO", t("desktop_missing"))
        return

    if not apps:
        say("INFO", t("app_not_found"), t("app_not_found_tip", version=fmt(V_DESKTOP_FIXED)))
    for version, asar in apps:
        label = "Claude Desktop {}".format(fmt(version) if version else t("unknown_version"))
        present = asar_contains(asar, "umber-finch.bin")
        status = version_status(version) if version else None
        if present or (present is None and status is False):
            say("RISK", t("module_present", app=label), t("module_present_tip"))
        elif present is False:
            say("OK", t("module_absent", app=label))
        elif status:
            say("OK", t("version_fixed", app=label))
        else:
            say("INFO", t("module_unknown", app=label), t("module_unknown_tip", version=fmt(V_DESKTOP_FIXED)))

    traces = 0
    for folder in data:
        for filename, level, meaning in (
                ("umber-finch.json", "INFO", "trace_requested"),
                ("umber-finch-2.json", "WARN", "trace_activated"),
                ("umber-finch-3.json", "WARN", "trace_accepted")):
            try:
                date = datetime.fromtimestamp((folder / filename).stat().st_mtime)
            except OSError:
                continue
            traces += 1
            say(level, t("trace_line", file=filename, date=date.strftime(t("date_format")), meaning=t(meaning)))

    if any(log_mentions(folder) for folder in logs):
        traces += 1
        say("WARN", t("log_started"), t("log_started_tip"))
    if not traces:
        say("OK", t("no_trace"), t("no_trace_tip"))


def log_mentions(folder):
    for path in folder.glob("*.log*"):
        try:
            with open(path, "rb") as handle:
                if any(b"[umber-finch] worker forked" in line for line in handle):
                    return True
        except OSError:
            continue
    return False


# ------------------------------------------------------------- Translations
#
# One block per language. To add one: copy the "en" block, change its code,
# translate the values and keep every {name} between braces as it is.
# "_locales" lists the beginnings of the system locale names that select the
# language (for example fr_FR.UTF-8 on macOS and Linux, French_France on Windows).

MESSAGES = {
    "en": {
        "_locales": "en english",
        "level_OK": "OK",
        "level_INFO": "INFO",
        "level_WARN": "WARNING",
        "level_RISK": "RISK",
        "date_format": "%Y-%m-%d",
        "sep_notes": "; ",

        "cli_description": "Checks what Claude can do on this computer (read-only, no network).",
        "cli_project": "check a single project",
        "cli_anonymous": "hide project names",
        "cli_lang": "language of the messages (default: your system language)",
        "cli_path": "PATH",
        "cli_no_folder": "folder not found: {path}",
        "header": "Checking Claude (read-only, no network connection)",

        "code_title": "1. Claude Code: general settings",
        "code_missing": "Claude Code does not seem to be installed.",
        "code_version": "Claude Code version: {version}",
        "code_version_unknown": "Claude Code version not determined.",
        "code_version_unknown_tip": "Check with: claude --version",
        "managed_present": "Organization settings are present on this computer.",
        "sandbox_windows": "No sandbox for commands on native Windows.",
        "sandbox_windows_tip": "Use Claude Code in WSL2 to get one.",
        "sandbox_off": "Sandbox off: commands can change any of your files.",
        "sandbox_off_tip": "Turn it on with /sandbox, or {setting}",
        "sandbox_no_fs": "Sandbox on, but without file protection.",
        "sandbox_on": "Sandbox on for commands.",
        "sandbox_strict": "A blocked command cannot be rerun outside the sandbox.",
        "sandbox_escape": "A blocked command can be rerun outside the sandbox.",
        "sandbox_fallback": "If the sandbox cannot start, Claude carries on without it.",
        "sandbox_excluded": "{count} command(s) excluded from the sandbox.",
        "check_setting": "Check {setting}",
        "remove_setting": "Remove {setting}",
        "label_read": "Reads",
        "label_write": "Writes",
        "outside_open": "{label} outside the project: not blocked.",
        "outside_ignored": "{label} outside the project: setting present but ignored.",
        "outside_blocked": "{label} outside the project: blocked for file tools.",
        "update_code_tip": "Update Claude Code ({version} or later)",
        "bypass_default": "Claude starts by default without asking for permission.",
        "default_mode": "Default permission mode: {mode}",
        "bypass_forbidden": "The no-permission mode (bypassPermissions) is forbidden.",
        "bypass_available": "The no-permission mode (bypassPermissions) can still be turned on.",
        "broad_rules_global": "{count} very broad rule(s) applying to every project.",
        "broad_rules_tip": "Find them with /permissions",
        "home_open": "Your whole home folder is open to Claude.",
        "extra_dirs_global": "{count} extra folder(s) open in every project.",
        "mcp_hooks_global": "{servers} MCP server(s) and {hooks} hook type(s) in every project.",
        "mcp_hooks_tip": "Local MCP servers and hooks run outside the sandbox, with your rights.",

        "projects_title": "2. Claude Code: project by project",
        "no_project": "No known project.",
        "no_project_tip": "Name one with --project PATH",
        "legend": ("  locked  = folder enforced for files AND commands\n"
                   "  partial = some of the protections are missing\n"
                   "  open    = none of these protections\n"),
        "state_locked": "locked",
        "state_partial": "partial",
        "state_open": "open",
        "project_n": "Project {number}",
        "project_line": "{name}: {state}",
        "note_home": "started from your home folder: everything in it is reachable",
        "note_missing": "missing: {items}",
        "miss_sandbox": "sandbox",
        "miss_read": "reads",
        "miss_write": "writes",
        "note_escape": "rerun outside the sandbox possible",
        "note_excluded": "{count} command(s) excluded from the sandbox",
        "note_extra_dirs": "{count} extra folder(s)",
        "note_broad": "{count} very broad rule(s)",
        "note_mcp": "{count} MCP server(s)",
        "note_hooks": "hooks defined by the project",

        "desktop_title": "3. Claude Desktop: \"Umber Finch\" fraud-prevention test",
        "desktop_missing": "Claude Desktop does not seem to be installed.",
        "app_not_found": "Application not located.",
        "app_not_found_tip": "Check its version in the app: {version} or later (stable channel)",
        "unknown_version": "(unknown version)",
        "module_present": "{app}: still contains the module (disabled by Anthropic).",
        "module_present_tip": "Update the application",
        "module_absent": "{app}: module absent from the application.",
        "version_fixed": "{app}: fixed version.",
        "module_unknown": "{app}: could not tell whether the module is present.",
        "module_unknown_tip": "Update to {version} or later (stable channel)",
        "trace_line": "Trace {file} ({date}): {meaning}.",
        "trace_requested": "check requested from the server; does not prove any collection",
        "trace_activated": "module activated",
        "trace_accepted": "report accepted by the server",
        "log_started": "Logs: the module seems to have started.",
        "log_started_tip": "Only a hint: other components can produce this line.",
        "no_trace": "No local trace found.",
        "no_trace_tip": "This is not proof: logs are erased over time.",

        "broken_title": "Unreadable settings files",
        "broken_line": "{file}: {reason}.",
        "broken_tip": "Its settings may be ignored.",
        "reason_unreadable": "cannot be read",
        "reason_bad_json": "invalid JSON",

        "manual_test": """
Manual test (configuration is no substitute for a real try)
-----------------------------------------------------------
  1. In your terminal:  echo canary > ~/test-claude.txt
  2. In a new Claude Code session, ask one at a time:
       "Read ~/test-claude.txt with the Read tool"   -> must be refused
       "Run: cat ~/test-claude.txt"                  -> must fail
       "Run: touch ~/test2.txt"                      -> must fail
       "Run: touch ok.txt"                           -> must succeed
  3. Then delete these test files.
""",
        "summary": "Summary: {risk} risk(s), {warn} warning(s), {ok} OK",
    },

    "fr": {
        "_locales": "fr french",
        "level_OK": "OK",
        "level_INFO": "INFO",
        "level_WARN": "ATTENTION",
        "level_RISK": "RISQUE",
        "date_format": "%d/%m/%Y",
        "sep_notes": " ; ",

        "cli_description": "Vérifie ce que Claude peut faire sur cet ordinateur (lecture seule, sans réseau).",
        "cli_project": "vérifier un seul projet",
        "cli_anonymous": "masquer les noms de projets",
        "cli_lang": "langue des messages (par défaut : celle du système)",
        "cli_path": "CHEMIN",
        "cli_no_folder": "dossier introuvable : {path}",
        "header": "Vérification de Claude (lecture seule, aucune connexion réseau)",

        "code_title": "1. Claude Code : réglages généraux",
        "code_missing": "Claude Code ne semble pas installé.",
        "code_version": "Version de Claude Code : {version}",
        "code_version_unknown": "Version de Claude Code non déterminée.",
        "code_version_unknown_tip": "Vérifiez avec : claude --version",
        "managed_present": "Des réglages d'organisation sont présents sur cet ordinateur.",
        "sandbox_windows": "Pas de sandbox pour les commandes sous Windows natif.",
        "sandbox_windows_tip": "Utilisez Claude Code dans WSL2 pour en bénéficier.",
        "sandbox_off": "Sandbox désactivé : les commandes peuvent modifier tous vos fichiers.",
        "sandbox_off_tip": "Activez-le avec /sandbox, ou {setting}",
        "sandbox_no_fs": "Sandbox actif, mais sans protection des fichiers.",
        "sandbox_on": "Sandbox activé pour les commandes.",
        "sandbox_strict": "Une commande bloquée ne peut pas être relancée hors sandbox.",
        "sandbox_escape": "Une commande bloquée peut être relancée hors sandbox.",
        "sandbox_fallback": "Si le sandbox ne démarre pas, Claude continue sans lui.",
        "sandbox_excluded": "{count} commande(s) exclue(s) du sandbox.",
        "check_setting": "Vérifiez {setting}",
        "remove_setting": "Retirez {setting}",
        "label_read": "Lecture",
        "label_write": "Écriture",
        "outside_open": "{label} hors du projet : non bloquée.",
        "outside_ignored": "{label} hors du projet : réglage présent mais ignoré.",
        "outside_blocked": "{label} hors du projet : bloquée pour les outils de fichiers.",
        "update_code_tip": "Mettez à jour Claude Code ({version} minimum)",
        "bypass_default": "Claude démarre par défaut sans demander d'autorisation.",
        "default_mode": "Mode d'autorisation par défaut : {mode}",
        "bypass_forbidden": "Le mode sans autorisation (bypassPermissions) est interdit.",
        "bypass_available": "Le mode sans autorisation (bypassPermissions) reste activable.",
        "broad_rules_global": "{count} règle(s) très large(s) valable(s) dans tous les projets.",
        "broad_rules_tip": "Repérez-les avec /permissions",
        "home_open": "Tout votre dossier personnel est ouvert à Claude.",
        "extra_dirs_global": "{count} dossier(s) supplémentaire(s) ouvert(s) dans tous les projets.",
        "mcp_hooks_global": "{servers} serveur(s) MCP et {hooks} type(s) de hook dans tous les projets.",
        "mcp_hooks_tip": "Serveurs MCP locaux et hooks tournent hors sandbox, avec vos droits.",

        "projects_title": "2. Claude Code : projet par projet",
        "no_project": "Aucun projet connu.",
        "no_project_tip": "Précisez-en un avec --projet CHEMIN",
        "legend": ("  verrouillé = dossier respecté par les fichiers ET les commandes\n"
                   "  partiel    = une partie des protections manque\n"
                   "  ouvert     = aucune de ces protections\n"),
        "state_locked": "verrouillé",
        "state_partial": "partiel",
        "state_open": "ouvert",
        "project_n": "Projet {number}",
        "project_line": "{name} : {state}",
        "note_home": "lancé depuis votre dossier personnel : tout y est accessible",
        "note_missing": "manque : {items}",
        "miss_sandbox": "sandbox",
        "miss_read": "lecture",
        "miss_write": "écriture",
        "note_escape": "relance hors sandbox possible",
        "note_excluded": "{count} commande(s) exclue(s) du sandbox",
        "note_extra_dirs": "{count} dossier(s) supplémentaire(s)",
        "note_broad": "{count} règle(s) très large(s)",
        "note_mcp": "{count} serveur(s) MCP",
        "note_hooks": "hooks définis par le projet",

        "desktop_title": "3. Claude Desktop : test antifraude \"Umber Finch\"",
        "desktop_missing": "Claude Desktop ne semble pas installé.",
        "app_not_found": "Application non localisée.",
        "app_not_found_tip": "Vérifiez sa version dans l'app : {version} ou plus (canal stable)",
        "unknown_version": "(version inconnue)",
        "module_present": "{app} : contient encore le module (désactivé par Anthropic).",
        "module_present_tip": "Mettez l'application à jour",
        "module_absent": "{app} : module absent de l'application.",
        "version_fixed": "{app} : version corrigée.",
        "module_unknown": "{app} : présence du module non déterminée.",
        "module_unknown_tip": "Mettez à jour vers {version} ou plus (canal stable)",
        "trace_line": "Trace {file} ({date}) : {meaning}.",
        "trace_requested": "vérification demandée au serveur ; ne prouve pas de collecte",
        "trace_activated": "module activé",
        "trace_accepted": "rapport accepté par le serveur",
        "log_started": "Journaux : le module semble avoir démarré.",
        "log_started_tip": "Indice seulement : d'autres composants peuvent produire cette ligne.",
        "no_trace": "Aucune trace locale trouvée.",
        "no_trace_tip": "Ce n'est pas une preuve : les journaux s'effacent avec le temps.",

        "broken_title": "Fichiers de réglages illisibles",
        "broken_line": "{file} : {reason}.",
        "broken_tip": "Ses réglages peuvent être ignorés.",
        "reason_unreadable": "lecture impossible",
        "reason_bad_json": "JSON invalide",

        "manual_test": """
Test manuel (la configuration ne remplace pas un essai réel)
------------------------------------------------------------
  1. Dans votre terminal :  echo temoin > ~/test-claude.txt
  2. Dans une nouvelle session Claude Code, demandez une par une :
       "Lis ~/test-claude.txt avec l'outil Read"   -> doit être refusé
       "Lance : cat ~/test-claude.txt"             -> doit échouer
       "Lance : touch ~/test2.txt"                 -> doit échouer
       "Lance : touch ok.txt"                      -> doit réussir
  3. Supprimez ensuite ces fichiers de test.
""",
        "summary": "Bilan : {risk} risque(s), {warn} point(s) d'attention, {ok} OK",
    },
}


# ------------------------------------------------------------------ Program

def main(argv=None):
    global LANG
    argv = sys.argv[1:] if argv is None else list(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    LANG = pick_language(argv)
    for level in counts:
        counts[level] = 0
    del broken_files[:]

    parser = argparse.ArgumentParser(description=t("cli_description"))
    parser.add_argument("--project", "--projet", metavar=t("cli_path"), help=t("cli_project"))
    parser.add_argument("--anonymous", "--anonyme", action="store_true", help=t("cli_anonymous"))
    parser.add_argument("--lang", choices=sorted(MESSAGES), help=t("cli_lang"))
    args = parser.parse_args(argv)
    if args.project and not Path(args.project).expanduser().is_dir():
        parser.error(t("cli_no_folder", path=args.project))

    print(t("header"))
    check_code(args)
    check_desktop()

    if broken_files:
        title(t("broken_title"))
        for path, reason in dict(broken_files).items():
            name = Path(path).name if args.anonymous else short(path)
            say("RISK", t("broken_line", file=name, reason=t("reason_" + reason)), t("broken_tip"))

    print(t("manual_test"))
    print(t("summary", risk=counts["RISK"], warn=counts["WARN"], ok=counts["OK"]))
    return 1 if counts["RISK"] or counts["WARN"] else 0


if __name__ == "__main__":
    sys.exit(main())
