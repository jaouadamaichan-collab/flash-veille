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
    f.table("lecons").insert({"texte": "Leçon proposée"}).execute()
    monkeypatch.setattr(fdb, "connecter", lambda u, c: f)
    return f


def ouvrir():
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
    assert [t.label for t in at.tabs] == ["Noter un flash", "Sources", "Consignes et leçons", "Historique"]
    at.radio[0].set_value("pas_utile")
    at.selectbox[1].set_value("Pour info")
    at.text_area[0].input("Trop général")
    next(b for b in at.button if b.label == "Enregistrer ce retour").click().run()
    assert not at.exception
    r = faux.tables["retours"][0]
    assert (r["verdict"], r["niveau_corrige"], r["commentaire"]) == ("pas_utile", "Pour info", "Trop général")
    next(b for b in at.button if b.label == "Valider").click().run()
    assert faux.tables["lecons"][0]["statut"] == "validee"
