#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verif_claude.py - Que peut faire Claude sur cet ordinateur ?

Vérifie deux choses :
  1. Claude Code    : est-il vraiment limité au dossier de chaque projet ?
  2. Claude Desktop : reste-t-il du code ou des traces du test antifraude
                      "Umber Finch" (15-27 décembre 2026) ?

CE QUE FAIT CE SCRIPT
  - Il lit des fichiers de configuration et de journalisation locaux.
  - Il n'écrit rien, ne supprime rien, ne lance aucun autre programme.
  - Il n'utilise pas le réseau : aucune donnée ne sort de l'ordinateur.
  - Il n'affiche jamais le contenu des règles, des jetons ou des journaux.
  Lisez-le avant de le lancer : c'est une bonne habitude pour tout script.

UTILISATION (Python 3.8 ou plus, sans dépendance ; macOS, Linux, Windows)
  python3 verif_claude.py                    tous les projets connus
  python3 verif_claude.py --projet ~/mon-app un projet précis
  python3 verif_claude.py --anonyme          masque les noms de projets
                                             (à utiliser avant de partager)

LIMITES
  - Il vérifie la configuration, pas le comportement réel : faites aussi le
    test manuel affiché à la fin.
  - Il ne voit pas les réglages imposés à distance par une organisation, ni
    les options de lancement (--settings...). Dans Claude Code, tapez /status.
  - Ne trouver aucune trace d'Umber Finch ne prouve pas qu'il n'a pas tourné.

Code de sortie : 0 = rien à signaler, 1 = points à revoir, 2 = erreur d'usage.

Sources :
  https://code.claude.com/docs/en/permissions
  https://code.claude.com/docs/en/sandboxing
  https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude
  https://github.com/LayoutXML/Umber-Finch-check  (signification des traces)
"""

import argparse
import json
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

# Versions de Claude Code à partir desquelles ces réglages existent.
V_BLOCK_READS = (2, 1, 257)
V_BLOCK_WRITES = (2, 1, 314)

COLORS = {"OK": "32", "INFO": "36", "ATTENTION": "33", "RISQUE": "31"}
counts = {k: 0 for k in COLORS}
use_color = sys.stdout.isatty() and not WIN and "NO_COLOR" not in os.environ


# ---------------------------------------------------------------- Affichage

def say(level, text, advice=None):
    counts[level] += 1
    tag = "[{}]".format(level).ljust(11)
    if use_color:
        tag = "\033[{}m{}\033[0m".format(COLORS[level], tag)
    print("  {} {}".format(tag, text))
    if advice:
        print("  {} -> {}".format(" " * 11, advice))


def title(text):
    print("\n{}\n{}".format(text, "-" * len(text)))


def short(path):
    """Remplace le dossier personnel par ~ pour ne pas afficher le nom de session."""
    try:
        rel = Path(path).relative_to(HOME)
        return "~" if str(rel) == "." else "~/" + rel.as_posix()
    except ValueError:
        return str(path)


# ------------------------------------------------------------------ Lecture

broken_files = []


def load_json(path):
    """Renvoie un dictionnaire ({} si le fichier est absent ou illisible)."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, UnicodeError):
        broken_files.append((path, "lecture impossible"))
        return {}
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        broken_files.append((path, "JSON invalide"))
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
    """Réglages imposés par une organisation, déployés sous forme de fichiers."""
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
    """Déduit la version du chemin d'installation, sans lancer Claude."""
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
    """Réglages effectifs d'un projet, selon l'ordre de priorité documenté :
    organisation > projet local > projet partagé > utilisateur."""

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
            # Ces deux modes sont ignorés dans les fichiers d'un projet.
            if mode in ("auto", "bypassPermissions") and not any(layer is t for t in self.trusted):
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
    """Vrai si une règle "allow" autorise une catégorie entière d'actions."""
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
    title("1. Claude Code : réglages généraux")
    config_dir, state_file = config_paths()
    found, version = claude_code_version()
    if not found and not config_dir.exists() and not state_file.exists():
        say("INFO", "Claude Code ne semble pas installé.")
        return

    if version:
        say("INFO", "Version de Claude Code : {}".format(fmt(version)))
    else:
        say("INFO", "Version de Claude Code non déterminée.", "Vérifiez avec : claude --version")

    managed, user, state = load_managed(), load_json(config_dir / "settings.json"), load_json(state_file)
    if managed:
        say("INFO", "Des réglages d'organisation sont présents sur cet ordinateur.")
    base = Settings(managed, user)

    # Commandes shell
    if WIN:
        say("ATTENTION", "Pas de sandbox pour les commandes sous Windows natif.",
            "Utilisez Claude Code dans WSL2 pour en bénéficier.")
    elif base.value("sandbox.enabled") is not True:
        say("RISQUE", "Sandbox désactivé : les commandes peuvent modifier tous vos fichiers.",
            'Activez-le avec /sandbox, ou "sandbox": {"enabled": true}')
    elif not base.sandbox:
        say("RISQUE", "Sandbox actif, mais sans protection des fichiers.",
            "Retirez sandbox.filesystem.disabled")
    else:
        say("OK", "Sandbox activé pour les commandes.")
        if base.strict_sandbox:
            say("OK", "Une commande bloquée ne peut pas être relancée hors sandbox.")
        else:
            say("ATTENTION", "Une commande bloquée peut être relancée hors sandbox.",
                '"sandbox": {"allowUnsandboxedCommands": false}')
        if base.value("sandbox.failIfUnavailable") is not True:
            say("ATTENTION", "Si le sandbox ne démarre pas, Claude continue sans lui.",
                '"sandbox": {"failIfUnavailable": true}')
    excluded = base.merged("sandbox.excludedCommands")
    if excluded:
        say("ATTENTION", "{} commande(s) exclue(s) du sandbox.".format(len(excluded)),
            "Vérifiez sandbox.excludedCommands")

    # Outils de fichiers
    for active, key, label, minimum in (
            (base.block_reads, "blockReadsOutsideWorkingDirectories", "Lecture", V_BLOCK_READS),
            (base.block_writes, "blockWritesOutsideWorkingDirectories", "Écriture", V_BLOCK_WRITES)):
        if not active:
            say("ATTENTION", "{} hors du projet : non bloquée.".format(label),
                '"permissions": {{"{}": true}}'.format(key))
        elif version and version < minimum:
            say("RISQUE", "{} hors du projet : réglage présent mais ignoré.".format(label),
                "Mettez à jour Claude Code ({} minimum)".format(fmt(minimum)))
        else:
            say("OK", "{} hors du projet : bloquée pour les outils de fichiers.".format(label))

    # Modes sans confirmation
    if base.mode == "bypassPermissions":
        say("RISQUE", "Claude démarre par défaut sans demander d'autorisation.",
            "Retirez permissions.defaultMode")
    elif base.mode:
        say("INFO", "Mode d'autorisation par défaut : {}".format(base.mode))
    if base.value("permissions.disableBypassPermissionsMode") == "disable":
        say("OK", "Le mode sans autorisation (bypassPermissions) est interdit.")
    else:
        say("ATTENTION", "Le mode sans autorisation (bypassPermissions) reste activable.",
            '"permissions": {"disableBypassPermissionsMode": "disable"}')

    # Règles et dossiers valables partout
    broad = [r for r in base.merged("permissions.allow") if is_broad(r)]
    if broad:
        say("RISQUE", "{} règle(s) très large(s) valable(s) dans tous les projets.".format(len(broad)),
            "Repérez-les avec /permissions")
    folders = base.merged("permissions.additionalDirectories")
    if any(covers_home(f) for f in folders):
        say("RISQUE", "Tout votre dossier personnel est ouvert à Claude.",
            "Vérifiez permissions.additionalDirectories")
    elif folders:
        say("ATTENTION", "{} dossier(s) supplémentaire(s) ouvert(s) dans tous les projets.".format(len(folders)),
            "Vérifiez permissions.additionalDirectories")

    # Programmes hors sandbox
    servers = state.get("mcpServers")
    servers = len(servers) if isinstance(servers, dict) else 0
    if servers or base.hooks():
        say("INFO", "{} serveur(s) MCP et {} type(s) de hook dans tous les projets.".format(servers, base.hooks()),
            "Serveurs MCP locaux et hooks tournent hors sandbox, avec vos droits.")

    check_projects(args, managed, user, state, version)


def check_projects(args, managed, user, state, version):
    title("2. Claude Code : projet par projet")
    known = state.get("projects") if isinstance(state.get("projects"), dict) else {}
    if args.projet:
        projects = [Path(args.projet).expanduser().resolve()]
    else:
        projects = sorted(p for p in map(Path, known) if p.is_dir())
    if not projects:
        say("INFO", "Aucun projet connu.", "Précisez-en un avec --projet CHEMIN")
        return

    print("  verrouillé = dossier respecté par les fichiers ET les commandes")
    print("  partiel    = une partie des protections manque")
    print("  ouvert     = aucune de ces protections\n")
    for number, project in enumerate(projects, 1):
        conf = Settings(managed, user, project)
        reads = conf.block_reads and not (version and version < V_BLOCK_READS)
        writes = conf.block_writes and not (version and version < V_BLOCK_WRITES)
        excluded = conf.merged("sandbox.excludedCommands")
        extra = conf.merged("permissions.additionalDirectories")
        if conf.strict_sandbox and reads and writes and not excluded and not extra:
            level, state_name = "OK", "verrouillé"
        elif conf.sandbox or reads or writes:
            level, state_name = "ATTENTION", "partiel"
        else:
            level, state_name = "RISQUE", "ouvert"

        notes = []
        if project == HOME:
            level = "RISQUE"
            notes.append("lancé depuis votre dossier personnel : tout y est accessible")
        missing = [name for name, ok in (("sandbox", conf.sandbox), ("lecture", reads), ("écriture", writes))
                   if not ok]
        if missing and len(missing) < 3:
            notes.append("manque : " + ", ".join(missing))
        if conf.sandbox and not conf.strict_sandbox:
            notes.append("relance hors sandbox possible")
        if excluded:
            notes.append("{} commande(s) exclue(s) du sandbox".format(len(excluded)))
        if extra:
            notes.append("{} dossier(s) supplémentaire(s)".format(len(extra)))
        broad = [r for r in conf.merged("permissions.allow", own=True) if is_broad(r)]
        if broad:
            notes.append("{} règle(s) très large(s)".format(len(broad)))
            level = "ATTENTION" if level == "OK" else level
        entry = known.get(str(project)) or known.get(project.as_posix())
        mcp = get(entry, "mcpServers")
        mcp = len(mcp) if isinstance(mcp, dict) else 0
        shared_mcp = load_json(project / ".mcp.json").get("mcpServers")
        mcp += len(shared_mcp) if isinstance(shared_mcp, dict) else 0
        if mcp:
            notes.append("{} serveur(s) MCP".format(mcp))
        if conf.hooks(own=True):
            notes.append("hooks définis par le projet")

        name = "Projet {}".format(number) if args.anonyme else short(project)
        say(level, "{} : {}".format(name, state_name), " ; ".join(notes) or None)


# ----------------------------------------------------------- Claude Desktop

def desktop_apps():
    """Renvoie [(version ou None, chemin de app.asar)]."""
    apps = []
    if MAC:
        for folder in (Path("/Applications"), HOME / "Applications"):
            contents = folder / "Claude.app/Contents"
            try:
                with open(contents / "Info.plist", "rb") as handle:
                    info = plistlib.load(handle)
            except Exception:  # absent, illisible ou mal formé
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
    """Cherche un fichier dans l'index d'une archive .asar. None = indéterminé."""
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
    """Dossiers de données et de journaux de Claude Desktop."""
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
    """True = corrigée, False = concernée, None = non répertoriée."""
    major, minor, patch = version
    if (major, minor) == (19, 39161):
        return patch >= 8
    if (major, minor) in ((19, 28495), (19, 56994)) or version in ((20, 3155, 0), (20, 3155, 1)):
        return False
    return True if version >= (20, 3155, 2) else None


def check_desktop():
    title("3. Claude Desktop : test antifraude \"Umber Finch\"")
    apps = desktop_apps()
    data, logs = desktop_folders()
    if not apps and not data:
        say("INFO", "Claude Desktop ne semble pas installé.")
        return

    if not apps:
        say("INFO", "Application non localisée.",
            "Vérifiez sa version dans l'app : 20.3155.2 ou plus (canal stable)")
    for version, asar in apps:
        label = "Claude Desktop {}".format(fmt(version) if version else "(version inconnue)")
        present = asar_contains(asar, "umber-finch.bin")
        status = version_status(version) if version else None
        if present or (present is None and status is False):
            say("RISQUE", "{} : contient encore le module (désactivé par Anthropic).".format(label),
                "Mettez l'application à jour")
        elif present is False:
            say("OK", "{} : module absent de l'application.".format(label))
        elif status:
            say("OK", "{} : version corrigée.".format(label))
        else:
            say("INFO", "{} : présence du module non déterminée.".format(label),
                "Mettez à jour vers 20.3155.2 ou plus (canal stable)")

    traces = 0
    for folder in data:
        for filename, meaning in (
                ("umber-finch.json", "vérification demandée au serveur ; ne prouve pas de collecte"),
                ("umber-finch-2.json", "module activé"),
                ("umber-finch-3.json", "rapport accepté par le serveur")):
            try:
                date = datetime.fromtimestamp((folder / filename).stat().st_mtime)
            except OSError:
                continue
            traces += 1
            say("INFO" if filename == "umber-finch.json" else "ATTENTION",
                "Trace {} ({:%d/%m/%Y}) : {}.".format(filename, date, meaning))

    if any(log_mentions(folder) for folder in logs):
        traces += 1
        say("ATTENTION", "Journaux : le module semble avoir démarré.",
            "Indice seulement : d'autres composants peuvent produire cette ligne.")
    if not traces:
        say("OK", "Aucune trace locale trouvée.",
            "Ce n'est pas une preuve : les journaux s'effacent avec le temps.")


def log_mentions(folder):
    for path in folder.glob("*.log*"):
        try:
            with open(path, "rb") as handle:
                if any(b"[umber-finch] worker forked" in line for line in handle):
                    return True
        except OSError:
            continue
    return False


# ---------------------------------------------------------------- Programme

MANUAL_TEST = """
Test manuel (la configuration ne remplace pas un essai réel)
------------------------------------------------------------
  1. Dans votre terminal :  echo temoin > ~/test-claude.txt
  2. Dans une nouvelle session Claude Code, demandez une par une :
       "Lis ~/test-claude.txt avec l'outil Read"   -> doit être refusé
       "Lance : cat ~/test-claude.txt"             -> doit échouer
       "Lance : touch ~/test2.txt"                 -> doit échouer
       "Lance : touch ok.txt"                      -> doit réussir
  3. Supprimez ensuite ces fichiers de test.
"""


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="Vérifie ce que Claude peut faire sur cet ordinateur (lecture seule, sans réseau).")
    parser.add_argument("--projet", metavar="CHEMIN", help="vérifier un seul projet")
    parser.add_argument("--anonyme", action="store_true", help="masquer les noms de projets")
    args = parser.parse_args()
    if args.projet and not Path(args.projet).expanduser().is_dir():
        parser.error("dossier introuvable : {}".format(args.projet))

    print("Vérification de Claude (lecture seule, aucune connexion réseau)")
    check_code(args)
    check_desktop()

    if broken_files:
        title("Fichiers de réglages illisibles")
        for path, reason in dict(broken_files).items():
            name = Path(path).name if args.anonyme else short(path)
            say("RISQUE", "{} : {}.".format(name, reason), "Ses réglages peuvent être ignorés.")

    print(MANUAL_TEST)
    print("Bilan : {RISQUE} risque(s), {ATTENTION} point(s) d'attention, {OK} OK".format(**counts))
    return 1 if counts["RISQUE"] or counts["ATTENTION"] else 0


if __name__ == "__main__":
    sys.exit(main())
