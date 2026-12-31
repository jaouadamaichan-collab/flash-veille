# Flash veille RDI – agent autonome

Un mardi sur deux à 19 h 45, une GitHub Action :

1. **cherche** les faits des 14 derniers jours sur le thème actif avec Exa, puis avec la recherche web de Claude. Claude lit les pages et les PDF, comme les délibérations de la CRE ou les textes officiels ;
2. **vérifie en code** chaque signal. Elle écarte les URL inventées, les faits hors période, les sujets déjà publiés et les noms confidentiels. Un signal n'est « À agir » qu'avec deux sources indépendantes, un programme, une action, un destinataire et une date ;
3. **rédige** le flash dans le gabarit Word, sur une page, avec des sources cliquables ;
4. **envoie le brouillon** en pièce jointe à l'adresse du pilote, et à elle seule ;
5. **apprend** de vos retours, que vous saisissez dans l'app Streamlit.

```
Exa ──┐                                  ┌── Word (gabarit) ──► mail au pilote
      ├─► recherche Claude ─► contrôles ─► rédaction Claude ─► contrôles ─┤
Web ──┘   (lit pages et PDF)  (en code)    (sélection, ≤ 5)   (en code)   └── Supabase ◄── app de retours
                 ▲                              ▲                                         │
                 └──────────── préférences apprises (consignes, leçons, exemples, sources) ┘
```

## Calendrier

| Flash | Collecte (mardi soir) | Période couverte | Envoi aux lecteurs |
|---|---|---|---|
| n° 01 | 12/01/2027 | 30/12/2026 → 12/01/2027 | jeudi 14/01/2027 |
| n° 02 | 26/01/2027 | 13/01 → 26/01/2027 | jeudi 28/01/2027 |
| n° 03 | 09/02/2027 | 27/01 → 09/02/2027 | jeudi 11/02/2027 |

L'action démarre aussi à deux autres moments, et ne fait rien quand il n'y a pas lieu :
- **mercredi à 7 h, rattrapage** : si le flash de la veille manque (échec, cron GitHub sauté), il est refait, et le mail le signale ;
- **lundi à 8 h, rappel** : si la collecte a lieu le lendemain et que moins de la moitié des signaux du flash précédent sont notés, un rappel part au pilote.

En cas d'échec, un mail « Flash veille : échec » part au pilote, et le rattrapage du mercredi retente.
Les heures sont celles de l'hiver ; l'été, tout a lieu une heure plus tard, car GitHub planifie en UTC.

## Mise en place (une fois)

1. **Supabase** : pas de nouveau projet. Les tables vont dans le projet de veille-ftt, avec le préfixe `flash_`.
   L'offre gratuite limite à 2 projets actifs, et met en pause un projet sans activité pendant une semaine.
   veille-ftt travaille chaque jour, donc son projet reste actif.
   - Dans *SQL Editor* du projet veille-ftt, exécuter `sql/schema.sql`. Le script ne touche à aucune table de veille-ftt.
   - Garder l'URL et la **clé secrète** `sb_secret_…` de ce projet. L'agent refuse la clé publique.
2. **Exa**
   - Créer une clé sur dashboard.exa.ai.
   - Sans clé Exa, l'agent fonctionne avec la seule recherche Claude et le signale dans le mail.
3. **Secrets GitHub** (*Settings → Secrets and variables → Actions*)

   | Secret | Valeur |
   |---|---|
   | `ANTHROPIC_API_KEY` | même clé que veille-ftt |
   | `EXA_API_KEY` | clé Exa |
   | `FLASH_SUPABASE_URL` | même valeur que l'URL Supabase de veille-ftt |
   | `FLASH_SUPABASE_SERVICE_KEY` | même valeur que la clé secrète Supabase de veille-ftt |
   | `GMAIL_EXPEDITEUR`, `GMAIL_MOT_DE_PASSE` | mêmes valeurs que veille-ftt (mot de passe d'application Google) |
   | `GMAIL_DESTINATAIRE` | `jaouadamaichan@gmail.com`. Toute autre adresse fait échouer l'envoi. |
   | `URL_APP_RETOURS` | adresse de l'app Streamlit (étape 4) |
   | `NOMS_INTERDITS` | startups en discussion avec l'entreprise, séparées par des virgules ; jamais dans le code |

4. **App de retours (Streamlit Cloud)**
   - *New app*, dépôt `flash-veille`, branche `main`, fichier `app/retours.py`.
   - Dans *Secrets*, ajouter :
     ```toml
     SUPABASE_URL = "https://….supabase.co"
     SUPABASE_SERVICE_KEY = "sb_secret_…"
     MOT_DE_PASSE_APP = "un mot de passe à vous"
     ```
   - Copier l'adresse de l'app dans le secret GitHub `URL_APP_RETOURS`.
5. **Premier essai**
   - *Actions → Flash veille → Run workflow*, mode `test`.
   - Vous recevez un flash n° 00 sur les 14 derniers jours, marqué TEST. Le Word reste aussi téléchargeable dans les artefacts de l'exécution.

## Vos retours et ce que l'agent en fait

Dans l'app, pour chaque signal :
- pour un « À agir », le nom de l'expert qui l'a relu. Passer le flash en « Envoyé aux lecteurs » sans relecteur affiche un avertissement, sans bloquer ;
- utile ou pas utile ;
- le niveau attendu et le programme attendu ;
- si l'action était pertinente ;
- un commentaire libre ;
- s'il a été gardé dans la version envoyée aux lecteurs.

Les candidats écartés par l'agent sont listés à part : vous pouvez signaler ceux qui « auraient dû figurer ».
Pour le flash entier : son statut, sa date d'envoi, ta note, et les votes « oui » et « non » des lecteurs.
Ces votes alimentent le registre d'envoi (onglet *Historique*), mais pas l'apprentissage.

L'app gère aussi :
- **Sources** : à privilégier, fiable, ou à exclure. Une source exclue est bloquée dès le flash suivant ;
- **Consignes** : des instructions durables, par exemple « suivre davantage le Japon sur le méthane de synthèse ». Chacune a une portée : tous les thèmes, ou un seul ;
- **Leçons** : à partir de 3 nouveaux retours, l'agent propose jusqu'à 3 leçons, avec le thème actif pour portée. Vous les validez, avec la possibilité de changer leur portée, ou vous les rejetez ; seules les leçons validées s'appliquent.

À chaque flash, l'agent reçoit :
- vos consignes ;
- les leçons validées ;
- les 25 derniers exemples notés **du thème actif**, avec vos corrections ;
- le taux d'utilité par programme et par source ;
- vos avis sur les sources.

Rien n'est réentraîné : l'agent est guidé par vos retours. Les règles de la veille restent au-dessus de vos préférences : sources vérifiées, deux sources pour « À agir », aucune donnée confidentielle, envoi au seul pilote.

## Réécrire un brouillon avec vos retours

Après avoir noté un brouillon, le bouton **« Réécrire avec mes retours »**, en bas de l'onglet *Noter un flash*, relance l'agent sur ce flash :
- l'agent ne refait **pas** la recherche. Il reprend les signaux et les candidats écartés de ce brouillon, et refait seulement le choix et la rédaction en appliquant vos retours ;
- vous recevez la version suivante par mail en 2 à 3 minutes (« brouillon v2 », puis v3…), et elle apparaît dans la liste des flashs, où vous pouvez la noter à son tour ;
- le coût est d'environ 0,50 $ (estimation) ;
- les règles restent les mêmes : sources vérifiées, deux sources pour « À agir », envoi au seul pilote.

Le bouton a besoin d'un jeton GitHub, rangé dans les secrets de l'app Streamlit :
1. GitHub → *Settings* → *Developer settings* → *Personal access tokens* → *Fine-grained tokens* → *Generate new token*.
2. *Repository access* : *Only select repositories* → `flash-veille`. *Permissions* : **Actions : Read and write**, rien d'autre.
3. Copier le jeton dans les secrets Streamlit : `GITHUB_TOKEN_FLASH = "github_pat_…"`.

Sans jeton, la réécriture se lance à la main : *Actions → Flash veille → Run workflow*, mode `reecrire`, avec l'identifiant de l'édition indiqué par l'app.

**Si `sql/schema.sql` a été exécuté avant le 31/12/2026 après-midi**, exécuter une fois `sql/migration_2026-12-31_versions.sql` dans le SQL Editor : elle ajoute les numéros de version.

## Modifier la veille

**Dans l'app, onglet *Paramètres*** :
- le thème actif ;
- pour chaque thème : son nom, ses mots-clés, ses questions, ses acteurs suivis, ses sources prioritaires, ses exclusions et ses programmes liés ;
- les intitulés et périmètres de P1 à P5 (les codes restent fixes) ;
- les repères du pilote ;
- le nom du pilote et le lien des flashs précédents.

Chaque enregistrement est vérifié, puis crée une version datée appliquée au flash suivant. Chaque flash garde le numéro de la version qu'il a utilisée, et l'app permet de revenir à une version précédente.

**Verrouillé dans le dépôt** (`config/parametres.yaml`, par PR) : l'adresse de réception, le calendrier, les modèles, les plafonds et le budget.
Les valeurs de ce fichier servent aussi de version initiale tant qu'aucune version n'a été enregistrée dans l'app.

## Coût

Estimations, à vérifier sur la grille tarifaire en vigueur :
- recherche web Claude : 10 $ les 1 000 recherches ;
- lecture des pages et PDF : gratuite, seuls les tokens sont facturés ;
- Exa : 7 $ les 1 000 requêtes, contenus inclus.

Le coût estimé de chaque flash figure dans le mail et dans l'onglet *Historique* ; le coût réel se lit dans la console Anthropic.

La recherche se fait en trois volets courts (France et UE, Europe, Amérique du Nord et Asie). Dans une longue requête, Claude relit tout ce qu'il a déjà accumulé à chaque outil, et le coût croît bien plus vite que le nombre de pages.

75 % du budget (`budget_dollars_par_flash`, 8 $ par défaut) est réservé à la recherche, réparti entre les volets :
- un volet qui atteint sa part conclut avec ce qu'il a déjà trouvé ;
- si le budget de recherche est épuisé, les volets restants sont sautés.

Le flash est toujours rédigé avec ce qui a été trouvé, et un dépassement est signalé dans le mail.

## Développement

```bash
pip install -r requirements.txt pytest
python -m pytest -q                       # tests hors ligne, sans clé ni réseau
python -m flash.run --mode test --sans-mail   # essai réel, Word dans sortie/
```

`archive/` conserve la version précédente de l'agent : la tâche planifiée Claude et le test du 31/12/2026.
