"""Tests du changement de mot de passe et du mot de passe oublié (étape 2 de la v3)."""

import re
import time

import pytest
from itsdangerous import URLSafeTimedSerializer
from markupsafe import escape

from app import securite
from app.i18n import LANGUES, t
from app.models import User, db

EMAIL = "rh@mwene.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeurs factices
NOUVEAU = "nouveau-mot-de-passe-de-test"


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def compte(app):
    with app.app_context():
        admin = User(email=EMAIL, is_admin=True)
        admin.set_password(MOT_DE_PASSE)
        db.session.add(admin)
        db.session.commit()


def jeton_csrf(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, mot_de_passe=MOT_DE_PASSE):
    adresse = "/pt/espace/connexion"
    return client.post(
        adresse,
        data={"email": EMAIL, "mot_de_passe": mot_de_passe, "csrf_token": jeton_csrf(client, adresse)},
    )


def mot_de_passe_valide(app, mot_de_passe):
    with app.app_context():
        compte = db.session.execute(db.select(User).filter_by(email=EMAIL)).scalar_one()
        return compte.check_password(mot_de_passe)


def changer(client, actuel=MOT_DE_PASSE, nouveau=NOUVEAU, confirmation=None, lang="pt"):
    adresse = f"/{lang}/espace/mon-compte"
    return client.post(
        adresse,
        data={
            "mot_de_passe_actuel": actuel,
            "nouveau_mot_de_passe": nouveau,
            "confirmation": nouveau if confirmation is None else confirmation,
            "csrf_token": jeton_csrf(client, adresse),
        },
    )


def demander_lien(client, email=EMAIL, lang="pt"):
    adresse = f"/{lang}/espace/mot-de-passe-oublie"
    return client.post(adresse, data={"email": email, "csrf_token": jeton_csrf(client, adresse)})


def lien_du_courriel(message):
    return re.search(r"http://localhost(/\S+)", message.get_content()).group(1)


# --- Mon compte ---------------------------------------------------------------------


def test_mon_compte_demande_une_connexion(client):
    reponse = client.get("/pt/espace/mon-compte")
    assert reponse.status_code == 302
    assert "/pt/espace/connexion" in reponse.headers["Location"]


@pytest.mark.parametrize("lang", LANGUES)
def test_page_mon_compte(client, compte, lang):
    se_connecter(client)
    html = client.get(f"/{lang}/espace/mon-compte").get_data(as_text=True)
    assert texte("compte_password_title", lang) in html
    assert '<meta content="noindex, nofollow" name="robots"/>' in html


def test_lien_mon_compte_sur_le_tableau_de_bord(client, compte):
    se_connecter(client)
    assert "/pt/espace/mon-compte" in client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)


def test_changement_reussi(app, client, compte):
    se_connecter(client)
    reponse = changer(client)
    assert reponse.status_code == 302
    assert mot_de_passe_valide(app, NOUVEAU)
    # La session en cours reste connectée, avec un message.
    html = client.get("/pt/espace/mon-compte").get_data(as_text=True)
    assert texte("compte_password_changed") in html


def test_mauvais_mot_de_passe_actuel(app, client, compte):
    se_connecter(client)
    reponse = changer(client, actuel="pas-le-bon-mot-de-passe")
    assert reponse.status_code == 400
    assert texte("compte_error_current_password") in reponse.get_data(as_text=True)
    assert mot_de_passe_valide(app, MOT_DE_PASSE)


def test_nouveau_trop_court(app, client, compte):
    se_connecter(client)
    reponse = changer(client, nouveau="court")
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert str(escape(t("compte_error_password_short", "pt").replace("{min}", "12"))) in html
    assert mot_de_passe_valide(app, MOT_DE_PASSE)


def test_confirmation_differente(app, client, compte):
    se_connecter(client)
    reponse = changer(client, confirmation="autre-mot-de-passe-long")
    assert reponse.status_code == 400
    assert texte("compte_error_password_mismatch") in reponse.get_data(as_text=True)
    assert mot_de_passe_valide(app, MOT_DE_PASSE)


def test_mots_de_passe_jamais_reaffiches(client, compte):
    se_connecter(client)
    html = changer(client, actuel="secret-actuel-faux", nouveau="court").get_data(as_text=True)
    assert "secret-actuel-faux" not in html


def test_changement_sans_csrf(app, client, compte):
    se_connecter(client)
    reponse = client.post(
        "/pt/espace/mon-compte",
        data={"mot_de_passe_actuel": MOT_DE_PASSE, "nouveau_mot_de_passe": NOUVEAU, "confirmation": NOUVEAU},
    )
    assert reponse.status_code == 400
    assert mot_de_passe_valide(app, MOT_DE_PASSE)


def test_les_autres_sessions_sont_deconnectees(app, compte):
    navigateur_1 = app.test_client()
    navigateur_2 = app.test_client()
    se_connecter(navigateur_1)
    se_connecter(navigateur_2)
    assert navigateur_2.get("/pt/espace/tableau-de-bord").status_code == 200

    changer(navigateur_1)

    assert navigateur_1.get("/pt/espace/tableau-de-bord").status_code == 200
    reponse = navigateur_2.get("/pt/espace/tableau-de-bord")
    assert reponse.status_code == 302
    assert "/pt/espace/connexion" in reponse.headers["Location"]


def test_limite_des_essais_de_changement(client, compte):
    se_connecter(client)
    for _ in range(5):
        assert changer(client, actuel="faux-mot-de-passe-actuel").status_code == 400
    assert changer(client, actuel="faux-mot-de-passe-actuel").status_code == 429


def test_ancien_cookie_sans_version_refuse(app, compte):
    """Un cookie de la v2 (« 1 » au lieu de « 1-0 ») n'est plus reconnu."""
    with app.test_request_context():
        assert securite.charger_compte("1") is None
        assert securite.charger_compte("1-0") is not None
        assert securite.charger_compte("1-1") is None
        assert securite.charger_compte("abc-0") is None


# --- Mot de passe oublié ---------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_lien_mot_de_passe_oublie_sur_la_connexion(client, lang):
    html = client.get(f"/{lang}/espace/connexion").get_data(as_text=True)
    assert f"/{lang}/espace/mot-de-passe-oublie" in html
    assert texte("oubli_link", lang) in html


def test_meme_reponse_compte_connu_ou_inconnu(client, compte, courriels):
    connu = demander_lien(client, EMAIL)
    inconnu = demander_lien(client, "personne@mwene.test")
    assert connu.status_code == inconnu.status_code == 200
    html_connu = connu.get_data(as_text=True)
    html_inconnu = inconnu.get_data(as_text=True)
    assert texte("oubli_sent_text") in html_connu
    # Même page, au jeton CSRF et au nonce de la CSP près (aléatoires à chaque réponse).
    retirer_jeton = lambda html: re.sub(r'(value|nonce)="[^"]{20,}"', "", html)  # noqa: E731
    assert retirer_jeton(html_connu) == retirer_jeton(html_inconnu)
    # Un seul e-mail : pour le compte qui existe.
    assert len(courriels) == 1
    assert courriels[0]["To"] == EMAIL


@pytest.mark.parametrize("lang", LANGUES)
def test_courriel_dans_la_langue_de_la_page(client, compte, courriels, lang):
    demander_lien(client, lang=lang)
    message = courriels[0]
    assert message["Subject"] == t("email_reset_subject", lang)
    assert f"/{lang}/espace/reinitialiser/" in message.get_content()
    assert "60" in message.get_content()


def test_email_en_majuscules(client, compte, courriels):
    demander_lien(client, "  RH@Mwene.TEST ")
    assert len(courriels) == 1


def test_reinitialisation_reussie(app, client, compte, courriels):
    demander_lien(client)
    adresse = lien_du_courriel(courriels[0])

    page = client.get(adresse)
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "no-store"
    assert page.headers["Referrer-Policy"] == "no-referrer"

    reponse = client.post(
        adresse,
        data={"nouveau_mot_de_passe": NOUVEAU, "confirmation": NOUVEAU, "csrf_token": jeton_csrf(client, adresse)},
    )
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/pt/espace/tableau-de-bord"
    assert mot_de_passe_valide(app, NOUVEAU)
    # Connecté directement après.
    assert client.get("/pt/espace/tableau-de-bord").status_code == 200


def test_lien_a_usage_unique(app, client, compte, courriels):
    demander_lien(client)
    adresse = lien_du_courriel(courriels[0])
    jeton = jeton_csrf(client, adresse)
    client.post(adresse, data={"nouveau_mot_de_passe": NOUVEAU, "confirmation": NOUVEAU, "csrf_token": jeton})

    autre = app.test_client()
    page = autre.get(adresse)
    assert page.status_code == 400
    assert texte("reset_invalid_text") in page.get_data(as_text=True)


def test_lien_invalide_apres_un_changement_de_mot_de_passe(client, compte, courriels):
    demander_lien(client)
    adresse = lien_du_courriel(courriels[0])
    se_connecter(client)
    changer(client)
    assert client.get(adresse).status_code == 400


def test_lien_falsifie(client, compte):
    reponse = client.get("/pt/espace/reinitialiser/faux-jeton.abc.def")
    assert reponse.status_code == 400
    assert reponse.headers["Cache-Control"] == "no-store"


def test_jeton_signe_avec_une_autre_cle(client, compte):
    faux = URLSafeTimedSerializer("autre-cle", salt=securite.SEL_REINITIALISATION).dumps({"id": 1, "e": "x"})
    assert client.get(f"/pt/espace/reinitialiser/{faux}").status_code == 400


def test_lien_expire(app, client, compte, courriels, monkeypatch):
    demander_lien(client)
    adresse = lien_du_courriel(courriels[0])
    maintenant = time.time()
    monkeypatch.setattr(time, "time", lambda: maintenant + securite.DUREE_LIEN_REINITIALISATION + 5)
    assert client.get(adresse).status_code == 400


def test_reinitialisation_saisie_invalide(app, client, compte, courriels):
    demander_lien(client)
    adresse = lien_du_courriel(courriels[0])
    reponse = client.post(
        adresse, data={"nouveau_mot_de_passe": "court", "confirmation": "court", "csrf_token": jeton_csrf(client, adresse)}
    )
    assert reponse.status_code == 400
    assert mot_de_passe_valide(app, MOT_DE_PASSE)


def test_reinitialisation_sans_csrf(app, client, compte, courriels):
    demander_lien(client)
    adresse = lien_du_courriel(courriels[0])
    reponse = client.post(adresse, data={"nouveau_mot_de_passe": NOUVEAU, "confirmation": NOUVEAU})
    assert reponse.status_code == 400
    assert mot_de_passe_valide(app, MOT_DE_PASSE)


def test_reinitialisation_deconnecte_les_autres_sessions(app, compte, courriels):
    ancien = app.test_client()
    se_connecter(ancien)
    navigateur = app.test_client()
    demander_lien(navigateur)
    adresse = lien_du_courriel(courriels[0])
    navigateur.post(
        adresse,
        data={"nouveau_mot_de_passe": NOUVEAU, "confirmation": NOUVEAU, "csrf_token": jeton_csrf(navigateur, adresse)},
    )
    assert ancien.get("/pt/espace/tableau-de-bord").status_code == 302


def test_demande_sans_csrf(client, compte, courriels):
    reponse = client.post("/pt/espace/mot-de-passe-oublie", data={"email": EMAIL})
    assert reponse.status_code == 400
    assert courriels == []


def test_limite_par_email_vise(app, compte, courriels):
    """Même depuis des navigateurs différents, au plus 3 liens par heure pour un e-mail."""
    for _ in range(3):
        assert demander_lien(app.test_client()).status_code == 200
    assert demander_lien(app.test_client()).status_code == 429
    assert len(courriels) == 3


def test_limite_par_adresse_ip(client, courriels):
    for numero in range(5):
        assert demander_lien(client, f"inconnu{numero}@mwene.test").status_code == 200
    assert demander_lien(client, "encore@mwene.test").status_code == 429


def test_le_jeton_n_est_pas_dans_les_journaux(client, compte, courriels, caplog):
    caplog.set_level("DEBUG")
    demander_lien(client)
    jeton = lien_du_courriel(courriels[0]).rsplit("/", 1)[1]
    assert jeton not in caplog.text
