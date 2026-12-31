"""Contrôles en code : ce que le modèle propose est vérifié avant d'entrer dans le flash."""

from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date, timedelta

from .calendrier import Periode
from .config import ETIQUETTES, HORIZONS, HORS_PROGRAMME, NIVEAUX, Config
from .exa import domaine


def normaliser_url(url: str) -> str:
    url = (url or "").strip().split("#")[0]
    url = re.sub(r"^http://", "https://", url)
    url = re.sub(r"://www\.", "://", url)
    return url.rstrip("/")


def lire_date(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def sans_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def cite_un_nom_interdit(texte: str, noms: list[str]) -> str | None:
    t = sans_accents(texte)
    for nom in noms:
        n = sans_accents(nom).strip()
        if n and re.search(r"\b" + re.escape(n) + r"\b", t):
            return nom
    return None


def texte_complet(d: dict) -> str:
    morceaux = []

    def parcourir(o):
        if isinstance(o, dict):
            for v in o.values():
                parcourir(v)
        elif isinstance(o, list):
            for v in o:
                parcourir(v)
        elif isinstance(o, str):
            morceaux.append(o)

    parcourir(d)
    return " ".join(morceaux)


def filtrer_candidats(candidats: list[dict], periode: Periode, urls_vues: set[str], noms_interdits: list[str],
                      domaines_exclus: list[str], historique: list[dict]) -> tuple[list[dict], list[str]]:
    """historique : signaux des flashs précédents, avec 'titre' et 'sources'."""
    vues = {normaliser_url(u) for u in urls_vues}
    exclus = {d.lower() for d in domaines_exclus}
    urls_passees = {normaliser_url(s.get("url", "")) for h in historique for s in h.get("sources") or []}
    titres_passes = [sans_accents(h.get("titre", "")) for h in historique]
    gardes, problemes = [], []
    for c in candidats:
        titre = c.get("titre", "(sans titre)")
        nom = cite_un_nom_interdit(texte_complet(c), noms_interdits)
        if nom:
            problemes.append(f"Candidat écarté (nom confidentiel) : « {titre[:60]} »")
            continue
        sources = []
        for s in c.get("sources") or []:
            u = normaliser_url(s.get("url", ""))
            if not u.startswith("https://"):
                continue
            if u not in vues:
                problemes.append(f"Source non vérifiée retirée : {u[:80]}")
                continue
            if domaine(u) in exclus:
                continue
            sources.append({**s, "url": s["url"].strip()})
        if not sources:
            problemes.append(f"Candidat écarté (aucune source vérifiée) : « {titre[:60]} »")
            continue
        d = lire_date(c.get("date_evenement"))
        if d is None:
            dates = sorted(x for x in (lire_date(s.get("date")) for s in sources) if x)
            d = next((x for x in dates if periode.contient(x)), None)
        if d is None or not periode.contient(d):
            problemes.append(f"Candidat écarté (hors période) : « {titre[:60]} »")
            continue
        if any(normaliser_url(s["url"]) in urls_passees for s in sources) or any(
            difflib.SequenceMatcher(None, sans_accents(titre), t).ratio() > 0.82 for t in titres_passes
        ):
            problemes.append(f"Candidat écarté (déjà publié) : « {titre[:60]} »")
            continue
        gardes.append({**c, "date_evenement": d.isoformat(), "sources": sources})
    return gardes, problemes


def _niveau(v: str) -> str | None:
    v = sans_accents(v)
    for n in NIVEAUX:
        if sans_accents(n) in v:
            return n
    return None


def _etiquette(v: str) -> str:
    v = sans_accents(v)
    for e in ETIQUETTES:
        if sans_accents(e) in v:
            return e
    return "Fait"


def _horizon(v: str) -> str:
    v = sans_accents(v)
    for h in HORIZONS:
        if h in v:
            return h
    return "moyen"


def verifier_flash(brouillon: dict, cfg: Config, periode: Periode, candidats: list[dict],
                   noms_interdits: list[str]) -> tuple[dict, list[str]]:
    """Normalise et vérifie le flash rédigé. Renvoie le flash prêt pour le gabarit et les problèmes."""
    problemes: list[str] = []
    urls_ok = {normaliser_url(s["url"]): s for c in candidats for s in c["sources"]}
    limite_action = periode.envoi + timedelta(days=1)
    signaux = []
    for s in brouillon.get("signaux") or []:
        titre = (s.get("titre") or "").strip()
        if not titre:
            continue
        if cite_un_nom_interdit(texte_complet(s), noms_interdits):
            problemes.append(f"Signal retiré (nom confidentiel) : « {titre[:60]} »")
            continue
        niveau = _niveau(s.get("niveau", "")) or "Pour info"
        sources = []
        for src in s.get("sources") or []:
            u = normaliser_url(src.get("url", ""))
            if u in urls_ok:
                ref = urls_ok[u]
                d = lire_date(src.get("date")) or lire_date(ref.get("date"))
                sources.append({"nom": src.get("nom") or ref.get("nom") or domaine(u), "url": ref["url"],
                                "date": d.isoformat() if d else None})
        if not sources:
            problemes.append(f"Signal retiré (sources absentes de la collecte) : « {titre[:60]} »")
            continue
        prog = cfg.programme_par_code(s.get("programme", ""))
        action = s.get("action") or None
        if isinstance(action, dict) and not (action.get("texte") or "").strip():
            action = None
        if niveau == "À agir":
            raisons = []
            if len({domaine(x["url"]) for x in sources}) < 2:
                raisons.append("une seule source indépendante")
            if prog is None:
                raisons.append("aucun programme")
            if not action:
                raisons.append("aucune action")
            if raisons:
                niveau = "À surveiller"
                problemes.append(f"« {titre[:50]} » passé de « À agir » à « À surveiller » : {', '.join(raisons)}")
        if action:
            dt = lire_date(action.get("date"))
            if dt is None or dt < limite_action:
                dt = periode.envoi + timedelta(days=14)
            dest = (action.get("destinataire") or "").strip()
            if not dest:
                dest = f"le chef du programme « {prog['intitule']} »" if prog else "le pilote de la veille"
            action = {"texte": action["texte"].strip().rstrip("."), "destinataire": dest, "date": dt.isoformat()}
        if niveau == "Pour info":
            action = None
        signaux.append({
            "niveau": niveau,
            "titre": titre,
            "texte": (s.get("texte") or "").strip(),
            "sources": sources[:3],
            "etiquette": _etiquette(s.get("etiquette", "")),
            "domaine": (s.get("domaine") or "").strip(),
            "horizon": _horizon(s.get("horizon", "")),
            "programme_code": prog["code"] if prog else None,
            "programme": prog["intitule"] if prog else HORS_PROGRAMME,
            "action": action,
            "une": bool(s.get("a_la_une")),
        })
    ordre = {n: i for i, n in enumerate(NIVEAUX)}
    signaux.sort(key=lambda x: (not x["une"], ordre[x["niveau"]]))
    une = signaux[0] if signaux else None
    signaux.sort(key=lambda x: ordre[x["niveau"]])
    if len(signaux) > cfg.limites["signaux_max"]:
        problemes.append(f"{len(signaux) - cfg.limites['signaux_max']} signal(aux) en trop retiré(s)")
        signaux = signaux[: cfg.limites["signaux_max"]]
        if une not in signaux:
            une = signaux[0]
    for i, s in enumerate(signaux, 1):
        s["rang"] = i
        s["une"] = s is une

    a_venir = []
    for e in brouillon.get("a_venir") or []:
        d = lire_date(e.get("date"))
        if d and periode.envoi < d <= periode.envoi + timedelta(days=42) and (e.get("evenement") or "").strip():
            a_venir.append({"date": d.isoformat(), "evenement": e["evenement"].strip().rstrip("."), "url": e.get("url")})
    a_venir.sort(key=lambda x: x["date"])

    diffusion = "Restreint" if "restreint" in sans_accents(brouillon.get("diffusion", "")) else cfg.brut["pilote"]["diffusion_par_defaut"]
    une_texte = (brouillon.get("a_la_une") or {}).get("texte", "").strip() if isinstance(brouillon.get("a_la_une"), dict) else ""
    flash = {
        "signaux": signaux,
        "a_la_une": {"rang": une["rang"], "texte": une_texte or une["texte"]} if une else None,
        "a_venir": a_venir[:6],
        "diffusion": diffusion,
        "actions": [
            {"destinataire": s["action"]["destinataire"], "texte": s["action"]["texte"], "date": s["action"]["date"], "rang": s["rang"]}
            for s in signaux if s["action"]
        ],
    }
    return flash, problemes
