"""Tests de la configuration de production (étape 1.2 de la v3).

Les variables d'environnement sont fixées avec monkeypatch : rien n'est lu dans
le vrai environnement, aucun Redis n'est contacté, et la base est en mémoire
(DATABASE_URL=sqlite://), jamais celle du dossier instance/.
"""

import re

import pytest

from app import create_app
from app.config import ProductionConfig
from app.models import User, db

MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


class ProductionDeTest(ProductionConfig):
    """Production, mais avec des compteurs en mémoire (pas de Redis dans les tests)."""

    AUTORISER_COMPTEURS_EN_MEMOIRE = True


@pytest.fixture
def env(monkeypatch):
    """Toutes les variables obligatoires, avec des valeurs factices."""
    variables = {
        "SECRET_KEY": "cle-factice-de-test",
        "HOTES_AUTORISES": "mwene.test, www.mwene.test",
        "RATELIMIT_STORAGE_URI": "memory://",
        "DATABASE_URL": "sqlite://",
    }
    for nom, valeur in variables.items():
        monkeypatch.setenv(nom, valeur)
    monkeypatch.delenv("NOMBRE_DE_PROXYS", raising=False)
    return monkeypatch


def nouvelle_app(config=ProductionDeTest):
    app = create_app(config)
    with app.app_context():
        db.create_all()
    return app


# --- Variables obligatoires ---------------------------------------------------------


@pytest.mark.parametrize("nom", ["SECRET_KEY", "HOTES_AUTORISES", "RATELIMIT_STORAGE_URI"])
def test_variable_obligatoire_absente(env, nom):
    env.delenv(nom)
    with pytest.raises(RuntimeError, match=nom):
        create_app(ProductionDeTest)


@pytest.mark.parametrize("nom", ["SECRET_KEY", "HOTES_AUTORISES", "RATELIMIT_STORAGE_URI"])
def test_variable_obligatoire_vide(env, nom):
    env.setenv(nom, "  ")
    with pytest.raises(RuntimeError, match=nom):
        create_app(ProductionDeTest)


def test_message_d_erreur_sans_valeur_secrete(env):
    """Le message nomme la variable qui manque, jamais la valeur des autres."""
    env.delenv("HOTES_AUTORISES")
    with pytest.raises(RuntimeError) as erreur:
        create_app(ProductionDeTest)
    assert "cle-factice-de-test" not in str(erreur.value)


def test_compteurs_en_memoire_refuses_en_production(env):
    with pytest.raises(RuntimeError, match="memory://"):
        create_app(ProductionConfig)


def test_compteurs_redis_acceptes(env):
    """L'adresse est seulement enregistrée : Redis n'est pas contacté au démarrage."""
    env.setenv("RATELIMIT_STORAGE_URI", "redis://localhost:6379/0")
    app = create_app(ProductionConfig)
    assert app.config["RATELIMIT_STORAGE_URI"] == "redis://localhost:6379/0"


@pytest.mark.parametrize("valeur", ["deux", "-1", "1.5"])
def test_nombre_de_proxys_invalide(env, valeur):
    env.setenv("NOMBRE_DE_PROXYS", valeur)
    with pytest.raises(RuntimeError, match="NOMBRE_DE_PROXYS"):
        create_app(ProductionDeTest)


def test_reglages_de_production(env):
    app = create_app(ProductionDeTest)
    assert app.debug is False
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["REMEMBER_COOKIE_SECURE"] is True
    assert app.config["PREFERRED_URL_SCHEME"] == "https"
    assert app.config["TRUSTED_HOSTS"] == ["mwene.test", "www.mwene.test"]
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"


def test_wsgi_utilise_la_configuration_de_production(env):
    env.setenv("RATELIMIT_STORAGE_URI", "redis://localhost:6379/0")
    import wsgi

    assert wsgi.app.config["PRODUCTION"] is True
    assert wsgi.app.debug is False


# --- Hôte de confiance --------------------------------------------------------------


def test_hote_autorise(env):
    client = nouvelle_app().test_client()
    assert client.get("/pt/", base_url="https://mwene.test").status_code == 200
    assert client.get("/pt/", base_url="https://www.mwene.test").status_code == 200


def test_hote_inconnu_refuse(env):
    client = nouvelle_app().test_client()
    assert client.get("/pt/", base_url="https://site-pirate.test").status_code == 400


def test_liens_complets_avec_le_bon_hote_et_https(env):
    client = nouvelle_app().test_client()
    xml = client.get("/sitemap.xml", base_url="https://mwene.test").get_data(as_text=True)
    assert "https://mwene.test/pt/" in xml
    assert "site-pirate" not in xml


# --- HSTS ---------------------------------------------------------------------------


def test_hsts_en_production(env):
    client = nouvelle_app().test_client()
    reponse = client.get("/pt/", base_url="https://mwene.test")
    assert reponse.headers["Strict-Transport-Security"] == "max-age=31536000"


def test_pas_de_hsts_en_developpement(client):
    assert "Strict-Transport-Security" not in client.get("/pt/").headers


# --- ProxyFix et limite de tentatives -----------------------------------------------


def connexion_ratee(client, ip):
    adresse = "/pt/espace/connexion"
    entetes = {"X-Forwarded-For": ip, "X-Forwarded-Proto": "https", "X-Forwarded-Host": "mwene.test"}
    html = client.get(adresse, base_url="http://mwene.test", headers=entetes).get_data(as_text=True)
    jeton = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)
    return client.post(
        adresse,
        base_url="http://mwene.test",
        headers={**entetes, "Referer": "https://mwene.test/pt/espace/connexion"},
        data={"email": "inconnu@mwene.test", "mot_de_passe": "faux-mot-de-passe", "csrf_token": jeton},
    )


def test_avec_proxy_chaque_visiteur_a_ses_propres_essais(env):
    """NOMBRE_DE_PROXYS=1 : l'adresse IP comptée est celle donnée par le proxy."""
    env.setenv("NOMBRE_DE_PROXYS", "1")
    client = nouvelle_app().test_client()
    for _ in range(5):
        assert connexion_ratee(client, "203.0.113.1").status_code == 200
    assert connexion_ratee(client, "203.0.113.1").status_code == 429
    # Un autre visiteur, derrière le même proxy, n'est pas bloqué.
    assert connexion_ratee(client, "203.0.113.2").status_code == 200


def test_sans_proxy_l_entete_est_ignore(env):
    """NOMBRE_DE_PROXYS=0 : un faux X-Forwarded-For ne permet pas d'échapper à la limite."""
    client = nouvelle_app().test_client()
    for numero in range(5):
        assert connexion_ratee(client, f"198.51.100.{numero}").status_code == 200
    assert connexion_ratee(client, "198.51.100.99").status_code == 429


def test_connexion_fonctionne_en_production(env):
    app = nouvelle_app()
    with app.app_context():
        compte = User(email="rh@mwene.test", is_admin=True)
        compte.set_password(MOT_DE_PASSE)
        db.session.add(compte)
        db.session.commit()
    client = app.test_client()
    adresse = "/pt/espace/connexion"
    html = client.get(adresse, base_url="https://mwene.test").get_data(as_text=True)
    jeton = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)
    reponse = client.post(
        adresse,
        base_url="https://mwene.test",
        headers={"Referer": "https://mwene.test/pt/espace/connexion"},
        data={"email": "rh@mwene.test", "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton},
    )
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/pt/espace/tableau-de-bord"


# --- Hachage des mots de passe : scrypt en production, rapide seulement en test --------


def test_production_garde_scrypt(env):
    from app.config import Config, DevelopmentConfig, TestConfig
    from app.models import User

    assert ProductionConfig.METHODE_HACHAGE_MOT_DE_PASSE == "scrypt"
    assert Config.METHODE_HACHAGE_MOT_DE_PASSE == DevelopmentConfig.METHODE_HACHAGE_MOT_DE_PASSE == "scrypt"
    assert TestConfig.METHODE_HACHAGE_MOT_DE_PASSE != "scrypt"
    app = nouvelle_app()
    with app.app_context():
        compte = User(email="ana@exemple.com", is_admin=True)
        compte.set_password("mot-de-passe-factice-123")
        assert compte.password_hash.startswith("scrypt:")
        assert compte.check_password("mot-de-passe-factice-123")


def test_production_refuse_un_hachage_rapide(env):
    class ProductionHachageRapide(ProductionDeTest):
        METHODE_HACHAGE_MOT_DE_PASSE = "pbkdf2:sha256:1"

    with pytest.raises(RuntimeError, match="METHODE_HACHAGE_MOT_DE_PASSE"):
        nouvelle_app(ProductionHachageRapide)


def test_les_tests_utilisent_le_hachage_rapide(app):
    from app.models import User

    with app.app_context():
        compte = User(email="ana@exemple.com", is_admin=True)
        compte.set_password("mot-de-passe-factice-123")
        assert compte.password_hash.startswith("pbkdf2:sha256:1$")
        assert compte.check_password("mot-de-passe-factice-123")
        assert not compte.check_password("autre-mot-de-passe-1")
