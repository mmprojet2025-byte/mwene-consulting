"""Historique des actions : la seule façon d'y écrire est noter_action().

Une ligne dit qui (le compte réel connecté, même un administrateur Mwene),
quoi (un code d'ACTIONS_HISTORIQUE), quand, et sur quelle offre ou candidature.
Jamais de donnée personnelle : ni nom, ni e-mail, ni texte saisi.

La ligne est seulement AJOUTÉE à la session : elle est enregistrée par le commit
de l'action elle-même. Si l'action est annulée (rollback), la ligne disparaît avec.
"""

from datetime import datetime, timezone

from flask import has_request_context
from flask_login import current_user

from app.models import ActionLog, db

# Les actions qui repoussent la purge d'une candidature (Candidate.derniere_action_le,
# finalisation, point 8). Le téléchargement du CV et l'analyse n'en font pas partie :
# ce ne sont pas des actions sur la candidature.
ACTIONS_SUR_LA_CANDIDATURE = frozenset({"statut_change", "entretien_planifie", "entretien_annule", "courrier_envoye"})


def _compte_connecte():
    """Le compte qui agit, ou None (candidat, commande lancée par le système)."""
    if has_request_context() and current_user.is_authenticated:
        return current_user._get_current_object()
    return None


def noter_action(action, offre=None, candidat=None, detail=None, entreprise_id=None, par_le_systeme=False):
    """Ajoute une ligne à l'historique (sans commit).

    L'entreprise vient de l'offre (ou de l'offre du candidat), sinon d'entreprise_id.
    par_le_systeme=True : action automatique (fermeture à la date limite), jamais
    attribuée au compte qui consultait la page à ce moment-là.
    """
    if offre is None and candidat is not None:
        offre = candidat.offre
    ligne = ActionLog(action=action)  # l'action d'abord : le détail est vérifié selon elle
    ligne.detail = detail
    if offre is not None and offre.company_id is None:
        ligne.entreprise = offre.company  # offre (et entreprise) pas encore enregistrées
    else:
        ligne.company_id = offre.company_id if offre is not None else entreprise_id
    if ligne.company_id is None and ligne.entreprise is None:
        raise ValueError("Une ligne de l'historique appartient toujours à une entreprise.")
    ligne.compte = None if par_le_systeme else _compte_connecte()
    ligne.offre = offre
    ligne.candidat = candidat
    if candidat is not None and action in ACTIONS_SUR_LA_CANDIDATURE:
        # Même transaction que l'action : un rollback annule aussi cette date.
        candidat.derniere_action_le = datetime.now(timezone.utc)
    db.session.add(ligne)
    return ligne
