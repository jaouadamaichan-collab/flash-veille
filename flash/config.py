"""Lecture de config/parametres.yaml."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "config" / "parametres.yaml"
GABARIT = RACINE / "gabarit" / "Gabarit_Flash_veille.docx"

NIVEAUX = ("À agir", "À surveiller", "Pour info")
ETIQUETTES = ("Fait", "Déduction", "Hypothèse")
HORIZONS = ("court", "moyen", "long")
HORS_PROGRAMME = "hors programme"

# Ce que le pilote peut modifier depuis l'app (versionné dans flash_parametres).
# Tout le reste (adresse, calendrier, modèles, plafonds) reste verrouillé dans ce dépôt.
LISTES_THEME = ("mots_cles_fr", "mots_cles_en", "questions", "acteurs_suivis", "sources_prioritaires")
MAX_ELEMENTS = {"mots_cles_fr": 15, "mots_cles_en": 15, "questions": 6, "acteurs_suivis": 30, "sources_prioritaires": 20}
MAX_TEXTE = 400


@dataclass
class Config:
    brut: dict

    @classmethod
    def charger(cls, chemin: Path = FICHIER) -> "Config":
        with open(chemin, encoding="utf-8") as f:
            brut = yaml.safe_load(f)
        cfg = cls(brut)
        cfg.verifier()
        return cfg

    def verifier(self) -> None:
        if self.brut["theme_actif"] not in self.brut["themes"]:
            raise ValueError(f"theme_actif {self.brut['theme_actif']!r} absent de la liste des thèmes")
        codes = [p["code"] for p in self.brut["programmes"]]
        for t in self.brut["themes"].values():
            for p in t.get("programmes", []):
                if p not in codes:
                    raise ValueError(f"Programme {p} inconnu dans un thème")
        if "@" not in self.adresse_pilote:
            raise ValueError("Adresse du pilote invalide")

    # Paramètres modifiables
    def parametres_modifiables(self) -> dict:
        b = self.brut
        return {
            "pilote_nom": b["pilote"]["nom"],
            "lien_flashs_precedents": b["pilote"]["lien_flashs_precedents"],
            "theme_actif": b["theme_actif"],
            "themes": b["themes"],
            "programmes": b["programmes"],
            "reperes_pilote": b.get("reperes_pilote", []),
        }

    def avec_parametres(self, contenu: dict | None) -> "Config":
        """Applique une version de paramètres enregistrée dans l'app, après validation."""
        if not contenu:
            return self
        erreurs = valider_parametres(contenu)
        if erreurs:
            raise ValueError("Paramètres de l'app invalides : " + " ; ".join(erreurs))
        brut = copy.deepcopy(self.brut)
        brut["pilote"]["nom"] = contenu["pilote_nom"]
        brut["pilote"]["lien_flashs_precedents"] = contenu["lien_flashs_precedents"]
        for cle in ("theme_actif", "themes", "programmes", "reperes_pilote"):
            brut[cle] = copy.deepcopy(contenu[cle])
        cfg = Config(brut)
        cfg.verifier()
        return cfg

    # Raccourcis
    @property
    def date_reference(self) -> date:
        d = self.brut["calendrier"]["date_reference"]
        return d if isinstance(d, date) else date.fromisoformat(str(d))

    @property
    def periode_jours(self) -> int:
        return int(self.brut["calendrier"]["periode_jours"])

    @property
    def fuseau(self) -> str:
        return self.brut["calendrier"]["fuseau"]

    @property
    def adresse_pilote(self) -> str:
        return self.brut["pilote"]["adresse"].strip().lower()

    @property
    def nom_pilote(self) -> str:
        return self.brut["pilote"]["nom"]

    @property
    def theme_code(self) -> str:
        return self.brut["theme_actif"]

    @property
    def theme(self) -> dict:
        return self.brut["themes"][self.brut["theme_actif"]]

    @property
    def nom_theme_court(self) -> str:
        return self.theme.get("nom_court", self.theme["nom"])

    @property
    def programmes(self) -> list[dict]:
        return self.brut["programmes"]

    def intitules_programmes(self) -> list[str]:
        return [p["intitule"] for p in self.programmes]

    def programme_par_code(self, code_ou_intitule: str) -> dict | None:
        v = (code_ou_intitule or "").strip().lower()
        for p in self.programmes:
            if v in (p["code"].lower(), p["intitule"].lower()) or v.startswith(p["code"].lower() + " "):
                return p
        return None

    @property
    def limites(self) -> dict:
        return self.brut["limites"]

    @property
    def modeles(self) -> dict:
        return self.brut["modeles"]


CODES_PROGRAMMES = ("P1", "P2", "P3", "P4", "P5")
DOMAINE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/[^\s]*)?$")


def valider_parametres(c: dict) -> list[str]:
    """Erreurs d'une version de paramètres saisie dans l'app (liste vide si tout va bien)."""
    erreurs: list[str] = []
    for cle in ("pilote_nom", "lien_flashs_precedents", "theme_actif", "themes", "programmes", "reperes_pilote"):
        if cle not in c:
            erreurs.append(f"champ manquant : {cle}")
    if erreurs:
        return erreurs
    if not isinstance(c["themes"], dict) or not c["themes"]:
        return ["au moins un thème est nécessaire"]
    if c["theme_actif"] not in c["themes"]:
        erreurs.append(f"le thème actif {c['theme_actif']!r} n'existe pas")
    codes = [p.get("code") for p in c["programmes"]]
    if tuple(codes) != CODES_PROGRAMMES:
        erreurs.append("les programmes doivent rester P1 à P5, dans cet ordre")
    for p in c["programmes"]:
        if not (p.get("intitule") or "").strip():
            erreurs.append(f"intitulé vide pour {p.get('code')}")
        if len(p.get("intitule", "")) > 120 or len(p.get("perimetre", "")) > MAX_TEXTE:
            erreurs.append(f"texte trop long pour {p.get('code')}")
    intitules = [(p.get("intitule") or "").strip().lower() for p in c["programmes"]]
    if len(set(intitules)) != len(intitules):
        erreurs.append("deux programmes ont le même intitulé")
    for code, t in c["themes"].items():
        if not re.fullmatch(r"[A-Z]", str(code)):
            erreurs.append(f"code de thème {code!r} : une lettre majuscule")
        if not (t.get("nom") or "").strip():
            erreurs.append(f"thème {code} : nom vide")
        for cle in LISTES_THEME:
            v = t.get(cle, [])
            if not isinstance(v, list):
                erreurs.append(f"thème {code} : {cle} doit être une liste")
                continue
            if len(v) > MAX_ELEMENTS[cle]:
                erreurs.append(f"thème {code} : {MAX_ELEMENTS[cle]} éléments au plus dans {cle}")
            if any(len(str(x)) > MAX_TEXTE for x in v):
                erreurs.append(f"thème {code} : élément trop long dans {cle}")
        if not (t.get("mots_cles_fr") or t.get("mots_cles_en")):
            erreurs.append(f"thème {code} : au moins un mot-clé")
        for d in t.get("sources_prioritaires", []):
            if not DOMAINE.match(str(d).lower()):
                erreurs.append(f"thème {code} : source « {d} » à écrire comme un domaine (ex. cre.fr)")
        for p in t.get("programmes", []):
            if p not in CODES_PROGRAMMES:
                erreurs.append(f"thème {code} : programme {p} inconnu")
    if len(c["reperes_pilote"]) > 10 or any(len(r) > MAX_TEXTE for r in c["reperes_pilote"]):
        erreurs.append("repères du pilote : 10 au plus, 400 caractères chacun")
    if not (c["pilote_nom"] or "").strip() or len(c["pilote_nom"]) > 80:
        erreurs.append("nom du pilote vide ou trop long")
    return erreurs
