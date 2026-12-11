"""Tests de la page publique de candidature (étape 11), surtout la sécurité des CV."""

import io
import os
import re
import stat

import pytest
from markupsafe import escape

from app.cv import TAILLE_MAX_CV, chemin_cv
from app.i18n import LANGUES, t
from app.models import (
    CANDIDAT_RECU,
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

# Le plus petit contenu accepté : un fichier qui commence par la signature PDF.
FAUX_CV_PDF = b"%PDF-1.4\n% CV de test\n"
RH_A = "rh@entreprise-a.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def offres(app):
    """Entreprise A (avec un compte), une offre ouverte et une offre fermée."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        a = Company(nom="Entreprise A", country=angola)
        compte = User(email=RH_A, company=a)
        compte.set_password(MOT_DE_PASSE)
        ouverte = JobOffer(
            company=a, titre="Contabilista", description="Gestão da contabilidade.",
            langue="pt", salaire=150000, devise="AOA",
        )
        fermee = JobOffer(
            company=a, titre="Offre fermée", description="Plus de candidatures.",
            langue="pt", devise="AOA", statut=OFFRE_FERMEE,
        )
        db.session.add_all([a, compte, ouverte, fermee])
        db.session.commit()
        return {
            "ouverte": ouverte.identifiant_public,
            "ouverte_id": ouverte.id,
            "fermee": fermee.identifiant_public,
        }


def adresse(identifiant, lang="pt"):
    return f"/{lang}/offres/{identifiant}"


def jeton(client, page):
    """Récupère le jeton CSRF dans la page, comme le ferait un navigateur."""
    html = client.get(page).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def postuler(client, identifiant, lang="pt", sans_jeton=False, **modifs):
    """Envoie le formulaire de candidature. Par défaut, une candidature valide.

    modifs remplace un champ (cv=(contenu, nom_du_fichier)) ; None le retire.
    """
    page = adresse(identifiant, lang)
    champs = {
        "nom": "Candidat Test",
        "email": "candidat@exemple.test",
        "consentement": "oui",
        "cv": (FAUX_CV_PDF, "mon-cv.pdf"),
        **modifs,
    }
    donnees = {}
    for cle, valeur in champs.items():
        if valeur is None:
            continue
        if cle == "cv":
            contenu, nom = valeur
            valeur = (io.BytesIO(contenu), nom)
        donnees[cle] = valeur
    if not sans_jeton:
        donnees["csrf_token"] = jeton(client, page)
    return client.post(page, data=donnees, content_type="multipart/form-data")


def candidats(app):
    with app.app_context():
        liste = db.session.execute(db.select(Candidate)).scalars().all()
        for candidat in liste:
            db.session.expunge(candidat)
        return liste


def fichiers_cv(app):
    dossier = app.config["DOSSIER_CV"]
    return sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []


def rien_n_est_enregistre(app):
    return candidats(app) == [] and fichiers_cv(app) == []


# --- Affichage de la page publique ------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_page_publique_dans_chaque_langue(client, offres, lang):
    reponse = client.get(adresse(offres["ouverte"], lang))
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 200
    assert "Contabilista" in html
    assert "Entreprise A" in html
    # Durée de conservation pas encore fixée : la mention provisoire est affichée.
    consentement = t("candidature_consent_text", lang).replace("{duree}", t("conservation_placeholder", lang))
    assert str(escape(consentement)) in html
    assert "{duree}" not in html
    assert 'enctype="multipart/form-data"' in html
    assert '<meta content="noindex, nofollow" name="robots"/>' in html


def test_page_publique_sans_connexion(client, offres):
    """Aucune connexion n'est demandée au candidat."""
    assert client.get(adresse(offres["ouverte"])).status_code == 200


def test_case_de_consentement_obligatoire_et_non_cochee(client, offres):
    html = client.get(adresse(offres["ouverte"])).get_data(as_text=True)
    case = re.search(r'<input[^>]*name="consentement"[^>]*>', html).group(0)
    assert 'required=""' in case
    assert "checked" not in case


def test_identifiant_inconnu_404(client, offres):
    assert client.get(adresse("identifiant-inexistant")).status_code == 404


def test_id_numerique_ne_donne_pas_acces(client, offres):
    """L'adresse publique utilise l'identifiant aléatoire, jamais l'id (devinable)."""
    assert client.get(adresse(offres["ouverte_id"])).status_code == 404


def test_langue_inconnue_404(client, offres):
    assert client.get(f"/de/offres/{offres['ouverte']}").status_code == 404


# --- Envoi valide -----------------------------------------------------------------


def test_envoi_valide_cree_la_candidature(app, client, offres):
    reponse = postuler(client, offres["ouverte"], lang="fr", email="  Candidat@Exemple.TEST ")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith(f"/fr/offres/{offres['ouverte']}/merci")

    [candidat] = candidats(app)
    assert candidat.job_offer_id == offres["ouverte_id"]
    assert candidat.nom == "Candidat Test"
    assert candidat.email == "candidat@exemple.test"
    assert candidat.statut == CANDIDAT_RECU
    # Preuve du consentement : date, version du texte et langue de la page.
    assert candidat.consentement_le is not None
    assert candidat.consentement_version == VERSION_CONSENTEMENT
    assert candidat.consentement_langue == "fr"


def test_page_merci(client, offres):
    reponse = client.get(adresse(offres["ouverte"]) + "/merci")
    assert reponse.status_code == 200
    assert texte("candidature_thanks_title") in reponse.get_data(as_text=True)


def test_cv_stocke_sous_un_nom_aleatoire_hors_de_static(app, client, offres):
    postuler(client, offres["ouverte"])
    [candidat] = candidats(app)
    [nom] = fichiers_cv(app)

    # Nom choisi par le serveur (32 caractères hexadécimaux), pas celui du candidat.
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", nom)
    assert "mon-cv" not in nom
    assert candidat.cv_fichier == nom

    chemin = os.path.join(app.config["DOSSIER_CV"], nom)
    with open(chemin, "rb") as fichier:
        assert fichier.read() == FAUX_CV_PDF
    # Lisible seulement par le compte qui fait tourner l'application.
    assert stat.S_IMODE(os.stat(chemin).st_mode) == 0o600
    # Jamais dans static/ : le CV n'a aucune adresse publique.
    assert os.path.realpath(app.static_folder) not in os.path.realpath(chemin)


def test_dossier_par_defaut_dans_instance():
    """Hors tests, les CV vont dans instance/uploads/ (jamais commité, jamais public)."""
    from app import create_app
    from app.config import TestConfig

    application = create_app(TestConfig)
    assert application.config["DOSSIER_CV"] == os.path.join(application.instance_path, "uploads")


def test_deux_envois_deux_fichiers_differents(app, client, offres):
    postuler(client, offres["ouverte"])
    postuler(client, offres["ouverte"])
    assert len(fichiers_cv(app)) == 2
    assert len(candidats(app)) == 2


def test_nom_de_fichier_malveillant_ignore(app, client, offres, tmp_path):
    """Un nom comme « ../../piege.pdf » ne permet pas d'écrire hors du dossier."""
    reponse = postuler(client, offres["ouverte"], cv=(FAUX_CV_PDF, "../../piege.pdf"))
    assert reponse.status_code == 302
    [nom] = fichiers_cv(app)
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", nom)
    assert not (tmp_path / "piege.pdf").exists()


def test_chemin_cv_refuse_un_nom_invalide(app):
    with app.app_context():
        for nom in ["../secret.pdf", "/etc/passwd", "cv.pdf", "", None]:
            with pytest.raises(ValueError):
                chemin_cv(nom)


# --- Envois refusés : rien n'est enregistré (ni ligne en base, ni fichier) -----------


def test_envoi_sans_consentement_refuse(app, client, offres):
    reponse = postuler(client, offres["ouverte"], consentement=None)
    assert reponse.status_code == 400
    assert texte("candidature_error_consent") in reponse.get_data(as_text=True)
    assert rien_n_est_enregistre(app)


def test_consentement_avec_une_autre_valeur_refuse(app, client, offres):
    reponse = postuler(client, offres["ouverte"], consentement="non")
    assert reponse.status_code == 400
    assert rien_n_est_enregistre(app)


@pytest.mark.parametrize(
    "contenu, nom",
    [
        (b"MZ\x90\x00 programme Windows", "cv.pdf"),  # extension .pdf, mais pas un PDF
        (b"<html><script>alert(1)</script>", "cv.pdf"),
        (b"\x89PNG\r\n image", "cv.pdf"),
        (b"", "cv.pdf"),  # fichier vide
        (FAUX_CV_PDF, "cv.exe"),  # bon contenu, mauvaise extension
        (FAUX_CV_PDF, "cv.pdf.html"),
        (FAUX_CV_PDF, "cv"),
    ],
)
def test_faux_pdf_refuse(app, client, offres, contenu, nom):
    reponse = postuler(client, offres["ouverte"], cv=(contenu, nom))
    assert reponse.status_code == 400
    assert texte("candidature_error_cv_type") in reponse.get_data(as_text=True)
    assert rien_n_est_enregistre(app)


def test_cv_absent_refuse(app, client, offres):
    reponse = postuler(client, offres["ouverte"], cv=None)
    assert reponse.status_code == 400
    assert texte("candidature_error_cv_missing") in reponse.get_data(as_text=True)
    assert rien_n_est_enregistre(app)


def test_cv_de_5_mo_accepte(app, client, offres):
    contenu = FAUX_CV_PDF + b"0" * (TAILLE_MAX_CV - len(FAUX_CV_PDF))
    assert len(contenu) == TAILLE_MAX_CV
    assert postuler(client, offres["ouverte"], cv=(contenu, "cv.pdf")).status_code == 302


def test_cv_trop_gros_refuse(app, client, offres):
    """Un octet de plus que 5 Mo : refusé avec un message dans le formulaire."""
    contenu = FAUX_CV_PDF + b"0" * (TAILLE_MAX_CV + 1 - len(FAUX_CV_PDF))
    reponse = postuler(client, offres["ouverte"], cv=(contenu, "cv.pdf"))
    assert reponse.status_code == 400
    message = texte("candidature_error_cv_size").replace("{max}", "5")
    assert message in reponse.get_data(as_text=True)
    assert rien_n_est_enregistre(app)


def test_envoi_beaucoup_trop_gros_413(app, client, offres):
    """Au-delà de MAX_CONTENT_LENGTH, Flask arrête la lecture : 413, page traduite."""
    contenu = FAUX_CV_PDF + b"0" * app.config["MAX_CONTENT_LENGTH"]
    reponse = postuler(client, offres["ouverte"], lang="en", cv=(contenu, "cv.pdf"))
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 413
    assert texte("erreur_too_large_title", "en") in html
    assert f'href="/en/offres/{offres["ouverte"]}"' in html  # retour vers l'offre
    assert rien_n_est_enregistre(app)


@pytest.mark.parametrize(
    "modifs, cle",
    [
        ({"nom": "   "}, "candidature_error_name"),
        ({"nom": "x" * 201}, "candidature_error_name_long"),
        ({"email": "pas-un-email"}, "candidature_error_email"),
        ({"email": ""}, "candidature_error_email"),
    ],
)
def test_saisie_invalide_refusee(app, client, offres, modifs, cle):
    reponse = postuler(client, offres["ouverte"], **modifs)
    assert reponse.status_code == 400
    message = texte(cle).replace("{max}", "200")
    assert message in reponse.get_data(as_text=True)
    assert rien_n_est_enregistre(app)


def test_saisie_gardee_apres_une_erreur(client, offres):
    reponse = postuler(client, offres["ouverte"], consentement=None)
    html = reponse.get_data(as_text=True)
    assert 'value="Candidat Test"' in html
    assert 'value="candidat@exemple.test"' in html


def test_offre_fermee_sans_formulaire(client, offres):
    reponse = client.get(adresse(offres["fermee"]))
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 200
    assert texte("candidature_closed") in html
    assert 'name="consentement"' not in html


def test_offre_fermee_refuse_les_candidatures(app, client, offres):
    page = adresse(offres["fermee"])
    reponse = client.post(
        page,
        data={
            "nom": "Candidat Test",
            "email": "candidat@exemple.test",
            "consentement": "oui",
            "cv": (io.BytesIO(FAUX_CV_PDF), "cv.pdf"),
            # Jeton lu sur une autre page : il est valable pour toute la session.
            "csrf_token": jeton(client, adresse(offres["ouverte"])),
        },
        content_type="multipart/form-data",
    )
    assert reponse.status_code == 410
    assert rien_n_est_enregistre(app)


def test_honeypot_rempli_rien_n_est_enregistre(app, client, offres):
    reponse = postuler(client, offres["ouverte"], website="http://spam.test")
    assert reponse.status_code == 302  # le robot croit avoir réussi
    assert rien_n_est_enregistre(app)


def test_envoi_sans_jeton_csrf_refuse(app, client, offres):
    reponse = postuler(client, offres["ouverte"], sans_jeton=True)
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 400
    assert texte("espace_csrf_title") in html
    assert f'href="/pt/offres/{offres["ouverte"]}"' in html  # retour vers l'offre
    assert rien_n_est_enregistre(app)


def test_erreur_de_base_ne_laisse_pas_de_fichier(app, client, offres, monkeypatch):
    """Si l'enregistrement en base échoue, le CV déjà écrit est supprimé."""
    jeton_valide = jeton(client, adresse(offres["ouverte"]))

    def echec(*args, **kwargs):
        raise RuntimeError("base indisponible")

    monkeypatch.setattr(db.session, "commit", echec)
    with pytest.raises(RuntimeError):
        client.post(
            adresse(offres["ouverte"]),
            data={
                "nom": "Candidat Test",
                "email": "candidat@exemple.test",
                "consentement": "oui",
                "cv": (io.BytesIO(FAUX_CV_PDF), "cv.pdf"),
                "csrf_token": jeton_valide,
            },
            content_type="multipart/form-data",
        )
    monkeypatch.undo()
    assert rien_n_est_enregistre(app)


def test_limite_d_envois(app, client, offres):
    """Au-delà de 10 envois par heure depuis la même adresse IP : 429."""
    for _ in range(10):
        assert postuler(client, offres["ouverte"], consentement=None).status_code == 400
    reponse = postuler(client, offres["ouverte"])
    assert reponse.status_code == 429
    assert texte("candidature_too_many_text") in reponse.get_data(as_text=True)
    assert rien_n_est_enregistre(app)


# --- Lien public dans l'Espace Recrutement ----------------------------------------


def test_lien_public_affiche_a_l_entreprise(client, offres):
    page = "/pt/espace/connexion"
    client.post(page, data={"email": RH_A, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, page)})
    html = client.get(f"/pt/espace/offres/{offres['ouverte_id']}").get_data(as_text=True)
    assert f"http://localhost/pt/offres/{offres['ouverte']}" in html


@pytest.mark.parametrize("lang", LANGUES)
def test_lien_vers_la_politique_sous_le_consentement(client, offres, lang):
    html = client.get(adresse(offres["ouverte"], lang)).get_data(as_text=True)
    apres = html[html.index('id="apply-consent"'):]
    politique = apres[:apres.index("</form>")]
    assert str(escape(t("candidature_privacy_intro", lang))) in politique
    assert (f'<a href="/{lang}/confidentialite" rel="noopener" target="_blank">'
            f'{escape(t("footer_privacy", lang))}<span class="sr-only"> {escape(t("new_tab", lang))}</span></a>') in politique
    # Sous la case, avant le bouton d'envoi.
    assert politique.index("confidentialite") < politique.index('type="submit"')


@pytest.mark.parametrize("lang", LANGUES)
def test_libelle_du_honeypot_traduit(client, offres, lang):
    html = client.get(adresse(offres["ouverte"], lang)).get_data(as_text=True)
    assert f'<label for="website">{texte("honeypot_label", lang)}</label>' in html
