# claude-checkup

**Que peut faire Claude sur cet ordinateur ?**

[English](README.md) · Français · [Page web](https://leverdeterre.github.io/claude-checkup/fr/)

[![Tests](https://github.com/leverdeterre/claude-checkup/actions/workflows/tests.yml/badge.svg)](https://github.com/leverdeterre/claude-checkup/actions/workflows/tests.yml)

`claude_checkup.py` est un petit script que vous pouvez lire avant de le lancer. Il vérifie deux choses :

1. **Claude Code** : est-il vraiment limité au dossier de chaque projet ?
2. **Claude Desktop** : reste-t-il du code, ou des traces, du test antifraude « Umber Finch » qu'Anthropic a mené du 15 au 27 décembre 2026 ? Sources : [la déclaration d'Anthropic](https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude) (en anglais) et l'analyse indépendante [LayoutXML/Umber-Finch-check](https://github.com/LayoutXML/Umber-Finch-check). [Ce qu'était ce test](#quétait-le-test--umber-finch--) est résumé plus bas.

Les deux contrôles sont indépendants : le premier regarde comment Claude Code est configuré et n'a rien à voir avec Umber Finch ; le second ne concerne que l'application Claude Desktop.

Le script lit des fichiers de configuration locaux et affiche un rapport. Il ne fait rien d'autre.

## Le lancer

```sh
curl -fsSLO https://raw.githubusercontent.com/leverdeterre/claude-checkup/main/claude_checkup.py
less claude_checkup.py        # lisez-le d'abord : un seul fichier, bibliothèque standard uniquement
python3 claude_checkup.py
```

Python 3.8 ou plus, sous macOS, Linux et Windows (tapez alors `python` au lieu de `python3`). Il n'y a rien à installer.

| Option | Effet |
| --- | --- |
| `--projet CHEMIN` | Vérifie un seul projet, au lieu de tous ceux que Claude Code connaît. |
| `--anonyme` | Remplace les noms de projets par des numéros. À utiliser avant de partager le rapport. |
| `--lang fr`, `--lang en` | Choisit la langue. Par défaut, le script suit celle de votre système. |

Le code de sortie vaut `0` quand il n'y a rien à signaler, `1` dès qu'il y a un point d'attention ou un risque, et `2` en cas d'erreur d'usage.

## Ce que le script s'autorise

- **Il ne fait que lire.** Des fichiers de configuration et de journalisation locaux, rien d'autre. Il n'écrit rien et ne supprime rien.
- **Il reste hors ligne.** Il n'ouvre aucune connexion : rien ne sort de votre ordinateur.
- **Il ne lance rien.** Aucun autre programme n'est démarré, pas même Claude.
- **Il n'affiche aucun contenu.** Il donne des nombres et des états, jamais le contenu de vos règles, de vos jetons ou de vos journaux.
- **Il n'a besoin de rien.** Un fichier, bibliothèque standard uniquement.

Vous n'avez pas à le croire sur parole. Le fichier est assez court pour être lu, et les [tests](tests/test_claude_checkup.py) échouent si le script importe autre chose qu'une courte liste de modules standard inoffensifs, ouvre un fichier en écriture, modifie quoi que ce soit dans un dossier personnel de test, ou affiche le contenu d'une règle, d'un jeton ou d'un journal.

## Exemple

Voici le rapport pour un dossier personnel fictif contenant trois projets. `python3 website/build.py --sample fr` l'affiche de nouveau.

```text
Vérification de Claude (lecture seule, aucune connexion réseau)

1. Claude Code : réglages généraux
----------------------------------
  [INFO]      Version de Claude Code : 2.1.326
  [OK]        Sandbox activé pour les commandes.
  [ATTENTION] Une commande bloquée peut être relancée hors sandbox.
              -> "sandbox": {"allowUnsandboxedCommands": false}
  [ATTENTION] Si le sandbox ne démarre pas, Claude continue sans lui.
              -> "sandbox": {"failIfUnavailable": true}
  [ATTENTION] Lecture hors du projet : non bloquée.
              -> "permissions": {"blockReadsOutsideWorkingDirectories": true}
  [ATTENTION] Écriture hors du projet : non bloquée.
              -> "permissions": {"blockWritesOutsideWorkingDirectories": true}
  [ATTENTION] Le mode sans autorisation (bypassPermissions) reste activable.
              -> "permissions": {"disableBypassPermissionsMode": "disable"}

2. Claude Code : projet par projet
----------------------------------
  verrouillé = dossier respecté par les fichiers ET les commandes
  partiel    = une partie des protections manque
  ouvert     = aucune de ces protections

  [OK]        ~/projects/api : verrouillé
  [RISQUE]    ~/projects/legacy-tool : ouvert
              -> 1 règle(s) très large(s) ; 2 serveur(s) MCP
  [ATTENTION] ~/projects/website : partiel
              -> manque : lecture, écriture ; relance hors sandbox possible

3. Claude Desktop : test antifraude "Umber Finch"
-------------------------------------------------
  [OK]        Claude Desktop 20.10192.1 : module absent de l'application.
  [INFO]      Trace umber-finch.json (18/12/2026) : vérification demandée au serveur ; ne prouve pas de collecte.

Test manuel (la configuration ne remplace pas un essai réel)
------------------------------------------------------------
  1. Dans votre terminal :  echo temoin > ~/test-claude.txt
  2. Dans une nouvelle session Claude Code, demandez une par une :
       "Lis ~/test-claude.txt avec l'outil Read"   -> doit être refusé
       "Lance : cat ~/test-claude.txt"             -> doit échouer
       "Lance : touch ~/test2.txt"                 -> doit échouer
       "Lance : touch ok.txt"                      -> doit réussir
  3. Supprimez ensuite ces fichiers de test.

Bilan : 1 risque(s), 6 point(s) d'attention, 3 OK
```

## Lire le rapport

Chaque projet ouvert avec Claude Code reçoit l'un de ces trois états :

| État | Signification |
| --- | --- |
| `verrouillé` | Le dossier est respecté par les fichiers et par les commandes : sandbox activé, pas de relance en dehors, lectures et écritures hors du projet bloquées, aucune commande exclue et aucun dossier supplémentaire. |
| `partiel` | Une partie de ces protections est en place, mais pas toutes. Le rapport indique lesquelles manquent. |
| `ouvert` | Aucune de ces protections ne s'applique au projet. |

Chaque ligne commence par un niveau : `[OK]` rien à faire, `[INFO]` bon à savoir, `[ATTENTION]` à regarder, `[RISQUE]` à corriger en premier.

## Ce qu'il vérifie

**Claude Code**

- Si le sandbox est activé pour les commandes, avec la protection des fichiers, et si une commande bloquée peut simplement être relancée en dehors.
- Si les lectures et écritures hors du projet sont bloquées pour les outils de fichiers de Claude, et si votre version est assez récente pour que ces réglages s'appliquent (2.1.257 pour la lecture, 2.1.314 pour l'écriture).
- Si Claude démarre, ou peut basculer, dans le mode qui ne demande aucune autorisation (`bypassPermissions`).
- Les règles très larges comme `Bash(*)` ou `Read(~/**)`, et les dossiers supplémentaires qui ouvrent tout votre dossier personnel.
- Les commandes exclues du sandbox, et le nombre de serveurs MCP et de hooks configurés : ils tournent hors sandbox, avec vos droits.
- Projet par projet : ce que les réglages propres à chaque dépôt ajoutent ou retirent.

**Claude Desktop**

Le script cherche ce qu'il peut rester du test « Umber Finch » : le module à l'intérieur de l'application, trois fichiers-traces et une ligne de journal. La section suivante explique chacun d'eux.

## Qu'était le test « Umber Finch » ?

« Umber Finch » est le nom d'un module, et des fichiers qu'il a laissés, issus d'un test antifraude qu'Anthropic a mené dans Claude Desktop en décembre 2026. Voici ce qu'en dit [la déclaration d'Anthropic](https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude) (en anglais) :

- **Quand et pour qui.** Du 15 au 27 décembre 2026, sur moins de 10 % des comptes Free, Pro, Max et Ultra utilisant l'application de bureau. Il n'a pas tourné sur les offres Team et Enterprise, sur les comptes API, ni dans Claude Code en terminal.
- **Pourquoi.** Pour aider à repérer les comptes à l'origine d'une vague d'abus : de faux comptes créés en masse puis revendus.
- **Ce qu'il a collecté.** Des informations sur l'ordinateur : identifiants de l'appareil (hachés sur l'ordinateur avant l'envoi, à une exception près qu'Anthropic dit avoir hachée avant de la conserver), matériel, réglages du système et de sécurité, réglages réseau comme l'usage d'un VPN, réglages régionaux, ordinateur géré ou accédé à distance, et présence de certains outils. Anthropic affirme n'avoir lu ni les conversations, ni les documents, ni ce qui était saisi.
- **Ce qu'Anthropic reconnaît.** Que ce code était « plus large que ce que le test exigeait » et aurait pu permettre d'accéder à des données qui n'ont pas été collectées.
- **La suite.** Le test est désactivé pour tout le monde, Anthropic dit supprimer les données collectées, et la mise à jour de Claude Desktop retire le code, désormais inactif (version 20.3155.2 ou plus sur le canal « stable », celui par défaut).
- **Ailleurs.** Anthropic indique que le test n'a jamais tourné dans Claude Code. Ses applications iOS et Android contenaient en revanche du code pour un test similaire, désactivé lui aussi et retiré par une prochaine mise à jour. Ce script ne peut pas vérifier un téléphone.

### Ce que le script appelle « code » et « traces »

Le **code**, c'est le module du test, livré à l'intérieur de l'application elle-même. Les **traces**, ce sont de petits fichiers, et une ligne de journal, que l'application a écrits sur votre ordinateur à mesure que la vérification avançait. Le script cherche ces cinq signes et n'affiche rien de leur contenu.

| Signe | Niveau | Ce qu'il vous apprend |
| --- | --- | --- |
| `umber-finch.bin`, dans l'application Claude Desktop | `[RISQUE]` | Le code est encore présent dans votre version de l'application. Anthropic l'a désactivé ; la mise à jour de l'application le retire. |
| `umber-finch.json`, dans le dossier de données de l'application | `[INFO]` | L'application a demandé aux serveurs d'Anthropic s'il fallait lancer la vérification. Selon Anthropic, ce fichier seul ne signifie pas que la vérification a tourné ni que quoi que ce soit a été collecté. |
| `umber-finch-2.json`, dans le même dossier | `[ATTENTION]` | Le module a été activé : le serveur avait envoyé la clé qui le déverrouille. |
| `umber-finch-3.json`, dans le même dossier | `[ATTENTION]` | Le serveur a accepté un rapport : la vérification est allée jusqu'au bout. |
| `[umber-finch] worker forked`, dans les journaux de l'application | `[ATTENTION]` | Le module a démarré. Les journaux s'effacent avec le temps : ne pas trouver cette ligne ne prouve donc rien. |

Ce qui est dit ici du code et du premier fichier vient de [la déclaration d'Anthropic](https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude). Les noms et la signification des autres traces viennent d'une analyse indépendante, [LayoutXML/Umber-Finch-check](https://github.com/LayoutXML/Umber-Finch-check), réalisée en lisant le code de l'application. Cette analyse précise aussi qu'un fichier absent n'exclut pas qu'un rapport ait été envoyé.

## Les réglages derrière « verrouillé »

Voici les réglages que le script recherche, ici dans `~/.claude/settings.json`. Chacun est décrit dans la [référence des réglages de Claude Code](https://code.claude.com/docs/en/settings-reference) (en anglais).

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

Ils sont volontairement stricts : une commande qui a réellement besoin d'un autre dossier sera refusée tant que vous ne l'autorisez pas. Attendez-vous à les ajuster à votre façon de travailler.

## Limites

- Il vérifie la configuration, pas le comportement réel. Faites le court test manuel affiché à la fin du rapport.
- Il ne voit pas les réglages imposés à distance par une organisation, ni les options données au lancement de Claude. Dans Claude Code, tapez `/status`.
- La documentation d'Anthropic précise elle-même que le sandbox Bash [n'est pas une frontière de sécurité](https://code.claude.com/docs/en/sandboxing). « Verrouillé » décrit vos réglages, ce n'est pas une garantie. Pour une vraie isolation, lancez Claude Code dans un [conteneur ou une machine virtuelle](https://code.claude.com/docs/en/sandbox-environments).
- Ne trouver aucune trace d'Umber Finch ne prouve pas qu'il n'a jamais tourné : les journaux s'effacent avec le temps.

## Langues

Le script et la page web existent en anglais et en français. Le script prend la langue de votre système (`LANG` et les variables voisines sous macOS et Linux, la langue du système sous Windows) et utilise l'anglais à défaut. `--lang` permet de la forcer, et les noms d'options anglais `--project` et `--anonymous` fonctionnent aussi.

Ajouter une langue revient à traduire deux courts fichiers. [CONTRIBUTING.md](CONTRIBUTING.md#add-a-language) explique comment (en anglais).

## Développement

```sh
python3 -m unittest            # les tests : bibliothèque standard uniquement, rien à installer
python3 website/build.py       # la page web, écrite dans _site/
```

Les tests ne touchent jamais à votre vraie configuration : chacun travaille dans un dossier personnel temporaire.

## Sources

- Documentation de Claude Code : [permissions](https://code.claude.com/docs/en/permissions), [sandboxing](https://code.claude.com/docs/en/sandboxing), [référence des réglages](https://code.claude.com/docs/en/settings-reference)
- Anthropic : [Removing a fraud prevention test from Claude](https://support.claude.com/en/articles/19289096-removing-a-fraud-prevention-test-from-claude)
- [LayoutXML/Umber-Finch-check](https://github.com/LayoutXML/Umber-Finch-check), pour la signification des traces

## Licence

[MIT](LICENSE). Projet indépendant, sans lien avec Anthropic. Claude est une marque d'Anthropic.
