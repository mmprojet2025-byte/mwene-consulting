"""Tests des courriers types : convocation et refus (étape 8 de la v3)."""

import re
from datetime import datetime, timedelta, timezone

import pytest
from markupsafe import escape

from app.courriers import SansEntretienPrevu, preparer_courrier
from app.i18n import LANGUES, t
from app.models import (
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    Interview,
    JobOffer,
    SentLetter,
    User,
    ajouter_pays_initiaux,
    db,
)

ADMIN = "admin@mwene.test"
RH = "rh@client.test"
RH_AUTRE = "rh@autre.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice
FUTUR = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=10)


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        autre = Company(nom="Autre", country=angola)
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=entreprise)
        rh_autre = User(email=RH_AUTRE, company=autre)
        for compte in (admin, rh, rh_autre):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")

        def candidat(nom, langue):
            return Candidate(offre=offre, nom=nom, email="cand@exemple.test", cv_fichier=(nom.encode().hex() * 32)[:32] + ".pdf",
                             consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
                             consentement_langue=langue)

        ana = candidat("Ana {entreprise} {0.__class__}", "fr")
        sans = candidat("Sem entrevista", "pt")
        ana.entretiens.append(Interview(debut=FUTUR.replace(hour=13, minute=0), duree_minutes=30, mode="sur_place",
                                        lieu_ou_lien="Rua 1, Luanda"))
        db.session.add_all([entreprise, autre, admin, rh, rh_autre, offre, ana, sans])
        db.session.commit()
        return {"ana": ana.id, "sans": sans.id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def envoyer(client, id_candidat, type_courrier, **champs):
    formulaire = {"langue": "fr", "sujet": "Objet relu", "texte": "Texte relu et modifié", **champs}
    return client.post(f"/pt/espace/candidats/{id_candidat}/courrier/{type_courrier}",
                       data={**formulaire, "csrf_token": jeton(client)})


def historique(app):
    with app.app_context():
        return [(c.type, c.langue) for c in db.session.execute(db.select(SentLetter)).scalars()]


def statut(app, id_candidat):
    with app.app_context():
        return db.session.get(Candidate, id_candidat).statut


# --- Modèles pré-remplis -----------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("type_courrier", ["convocation", "refus"])
def test_modeles_remplis(app, donnees, lang, type_courrier):
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["ana"])
        sujet, texte = preparer_courrier(type_courrier, candidat, lang)
    assert "Contabilista" in sujet
    # Nom saisi par le candidat : remplacé une seule fois, jamais réinterprété.
    assert "Ana {entreprise} {0.__class__}" in texte
    assert texte.rstrip().endswith("Kianda Lda")
    if type_courrier == "convocation":
        nom = t("fuseau_heure_de", lang).replace("{ville}", "Luanda")
        assert f"14:00 ({nom})" in texte and "Rua 1, Luanda" in texte
        assert "Africa/Luanda" not in texte
        assert t("entretien_mode_sur_place", lang) in texte
        assert not re.search(r"\d{4}-\d{2}-\d{2}", texte)  # jamais une date 2026-12-20
    # Plus aucun marqueur du modèle.
    assert not re.search(r"\{(offre|date|heure|fuseau|duree|mode|lieu)\}", texte)


def test_convocation_sans_entretien_prevu(app, donnees):
    with app.app_context(), pytest.raises(SansEntretienPrevu):
        preparer_courrier("convocation", db.session.get(Candidate, donnees["sans"]), "pt")


def test_entretien_annule_ou_passe_ne_compte_pas(app, donnees):
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["sans"])
        candidat.entretiens.append(Interview(debut=FUTUR, duree_minutes=30, mode="visio", statut="annule"))
        candidat.entretiens.append(Interview(debut=datetime(2020, 1, 1), duree_minutes=30, mode="visio"))
        db.session.commit()
        with pytest.raises(SansEntretienPrevu):
            preparer_courrier("convocation", candidat, "pt")


# --- Pages ---------------------------------------------------------------------------------


def test_page_prerempli_dans_la_langue_du_candidat(client, donnees):
    se_connecter(client, RH)
    html = client.get(f"/pt/espace/candidats/{donnees['ana']}/courrier/refus").get_data(as_text=True)
    assert str(escape(t("courrier_refus_subject", "fr").replace("{offre}", "Contabilista"))) in html
    assert 'lang="fr"' in html
    # Le nom est affiché échappé (jamais comme du HTML).
    assert "Ana {entreprise} {0.__class__}" in html


def test_changer_de_langue(client, donnees):
    se_connecter(client, RH)
    html = client.get(f"/pt/espace/candidats/{donnees['ana']}/courrier/refus?langue=en").get_data(as_text=True)
    assert "Your application: Contabilista" in html


def test_page_convocation_sans_entretien(client, donnees):
    se_connecter(client, RH)
    html = client.get(f"/pt/espace/candidats/{donnees['sans']}/courrier/convocation").get_data(as_text=True)
    assert str(escape(t("courrier_no_interview", "pt"))) in html
    assert 'name="texte"' not in html


def test_type_inconnu_404(client, donnees):
    se_connecter(client, RH)
    assert client.get(f"/pt/espace/candidats/{donnees['ana']}/courrier/licenciement").status_code == 404


# --- Envoi -----------------------------------------------------------------------------------


def test_le_texte_relu_est_envoye(app, client, donnees, courriels):
    se_connecter(client, RH)
    reponse = envoyer(client, donnees["ana"], "refus")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("#courriers")
    (message,) = courriels
    assert message["To"] == "cand@exemple.test"
    assert message["Subject"] == "Objet relu"
    assert message["Reply-To"] == RH
    assert message.get_content().strip() == "Texte relu et modifié"
    assert historique(app) == [("refus", "fr")]
    # Envoyer un refus ne change pas le statut.
    assert statut(app, donnees["ana"]) == "recu"


def test_historique_sans_contenu_affiche(client, donnees, courriels):
    se_connecter(client, RH)
    envoyer(client, donnees["ana"], "convocation", texte="Contenu secret du courrier")
    html = client.get(f"/pt/espace/candidats/{donnees['ana']}").get_data(as_text=True)
    assert str(escape(t("courrier_history_title", "pt"))) in html
    assert "Contenu secret du courrier" not in html


def test_convocation_sans_entretien_refusee(app, client, donnees, courriels):
    se_connecter(client, RH)
    assert envoyer(client, donnees["sans"], "convocation").status_code == 400
    assert courriels == [] and historique(app) == []


@pytest.mark.parametrize("champs,cle", [
    ({"sujet": ""}, "courrier_error_subject"),
    ({"sujet": "x" * 201}, "courrier_error_subject_long"),
    ({"texte": "   "}, "courrier_error_text"),
    ({"texte": "x" * 5001}, "courrier_error_text_long"),
])
def test_saisie_invalide(app, client, donnees, courriels, champs, cle):
    se_connecter(client, RH)
    reponse = envoyer(client, donnees["ana"], "refus", **champs)
    assert reponse.status_code == 400
    assert str(escape(t(cle, "pt"))).split("{")[0] in reponse.get_data(as_text=True)
    assert courriels == [] and historique(app) == []


def test_injection_d_en_tete_dans_le_sujet(client, donnees, courriels):
    se_connecter(client, RH)
    envoyer(client, donnees["ana"], "refus", sujet="Objet\nBcc: cache@exemple.test")
    assert courriels[0]["Bcc"] is None


def test_langue_invalide_remplacee_par_celle_du_candidat(app, client, donnees, courriels):
    se_connecter(client, RH)
    envoyer(client, donnees["ana"], "refus", langue="de")
    assert historique(app) == [("refus", "fr")]


# --- Sécurité ------------------------------------------------------------------------------


def test_isolation(app, client, donnees, courriels):
    se_connecter(client, RH_AUTRE)
    assert client.get(f"/pt/espace/candidats/{donnees['ana']}/courrier/refus").status_code == 404
    assert envoyer(client, donnees["ana"], "refus").status_code == 404
    assert courriels == []


def test_admin_403(client, donnees):
    se_connecter(client, ADMIN)
    assert client.get(f"/pt/espace/candidats/{donnees['ana']}/courrier/refus").status_code == 403


def test_sans_csrf(app, client, donnees, courriels):
    se_connecter(client, RH)
    reponse = client.post(f"/pt/espace/candidats/{donnees['ana']}/courrier/refus",
                          data={"langue": "fr", "sujet": "S", "texte": "T"})
    assert reponse.status_code == 400
    assert courriels == []


def test_supprimer_le_candidat_supprime_l_historique(app, client, donnees, courriels):
    from app.cv import enregistrer_cv

    with app.app_context():
        candidat = db.session.get(Candidate, donnees["ana"])
        candidat.cv_fichier = enregistrer_cv(b"%PDF-1.4 ana")
        db.session.commit()
    se_connecter(client, RH)
    envoyer(client, donnees["ana"], "refus")
    client.post(f"/pt/espace/candidats/{donnees['ana']}/supprimer", data={"csrf_token": jeton(client)})
    assert historique(app) == []


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("type_courrier", ["convocation", "refus"])
def test_page_accessible(client, donnees, lang, type_courrier):
    se_connecter(client, RH)
    html = client.get(f"/{lang}/espace/candidats/{donnees['ana']}/courrier/{type_courrier}").get_data(as_text=True)
    assert html.count("<h1") == 1
    assert '<label class="form-label" for="letter-subject">' in html


@pytest.mark.parametrize("lang, attendu", [
    ("pt", "Data: terça-feira, 13 de janeiro de 2099\nHora: 14:00"),
    ("fr", "Date : mardi 13 janvier 2099\nHeure : 14:00"),
    ("en", "Date: Tuesday 13 January 2099\nTime: 14:00"),
])
def test_convocation_date_en_toutes_lettres(app, donnees, lang, attendu):
    """Date en toutes lettres dans la langue choisie, comme dans l'Espace (défaut de l'audit)."""
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["ana"])
        candidat.entretiens[0].debut = datetime(2099, 1, 13, 13, 0)  # 14:00 à Luanda, un mardi
        db.session.commit()
        _, texte = preparer_courrier("convocation", candidat, lang)
    assert attendu in texte
    assert "2099-01-13" not in texte
