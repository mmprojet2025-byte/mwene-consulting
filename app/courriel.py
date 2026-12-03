"""Envoi des e-mails : une seule fonction, envoyer_email(), pour tout le site.

Trois façons de « partir » :
- tests : COURRIELS_CAPTURES est une liste (fixture « courriels ») : l'e-mail y
  est rangé, rien n'est envoyé ni affiché ;
- mode démo (aucun serveur d'envoi configuré, MAIL_SERVEUR vide) : l'e-mail est
  affiché dans le terminal où tourne « flask run ». En production, le mode démo
  n'affiche jamais le contenu (il peut contenir un lien secret, comme celui de
  réinitialisation du mot de passe) : le journal note seulement qu'un e-mail
  n'a pas été envoyé ;
- envoi réel par SMTP (bibliothèque standard smtplib), toujours chiffré
  (STARTTLS ou SSL, certificat vérifié), avec un délai maximal de 10 secondes.

Les e-mails sont en texte brut, jamais en HTML. Les en-têtes sont construits par
email.message.EmailMessage, et les retours à la ligne sont retirés du sujet et
du destinataire : un texte saisi ne peut pas ajouter d'en-tête (destinataire
caché, etc.).

Un échec d'envoi ne casse jamais l'action en cours (candidature enregistrée,
lien demandé…) : envoyer_email() attrape l'erreur, et le journal ne garde que
son type (jamais l'adresse, le contenu ni le mot de passe SMTP).
"""

import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from flask import current_app

# Expéditeur affiché en mode démo (aucun e-mail ne part réellement).
EXPEDITEUR_DEMO = "Mwene Consulting <demo@localhost>"

# Délai maximal (secondes) pour joindre le serveur SMTP et lui parler.
DELAI_SMTP = 10


def courriel_en_mode_demo():
    """Vrai si aucun serveur d'envoi n'est configuré (MAIL_SERVEUR vide)."""
    return not current_app.config.get("MAIL_SERVEUR")


def _sur_une_ligne(texte):
    """Retire les retours à la ligne (et espaces multiples) : pour les en-têtes."""
    return " ".join(str(texte).split())


def _domaine(expediteur):
    """Domaine de l'adresse d'expédition (« rh@mwene.test » -> « mwene.test »)."""
    adresse = parseaddr(str(expediteur))[1]
    domaine = adresse.rpartition("@")[2]
    return domaine or "localhost"


def construire_message(destinataire, sujet, texte, repondre_a=None):
    message = EmailMessage()
    message["From"] = current_app.config.get("MAIL_EXPEDITEUR") or EXPEDITEUR_DEMO
    message["To"] = _sur_une_ligne(destinataire)
    message["Subject"] = _sur_une_ligne(sujet)
    if repondre_a:
        # Les réponses du destinataire vont à cette adresse (le compte qui écrit).
        message["Reply-To"] = _sur_une_ligne(repondre_a)
    # Domaine donné explicitement : sans lui, make_msgid() interroge le DNS
    # (socket.getfqdn), ce qui peut prendre plusieurs secondes.
    message["Message-ID"] = make_msgid(domain=_domaine(message["From"]))
    message.set_content(texte)
    return message


def _envoyer_par_smtp(config, message):
    """Envoie le message au serveur SMTP décrit par « config » (un simple dict :
    utilisable hors du contexte de l'application, dans un fil d'arrière-plan)."""
    contexte = ssl.create_default_context()  # vérifie le certificat du serveur
    if config["MAIL_SECURITE"] == "ssl":
        connexion = smtplib.SMTP_SSL(config["MAIL_SERVEUR"], config["MAIL_PORT"],
                                     timeout=DELAI_SMTP, context=contexte)
    else:
        connexion = smtplib.SMTP(config["MAIL_SERVEUR"], config["MAIL_PORT"], timeout=DELAI_SMTP)
    with connexion:
        if config["MAIL_SECURITE"] != "ssl":
            connexion.starttls(context=contexte)
        if config["MAIL_UTILISATEUR"]:
            connexion.login(config["MAIL_UTILISATEUR"], config["MAIL_MOT_DE_PASSE"])
        connexion.send_message(message)


def _envoyer_sans_echec(config, journal, message):
    try:
        _envoyer_par_smtp(config, message)
        return True
    except (smtplib.SMTPException, OSError) as erreur:  # OSError : réseau, délai, TLS
        journal.warning("E-mail non envoyé (%s).", type(erreur).__name__)
        return False


def lancer_en_arriere_plan(fonction, *arguments):
    """Lance fonction(*arguments) dans un fil séparé (les tests la remplacent par
    un appel direct). Limite connue : un e-mail en cours est perdu si le serveur
    s'arrête à ce moment-là (pas de file d'attente)."""
    threading.Thread(target=fonction, args=arguments, daemon=True).start()


def envoyer_email(destinataire, sujet, texte, en_arriere_plan=False, repondre_a=None):
    """Envoie un e-mail en texte brut (ou l'affiche, en mode démo).

    en_arriere_plan=True : l'envoi SMTP se fait dans un fil séparé, et la page
    répond sans attendre le serveur d'e-mail. Utilisé quand le temps de réponse
    ne doit rien révéler (« mot de passe oublié ») ou ne doit pas ralentir le
    visiteur (candidature).

    Renvoie le message construit (EmailMessage). Ne lève jamais d'erreur d'envoi.
    """
    message = construire_message(destinataire, sujet, texte, repondre_a)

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

    config = {cle: current_app.config.get(cle) for cle in
              ("MAIL_SERVEUR", "MAIL_PORT", "MAIL_SECURITE", "MAIL_UTILISATEUR", "MAIL_MOT_DE_PASSE")}
    journal = current_app.logger
    if en_arriere_plan:
        lancer_en_arriere_plan(_envoyer_sans_echec, config, journal, message)
    else:
        _envoyer_sans_echec(config, journal, message)
    return message


def _afficher_dans_le_terminal(message):
    trait = "=" * 70
    print(
        f"\n{trait}\nE-MAIL (mode démo, non envoyé)\n"
        f"De : {message['From']}\nÀ : {message['To']}\nSujet : {message['Subject']}\n"
        f"{'-' * 70}\n{message.get_content()}{trait}\n",
        flush=True,
    )
