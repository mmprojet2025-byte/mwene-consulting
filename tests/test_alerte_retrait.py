"""Alerte à l'entreprise quand un candidat retire sa candidature (finalisation, point 6).

Un e-mail à chaque compte ACTIF de l'entreprise, dans sa langue, avec le titre de
l'offre seulement : ni le nom, ni l'e-mail du candidat, ni lien.
"""

import re
from datetime import datetime, timezone

import pytest

from app import conservation
from app.cv import enregistrer_cv
from app.i18n import t
from app.models import (
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)
from app.notifications import remplir_modele
from app.suivi.jeton import empreinte_jeton

JETON = "jeton-de-suivi-de-test"
NOM_PIEGE = "Zélie {offre} Secret"
EMAIL_CANDIDAT = "zelie.secret@exemple.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


@pytest.fixture
def donnees(app):
    """A : deux comptes actifs (portugais et anglais) et un compte désactivé ; B : un
    compte. Une offre de A et une candidature avec un lien de suivi connu."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        a = Company(nom="Kianda Lda", country=angola)
        b = Company(nom="Entreprise B", country=angola)
        comptes = [
            User(email="rh.pt@a.test", company=a, langue="pt"),
            User(email="rh.en@a.test", company=a, langue="en"),
            User(email="ancien@a.test", company=a, actif=False),
            User(email="rh@b.test", company=b),
        ]
        for compte in comptes:
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=a, titre="Contabilista sénior", description="D", langue="pt", devise="AOA")
        candidat = Candidate(
            offre=offre, nom=NOM_PIEGE, email=EMAIL_CANDIDAT, cv_fichier=enregistrer_cv(b"%PDF-1.4 cv"),
            consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
            consentement_langue="fr", suivi_empreinte=empreinte_jeton(JETON),
        )
        db.session.add_all([a, b, *comptes, offre, candidat])
        db.session.commit()
        return {"candidat": candidat.id}


def retirer(client, jeton=JETON):
    adresse = f"/fr/suivi/{jeton}"
    page = client.get("/fr/espace/connexion").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)
    return client.post(f"{adresse}/retirer", data={"csrf_token": csrf})


def test_un_email_par_compte_actif_dans_sa_langue(client, donnees, courriels):
    reponse = retirer(client)
    assert reponse.status_code == 302
    assert sorted(m["To"] for m in courriels) == ["rh.en@a.test", "rh.pt@a.test"]
    for message in courriels:
        langue = "pt" if message["To"] == "rh.pt@a.test" else "en"
        valeurs = {"offre": "Contabilista sénior"}
        assert message["Subject"] == remplir_modele(t("email_retrait_subject", langue), valeurs)
        assert message.get_content().strip() == remplir_modele(t("email_retrait_body", langue), valeurs).strip()


def test_ni_nom_ni_email_ni_lien(client, donnees, courriels):
    retirer(client)
    assert courriels
    for message in courriels:
        contenu = message["Subject"] + message.get_content()
        assert "Zélie" not in contenu and "Secret" not in contenu and EMAIL_CANDIDAT not in contenu
        assert "http" not in contenu and "/suivi/" not in contenu


def test_aucun_email_a_une_autre_entreprise_ni_a_un_compte_inactif(client, donnees, courriels):
    retirer(client)
    destinataires = {m["To"] for m in courriels}
    assert "rh@b.test" not in destinataires and "ancien@a.test" not in destinataires


@pytest.mark.parametrize("langue", ["pt", "fr", "en"])
def test_textes_dans_les_3_langues(langue):
    sujet = t("email_retrait_subject", langue)
    corps = t("email_retrait_body", langue)
    assert "{offre}" in sujet and "{offre}" in corps
    assert "{nom}" not in corps and "{lien}" not in corps


def test_faux_jeton_aucun_email(client, donnees, courriels):
    assert retirer(client, "faux-jeton").status_code == 404
    assert courriels == []


def test_echec_de_la_suppression_aucun_email(app, client, donnees, courriels, monkeypatch):
    """Le CV ne peut pas être effacé : la candidature reste, et l'entreprise n'est pas prévenue."""
    def echec(nom):
        raise OSError("disque en lecture seule")

    monkeypatch.setattr(conservation, "supprimer_cv", echec)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert retirer(client).status_code == 500
    assert courriels == []
    with app.app_context():
        assert db.session.get(Candidate, donnees["candidat"]) is not None


def test_retrait_deja_fait_aucun_second_email(client, donnees, courriels):
    retirer(client)
    nombre = len(courriels)
    assert retirer(client).status_code == 404
    assert len(courriels) == nombre
