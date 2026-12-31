"""Accès Supabase (clé secrète uniquement). Toutes les lectures et écritures de l'agent passent ici."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone


def maintenant() -> str:
    return datetime.now(timezone.utc).isoformat()


def verifier_cle_serveur(cle: str) -> None:
    """Refuse la clé publique : les tables sont sous RLS sans politique, seule la clé secrète y accède."""
    if not cle:
        raise RuntimeError("SUPABASE_SERVICE_KEY manquante")
    if cle.startswith("sb_publishable_"):
        raise RuntimeError("SUPABASE_SERVICE_KEY contient la clé publique (sb_publishable_…). Utilisez la clé secrète sb_secret_….")
    if cle.startswith("eyJ"):
        try:
            charge = cle.split(".")[1]
            role = json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4))).get("role")
        except Exception:
            return
        if role != "service_role":
            raise RuntimeError("SUPABASE_SERVICE_KEY n'est pas la clé service_role. Utilisez la clé secrète.")


def connecter(url: str, cle: str):
    from supabase import create_client

    verifier_cle_serveur(cle)
    return create_client(url, cle)


class Base:
    def __init__(self, client):
        self.c = client

    # Exécutions
    def debut_execution(self, mode: str) -> int:
        return self.c.table("flash_executions").insert({"mode": mode}).execute().data[0]["id"]

    def fin_execution(self, ex_id: int, statut: str, message: str = "", flash_id: int | None = None, cout: float | None = None) -> None:
        self.c.table("flash_executions").update(
            {"fin": maintenant(), "statut": statut, "message": message[:2000], "edition_id": flash_id, "cout_estime": cout}
        ).eq("id", ex_id).execute()

    # Flashs
    def flash_existe(self, numero: int) -> bool:
        r = self.c.table("flash_editions").select("id").eq("numero", numero).eq("mode", "normal").execute()
        return bool(r.data)

    def enregistrer_flash(self, ligne: dict) -> int:
        return self.c.table("flash_editions").insert(ligne).execute().data[0]["id"]

    def supprimer_edition(self, edition_id: int) -> None:
        """Retire une édition inachevée (mail non parti) pour que le rattrapage du mercredi la refasse."""
        self.c.table("flash_signaux").delete().eq("edition_id", edition_id).execute()
        self.c.table("flash_executions").update({"edition_id": None}).eq("edition_id", edition_id).execute()
        self.c.table("flash_editions").delete().eq("id", edition_id).execute()

    def enregistrer_signaux(self, flash_id: int, lignes: list[dict]) -> None:
        """Insertion groupée. PostgREST met NULL (et non la valeur par défaut) dans une colonne absente d'une
        des lignes : toutes les lignes reçoivent donc les mêmes colonnes."""
        if not lignes:
            return
        defauts = {"a_la_une": False, "sources": [], "retenu": False}
        colonnes = set().union(*lignes)
        completes = [{**{k: defauts.get(k) for k in colonnes}, **l, "edition_id": flash_id} for l in lignes]
        self.c.table("flash_signaux").insert(completes).execute()

    def historique(self, n_flashs: int = 8, sauf_numero: int | None = None) -> list[dict]:
        """Signaux retenus des derniers flashs normaux non abandonnés (pour ne pas les reproposer).
        sauf_numero : flash en cours de réécriture, dont les signaux ne comptent pas comme déjà publiés."""
        f = (self.c.table("flash_editions").select("id, numero").eq("mode", "normal").neq("statut", "abandonne")
             .order("numero", desc=True).limit(n_flashs * 3).execute().data)
        numeros = sorted({x["numero"] for x in f if x["numero"] != sauf_numero}, reverse=True)[:n_flashs]
        ids = [x["id"] for x in f if x["numero"] in numeros]
        if not ids:
            return []
        r = (self.c.table("flash_signaux").select("titre, sources, publie").in_("edition_id", ids).eq("retenu", True)
             .order("id", desc=True).execute().data)
        return [s for s in r if s.get("publie") is not False]

    # Apprentissage
    def retours(self, theme_code: str | None = None, limite: int = 60) -> list[dict]:
        """Retours du pilote, du plus récent au plus ancien ; limités au thème donné s'il y en a un."""
        r = (self.c.table("flash_retours")
             .select("verdict, niveau_corrige, programme_corrige, action_pertinente, commentaire, maj_le, "
                     "flash_signaux(titre, niveau, programme, etiquette, sources, retenu, action, theme_code)")
             .order("maj_le", desc=True).limit(400).execute().data)
        for x in r:
            x["signaux"] = x.pop("flash_signaux", None) or {}
        if theme_code:
            r = [x for x in r if x["signaux"].get("theme_code") == theme_code]
        return r[:limite]

    def nombre_retours(self) -> int:
        r = self.c.table("flash_retours").select("id", count="exact").execute()
        return r.count or 0

    def sources_avis(self) -> list[dict]:
        return self.c.table("flash_sources_avis").select("*").execute().data

    def consignes_actives(self, theme_code: str) -> list[str]:
        r = self.c.table("flash_consignes").select("texte, portee").eq("active", True).order("id").execute().data
        return [x["texte"] for x in r if x["portee"] in ("tous", theme_code)]

    def lecons(self, statut: str, theme_code: str | None = None) -> list[dict]:
        r = self.c.table("flash_lecons").select("*").eq("statut", statut).order("id").execute().data
        return [x for x in r if theme_code is None or x["portee"] in ("tous", theme_code)]

    def retours_vus_derniere_proposition(self) -> int:
        r = self.c.table("flash_lecons").select("retours_vus").order("id", desc=True).limit(1).execute().data
        return r[0]["retours_vus"] if r else 0

    def ajouter_lecons(self, lecons: list[dict], retours_vus: int, portee: str) -> None:
        if lecons:
            self.c.table("flash_lecons").insert(
                [{"texte": l["texte"], "justification": l.get("justification"), "retours_vus": retours_vus, "portee": portee}
                 for l in lecons]
            ).execute()

    # Paramètres versionnés
    def parametres_courants(self) -> tuple[int | None, dict | None]:
        r = self.c.table("flash_parametres").select("*").order("version", desc=True).limit(1).execute().data
        return (r[0]["version"], r[0]["contenu"]) if r else (None, None)

    def enregistrer_parametres(self, contenu: dict, commentaire: str = "") -> int:
        from .config import valider_parametres

        erreurs = valider_parametres(contenu)
        if erreurs:
            raise ValueError(" ; ".join(erreurs))
        return self.c.table("flash_parametres").insert({"contenu": contenu, "commentaire": commentaire or None}).execute().data[0]["version"]

    def versions_parametres(self, limite: int = 30) -> list[dict]:
        return self.c.table("flash_parametres").select("*").order("version", desc=True).limit(limite).execute().data

    # Notation du flash précédent (rappel)
    def derniere_edition(self, avant_numero: int | None = None) -> dict | None:
        """Dernière édition normale (dernière version du numéro le plus récent)."""
        r = self.c.table("flash_editions").select("*").eq("mode", "normal").execute().data
        if avant_numero is not None:
            r = [x for x in r if x["numero"] < avant_numero]
        r.sort(key=lambda x: (x["numero"], x.get("version") or 1), reverse=True)
        return r[0] if r else None

    # Réécriture d'un brouillon
    def edition(self, edition_id: int) -> dict | None:
        r = self.c.table("flash_editions").select("*").eq("id", edition_id).execute().data
        return r[0] if r else None

    def signaux_edition(self, edition_id: int) -> list[dict]:
        return self.c.table("flash_signaux").select("*").eq("edition_id", edition_id).order("id").execute().data

    def retours_signaux(self, ids: list[int]) -> dict[int, dict]:
        if not ids:
            return {}
        return {r["signal_id"]: r for r in self.c.table("flash_retours").select("*").in_("signal_id", ids).execute().data}

    def prochaine_version(self, numero: int, mode: str) -> int:
        r = self.c.table("flash_editions").select("version").eq("numero", numero).eq("mode", mode).execute().data
        return max((x.get("version") or 1 for x in r), default=0) + 1

    def avancement_notation(self, edition_id: int) -> tuple[int, int]:
        """(signaux retenus notés, signaux retenus) pour une édition."""
        sig = self.c.table("flash_signaux").select("id").eq("edition_id", edition_id).eq("retenu", True).execute().data
        ids = [s["id"] for s in sig]
        if not ids:
            return 0, 0
        notes = self.c.table("flash_retours").select("signal_id").in_("signal_id", ids).execute().data
        return len({n["signal_id"] for n in notes}), len(ids)
