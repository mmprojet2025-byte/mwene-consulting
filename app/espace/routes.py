"""Routes de l'Espace Recrutement : connexion, déconnexion, tableau de bord.

Toutes les adresses commencent par /<lang>/espace/.
"""

import re

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from app.i18n import LANGUES, brancher_langue
from app.models import (
    LONGUEUR_MAX_DESCRIPTION,
    LONGUEUR_MAX_TITRE,
    LONGUEUR_MIN_MOT_DE_PASSE,
    OFFRE_FERMEE,
    Company,
    Country,
    JobOffer,
    User,
    db,
)
from app.securite import (
    LIMITE_CONNEXION,
    admin_requis,
    entreprise_requise,
    limiter,
    verifier_identifiants,
)

espace = Blueprint("espace", __name__, url_prefix="/<lang>/espace")

# Langue lue dans l'URL et rangée dans g.lang ; /de/espace/… -> 404 (voir app/i18n.py).
brancher_langue(espace)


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


@espace.route("/tableau-de-bord")
@login_required
def tableau_de_bord():
    return render_template("espace/tableau-de-bord.html", page="espace")


@espace.route("/deconnexion", methods=["POST"])  # POST + jeton CSRF : pas de déconnexion par simple lien
@login_required
def deconnexion():
    logout_user()
    flash("espace_logout_done", "succes")  # clé de traduction, traduite à l'affichage
    return redirect(url_for("espace.connexion"))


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
    return render_template(
        "espace/admin.html",
        entreprises=entreprises,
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

    db.session.add(Company(nom=nom, country=pays))
    db.session.commit()
    flash("admin_company_created", "succes")
    return redirect(url_for("espace.admin"))


@espace.route("/admin/utilisateurs", methods=["POST"])
@admin_requis
def creer_compte():
    entreprise = _trouver(Company, request.form.get("entreprise"))
    mot_de_passe = request.form.get("mot_de_passe", "")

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

    if len(mot_de_passe) < LONGUEUR_MIN_MOT_DE_PASSE:
        erreurs.append("admin_error_password_short")

    if erreurs:
        # On garde l'e-mail et l'entreprise choisie, jamais le mot de passe.
        return _afficher_admin(erreurs_compte=erreurs, saisie=request.form, statut=400)

    compte.set_password(mot_de_passe)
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
    flash("admin_user_created", "succes")
    return redirect(url_for("espace.admin"))


# --- Offres d'emploi (comptes d'entreprise uniquement) ---------------------------
# Règle d'isolation : une entreprise ne voit et ne modifie QUE ses offres.
# Toutes les routes passent par _offres_de_mon_entreprise(), le seul endroit
# où ce filtre est écrit. Ne faites jamais db.session.get(JobOffer, …) ici.


def _offres_de_mon_entreprise():
    """Requête : les offres de l'entreprise du compte connecté (et aucune autre)."""
    return db.select(JobOffer).where(JobOffer.company_id == current_user.company_id)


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

    valeurs = {"titre": titre, "description": description, "langue": langue, "salaire": salaire}
    return valeurs, erreurs


def _afficher_formulaire_offre(offre=None, saisie=None, erreurs=(), statut=200):
    """Formulaire de création (offre=None) ou de modification d'une offre."""
    return render_template(
        "espace/offre-formulaire.html",
        offre=offre,
        saisie=saisie or {},
        erreurs=erreurs,
        langues=LANGUES,
        devise=offre.devise if offre else current_user.company.country.devise,
        longueur_max_titre=LONGUEUR_MAX_TITRE,
        longueur_max_description=LONGUEUR_MAX_DESCRIPTION,
        page="espace",
    ), statut


@espace.route("/offres")
@entreprise_requise
def offres():
    liste = db.session.execute(
        _offres_de_mon_entreprise().order_by(JobOffer.cree_le.desc(), JobOffer.id.desc())
    ).scalars().all()
    return render_template("espace/offres.html", offres=liste, page="espace")


@espace.route("/offres/nouvelle", methods=["GET", "POST"])
@entreprise_requise
def creer_offre():
    pays = current_user.company.country
    if request.method == "GET":
        # Langue proposée par défaut : celle du pays de l'entreprise.
        return _afficher_formulaire_offre(saisie={"langue": pays.langue_par_defaut})

    valeurs, erreurs = _lire_formulaire_offre(request.form)
    if erreurs:
        return _afficher_formulaire_offre(saisie=request.form, erreurs=erreurs, statut=400)

    # L'entreprise et la devise viennent du compte connecté, jamais du formulaire.
    offre = JobOffer(company_id=current_user.company_id, devise=pays.devise, **valeurs)
    db.session.add(offre)
    db.session.commit()
    flash("offres_created", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))


@espace.route("/offres/<int:id_offre>")
@entreprise_requise
def voir_offre(id_offre):
    offre = _mon_offre_ou_404(id_offre)
    return render_template("espace/offre.html", offre=offre, page="espace")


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
        }
        return _afficher_formulaire_offre(offre=offre, saisie=saisie)

    valeurs, erreurs = _lire_formulaire_offre(request.form)
    if erreurs:
        return _afficher_formulaire_offre(offre=offre, saisie=request.form, erreurs=erreurs, statut=400)

    # Seuls ces 4 champs sont modifiables : ni l'entreprise, ni la devise, ni le statut.
    for champ, valeur in valeurs.items():
        setattr(offre, champ, valeur)
    db.session.commit()
    flash("offres_updated", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))


@espace.route("/offres/<int:id_offre>/fermer", methods=["POST"])  # POST + jeton CSRF
@entreprise_requise
def fermer_offre(id_offre):
    offre = _mon_offre_ou_404(id_offre)
    if offre.est_ouverte:
        offre.statut = OFFRE_FERMEE
        db.session.commit()
        flash("offres_closed", "succes")
    return redirect(url_for("espace.voir_offre", id_offre=offre.id))
