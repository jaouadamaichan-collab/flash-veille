"""App Streamlit des retours du pilote : noter les signaux et les actions pour que l'agent apprenne.

Secrets Streamlit attendus : SUPABASE_URL, SUPABASE_SERVICE_KEY (clé secrète du projet veille-ftt), MOT_DE_PASSE_APP.
"""

from __future__ import annotations

import hmac
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import streamlit as st
from postgrest.exceptions import APIError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flash.config import MAX_ELEMENTS, NIVEAUX, Config, valider_parametres  # noqa: E402
from flash.db import Base, connecter, maintenant  # noqa: E402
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
def config_depot() -> Config:
    return Config.charger()


def config(c) -> tuple[Config, int | None]:
    """Configuration du dépôt, avec la dernière version des paramètres enregistrée dans l'app."""
    version, contenu = Base(c).parametres_courants()
    return config_depot().avec_parametres(contenu), version


def libelle_portee(cfg: Config, p: str) -> str:
    return "Tous thèmes" if p == "tous" else f"Thème {p} – {cfg.brut['themes'].get(p, {}).get('nom', '?')}"


def jjmm(d: str | None) -> str:
    """Date au format jj/mm/aaaa ; une date mal formée (recopiée d'une source) est affichée telle quelle."""
    if not d:
        return "—"
    try:
        return date.fromisoformat(str(d)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(d)


def heure_locale(horodatage: str) -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    try:
        d = datetime.fromisoformat(horodatage.replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Paris"))
        return d.strftime("%d/%m à %H h %M")
    except (TypeError, ValueError):
        return "?"


def liens(sources: list[dict]) -> str:
    return " ; ".join(f"[{s.get('nom') or domaine(s['url'])}]({s['url']}), {jjmm(s.get('date'))}" for s in sources or [])


def enregistrer_retour(c, signal_id: int, valeurs: dict) -> None:
    c.table("flash_retours").upsert({"signal_id": signal_id, **valeurs, "maj_le": maintenant()}, on_conflict="signal_id").execute()


# ---------------------------------------------------------------- Noter un flash
def page_noter(c, cfg: Config) -> None:
    flashs = c.table("flash_editions").select("*").order("cree_le", desc=True).limit(30).execute().data
    # Une édition sans aucun signal est le reste d'une exécution interrompue : on ne la propose pas
    avec_signaux = {s["edition_id"] for s in c.table("flash_signaux").select("edition_id")
                    .in_("edition_id", [f["id"] for f in flashs]).execute().data} if flashs else set()
    flashs = [f for f in flashs if f["id"] in avec_signaux]
    if not flashs:
        st.info("Aucun flash pour l'instant. Le premier sera produit le mardi de collecte, ou lancez un test depuis GitHub (Actions → Flash veille → Run workflow, mode test).")
        return
    # Libellé unique (deux tests ont le même numéro et la même date d'envoi) et sélection gardée par identifiant
    libelle = {f["id"]: f"n° {f['numero']:02d}{' v' + str(f['version']) if (f.get('version') or 1) > 1 else ''}"
                        f"{' (test)' if f['mode'] == 'test' else ''} – envoi {jjmm(f['envoi_prevu'])}"
                        f" – produit le {heure_locale(f['cree_le'])}" for f in flashs}
    ids = list(libelle)
    if st.session_state.get("flash_choisi") not in ids:
        st.session_state["flash_choisi"] = ids[0]
    fid = st.selectbox("Flash", ids, format_func=libelle.get, key="flash_choisi")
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

    signaux = c.table("flash_signaux").select("*").eq("edition_id", fid).order("rang").execute().data
    ids = [s["id"] for s in signaux]
    retours = {r["signal_id"]: r for r in (c.table("flash_retours").select("*").in_("signal_id", ids).execute().data if ids else [])}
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
                relu = st.text_input("Relu par (expert)", value=s.get("relu_par") or "",
                                     placeholder="Nom de l'expert qui a relu ce signal") if s["niveau"] == "À agir" else None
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
                    maj = {"publie": publie}
                    if relu is not None:
                        maj["relu_par"] = relu.strip() or None
                    c.table("flash_signaux").update(maj).eq("id", s["id"]).execute()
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
    non_relus = [s["rang"] for s in retenus if s["niveau"] == "À agir" and not s.get("relu_par")]
    with st.form("flash_global"):
        c1, c2 = st.columns(2)
        statut = c1.selectbox("Statut", list(STATUTS), format_func=STATUTS.get, index=list(STATUTS).index(f["statut"]))
        envoye = c2.date_input("Envoyé le", value=date.fromisoformat(f["envoye_le"]) if f["envoye_le"] else None, format="DD/MM/YYYY")
        c3, c4 = st.columns(2)
        oui = c3.number_input("Lecteurs : réponses « oui »", min_value=0, step=1, value=f.get("votes_oui") or 0)
        non = c4.number_input("Lecteurs : réponses « non »", min_value=0, step=1, value=f.get("votes_non") or 0)
        note = st.slider("Votre note globale", 1, 5, value=f["note_globale"] or 3)
        commentaire = st.text_area("Commentaire général", value=f["commentaire"] or "", height=80)
        if st.form_submit_button("Enregistrer", type="primary"):
            c.table("flash_editions").update({"statut": statut, "envoye_le": envoye.isoformat() if envoye else None,
                                              "votes_oui": int(oui), "votes_non": int(non),
                                              "note_globale": note, "commentaire": commentaire.strip() or None}).eq("id", fid).execute()
            st.session_state["avertir_relecture"] = statut == "envoye_lecteurs" and bool(non_relus)
            st.toast("Flash mis à jour")
            st.rerun()
    section_reecriture(f, signaux, retours)

    if st.session_state.pop("avertir_relecture", False) or (f["statut"] == "envoye_lecteurs" and non_relus):
        st.warning("Flash envoyé alors que des signaux « À agir » n'ont pas de relecteur : signal(aux) "
                   + ", ".join(str(n) for n in non_relus) + ". Renseignez « Relu par » si un expert les a relus.")


def declencher_reecriture(edition_id: int) -> tuple[bool, str]:
    """Lance l'action GitHub « Flash veille » en mode reecrire. Le jeton n'a besoin que du droit Actions (écriture)."""
    import requests

    jeton = st.secrets.get("GITHUB_TOKEN_FLASH", "")
    if not jeton:
        return False, "secret GITHUB_TOKEN_FLASH absent"
    depot = st.secrets.get("GITHUB_DEPOT", "jaouadamaichan-collab/flash-veille")
    r = requests.post(
        f"https://api.github.com/repos/{depot}/actions/workflows/flash.yml/dispatches",
        headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
        json={"ref": "main", "inputs": {"mode": "reecrire", "edition": str(edition_id), "sans_mail": False}},
        timeout=20,
    )
    if r.status_code == 204:
        return True, ""
    return False, f"GitHub a répondu {r.status_code} : {r.text[:200]}"


def section_reecriture(f: dict, signaux: list[dict], retours: dict) -> None:
    st.subheader("Réécrire le brouillon avec mes retours")
    n = sum(1 for s in signaux if s["id"] in retours)
    st.caption("L'agent refait le choix et la rédaction de ce flash en appliquant vos retours, sans refaire la recherche "
               "(environ 0,50 $). Vous recevez la version suivante par mail en 2 à 3 minutes, et elle apparaît dans la liste ci-dessus.")
    if n == 0:
        st.markdown("<span class='meta'>Notez au moins un signal pour pouvoir réécrire le brouillon.</span>", unsafe_allow_html=True)
        return
    deja = st.session_state.get("reecriture_demandee") == f["id"]
    if st.button(f"Réécrire avec mes {n} retour(s)", type="primary", disabled=deja, key=f"reecrire_{f['id']}"):
        ok, erreur = declencher_reecriture(f["id"])
        if ok:
            st.session_state["reecriture_demandee"] = f["id"]
            st.rerun()
        else:
            st.error(f"La réécriture n'a pas pu être lancée ({erreur}). Vous pouvez la lancer depuis GitHub : "
                     f"Actions → Flash veille → Run workflow, mode « reecrire », édition {f['id']}.")
    if deja:
        st.success("Demande envoyée : la nouvelle version arrive par mail dans 2 à 3 minutes. "
                   "Rechargez la page pour la voir dans la liste.")


# ---------------------------------------------------------------- Sources
def page_sources(c) -> None:
    st.caption("« À exclure » bloque la source dès le prochain flash. « À privilégier » oriente la recherche vers elle.")
    avis = {a["domaine"]: a for a in c.table("flash_sources_avis").select("*").execute().data}
    signaux = c.table("flash_signaux").select("id, sources, retenu").order("id", desc=True).limit(400).execute().data
    ids = [s["id"] for s in signaux]
    verdicts = {r["signal_id"]: r["verdict"] for r in (c.table("flash_retours").select("signal_id, verdict").in_("signal_id", ids).execute().data if ids else [])}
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
            c.table("flash_sources_avis").upsert({"domaine": d, "avis": choix, "maj_le": maintenant()}).execute()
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
                c.table("flash_sources_avis").delete().eq("domaine", d).execute()
            else:
                c.table("flash_sources_avis").upsert({"domaine": d, "avis": choix, "maj_le": maintenant()}).execute()
            st.rerun()


# ---------------------------------------------------------------- Consignes et leçons
def page_consignes(c, cfg: Config) -> None:
    portees = ["tous"] + list(cfg.brut["themes"])
    st.subheader("Leçons proposées par l'agent")
    st.caption("L'agent relit vos retours avant chaque flash et propose des leçons. Une leçon validée est appliquée aux flashs suivants.")
    proposees = c.table("flash_lecons").select("*").eq("statut", "proposee").order("id").execute().data
    if not proposees:
        st.markdown("<span class='meta'>Aucune leçon en attente. L'agent en propose à partir de 3 nouveaux retours.</span>", unsafe_allow_html=True)
    for l in proposees:
        with st.container(border=True):
            st.markdown(f"**{l['texte']}**")
            if l.get("justification"):
                st.markdown(f"<span class='meta'>{l['justification']}</span>", unsafe_allow_html=True)
            portee = st.selectbox("Portée", portees, index=portees.index(l["portee"]) if l["portee"] in portees else 0,
                                  format_func=lambda p: libelle_portee(cfg, p), key=f"p{l['id']}")
            c1, c2, _ = st.columns([1, 1, 3])
            if c1.button("Valider", key=f"v{l['id']}", type="primary"):
                c.table("flash_lecons").update({"statut": "validee", "portee": portee, "decide_le": maintenant()}).eq("id", l["id"]).execute()
                st.rerun()
            if c2.button("Rejeter", key=f"r{l['id']}"):
                c.table("flash_lecons").update({"statut": "rejetee", "decide_le": maintenant()}).eq("id", l["id"]).execute()
                st.rerun()
    validees = c.table("flash_lecons").select("*").eq("statut", "validee").order("id").execute().data
    if validees:
        st.markdown("**Leçons appliquées**")
        for l in validees:
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"- {l['texte']}  \n<span class='meta'>{libelle_portee(cfg, l['portee'])}</span>", unsafe_allow_html=True)
            if c2.button("Retirer", key=f"x{l['id']}"):
                c.table("flash_lecons").update({"statut": "rejetee", "decide_le": maintenant()}).eq("id", l["id"]).execute()
                st.rerun()

    st.subheader("Vos consignes")
    st.caption("Des consignes durables, par exemple : « Suivre davantage le Japon sur le méthane de synthèse » ou « Les annonces de mises en service seules sont « Pour info » ».")
    with st.form("consigne", clear_on_submit=True):
        texte = st.text_area("Nouvelle consigne", height=70)
        portee = st.selectbox("Portée", portees, format_func=lambda p: libelle_portee(cfg, p))
        if st.form_submit_button("Ajouter la consigne", type="primary") and texte.strip():
            c.table("flash_consignes").insert({"texte": texte.strip(), "portee": portee}).execute()
            st.rerun()
    for k in c.table("flash_consignes").select("*").order("id").execute().data:
        c1, c2 = st.columns([5, 1])
        barre = "" if k["active"] else "~~"
        c1.markdown(f"{barre}{k['texte']}{barre}  \n<span class='meta'>{libelle_portee(cfg, k['portee'])}</span>", unsafe_allow_html=True)
        if c2.button("Désactiver" if k["active"] else "Réactiver", key=f"k{k['id']}"):
            c.table("flash_consignes").update({"active": not k["active"]}).eq("id", k["id"]).execute()
            st.rerun()


# ---------------------------------------------------------------- Paramètres
LIBELLES_LISTES = {
    "mots_cles_fr": "Mots-clés en français", "mots_cles_en": "Mots-clés en anglais", "questions": "Questions de veille",
    "acteurs_suivis": "Acteurs suivis", "sources_prioritaires": "Sources prioritaires (domaines, ex. cre.fr)",
}


def lignes(texte: str) -> list[str]:
    return [l.strip() for l in texte.splitlines() if l.strip()]


def page_parametres(c, cfg: Config, version: int | None) -> None:
    base = Base(c)
    st.caption(
        f"Version en vigueur : {'v' + str(version) if version else 'paramètres initiaux du dépôt'}. "
        "Chaque enregistrement crée une nouvelle version, appliquée au prochain flash. "
        "L'adresse de réception, le calendrier, les modèles et le budget restent verrouillés dans le dépôt."
    )
    p = cfg.parametres_modifiables()
    themes = p["themes"]
    with st.form("parametres"):
        c1, c2 = st.columns(2)
        theme_actif = c1.selectbox("Thème actif", list(themes), index=list(themes).index(p["theme_actif"]),
                                   format_func=lambda k: f"{k} – {themes[k]['nom']}")
        pilote = c2.text_input("Nom du pilote", value=p["pilote_nom"])
        lien = st.text_input("Lien vers les flashs précédents", value=p["lien_flashs_precedents"])

        st.markdown("**Thèmes**")
        nouveaux_themes = {}
        for code, t in themes.items():
            with st.expander(f"Thème {code} – {t['nom']}", expanded=code == p["theme_actif"]):
                nt = dict(t)
                nt["nom"] = st.text_input("Nom", value=t["nom"], key=f"nom_{code}")
                nt["nom_court"] = st.text_input("Nom court (bandeau du flash)", value=t.get("nom_court", t["nom"]), key=f"court_{code}")
                for cle, libelle in LIBELLES_LISTES.items():
                    nt[cle] = lignes(st.text_area(f"{libelle} – une par ligne, {MAX_ELEMENTS[cle]} au plus",
                                                  value="\n".join(t.get(cle, [])), key=f"{cle}_{code}", height=110))
                nt["exclusions"] = st.text_input("Exclusions", value=t.get("exclusions", ""), key=f"excl_{code}")
                nt["programmes"] = st.multiselect("Programmes liés", [x["code"] for x in p["programmes"]],
                                                  default=t.get("programmes", []), key=f"prog_{code}")
                nouveaux_themes[code] = nt

        st.markdown("**Programmes RDI** (les codes P1 à P5 restent fixes)")
        programmes = []
        for prog in p["programmes"]:
            c1, c2 = st.columns([2, 3])
            programmes.append({
                "code": prog["code"],
                "intitule": c1.text_input(f"{prog['code']} – intitulé", value=prog["intitule"], key=f"int_{prog['code']}"),
                "perimetre": c2.text_input(f"{prog['code']} – périmètre", value=prog["perimetre"], key=f"per_{prog['code']}"),
            })
        reperes = lignes(st.text_area("Repères du pilote – un par ligne (orientent la recherche, jamais cités comme source)",
                                      value="\n".join(p["reperes_pilote"]), height=140))
        commentaire = st.text_input("Pourquoi ce changement ? (facultatif)")
        if st.form_submit_button("Enregistrer une nouvelle version", type="primary"):
            contenu = {"pilote_nom": pilote.strip(), "lien_flashs_precedents": lien.strip(), "theme_actif": theme_actif,
                       "themes": nouveaux_themes, "programmes": programmes, "reperes_pilote": reperes}
            erreurs = valider_parametres(contenu)
            if erreurs:
                st.error("Version non enregistrée : " + " ; ".join(erreurs))
            elif contenu == p:
                st.info("Aucun changement à enregistrer.")
            else:
                v = base.enregistrer_parametres(contenu, commentaire.strip())
                st.toast(f"Version v{v} enregistrée")
                st.rerun()

    versions = base.versions_parametres()
    if versions:
        st.subheader("Versions précédentes")
        for v in versions:
            c1, c2 = st.columns([5, 1])
            t = v["contenu"]
            c1.markdown(f"**v{v['version']}** – {v['cree_le'][:16].replace('T', ' ')} – thème actif {t['theme_actif']}"
                        + (f"  \n<span class='meta'>{v['commentaire']}</span>" if v.get("commentaire") else ""), unsafe_allow_html=True)
            if v["version"] != version and c2.button("Revenir", key=f"rev{v['version']}"):
                n = base.enregistrer_parametres(t, f"Retour à la version v{v['version']}")
                st.toast(f"Version v{n} enregistrée (copie de v{v['version']})")
                st.rerun()


# ---------------------------------------------------------------- Historique
def page_historique(c) -> None:
    flashs = c.table("flash_editions").select("id, numero, mode, theme_code, parametres_version, envoi_prevu, statut, cout_estime, note_globale, votes_oui, votes_non").order("cree_le", desc=True).limit(50).execute().data
    signaux = c.table("flash_signaux").select("id, edition_id").eq("retenu", True).execute().data
    ids = [s["id"] for s in signaux]
    verdicts = {r["signal_id"]: r["verdict"] for r in (c.table("flash_retours").select("signal_id, verdict").in_("signal_id", ids).execute().data if ids else [])}
    lignes = []
    for f in flashs:
        sf = [s["id"] for s in signaux if s["edition_id"] == f["id"]]
        notes = [verdicts[i] for i in sf if i in verdicts]
        lignes.append({
            "N°": f"{f['numero']:02d}{' test' if f['mode'] == 'test' else ''}",
            "Envoi prévu": jjmm(f["envoi_prevu"]),
            "Statut": STATUTS[f["statut"]],
            "Signaux": len(sf),
            "Utiles / notés": f"{notes.count('utile')} / {len(notes)}" if notes else "—",
            "Thème": f["theme_code"],
            "Paramètres": f"v{f['parametres_version']}" if f.get("parametres_version") else "initiaux",
            "Lecteurs oui / réponses": f"{f['votes_oui'] or 0} / {(f['votes_oui'] or 0) + (f['votes_non'] or 0)}" if (f.get("votes_oui") or f.get("votes_non")) else "—",
            "Note": f["note_globale"] or "—",
            "Coût ($)": round(float(f["cout_estime"] or 0), 2),
        })
    st.dataframe(lignes, hide_index=True, width="stretch")
    st.subheader("Dernières exécutions")
    ex = c.table("flash_executions").select("debut, mode, statut, message, cout_estime").order("debut", desc=True).limit(10).execute().data
    st.dataframe([{"Début": e["debut"][:16].replace("T", " "), "Mode": e["mode"], "Statut": e["statut"],
                   "Coût ($)": round(float(e["cout_estime"] or 0), 2), "Message": (e["message"] or "")[:160]} for e in ex],
                 hide_index=True, width="stretch")


def main() -> None:
    st.title("Flash veille · retours")
    if not verifier_acces():
        return
    c = client()
    try:
        cfg, version = config(c)
    except APIError as e:
        detail = getattr(e, "message", "") or str(e)
        if "flash_parametres" in detail or "does not exist" in detail or "schema cache" in detail or getattr(e, "code", "") in ("42P01", "PGRST205"):
            st.error(
                "Les tables du Flash veille sont introuvables dans Supabase. "
                "Exécutez le fichier sql/schema.sql dans le SQL Editor du projet Supabase de veille-ftt, "
                "puis rechargez cette page. Vérifiez aussi que SUPABASE_URL, dans les secrets de l'app, "
                "est bien l'URL de ce projet."
            )
        else:
            st.error(f"Supabase a refusé la requête : {detail[:300]}")
        return
    onglets = st.tabs(["Noter un flash", "Sources", "Consignes et leçons", "Paramètres", "Historique"])
    with onglets[0]:
        page_noter(c, cfg)
    with onglets[1]:
        page_sources(c)
    with onglets[2]:
        page_consignes(c, cfg)
    with onglets[3]:
        page_parametres(c, cfg, version)
    with onglets[4]:
        page_historique(c)


main()
