#!/usr/bin/env python3
"""Builds the project's web page: one HTML file per language.

    python3 website/build.py [OUTPUT_FOLDER]     (default: _site)
    python3 website/build.py --sample fr         prints the sample report only
    python3 website/build.py --cards FOLDER      writes og-<code>.html, the source of
                                                 the pictures shown when the page is shared

    template.html + locales/en.json  ->  index.html
    template.html + locales/fr.json  ->  fr/index.html

In template.html and in the locale files, {{name}} is replaced by:
  - the text called "name" in the locale file (a list becomes <li> items);
  - {{script.name}}: the text called "name" in MESSAGES of claude_checkup.py,
    so that the page uses the very words the script prints;
  - a few computed values: links, language switcher, sample report.

Locale values are HTML, written by people we trust and reviewed like code.
Those whose name starts with "meta_" go into attributes: plain text only.

The sample report is not written by hand: this script runs claude_checkup.py on
a made-up home folder, in each language, and shows what it really prints.

assets/og-<code>.png is the picture shown when the page is shared. It is a
1200 x 630 screenshot of card.html filled in for that language (--cards); a
language without its own picture uses the English one.

To add a language: add locales/<code>.json here and the matching block in
MESSAGES. Standard library only, Python 3.8 or later.
"""

import contextlib
import html
import io
import json
import os
import re
import shutil
import struct
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import claude_checkup as vc  # noqa: E402  (needs the path set just above)

REPOSITORY = "leverdeterre/claude-checkup"
PLACEHOLDER = re.compile(r"\{\{([\w.]+)\}\}")


def links(repository):
    repo = "https://github.com/" + repository
    return {
        "repo_url": repo,
        "source_url": repo + "/blob/main/claude_checkup.py",
        "raw_url": "https://raw.githubusercontent.com/{}/main/claude_checkup.py".format(repository),
        "tests_url": repo + "/blob/main/tests/test_claude_checkup.py",
        "contributing_url": repo + "/blob/main/CONTRIBUTING.md",
        "license_url": repo + "/blob/main/LICENSE",
        "url_sandbox": "https://code.claude.com/docs/en/sandboxing",
        "url_sandbox_env": "https://code.claude.com/docs/en/sandbox-environments",
        "url_settings": "https://code.claude.com/docs/en/settings-reference",
        "url_support": "https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude",
        "url_layoutxml": "https://github.com/LayoutXML/Umber-Finch-check",
    }


# ------------------------------------------------------------ Sample report

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def sample_report(lang):
    """What claude_checkup.py prints, in this language, for a made-up home folder."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve() / "home"
        projects = [home / "projects" / name for name in ("api", "website", "legacy-tool")]
        for project in projects:
            project.mkdir(parents=True)
        write(home / ".claude/settings.json", {"sandbox": {"enabled": True}})
        write(home / ".claude.json", {"projects": {str(project): {} for project in projects}})
        write(projects[0] / ".claude/settings.local.json", {
            "sandbox": {"allowUnsandboxedCommands": False},
            "permissions": {"blockReadsOutsideWorkingDirectories": True,
                            "blockWritesOutsideWorkingDirectories": True}})
        write(projects[2] / ".claude/settings.json", {"sandbox": {"enabled": False},
                                                      "permissions": {"allow": ["Bash(*)"]}})
        write(projects[2] / ".mcp.json", {"mcpServers": {"one": {}, "two": {}}})
        trace = write(home / "Library/Application Support/Claude/umber-finch.json", {})
        when = datetime(2026, 12, 18, 12, 0).timestamp()
        os.utime(trace, (when, when))
        index = json.dumps({"files": {"main.js": {"size": 1}}}).encode("utf-8")
        archive = home / "Claude.app/app.asar"
        archive.parent.mkdir()
        archive.write_bytes(struct.pack("<4I", 4, len(index) + 8, len(index) + 4, len(index)) + index)

        machine = mock.patch.multiple(
            vc, HOME=home, MAC=True, WIN=False, use_color=False,
            load_managed=lambda: {},
            claude_code_version=lambda: (True, (2, 1, 326)),
            desktop_apps=lambda: [((20, 10192, 1), archive)])
        output = io.StringIO()
        with machine, mock.patch.dict(os.environ), contextlib.redirect_stdout(output):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            vc.main(["--lang", lang])
    return output.getvalue().strip("\n")


def as_terminal(report, lang):
    """Escapes the report and marks its levels, section titles and advice lines."""
    tags = {"[{}]".format(vc.MESSAGES[lang]["level_" + level]): level.lower() for level in vc.COLORS}
    lines = html.escape(report, quote=False).split("\n")
    for number, line in enumerate(lines):
        tag = re.match(r"(\s+)(\[[^\]]+\])", line)
        following = lines[number + 1] if number + 1 < len(lines) else ""
        if tag and tag.group(2) in tags:
            lines[number] = '{}<span class="{}">{}</span>{}'.format(
                tag.group(1), tags[tag.group(2)], tag.group(2), line[tag.end():])
        elif line.lstrip().startswith("-&gt;"):
            lines[number] = '<span class="tip">{}</span>'.format(line)
        elif number == 0 or (line and set(following) == {"-"}):
            lines[number] = "<b>{}</b>".format(line)
    return "\n".join(lines)


def card_lines(lang):
    """Three lines of a report, with the words of the script, for the shared picture."""
    messages = vc.MESSAGES[lang]
    width = max(len(messages["level_" + level]) for level in vc.COLORS) + 2
    rows = (("OK", "api", "state_locked"), ("WARN", "website", "state_partial"),
            ("RISK", "legacy-tool", "state_open"))
    return "\n".join(
        '<span class="{}">{}</span> {}'.format(
            level.lower(), "[{}]".format(messages["level_" + level]).ljust(width),
            html.escape(messages["project_line"].format(name="~/projects/" + name, state=messages[state])))
        for level, name, state in rows)


# --------------------------------------------------------------------- Pages

def load_locales():
    locales = {path.stem: json.loads(path.read_text(encoding="utf-8"))
               for path in sorted((HERE / "locales").glob("*.json"))}
    reference = locales[vc.DEFAULT_LANG]
    for code, locale in locales.items():
        if code not in vc.MESSAGES:
            sys.exit("locales/{0}.json: claude_checkup.py has no \"{0}\" block in MESSAGES".format(code))
        different = sorted(set(locale) ^ set(reference))
        if different:
            sys.exit("locales/{}.json: not the same names as {}.json: {}".format(
                code, vc.DEFAULT_LANG, ", ".join(different)))
    return locales


def page_address(code):
    """Address of a language's page, from the root of the site."""
    return "" if code == vc.DEFAULT_LANG else code + "/"


def render(template, values):
    def lookup(match):
        name = match.group(1)
        if name not in values:
            sys.exit("unknown placeholder {{%s}}" % name)
        return values[name]

    for _ in range(5):  # a text can itself contain placeholders, such as links
        template, replaced = PLACEHOLDER.subn(lookup, template)
        if not replaced:
            break
    return template


def page_values(code, locales, repository):
    """Everything a template can use for one language, before the computed links."""
    values = dict(links(repository))
    for key, text in locales[code].items():
        if isinstance(text, list):
            text = "".join("<li>{}</li>".format(item) for item in text)
        values[key] = html.escape(text, quote=True) if key.startswith("meta_") else text
    values.update(("script." + key, html.escape(text, quote=False))
                  for key, text in vc.MESSAGES[code].items())
    values.update(_code=code, card_lines=card_lines(code), desktop_fixed=vc.fmt(vc.V_DESKTOP_FIXED))
    return values


def write_cards(output, repository=REPOSITORY):
    """Writes og-<code>.html: open it at 1200 x 630 and save the picture in assets/."""
    template = (HERE / "card.html").read_text(encoding="utf-8")
    locales = load_locales()
    Path(output).mkdir(parents=True, exist_ok=True)
    for code in locales:
        target = Path(output) / "og-{}.html".format(code)
        target.write_text(render(template, page_values(code, locales, repository)), encoding="utf-8")
        print("{} -> {}".format(code, target))
    return sorted(locales)


def build(output, repository=REPOSITORY, site_url=None):
    owner, name = repository.split("/", 1)
    site_url = (site_url or "https://{}.github.io/{}".format(owner.lower(), name)).rstrip("/") + "/"
    template = (HERE / "template.html").read_text(encoding="utf-8")
    locales = load_locales()
    codes = sorted(locales, key=lambda code: (code != vc.DEFAULT_LANG, code))
    Path(output).mkdir(parents=True, exist_ok=True)
    pictures = sorted(path.name for path in (HERE / "assets").glob("*.png"))
    for picture in pictures:
        shutil.copyfile(str(HERE / "assets" / picture), str(Path(output) / picture))

    for code in codes:
        root = "" if code == vc.DEFAULT_LANG else "../"
        values = page_values(code, locales, repository)
        picture = "og-{}.png".format(code)
        values.update(
            og_image=site_url + (picture if picture in pictures else "og-{}.png".format(vc.DEFAULT_LANG)),
            home="./",
            canonical=site_url + page_address(code),
            language_list=", ".join(locales[other]["_name"] for other in codes),
            alternates="\n".join(
                ['<link rel="alternate" hreflang="{}" href="{}">'.format(other, site_url + page_address(other))
                 for other in codes]
                + ['<link rel="alternate" hreflang="x-default" href="{}">'.format(site_url)]),
            switcher="".join(
                '<a href="{}" hreflang="{}" lang="{}"{}>{}</a>'.format(
                    "./" if other == code else (root + page_address(other)) or "./", other, other,
                    ' aria-current="page"' if other == code else "", locales[other]["_name"])
                for other in codes))
        page = render(template.replace("{{sample}}", "\0"), values)
        page = page.replace("\0", as_terminal(sample_report(code), code))
        target = Path(output) / page_address(code) / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page, encoding="utf-8")
        print("{} -> {}".format(code, target))
    return codes


if __name__ == "__main__":
    if sys.argv[1:2] == ["--sample"]:
        sys.stdout.reconfigure(encoding="utf-8")
        print(sample_report(sys.argv[2] if len(sys.argv) > 2 else vc.DEFAULT_LANG))
    elif sys.argv[1:2] == ["--cards"] and len(sys.argv) > 2:
        write_cards(sys.argv[2], os.environ.get("GITHUB_REPOSITORY") or REPOSITORY)
    else:
        build(sys.argv[1] if len(sys.argv) > 1 else HERE.parent / "_site",
              os.environ.get("GITHUB_REPOSITORY") or REPOSITORY, os.environ.get("SITE_URL"))
