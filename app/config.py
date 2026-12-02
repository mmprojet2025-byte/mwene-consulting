"""Réglages de l'application.

Chaque classe regroupe les réglages d'un environnement.
create_app() choisit la classe à utiliser.
"""

import os


class Config:
    """Réglages communs à tous les environnements."""

    # Clé qui signe les cookies de session. Elle se lit dans la variable
    # d'environnement SECRET_KEY et ne doit jamais être écrite dans le code.
    # La valeur de repli ne sert qu'en développement local.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-non-secrete-a-changer")

    # Cookie de session (connexion à l'Espace Recrutement) :
    # « Lax » = le navigateur ne l'envoie pas quand un autre site soumet un
    # formulaire vers le nôtre (protection CSRF en plus du jeton de Flask-WTF).
    # HttpOnly (JavaScript ne peut pas le lire) est déjà activé par Flask.
    SESSION_COOKIE_SAMESITE = "Lax"

    # Compteurs de Flask-Limiter (tentatives de connexion) gardés en mémoire :
    # suffisant en développement et en test. Remis à zéro au redémarrage.
    RATELIMIT_STORAGE_URI = "memory://"

    # Taille maximale d'une requête entière : un CV de 5 Mo (limite vérifiée dans
    # app/cv.py) + les autres champs, avec une marge. Au-delà, Flask arrête la
    # lecture et répond 413 avant même d'avoir tout reçu.
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024

    # Dossier des CV : None = « uploads » dans le dossier instance/ (voir create_app).
    # Jamais dans static/ : un CV ne doit pas avoir d'adresse publique.
    DOSSIER_CV = None

    # Clé de l'API de l'IA : None = lue dans la variable d'environnement
    # ANTHROPIC_API_KEY par create_app(). La commande « flask » charge le fichier
    # .env (grâce à python-dotenv) avant de démarrer. Sans clé : mode démo.
    # Jamais écrite dans le code.
    ANTHROPIC_API_KEY = None


class DevelopmentConfig(Config):
    """Réglages pour travailler en local."""

    DEBUG = True
    # Fichier SQLite. Un chemin relatif est placé par Flask-SQLAlchemy dans
    # le dossier instance/ (créé automatiquement, jamais commité).
    SQLALCHEMY_DATABASE_URI = "sqlite:///mwene.db"


class ProductionConfig(Config):
    """Réglages pour le site en ligne.

    SECRET_KEY n'a pas de valeur de repli : create_app() lit la variable
    d'environnement et refuse de démarrer si elle est absente ou vide.
    """

    DEBUG = False
    SECRET_KEY = None
    SECRET_KEY_OBLIGATOIRE = True
    # Le cookie de session n'est envoyé que par HTTPS.
    SESSION_COOKIE_SECURE = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///mwene.db"


class TestConfig(Config):
    """Réglages utilisés par pytest."""

    TESTING = True
    SECRET_KEY = "cle-de-test"
    # Base SQLite en mémoire : vide au départ, aucun fichier créé,
    # et une base neuve pour chaque test.
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    # Chaîne vide (et non None) : la variable d'environnement n'est jamais lue
    # pendant les tests, qui sont donc en mode démo. Les tests de l'IA mettent une
    # clé factice ET remplacent l'appel à l'IA : aucun appel réel, aucun coût.
    ANTHROPIC_API_KEY = ""
