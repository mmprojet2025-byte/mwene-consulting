"""Tests de l'étape 3 de la v3 : modifier ou désactiver une entreprise ou un compte,
rouvrir ou supprimer une offre."""

import re
from datetime import datetime, timezone

import pytest
from markupsafe import escape

from app.cv import enregistrer_cv
from app.i18n import LANGUES, t
from app.models import (
    OFFRE_FERMEE,
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)

ADMIN = "admin@mwene.test"
RH_A = "rh@entreprise-a.test"
RH_B = "rh@entreprise-b.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def donnees(app):
    """Angola + un 2e pays de test, entreprises A et B (un compte chacune), un
    administrateur, une offre de A sans candidat, et une offre de A avec un candidat."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        autre_pays = db.session.execute(db.select(Country).filter_by(code="PT")).scalar_one()
        a = Company(nom="Entreprise A", country=angola)
        b = Company(nom="Entreprise B", country=angola)
        admin = User(email=ADMIN, is_admin=True)
        rh_a = User(email=RH_A, company=a)
        rh_b = User(email=RH_B, company=b)
        for compte in (admin, rh_a, rh_b):
            compte.set_password(MOT_DE_PASSE)
        sans_candidat = JobOffer(company=a, titre="Offre vide", description="A", langue="pt", devise="AOA")
        avec_candidat = JobOffer(company=a, titre="Offre pleine", description="A", langue="pt", devise="AOA")
        candidat = Candidate(
            offre=avec_candidat,
            nom="Ana",
            email="ana@exemple.test",
            cv_fichier=enregistrer_cv(b"%PDF-1.4 test"),
            consentement_le=datetime.now(timezone.utc),
            consentement_version=VERSION_CONSENTEMENT,
            consentement_langue="pt",
        )
        db.session.add_all([autre_pays, a, b, admin, rh_a, rh_b, sans_candidat, avec_candidat, candidat])
        db.session.commit()
        return {
            "autre_pays": autre_pays.id,
            "a": a.id,
            "b": b.id,
            "admin": admin.id,
            "rh_a": rh_a.id,
            "rh_b": rh_b.id,
            "sans_candidat": sans_candidat.id,
            "avec_candidat": avec_candidat.id,
            "public_sans_candidat": sans_candidat.identifiant_public,
        }


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email, mot_de_passe=MOT_DE_PASSE):
    adresse = "/pt/espace/connexion"
    return client.post(
        adresse,
        data={"email": email, "mot_de_passe": mot_de_passe, "csrf_token": jeton(client, adresse)},
    )


def poster(client, chemin, donnees=None, lang="pt"):
    donnees = {**(donnees or {}), "csrf_token": jeton(client)}
    return client.post(f"/{lang}/espace{chemin}", data=donnees)


def lire(app, modele, identifiant):
    with app.app_context():
        objet = db.session.get(modele, identifiant)
        if objet is not None:
            db.session.expunge(objet)
        return objet


# --- Qui peut accéder aux nouvelles routes d'administration ? ------------------------

ROUTES_ADMIN = [
    ("get", "/admin/entreprises/{a}"),
    ("post", "/admin/entreprises/{a}"),
    ("post", "/admin/entreprises/{a}/activation"),
    ("get", "/admin/comptes/{rh_b}"),
    ("post", "/admin/comptes/{rh_b}"),
    ("post", "/admin/comptes/{rh_b}/activation"),
    ("post", "/admin/comptes/{rh_b}/lien-reinitialisation"),
]


@pytest.mark.parametrize("methode,chemin", ROUTES_ADMIN)
def test_compte_client_recoit_403(client, donnees, methode, chemin):
    se_connecter(client, RH_A)
    chemin = chemin.format(**donnees)
    if methode == "get":
        reponse = client.get(f"/pt/espace{chemin}")
    else:
        reponse = poster(client, chemin, {"actif": "non", "nom": "X", "email": "x@x.test"})
    assert reponse.status_code == 403
    # Rien n'a changé.
    assert lire(_app(client), Company, donnees["a"]).active is True


def _app(client):
    return client.application


@pytest.mark.parametrize("methode,chemin", ROUTES_ADMIN)
def test_sans_connexion_redirige(client, donnees, methode, chemin):
    chemin = chemin.format(**donnees)
    appel = client.get if methode == "get" else client.post
    reponse = appel(f"/pt/espace{chemin}")
    # POST sans jeton : 400 (CSRF) ; GET : redirection vers la connexion.
    assert reponse.status_code in (302, 400)


@pytest.mark.parametrize("chemin", ["/admin/entreprises/9999", "/admin/comptes/9999"])
def test_objet_inexistant_404(client, donnees, chemin):
    se_connecter(client, ADMIN)
    assert client.get(f"/pt/espace{chemin}").status_code == 404


# --- Modifier une entreprise ------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_page_entreprise(client, donnees, lang):
    se_connecter(client, ADMIN)
    html = client.get(f"/{lang}/espace/admin/entreprises/{donnees['a']}").get_data(as_text=True)
    assert "Entreprise A" in html
    assert texte("admin_edit_company_title", lang) in html
    assert RH_A in html


def test_liens_depuis_la_page_d_administration(client, donnees):
    se_connecter(client, ADMIN)
    html = client.get("/pt/espace/admin").get_data(as_text=True)
    assert f"/pt/espace/admin/entreprises/{donnees['a']}" in html
    assert f"/pt/espace/admin/comptes/{donnees['rh_a']}" in html
    assert f"/pt/espace/admin/comptes/{donnees['admin']}" in html


def test_modifier_entreprise(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/entreprises/{donnees['a']}", {"nom": "  Nouveau nom  ", "pays": donnees["autre_pays"], "fuseau": "Europe/Lisbon"})
    assert reponse.status_code == 302
    entreprise = lire(app, Company, donnees["a"])
    assert entreprise.nom == "Nouveau nom"
    assert entreprise.country_id == donnees["autre_pays"]
    # La devise des offres déjà créées ne change pas.
    assert lire(app, JobOffer, donnees["sans_candidat"]).devise == "AOA"
    assert texte("admin_company_updated") in client.get(reponse.headers["Location"]).get_data(as_text=True)


@pytest.mark.parametrize(
    "formulaire,cle",
    [
        ({"nom": "", "pays": "1", "fuseau": "UTC"}, "admin_error_company_name"),
        ({"nom": "X" * 201, "pays": "1", "fuseau": "UTC"}, "admin_error_company_name_long"),
        ({"nom": "Nom", "pays": "9999", "fuseau": "UTC"}, "admin_error_country"),
        ({"nom": "Nom", "pays": "abc", "fuseau": "UTC"}, "admin_error_country"),
        ({"nom": "Nom", "pays": "1", "fuseau": "Mars/Olympus"}, "admin_error_timezone"),
        ({"nom": "Nom", "pays": "1", "fuseau": "../../etc/passwd"}, "admin_error_timezone"),
    ],
)
def test_modifier_entreprise_saisie_invalide(app, client, donnees, formulaire, cle):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/entreprises/{donnees['a']}", formulaire)
    assert reponse.status_code == 400
    assert texte(cle) in reponse.get_data(as_text=True)
    assert lire(app, Company, donnees["a"]).nom == "Entreprise A"


def test_modifier_entreprise_sans_csrf(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = client.post(f"/pt/espace/admin/entreprises/{donnees['a']}", data={"nom": "Pirate", "pays": "1"})
    assert reponse.status_code == 400
    assert lire(app, Company, donnees["a"]).nom == "Entreprise A"


# --- Désactiver une entreprise ------------------------------------------------------------


def desactiver_entreprise(client, id_entreprise, actif="non"):
    return poster(client, f"/admin/entreprises/{id_entreprise}/activation", {"actif": actif})


def test_entreprise_desactivee_bloque_ses_comptes(app, donnees):
    rh = app.test_client()
    se_connecter(rh, RH_A)
    assert rh.get("/pt/espace/offres").status_code == 200

    admin = app.test_client()
    se_connecter(admin, ADMIN)
    assert desactiver_entreprise(admin, donnees["a"]).status_code == 302
    assert lire(app, Company, donnees["a"]).active is False

    # La session ouverte est coupée…
    assert rh.get("/pt/espace/offres").status_code == 302
    # … et une nouvelle connexion est refusée, avec le message neutre habituel.
    autre = app.test_client()
    reponse = se_connecter(autre, RH_A)
    assert reponse.status_code == 200
    assert texte("espace_login_error") in reponse.get_data(as_text=True)
    # L'entreprise B n'est pas touchée.
    assert se_connecter(app.test_client(), RH_B).status_code == 302


def test_entreprise_desactivee_offres_publiques_404(app, client, donnees):
    adresse = f"/pt/offres/{donnees['public_sans_candidat']}"
    assert client.get(adresse).status_code == 200
    admin = app.test_client()
    se_connecter(admin, ADMIN)
    desactiver_entreprise(admin, donnees["a"])
    assert client.get(adresse).status_code == 404
    # Aucune candidature possible non plus.
    assert client.post(adresse, data={"nom": "X"}).status_code in (400, 404)
    assert client.get(f"{adresse}/merci").status_code == 404


def test_reactiver_entreprise(app, donnees):
    admin = app.test_client()
    se_connecter(admin, ADMIN)
    desactiver_entreprise(admin, donnees["a"])
    assert desactiver_entreprise(admin, donnees["a"], "oui").status_code == 302
    assert lire(app, Company, donnees["a"]).active is True
    assert se_connecter(app.test_client(), RH_A).status_code == 302


def test_activation_choix_invalide(app, client, donnees):
    se_connecter(client, ADMIN)
    assert desactiver_entreprise(client, donnees["a"], "peut-etre").status_code == 400
    assert lire(app, Company, donnees["a"]).active is True


# --- Modifier un compte -------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_page_compte(client, donnees, lang):
    se_connecter(client, ADMIN)
    html = client.get(f"/{lang}/espace/admin/comptes/{donnees['rh_a']}").get_data(as_text=True)
    assert RH_A in html
    assert texte("admin_edit_user_title", lang) in html
    # Aucun champ de mot de passe : l'administrateur ne le choisit jamais.
    assert 'type="password"' not in html


def test_modifier_compte(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/comptes/{donnees['rh_a']}", {"email": "Nouveau@Entreprise-A.test", "entreprise": donnees["b"]})
    assert reponse.status_code == 302
    compte = lire(app, User, donnees["rh_a"])
    assert compte.email == "nouveau@entreprise-a.test"
    assert compte.company_id == donnees["b"]


def test_changer_d_entreprise_coupe_la_session(app, donnees):
    rh = app.test_client()
    se_connecter(rh, RH_A)
    admin = app.test_client()
    se_connecter(admin, ADMIN)
    poster(admin, f"/admin/comptes/{donnees['rh_a']}", {"email": RH_A, "entreprise": donnees["b"]})
    assert rh.get("/pt/espace/offres").status_code == 302


def test_is_admin_jamais_modifiable(app, client, donnees):
    se_connecter(client, ADMIN)
    poster(client, f"/admin/comptes/{donnees['rh_a']}", {"email": RH_A, "entreprise": donnees["a"], "is_admin": "1"})
    assert lire(app, User, donnees["rh_a"]).is_admin is False


def test_modifier_email_d_un_administrateur(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/comptes/{donnees['admin']}", {"email": "chef@mwene.test", "entreprise": donnees["a"]})
    assert reponse.status_code == 302
    compte = lire(app, User, donnees["admin"])
    assert compte.email == "chef@mwene.test"
    # Un administrateur n'est jamais rattaché à une entreprise.
    assert compte.company_id is None


@pytest.mark.parametrize(
    "formulaire,cle",
    [
        ({"email": "pas-un-email", "entreprise": "1"}, "admin_error_email_invalid"),
        ({"email": RH_B, "entreprise": "1"}, "admin_error_email_taken"),
        ({"email": RH_A, "entreprise": "9999"}, "admin_error_company"),
    ],
)
def test_modifier_compte_saisie_invalide(app, client, donnees, formulaire, cle):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/comptes/{donnees['rh_a']}", formulaire)
    assert reponse.status_code == 400
    assert texte(cle) in reponse.get_data(as_text=True)
    compte = lire(app, User, donnees["rh_a"])
    assert compte.email == RH_A
    assert compte.company_id == donnees["a"]


# --- Désactiver un compte -------------------------------------------------------------------


def test_compte_desactive(app, donnees):
    rh = app.test_client()
    se_connecter(rh, RH_A)
    admin = app.test_client()
    se_connecter(admin, ADMIN)
    assert poster(admin, f"/admin/comptes/{donnees['rh_a']}/activation", {"actif": "non"}).status_code == 302
    assert lire(app, User, donnees["rh_a"]).actif is False
    # Session ouverte coupée, nouvelle connexion refusée (message neutre).
    assert rh.get("/pt/espace/tableau-de-bord").status_code == 302
    reponse = se_connecter(app.test_client(), RH_A)
    assert reponse.status_code == 200
    assert texte("espace_login_error") in reponse.get_data(as_text=True)


def test_compte_desactive_ne_peut_pas_reinitialiser(app, client, donnees, courriels):
    admin = app.test_client()
    se_connecter(admin, ADMIN)
    poster(admin, f"/admin/comptes/{donnees['rh_a']}/activation", {"actif": "non"})
    adresse = "/pt/espace/mot-de-passe-oublie"
    client.post(adresse, data={"email": RH_A, "csrf_token": jeton(client, adresse)})
    assert courriels == []


def test_reactiver_compte(app, client, donnees):
    se_connecter(client, ADMIN)
    poster(client, f"/admin/comptes/{donnees['rh_a']}/activation", {"actif": "non"})
    poster(client, f"/admin/comptes/{donnees['rh_a']}/activation", {"actif": "oui"})
    assert se_connecter(app.test_client(), RH_A).status_code == 302


def test_un_administrateur_ne_peut_pas_se_desactiver(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/comptes/{donnees['admin']}/activation", {"actif": "non"})
    assert reponse.status_code == 400
    assert texte("admin_error_self_deactivation") in reponse.get_data(as_text=True)
    assert lire(app, User, donnees["admin"]).actif is True


def test_desactivation_sans_csrf(app, client, donnees):
    se_connecter(client, ADMIN)
    reponse = client.post(f"/pt/espace/admin/comptes/{donnees['rh_a']}/activation", data={"actif": "non"})
    assert reponse.status_code == 400
    assert lire(app, User, donnees["rh_a"]).actif is True


# --- Lien de réinitialisation envoyé par l'administrateur -----------------------------------


def test_admin_envoie_un_lien(client, donnees, courriels):
    se_connecter(client, ADMIN)
    reponse = poster(client, f"/admin/comptes/{donnees['rh_a']}/lien-reinitialisation")
    assert reponse.status_code == 302
    assert len(courriels) == 1
    assert courriels[0]["To"] == RH_A
    # Le lien n'est jamais affiché à l'administrateur.
    lien = re.search(r"(/pt/espace/reinitialiser/\S+)", courriels[0].get_content()).group(1)
    assert lien not in client.get(reponse.headers["Location"]).get_data(as_text=True)


def test_pas_de_lien_pour_un_compte_desactive(client, donnees, courriels):
    se_connecter(client, ADMIN)
    poster(client, f"/admin/comptes/{donnees['rh_a']}/activation", {"actif": "non"})
    reponse = poster(client, f"/admin/comptes/{donnees['rh_a']}/lien-reinitialisation")
    assert reponse.status_code == 400
    assert courriels == []


# --- Rouvrir une offre -------------------------------------------------------------------------


def fermer(client, id_offre):
    return poster(client, f"/offres/{id_offre}/fermer")


def test_rouvrir_une_offre(app, client, donnees):
    se_connecter(client, RH_A)
    fermer(client, donnees["sans_candidat"])
    assert lire(app, JobOffer, donnees["sans_candidat"]).statut == OFFRE_FERMEE

    page = client.get(f"/pt/espace/offres/{donnees['sans_candidat']}").get_data(as_text=True)
    assert texte("offres_reopen") in page

    reponse = poster(client, f"/offres/{donnees['sans_candidat']}/rouvrir")
    assert reponse.status_code == 302
    assert lire(app, JobOffer, donnees["sans_candidat"]).est_ouverte
    assert texte("offres_reopened") in client.get(reponse.headers["Location"]).get_data(as_text=True)
    # La page publique accepte de nouveau les candidatures (le formulaire est là).
    publique = client.get(f"/pt/offres/{donnees['public_sans_candidat']}").get_data(as_text=True)
    assert 'enctype="multipart/form-data"' in publique


def test_rouvrir_isolation(app, client, donnees):
    se_connecter(client, RH_A)
    fermer(client, donnees["sans_candidat"])
    autre = app.test_client()
    se_connecter(autre, RH_B)
    assert poster(autre, f"/offres/{donnees['sans_candidat']}/rouvrir").status_code == 404
    assert lire(app, JobOffer, donnees["sans_candidat"]).statut == OFFRE_FERMEE


def test_rouvrir_sans_csrf(app, client, donnees):
    se_connecter(client, RH_A)
    fermer(client, donnees["sans_candidat"])
    assert client.post(f"/pt/espace/offres/{donnees['sans_candidat']}/rouvrir").status_code == 400
    assert lire(app, JobOffer, donnees["sans_candidat"]).statut == OFFRE_FERMEE


# --- Supprimer une offre ------------------------------------------------------------------------


def test_supprimer_une_offre_sans_candidat(app, client, donnees):
    se_connecter(client, RH_A)
    reponse = poster(client, f"/offres/{donnees['sans_candidat']}/supprimer")
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/pt/espace/offres"
    assert lire(app, JobOffer, donnees["sans_candidat"]) is None
    assert texte("offres_deleted") in client.get("/pt/espace/offres").get_data(as_text=True)
    assert client.get(f"/pt/espace/offres/{donnees['sans_candidat']}").status_code == 404
    assert client.get(f"/pt/offres/{donnees['public_sans_candidat']}").status_code == 404


def test_supprimer_une_offre_avec_candidats_refuse(app, client, donnees):
    se_connecter(client, RH_A)
    page = client.get(f"/pt/espace/offres/{donnees['avec_candidat']}").get_data(as_text=True)
    assert texte("offres_delete_has_candidates_hint") in page
    reponse = poster(client, f"/offres/{donnees['avec_candidat']}/supprimer")
    assert reponse.status_code == 409
    assert texte("offres_error_delete_has_candidates") in reponse.get_data(as_text=True)
    assert lire(app, JobOffer, donnees["avec_candidat"]) is not None
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Candidate.id))) == 1


def test_supprimer_isolation(app, client, donnees):
    se_connecter(client, RH_B)
    assert poster(client, f"/offres/{donnees['sans_candidat']}/supprimer").status_code == 404
    assert lire(app, JobOffer, donnees["sans_candidat"]) is not None


def test_supprimer_par_un_lien_405(client, donnees):
    se_connecter(client, RH_A)
    assert client.get(f"/pt/espace/offres/{donnees['sans_candidat']}/supprimer").status_code == 405


def test_supprimer_sans_csrf(app, client, donnees):
    se_connecter(client, RH_A)
    assert client.post(f"/pt/espace/offres/{donnees['sans_candidat']}/supprimer").status_code == 400
    assert lire(app, JobOffer, donnees["sans_candidat"]) is not None


@pytest.mark.parametrize("action", ["rouvrir", "supprimer"])
def test_administrateur_403(client, donnees, action):
    se_connecter(client, ADMIN)
    assert poster(client, f"/offres/{donnees['sans_candidat']}/{action}").status_code == 403
