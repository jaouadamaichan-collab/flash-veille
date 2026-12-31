"""Remplissage du gabarit Word : la partie « flash » est conservée, l'exemple fictif et les règles sont retirés."""

from __future__ import annotations

import copy
from datetime import date
from io import BytesIO

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .calendrier import Periode
from .config import GABARIT, Config

COULEURS = {"À agir": "E8913A", "À surveiller": "1C7C7D", "Pour info": "5B6B70"}
LIEN = "1D4ED8"
# Indices des paragraphes du gabarit (vérifiés par les tests)
P_INTRO_SIGNAUX, P_SIGNAUX = 2, {"À agir": 3, "À surveiller": 7, "Pour info": 11}
P_A_VENIR, P_ACTIONS, P_AVIS, P_FIN_FLASH = 16, 19, 21, 22


def jjmm(d: str | date) -> str:
    d = d if isinstance(d, date) else date.fromisoformat(d)
    return f"{d:%d/%m}"


def _texte_run(run_el, texte: str) -> None:
    for t in run_el.findall(qn("w:t")):
        run_el.remove(t)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = texte
    run_el.append(t)


def _runs(p_el):
    return p_el.findall(qn("w:r"))


def _couleur(run_el, hexa: str) -> None:
    rpr = run_el.find(qn("w:rPr"))
    c = rpr.find(qn("w:color"))
    if c is None:
        c = OxmlElement("w:color")
        rpr.append(c)
    c.set(qn("w:val"), hexa)


def _lien(part, p_el, modele_run, url: str, texte: str) -> None:
    rid = part.relate_to(url, RT.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = copy.deepcopy(modele_run)
    _texte_run(r, texte)
    _couleur(r, LIEN)
    rpr = r.find(qn("w:rPr"))
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    h.append(r)
    p_el.append(h)


def _ajouter_texte(p_el, modele_run, texte: str) -> None:
    r = copy.deepcopy(modele_run)
    _texte_run(r, texte)
    p_el.append(r)


def _texte_avec_sources(part, p_el, texte: str, sources: list[dict], suffixe: str = "") -> None:
    """Remplace le contenu du paragraphe par « texte Source : nom (lien), date ; … . suffixe »."""
    modele = copy.deepcopy(_runs(p_el)[0])
    for r in _runs(p_el):
        p_el.remove(r)
    texte = texte.rstrip()
    if texte and texte[-1] not in ".!?":
        texte += "."
    _ajouter_texte(p_el, modele, texte + (" Source : " if len(sources) == 1 else " Sources : "))
    for i, s in enumerate(sources):
        if i:
            _ajouter_texte(p_el, modele, " ; ")
        _lien(part, p_el, modele, s["url"], s.get("nom") or s["url"])
        if s.get("date"):
            _ajouter_texte(p_el, modele, f", {jjmm(s['date'])}")
    _ajouter_texte(p_el, modele, "." + (f" {suffixe}" if suffixe else ""))


def _ligne_action(s: dict) -> str:
    a = s["action"]
    if a:
        return f"{a['texte']} – pour {a['destinataire']}, avant le {jjmm(a['date'])}"
    return "aucune pour l'instant" if s["niveau"] == "À surveiller" else "aucune"


def _ligne_meta(s: dict) -> str:
    morceaux = [s["etiquette"], f"Domaine : {s['domaine'] or 'à préciser'}", f"Horizon : {s['horizon']}"]
    if s["niveau"] != "Pour info" or s.get("programme_code"):
        morceaux.append(f"Programme : {s['programme']}")
    return "  ·  ".join(morceaux)


def construire(flash: dict, cfg: Config, periode: Periode, test: bool = False) -> bytes:
    doc = Document(str(GABARIT))
    part = doc.part
    ps = [p._p for p in doc.paragraphs]
    body = doc.element.body

    # 1. Retirer l'exemple fictif et les règles de rédaction (tout ce qui suit « Votre avis »)
    fin = ps[P_FIN_FLASH]
    a_retirer, vu = [], False
    for el in list(body):
        if el is fin:
            vu = True
        if vu and el.tag != qn("w:sectPr"):
            a_retirer.append(el)
    for el in a_retirer:
        body.remove(el)

    # 2. Bandeau
    bandeau = doc.tables[0].cell(0, 0).paragraphs
    titre = f"   {cfg.nom_theme_court} – n° {periode.numero:02d} – {periode.envoi:%d/%m/%Y}"
    if test:
        titre += "   ·   TEST"
    bandeau[0].runs[1].text = titre
    bandeau[1].runs[0].text = (f"Période couverte : du {periode.debut:%d/%m} au {periode.fin:%d/%m}   ·   "
                               f"Diffusion : {flash['diffusion']}   ·   Pilote : {cfg.nom_pilote}")
    bandeau[2].runs[0].text = f"Flashs précédents : {cfg.brut['pilote']['lien_flashs_precedents']}   ·   Lecture : 2 minutes"

    # 3. À la une
    une_p = doc.tables[1].cell(0, 0).paragraphs
    signaux = flash["signaux"]
    une = next((s for s in signaux if s["une"]), None)
    if une:
        r0, r1 = _runs(une_p[0]._p)[:2]
        _texte_run(r0, f"[{une['niveau'].upper()}] ")
        _couleur(r0, COULEURS[une["niveau"]])
        _texte_run(r1, une["titre"])
        _texte_avec_sources(part, une_p[1]._p, flash["a_la_une"]["texte"], une["sources"][:2], f"{une['etiquette']}.")
    else:
        _texte_run(_runs(une_p[0]._p)[0], "")
        _texte_run(_runs(une_p[0]._p)[1], "Aucun signal retenu pour cette période")
        _texte_run(_runs(une_p[1]._p)[0], "La collecte n'a remonté aucun fait vérifié et daté dans la période.")

    # 4. Signaux : chaque niveau a son bloc modèle de 4 paragraphes
    modeles = {n: [copy.deepcopy(ps[i + k]) for k in range(4)] for n, i in P_SIGNAUX.items()}
    for i in range(P_SIGNAUX["À agir"], P_SIGNAUX["Pour info"] + 4):
        body.remove(ps[i])
    ancre = ps[P_INTRO_SIGNAUX]
    for s in signaux:
        bloc = [copy.deepcopy(p) for p in modeles[s["niveau"]]]
        r0, r1 = _runs(bloc[0])[:2]
        _texte_run(r0, f"[{s['niveau'].upper()}] ")
        _texte_run(r1, f"{s['rang']}. {s['titre']}")
        _texte_avec_sources(part, bloc[1], s["texte"], s["sources"])
        _texte_run(_runs(bloc[2])[0], _ligne_meta(s))
        _texte_run(_runs(bloc[3])[1], _ligne_action(s))
        for p in bloc:
            ancre.addnext(p)
            ancre = p
    if not signaux:
        _texte_run(_runs(ps[P_INTRO_SIGNAUX])[0], "Aucun signal pour cette période.")

    # 5. À venir
    modele = copy.deepcopy(ps[P_A_VENIR])
    ancre = ps[P_A_VENIR - 1]
    body.remove(ps[P_A_VENIR])
    body.remove(ps[P_A_VENIR + 1])
    lignes = [(f"{jjmm(e['date'])} : ", e["evenement"]) for e in flash["a_venir"]] or [("", "Aucune échéance repérée pour les 6 prochaines semaines.")]
    for debut, suite in lignes:
        p = copy.deepcopy(modele)
        _texte_run(_runs(p)[0], debut)
        _texte_run(_runs(p)[1], suite)
        ancre.addnext(p)
        ancre = p

    # 6. Actions demandées (reprend toutes les actions des signaux)
    modele = copy.deepcopy(ps[P_ACTIONS])
    ancre = ps[P_ACTIONS - 1]
    body.remove(ps[P_ACTIONS])
    lignes = [(f"{a['destinataire'][:1].upper()}{a['destinataire'][1:]} : ", f"{a['texte']}, avant le {jjmm(a['date'])} (signal {a['rang']})")
              for a in flash["actions"]] or [("", "Aucune action demandée dans ce flash.")]
    for debut, suite in lignes:
        p = copy.deepcopy(modele)
        _texte_run(_runs(p)[0], debut)
        _texte_run(_runs(p)[1], suite)
        ancre.addnext(p)
        ancre = p

    # 7. Votre avis : date du prochain flash
    for r in _runs(ps[P_AVIS]):
        t = r.find(qn("w:t"))
        if t is not None and "[jj/mm]" in (t.text or ""):
            t.text = t.text.replace("[jj/mm]", f"{periode.prochain_envoi:%d/%m}")

    sortie = BytesIO()
    doc.save(sortie)
    return sortie.getvalue()


def nom_fichier(cfg: Config, periode: Periode, test: bool = False, version: int = 1) -> str:
    base = f"Flash veille – {cfg.nom_theme_court} – n° {periode.numero:02d} – {periode.envoi:%d-%m-%Y}"
    v = f" v{version}" if version > 1 else ""
    return base + (f" (TEST{v}).docx" if test else f" (brouillon{v}).docx")
