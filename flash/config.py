"""Lecture de config/parametres.yaml."""

from __future__ import annotations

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
