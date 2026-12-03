"""Tests des fuseaux horaires (étape 4.2 de la v3)."""

import re
from datetime import datetime, timezone

import pytest

from app.fuseaux import HeureInvalide, fuseau_valide, heure_locale, locale_vers_utc
from app.models import Candidate, Company, Country, JobOffer, User, ajouter_pays_initiaux, db

MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


@pytest.mark.parametrize("nom", ["Africa/Luanda", "Europe/Lisbon", "UTC", "America/Sao_Paulo"])
def test_fuseaux_valides(nom):
    assert fuseau_valide(nom)


@pytest.mark.parametrize("nom", ["", "Luanda", "Africa/Luanda ", "../../etc/passwd", "/etc/localtime", None, 3])
def test_fuseaux_invalides(nom):
    assert not fuseau_valide(nom)


def test_luanda_utc_plus_1():
    utc = datetime(2027, 3, 1, 13, 0)  # tel que lu dans la base : sans fuseau, en UTC
    local = heure_locale(utc, "Africa/Luanda")
    assert (local.hour, local.minute) == (14, 0)


def test_heure_d_ete_lisbonne():
    hiver = heure_locale(datetime(2027, 1, 15, 12, 0), "Europe/Lisbon")
    ete = heure_locale(datetime(2027, 7, 15, 12, 0), "Europe/Lisbon")
    assert hiver.hour == 12
    assert ete.hour == 13


def test_fuseau_inconnu_donne_utc():
    assert heure_locale(datetime(2027, 1, 1, 12, 0), "Pas/Un_Fuseau").hour == 12


def test_locale_vers_utc_luanda():
    utc = locale_vers_utc(datetime(2027, 3, 1, 14, 0), "Africa/Luanda")
    assert utc == datetime(2027, 3, 1, 13, 0, tzinfo=timezone.utc)


def test_heure_inexistante_refusee():
    """Le 28 mars 2027 à Lisbonne, on passe de 1:00 à 2:00 : 1:30 n'existe pas."""
    with pytest.raises(HeureInvalide) as erreur:
        locale_vers_utc(datetime(2027, 3, 28, 1, 30), "Europe/Lisbon")
    assert erreur.value.cle == "fuseau_error_nonexistent_time"


def test_heure_ambigue_refusee():
    """Le 31 octobre 2027 à Lisbonne, 1:30 existe deux fois (retour de 2:00 à 1:00)."""
    with pytest.raises(HeureInvalide) as erreur:
        locale_vers_utc(datetime(2027, 10, 31, 1, 30), "Europe/Lisbon")
    assert erreur.value.cle == "fuseau_error_ambiguous_time"


# --- Affichage dans l'Espace Recrutement ----------------------------------------------------


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Client", country=angola, fuseau_horaire="Africa/Luanda")
        rh = User(email="rh@client.test", company=entreprise)
        rh.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Offre", description="D", langue="pt", devise="AOA",
                         cree_le=datetime(2027, 3, 1, 23, 30))
        candidat = Candidate(offre=offre, nom="Ana", email="ana@exemple.test", cv_fichier="a" * 32 + ".pdf",
                             consentement_le=datetime(2027, 3, 1, 23, 30), consentement_version="2",
                             consentement_langue="pt", cree_le=datetime(2027, 3, 1, 23, 30))
        db.session.add_all([entreprise, rh, offre, candidat])
        db.session.commit()
        return {"offre": offre.id, "candidat": candidat.id}


def se_connecter(client):
    adresse = "/pt/espace/connexion"
    html = client.get(adresse).get_data(as_text=True)
    jeton = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)
    client.post(adresse, data={"email": "rh@client.test", "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton})


def test_dates_affichees_dans_le_fuseau_de_l_entreprise(client, donnees):
    """23:30 UTC le 1er mars = 00:30 le 2 mars à Luanda."""
    se_connecter(client)
    offre = client.get(f"/pt/espace/offres/{donnees['offre']}").get_data(as_text=True)
    assert "2027-03-02" in offre
    fiche = client.get(f"/pt/espace/candidats/{donnees['candidat']}").get_data(as_text=True)
    assert "2027-03-02 00:30 (Africa/Luanda)" in fiche
    assert "(UTC)" not in fiche
