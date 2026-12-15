"""Tests de la planification des entretiens (étape 7 de la v3)."""

import re
from datetime import datetime, timedelta, timezone

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t
from app.models import (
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

ADMIN = "admin@mwene.test"
RH = "rh@client.test"
RH_AUTRE = "rh@autre.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice

# Une date future, même dans plusieurs années.
ANNEE = datetime.now(timezone.utc).year + 1


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        portugal = db.session.execute(db.select(Country).filter_by(code="PT")).scalar_one()  # pays initial, fuseau Europe/Lisbon
        entreprise = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        lisbonne = Company(nom="Lisboa Lda", country=portugal, fuseau_horaire="Europe/Lisbon")
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=entreprise)
        rh_autre = User(email=RH_AUTRE, company=lisbonne)
        for compte in (admin, rh, rh_autre):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")
        offre_autre = JobOffer(company=lisbonne, titre="Contabilista PT", description="D", langue="pt", devise="EUR")

        def candidat(offre, nom, langue):
            return Candidate(offre=offre, nom=nom, email=f"{nom}@exemple.test", cv_fichier=secrets_hex(nom),
                             consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
                             consentement_langue=langue)

        ana = candidat(offre, "ana", "fr")
        bruno = candidat(offre_autre, "bruno", "en")
        db.session.add_all([entreprise, lisbonne, admin, rh, rh_autre, offre, offre_autre, ana, bruno])
        db.session.commit()
        return {"ana": ana.id, "bruno": bruno.id}


def secrets_hex(graine):
    return (graine.encode().hex() * 32)[:32] + ".pdf"


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


# « prevenir_candidat » : la case est cochée par défaut (finalisation, point 7).
FORMULAIRE = {"date": f"{ANNEE}-03-15", "heure": "14:00", "duree": "45", "mode": "visio",
              "lieu": "https://visio.exemple.test/salle", "prevenir_candidat": "oui"}


def planifier(client, id_candidat, **champs):
    return client.post(f"/pt/espace/candidats/{id_candidat}/entretiens",
                       data={**FORMULAIRE, **champs, "csrf_token": jeton(client)})


def entretiens(app):
    with app.app_context():
        liste = db.session.execute(db.select(Interview)).scalars().all()
        for entretien in liste:
            db.session.expunge(entretien)
        return liste


def statut_candidat(app, id_candidat):
    with app.app_context():
        return db.session.get(Candidate, id_candidat).statut


# --- Planifier ---------------------------------------------------------------------------


def test_heure_de_luanda_enregistree_en_utc(app, client, donnees, courriels):
    se_connecter(client, RH)
    reponse = planifier(client, donnees["ana"])
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith(f"/pt/espace/candidats/{donnees['ana']}#entretiens")
    (entretien,) = entretiens(app)
    assert entretien.debut == datetime(ANNEE, 3, 15, 13, 0)  # 14:00 à Luanda = 13:00 UTC
    assert (entretien.duree_minutes, entretien.mode, entretien.statut) == (45, "visio", "prevu")
    # Le statut du candidat ne change pas.
    assert statut_candidat(app, donnees["ana"]) == "recu"


def test_email_au_candidat_dans_sa_langue_avec_le_fuseau(client, donnees, courriels):
    se_connecter(client, RH)
    planifier(client, donnees["ana"])
    (message,) = courriels
    assert message["To"] == "ana@exemple.test"
    assert message["Subject"] == "Entretien : Contabilista"
    corps = message.get_content()
    # Date en toutes lettres, avec l'année, comme dans l'Espace (jamais 2027-03-15).
    jour = t("date_jours", "fr").split("|")[datetime(ANNEE, 3, 15).weekday()]
    assert f"Date : {jour} 15 mars {ANNEE}\n" in corps
    assert f"{ANNEE}-03-15" not in corps
    # Nom lisible du fuseau, comme dans l'Espace (jamais le nom IANA).
    assert "14:00 (heure de Luanda)" in corps
    assert "Africa/Luanda" not in corps
    assert t("entretien_mode_visio", "fr") in corps
    assert "https://visio.exemple.test/salle" in corps


def test_heure_d_ete_lisbonne(app, client, donnees, courriels):
    se_connecter(client, RH_AUTRE)
    planifier(client, donnees["bruno"], date=f"{ANNEE}-07-15", heure="10:00")
    assert entretiens(app)[0].debut == datetime(ANNEE, 7, 15, 9, 0)  # UTC+1 en été
    assert "10:00 (Lisbon time)" in courriels[0].get_content()


def dernier_dimanche(annee, mois):
    jour = datetime(annee, mois + 1, 1) - timedelta(days=1)
    return jour - timedelta(days=(jour.weekday() + 1) % 7)


@pytest.mark.parametrize("mois,cle", [(3, "fuseau_error_nonexistent_time"), (10, "fuseau_error_ambiguous_time")])
def test_heure_inexistante_ou_ambigue(app, client, donnees, courriels, mois, cle):
    """À Lisbonne, le dernier dimanche de mars, 1:30 n'existe pas ; le dernier
    dimanche d'octobre, 1:30 existe deux fois."""
    se_connecter(client, RH_AUTRE)
    jour = dernier_dimanche(ANNEE, mois).strftime("%Y-%m-%d")
    reponse = planifier(client, donnees["bruno"], date=jour, heure="01:30")
    assert reponse.status_code == 400
    assert str(escape(t(cle, "pt"))) in reponse.get_data(as_text=True)
    assert entretiens(app) == []
    assert courriels == []


@pytest.mark.parametrize("champs,cle", [
    ({"date": "2020-01-01"}, "entretien_error_past"),
    ({"date": ""}, "entretien_error_date"),
    ({"date": "15/03/2027"}, "entretien_error_date"),
    ({"heure": "25:00"}, "entretien_error_date"),
    ({"duree": "5"}, "entretien_error_duration"),
    ({"duree": "481"}, "entretien_error_duration"),
    ({"duree": "-30"}, "entretien_error_duration"),
    ({"mode": "pigeon"}, "entretien_error_mode"),
    ({"lieu": "x" * 501}, "entretien_error_place_long"),
])
def test_saisie_invalide(app, client, donnees, courriels, champs, cle):
    se_connecter(client, RH)
    reponse = planifier(client, donnees["ana"], **champs)
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert str(escape(t(cle, "pt"))).split("{")[0] in html
    assert 'aria-invalid="true"' in html
    assert entretiens(app) == []
    assert courriels == []


def test_saisie_gardee_apres_erreur(client, donnees):
    se_connecter(client, RH)
    html = planifier(client, donnees["ana"], duree="5", lieu="Rua 1").get_data(as_text=True)
    assert 'value="Rua 1"' in html
    assert f'value="{ANNEE}-03-15"' in html


# --- Affichage ----------------------------------------------------------------------------


def test_fiche_affiche_l_entretien_dans_le_fuseau(client, donnees):
    se_connecter(client, RH)
    planifier(client, donnees["ana"])
    html = client.get(f"/pt/espace/candidats/{donnees['ana']}").get_data(as_text=True)
    fuseau = re.search(r'<span class="espace-agenda__fuseau">([^<]+)</span>', html).group(1)
    # « segunda-feira, 15 de março [de 2027], 14:00 (hora de Luanda) » : lisible, jamais le nom IANA.
    assert "15 de março" in fuseau and fuseau.endswith(", 14:00 (hora de Luanda)")
    assert "Africa/Luanda" not in fuseau
    assert f'<time datetime="{ANNEE}-03-15T14:00">' in html
    assert '<a href="https://visio.exemple.test/salle" rel="noopener noreferrer"' in html


@pytest.mark.parametrize("lieu", ["javascript:alert(1)", "http://visio.exemple.test", "<script>x</script>"])
def test_lien_non_https_jamais_cliquable(client, donnees, lieu):
    se_connecter(client, RH)
    planifier(client, donnees["ana"], lieu=lieu)
    html = client.get(f"/pt/espace/candidats/{donnees['ana']}").get_data(as_text=True)
    assert f'href="{escape(lieu)}"' not in html
    assert "<script>x</script>" not in html


@pytest.mark.parametrize("lang", LANGUES)
def test_carte_traduite(client, donnees, lang):
    se_connecter(client, RH)
    html = client.get(f"/{lang}/espace/candidats/{donnees['ana']}").get_data(as_text=True)
    assert str(escape(t("entretien_new_title", lang))) in html
    nom = t("fuseau_heure_de", lang).replace("{ville}", "Luanda")
    assert str(escape(t("entretien_timezone_hint", lang))).replace("{fuseau}", nom) in html


# --- Annuler -------------------------------------------------------------------------------


def test_annuler(app, client, donnees, courriels):
    se_connecter(client, RH)
    planifier(client, donnees["ana"])
    id_entretien = entretiens(app)[0].id
    reponse = client.post(f"/pt/espace/entretiens/{id_entretien}/annuler", data={"csrf_token": jeton(client)})
    assert reponse.status_code == 302
    assert entretiens(app)[0].statut == "annule"
    assert courriels[-1]["Subject"] == "Entretien annulé : Contabilista"
    assert "14:00 (heure de Luanda)" in courriels[-1].get_content()
    assert "Africa/Luanda" not in courriels[-1].get_content()
    # Une deuxième annulation n'envoie rien de plus.
    client.post(f"/pt/espace/entretiens/{id_entretien}/annuler", data={"csrf_token": jeton(client)})
    assert len(courriels) == 2
    assert statut_candidat(app, donnees["ana"]) == "recu"


# --- Sécurité ------------------------------------------------------------------------------


def test_isolation_planifier(app, client, donnees, courriels):
    se_connecter(client, RH_AUTRE)
    assert planifier(client, donnees["ana"]).status_code == 404
    assert entretiens(app) == [] and courriels == []


def test_isolation_annuler(app, client, donnees, courriels):
    se_connecter(client, RH)
    planifier(client, donnees["ana"])
    id_entretien = entretiens(app)[0].id
    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client)})
    se_connecter(client, RH_AUTRE)
    reponse = client.post(f"/pt/espace/entretiens/{id_entretien}/annuler", data={"csrf_token": jeton(client)})
    assert reponse.status_code == 404
    assert entretiens(app)[0].statut == "prevu"


def test_admin_403(client, donnees):
    se_connecter(client, ADMIN)
    assert planifier(client, donnees["ana"]).status_code == 403


def test_sans_csrf(app, client, donnees):
    se_connecter(client, RH)
    reponse = client.post(f"/pt/espace/candidats/{donnees['ana']}/entretiens", data=FORMULAIRE)
    assert reponse.status_code == 400
    assert entretiens(app) == []


def test_get_405(client, donnees):
    se_connecter(client, RH)
    assert client.get(f"/pt/espace/candidats/{donnees['ana']}/entretiens").status_code == 405


def test_supprimer_le_candidat_supprime_ses_entretiens(app, client, donnees, tmp_path):
    from app.cv import enregistrer_cv

    with app.app_context():
        candidat = db.session.get(Candidate, donnees["ana"])
        candidat.cv_fichier = enregistrer_cv(b"%PDF-1.4 ana")
        db.session.commit()
    se_connecter(client, RH)
    planifier(client, donnees["ana"])
    client.post(f"/pt/espace/candidats/{donnees['ana']}/supprimer", data={"csrf_token": jeton(client)})
    assert entretiens(app) == []


@pytest.mark.parametrize("lang, attendu", [("pt", "10:30 (hora de Lisboa)"), ("fr", "10:30 (heure de Lisbonne)"),
                                           ("en", "10:30 (Lisbon time)")])
def test_email_fuseau_lisible_dans_la_langue_du_candidat(app, lang, attendu, courriels):
    """Le nom du fuseau suit la langue du candidat (ville traduite : Lisbonne, Lisboa)."""
    from app.notifications import notifier_entretien

    with app.app_context():
        ajouter_pays_initiaux()
        portugal = db.session.execute(db.select(Country).filter_by(code="PT")).scalar_one()
        entreprise = Company(nom="Empresa Lisboa", country=portugal, fuseau_horaire="Europe/Lisbon")
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="EUR")
        candidat = Candidate(offre=offre, nom="Ana", email="ana@exemple.test", cv_fichier="a" * 32 + ".pdf",
                             consentement_le=datetime(2026, 1, 1), consentement_version="2", consentement_langue=lang)
        # 10:30 UTC en janvier = 10:30 à Lisbonne (pas d'heure d'été).
        entretien = Interview(candidat=candidat, debut=datetime(ANNEE + 1, 1, 12, 10, 30), duree_minutes=30, mode="visio")
        db.session.add_all([entreprise, offre, candidat, entretien])
        db.session.commit()
        for annule in (False, True):
            notifier_entretien(entretien, annule=annule)
    for message in courriels[-2:]:
        assert attendu in message.get_content()
        assert "Europe/Lisbon" not in message.get_content()


# --- Case « Prévenir le candidat par e-mail » (finalisation, point 7) -------------------


def sans_la_case():
    """Le formulaire tel qu'un navigateur l'envoie quand la case est décochée."""
    return {cle: valeur for cle, valeur in FORMULAIRE.items() if cle != "prevenir_candidat"}


@pytest.mark.parametrize("lang", LANGUES)
def test_case_prevenir_cochee_par_defaut(client, donnees, lang):
    se_connecter(client, RH)
    html = client.get(f"/{lang}/espace/candidats/{donnees['ana']}").get_data(as_text=True)
    assert ('<input aria-describedby="interview-notify-hint" id="interview-notify" name="prevenir_candidat" '
            'type="checkbox" value="oui" checked=""/>') in html
    assert f'<label for="interview-notify">{escape(t("entretien_notify_label", lang))}</label>' in html


def test_case_cochee_un_email_au_candidat(app, client, donnees, courriels):
    from app.models import ActionLog

    se_connecter(client, RH)
    assert planifier(client, donnees["ana"]).status_code == 302
    assert [m["To"] for m in courriels] == ["ana@exemple.test"]
    with app.app_context():
        assert db.session.execute(db.select(ActionLog.detail).filter_by(action="entretien_planifie")).scalar_one() == "avec_email"


def test_case_decochee_aucun_email(app, client, donnees, courriels):
    from app.models import ActionLog

    se_connecter(client, RH)
    reponse = client.post(f"/pt/espace/candidats/{donnees['ana']}/entretiens",
                          data={**sans_la_case(), "csrf_token": jeton(client)})
    assert reponse.status_code == 302
    assert courriels == []
    assert len(entretiens(app)) == 1  # l'entretien est bien planifié
    with app.app_context():
        assert db.session.execute(db.select(ActionLog.detail).filter_by(action="entretien_planifie")).scalar_one() == "sans_email"
    html = client.get(f"/fr/espace/candidats/{donnees['ana']}").get_data(as_text=True)
    assert escape(t("historique_detail_sans_email", "fr")) in html


def test_case_decochee_reste_decochee_apres_une_erreur(client, donnees, courriels):
    se_connecter(client, RH)
    reponse = client.post(f"/pt/espace/candidats/{donnees['ana']}/entretiens",
                          data={**sans_la_case(), "duree": "5", "csrf_token": jeton(client)})
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert 'name="prevenir_candidat" type="checkbox" value="oui"/>' in html  # sans checked
    reponse = client.post(f"/pt/espace/candidats/{donnees['ana']}/entretiens",
                          data={**FORMULAIRE, "duree": "5", "csrf_token": jeton(client)})
    assert 'name="prevenir_candidat" type="checkbox" value="oui" checked=""/>' in reponse.get_data(as_text=True)
    assert courriels == []


def test_annulation_previent_toujours_le_candidat(app, client, donnees, courriels):
    """Choix provisoire : même planifié sans e-mail, l'annulation est envoyée."""
    se_connecter(client, RH)
    client.post(f"/pt/espace/candidats/{donnees['ana']}/entretiens", data={**sans_la_case(), "csrf_token": jeton(client)})
    id_entretien = entretiens(app)[0].id
    client.post(f"/pt/espace/entretiens/{id_entretien}/annuler", data={"csrf_token": jeton(client)})
    assert len(courriels) == 1 and courriels[0]["Subject"].startswith("Entretien annulé")


# Date en toutes lettres dans la langue du candidat (défaut de l'audit) : jamais 2025-01-14.
DATES_EN_TOUTES_LETTRES = {
    "pt": ("Data: terça-feira, 14 de janeiro de 2025\n", "A entrevista de terça-feira, 14 de janeiro de 2025 às 10:30"),
    "fr": ("Date : mardi 14 janvier 2025\n", "L'entretien du mardi 14 janvier 2025 à 10:30"),
    "en": ("Date: Tuesday 14 January 2025\n", "The interview on Tuesday 14 January 2025 at 10:30"),
}


@pytest.mark.parametrize("lang", LANGUES)
def test_email_date_en_toutes_lettres_dans_la_langue_du_candidat(app, lang, courriels):
    from app.notifications import notifier_entretien

    with app.app_context():
        ajouter_pays_initiaux()
        portugal = db.session.execute(db.select(Country).filter_by(code="PT")).scalar_one()
        entreprise = Company(nom="Empresa Lisboa", country=portugal, fuseau_horaire="Europe/Lisbon")
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="EUR")
        candidat = Candidate(offre=offre, nom="Ana", email="ana@exemple.test", cv_fichier="b" * 32 + ".pdf",
                             consentement_le=datetime(2025, 1, 1), consentement_version="2", consentement_langue=lang)
        # Mardi 14 janvier 2025, 10:30 UTC = 10:30 à Lisbonne. La langue de la page n'intervient pas.
        entretien = Interview(candidat=candidat, debut=datetime(2025, 1, 14, 10, 30), duree_minutes=30, mode="visio")
        db.session.add_all([entreprise, offre, candidat, entretien])
        db.session.commit()
        notifier_entretien(entretien)
        notifier_entretien(entretien, annule=True)
    planifie, annule = (m.get_content() for m in courriels)
    attendu_planifie, attendu_annule = DATES_EN_TOUTES_LETTRES[lang]
    assert attendu_planifie in planifie
    assert attendu_annule in annule
    for corps in (planifie, annule):
        assert "2025-01-14" not in corps
