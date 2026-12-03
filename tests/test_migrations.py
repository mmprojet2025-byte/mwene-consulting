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
        assert db.session.scalar(db.select(db.func.count(Country.id))) == 4  # AO, FR, BE, PT


def test_init_db_refuse_une_base_creee_avant_les_migrations(app_fichier):
    """Base créée par create_all() (v2) : init-db explique qu'il faut d'abord « db stamp »."""
    with app_fichier.app_context():
        db.create_all()
    resultat = app_fichier.test_cli_runner().invoke(args=["init-db"])
    assert resultat.exit_code != 0
    assert "db stamp 0001" in resultat.output


def lignes(connexion, requete):
    return [tuple(ligne) for ligne in connexion.exec_driver_sql(requete)]


def test_upgrade_d_une_base_v2_remplie(app_fichier):
    """Base au niveau 0001 (v2) avec des données reliées entre elles : les
    migrations qui recréent des tables (SQLite, mode batch) ne doivent ni
    échouer sur les clés étrangères, ni casser une seule ligne."""
    with app_fichier.app_context():
        upgrade(directory=DOSSIER_MIGRATIONS, revision="0001")
        with db.engine.begin() as connexion:
            connexion.exec_driver_sql(
                "INSERT INTO countries (id, code, langue_par_defaut, devise) VALUES (1, 'AO', 'pt', 'AOA')")
            connexion.exec_driver_sql("INSERT INTO companies (id, nom, country_id) VALUES (1, 'Kianda Lda', 1)")
            connexion.exec_driver_sql(
                "INSERT INTO users (id, email, password_hash, company_id, is_admin) "
                "VALUES (1, 'rh@client.test', 'empreinte-factice', 1, 0)")
            connexion.exec_driver_sql(
                "INSERT INTO job_offers (id, company_id, identifiant_public, titre, description, langue, "
                "salaire, devise, statut, cree_le) VALUES (1, 1, 'abc123', 'Contabilista', 'D', 'pt', "
                "NULL, 'AOA', 'ouverte', '2026-01-10 09:00:00')")
            connexion.exec_driver_sql(
                "INSERT INTO candidates (id, job_offer_id, nom, email, cv_fichier, statut, consentement_le, "
                "consentement_version, consentement_langue, cree_le) VALUES (1, 1, 'Ana', 'ana@exemple.test', "
                f"'{'a' * 32}.pdf', 'recu', '2026-01-11 10:00:00', '1', 'pt', '2026-01-11 10:00:00')")

        upgrade(directory=DOSSIER_MIGRATIONS)

        assert differences(app_fichier) == []
        with db.engine.connect() as connexion:
            assert lignes(connexion, "PRAGMA foreign_key_check") == []
            # Les clés étrangères sont de nouveau vérifiées après les migrations.
            assert lignes(connexion, "PRAGMA foreign_keys") == [(1,)]
            assert lignes(connexion, "SELECT id, code, devise, fuseau_par_defaut, duree_conservation_mois "
                                     "FROM countries") == [(1, "AO", "AOA", "Africa/Luanda", None)]
            assert lignes(connexion, "SELECT id, nom, country_id, active, fuseau_horaire "
                                     "FROM companies") == [(1, "Kianda Lda", 1, 1, "Africa/Luanda")]
            assert lignes(connexion, "SELECT id, email, password_hash, company_id, is_admin, version_session, "
                                     "actif, langue FROM users") == [
                (1, "rh@client.test", "empreinte-factice", 1, 0, 0, 1, None)]
            assert lignes(connexion, "SELECT id, company_id, identifiant_public, titre, statut "
                                     "FROM job_offers") == [(1, 1, "abc123", "Contabilista", "ouverte")]
            assert lignes(connexion, "SELECT id, job_offer_id, nom, email, cv_fichier, statut, "
                                     "consentement_conservation_mois, suivi_empreinte FROM candidates") == [
                (1, 1, "Ana", "ana@exemple.test", "a" * 32 + ".pdf", "recu", None, None)]


def test_downgrade_d_une_base_remplie(app_fichier):
    """Le retour en arrière (qui recrée aussi des tables) garde les données."""
    with app_fichier.app_context():
        upgrade(directory=DOSSIER_MIGRATIONS)
        with db.engine.begin() as connexion:
            connexion.exec_driver_sql(
                "INSERT INTO countries (id, code, langue_par_defaut, devise, fuseau_par_defaut) "
                "VALUES (1, 'AO', 'pt', 'AOA', 'Africa/Luanda')")
            connexion.exec_driver_sql(
                "INSERT INTO companies (id, nom, country_id, active, fuseau_horaire) VALUES (1, 'K', 1, 1, 'UTC')")
            connexion.exec_driver_sql(
                "INSERT INTO users (id, email, password_hash, company_id, is_admin, version_session, actif) "
                "VALUES (1, 'rh@client.test', 'x', 1, 0, 0, 1)")
        downgrade(directory=DOSSIER_MIGRATIONS, revision="0001")
        with db.engine.connect() as connexion:
            assert lignes(connexion, "PRAGMA foreign_key_check") == []
            assert lignes(connexion, "SELECT id, company_id FROM users") == [(1, 1)]


def test_ligne_cassee_signalee(app_fichier):
    """Si une ligne fait référence à une ligne absente, la migration le signale
    (PRAGMA foreign_key_check) au lieu de laisser une base incohérente."""
    with app_fichier.app_context():
        upgrade(directory=DOSSIER_MIGRATIONS, revision="0001")
        with db.engine.connect() as connexion:
            connexion.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connexion.exec_driver_sql(
                "INSERT INTO users (id, email, password_hash, company_id, is_admin) "
                "VALUES (1, 'orphelin@client.test', 'x', 99, 0)")
            connexion.commit()
        # upgrade.__wrapped__ : la fonction sans l'enveloppe de Flask-Migrate, qui
        # transformerait l'erreur en simple message et en code de sortie 1.
        with pytest.raises(RuntimeError, match=r"users \(ligne 1\) -> companies"):
            upgrade.__wrapped__(directory=DOSSIER_MIGRATIONS)
        with db.engine.connect() as connexion:
            assert lignes(connexion, "PRAGMA foreign_keys") == [(1,)]
