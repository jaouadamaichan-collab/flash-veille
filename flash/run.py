"""Point d'entrée de la GitHub Action : python -m flash.run [--mode auto|test|force] [--sans-mail] [--date AAAA-MM-JJ]

- auto  : ne fait rien si ce mardi n'est pas un jour de collecte (un mardi sur deux à partir de la date de référence).
- force : produit le flash de la période qui se termine au dernier mardi de collecte (rattrapage).
- test  : produit un flash n° 00 sur les 14 jours précédents, marqué TEST, sans l'enregistrer comme flash publié.
"""

from __future__ import annotations

import argparse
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
    if mode == "force":
        derniere = calendrier.prochaine_collecte(jour, cfg.date_reference, cfg.periode_jours)
        if derniere > jour:
            derniere -= timedelta(days=cfg.periode_jours)
        if derniere < cfg.date_reference:
            return None
        return calendrier.periode_pour(derniere, cfg.date_reference, cfg.periode_jours)
    return calendrier.periode_du_jour(jour, cfg.date_reference, cfg.periode_jours)


def lignes_signaux(flash: dict, candidats: list[dict], rediges: dict) -> list[dict]:
    lignes = [
        {"retenu": True, "rang": s["rang"], "niveau": s["niveau"], "titre": s["titre"], "texte": s["texte"],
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
        lignes.append({"retenu": False, "titre": c.get("titre", "?"), "texte": texte,
                       "programme_code": (c.get("programme") or "")[:2] or None, "sources": c["sources"]})
    return lignes


def executer(mode: str, jour: date, sans_mail: bool) -> int:
    cfg = Config.charger()
    jour = jour or calendrier.aujourdhui(cfg.fuseau)
    periode = choisir_periode(cfg, mode, jour)
    if periode is None:
        prochaine = calendrier.prochaine_collecte(jour, cfg.date_reference, cfg.periode_jours)
        print(f"Pas de collecte le {jour:%d/%m/%Y}. Prochaine collecte : mardi {prochaine:%d/%m/%Y}.")
        return 0
    test = mode == "test"
    print(f"Flash n° {periode.numero:02d} ({mode}) : période {periode.libelle}, envoi le {periode.envoi:%d/%m/%Y}")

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
        claude = Claude(env("ANTHROPIC_API_KEY"), compteur)
        noms_interdits = [n.strip() for n in env("NOMS_INTERDITS", False).split(",") if n.strip()]

        # Apprentissage : proposer des leçons si assez de nouveaux retours, puis construire le contexte
        problemes: list[str] = []
        nb = base.nombre_retours()
        retours = base.retours()
        if nb - base.retours_vus_derniere_proposition() >= apprentissage.SEUIL_NOUVEAUX_RETOURS:
            try:
                deja = base.lecons("validee") + base.lecons("rejetee") + base.lecons("proposee")
                nouvelles = apprentissage.proposer_lecons(claude, cfg.modeles["lecons"], retours, deja)
                base.ajouter_lecons(nouvelles, nb)
                if nouvelles:
                    problemes.append(f"{len(nouvelles)} leçon(s) proposée(s) à valider dans l'app")
            except Exception as e:  # une leçon manquée ne bloque pas le flash
                problemes.append(f"Proposition de leçons en échec ({type(e).__name__})")
        avis = base.sources_avis()
        exclus = apprentissage.domaines_exclus(avis)
        contexte = apprentissage.contexte(base.consignes_actives(), base.lecons("validee"), retours, avis)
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
        brut, urls_vues = recherche.lancer(claude, cfg, periode, resultats_exa, contexte, exclus)
        problemes += [str(p) for p in brut.get("problemes", [])][:5]
        candidats, pb = controles.filtrer_candidats(brut["candidats"], periode, urls_vues, noms_interdits, exclus, historique)
        problemes += pb
        print(f"{len(brut['candidats'])} candidats remontés, {len(candidats)} après contrôles")
        compteur.verifier()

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
            "periode_debut": periode.debut.isoformat(), "periode_fin": periode.fin.isoformat(),
            "envoi_prevu": periode.envoi.isoformat(), "diffusion": flash["diffusion"],
            "a_la_une": flash["a_la_une"], "a_venir": flash["a_venir"], "problemes": problemes,
            "usage": compteur.resume(), "cout_estime": compteur.cout, "nom_fichier": nom,
        })
        base.enregistrer_signaux(flash_id, lignes_signaux(flash, candidats, rediges))
        sujet = f"{'TEST – ' if test else ''}Flash veille – {cfg.nom_theme_court} – n° {periode.numero:02d} – {periode.envoi:%d/%m/%Y} (brouillon)"
        corps = mail.corps_brouillon(periode, flash, problemes, compteur.cout, env("URL_APP_RETOURS", False), test)
        print(corps)
        if not sans_mail:
            mail.envoyer(expediteur, mdp, destinataire, cfg.adresse_pilote, sujet, corps, (nom, contenu))
            print(f"Brouillon envoyé à {destinataire}")
        base.fin_execution(ex_id, "ok", "; ".join(problemes)[:2000], flash_id, compteur.cout)
        return 0
    except Exception as e:
        detail = f"{type(e).__name__} : {e}"
        traceback.print_exc()
        base.fin_execution(ex_id, "echec", detail, flash_id, compteur.cout)
        if not sans_mail and expediteur and mdp:
            raison = "budget dépassé" if isinstance(e, BudgetDepasse) else "erreur"
            try:
                mail.envoyer(expediteur, mdp, destinataire, cfg.adresse_pilote,
                             f"Flash veille : échec du flash n° {periode.numero:02d} ({raison})",
                             f"Le flash n° {periode.numero:02d} ({periode.libelle}) n'a pas pu être produit.\n"
                             f"Cause : {detail[:500]}\nCoût engagé : {compteur.cout:.2f} $.\n"
                             "Relance possible depuis GitHub : Actions → Flash veille → Run workflow, mode « force ».\n")
            except Exception:
                traceback.print_exc()
        return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Agent Flash veille RDI")
    p.add_argument("--mode", choices=["auto", "test", "force"], default="auto")
    p.add_argument("--sans-mail", action="store_true", help="produit le Word sans l'envoyer")
    p.add_argument("--date", type=date.fromisoformat, default=None, help="simuler un autre jour (AAAA-MM-JJ)")
    a = p.parse_args(argv)
    return executer(a.mode, a.date, a.sans_mail)


if __name__ == "__main__":
    sys.exit(main())
