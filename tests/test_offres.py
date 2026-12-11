"""Tests des offres d'emploi (étape 10), surtout l'isolation entre entreprises."""

import re

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t
from app.models import Company, Country, JobOffer, User, ajouter_pays_initiaux, db

ADMIN = "admin@mwene.test"
RH_A = "rh@entreprise-a.test"
RH_B = "rh@entreprise-b.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice

OFFRE_VALIDE = {
    "titre": "Contabilista",
    "description": "Gestão da contabilidade.\nExperiência de 3 anos.",
    "langue": "pt",
    "salaire": "",
    # Point 4 de la finalisation : champs obligatoires.
    "lieu": "Luanda",
    "type_contrat": "cdi",
    "temps_travail": "plein",
}


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def donnees(app):
    """Angola, deux entreprises A et B (un compte chacune), un administrateur,
    et une offre ouverte de l'entreprise A."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        a = Company(nom="Entreprise A", country=angola)
        b = Company(nom="Entreprise B", country=angola)
        comptes = [
            User(email=ADMIN, is_admin=True),
            User(email=RH_A, company=a),
            User(email=RH_B, company=b),
        ]
        for compte in comptes:
            compte.set_password(MOT_DE_PASSE)
        offre_a = JobOffer(
            company=a, titre="Offre secrète de A", description="Texte de A",
            langue="pt", salaire=200000, devise="AOA",
        )
        db.session.add_all([a, b, offre_a, *comptes])
        db.session.commit()
        return {"a": a.id, "b": b.id, "offre_a": offre_a.id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    """Récupère le jeton CSRF dans la page, comme le ferait un navigateur."""
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email, lang="pt"):
    adresse = f"/{lang}/espace/connexion"
    client.post(
        adresse,
        data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)},
    )


def poster(client, chemin, donnees_formulaire=None, lang="pt"):
    """Envoie un formulaire de l'espace « offres » avec un jeton CSRF valide."""
    donnees_formulaire = {**(donnees_formulaire or {}), "csrf_token": jeton(client)}
    return client.post(f"/{lang}/espace/offres{chemin}", data=donnees_formulaire)


def lire_offre(app, id_offre):
    with app.app_context():
        offre = db.session.get(JobOffer, id_offre)
        db.session.expunge(offre)  # utilisable après la fermeture du contexte
        return offre


def offres_de(app, id_entreprise):
    with app.app_context():
        return db.session.execute(
            db.select(JobOffer).filter_by(company_id=id_entreprise)
        ).scalars().all()


# --- Isolation : l'entreprise B ne voit ni ne modifie les offres de A -----------


@pytest.mark.parametrize("chemin", ["/{id}", "/{id}/modifier"])
def test_entreprise_b_recoit_404_en_lecture(client, donnees, chemin):
    se_connecter(client, RH_B)
    reponse = client.get("/pt/espace/offres" + chemin.format(id=donnees["offre_a"]))
    assert reponse.status_code == 404
    assert "Offre secrète de A" not in reponse.get_data(as_text=True)


def test_entreprise_b_recoit_404_en_modification(app, client, donnees):
    se_connecter(client, RH_B)
    reponse = poster(
        client, f"/{donnees['offre_a']}/modifier",
        {**OFFRE_VALIDE, "titre": "Modifiée par B"},
    )
    assert reponse.status_code == 404
    offre = lire_offre(app, donnees["offre_a"])
    assert offre.titre == "Offre secrète de A"
    assert offre.company_id == donnees["a"]


def test_entreprise_b_recoit_404_en_fermeture(app, client, donnees):
    se_connecter(client, RH_B)
    reponse = poster(client, f"/{donnees['offre_a']}/fermer")
    assert reponse.status_code == 404
    assert lire_offre(app, donnees["offre_a"]).est_ouverte


def test_liste_ne_montre_que_mes_offres(client, donnees):
    se_connecter(client, RH_B)
    html = client.get("/pt/espace/offres").get_data(as_text=True)
    assert "Offre secrète de A" not in html
    assert texte("offres_none") in html

    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client)})
    se_connecter(client, RH_A)
    assert "Offre secrète de A" in client.get("/pt/espace/offres").get_data(as_text=True)


def test_offre_inexistante_404(client, donnees):
    se_connecter(client, RH_A)
    assert client.get("/pt/espace/offres/99999").status_code == 404


def test_formulaire_ne_peut_pas_choisir_l_entreprise(app, client, donnees):
    """Un champ company_id ajouté à la main est ignoré : l'offre va à mon entreprise."""
    se_connecter(client, RH_B)
    poster(client, "/nouvelle", {**OFFRE_VALIDE, "titre": "Offre de B", "company_id": donnees["a"]})
    assert [o.titre for o in offres_de(app, donnees["b"])] == ["Offre de B"]
    assert [o.titre for o in offres_de(app, donnees["a"])] == ["Offre secrète de A"]


# --- Qui peut accéder ? ---------------------------------------------------------


@pytest.mark.parametrize(
    "chemin", ["/pt/espace/offres", "/pt/espace/offres/nouvelle", "/pt/espace/offres/1"]
)
def test_sans_connexion_redirige_vers_la_connexion(client, donnees, chemin):
    reponse = client.get(chemin)
    assert reponse.status_code == 302
    assert reponse.headers["Location"].startswith("/pt/espace/connexion")


@pytest.mark.parametrize("lang", LANGUES)
def test_administrateur_recoit_403(client, donnees, lang):
    """Un administrateur Mwene n'a pas d'entreprise : il ne gère pas d'offres."""
    se_connecter(client, ADMIN, lang=lang)
    reponse = client.get(f"/{lang}/espace/offres")
    assert reponse.status_code == 403
    assert texte("offres_company_only_text", lang) in reponse.get_data(as_text=True)
    assert client.get(f"/{lang}/espace/offres/{donnees['offre_a']}").status_code == 403


def test_lien_offres_seulement_pour_les_entreprises(client, donnees):
    se_connecter(client, RH_A)
    assert 'href="/pt/espace/offres"' in client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client)})
    se_connecter(client, ADMIN)
    assert 'href="/pt/espace/offres"' not in client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", ["", "/nouvelle", "/{id}", "/{id}/modifier"])
def test_pages_dans_les_trois_langues(client, donnees, lang, chemin):
    se_connecter(client, RH_A, lang=lang)
    reponse = client.get(f"/{lang}/espace/offres" + chemin.format(id=donnees["offre_a"]))
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 200
    assert f'<html dir="ltr" lang="{lang}">' in html
    assert '<meta content="noindex, nofollow" name="robots"/>' in html


# --- Créer, modifier, fermer ----------------------------------------------------


def test_nouvelle_offre_propose_la_langue_du_pays_et_sa_devise(client, donnees):
    se_connecter(client, RH_A, lang="fr")
    html = client.get("/fr/espace/offres/nouvelle").get_data(as_text=True)
    assert '<option value="pt" selected="">' in html  # langue par défaut de l'Angola
    assert "(AOA)" in html


def test_creer_une_offre(app, client, donnees):
    se_connecter(client, RH_B)
    reponse = poster(client, "/nouvelle", {**OFFRE_VALIDE, "salaire": " 150 000 ", "langue": "en"})
    assert reponse.status_code == 302

    [offre] = offres_de(app, donnees["b"])
    assert reponse.headers["Location"] == f"/pt/espace/offres/{offre.id}"
    assert offre.titre == "Contabilista"
    assert offre.description == OFFRE_VALIDE["description"]
    assert offre.langue == "en"
    assert offre.salaire == 150000
    assert offre.devise == "AOA"  # reprise du pays de l'entreprise
    assert offre.est_ouverte
    assert len(offre.identifiant_public) >= 20

    html = client.get(reponse.headers["Location"]).get_data(as_text=True)
    assert texte("offres_created") in html
    assert "150 000 AOA" in html


def test_salaire_facultatif(app, client, donnees):
    se_connecter(client, RH_B)
    poster(client, "/nouvelle", OFFRE_VALIDE)
    [offre] = offres_de(app, donnees["b"])
    assert offre.salaire is None
    html = client.get(f"/pt/espace/offres/{offre.id}").get_data(as_text=True)
    assert texte("offres_salary_none") in html


def test_modifier_une_offre(app, client, donnees):
    se_connecter(client, RH_A)
    id_offre = donnees["offre_a"]
    formulaire = client.get(f"/pt/espace/offres/{id_offre}/modifier").get_data(as_text=True)
    assert 'value="Offre secrète de A"' in formulaire  # champs pré-remplis
    assert 'value="200000"' in formulaire

    reponse = poster(
        client, f"/{id_offre}/modifier",
        {"titre": "Nouveau titre", "description": "Nouveau texte", "langue": "fr", "salaire": "",
         "lieu": "Luanda", "type_contrat": "cdi", "temps_travail": "plein", "devise": "EUR", "statut": "fermee"},  # ces deux champs doivent être ignorés
    )
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == f"/pt/espace/offres/{id_offre}"

    offre = lire_offre(app, id_offre)
    assert (offre.titre, offre.description, offre.langue, offre.salaire) == (
        "Nouveau titre", "Nouveau texte", "fr", None,
    )
    assert offre.devise == "AOA"
    assert offre.est_ouverte
    assert texte("offres_updated") in client.get(f"/pt/espace/offres/{id_offre}").get_data(as_text=True)


def test_fermer_une_offre(app, client, donnees):
    se_connecter(client, RH_A)
    id_offre = donnees["offre_a"]
    assert texte("offres_close") in client.get(f"/pt/espace/offres/{id_offre}").get_data(as_text=True)

    reponse = poster(client, f"/{id_offre}/fermer")
    assert reponse.status_code == 302
    assert not lire_offre(app, id_offre).est_ouverte

    html = client.get(f"/pt/espace/offres/{id_offre}").get_data(as_text=True)
    assert texte("offres_closed") in html
    assert texte("offres_status_fermee") in html
    assert texte("offres_close") not in html  # plus de bouton « Fermer »

    # Fermer une deuxième fois ne provoque pas d'erreur.
    assert poster(client, f"/{id_offre}/fermer").status_code == 302


def test_fermer_seulement_en_post(client, donnees):
    se_connecter(client, RH_A)
    assert client.get(f"/pt/espace/offres/{donnees['offre_a']}/fermer").status_code == 405


# --- Erreurs de saisie et CSRF ----------------------------------------------------


@pytest.mark.parametrize(
    "modifs, cle_erreur",
    [
        ({"titre": "   "}, "offres_error_title"),
        ({"titre": "x" * 201}, "offres_error_title_long"),
        ({"description": ""}, "offres_error_description"),
        ({"description": "x" * 20001}, "offres_error_description_long"),
        ({"langue": "de"}, "offres_error_language"),
        ({"salaire": "abc"}, "offres_error_salary"),
        ({"salaire": "-5"}, "offres_error_salary"),
        ({"salaire": "0"}, "offres_error_salary"),
        ({"salaire": "1500.50"}, "offres_error_salary"),
        ({"salaire": "1" * 13}, "offres_error_salary"),
    ],
)
def test_offre_invalide_refusee(app, client, donnees, modifs, cle_erreur):
    se_connecter(client, RH_B)
    donnees_formulaire = {**OFFRE_VALIDE, "titre": "Titre gardé", **modifs}
    reponse = poster(client, "/nouvelle", donnees_formulaire)
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 400
    attendu = texte(cle_erreur).replace("{max}", "200" if "title" in cle_erreur else "20000")
    assert attendu in html
    if "titre" not in modifs:
        assert 'value="Titre gardé"' in html  # la saisie est gardée
    assert offres_de(app, donnees["b"]) == []


def test_modification_invalide_ne_change_rien(app, client, donnees):
    se_connecter(client, RH_A)
    reponse = poster(client, f"/{donnees['offre_a']}/modifier", {**OFFRE_VALIDE, "titre": ""})
    assert reponse.status_code == 400
    assert lire_offre(app, donnees["offre_a"]).titre == "Offre secrète de A"


@pytest.mark.parametrize("chemin", ["/nouvelle", "/{id}/modifier", "/{id}/fermer"])
def test_sans_jeton_csrf_refuse(app, client, donnees, chemin):
    se_connecter(client, RH_A)
    reponse = client.post("/pt/espace/offres" + chemin.format(id=donnees["offre_a"]),
                          data={**OFFRE_VALIDE, "titre": "Sans jeton"})
    assert reponse.status_code == 400
    assert texte("espace_csrf_title") in reponse.get_data(as_text=True)
    offre = lire_offre(app, donnees["offre_a"])
    assert offre.titre == "Offre secrète de A" and offre.est_ouverte
    assert len(offres_de(app, donnees["a"])) == 1


# --- Modèle JobOffer ----------------------------------------------------------------


def test_identifiants_publics_aleatoires_et_differents(app, donnees):
    with app.app_context():
        entreprise = db.session.get(Company, donnees["a"])
        offres = [
            JobOffer(company=entreprise, titre=f"Offre {i}", description="Texte", langue="pt", devise="AOA")
            for i in range(5)
        ]
        db.session.add_all(offres)
        db.session.commit()
        identifiants = {o.identifiant_public for o in offres}
        assert len(identifiants) == 5
        assert all(not i.isdigit() for i in identifiants)


@pytest.mark.parametrize(
    "champ, valeur",
    [("titre", " "), ("description", ""), ("langue", "de"), ("salaire", 0),
     ("salaire", -10), ("devise", "aoa"), ("statut", "archivee")],
)
def test_valeurs_refusees_par_le_modele(champ, valeur):
    with pytest.raises(ValueError):
        JobOffer(**{champ: valeur})
