"""Offres : lieu, type de contrat, temps de travail et date limite (finalisation, point 4).

Après la date limite (dernier jour inclus, dans le fuseau de l'entreprise), l'offre
est fermée automatiquement : plus de candidature.
"""

import io
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from markupsafe import escape

from app.fuseaux import heure_locale
from app.i18n import LANGUES, t
from app.models import (
    OFFRE_FERMEE,
    OFFRE_OUVERTE,
    TEMPS_TRAVAIL,
    TYPES_CONTRAT,
    ActionLog,
    Candidate,
    Company,
    Country,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)
from app.offres import fermer_offres_expirees

ADMIN = "admin@mwene.test"
RH_A = "rh@entreprise-a.test"
RH_B = "rh@entreprise-b.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice
FORMULAIRE = {"titre": "Contabilista", "description": "Contabilidade.", "langue": "pt", "salaire": "",
              "lieu": "Luanda", "type_contrat": "cdd", "temps_travail": "partiel"}


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


def aujourd_hui_a_luanda():
    return heure_locale(datetime.now(timezone.utc), "Africa/Luanda").date()


@pytest.fixture
def donnees(app):
    """A (Luanda) avec une offre complète, une ancienne offre sans les nouveaux champs et
    une offre ouverte dont la date limite était hier ; B avec un compte."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        a = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        b = Company(nom="Entreprise B", country=angola)
        comptes = [User(email=ADMIN, is_admin=True), User(email=RH_A, company=a), User(email=RH_B, company=b)]
        for compte in comptes:
            compte.set_password(MOT_DE_PASSE)
        hier = aujourd_hui_a_luanda() - timedelta(days=1)
        complete = JobOffer(company=a, titre="Jurista", description="Direito.", langue="pt", devise="AOA",
                            lieu="Benguela", type_contrat="cdi", temps_travail="plein",
                            date_limite=date(2099, 6, 30))
        ancienne = JobOffer(company=a, titre="Ancienne", description="Avant le point 4.", langue="pt", devise="AOA")
        expiree = JobOffer(company=a, titre="Expirée", description="Date passée.", langue="pt", devise="AOA",
                           lieu="Luanda", type_contrat="stage", temps_travail="plein", date_limite=hier)
        db.session.add_all([a, b, *comptes, complete, ancienne, expiree])
        db.session.commit()
        return {"complete": complete.id, "complete_public": complete.identifiant_public,
                "ancienne_public": ancienne.identifiant_public, "ancienne": ancienne.id,
                "expiree": expiree.id, "expiree_public": expiree.identifiant_public, "a": a.id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def poster(client, chemin, formulaire=None):
    return client.post(f"/pt/espace{chemin}", data={**(formulaire or {}), "csrf_token": jeton(client)})


def offre(app, id_offre):
    with app.app_context():
        objet = db.session.get(JobOffer, id_offre)
        db.session.expunge(objet)
        return objet


def statut(app, id_offre):
    return offre(app, id_offre).statut


def postuler(client, identifiant, page_du_jeton="/pt/espace/connexion"):
    """Le jeton CSRF est celui de la session : on le prend sur une autre page, pour
    envoyer le formulaire sans visiter d'abord la page de l'offre."""
    adresse = f"/pt/offres/{identifiant}"
    page = client.get(page_du_jeton).get_data(as_text=True)
    jeton_page = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)
    return client.post(adresse, data={
        "nom": "Ana", "email": "ana@exemple.test", "consentement": "oui",
        "cv": (io.BytesIO(b"%PDF-1.4 cv"), "cv.pdf"), "csrf_token": jeton_page,
    }, content_type="multipart/form-data")


# --- Formulaire -------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_formulaire_avec_les_nouveaux_champs(client, donnees, lang):
    se_connecter(client, RH_A)
    html = client.get(f"/{lang}/espace/offres/nouvelle").get_data(as_text=True)
    for cle in ("offres_place_label", "offres_contract_label", "offres_working_time_label", "offres_deadline_label"):
        assert texte(cle, lang) in html
    for code in TYPES_CONTRAT:
        assert f'<option value="{code}">{texte("offres_contract_" + code, lang)}</option>' in html
    for code in TEMPS_TRAVAIL:
        assert f'<option value="{code}">{texte("offres_time_" + code, lang)}</option>' in html
    # Date limite : pas avant aujourd'hui (heure de Luanda), rappel du fuseau en clair.
    assert f'min="{aujourd_hui_a_luanda().isoformat()}"' in html
    assert "Africa/Luanda" not in html


def test_creation_avec_tous_les_champs(app, client, donnees):
    se_connecter(client, RH_A)
    limite = (aujourd_hui_a_luanda() + timedelta(days=10)).isoformat()
    reponse = poster(client, "/offres/nouvelle", {**FORMULAIRE, "date_limite": limite})
    assert reponse.status_code == 302
    nouvelle = offre(app, int(reponse.headers["Location"].rsplit("/", 1)[1]))
    assert (nouvelle.lieu, nouvelle.type_contrat, nouvelle.temps_travail, nouvelle.date_limite.isoformat()) == (
        "Luanda", "cdd", "partiel", limite)


def test_date_limite_facultative_et_aujourd_hui_accepte(app, client, donnees):
    se_connecter(client, RH_A)
    assert poster(client, "/offres/nouvelle", FORMULAIRE).status_code == 302
    reponse = poster(client, "/offres/nouvelle", {**FORMULAIRE, "date_limite": aujourd_hui_a_luanda().isoformat()})
    assert reponse.status_code == 302


@pytest.mark.parametrize("modifs, cle", [
    ({"lieu": "  "}, "offres_error_place"),
    ({"lieu": "x" * 201}, "offres_error_place_long"),
    ({"type_contrat": "freelance"}, "offres_error_contract"),
    ({"type_contrat": ""}, "offres_error_contract"),
    ({"temps_travail": "mi-temps"}, "offres_error_working_time"),
    ({"date_limite": "31/12/2099"}, "offres_error_deadline"),
    ({"date_limite": "2099-02-30"}, "offres_error_deadline"),
    ({"date_limite": "2000-01-01"}, "offres_error_deadline_past"),
])
def test_saisies_invalides(app, client, donnees, modifs, cle):
    se_connecter(client, RH_A)
    with app.app_context():
        avant = db.session.scalar(db.select(db.func.count(JobOffer.id)))
    reponse = poster(client, "/offres/nouvelle", {**FORMULAIRE, **modifs})
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert texte(cle).replace("{max}", "200") in html
    assert 'value="Contabilista"' in html  # saisie gardée
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(JobOffer.id))) == avant


def test_modification_pre_remplie(client, donnees):
    se_connecter(client, RH_A)
    html = client.get(f"/pt/espace/offres/{donnees['complete']}/modifier").get_data(as_text=True)
    assert 'value="Benguela"' in html and 'value="2099-06-30"' in html
    assert '<option value="cdi" selected="">' in html and '<option value="plein" selected="">' in html


def test_ancienne_offre_doit_etre_completee_a_la_modification(client, donnees):
    se_connecter(client, RH_A)
    reponse = poster(client, f"/offres/{donnees['ancienne']}/modifier",
                     {"titre": "Ancienne", "description": "Texte", "langue": "pt", "salaire": ""})
    assert reponse.status_code == 400
    assert texte("offres_error_place") in reponse.get_data(as_text=True)


def test_brouillon_sans_les_nouveaux_champs(client, donnees):
    """Le brouillon de l'IA (mode démo) ne demande que le titre."""
    se_connecter(client, RH_A)
    reponse = poster(client, "/offres/nouvelle/brouillon", {"titre": "Contabilista", "description": "", "langue": "pt"})
    assert reponse.status_code == 200


# --- Affichage --------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_page_publique_affiche_les_champs(client, donnees, lang):
    html = client.get(f"/{lang}/offres/{donnees['complete_public']}").get_data(as_text=True)
    assert "<dd>Benguela</dd>" in html
    assert f"<dd>{texte('offres_contract_cdi', lang)}</dd>" in html
    assert f"<dd>{texte('offres_time_plein', lang)}</dd>" in html
    assert texte("offres_deadline_label", lang) in html
    assert '<time datetime="2099-06-30">' in html
    assert {"pt": "30 de junho", "fr": "30 juin", "en": "30 June"}[lang] in html
    assert {"pt": "hora de Luanda", "fr": "heure de Luanda", "en": "Luanda time"}[lang] in html


@pytest.mark.parametrize("lang", LANGUES)
def test_ancienne_offre_non_precise(client, donnees, lang):
    html = client.get(f"/{lang}/offres/{donnees['ancienne_public']}").get_data(as_text=True)
    for cle in ("offres_place_label", "offres_contract_label", "offres_working_time_label"):
        assert f"<dt>{texte(cle, lang)}</dt>\n<dd>{texte('offres_not_specified', lang)}</dd>" in html
    assert f"<dd>{texte('offres_deadline_none', lang)}</dd>" in html


def test_page_de_l_offre_dans_l_espace(client, donnees):
    se_connecter(client, RH_A)
    html = client.get(f"/fr/espace/offres/{donnees['complete']}").get_data(as_text=True)
    assert "<dd>Benguela</dd>" in html and f"<dd>{texte('offres_contract_cdi', 'fr')}</dd>" in html


# --- Fermeture automatique ----------------------------------------------------------------


def test_fermeture_le_lendemain_a_minuit_heure_de_luanda(app, donnees):
    """Date limite le 30 juin : à 23:30 à Luanda (22:30 UTC), encore ouverte ;
    à 00:30 le 1er juillet à Luanda (23:30 UTC le 30 juin), fermée."""
    with app.app_context():
        o = db.session.get(JobOffer, donnees["complete"])
        o.date_limite = date(2030, 6, 30)
        db.session.commit()
        assert fermer_offres_expirees(maintenant=datetime(2030, 6, 30, 22, 30, tzinfo=timezone.utc)) == 1  # l'expirée
        assert db.session.get(JobOffer, donnees["complete"]).statut == OFFRE_OUVERTE
        assert fermer_offres_expirees(maintenant=datetime(2030, 6, 30, 23, 30, tzinfo=timezone.utc)) == 1
        assert db.session.get(JobOffer, donnees["complete"]).statut == OFFRE_FERMEE
        lignes = db.session.execute(db.select(ActionLog).filter_by(action="offre_fermee_auto")).scalars().all()
        assert len(lignes) == 2 and all(ligne.compte_id is None for ligne in lignes)


def test_candidature_refusee_apres_la_date_limite(app, client, donnees):
    reponse = postuler(client, donnees["expiree_public"])
    assert reponse.status_code == 410
    assert statut(app, donnees["expiree"]) == OFFRE_FERMEE
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Candidate.id))) == 0


def test_page_publique_apres_la_date_limite_sans_formulaire(app, client, donnees):
    html = client.get(f"/pt/offres/{donnees['expiree_public']}").get_data(as_text=True)
    assert 'enctype="multipart/form-data"' not in html
    assert texte("offres_status_fermee") in html


def test_candidature_acceptee_avant_la_date_limite(client, donnees):
    assert postuler(client, donnees["complete_public"]).status_code == 302


def test_visite_de_l_espace_ferme_l_offre_auteur_automatique(app, client, donnees):
    se_connecter(client, RH_A)
    assert statut(app, donnees["expiree"]) == OFFRE_OUVERTE
    client.get("/pt/espace/tableau-de-bord")
    assert statut(app, donnees["expiree"]) == OFFRE_FERMEE
    html = client.get(f"/fr/espace/offres/{donnees['expiree']}").get_data(as_text=True)
    bloc = html[html.index('id="historique"'):]
    assert texte("historique_action_offre_fermee_auto", "fr") in bloc
    assert texte("historique_auteur_systeme", "fr") in bloc and RH_A not in bloc


def test_rouvrir_demande_de_changer_la_date(app, client, donnees):
    se_connecter(client, RH_A)
    reponse = poster(client, f"/offres/{donnees['expiree']}/rouvrir")
    assert reponse.status_code == 400
    assert texte("offres_error_reopen_deadline") in reponse.get_data(as_text=True)
    assert statut(app, donnees["expiree"]) == OFFRE_FERMEE
    # Avec une nouvelle date limite, l'offre peut être rouverte.
    nouvelle = (aujourd_hui_a_luanda() + timedelta(days=5)).isoformat()
    poster(client, f"/offres/{donnees['expiree']}/modifier",
           {**FORMULAIRE, "titre": "Expirée", "date_limite": nouvelle})
    assert poster(client, f"/offres/{donnees['expiree']}/rouvrir").status_code == 302
    assert statut(app, donnees["expiree"]) == OFFRE_OUVERTE


def test_commande_fermer_offres_expirees(app, donnees):
    resultat = app.test_cli_runner().invoke(args=["fermer-offres-expirees"])
    assert resultat.exit_code == 0
    assert "Offres fermées : 1" in resultat.output
    assert statut(app, donnees["expiree"]) == OFFRE_FERMEE
    assert app.test_cli_runner().invoke(args=["fermer-offres-expirees"]).output.strip() == "Offres fermées : 0"


# --- Isolation et 403 ---------------------------------------------------------------------


def test_isolation(app, client, donnees):
    """B ne peut pas modifier l'offre de A, et ses visites ne ferment pas les offres de A."""
    se_connecter(client, RH_B)
    reponse = poster(client, f"/offres/{donnees['complete']}/modifier", {**FORMULAIRE, "lieu": "Pirate"})
    assert reponse.status_code == 404
    assert offre(app, donnees["complete"]).lieu == "Benguela"
    client.get("/pt/espace/offres")
    assert statut(app, donnees["expiree"]) == OFFRE_OUVERTE


def test_administrateur_sans_acces_consultant_recoit_403(client, donnees):
    se_connecter(client, ADMIN)
    assert poster(client, "/offres/nouvelle", FORMULAIRE).status_code == 403
    assert client.get("/pt/espace/offres/nouvelle").status_code == 403
