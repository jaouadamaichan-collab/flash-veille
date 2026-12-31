"""Faux client Supabase en mémoire, suffisant pour les requêtes de l'agent et de l'app."""

from __future__ import annotations

import copy
import itertools
import re
from pathlib import Path
from types import SimpleNamespace

SCHEMA = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text()


def _non_nulles() -> dict[str, set[str]]:
    """Colonnes NOT NULL de chaque table, lues dans sql/schema.sql (hors identifiants générés)."""
    sortie = {}
    for table, bloc in re.findall(r"create table if not exists (\w+) \((.*?)\n\);", SCHEMA, re.S):
        cols = set()
        for ligne in bloc.splitlines():
            l = ligne.strip()
            if "not null" in l and "generated always" not in l and not l.startswith("--"):
                cols.add(l.split()[0])
        sortie[table] = cols
    return sortie


NON_NULLES = _non_nulles()


class ErreurPostgrest(Exception):
    pass


class Requete:
    def __init__(self, base, table):
        self.base, self.table, self.filtres = base, table, []
        self.op, self.valeurs, self.ordre, self.limite, self.colonnes, self.compte = "select", None, None, None, "*", None
        self.conflit = None

    # Construction
    def select(self, colonnes="*", count=None):
        self.op, self.colonnes, self.compte = "select", colonnes, count
        return self

    def insert(self, valeurs):
        self.op, self.valeurs = "insert", valeurs
        return self

    def update(self, valeurs):
        self.op, self.valeurs = "update", valeurs
        return self

    def upsert(self, valeurs, on_conflict=None):
        self.op, self.valeurs, self.conflit = "upsert", valeurs, on_conflict
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, c, v):
        self.filtres.append(lambda r: r.get(c) == v)
        return self

    def neq(self, c, v):
        self.filtres.append(lambda r: r.get(c) != v)
        return self

    def in_(self, c, vs):
        vs = list(vs)
        self.filtres.append(lambda r: r.get(c) in vs)
        return self

    def order(self, c, desc=False):
        self.ordre = (c, desc)
        return self

    def limit(self, n):
        self.limite = n
        return self

    # Exécution
    def _lignes(self):
        return [r for r in self.base.tables.setdefault(self.table, []) if all(f(r) for f in self.filtres)]

    def execute(self):
        t = self.base.tables.setdefault(self.table, [])
        if self.op == "insert":
            lignes = self.valeurs if isinstance(self.valeurs, list) else [self.valeurs]
            if isinstance(self.valeurs, list) and len(lignes) > 1:
                # Comme PostgREST : une colonne absente d'une ligne d'une insertion groupée vaut NULL
                colonnes = set().union(*lignes)
                lignes = [{**{k: None for k in colonnes}, **l} for l in lignes]
            sortie = []
            for l in lignes:
                for col in NON_NULLES.get(self.table, ()):
                    if col in l and l[col] is None:
                        raise ErreurPostgrest(f'null value in column "{col}" of relation "{self.table}" violates not-null constraint')
                l = {**self.base.defauts.get(self.table, {}), **copy.deepcopy(l)}
                l.setdefault("version" if self.table == "flash_parametres" else "id", next(self.base.ids))
                t.append(l)
                sortie.append(l)
            return SimpleNamespace(data=copy.deepcopy(sortie), count=None)
        if self.op == "upsert":
            cle = self.conflit or ("domaine" if self.table == "flash_sources_avis" else "id")
            lignes = self.valeurs if isinstance(self.valeurs, list) else [self.valeurs]
            for l in lignes:
                existant = next((r for r in t if r.get(cle) == l.get(cle)), None)
                if existant:
                    existant.update(copy.deepcopy(l))
                else:
                    Requete(self.base, self.table).insert(l).execute()
            return SimpleNamespace(data=lignes, count=None)
        if self.op == "update":
            lignes = self._lignes()
            for r in lignes:
                r.update(copy.deepcopy(self.valeurs))
            return SimpleNamespace(data=copy.deepcopy(lignes), count=None)
        if self.op == "delete":
            for r in self._lignes():
                t.remove(r)
            return SimpleNamespace(data=[], count=None)
        lignes = copy.deepcopy(self._lignes())
        if self.ordre:
            c, desc = self.ordre
            lignes.sort(key=lambda r: (r.get(c) is None, r.get(c)), reverse=desc)
        if self.limite is not None:
            lignes = lignes[: self.limite]
        m = re.search(r"flash_signaux\(([^)]*)\)", self.colonnes or "")
        if m and self.table == "flash_retours":
            sig = {s["id"]: s for s in self.base.tables.get("flash_signaux", [])}
            for l in lignes:
                l["flash_signaux"] = copy.deepcopy(sig.get(l["signal_id"]))
        return SimpleNamespace(data=lignes, count=len(lignes))


class FauxSupabase:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        self.ids = itertools.count(1)
        self.defauts = {
            "flash_editions": {"statut": "brouillon", "problemes": [], "a_venir": [], "envoye_le": None, "note_globale": None,
                               "commentaire": None, "cree_le": "2027-01-12T18:50:00+00:00", "cout_estime": 0,
                               "votes_oui": None, "votes_non": None, "version": 1, "version_de": None},
            "flash_signaux": {"publie": None, "a_la_une": False, "rang": None, "niveau": None, "action": None, "relu_par": None,
                              "etiquette": None, "domaine": None, "horizon": None, "programme": None, "programme_code": None},
            "flash_retours": {"maj_le": "2027-01-13T08:00:00+00:00", "niveau_corrige": None, "programme_corrige": None,
                              "action_pertinente": None, "commentaire": None},
            "flash_lecons": {"statut": "proposee", "retours_vus": 0, "justification": None, "portee": "tous"},
            "flash_consignes": {"active": True, "portee": "tous"},
            "flash_parametres": {"commentaire": None, "cree_le": "2027-01-01T10:00:00+00:00"},
            "flash_executions": {"debut": "2027-01-12T18:45:00+00:00", "statut": "en_cours", "message": None, "cout_estime": None},
        }

    def table(self, nom):
        return Requete(self, nom)
