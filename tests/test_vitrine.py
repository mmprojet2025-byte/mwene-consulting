"""Tests du site vitrine (étapes 3 et 4)."""

import re
from pathlib import Path

import pytest
from markupsafe import escape  # le même échappement que Jinja (' devient &#39;)

from app.i18n import LANGUES, TRADUCTIONS, t

RACINE = Path(__file__).resolve().parent.parent

# Chaque page : (adresse après la langue, clé du <title>, clé du <h1>)
PAGES = [
    ("", "meta_title_home", "home_hero_title"),
    ("services", "meta_title_services", "services_hero_title"),
    ("about", "meta_title_about", "about_hero_title"),
    ("contact", "meta_title_contact", "contact_hero_title"),
    ("mentions-legales", "meta_title_legal", "legal_title"),
    ("confidentialite", "meta_title_privacy", "privacy_title"),
]


def texte(cle, lang):
    """Le texte tel qu'il apparaît dans le HTML (apostrophes échappées par Jinja)."""
    return str(escape(t(cle, lang)))


def test_racine_sans_preference_redirige_vers_le_francais(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"] == "/fr/"
    assert "Accept-Language" in response.headers["Vary"]


@pytest.mark.parametrize(
    "accept_language, attendu",
    [
        ("pt-PT,pt;q=0.9", "/pt/"),
        ("pt-BR", "/pt/"),
        ("en-GB,en;q=0.8", "/en/"),
        ("fr-BE,fr;q=0.9,en;q=0.5", "/fr/"),
        ("de-DE,en;q=0.7,pt;q=0.9", "/pt/"),  # pt préféré à en (q plus grand)
        ("de-DE,es;q=0.9", "/fr/"),            # aucune des trois : français
        ("*", "/fr/"),
        ("n'importe quoi ;;; q=x", "/fr/"),    # en-tête mal formé : français, pas d'erreur
    ],
)
def test_racine_suit_la_langue_du_navigateur(client, accept_language, attendu):
    response = client.get("/", headers={"Accept-Language": accept_language})
    assert response.status_code == 302
    assert response.headers["Location"] == attendu


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin, cle_titre, cle_h1", PAGES)
def test_chaque_page_dans_chaque_langue(client, lang, chemin, cle_titre, cle_h1):
    """6 pages × 3 langues = 18 combinaisons : 200, bon titre, bon <h1>, bonne langue."""
    response = client.get(f"/{lang}/{chemin}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert f'<html dir="ltr" lang="{lang}">' in html
    assert f"<title>{texte(cle_titre, lang)}</title>" in html
    assert texte(cle_h1, lang) in html
    assert texte("nav_home", lang) in html  # en-tête traduit
    assert texte("footer_rights", lang) in html  # pied de page traduit


@pytest.mark.parametrize("chemin", ["mentions-legales", "confidentialite"])
def test_pages_legales_non_indexees(client, chemin):
    html = client.get(f"/pt/{chemin}").get_data(as_text=True)
    assert '<meta content="noindex, follow" name="robots"/>' in html
    assert 'name="description"' not in html


def test_selecteur_de_langue(client):
    """Sur /fr/, le bouton FR est actif et les liens mènent à /pt/ et /en/."""
    html = client.get("/fr/").get_data(as_text=True)
    assert 'href="/pt/"' in html
    assert 'href="/en/"' in html
    assert html.count('class="lang-btn active"') == 1


def test_selecteur_garde_la_page_et_le_service(client):
    html = client.get("/pt/contact?service=formacao").get_data(as_text=True)
    assert 'href="/fr/contact?service=formacao"' in html
    assert 'href="/en/contact?service=formacao"' in html


def test_selecteur_ignore_les_parametres_avec_tiret_bas(client):
    """?_anchor=… ou ?_external=1 ne doivent pas modifier les liens du sélecteur."""
    html = client.get("/pt/contact?service=formacao&_anchor=pirate&_external=1&_scheme=ftp").get_data(as_text=True)
    assert 'href="/fr/contact?service=formacao"' in html
    assert 'href="/en/contact?service=formacao"' in html
    assert "pirate" not in html
    assert "ftp:" not in html


@pytest.mark.parametrize(
    "chemin, nom_lien",
    [("", "Home"), ("services", "Services"), ("about", "About"), ("contact", "Contact")],
)
def test_lien_actif_du_menu(client, chemin, nom_lien):
    html = client.get(f"/en/{chemin}").get_data(as_text=True)
    assert f'class="nav-link active" aria-current="page">{nom_lien}</a>' in html
    assert html.count("nav-link active") == 1


@pytest.mark.parametrize("lang", LANGUES)
def test_lien_espace_client_vers_la_connexion(client, lang):
    """Sans être connecté, le lien « Espace client » de l'en-tête mène à la connexion."""
    html = client.get(f"/{lang}/").get_data(as_text=True)
    assert f'<a href="/{lang}/espace/connexion" class="nav-link">{texte("nav_espace", lang)}</a>' in html


def test_ancres_des_services(client):
    html = client.get("/pt/services").get_data(as_text=True)
    for ancre in ("recrutamento", "organizacao-rh", "formacoes"):
        assert f'id="{ancre}"' in html


def test_liens_services_vers_contact_correspondent_au_select(client):
    """Les liens ?service=… de la page Services existent parmi les boutons radio du contact."""
    services = client.get("/pt/services").get_data(as_text=True)
    contact = client.get("/pt/contact").get_data(as_text=True)
    for valeur in ("recrutamento", "organizacao-rh", "formacao"):
        assert f'href="/pt/contact?service={valeur}"' in services
        assert f'name="service" type="radio" value="{valeur}"' in contact


def test_formulaire_contact(client):
    html = client.get("/fr/contact").get_data(as_text=True)
    assert 'data-formspree-id="YOUR_FORMSPREE_ID"' in html
    assert 'id="website"' in html  # honeypot
    for etat in ("form", "success", "error", "not-configured"):
        assert f'id="state-{etat}"' in html
    # Messages traduits transmis à main.js
    assert f'data-msg-required="{texte("contact_field_required", "fr")}"' in html


@pytest.mark.parametrize(
    "adresse, lang",
    [("/pt/page-inexistante", "pt"), ("/fr/page-inexistante", "fr"),
     ("/en/page-inexistante", "en"), ("/de/", "fr"), ("/rien/page", "fr")],
)
def test_page_404_personnalisee(client, adresse, lang):
    response = client.get(adresse)
    html = response.get_data(as_text=True)
    assert response.status_code == 404
    assert texte("notfound_title", lang) in html
    assert f'<html dir="ltr" lang="{lang}">' in html
    assert '<meta content="noindex, follow" name="robots"/>' in html


@pytest.mark.parametrize("chemin", [chemin for chemin, _, _ in PAGES])
def test_aucun_id_en_double(client, chemin):
    """Un id doit être unique dans une page : sinon getElementById ne trouve que le premier."""
    html = client.get(f"/pt/{chemin}").get_data(as_text=True)
    ids = re.findall(r'\sid="([^"]+)"', html)
    doublons = sorted({i for i in ids if ids.count(i) > 1})
    assert doublons == []


def test_deux_boutons_reessayer(client):
    html = client.get("/pt/contact").get_data(as_text=True)
    assert html.count("retry-btn") == 2


def test_css_et_js_servis(client):
    assert client.get("/static/css/style.css").status_code == 200
    assert client.get("/static/js/main.js").status_code == 200


@pytest.mark.parametrize("lang", LANGUES)
def test_section_espace_en_ligne_sur_l_accueil(client, lang):
    """Nouvelle section avant « Qui est Ritatelma ? », avec un bouton vers le contact."""
    html = client.get(f"/{lang}/").get_data(as_text=True)
    for cle in ("home_platform_title", "home_platform_text", "home_platform_btn"):
        assert texte(cle, lang) in html
    section = html[html.index('aria-labelledby="platform-title"'):]
    section = section[:section.index("</section>")]
    assert f'href="/{lang}/contact"' in section
    assert html.index('id="platform-title"') < html.index('id="about-teaser-title"')


@pytest.mark.parametrize("lang", LANGUES)
def test_textes_vitrine_citent_les_4_pays(client, lang):
    """Le site vise la France, la Belgique, le Portugal et l'Angola (plus l'Angola seul, ni la RDC)."""
    noms = {"fr": ("France", "Belgique", "Portugal", "Angola"),
            "pt": ("França", "Bélgica", "Portugal", "Angola"),
            "en": ("France", "Belgium", "Portugal", "Angola")}[lang]
    for cle in ("home_hero_subtitle", "footer_tagline", "about_founder_p2",
                "meta_desc_home", "meta_desc_services", "meta_desc_about"):
        valeur = t(cle, lang)
        assert all(nom in valeur for nom in noms), cle


@pytest.mark.parametrize("lang", LANGUES)
def test_plus_aucune_mention_de_la_rdc(lang):
    """La RDC a été remplacée par le Portugal : aucun texte ne la cite plus."""
    for cle, valeur in TRADUCTIONS[lang].items():
        assert not re.search(r"\b(RDC|DRC|Congo)\b", valeur), cle


@pytest.mark.parametrize("lang", LANGUES)
def test_devis_en_euros_ou_en_kwanzas_seulement(client, lang):
    """Plus de devise à compléter pour la RDC : euros ou kwanzas (AOA) uniquement."""
    devis = t("services_quote_text", lang)
    assert "AOA" in devis and "[" not in devis
    html = client.get(f"/{lang}/services").get_data(as_text=True)
    assert str(escape(devis)) in html


# --- Page d'accueil (maquette docs/maquettes-v3/Accueil.dc.html) --------------------------


def accueil(client, lang):
    html = client.get(f"/{lang}/").get_data(as_text=True)
    return html[html.index('<main id="main-content"'):html.index("</main>")]


def section_de(html, repere):
    morceau = html[html.index(repere):]
    return morceau[:morceau.index("</section>")]


@pytest.mark.parametrize("lang", LANGUES)
def test_accueil_ordre_des_sections_comme_la_maquette(client, lang):
    html = accueil(client, lang)
    reperes = ['id="hero-title"', 'id="countries-title"', 'id="services-title"', 'id="platform-title"',
               'id="method-title"', 'id="about-teaser-title"', 'id="cta-title"']
    positions = [html.index(r) for r in reperes]
    assert positions == sorted(positions)
    assert html.count("<h1") == 1


@pytest.mark.parametrize("lang", LANGUES)
def test_bandeau_texte_a_gauche_logo_a_droite(client, lang):
    bandeau = section_de(accueil(client, lang), 'aria-labelledby="hero-title"')
    texte_gauche = bandeau.index('class="hero-accueil__texte"')
    logo_droite = bandeau.index('class="hero-accueil__logo"')
    assert texte_gauche < logo_droite
    assert "logo-mwene.png" in bandeau[logo_droite:]
    for cle in ("home_hero_title", "home_hero_subtitle", "home_cta_primary", "home_cta_secondary"):
        assert texte(cle, lang) in bandeau[texte_gauche:logo_droite]
    assert f'href="/{lang}/contact"' in bandeau and f'href="/{lang}/services"' in bandeau


@pytest.mark.parametrize("lang", LANGUES)
def test_slogan_seulement_en_francais(client, lang):
    """Le slogan n'existe qu'en français tant que ses traductions ne sont pas validées."""
    html = accueil(client, lang)
    if lang == "fr":
        assert f'<p class="hero-slogan">{texte("home_slogan", "fr")}</p>' in html
    else:
        assert "hero-slogan" not in html
        assert texte("home_slogan", "fr") not in html
        assert texte("home_slogan", lang) not in html  # texte provisoire jamais affiché


@pytest.mark.parametrize("lang", LANGUES)
def test_bande_des_quatre_pays(client, lang):
    bande = section_de(accueil(client, lang), 'aria-labelledby="countries-title"')
    assert texte("home_countries_intro", lang) in bande
    noms = re.findall(r"<li>([^<]+)<", bande)
    assert noms == [t(f"country_{code}", lang) for code in ("fr", "be", "pt", "ao")]
    # Le même repère pour chaque pays : un losange en CSS (::before), aucun séparateur dans le HTML.
    assert "bande-pays__sep" not in bande


def test_bande_des_pays_en_grille():
    """4 colonnes sur ordinateur, 2 × 2 sur téléphone, même losange devant chaque pays."""
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    liste = css[css.index(".bande-pays__liste {"):]
    assert "grid-template-columns: repeat(4, minmax(0, 1fr));" in liste[:liste.index("}")]
    assert ".bande-pays__liste li::before {" in css
    mobile = css.index(".bande-pays__liste { grid-template-columns: repeat(2, minmax(0, 1fr));")
    assert "}\n}" not in css[css.rindex("@media (max-width: 640px) {", 0, mobile):mobile]


def test_menu_replie_sur_tablette():
    """Entre 641 et 900 px, les liens passaient sur deux lignes : le menu est replié dès 900 px."""
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    regle = css.index("  .menu-toggle { display: flex; }")
    bloc = css[css.rindex("@media", 0, regle):regle]
    assert bloc.startswith("@media (max-width: 900px) {") and "}\n}" not in bloc


@pytest.mark.parametrize("lang", LANGUES)
def test_espace_recrutement_avantages_et_apercu_decoratif(client, lang):
    section = section_de(accueil(client, lang), 'aria-labelledby="platform-title"')
    assert texte("espace_login_title", lang) in section
    for numero in range(1, 5):
        assert texte(f"home_platform_benefit{numero}", lang) in section
    apercu = section[section.index('class="apercu'):]
    debut = section[:section.index('class="apercu')]
    assert debut.endswith('<div aria-hidden="true" ')  # aperçu caché aux lecteurs d'écran
    assert texte("home_platform_preview_offer", lang) in apercu
    assert "<a " not in apercu and "<button" not in apercu


@pytest.mark.parametrize("lang", LANGUES)
def test_methode_numerotee_01_a_04(client, lang):
    methode = section_de(accueil(client, lang), 'aria-labelledby="method-title"')
    assert '<ol class="methode">' in methode
    numeros = re.findall(r'<span aria-hidden="true" class="methode__numero">(\d+)</span>', methode)
    assert numeros == ["01", "02", "03", "04"]
    for numero in range(1, 5):
        assert texte(f"home_step{numero}_title", lang) in methode


@pytest.mark.parametrize("lang", LANGUES)
def test_mission_dans_un_bloc_bordeaux(client, lang):
    section = section_de(accueil(client, lang), 'aria-labelledby="about-teaser-title"')
    mission = section[section.index('class="mission-bloc'):]
    assert texte("about_mission_quote", lang) in mission
    assert texte("about_mission_title", lang) in mission
    assert texte("home_about_text", lang) in section
    assert f'href="/{lang}/about"' in section


def test_aucune_donnee_d_exemple_de_la_maquette_d_accueil():
    """Les textes de la maquette viennent des traductions, jamais écrits dans le gabarit."""
    gabarit = (RACINE / "app/templates/vitrine/index.html").read_text(encoding="utf-8")
    for phrase in ("Votre stratégie", "Recrutez et accompagnez", "Nous accompagnons", "Titre de l'offre",
                   "Comment nous travaillons", "Qui est Ritatelma", "Aider les entreprises", "Ouverte",
                   "Reçues", "Présélection", "France", "Belgique", "Portugal", "Angola", "2026", "|safe"):
        assert phrase not in gabarit, phrase


def test_accueil_lisible_sur_telephone():
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    bloc_900 = css[css.index("@media (max-width: 900px) {\n  .hero-accueil, .plateforme, .fondatrice"):]
    assert "grid-template-columns: 1fr;" in bloc_900[:bloc_900.index("}\n}")]
    assert ".lien-fleche {\n  display: inline-flex;\n  align-items: center;\n  min-height: 44px;" in css
    # En inline-flex, l'espace avant la flèche disparaît : il faut un gap.
    assert "min-height: 44px;\n  gap: 0.35em;" in css
    # Cartes de services : jamais plus larges qu'un écran de 360 px, lien aligné en bas.
    assert "minmax(min(280px, 100%), 1fr)" in css
    assert ".service-card .lien-fleche { margin-top: auto;" in css


# --- Page Services (maquette docs/maquettes-v3/Services.dc.html) -------------------------


def page_vitrine(client, lang, chemin):
    html = client.get(f"/{lang}/{chemin}").get_data(as_text=True)
    return html[html.index('<main id="main-content"'):html.index("</main>")]


@pytest.mark.parametrize("lang", LANGUES)
def test_services_bandeau_et_raccourcis_vers_les_ancres(client, lang):
    html = page_vitrine(client, lang, "services")
    bandeau = section_de(html, 'aria-labelledby="services-page-title"')
    assert f'<p class="page-hero__surtitre">{texte("nav_services", lang)}</p>' in bandeau
    assert texte("services_hero_title", lang) in bandeau
    raccourcis = re.findall(r'<a class="raccourci" href="#([^"]+)">([^<]+)</a>', bandeau)
    assert raccourcis == [
        ("recrutamento", f"01 · {texte('services_rec_title', lang)}"),
        ("organizacao-rh", f"02 · {texte('services_hr_title', lang)}"),
        ("formacoes", f"03 · {texte('services_train_title', lang)}"),
    ]
    assert f'aria-label="{texte("services_jump_label", lang)}"' in bandeau


@pytest.mark.parametrize("lang", LANGUES)
def test_services_deux_colonnes_numerotees_fonds_alternes(client, lang):
    html = page_vitrine(client, lang, "services")
    for numero, (ancre, prefixe, valeur) in enumerate(
            [("recrutamento", "rec", "recrutamento"), ("organizacao-rh", "hr", "organizacao-rh"),
             ("formacoes", "train", "formacao")], start=1):
        section = section_de(html, f'id="{ancre}"')
        debut = html[:html.index(f'id="{ancre}"')]
        assert debut.rsplit("<section", 1)[1].count("section--creme") == (1 if numero == 2 else 0)
        assert f'<span aria-hidden="true" class="service-detail__numero">0{numero}</span>' in section
        assert section.index("service-detail__besoin") < section.index("service-detail__carte")
        assert texte(f"services_{prefixe}_need_text", lang) in section
        assert f'href="/{lang}/contact?service={valeur}"' in section


@pytest.mark.parametrize("lang", LANGUES)
def test_services_livrables_en_etiquettes(client, lang):
    html = page_vitrine(client, lang, "services")
    for ancre, prefixe, nombre in (("recrutamento", "rec", 3), ("organizacao-rh", "hr", 4)):
        section = section_de(html, f'id="{ancre}"')
        etiquettes = section[section.index('<ul class="etiquettes"'):]
        etiquettes = etiquettes[:etiquettes.index("</ul>")]
        assert re.findall(r"<li>([^<]+)</li>", etiquettes) == [
            texte(f"services_{prefixe}_del{i}", lang) for i in range(1, nombre + 1)]
        assert texte("services_del_note", lang) in section
    formations = section_de(html, 'id="formacoes"')
    for i in range(1, 4):
        assert texte(f"services_train_p{i}", lang).rstrip(".") in formations


@pytest.mark.parametrize("lang", LANGUES)
def test_services_devis_bordeaux_avec_les_facteurs_du_prix(client, lang):
    devis = section_de(page_vitrine(client, lang, "services"), 'aria-labelledby="quote-title"')
    assert 'class="section--primaire devis"' in devis
    assert texte("services_quote_text", lang) in devis
    for i in range(1, 5):
        assert f"<li>{texte(f'services_quote_factor{i}', lang)}</li>" in devis
    assert f'class="btn btn--primary" href="/{lang}/contact"' in devis


def test_services_aucune_donnee_de_la_maquette():
    gabarit = (RACINE / "app/templates/vitrine/services.html").read_text(encoding="utf-8")
    for phrase in ("Trois façons", "Votre besoin", "Fiche de poste", "Livret", "Périmètre", "kwanzas",
                   "Aide au recrutement", "Prestations", "LE PRIX", "#recrutement", "#organisation", "|safe"):
        assert phrase not in gabarit, phrase


# --- Page À propos (maquette docs/maquettes-v3/APropos.dc.html) --------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_a_propos_mission_dans_le_bandeau(client, lang):
    bandeau = section_de(page_vitrine(client, lang, "about"), 'aria-labelledby="about-page-title"')
    assert f'<p class="page-hero__surtitre">{texte("nav_about", lang)}</p>' in bandeau
    assert texte("about_hero_title", lang) in bandeau
    assert f'<p class="page-hero__phrase">{texte("about_mission_quote", lang)}</p>' in bandeau


@pytest.mark.parametrize("lang", LANGUES)
def test_a_propos_fondatrice_photo_texte_et_pays(client, lang):
    section = section_de(page_vitrine(client, lang, "about"), 'aria-labelledby="founder-title"')
    photo = section.index("ritatelma-300.jpg")
    assert photo < section.index('id="founder-title"')
    assert texte("about_founder_heading", lang) in section
    assert texte("about_founder_title", lang) in section and texte("about_founder_subtitle", lang) in section
    for i in range(1, 4):
        assert texte(f"about_founder_p{i}", lang) in section
    pays = section[section.index("etiquettes--pays"):]
    assert re.findall(r"<li>([^<]+)</li>", pays) == [t(f"country_{c}", lang) for c in ("fr", "be", "pt", "ao")]


@pytest.mark.parametrize("lang", LANGUES)
def test_a_propos_principes_01_a_03_et_appel_bordeaux(client, lang):
    html = page_vitrine(client, lang, "about")
    principes = section_de(html, 'aria-labelledby="principles-title"')
    assert re.findall(r'class="principe__numero">(\d+)</span>', principes) == ["01", "02", "03"]
    for i in range(1, 4):
        assert texte(f"about_p{i}_title", lang) in principes and texte(f"about_p{i}_desc", lang) in principes
    appel = section_de(html, 'aria-labelledby="about-cta-title"')
    assert 'class="appel-bordeaux' in appel
    assert f'class="btn btn--primary" href="/{lang}/contact"' in appel
    assert html.index('aria-labelledby="principles-title"') < html.index('aria-labelledby="about-cta-title"')


def test_a_propos_aucune_donnee_de_la_maquette():
    gabarit = (RACINE / "app/templates/vitrine/about.html").read_text(encoding="utf-8")
    for phrase in ("Ritatelma Fernandes", "La fondatrice", "Aider les entreprises", "France", "Angola",
                   "Écouter", "Vous avez un projet", "|safe"):
        assert phrase not in gabarit, phrase


# --- Page Contact (maquette docs/maquettes-v3/Contact.dc.html) ---------------------------

SERVICES_CONTACT = [("recrutamento", "contact_service_rec"), ("organizacao-rh", "contact_service_hr"),
                    ("formacao", "contact_service_train"), ("outro", "contact_service_other")]


@pytest.mark.parametrize("lang", LANGUES)
def test_contact_quatre_boutons_radio_meme_name_memes_valeurs(client, lang):
    html = page_vitrine(client, lang, "contact")
    choix = html[html.index('<fieldset class="form-group choix-service">'):html.index("</fieldset>")]
    assert f'<legend class="form-label">{texte("contact_service", lang)}</legend>' in choix
    radios = re.findall(r'<input id="service-([^"]+)" name="service" type="radio" value="([^"]+)"', choix)
    assert [valeur for _, valeur in radios] == [valeur for valeur, _ in SERVICES_CONTACT]
    assert all(ident == valeur for ident, valeur in radios)
    for valeur, cle in SERVICES_CONTACT:
        assert f'<label class="choix-service__option" for="service-{valeur}">' in choix
        assert texte(cle, lang) in choix
    assert "checked" not in choix          # aucun service imposé par défaut
    assert "<select" not in html


@pytest.mark.parametrize("valeur", [valeur for valeur, _ in SERVICES_CONTACT])
def test_contact_parametre_service_preselectionne(client, valeur):
    html = page_vitrine(client, "fr", f"contact?service={valeur}")
    assert html.count(" checked") == 1
    assert f'type="radio" value="{valeur}" checked/>' in html


@pytest.mark.parametrize("valeur", ["inconnu", '"><script>x</script>', ""])
def test_contact_parametre_service_inconnu_ne_coche_rien(client, valeur):
    html = page_vitrine(client, "fr", f"contact?service={valeur}")
    assert " checked" not in html
    assert "<script>x</script>" not in html


@pytest.mark.parametrize("lang", LANGUES)
def test_contact_formulaire_etats_honeypot_et_aides(client, lang):
    html = page_vitrine(client, lang, "contact")
    assert 'id="website" name="website" tabindex="-1"' in html   # honeypot inchangé
    for etat in ("form", "success", "error", "not-configured"):
        assert f'id="state-{etat}"' in html
    for champ in ("name", "company", "email", "phone", "message"):
        assert f'id="{champ}" name="{champ}"' in html
    assert 'aria-describedby="message-hint error-message"' in html
    assert f'placeholder="{texte("contact_phone_placeholder", lang)}"' in html
    assert "+33" not in html
    donnees = html[html.index('class="contact-donnees"'):]
    assert texte("contact_privacy_note", lang) in donnees[:400]
    assert f'href="/{lang}/confidentialite"' in donnees[:400]


@pytest.mark.parametrize("lang", LANGUES)
def test_contact_colonne_de_droite(client, lang):
    html = page_vitrine(client, lang, "contact")
    apres = section_de(html, 'aria-labelledby="after-title"')
    assert texte("contact_after_title", lang) in apres
    for i in range(1, 4):
        assert texte(f"contact_after_step{i}", lang) in apres
    direct = section_de(html, 'aria-labelledby="direct-title"')
    for cle in ("contact_placeholder_email", "contact_placeholder_whatsapp", "contact_placeholder_linkedin"):
        assert f'<span class="contact-placeholder">{texte(cle, lang)}</span>' in direct
    noms = " · ".join(t(f"country_{c}", lang) for c in ("fr", "be", "pt", "ao"))
    assert f"{noms} — {texte('contact_zone', lang)}" in direct
    assert "mailto:" not in direct and "wa.me" not in direct and "linkedin.com" not in direct


def test_contact_aucune_donnee_de_la_maquette():
    gabarit = (RACINE / "app/templates/vitrine/contact.html").read_text(encoding="utf-8")
    for phrase in ("Votre demande", "Après votre envoi", "Indicatif", "à compléter", "a completar",
                   "Vos données", "France", "Angola", "Formulário", "Coordonnées directes", "|safe"):
        assert phrase not in gabarit, phrase


def test_main_js_lit_le_bouton_radio_coche():
    js = (RACINE / "app/static/js/main.js").read_text(encoding="utf-8")
    assert "input[name=\"service\"]:checked" in js
    assert "#service'" not in js


# --- Défauts corrigés : bouton « retour en haut » et fondus sans JavaScript -------------


@pytest.mark.parametrize("lang", LANGUES)
def test_bouton_retour_en_haut_traduit(client, lang):
    html = client.get(f"/{lang}/").get_data(as_text=True)
    assert f'id="back-to-top" aria-label="{texte("aria_back_to_top", lang)}"' in html
    if lang != "pt":
        assert "Voltar ao topo" not in html
    pied = (RACINE / "app/templates/partials/footer.html").read_text(encoding="utf-8")
    assert "Voltar ao topo" not in pied


def test_fondus_caches_seulement_quand_le_javascript_tourne(client):
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    # Toute règle qui rend .fade-in invisible exige la classe « js » sur <html>.
    for selecteur, corps in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if ".fade-in" in selecteur and re.search(r"opacity:\s*0\s*;", corps):
            assert all(s.strip().startswith(".js ") for s in selecteur.split(",")), selecteur
    html = client.get("/fr/").get_data(as_text=True)
    script = html[:html.index("</head>")]
    assert "document.documentElement.classList.add('js')" in script
    assert "classList.remove('js')" in script and "window.fondusActifs" in script
    assert script.index("classList.add('js')") < script.index('rel="stylesheet"')
    assert 'class="js' not in html          # jamais posée par le serveur
    js = (RACINE / "app/static/js/main.js").read_text(encoding="utf-8")
    assert "window.fondusActifs = true" in js


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin, cle", [("confidentialite", "privacy_pending_note"),
                                         ("mentions-legales", "legal_page_pending_note")])
def test_note_provisoire_des_pages_legales_traduite(client, lang, chemin, cle):
    html = client.get(f"/{lang}/{chemin}").get_data(as_text=True)
    assert f'<p class="note-provisoire">{texte(cle, lang)}</p>' in html
    if lang != "pt":
        assert "Esta política será completada" not in html and "Esta página será completada" not in html
    gabarit = (RACINE / f"app/templates/vitrine/{chemin}.html").read_text(encoding="utf-8")
    assert "será completada" not in gabarit


@pytest.mark.parametrize("lang", LANGUES)
def test_phrase_du_service_de_formulaire_traduite(client, lang):
    """La phrase « O serviço de envio de formulário… » était écrite en dur en portugais."""
    html = client.get(f"/{lang}/confidentialite").get_data(as_text=True)
    assert f"<span>{texte('privacy_form_service_pending', lang)}</span>" in html
    if lang != "pt":
        assert "serviço de envio" not in html


@pytest.mark.parametrize("chemin", ["confidentialite", "mentions-legales"])
def test_pages_legales_sans_texte_en_dur(chemin):
    """Une fois les balises Jinja et HTML retirées, il ne reste aucun mot dans le gabarit."""
    gabarit = (RACINE / f"app/templates/vitrine/{chemin}.html").read_text(encoding="utf-8")
    sans_jinja = re.sub(r"{%.*?%}|{{.*?}}|{#.*?#}", "", gabarit, flags=re.S)
    sans_balises = re.sub(r"<[^>]*>", "", sans_jinja)
    assert sans_balises.split() == []


@pytest.mark.parametrize("lang", LANGUES)
def test_libelle_du_honeypot_traduit(client, lang):
    html = client.get(f"/{lang}/contact").get_data(as_text=True)
    assert f'<label for="website">{texte("honeypot_label", lang)}</label>' in html
    for gabarit in ("vitrine/contact.html", "candidature/offre.html"):
        assert "Ne pas remplir" not in (RACINE / "app/templates" / gabarit).read_text(encoding="utf-8")
