from datetime import date

from flash import calendrier
from flash.config import Config

REF = date(2027, 1, 12)


def test_premiers_flashs_suivent_le_calendrier_annonce():
    p1 = calendrier.periode_du_jour(REF, REF)
    assert (p1.numero, p1.debut, p1.fin, p1.envoi) == (1, date(2026, 12, 30), REF, date(2027, 1, 14))
    assert p1.prochain_envoi == date(2027, 1, 28)
    assert calendrier.periode_du_jour(date(2027, 1, 26), REF).envoi == date(2027, 1, 28)
    p3 = calendrier.periode_du_jour(date(2027, 2, 9), REF)
    assert (p3.numero, p3.envoi) == (3, date(2027, 2, 11))


def test_mardis_sans_collecte():
    for d in (date(2027, 1, 5), date(2027, 1, 19), date(2026, 12, 29)):
        assert calendrier.periode_du_jour(d, REF) is None
    assert calendrier.prochaine_collecte(date(2027, 1, 19), REF) == date(2027, 1, 26)
    assert calendrier.prochaine_collecte(date(2026, 12, 31), REF) == REF


def test_periode_de_test_couvre_les_14_jours_precedents():
    p = calendrier.periode_de_test(date(2026, 12, 31))
    assert (p.numero, p.debut, p.fin) == (0, date(2026, 12, 17), date(2026, 12, 30))


def test_configuration_du_depot():
    cfg = Config.charger()
    assert cfg.date_reference == REF
    assert cfg.theme["nom"] == "Injection de gaz verts"
    assert cfg.adresse_pilote == "jaouadamaichan@gmail.com"
    assert [p["code"] for p in cfg.programmes] == ["P1", "P2", "P3", "P4", "P5"]
    assert cfg.programme_par_code("P3")["intitule"] == "Numériser le réseau"
    assert cfg.programme_par_code("Protéger les clients vulnérables")["code"] == "P5"
    assert cfg.programme_par_code("hors programme") is None
