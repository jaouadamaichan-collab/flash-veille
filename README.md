# Flash veille RDI

Archive versionnée de l'agent « Flash veille » de la direction RDI d'un gestionnaire de réseau de distribution de gaz.

Ce dépôt **n'exécute rien**. Il garde l'historique des fichiers de l'agent et de leurs modifications. L'agent lui-même est une tâche planifiée Claude qui lit ses fichiers dans Gmail.

## Comment l'agent fonctionne

| Élément | Où | Détail |
|---|---|---|
| Moteur | Tâche planifiée Claude « Flash veille RDI » (`trig_01Pcu9P9NmFieR8XJVWLzjUS`) | Chaque mardi à 19 h 45, heure de Paris. Hors semaine de flash, s'arrête sans rien envoyer. |
| Référentiel | Gmail du pilote : mail « Référentiel Flash veille – [date] » le plus récent | Pièces jointes : `Parametres_veille.md`, `Instructions_projet.md`, `Gabarit_Flash_veille.docx` |
| Historique | Gmail : mails « Flash veille – [thème] – n° – date » | Flashs validés et envoyés, transférés par le pilote. L'agent s'en sert pour ne pas reproposer un signal. |
| Exports | Gmail : mails dont l'objet commence par « Export » | Exports des plateformes de sourcing et de veille |
| Sortie | Un mail au pilote, avec un brouillon Word en pièce jointe | Objet : « Brouillon Flash veille n° [XX] – [thème] – à valider avant jeudi 10 h » |

L'agent ne publie jamais : le pilote choisit les signaux, fait relire les « À agir » par un expert et envoie lui-même le flash le jeudi à 10 h.

## Contenu du dépôt

| Dossier | Fichier | Rôle |
|---|---|---|
| `prompt/` | `tache_planifiee.md` | Prompt de la tâche planifiée, identique à celui qui tourne |
| `config/` | `Parametres_veille.md` | Calendrier, thème actif, mots-clés, questions, sources : le seul fichier à changer d'un flash à l'autre |
| `config/` | `Instructions_projet.md` | Les 8 règles permanentes de l'agent |
| `gabarit/` | `Gabarit_Flash_veille.docx` | Page 1 : format du flash · page 2 : exemple fictif · page 3 : règles et liste de vérification |
| `tests/` | `2026-12-31_*` | Prompt et brouillon du test du 31/12/2026 (flash n° 00, période du 17 au 30/12) |
| `historique/` | (vide) | Pour y archiver les flashs envoyés, si tu le souhaites |

## Calendrier

- Date de référence : mardi 12/01/2027, collecte du flash n° 01.
- Flash n° 01 : thème C (injection de gaz verts), période du 30/12/2026 au 12/01/2027, envoi le jeudi 14/01/2027.
- Flashs suivants : tous les 14 jours (n° 02 le 28/01, n° 03 le 11/02/2027).

## Modifier l'agent

1. Modifier le fichier dans ce dépôt par une PR, pour garder la trace du changement.
2. Pour que l'agent le prenne en compte :
   - un fichier de `config/` ou le gabarit : t'envoyer un nouveau mail « Référentiel Flash veille – [date] » avec les trois fichiers à jour en pièce jointe ;
   - le prompt : mettre à jour la tâche planifiée (Claude peut le faire), puisque le prompt est stocké dans la tâche.

Ce dépôt doit rester **privé** : le gabarit et les paramètres sont des documents internes. On n'y met aucune donnée réseau, aucun document confidentiel et aucun nom de startup en discussion.
