# Security

## Report a problem

Please report security problems privately, with GitHub's **Report a vulnerability** button on the [Security tab](https://github.com/leverdeterre/claude-checkup/security) of this repository. Reports in English or in French are both fine. Please do not open a public issue for them.

Only the latest version on the `main` branch is supported.

## What counts as a security problem here

This script exists to tell people whether a protection is in place. The following are therefore treated as security bugs, not as ordinary ones:

- **A wrong `[OK]` or a wrong `locked`**: the report says a protection applies when it does not.
- **A broken promise**: any way to make the script write or delete a file, start a program or use the network.
- **A leak in the report**: the content of a rule, a token, a log line or a file ends up in the output, or `--anonymous` lets a project name through.
- **A hostile file**: a settings file, a log or an application archive that makes the script crash, hang or misreport. The script reads files that a repository can supply, so it must not trust them.

A check that is too cautious (a warning where everything is fine) is an ordinary bug: please open a normal issue.

## What this script is not

It reads configuration; it does not test behaviour and it enforces nothing. A clean report is not a guarantee. See the limits listed in the [README](README.md#limits).
