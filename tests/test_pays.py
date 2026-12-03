"""Tests de la gestion des pays dans l'administration (étape 4.1 de la v3)."""

import re

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t
from app.models import Company, Country, JobOffer, User, ajouter_pays_initiaux, db

ADMIN = "admin@mwene.test"
RH = "rh@client.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice

# Pays de test qui n'est ni dans PAYS_INITIAUX ni dans les traductions.
PAYS_VALIDE = {"code": "CH", "langue": "fr", "devise": "CHF", "fuseau": "Europe/Zurich", "duree": ""}


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Client", country=angola, fuseau_horaire="Africa/Luanda")
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=entreprise)
        for compte in (admin, rh):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Offre", description="D", langue="pt", devise="AOA")
        db.session.add_all([entreprise, admin, rh, offre])
        db.session.commit()
        return {"angola": angola.id, "entreprise": entreprise.id, "offre": offre.id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def poster(client, chemin, donnees):
    return client.post(f"/pt/espace{chemin}", data={**donnees, "csrf_token": jeton(client)})


def pays(app, code):
    with app.app_context():
        objet = db.session.execute(db.select(Country).filter_by(code=code)).scalar_one_or_none()
        if objet is not None:
            db.session.expunge(objet)
        return objet


# --- Accès ---------------------------------------------------------------------------


@pytest.mark.parametrize("methode,chemin", [("get", "/admin/pays"), ("post", "/admin/pays"),
                                            ("get", "/admin/pays/1"), ("post", "/admin/pays/1")])
def test_compte_client_403(client, donnees, methode, chemin):
    se_connecter(client, RH)
    if methode == "get":
        assert client.get(f"/pt/espace{chemin}").status_code == 403
    else:
        assert poster(client, chemin, PAYS_VALIDE).status_code == 403
    assert pays(client.application, "CH") is None


def test_sans_connexion(client, donnees):
    assert client.get("/pt/espace/admin/pays").status_code == 302


@pytest.mark.parametrize("lang", LANGUES)
def test_liste_des_pays(client, donnees, lang):
    se_connecter(client, ADMIN)
    html = client.get(f"/{lang}/espace/admin/pays").get_data(as_text=True)
    assert "Angola" in html
    assert "Africa/Luanda" in html
    assert "AOA" in html
    # Durée pas encore fixée : la mention provisoire, jamais une durée inventée.
    assert str(escape(t("conservation_placeholder", lang))) in html


def test_lien_depuis_l_administration(client, donnees):
    se_connecter(client, ADMIN)
    assert "/pt/espace/admin/pays" in client.get("/pt/espace/admin").get_data(as_text=True)


# --- Ajouter un pays ------------------------------------------------------------------


def test_ajouter_un_pays(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, "/admin/pays", {**PAYS_VALIDE, "code": "ch", "devise": "chf", "duree": "24"})
    assert reponse.status_code == 302
    nouveau = pays(app, "CH")
    assert (nouveau.langue_par_defaut, nouveau.devise, nouveau.fuseau_par_defaut) == ("fr", "CHF", "Europe/Zurich")
    assert nouveau.duree_conservation_mois == 24


def test_nom_manquant_dans_les_traductions_signale(client, donnees):
    """Le nom de la Suisse n'est pas dans les traductions : la page le dit, sans inventer."""
    se_connecter(client, ADMIN)
    poster(client, "/admin/pays", PAYS_VALIDE)
    html = client.get("/pt/espace/admin/pays").get_data(as_text=True)
    assert texte("pays_missing_name").replace("{cle}", "country_ch") in html


@pytest.mark.parametrize(
    "champs,cle",
    [
        ({"code": "P"}, "pays_error_code"),
        ({"code": "P1"}, "pays_error_code"),
        ({"code": "AO"}, "pays_error_code_taken"),
        ({"langue": "de"}, "pays_error_language"),
        ({"devise": "EU"}, "pays_error_currency"),
        ({"fuseau": "Lisboa"}, "admin_error_timezone"),
        ({"duree": "0"}, "pays_error_retention"),
        ({"duree": "121"}, "pays_error_retention"),
        ({"duree": "douze"}, "pays_error_retention"),
    ],
)
def test_ajouter_saisie_invalide(app, client, donnees, champs, cle):
    se_connecter(client, ADMIN)
    reponse = poster(client, "/admin/pays", {**PAYS_VALIDE, **champs})
    assert reponse.status_code == 400
    assert texte(cle).split("{")[0] in reponse.get_data(as_text=True)
    assert pays(app, "CH") is None


def test_ajouter_sans_csrf(app, client, donnees):
    se_connecter(client, ADMIN)
    assert client.post("/pt/espace/admin/pays", data=PAYS_VALIDE).status_code == 400
    assert pays(app, "CH") is None


# --- Modifier un pays ---------------------------------------------------------------------


def test_modifier_un_pays(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/pays/{donnees['angola']}",
                     {"code": "ZZ", "langue": "fr", "devise": "USD", "fuseau": "UTC", "duree": "6"})
    assert reponse.status_code == 302
    angola = pays(app, "AO")  # le code ne change jamais
    assert (angola.langue_par_defaut, angola.devise, angola.fuseau_par_defaut) == ("fr", "USD", "UTC")
    assert angola.duree_conservation_mois == 6
    assert pays(app, "ZZ") is None
    with app.app_context():
        # La devise de l'offre existante et le fuseau de l'entreprise ne changent pas.
        assert db.session.get(JobOffer, donnees["offre"]).devise == "AOA"
        assert db.session.get(Company, donnees["entreprise"]).fuseau_horaire == "Africa/Luanda"


def test_vider_la_duree(app, client, donnees):
    se_connecter(client, ADMIN)
    poster(client, f"/admin/pays/{donnees['angola']}", {"langue": "pt", "devise": "AOA", "fuseau": "Africa/Luanda", "duree": "12"})
    poster(client, f"/admin/pays/{donnees['angola']}", {"langue": "pt", "devise": "AOA", "fuseau": "Africa/Luanda", "duree": ""})
    assert pays(app, "AO").duree_conservation_mois is None


def test_modifier_saisie_invalide(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/pays/{donnees['angola']}", {"langue": "pt", "devise": "A", "fuseau": "UTC"})
    assert reponse.status_code == 400
    assert pays(app, "AO").devise == "AOA"


def test_pays_inexistant_404(client, donnees):
    se_connecter(client, ADMIN)
    assert client.get("/pt/espace/admin/pays/999").status_code == 404


def test_nouvelle_entreprise_prend_le_fuseau_du_pays(app, client, donnees):
    se_connecter(client, ADMIN)
    poster(client, "/admin/entreprises", {"nom": "Nouvelle", "pays": donnees["angola"]})
    with app.app_context():
        entreprise = db.session.execute(db.select(Company).filter_by(nom="Nouvelle")).scalar_one()
        assert entreprise.fuseau_horaire == "Africa/Luanda"


# --- Modèle ----------------------------------------------------------------------------------


@pytest.mark.parametrize("champs", [{"fuseau_par_defaut": "Pas/Un_Fuseau"}, {"duree_conservation_mois": 0},
                                    {"duree_conservation_mois": 121}])
def test_modele_refuse_les_valeurs_invalides(app, champs):
    with app.app_context(), pytest.raises(ValueError):
        Country(**{"code": "PT", "langue_par_defaut": "pt", "devise": "EUR", **champs})
