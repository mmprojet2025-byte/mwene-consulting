"""Conservation des candidatures : texte de consentement, suppression sûre, purge.

La durée de conservation est fixée PAR PAYS (Country.duree_conservation_mois), par
Mwene Consulting. Tant qu'elle n'est pas fixée, rien n'est supprimé automatiquement,
et le texte de consentement garde la mention provisoire « [… à compléter] ».
"""

from datetime import datetime, timezone

from app.cv import supprimer_cv
from app.historique import noter_action
from app.i18n import t
from app.models import ENTRETIEN_PREVU, Candidate, Company, Country, Interview, JobOffer, db


def texte_duree(mois, langue):
    """« 12 mois », « 1 mois »… dans la langue demandée ; mention provisoire si vide."""
    if not mois:
        return t("conservation_placeholder", langue)
    cle = "conservation_one_month" if mois == 1 else "conservation_months"
    return t(cle, langue).replace("{n}", str(mois))


def texte_consentement(pays, langue):
    """Texte de consentement avec la durée de conservation du pays de l'entreprise."""
    return t("candidature_consent_text", langue).replace(
        "{duree}", texte_duree(pays.duree_conservation_mois, langue)
    )


def supprimer_candidature(candidat, action="candidature_supprimee"):
    """Supprime une candidature ET le fichier de son CV (droit à l'effacement, purge).

    L'ordre compte : la suppression est d'abord envoyée à la base (flush) sans être
    validée ; puis le fichier est effacé ; puis on valide (commit). Si le fichier ne
    peut pas être effacé, la base est remise en l'état (rollback) et l'erreur est
    relancée : la candidature reste, et on pourra réessayer. On n'a donc jamais de
    CV sur le disque sans sa candidature.
    """
    nom_fichier = candidat.cv_fichier
    # La ligne de l'historique (supprimée, retirée par le candidat ou purgée) reste,
    # sans lien vers la candidature. Elle disparaît avec le rollback si l'effacement échoue.
    noter_action(action, offre=candidat.offre)
    db.session.delete(candidat)
    db.session.flush()
    try:
        supprimer_cv(nom_fichier)
    except Exception:
        db.session.rollback()
        raise
    db.session.commit()


def moins_des_mois(moment, mois):
    """La même date, « mois » mois plus tôt (le 31 devient le dernier jour du mois)."""
    annee, numero = divmod(moment.month - 1 - mois, 12)
    annee += moment.year
    numero += 1
    jours = [31, 29 if (annee % 4 == 0 and annee % 100 != 0) or annee % 400 == 0 else 28,
             31, 30, 31, 30, 31, 31, 30, 31, 30, 31][numero - 1]
    return moment.replace(year=annee, month=numero, day=min(moment.day, jours))


def candidatures_a_purger(maintenant=None):
    """Les candidatures sans action depuis plus que la durée de conservation de leur pays.

    La durée court à partir de la dernière action sur la candidature
    (Candidate.derniere_action_le : statut, entretien, courrier), sinon de sa date
    d'envoi (finalisation, point 8). Une seule exception : une candidature qui a un
    entretien prévu dans le futur n'est jamais purgée. Le statut ne protège pas :
    une candidature oubliée dans « Présélectionnées » serait sinon gardée pour
    toujours. Un pays sans durée fixée n'est jamais concerné.
    """
    maintenant = (maintenant or datetime.now(timezone.utc)).replace(tzinfo=None)
    derniere_date = db.func.coalesce(Candidate.derniere_action_le, Candidate.cree_le)
    entretien_a_venir = (
        db.select(Interview.id)
        .where(Interview.candidate_id == Candidate.id,
               Interview.statut == ENTRETIEN_PREVU,
               Interview.debut > maintenant)
        .exists()
    )
    resultat = []
    pays_avec_duree = db.session.execute(
        db.select(Country).where(Country.duree_conservation_mois.is_not(None))
    ).scalars().all()
    for pays in pays_avec_duree:
        limite = moins_des_mois(maintenant, pays.duree_conservation_mois)
        resultat += db.session.execute(
            db.select(Candidate)
            .join(Candidate.offre)
            .join(JobOffer.company)
            .where(Company.country_id == pays.id, derniere_date < limite, ~entretien_a_venir)
            .order_by(Candidate.id)
        ).scalars().all()
    return resultat


def purger(simulation=False, maintenant=None, journal=None):
    """Supprime les candidatures trop anciennes. Renvoie (supprimées, échecs).

    simulation=True : on compte seulement, rien n'est supprimé. Aucun nom ni
    e-mail n'est jamais affiché ou journalisé : seulement des nombres.
    """
    candidats = candidatures_a_purger(maintenant)
    if simulation:
        return len(candidats), 0
    supprimees = echecs = 0
    for candidat in candidats:
        try:
            supprimer_candidature(candidat, action="candidature_purgee")
            supprimees += 1
        except Exception as erreur:  # fichier impossible à effacer : on réessaiera
            echecs += 1
            if journal is not None:
                journal.warning("Purge : une candidature n'a pas pu être supprimée (%s).", type(erreur).__name__)
    return supprimees, echecs
