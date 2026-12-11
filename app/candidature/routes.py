"""Page publique d'une offre et formulaire de candidature.

Ces pages sont ouvertes à tous, sans connexion : un candidat reçoit le lien
de l'offre (/<lang>/offres/<identifiant_public>) et envoie son CV.
L'adresse utilise l'identifiant public aléatoire de l'offre, jamais son id
numérique, qu'on pourrait deviner.
"""

from datetime import datetime, timezone

from flask import Blueprint, abort, g, redirect, make_response, render_template, request, session, url_for

from app.conservation import texte_consentement
from app.cv import TAILLE_MAX_CV_MO, enregistrer_cv, lire_cv, supprimer_cv
from app.historique import noter_action
from app.offres import fermer_si_expiree
from app.i18n import brancher_langue
from app.notifications import notifier_candidature
from app.suivi.jeton import nouveau_jeton_suivi
from app.models import (
    LONGUEUR_MAX_EMAIL,
    LONGUEUR_MAX_NOM_CANDIDAT,
    MOTIF_EMAIL,
    VERSION_CONSENTEMENT,
    Candidate,
    JobOffer,
    db,
)
from app.securite import limiter

candidature = Blueprint("candidature", __name__, url_prefix="/<lang>/offres")
brancher_langue(candidature)

# Chaque envoi peut écrire jusqu'à 5 Mo sur le disque : on limite le nombre
# d'envois par adresse IP, pour qu'un robot ne puisse pas remplir le disque.
LIMITE_CANDIDATURE = "10 per hour"


def _offre_publique_ou_404(identifiant):
    offre = db.session.execute(
        db.select(JobOffer).filter_by(identifiant_public=identifiant)
    ).scalar_one_or_none()
    # Entreprise désactivée par Mwene : ses offres n'existent plus pour le public.
    if offre is None or not offre.company.active:
        abort(404)
    # Date limite passée : l'offre est fermée maintenant (plus de candidature).
    fermer_si_expiree(offre)
    return offre


def _afficher(offre, saisie=None, erreurs=(), statut=200):
    return render_template(
        "candidature/offre.html",
        offre=offre,
        texte_consentement=texte_consentement(offre.company.country, g.lang),
        saisie=saisie or {},
        erreurs=erreurs,
        taille_max_mo=TAILLE_MAX_CV_MO,
        longueur_max_nom=LONGUEUR_MAX_NOM_CANDIDAT,
        longueur_max_email=LONGUEUR_MAX_EMAIL,
    ), statut


@candidature.route("/<identifiant>", methods=["GET", "POST"])
@limiter.limit(LIMITE_CANDIDATURE, methods=["POST"])  # seuls les envois comptent
def voir_offre(identifiant):
    offre = _offre_publique_ou_404(identifiant)
    if request.method == "GET":
        return _afficher(offre)

    # Offre fermée : rien n'est lu ni enregistré. 410 = « n'existe plus ».
    if not offre.est_ouverte:
        return _afficher(offre, statut=410)

    # Honeypot : champ caché qu'un humain ne remplit pas. S'il est rempli, c'est
    # un robot : on fait comme si tout s'était bien passé, sans rien enregistrer.
    if request.form.get("website"):
        return redirect(url_for("candidature.merci", identifiant=identifiant))

    nom = request.form.get("nom", "").strip()
    email = request.form.get("email", "").strip().lower()

    erreurs = []
    if not nom:
        erreurs.append("candidature_error_name")
    elif len(nom) > LONGUEUR_MAX_NOM_CANDIDAT:
        erreurs.append("candidature_error_name_long")
    if len(email) > LONGUEUR_MAX_EMAIL or not MOTIF_EMAIL.fullmatch(email):
        erreurs.append("candidature_error_email")
    # Case de consentement : obligatoire, aucune candidature sans elle.
    if request.form.get("consentement") != "oui":
        erreurs.append("candidature_error_consent")
    contenu, erreur_cv = lire_cv(request.files.get("cv"))
    if erreur_cv:
        erreurs.append(erreur_cv)

    if erreurs:
        # Rien n'est écrit, ni fichier ni ligne en base. Le nom et l'e-mail sont
        # gardés ; le CV doit être choisi à nouveau, et la case recochée.
        return _afficher(offre, saisie={"nom": nom, "email": email}, erreurs=erreurs, statut=400)

    nom_fichier = enregistrer_cv(contenu)
    # Lien de suivi : seule l'empreinte du jeton est enregistrée.
    jeton_suivi, empreinte_suivi = nouveau_jeton_suivi()
    try:
        candidat = Candidate(
            offre=offre,
            nom=nom,
            email=email,
            cv_fichier=nom_fichier,
            consentement_le=datetime.now(timezone.utc),
            consentement_version=VERSION_CONSENTEMENT,
            consentement_langue=g.lang,
            # Durée annoncée dans le texte accepté (vide si pas encore fixée).
            consentement_conservation_mois=offre.company.country.duree_conservation_mois,
            suivi_empreinte=empreinte_suivi,
        )
        db.session.add(candidat)
        noter_action("candidature_recue", candidat=candidat)  # auteur : aucun compte (le candidat)
        db.session.commit()
    except Exception:
        # Si la base refuse l'enregistrement, on ne laisse pas un CV orphelin sur le disque.
        db.session.rollback()
        supprimer_cv(nom_fichier)
        raise

    # E-mails (confirmation au candidat, alerte à l'entreprise) : après le commit,
    # en arrière-plan, et un échec d'envoi n'annule jamais la candidature.
    lien_suivi = url_for("suivi.voir", lang=g.lang, jeton=jeton_suivi, _external=True)
    notifier_candidature(candidat, lien_suivi)
    # Montré une seule fois sur la page « merci » (puis retiré de la session).
    session["lien_suivi"] = lien_suivi

    # Redirection après POST : un rafraîchissement de la page ne renvoie pas le CV.
    return redirect(url_for("candidature.merci", identifiant=offre.identifiant_public))


@candidature.route("/<identifiant>/merci")
def merci(identifiant):
    offre = _offre_publique_ou_404(identifiant)
    reponse = make_response(render_template("candidature/merci.html", offre=offre, lien_suivi=session.pop("lien_suivi", None)))
    # Le lien de suivi est secret : la page n'est ni gardée en cache, ni citée ailleurs.
    reponse.headers["Cache-Control"] = "no-store"
    reponse.headers["Referrer-Policy"] = "no-referrer"
    return reponse
