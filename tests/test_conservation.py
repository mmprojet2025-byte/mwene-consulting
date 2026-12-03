"""Tests de la durée de conservation des CV par pays et de la purge (étape 4.3 de la v3)."""

import io
import os
import re
from datetime import datetime, timedelta, timezone

import pytest
from markupsafe import escape

from app import conservation
from app.conservation import moins_des_mois, purger, texte_consentement, texte_duree
from app.cv import chemin_cv, enregistrer_cv
from app.i18n import LANGUES, t
from app.models import (
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    CvAnalysis,
    JobOffer,
    ajouter_pays_initiaux,
    db,
)

# Dates relatives à aujourd'hui : la commande « purger-cv » utilise la vraie date.
MAINTENANT = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


@pytest.fixture
def donnees(app):
    """Angola (12 mois de conservation ou non, selon le test) et le Portugal (sans
    durée) ; une offre par pays ; des candidatures anciennes et récentes."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        portugal = db.session.execute(db.select(Country).filter_by(code="PT")).scalar_one()  # pays initial, sans durée
        a = Company(nom="A", country=angola)
        p = Company(nom="P", country=portugal)
        offre_a = JobOffer(company=a, titre="Offre A", description="D", langue="pt", devise="AOA")
        offre_p = JobOffer(company=p, titre="Offre P", description="D", langue="pt", devise="EUR")

        def candidat(offre, nom, age_en_jours):
            date = MAINTENANT - timedelta(days=age_en_jours)
            return Candidate(offre=offre, nom=nom, email=f"{nom}@exemple.test",
                             cv_fichier=enregistrer_cv(b"%PDF-1.4 " + nom.encode()),
                             consentement_le=date, consentement_version=VERSION_CONSENTEMENT,
                             consentement_langue="pt", cree_le=date)

        ancien = candidat(offre_a, "ancien", 400)
        recent = candidat(offre_a, "recent", 10)
        ancien_p = candidat(offre_p, "ancienp", 4000)
        ancien.analyse = CvAnalysis(resume="R", points_correspondants=[], points_manquants=[], mode="demo", langue="pt")
        db.session.add_all([portugal, a, p, offre_a, offre_p, ancien, recent, ancien_p])
        db.session.commit()
        return {
            "angola": angola.id,
            "offre_a": offre_a.identifiant_public,
            "fichiers": {c.nom: c.cv_fichier for c in (ancien, recent, ancien_p)},
        }


def fixer_duree(app, mois):
    with app.app_context():
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        angola.duree_conservation_mois = mois
        db.session.commit()


def noms_restants(app):
    with app.app_context():
        return sorted(c.nom for c in db.session.execute(db.select(Candidate)).scalars())


def fichier_existe(app, nom):
    with app.app_context():
        return os.path.exists(chemin_cv(nom))


# --- Textes ------------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_texte_duree(lang):
    assert texte_duree(None, lang) == t("conservation_placeholder", lang)
    assert texte_duree(12, lang) == t("conservation_months", lang).replace("{n}", "12")
    assert texte_duree(1, lang) == t("conservation_one_month", lang)


@pytest.mark.parametrize("lang", LANGUES)
def test_texte_de_consentement(lang):
    pays = Country(code="AO", langue_par_defaut="pt", devise="AOA")
    assert t("conservation_placeholder", lang) in texte_consentement(pays, lang)
    pays.duree_conservation_mois = 18
    texte = texte_consentement(pays, lang)
    assert t("conservation_months", lang).replace("{n}", "18") in texte
    assert "{duree}" not in texte
    assert "[" not in texte


def test_version_du_consentement_augmentee():
    assert VERSION_CONSENTEMENT == "2"


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def test_page_publique_affiche_la_duree_du_pays(app, client, donnees):
    adresse = f"/fr/offres/{donnees['offre_a']}"
    assert str(escape(t("conservation_placeholder", "fr"))) in client.get(adresse).get_data(as_text=True)
    fixer_duree(app, 12)
    html = client.get(adresse).get_data(as_text=True)
    assert "12 mois" in html
    assert str(escape(t("conservation_placeholder", "fr"))) not in html


def test_duree_enregistree_avec_le_consentement(app, client, donnees):
    fixer_duree(app, 12)
    adresse = f"/pt/offres/{donnees['offre_a']}"
    client.post(adresse, data={
        "nom": "Nova", "email": "nova@exemple.test", "consentement": "oui",
        "cv": (io.BytesIO(b"%PDF-1.4 nova"), "cv.pdf"), "csrf_token": jeton(client, adresse),
    }, content_type="multipart/form-data")
    with app.app_context():
        nova = db.session.execute(db.select(Candidate).filter_by(nom="Nova")).scalar_one()
        assert nova.consentement_conservation_mois == 12
        assert nova.consentement_version == "2"


# --- Calcul des dates ----------------------------------------------------------------------


@pytest.mark.parametrize("depart,mois,attendu", [
    (datetime(2027, 6, 15), 12, datetime(2026, 6, 15)),
    (datetime(2027, 3, 31), 1, datetime(2027, 2, 28)),
    (datetime(2028, 3, 31), 1, datetime(2028, 2, 29)),
    (datetime(2027, 1, 10), 1, datetime(2026, 12, 10)),
    (datetime(2027, 1, 10), 25, datetime(2024, 12, 10)),
])
def test_moins_des_mois(depart, mois, attendu):
    assert moins_des_mois(depart, mois) == attendu


# --- Purge ---------------------------------------------------------------------------------


def test_sans_duree_rien_n_est_supprime(app, donnees):
    with app.app_context():
        assert purger(maintenant=MAINTENANT) == (0, 0)
    assert noms_restants(app) == ["ancien", "ancienp", "recent"]


def test_purge_supprime_les_anciennes_candidatures_et_leurs_fichiers(app, donnees):
    fixer_duree(app, 12)
    with app.app_context():
        assert purger(maintenant=MAINTENANT) == (1, 0)
        # L'analyse de l'ancien candidat est partie avec lui.
        assert db.session.scalar(db.select(db.func.count(CvAnalysis.id))) == 0
    # « ancienp » est très ancien, mais le Portugal n'a pas de durée : gardé.
    assert noms_restants(app) == ["ancienp", "recent"]
    fichiers = donnees["fichiers"]
    assert not fichier_existe(app, fichiers["ancien"])
    assert fichier_existe(app, fichiers["recent"])
    assert fichier_existe(app, fichiers["ancienp"])


def test_simulation_ne_supprime_rien(app, donnees):
    fixer_duree(app, 12)
    with app.app_context():
        assert purger(simulation=True, maintenant=MAINTENANT) == (1, 0)
    assert noms_restants(app) == ["ancien", "ancienp", "recent"]
    assert fichier_existe(app, donnees["fichiers"]["ancien"])


def test_echec_d_effacement_garde_la_candidature(app, donnees, monkeypatch):
    fixer_duree(app, 12)

    def echec(nom):
        raise PermissionError("disque en lecture seule")

    monkeypatch.setattr(conservation, "supprimer_cv", echec)
    with app.app_context():
        assert purger(maintenant=MAINTENANT) == (0, 1)
    assert noms_restants(app) == ["ancien", "ancienp", "recent"]


# --- Commande flask purger-cv -------------------------------------------------------------


def test_commande_simulation(app, donnees):
    fixer_duree(app, 12)
    resultat = app.test_cli_runner().invoke(args=["purger-cv", "--simulation"])
    assert resultat.exit_code == 0
    assert "Simulation : 1 " in resultat.output
    assert noms_restants(app) == ["ancien", "ancienp", "recent"]


def test_commande_n_affiche_aucune_donnee_personnelle(app, donnees):
    fixer_duree(app, 12)
    resultat = app.test_cli_runner().invoke(args=["purger-cv"])
    assert resultat.exit_code == 0
    assert "Candidatures supprimées : 1" in resultat.output
    assert noms_restants(app) == ["ancienp", "recent"]
    for nom in ("ancien", "recent", "exemple.test"):
        assert nom not in resultat.output
