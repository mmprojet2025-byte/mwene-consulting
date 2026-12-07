"""Tests du suivi de sa candidature par le candidat, avec un lien secret (étape 9 de la v3)."""

import hashlib
import io
import os
import re
from datetime import datetime, timedelta, timezone

import pytest
from markupsafe import escape

from app.cv import chemin_cv
from app.i18n import LANGUES, t
from app.models import (
    Candidate,
    Company,
    Country,
    CvAnalysis,
    Interview,
    JobOffer,
    SentLetter,
    User,
    ajouter_pays_initiaux,
    db,
)
from app.suivi.routes import STATUTS_POUR_LE_CANDIDAT

MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        rh = User(email="rh@client.test", company=entreprise)
        rh.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")
        db.session.add_all([entreprise, rh, offre])
        db.session.commit()
        return {"public": offre.identifiant_public}


def jeton_csrf(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def postuler(client, identifiant, lang="fr"):
    adresse = f"/{lang}/offres/{identifiant}"
    return client.post(adresse, data={
        "nom": "Ana", "email": "ana@exemple.test", "consentement": "oui",
        "cv": (io.BytesIO(b"%PDF-1.4 cv"), "cv.pdf"), "csrf_token": jeton_csrf(client, adresse),
    }, content_type="multipart/form-data")


@pytest.fixture
def lien(client, donnees, courriels):
    """Postule et renvoie le chemin du lien de suivi (/fr/suivi/<jeton>) reçu par e-mail."""
    postuler(client, donnees["public"])
    confirmation = next(m for m in courriels if m["To"] == "ana@exemple.test")
    adresse = re.search(r"https?://\S+/fr/suivi/\S+", confirmation.get_content()).group(0)
    return adresse.split("localhost", 1)[1]


def candidat(app):
    with app.app_context():
        objet = db.session.execute(db.select(Candidate)).scalar_one_or_none()
        if objet is not None:
            db.session.expunge(objet)
        return objet


# --- Lien de suivi ---------------------------------------------------------------------------


def test_lien_dans_l_email_et_sur_la_page_merci(client, donnees, courriels):
    reponse = postuler(client, donnees["public"])
    merci = client.get(reponse.headers["Location"])
    html = merci.get_data(as_text=True)
    confirmation = next(m for m in courriels if m["To"] == "ana@exemple.test").get_content()
    lien = re.search(r"https?://\S+/fr/suivi/\S+", confirmation).group(0)
    assert lien in html
    assert merci.headers["Cache-Control"] == "no-store"
    assert merci.headers["Referrer-Policy"] == "no-referrer"
    # Montré une seule fois : plus là au rechargement.
    assert lien not in client.get(reponse.headers["Location"]).get_data(as_text=True)


def test_lien_jamais_dans_l_alerte_a_l_entreprise(client, donnees, courriels):
    postuler(client, donnees["public"])
    alerte = next(m for m in courriels if m["To"] == "rh@client.test").get_content()
    assert "/suivi/" not in alerte


def test_jeton_jamais_en_clair_dans_la_base(app, lien):
    jeton = lien.rsplit("/", 1)[1]
    enregistre = candidat(app)
    assert enregistre.suivi_empreinte == hashlib.sha256(jeton.encode()).hexdigest()
    assert jeton not in repr(vars(enregistre))
    assert len(jeton) >= 43  # 32 octets aléatoires


# --- Page de suivi ---------------------------------------------------------------------------


def test_page_de_suivi(client, lien):
    reponse = client.get(lien)
    assert reponse.status_code == 200
    html = reponse.get_data(as_text=True)
    assert "Contabilista" in html and "Kianda Lda" in html
    assert str(escape(t("suivi_status_recue", "fr"))) in html
    assert '<meta content="noindex, nofollow" name="robots"/>' in html
    assert reponse.headers["Cache-Control"] == "no-store"
    assert reponse.headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.parametrize("statut_interne", list(STATUTS_POUR_LE_CANDIDAT))
def test_statut_simplifie(app, client, lien, statut_interne):
    with app.app_context():
        objet = db.session.execute(db.select(Candidate)).scalar_one()
        objet.statut = statut_interne
        objet.analyse = CvAnalysis(resume="Résumé confidentiel de l'IA", points_correspondants=["Point IA"],
                                   points_manquants=[], mode="demo", langue="pt")
        db.session.commit()
    html = client.get(lien).get_data(as_text=True)
    assert str(escape(t(f"suivi_status_{STATUTS_POUR_LE_CANDIDAT[statut_interne]}", "fr"))) in html
    # Jamais le libellé interne, ni l'analyse.
    if statut_interne in ("refuse", "retenu"):
        assert str(escape(t(f"candidats_status_{statut_interne}", "fr"))) not in html
    assert "Résumé confidentiel" not in html and "Point IA" not in html


def test_prochain_entretien_affiche(app, client, lien):
    futur = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=5)
    with app.app_context():
        objet = db.session.execute(db.select(Candidate)).scalar_one()
        objet.entretiens.append(Interview(debut=futur.replace(hour=9, minute=0, second=0), duree_minutes=30, mode="visio"))
        db.session.commit()
    html = client.get(lien).get_data(as_text=True)
    mois = t("date_mois", "fr").split("|")[futur.month - 1]
    assert f"{futur.day} {mois}" in html and ", 10:00 (heure de Luanda)" in html
    assert "Africa/Luanda" not in html


@pytest.mark.parametrize("lang", LANGUES)
def test_page_traduite(client, lien, lang):
    html = client.get(lien.replace("/fr/", f"/{lang}/", 1)).get_data(as_text=True)
    assert str(escape(t("suivi_title", lang))) in html
    assert html.count("<h1") == 1


@pytest.mark.parametrize("faux", ["abc", "x" * 43, "x" * 500])
def test_jeton_faux_404(client, lien, faux):
    reponse = client.get(f"/fr/suivi/{faux}")
    assert reponse.status_code == 404


def test_limite_de_requetes(client, lien):
    for _ in range(30):
        client.get("/fr/suivi/inconnu")
    assert client.get(lien).status_code == 429


# --- Retirer sa candidature ------------------------------------------------------------------


def test_retirer_supprime_tout(app, client, lien):
    with app.app_context():
        objet = db.session.execute(db.select(Candidate)).scalar_one()
        fichier = chemin_cv(objet.cv_fichier)
        objet.entretiens.append(Interview(debut=datetime(2099, 1, 1), duree_minutes=30, mode="visio"))
        objet.courriers.append(SentLetter(type="refus", langue="fr"))
        db.session.commit()
    assert os.path.exists(fichier)
    reponse = client.post(f"{lien}/retirer", data={"csrf_token": jeton_csrf(client, lien)})
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/fr/suivi/retiree")
    assert client.get(reponse.headers["Location"]).status_code == 200
    assert candidat(app) is None
    assert not os.path.exists(fichier)
    with app.app_context():
        for modele in (Interview, SentLetter, CvAnalysis):
            assert db.session.scalar(db.select(db.func.count(modele.id))) == 0
    # Le lien ne mène plus à rien.
    assert client.get(lien).status_code == 404


def test_retirer_sans_csrf(app, client, lien):
    assert client.post(f"{lien}/retirer").status_code == 400
    assert candidat(app) is not None


def test_retirer_en_get_405(client, lien):
    assert client.get(f"{lien}/retirer").status_code == 405


def test_retirer_avec_un_faux_jeton(app, client, lien):
    reponse = client.post("/fr/suivi/faux/retirer", data={"csrf_token": jeton_csrf(client, lien)})
    assert reponse.status_code == 404
    assert candidat(app) is not None


def test_candidature_supprimee_par_l_entreprise(app, client, lien):
    from app.conservation import supprimer_candidature

    with app.app_context():
        supprimer_candidature(db.session.execute(db.select(Candidate)).scalar_one())
    assert client.get(lien).status_code == 404


def test_ancienne_candidature_sans_lien(app, client, donnees):
    """Une candidature d'avant la v3 n'a pas d'empreinte : aucun jeton ne la trouve."""
    with app.app_context():
        offre = db.session.execute(db.select(JobOffer)).scalar_one()
        db.session.add(Candidate(offre=offre, nom="Old", email="old@exemple.test", cv_fichier="c" * 32 + ".pdf",
                                 consentement_le=datetime.now(timezone.utc), consentement_version="1",
                                 consentement_langue="pt"))
        db.session.commit()
    assert client.get("/fr/suivi/None").status_code == 404


@pytest.mark.parametrize("lang", LANGUES)
def test_page_merci_bouton_copier_le_lien(client, donnees, courriels, lang):
    reponse = postuler(client, donnees["public"], lang=lang)
    html = client.get(reponse.headers["Location"]).get_data(as_text=True)
    confirmation = next(m for m in courriels if m["To"] == "ana@exemple.test").get_content()
    lien = re.search(rf"https?://\S+/{lang}/suivi/\S+", confirmation).group(0)
    # Champ en lecture seule (sans JavaScript) + bouton « Copier » (affiché par main.js).
    assert f'<label class="form-label" for="tracking-link">{escape(t("suivi_link_label", lang))}</label>' in html
    assert f'id="tracking-link" readonly="" type="url" value="{lien}"' in html
    assert 'data-copier="tracking-link"' in html and str(escape(t("dashboard_copy_link", lang))) in html
    assert html.count(lien) == 1
