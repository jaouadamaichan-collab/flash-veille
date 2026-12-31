"""Envoi du brouillon par Gmail (mot de passe d'application), comme veille-ftt. Destinataire : le pilote, et lui seul."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

MIME_DOCX = ("application", "vnd.openxmlformats-officedocument.wordprocessingml.document")


class DestinataireRefuse(RuntimeError):
    pass


def verifier_destinataire(destinataire: str, adresse_pilote: str) -> str:
    d = (destinataire or "").strip().lower()
    if d != adresse_pilote.strip().lower():
        raise DestinataireRefuse(
            f"Envoi refusé : le destinataire {d!r} n'est pas l'adresse du pilote déclarée dans config/parametres.yaml"
        )
    return d


def construire(expediteur: str, destinataire: str, sujet: str, corps: str, piece: tuple[str, bytes] | None) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = sujet, expediteur, destinataire
    msg.set_content(corps)
    if piece:
        nom, contenu = piece
        msg.add_attachment(contenu, maintype=MIME_DOCX[0], subtype=MIME_DOCX[1], filename=nom)
    return msg


def envoyer(expediteur: str, mot_de_passe: str, destinataire: str, adresse_pilote: str, sujet: str, corps: str,
            piece: tuple[str, bytes] | None = None) -> None:
    destinataire = verifier_destinataire(destinataire, adresse_pilote)
    msg = construire(expediteur, destinataire, sujet, corps, piece)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(expediteur, mot_de_passe)
        smtp.send_message(msg, to_addrs=[destinataire])


def corps_brouillon(periode, flash: dict, problemes: list[str], cout: float, url_app: str, test: bool,
                    notation: str = "") -> str:
    n = {niv: sum(1 for s in flash["signaux"] if s["niveau"] == niv) for niv in ("À agir", "À surveiller", "Pour info")}
    une = next((s["titre"] for s in flash["signaux"] if s["une"]), "aucun signal")
    pb = "; ".join(problemes[:6]) + (f" (+{len(problemes) - 6} autres, détail dans l'app)" if len(problemes) > 6 else "")
    lignes = [
        f"{'TEST – ' if test else ''}Brouillon du flash n° {periode.numero:02d}, période {periode.libelle}, envoi prévu le jeudi {periode.envoi:%d/%m/%Y} à 10 h.",
        f"Signaux : {n['À agir']} À agir, {n['À surveiller']} À surveiller, {n['Pour info']} Pour info.",
        f"À la une : {une}.",
        "À faire avant l'envoi : faire relire les signaux « À agir » par un expert, puis supprimer la mention « brouillon » du nom du fichier.",
        f"Vos retours sur les signaux et les actions : {url_app or '(adresse de l’app à renseigner dans le secret URL_APP_RETOURS)'}"
        + (f" ({notation})" if notation else ""),
        f"Problèmes rencontrés : {pb or 'aucun'}. Coût estimé : {cout:.2f} $.",
    ]
    return "\n".join(lignes) + "\n"


def corps_rappel(edition: dict, notes: int, total: int, url_app: str, collecte) -> str:
    return (
        f"Le flash n° {edition['numero']:02d} n'a que {notes} signal(aux) noté(s) sur {total}.\n"
        f"La prochaine collecte a lieu demain soir, mardi {collecte:%d/%m/%Y} : les retours saisis d'ici là servent au flash suivant.\n"
        f"Noter les signaux : {url_app or '(adresse de l’app à renseigner dans le secret URL_APP_RETOURS)'}\n"
    )
