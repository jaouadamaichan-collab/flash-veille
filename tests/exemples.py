"""Données d'exemple partagées par les tests."""

from datetime import date

from flash import calendrier

PERIODE = calendrier.periode_pour(date(2027, 1, 12), date(2027, 1, 12))

URL_A = "https://www.italgas.it/en/press/avetrana-reverse-flow"
URL_B = "https://www.snam.it/en/media/news/avetrana"
URL_C = "https://www.cre.fr/deliberations/2027-01-07-biomethane"
URL_D = "https://www.energeek.fr/cre-biomethane-tarif"
URL_E = "https://www.tokyo-gas.co.jp/en/news/methanation-2027"


def candidats_bruts():
    return [
        {"titre": "Italgas met en service un poste de rebours à Avetrana", "faits": "Mise en service le 5 janvier.",
         "date_evenement": "2027-01-05", "programme": "P1",
         "sources": [{"nom": "Italgas", "url": URL_A, "date": "2027-01-05"}, {"nom": "Snam", "url": URL_B, "date": "2027-01-06"}]},
        {"titre": "La CRE révise le tarif d'injection du biométhane", "faits": "Délibération du 7 janvier.",
         "date_evenement": "2027-01-07", "programme": "P1",
         "sources": [{"nom": "CRE", "url": URL_C, "date": "2027-01-07"}, {"nom": "L'EnerGeek", "url": URL_D, "date": "2027-01-08"}]},
        {"titre": "Tokyo Gas lance un pilote de méthanation", "faits": "Annonce du 9 janvier.",
         "date_evenement": "2027-01-09", "programme": "P1",
         "sources": [{"nom": "Tokyo Gas", "url": URL_E, "date": "2027-01-09"}]},
        {"titre": "Signal inventé", "faits": "…", "date_evenement": "2027-01-08",
         "sources": [{"nom": "Inconnu", "url": "https://exemple.invente/page", "date": "2027-01-08"}]},
        {"titre": "Ancien fait", "faits": "…", "date_evenement": "2026-11-02",
         "sources": [{"nom": "CRE", "url": URL_C, "date": "2026-11-02"}]},
    ]


URLS_VUES = {URL_A, URL_B, URL_C, URL_D, URL_E}


def flash_redige():
    return {
        "a_la_une": {"texte": "Italgas met en service un poste de rebours ; c'est la brique qui limite nos raccordements."},
        "signaux": [
            {"a_la_une": True, "niveau": "À agir", "titre": "Italgas met en service un poste de rebours à Avetrana",
             "texte": "Mise en service le 5 janvier, 2 000 Nm3/h.", "etiquette": "Fait", "domaine": "rebours", "horizon": "court",
             "programme": "P1", "action": {"texte": "Demander un retour d'expérience", "destinataire": "", "date": "2027-01-28"},
             "sources": [{"nom": "Italgas", "url": URL_A, "date": "2027-01-05"}, {"nom": "Snam", "url": URL_B, "date": "2027-01-06"}]},
            {"niveau": "À agir", "titre": "Tokyo Gas lance un pilote de méthanation", "texte": "Annonce du 9 janvier.",
             "etiquette": "Fait", "domaine": "méthanation", "horizon": "moyen", "programme": "P1",
             "action": {"texte": "Suivre le pilote", "destinataire": "chef du programme", "date": "2027-02-01"},
             "sources": [{"nom": "Tokyo Gas", "url": URL_E, "date": "2027-01-09"}]},
            {"niveau": "Pour info", "titre": "La CRE révise le tarif d'injection du biométhane", "texte": "Délibération du 7 janvier.",
             "etiquette": "Fait", "domaine": "tarifs", "horizon": "court", "programme": "P1", "action": None,
             "sources": [{"nom": "CRE", "url": URL_C, "date": "2027-01-07"}]},
        ],
        "a_venir": [{"date": "2027-01-13", "evenement": "Trop tôt"}, {"date": "2027-02-03", "evenement": "Salon Expobiogaz"},
                    {"date": "2027-04-30", "evenement": "Trop tard"}],
        "diffusion": "Interne",
        "ecartes": [{"candidat": 1, "raison": "doublon"}],
    }
