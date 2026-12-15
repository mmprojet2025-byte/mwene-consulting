"""Courriers types envoyés à un candidat : convocation et refus (étape 8 de la v3).

Les modèles sont dans les traductions (clés courrier_<type>_subject et
courrier_<type>_body), dans les 3 langues. preparer_courrier() les remplit avec
une liste FERMÉE de valeurs (remplir_modele, une seule passe) : un nom de
candidat contenant « {entreprise} » ou « {0.__class__} » reste tel quel.

Le texte est toujours relu (et modifiable) par une personne avant l'envoi.
Envoyer un courrier ne change jamais le statut du candidat.
"""

from app.fuseaux import date_en_toutes_lettres, heure_locale, maintenant_utc, nom_lisible_du_fuseau
from app.i18n import t
from app.models import TYPES_COURRIER
from app.notifications import remplir_modele

LONGUEUR_MAX_SUJET_COURRIER = 200
LONGUEUR_MAX_TEXTE_COURRIER = 5000


class SansEntretienPrevu(Exception):
    """Une convocation demande un entretien prévu, dans le futur."""


def prochain_entretien(candidat):
    """Le prochain entretien prévu (non annulé, dans le futur), ou None."""
    maintenant = maintenant_utc().replace(tzinfo=None)
    futurs = [e for e in candidat.entretiens if e.est_prevu and e.debut > maintenant]
    return min(futurs, key=lambda e: e.debut) if futurs else None


def valeurs_du_courrier(type_courrier, candidat, langue):
    offre = candidat.offre
    entreprise = offre.company
    valeurs = {"nom": candidat.nom, "offre": offre.titre, "entreprise": entreprise.nom}
    if type_courrier == "convocation":
        entretien = prochain_entretien(candidat)
        if entretien is None:
            raise SansEntretienPrevu()
        local = heure_locale(entretien.debut, entreprise.fuseau_horaire)
        valeurs.update({
            "date": date_en_toutes_lettres(local, langue),  # comme dans l'Espace, avec l'année
            "heure": local.strftime("%H:%M"),
            "fuseau": nom_lisible_du_fuseau(entreprise.fuseau_horaire, langue),
            "duree": str(entretien.duree_minutes),
            "mode": t(f"entretien_mode_{entretien.mode}", langue),
            "lieu": entretien.lieu_ou_lien or "-",
        })
    return valeurs


def preparer_courrier(type_courrier, candidat, langue):
    """Renvoie (sujet, texte) pré-remplis. Lève SansEntretienPrevu pour une
    convocation sans entretien prévu."""
    if type_courrier not in TYPES_COURRIER:
        raise ValueError(type_courrier)
    valeurs = valeurs_du_courrier(type_courrier, candidat, langue)
    sujet = remplir_modele(t(f"courrier_{type_courrier}_subject", langue), valeurs)
    texte = remplir_modele(t(f"courrier_{type_courrier}_body", langue), valeurs)
    return sujet, texte
