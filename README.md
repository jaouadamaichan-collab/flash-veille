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

Les autres mardis, l'action démarre, constate qu'il n'y a pas de collecte et s'arrête sans rien envoyer.
En cas d'échec, un mail « Flash veille : échec » part au pilote.

## Mise en place (une fois)

1. **Supabase**
   - Créer un nouveau projet `flash-veille`, distinct de veille-ftt.
   - Dans *SQL Editor*, exécuter `sql/schema.sql`.
   - Dans *Project Settings → API Keys*, copier l'URL du projet et la **clé secrète** `sb_secret_…`. L'agent refuse la clé publique.
2. **Exa**
   - Créer une clé sur dashboard.exa.ai.
   - Sans clé Exa, l'agent fonctionne avec la seule recherche Claude et le signale dans le mail.
3. **Secrets GitHub** (*Settings → Secrets and variables → Actions*)

   | Secret | Valeur |
   |---|---|
   | `ANTHROPIC_API_KEY` | même clé que veille-ftt |
   | `EXA_API_KEY` | clé Exa |
   | `FLASH_SUPABASE_URL` | URL du projet Supabase `flash-veille` |
   | `FLASH_SUPABASE_SERVICE_KEY` | clé secrète `sb_secret_…` de ce projet |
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
- utile ou pas utile ;
- le niveau attendu et le programme attendu ;
- si l'action était pertinente ;
- un commentaire libre ;
- s'il a été gardé dans la version envoyée aux lecteurs.

Les candidats écartés par l'agent sont listés à part : vous pouvez signaler ceux qui « auraient dû figurer ».
L'app gère aussi :
- **Sources** : à privilégier, fiable, ou à exclure. Une source exclue est bloquée dès le flash suivant ;
- **Consignes** : des instructions durables, par exemple « suivre davantage le Japon sur le méthane de synthèse » ;
- **Leçons** : à partir de 3 nouveaux retours, l'agent propose jusqu'à 3 leçons. Vous les validez ou les rejetez ; seules les leçons validées s'appliquent.

À chaque flash, l'agent reçoit :
- vos consignes ;
- les leçons validées ;
- les 25 derniers exemples notés, avec vos corrections ;
- le taux d'utilité par programme et par source ;
- vos avis sur les sources.

Rien n'est réentraîné : l'agent est guidé par vos retours. Les règles de la veille restent au-dessus de vos préférences : sources vérifiées, deux sources pour « À agir », aucune donnée confidentielle, envoi au seul pilote.

## Modifier la veille

Tout se règle dans `config/parametres.yaml` (thème actif, mots-clés, acteurs suivis, sources prioritaires, modèles, plafonds), par une PR fusionnée dans `main`.

## Coût

Estimations, à vérifier sur la grille tarifaire en vigueur :
- recherche web Claude : 10 $ les 1 000 recherches ;
- lecture des pages et PDF : gratuite, seuls les tokens sont facturés ;
- Exa : 7 $ les 1 000 requêtes, contenus inclus.

Le coût estimé de chaque flash figure dans le mail et dans l'onglet *Historique*. La recherche s'arrête si elle dépasse `budget_dollars_par_flash` (8 $ par défaut).

## Développement

```bash
pip install -r requirements.txt pytest
python -m pytest -q                       # tests hors ligne, sans clé ni réseau
python -m flash.run --mode test --sans-mail   # essai réel, Word dans sortie/
```

`archive/` conserve la version précédente de l'agent : la tâche planifiée Claude et le test du 31/12/2026.
