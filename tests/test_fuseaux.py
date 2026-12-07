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
    assert "2 de março" in fiche and ", 00:30 (hora de Luanda)" in fiche
    assert "(UTC)" not in fiche and "(Africa/Luanda)" not in fiche


# --- Dates lisibles : « lundi 7 décembre, 14:41 (heure de Luanda) » ----------------------


LUNDI = datetime(2026, 12, 7, 13, 41)   # UTC : 14:41 à Luanda, un lundi


def annee_si_autre(annee, separateur=" "):
    return "" if datetime.now(timezone.utc).year == annee else f"{separateur}{annee}"


@pytest.mark.parametrize("lang, attendu", [
    ("fr", "lundi 7 décembre{a}, 14:41 (heure de Luanda)"),
    ("pt", "segunda-feira, 7 de dezembro{a_pt}, 14:41 (hora de Luanda)"),
    ("en", "Monday 7 December{a}, 14:41 (Luanda time)"),
])
def test_date_heure_lisible_dans_les_3_langues(app, lang, attendu):
    attendu = attendu.format(a=annee_si_autre(2026), a_pt=annee_si_autre(2026, " de "))
    with app.test_request_context(f"/{lang}/"):
        from flask import g, render_template_string
        g.lang = lang
        rendu = render_template_string("{{ moment | date_heure('Africa/Luanda') }}", moment=LUNDI)
    assert rendu == attendu


@pytest.mark.parametrize("fuseau, lang, nom", [
    ("Europe/Lisbon", "fr", "heure de Lisbonne"), ("Europe/Lisbon", "pt", "hora de Lisboa"),
    ("Europe/Brussels", "fr", "heure de Bruxelles"), ("Europe/Brussels", "en", "Brussels time"),
    ("Europe/Paris", "pt", "hora de Paris"), ("America/Sao_Paulo", "fr", "heure de Sao Paulo"),
    ("UTC", "fr", "UTC"),
])
def test_nom_lisible_du_fuseau(app, fuseau, lang, nom):
    with app.test_request_context(f"/{lang}/"):
        from flask import g, render_template_string
        g.lang = lang
        assert render_template_string("{{ nom_fuseau(f) }}", f=fuseau) == nom


def test_annee_affichee_seulement_pour_une_autre_annee(app):
    maintenant = datetime.now(timezone.utc).replace(tzinfo=None)
    autre = maintenant.replace(year=maintenant.year - 3, month=6, day=15)
    with app.test_request_context("/fr/"):
        from flask import g, render_template_string
        g.lang = "fr"
        rendu = render_template_string("{{ a | date_texte('date_format_long', 'UTC') }}|{{ b | date_texte('date_format_short', 'UTC') }}",
                                       a=maintenant, b=autre)
    cette_annee, ancienne = rendu.split("|")
    assert str(maintenant.year) not in cette_annee
    assert ancienne == f"15 juin {maintenant.year - 3}"


def test_plus_de_date_brute_dans_les_pages():
    """Les dates visibles passent par date_texte / date_heure (le format brut ne
    reste que dans les attributs datetime=… destinés aux machines)."""
    from pathlib import Path

    racine = Path(__file__).resolve().parent.parent / "app/templates"
    for gabarit in racine.rglob("*.html"):
        texte = gabarit.read_text(encoding="utf-8")
        assert "strftime" not in texte, gabarit
        assert "({{ fuseau_affiche() }})" not in texte and "({{ fuseau }})" not in texte, gabarit
        sans_attributs = re.sub(r'datetime="[^"]*"', "", texte)
        assert "heure_locale(" not in sans_attributs.replace("heure_locale('%d')", "").replace("heure_locale('%H:%M')", ""), gabarit
