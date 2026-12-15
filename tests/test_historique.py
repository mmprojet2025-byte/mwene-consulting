"""Historique des actions (finalisation de la v3, point 2).

Qui (le compte réel), quoi, quand, sur quelle offre ou candidature ; jamais de donnée
personnelle ; l'entrée « candidature supprimée » reste sans lien ; isolation et 403.
"""

import io
import re
from datetime import datetime, timedelta, timezone

import pytest
from markupsafe import escape

from app import conservation
from app.conservation import purger, supprimer_candidature
from app.cv import enregistrer_cv
from app.historique import noter_action
from app.i18n import LANGUES, t
from app.models import (
    VERSION_CONSENTEMENT,
    ActionLog,
    Candidate,
    Company,
    Country,
    Interview,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)

ADMIN = "admin@mwene.test"
RH_A = "rh@entreprise-a.test"
RH_B = "rh@entreprise-b.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice
# Nom et e-mail piégés : ils ne doivent se retrouver nulle part dans l'historique.
NOM_PIEGE = "Zélie {entreprise} <b>Secret</b>"
EMAIL_PIEGE = "zelie.secret@exemple.test"
ANNEE = datetime.now(timezone.utc).year + 1


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def donnees(app):
    """Entreprises A et B (un compte chacune), un administrateur, une offre chez
    chacune et un candidat (avec son CV) chez A."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        a = Company(nom="Entreprise A", country=angola, fuseau_horaire="Africa/Luanda")
        b = Company(nom="Entreprise B", country=angola)
        comptes = [User(email=ADMIN, is_admin=True), User(email=RH_A, company=a), User(email=RH_B, company=b)]
        for compte in comptes:
            compte.set_password(MOT_DE_PASSE)
        offre_a = JobOffer(company=a, titre="Offre de A", description="Comptabilité.", langue="pt", devise="AOA")
        offre_b = JobOffer(company=b, titre="Offre de B", description="B", langue="pt", devise="AOA")
        candidat = Candidate(
            offre=offre_a, nom=NOM_PIEGE, email=EMAIL_PIEGE, cv_fichier=enregistrer_cv(b"%PDF-1.4 cv"),
            consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
            consentement_langue="pt",
        )
        db.session.add_all([a, b, *comptes, offre_a, offre_b, candidat])
        db.session.commit()
        return {"offre_a": offre_a.id, "offre_b": offre_b.id, "public_a": offre_a.identifiant_public,
                "candidat": candidat.id, "a": a.id, "b": b.id, "rh_a": comptes[1].id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def poster(client, chemin, formulaire=None):
    return client.post(f"/pt/espace{chemin}", data={**(formulaire or {}), "csrf_token": jeton(client)})


def lignes(app):
    """Toutes les lignes de l'historique, sous forme de tuples simples."""
    with app.app_context():
        return [
            (l.action, l.detail, l.company_id, l.compte_id, l.job_offer_id, l.candidate_id)
            for l in db.session.execute(db.select(ActionLog).order_by(ActionLog.id)).scalars()
        ]


def actions(app):
    return [ligne[0] for ligne in lignes(app)]


# --- Chaque action crée la bonne ligne, avec le compte réel ---------------------------


def test_actions_sur_les_offres(app, client, donnees):
    se_connecter(client, RH_A)
    formulaire = {"titre": "Comptable", "description": "Tenir les comptes.", "langue": "pt", "lieu": "Luanda", "type_contrat": "cdi", "temps_travail": "plein"}
    reponse = poster(client, "/offres/nouvelle", formulaire)
    id_offre = int(reponse.headers["Location"].rsplit("/", 1)[1])
    poster(client, f"/offres/{id_offre}/modifier", {**formulaire, "titre": "Comptable senior"})
    poster(client, f"/offres/{id_offre}/fermer")
    poster(client, f"/offres/{id_offre}/rouvrir")
    assert [l[:6] for l in lignes(app)] == [
        ("offre_creee", None, donnees["a"], donnees["rh_a"], id_offre, None),
        ("offre_modifiee", None, donnees["a"], donnees["rh_a"], id_offre, None),
        ("offre_fermee", None, donnees["a"], donnees["rh_a"], id_offre, None),
        ("offre_rouverte", None, donnees["a"], donnees["rh_a"], id_offre, None),
    ]
    # Suppression d'une offre sans candidature : la ligne reste, sans lien vers l'offre.
    poster(client, f"/offres/{id_offre}/supprimer")
    assert lignes(app)[-1] == ("offre_supprimee", None, donnees["a"], donnees["rh_a"], None, None)
    assert all(l[4] is None for l in lignes(app))  # ON DELETE SET NULL


def test_candidature_recue_sans_compte(app, client, donnees):
    adresse = f"/pt/offres/{donnees['public_a']}"
    client.post(adresse, data={
        "nom": "Ana", "email": "ana@exemple.test", "consentement": "oui",
        "cv": (io.BytesIO(b"%PDF-1.4 cv"), "cv.pdf"), "csrf_token": jeton(client, adresse),
    }, content_type="multipart/form-data")
    action, detail, entreprise, compte, offre, candidat = lignes(app)[-1]
    assert (action, detail, entreprise, compte, offre) == ("candidature_recue", None, donnees["a"], None, donnees["offre_a"])
    assert candidat is not None and candidat != donnees["candidat"]


def test_actions_sur_une_candidature(app, client, donnees, monkeypatch):
    from app.espace import routes

    monkeypatch.setattr(routes, "extraire_texte_cv", lambda nom: ("Comptabilité et gestion.", 1))
    se_connecter(client, RH_A)
    c = donnees["candidat"]
    poster(client, f"/candidats/{c}/statut", {"statut": "preselectionne"})
    poster(client, f"/candidats/{c}/statut", {"statut": "preselectionne"})  # inchangé : rien de noté
    client.get(f"/pt/espace/candidats/{c}/cv")
    poster(client, f"/candidats/{c}/analyser")
    poster(client, f"/candidats/{c}/entretiens",
           {"date": f"{ANNEE}-03-15", "heure": "14:00", "duree": "45", "mode": "visio", "lieu": ""})
    with app.app_context():
        id_entretien = db.session.execute(db.select(Interview.id)).scalar_one()
    poster(client, f"/entretiens/{id_entretien}/annuler")
    poster(client, f"/candidats/{c}/courrier/refus", {"langue": "pt", "sujet": "Resposta", "texte": "Obrigado."})
    attendu = [
        ("statut_change", "preselectionne"), ("cv_telecharge", None), ("analyse_faite", "demo"),
        ("entretien_planifie", "sans_email"), ("entretien_annule", None), ("courrier_envoye", "refus"),
    ]
    assert [(l[0], l[1]) for l in lignes(app)] == attendu
    assert all(l[2:] == (donnees["a"], donnees["rh_a"], donnees["offre_a"], c) for l in lignes(app))


def test_saisie_invalide_ne_note_rien(app, client, donnees):
    se_connecter(client, RH_A)
    poster(client, f"/candidats/{donnees['candidat']}/statut", {"statut": "inconnu"})
    poster(client, "/offres/nouvelle", {"titre": "", "description": "", "langue": "pt"})
    assert lignes(app) == []


# --- Suppression : la ligne reste, sans lien vers la candidature ----------------------


def test_suppression_par_l_entreprise(app, client, donnees):
    se_connecter(client, RH_A)
    c = donnees["candidat"]
    poster(client, f"/candidats/{c}/statut", {"statut": "refuse"})
    poster(client, f"/candidats/{c}/supprimer")
    assert lignes(app) == [
        ("statut_change", "refuse", donnees["a"], donnees["rh_a"], donnees["offre_a"], None),
        ("candidature_supprimee", None, donnees["a"], donnees["rh_a"], donnees["offre_a"], None),
    ]
    # Sur la page de l'offre : la ligne est affichée, sans lien vers la candidature supprimée.
    html = client.get(f"/pt/espace/offres/{donnees['offre_a']}").get_data(as_text=True)
    assert texte("historique_action_candidature_supprimee") in html
    assert f"/candidats/{c}" not in html


def test_retrait_par_le_candidat(app, client, donnees):
    from app.suivi.jeton import empreinte_jeton

    with app.app_context():
        db.session.get(Candidate, donnees["candidat"]).suivi_empreinte = empreinte_jeton("jeton-de-test")
        db.session.commit()
    adresse = "/pt/suivi/jeton-de-test"
    client.post(f"{adresse}/retirer", data={"csrf_token": jeton(client, adresse)})
    assert lignes(app) == [("candidature_retiree", None, donnees["a"], None, donnees["offre_a"], None)]
    se_connecter(client, RH_A)
    html = client.get(f"/pt/espace/offres/{donnees['offre_a']}").get_data(as_text=True)
    assert texte("historique_action_candidature_retiree") in html and texte("historique_auteur_candidat") in html


def test_purge_notee_sans_compte(app, donnees):
    with app.app_context():
        pays = db.session.get(Company, donnees["a"]).country
        pays.duree_conservation_mois = 1
        db.session.get(Candidate, donnees["candidat"]).cree_le = datetime(2000, 1, 1)
        db.session.commit()
        assert purger() == (1, 0)
    assert lignes(app) == [("candidature_purgee", None, donnees["a"], None, donnees["offre_a"], None)]


def test_echec_de_l_effacement_ne_laisse_pas_de_ligne(app, donnees, monkeypatch):
    """Le CV ne peut pas être effacé : rollback, la candidature reste, et aucune ligne
    « candidature supprimée » n'est enregistrée."""
    def echec(nom):
        raise OSError("disque en lecture seule")

    monkeypatch.setattr(conservation, "supprimer_cv", echec)
    with app.app_context():
        with pytest.raises(OSError):
            supprimer_candidature(db.session.get(Candidate, donnees["candidat"]))
        assert db.session.get(Candidate, donnees["candidat"]) is not None
    assert lignes(app) == []


# --- Aucune donnée personnelle ----------------------------------------------------------


def test_aucune_donnee_personnelle_enregistree(app, client, donnees):
    se_connecter(client, RH_A)
    c = donnees["candidat"]
    poster(client, f"/candidats/{c}/statut", {"statut": "entretien"})
    poster(client, f"/candidats/{c}/courrier/refus", {"langue": "pt", "sujet": "Sujet secret", "texte": "Texte secret"})
    poster(client, f"/candidats/{c}/supprimer")
    with app.app_context():
        for ligne in db.session.execute(db.select(ActionLog)).scalars():
            valeurs = [str(getattr(ligne, colonne.name)) for colonne in ActionLog.__table__.columns] + [repr(ligne)]
            for secret in ("Zélie", "Secret", EMAIL_PIEGE, "Sujet secret", "Texte secret"):
                assert all(secret not in valeur for valeur in valeurs)
    # Seulement des colonnes d'identifiants, de date et de codes.
    assert {c.name for c in ActionLog.__table__.columns} == {
        "id", "quand", "company_id", "compte_id", "job_offer_id", "candidate_id", "action", "detail"}


def test_action_ou_detail_hors_liste_refuses(app, donnees):
    with app.app_context():
        offre = db.session.get(JobOffer, donnees["offre_a"])
        with pytest.raises(ValueError):
            noter_action("texte libre", offre=offre)
        with pytest.raises(ValueError):
            noter_action("statut_change", offre=offre, detail="Ana Silva")
        with pytest.raises(ValueError):
            noter_action("offre_creee", offre=offre, detail="un commentaire")


# --- Affichage -------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_affichage_sur_la_fiche_et_l_offre(app, client, donnees, lang):
    se_connecter(client, RH_A)
    c = donnees["candidat"]
    poster(client, f"/candidats/{c}/statut", {"statut": "retenu"})
    fiche = client.get(f"/{lang}/espace/candidats/{c}").get_data(as_text=True)
    bloc = fiche[fiche.index('id="historique"'):]
    bloc = bloc[:bloc.index("</section>")]
    assert texte("historique_title", lang) in bloc
    assert f"{texte('historique_action_statut_change', lang)} : {texte('candidats_status_retenu', lang)}" in bloc
    assert RH_A in bloc  # l'auteur : le compte du collègue
    # Page de l'offre : la même ligne, avec un lien vers la candidature qui existe encore.
    page = client.get(f"/{lang}/espace/offres/{donnees['offre_a']}").get_data(as_text=True)
    bloc = page[page.index('id="historique"'):]
    assert texte("historique_action_statut_change", lang) in bloc
    assert f'href="/{lang}/espace/candidats/{c}">{texte("historique_voir_candidature", lang)}' in bloc


@pytest.mark.parametrize("lang", LANGUES)
def test_historique_vide(client, donnees, lang):
    se_connecter(client, RH_A)
    html = client.get(f"/{lang}/espace/candidats/{donnees['candidat']}").get_data(as_text=True)
    assert texte("historique_none", lang) in html


def test_auteur_administrateur_affiche_consultant_mwene(app, client, donnees):
    with app.app_context():
        admin = db.session.execute(db.select(User).filter_by(email=ADMIN)).scalar_one()
        db.session.add(ActionLog(action="cv_telecharge", company_id=donnees["a"], compte=admin,
                                 job_offer_id=donnees["offre_a"], candidate_id=donnees["candidat"]))
        db.session.commit()
    se_connecter(client, RH_A)
    html = client.get(f"/fr/espace/candidats/{donnees['candidat']}").get_data(as_text=True)
    assert texte("historique_auteur_mwene", "fr") in html and ADMIN not in html


# --- Isolation et 403 ------------------------------------------------------------------


def test_isolation_entre_entreprises(app, client, donnees):
    """B ne voit ni la fiche ni l'offre de A (404), et son historique ne contient rien de A."""
    se_connecter(client, RH_A)
    poster(client, f"/candidats/{donnees['candidat']}/statut", {"statut": "retenu"})
    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client)})
    se_connecter(client, RH_B)
    assert client.get(f"/pt/espace/candidats/{donnees['candidat']}").status_code == 404
    assert client.get(f"/pt/espace/offres/{donnees['offre_a']}").status_code == 404
    # Une ligne de A rattachée (par erreur) à l'offre de B n'apparaîtrait pas non plus.
    with app.app_context():
        db.session.add(ActionLog(action="offre_modifiee", company_id=donnees["a"], job_offer_id=donnees["offre_b"]))
        db.session.commit()
    html = client.get(f"/pt/espace/offres/{donnees['offre_b']}").get_data(as_text=True)
    assert texte("historique_none") in html
    assert texte("historique_action_offre_modifiee") not in html


def test_administrateur_sans_entreprise_recoit_403(client, donnees):
    se_connecter(client, ADMIN)
    assert client.get(f"/pt/espace/candidats/{donnees['candidat']}").status_code == 403
    assert client.get(f"/pt/espace/offres/{donnees['offre_a']}").status_code == 403
