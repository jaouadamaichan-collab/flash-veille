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

    def appeler(self, modele, systeme, message, outils=None, max_tokens=0, plafond=None):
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
    f = faux.tables["flash_editions"][0]
    assert (f["numero"], f["mode"], f["envoi_prevu"]) == (1, "normal", "2027-01-14")
    assert "PDF CRE illisible" in f["problemes"]
    retenus = [s for s in faux.tables["flash_signaux"] if s["retenu"]]
    ecartes = [s for s in faux.tables["flash_signaux"] if not s["retenu"]]
    assert len(retenus) == 3 and len(ecartes) == 0
    assert (sortie / f["nom_fichier"]).exists()
    (expediteur, _, destinataire, pilote, sujet, corps, piece) = envoyes[0]
    assert destinataire == pilote == "jaouadamaichan@gmail.com"
    assert sujet == "Flash veille – Gaz verts – n° 01 – 14/01/2027 (brouillon)"
    assert piece[0].endswith(".docx") and "https://app.streamlit" in corps
    assert faux.tables["flash_executions"][0]["statut"] == "ok"
    # Un second passage le même jour ne refait pas le flash
    assert run.executer("auto", date(2027, 1, 12), False) == 0
    assert len(faux.tables["flash_editions"]) == 1 and len(envoyes) == 1


def test_mode_test_et_destinataire_refuse(env, monkeypatch):
    faux, envoyes, _ = env
    assert run.executer("test", date(2026, 12, 31), True) == 0
    assert faux.tables["flash_editions"][0]["mode"] == "test" and envoyes == []
    monkeypatch.setenv("GMAIL_DESTINATAIRE", "autre@entreprise.fr")
    with pytest.raises(mail.DestinataireRefuse):
        run.executer("test", date(2026, 12, 31), False)


def test_echec_envoie_un_mail_au_pilote(env, monkeypatch):
    faux, envoyes, _ = env

    def casse(*a, **k):
        raise llm.BudgetDepasse("Budget de 8 $ dépassé")

    monkeypatch.setattr(run.recherche, "lancer", casse)
    assert run.executer("force", date(2027, 1, 20), False) == 1
    assert faux.tables["flash_executions"][0]["statut"] == "echec"
    assert "budget dépassé" in envoyes[0][4] and envoyes[0][2] == "jaouadamaichan@gmail.com"


def test_retours_injectes_et_lecons_proposees(env):
    faux, _, _ = env
    run.executer("test", date(2027, 1, 13), True)
    sig = [s for s in faux.tables["flash_signaux"] if s["retenu"]]
    for s, verdict in zip(sig, ["utile", "pas_utile", "utile"]):
        faux.table("flash_retours").insert({"signal_id": s["id"], "verdict": verdict, "commentaire": f"avis {s['id']}"}).execute()
    faux.table("flash_consignes").insert({"texte": "Suivre davantage le Japon"}).execute()
    faux.table("flash_sources_avis").insert({"domaine": "energeek.fr", "avis": "exclure"}).execute()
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
    assert faux.tables["flash_lecons"][0]["statut"] == "proposee" and faux.tables["flash_lecons"][0]["retours_vus"] == 3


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


# ---------------------------------------------------------------- Décisions de la revue du 31/12

def test_rattrapage_du_mercredi(env):
    faux, envoyes, _ = env
    assert run.executer("rattrapage", date(2027, 1, 20), False) == 0  # la veille n'était pas un jour de collecte
    assert "flash_editions" not in faux.tables
    assert run.executer("rattrapage", date(2027, 1, 13), False) == 0
    e = faux.tables["flash_editions"][0]
    assert e["numero"] == 1 and any("rattrapage" in p for p in e["problemes"])
    assert run.executer("rattrapage", date(2027, 1, 13), False) == 0  # déjà fait : rien de plus
    assert len(envoyes) == 1


def test_mail_en_echec_laisse_le_rattrapage_refaire_le_flash(env, monkeypatch):
    faux, envoyes, _ = env
    appels = []

    def envoi(*a, **k):
        appels.append(a)
        if len(appels) == 1:
            raise OSError("SMTP indisponible")

    monkeypatch.setattr(run.mail, "envoyer", envoi)
    assert run.executer("auto", date(2027, 1, 12), False) == 1
    assert faux.tables["flash_editions"] == [] and faux.tables["flash_signaux"] == []
    assert run.executer("rattrapage", date(2027, 1, 13), False) == 0
    assert len(faux.tables["flash_editions"]) == 1
    assert "(brouillon)" in appels[-1][4]


def test_rappel_du_lundi(env):
    faux, envoyes, _ = env
    run.executer("auto", date(2027, 1, 12), False)
    envoyes.clear()
    assert run.executer("rappel", date(2027, 1, 18), False) == 0  # pas de collecte le lendemain
    assert envoyes == []
    sig = [s for s in faux.tables["flash_signaux"] if s["retenu"]]
    faux.table("flash_retours").insert({"signal_id": sig[0]["id"], "verdict": "utile"}).execute()
    assert run.executer("rappel", date(2027, 1, 25), False) == 0
    assert len(envoyes) == 1 and "notez le flash n° 01" in envoyes[0][4] and "1 signal(aux) noté(s) sur 3" in envoyes[0][5]
    faux.table("flash_retours").insert({"signal_id": sig[1]["id"], "verdict": "utile"}).execute()
    envoyes.clear()
    run.executer("rappel", date(2027, 1, 25), False)
    assert envoyes == []  # 2 sur 3 notés : plus de la moitié


def test_le_brouillon_rappelle_la_notation_du_flash_precedent(env):
    faux, envoyes, _ = env
    run.executer("auto", date(2027, 1, 12), False)
    run.executer("auto", date(2027, 1, 26), False)
    assert "flash n° 01 : 0 signal(aux) noté(s) sur 3" in envoyes[-1][5]


def test_parametres_de_l_app_appliques_et_traces(env):
    from flash.config import Config

    faux, _, _ = env
    contenu = Config.charger().parametres_modifiables()
    contenu["theme_actif"] = "A"
    contenu["pilote_nom"] = "Jaouad Amaichan"
    v = db.Base(faux).enregistrer_parametres(contenu, "passage au thème A")
    captures = []
    orig = FauxClaude.appeler

    def espion(self, *a, **k):
        captures.append((*a, k.get("outils")))
        return orig(self, *a, **k)

    FauxClaude.appeler = espion
    try:
        run.executer("auto", date(2027, 1, 12), True)
    finally:
        FauxClaude.appeler = orig
    e = faux.tables["flash_editions"][0]
    assert (e["theme_code"], e["theme"], e["parametres_version"]) == ("A", "Fuites de méthane", v)
    assert all(s["theme_code"] == "A" for s in faux.tables["flash_signaux"])
    assert "Fuites de méthane" in next(c for c in captures if c[3])[1]


def test_parametres_invalides_refuses(env):
    from flash.config import Config, valider_parametres

    faux, _, _ = env
    bon = Config.charger().parametres_modifiables()
    mauvais = {**bon, "theme_actif": "Z"}
    assert any("thème actif" in e for e in valider_parametres(mauvais))
    progs = [dict(p) for p in bon["programmes"]]
    progs[0]["code"] = "P9"
    assert any("P1 à P5" in e for e in valider_parametres({**bon, "programmes": progs}))
    themes = {**bon["themes"], "C": {**bon["themes"]["C"], "sources_prioritaires": ["https://cre.fr/page avec espace"]}}
    assert any("domaine" in e for e in valider_parametres({**bon, "themes": themes}))
    with pytest.raises(ValueError):
        db.Base(faux).enregistrer_parametres(mauvais)
    # Une version invalide glissée en base fait échouer le flash proprement
    faux.table("flash_parametres").insert({"contenu": mauvais}).execute()
    assert run.executer("auto", date(2027, 1, 12), True) == 1


def test_portee_des_consignes_et_des_lecons(env):
    faux, _, _ = env
    b = db.Base(faux)
    faux.table("flash_consignes").insert({"texte": "Pour tous", "portee": "tous"}).execute()
    faux.table("flash_consignes").insert({"texte": "Pour A seulement", "portee": "A"}).execute()
    faux.table("flash_lecons").insert({"texte": "Leçon C", "portee": "C", "statut": "validee"}).execute()
    faux.table("flash_lecons").insert({"texte": "Leçon A", "portee": "A", "statut": "validee"}).execute()
    assert b.consignes_actives("C") == ["Pour tous"]
    assert [l["texte"] for l in b.lecons("validee", "C")] == ["Leçon C"]
    # Les retours envoyés à l'agent sont ceux du thème actif ; une leçon proposée prend ce thème
    run.executer("test", date(2027, 1, 13), True)
    for s in [x for x in faux.tables["flash_signaux"] if x["retenu"]]:
        faux.table("flash_retours").insert({"signal_id": s["id"], "verdict": "utile"}).execute()
    assert len(b.retours("C")) == 3 and b.retours("A") == []
    run.executer("test", date(2027, 1, 13), True)
    assert [l["portee"] for l in faux.tables["flash_lecons"] if l["statut"] == "proposee"] == ["C"]


def test_budget_depasse_le_flash_est_quand_meme_redige(env, monkeypatch):
    faux, envoyes, _ = env

    def recherche_chere(claude, *a, **k):
        claude.compteur.cout_exa = 11.0
        return {"candidats": candidats_bruts(), "a_venir": [], "problemes": []}, set(URLS_VUES)

    monkeypatch.setattr(run.recherche, "lancer", recherche_chere)
    assert run.executer("auto", date(2027, 1, 12), False) == 0
    e = faux.tables["flash_editions"][0]
    assert any("Budget dépassé" in p for p in e["problemes"])
    assert len(envoyes) == 1 and "(brouillon)" in envoyes[0][4]


def test_candidats_ecartes_enregistres_avec_les_retenus(env, monkeypatch):
    """Régression du 31/12 : l'insertion groupée retenus + écartés violait la contrainte NOT NULL de a_la_une."""
    faux, envoyes, _ = env
    bruts = candidats_bruts() + [{"titre": "Baromètre France gaz", "faits": "868 sites", "date_evenement": "2027-01-08",
                                  "programme": "hors programme",
                                  "sources": [{"nom": "NaTran", "url": "https://www.natran.fr/barometre", "date": "2027-01-08"}]}]

    def recherche(claude, *a, **k):
        return {"candidats": bruts, "a_venir": [], "problemes": []}, set(URLS_VUES) | {"https://www.natran.fr/barometre"}

    monkeypatch.setattr(run.recherche, "lancer", recherche)
    assert run.executer("auto", date(2027, 1, 12), False) == 0
    ecartes = [s for s in faux.tables["flash_signaux"] if not s["retenu"]]
    assert [s["titre"] for s in ecartes] == ["Baromètre France gaz"]
    assert ecartes[0]["a_la_une"] is False and ecartes[0]["programme_code"] is None


def test_essai_en_echec_ne_laisse_pas_d_edition_vide(env, monkeypatch):
    faux, _, _ = env

    def casse(*a, **k):
        raise RuntimeError("insertion refusée")

    monkeypatch.setattr(db.Base, "enregistrer_signaux", casse)
    assert run.executer("test", date(2027, 1, 13), True) == 1
    assert faux.tables["flash_editions"] == []


def test_date_de_source_mal_formee_normalisee():
    from flash import controles
    from flash.config import Config

    from .exemples import PERIODE

    candidats, _ = controles.filtrer_candidats(candidats_bruts(), PERIODE, URLS_VUES, [], [], [])
    redige = flash_redige()
    redige["signaux"][2]["sources"][0]["date"] = "janvier 2027"
    flash, _ = controles.verifier_flash(redige, Config.charger(), PERIODE, candidats, [])
    assert flash["signaux"][2]["sources"][0]["date"] == "2027-01-07"  # reprise de la date vérifiée du candidat


# ---------------------------------------------------------------- Réécriture avec les retours du pilote

def _noter(faux, edition_id):
    sig = [s for s in faux.tables["flash_signaux"] if s["edition_id"] == edition_id]
    retenus = [s for s in sig if s["retenu"]]
    faux.table("flash_retours").insert({"signal_id": retenus[0]["id"], "verdict": "utile", "commentaire": "Micro-chromatographes : très pertinent"}).execute()
    faux.table("flash_retours").insert({"signal_id": retenus[2]["id"], "verdict": "pas_utile", "niveau_corrige": "Pour info",
                                        "commentaire": "Trop général"}).execute()
    return sig


def test_reecriture_sans_nouvelle_recherche(env):
    faux, envoyes, sortie = env
    run.executer("auto", date(2027, 1, 12), False)
    v1 = faux.tables["flash_editions"][0]
    _noter(faux, v1["id"])
    captures = []
    orig = FauxClaude.appeler

    def espion(self, *a, **k):
        captures.append((*a, k.get("outils")))
        return orig(self, *a, **k)

    FauxClaude.appeler = espion
    try:
        assert run.executer("reecrire", None, False, edition=v1["id"]) == 0
    finally:
        FauxClaude.appeler = orig
    assert all(c[3] is None for c in captures)  # aucun outil web : pas de nouvelle recherche
    redaction = next(c for c in captures if "rédacteur" in c[1])
    assert "RÉÉCRITURE" in redaction[2] and "Micro-chromatographes : très pertinent" in redaction[2] and "Trop général" in redaction[2]
    assert "Italgas met en service" not in redaction[2].split("DÉJÀ PUBLIÉS")[1]  # ses propres signaux ne comptent pas comme publiés
    v2 = faux.tables["flash_editions"][1]
    assert (v2["numero"], v2["version"], v2["version_de"], v2["mode"]) == (1, 2, v1["id"], "normal")
    assert v2["nom_fichier"].endswith("(brouillon v2).docx") and (sortie / v2["nom_fichier"]).exists()
    assert envoyes[-1][4].endswith("(brouillon v2)") and envoyes[-1][2] == "jaouadamaichan@gmail.com"
    assert any("réécrite avec vos 2 retour(s)" in p for p in v2["problemes"])
    # Le rappel et le mail suivant regardent la dernière version
    assert db.Base(faux).derniere_edition()["id"] == v2["id"]
    _noter(faux, v2["id"])
    assert run.executer("reecrire", None, True, edition=v2["id"]) == 0
    assert faux.tables["flash_editions"][2]["version"] == 3


def test_reecriture_sans_retour_refusee(env):
    faux, envoyes, _ = env
    run.executer("test", date(2027, 1, 13), False)
    e = faux.tables["flash_editions"][0]
    assert run.executer("reecrire", None, False, edition=e["id"]) == 1
    assert "échec de la réécriture" in envoyes[-1][4]
    assert len(faux.tables["flash_editions"]) == 1


def test_reecriture_d_un_test_reste_un_test(env):
    faux, envoyes, _ = env
    run.executer("test", date(2027, 1, 13), False)
    e = faux.tables["flash_editions"][0]
    _noter(faux, e["id"])
    assert run.executer("reecrire", None, False, edition=e["id"]) == 0
    v2 = faux.tables["flash_editions"][1]
    assert v2["mode"] == "test" and v2["nom_fichier"].endswith("(TEST v2).docx") and envoyes[-1][4].startswith("TEST – ")
