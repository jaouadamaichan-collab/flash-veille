"""Calendrier des flashs : un mardi de collecte tous les 14 jours à partir de la date de référence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


@dataclass(frozen=True)
class Periode:
    numero: int            # 0 pour un test
    debut: date            # mercredi
    fin: date              # mardi de collecte (inclus)
    envoi: date            # jeudi d'envoi aux lecteurs
    prochain_envoi: date

    @property
    def libelle(self) -> str:
        return f"du {self.debut:%d/%m/%Y} au {self.fin:%d/%m/%Y}"

    def contient(self, d: date) -> bool:
        return self.debut <= d <= self.fin


def aujourdhui(fuseau: str) -> date:
    return datetime.now(ZoneInfo(fuseau)).date()


def periode_pour(collecte: date, reference: date, jours: int = 14, numero: int | None = None) -> Periode:
    if numero is None:
        numero = (collecte - reference).days // jours + 1
    return Periode(
        numero=numero,
        debut=collecte - timedelta(days=jours - 1),
        fin=collecte,
        envoi=collecte + timedelta(days=2),
        prochain_envoi=collecte + timedelta(days=2 + jours),
    )


def est_jour_de_collecte(d: date, reference: date, jours: int = 14) -> bool:
    ecart = (d - reference).days
    return ecart >= 0 and ecart % jours == 0


def periode_du_jour(d: date, reference: date, jours: int = 14) -> Periode | None:
    """Période dont le mardi de collecte est d, ou None si d n'est pas un jour de collecte."""
    if not est_jour_de_collecte(d, reference, jours):
        return None
    return periode_pour(d, reference, jours)


def periode_de_test(d: date, jours: int = 14) -> Periode:
    """Test : les 14 jours qui se terminent la veille de d, numéro 00, envoi fictif à d + 2."""
    return periode_pour(d - timedelta(days=1), d, jours, numero=0)


def prochaine_collecte(d: date, reference: date, jours: int = 14) -> date:
    if d <= reference:
        return reference
    reste = (d - reference).days % jours
    return d if reste == 0 else d + timedelta(days=jours - reste)
