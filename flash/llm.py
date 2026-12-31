"""Appels à l'API Claude : boucle des outils web côté serveur, extraction du JSON, coût estimé."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# Tarifs estimés en dollars par million de tokens (entrée, sortie). À ajuster si la grille change :
# https://platform.claude.com/docs/en/about-claude/pricing
TARIFS = {
    "opus": (5.0, 25.0),
    "sonnet": (3.0, 15.0),
    "haiku": (1.0, 5.0),
}
COUT_RECHERCHE_WEB = 0.01  # 10 $ les 1 000 recherches


class BudgetDepasse(RuntimeError):
    pass


def tarif(modele: str) -> tuple[float, float]:
    for nom, t in TARIFS.items():
        if nom in modele:
            return t
    return TARIFS["opus"]


@dataclass
class Compteur:
    budget: float
    tokens_entree: int = 0
    tokens_sortie: int = 0
    tokens_cache: int = 0
    recherches_web: int = 0
    lectures_web: int = 0
    cout_tokens: float = 0.0
    cout_exa: float = 0.0
    details: list[dict] = field(default_factory=list)

    def ajouter(self, modele: str, usage) -> None:
        u = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
        e = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
        c = u.get("cache_read_input_tokens") or 0
        s = u.get("output_tokens") or 0
        outils = u.get("server_tool_use") or {}
        rw = outils.get("web_search_requests") or 0
        lw = outils.get("web_fetch_requests") or 0
        pe, ps = tarif(modele)
        cout = (e * pe + c * pe * 0.1 + s * ps) / 1e6
        self.tokens_entree += e
        self.tokens_cache += c
        self.tokens_sortie += s
        self.recherches_web += rw
        self.lectures_web += lw
        self.cout_tokens += cout
        self.details.append({"modele": modele, "entree": e, "cache": c, "sortie": s, "recherches": rw, "lectures": lw})

    @property
    def cout(self) -> float:
        return round(self.cout_tokens + self.recherches_web * COUT_RECHERCHE_WEB + self.cout_exa, 3)

    def verifier(self) -> None:
        if self.cout > self.budget:
            raise BudgetDepasse(f"Budget de {self.budget} $ dépassé ({self.cout} $)")

    def resume(self) -> dict:
        return {
            "cout_estime": self.cout,
            "tokens_entree": self.tokens_entree,
            "tokens_cache": self.tokens_cache,
            "tokens_sortie": self.tokens_sortie,
            "recherches_web": self.recherches_web,
            "lectures_web": self.lectures_web,
            "cout_exa": round(self.cout_exa, 3),
        }


def urls_dans(objet) -> set[str]:
    """Toutes les URL présentes dans les résultats d'outils (recherche, lecture, citations), à toute profondeur."""
    trouvees: set[str] = set()

    def parcourir(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "url" and isinstance(v, str) and v.startswith("http"):
                    trouvees.add(v)
                else:
                    parcourir(v)
        elif isinstance(o, list):
            for v in o:
                parcourir(v)

    parcourir(objet)
    return trouvees


def extraire_json(texte: str) -> dict:
    """Le dernier bloc ```json``` du texte, ou à défaut le plus grand objet JSON."""
    blocs = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", texte, flags=re.S)
    candidats = list(reversed(blocs))
    if not candidats:
        debut, fin = texte.find("{"), texte.rfind("}")
        if debut != -1 and fin > debut:
            candidats = [texte[debut : fin + 1]]
    for c in candidats:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    raise ValueError("Aucun JSON lisible dans la réponse du modèle")


def texte_final(contenu: list) -> str:
    return "\n".join(b.get("text", "") for b in contenu if b.get("type") == "text")


class Claude:
    def __init__(self, cle: str, compteur: Compteur, client=None):
        if client is None:
            from anthropic import Anthropic

            client = Anthropic(api_key=cle, max_retries=4, timeout=900)
        self.client = client
        self.compteur = compteur

    def appeler(self, modele: str, systeme: str, message: str, outils: list | None = None,
                max_tokens: int = 16000, continuations_max: int = 10, plafond: float | None = None) -> tuple[str, set[str]]:
        """Renvoie le texte final et l'ensemble des URL vues dans les résultats d'outils.

        plafond : coût cumulé (en $) au-delà duquel, si le modèle est encore en train de chercher (pause_turn),
        on lui demande de conclure sans nouvel outil plutôt que de perdre le travail déjà fait.
        """
        messages: list[dict] = [{"role": "user", "content": message}]
        tout_contenu: list[dict] = []
        finaliser = False
        for _ in range(continuations_max + 1):
            kwargs = dict(model=modele, max_tokens=max_tokens, system=systeme, messages=messages)
            if outils:
                kwargs["tools"] = outils
                if finaliser:
                    kwargs["tool_choice"] = {"type": "none"}
            reponse = self.client.messages.create(**kwargs)
            self.compteur.ajouter(modele, reponse.usage)
            contenu = [b.model_dump(exclude_none=True) if hasattr(b, "model_dump") else b for b in reponse.content]
            tout_contenu.extend(contenu)
            if reponse.stop_reason != "pause_turn" or finaliser:
                break
            # Reprise du tour : renvoyer le message de l'assistant tel quel
            if messages[-1]["role"] == "assistant":
                messages[-1] = {"role": "assistant", "content": messages[-1]["content"] + contenu}
            else:
                messages.append({"role": "assistant", "content": contenu})
            if plafond is not None and self.compteur.cout >= plafond:
                finaliser = True
                messages.append({"role": "user", "content": "Budget de recherche atteint : n'utilise plus aucun outil "
                                 "et rends maintenant le bloc JSON demandé avec ce que tu as déjà trouvé."})
        urls = urls_dans([b for b in tout_contenu if b.get("type") != "text"])
        # Les citations des blocs de texte pointent elles aussi vers des pages réellement consultées
        urls |= urls_dans([b.get("citations", []) for b in tout_contenu if b.get("type") == "text"])
        return texte_final(tout_contenu), urls
