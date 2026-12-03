"""Tests des e-mails automatiques (étape 6 de la v3).

Aucun e-mail réel : la fixture « courriels » les capture, et les tests de
l'envoi SMTP utilisent un faux serveur (FauxSmtp). Toute vraie connexion SMTP
échoue (fixture aucun_envoi_reel de conftest.py).
"""

import io
import logging
import re
import smtplib

import pytest

from app import courriel, create_app
from app.config import TestConfig
from app.courriel import envoyer_email
from app.i18n import LANGUES, t
from app.models import Candidate, Company, Country, JobOffer, User, ajouter_pays_initiaux, db
from app.notifications import remplir_modele

MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola)
        autre = Company(nom="Autre", country=angola)
        rh_fr = User(email="rh-fr@client.test", company=entreprise, langue="fr")
        rh_defaut = User(email="rh@client.test", company=entreprise)  # langue du pays : pt
        rh_inactif = User(email="ancien@client.test", company=entreprise, actif=False)
        rh_autre = User(email="rh@autre.test", company=autre)
        for compte in (rh_fr, rh_defaut, rh_inactif, rh_autre):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista {lien}", description="D", langue="pt", devise="AOA")
        db.session.add_all([entreprise, autre, rh_fr, rh_defaut, rh_inactif, rh_autre, offre])
        db.session.commit()
        return {"offre": offre.id, "public": offre.identifiant_public}


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def postuler(client, identifiant, lang="fr", **champs):
    adresse = f"/{lang}/offres/{identifiant}"
    formulaire = {
        "nom": "Ana", "email": "ana@exemple.test", "consentement": "oui",
        "cv": (io.BytesIO(b"%PDF-1.4 cv"), "cv.pdf"), "csrf_token": jeton(client, adresse),
    }
    formulaire.update(champs)
    return client.post(adresse, data=formulaire, content_type="multipart/form-data")


def par_destinataire(courriels):
    return {message["To"]: message for message in courriels}


# --- Après une candidature ---------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_confirmation_au_candidat_dans_sa_langue(client, donnees, courriels, lang):
    assert postuler(client, donnees["public"], lang=lang).status_code == 302
    message = par_destinataire(courriels)["ana@exemple.test"]
    attendu = remplir_modele(t("email_confirmation_subject", lang), {"offre": "Contabilista {lien}"})
    assert message["Subject"] == attendu
    corps = message.get_content()
    assert "Kianda Lda" in corps
    assert "Contabilista {lien}" in corps  # un marqueur dans le titre reste tel quel


def test_confirmation_sans_texte_saisi_par_le_visiteur(client, donnees, courriels):
    """Pas de relais de spam : le nom saisi n'apparaît nulle part dans l'e-mail."""
    postuler(client, donnees["public"], nom="Gagnez 1000 dollars sur http://arnaque.test")
    message = par_destinataire(courriels)["ana@exemple.test"]
    assert "arnaque" not in message.as_string()
    assert "1000" not in message.as_string()


def test_alerte_a_chaque_compte_actif_dans_sa_langue(client, donnees, courriels):
    postuler(client, donnees["public"], lang="en")
    messages = par_destinataire(courriels)
    # Candidat + 2 comptes actifs ; ni le compte désactivé, ni l'autre entreprise.
    assert set(messages) == {"ana@exemple.test", "rh-fr@client.test", "rh@client.test"}
    francais = messages["rh-fr@client.test"]
    portugais = messages["rh@client.test"]
    assert francais["Subject"].startswith(t("email_alerte_subject", "fr").split("{")[0])
    assert portugais["Subject"].startswith(t("email_alerte_subject", "pt").split("{")[0])
    assert f"/fr/espace/offres/{donnees['offre']}/candidats" in francais.get_content()
    assert f"/pt/espace/offres/{donnees['offre']}/candidats" in portugais.get_content()


def test_alerte_sans_donnees_du_candidat(client, donnees, courriels):
    postuler(client, donnees["public"], nom="Ana Kiala Unique")
    alerte = par_destinataire(courriels)["rh@client.test"].as_string()
    assert "Ana Kiala Unique" not in alerte
    assert "ana@exemple.test" not in alerte
    assert "%PDF" not in alerte
    assert par_destinataire(courriels)["rh@client.test"].get_content_type() == "text/plain"


@pytest.mark.parametrize("champs", [{"consentement": ""}, {"email": "pas-un-email"}, {"website": "robot"}])
def test_aucun_email_sans_candidature(client, donnees, courriels, champs):
    postuler(client, donnees["public"], **champs)
    assert courriels == []


def test_echec_d_envoi_n_annule_pas_la_candidature(app, client, donnees, monkeypatch, caplog):
    """Serveur SMTP configuré mais injoignable : la candidature est enregistrée,
    le journal ne note que le type d'erreur."""
    app.config.update(MAIL_SERVEUR="smtp.exemple.test", MAIL_PORT=587, MAIL_SECURITE="starttls",
                      MAIL_UTILISATEUR="u", MAIL_MOT_DE_PASSE="secret-smtp", MAIL_EXPEDITEUR="rh@mwene.test")

    def injoignable(*args, **kwargs):
        raise TimeoutError("délai dépassé")

    monkeypatch.setattr(smtplib, "SMTP", injoignable)
    with caplog.at_level(logging.WARNING):
        assert postuler(client, donnees["public"]).status_code == 302
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Candidate.id))) == 1
    assert "TimeoutError" in caplog.text
    assert "ana@exemple.test" not in caplog.text
    assert "secret-smtp" not in caplog.text


# --- Envoi réel (faux serveur SMTP) -----------------------------------------------------


class FauxSmtp:
    """Imite smtplib.SMTP / SMTP_SSL et note ce qui lui est demandé."""

    instances = []

    def __init__(self, serveur, port, timeout=None, context=None):
        self.serveur, self.port, self.timeout = serveur, port, timeout
        self.tls = context is not None
        self.identifiants = None
        self.messages = []
        FauxSmtp.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        self.tls = context is not None

    def login(self, utilisateur, mot_de_passe):
        self.identifiants = (utilisateur, mot_de_passe)

    def send_message(self, message):
        self.messages.append(message)


@pytest.fixture
def faux_smtp(app, monkeypatch):
    FauxSmtp.instances = []
    monkeypatch.setattr(smtplib, "SMTP", FauxSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FauxSmtp)
    app.config.update(MAIL_SERVEUR="smtp.exemple.test", MAIL_PORT=587, MAIL_SECURITE="starttls",
                      MAIL_UTILISATEUR="utilisateur", MAIL_MOT_DE_PASSE="secret-smtp",
                      MAIL_EXPEDITEUR="Mwene <rh@mwene.test>")
    return FauxSmtp.instances


def test_envoi_smtp_avec_starttls(app, faux_smtp):
    with app.test_request_context():
        envoyer_email("ana@exemple.test", "Sujet", "Texte")
    (connexion,) = faux_smtp
    assert (connexion.serveur, connexion.port, connexion.timeout) == ("smtp.exemple.test", 587, courriel.DELAI_SMTP)
    assert connexion.tls
    assert connexion.identifiants == ("utilisateur", "secret-smtp")
    (message,) = connexion.messages
    assert message["From"] == "Mwene <rh@mwene.test>"
    assert message["To"] == "ana@exemple.test"


def test_envoi_smtp_ssl(app, faux_smtp):
    app.config.update(MAIL_SECURITE="ssl", MAIL_PORT=465)
    with app.test_request_context():
        envoyer_email("ana@exemple.test", "Sujet", "Texte")
    assert faux_smtp[0].port == 465 and faux_smtp[0].tls


def test_pas_d_injection_d_en_tete(app, faux_smtp):
    with app.test_request_context():
        envoyer_email("ana@exemple.test\nBcc: cache@exemple.test", "Sujet\nBcc: cache@exemple.test", "Texte")
    message = faux_smtp[0].messages[0]
    assert message["Bcc"] is None
    assert "\n" not in message["Subject"]


def test_mode_demo_affiche_dans_le_terminal(app, capsys):
    with app.test_request_context():
        envoyer_email("ana@exemple.test", "Sujet démo", "Texte démo")
    sortie = capsys.readouterr().out
    assert "mode démo" in sortie and "Sujet démo" in sortie and "Texte démo" in sortie


# --- Réglages lus dans l'environnement ------------------------------------------------------


class ConfigAvecEnvironnement(TestConfig):
    MAIL_SERVEUR = None  # lu dans l'environnement, comme en développement et en production


@pytest.fixture
def environnement(monkeypatch):
    for nom in ("MAIL_SERVEUR", "MAIL_PORT", "MAIL_SECURITE", "MAIL_UTILISATEUR", "MAIL_MOT_DE_PASSE", "MAIL_EXPEDITEUR"):
        monkeypatch.delenv(nom, raising=False)
    return monkeypatch


def test_sans_serveur_mode_demo(environnement):
    assert create_app(ConfigAvecEnvironnement).config["MAIL_SERVEUR"] == ""


def test_reglages_lus(environnement):
    environnement.setenv("MAIL_SERVEUR", "smtp.exemple.test")
    environnement.setenv("MAIL_EXPEDITEUR", "rh@mwene.test")
    environnement.setenv("MAIL_MOT_DE_PASSE", "secret-smtp")
    config = create_app(ConfigAvecEnvironnement).config
    assert (config["MAIL_PORT"], config["MAIL_SECURITE"]) == (587, "starttls")
    assert config["MAIL_MOT_DE_PASSE"] == "secret-smtp"


@pytest.mark.parametrize("variables,nom", [
    ({"MAIL_SERVEUR": "smtp.exemple.test"}, "MAIL_EXPEDITEUR"),
    ({"MAIL_SERVEUR": "s", "MAIL_EXPEDITEUR": "e@x.test", "MAIL_SECURITE": "aucune"}, "MAIL_SECURITE"),
    ({"MAIL_SERVEUR": "s", "MAIL_EXPEDITEUR": "e@x.test", "MAIL_PORT": "abc"}, "MAIL_PORT"),
])
def test_reglages_invalides(environnement, variables, nom):
    for cle, valeur in variables.items():
        environnement.setenv(cle, valeur)
    with pytest.raises(RuntimeError, match=nom):
        create_app(ConfigAvecEnvironnement)


# --- Langue des e-mails dans « Mon compte » ----------------------------------------------


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def test_choisir_la_langue_des_emails(app, client, donnees):
    se_connecter(client, "rh@client.test")
    reponse = client.post("/pt/espace/mon-compte/langue",
                          data={"langue": "en", "csrf_token": jeton(client, "/pt/espace/mon-compte")})
    assert reponse.status_code == 302
    with app.app_context():
        compte = db.session.execute(db.select(User).filter_by(email="rh@client.test")).scalar_one()
        assert compte.langue == "en"


@pytest.mark.parametrize("langue", ["de", "", "../en"])
def test_langue_invalide(app, client, donnees, langue):
    se_connecter(client, "rh@client.test")
    reponse = client.post("/pt/espace/mon-compte/langue",
                          data={"langue": langue, "csrf_token": jeton(client, "/pt/espace/mon-compte")})
    assert reponse.status_code == 400
    with app.app_context():
        assert db.session.execute(db.select(User).filter_by(email="rh@client.test")).scalar_one().langue is None


def test_langue_sans_csrf(client, donnees):
    se_connecter(client, "rh@client.test")
    assert client.post("/pt/espace/mon-compte/langue", data={"langue": "en"}).status_code == 400


def test_langue_sans_connexion(client, donnees):
    assert client.post("/pt/espace/mon-compte/langue", data={"langue": "en"}).status_code in (302, 400)


def test_lien_envoye_par_l_admin_dans_la_langue_du_compte(app, client, donnees, courriels):
    with app.app_context():
        admin = User(email="admin@mwene.test", is_admin=True)
        admin.set_password(MOT_DE_PASSE)
        db.session.add(admin)
        db.session.commit()
        id_compte = db.session.execute(db.select(User).filter_by(email="rh-fr@client.test")).scalar_one().id
    se_connecter(client, "admin@mwene.test")
    client.post(f"/pt/espace/admin/comptes/{id_compte}/lien-reinitialisation",
                data={"csrf_token": jeton(client, f"/pt/espace/admin/comptes/{id_compte}")})
    (message,) = courriels
    assert message["Subject"] == t("email_reset_subject", "fr")
    assert "/fr/espace/reinitialiser/" in message.get_content()


def test_remplir_modele_en_une_passe():
    assert remplir_modele("{a} {b}", {"a": "{b}", "b": "x"}) == "{b} x"
    assert remplir_modele("{0.__class__} {a}", {"a": "1"}) == "{0.__class__} 1"
