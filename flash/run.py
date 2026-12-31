"""Point d'entrée de la GitHub Action : python -m flash.run [--mode …] [--sans-mail] [--date AAAA-MM-JJ]

- auto       : mardi soir ; ne fait rien si ce mardi n'est pas un jour de collecte (un mardi sur deux).
- rattrapage : mercredi matin ; refait le flash de la veille seulement s'il manque.
- rappel     : lundi matin ; si la collecte a lieu demain et que moins de la moitié des signaux
               du flash précédent sont notés, envoie un rappel au pilote.
- force      : produit le flash de la période qui se termine au dernier mardi de collecte.
- test       : produit un flash n° 00 sur les 14 jours précédents, marqué TEST, sans l'enregistrer comme flash publié.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from datetime import date, timedelta
from pathlib import Path

from . import apprentissage, calendrier, controles, exa, gabarit, mail, recherche, redaction
from .config import Config
from .db import Base, connecter
from .llm import BudgetDepasse, Claude, Compteur

SORTIE = Path("sortie")


def env(nom: str, obligatoire: bool = True) -> str:
    v = os.environ.get(nom, "").strip()
    if obligatoire and not v:
        raise RuntimeError(f"Secret {nom} manquant (Settings → Secrets and variables → Actions)")
    return v


def choisir_periode(cfg: Config, mode: str, jour: date):
    if mode == "test":
        return calendrier.periode_de_test(jour, cfg.periode_jours)
    if mode == "rattrapage":
        return calendrier.periode_du_jour(jour - timedelta(days=1), cfg.date_reference, cfg.periode_jours)
    if mode == "force":
        derniere = calendrier.prochaine_collecte(jour, cfg.date_reference, cfg.periode_jours)
        if derniere > jour:
            derniere -= timedelta(days=cfg.periode_jours)
        if derniere < cfg.date_reference:
            return None
        return calendrier.periode_pour(derniere, cfg.date_reference, cfg.periode_jours)
    return calendrier.periode_du_jour(jour, cfg.date_reference, cfg.periode_jours)


def lignes_signaux(flash: dict, candidats: list[dict], rediges: dict, theme_code: str) -> list[dict]:
    lignes = [
        {"theme_code": theme_code, "retenu": True, "rang": s["rang"], "niveau": s["niveau"], "titre": s["titre"], "texte": s["texte"],
         "etiquette": s["etiquette"], "domaine": s["domaine"], "horizon": s["horizon"],
         "programme_code": s["programme_code"], "programme": s["programme"], "action": s["action"],
         "sources": s["sources"], "a_la_une": s["une"]}
        for s in flash["signaux"]
    ]
    retenus = {controles.normaliser_url(src["url"]) for s in flash["signaux"] for src in s["sources"]}
    raisons = {e.get("candidat"): e.get("raison") for e in rediges.get("ecartes") or [] if isinstance(e, dict)}
    for i, c in enumerate(candidats):
        if any(controles.normaliser_url(src["url"]) in retenus for src in c["sources"]):
            continue
        texte = c.get("faits", "")
        if raisons.get(i):
            texte += f"\n[Écarté par l'agent : {raisons[i]}]"
        code = (c.get("programme") or "").strip()[:2].upper()
        lignes.append({"theme_code": theme_code, "retenu": False, "rang": None, "niveau": None, "titre": c.get("titre", "?"),
                       "texte": texte, "etiquette": None, "domaine": None, "horizon": None,
                       "programme_code": code if code in ("P1", "P2", "P3", "P4", "P5") else None, "programme": None,
                       "action": None, "sources": c["sources"], "a_la_une": False})
    return lignes


def rappeler(cfg: Config, jour: date, sans_mail: bool) -> int:
    demain = jour + timedelta(days=1)
    periode = calendrier.periode_du_jour(demain, cfg.date_reference, cfg.periode_jours)
    if periode is None:
        print("Pas de collecte demain : aucun rappel.")
        return 0
    base = Base(connecter(env("SUPABASE_URL"), env("SUPABASE_SERVICE_KEY")))
    edition = base.derniere_edition(avant_numero=periode.numero)
    if edition is None:
        print("Aucun flash précédent : aucun rappel.")
        return 0
    notes, total = base.avancement_notation(edition["id"])
    if total == 0 or notes * 2 >= total:
        print(f"Flash n° {edition['numero']:02d} : {notes}/{total} signaux notés, pas de rappel.")
        return 0
    corps = mail.corps_rappel(edition, notes, total, env("URL_APP_RETOURS", False), demain)
    print(corps)
    if not sans_mail:
        destinataire = env("GMAIL_DESTINATAIRE", False) or cfg.adresse_pilote
        mail.envoyer(env("GMAIL_EXPEDITEUR"), env("GMAIL_MOT_DE_PASSE"), destinataire, cfg.adresse_pilote,
                     f"Flash veille : notez le flash n° {edition['numero']:02d} avant la collecte de demain", corps)
    return 0


def executer(mode: str, jour: date, sans_mail: bool) -> int:
    cfg = Config.charger()
    jour = jour or calendrier.aujourdhui(cfg.fuseau)
    if mode == "rappel":
        return rappeler(cfg, jour, sans_mail)
    periode = choisir_periode(cfg, mode, jour)
    if periode is None:
        prochaine = calendrier.prochaine_collecte(jour, cfg.date_reference, cfg.periode_jours)
        print(f"Pas de flash à produire le {jour:%d/%m/%Y} (mode {mode}). Prochaine collecte : mardi {prochaine:%d/%m/%Y}.")
        return 0
    test = mode == "test"
    base = Base(connecter(env("SUPABASE_URL"), env("SUPABASE_SERVICE_KEY")))
    if not test and base.flash_existe(periode.numero):
        print(f"Le flash n° {periode.numero:02d} existe déjà : rien à faire (relancer en mode test pour un essai).")
        return 0
    ex_id = base.debut_execution(mode)
    compteur = Compteur(budget=float(cfg.limites["budget_dollars_par_flash"]))
    expediteur, mdp = env("GMAIL_EXPEDITEUR", not sans_mail), env("GMAIL_MOT_DE_PASSE", not sans_mail)
    destinataire = env("GMAIL_DESTINATAIRE", False) or cfg.adresse_pilote
    mail.verifier_destinataire(destinataire, cfg.adresse_pilote)
    flash_id = None
    try:
        version, contenu = base.parametres_courants()
        cfg = cfg.avec_parametres(contenu)  # paramètres de l'app ; une version invalide fait échouer proprement
        print(f"Flash n° {periode.numero:02d} ({mode}) : période {periode.libelle}, envoi le {periode.envoi:%d/%m/%Y}, "
              f"thème {cfg.theme_code}, paramètres {'v' + str(version) if version else 'initiaux du dépôt'}")
        claude = Claude(env("ANTHROPIC_API_KEY"), compteur)
        noms_interdits = [n.strip() for n in env("NOMS_INTERDITS", False).split(",") if n.strip()]

        # Apprentissage : proposer des leçons si assez de nouveaux retours, puis construire le contexte
        problemes: list[str] = []
        if mode == "rattrapage":
            problemes.append("Flash produit en rattrapage le mercredi matin (la collecte du mardi a échoué ou n'a pas tourné)")
        nb = base.nombre_retours()
        retours = base.retours(cfg.theme_code)
        if nb - base.retours_vus_derniere_proposition() >= apprentissage.SEUIL_NOUVEAUX_RETOURS:
            try:
                deja = base.lecons("validee") + base.lecons("rejetee") + base.lecons("proposee")
                nouvelles = apprentissage.proposer_lecons(claude, cfg.modeles["lecons"], retours, deja)
                base.ajouter_lecons(nouvelles, nb, cfg.theme_code)
                if nouvelles:
                    problemes.append(f"{len(nouvelles)} leçon(s) proposée(s) à valider dans l'app")
            except Exception as e:  # une leçon manquée ne bloque pas le flash
                problemes.append(f"Proposition de leçons en échec ({type(e).__name__})")
        avis = base.sources_avis()
        exclus = apprentissage.domaines_exclus(avis)
        contexte = apprentissage.contexte(base.consignes_actives(cfg.theme_code), base.lecons("validee", cfg.theme_code), retours, avis)
        historique = base.historique()

        # Étape 1 : Exa puis recherche Claude
        resultats_exa: list[dict] = []
        cle_exa = env("EXA_API_KEY", False)
        if cle_exa:
            client_exa = exa.Exa(cle_exa)
            resultats_exa, pb = exa.collecter(client_exa, cfg.theme, periode.debut, periode.fin, cfg.limites["requetes_exa"], exclus)
            compteur.cout_exa = client_exa.cout
            problemes += pb
        else:
            problemes.append("Exa non configuré (secret EXA_API_KEY absent) : recherche Claude seule")
        budget_recherche = float(cfg.limites["budget_dollars_par_flash"]) * float(cfg.limites.get("part_recherche", 0.75)) - compteur.cout
        brut, urls_vues = recherche.lancer(claude, cfg, periode, resultats_exa, contexte, exclus, budget_recherche)
        problemes += [str(p) for p in brut.get("problemes", [])][:5]
        SORTIE.mkdir(exist_ok=True)
        (SORTIE / "recherche.json").write_text(json.dumps(brut, ensure_ascii=False, indent=1), encoding="utf-8")  # diagnostic
        candidats, pb = controles.filtrer_candidats(brut["candidats"], periode, urls_vues, noms_interdits, exclus, historique)
        problemes += pb
        print(f"{len(brut['candidats'])} candidats remontés, {len(candidats)} après contrôles, coût {compteur.cout:.2f} $")
        if compteur.cout > compteur.budget:
            problemes.append(f"Budget dépassé pendant la recherche ({compteur.cout:.2f} $ pour {compteur.budget:.0f} $ prévus)")

        # Étape 2 : rédaction, puis contrôles
        rediges = redaction.lancer(claude, cfg, periode, candidats, brut.get("a_venir", []), historique, contexte) if candidats else {}
        flash, pb = controles.verifier_flash(rediges, cfg, periode, candidats, noms_interdits)
        problemes += pb

        # Word, base, mail
        contenu = gabarit.construire(flash, cfg, periode, test=test)
        nom = gabarit.nom_fichier(cfg, periode, test=test)
        SORTIE.mkdir(exist_ok=True)
        (SORTIE / nom).write_bytes(contenu)
        flash_id = base.enregistrer_flash({
            "numero": periode.numero, "mode": "test" if test else "normal", "theme": cfg.theme["nom"],
            "theme_code": cfg.theme_code, "parametres_version": version,
            "periode_debut": periode.debut.isoformat(), "periode_fin": periode.fin.isoformat(),
            "envoi_prevu": periode.envoi.isoformat(), "diffusion": flash["diffusion"],
            "a_la_une": flash["a_la_une"], "a_venir": flash["a_venir"], "problemes": problemes,
            "usage": compteur.resume(), "cout_estime": compteur.cout, "nom_fichier": nom,
        })
        base.enregistrer_signaux(flash_id, lignes_signaux(flash, candidats, rediges, cfg.theme_code))
        sujet = f"{'TEST – ' if test else ''}Flash veille – {cfg.nom_theme_court} – n° {periode.numero:02d} – {periode.envoi:%d/%m/%Y} (brouillon)"
        notation = ""
        precedent = base.derniere_edition(avant_numero=periode.numero if not test else None)
        if precedent and precedent["id"] != flash_id:
            notes, total = base.avancement_notation(precedent["id"])
            notation = f"flash n° {precedent['numero']:02d} : {notes} signal(aux) noté(s) sur {total}"
        corps = mail.corps_brouillon(periode, flash, problemes, compteur.cout, env("URL_APP_RETOURS", False), test, notation)
        print(corps)
        print("Usage :", compteur.resume())
        if not sans_mail:
            mail.envoyer(expediteur, mdp, destinataire, cfg.adresse_pilote, sujet, corps, (nom, contenu))
            print(f"Brouillon envoyé à {destinataire}")
        base.fin_execution(ex_id, "ok", "; ".join(problemes)[:2000], flash_id, compteur.cout)
        return 0
    except Exception as e:
        detail = f"{type(e).__name__} : {e}"
        traceback.print_exc()
        print("Usage au moment de l'échec :", compteur.resume())
        if flash_id is not None and not test:
            base.supprimer_edition(flash_id)  # le brouillon n'est pas parti : le rattrapage du mercredi le refera
            flash_id = None
        base.fin_execution(ex_id, "echec", detail, flash_id, compteur.cout)
        if not sans_mail and expediteur and mdp:
            raison = "budget dépassé" if isinstance(e, BudgetDepasse) else "erreur"
            try:
                mail.envoyer(expediteur, mdp, destinataire, cfg.adresse_pilote,
                             f"Flash veille : échec du flash n° {periode.numero:02d} ({raison})",
                             f"Le flash n° {periode.numero:02d} ({periode.libelle}) n'a pas pu être produit.\n"
                             f"Cause : {detail[:500]}\nCoût engagé : {compteur.cout:.2f} $.\n"
                             "Un rattrapage automatique est prévu mercredi à 7 h. Relance manuelle possible : Actions → Flash veille → Run workflow, mode « force ».\n")
            except Exception:
                traceback.print_exc()
        return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Agent Flash veille RDI")
    p.add_argument("--mode", choices=["auto", "rattrapage", "rappel", "test", "force"], default="auto")
    p.add_argument("--sans-mail", action="store_true", help="produit le Word sans l'envoyer")
    p.add_argument("--date", type=date.fromisoformat, default=None, help="simuler un autre jour (AAAA-MM-JJ)")
    a = p.parse_args(argv)
    return executer(a.mode, a.date, a.sans_mail)


if __name__ == "__main__":
    sys.exit(main())
