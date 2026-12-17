"""Tests du suivi des candidats (étape 12) : isolation, statuts, CV, suppression."""

import os
import re
from datetime import datetime, timezone

import pytest
from markupsafe import escape

from app.cv import chemin_cv, enregistrer_cv
from app.i18n import LANGUES, t
from app.models import (
    CANDIDAT_RECU,
    STATUTS_CANDIDAT,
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
CV_A = b"%PDF-1.4\n% CV secret du candidat de A\n"


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


def nouveau_candidat(offre, nom, email, contenu):
    """Candidat avec un vrai fichier de CV, comme après l'étape 11."""
    return Candidate(
        offre=offre,
        nom=nom,
        email=email,
        cv_fichier=enregistrer_cv(contenu),
        consentement_le=datetime.now(timezone.utc),
        consentement_version=VERSION_CONSENTEMENT,
        consentement_langue="pt",
    )


@pytest.fixture
def donnees(app):
    """Entreprises A et B (un compte chacune), un administrateur,
    une offre par entreprise et un candidat (avec son CV) chez chacune."""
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
        offre_a = JobOffer(company=a, titre="Offre de A", description="A", langue="pt", devise="AOA")
        offre_b = JobOffer(company=b, titre="Offre de B", description="B", langue="pt", devise="AOA")
        candidat_a = nouveau_candidat(offre_a, "Ana Candidata", "ana@exemple.test", CV_A)
        candidat_b = nouveau_candidat(offre_b, "Bruno Candidato", "bruno@exemple.test", b"%PDF-1.4 B")
        db.session.add_all([a, b, *comptes, offre_a, offre_b, candidat_a, candidat_b])
        db.session.commit()
        return {
            "offre_a": offre_a.id,
            "offre_b": offre_b.id,
            "candidat_a": candidat_a.id,
            "cv_a": candidat_a.cv_fichier,
        }


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(
        adresse,
        data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)},
    )


def poster(client, chemin, donnees_formulaire=None):
    donnees_formulaire = {**(donnees_formulaire or {}), "csrf_token": jeton(client)}
    return client.post(f"/pt/espace{chemin}", data=donnees_formulaire)


def lire_candidat(app, id_candidat):
    with app.app_context():
        candidat = db.session.get(Candidate, id_candidat)
        if candidat is not None:
            db.session.expunge(candidat)
        return candidat


def fichier_existe(app, nom):
    with app.app_context():
        return os.path.isfile(chemin_cv(nom))


# --- Isolation : l'entreprise B n'a accès à rien de ce qui concerne A ---------------


@pytest.mark.parametrize(
    "chemin",
    [
        "/pt/espace/offres/{offre_a}/candidats",
        "/pt/espace/candidats/{candidat_a}",
        "/pt/espace/candidats/{candidat_a}/cv",
    ],
)
def test_entreprise_b_recoit_404_en_lecture(client, donnees, chemin):
    se_connecter(client, RH_B)
    reponse = client.get(chemin.format(**donnees))
    assert reponse.status_code == 404
    assert b"Ana Candidata" not in reponse.data
    assert CV_A not in reponse.data


def test_entreprise_b_ne_change_pas_le_statut(app, client, donnees):
    se_connecter(client, RH_B)
    reponse = poster(client, f"/candidats/{donnees['candidat_a']}/statut", {"statut": "refuse"})
    assert reponse.status_code == 404
    assert lire_candidat(app, donnees["candidat_a"]).statut == CANDIDAT_RECU


def test_entreprise_b_ne_supprime_pas(app, client, donnees):
    se_connecter(client, RH_B)
    reponse = poster(client, f"/candidats/{donnees['candidat_a']}/supprimer")
    assert reponse.status_code == 404
    assert lire_candidat(app, donnees["candidat_a"]) is not None
    assert fichier_existe(app, donnees["cv_a"])


def test_liste_de_b_ne_montre_que_ses_candidats(client, donnees):
    se_connecter(client, RH_B)
    html = client.get(f"/pt/espace/offres/{donnees['offre_b']}/candidats").get_data(as_text=True)
    assert "Bruno Candidato" in html
    assert "Ana Candidata" not in html


@pytest.mark.parametrize(
    "chemin",
    [
        "/pt/espace/offres/{offre_a}/candidats",
        "/pt/espace/candidats/{candidat_a}",
        "/pt/espace/candidats/{candidat_a}/cv",
    ],
)
def test_administrateur_mwene_recoit_403(client, donnees, chemin):
    se_connecter(client, ADMIN)
    assert client.get(chemin.format(**donnees)).status_code == 403


@pytest.mark.parametrize(
    "chemin",
    [
        "/pt/espace/offres/{offre_a}/candidats",
        "/pt/espace/candidats/{candidat_a}",
        "/pt/espace/candidats/{candidat_a}/cv",
    ],
)
def test_sans_connexion_redirige_vers_la_connexion(client, donnees, chemin):
    reponse = client.get(chemin.format(**donnees))
    assert reponse.status_code == 302
    assert "/pt/espace/connexion" in reponse.headers["Location"]


def test_candidat_inexistant_404(client, donnees):
    se_connecter(client, RH_A)
    assert client.get("/pt/espace/candidats/9999").status_code == 404


# --- Liste et fiche -------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_liste_des_candidats(client, donnees, lang):
    se_connecter(client, RH_A)
    reponse = client.get(f"/{lang}/espace/offres/{donnees['offre_a']}/candidats")
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 200
    assert "Ana Candidata" in html
    # Colonnes par statut : l'e-mail n'est que sur la fiche (moins de données affichées).
    assert "ana@exemple.test" not in html
    assert texte("candidats_column_recu", lang) in html
    assert '<meta content="noindex, nofollow" name="robots"/>' in html


def test_page_de_l_offre_affiche_le_nombre_de_candidats(client, donnees):
    se_connecter(client, RH_A)
    html = client.get(f"/pt/espace/offres/{donnees['offre_a']}").get_data(as_text=True)
    assert texte("candidats_count").replace("{n}", "1") in html
    assert f"/pt/espace/offres/{donnees['offre_a']}/candidats" in html


@pytest.mark.parametrize("fermee", [False, True])
def test_voir_les_candidats_bouton_principal_en_haut(app, client, donnees, fermee):
    """Revue UI/UX, point 5 : « Voir les candidats » est le seul bouton principal de la
    page de l'offre, dans l'en-tête ; « Modifier » (et « Rouvrir ») sont secondaires."""
    if fermee:
        with app.app_context():
            db.session.get(JobOffer, donnees["offre_a"]).statut = "fermee"
            db.session.commit()
    se_connecter(client, RH_A)
    html = client.get(f"/pt/espace/offres/{donnees['offre_a']}").get_data(as_text=True)
    contenu = html[html.index('<main id="main-content"'):html.index("</main>")]
    entete = contenu[contenu.index('<div class="espace-head">'):contenu.index('<div class="card">')]
    assert texte("candidats_count").replace("{n}", "1") in entete
    principal = f'<a class="btn btn--primary" href="/pt/espace/offres/{donnees["offre_a"]}/candidats">{texte("candidats_view")}</a>'
    assert principal in entete
    assert entete.index(principal) < entete.index(texte("offres_edit"))
    assert len(re.findall(r'class="btn btn--primary"', contenu)) == 1


def test_fiche_du_candidat(client, donnees):
    se_connecter(client, RH_A)
    html = client.get(f"/pt/espace/candidats/{donnees['candidat_a']}").get_data(as_text=True)
    assert "Ana Candidata" in html
    assert texte("candidats_consent_version").replace("{version}", VERSION_CONSENTEMENT) in html
    # Tous les statuts sont proposés, avec leur libellé traduit.
    for statut in STATUTS_CANDIDAT:
        assert f'value="{statut}"' in html


def test_chaque_statut_a_un_libelle_dans_chaque_langue():
    for lang in LANGUES:
        for statut in STATUTS_CANDIDAT:
            cle = f"candidats_status_{statut}"
            assert t(cle, lang) != cle


# --- Changement de statut ---------------------------------------------------------


@pytest.mark.parametrize("statut", STATUTS_CANDIDAT)
def test_changer_le_statut(app, client, donnees, statut):
    se_connecter(client, RH_A)
    reponse = poster(client, f"/candidats/{donnees['candidat_a']}/statut", {"statut": statut})
    assert reponse.status_code == 302
    assert lire_candidat(app, donnees["candidat_a"]).statut == statut
    html = client.get(reponse.headers["Location"]).get_data(as_text=True)
    assert texte("candidats_status_updated") in html


@pytest.mark.parametrize("statut", ["", "embauche", "RETENU", "recu ", "<script>"])
def test_statut_invalide_refuse(app, client, donnees, statut):
    se_connecter(client, RH_A)
    reponse = poster(client, f"/candidats/{donnees['candidat_a']}/statut", {"statut": statut})
    assert reponse.status_code == 400
    assert texte("candidats_error_status") in reponse.get_data(as_text=True)
    assert lire_candidat(app, donnees["candidat_a"]).statut == CANDIDAT_RECU


def test_changer_le_statut_sans_jeton_csrf(app, client, donnees):
    se_connecter(client, RH_A)
    reponse = client.post(
        f"/pt/espace/candidats/{donnees['candidat_a']}/statut", data={"statut": "retenu"}
    )
    assert reponse.status_code == 400
    assert lire_candidat(app, donnees["candidat_a"]).statut == CANDIDAT_RECU


# --- Téléchargement du CV : toujours en pièce jointe -------------------------------


def test_telechargement_du_cv_en_piece_jointe(client, donnees):
    se_connecter(client, RH_A)
    reponse = client.get(f"/pt/espace/candidats/{donnees['candidat_a']}/cv")
    assert reponse.status_code == 200
    assert reponse.data == CV_A
    disposition = reponse.headers["Content-Disposition"]
    # « attachment » : le navigateur enregistre le fichier, il ne l'affiche pas.
    assert disposition.startswith("attachment;")
    assert "inline" not in disposition
    assert f"cv-{donnees['candidat_a']}-Ana_Candidata.pdf" in disposition
    # Type « fichier quelconque » : aucun navigateur ne l'ouvre dans son lecteur PDF.
    assert reponse.mimetype == "application/octet-stream"
    assert reponse.headers["X-Content-Type-Options"] == "nosniff"
    assert reponse.headers["Cache-Control"] == "no-store"
    assert "sandbox" in reponse.headers["Content-Security-Policy"]


def test_nom_de_telechargement_sans_caractere_dangereux(app, client, donnees):
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["candidat_a"])
        candidat.nom = '../../"evil"\r\nX-Piege: 1'
        db.session.commit()
    se_connecter(client, RH_A)
    reponse = client.get(f"/pt/espace/candidats/{donnees['candidat_a']}/cv")
    disposition = reponse.headers["Content-Disposition"]
    assert ".." not in disposition and "/" not in disposition
    assert "X-Piege" not in reponse.headers


def test_cv_absent_du_disque_404(app, client, donnees):
    with app.app_context():
        os.remove(chemin_cv(donnees["cv_a"]))
    se_connecter(client, RH_A)
    assert client.get(f"/pt/espace/candidats/{donnees['candidat_a']}/cv").status_code == 404


# --- Suppression (droit à l'effacement) -------------------------------------------


def test_suppression_efface_la_candidature_et_le_fichier(app, client, donnees):
    assert fichier_existe(app, donnees["cv_a"])
    se_connecter(client, RH_A)
    reponse = poster(client, f"/candidats/{donnees['candidat_a']}/supprimer")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith(f"/pt/espace/offres/{donnees['offre_a']}/candidats")
    assert lire_candidat(app, donnees["candidat_a"]) is None
    assert not fichier_existe(app, donnees["cv_a"])
    html = client.get(reponse.headers["Location"]).get_data(as_text=True)
    assert texte("candidats_deleted") in html
    assert "Ana Candidata" not in html


def test_suppression_sans_jeton_csrf_refusee(app, client, donnees):
    se_connecter(client, RH_A)
    reponse = client.post(f"/pt/espace/candidats/{donnees['candidat_a']}/supprimer")
    assert reponse.status_code == 400
    assert lire_candidat(app, donnees["candidat_a"]) is not None
    assert fichier_existe(app, donnees["cv_a"])


def test_suppression_par_un_simple_lien_impossible(client, donnees):
    se_connecter(client, RH_A)
    assert client.get(f"/pt/espace/candidats/{donnees['candidat_a']}/supprimer").status_code == 405


def test_suppression_si_le_fichier_manque_deja(app, client, donnees):
    """Si le fichier a déjà disparu, la candidature est quand même effacée."""
    with app.app_context():
        os.remove(chemin_cv(donnees["cv_a"]))
    se_connecter(client, RH_A)
    assert poster(client, f"/candidats/{donnees['candidat_a']}/supprimer").status_code == 302
    assert lire_candidat(app, donnees["candidat_a"]) is None


def test_echec_de_suppression_du_fichier_garde_la_candidature(app, client, donnees, monkeypatch):
    """Si le fichier ne peut pas être effacé, la candidature n'est pas effacée non plus :
    jamais de CV qui resterait sur le disque sans candidature."""
    se_connecter(client, RH_A)
    jeton_valide = jeton(client)

    def echec(nom):
        raise PermissionError("fichier protégé")

    monkeypatch.setattr("app.conservation.supprimer_cv", echec)
    with pytest.raises(PermissionError):
        client.post(
            f"/pt/espace/candidats/{donnees['candidat_a']}/supprimer",
            data={"csrf_token": jeton_valide},
        )
    assert lire_candidat(app, donnees["candidat_a"]) is not None
    assert fichier_existe(app, donnees["cv_a"])


def test_confirmation_avant_suppression(client, donnees):
    se_connecter(client, RH_A)
    html = client.get(f"/pt/espace/candidats/{donnees['candidat_a']}").get_data(as_text=True)
    assert f'data-confirm="{texte("candidats_delete_confirm")}"' in html
