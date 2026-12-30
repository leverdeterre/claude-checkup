"""Tests for the web page builder and for the examples given in the READMEs."""

import contextlib
import importlib.util
import io
import json
import re
import struct
import tempfile
import unittest
from pathlib import Path

import claude_checkup as vc
from tests.test_claude_checkup import RunCase, make_asar

ROOT = Path(__file__).resolve().parent.parent
READMES = {"en": ROOT / "README.md", "fr": ROOT / "README.fr.md"}

_spec = importlib.util.spec_from_file_location("website_build", str(ROOT / "website" / "build.py"))
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

SCRIPT = Path(vc.__file__).read_text(encoding="utf-8")
LOCALES = {path.stem: json.loads(path.read_text(encoding="utf-8"))
           for path in sorted((ROOT / "website" / "locales").glob("*.json"))}


def placeholders(value):
    return sorted(re.findall(r"\{\{([\w.]+)\}\}", json.dumps(value)))


class Locales(unittest.TestCase):

    def test_script_and_web_page_have_the_same_languages(self):
        self.assertEqual(sorted(LOCALES), sorted(vc.MESSAGES))

    def test_every_language_has_the_same_entries(self):
        reference = LOCALES[vc.DEFAULT_LANG]
        for code, locale in LOCALES.items():
            with self.subTest(language=code):
                self.assertEqual(sorted(locale), sorted(reference))
                for key, value in locale.items():
                    self.assertIs(type(value), type(reference[key]), key)
                    self.assertEqual(placeholders(value), placeholders(reference[key]), key)
                    if isinstance(value, list):
                        self.assertEqual(len(value), len(reference[key]), key)

    def test_texts_placed_in_attributes_are_plain(self):
        for code, locale in LOCALES.items():
            for key, value in locale.items():
                if key.startswith("meta_"):
                    with self.subTest(language=code, key=key):
                        self.assertIsNone(re.search(r"[<>&{}]", value))


class Pages(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            cls.codes = build.build(cls.out, "someone/project", "https://example.org/base")
        cls.pages = {code: (cls.out / build.page_address(code) / "index.html").read_text(encoding="utf-8")
                     for code in cls.codes}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_one_page_per_language_with_english_at_the_root(self):
        self.assertEqual(self.codes[0], "en")
        self.assertEqual(sorted(self.codes), sorted(LOCALES))
        self.assertTrue((self.out / "index.html").is_file())
        self.assertTrue((self.out / "fr" / "index.html").is_file())

    def test_pages_are_complete(self):
        for code, page in self.pages.items():
            with self.subTest(language=code):
                self.assertNotIn("{{", page)
                self.assertNotIn("\0", page)
                self.assertIn('<html lang="{}" dir="ltr">'.format(code), page)
                self.assertIn(LOCALES[code]["hero_title"], page)
                self.assertIn("raw.githubusercontent.com/someone/project/main/claude_checkup.py", page)

    def test_pages_point_to_each_other(self):
        self.assertIn('<link rel="canonical" href="https://example.org/base/">', self.pages["en"])
        self.assertIn('<link rel="canonical" href="https://example.org/base/fr/">', self.pages["fr"])
        self.assertIn('<a href="fr/" hreflang="fr" lang="fr">Français</a>', self.pages["en"])
        self.assertIn('<a href="../" hreflang="en" lang="en">English</a>', self.pages["fr"])
        for page in self.pages.values():
            self.assertEqual(page.count('rel="alternate"'), len(self.codes) + 1)
            self.assertEqual(page.count('aria-current="page"'), 1)

    def test_pages_run_no_script_and_load_nothing(self):
        for code, page in self.pages.items():
            with self.subTest(language=code):
                self.assertIn("default-src 'none'", page)
                for forbidden in ("<script", "<iframe", "<img", " src=", "@import", "url(", "onclick"):
                    self.assertNotIn(forbidden, page)
                self.assertEqual(re.findall(r'<link rel="(?!canonical|alternate|icon)', page), [])

    def test_pages_have_a_picture_for_sharing(self):
        for code, page in self.pages.items():
            with self.subTest(language=code):
                address = re.search(r'<meta property="og:image" content="([^"]+)">', page).group(1)
                self.assertEqual(address, "https://example.org/base/og-{}.png".format(code))
                self.assertIn('<meta name="twitter:image" content="{}">'.format(address), page)
                picture = (self.out / address.rsplit("/", 1)[1]).read_bytes()
                self.assertEqual(picture[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">II", picture[16:24]), (1200, 630))

    def test_the_shared_picture_is_drawn_with_the_words_of_the_script(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            codes = build.write_cards(tmp, "someone/project")
            for code in codes:
                card = (Path(tmp) / "og-{}.html".format(code)).read_text(encoding="utf-8")
                self.assertNotIn("{{", card)
                self.assertIn(LOCALES[code]["hero_title"], card)
                for state in ("state_locked", "state_partial", "state_open"):
                    self.assertIn(vc.MESSAGES[code][state], card)
        self.assertEqual(sorted(codes), sorted(LOCALES))

    def test_the_sample_is_what_the_script_really_prints(self):
        for code, page in self.pages.items():
            with self.subTest(language=code):
                report = build.sample_report(code)
                self.assertIn(build.as_terminal(report, code), page)
                for state in ("state_locked", "state_partial", "state_open"):
                    self.assertIn(": " + vc.MESSAGES[code][state], report)
                self.assertIn("umber-finch.json", report)


class Examples(RunCase):
    """The documentation must keep telling the truth."""

    def recommended(self):
        blocks = {"website/template.html": re.search(
            r"<pre[^>]*><code>(\{\n.*?\n\})</code></pre>", (ROOT / "website/template.html").read_text(encoding="utf-8"),
            re.S).group(1)}
        for path in READMES.values():
            blocks[path.name] = re.search(r"```json\n(.*?)```", path.read_text(encoding="utf-8"), re.S).group(1)
        return blocks

    def test_recommended_settings_are_the_same_everywhere(self):
        blocks = {name: json.loads(text) for name, text in self.recommended().items()}
        self.assertEqual(len(blocks), 3)
        for name, settings in blocks.items():
            with self.subTest(file=name):
                self.assertEqual(settings, blocks["README.md"])

    def test_recommended_settings_give_a_locked_project(self):
        self.write(".claude/settings.json", self.recommended()["README.md"])
        self.projects("app")
        code, out, _ = self.check()
        self.assertEqual(code, 0)
        self.assertIn("~/app: locked", out)
        self.assertIn("Summary: 0 risk(s), 0 warning(s)", out)

    def test_readme_examples_are_up_to_date(self):
        for code, path in READMES.items():
            with self.subTest(file=path.name):
                self.assertIn(
                    "```text\n" + build.sample_report(code) + "\n```", path.read_text(encoding="utf-8"),
                    "update the example with:  python3 website/build.py --sample " + code)

    def test_each_umber_finch_sign_is_documented_with_its_real_level(self):
        template = (ROOT / "website/template.html").read_text(encoding="utf-8")
        rows = re.findall(r'<tr data-sign="([^"]+)" data-level="(\w+)">.*?class="tag (\w+)">\{\{script\.level_(\w+)\}\}',
                          template)
        messages = {"umber-finch.bin": "module_present", "umber-finch.json": "trace_requested",
                    "umber-finch-2.json": "trace_activated", "umber-finch-3.json": "trace_accepted",
                    "worker forked": "log_started"}
        self.assertEqual(sorted(sign for sign, _, _, _ in rows), sorted(messages))
        self.patch("MAC", True)
        self.write("Library/Application Support/Claude/config.json", {})
        for sign, level, css, shown in rows:
            with self.subTest(sign=sign):
                self.assertEqual((css, shown), (level.lower(), level))
                self.patch("desktop_apps", lambda: [])
                if sign.endswith(".bin"):
                    made = make_asar(self.home / "Claude.app/app.asar", [sign])
                    self.patch("desktop_apps", lambda: [((20, 3155, 1), made)])
                elif sign.endswith(".json"):
                    made = self.write("Library/Application Support/Claude/" + sign, {})
                else:
                    made = self.write("Library/Logs/Claude/main.log", "[umber-finch] {}\n".format(sign))
                report = self.check()[1]
                made.unlink()
                needle = vc.MESSAGES["en"][messages[sign]].split("}")[-1]
                lines = [line for line in report.splitlines() if needle in line]
                self.assertEqual(len(lines), 1, report)
                self.assertTrue(lines[0].startswith("  [{}]".format(vc.MESSAGES["en"]["level_" + level])), lines[0])
                for code, path in READMES.items():
                    documented = dict(re.findall(r"^\| `(?:\[umber-finch\] )?([\w.\- ]+)`[^|]*\| `\[(\w+)\]` \|",
                                                 path.read_text(encoding="utf-8"), re.M))
                    self.assertEqual(documented.get(sign), vc.MESSAGES[code]["level_" + level], path.name)

    def test_documented_desktop_version_is_the_one_the_script_uses(self):
        for path in READMES.values():
            self.assertIn(vc.fmt(vc.V_DESKTOP_FIXED), path.read_text(encoding="utf-8"), path.name)

    def test_readmes_name_the_real_options_and_versions(self):
        for path in READMES.values():
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                for option in ("--project", "--anonymous", "--projet", "--anonyme", "--lang"):
                    self.assertIn(option, text)
                    self.assertIn('"{}"'.format(option), SCRIPT)
                self.assertIn(vc.fmt(vc.V_BLOCK_READS), text)
                self.assertIn(vc.fmt(vc.V_BLOCK_WRITES), text)


if __name__ == "__main__":
    unittest.main()
