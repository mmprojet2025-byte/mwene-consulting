"""Envoi des e-mails : une seule fonction, envoyer_email(), pour tout le site.

Mode démo (aucun serveur d'envoi configuré) : l'e-mail n'est pas envoyé, il est
affiché dans le terminal où tourne « flask run ». En production, le mode démo
n'affiche jamais le contenu (il peut contenir un lien secret, comme celui de
réinitialisation du mot de passe) : le journal note seulement qu'un e-mail n'a
pas été envoyé.

Les e-mails sont en texte brut, jamais en HTML. Les en-têtes sont construits par
email.message.EmailMessage, et les retours à la ligne sont retirés du sujet :
un texte saisi ne peut pas ajouter d'en-tête (destinataire caché, etc.).
"""

from email.message import EmailMessage

from flask import current_app

# Expéditeur affiché en mode démo (aucun e-mail ne part réellement).
EXPEDITEUR_DEMO = "Mwene Consulting <demo@localhost>"


def courriel_en_mode_demo():
    """Vrai si aucun serveur d'envoi n'est configuré (MAIL_SERVEUR vide)."""
    return not current_app.config.get("MAIL_SERVEUR")


def _sur_une_ligne(texte):
    """Retire les retours à la ligne (et espaces multiples) : pour les en-têtes."""
    return " ".join(str(texte).split())


def construire_message(destinataire, sujet, texte):
    message = EmailMessage()
    message["From"] = current_app.config.get("MAIL_EXPEDITEUR") or EXPEDITEUR_DEMO
    message["To"] = _sur_une_ligne(destinataire)
    message["Subject"] = _sur_une_ligne(sujet)
    message.set_content(texte)
    return message


def envoyer_email(destinataire, sujet, texte):
    """Envoie un e-mail en texte brut (ou l'affiche, en mode démo).

    Renvoie le message construit (EmailMessage).
    """
    message = construire_message(destinataire, sujet, texte)

    # Tests : les e-mails sont rangés dans une liste au lieu d'être envoyés
    # (fixture « courriels » de tests/conftest.py). Jamais réglé en dehors des tests.
    capture = current_app.config.get("COURRIELS_CAPTURES")
    if capture is not None:
        capture.append(message)
        return message

    if courriel_en_mode_demo():
        if current_app.config.get("PRODUCTION"):
            current_app.logger.warning("E-mail non envoyé : aucun serveur d'envoi configuré (MAIL_SERVEUR).")
        else:
            _afficher_dans_le_terminal(message)
        return message

    # Envoi réel : ajouté à l'étape 6 (SMTP).
    raise RuntimeError("Envoi SMTP pas encore disponible.")


def _afficher_dans_le_terminal(message):
    trait = "=" * 70
    print(
        f"\n{trait}\nE-MAIL (mode démo, non envoyé)\n"
        f"De : {message['From']}\nÀ : {message['To']}\nSujet : {message['Subject']}\n"
        f"{'-' * 70}\n{message.get_content()}{trait}\n",
        flush=True,
    )
