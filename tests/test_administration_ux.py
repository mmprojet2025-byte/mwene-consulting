"""Administration (revue UI/UX, point 7) : lien « Accès consultant » dans le menu,
tableau de bord de l'administrateur avec des nombres par entreprise active (aucune
donnée personnelle), et liste déroulante des fuseaux sur la page Pays."""

import re
from datetime import datetime, timezone

import pytest
from flask_login import login_user
from markupsafe import escape

from app.espace.routes import _chiffres_par_entreprise
from app.fuseaux import fuseau_valide, fuseaux_par_region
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
from app.securite import CLE_CONSULTANT

ADMIN = "admin@mwene.test"
RH = "rh@client.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


def candidat(offre, numero, statut):
    return Candidate(offre=offre, nom=f"Pessoa Secreta {numero}", email=f"secret{numero}@exemple.test",
                     cv_fichier=f"{numero:032x}.pdf", consentement_le=datetime.now(timezone.utc),
                     consentement_version=VERSION_CONSENTEMENT, consentement_langue="pt", statut=statut)


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        kianda = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        bela = Company(nom="Bela SA", country=angola)
        fermee = Company(nom="Desativada SA", country=angola, active=False)
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=kianda)
        for compte in (admin, rh):
            compte.set_password(MOT_DE_PASSE)
        o1 = JobOffer(company=kianda, titre="Contabilista", description="D", langue="pt", devise="AOA")
        o2 = JobOffer(company=kianda, titre="Jurista", description="D", langue="pt", devise="AOA", statut="fermee")
        o3 = JobOffer(company=bela, titre="Rececionista", description="D", langue="pt", devise="AOA")
        o4 = JobOffer(company=fermee, titre="Motorista", description="D", langue="pt", devise="AOA")
        db.session.add_all([kianda, bela, fermee, admin, rh, o1, o2, o3, o4])
        # Kianda : 3 « reçues » (dont une sur une offre fermée), 1 présélectionnée ; 1 offre ouverte.
        for numero, (offre, statut) in enumerate([(o1, "recu"), (o1, "recu"), (o2, "recu"), (o1, "preselectionne"),
                                                  (o3, "refuse"), (o4, "recu")]):
            db.session.add(candidat(offre, numero, statut))
        db.session.commit()
        return {"kianda": kianda.id, "bela": bela.id, "fermee": fermee.id, "rh": rh.id, "admin": admin.id,
                "angola": angola.id}


def jeton(client, adresse="/pt/espace/tableau-de-bord"):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email=ADMIN, lang="pt"):
    adresse = f"/{lang}/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def menu(html):
    return html[html.index('<header class="espace-menu">'):html.index("</header>")]


def tableau_entreprises(html):
    debut = html.index('aria-labelledby="companies-title"')
    return html[debut:html.index("</section>", debut)]


# --- Menu ------------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_acces_consultant_dans_le_menu_de_l_administrateur(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = menu(client.get(f"/{lang}/espace/admin/consultant").get_data(as_text=True))
    liens = re.findall(r'<a class="espace-menu__lien"(?: aria-current="page")? href="([^"]+)"', html)
    assert liens == [f"/{lang}/espace/{chemin}" for chemin in
                     ("tableau-de-bord", "admin", "admin/consultant", "admin/pays", "mon-compte")]
    assert f'aria-current="page" href="/{lang}/espace/admin/consultant"' in html
    assert html.count('aria-current="page"') == 1
    assert texte("consultant_title", lang) in html and texte("espace_nav_consultant_short", lang) in html
    # Barre du bas à 5 colonnes : libellés courts (« Administration » ne tenait pas à 390 px).
    assert f'<span class="espace-menu__court">{texte("espace_nav_admin_short", lang)}</span>' in html
    assert f'<span class="espace-menu__court">{texte("espace_nav_account_short", lang)}</span>' in html
    assert '<ul class="espace-menu__liste--5">' in html  # barre du bas : 5 colonnes


def test_menu_de_l_entreprise_inchange(client, donnees):
    se_connecter(client, RH)
    html = menu(client.get("/pt/espace/tableau-de-bord").get_data(as_text=True))
    assert "/espace/admin/consultant" not in html
    assert "espace-menu__liste--5" not in html and html.count('class="espace-menu__lien"') == 4


def test_page_de_choix_en_acces_consultant_active_administration(client, donnees):
    se_connecter(client)
    client.post(f"/pt/espace/admin/consultant/{donnees['kianda']}", data={"csrf_token": jeton(client)})
    html = menu(client.get("/pt/espace/admin/consultant").get_data(as_text=True))
    assert 'aria-current="page" href="/pt/espace/admin"' in html


def test_barre_du_bas_a_5_colonnes_pour_l_administrateur():
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "app/static/css/style.css").read_text(encoding="utf-8")
    regle = css.index(".espace-menu__nav ul.espace-menu__liste--5 { grid-template-columns: repeat(5, minmax(0, 1fr)); }")
    assert css.rindex("@media (max-width: 900px) {", 0, regle) > css.rindex("}\n}", 0, regle)


# --- Tableau de bord de l'administrateur -----------------------------------------------------


def lignes_du_tableau(tableau):
    """[(nom, pays, à examiner, offres ouvertes)] dans l'ordre du tableau. Un nombre > 0
    est dans une pastille, 0 est écrit à part."""
    lignes = []
    for ligne in re.findall(r"<tr>(.*?)</tr>", tableau, re.S)[1:]:
        nom = re.search(r'<button class="lien-entreprise" type="submit">([^<]+)<', ligne).group(1)
        cellules = re.findall(r"<td[^>]*>(.*?)</td>", ligne, re.S)
        nombres = [re.search(r'<span class="(pastille|chiffre-admin__zero)">(\d+)</span>', c).groups() for c in cellules[2:]]
        lignes.append((nom, cellules[1], *nombres))
    return lignes


@pytest.mark.parametrize("lang", LANGUES)
def test_chiffres_par_entreprise_active(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True)
    tableau = tableau_entreprises(html)
    assert texte("admin_dashboard_companies_title", lang) in tableau
    assert texte("admin_dashboard_companies_hint", lang) in tableau
    entetes = re.findall(r'<th scope="col">([^<]+)</th>', tableau)
    assert entetes == [texte(cle, lang) for cle in ("admin_col_name", "admin_col_country",
                                                   "admin_dashboard_col_to_review", "admin_dashboard_col_open_offers")]
    # Le plus à examiner en haut ; l'entreprise désactivée n'apparaît pas. Kianda : 3 reçues
    # (offre fermée comprise), 1 offre ouverte ; la présélectionnée et la refusée ne comptent pas.
    angola = texte("country_ao", lang)
    assert lignes_du_tableau(tableau) == [
        ("Kianda Lda", angola, ("pastille", "3"), ("pastille", "1")),
        ("Bela SA", angola, ("chiffre-admin__zero", "0"), ("pastille", "1")),
    ]


@pytest.mark.parametrize("lang", LANGUES)
def test_le_nom_est_le_bouton_travailler_pour(client, donnees, lang):
    """Le nom de l'entreprise est le bouton (POST + CSRF) ; son nom accessible commence par
    le nom visible et dit l'action. Pas de gros bouton répété."""
    se_connecter(client, lang=lang)
    tableau = tableau_entreprises(client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True))
    formulaire = re.search(rf'<form action="/{lang}/espace/admin/consultant/{donnees["kianda"]}" class="form-entreprise" '
                           r'method="post">(.*?)</form>', tableau, re.S).group(1)
    assert 'name="csrf_token"' in formulaire
    assert (f'<button class="lien-entreprise" type="submit">Kianda Lda<span class="sr-only"> — '
            f'{texte("consultant_start", lang)}</span><span aria-hidden="true" class="lien-entreprise__fleche">→</span></button>'
            ) in formulaire
    assert "btn" not in tableau and "aria-label" not in formulaire
    assert tableau.count('class="lien-entreprise"') == 2


def test_le_bouton_ouvre_l_acces_consultant(client, donnees):
    se_connecter(client)
    reponse = client.post(f"/pt/espace/admin/consultant/{donnees['kianda']}", data={"csrf_token": jeton(client)})
    assert reponse.status_code == 302
    assert "Kianda Lda" in client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    sans_jeton = client.post(f"/pt/espace/admin/consultant/{donnees['bela']}")
    assert sans_jeton.status_code == 400


def test_tri_par_nom_a_egalite(app, client, donnees):
    """À égalité de candidatures à examiner, l'ordre est celui des noms (sans tenir compte
    des majuscules)."""
    with app.app_context():
        angola = db.session.get(Country, donnees["angola"])
        db.session.add_all([Company(nom="alfa Lda", country=angola), Company(nom="Zeta SA", country=angola)])
        db.session.commit()
    se_connecter(client)
    tableau = tableau_entreprises(client.get("/pt/espace/tableau-de-bord").get_data(as_text=True))
    assert [ligne[0] for ligne in lignes_du_tableau(tableau)] == ["Kianda Lda", "alfa Lda", "Bela SA", "Zeta SA"]


@pytest.mark.parametrize("lang", LANGUES)
def test_date_du_jour_et_pas_de_cartes_qui_repetent_le_menu(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True)
    contenu = html[html.index('<main id="main-content"'):html.index("</main>")]
    assert re.search(r'<p class="espace-date">[^<]+</p>\s*<h1 id="dashboard-title">', contenu)
    assert "espace-tile" not in contenu
    for cle in ("admin_intro", "consultant_intro", "pays_intro"):
        assert texte(cle, lang) not in contenu


def test_tableau_sans_debordement():
    """Rien d'insécable dans le tableau : il tient de 360 à 1440 px (vérifié dans Chrome)."""
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "app/static/css/style.css").read_text(encoding="utf-8")
    debut = css.index(".table--entreprises { table-layout: auto; }")
    bloc = css[debut:css.index(".pastille {", debut)]
    # Seule la flèche est insécable (elle suit le dernier mot du nom).
    assert bloc.count("nowrap") == 1 and ".lien-entreprise__fleche { margin-left: 6px; white-space: nowrap; }" in bloc
    assert "min-width" not in bloc and "overflow-wrap: anywhere;" in bloc  # un nom très long passe à la ligne


def test_aucune_donnee_personnelle(client, donnees):
    se_connecter(client)
    html = client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert "Pessoa Secreta" not in html and "@exemple.test" not in html
    assert "Desativada SA" not in html


def test_pas_de_chiffres_pour_un_client_ni_en_acces_consultant(client, donnees):
    se_connecter(client, RH)
    html = client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert 'id="companies-title"' not in html and "Bela SA" not in html
    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client)})
    se_connecter(client)
    client.post(f"/pt/espace/admin/consultant/{donnees['kianda']}", data={"csrf_token": jeton(client)})
    html = client.get("/pt/espace/tableau-de-bord").get_data(as_text=True)
    assert 'id="companies-title"' not in html and "Bela SA" not in html


def test_la_fonction_se_protege_elle_meme(app, donnees):
    """_chiffres_par_entreprise() ne renvoie rien à un compte client ni en accès consultant."""
    with app.test_request_context("/pt/espace/tableau-de-bord"):
        login_user(db.session.get(User, donnees["rh"]))
        assert _chiffres_par_entreprise() == []
    with app.test_request_context("/pt/espace/tableau-de-bord"):
        from flask import session
        login_user(db.session.get(User, donnees["admin"]))
        session[CLE_CONSULTANT] = donnees["kianda"]
        assert _chiffres_par_entreprise() == []
    with app.test_request_context("/pt/espace/tableau-de-bord"):
        login_user(db.session.get(User, donnees["admin"]))
        assert [(e.nom, n, o) for e, n, o in _chiffres_par_entreprise()] == [("Kianda Lda", 3, 1), ("Bela SA", 0, 1)]


@pytest.mark.parametrize("chemin", ["admin/consultant", "admin/pays"])
def test_compte_client_403(client, donnees, chemin):
    se_connecter(client, RH)
    assert client.get(f"/pt/espace/{chemin}").status_code == 403


# --- Page Pays : liste déroulante des fuseaux ---------------------------------------------


def test_fuseaux_par_region():
    groupes = dict(fuseaux_par_region())
    assert list(groupes) == ["africa", "america", "antarctica", "arctic", "asia", "atlantic",
                             "australia", "europe", "indian", "pacific", "other"]
    assert "Africa/Luanda" in groupes["africa"] and "Europe/Lisbon" in groupes["europe"]
    assert groupes["other"] == ["UTC"]
    tous = [nom for noms in groupes.values() for nom in noms]
    assert all(fuseau_valide(nom) for nom in tous)
    assert "US/Eastern" not in tous  # anciens noms non proposés…
    assert dict(fuseaux_par_region("US/Eastern"))["other"] == ["UTC", "US/Eastern"]  # … sauf le fuseau actuel
    assert dict(fuseaux_par_region("Pas/Un_Fuseau"))["other"] == ["UTC"]


@pytest.mark.parametrize("lang", LANGUES)
def test_liste_deroulante_groupee_avec_aide(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = client.get(f"/{lang}/espace/admin/pays/{donnees['angola']}").get_data(as_text=True)
    champ = html[html.index('<select'):]
    champ = champ[champ.index('id="country-timezone"') - 200:]
    champ = champ[champ.index("<select"):champ.index("</select>")]
    assert 'name="fuseau"' in champ and 'required=""' in champ
    assert f'<option value="">{texte("offres_choose", lang)}</option>' in champ
    for region in ("africa", "europe", "other"):
        assert f'<optgroup label="{texte("pays_timezone_region_" + region, lang)}">' in champ
    assert '<option value="Africa/Luanda" selected="">Africa/Luanda</option>' in champ
    assert champ.count('selected=""') == 1
    assert f'id="country-timezone-hint">{texte("pays_timezone_help", lang)} {texte("pays_timezone_hint", lang)}</span>' in html
    assert 'list="fuseaux"' not in html and "<datalist" not in html


def test_ancien_fuseau_garde_en_modifiant(app, client, donnees):
    with app.app_context():
        db.session.get(Country, donnees["angola"]).fuseau_par_defaut = "US/Eastern"
        db.session.commit()
    se_connecter(client)
    html = client.get(f"/pt/espace/admin/pays/{donnees['angola']}").get_data(as_text=True)
    assert '<option value="US/Eastern" selected="">US/Eastern</option>' in html


def test_fuseau_choisi_garde_apres_une_erreur(client, donnees):
    se_connecter(client)
    adresse = f"/pt/espace/admin/pays/{donnees['angola']}"
    reponse = client.post(adresse, data={"langue": "pt", "devise": "A", "fuseau": "Europe/Lisbon", "duree": "",
                                         "csrf_token": jeton(client, adresse)})
    assert reponse.status_code == 400
    assert '<option value="Europe/Lisbon" selected="">' in reponse.get_data(as_text=True)


@pytest.mark.parametrize("valeur", ["Lisboa", "Pas/Un_Fuseau", "../etc/passwd", ""])
def test_fuseau_hors_liste_refuse(app, client, donnees, valeur):
    """La liste déroulante ne remplace pas la vérification du serveur."""
    se_connecter(client)
    adresse = f"/pt/espace/admin/pays/{donnees['angola']}"
    reponse = client.post(adresse, data={"langue": "pt", "devise": "AOA", "fuseau": valeur, "duree": "",
                                         "csrf_token": jeton(client, adresse)})
    assert reponse.status_code == 400
    with app.app_context():
        assert db.session.get(Country, donnees["angola"]).fuseau_par_defaut == "Africa/Luanda"
