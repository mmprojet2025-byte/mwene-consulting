"""Tests de l'interface de l'Espace Recrutement (étape 5 de la v3) : structure des
pages, accessibilité des formulaires, messages après les actions, listes vides."""

import re
from datetime import datetime, timezone
from html.parser import HTMLParser

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t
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

ADMIN = "admin@mwene.test"
RH = "rh@client.test"
RH_VIDE = "rh@vide.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Client", country=angola, fuseau_horaire="Africa/Luanda")
        vide = Company(nom="Sans offre", country=angola)
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=entreprise)
        rh_vide = User(email=RH_VIDE, company=vide)
        for compte in (admin, rh, rh_vide):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")
        offre_vide = JobOffer(company=entreprise, titre="Sem candidatos", description="D", langue="pt", devise="AOA")
        candidat = Candidate(offre=offre, nom="Ana", email="ana@exemple.test", cv_fichier="b" * 32 + ".pdf",
                             consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
                             consentement_langue="pt")
        db.session.add_all([entreprise, vide, admin, rh, rh_vide, offre, offre_vide, candidat])
        db.session.commit()
        return {
            "entreprise": entreprise.id, "admin": admin.id, "rh": rh.id, "angola": angola.id,
            "offre": offre.id, "offre_vide": offre_vide.id, "candidat": candidat.id,
            "public": offre.identifiant_public, "public_vide": offre_vide.identifiant_public,
        }


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


class Analyse(HTMLParser):
    """Relève les titres h1, les champs de formulaire et les étiquettes d'une page."""

    def __init__(self):
        super().__init__()
        self.h1 = 0
        self.champs = []
        self.labels_for = set()
        self.dans_cache = 0  # profondeur dans un bloc caché (honeypot)
        self.pile = []

    def handle_starttag(self, balise, attributs):
        attributs = dict(attributs)
        cache = "honeypot" in (attributs.get("class") or "").split()
        self.pile.append(cache)
        if cache:
            self.dans_cache += 1
        if balise == "h1":
            self.h1 += 1
        if balise == "label" and attributs.get("for"):
            self.labels_for.add(attributs["for"])
        if balise in ("input", "select", "textarea") and not self.dans_cache:
            if attributs.get("type") not in ("hidden", "submit", "button"):
                self.champs.append(attributs)
        if balise == "input":  # balise sans fermeture
            self._fermer()

    def handle_endtag(self, balise):
        self._fermer()

    def _fermer(self):
        if self.pile and self.pile.pop():
            self.dans_cache -= 1


def analyser(html):
    analyse = Analyse()
    analyse.feed(html)
    return analyse


PAGES_ENTREPRISE = [
    "/espace/tableau-de-bord",
    "/espace/mon-compte",
    "/espace/offres",
    "/espace/offres/nouvelle",
    "/espace/offres/{offre}",
    "/espace/offres/{offre}/modifier",
    "/espace/offres/{offre}/candidats",
    "/espace/offres/{offre_vide}/candidats",
    "/espace/candidats/{candidat}",
]
PAGES_ADMIN = [
    "/espace/tableau-de-bord",
    "/espace/admin",
    "/espace/admin/entreprises/{entreprise}",
    "/espace/admin/comptes/{rh}",
    "/espace/admin/pays",
    "/espace/admin/pays/{angola}",
]
PAGES_PUBLIQUES = [
    "/espace/connexion",
    "/espace/mot-de-passe-oublie",
    "/offres/{public}",
    "/offres/{public}/merci",
]


def verifier_page(html):
    analyse = analyser(html)
    # Un seul titre principal par page.
    assert analyse.h1 == 1
    # Lien « Aller au contenu » vers <main id="main-content">.
    assert 'class="skip-link" href="#main-content"' in html
    assert '<main id="main-content" tabindex="-1">' in html
    # Chaque champ visible a une étiquette (<label for>) ou un aria-label.
    sans_etiquette = [c for c in analyse.champs if c.get("id") not in analyse.labels_for and not c.get("aria-label")]
    assert sans_etiquette == []
    # Aucune date affichée « en UTC » dans l'espace.
    assert "(UTC)" not in html


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", PAGES_ENTREPRISE)
def test_pages_entreprise(client, donnees, lang, chemin):
    se_connecter(client, RH)
    reponse = client.get(f"/{lang}{chemin.format(**donnees)}")
    assert reponse.status_code == 200
    verifier_page(reponse.get_data(as_text=True))


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", PAGES_ADMIN)
def test_pages_admin(client, donnees, lang, chemin):
    se_connecter(client, ADMIN)
    reponse = client.get(f"/{lang}{chemin.format(**donnees)}")
    assert reponse.status_code == 200
    verifier_page(reponse.get_data(as_text=True))


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", PAGES_PUBLIQUES)
def test_pages_publiques(client, donnees, lang, chemin):
    reponse = client.get(f"/{lang}{chemin.format(**donnees)}")
    assert reponse.status_code == 200
    verifier_page(reponse.get_data(as_text=True))


@pytest.mark.parametrize("lang", LANGUES)
def test_menu_traduit(client, lang):
    html = client.get(f"/{lang}/").get_data(as_text=True)
    assert f'aria-label="{texte("aria_main_nav", lang)}"' in html
    assert texte("skip_to_content", lang) in html


# --- Tableau de bord ---------------------------------------------------------------------


def test_tableau_de_bord_entreprise(client, donnees):
    se_connecter(client, RH)
    html = client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert texte("dashboard_open_offers") in html
    assert texte("dashboard_recent_title") in html
    assert f"/pt/espace/candidats/{donnees['candidat']}" in html
    assert "Ana" in html


def test_tableau_de_bord_n_affiche_que_mon_entreprise(client, donnees):
    """Le compte sans offre ne voit ni les offres ni les candidats de l'autre entreprise."""
    se_connecter(client, RH_VIDE)
    html = client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert "Ana" not in html
    assert "Contabilista" not in html
    # Liste vide qui guide : premiers pas.
    assert texte("dashboard_first_steps_title") in html
    assert texte("offres_create_first") in html


def test_tableau_de_bord_admin(client, donnees):
    se_connecter(client, ADMIN)
    html = client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert "/pt/espace/admin/pays" in html
    assert texte("dashboard_recent_title") not in html


# --- Listes vides ----------------------------------------------------------------------------


def test_liste_d_offres_vide(client, donnees):
    se_connecter(client, RH_VIDE)
    html = client.get("/pt/espace/offres").get_data(as_text=True)
    assert texte("offres_none_hint") in html
    assert texte("offres_create_first") in html


def test_liste_de_candidats_vide_donne_le_lien_public(client, donnees):
    se_connecter(client, RH)
    html = client.get(f"/pt/espace/offres/{donnees['offre_vide']}/candidats").get_data(as_text=True)
    assert texte("candidats_none_share") in html
    assert f"/pt/offres/{donnees['public_vide']}" in html


def test_liste_de_candidats_vide_offre_fermee(client, donnees):
    se_connecter(client, RH)
    client.post(f"/pt/espace/offres/{donnees['offre_vide']}/fermer", data={"csrf_token": jeton(client)})
    html = client.get(f"/pt/espace/offres/{donnees['offre_vide']}/candidats").get_data(as_text=True)
    assert texte("candidats_none_closed") in html


# --- Messages après chaque action ----------------------------------------------------------


ACTIONS = [
    ("/espace/offres/nouvelle", {"titre": "Nova", "description": "Texto", "langue": "pt", "salaire": "", "lieu": "Luanda", "type_contrat": "cdi", "temps_travail": "plein"}, "offres_created"),
    ("/espace/offres/{offre}/modifier", {"titre": "Contabilista", "description": "Novo", "langue": "pt", "salaire": "", "lieu": "Luanda", "type_contrat": "cdi", "temps_travail": "plein"}, "offres_updated"),
    ("/espace/offres/{offre}/fermer", {}, "offres_closed"),
    ("/espace/candidats/{candidat}/statut", {"statut": "entretien"}, "candidats_status_updated"),
    ("/espace/offres/{offre_vide}/supprimer", {}, "offres_deleted"),
]


@pytest.mark.parametrize("chemin,formulaire,cle", ACTIONS)
def test_message_apres_chaque_action(client, donnees, chemin, formulaire, cle):
    se_connecter(client, RH)
    reponse = client.post(f"/pt{chemin.format(**donnees)}", data={**formulaire, "csrf_token": jeton(client)},
                          follow_redirects=True)
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 200
    assert f'role="status"><p>{texte(cle)}</p>' in html


# --- Erreurs de saisie accessibles ------------------------------------------------------------


def test_champs_en_erreur_signales(client, donnees):
    se_connecter(client, RH)
    reponse = client.post("/pt/espace/offres/nouvelle",
                          data={"titre": "", "description": "Texto", "langue": "pt", "salaire": "abc",
                                "csrf_token": jeton(client)})
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert 'data-focus="" id="form-errors" role="alert" tabindex="-1"' in html
    titre = re.search(r'<input[^>]*id="offer-title-input"[^>]*>', html).group(0)
    assert 'aria-invalid="true"' in titre
    assert 'aria-describedby="form-errors"' in titre
    salaire = re.search(r'<input[^>]*id="offer-salary"[^>]*>', html).group(0)
    assert 'aria-describedby="offer-salary-hint form-errors"' in salaire
    # La description, elle, n'est pas en erreur.
    description = re.search(r'<textarea[^>]*id="offer-description"[^>]*>', html).group(0)
    assert "aria-invalid" not in description


def test_champ_sans_erreur_garde_son_aide(client, donnees):
    se_connecter(client, RH)
    html = client.get("/pt/espace/offres/nouvelle").get_data(as_text=True)
    salaire = re.search(r'<input[^>]*id="offer-salary"[^>]*>', html).group(0)
    assert 'aria-describedby="offer-salary-hint"' in salaire
    assert "aria-invalid" not in salaire


def test_candidature_en_erreur_signale_la_case(client, donnees):
    adresse = f"/pt/offres/{donnees['public']}"
    reponse = client.post(adresse, data={"nom": "X", "email": "x@exemple.test", "csrf_token": jeton(client, adresse)})
    assert reponse.status_code == 400
    case = re.search(r'<input[^>]*id="apply-consent"[^>]*>', reponse.get_data(as_text=True)).group(0)
    assert 'aria-invalid="true"' in case


def test_style_des_cibles_tactiles():
    """Boutons et champs d'au moins 44 px de haut dans l'espace (téléphone)."""
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "style.css").read_text(encoding="utf-8")
    assert ".espace .btn, .espace .form-control { min-height: 44px; }" in css
    assert ".skip-link:focus" in css
