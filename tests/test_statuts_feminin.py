"""Statuts accordés avec « candidature », au féminin (finalisation de la v3, point 5).

Badges : Reçue, Présélectionnée, En entretien, Retenue, Refusée ; colonnes au pluriel
féminin. Même chose en portugais. Seules les traductions changent : les codes en
base (recu, preselectionne…) restent les mêmes.
"""

import re
from datetime import datetime, timezone

import pytest

from app.cv import enregistrer_cv
from app.models import (
    STATUTS_CANDIDAT,
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)

RH = "rh@entreprise.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice

BADGES = {
    "fr": ["Reçue", "Présélectionnée", "En entretien", "Retenue", "Refusée"],
    "pt": ["Recebida", "Pré-selecionada", "Em entrevista", "Selecionada", "Recusada"],
    "en": ["Received", "Shortlisted", "Interviewing", "Hired", "Rejected"],
}
COLONNES = {
    "fr": ["Reçues", "Présélectionnées", "En entretien", "Retenues", "Refusées"],
    "pt": ["Recebidas", "Pré-selecionadas", "Em entrevista", "Selecionadas", "Recusadas"],
    "en": ["Received", "Shortlisted", "Interviewing", "Hired", "Rejected"],
}


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola)
        compte = User(email=RH, company=entreprise)
        compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")
        candidat = Candidate(
            offre=offre, nom="Ana", email="ana@exemple.test", cv_fichier=enregistrer_cv(b"%PDF-1.4 cv"),
            consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
            consentement_langue="pt", statut="preselectionne",
        )
        db.session.add_all([entreprise, compte, offre, candidat])
        db.session.commit()
        return {"offre": offre.id, "candidat": candidat.id}


def se_connecter(client):
    adresse = "/pt/espace/connexion"
    html = client.get(adresse).get_data(as_text=True)
    jeton = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)
    client.post(adresse, data={"email": RH, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton})


@pytest.mark.parametrize("lang", ["fr", "pt", "en"])
def test_titres_des_colonnes(client, donnees, lang):
    se_connecter(client)
    html = client.get(f"/{lang}/espace/offres/{donnees['offre']}/candidats").get_data(as_text=True)
    titres = re.findall(r'class="colonne-statut__titre"[^>]*><span><span aria-hidden="true"[^>]*>[^<]*</span> ([^<]+)</span>', html)
    assert titres == COLONNES[lang]


@pytest.mark.parametrize("lang", ["fr", "pt", "en"])
def test_badge_et_choix_du_statut_sur_la_fiche(client, donnees, lang):
    se_connecter(client)
    html = client.get(f"/{lang}/espace/candidats/{donnees['candidat']}").get_data(as_text=True)
    options = re.findall(r'<option value="(\w+)"(?: selected="")?>([^<]+)</option>', html)
    assert [texte for code, texte in options if code in STATUTS_CANDIDAT] == BADGES[lang]
    assert f"{BADGES[lang][1]}</span>" in html  # badge « Présélectionnée »


def test_aucun_libelle_au_masculin():
    from app.i18n import TRADUCTIONS

    for langue, mots in (("fr", ["Présélectionné\"", "Retenu\"", "Refusé\"", "Présélectionnés", "Retenus", "Refusés"]),
                         ("pt", ["Pré-selecionado", "Selecionado\"", "Recusado", "Selecionados", "Recusados"])):
        libelles = [f'{valeur}"' for cle, valeur in TRADUCTIONS[langue].items()
                    if cle.startswith(("candidats_status_", "candidats_column_"))]
        for mot in mots:
            assert not any(mot in libelle for libelle in libelles), (langue, mot)
