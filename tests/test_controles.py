from flash import controles
from flash.config import Config

from .exemples import PERIODE, URL_A, URL_C, URLS_VUES, candidats_bruts, flash_redige


def filtrer(**kw):
    args = dict(candidats=candidats_bruts(), periode=PERIODE, urls_vues=URLS_VUES, noms_interdits=[],
                domaines_exclus=[], historique=[])
    args.update(kw)
    return controles.filtrer_candidats(**args)


def test_url_inventee_et_hors_periode_ecartees():
    gardes, pb = filtrer()
    titres = [c["titre"] for c in gardes]
    assert "Signal inventé" not in titres and "Ancien fait" not in titres
    assert len(gardes) == 3
    assert any("non vérifiée" in p for p in pb) and any("hors période" in p for p in pb)


def test_url_normalisee_avant_comparaison():
    vues = {u.replace("https://www.", "http://") + "/" for u in URLS_VUES}
    gardes, _ = filtrer(urls_vues=vues)
    assert len(gardes) == 3


def test_nom_confidentiel_ecarte_sans_accents_ni_casse():
    gardes, pb = filtrer(noms_interdits=["TOKYO GÀS"])
    assert all("Tokyo" not in c["titre"] for c in gardes)
    assert any("confidentiel" in p for p in pb)


def test_domaine_exclu_et_deja_publie():
    gardes, _ = filtrer(domaines_exclus=["energeek.fr"])
    cre = next(c for c in gardes if "CRE" in c["titre"])
    assert [s["url"] for s in cre["sources"]] == [URL_C]
    gardes, pb = filtrer(historique=[{"titre": "Autre", "sources": [{"url": URL_A}]},
                                     {"titre": "La CRE révise le tarif d'injection du biométhane", "sources": []}])
    assert [c["titre"] for c in gardes] == ["Tokyo Gas lance un pilote de méthanation"]
    assert sum("déjà publié" in p for p in pb) == 2


def test_flash_verifie():
    cfg = Config.charger()
    candidats, _ = filtrer()
    flash, pb = controles.verifier_flash(flash_redige(), cfg, PERIODE, candidats, [])
    s = flash["signaux"]
    # Ordre par niveau, à la une en tête, une seule source => rétrogradé
    assert [x["niveau"] for x in s] == ["À agir", "À surveiller", "Pour info"]
    assert s[0]["une"] and flash["a_la_une"]["rang"] == 1
    assert any("une seule source" in p for p in pb)
    # Destinataire par défaut, programme mot pour mot
    assert s[0]["action"]["destinataire"] == "le chef du programme « Intégrer les gaz renouvelables »"
    assert s[0]["programme"] == "Intégrer les gaz renouvelables"
    assert s[2]["action"] is None
    # Actions demandées = toutes les actions des signaux
    assert [a["rang"] for a in flash["actions"]] == [1, 2]
    # À venir : seulement après le jeudi d'envoi et dans les 6 semaines
    assert [e["evenement"] for e in flash["a_venir"]] == ["Salon Expobiogaz"]


def test_source_absente_des_candidats_refusee_a_la_redaction():
    cfg = Config.charger()
    candidats, _ = filtrer()
    redige = flash_redige()
    redige["signaux"][2]["sources"] = [{"nom": "Inventée", "url": "https://autre.exemple/x"}]
    flash, pb = controles.verifier_flash(redige, cfg, PERIODE, candidats, [])
    assert len(flash["signaux"]) == 2
    assert any("sources absentes" in p for p in pb)


def test_date_d_action_trop_proche_repoussee():
    cfg = Config.charger()
    candidats, _ = filtrer()
    redige = flash_redige()
    redige["signaux"][0]["action"]["date"] = "2027-01-10"
    flash, _ = controles.verifier_flash(redige, cfg, PERIODE, candidats, [])
    assert flash["signaux"][0]["action"]["date"] == "2027-01-28"


def test_plafond_de_signaux():
    cfg = Config.charger()
    candidats, _ = filtrer()
    redige = flash_redige()
    redige["signaux"] = [dict(redige["signaux"][2], titre=f"Info {i}") for i in range(8)]
    flash, pb = controles.verifier_flash(redige, cfg, PERIODE, candidats, [])
    assert len(flash["signaux"]) == 5 and [x["rang"] for x in flash["signaux"]] == [1, 2, 3, 4, 5]
