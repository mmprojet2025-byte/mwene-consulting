"""Accès consultant des administrateurs Mwene (finalisation de la v3, point 3).

Un administrateur choisit une entreprise active, travaille dans son Espace avec un
bandeau visible, et chaque action est notée avec son compte. Un compte client ne
peut jamais l'utiliser (403) et son isolation ne change pas.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from markupsafe import escape

from app.cv import enregistrer_cv
from app.i18n import LANGUES, t
from app.models import (
    VERSION_CONSENTEMENT,
    ActionLog,
    Candidate,
    Company,
    Country,
    JobOffer,
    User,
    ajouter_pays_initiaux,
    db,
)
from app.securite import CLE_CONSULTANT

ADMIN = "admin@mwene.test"
RH_A = "rh@entreprise-a.test"
RH_B = "rh@entreprise-b.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice
ANNEE = datetime.now(timezone.utc).year + 1
RACINE = Path(__file__).resolve().parent.parent


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


def nouveau_candidat(offre, nom, email):
    return Candidate(
        offre=offre, nom=nom, email=email, cv_fichier=enregistrer_cv(b"%PDF-1.4 cv"),
        consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
        consentement_langue="pt",
    )


@pytest.fixture
def donnees(app):
    """A (Angola) et B (Portugal) actives, C désactivée ; un compte chez A et chez B,
    un administrateur ; une offre et un candidat chez A et chez B."""
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        portugal = db.session.execute(db.select(Country).filter_by(code="PT")).scalar_one()
        a = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        b = Company(nom="Lisboa SA", country=portugal, fuseau_horaire="Europe/Lisbon")
        c = Company(nom="Fermée SARL", country=angola, active=False)
        comptes = [User(email=ADMIN, is_admin=True), User(email=RH_A, company=a), User(email=RH_B, company=b)]
        for compte in comptes:
            compte.set_password(MOT_DE_PASSE)
        offre_a = JobOffer(company=a, titre="Contabilista A", description="Contabilidade.", langue="pt", devise="AOA")
        offre_b = JobOffer(company=b, titre="Jurista B", description="Direito.", langue="pt", devise="EUR")
        candidat_a = nouveau_candidat(offre_a, "Ana", "ana@exemple.test")
        candidat_b = nouveau_candidat(offre_b, "Bruno", "bruno@exemple.test")
        db.session.add_all([a, b, c, *comptes, offre_a, offre_b, candidat_a, candidat_b])
        db.session.commit()
        return {"a": a.id, "b": b.id, "c": c.id, "admin": comptes[0].id,
                "offre_a": offre_a.id, "offre_b": offre_b.id,
                "candidat_a": candidat_a.id, "candidat_b": candidat_b.id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email):
    adresse = "/pt/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def poster(client, chemin, formulaire=None):
    return client.post(f"/pt/espace{chemin}", data={**(formulaire or {}), "csrf_token": jeton(client)})


def travailler_pour(client, id_entreprise):
    return poster(client, f"/admin/consultant/{id_entreprise}")


def historique(app):
    with app.app_context():
        return [(l.action, l.detail, l.company_id, l.compte_id)
                for l in db.session.execute(db.select(ActionLog).order_by(ActionLog.id)).scalars()]


# --- Un compte client ne peut jamais l'utiliser -------------------------------------


@pytest.mark.parametrize("methode, chemin", [
    ("get", "/admin/consultant"),
    ("post", "/admin/consultant/{a}"),
    ("post", "/admin/consultant/{b}"),
    ("post", "/consultant/quitter"),
])
def test_compte_client_recoit_403(client, donnees, methode, chemin):
    se_connecter(client, RH_A)
    chemin = chemin.format(**donnees)
    reponse = client.get(f"/pt/espace{chemin}") if methode == "get" else poster(client, chemin)
    assert reponse.status_code == 403
    with client.session_transaction() as session:
        assert CLE_CONSULTANT not in session


def test_cle_falsifiee_dans_la_session_d_un_client_ne_change_rien(client, donnees):
    """Même avec l'id de B glissé dans sa session, le compte de A ne voit que A."""
    se_connecter(client, RH_A)
    with client.session_transaction() as session:
        session[CLE_CONSULTANT] = donnees["b"]
    html = client.get("/pt/espace/offres").get_data(as_text=True)
    assert "Contabilista A" in html and "Jurista B" not in html
    assert client.get(f"/pt/espace/candidats/{donnees['candidat_b']}").status_code == 404
    assert client.get(f"/pt/espace/offres/{donnees['offre_b']}").status_code == 404
    assert 'class="bandeau-consultant"' not in html


def test_non_connecte_redirige_vers_la_connexion(client, donnees):
    assert client.get("/pt/espace/admin/consultant").status_code == 302


# --- L'administrateur travaille pour une entreprise ----------------------------------


def test_administrateur_sans_acces_consultant_recoit_403(client, donnees):
    se_connecter(client, ADMIN)
    assert client.get("/pt/espace/offres").status_code == 403
    assert client.get(f"/pt/espace/candidats/{donnees['candidat_a']}").status_code == 403


@pytest.mark.parametrize("lang", LANGUES)
def test_page_de_choix_liste_les_entreprises_actives(client, donnees, lang):
    se_connecter(client, ADMIN)
    html = client.get(f"/{lang}/espace/admin/consultant").get_data(as_text=True)
    assert html.count("<h1") == 1
    assert "Kianda Lda" in html and "Lisboa SA" in html
    assert "Fermée SARL" not in html
    assert f"/{lang}/espace/admin/consultant/{donnees['a']}" in html
    assert texte("consultant_start", lang) in html


@pytest.mark.parametrize("lang", LANGUES)
def test_bandeau_visible_et_donnees_de_l_entreprise_choisie(client, donnees, lang):
    se_connecter(client, ADMIN)
    reponse = travailler_pour(client, donnees["a"])
    assert reponse.status_code == 302 and reponse.headers["Location"].endswith("/pt/espace/tableau-de-bord")
    for chemin in ("tableau-de-bord", "offres", f"offres/{donnees['offre_a']}", f"candidats/{donnees['candidat_a']}",
                   f"offres/{donnees['offre_a']}/candidats", "admin"):
        html = client.get(f"/{lang}/espace/{chemin}").get_data(as_text=True)
        bandeau = html[html.index('class="bandeau-consultant"'):]
        bandeau = bandeau[:bandeau.index("</div>")]
        assert f"{texte('consultant_banner', lang)} <strong>Kianda Lda</strong>" in bandeau
        assert texte("consultant_stop", lang) in bandeau and 'name="csrf_token"' in bandeau
    offres = client.get(f"/{lang}/espace/offres").get_data(as_text=True)
    assert "Contabilista A" in offres and "Jurista B" not in offres



@pytest.mark.parametrize("lang", LANGUES)
def test_bouton_quitter_court_sur_telephone(client, donnees, lang):
    """Revue UI/UX, point 3 : libellé court visible sur téléphone, nom complet annoncé
    aux lecteurs d'écran ; le libellé visible est le début du nom (WCAG 2.5.3)."""
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    html = client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True)
    bandeau = html[html.index('class="bandeau-consultant"'):]
    bouton = re.search(r"<button[^>]*>.*?</button>", bandeau, re.S).group(0)
    assert f'aria-label="{texte("consultant_stop", lang)}"' in bouton
    assert f'<span class="bandeau-consultant__long">{texte("consultant_stop", lang)}</span>' in bouton
    assert f'<span aria-hidden="true" class="bandeau-consultant__court">{texte("consultant_stop_short", lang)}</span>' in bouton
    assert t("consultant_stop", lang).startswith(t("consultant_stop_short", lang))


def test_bandeau_fin_sur_telephone_avec_44_px_de_zone_tactile():
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    assert ".bandeau-consultant__court { display: none; }" in css
    regle = css.index("  .bandeau-consultant__quitter { flex-shrink: 0; min-height: 44px;")
    bloc = css[css.rindex("@media (max-width: 640px) {", 0, regle):regle]
    assert "}\n}" not in bloc and "padding: 0 8px 0 16px;" in bloc

def test_isolation_pendant_l_acces_consultant(client, donnees):
    """Pour A, l'administrateur ne voit rien de B (404, comme un compte de A)."""
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    assert client.get(f"/pt/espace/candidats/{donnees['candidat_a']}").status_code == 200
    for chemin in (f"/candidats/{donnees['candidat_b']}", f"/offres/{donnees['offre_b']}",
                   f"/offres/{donnees['offre_b']}/candidats", f"/candidats/{donnees['candidat_b']}/cv"):
        assert client.get(f"/pt/espace{chemin}").status_code == 404
    assert poster(client, f"/candidats/{donnees['candidat_b']}/statut", {"statut": "retenu"}).status_code == 404


def test_actions_notees_avec_le_compte_de_l_administrateur(app, client, donnees, monkeypatch, courriels):
    from app.espace import routes

    monkeypatch.setattr(routes, "extraire_texte_cv", lambda nom: ("Contabilidade.", 1))
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    c = donnees["candidat_a"]
    poster(client, f"/candidats/{c}/statut", {"statut": "preselectionne"})
    poster(client, f"/candidats/{c}/analyser")
    poster(client, f"/candidats/{c}/entretiens",
           {"date": f"{ANNEE}-03-15", "heure": "14:00", "duree": "45", "mode": "visio", "lieu": ""})
    poster(client, f"/candidats/{c}/courrier/convocation", {"langue": "pt", "sujet": "Convocatória", "texte": "Olá."})
    reponse = poster(client, "/offres/nouvelle", {"titre": "Auditor", "description": "Auditoria.", "langue": "pt", "lieu": "Luanda", "type_contrat": "cdi", "temps_travail": "plein"})
    assert reponse.status_code == 302
    lignes = historique(app)
    assert [l[0] for l in lignes] == ["consultant_debut", "statut_change", "analyse_faite", "entretien_planifie",
                                      "courrier_envoye", "offre_creee"]
    assert all(l[2] == donnees["a"] and l[3] == donnees["admin"] for l in lignes)
    with app.app_context():
        offre = db.session.execute(db.select(JobOffer).filter_by(titre="Auditor")).scalar_one()
        assert offre.company_id == donnees["a"] and offre.devise == "AOA"
    # La convocation part avec Reply-To = l'administrateur (choix provisoire).
    assert courriels[-1]["Reply-To"] == ADMIN
    # Sur la fiche, l'auteur affiché est « Consultant Mwene », jamais l'e-mail de l'administrateur.
    html = client.get(f"/fr/espace/candidats/{c}").get_data(as_text=True)
    bloc = html[html.index('id="historique"'):]
    assert texte("historique_auteur_mwene", "fr") in bloc and ADMIN not in bloc


def test_entretien_dans_le_fuseau_de_l_entreprise_choisie(app, client, donnees):
    """B est à Lisbonne : 14:00 en mars = 14:00 UTC (pas encore l'heure d'été)."""
    from app.models import Interview

    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["b"])
    poster(client, f"/candidats/{donnees['candidat_b']}/entretiens",
           {"date": f"{ANNEE}-03-15", "heure": "14:00", "duree": "45", "mode": "visio", "lieu": ""})
    with app.app_context():
        assert db.session.execute(db.select(Interview.debut)).scalar_one() == datetime(ANNEE, 3, 15, 14, 0)


def test_quitter(app, client, donnees):
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    reponse = poster(client, "/consultant/quitter")
    assert reponse.status_code == 302 and reponse.headers["Location"].endswith("/pt/espace/admin/consultant")
    assert client.get("/pt/espace/offres").status_code == 403
    html = client.get("/pt/espace/admin").get_data(as_text=True)
    assert 'class="bandeau-consultant"' not in html
    assert [l[0] for l in historique(app)] == ["consultant_debut", "consultant_fin"]


def test_deconnexion_en_mode_consultant(app, client, donnees):
    """Défaut de l'audit : la déconnexion note « consultant_fin » et vide la session."""
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    reponse = poster(client, "/deconnexion")
    assert reponse.status_code == 302 and reponse.headers["Location"].endswith("/pt/espace/connexion")
    with app.app_context():
        id_admin = db.session.execute(db.select(User.id).filter_by(email=ADMIN)).scalar_one()
    assert historique(app) == [("consultant_debut", None, donnees["a"], id_admin),
                               ("consultant_fin", None, donnees["a"], id_admin)]
    with client.session_transaction() as session:
        assert CLE_CONSULTANT not in session
        assert set(session) <= {"_flashes"}  # seul le message « déconnecté » reste
    # En se reconnectant, l'administrateur n'est plus en mode consultant.
    se_connecter(client, ADMIN)
    assert client.get("/pt/espace/offres").status_code == 403


def test_deconnexion_sans_mode_consultant_ne_note_rien(app, client, donnees):
    se_connecter(client, ADMIN)
    poster(client, "/deconnexion")
    se_connecter(client, RH_A)
    poster(client, "/deconnexion")
    assert historique(app) == []
    with client.session_transaction() as session:
        assert set(session) <= {"_flashes"}


def test_changer_d_entreprise(app, client, donnees):
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    travailler_pour(client, donnees["b"])
    html = client.get("/pt/espace/offres").get_data(as_text=True)
    assert "Jurista B" in html and "Contabilista A" not in html
    assert [(l[0], l[2]) for l in historique(app)] == [
        ("consultant_debut", donnees["a"]), ("consultant_fin", donnees["a"]), ("consultant_debut", donnees["b"])]


def test_entreprise_desactivee_refusee(client, donnees):
    se_connecter(client, ADMIN)
    reponse = travailler_pour(client, donnees["c"])
    assert reponse.status_code == 400
    assert texte("consultant_error_inactive") in reponse.get_data(as_text=True)
    assert client.get("/pt/espace/offres").status_code == 403


def test_entreprise_inexistante_404(client, donnees):
    se_connecter(client, ADMIN)
    assert travailler_pour(client, 9999).status_code == 404


def test_entreprise_desactivee_pendant_l_acces(app, client, donnees):
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    with app.app_context():
        db.session.get(Company, donnees["a"]).active = False
        db.session.commit()
    assert client.get("/pt/espace/offres").status_code == 403
    with client.session_transaction() as session:
        assert CLE_CONSULTANT not in session


def test_jeton_csrf_obligatoire(client, donnees):
    se_connecter(client, ADMIN)
    assert client.post(f"/pt/espace/admin/consultant/{donnees['a']}").status_code == 400
    assert client.get("/pt/espace/offres").status_code == 403
    travailler_pour(client, donnees["a"])
    assert client.post("/pt/espace/consultant/quitter").status_code == 400
    assert client.get("/pt/espace/offres").status_code == 200


def test_menu_de_l_entreprise_avec_l_administration(client, donnees):
    se_connecter(client, ADMIN)
    travailler_pour(client, donnees["a"])
    html = client.get("/pt/espace/offres").get_data(as_text=True)
    menu = html[html.index('class="espace-menu"'):html.index("</header>")]
    assert 'href="/pt/espace/offres"' in menu and 'href="/pt/espace/admin"' in menu
    assert "<strong>Kianda Lda</strong>" in menu


@pytest.mark.parametrize("lang", LANGUES)
def test_tableau_de_bord_sans_raccourcis_de_l_administration(client, donnees, lang):
    """Défaut de l'audit : en accès consultant, le tableau de bord est celui de
    l'entreprise, sans les tuiles de l'administration (le lien du menu suffit)."""
    se_connecter(client, ADMIN)
    tuile = f'<a class="card espace-tile" href="/{lang}/espace/admin/pays">'
    assert tuile in client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True)
    travailler_pour(client, donnees["a"])
    html = client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True)
    assert 'class="card espace-tile"' not in html
    assert escape(t("compte_tile_text", lang)) not in html
    menu = html[html.index('class="espace-menu"'):html.index("</header>")]
    assert f'href="/{lang}/espace/admin"' in menu


def test_une_seule_fonction_decide_de_l_entreprise():
    """Les routes de l'Espace ne lisent plus l'entreprise du compte directement."""
    for fichier in ("app/espace/routes.py", "app/__init__.py", "app/templates/espace/_menu.html"):
        contenu = (RACINE / fichier).read_text(encoding="utf-8")
        assert "current_user.company" not in contenu, fichier
