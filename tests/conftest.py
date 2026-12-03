"""Fixtures partagées par tous les tests.

pytest lit ce fichier automatiquement. Un test qui demande un paramètre
nommé « app » ou « client » reçoit l'objet fabriqué ici.
"""

import smtplib

import pytest

from app import courriel, create_app
from app.config import TestConfig
from app.models import db


@pytest.fixture
def app(tmp_path):
    """Une application neuve, réglée pour les tests.

    Sa base SQLite est en mémoire : les tables sont créées avant le test
    et supprimées après. Chaque test part donc d'une base vide.
    Les CV envoyés vont dans un dossier temporaire propre à chaque test
    (tmp_path, fourni par pytest), jamais dans le vrai dossier instance/.
    """
    app = create_app(TestConfig)
    app.config["DOSSIER_CV"] = str(tmp_path / "cv")
    # On n'ouvre le contexte que le temps de créer puis de supprimer les tables.
    # S'il restait ouvert pendant le test, toutes les requêtes du client de test
    # partageraient le même « g » (et donc g.lang).
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.drop_all()


@pytest.fixture
def client(app):
    """Un faux navigateur qui envoie des requêtes à l'application."""
    return app.test_client()


@pytest.fixture
def courriels(app):
    """Liste des e-mails « envoyés » pendant le test (objets EmailMessage).

    envoyer_email() (app/courriel.py) les range ici au lieu de les envoyer ou
    de les afficher : aucun e-mail réel n'est jamais envoyé par les tests.
    """
    app.config["COURRIELS_CAPTURES"] = []
    return app.config["COURRIELS_CAPTURES"]


class ConnexionSmtpInterdite(Exception):
    pass


@pytest.fixture(autouse=True)
def aucun_envoi_reel(monkeypatch):
    """Aucun test ne joint un vrai serveur d'e-mail : toute connexion SMTP échoue
    (les tests de l'envoi réel remplacent smtplib.SMTP par un faux serveur).
    Les envois « en arrière-plan » se font tout de suite, dans le test lui-même."""

    def interdit(*args, **kwargs):
        raise ConnexionSmtpInterdite("connexion SMTP réelle interdite pendant les tests")

    monkeypatch.setattr(smtplib, "SMTP", interdit)
    monkeypatch.setattr(smtplib, "SMTP_SSL", interdit)
    monkeypatch.setattr(courriel, "lancer_en_arriere_plan", lambda fonction, *arguments: fonction(*arguments))
