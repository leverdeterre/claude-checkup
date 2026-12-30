# Contributing

Thank you for helping. Issues and pull requests are welcome in English or in French.

## What must stay true

People run this script on their own computer because it is small and makes five promises. A change that breaks one of them will not be merged, however useful it is.

1. **It only reads.** No file is created, changed or deleted.
2. **It stays offline.** No network access of any kind.
3. **It starts nothing.** No subprocess, not even `claude --version`.
4. **It shows no content.** Counts and states only: never the text of a rule, a token, a log line, or a file path outside the user's home folder.
5. **It needs nothing.** `claude_checkup.py` stays a single file that runs on Python 3.8 with the standard library only.

The tests in `tests/test_claude_checkup.py` (class `Promises`) enforce these. If your change needs a new standard module, add it to `ALLOWED_IMPORTS` in the same pull request and say why.

## Run the tests

```sh
python3 -m unittest
```

There is nothing to install. Each test works in a temporary home folder, so your real configuration is neither read nor changed.

## Add a language

A language is complete when the script and the web page both have it. The tests tell you what is missing.

1. **The script.** In `claude_checkup.py`, copy the `"en"` block of `MESSAGES`, give it your language code and translate the values.
   - Keep every `{name}` between braces exactly as it is.
   - `_locales` lists the beginnings of the system locale names that select your language. For German: `"de german"` matches `de_DE.UTF-8` on macOS and Linux and `German_Germany` on Windows.
   - `date_format` uses the [strftime codes](https://docs.python.org/3/library/datetime.html#strftime-and-strptime-format-codes).
   - Keep the lines of `legend` and `manual_test` aligned.
2. **The web page.** Copy `website/locales/en.json` to `website/locales/<code>.json` and translate the values.
   - Values are HTML. Keep the tags and every `{{name}}` as they are.
   - Values whose name starts with `meta_` are plain text: no tags, no entities.
   - `_name` is the name of the language in that language, as shown in the language switcher.
3. **Check.** Run `python3 -m unittest`, then `python3 claude_checkup.py --lang <code>` and `python3 website/build.py`, and open `_site/<code>/index.html`.

A translated README (`README.<code>.md`) is welcome but optional. So is the picture shown when the page is shared on a social network; without one, the English picture is used. To make it, write the cards and take a 1200 x 630 screenshot of yours, for example with Chrome:

```sh
python3 website/build.py --cards /tmp/cards
chrome --headless --window-size=1200,630 --hide-scrollbars \
  --screenshot=website/assets/og-<code>.png /tmp/cards/og-<code>.html
```

## Add or change a check

- Give the source: a link to the documentation, or to the analysis that shows the behaviour.
- When in doubt, prefer a warning to a wrong `[OK]`. A false `[OK]` is treated as a [security bug](SECURITY.md).
- Add a test. Most checks fit in a few lines of `EndToEnd` or `SettingsPrecedence`.
- Add the new texts to every language block. If you cannot translate one, say so in the pull request and someone will help.
- If the report for the made-up home folder changes, update the example in `README.md` and `README.fr.md` with the output of `python3 website/build.py --sample en` (and `fr`). A test compares them.

## The web page

```sh
python3 website/build.py        # writes _site/index.html and _site/<code>/index.html
```

The page has one template, `website/template.html`, and one text file per language. It runs no script and loads nothing from third parties; please keep it that way. The sample report on the page is produced by running the script itself, so it never needs editing by hand.

## Style

Match the code around your change: standard library, Python 3.8 syntax, short functions, comments that explain why rather than what.
