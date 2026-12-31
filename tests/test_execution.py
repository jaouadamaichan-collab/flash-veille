"""Exécution complète hors ligne : faux Supabase, faux Claude, faux Exa, faux Gmail."""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from flash import apprentissage, db, exa, llm, mail, run

from .exemples import URLS_VUES, candidats_bruts, flash_redige
from .fake_supabase import FauxSupabase

SCHEMA = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text()


def colonnes(table: str) -> set[str]:
    bloc = re.search(rf"create table if not exists {table} \((.*?)\n\);", SCHEMA, re.S).group(1)
    return {l.strip().split()[0] for l in bloc.splitlines() if l.strip() and not l.strip().startswith("--")}


class FauxClaude:
    def __init__(self, cle, compteur):
        self.compteur = compteur
        self.systemes = []

    def appeler(self, modele, systeme, message, outils=None, max_tokens=0):
        self.systemes.append((modele, systeme, message, outils))
        self.compteur.ajouter(modele, {"input_tokens": 1000, "output_tokens": 100})
        if outils:
            return "```json\n" + json.dumps({"candidats": candidats_bruts(), "a_venir": [], "problemes": ["PDF CRE illisible"]}) + "\n```", set(URLS_VUES)
        if "leçons" in systeme:
            return '```json\n{"lecons": [{"texte": "Privilégier les sources primaires", "justification": "2 retours"}]}\n```', set()
        return "```json\n" + json.dumps(flash_redige()) + "\n```", set()


@pytest.fixture
def env(monkeypatch, tmp_path):
    faux = FauxSupabase()
    envoyes = []
    for k, v in {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_SERVICE_KEY": "sb_secret_x", "ANTHROPIC_API_KEY": "k",
                 "GMAIL_EXPEDITEUR": "jaouadamaichan@gmail.com", "GMAIL_MOT_DE_PASSE": "m",
                 "GMAIL_DESTINATAIRE": "jaouadamaichan@gmail.com", "URL_APP_RETOURS": "https://app.streamlit",
                 "NOMS_INTERDITS": "", "EXA_API_KEY": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(run, "connecter", lambda url, cle: faux)
    monkeypatch.setattr(run, "Claude", FauxClaude)
    monkeypatch.setattr(run.mail, "envoyer", lambda *a, **k: envoyes.append(a))
    monkeypatch.setattr(run, "SORTIE", tmp_path)
    return faux, envoyes, tmp_path


def test_mardi_sans_collecte_ne_fait_rien(env):
    faux, envoyes, _ = env
    assert run.executer("auto", date(2027, 1, 19), False) == 0
    assert envoyes == [] and faux.tables == {}


def test_flash_complet(env):
    faux, envoyes, sortie = env
    assert run.executer("auto", date(2027, 1, 12), False) == 0
    f = faux.tables["flashs"][0]
    assert (f["numero"], f["mode"], f["envoi_prevu"]) == (1, "normal", "2027-01-14")
    assert "PDF CRE illisible" in f["problemes"]
    retenus = [s for s in faux.tables["signaux"] if s["retenu"]]
    ecartes = [s for s in faux.tables["signaux"] if not s["retenu"]]
    assert len(retenus) == 3 and len(ecartes) == 0
    assert (sortie / f["nom_fichier"]).exists()
    (expediteur, _, destinataire, pilote, sujet, corps, piece) = envoyes[0]
    assert destinataire == pilote == "jaouadamaichan@gmail.com"
    assert sujet == "Flash veille – Gaz verts – n° 01 – 14/01/2027 (brouillon)"
    assert piece[0].endswith(".docx") and "https://app.streamlit" in corps
    assert faux.tables["executions"][0]["statut"] == "ok"
    # Un second passage le même jour ne refait pas le flash
    assert run.executer("auto", date(2027, 1, 12), False) == 0
    assert len(faux.tables["flashs"]) == 1 and len(envoyes) == 1


def test_mode_test_et_destinataire_refuse(env, monkeypatch):
    faux, envoyes, _ = env
    assert run.executer("test", date(2026, 12, 31), True) == 0
    assert faux.tables["flashs"][0]["mode"] == "test" and envoyes == []
    monkeypatch.setenv("GMAIL_DESTINATAIRE", "autre@entreprise.fr")
    with pytest.raises(mail.DestinataireRefuse):
        run.executer("test", date(2026, 12, 31), False)


def test_echec_envoie_un_mail_au_pilote(env, monkeypatch):
    faux, envoyes, _ = env

    def casse(*a, **k):
        raise llm.BudgetDepasse("Budget de 8 $ dépassé")

    monkeypatch.setattr(run.recherche, "lancer", casse)
    assert run.executer("force", date(2027, 1, 20), False) == 1
    assert faux.tables["executions"][0]["statut"] == "echec"
    assert "budget dépassé" in envoyes[0][4] and envoyes[0][2] == "jaouadamaichan@gmail.com"


def test_retours_injectes_et_lecons_proposees(env):
    faux, _, _ = env
    run.executer("test", date(2027, 1, 13), True)
    sig = [s for s in faux.tables["signaux"] if s["retenu"]]
    for s, verdict in zip(sig, ["utile", "pas_utile", "utile"]):
        faux.table("retours").insert({"signal_id": s["id"], "verdict": verdict, "commentaire": f"avis {s['id']}"}).execute()
    faux.table("consignes").insert({"texte": "Suivre davantage le Japon"}).execute()
    faux.table("sources_avis").insert({"domaine": "energeek.fr", "avis": "exclure"}).execute()
    captures = []
    orig = FauxClaude.appeler

    def espion(self, *a, **k):
        captures.append((*a, k.get("outils")))
        return orig(self, *a, **k)

    FauxClaude.appeler = espion
    try:
        run.executer("test", date(2027, 1, 13), True)
    finally:
        FauxClaude.appeler = orig
    systemes = [c[1] for c in captures]
    assert any("leçons" in s for s in systemes)
    recherche_sys = next(c for c in captures if c[3])
    assert "Suivre davantage le Japon" in recherche_sys[1] and "PAS UTILE" in recherche_sys[1]
    assert recherche_sys[3][0]["blocked_domains"] == ["energeek.fr"]
    assert faux.tables["lecons"][0]["statut"] == "proposee" and faux.tables["lecons"][0]["retours_vus"] == 3


def test_colonnes_ecrites_existent_dans_le_schema(env):
    faux, _, _ = env
    run.executer("auto", date(2027, 1, 12), True)
    for table, lignes in faux.tables.items():
        cols = colonnes(table)
        for l in lignes:
            inconnues = set(l) - cols - {"id"}
            assert not inconnues, f"{table} : colonnes absentes du schéma {inconnues}"


def test_cle_publique_refusee():
    with pytest.raises(RuntimeError):
        db.verifier_cle_serveur("sb_publishable_abc")
    with pytest.raises(RuntimeError):
        db.verifier_cle_serveur("")


def test_contexte_sans_retour():
    assert "aucun retour" in apprentissage.contexte([], [], [], [])


def test_statistiques():
    r = [{"verdict": "utile", "signaux": {"programme": "P1", "sources": [{"url": "https://cre.fr/a"}]}},
         {"verdict": "pas_utile", "signaux": {"programme": "P1", "sources": [{"url": "https://www.cre.fr/b"}]}}]
    st = apprentissage.statistiques(r)
    assert st["programmes"] == {"P1": "1/2"} and st["domaines"] == {"cre.fr": "1/2"}
    assert exa.domaine("https://www.cre.fr/x") == "cre.fr"
