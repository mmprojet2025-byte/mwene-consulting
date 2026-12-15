"""E-mails automatiques envoyés après une candidature (étape 6 de la v3).

- Confirmation au candidat, dans la langue de la page où il a postulé
  (consentement_langue). Elle ne contient AUCUN texte saisi par le visiteur
  (ni son nom) : n'importe qui peut taper n'importe quelle adresse dans le
  formulaire, et le site ne doit pas servir à envoyer un message choisi par un
  inconnu (relais de spam). Seuls le titre de l'offre et le nom de l'entreprise
  (écrits par l'entreprise) y figurent.
- Alerte à chaque compte actif de l'entreprise, dans la langue du compte
  (User.langue_emails), avec un lien vers la liste des candidats. Sans le CV,
  ni le nom, ni l'e-mail du candidat : il faut se connecter pour les voir.

Les textes viennent des traductions (clés email_*). Les valeurs sont placées
par remplir_modele(), en une seule passe : un titre d'offre contenant
« {lien} » reste tel quel.
"""

import re

from flask import url_for

from app.courriel import envoyer_email
from app.fuseaux import date_en_toutes_lettres, heure_locale, nom_lisible_du_fuseau
from app.i18n import t


def remplir_modele(modele, valeurs):
    """Remplace {cle} par valeurs[cle], pour les seules clés données, en une seule
    passe (jamais str.format : un texte saisi ne peut ni lire d'attribut, ni faire
    remplacer un autre marqueur). Un marqueur inconnu reste tel quel."""
    if not valeurs:
        return modele
    motif = re.compile(r"\{(" + "|".join(re.escape(cle) for cle in valeurs) + r")\}")
    return motif.sub(lambda trouve: str(valeurs[trouve.group(1)]), modele)


def _courriel(destinataire, cle, langue, valeurs):
    envoyer_email(
        destinataire,
        remplir_modele(t(f"{cle}_subject", langue), valeurs),
        remplir_modele(t(f"{cle}_body", langue), valeurs),
        en_arriere_plan=True,
    )


def notifier_candidature(candidat, lien_suivi):
    """À appeler après le commit de la candidature. Ne lève jamais d'erreur
    d'envoi (voir envoyer_email) : la candidature reste enregistrée.
    lien_suivi : lien secret de suivi (étape 9), envoyé au seul candidat."""
    offre = candidat.offre
    entreprise = offre.company
    _courriel(candidat.email, "email_confirmation", candidat.consentement_langue,
              {"offre": offre.titre, "entreprise": entreprise.nom, "lien": lien_suivi})

    for compte in entreprise.users:
        if not compte.is_active:
            continue
        langue = compte.langue_emails
        lien = url_for("espace.candidats", lang=langue, id_offre=offre.id, _external=True)
        _courriel(compte.email, "email_alerte", langue, {"offre": offre.titre, "lien": lien})


def destinataires_de_l_entreprise(entreprise):
    """(e-mail, langue) de chaque compte ACTIF de l'entreprise."""
    return [(compte.email, compte.langue_emails) for compte in entreprise.users if compte.is_active]


def notifier_retrait(titre_offre, destinataires):
    """Le candidat a retiré sa candidature (finalisation, point 6) : alerte à chaque
    compte actif de l'entreprise, avec le titre de l'offre SEULEMENT. Ni le nom, ni
    l'e-mail du candidat, ni lien : la candidature n'existe plus.

    titre_offre et destinataires (destinataires_de_l_entreprise()) sont lus AVANT la
    suppression ; la fonction est appelée APRÈS (aucun e-mail si elle échoue)."""
    for adresse, langue in destinataires:
        _courriel(adresse, "email_retrait", langue, {"offre": titre_offre})


def notifier_entretien(entretien, annule=False):
    """E-mail au candidat (dans sa langue) : entretien planifié, ou annulé.
    Date et heure dans le fuseau de l'entreprise, avec le nom du fuseau."""
    candidat = entretien.candidat
    offre = candidat.offre
    entreprise = offre.company
    langue = candidat.consentement_langue
    local = heure_locale(entretien.debut, entreprise.fuseau_horaire)
    valeurs = {
        "offre": offre.titre,
        "entreprise": entreprise.nom,
        "date": date_en_toutes_lettres(local, langue),  # comme dans l'Espace, avec l'année
        "heure": local.strftime("%H:%M"),
        "fuseau": nom_lisible_du_fuseau(entreprise.fuseau_horaire, langue),
        "duree": str(entretien.duree_minutes),
        "mode": t(f"entretien_mode_{entretien.mode}", langue),
        "lieu": entretien.lieu_ou_lien or "-",
    }
    _courriel(candidat.email, "email_entretien_annule" if annule else "email_entretien", langue, valeurs)
