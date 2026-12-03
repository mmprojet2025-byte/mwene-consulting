import logging
from logging.config import fileConfig

from flask import current_app

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
# disable_existing_loggers=False : sans cela, lancer une migration (dans les tests,
# ou avec init-db) couperait les journaux déjà créés, dont celui de l'application.
fileConfig(config.config_file_name, disable_existing_loggers=False)
logger = logging.getLogger('alembic.env')


def get_engine():
    # Flask-SQLAlchemy 3 : « db.engine » (get_engine() est dépréciée).
    return current_app.extensions['migrate'].db.engine


def get_engine_url():
    try:
        return get_engine().url.render_as_string(hide_password=False).replace(
            '%', '%%')
    except AttributeError:
        return str(get_engine().url).replace('%', '%%')


# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
config.set_main_option('sqlalchemy.url', get_engine_url())
target_db = current_app.extensions['migrate'].db

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def get_metadata():
    if hasattr(target_db, 'metadatas'):
        return target_db.metadatas[None]
    return target_db.metadata


def run_migrations_offline():
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url, target_metadata=get_metadata(), literal_binds=True
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """

    # this callback is used to prevent an auto-migration from being generated
    # when there are no changes to the schema
    # reference: http://alembic.zzzcomputing.com/en/latest/cookbook.html
    def process_revision_directives(context, revision, directives):
        if getattr(config.cmd_opts, 'autogenerate', False):
            script = directives[0]
            if script.upgrade_ops.is_empty():
                directives[:] = []
                logger.info('No changes in schema detected.')

    conf_args = current_app.extensions['migrate'].configure_args
    if conf_args.get("process_revision_directives") is None:
        conf_args["process_revision_directives"] = process_revision_directives

    connectable = get_engine()

    with connectable.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            _desactiver_cles_etrangeres(connection)

        context.configure(
            connection=connection,
            target_metadata=get_metadata(),
            **conf_args
        )

        try:
            with context.begin_transaction():
                context.run_migrations()
            if sqlite:
                _verifier_cles_etrangeres(connection)
        finally:
            if sqlite:
                _executer_hors_transaction(connection, "PRAGMA foreign_keys=ON")


# --- SQLite : clés étrangères pendant les migrations ------------------------------------
# app/models.py active « PRAGMA foreign_keys=ON » sur chaque connexion. Or, pour
# modifier une table, SQLite (mode batch d'Alembic) la recrée : nouvelle table,
# copie des lignes, DROP de l'ancienne. Avec les clés étrangères actives, ce DROP
# est refusé dès qu'une autre table y fait référence (users -> companies) et qu'il
# y a des données : « FOREIGN KEY constraint failed ». C'est la méthode décrite par
# la documentation de SQLite (« Making Other Kinds Of Table Schema Changes ») :
# désactiver les clés étrangères pendant les migrations, puis vérifier avec
# « PRAGMA foreign_key_check » qu'aucune ligne n'est cassée, avant de les réactiver.


def _executer_hors_transaction(connection, requete):
    """PRAGMA foreign_keys n'a AUCUN effet à l'intérieur d'une transaction : on
    valide d'abord la transaction éventuellement ouverte, puis celle que
    SQLAlchemy ouvre pour la requête elle-même (sans rien écrire)."""
    if connection.in_transaction():
        connection.commit()
    curseur = connection.exec_driver_sql(requete)
    resultat = curseur.fetchall() if curseur.returns_rows else []
    connection.commit()
    return resultat


def _desactiver_cles_etrangeres(connection):
    _executer_hors_transaction(connection, "PRAGMA foreign_keys=OFF")
    if _executer_hors_transaction(connection, "PRAGMA foreign_keys") != [(0,)]:
        raise RuntimeError("Impossible de désactiver les clés étrangères avant les migrations.")


def _verifier_cles_etrangeres(connection):
    """Erreur si une ligne fait référence à une ligne qui n'existe pas.
    Le message donne la table et le numéro de ligne, jamais son contenu."""
    problemes = _executer_hors_transaction(connection, "PRAGMA foreign_key_check")
    if problemes:
        details = ", ".join(f"{table} (ligne {ligne}) -> {parent}" for table, ligne, parent, _ in problemes)
        raise RuntimeError(f"Clés étrangères cassées après les migrations : {details}")


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
