"""Suivi de sa candidature par le candidat, avec un lien secret (étape 9 de la v3).

/<lang>/suivi/<jeton> : pas de compte, pas de mot de passe. Le jeton secret est
la seule clé : il donne accès à UNE candidature, et la base n'en garde que
l'empreinte (app/suivi/jeton.py). Jeton faux, ou candidature supprimée (par
l'entreprise, la purge ou le candidat lui-même) : 404.

La page montre un statut SIMPLIFIÉ (STATUTS_POUR_LE_CANDIDAT), jamais le
libellé interne, les notes ni l'analyse de l'IA. Le candidat peut retirer sa
candidature : tout est supprimé (candidature, CV, analyse, entretiens,
historique des courriers), comme pour le droit à l'effacement.

Toutes les réponses : Cache-Control: no-store et Referrer-Policy: no-referrer
(le jeton est dans l'adresse), et noindex, nofollow.
"""

from flask import Blueprint, abort, redirect, render_template, url_for

from app.conservation import supprimer_candidature
from app.courriers import prochain_entretien
from app.i18n import brancher_langue
from app.models import Candidate, db
from app.notifications import destinataires_de_l_entreprise, notifier_retrait
from app.securite import limiter
from app.suivi.jeton import LONGUEUR_MAX_JETON_SUIVI, empreinte_jeton

suivi = Blueprint("suivi", __name__, url_prefix="/<lang>/suivi")
brancher_langue(suivi)

# Par adresse IP : le jeton ne se devine pas, mais on ne laisse pas un robot essayer.
LIMITE_SUIVI = "30 per hour"

# Statut interne -> statut montré au candidat (à valider par la propriétaire :
# voir docs/QUESTIONS-v3.md). « retenu » et « refuse » deviennent « terminee » :
# le candidat ne doit pas apprendre un refus par cette page avant le courrier.
STATUTS_POUR_LE_CANDIDAT = {
    "recu": "recue",
    "preselectionne": "en_cours",
    "entretien": "en_cours",
    "retenu": "terminee",
    "refuse": "terminee",
}


@suivi.after_request
def _sans_cache_ni_referer(reponse):
    reponse.headers["Cache-Control"] = "no-store"
    reponse.headers["Referrer-Policy"] = "no-referrer"
    return reponse


def _candidature_du_jeton_ou_404(jeton):
    if not jeton or len(jeton) > LONGUEUR_MAX_JETON_SUIVI:
        abort(404)
    candidat = db.session.execute(
        db.select(Candidate).filter_by(suivi_empreinte=empreinte_jeton(jeton))
    ).scalar_one_or_none()
    if candidat is None:
        abort(404)
    return candidat


@suivi.route("/<jeton>")
@limiter.limit(LIMITE_SUIVI)
def voir(jeton):
    candidat = _candidature_du_jeton_ou_404(jeton)
    entreprise = candidat.offre.company
    entretien = prochain_entretien(candidat)
    return render_template(
        "suivi/candidature.html",
        candidat=candidat,
        jeton=jeton,
        statut_candidat=STATUTS_POUR_LE_CANDIDAT[candidat.statut],
        entretien=entretien,
        # Dates affichées dans le fuseau de l'entreprise (le candidat n'a pas de compte).
        fuseau=entreprise.fuseau_horaire,
    )


@suivi.route("/<jeton>/retirer", methods=["POST"])  # POST + jeton CSRF
@limiter.limit(LIMITE_SUIVI)
def retirer(jeton):
    """Le candidat retire sa candidature : tout est supprimé, CV compris."""
    candidat = _candidature_du_jeton_ou_404(jeton)
    # Lus avant la suppression ; l'alerte part après, seulement si elle a réussi.
    titre_offre = candidat.offre.titre
    destinataires = destinataires_de_l_entreprise(candidat.offre.company)
    supprimer_candidature(candidat, action="candidature_retiree")
    notifier_retrait(titre_offre, destinataires)
    return redirect(url_for("suivi.retiree"))


@suivi.route("/retiree")
def retiree():
    return render_template("suivi/retiree.html")
