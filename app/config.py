"""Réglages de l'application.

Chaque classe regroupe les réglages d'un environnement.
create_app() choisit la classe à utiliser.
"""

import os
from datetime import timedelta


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

    # Méthode de hachage des mots de passe (werkzeug) : scrypt partout, sauf dans
    # TestConfig. En production, create_app() refuse toute autre valeur.
    METHODE_HACHAGE_MOT_DE_PASSE = "scrypt"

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

    # E-mails (app/courriel.py). None = lus dans les variables d'environnement
    # MAIL_SERVEUR, MAIL_PORT, MAIL_SECURITE, MAIL_UTILISATEUR, MAIL_MOT_DE_PASSE et
    # MAIL_EXPEDITEUR par create_app() (voir _regler_courriel). Sans serveur d'envoi :
    # mode démo, les e-mails sont affichés dans le terminal au lieu d'être envoyés.
    # Le mot de passe SMTP n'est jamais écrit dans le code.
    MAIL_SERVEUR = None

    # Durée de validité du cookie de session : au-delà, il faut se reconnecter.
    # Flask vérifie l'âge de la signature du cookie à chaque requête.
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)


class DevelopmentConfig(Config):
    """Réglages pour travailler en local."""

    DEBUG = True
    # Fichier SQLite. Un chemin relatif est placé par Flask-SQLAlchemy dans
    # le dossier instance/ (créé automatiquement, jamais commité).
    SQLALCHEMY_DATABASE_URI = "sqlite:///mwene.db"


class ProductionConfig(Config):
    """Réglages pour le site en ligne (point d'entrée : wsgi.py).

    Les secrets et les réglages propres au serveur sont lus dans les variables
    d'environnement par create_app() (voir _regler_production dans app/__init__.py),
    qui refuse de démarrer si une variable obligatoire manque :
    - SECRET_KEY (obligatoire, sans valeur de repli) ;
    - HOTES_AUTORISES (obligatoire) : noms de domaine du site, séparés par des virgules ;
    - RATELIMIT_STORAGE_URI (obligatoire) : compteurs partagés, par exemple redis://… ;
    - NOMBRE_DE_PROXYS (facultatif, 0 par défaut) : nombre de proxys devant l'application ;
    - DATABASE_URL (facultative) : adresse de la base, SQLite dans instance/ par défaut ;
    - ANTHROPIC_API_KEY (facultative) : sans elle, mode démo.
    """

    DEBUG = False
    SECRET_KEY = None
    SECRET_KEY_OBLIGATOIRE = True
    # Active la lecture et la vérification des variables ci-dessus dans create_app().
    PRODUCTION = True
    # Le cookie de session n'est envoyé que par HTTPS (de même pour « se souvenir de moi »).
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    # Les adresses complètes (url_for(..., _external=True)) commencent par https://.
    PREFERRED_URL_SCHEME = "https"
    # En-tête Strict-Transport-Security : le navigateur n'utilise plus que HTTPS.
    HSTS = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///mwene.db"
    # Compteurs en mémoire refusés en production : ils ne sont pas partagés entre
    # les processus du serveur, et la limite de tentatives serait contournable.
    # Seuls les tests mettent cette option à True.
    AUTORISER_COMPTEURS_EN_MEMOIRE = False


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
    # De même, pas de serveur d'e-mail : mode démo (les tests capturent les e-mails).
    MAIL_SERVEUR = ""
    # Hachage rapide (une seule itération) : scrypt est volontairement lent, et les
    # tests créent des centaines de comptes. UNIQUEMENT pour les tests : ces
    # empreintes ne protégeraient rien. La production refuse cette valeur.
    METHODE_HACHAGE_MOT_DE_PASSE = "pbkdf2:sha256:1"
