import io
import zipfile

import docx
import pytest

from flash import controles, gabarit, mail
from flash.config import GABARIT, Config

from .exemples import PERIODE, URL_A, URLS_VUES, candidats_bruts, flash_redige


def test_indices_du_gabarit():
    d = docx.Document(str(GABARIT))
    p = [x.text for x in d.paragraphs]
    assert p[gabarit.P_INTRO_SIGNAUX].startswith("5 signaux")
    assert p[gabarit.P_SIGNAUX["À agir"]].startswith("[À AGIR]")
    assert p[gabarit.P_SIGNAUX["À surveiller"]].startswith("[À SURVEILLER]")
    assert p[gabarit.P_SIGNAUX["Pour info"]].startswith("[POUR INFO]")
    assert p[gabarit.P_A_VENIR].startswith("[jj/mm]") and p[gabarit.P_ACTIONS].startswith("[Destinataire]")
    assert p[gabarit.P_AVIS].startswith("Ce flash vous a-t-il") and p[gabarit.P_FIN_FLASH] == ""
    assert p[gabarit.P_FIN_FLASH + 1].startswith("EXEMPLE FICTIF")


def flash_pret():
    cfg = Config.charger()
    candidats, _ = controles.filtrer_candidats(candidats_bruts(), PERIODE, URLS_VUES, [], [], [])
    flash, _ = controles.verifier_flash(flash_redige(), cfg, PERIODE, candidats, [])
    return cfg, flash


def texte_docx(contenu: bytes) -> str:
    d = docx.Document(io.BytesIO(contenu))
    morceaux = [p.text for p in d.paragraphs]
    for t in d.tables:
        for r in t.rows:
            morceaux += [c.text for c in r.cells]
    return "\n".join(morceaux)


def test_word_rempli_sans_exemple_ni_regles():
    cfg, flash = flash_pret()
    contenu = gabarit.construire(flash, cfg, PERIODE)
    t = texte_docx(contenu)
    assert "EXEMPLE FICTIF" not in t and "RÈGLES DE RÉDACTION" not in t and "Registre d'envoi" not in t
    assert "Gaz verts – n° 01 – 14/01/2027" in t
    assert "Période couverte : du 30/12 au 12/01" in t
    assert "1. Italgas met en service un poste de rebours à Avetrana" in t
    assert "[À SURVEILLER] 2. Tokyo Gas" in t
    assert "03/02 : Salon Expobiogaz" in t
    assert "(signal 1)" in t and "(signal 2)" in t
    assert "Prochain flash : 28/01" in t
    assert "Programme : Intégrer les gaz renouvelables" in t
    # Aucun crochet du gabarit ne doit rester, sauf le lien à compléter par le pilote et le nom du pilote
    restes = [l for l in t.splitlines()
              if "[" in l and not l.startswith(("[À", "[POUR")) and "lien vers" not in l and "[Prénom Nom]" not in l]
    assert restes == []
    # Les sources sont de vrais liens hypertextes
    with zipfile.ZipFile(io.BytesIO(contenu)) as z:
        rels = z.read("word/_rels/document.xml.rels").decode()
    assert URL_A in rels
    assert len(docx.Document(io.BytesIO(contenu)).tables) == 2


def test_word_sans_signal():
    cfg = Config.charger()
    flash, _ = controles.verifier_flash({}, cfg, PERIODE, [], [])
    t = texte_docx(gabarit.construire(flash, cfg, PERIODE, test=True))
    assert "Aucun signal pour cette période." in t and "TEST" in t
    assert "Aucune action demandée dans ce flash." in t


def test_nom_de_fichier():
    cfg = Config.charger()
    assert gabarit.nom_fichier(cfg, PERIODE) == "Flash veille – Gaz verts – n° 01 – 14-01-2027 (brouillon).docx"


def test_mail_refuse_toute_autre_adresse():
    with pytest.raises(mail.DestinataireRefuse):
        mail.verifier_destinataire("lecteurs@entreprise.fr", "jaouadamaichan@gmail.com")
    assert mail.verifier_destinataire(" JaouadAmaichan@gmail.com ", "jaouadamaichan@gmail.com") == "jaouadamaichan@gmail.com"


def test_mail_avec_piece_jointe():
    m = mail.construire("a@gmail.com", "a@gmail.com", "Sujet", "Corps", ("f.docx", b"PK"))
    pieces = list(m.iter_attachments())
    assert pieces[0].get_filename() == "f.docx"
    assert pieces[0].get_content_type().endswith("wordprocessingml.document")


def test_corps_du_mail_en_six_lignes():
    _, flash = flash_pret()
    corps = mail.corps_brouillon(PERIODE, flash, ["PDF illisible"], 1.234, "https://app", False)
    lignes = corps.strip().splitlines()
    assert len(lignes) == 6
    assert "1 À agir, 1 À surveiller, 1 Pour info" in lignes[1]
    assert "PDF illisible" in lignes[5] and "1.23 $" in lignes[5]
