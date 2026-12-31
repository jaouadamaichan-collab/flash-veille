"""App Streamlit des retours du pilote : noter les signaux et les actions pour que l'agent apprenne.

Secrets Streamlit attendus : SUPABASE_URL, SUPABASE_SERVICE_KEY (clé secrète), MOT_DE_PASSE_APP.
"""

from __future__ import annotations

import hmac
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flash.config import NIVEAUX, Config  # noqa: E402
from flash.db import connecter, maintenant  # noqa: E402
from flash.exa import domaine  # noqa: E402

st.set_page_config(page_title="Flash veille – retours", page_icon="📰", layout="centered")

COULEURS = {"À agir": "#E8913A", "À surveiller": "#1C7C7D", "Pour info": "#5B6B70"}
VERDICTS = {"utile": "Utile", "pas_utile": "Pas utile"}
AVIS = {"privilegier": "À privilégier", "fiable": "Fiable", "exclure": "À exclure"}
STATUTS = {"brouillon": "Brouillon", "envoye_lecteurs": "Envoyé aux lecteurs", "abandonne": "Abandonné"}

st.markdown(
    """
<style>
 .bandeau{background:#0B3C49;color:#fff;padding:14px 18px;border-radius:4px;margin-bottom:8px}
 .bandeau b{font-family:Cambria,Georgia,serif;font-size:1.25rem;letter-spacing:.02em}
 .bandeau span{font-size:.85rem;opacity:.85}
 .niveau{font-weight:700}
 .meta{color:#5B6B70;font-size:.85rem}
 .une{background:#EEF4F4;padding:2px 8px;border-radius:3px;font-size:.8rem;color:#0B3C49}
</style>
""",
    unsafe_allow_html=True,
)


def verifier_acces() -> bool:
    attendu = st.secrets.get("MOT_DE_PASSE_APP", "")
    if not attendu:
        st.error("Le secret MOT_DE_PASSE_APP n'est pas défini : l'app reste fermée.")
        return False
    if st.session_state.get("acces"):
        return True
    with st.form("formulaire_acces"):
        mdp = st.text_input("Mot de passe", type="password")
        if st.form_submit_button("Ouvrir"):
            if hmac.compare_digest(mdp.encode(), attendu.encode()):
                st.session_state["acces"] = True
                st.rerun()
            st.error("Mot de passe incorrect.")
    return False


@st.cache_resource
def client():
    return connecter(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_SERVICE_KEY"])


@st.cache_resource
def config() -> Config:
    return Config.charger()


def jjmm(d: str | None) -> str:
    return date.fromisoformat(d[:10]).strftime("%d/%m/%Y") if d else "—"


def liens(sources: list[dict]) -> str:
    return " ; ".join(f"[{s.get('nom') or domaine(s['url'])}]({s['url']}), {jjmm(s.get('date'))}" for s in sources or [])


def enregistrer_retour(c, signal_id: int, valeurs: dict) -> None:
    c.table("retours").upsert({"signal_id": signal_id, **valeurs, "maj_le": maintenant()}, on_conflict="signal_id").execute()


# ---------------------------------------------------------------- Noter un flash
def page_noter(c, cfg: Config) -> None:
    flashs = c.table("flashs").select("*").order("cree_le", desc=True).limit(30).execute().data
    if not flashs:
        st.info("Aucun flash pour l'instant. Le premier sera produit le mardi de collecte, ou lancez un test depuis GitHub (Actions → Flash veille → Run workflow, mode test).")
        return
    libelle = {f["id"]: f"n° {f['numero']:02d}{' (test)' if f['mode'] == 'test' else ''} – envoi {jjmm(f['envoi_prevu'])}" for f in flashs}
    fid = st.selectbox("Flash", list(libelle), format_func=libelle.get)
    f = next(x for x in flashs if x["id"] == fid)
    st.markdown(
        f"<div class='bandeau'><b>FLASH VEILLE</b>&nbsp;&nbsp; {f['theme']} – n° {f['numero']:02d}<br>"
        f"<span>Période du {jjmm(f['periode_debut'])} au {jjmm(f['periode_fin'])} · Diffusion : {f['diffusion']} · "
        f"Coût estimé : {float(f['cout_estime'] or 0):.2f} $</span></div>",
        unsafe_allow_html=True,
    )
    if f["problemes"]:
        with st.expander(f"Problèmes rencontrés par l'agent ({len(f['problemes'])})"):
            for p in f["problemes"]:
                st.markdown(f"- {p}")

    signaux = c.table("signaux").select("*").eq("flash_id", fid).order("rang").execute().data
    ids = [s["id"] for s in signaux]
    retours = {r["signal_id"]: r for r in (c.table("retours").select("*").in_("signal_id", ids).execute().data if ids else [])}
    retenus = [s for s in signaux if s["retenu"]]
    ecartes = [s for s in signaux if not s["retenu"]]
    programmes = cfg.intitules_programmes() + ["hors programme"]

    notes = sum(1 for s in retenus if s["id"] in retours)
    st.progress(notes / len(retenus) if retenus else 0.0, text=f"{notes} signal(aux) noté(s) sur {len(retenus)}")

    for s in retenus:
        r = retours.get(s["id"], {})
        with st.container(border=True):
            une = " <span class='une'>À la une</span>" if s["a_la_une"] else ""
            st.markdown(
                f"<span class='niveau' style='color:{COULEURS.get(s['niveau'], '#5B6B70')}'>[{(s['niveau'] or '').upper()}]</span> "
                f"**{s['rang']}. {s['titre']}**{une}",
                unsafe_allow_html=True,
            )
            st.markdown(s["texte"] or "")
            st.markdown(f"Sources : {liens(s['sources'])}")
            st.markdown(
                f"<div class='meta'>{s['etiquette']} · Domaine : {s['domaine'] or '—'} · Horizon : {s['horizon']} · Programme : {s['programme']}</div>",
                unsafe_allow_html=True,
            )
            a = s.get("action")
            st.markdown(f"**Action proposée :** {a['texte']} – pour {a['destinataire']}, avant le {jjmm(a['date'])}" if a else "**Action proposée :** aucune")
            with st.form(f"retour_{s['id']}"):
                c1, c2 = st.columns(2)
                verdict = c1.radio("Ce signal", list(VERDICTS), format_func=VERDICTS.get, horizontal=True,
                                   index=list(VERDICTS).index(r["verdict"]) if r.get("verdict") in VERDICTS else 0)
                niveau = c2.selectbox("Niveau attendu", NIVEAUX,
                                      index=NIVEAUX.index(r.get("niveau_corrige") or s["niveau"]) if (r.get("niveau_corrige") or s["niveau"]) in NIVEAUX else 1)
                c3, c4 = st.columns(2)
                prog_actuel = r.get("programme_corrige") or s["programme"]
                programme = c3.selectbox("Programme attendu", programmes,
                                         index=programmes.index(prog_actuel) if prog_actuel in programmes else len(programmes) - 1)
                choix_action = ["Sans objet", "Oui", "Non"]
                val = r.get("action_pertinente")
                action = c4.radio("Action pertinente ?", choix_action, horizontal=True,
                                  index=0 if val is None else (1 if val else 2))
                publie = st.checkbox("Gardé dans la version envoyée aux lecteurs", value=s.get("publie") is not False)
                commentaire = st.text_area("Commentaire (ce qui manque, ce qui est faux, ce que vous attendiez)",
                                           value=r.get("commentaire") or "", height=80)
                if st.form_submit_button("Enregistrer ce retour", type="primary"):
                    enregistrer_retour(c, s["id"], {
                        "verdict": verdict,
                        "niveau_corrige": niveau if niveau != s["niveau"] else None,
                        "programme_corrige": programme if programme != s["programme"] else None,
                        "action_pertinente": None if action == "Sans objet" else action == "Oui",
                        "commentaire": commentaire.strip() or None,
                    })
                    c.table("signaux").update({"publie": publie}).eq("id", s["id"]).execute()
                    st.toast("Retour enregistré")
                    st.rerun()

    if ecartes:
        st.subheader(f"Candidats écartés ({len(ecartes)})")
        st.caption("Si l'un d'eux aurait dû figurer dans le flash, dites-le : l'agent en tiendra compte.")
        for s in ecartes:
            r = retours.get(s["id"], {})
            marque = " ✔ signalé" if r.get("verdict") == "aurait_du_figurer" else ""
            with st.expander(f"{s['titre']}{marque}"):
                st.markdown(s["texte"] or "")
                st.markdown(f"Sources : {liens(s['sources'])}")
                with st.form(f"ecarte_{s['id']}"):
                    niveau = st.selectbox("Niveau qu'il aurait dû avoir", NIVEAUX, index=1, key=f"n{s['id']}")
                    commentaire = st.text_input("Pourquoi ?", value=r.get("commentaire") or "", key=f"c{s['id']}")
                    if st.form_submit_button("Aurait dû figurer"):
                        enregistrer_retour(c, s["id"], {"verdict": "aurait_du_figurer", "niveau_corrige": niveau,
                                                        "commentaire": commentaire.strip() or None})
                        st.toast("Retour enregistré")
                        st.rerun()

    st.subheader("Le flash dans son ensemble")
    with st.form("flash_global"):
        c1, c2 = st.columns(2)
        statut = c1.selectbox("Statut", list(STATUTS), format_func=STATUTS.get, index=list(STATUTS).index(f["statut"]))
        envoye = c2.date_input("Envoyé le", value=date.fromisoformat(f["envoye_le"]) if f["envoye_le"] else None, format="DD/MM/YYYY")
        note = st.slider("Note globale", 1, 5, value=f["note_globale"] or 3)
        commentaire = st.text_area("Commentaire général", value=f["commentaire"] or "", height=80)
        if st.form_submit_button("Enregistrer", type="primary"):
            c.table("flashs").update({"statut": statut, "envoye_le": envoye.isoformat() if envoye else None,
                                      "note_globale": note, "commentaire": commentaire.strip() or None}).eq("id", fid).execute()
            st.toast("Flash mis à jour")
            st.rerun()


# ---------------------------------------------------------------- Sources
def page_sources(c) -> None:
    st.caption("« À exclure » bloque la source dès le prochain flash. « À privilégier » oriente la recherche vers elle.")
    avis = {a["domaine"]: a for a in c.table("sources_avis").select("*").execute().data}
    signaux = c.table("signaux").select("id, sources, retenu").order("id", desc=True).limit(400).execute().data
    ids = [s["id"] for s in signaux]
    verdicts = {r["signal_id"]: r["verdict"] for r in (c.table("retours").select("signal_id, verdict").in_("signal_id", ids).execute().data if ids else [])}
    vus, utiles = Counter(), Counter()
    for s in signaux:
        for d in {domaine(x["url"]) for x in s["sources"] or []}:
            vus[d] += 1
            utiles[d] += verdicts.get(s["id"]) in ("utile", "aurait_du_figurer")
    domaines = sorted(set(vus) | set(avis), key=lambda d: (-vus[d], d))
    with st.form("ajout_source"):
        c1, c2, c3 = st.columns([3, 2, 1])
        nouveau = c1.text_input("Ajouter un domaine", placeholder="cre.fr")
        choix = c2.selectbox("Avis", list(AVIS), format_func=AVIS.get)
        if c3.form_submit_button("Ajouter") and nouveau.strip():
            d = domaine("https://" + nouveau.strip().removeprefix("https://").removeprefix("http://"))
            c.table("sources_avis").upsert({"domaine": d, "avis": choix, "maj_le": maintenant()}).execute()
            st.rerun()
    if not domaines:
        st.info("Les sources apparaîtront ici après le premier flash.")
        return
    for d in domaines:
        c1, c2, c3 = st.columns([3, 2, 2])
        c1.markdown(f"**{d}**  \n<span class='meta'>{vus[d]} signal(aux), {utiles[d]} utile(s)</span>", unsafe_allow_html=True)
        options = ["—"] + list(AVIS)
        actuel = avis.get(d, {}).get("avis", "—")
        choix = c2.selectbox("Avis", options, index=options.index(actuel), format_func=lambda o: AVIS.get(o, "Sans avis"),
                             key=f"avis_{d}", label_visibility="collapsed")
        if choix != actuel:
            if choix == "—":
                c.table("sources_avis").delete().eq("domaine", d).execute()
            else:
                c.table("sources_avis").upsert({"domaine": d, "avis": choix, "maj_le": maintenant()}).execute()
            st.rerun()


# ---------------------------------------------------------------- Consignes et leçons
def page_consignes(c) -> None:
    st.subheader("Leçons proposées par l'agent")
    st.caption("L'agent relit vos retours avant chaque flash et propose des leçons. Une leçon validée est appliquée aux flashs suivants.")
    proposees = c.table("lecons").select("*").eq("statut", "proposee").order("id").execute().data
    if not proposees:
        st.markdown("<span class='meta'>Aucune leçon en attente. Il en faut au moins 3 nouveaux retours.</span>", unsafe_allow_html=True)
    for l in proposees:
        with st.container(border=True):
            st.markdown(f"**{l['texte']}**")
            if l.get("justification"):
                st.markdown(f"<span class='meta'>{l['justification']}</span>", unsafe_allow_html=True)
            c1, c2, _ = st.columns([1, 1, 3])
            if c1.button("Valider", key=f"v{l['id']}", type="primary"):
                c.table("lecons").update({"statut": "validee", "decide_le": maintenant()}).eq("id", l["id"]).execute()
                st.rerun()
            if c2.button("Rejeter", key=f"r{l['id']}"):
                c.table("lecons").update({"statut": "rejetee", "decide_le": maintenant()}).eq("id", l["id"]).execute()
                st.rerun()
    validees = c.table("lecons").select("*").eq("statut", "validee").order("id").execute().data
    if validees:
        st.markdown("**Leçons appliquées**")
        for l in validees:
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"- {l['texte']}")
            if c2.button("Retirer", key=f"x{l['id']}"):
                c.table("lecons").update({"statut": "rejetee", "decide_le": maintenant()}).eq("id", l["id"]).execute()
                st.rerun()

    st.subheader("Vos consignes")
    st.caption("Des consignes durables, par exemple : « Suivre davantage le Japon sur le méthane de synthèse » ou « Les annonces de mises en service seules sont « Pour info » ».")
    with st.form("consigne", clear_on_submit=True):
        texte = st.text_area("Nouvelle consigne", height=70)
        if st.form_submit_button("Ajouter la consigne", type="primary") and texte.strip():
            c.table("consignes").insert({"texte": texte.strip()}).execute()
            st.rerun()
    for k in c.table("consignes").select("*").order("id").execute().data:
        c1, c2 = st.columns([5, 1])
        c1.markdown(("" if k["active"] else "~~") + k["texte"] + ("" if k["active"] else "~~"))
        if c2.button("Désactiver" if k["active"] else "Réactiver", key=f"k{k['id']}"):
            c.table("consignes").update({"active": not k["active"]}).eq("id", k["id"]).execute()
            st.rerun()


# ---------------------------------------------------------------- Historique
def page_historique(c) -> None:
    flashs = c.table("flashs").select("id, numero, mode, envoi_prevu, statut, cout_estime, note_globale").order("cree_le", desc=True).limit(50).execute().data
    signaux = c.table("signaux").select("id, flash_id").eq("retenu", True).execute().data
    ids = [s["id"] for s in signaux]
    verdicts = {r["signal_id"]: r["verdict"] for r in (c.table("retours").select("signal_id, verdict").in_("signal_id", ids).execute().data if ids else [])}
    lignes = []
    for f in flashs:
        sf = [s["id"] for s in signaux if s["flash_id"] == f["id"]]
        notes = [verdicts[i] for i in sf if i in verdicts]
        lignes.append({
            "N°": f"{f['numero']:02d}{' test' if f['mode'] == 'test' else ''}",
            "Envoi prévu": jjmm(f["envoi_prevu"]),
            "Statut": STATUTS[f["statut"]],
            "Signaux": len(sf),
            "Utiles / notés": f"{notes.count('utile')} / {len(notes)}" if notes else "—",
            "Note": f["note_globale"] or "—",
            "Coût ($)": round(float(f["cout_estime"] or 0), 2),
        })
    st.dataframe(lignes, hide_index=True, width="stretch")
    st.subheader("Dernières exécutions")
    ex = c.table("executions").select("debut, mode, statut, message, cout_estime").order("debut", desc=True).limit(10).execute().data
    st.dataframe([{"Début": e["debut"][:16].replace("T", " "), "Mode": e["mode"], "Statut": e["statut"],
                   "Coût ($)": round(float(e["cout_estime"] or 0), 2), "Message": (e["message"] or "")[:160]} for e in ex],
                 hide_index=True, width="stretch")


def main() -> None:
    st.title("Flash veille · retours")
    if not verifier_acces():
        return
    c, cfg = client(), config()
    onglets = st.tabs(["Noter un flash", "Sources", "Consignes et leçons", "Historique"])
    with onglets[0]:
        page_noter(c, cfg)
    with onglets[1]:
        page_sources(c)
    with onglets[2]:
        page_consignes(c)
    with onglets[3]:
        page_historique(c)


main()
