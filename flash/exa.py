"""Recherche Exa : découverte de pages publiées pendant la période (communiqués, documents techniques, presse)."""

from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlparse

import requests

URL = "https://api.exa.ai/search"
COUT_PAR_REQUETE = 0.007  # 7 $ les 1 000 requêtes, 10 résultats avec contenus


def domaine(url: str) -> str:
    hote = (urlparse(url).hostname or "").lower()
    return hote[4:] if hote.startswith("www.") else hote


def construire_requetes(theme: dict, maximum: int) -> list[str]:
    """Requêtes en langage naturel, en anglais et en français, puis par acteur suivi."""
    requetes: list[str] = []
    for mot in theme.get("mots_cles_en", []):
        requetes.append(f"gas distribution network news: {mot}")
    for mot in theme.get("mots_cles_fr", []):
        requetes.append(f"actualité réseau de distribution de gaz : {mot}")
    acteurs = theme.get("acteurs_suivis", [])
    for i in range(0, len(acteurs), 4):
        groupe = ", ".join(acteurs[i : i + 4])
        requetes.append(f"announcement by {groupe} on {theme['nom']} (biomethane, hydrogen, gas grid)")
    # Alterne les langues pour couvrir les deux si le plafond est bas
    en = [r for r in requetes if r.startswith("gas")]
    fr = [r for r in requetes if r.startswith("actualité")]
    autres = [r for r in requetes if r not in en and r not in fr]
    melange: list[str] = []
    for i in range(max(len(en), len(fr), len(autres))):
        for liste in (en, fr, autres):
            if i < len(liste):
                melange.append(liste[i])
    return melange[:maximum]


class Exa:
    def __init__(self, cle: str, session: requests.Session | None = None):
        self.cle = cle
        self.session = session or requests.Session()
        self.requetes = 0

    def chercher(self, requete: str, debut: date, fin: date, exclure: list[str] | None = None, n: int = 8) -> list[dict]:
        corps = {
            "query": requete,
            "type": "auto",
            "numResults": n,
            "startPublishedDate": f"{debut.isoformat()}T00:00:00.000Z",
            "endPublishedDate": f"{(fin + timedelta(days=1)).isoformat()}T00:00:00.000Z",
            "contents": {"highlights": {"numSentences": 3, "highlightsPerUrl": 2}},
        }
        if exclure:
            corps["excludeDomains"] = exclure
        r = self.session.post(URL, json=corps, headers={"x-api-key": self.cle}, timeout=60)
        self.requetes += 1
        r.raise_for_status()
        sortie = []
        for res in r.json().get("results", []):
            if not res.get("url"):
                continue
            sortie.append(
                {
                    "titre": (res.get("title") or "").strip(),
                    "url": res["url"],
                    "date": (res.get("publishedDate") or "")[:10],
                    "extraits": [h.strip() for h in res.get("highlights") or []][:2],
                }
            )
        return sortie

    @property
    def cout(self) -> float:
        return self.requetes * COUT_PAR_REQUETE


def collecter(exa: Exa, theme: dict, debut: date, fin: date, maximum: int, exclure: list[str]) -> tuple[list[dict], list[str]]:
    """Renvoie les résultats dédoublonnés par URL et la liste des problèmes rencontrés."""
    vus: dict[str, dict] = {}
    problemes: list[str] = []
    for requete in construire_requetes(theme, maximum):
        try:
            for res in exa.chercher(requete, debut, fin, exclure):
                vus.setdefault(res["url"], res)
        except requests.RequestException as e:
            problemes.append(f"Exa : requête « {requete[:60]} » en échec ({type(e).__name__})")
            if len(problemes) >= 3:
                problemes.append("Exa : trop d'échecs, recherche Exa interrompue")
                break
    return list(vus.values()), problemes
