"""Fabrique de l'application Flask.

create_app() construit une nouvelle application à chaque appel.
Les tests peuvent ainsi en créer une avec leurs propres réglages.
"""

import os
import secrets
import traceback
from datetime import date

import click
import sqlalchemy
from flask import Flask, g, redirect, render_template, request, url_for
from flask_migrate import Migrate, upgrade
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import DevelopmentConfig
from app.conservation import purger, texte_duree
from app.fuseaux import FUSEAU_PAR_DEFAUT, heure_locale, maintenant_utc, nom_lisible_du_fuseau
from app.i18n import (
    LANGUE_PAR_DEFAUT,
    LANGUES,
    t_template,
    url_canonique,
    url_pour_langue,
)
from app.models import User, ajouter_pays_initiaux, db
from app.securite import csrf, entreprise_courante, limiter, login_manager, mode_consultant

# Dossier des migrations (Alembic), à la racine du projet. Chemin absolu : les
# commandes et les tests fonctionnent quel que soit le dossier où on les lance.
DOSSIER_MIGRATIONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")

# Flask-Migrate : « flask --app app db migrate / upgrade / downgrade ».
# render_as_batch : SQLite ne sait pas modifier une colonne d'une table existante ;
# Alembic recrée alors la table (copie, puis remplacement) dans la migration.
migrate = Migrate(render_as_batch=True)


def _variable_obligatoire(nom):
    """Valeur d'une variable d'environnement obligatoire en production.

    Le message d'erreur donne le NOM de la variable, jamais une valeur.
    """
    valeur = os.environ.get(nom, "").strip()
    if not valeur:
        raise RuntimeError(f"{nom} doit être définie dans l'environnement en production.")
    return valeur


def _regler_production(app):
    """Lit et vérifie les réglages du serveur en ligne (variables d'environnement).

    Aucun hébergeur n'est choisi ici : tout ce qui dépend du serveur se règle par
    des variables d'environnement (voir ProductionConfig et .env.example).
    """
    # Hôte de confiance : Flask répond 400 à une requête adressée à un autre nom
    # de domaine. Sans cela, un attaquant pourrait changer l'en-tête Host, et les
    # liens complets produits par url_for(..., _external=True) (sitemap, lien
    # public des offres, liens envoyés par e-mail) pointeraient vers son site.
    hotes = [hote.strip() for hote in _variable_obligatoire("HOTES_AUTORISES").split(",")]
    app.config["TRUSTED_HOSTS"] = [hote for hote in hotes if hote]

    # Compteurs de Flask-Limiter partagés entre tous les processus du serveur
    # (par exemple redis://adresse:6379/0). En mémoire, chaque processus aurait
    # ses propres compteurs, et la limite de 5 tentatives serait multipliée.
    stockage = _variable_obligatoire("RATELIMIT_STORAGE_URI")
    if stockage.startswith("memory://") and not app.config.get("AUTORISER_COMPTEURS_EN_MEMOIRE"):
        raise RuntimeError(
            "RATELIMIT_STORAGE_URI ne doit pas être memory:// en production "
            "(compteurs non partagés) : utilisez par exemple redis://…"
        )
    app.config["RATELIMIT_STORAGE_URI"] = stockage

    # Mots de passe : scrypt obligatoire en ligne. Le hachage rapide de TestConfig
    # ne doit jamais protéger de vrais comptes.
    if app.config.get("METHODE_HACHAGE_MOT_DE_PASSE") != "scrypt":
        raise RuntimeError("METHODE_HACHAGE_MOT_DE_PASSE doit valoir scrypt en production.")

    # Base de données : SQLite dans instance/ si DATABASE_URL n'est pas définie.
    adresse_base = os.environ.get("DATABASE_URL", "").strip()
    if adresse_base:
        app.config["SQLALCHEMY_DATABASE_URI"] = adresse_base

    # ProxyFix : derrière un proxy (hébergeur), l'application voit l'adresse IP du
    # proxy, pas celle du visiteur. ProxyFix lit alors les en-têtes X-Forwarded-*
    # ajoutés par le proxy. NOMBRE_DE_PROXYS doit être EXACTEMENT le nombre de
    # proxys devant l'application : trop grand, un visiteur pourrait écrire lui-même
    # un faux X-Forwarded-For et changer d'adresse IP à volonté (limites contournées).
    texte = os.environ.get("NOMBRE_DE_PROXYS", "0").strip() or "0"
    if not texte.isdigit():
        raise RuntimeError("NOMBRE_DE_PROXYS doit être un nombre entier (0, 1, 2…).")
    nombre = int(texte)
    app.config["NOMBRE_DE_PROXYS"] = nombre
    if nombre > 0:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=nombre, x_proto=nombre, x_host=nombre)


SECURITES_SMTP = ("starttls", "ssl")


def _regler_courriel(app):
    """Lit les réglages d'envoi des e-mails dans l'environnement.

    Sans MAIL_SERVEUR : mode démo (rien n'est envoyé). Avec MAIL_SERVEUR,
    MAIL_EXPEDITEUR est obligatoire, et la connexion est toujours chiffrée
    (STARTTLS par défaut, ou SSL) : jamais de mot de passe envoyé en clair.
    Les messages d'erreur nomment la variable, jamais sa valeur.
    """
    serveur = os.environ.get("MAIL_SERVEUR", "").strip()
    app.config["MAIL_SERVEUR"] = serveur
    if not serveur:
        return
    securite = os.environ.get("MAIL_SECURITE", "starttls").strip().lower() or "starttls"
    if securite not in SECURITES_SMTP:
        raise RuntimeError("MAIL_SECURITE doit valoir starttls ou ssl.")
    port = os.environ.get("MAIL_PORT", "").strip() or ("465" if securite == "ssl" else "587")
    if not port.isdigit():
        raise RuntimeError("MAIL_PORT doit être un nombre entier.")
    expediteur = os.environ.get("MAIL_EXPEDITEUR", "").strip()
    if not expediteur:
        raise RuntimeError("MAIL_EXPEDITEUR doit être définie quand MAIL_SERVEUR l'est.")
    app.config.update(
        MAIL_SECURITE=securite,
        MAIL_PORT=int(port),
        MAIL_EXPEDITEUR=expediteur,
        MAIL_UTILISATEUR=os.environ.get("MAIL_UTILISATEUR", "").strip(),
        MAIL_MOT_DE_PASSE=os.environ.get("MAIL_MOT_DE_PASSE", ""),
    )


# Seule adresse extérieure autorisée : l'envoi du formulaire de contact (main.js).
ORIGINE_FORMULAIRE_CONTACT = "https://formspree.io"


def politique_csp(nonce):
    """Valeur de l'en-tête Content-Security-Policy, avec le nonce de la réponse."""
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self'",
        "img-src 'self'",
        "font-src 'self'",
        f"connect-src 'self' {ORIGINE_FORMULAIRE_CONTACT}",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "object-src 'none'",
    ])


def create_app(config_class=DevelopmentConfig):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    # En production, pas de clé de repli : sans SECRET_KEY dans l'environnement,
    # l'application refuse de démarrer (sinon les cookies seraient falsifiables).
    if app.config.get("SECRET_KEY_OBLIGATOIRE"):
        cle = os.environ.get("SECRET_KEY", "").strip()
        if not cle:
            raise RuntimeError(
                "SECRET_KEY doit être définie dans l'environnement en production."
            )
        app.config["SECRET_KEY"] = cle

    if app.config.get("PRODUCTION"):
        _regler_production(app)

    # Dossier des CV envoyés : instance/uploads/ si aucun autre n'est indiqué.
    if not app.config.get("DOSSIER_CV"):
        app.config["DOSSIER_CV"] = os.path.join(app.instance_path, "uploads")

    # Clé de l'IA : lue dans l'environnement si la configuration ne la fixe pas.
    # Vide ou absente -> mode démo (voir app/ai.py).
    if app.config.get("ANTHROPIC_API_KEY") is None:
        app.config["ANTHROPIC_API_KEY"] = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    # Envoi des e-mails : lu dans l'environnement si la configuration ne le fixe pas.
    if app.config.get("MAIL_SERVEUR") is None:
        _regler_courriel(app)

    # Base de données : l'adresse est lue dans SQLALCHEMY_DATABASE_URI (config.py).
    db.init_app(app)
    migrate.init_app(app, db, directory=DOSSIER_MIGRATIONS)

    @app.cli.command("init-db")
    def init_db():
        """Applique les migrations (crée ou met à jour les tables) et ajoute les pays de départ.

        Usage : flask --app app init-db
        On peut la relancer sans risque : rien n'est effacé ni ajouté deux fois.
        """
        tables = set(sqlalchemy.inspect(db.engine).get_table_names())
        if tables and "alembic_version" not in tables:
            # Base créée avant Flask-Migrate (par create_all) : Alembic ne sait pas
            # où elle en est, et essaierait de recréer des tables qui existent déjà.
            raise click.ClickException(
                "Cette base a été créée avant les migrations. Lancez une seule fois "
                "« flask --app app db stamp 0001 » (elle correspond à la première "
                "migration), puis « flask --app app init-db »."
            )
        upgrade(directory=DOSSIER_MIGRATIONS)
        ajoutes = ajouter_pays_initiaux()
        click.echo(f"Base prête : {db.engine.url.database}")
        if ajoutes:
            click.echo(f"Pays ajoutés : {', '.join(ajoutes)}")
        else:
            click.echo("Aucun pays ajouté (déjà présents).")

    @app.cli.command("create-admin")
    @click.option("--email", prompt="E-mail de l'administrateur", help="E-mail du compte Mwene.")
    def create_admin(email):
        """Crée un compte administrateur Mwene (sans entreprise cliente).

        Usage : flask --app app create-admin --email adresse@exemple.com

        Le mot de passe est demandé deux fois, sans être affiché. Il n'est pas
        accepté en option, pour qu'il ne reste pas dans l'historique du terminal.
        """
        if not sqlalchemy.inspect(db.engine).has_table(User.__tablename__):
            raise click.ClickException(
                "Les tables n'existent pas encore : lancez d'abord « flask --app app init-db »."
            )

        try:
            admin = User(email=email, is_admin=True)
        except ValueError as erreur:
            raise click.ClickException(str(erreur))

        deja_pris = db.session.execute(
            db.select(User).filter_by(email=admin.email)
        ).scalar_one_or_none()
        if deja_pris is not None:
            raise click.ClickException(f"Un compte existe déjà avec l'e-mail {admin.email}.")

        mot_de_passe = click.prompt(
            "Mot de passe", hide_input=True, confirmation_prompt="Confirmez le mot de passe"
        )
        try:
            admin.set_password(mot_de_passe)
        except ValueError as erreur:
            raise click.ClickException(str(erreur))

        db.session.add(admin)
        db.session.commit()
        click.echo(f"Administrateur créé : {admin.email}")

    @app.cli.command("purger-cv")
    @click.option("--simulation", is_flag=True, help="Compte seulement, sans rien supprimer.")
    def purger_cv(simulation):
        """Supprime les candidatures (CV, analyse, entretiens) plus anciennes que la
        durée de conservation du pays de leur entreprise.

        Usage : flask --app app purger-cv [--simulation]
        Un pays sans durée fixée n'est jamais purgé. N'affiche que des nombres,
        jamais un nom ni un e-mail. À lancer chaque jour (tâche planifiée).
        """
        supprimees, echecs = purger(simulation=simulation, journal=app.logger)
        if simulation:
            click.echo(f"Simulation : {supprimees} candidature(s) seraient supprimées.")
            return
        click.echo(f"Candidatures supprimées : {supprimees}")
        if echecs:
            click.echo(f"Échecs (à relancer plus tard) : {echecs}")
            raise SystemExit(1)

    @app.cli.command("fermer-offres-expirees")
    def fermer_offres_expirees_cli():
        """Ferme les offres dont la date limite est passée (dans le fuseau de leur entreprise).

        Usage : flask --app app fermer-offres-expirees
        À lancer chaque jour (tâche planifiée), en plus de la fermeture faite à chaque
        visite. N'affiche qu'un nombre.
        """
        from app.offres import fermer_offres_expirees

        click.echo(f"Offres fermées : {fermer_offres_expirees()}")

    # Fonctions utilisables dans tous les templates.
    # {{ t('nav_home') }} traduit dans la langue de la page en cours.
    app.jinja_env.globals["t"] = t_template
    app.jinja_env.globals["url_pour_langue"] = url_pour_langue
    app.jinja_env.globals["url_canonique"] = url_canonique
    # Accès consultant : entreprise pour laquelle on travaille (menu, bandeau).
    app.jinja_env.globals["entreprise_courante"] = entreprise_courante
    app.jinja_env.globals["mode_consultant"] = mode_consultant

    def fuseau_affiche():
        """Fuseau des dates affichées : celui de l'entreprise courante (compte client ou
        accès consultant, voir entreprise_courante()), sinon UTC."""
        entreprise = entreprise_courante()
        return entreprise.fuseau_horaire if entreprise is not None else FUSEAU_PAR_DEFAUT

    @app.template_filter("heure_locale")
    def filtre_heure_locale(moment, format="%Y-%m-%d %H:%M"):
        """{{ offre.cree_le | heure_locale }} : date enregistrée en UTC, affichée dans
        le fuseau de l'entreprise. {{ … | heure_locale('%Y-%m-%d') }} : date seule."""
        local = heure_locale(moment, fuseau_affiche())
        return local.strftime(format) if local else ""

    def nom_fuseau(fuseau):
        """Nom lisible d'un fuseau dans la langue de la page (voir nom_lisible_du_fuseau)."""
        return nom_lisible_du_fuseau(fuseau, g.get("lang", LANGUE_PAR_DEFAUT))

    def parties_de_date(local, aujourd_hui=None):
        """Jour et mois traduits (clés date_*, noms séparés par « | »)."""
        def nom(cle, index):
            return t_template(cle).split("|")[index]

        return {
            "jour": nom("date_jours", local.weekday()),
            "jour_court": nom("date_jours_courts", local.weekday()),
            "numero": local.day,
            "mois": nom("date_mois", local.month - 1),
            "mois_court": nom("date_mois_courts", local.month - 1),
            "annee": local.year,
        }

    @app.template_filter("date_texte")
    def filtre_date_texte(moment, cle_format="date_format_long", fuseau=None):
        """{{ entretien.debut | date_texte }} : « jeudi 3 décembre » dans la langue de
        la page et le fuseau de l'entreprise (ou le fuseau donné, pour une page sans
        compte connecté). cle_format : date_format_long, date_format_short ou
        date_format_day (jour abrégé seul). Une date d'une autre année que l'année en
        cours porte aussi l'année (clé <cle_format>_annee). Une seule passe."""
        from app.notifications import remplir_modele

        fuseau = fuseau or fuseau_affiche()
        local = heure_locale(moment, fuseau)
        if local is None:
            return ""
        if cle_format in ("date_format_long", "date_format_short"):
            if local.year != heure_locale(maintenant_utc(), fuseau).year:
                cle_format += "_annee"
        return remplir_modele(t_template(cle_format), parties_de_date(local))

    @app.template_filter("date_heure")
    def filtre_date_heure(moment, fuseau=None):
        """{{ entretien.debut | date_heure }} : « lundi 7 décembre, 14:41 (heure de
        Luanda) », dans la langue de la page et le fuseau de l'entreprise (ou le
        fuseau donné)."""
        from app.notifications import remplir_modele

        fuseau = fuseau or fuseau_affiche()
        local = heure_locale(moment, fuseau)
        if local is None:
            return ""
        return remplir_modele(t_template("date_format_date_heure"), {
            "date": filtre_date_texte(moment, "date_format_long", fuseau),
            "heure": local.strftime("%H:%M"),
            "fuseau": nom_fuseau(fuseau),
        })

    @app.template_filter("jour_texte")
    def filtre_jour_texte(jour):
        """{{ offre.date_limite | jour_texte }} : un jour du calendrier (date seule,
        sans heure, donc sans conversion de fuseau), « jeudi 3 décembre » dans la
        langue de la page, avec l'année si ce n'est pas l'année en cours."""
        from app.notifications import remplir_modele

        if jour is None:
            return ""
        cle_format = "date_format_long"
        if jour.year != maintenant_utc().year:
            cle_format += "_annee"
        return remplir_modele(t_template(cle_format), parties_de_date(jour))

    @app.template_filter("date_relative")
    def filtre_date_relative(moment):
        """« Aujourd'hui », « Hier », sinon la date courte (« 3 déc. »)."""
        local = heure_locale(moment, fuseau_affiche())
        if local is None:
            return ""
        aujourd_hui = heure_locale(maintenant_utc(), fuseau_affiche()).date()
        if local.date() == aujourd_hui:
            return t_template("date_today")
        if (aujourd_hui - local.date()).days == 1:
            return t_template("date_yesterday")
        return filtre_date_texte(moment, "date_format_short")

    app.jinja_env.globals["fuseau_affiche"] = fuseau_affiche
    app.jinja_env.globals["nom_fuseau"] = nom_fuseau
    app.jinja_env.globals["texte_duree"] = texte_duree

    @app.context_processor
    def variables_communes():
        """Variables disponibles dans tous les templates."""
        return {
            "lang": g.get("lang", LANGUE_PAR_DEFAUT),
            "langues": LANGUES,
            "langue_par_defaut": LANGUE_PAR_DEFAUT,
            "annee": date.today().year,
            "nonce_csp": nonce_csp,
        }

    def nonce_csp():
        """Nonce de la Content-Security-Policy : aléatoire, un par réponse.

        Seuls les <script> en ligne qui portent ce nonce s'exécutent (le petit
        script de la classe « js » dans base.html). Un script injecté par un
        attaquant ne peut pas le connaître.
        """
        if "nonce_csp" not in g:
            g.nonce_csp = secrets.token_urlsafe(18)
        return g.nonce_csp

    @app.after_request
    def entetes_de_securite(reponse):
        """En-têtes de sécurité ajoutés à toutes les réponses (pages, erreurs, fichiers statiques)."""
        # Interdit d'afficher le site dans une <iframe> d'un autre site (clickjacking).
        reponse.headers.setdefault("X-Frame-Options", "DENY")
        # Le navigateur respecte le type annoncé et ne « devine » pas (un .txt exécuté comme script…).
        reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
        # Vers un autre site, seul le domaine est transmis, jamais le chemin ni les « ?… ».
        reponse.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Content-Security-Policy : le navigateur ne charge que des ressources du site
        # lui-même (scripts, styles, images, polices), plus l'envoi du formulaire de
        # contact à Formspree. Aucun script en ligne sans le nonce, aucun attribut
        # style, aucune page dans une <iframe>. setdefault : le téléchargement d'un CV
        # garde sa propre politique, plus stricte (default-src 'none'; sandbox).
        reponse.headers.setdefault("Content-Security-Policy", politique_csp(nonce_csp()))
        # En production : pendant un an, le navigateur n'utilise plus que HTTPS pour ce site.
        if app.config.get("HSTS"):
            reponse.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return reponse

    # Sécurité de l'Espace Recrutement (voir app/securite.py).
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    from app.candidature.routes import candidature
    from app.suivi.routes import suivi
    from app.espace.routes import espace
    from app.seo import seo
    from app.vitrine.routes import vitrine

    app.register_blueprint(vitrine)
    app.register_blueprint(espace)
    app.register_blueprint(candidature)
    app.register_blueprint(suivi)
    app.register_blueprint(seo)

    @app.route("/")
    def racine():
        """« / » renvoie vers la langue préférée du navigateur (en-tête
        Accept-Language) parmi pt, fr et en, sinon vers le français.
        « pt-BR » ou « en-GB » donnent pt et en (première partie du code)."""
        # Le français en tête : « * » (n'importe quelle langue) donne la langue par défaut.
        ordre = [LANGUE_PAR_DEFAUT] + [code for code in LANGUES if code != LANGUE_PAR_DEFAUT]
        langue = request.accept_languages.best_match(ordre, default=LANGUE_PAR_DEFAUT)
        reponse = redirect(url_for("vitrine.accueil", lang=langue))
        # La réponse dépend de cet en-tête : un cache ne doit pas la resservir telle quelle.
        reponse.vary.add("Accept-Language")
        return reponse

    def langue_de_la_page_d_erreur():
        """Langue d'une page d'erreur : celle du début de l'adresse, sinon le français.

        /pt/page-inexistante -> portugais ; /de/ ou /n-importe-quoi -> français.
        """
        if g.get("lang") not in LANGUES:
            premier_morceau = request.path.strip("/").split("/")[0]
            g.lang = premier_morceau if premier_morceau in LANGUES else LANGUE_PAR_DEFAUT

    @app.errorhandler(404)
    def page_introuvable(erreur):
        """Page 404 personnalisée, dans la langue du début de l'adresse."""
        langue_de_la_page_d_erreur()
        return render_template("404.html"), 404

    @app.errorhandler(403)
    def acces_interdit(erreur):
        """Page réservée aux administrateurs, visitée par un compte client."""
        langue_de_la_page_d_erreur()
        return render_template(
            "espace/erreur.html",
            cle_titre="espace_forbidden_title",
            cle_texte="espace_forbidden_text",
            endpoint_retour="espace.tableau_de_bord",
            cle_retour="espace_back_to_dashboard",
        ), 403

    def retour_vers_l_offre():
        """Sur la page publique d'une offre, une page d'erreur renvoie vers l'offre.

        Un candidat n'a pas de compte : le lien habituel (« Retour à la connexion »)
        n'aurait pas de sens pour lui. Renvoie {} sur les autres pages.
        """
        identifiant = (request.view_args or {}).get("identifiant")
        if request.blueprint != "candidature" or not identifiant:
            return {}
        return {
            "url_retour": url_for("candidature.voir_offre", lang=g.lang, identifiant=identifiant),
            "cle_retour": "candidature_back_to_offer",
        }

    @app.errorhandler(429)
    def trop_de_tentatives(erreur):
        """Trop d'envois (connexion, candidature, appels à l'IA) : message traduit, code 429."""
        from app.espace.routes import ENDPOINTS_IA, reponse_limite_ia

        langue_de_la_page_d_erreur()
        # Appels à l'IA : on réaffiche la page d'où vient la demande (formulaire de
        # l'offre avec la saisie, ou fiche du candidat), avec un message.
        if (
            request.endpoint in ENDPOINTS_IA
            and entreprise_courante() is not None
        ):
            return reponse_limite_ia()
        retour = retour_vers_l_offre()
        cle_texte = "candidature_too_many_text" if retour else "espace_too_many_text"
        return render_template(
            "espace/erreur.html", cle_titre="espace_too_many_title", cle_texte=cle_texte, **retour
        ), 429

    @app.errorhandler(413)
    def requete_trop_grosse(erreur):
        """Envoi plus gros que MAX_CONTENT_LENGTH (un CV beaucoup trop lourd)."""
        langue_de_la_page_d_erreur()
        return render_template(
            "espace/erreur.html",
            cle_titre="erreur_too_large_title",
            cle_texte="erreur_too_large_text",
            **retour_vers_l_offre(),
        ), 413

    def journaliser_erreur(exc_info):
        """Remplace Flask.log_exception : journal d'une erreur 500 sans donnée personnelle.

        Le message d'une exception peut contenir des données saisies (par exemple
        une erreur SQLAlchemy cite les valeurs : e-mail, nom), et l'adresse complète
        peut contenir un jeton secret (lien de suivi, de réinitialisation). On garde
        donc seulement : le type de l'erreur, la méthode, le modèle de l'adresse
        (/<lang>/suivi/<jeton>, jamais la vraie valeur) et la pile des appels
        (fichiers, lignes, code), sans le message de l'exception.
        """
        type_erreur, _, pile = exc_info
        modele = request.url_rule.rule if request.url_rule else "(adresse inconnue)"
        app.logger.error(
            "Erreur interne (500) : %s.%s sur %s %s\n%s",
            type_erreur.__module__,
            type_erreur.__qualname__,
            request.method,
            modele,
            "".join(traceback.format_tb(pile)),
        )

    app.log_exception = journaliser_erreur

    @app.errorhandler(500)
    def erreur_interne(erreur):
        """Erreur imprévue : page traduite, sans aucun détail technique."""
        # La session de la base peut être dans un état invalide après l'erreur :
        # on l'annule pour pouvoir afficher la page (l'en-tête lit le compte connecté).
        db.session.rollback()
        langue_de_la_page_d_erreur()
        return render_template(
            "espace/erreur.html",
            cle_titre="erreur_500_title",
            cle_texte="erreur_500_text",
            endpoint_retour="vitrine.accueil",
            cle_retour="notfound_btn",
        ), 500

    @app.errorhandler(CSRFError)
    def jeton_csrf_invalide(erreur):
        """Formulaire sans jeton CSRF valide (absent, expiré, ou venant d'un autre site)."""
        langue_de_la_page_d_erreur()
        return render_template(
            "espace/erreur.html",
            cle_titre="espace_csrf_title",
            cle_texte="espace_csrf_text",
            **retour_vers_l_offre(),
        ), 400

    return app
