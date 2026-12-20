"""Routes de l'Espace Recrutement : connexion, tableau de bord, administration,
offres d'emploi et suivi des candidats.

Toutes les adresses commencent par /<lang>/espace/.
"""

import os
import secrets
import re
from datetime import date, datetime, timedelta, timezone

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from werkzeug.utils import secure_filename

from app.ai import ErreurIA, analyser_cv, ia_disponible, proposer_brouillon
from app.cv import (
    MAX_CARACTERES_ANALYSE,
    MAX_PAGES_ANALYSE,
    ErreurLectureCV,
    chemin_cv,
    extraire_texte_cv,
)
from app.conservation import supprimer_candidature
from app.historique import noter_action
from app.offres import aujourd_hui, date_limite_depassee, fermer_offres_expirees
from app.notifications import notifier_entretien
from app.courriers import (
    LONGUEUR_MAX_SUJET_COURRIER,
    LONGUEUR_MAX_TEXTE_COURRIER,
    SansEntretienPrevu,
    preparer_courrier,
)
from app.courriel import envoyer_email
from app.fuseaux import (
    HeureInvalide, fuseau_valide, fuseaux_disponibles, fuseaux_par_region, locale_vers_utc, maintenant_utc,
)
from app.i18n import LANGUES, brancher_langue, t
from app.models import (
    ActionLog,
    DUREE_ENTRETIEN_MAX,
    DUREE_ENTRETIEN_MIN,
    ENTRETIEN_ANNULE,
    ENTRETIEN_PREVU,
    LONGUEUR_MAX_LIEU,
    MODES_ENTRETIEN,
    Interview,
    SentLetter,
    TYPES_COURRIER,
    DUREE_CONSERVATION_MAX,
    DUREE_CONSERVATION_MIN,
    LONGUEUR_MAX_DESCRIPTION,
    CANDIDAT_RECU,
    LONGUEUR_MAX_EMAIL,
    MOTIF_EMAIL,
    OFFRE_OUVERTE,
    LONGUEUR_MAX_TITRE,
    LONGUEUR_MAX_LIEU_OFFRE,
    TEMPS_TRAVAIL,
    TYPES_CONTRAT,
    LONGUEUR_MIN_MOT_DE_PASSE,
    OFFRE_FERMEE,
    STATUTS_CANDIDAT,
    Candidate,
    Company,
    Country,
    CvAnalysis,
    JobOffer,
    User,
    db,
)
from app.securite import (
    CLE_CONSULTANT,
    DUREE_INVITATION,
    DUREE_LIEN_REINITIALISATION,
    LIMITE_CHANGEMENT_MOT_DE_PASSE,
    LIMITE_CONNEXION,
    LIMITE_MOT_DE_PASSE_OUBLIE,
    LIMITE_MOT_DE_PASSE_OUBLIE_PAR_EMAIL,
    LIMITE_REINITIALISATION,
    admin_requis,
    compte_de_l_invitation,
    compte_du_jeton,
    creer_jeton_invitation,
    creer_jeton_reinitialisation,
    entreprise_courante,
    entreprise_requise,
    limiter,
    mode_consultant,
    oublier_entreprise_courante,
    verifier_identifiants,
)

espace = Blueprint("espace", __name__, url_prefix="/<lang>/espace")

# Langue lue dans l'URL et rangée dans g.lang ; /de/espace/… -> 404 (voir app/i18n.py).
brancher_langue(espace)


# Rubrique du menu de l'Espace (espace/_menu.html) mise en évidence pour chaque page.
RUBRIQUES_ESPACE = {
    "tableau_de_bord": "tableau",
    "mon_compte": "compte",
    "changer_langue_emails": "compte",
    "admin_pays": "pays",
    "modifier_pays": "pays",
    "admin_consultant": "consultant",
}


@espace.before_request
def fermer_les_offres_expirees():
    """Avant chaque page de l'Espace d'une entreprise : ses offres dont la date
    limite est passée sont fermées (voir app/offres.py)."""
    entreprise = entreprise_courante()
    if entreprise is not None:
        fermer_offres_expirees(entreprise_id=entreprise.id)


@espace.context_processor
def rubrique_du_menu():
    """Lien actif du menu : selon la route en cours. Les routes d'administration
    vont dans « admin », toutes les autres (offres, candidats, courriers) dans « offres »."""
    nom = (request.endpoint or "").rpartition(".")[2]
    vue = current_app.view_functions.get(request.endpoint)
    if nom in RUBRIQUES_ESPACE:
        rubrique = RUBRIQUES_ESPACE[nom]
    elif getattr(vue, "reservee_admin", False) or (
        current_user.is_authenticated and current_user.is_admin and not mode_consultant()
    ):
        rubrique = "admin"
    else:
        rubrique = "offres"
    if rubrique == "consultant" and mode_consultant():
        # En accès consultant, le menu est celui de l'entreprise : « Administration »
        # y mène aussi au choix de l'entreprise.
        rubrique = "admin"
    return {"rubrique_espace": rubrique}


@espace.route("/connexion", methods=["GET", "POST"])
@limiter.limit(LIMITE_CONNEXION, methods=["POST"])  # seuls les envois du formulaire comptent
def connexion():
    if current_user.is_authenticated:
        return redirect(url_for("espace.tableau_de_bord"))

    email = ""
    echec = False
    if request.method == "POST":
        email = request.form.get("email", "")
        compte = verifier_identifiants(email, request.form.get("mot_de_passe", ""))
        if compte is not None:
            # On repart d'une session vide : rien d'avant la connexion n'est gardé.
            session.clear()
            login_user(compte)
            # Toujours le tableau de bord : on ignore « ?next= » (redirection ouverte).
            return redirect(url_for("espace.tableau_de_bord"))
        # Message neutre : on ne dit pas si c'est l'e-mail ou le mot de passe.
        echec = True

    return render_template("espace/connexion.html", email=email, echec=echec, page="espace")


NOMBRE_CANDIDATURES_RECENTES = 5
NOMBRE_PROCHAINS_ENTRETIENS = 5
JOURS_ENTRETIENS_A_VENIR = 7  # chiffre clé « entretiens dans les 7 prochains jours »


@espace.route("/tableau-de-bord")
@login_required
def tableau_de_bord():
    """Raccourcis et chiffres clés. Pour un compte d'entreprise, tout passe par
    _offres_de_mon_entreprise() et _candidats_de_mon_entreprise() (isolation)."""
    resume = None
    if entreprise_courante() is not None:
        offres_ouvertes = db.session.scalar(
            db.select(db.func.count()).select_from(
                _offres_de_mon_entreprise().where(JobOffer.statut == OFFRE_OUVERTE).subquery()
            )
        )
        nombre_offres = db.session.scalar(
            db.select(db.func.count()).select_from(_offres_de_mon_entreprise().subquery())
        )
        a_traiter = db.session.scalar(
            db.select(db.func.count()).select_from(
                _candidats_de_mon_entreprise().where(Candidate.statut == CANDIDAT_RECU).subquery()
            )
        )
        recents = db.session.execute(
            _candidats_de_mon_entreprise()
            .order_by(Candidate.cree_le.desc(), Candidate.id.desc())
            .limit(NOMBRE_CANDIDATURES_RECENTES)
        ).scalars().all()
        # « Commencer l'examen » : la plus ancienne candidature encore « reçue ».
        premier_a_examiner = db.session.execute(
            _candidats_de_mon_entreprise()
            .where(Candidate.statut == CANDIDAT_RECU)
            .order_by(Candidate.cree_le.asc(), Candidate.id.asc())
            .limit(1)
        ).scalar_one_or_none()
        # Les dates de la base sont en UTC, sans fuseau : on compare avec « maintenant » en UTC.
        maintenant = maintenant_utc().replace(tzinfo=None)
        a_venir = _entretiens_de_mon_entreprise().where(
            Interview.statut == ENTRETIEN_PREVU, Interview.debut >= maintenant
        )
        entretiens_semaine = db.session.scalar(
            db.select(db.func.count()).select_from(
                a_venir.where(Interview.debut < maintenant + timedelta(days=JOURS_ENTRETIENS_A_VENIR)).subquery()
            )
        )
        prochains_entretiens = db.session.execute(
            a_venir.order_by(Interview.debut.asc(), Interview.id.asc()).limit(NOMBRE_PROCHAINS_ENTRETIENS)
        ).scalars().all()
        # Lien public à partager : l'offre ouverte la plus récente.
        offre_a_partager = db.session.execute(
            _offres_de_mon_entreprise()
            .where(JobOffer.statut == OFFRE_OUVERTE)
            .order_by(JobOffer.cree_le.desc(), JobOffer.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        resume = {
            "offres_ouvertes": offres_ouvertes,
            "nombre_offres": nombre_offres,
            "a_traiter": a_traiter,
            "recents": recents,
            "premier_a_examiner": premier_a_examiner,
            "entretiens_semaine": entretiens_semaine,
            "prochains_entretiens": prochains_entretiens,
            "offre_a_partager": offre_a_partager,
        }
    return render_template(
        "espace/tableau-de-bord.html", resume=resume, page="espace", maintenant=maintenant_utc(),
        jours_entretiens=JOURS_ENTRETIENS_A_VENIR, chiffres_entreprises=_chiffres_par_entreprise(),
    )


@espace.route("/deconnexion", methods=["POST"])  # POST + jeton CSRF : pas de déconnexion par simple lien
@login_required
def deconnexion():
    # Accès consultant : la fin est notée comme avec « Quitter » (avant de couper
    # la session, pour garder le compte de l'administrateur dans l'historique).
    if mode_consultant():
        noter_action("consultant_fin", entreprise_id=entreprise_courante().id)
        db.session.commit()
    logout_user()
    # On vide toute la session (choix de l'entreprise compris) : rien ne reste
    # pour la prochaine personne qui se connecte dans ce navigateur.
    session.clear()
    oublier_entreprise_courante()
    flash("espace_logout_done", "succes")  # clé de traduction, traduite à l'affichage
    return redirect(url_for("espace.connexion"))


# --- Mon compte : changement de mot de passe ---------------------------------------


def _verifier_nouveau_mot_de_passe(formulaire):
    """Clés d'erreur pour le nouveau mot de passe (saisi deux fois)."""
    nouveau = formulaire.get("nouveau_mot_de_passe", "")
    erreurs = []
    if len(nouveau) < LONGUEUR_MIN_MOT_DE_PASSE:
        erreurs.append("compte_error_password_short")
    if nouveau != formulaire.get("confirmation", ""):
        erreurs.append("compte_error_password_mismatch")
    return nouveau, erreurs


def _sans_cache_ni_referer(reponse):
    """Page dont l'adresse contient un jeton secret : ni copie en cache, ni
    transmission de l'adresse à un autre site (en-tête Referer)."""
    reponse.headers["Cache-Control"] = "no-store"
    reponse.headers["Referrer-Policy"] = "no-referrer"
    return reponse


@espace.route("/mon-compte", methods=["GET", "POST"])
@login_required
@limiter.limit(LIMITE_CHANGEMENT_MOT_DE_PASSE, methods=["POST"])
def mon_compte():
    erreurs = []
    if request.method == "POST":
        if not current_user.check_password(request.form.get("mot_de_passe_actuel", "")):
            erreurs.append("compte_error_current_password")
        nouveau, erreurs_nouveau = _verifier_nouveau_mot_de_passe(request.form)
        erreurs += erreurs_nouveau
        if not erreurs:
            compte = current_user._get_current_object()
            compte.changer_mot_de_passe(nouveau)
            db.session.commit()
            # Les autres sessions sont déconnectées (version_session augmentée) ;
            # celle-ci repart d'une session neuve, avec le nouvel identifiant.
            session.clear()
            login_user(compte)
            flash("compte_password_changed", "succes")
            return redirect(url_for("espace.mon_compte"))
    return render_template(
        "espace/mon-compte.html",
        erreurs=erreurs,
        longueur_min=LONGUEUR_MIN_MOT_DE_PASSE,
        page="espace",
    ), (400 if erreurs else 200)


@espace.route("/mon-compte/langue", methods=["POST"])
@login_required
def changer_langue_emails():
    """Langue des e-mails envoyés à ce compte (une des LANGUES)."""
    langue = request.form.get("langue", "")
    if langue not in LANGUES:
        return render_template(
            "espace/mon-compte.html",
            erreurs=["compte_error_language"],
            longueur_min=LONGUEUR_MIN_MOT_DE_PASSE,
            page="espace",
        ), 400
    current_user.langue = langue
    db.session.commit()
    flash("compte_language_updated", "succes")
    return redirect(url_for("espace.mon_compte"))


# --- Mot de passe oublié -------------------------------------------------------------


def _envoyer_lien_reinitialisation(compte, langue=None):
    """E-mail avec le lien de réinitialisation, dans la langue donnée (par défaut,
    celle de la page). Envoi en arrière-plan : le temps de réponse de « mot de
    passe oublié » ne dépend pas de l'existence du compte."""
    langue = langue or g.lang
    lien = url_for("espace.reinitialiser", lang=langue, jeton=creer_jeton_reinitialisation(compte), _external=True)
    minutes = str(DUREE_LIEN_REINITIALISATION // 60)
    envoyer_email(
        compte.email,
        t("email_reset_subject", langue),
        t("email_reset_body", langue).replace("{lien}", lien).replace("{minutes}", minutes),
        en_arriere_plan=True,
    )


def _cle_limite_email_vise():
    """Compteur par e-mail visé : on ne peut pas inonder une personne de liens."""
    return "oubli-" + request.form.get("email", "").strip().lower()[:254]


@espace.route("/mot-de-passe-oublie", methods=["GET", "POST"])
@limiter.limit(LIMITE_MOT_DE_PASSE_OUBLIE, methods=["POST"])
@limiter.limit(LIMITE_MOT_DE_PASSE_OUBLIE_PAR_EMAIL, methods=["POST"], key_func=_cle_limite_email_vise)
def mot_de_passe_oublie():
    if request.method == "GET":
        return render_template("espace/mot-de-passe-oublie.html", envoye=False, page="espace")

    email = request.form.get("email", "").strip().lower()
    compte = db.session.execute(db.select(User).filter_by(email=email)).scalar_one_or_none()
    if compte is not None and compte.is_active:
        _envoyer_lien_reinitialisation(compte)
    # Toujours la même réponse : on ne révèle pas quels e-mails ont un compte.
    return render_template("espace/mot-de-passe-oublie.html", envoye=True, page="espace")


def _choisir_mot_de_passe(compte, jeton, mode):
    """Page « choisir un mot de passe » : réinitialisation ou invitation.

    mode : "reinitialisation" ou "invitation" (titres, textes et adresse du
    formulaire). Compte None = lien faux, expiré ou déjà utilisé : même message.
    """
    textes = {
        "cle_titre": "invitation_title" if mode == "invitation" else "reset_title",
        "cle_meta": "meta_title_invitation" if mode == "invitation" else "meta_title_reset",
        "cle_intro": "invitation_intro" if mode == "invitation" else "reset_intro",
        "cle_invalide": "invitation_invalid_text" if mode == "invitation" else "reset_invalid_text",
        "cle_succes": "invitation_done" if mode == "invitation" else "compte_password_reset_done",
        "endpoint": "espace.accepter_invitation" if mode == "invitation" else "espace.reinitialiser",
    }
    if compte is None:
        reponse = make_response(
            render_template("espace/reinitialiser.html", invalide=True, erreurs=[], page="espace", **textes), 400
        )
        return _sans_cache_ni_referer(reponse)

    erreurs = []
    if request.method == "POST":
        nouveau, erreurs = _verifier_nouveau_mot_de_passe(request.form)
        if not erreurs:
            compte.changer_mot_de_passe(nouveau)
            db.session.commit()
            session.clear()
            login_user(compte)
            flash(textes["cle_succes"], "succes")
            return _sans_cache_ni_referer(redirect(url_for("espace.tableau_de_bord")))

    reponse = make_response(
        render_template(
            "espace/reinitialiser.html",
            invalide=False,
            jeton=jeton,
            erreurs=erreurs,
            longueur_min=LONGUEUR_MIN_MOT_DE_PASSE,
            page="espace",
            **textes,
        ),
        400 if erreurs else 200,
    )
    return _sans_cache_ni_referer(reponse)


@espace.route("/invitation/<jeton>", methods=["GET", "POST"])
@limiter.limit(LIMITE_REINITIALISATION, methods=["POST"])
def accepter_invitation(jeton):
    """Lien reçu par un nouveau compte client : il choisit lui-même son mot de passe."""
    return _choisir_mot_de_passe(compte_de_l_invitation(jeton), jeton, "invitation")


@espace.route("/reinitialiser/<jeton>", methods=["GET", "POST"])
@limiter.limit(LIMITE_REINITIALISATION, methods=["POST"])
def reinitialiser(jeton):
    return _choisir_mot_de_passe(compte_du_jeton(jeton), jeton, "reinitialisation")


# --- Administration Mwene (comptes is_admin uniquement) --------------------------
# Les administrateurs créent les entreprises clientes et leurs comptes.
# Les comptes administrateurs, eux, se créent avec « flask create-admin ».


def _trouver(modele, identifiant):
    """L'objet dont l'identifiant vient d'un formulaire, ou None s'il est absent ou invalide."""
    try:
        return db.session.get(modele, int(identifiant))
    except (TypeError, ValueError):
        return None


def _afficher_admin(erreurs_entreprise=(), erreurs_compte=(), saisie=None, statut=200):
    """Page d'administration, avec les erreurs (clés de traduction) et la saisie à garder."""
    entreprises = db.session.execute(db.select(Company).order_by(Company.nom)).scalars().all()
    pays = db.session.execute(db.select(Country).order_by(Country.code)).scalars().all()
    administrateurs = db.session.execute(
        db.select(User).where(User.is_admin.is_(True)).order_by(User.email)
    ).scalars().all()
    return render_template(
        "espace/admin.html",
        entreprises=entreprises,
        administrateurs=administrateurs,
        pays=pays,
        erreurs_entreprise=erreurs_entreprise,
        erreurs_compte=erreurs_compte,
        saisie=saisie or {},
        longueur_min=LONGUEUR_MIN_MOT_DE_PASSE,
        page="espace",
    ), statut


@espace.route("/admin")
@admin_requis
def admin():
    return _afficher_admin()


@espace.route("/admin/entreprises", methods=["POST"])
@admin_requis
def creer_entreprise():
    nom = request.form.get("nom", "").strip()
    pays = _trouver(Country, request.form.get("pays"))

    erreurs = []
    if not nom:
        erreurs.append("admin_error_company_name")
    if pays is None:
        erreurs.append("admin_error_country")
    if erreurs:
        return _afficher_admin(erreurs_entreprise=erreurs, saisie=request.form, statut=400)

    # Fuseau : celui du pays (modifiable ensuite sur la page de l'entreprise).
    db.session.add(Company(nom=nom, country=pays, fuseau_horaire=pays.fuseau_par_defaut))
    db.session.commit()
    flash("admin_company_created", "succes")
    return redirect(url_for("espace.admin"))


@espace.route("/admin/utilisateurs", methods=["POST"])
@admin_requis
def creer_compte():
    """Crée un compte client et envoie une invitation au titulaire.

    L'administrateur ne choisit jamais le mot de passe : le compte reçoit un mot
    de passe aléatoire que personne ne connaît, et le titulaire choisit le sien
    avec le lien de l'invitation (72 heures, une seule fois).
    """
    entreprise = _trouver(Company, request.form.get("entreprise"))

    erreurs = []
    if entreprise is None:
        erreurs.append("admin_error_company")

    # Le compte n'est rattaché à l'entreprise qu'une fois tout vérifié, juste
    # avant db.session.add(). Avec SQLAlchemy 2, le rattacher plus tôt ne
    # l'enregistrerait pas, mais provoquerait un avertissement (SAWarning) à
    # chaque requête faite entre-temps (vérification de l'e-mail).
    compte = None
    try:
        compte = User(email=request.form.get("email", ""), is_admin=False)
    except ValueError:
        erreurs.append("admin_error_email_invalid")

    if compte is not None:
        deja_pris = db.session.execute(
            db.select(User).filter_by(email=compte.email)
        ).scalar_one_or_none()
        if deja_pris is not None:
            erreurs.append("admin_error_email_taken")

    if erreurs:
        # On garde l'e-mail et l'entreprise choisie.
        return _afficher_admin(erreurs_compte=erreurs, saisie=request.form, statut=400)

    # Mot de passe aléatoire, jamais affiché ni enregistré : le compte ne peut pas
    # servir avant que son titulaire ait choisi le sien.
    compte.set_password(secrets.token_urlsafe(32))
    compte.company = entreprise
    db.session.add(compte)
    try:
        db.session.commit()
    except IntegrityError:
        # Cas rare : le même e-mail créé au même moment par une autre requête.
        db.session.rollback()
        return _afficher_admin(
            erreurs_compte=["admin_error_email_taken"], saisie=request.form, statut=400
        )
    _envoyer_invitation(compte)
    flash("admin_user_invited", "succes")
    return redirect(url_for("espace.admin"))


def _envoyer_invitation(compte):
    """E-mail d'invitation dans la langue du compte (celle du pays de l'entreprise).

    Le lien n'est jamais montré à l'administrateur. Aucun texte saisi par un
    visiteur : seulement le nom de l'entreprise (saisi par Mwene) et le lien.
    """
    from app.notifications import remplir_modele

    langue = compte.langue_emails
    lien = url_for("espace.accepter_invitation", lang=langue, jeton=creer_jeton_invitation(compte), _external=True)
    valeurs = {"lien": lien, "heures": str(DUREE_INVITATION // 3600), "entreprise": compte.company.nom}
    envoyer_email(
        compte.email,
        remplir_modele(t("email_invitation_subject", langue), valeurs),
        remplir_modele(t("email_invitation_body", langue), valeurs),
        en_arriere_plan=True,
    )


# --- Administration : modifier, désactiver, réactiver ------------------------------
# On ne supprime ni entreprise ni compte : on les désactive (rien n'est effacé, et
# les offres et candidatures restent rattachées). Un compte désactivé, ou d'une
# entreprise désactivée, ne peut plus se connecter (User.is_active).


def _entreprise_ou_404(id_entreprise):
    entreprise = db.session.get(Company, id_entreprise)
    if entreprise is None:
        abort(404)
    return entreprise


def _compte_ou_404(id_compte):
    compte = db.session.get(User, id_compte)
    if compte is None:
        abort(404)
    return compte


def _afficher_entreprise(entreprise, erreurs=(), saisie=None, statut=200):
    pays = db.session.execute(db.select(Country).order_by(Country.code)).scalars().all()
    return render_template(
        "espace/admin-entreprise.html",
        entreprise=entreprise,
        pays=pays,
        erreurs=erreurs,
        saisie=saisie or {
            "nom": entreprise.nom,
            "pays": str(entreprise.country_id),
            "fuseau": entreprise.fuseau_horaire,
        },
        fuseaux=fuseaux_disponibles(),
        page="espace",
    ), statut


@espace.route("/admin/entreprises/<int:id_entreprise>", methods=["GET", "POST"])
@admin_requis
def modifier_entreprise(id_entreprise):
    entreprise = _entreprise_ou_404(id_entreprise)
    if request.method == "GET":
        return _afficher_entreprise(entreprise)

    nom = request.form.get("nom", "").strip()
    pays = _trouver(Country, request.form.get("pays"))
    erreurs = []
    if not nom:
        erreurs.append("admin_error_company_name")
    elif len(nom) > 200:
        erreurs.append("admin_error_company_name_long")
    if pays is None:
        erreurs.append("admin_error_country")
    fuseau = request.form.get("fuseau", "").strip()
    if not fuseau_valide(fuseau):
        erreurs.append("admin_error_timezone")
    if erreurs:
        return _afficher_entreprise(entreprise, erreurs=erreurs, saisie=request.form, statut=400)

    # Changer de pays ne modifie pas la devise des offres déjà créées.
    entreprise.nom = nom
    entreprise.country = pays
    entreprise.fuseau_horaire = fuseau
    db.session.commit()
    flash("admin_company_updated", "succes")
    return redirect(url_for("espace.modifier_entreprise", id_entreprise=entreprise.id))


@espace.route("/admin/entreprises/<int:id_entreprise>/activation", methods=["POST"])  # POST + CSRF
@admin_requis
def activer_entreprise(id_entreprise):
    """actif=oui : réactiver ; actif=non : désactiver (comptes bloqués, offres publiques en 404)."""
    entreprise = _entreprise_ou_404(id_entreprise)
    choix = request.form.get("actif")
    if choix not in ("oui", "non"):
        return _afficher_entreprise(entreprise, erreurs=["admin_error_activation"], statut=400)
    entreprise.active = choix == "oui"
    if not entreprise.active:
        # Les sessions ouvertes sont coupées, et ne reviendront pas à la réactivation.
        for compte in entreprise.users:
            compte.couper_les_sessions()
    db.session.commit()
    flash("admin_company_activated" if entreprise.active else "admin_company_deactivated", "succes")
    return redirect(url_for("espace.modifier_entreprise", id_entreprise=entreprise.id))


def _afficher_compte(compte, erreurs=(), saisie=None, statut=200):
    entreprises = db.session.execute(db.select(Company).order_by(Company.nom)).scalars().all()
    return render_template(
        "espace/admin-compte.html",
        compte=compte,
        entreprises=entreprises,
        erreurs=erreurs,
        saisie=saisie or {"email": compte.email, "entreprise": str(compte.company_id or "")},
        page="espace",
    ), statut


@espace.route("/admin/comptes/<int:id_compte>", methods=["GET", "POST"])
@admin_requis
def modifier_compte(id_compte):
    """Modifier l'e-mail d'un compte et, pour un compte client, son entreprise.

    is_admin n'est jamais modifiable ici, et le mot de passe non plus : seul le
    titulaire du compte le choisit (Mon compte, ou lien de réinitialisation).
    """
    compte = _compte_ou_404(id_compte)
    if request.method == "GET":
        return _afficher_compte(compte)

    erreurs = []
    email = request.form.get("email", "").strip().lower()
    if len(email) > LONGUEUR_MAX_EMAIL or not MOTIF_EMAIL.fullmatch(email):
        erreurs.append("admin_error_email_invalid")
    else:
        deja_pris = db.session.execute(
            db.select(User).where(User.email == email, User.id != compte.id)
        ).scalar_one_or_none()
        if deja_pris is not None:
            erreurs.append("admin_error_email_taken")

    entreprise = None
    if not compte.is_admin:
        entreprise = _trouver(Company, request.form.get("entreprise"))
        if entreprise is None:
            erreurs.append("admin_error_company")
    if erreurs:
        return _afficher_compte(compte, erreurs=erreurs, saisie=request.form, statut=400)

    compte.email = email
    if entreprise is not None and entreprise.id != compte.company_id:
        compte.company = entreprise
        # Nouvelle entreprise : la session ouverte (avec les données de l'ancienne) est coupée.
        compte.couper_les_sessions()
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _afficher_compte(compte, erreurs=["admin_error_email_taken"], saisie=request.form, statut=400)
    flash("admin_user_updated", "succes")
    return redirect(url_for("espace.modifier_compte", id_compte=compte.id))


@espace.route("/admin/comptes/<int:id_compte>/activation", methods=["POST"])  # POST + CSRF
@admin_requis
def activer_compte(id_compte):
    compte = _compte_ou_404(id_compte)
    choix = request.form.get("actif")
    if choix not in ("oui", "non"):
        return _afficher_compte(compte, erreurs=["admin_error_activation"], statut=400)
    if compte.id == current_user.id:
        # Un administrateur ne peut pas se bloquer lui-même.
        return _afficher_compte(compte, erreurs=["admin_error_self_deactivation"], statut=400)
    compte.actif = choix == "oui"
    if not compte.actif:
        compte.couper_les_sessions()
    db.session.commit()
    flash("admin_user_activated" if compte.actif else "admin_user_deactivated", "succes")
    return redirect(url_for("espace.modifier_compte", id_compte=compte.id))


@espace.route("/admin/comptes/<int:id_compte>/lien-reinitialisation", methods=["POST"])  # POST + CSRF
@admin_requis
def envoyer_lien_reinitialisation(id_compte):
    """Envoie au titulaire du compte un lien pour choisir son mot de passe.

    L'administrateur ne choisit jamais le mot de passe et ne voit jamais le lien.
    """
    compte = _compte_ou_404(id_compte)
    if not compte.is_active:
        return _afficher_compte(compte, erreurs=["admin_error_reset_inactive"], statut=400)
    _envoyer_lien_reinitialisation(compte, compte.langue_emails)
    flash("admin_reset_link_sent", "succes")
    return redirect(url_for("espace.modifier_compte", id_compte=compte.id))


# --- Administration : pays ----------------------------------------------------------
# Un pays = un code ISO, une langue par défaut, une devise, un fuseau par défaut et
# une durée de conservation des candidatures (facultative, fixée par Mwene).
# Son nom vient des traductions (clé « country_<code> ») : il n'est pas saisi ici.


def _lire_formulaire_pays(formulaire, avec_code):
    """Vérifie la saisie. Renvoie (valeurs, liste de clés d'erreur)."""
    erreurs = []
    valeurs = {
        "langue_par_defaut": formulaire.get("langue", ""),
        "devise": formulaire.get("devise", "").strip().upper(),
        "fuseau_par_defaut": formulaire.get("fuseau", "").strip(),
        "duree_conservation_mois": None,
    }
    if avec_code:
        valeurs["code"] = formulaire.get("code", "").strip().upper()
        if not re.fullmatch(r"[A-Z]{2}", valeurs["code"]):
            erreurs.append("pays_error_code")
        elif db.session.execute(db.select(Country).filter_by(code=valeurs["code"])).scalar_one_or_none():
            erreurs.append("pays_error_code_taken")
    if valeurs["langue_par_defaut"] not in LANGUES:
        erreurs.append("pays_error_language")
    if not re.fullmatch(r"[A-Z]{3}", valeurs["devise"]):
        erreurs.append("pays_error_currency")
    if not fuseau_valide(valeurs["fuseau_par_defaut"]):
        erreurs.append("admin_error_timezone")
    duree = formulaire.get("duree", "").strip()
    if duree:
        if re.fullmatch(r"[0-9]{1,3}", duree) and DUREE_CONSERVATION_MIN <= int(duree) <= DUREE_CONSERVATION_MAX:
            valeurs["duree_conservation_mois"] = int(duree)
        else:
            erreurs.append("pays_error_retention")
    return valeurs, erreurs


def _afficher_pays(erreurs=(), saisie=None, statut=200, pays_modifie=None):
    liste = db.session.execute(db.select(Country).order_by(Country.code)).scalars().all()
    return render_template(
        "espace/admin-pays.html",
        liste_pays=liste,
        pays_modifie=pays_modifie,
        erreurs=erreurs,
        saisie=saisie or {},
        groupes_fuseaux=fuseaux_par_region((saisie or {}).get("fuseau")),
        duree_min=DUREE_CONSERVATION_MIN,
        duree_max=DUREE_CONSERVATION_MAX,
        page="espace",
    ), statut


@espace.route("/admin/pays", methods=["GET", "POST"])
@admin_requis
def admin_pays():
    if request.method == "GET":
        return _afficher_pays()
    valeurs, erreurs = _lire_formulaire_pays(request.form, avec_code=True)
    if erreurs:
        return _afficher_pays(erreurs=erreurs, saisie=request.form, statut=400)
    db.session.add(Country(**valeurs))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _afficher_pays(erreurs=["pays_error_code_taken"], saisie=request.form, statut=400)
    flash("pays_created", "succes")
    return redirect(url_for("espace.admin_pays"))


@espace.route("/admin/pays/<int:id_pays>", methods=["GET", "POST"])
@admin_requis
def modifier_pays(id_pays):
    """Langue, devise, fuseau et durée de conservation. Le code ne change jamais.

    Changer la devise ne modifie pas les offres existantes (devise copiée à leur
    création) ; changer le fuseau ne modifie pas celui des entreprises existantes.
    """
    pays = db.session.get(Country, id_pays)
    if pays is None:
        abort(404)
    if request.method == "GET":
        saisie = {
            "langue": pays.langue_par_defaut,
            "devise": pays.devise,
            "fuseau": pays.fuseau_par_defaut,
            "duree": "" if pays.duree_conservation_mois is None else str(pays.duree_conservation_mois),
        }
        return _afficher_pays(saisie=saisie, pays_modifie=pays)
    valeurs, erreurs = _lire_formulaire_pays(request.form, avec_code=False)
    if erreurs:
        return _afficher_pays(erreurs=erreurs, saisie=request.form, statut=400, pays_modifie=pays)
    for champ, valeur in valeurs.items():
        setattr(pays, champ, valeur)
    db.session.commit()
    flash("pays_updated", "succes")
    return redirect(url_for("espace.modifier_pays", id_pays=pays.id))


# --- Accès consultant (finalisation, point 3) ------------------------------------
# Un administrateur Mwene choisit une entreprise ACTIVE, puis travaille dans son
# Espace (offres, candidats, entretiens, courriers, analyse), avec un bandeau
# « Vous travaillez pour … » (espace/_app.html). L'entreprise est gardée dans la
# session (CLE_CONSULTANT) et relue à chaque requête par entreprise_courante(),
# qui l'ignore pour un compte client. Chaque action est notée dans l'historique
# avec le compte de l'administrateur.


def _chiffres_par_entreprise():
    """Tableau de bord de l'administrateur Mwene (revue UI/UX, point 7) : pour chaque
    entreprise active, le nombre de candidatures à examiner (statut « reçu ») et
    d'offres ouvertes.

    C'est la SEULE lecture de l'Espace qui couvre plusieurs entreprises : elle ne
    renvoie que des nombres (jamais un nom, un e-mail ni un CV de candidat), et
    seulement à un administrateur hors accès consultant (sinon, une liste vide).
    Liste de (entreprise, à examiner, offres ouvertes) : les plus nombreuses
    candidatures à examiner en haut, puis par nom d'entreprise.
    """
    if not (current_user.is_authenticated and current_user.is_admin and not mode_consultant()):
        return []
    entreprises = db.session.execute(
        db.select(Company).where(Company.active.is_(True)).options(selectinload(Company.country))
    ).scalars().all()
    a_examiner = dict(db.session.execute(
        db.select(JobOffer.company_id, db.func.count(Candidate.id))
        .join(Candidate.offre)
        .where(Candidate.statut == CANDIDAT_RECU)
        .group_by(JobOffer.company_id)
    ).all())
    ouvertes = dict(db.session.execute(
        db.select(JobOffer.company_id, db.func.count(JobOffer.id))
        .where(JobOffer.statut == OFFRE_OUVERTE)
        .group_by(JobOffer.company_id)
    ).all())
    lignes = [(entreprise, a_examiner.get(entreprise.id, 0), ouvertes.get(entreprise.id, 0)) for entreprise in entreprises]
    return sorted(lignes, key=lambda ligne: (-ligne[1], ligne[0].nom.casefold(), ligne[0].id))


def _afficher_consultant(erreurs=(), statut=200):
    entreprises = db.session.execute(
        db.select(Company).where(Company.active.is_(True)).order_by(Company.nom, Company.id)
    ).scalars().all()
    return render_template(
        "espace/consultant.html", entreprises=entreprises, erreurs=erreurs, page="espace"
    ), statut


@espace.route("/admin/consultant")
@admin_requis
def admin_consultant():
    return _afficher_consultant()


@espace.route("/admin/consultant/<int:id_entreprise>", methods=["POST"])  # POST + jeton CSRF
@admin_requis
def commencer_consultant(id_entreprise):
    entreprise = _entreprise_ou_404(id_entreprise)
    if not entreprise.active:
        return _afficher_consultant(erreurs=["consultant_error_inactive"], statut=400)
    ancienne = entreprise_courante()
    if ancienne is not None and ancienne.id != entreprise.id:
        noter_action("consultant_fin", entreprise_id=ancienne.id)
    if ancienne is None or ancienne.id != entreprise.id:
        noter_action("consultant_debut", entreprise_id=entreprise.id)
    db.session.commit()
    session[CLE_CONSULTANT] = entreprise.id
    oublier_entreprise_courante()
    flash("consultant_started", "succes")
    return redirect(url_for("espace.tableau_de_bord"))


@espace.route("/consultant/quitter", methods=["POST"])  # POST + jeton CSRF
@admin_requis
def quitter_consultant():
    entreprise = entreprise_courante()
    if entreprise is not None:
        noter_action("consultant_fin", entreprise_id=entreprise.id)
        db.session.commit()
    session.pop(CLE_CONSULTANT, None)
    oublier_entreprise_courante()
    flash("consultant_stopped", "succes")
    return redirect(url_for("espace.admin_consultant"))


# --- Offres d'emploi (comptes d'entreprise uniquement) ---------------------------
# Règle d'isolation : une entreprise ne voit et ne modifie QUE ses offres.
# Toutes les routes passent par _offres_de_mon_entreprise(), le seul endroit
# où ce filtre est écrit. Ne faites jamais db.session.get(JobOffer, …) ici.


def _id_entreprise():
    """L'id de l'entreprise pour laquelle on travaille (voir entreprise_courante()).

    Les routes sont protégées par @entreprise_requise : la valeur n'est jamais vide.
    """
    return entreprise_courante().id


def _offres_de_mon_entreprise():
    """Requête : les offres de l'entreprise courante (et aucune autre) : celle du
    compte client, ou celle choisie par un administrateur en accès consultant."""
    return db.select(JobOffer).where(JobOffer.company_id == _id_entreprise())


def _mon_offre_ou_404(id_offre):
    """L'offre demandée si elle appartient à mon entreprise, sinon erreur 404.

    404 et non 403 : on ne révèle même pas qu'une offre existe chez une autre entreprise.
    """
    offre = db.session.execute(
        _offres_de_mon_entreprise().where(JobOffer.id == id_offre)
    ).scalar_one_or_none()
    if offre is None:
        abort(404)
    return offre


# --- Historique des actions (voir app/historique.py) ------------------------------
# Même isolation : une entreprise ne lit QUE son historique. Le filtre est écrit ici seulement.

LIMITE_HISTORIQUE = 50  # lignes affichées, de la plus récente à la plus ancienne


def _historique_de_mon_entreprise():
    """Requête : les lignes de l'historique de mon entreprise (et d'aucune autre)."""
    return db.select(ActionLog).where(ActionLog.company_id == _id_entreprise())


def _historique(offre=None, candidat=None):
    """Les dernières lignes d'une offre (toutes ses candidatures comprises) ou d'une candidature."""
    requete = _historique_de_mon_entreprise()
    if candidat is not None:
        requete = requete.where(ActionLog.candidate_id == candidat.id)
    else:
        requete = requete.where(ActionLog.job_offer_id == offre.id)
    return db.session.execute(
        requete.order_by(ActionLog.quand.desc(), ActionLog.id.desc()).limit(LIMITE_HISTORIQUE)
    ).scalars().all()


def _lire_formulaire_offre(formulaire):
    """Vérifie la saisie. Renvoie (valeurs propres, liste de clés d'erreur)."""
    titre = formulaire.get("titre", "").strip()
    description = formulaire.get("description", "").strip()
    langue = formulaire.get("langue", "")
    # « 150 000 » ou « 150000 » : on retire les espaces avant de lire le nombre.
    salaire_saisi = re.sub(r"\s", "", formulaire.get("salaire", ""))

    erreurs = []
    if not titre:
        erreurs.append("offres_error_title")
    elif len(titre) > LONGUEUR_MAX_TITRE:
        erreurs.append("offres_error_title_long")
    if not description:
        erreurs.append("offres_error_description")
    elif len(description) > LONGUEUR_MAX_DESCRIPTION:
        erreurs.append("offres_error_description_long")
    if langue not in LANGUES:
        erreurs.append("offres_error_language")

    salaire = None
    if salaire_saisi:
        # Chiffres 0-9 uniquement, 12 au maximum (évite un nombre trop grand pour la base).
        if re.fullmatch(r"[0-9]{1,12}", salaire_saisi) and int(salaire_saisi) > 0:
            salaire = int(salaire_saisi)
        else:
            erreurs.append("offres_error_salary")

    # Point 4 : lieu, type de contrat et temps de travail obligatoires (choix
    # provisoire), date limite facultative (pas dans le passé).
    lieu = formulaire.get("lieu", "").strip()
    type_contrat = formulaire.get("type_contrat", "")
    temps_travail = formulaire.get("temps_travail", "")
    date_saisie = formulaire.get("date_limite", "").strip()
    if not lieu:
        erreurs.append("offres_error_place")
    elif len(lieu) > LONGUEUR_MAX_LIEU_OFFRE:
        erreurs.append("offres_error_place_long")
    if type_contrat not in TYPES_CONTRAT:
        erreurs.append("offres_error_contract")
    if temps_travail not in TEMPS_TRAVAIL:
        erreurs.append("offres_error_working_time")
    date_limite = None
    if date_saisie:
        try:
            date_limite = date.fromisoformat(date_saisie)
        except ValueError:
            erreurs.append("offres_error_deadline")
        else:
            if date_limite < aujourd_hui(entreprise_courante().fuseau_horaire):
                erreurs.append("offres_error_deadline_past")

    valeurs = {
        "titre": titre, "description": description, "langue": langue, "salaire": salaire,
        "lieu": lieu, "type_contrat": type_contrat or None, "temps_travail": temps_travail or None,
        "date_limite": date_limite,
    }
    return valeurs, erreurs


# Erreurs des champs du point 4 : sans effet sur un brouillon de l'IA, qui ne les utilise pas.
ERREURS_IGNOREES_POUR_UN_BROUILLON = (
    "offres_error_description", "offres_error_place", "offres_error_place_long", "offres_error_contract",
    "offres_error_working_time", "offres_error_deadline", "offres_error_deadline_past",
)


def _afficher_formulaire_offre(offre=None, saisie=None, erreurs=(), statut=200, mode_brouillon=None):
    """Formulaire de création (offre=None) ou de modification d'une offre.

    mode_brouillon : "ia" ou "demo" quand la description vient d'être proposée
    par le bouton « Proposer un brouillon » (un message le signale au-dessus).
    """
    return render_template(
        "espace/offre-formulaire.html",
        offre=offre,
        saisie=saisie or {},
        erreurs=erreurs,
        langues=LANGUES,
        devise=offre.devise if offre else entreprise_courante().country.devise,
        longueur_max_titre=LONGUEUR_MAX_TITRE,
        longueur_max_description=LONGUEUR_MAX_DESCRIPTION,
        longueur_max_lieu=LONGUEUR_MAX_LIEU_OFFRE,
        types_contrat=TYPES_CONTRAT,
        temps_travail=TEMPS_TRAVAIL,
        aujourd_hui=aujourd_hui(entreprise_courante().fuseau_horaire),
        ia_active=ia_disponible(),
        mode_brouillon=mode_brouillon,
        page="espace",
    ), statut


@espace.route("/offres")
@entreprise_requise
def offres():
    # Filtre Toutes / Ouvertes / Fermées : seule une valeur de FILTRES_OFFRES est
    # acceptée ; sinon, « toutes ».
    filtre = request.args.get("filtre")
    if filtre not in FILTRES_OFFRES:
        filtre = "toutes"
    requete = _offres_de_mon_entreprise()
    if FILTRES_OFFRES[filtre] is not None:
        requete = requete.where(JobOffer.statut == FILTRES_OFFRES[filtre])
    liste = db.session.execute(
        requete.order_by(JobOffer.cree_le.desc(), JobOffer.id.desc())
    ).scalars().all()
    return render_template(
        "espace/offres.html", offres=liste, filtre=filtre, filtres=FILTRES_OFFRES,
        nombres=_nombres_de_candidatures(), page="espace",
    )


# Filtres de la liste des offres : valeur de ?filtre= → statut des offres (None : toutes).
FILTRES_OFFRES = {"toutes": None, "ouvertes": OFFRE_OUVERTE, "fermees": OFFRE_FERMEE}


def _nombres_de_candidatures():
    """{id de l'offre: (candidatures, à examiner)} pour les offres de mon entreprise.

    Une seule requête groupée, construite sur _candidats_de_mon_entreprise() : le
    filtre d'entreprise est donc le même que partout ailleurs, et une autre
    entreprise ne peut jamais changer ces nombres. Une offre sans candidature
    n'apparaît pas (le gabarit affiche 0).
    """
    requete = (
        _candidats_de_mon_entreprise()
        .with_only_columns(
            Candidate.job_offer_id,
            db.func.count(Candidate.id),
            db.func.count(Candidate.id).filter(Candidate.statut == CANDIDAT_RECU),
        )
        .group_by(Candidate.job_offer_id)
    )
    return {id_offre: (total, a_examiner) for id_offre, total, a_examiner in db.session.execute(requete)}


@espace.route("/offres/nouvelle", methods=["GET", "POST"])
@entreprise_requise
def creer_offre():
    pays = entreprise_courante().country
    if request.method == "GET":
        # Langue proposée par défaut : celle du pays de l'entreprise.
        return _afficher_formulaire_offre(saisie={"langue": pays.langue_par_defaut})

    valeurs, erreurs = _lire_formulaire_offre(request.form)
    if erreurs:
        return _afficher_formulaire_offre(saisie=request.form, erreurs=erreurs, statut=400)

    # L'entreprise et la devise viennent du compte connecté, jamais du formulaire.
    offre = JobOffer(company_id=_id_entreprise(), devise=pays.devise, **valeurs)
    db.session.add(offre)
    noter_action("offre_creee", offre=offre)
    db.session.commit()
    flash("offres_created", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))


def _nombre_de_candidats(offre):
    # L'offre appartient à mon entreprise (vérifié par _mon_offre_ou_404) : ses candidats aussi.
    return db.session.scalar(
        db.select(db.func.count(Candidate.id)).where(Candidate.job_offer_id == offre.id)
    )


def _afficher_offre(offre, erreurs=(), statut=200):
    return render_template(
        "espace/offre.html",
        offre=offre,
        nombre_candidats=_nombre_de_candidats(offre),
        historique=_historique(offre=offre),
        erreurs=erreurs,
        page="espace",
    ), statut


@espace.route("/offres/<int:id_offre>")
@entreprise_requise
def voir_offre(id_offre):
    return _afficher_offre(_mon_offre_ou_404(id_offre))


@espace.route("/offres/<int:id_offre>/modifier", methods=["GET", "POST"])
@entreprise_requise
def modifier_offre(id_offre):
    offre = _mon_offre_ou_404(id_offre)
    if request.method == "GET":
        saisie = {
            "titre": offre.titre,
            "description": offre.description,
            "langue": offre.langue,
            "salaire": "" if offre.salaire is None else str(offre.salaire),
            "lieu": offre.lieu or "",
            "type_contrat": offre.type_contrat or "",
            "temps_travail": offre.temps_travail or "",
            "date_limite": offre.date_limite.isoformat() if offre.date_limite else "",
        }
        return _afficher_formulaire_offre(offre=offre, saisie=saisie)

    valeurs, erreurs = _lire_formulaire_offre(request.form)
    if erreurs:
        return _afficher_formulaire_offre(offre=offre, saisie=request.form, erreurs=erreurs, statut=400)

    # Seuls ces 4 champs sont modifiables : ni l'entreprise, ni la devise, ni le statut.
    for champ, valeur in valeurs.items():
        setattr(offre, champ, valeur)
    noter_action("offre_modifiee", offre=offre)
    db.session.commit()
    flash("offres_updated", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))


# --- Aide de l'IA : « Proposer un brouillon » (voir app/ai.py) ------------------
# Le bouton envoie le formulaire de l'offre vers une de ces deux routes. Elles
# renvoient le même formulaire, avec la description remplie par le brouillon.
# RIEN n'est enregistré : la personne relit, modifie, puis clique sur « Enregistrer ».

# Au plus 20 appels à l'IA par heure et PAR ENTREPRISE (tous ses comptes ensemble),
# pour limiter les coûts. Une seule limite pour toutes les routes qui appellent
# l'IA (shared_limit) : les deux routes de brouillon et l'analyse de CV.
LIMITE_IA = "20 per hour"
ENDPOINTS_IA = (
    "espace.brouillon_nouvelle_offre",
    "espace.brouillon_offre",
    "espace.analyser_candidat",
)


def _cle_limite_ia():
    """Le compteur est celui de l'entreprise, pas celui de l'adresse IP."""
    return f"entreprise-{_id_entreprise()}"


def _sans_compteur_ia():
    """Pas de compteur en mode démo (aucun appel à l'IA), ni pour un visiteur sans
    entreprise (il est de toute façon refusé par @entreprise_requise)."""
    return (
        not ia_disponible()
        or not current_user.is_authenticated
        or entreprise_courante() is None
    )


limite_ia = limiter.shared_limit(
    LIMITE_IA,
    scope="ia-brouillon",
    key_func=_cle_limite_ia,
    exempt_when=_sans_compteur_ia,
    # Seules les demandes qui ont vraiment appelé l'IA sont décomptées
    # (pas celles refusées parce que le titre manque, par exemple).
    deduct_when=lambda reponse: g.get("ia_appelee", False),
)


def _proposer_brouillon(offre):
    """Lit le formulaire, demande un brouillon, et réaffiche le formulaire rempli."""
    valeurs, erreurs = _lire_formulaire_offre(request.form)
    # Pour un brouillon, la description est facultative : ce sont les notes de la personne.
    erreurs = [cle for cle in erreurs if cle not in ERREURS_IGNOREES_POUR_UN_BROUILLON]
    if erreurs:
        return _afficher_formulaire_offre(offre=offre, saisie=request.form, erreurs=erreurs, statut=400)

    entreprise = entreprise_courante()
    champs = {
        "titre": valeurs["titre"],
        "notes": valeurs["description"],
        "langue": valeurs["langue"],
        "salaire": valeurs["salaire"],
        "devise": offre.devise if offre else entreprise.country.devise,
        "entreprise": entreprise.nom,
        "pays": entreprise.country.nom(valeurs["langue"]),
    }
    # Avant l'appel : une demande qui échoue compte aussi (elle a pu coûter).
    g.ia_appelee = ia_disponible()
    try:
        brouillon = proposer_brouillon(champs)
    except ErreurIA:
        # 502 : le service extérieur (l'IA) n'a pas répondu correctement. La saisie est gardée.
        return _afficher_formulaire_offre(
            offre=offre, saisie=request.form, erreurs=["ia_error_failed"], statut=502
        )

    saisie = {**request.form.to_dict(), "description": brouillon.texte}
    return _afficher_formulaire_offre(offre=offre, saisie=saisie, mode_brouillon=brouillon.mode)


def reponse_limite_ia():
    """Limite d'appels à l'IA atteinte : la page est réaffichée avec un message
    (appelée par la page d'erreur 429 de create_app).

    Brouillon : le formulaire de l'offre, sans perdre la saisie.
    Analyse : la fiche du candidat.
    """
    if request.endpoint == "espace.analyser_candidat":
        candidat = _mon_candidat_ou_404(request.view_args["id_candidat"])
        return _afficher_candidat(candidat, erreurs=["ia_error_too_many"], statut=429)

    id_offre = (request.view_args or {}).get("id_offre")
    offre = _mon_offre_ou_404(id_offre) if id_offre is not None else None
    return _afficher_formulaire_offre(
        offre=offre, saisie=request.form, erreurs=["ia_error_too_many"], statut=429
    )


@espace.route("/offres/nouvelle/brouillon", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
@limite_ia
def brouillon_nouvelle_offre():
    return _proposer_brouillon(None)


@espace.route("/offres/<int:id_offre>/modifier/brouillon", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
@limite_ia
def brouillon_offre(id_offre):
    return _proposer_brouillon(_mon_offre_ou_404(id_offre))


@espace.route("/offres/<int:id_offre>/fermer", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def fermer_offre(id_offre):
    offre = _mon_offre_ou_404(id_offre)
    if offre.est_ouverte:
        offre.statut = OFFRE_FERMEE
        noter_action("offre_fermee", offre=offre)
        db.session.commit()
        flash("offres_closed", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))


@espace.route("/offres/<int:id_offre>/rouvrir", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def rouvrir_offre(id_offre):
    """Une offre fermée accepte de nouveau les candidatures, à la même adresse publique."""
    offre = _mon_offre_ou_404(id_offre)
    if not offre.est_ouverte and date_limite_depassee(offre):
        # Elle serait refermée tout de suite : il faut d'abord changer la date limite.
        return _afficher_offre(offre, erreurs=["offres_error_reopen_deadline"], statut=400)
    if not offre.est_ouverte:
        offre.statut = OFFRE_OUVERTE
        noter_action("offre_rouverte", offre=offre)
        db.session.commit()
        flash("offres_reopened", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))


@espace.route("/offres/<int:id_offre>/supprimer", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def supprimer_offre(id_offre):
    """Supprime une offre SANS candidature. Avec des candidatures, c'est refusé :
    il faut d'abord les supprimer une par une (chacune avec son CV), pour qu'aucun
    fichier ne reste sur le disque sans sa candidature."""
    offre = _mon_offre_ou_404(id_offre)
    if _nombre_de_candidats(offre) > 0:
        # 409 : la demande est en conflit avec l'état de l'offre (elle a des candidatures).
        return _afficher_offre(offre, erreurs=["offres_error_delete_has_candidates"], statut=409)
    # La ligne reste dans l'historique de l'entreprise, sans lien vers l'offre.
    noter_action("offre_supprimee", entreprise_id=offre.company_id)
    db.session.delete(offre)
    db.session.commit()
    flash("offres_deleted", "succes")
    return redirect(url_for("espace.offres"))


# --- Suivi des candidats (comptes d'entreprise uniquement) -----------------------
# Même règle que pour les offres : une entreprise ne voit, ne modifie, ne télécharge
# et ne supprime QUE ses candidats. Le filtre est écrit à un seul endroit :
# _candidats_de_mon_entreprise(). Ne faites jamais db.session.get(Candidate, …) ici.


def _candidats_de_mon_entreprise():
    """Requête : les candidats des offres de mon entreprise (et aucun autre).

    Un candidat n'a pas de company_id : il appartient à une offre, qui appartient
    à une entreprise. On joint donc la table des offres pour filtrer.
    """
    return (
        db.select(Candidate)
        .join(Candidate.offre)
        .where(JobOffer.company_id == _id_entreprise())
    )


def _mon_candidat_ou_404(id_candidat):
    """Le candidat demandé s'il appartient à mon entreprise, sinon erreur 404."""
    candidat = db.session.execute(
        _candidats_de_mon_entreprise().where(Candidate.id == id_candidat)
    ).scalar_one_or_none()
    if candidat is None:
        abort(404)
    return candidat


def _afficher_candidat(candidat, erreurs=(), statut=200, saisie_entretien=None):
    return render_template(
        "espace/candidat.html",
        candidat=candidat,
        statuts=STATUTS_CANDIDAT,
        historique=_historique(candidat=candidat),
        erreurs=erreurs,
        modes_entretien=MODES_ENTRETIEN,
        # « Prévenir le candidat » : cochée par défaut (finalisation, point 7).
        saisie_entretien=saisie_entretien or {"duree": "60", "mode": "sur_place", "prevenir_candidat": "oui"},
        duree_entretien_min=DUREE_ENTRETIEN_MIN,
        duree_entretien_max=DUREE_ENTRETIEN_MAX,
        longueur_max_lieu=LONGUEUR_MAX_LIEU,
        ia_active=ia_disponible(),
        max_pages=MAX_PAGES_ANALYSE,
        max_caracteres=MAX_CARACTERES_ANALYSE,
        page="espace",
    ), statut


@espace.route("/offres/<int:id_offre>/candidats")
@entreprise_requise
def candidats(id_offre):
    offre = _mon_offre_ou_404(id_offre)
    liste = db.session.execute(
        _candidats_de_mon_entreprise()
        .where(Candidate.job_offer_id == offre.id)
        .order_by(Candidate.cree_le.desc(), Candidate.id.desc())
    ).scalars().all()
    # Une colonne par statut, dans l'ordre de STATUTS_CANDIDAT (maquette Candidats.dc.html).
    # Pas de glisser-déposer : le statut se change sur la fiche du candidat (POST + CSRF).
    colonnes = [(statut, [c for c in liste if c.statut == statut]) for statut in STATUTS_CANDIDAT]
    # Téléphone (sous 640 px) : un onglet par statut (?statut=…), et la liste du statut
    # choisi. Seule une valeur de STATUTS_CANDIDAT est acceptée ; sinon, le premier
    # statut qui a des candidats (ou « reçu »). Tout vient de la liste déjà isolée.
    statut_choisi = request.args.get("statut")
    if statut_choisi not in STATUTS_CANDIDAT:
        statut_choisi = next((statut for statut, groupe in colonnes if groupe), CANDIDAT_RECU)
    # Prochain entretien prévu de chaque candidat (le plus proche dans le futur).
    prochains = {}
    for entretien in db.session.execute(
        _entretiens_de_mon_entreprise()
        .where(
            Candidate.job_offer_id == offre.id,
            Interview.statut == ENTRETIEN_PREVU,
            Interview.debut >= maintenant_utc().replace(tzinfo=None),
        )
        .order_by(Interview.debut.asc(), Interview.id.asc())
    ).scalars():
        prochains.setdefault(entretien.candidate_id, entretien)
    return render_template(
        "espace/candidats.html", offre=offre, candidats=liste, colonnes=colonnes,
        statut_choisi=statut_choisi, prochains_entretiens=prochains, page="espace",
    )


@espace.route("/candidats/<int:id_candidat>")
@entreprise_requise
def voir_candidat(id_candidat):
    return _afficher_candidat(_mon_candidat_ou_404(id_candidat))


@espace.route("/candidats/<int:id_candidat>/statut", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def changer_statut_candidat(id_candidat):
    candidat = _mon_candidat_ou_404(id_candidat)
    nouveau = request.form.get("statut", "")
    if nouveau not in STATUTS_CANDIDAT:
        return _afficher_candidat(candidat, erreurs=["candidats_error_status"], statut=400)
    # Tous les statuts restent possibles, dans n'importe quel ordre : la personne
    # qui suit le recrutement décide, et peut corriger une erreur.
    if candidat.statut != nouveau:
        candidat.statut = nouveau
        noter_action("statut_change", candidat=candidat, detail=nouveau)
        db.session.commit()
    flash("candidats_status_updated", "succes")
    return redirect(url_for("espace.voir_candidat", id_candidat=candidat.id))


@espace.route("/candidats/<int:id_candidat>/cv")
@entreprise_requise
def telecharger_cv(id_candidat):
    """Envoie le CV en pièce jointe : il est téléchargé, jamais affiché dans le navigateur."""
    candidat = _mon_candidat_ou_404(id_candidat)
    chemin = chemin_cv(candidat.cv_fichier)  # refuse tout nom qui n'est pas aléatoire
    if not os.path.isfile(chemin):
        abort(404)
    # Accès à une donnée personnelle : on garde la trace de qui a téléchargé le CV.
    noter_action("cv_telecharge", candidat=candidat)
    db.session.commit()

    # Nom proposé au téléchargement, sans caractère dangereux : « cv-12-Ana_Silva.pdf ».
    nom_lisible = secure_filename(candidat.nom)
    nom_telechargement = f"cv-{candidat.id}-{nom_lisible}.pdf" if nom_lisible else f"cv-{candidat.id}.pdf"

    reponse = send_file(
        chemin,
        # « application/octet-stream » (fichier quelconque) et non « application/pdf » :
        # certains navigateurs (Firefox, par exemple) ouvrent un PDF dans leur propre
        # lecteur même quand il est envoyé en pièce jointe. Avec ce type, ils l'enregistrent.
        mimetype="application/octet-stream",
        # Content-Disposition: attachment -> le navigateur télécharge le fichier.
        as_attachment=True,
        download_name=nom_telechargement,
        # Pas de date de modification ni d'ETag : rien n'est réutilisé depuis un cache.
        conditional=False,
        etag=False,
    )
    # Donnée personnelle : pas de copie dans le cache du navigateur ou d'un proxy
    # (sur un ordinateur partagé, la personne suivante ne la retrouverait pas).
    reponse.headers["Cache-Control"] = "no-store"
    # Si le fichier était malgré tout ouvert dans le navigateur, il ne pourrait
    # exécuter aucun script ni charger quoi que ce soit.
    reponse.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return reponse


@espace.route("/candidats/<int:id_candidat>/analyser", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
@limite_ia
def analyser_candidat(id_candidat):
    """Résumé du CV et comparaison avec l'offre (par l'IA, ou en mode démo).

    L'analyse est seulement ENREGISTRÉE et AFFICHÉE : le statut du candidat n'est
    jamais modifié ici, et aucun classement n'est produit. La personne décide.
    """
    candidat = _mon_candidat_ou_404(id_candidat)
    try:
        texte_cv, nombre_pages = extraire_texte_cv(candidat.cv_fichier)
    except ErreurLectureCV as erreur:
        # 422 : le fichier est bien là, mais son contenu ne peut pas être analysé.
        # L'IA n'a pas été appelée : cette demande n'est pas décomptée.
        return _afficher_candidat(candidat, erreurs=[erreur.cle], statut=422)

    offre = candidat.offre
    g.ia_appelee = ia_disponible()  # avant l'appel : un échec compte aussi
    try:
        analyse = analyser_cv(
            {"titre": offre.titre, "description": offre.description},
            texte_cv,
            nombre_pages,
            offre.langue,
        )
    except ErreurIA:
        return _afficher_candidat(candidat, erreurs=["analyse_error_failed"], statut=502)

    # Une seule analyse par candidat : la nouvelle remplace l'ancienne.
    enregistrement = candidat.analyse or CvAnalysis(candidat=candidat)
    enregistrement.resume = analyse.resume
    enregistrement.points_correspondants = analyse.points_correspondants
    enregistrement.points_manquants = analyse.points_manquants
    enregistrement.mode = analyse.mode
    enregistrement.langue = offre.langue
    enregistrement.genere_le = datetime.now(timezone.utc)
    db.session.add(enregistrement)
    noter_action("analyse_faite", candidat=candidat, detail=analyse.mode)
    db.session.commit()

    flash("analyse_done", "succes")
    return redirect(url_for("espace.voir_candidat", id_candidat=candidat.id) + "#analyse")


@espace.route("/candidats/<int:id_candidat>/supprimer", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def supprimer_candidat(id_candidat):
    """Droit à l'effacement : supprime la candidature ET le fichier du CV."""
    candidat = _mon_candidat_ou_404(id_candidat)
    id_offre = candidat.job_offer_id
    # Base puis fichier puis validation : jamais de CV sur le disque sans sa
    # candidature (voir app/conservation.py).
    supprimer_candidature(candidat)

    flash("candidats_deleted", "succes")
    return redirect(url_for("espace.candidats", id_offre=id_offre))


# --- Entretiens (étape 7 de la v3) --------------------------------------------------
# Même isolation que les candidats : un entretien appartient à un candidat, donc à
# une offre, donc à une entreprise. Ne faites jamais db.session.get(Interview, …) ici.


def _entretiens_de_mon_entreprise():
    """Requête : les entretiens des candidats des offres de mon entreprise (et aucun
    autre). Entretien -> candidat -> offre -> entreprise."""
    return (
        db.select(Interview)
        .join(Interview.candidat)
        .join(Candidate.offre)
        .where(JobOffer.company_id == _id_entreprise())
    )


def _mon_entretien_ou_404(id_entretien):
    entretien = db.session.execute(
        _entretiens_de_mon_entreprise().where(Interview.id == id_entretien)
    ).scalar_one_or_none()
    if entretien is None:
        abort(404)
    return entretien


def _lire_formulaire_entretien(formulaire, fuseau):
    """Renvoie (valeurs, erreurs). La date et l'heure sont saisies dans le fuseau
    de l'entreprise, puis converties en UTC (heure inexistante ou ambiguë refusée)."""
    # prevenir_candidat : « oui » si la case est cochée ; une case décochée n'est pas
    # envoyée, elle reste donc décochée quand le formulaire est réaffiché après une erreur.
    saisie = {cle: formulaire.get(cle, "").strip()
              for cle in ("date", "heure", "duree", "mode", "lieu", "prevenir_candidat")}
    erreurs = []
    debut = None
    try:
        local = datetime.strptime(f"{saisie['date']} {saisie['heure']}", "%Y-%m-%d %H:%M")
    except ValueError:
        erreurs.append("entretien_error_date")
    else:
        try:
            debut = locale_vers_utc(local, fuseau)
        except HeureInvalide as erreur:
            erreurs.append(erreur.cle)
        else:
            if debut <= maintenant_utc():
                erreurs.append("entretien_error_past")
    duree = int(saisie["duree"]) if saisie["duree"].isdigit() else None
    if duree is None or not DUREE_ENTRETIEN_MIN <= duree <= DUREE_ENTRETIEN_MAX:
        erreurs.append("entretien_error_duration")
    if saisie["mode"] not in MODES_ENTRETIEN:
        erreurs.append("entretien_error_mode")
    if len(saisie["lieu"]) > LONGUEUR_MAX_LIEU:
        erreurs.append("entretien_error_place_long")
    valeurs = {
        # Enregistré sans fuseau, en UTC, comme toutes les dates de la base.
        "debut": debut.replace(tzinfo=None) if debut else None,
        "duree_minutes": duree,
        "mode": saisie["mode"],
        "lieu_ou_lien": saisie["lieu"],
    }
    return saisie, valeurs, erreurs


@espace.route("/candidats/<int:id_candidat>/entretiens", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def planifier_entretien(id_candidat):
    """Planifie un entretien et, si la case « Prévenir le candidat » est cochée,
    lui envoie un e-mail. Le statut du candidat ne change pas : la personne le
    choisit elle-même."""
    candidat = _mon_candidat_ou_404(id_candidat)
    saisie, valeurs, erreurs = _lire_formulaire_entretien(request.form, entreprise_courante().fuseau_horaire)
    if erreurs:
        return _afficher_candidat(candidat, erreurs=erreurs, statut=400, saisie_entretien=saisie)
    prevenir = saisie["prevenir_candidat"] == "oui"
    entretien = Interview(candidat=candidat, **valeurs)
    db.session.add(entretien)
    noter_action("entretien_planifie", candidat=candidat, detail="avec_email" if prevenir else "sans_email")
    db.session.commit()
    if prevenir:
        notifier_entretien(entretien)
    flash("entretien_planned", "succes")
    return redirect(url_for("espace.voir_candidat", id_candidat=candidat.id, _anchor="entretiens"))


@espace.route("/entretiens/<int:id_entretien>/annuler", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def annuler_entretien(id_entretien):
    entretien = _mon_entretien_ou_404(id_entretien)
    if entretien.est_prevu:
        entretien.statut = ENTRETIEN_ANNULE
        noter_action("entretien_annule", candidat=entretien.candidat)
        db.session.commit()
        notifier_entretien(entretien, annule=True)
        flash("entretien_cancelled", "succes")
    return redirect(url_for("espace.voir_candidat", id_candidat=entretien.candidate_id, _anchor="entretiens"))


# --- Courriers types (étape 8 de la v3) ---------------------------------------------


def _afficher_courrier(candidat, type_courrier, langue, sujet="", texte="", erreurs=(), sans_entretien=False,
                       statut=200):
    return render_template(
        "espace/courrier.html",
        candidat=candidat,
        type_courrier=type_courrier,
        langue_courrier=langue,
        sujet=sujet,
        texte=texte,
        erreurs=erreurs,
        sans_entretien=sans_entretien,
        longueur_max_sujet=LONGUEUR_MAX_SUJET_COURRIER,
        longueur_max_texte=LONGUEUR_MAX_TEXTE_COURRIER,
        page="espace",
    ), statut


@espace.route("/candidats/<int:id_candidat>/courrier/<type_courrier>", methods=["GET", "POST"])
@entreprise_requise
def courrier_candidat(id_candidat, type_courrier):
    """GET : courrier pré-rempli à relire et modifier (langue : ?langue=…, par
    défaut celle du candidat). POST (+ CSRF) : envoi du texte relu. Le statut du
    candidat ne change jamais."""
    candidat = _mon_candidat_ou_404(id_candidat)
    if type_courrier not in TYPES_COURRIER:
        abort(404)
    source = request.form if request.method == "POST" else request.args
    langue = source.get("langue", candidat.consentement_langue)
    if langue not in LANGUES:
        langue = candidat.consentement_langue

    try:
        sujet_modele, texte_modele = preparer_courrier(type_courrier, candidat, langue)
    except SansEntretienPrevu:
        return _afficher_courrier(candidat, type_courrier, langue, sans_entretien=True,
                                  statut=400 if request.method == "POST" else 200)

    if request.method == "GET":
        return _afficher_courrier(candidat, type_courrier, langue, sujet_modele, texte_modele)

    sujet = request.form.get("sujet", "").strip()
    texte = request.form.get("texte", "").strip()
    erreurs = []
    if not sujet:
        erreurs.append("courrier_error_subject")
    elif len(sujet) > LONGUEUR_MAX_SUJET_COURRIER:
        erreurs.append("courrier_error_subject_long")
    if not texte:
        erreurs.append("courrier_error_text")
    elif len(texte) > LONGUEUR_MAX_TEXTE_COURRIER:
        erreurs.append("courrier_error_text_long")
    if erreurs:
        return _afficher_courrier(candidat, type_courrier, langue, sujet, texte, erreurs, statut=400)

    # C'est le texte relu (et peut-être modifié) qui part, jamais le modèle seul.
    envoyer_email(candidat.email, sujet, texte + "\n", repondre_a=current_user.email)
    db.session.add(SentLetter(candidat=candidat, type=type_courrier, langue=langue))
    noter_action("courrier_envoye", candidat=candidat, detail=type_courrier)
    db.session.commit()
    flash("courrier_sent", "succes")
    return redirect(url_for("espace.voir_candidat", id_candidat=candidat.id, _anchor="courriers"))
