"""Tests de la configuration de production et des en-têtes de sécurité."""

import pytest

from app import create_app
from app.config import ProductionConfig

# --- ProductionConfig ------------------------------------------------------------


@pytest.fixture(autouse=True)
def autres_variables_de_production(monkeypatch):
    """Variables obligatoires en production autres que SECRET_KEY (voir test_production.py)."""
    monkeypatch.setenv("HOTES_AUTORISES", "localhost")
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "redis://localhost:6379/0")  # jamais contacté ici
    monkeypatch.setenv("DATABASE_URL", "sqlite://")


def test_production_avec_secret_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "cle-factice-de-test")
    app = create_app(ProductionConfig)
    assert app.debug is False
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["SECRET_KEY"] == "cle-factice-de-test"


@pytest.mark.parametrize("valeur", [None, "", "   "])
def test_production_refuse_de_demarrer_sans_secret_key(monkeypatch, valeur):
    """Absente ou vide : pas de valeur de repli, l'application ne démarre pas."""
    if valeur is None:
        monkeypatch.delenv("SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("SECRET_KEY", valeur)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(ProductionConfig)


# --- En-têtes de sécurité --------------------------------------------------------

ENTETES = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


@pytest.mark.parametrize(
    "adresse",
    [
        "/",  # redirection
        "/pt/",  # page de la vitrine
        "/fr/espace/connexion",  # Espace Recrutement
        "/en/page-inexistante",  # 404
        "/sitemap.xml",
        "/static/css/style.css",  # fichier statique
    ],
)
def test_entetes_de_securite_sur_toutes_les_reponses(client, adresse):
    response = client.get(adresse)
    for nom, valeur in ENTETES.items():
        assert response.headers.get(nom) == valeur


def test_action_github_lance_pytest():
    """.github/workflows/tests.yml : pytest à chaque push et pull request, sans secret."""
    from pathlib import Path

    action = (Path(__file__).resolve().parent.parent / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    assert "\n  push:" in action and "\n  pull_request:" in action
    assert "pip install -r requirements.txt" in action
    assert "pytest -q -W error::sqlalchemy.exc.SAWarning" in action
    assert "contents: read" in action
    assert "secrets." not in action
