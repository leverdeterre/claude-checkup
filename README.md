# claude-checkup

**What can Claude do on this computer?**

English · [Français](README.fr.md) · [Web page](https://leverdeterre.github.io/claude-checkup/)

[![Tests](https://github.com/leverdeterre/claude-checkup/actions/workflows/tests.yml/badge.svg)](https://github.com/leverdeterre/claude-checkup/actions/workflows/tests.yml)

`claude_checkup.py` is a small script you can read before you run it. It checks two things:

1. **Claude Code**: is it really confined to each project's folder?
2. **Claude Desktop**: is there leftover code, or traces, of the "Umber Finch" fraud-prevention test (15 to 27 December 2026)?

It reads local configuration files and prints a report. It does nothing else.

## Run it

```sh
curl -fsSLO https://raw.githubusercontent.com/leverdeterre/claude-checkup/main/claude_checkup.py
less claude_checkup.py        # read it first: one file, standard library only
python3 claude_checkup.py
```

Python 3.8 or later, on macOS, Linux and Windows (there, type `python` instead of `python3`). There is nothing to install.

| Option | Effect |
| --- | --- |
| `--project PATH` | Check a single project instead of every project Claude Code knows. |
| `--anonymous` | Replace project names with numbers. Use it before you share the report. |
| `--lang en`, `--lang fr` | Choose the language. By default the script follows your system. |

The exit code is `0` when there is nothing to report, `1` when there is at least one warning or risk, and `2` for a usage error.

## What the script allows itself

- **It only reads.** Local configuration and log files, nothing else. It writes nothing and deletes nothing.
- **It stays offline.** It opens no connection: nothing leaves your computer.
- **It starts nothing.** No other program is launched, not even Claude.
- **It shows no content.** It reports counts and states, never the content of your rules, tokens or logs.
- **It needs nothing.** One file, standard library only.

You do not have to take this on trust. The file is short enough to read, and the [tests](tests/test_claude_checkup.py) fail if the script imports anything outside a short list of harmless standard modules, opens a file for writing, changes anything in a test home folder, or prints the content of a rule, a token or a log.

## Example

This is the report for a made-up home folder with three projects. `python3 website/build.py --sample en` prints it again.

```text
Checking Claude (read-only, no network connection)

1. Claude Code: general settings
--------------------------------
  [INFO]    Claude Code version: 2.1.326
  [OK]      Sandbox on for commands.
  [WARNING] A blocked command can be rerun outside the sandbox.
            -> "sandbox": {"allowUnsandboxedCommands": false}
  [WARNING] If the sandbox cannot start, Claude carries on without it.
            -> "sandbox": {"failIfUnavailable": true}
  [WARNING] Reads outside the project: not blocked.
            -> "permissions": {"blockReadsOutsideWorkingDirectories": true}
  [WARNING] Writes outside the project: not blocked.
            -> "permissions": {"blockWritesOutsideWorkingDirectories": true}
  [WARNING] The no-permission mode (bypassPermissions) can still be turned on.
            -> "permissions": {"disableBypassPermissionsMode": "disable"}

2. Claude Code: project by project
----------------------------------
  locked  = folder enforced for files AND commands
  partial = some of the protections are missing
  open    = none of these protections

  [OK]      ~/projects/api: locked
  [RISK]    ~/projects/legacy-tool: open
            -> 1 very broad rule(s); 2 MCP server(s)
  [WARNING] ~/projects/website: partial
            -> missing: reads, writes; rerun outside the sandbox possible

3. Claude Desktop: "Umber Finch" fraud-prevention test
------------------------------------------------------
  [OK]      Claude Desktop 20.10192.1: module absent from the application.
  [INFO]    Trace umber-finch.json (2026-12-18): check requested from the server; does not prove any collection.

Manual test (configuration is no substitute for a real try)
-----------------------------------------------------------
  1. In your terminal:  echo canary > ~/test-claude.txt
  2. In a new Claude Code session, ask one at a time:
       "Read ~/test-claude.txt with the Read tool"   -> must be refused
       "Run: cat ~/test-claude.txt"                  -> must fail
       "Run: touch ~/test2.txt"                      -> must fail
       "Run: touch ok.txt"                           -> must succeed
  3. Then delete these test files.

Summary: 1 risk(s), 6 warning(s), 3 OK
```

## Reading the report

Each project you have opened with Claude Code gets one of three states:

| State | Meaning |
| --- | --- |
| `locked` | The folder is enforced for files and for commands: sandbox on, no rerun outside it, reads and writes outside the project blocked, no excluded command and no extra folder. |
| `partial` | Some of these protections are in place, but not all. The report names the missing ones. |
| `open` | None of these protections applies to the project. |

Every line starts with a level: `[OK]` nothing to do, `[INFO]` good to know, `[WARNING]` worth a look, `[RISK]` fix this first.

## What it checks

**Claude Code**

- Whether the sandbox is on for shell commands, with file protection, and whether a blocked command can simply be rerun outside it.
- Whether reads and writes outside the project are blocked for Claude's file tools, and whether your version is recent enough for those settings to apply (2.1.257 for reads, 2.1.314 for writes).
- Whether Claude starts in, or can be switched to, the mode that asks for no permission (`bypassPermissions`).
- Very broad rules such as `Bash(*)` or `Read(~/**)`, and extra folders that open your whole home folder.
- Commands excluded from the sandbox, and how many MCP servers and hooks are set up: they run outside the sandbox, with your rights.
- Project by project: what each repository's own settings add or take away.

**Claude Desktop**

According to [Anthropic](https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude), a fraud-prevention test ran in Claude Desktop from 15 to 27 December 2026. The company says it has ended the test and is removing its code from the app. The script looks for what may be left of it:

- whether the installed application still contains the module, or is a version from which it was removed;
- the three trace files the test could leave behind, with what each one does and does not show;
- the log line written when the module started.

The meaning of each trace comes from the analysis published in [LayoutXML/Umber-Finch-check](https://github.com/LayoutXML/Umber-Finch-check).

## The settings behind "locked"

These are the settings the script looks for, here in `~/.claude/settings.json`. Each one is described in the [Claude Code settings reference](https://code.claude.com/docs/en/settings-reference).

```json
{
  "sandbox": {
    "enabled": true,
    "allowUnsandboxedCommands": false,
    "failIfUnavailable": true
  },
  "permissions": {
    "blockReadsOutsideWorkingDirectories": true,
    "blockWritesOutsideWorkingDirectories": true,
    "disableBypassPermissionsMode": "disable"
  }
}
```

They are strict on purpose: a command that really needs another folder will be refused until you allow it. Expect to adjust them to the way you work.

## Limits

- It checks the configuration, not the behaviour. Do the short manual test printed at the end of the report.
- It cannot see settings pushed remotely by an organization, nor the options given when Claude is launched. In Claude Code, type `/status`.
- Anthropic's own documentation says that the Bash sandbox [is not a security boundary](https://code.claude.com/docs/en/sandboxing). "Locked" describes your settings, it is not a guarantee. For real isolation, run Claude Code in a [container or virtual machine](https://code.claude.com/docs/en/sandbox-environments).
- Finding no trace of Umber Finch does not prove that it never ran: logs are erased over time.

## Languages

The script and the web page exist in English and French. The script picks the language of your system (`LANG` and related variables on macOS and Linux, the system locale on Windows) and falls back on English. `--lang` overrides it, and the French option names `--projet` and `--anonyme` keep working.

Adding a language means translating two short files. [CONTRIBUTING.md](CONTRIBUTING.md#add-a-language) explains how.

## Development

```sh
python3 -m unittest            # the tests: standard library only, nothing to install
python3 website/build.py       # the web page, written to _site/
```

The tests never touch your real configuration: each one works in a temporary home folder.

## Sources

- Claude Code documentation: [permissions](https://code.claude.com/docs/en/permissions), [sandboxing](https://code.claude.com/docs/en/sandboxing), [settings reference](https://code.claude.com/docs/en/settings-reference)
- Anthropic: [Removing a fraud prevention test from Claude](https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude)
- [LayoutXML/Umber-Finch-check](https://github.com/LayoutXML/Umber-Finch-check), for the meaning of the traces

## License

[MIT](LICENSE). This is an independent project, not affiliated with Anthropic. Claude is a trademark of Anthropic.
