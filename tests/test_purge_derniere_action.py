"""Purge à partir de la dernière action sur la candidature (finalisation, point 8).

La durée de conservation court à partir de Candidate.derniere_action_le (statut,
entretien planifié ou annulé, courrier envoyé), sinon de cree_le. Seule exception :
un entretien prévu dans le futur. Le statut ne protège pas une candidature.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest

from app.conservation import candidatures_a_purger, purger
from app.cv import enregistrer_cv
from app.models import (
    ENTRETIEN_ANNULE,
    ENTRETIEN_PREVU,
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    Interview,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)

MAINTENANT = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
RH = "rh@entreprise-a.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice
ANNEE = MAINTENANT.year + 1


@pytest.fixture
def donnees(app):
    """Angola avec 12 mois de conservation, une entreprise, un compte, une offre."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        angola.duree_conservation_mois = 12
        a = Company(nom="A", country=angola, fuseau_horaire="Africa/Luanda")
        compte = User(email=RH, company=a)
        compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=a, titre="Offre A", description="D", langue="pt", devise="AOA")
        db.session.add_all([a, compte, offre])
        db.session.commit()
        return {"offre": offre.id}


def ajouter_candidat(app, donnees, nom, age_en_jours, derniere_action_il_y_a=None, statut="recu", entretien=None):
    """Une candidature envoyée il y a « age_en_jours » jours. entretien : (jours par
    rapport à aujourd'hui, statut de l'entretien)."""
    with app.app_context():
        date = MAINTENANT - timedelta(days=age_en_jours)
        candidat = Candidate(
            offre=db.session.get(JobOffer, donnees["offre"]), nom=nom, email=f"{nom}@exemple.test",
            cv_fichier=enregistrer_cv(b"%PDF-1.4 " + nom.encode()), statut=statut,
            consentement_le=date, consentement_version=VERSION_CONSENTEMENT, consentement_langue="pt", cree_le=date,
        )
        if derniere_action_il_y_a is not None:
            candidat.derniere_action_le = MAINTENANT - timedelta(days=derniere_action_il_y_a)
        if entretien is not None:
            jours, statut_entretien = entretien
            candidat.entretiens.append(Interview(debut=MAINTENANT + timedelta(days=jours), duree_minutes=60,
                                                 mode="sur_place", statut=statut_entretien))
        db.session.add(candidat)
        db.session.commit()
        return candidat.id


def a_purger(app):
    with app.app_context():
        return sorted(c.nom for c in candidatures_a_purger(MAINTENANT))


# --- Quelles candidatures sont purgées ----------------------------------------------------


def test_ancienne_avec_une_action_recente_est_gardee(app, donnees):
    ajouter_candidat(app, donnees, "active", 400, derniere_action_il_y_a=30)
    ajouter_candidat(app, donnees, "oubliee", 400)
    ajouter_candidat(app, donnees, "action_ancienne", 800, derniere_action_il_y_a=400)
    ajouter_candidat(app, donnees, "recente", 10)
    assert a_purger(app) == ["action_ancienne", "oubliee"]


@pytest.mark.parametrize("statut", ["preselectionne", "entretien", "retenu"])
def test_le_statut_ne_protege_pas(app, donnees, statut):
    ajouter_candidat(app, donnees, "oubliee", 400, derniere_action_il_y_a=380, statut=statut)
    assert a_purger(app) == ["oubliee"]


def test_entretien_futur_protege_la_candidature(app, donnees):
    ajouter_candidat(app, donnees, "convoquee", 400, derniere_action_il_y_a=380, entretien=(3, ENTRETIEN_PREVU))
    assert a_purger(app) == []


@pytest.mark.parametrize("entretien", [(-3, ENTRETIEN_PREVU), (3, ENTRETIEN_ANNULE), (-3, ENTRETIEN_ANNULE)])
def test_entretien_passe_ou_annule_ne_protege_pas(app, donnees, entretien):
    ajouter_candidat(app, donnees, "ancienne", 400, derniere_action_il_y_a=380, entretien=entretien)
    assert a_purger(app) == ["ancienne"]


def test_simulation_et_purge_suivent_la_derniere_action(app, donnees):
    ajouter_candidat(app, donnees, "active", 400, derniere_action_il_y_a=30)
    ajouter_candidat(app, donnees, "oubliee", 400)
    with app.app_context():
        assert purger(simulation=True, maintenant=MAINTENANT) == (1, 0)
        assert purger(maintenant=MAINTENANT) == (1, 0)
        assert [c.nom for c in db.session.execute(db.select(Candidate)).scalars()] == ["active"]


# --- Les actions qui mettent la date à jour (et celles qui ne la changent pas) ------------


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": RH, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def poster(client, chemin, formulaire=None):
    return client.post(f"/pt/espace{chemin}", data={**(formulaire or {}), "csrf_token": jeton(client)})


def derniere_action(app, id_candidat):
    with app.app_context():
        return db.session.get(Candidate, id_candidat).derniere_action_le


def entretien_planifie(client, c):
    poster(client, f"/candidats/{c}/entretiens",
           {"date": f"{ANNEE}-03-15", "heure": "14:00", "duree": "45", "mode": "visio", "lieu": ""})


def entretien_annule(client, c, app):
    entretien_planifie(client, c)
    with app.app_context():
        id_entretien = db.session.execute(db.select(Interview.id)).scalar_one()
        db.session.get(Candidate, c).derniere_action_le = None  # seule l'annulation compte ici
        db.session.commit()
    poster(client, f"/entretiens/{id_entretien}/annuler")


ACTIONS = {
    "statut": lambda client, c, app: poster(client, f"/candidats/{c}/statut", {"statut": "preselectionne"}),
    "entretien_planifie": lambda client, c, app: entretien_planifie(client, c),
    "entretien_annule": entretien_annule,
    "courrier": lambda client, c, app: poster(client, f"/candidats/{c}/courrier/refus",
                                              {"langue": "pt", "sujet": "Resposta", "texte": "Obrigado."}),
}


@pytest.mark.parametrize("action", ACTIONS)
def test_chaque_action_met_la_date_a_jour(app, client, donnees, action):
    c = ajouter_candidat(app, donnees, "ana", 400)
    assert derniere_action(app, c) is None
    se_connecter(client)
    avant = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    ACTIONS[action](client, c, app)
    date = derniere_action(app, c)
    assert date is not None and date >= avant
    assert a_purger(app) == []  # l'ancienne candidature est maintenant gardée


def test_cv_analyse_et_saisie_invalide_ne_comptent_pas(app, client, donnees, monkeypatch):
    from app.espace import routes

    monkeypatch.setattr(routes, "extraire_texte_cv", lambda nom: ("Comptabilité et gestion.", 1))
    c = ajouter_candidat(app, donnees, "ana", 400)
    se_connecter(client)
    client.get(f"/pt/espace/candidats/{c}/cv")
    poster(client, f"/candidats/{c}/analyser")
    poster(client, f"/candidats/{c}/statut", {"statut": "inconnu"})  # 400 : rien n'est enregistré
    poster(client, f"/candidats/{c}/statut", {"statut": "recu"})  # statut inchangé : pas une action
    assert derniere_action(app, c) is None
    assert a_purger(app) == ["ana"]
