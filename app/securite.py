"""Sécurité de l'Espace Recrutement : connexion, CSRF, limite de tentatives.

Les trois outils sont créés ici, puis reliés à l'application dans create_app().
"""

import hashlib
import hmac
from functools import wraps

from flask import abort, current_app, g, render_template, session
from itsdangerous import BadSignature, URLSafeTimedSerializer
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager, current_user, login_required
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

from app.models import Company, User, db, methode_hachage

# --- Flask-Login : qui est connecté ? ------------------------------------------

login_manager = LoginManager()
# Page où l'on envoie un visiteur non connecté (dans la langue de la page en cours).
login_manager.login_view = "espace.connexion"
# Clé de traduction (et non une phrase) : elle est traduite à l'affichage.
login_manager.login_message = "espace_login_required"
login_manager.login_message_category = "info"


@login_manager.user_loader
def charger_compte(identifiant):
    """Retrouve le compte à partir de l'identifiant gardé dans le cookie de session.

    L'identifiant a la forme « <id>-<version> » (User.get_id). Si la version ne
    correspond plus (mot de passe changé depuis), la session n'est plus reconnue.
    """
    id_texte, _, version_texte = str(identifiant).partition("-")
    if not (id_texte.isdigit() and version_texte.isdigit()):
        return None
    compte = db.session.get(User, int(id_texte))
    if compte is None or compte.version_session != int(version_texte):
        return None
    # Compte ou entreprise désactivé : la session ouverte n'est plus reconnue.
    if not compte.is_active:
        return None
    return compte


# --- Entreprise pour laquelle on travaille (accès consultant, finalisation point 3) ---

# Clé de session : l'id de l'entreprise choisie par un administrateur Mwene.
CLE_CONSULTANT = "consultant_entreprise"


def entreprise_courante():
    """L'entreprise dont le compte connecté voit et modifie les données, ou None.

    C'est LA fonction qui décide de l'entreprise : toutes les routes de l'Espace
    filtrent par elle.
    - compte client : TOUJOURS son entreprise. La session est ignorée : une clé
      CLE_CONSULTANT glissée dans sa session ne change rien (isolation inchangée) ;
    - administrateur Mwene : l'entreprise choisie (accès consultant), seulement
      si elle existe et est active. Sinon None, et le choix est oublié.
    """
    if not current_user.is_authenticated:
        return None
    if "entreprise_courante" in g:
        return g.entreprise_courante
    if not current_user.is_admin:
        entreprise = current_user.company
    else:
        entreprise = None
        identifiant = session.get(CLE_CONSULTANT)
        if isinstance(identifiant, int) and not isinstance(identifiant, bool):
            entreprise = db.session.get(Company, identifiant)
        if entreprise is None or not entreprise.active:
            entreprise = None
            session.pop(CLE_CONSULTANT, None)
    g.entreprise_courante = entreprise
    return entreprise


def mode_consultant():
    """Vrai si un administrateur Mwene travaille pour une entreprise cliente."""
    return current_user.is_authenticated and current_user.is_admin and entreprise_courante() is not None


def oublier_entreprise_courante():
    """À appeler après avoir changé CLE_CONSULTANT pendant une requête."""
    g.pop("entreprise_courante", None)


def admin_requis(vue):
    """Décorateur : page réservée aux administrateurs Mwene.

    - pas connecté -> redirection vers la page de connexion (comme @login_required) ;
    - connecté sans être administrateur -> erreur 403 (accès interdit).
    À placer au-dessus de chaque route d'administration.
    """

    @wraps(vue)
    @login_required
    def enveloppe(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return vue(*args, **kwargs)

    # Repère pour le menu : une route d'administration (rubrique « admin »).
    enveloppe.reservee_admin = True
    return enveloppe


def entreprise_requise(vue):
    """Décorateur : page réservée aux comptes d'une entreprise cliente (offres…).

    - pas connecté -> redirection vers la page de connexion ;
    - administrateur Mwene sans accès consultant (aucune entreprise choisie)
      -> 403, avec un texte qui explique que ces pages sont celles des entreprises.
    Les données affichées sont ensuite filtrées par entreprise_courante() :
    ce décorateur garantit que cette valeur n'est jamais vide.
    """

    @wraps(vue)
    @login_required
    def enveloppe(*args, **kwargs):
        if entreprise_courante() is None:
            return render_template(
                "espace/erreur.html",
                cle_titre="espace_forbidden_title",
                cle_texte="offres_company_only_text",
                endpoint_retour="espace.tableau_de_bord",
                cle_retour="espace_back_to_dashboard",
            ), 403
        return vue(*args, **kwargs)

    return enveloppe


# --- Flask-WTF : jeton CSRF obligatoire dans tous les formulaires POST ----------

csrf = CSRFProtect()

# --- Flask-Limiter : nombre de tentatives par adresse IP ------------------------

# Derrière un proxy (hébergement), get_remote_address verrait l'adresse du proxy :
# en production, ProxyFix (réglé par NOMBRE_DE_PROXYS, voir create_app) remplace
# cette adresse par celle du visiteur. Les compteurs sont gardés là où l'indique
# RATELIMIT_STORAGE_URI (en mémoire en développement, Redis en production).
limiter = Limiter(key_func=get_remote_address)

LIMITE_CONNEXION = "5 per minute"

# --- Vérification des identifiants -----------------------------------------------

# Empreinte d'un mot de passe que personne ne connaît. Elle sert à prendre
# le même temps de calcul quand l'e-mail n'existe pas (voir ci-dessous).
# Elle est calculée une fois par méthode de hachage (scrypt, ou la méthode rapide
# de TestConfig), pour coûter autant qu'une vraie vérification.
_EMPREINTES_FACTICES = {}


def _empreinte_factice():
    methode = methode_hachage()
    if methode not in _EMPREINTES_FACTICES:
        _EMPREINTES_FACTICES[methode] = generate_password_hash(
            "compte-inexistant-pour-egaliser-le-temps", method=methode
        )
    return _EMPREINTES_FACTICES[methode]


def verifier_identifiants(email, mot_de_passe):
    """Renvoie le compte si l'e-mail et le mot de passe sont bons, sinon None.

    Ne dit jamais si c'est l'e-mail ou le mot de passe qui est faux.
    Si l'e-mail est inconnu, on vérifie quand même une empreinte factice :
    sinon la réponse serait plus rapide, et un attaquant pourrait deviner
    quels e-mails ont un compte en mesurant le temps de réponse.
    """
    email = (email or "").strip().lower()
    mot_de_passe = mot_de_passe or ""
    compte = db.session.execute(db.select(User).filter_by(email=email)).scalar_one_or_none()
    if compte is None:
        check_password_hash(_empreinte_factice(), mot_de_passe)
        return None
    if not compte.check_password(mot_de_passe):
        return None
    # Compte désactivé : même réponse qu'un mauvais mot de passe (on ne révèle
    # pas son état), après le même calcul.
    return compte if compte.is_active else None


# --- Mot de passe oublié : lien de réinitialisation --------------------------------
# Le jeton du lien est SIGNÉ avec SECRET_KEY (itsdangerous) : impossible à fabriquer
# ou à modifier sans la clé. Il contient l'id du compte et une empreinte du mot de
# passe actuel : dès que le mot de passe change, l'empreinte ne correspond plus, et
# le lien ne sert plus (usage unique), sans rien enregistrer en base.

SEL_REINITIALISATION = "reinitialisation-mot-de-passe"
DUREE_LIEN_REINITIALISATION = 60 * 60  # secondes : 1 heure

LIMITE_MOT_DE_PASSE_OUBLIE = "5 per 15 minutes"  # par adresse IP
LIMITE_MOT_DE_PASSE_OUBLIE_PAR_EMAIL = "3 per hour"  # par e-mail visé
LIMITE_REINITIALISATION = "10 per hour"
LIMITE_CHANGEMENT_MOT_DE_PASSE = "5 per minute"


# Invitation d'un nouveau compte client : même principe, autre sel (un lien de
# réinitialisation ne sert pas d'invitation, et inversement), valable 72 heures.
# Le compte est créé avec un mot de passe aléatoire que personne ne connaît : dès
# que le titulaire choisit le sien, l'empreinte change et l'invitation ne sert plus.
SEL_INVITATION = "invitation-compte-client"
DUREE_INVITATION = 72 * 60 * 60  # secondes : 72 heures


def _signataire(sel=SEL_REINITIALISATION):
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=sel)


def _empreinte_du_mot_de_passe(compte):
    """Empreinte courte du hash actuel : elle change avec le mot de passe."""
    return hashlib.sha256((compte.password_hash or "").encode()).hexdigest()[:24]


def creer_jeton_reinitialisation(compte, sel=SEL_REINITIALISATION):
    return _signataire(sel).dumps({"id": compte.id, "e": _empreinte_du_mot_de_passe(compte)})


def creer_jeton_invitation(compte):
    return creer_jeton_reinitialisation(compte, SEL_INVITATION)


def compte_de_l_invitation(jeton):
    """Le compte d'une invitation valide (signée, de moins de 72 h, pas encore utilisée)."""
    return compte_du_jeton(jeton, SEL_INVITATION, DUREE_INVITATION)


def compte_du_jeton(jeton, sel=SEL_REINITIALISATION, duree=DUREE_LIEN_REINITIALISATION):
    """Le compte d'un jeton valide (signé, de moins d'une heure, jamais utilisé), sinon None."""
    try:
        donnees = _signataire(sel).loads(jeton, max_age=duree)
    except BadSignature:  # signature fausse, jeton abîmé ou expiré (SignatureExpired)
        return None
    if not isinstance(donnees, dict) or not isinstance(donnees.get("id"), int):
        return None
    compte = db.session.get(User, donnees["id"])
    if compte is None or not compte.is_active:
        return None
    if not hmac.compare_digest(str(donnees.get("e", "")), _empreinte_du_mot_de_passe(compte)):
        return None
    return compte
