"""L'app de retours tourne de bout en bout sur un faux Supabase."""

from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

import flash.db as fdb
from flash import run

from . import test_execution as te
from .fake_supabase import FauxSupabase

APP = str(te.Path(__file__).resolve().parent.parent / "app" / "retours.py")


@pytest.fixture
def faux(monkeypatch, tmp_path):
    f = FauxSupabase()
    for k, v in {"SUPABASE_URL": "x", "SUPABASE_SERVICE_KEY": "sb_secret_x", "ANTHROPIC_API_KEY": "k", "EXA_API_KEY": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(run, "connecter", lambda u, c: f)
    monkeypatch.setattr(run, "Claude", te.FauxClaude)
    monkeypatch.setattr(run, "SORTIE", tmp_path)
    run.executer("test", date(2027, 1, 13), True)
    f.table("flash_lecons").insert({"texte": "Leçon proposée"}).execute()
    monkeypatch.setattr(fdb, "connecter", lambda u, c: f)
    return f


def ouvrir():
    import streamlit as st

    st.cache_resource.clear()  # chaque test a son propre faux Supabase
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["MOT_DE_PASSE_APP"] = "secret"
    at.secrets["SUPABASE_URL"] = "x"
    at.secrets["SUPABASE_SERVICE_KEY"] = "sb_secret_x"
    at.run()
    return at


def test_mot_de_passe(faux):
    at = ouvrir()
    at.text_input[0].input("faux")
    at.button[0].click().run()
    assert any("incorrect" in e.value for e in at.error)
    assert len(at.tabs) == 0


def test_noter_un_signal_et_valider_une_lecon(faux):
    at = ouvrir()
    at.text_input[0].input("secret")
    at.button[0].click().run()
    assert not at.exception
    assert [t.label for t in at.tabs] == ["Noter un flash", "Sources", "Consignes et leçons", "Paramètres", "Historique"]
    at.radio[0].set_value("pas_utile")
    at.selectbox[1].set_value("Pour info")
    at.text_area[0].input("Trop général")
    next(b for b in at.button if b.label == "Enregistrer ce retour").click().run()
    assert not at.exception
    r = faux.tables["flash_retours"][0]
    assert (r["verdict"], r["niveau_corrige"], r["commentaire"]) == ("pas_utile", "Pour info", "Trop général")
    next(b for b in at.button if b.label == "Valider").click().run()
    assert faux.tables["flash_lecons"][0]["statut"] == "validee"


def connecte():
    at = ouvrir()
    at.text_input[0].input("secret")
    at.button[0].click().run()
    assert not at.exception
    return at


def test_relu_par_et_avertissement_a_l_envoi(faux):
    at = connecte()
    relu = next(t for t in at.text_input if t.label == "Relu par (expert)")
    assert relu  # présent pour le signal « À agir »
    statut = next(s for s in at.selectbox if s.label == "Statut")
    statut.set_value("envoye_lecteurs")
    next(n for n in at.number_input if n.label.startswith("Lecteurs : réponses « oui »")).set_value(4)
    next(b for b in at.button if b.label == "Enregistrer").click().run()
    assert not at.exception
    e = faux.tables["flash_editions"][0]
    assert (e["statut"], e["votes_oui"]) == ("envoye_lecteurs", 4)
    assert any("pas de relecteur" in w.value for w in at.warning)
    # Renseigner le relecteur fait disparaître l'avertissement
    relu = next(t for t in at.text_input if t.label == "Relu par (expert)")
    relu.input("M. Expert")
    next(b for b in at.button if b.label == "Enregistrer ce retour").click().run()
    assert next(s for s in faux.tables["flash_signaux"] if s["niveau"] == "À agir")["relu_par"] == "M. Expert"
    assert not any("pas de relecteur" in w.value for w in at.warning)


def test_nouvelle_version_des_parametres(faux):
    at = connecte()
    theme = next(s for s in at.selectbox if s.label == "Thème actif")
    theme.set_value("A")
    next(t for t in at.text_input if t.label == "Nom du pilote").input("Jaouad Amaichan")
    next(b for b in at.button if b.label == "Enregistrer une nouvelle version").click().run()
    assert not at.exception
    v = faux.tables["flash_parametres"][0]
    assert v["contenu"]["theme_actif"] == "A" and v["contenu"]["pilote_nom"] == "Jaouad Amaichan"
    # Une source mal écrite est refusée, sans créer de version
    champ = next(t for t in at.text_area if t.label.startswith("Sources prioritaires") and "cre.fr" in t.value)
    champ.input("cre.fr\nune source invalide")
    next(b for b in at.button if b.label == "Enregistrer une nouvelle version").click().run()
    assert any("Version non enregistrée" in e.value for e in at.error)
    assert len(faux.tables["flash_parametres"]) == 1
    # Revenir à la version initiale n'est pas proposé pour la version en vigueur ; on enregistre une v2 puis on revient à la v1
    theme = next(s for s in at.selectbox if s.label == "Thème actif")
    champ = next(t for t in at.text_area if t.label.startswith("Sources prioritaires") and "une source invalide" in t.value)
    champ.input("cre.fr")
    theme.set_value("B")
    next(b for b in at.button if b.label == "Enregistrer une nouvelle version").click().run()
    assert [x["contenu"]["theme_actif"] for x in faux.tables["flash_parametres"]] == ["A", "B"]
    next(b for b in at.button if b.label == "Revenir").click().run()
    assert [x["contenu"]["theme_actif"] for x in faux.tables["flash_parametres"]] == ["A", "B", "A"]
    assert faux.tables["flash_parametres"][-1]["commentaire"].startswith("Retour à la version")


def test_tables_absentes_message_clair(faux, monkeypatch):
    from postgrest.exceptions import APIError

    def absente(self):
        raise APIError({"message": "Could not find the table 'public.flash_parametres' in the schema cache", "code": "PGRST205"})

    monkeypatch.setattr(fdb.Base, "parametres_courants", absente)
    at = ouvrir()
    at.text_input[0].input("secret")
    at.button[0].click().run()
    assert not at.exception
    assert any("sql/schema.sql" in e.value for e in at.error)


def test_enregistrer_un_retour_garde_le_meme_flash(faux):
    """Régression du 31/12 : une édition vide laissée par un essai en échec portait le même libellé ;
    après l'enregistrement d'un retour, la liste basculait sur elle et les autres signaux disparaissaient."""
    vide = faux.table("flash_editions").insert({"numero": 0, "mode": "test", "theme": "Injection de gaz verts", "theme_code": "C",
                                                "periode_debut": "2026-12-30", "periode_fin": "2027-01-12", "envoi_prevu": "2027-01-14",
                                                "diffusion": "Interne", "cree_le": "2027-01-12T10:00:00+00:00"}).execute().data[0]
    at = ouvrir()
    at.text_input[0].input("secret")
    at.button[0].click().run()
    assert vide["id"] not in at.selectbox[0].options and len(at.selectbox[0].options) == 1
    boutons = lambda: [b for b in at.button if b.label == "Enregistrer ce retour"]
    assert len(boutons()) == 3
    boutons()[0].click().run()
    assert len(boutons()) == 3
    boutons()[1].click().run()
    assert len(faux.tables["flash_retours"]) == 2


def test_bouton_reecrire(faux, monkeypatch):
    import requests

    appels = []

    def post(url, headers, json, timeout):
        appels.append((url, json, headers))
        return type("R", (), {"status_code": 204, "text": ""})()

    monkeypatch.setattr(requests, "post", post)
    at = connecte()
    assert not any(b.label.startswith("Réécrire avec") for b in at.button)  # aucun retour encore
    next(b for b in at.button if b.label == "Enregistrer ce retour").click().run()
    at.secrets["GITHUB_TOKEN_FLASH"] = "jeton"
    at.run()
    next(b for b in at.button if b.label == "Réécrire avec mes 1 retour(s)").click().run()
    assert not at.exception
    url, corps, entetes = appels[0]
    assert url.endswith("/repos/jaouadamaichan-collab/flash-veille/actions/workflows/flash.yml/dispatches")
    edition = faux.tables["flash_editions"][0]["id"]
    assert corps == {"ref": "main", "inputs": {"mode": "reecrire", "edition": str(edition), "sans_mail": False}}
    assert entetes["Authorization"] == "Bearer jeton"
    assert any("Demande envoyée" in s.value for s in at.success)


def test_bouton_reecrire_sans_jeton(faux):
    at = connecte()
    next(b for b in at.button if b.label == "Enregistrer ce retour").click().run()
    next(b for b in at.button if b.label.startswith("Réécrire avec")).click().run()
    assert any("GITHUB_TOKEN_FLASH" in e.value and "mode « reecrire »" in e.value for e in at.error)
