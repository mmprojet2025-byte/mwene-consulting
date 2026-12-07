"""Mise en page de l'Espace Recrutement et tableau de bord (maquettes v3,
docs/maquettes-v3/Main.dc.html et Mobile.dc.html)."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from flask import g, render_template_string
from markupsafe import escape

from app.i18n import LANGUES, TRADUCTIONS, t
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

RACINE = Path(__file__).resolve().parent.parent
ADMIN = "admin@mwene.test"
RH = "rh@client.test"
RH_AUTRE = "rh@autre.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


def maintenant():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def candidature(offre, nom, statut="recu", il_y_a=timedelta(0)):
    return Candidate(
        offre=offre, nom=nom, email=f"{nom.lower()}@exemple.test", cv_fichier=f"{abs(hash(nom)) % 10**32:032x}.pdf",
        consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
        consentement_langue="pt", statut=statut, cree_le=maintenant() - il_y_a,
    )


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        autre = Company(nom="Autre SA", country=angola, fuseau_horaire="Africa/Luanda")
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=entreprise)
        rh_autre = User(email=RH_AUTRE, company=autre)
        for compte in (admin, rh, rh_autre):
            compte.set_password(MOT_DE_PASSE)
        ancienne = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA",
                            cree_le=maintenant() - timedelta(days=10))
        recente = JobOffer(company=entreprise, titre="Rececionista", description="D", langue="fr", devise="AOA",
                           cree_le=maintenant() - timedelta(days=1))
        fermee = JobOffer(company=entreprise, titre="Motorista", description="D", langue="pt", devise="AOA",
                          statut="fermee", cree_le=maintenant())
        offre_autre = JobOffer(company=autre, titre="Secreta da outra", description="D", langue="pt", devise="AOA")
        plus_ancien = candidature(ancienne, "Primeiro", il_y_a=timedelta(days=3))
        recent = candidature(ancienne, "Segundo", il_y_a=timedelta(hours=1))
        en_entretien = candidature(recente, "Terceiro", statut="entretien", il_y_a=timedelta(days=2))
        chez_l_autre = candidature(offre_autre, "Estranho")
        # Entretiens : demain à 09:00 UTC (10:00 à Luanda), dans 10 jours, un annulé,
        # un passé, et un chez l'autre entreprise.
        demain = (maintenant() + timedelta(days=1)).replace(hour=9, minute=0, second=0)
        en_entretien.entretiens.append(Interview(debut=demain, duree_minutes=45, mode="visio"))
        en_entretien.entretiens.append(Interview(debut=maintenant() + timedelta(days=10), duree_minutes=30, mode="sur_place"))
        recent.entretiens.append(Interview(debut=maintenant() + timedelta(days=2), duree_minutes=30, mode="telephone",
                                           statut="annule"))
        recent.entretiens.append(Interview(debut=maintenant() - timedelta(days=1), duree_minutes=30, mode="telephone"))
        chez_l_autre.entretiens.append(Interview(debut=maintenant() + timedelta(days=1), duree_minutes=30, mode="visio"))
        db.session.add_all([entreprise, autre, admin, rh, rh_autre, ancienne, recente, fermee, offre_autre,
                            plus_ancien, recent, en_entretien, chez_l_autre])
        db.session.commit()
        return {
            "plus_ancien": plus_ancien.id, "en_entretien": en_entretien.id, "recente": recente.id,
            "public_recente": recente.identifiant_public, "public_fermee": fermee.identifiant_public,
            "public_autre": offre_autre.identifiant_public, "demain": demain,
        }


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email, lang="pt"):
    adresse = f"/{lang}/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def tableau(client, lang="pt"):
    return client.get(f"/{lang}/espace/tableau-de-bord").get_data(as_text=True)


def bloc(html, debut, fin="</section>"):
    morceau = html[html.index(debut):]
    return morceau[:morceau.index(fin)]


# --- Menu de l'Espace ------------------------------------------------------------------------

PAGES_ENTREPRISE = {
    "/espace/tableau-de-bord": "/espace/tableau-de-bord",
    "/espace/offres": "/espace/offres",
    "/espace/mon-compte": "/espace/mon-compte",
}


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("page, lien_actif", PAGES_ENTREPRISE.items())
def test_menu_sur_chaque_page_privee(client, donnees, lang, page, lien_actif):
    se_connecter(client, RH, lang)
    html = client.get(f"/{lang}{page}").get_data(as_text=True)
    # Le menu de l'Espace remplace l'en-tête et le pied de page du site vitrine.
    assert 'class="site-header"' not in html and 'class="site-footer"' not in html
    menu = bloc(html, '<header class="espace-menu">', "</header>")
    assert f'aria-label="{texte("espace_nav_label", lang)}"' in menu
    for cle in ("espace_dashboard_title", "espace_nav_offers", "entretien_title", "compte_title"):
        assert texte(cle, lang) in menu
    # Un seul lien actif : celui de la page.
    assert menu.count('aria-current="page"') == 1
    assert f'aria-current="page" href="/{lang}{lien_actif}"' in menu
    # Déconnexion : formulaire POST avec jeton CSRF ; langues ; nom de l'entreprise.
    assert f'action="/{lang}/espace/deconnexion"' in menu and 'name="csrf_token"' in menu
    assert all(f'hreflang="{code}"' in menu for code in LANGUES)
    assert "Kianda Lda" in menu
    # Lien d'évitement et un seul titre principal.
    assert 'class="skip-link" href="#main-content"' in html
    assert html.count("<h1") == 1


def test_page_d_une_offre_active_offres(client, donnees):
    se_connecter(client, RH)
    html = client.get(f"/pt/espace/offres/{donnees['recente']}/candidats").get_data(as_text=True)
    assert 'aria-current="page" href="/pt/espace/offres"' in html


@pytest.mark.parametrize("page, lien_actif", [
    ("/pt/espace/admin", "/pt/espace/admin"),
    ("/pt/espace/admin/pays", "/pt/espace/admin/pays"),
    ("/pt/espace/tableau-de-bord", "/pt/espace/tableau-de-bord"),
])
def test_menu_de_l_administrateur(client, donnees, page, lien_actif):
    se_connecter(client, ADMIN)
    menu = bloc(client.get(page).get_data(as_text=True), '<header class="espace-menu">', "</header>")
    assert f'aria-current="page" href="{lien_actif}"' in menu
    # Pas de lien vers les offres pour un compte sans entreprise.
    assert 'href="/pt/espace/offres"' not in menu


def test_pages_publiques_gardent_l_en_tete_du_site(client, donnees):
    for adresse in ("/pt/espace/connexion", "/pt/espace/mot-de-passe-oublie", f"/pt/offres/{donnees['public_recente']}"):
        html = client.get(adresse).get_data(as_text=True)
        assert 'class="site-header"' in html
        assert "espace-menu" not in html


def test_menu_sans_safe_ni_texte_en_dur():
    """Les icônes sont dans une macro (jamais |safe) ; tous les textes viennent de t()."""
    menu = (RACINE / "app/templates/espace/_menu.html").read_text(encoding="utf-8")
    assert "safe" not in menu
    sans_balises = re.sub(r"\{[{%#].*?[}%#]\}|<[^>]+>", " ", menu, flags=re.S)
    assert set(sans_balises.split()) <= {"MWENE"}


# --- Chiffres clés ---------------------------------------------------------------------------


def test_chiffres_cles_cliquables(client, donnees):
    se_connecter(client, RH)
    chiffres = bloc(tableau(client), f'aria-label="{texte("dashboard_stats_label")}"', "</div>")
    liens = re.findall(r'<a class="espace-stat[^"]*" href="([^"]+)">\s*<span class="espace-stat__value">(\d+)</span>',
                       chiffres)
    assert liens == [
        ("/pt/espace/offres", "2"),                                    # 2 offres ouvertes (pas la fermée)
        (f"/pt/espace/candidats/{donnees['plus_ancien']}", "2"),       # 2 reçues : on commence par la plus ancienne
        ("#prochains-entretiens", "1"),                                # 1 seul dans les 7 jours (annulé, passé, autre exclus)
    ]
    assert texte("dashboard_start_review") in chiffres
    assert texte("dashboard_interviews_week").replace("{n}", "7") in chiffres


def test_sans_candidature_a_examiner(app, client, donnees):
    with app.app_context():
        for candidat in db.session.execute(db.select(Candidate).filter_by(statut="recu")).scalars():
            candidat.statut = "refuse"
        db.session.commit()
    se_connecter(client, RH)
    chiffres = bloc(tableau(client), f'aria-label="{texte("dashboard_stats_label")}"', "</div>")
    assert '<a class="espace-stat espace-stat--fort" href="/pt/espace/offres">' in chiffres
    assert texte("dashboard_start_review") not in chiffres


# --- Candidatures récentes -------------------------------------------------------------------


def test_candidatures_recentes_avec_symbole_et_libelle(client, donnees):
    se_connecter(client, RH)
    recentes = bloc(tableau(client), 'id="candidatures-recentes"', "</table>")
    assert recentes.index("Segundo") < recentes.index("Terceiro") < recentes.index("Primeiro")
    assert f'<span aria-hidden="true" class="badge__symbole">●</span> {texte("candidats_status_recu")}' in recentes
    assert f'<span aria-hidden="true" class="badge__symbole">▲</span> {texte("candidats_status_entretien")}' in recentes
    assert texte("date_today") in recentes  # « Segundo » a postulé il y a une heure
    assert "Estranho" not in recentes


# --- Prochains entretiens --------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_prochains_entretiens_dans_le_fuseau_de_l_entreprise(client, donnees, lang):
    se_connecter(client, RH, lang)
    agenda = bloc(tableau(client, lang), 'id="prochains-entretiens"')
    # Demain 09:00 UTC = 10:00 à Luanda, avec le nom du fuseau.
    assert "· 10:00</time>" in agenda
    nom = texte("fuseau_heure_de", lang).replace("{ville}", "Luanda")
    assert texte("entretien_timezone_hint", lang).replace("{fuseau}", nom) in agenda
    assert texte("entretien_mode_visio", lang) in agenda
    # Celui dans 10 jours est listé (il n'est pas compté « cette semaine ») ; jamais
    # l'annulé, le passé, ni celui de l'autre entreprise.
    assert agenda.count('class="espace-agenda__item"') == 2
    assert texte("entretien_mode_telephone", lang) not in agenda
    assert "Estranho" not in agenda
    assert f'href="/{lang}/espace/candidats/{donnees["en_entretien"]}#entretiens"' in agenda


def test_aucun_entretien(app, client, donnees):
    with app.app_context():
        for entretien in db.session.execute(db.select(Interview)).scalars():
            entretien.statut = "annule"
        db.session.commit()
    se_connecter(client, RH)
    assert texte("dashboard_no_interview") in bloc(tableau(client), 'id="prochains-entretiens"')


# --- Lien public à copier --------------------------------------------------------------------


def test_lien_public_de_l_offre_ouverte_la_plus_recente(client, donnees):
    se_connecter(client, RH)
    partage = bloc(tableau(client), 'aria-labelledby="partage-titre"')
    lien = f"http://localhost/fr/offres/{donnees['public_recente']}"  # langue de l'offre
    assert f'id="lien-public-tableau" readonly="" type="url" value="{lien}"' in partage
    assert '<label class="form-label" for="lien-public-tableau">' in partage
    # Bouton caché sans JavaScript (main.js l'affiche), message annoncé.
    assert 'data-copier="lien-public-tableau"' in partage and 'hidden=""' in partage
    assert 'role="status"' in partage
    assert "Rececionista" in partage
    assert donnees["public_fermee"] not in partage and donnees["public_autre"] not in partage


def test_pas_de_lien_sans_offre_ouverte(app, client, donnees):
    with app.app_context():
        for offre in db.session.execute(db.select(JobOffer)).scalars():
            offre.statut = "fermee"
        db.session.commit()
    se_connecter(client, RH)
    assert 'aria-labelledby="partage-titre"' not in tableau(client)


def test_copie_cote_navigateur_seulement():
    """Le bouton ne fait que copier : aucune requête au serveur."""
    js = (RACINE / "app/static/js/main.js").read_text(encoding="utf-8")
    copie = js[js.index("function initCopie"):js.index("/* ── Démarrage")]
    assert "navigator.clipboard.writeText" in copie
    assert "fetch(" not in copie and "XMLHttpRequest" not in copie
    assert "initCopie();" in js


# --- Isolation et administrateur -------------------------------------------------------------


def test_isolation_entre_entreprises(client, donnees):
    se_connecter(client, RH_AUTRE)
    html = tableau(client)
    assert "Estranho" in html
    for nom in ("Primeiro", "Segundo", "Terceiro", "Kianda Lda", donnees["public_recente"]):
        assert nom not in html


def test_tableau_de_bord_administrateur(client, donnees):
    se_connecter(client, ADMIN)
    html = tableau(client)
    assert f'<h1 id="dashboard-title">{texte("espace_dashboard_title")}</h1>' in html
    assert "espace-stats" not in html and "prochains-entretiens" not in html


# --- Dates traduites -------------------------------------------------------------------------


@pytest.mark.parametrize("lang, attendu_long, attendu_court, attendu_jour", [
    ("fr", "jeudi 3 décembre", "3 déc.", "jeu."),
    ("pt", "quinta-feira, 3 de dezembro", "3 dez.", "qui."),
    ("en", "Thursday 3 December", "3 Dec", "Thu"),
])
def test_dates_traduites(app, lang, attendu_long, attendu_court, attendu_jour):
    jeudi = datetime(2026, 12, 3, 12, 0)  # UTC ; compte non connecté : affiché en UTC
    with app.test_request_context():
        g.lang = lang
        rendu = render_template_string(
            "{{ d | date_texte }}/{{ d | date_texte('date_format_short') }}/{{ d | date_texte('date_format_day') }}",
            d=jeudi)
    assert rendu == f"{attendu_long}/{attendu_court}/{attendu_jour}"


def test_dates_relatives(app):
    with app.test_request_context():
        g.lang = "fr"
        maintenant_ = datetime.now(timezone.utc).replace(tzinfo=None)
        rendu = render_template_string("{{ a | date_relative }}/{{ b | date_relative }}",
                                       a=maintenant_, b=maintenant_ - timedelta(days=1))
    assert rendu == "Aujourd&#39;hui/Hier"


@pytest.mark.parametrize("lang", LANGUES)
def test_listes_de_jours_et_de_mois_completes(lang):
    for cle, nombre in (("date_jours", 7), ("date_jours_courts", 7), ("date_mois", 12), ("date_mois_courts", 12)):
        assert len(TRADUCTIONS[lang][cle].split("|")) == nombre


@pytest.mark.parametrize("lang", LANGUES)
def test_date_du_jour_affichee(client, donnees, lang):
    se_connecter(client, RH, lang)
    ligne = bloc(tableau(client, lang), '<p class="espace-date">', "</p>")
    assert any(jour in ligne for jour in TRADUCTIONS[lang]["date_jours"].split("|"))


# --- Téléphone et données des maquettes ------------------------------------------------------


def test_barre_de_navigation_en_bas_sur_telephone():
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    mobile = css[css.index("@media (max-width: 900px) {\n  body.espace-app"):]
    mobile = mobile[:mobile.index("\n}\n")]
    nav = mobile[mobile.index(".espace-menu__nav {"):]
    assert "position: fixed;" in nav[:nav.index("}")] and "bottom: 0;" in nav[:nav.index("}")]
    assert "grid-template-columns: repeat(4, minmax(0, 1fr));" in mobile
    assert "min-height: 56px;" in mobile               # liens de la barre : plus de 44 px
    assert ".espace-menu__court { display: inline;" in mobile
    assert "padding-bottom: 84px;" in mobile           # le contenu n'est pas caché par la barre


DONNEES_DES_MAQUETTES = ["Ana Costa", "Jean Mbala", "Sofia Dupont", "Paulo Ndombe", "Marie Lefèvre",
                         "Kevin Lukusa", "Bruno Tavares", "Luc Martin", "Assistante RH", "Commercial terrain"]


def test_aucune_donnee_d_exemple_des_maquettes_dans_le_code():
    fichiers = list((RACINE / "app").rglob("*.html")) + list((RACINE / "app").rglob("*.py")) \
        + list((RACINE / "translations").glob("*.json")) + [RACINE / "app/static/js/main.js"]
    for fichier in fichiers:
        contenu = fichier.read_text(encoding="utf-8")
        for exemple in DONNEES_DES_MAQUETTES:
            assert exemple not in contenu, (fichier.name, exemple)
