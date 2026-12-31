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
        return self.c.table("executions").insert({"mode": mode}).execute().data[0]["id"]

    def fin_execution(self, ex_id: int, statut: str, message: str = "", flash_id: int | None = None, cout: float | None = None) -> None:
        self.c.table("executions").update(
            {"fin": maintenant(), "statut": statut, "message": message[:2000], "flash_id": flash_id, "cout_estime": cout}
        ).eq("id", ex_id).execute()

    # Flashs
    def flash_existe(self, numero: int) -> bool:
        r = self.c.table("flashs").select("id").eq("numero", numero).eq("mode", "normal").execute()
        return bool(r.data)

    def enregistrer_flash(self, ligne: dict) -> int:
        return self.c.table("flashs").insert(ligne).execute().data[0]["id"]

    def enregistrer_signaux(self, flash_id: int, lignes: list[dict]) -> None:
        if lignes:
            self.c.table("signaux").insert([{**l, "flash_id": flash_id} for l in lignes]).execute()

    def historique(self, n_flashs: int = 8) -> list[dict]:
        """Signaux retenus des derniers flashs normaux non abandonnés (pour ne pas les reproposer)."""
        f = (self.c.table("flashs").select("id").eq("mode", "normal").neq("statut", "abandonne")
             .order("numero", desc=True).limit(n_flashs).execute().data)
        ids = [x["id"] for x in f]
        if not ids:
            return []
        r = (self.c.table("signaux").select("titre, sources, publie").in_("flash_id", ids).eq("retenu", True)
             .order("id", desc=True).execute().data)
        return [s for s in r if s.get("publie") is not False]

    # Apprentissage
    def retours(self, limite: int = 60) -> list[dict]:
        r = (self.c.table("retours")
             .select("verdict, niveau_corrige, programme_corrige, action_pertinente, commentaire, maj_le, "
                     "signaux(titre, niveau, programme, etiquette, sources, retenu, action)")
             .order("maj_le", desc=True).limit(limite).execute().data)
        return r

    def nombre_retours(self) -> int:
        r = self.c.table("retours").select("id", count="exact").execute()
        return r.count or 0

    def sources_avis(self) -> list[dict]:
        return self.c.table("sources_avis").select("*").execute().data

    def consignes_actives(self) -> list[str]:
        r = self.c.table("consignes").select("texte").eq("active", True).order("id").execute().data
        return [x["texte"] for x in r]

    def lecons(self, statut: str) -> list[dict]:
        return self.c.table("lecons").select("*").eq("statut", statut).order("id").execute().data

    def retours_vus_derniere_proposition(self) -> int:
        r = self.c.table("lecons").select("retours_vus").order("id", desc=True).limit(1).execute().data
        return r[0]["retours_vus"] if r else 0

    def ajouter_lecons(self, lecons: list[dict], retours_vus: int) -> None:
        if lecons:
            self.c.table("lecons").insert(
                [{"texte": l["texte"], "justification": l.get("justification"), "retours_vus": retours_vus} for l in lecons]
            ).execute()
