"""Invitation d'un nouveau compte client : lien signé valable 72 h, le titulaire
choisit lui-même son mot de passe (même principe que « mot de passe oublié »)."""

import re
import time

import pytest
from markupsafe import escape

from app import securite
from app.i18n import t
from app.models import Company, Country, User, ajouter_pays_initiaux, db

ADMIN = "admin@mwene.test"
MOT_DE_PASSE = "mot-de-passe-de-test"   # valeur factice
CHOISI = "mot-de-passe-choisi-42"       # valeur factice


@pytest.fixture
def entreprises(app):
    with app.app_context():
        ajouter_pays_initiaux()
        pays = {c.code: c for c in db.session.execute(db.select(Country)).scalars()}
        angola = Company(nom="Empresa Luanda", country=pays["AO"])
        france = Company(nom="Société Paris", country=pays["FR"])
        admin = User(email=ADMIN, is_admin=True)
        admin.set_password(MOT_DE_PASSE)
        db.session.add_all([angola, france, admin])
        db.session.commit()
        return {"AO": angola.id, "FR": france.id}


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def inviter(client, entreprise, email="nouveau@client.test"):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": ADMIN, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})
    return client.post("/pt/espace/admin/utilisateurs", data={
        "entreprise": entreprise, "email": email, "csrf_token": jeton(client, "/pt/espace/admin"),
    })


def lien(message):
    return re.search(r"http://localhost(/\S+/espace/invitation/\S+)", message.get_content()).group(1)


def choisir(client, adresse, mot_de_passe=CHOISI, confirmation=None, avec_jeton=True):
    donnees = {"nouveau_mot_de_passe": mot_de_passe, "confirmation": confirmation or mot_de_passe}
    if avec_jeton:
        donnees["csrf_token"] = jeton(client, adresse)
    return client.post(adresse, data=donnees)


def compte(app, email="nouveau@client.test"):
    with app.app_context():
        return db.session.execute(db.select(User).filter_by(email=email)).scalar_one()


@pytest.mark.parametrize("pays, langue", [("AO", "pt"), ("FR", "fr")])
def test_invitation_envoyee_dans_la_langue_du_compte(app, client, entreprises, courriels, pays, langue):
    reponse = inviter(client, entreprises[pays])
    assert reponse.status_code == 302
    message = courriels[-1]
    assert message["To"] == "nouveau@client.test"
    assert message["Subject"] == t("email_invitation_subject", langue)
    corps = message.get_content()
    assert f"/{langue}/espace/invitation/" in corps
    assert "72" in corps
    assert ("Empresa Luanda" if pays == "AO" else "Société Paris") in corps
    # Le compte existe, mais personne ne connaît son mot de passe.
    nouveau = compte(app)
    assert nouveau.is_admin is False and nouveau.company_id == entreprises[pays]
    assert not nouveau.check_password(MOT_DE_PASSE)


def test_le_titulaire_choisit_son_mot_de_passe(app, client, entreprises, courriels):
    inviter(client, entreprises["AO"])
    adresse = lien(courriels[-1])
    titulaire = app.test_client()
    page = titulaire.get(adresse)
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert str(escape(t("invitation_title", "pt"))) in html and str(escape(t("invitation_intro", "pt"))) in html
    assert page.headers["Cache-Control"] == "no-store" and page.headers["Referrer-Policy"] == "no-referrer"
    assert f'action="{adresse}"' in html

    reponse = choisir(titulaire, adresse)
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/pt/espace/tableau-de-bord"
    assert str(escape(t("invitation_done", "pt"))) in titulaire.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert compte(app).check_password(CHOISI)


def test_invitation_a_usage_unique(app, client, entreprises, courriels):
    inviter(client, entreprises["AO"])
    adresse = lien(courriels[-1])
    choisir(app.test_client(), adresse)
    deuxieme = app.test_client().get(adresse)
    assert deuxieme.status_code == 400
    assert str(escape(t("invitation_invalid_text", "pt"))) in deuxieme.get_data(as_text=True)


def test_invitation_valable_72_heures(app, client, entreprises, courriels, monkeypatch):
    inviter(client, entreprises["AO"])
    adresse = lien(courriels[-1])
    maintenant = time.time()
    monkeypatch.setattr(time, "time", lambda: maintenant + 71 * 3600)
    assert app.test_client().get(adresse).status_code == 200
    monkeypatch.setattr(time, "time", lambda: maintenant + securite.DUREE_INVITATION + 5)
    assert app.test_client().get(adresse).status_code == 400
    assert securite.DUREE_INVITATION == 72 * 3600


def test_lien_de_reinitialisation_et_invitation_ne_s_echangent_pas(app, client, entreprises, courriels):
    inviter(client, entreprises["AO"])
    jeton_invitation = lien(courriels[-1]).rsplit("/", 1)[1]
    # Le jeton d'invitation ne sert pas de lien de réinitialisation…
    assert app.test_client().get(f"/pt/espace/reinitialiser/{jeton_invitation}").status_code == 400
    # … et un lien de réinitialisation ne sert pas d'invitation.
    with app.app_context():
        jeton_reinitialisation = securite.creer_jeton_reinitialisation(compte(app))
    assert app.test_client().get(f"/pt/espace/invitation/{jeton_reinitialisation}").status_code == 400


@pytest.mark.parametrize("faux", ["abc", "x" * 300, "eyJpZCI6MX0.abc.def"])
def test_invitation_fausse(client, entreprises, faux):
    assert client.get(f"/pt/espace/invitation/{faux}").status_code == 400


def test_compte_desactive_avant_l_invitation(app, client, entreprises, courriels):
    inviter(client, entreprises["AO"])
    adresse = lien(courriels[-1])
    with app.app_context():
        nouveau = db.session.execute(db.select(User).filter_by(email="nouveau@client.test")).scalar_one()
        nouveau.actif = False
        db.session.commit()
    assert app.test_client().get(adresse).status_code == 400


@pytest.mark.parametrize("mot_de_passe, confirmation, cle", [
    ("court", None, "compte_error_password_short"),
    (CHOISI, "autre-mot-de-passe-42", "compte_error_password_mismatch"),
])
def test_saisie_invalide(app, client, entreprises, courriels, mot_de_passe, confirmation, cle):
    inviter(client, entreprises["AO"])
    adresse = lien(courriels[-1])
    titulaire = app.test_client()
    reponse = choisir(titulaire, adresse, mot_de_passe, confirmation)
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 400
    assert str(escape(t(cle, "pt"))).replace("{min}", "12") in html
    assert mot_de_passe not in html
    assert not compte(app).check_password(mot_de_passe)
    # L'invitation reste valable après une erreur de saisie.
    assert choisir(titulaire, adresse).status_code == 302


def test_invitation_sans_csrf(app, client, entreprises, courriels):
    inviter(client, entreprises["AO"])
    adresse = lien(courriels[-1])
    assert choisir(app.test_client(), adresse, avec_jeton=False).status_code == 400
    assert not compte(app).check_password(CHOISI)


def test_aucun_email_si_la_saisie_est_refusee(client, entreprises, courriels):
    reponse = inviter(client, entreprises["AO"], email="pas-un-email")
    assert reponse.status_code == 400
    assert courriels == []
