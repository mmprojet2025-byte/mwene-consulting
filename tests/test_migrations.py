"""Tests des migrations (Flask-Migrate / Alembic), étape 1.1 de la v3.

Chaque test utilise une base SQLite dans un dossier temporaire de pytest :
jamais la base de développement.
"""

import pytest
import sqlalchemy
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade

from app import DOSSIER_MIGRATIONS, create_app
from app.config import TestConfig
from app.models import Country, db


@pytest.fixture
def app_fichier(tmp_path):
    """Application de test dont la base est un fichier vide (et non la mémoire)."""

    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migrations.sqlite'}"

    return create_app(Config)


def differences(app):
    """Différences entre les tables de la base et les modèles (liste vide = identiques)."""
    with db.engine.connect() as connexion:
        contexte = MigrationContext.configure(connexion, opts={"render_as_batch": True})
        return compare_metadata(contexte, db.metadata)


def test_upgrade_donne_exactement_les_tables_des_modeles(app_fichier):
    with app_fichier.app_context():
        upgrade(directory=DOSSIER_MIGRATIONS)
        assert differences(app_fichier) == []


def test_downgrade_puis_upgrade(app_fichier):
    with app_fichier.app_context():
        upgrade(directory=DOSSIER_MIGRATIONS)
        downgrade(directory=DOSSIER_MIGRATIONS, revision="base")
        tables = set(sqlalchemy.inspect(db.engine).get_table_names())
        assert tables <= {"alembic_version"}
        upgrade(directory=DOSSIER_MIGRATIONS)
        assert differences(app_fichier) == []


def test_init_db_deux_fois_sans_doublon(app_fichier):
    runner = app_fichier.test_cli_runner()
    for _ in range(2):
        resultat = runner.invoke(args=["init-db"])
        assert resultat.exit_code == 0, resultat.output
    with app_fichier.app_context():
        assert db.session.scalar(db.select(db.func.count(Country.id))) == 1


def test_init_db_refuse_une_base_creee_avant_les_migrations(app_fichier):
    """Base créée par create_all() (v2) : init-db explique qu'il faut d'abord « db stamp »."""
    with app_fichier.app_context():
        db.create_all()
    resultat = app_fichier.test_cli_runner().invoke(args=["init-db"])
    assert resultat.exit_code != 0
    assert "db stamp 0001" in resultat.output
