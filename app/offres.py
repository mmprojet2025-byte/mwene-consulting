"""Date limite des offres : fermeture automatique (finalisation de la v3, point 4).

La date limite est le DERNIER jour pour postuler, inclus, dans le fuseau de
l'entreprise. Le lendemain (à minuit, heure de l'entreprise), l'offre est fermée :
plus de candidature. La fermeture est faite :
- avant d'afficher la page publique ou de recevoir une candidature ;
- avant chaque page de l'Espace de l'entreprise ;
- par la commande « flask --app app fermer-offres-expirees » (tâche quotidienne).
Chaque fermeture est notée dans l'historique, avec « Automatique » comme auteur.
"""

from app.fuseaux import heure_locale, maintenant_utc
from app.historique import noter_action
from app.models import OFFRE_FERMEE, OFFRE_OUVERTE, JobOffer, db


def aujourd_hui(fuseau, maintenant=None):
    """La date du jour dans le fuseau donné."""
    return heure_locale(maintenant or maintenant_utc(), fuseau).date()


def date_limite_depassee(offre, maintenant=None):
    return offre.date_limite is not None and aujourd_hui(offre.company.fuseau_horaire, maintenant) > offre.date_limite


def _fermer(offre):
    offre.statut = OFFRE_FERMEE
    noter_action("offre_fermee_auto", offre=offre, par_le_systeme=True)


def fermer_si_expiree(offre, maintenant=None):
    """Ferme une offre ouverte dont la date limite est passée. Renvoie True si fermée."""
    if offre.est_ouverte and date_limite_depassee(offre, maintenant):
        _fermer(offre)
        db.session.commit()
        return True
    return False


def fermer_offres_expirees(entreprise_id=None, maintenant=None):
    """Ferme toutes les offres ouvertes dont la date limite est passée (d'une seule
    entreprise si entreprise_id est donné). Renvoie le nombre d'offres fermées."""
    maintenant = maintenant or maintenant_utc()
    # Pré-filtre : nulle part sur Terre on n'a plus d'un jour d'avance sur l'UTC,
    # donc une offre dont la date limite est après la date UTC n'est jamais dépassée.
    requete = db.select(JobOffer).where(
        JobOffer.statut == OFFRE_OUVERTE,
        JobOffer.date_limite.is_not(None),
        JobOffer.date_limite <= maintenant.date(),
    )
    if entreprise_id is not None:
        requete = requete.where(JobOffer.company_id == entreprise_id)
    fermees = 0
    for offre in db.session.execute(requete).scalars().all():
        if date_limite_depassee(offre, maintenant):
            _fermer(offre)
            fermees += 1
    if fermees:
        db.session.commit()
    return fermees
