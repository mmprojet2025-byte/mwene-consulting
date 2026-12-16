"""Tests de l'identité visuelle : logo, favicon et couleurs du logo (bordeaux et or)."""

import re
from pathlib import Path

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t

RACINE = Path(__file__).resolve().parent.parent
CSS = (RACINE / "app" / "static" / "css" / "style.css").read_text(encoding="utf-8")

PAGES = ["/", "/services", "/about", "/contact", "/espace/connexion"]


def balise_img(html, fichier):
    """La balise <img> qui affiche ce fichier (ou None)."""
    trouve = re.search(rf'<img[^>]*src="/static/img/{re.escape(fichier)}"[^>]*>', html)
    return trouve.group(0) if trouve else None


def alt(balise):
    return re.search(r'alt="([^"]*)"', balise).group(1)


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", PAGES)
def test_monogramme_dans_l_en_tete_avec_alt_traduit(client, lang, chemin):
    html = client.get(f"/{lang}{chemin}").get_data(as_text=True)
    en_tete = html[html.index('<header class="site-header"'):html.index("</header>")]
    balise = balise_img(en_tete, "monogramme-mc.png")
    assert balise is not None
    assert alt(balise) == str(escape(t("logo_monogram_alt", lang)))
    # Le nom reste écrit en texte à côté du monogramme.
    assert "MWENE" in en_tete and "Consulting" in en_tete


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", PAGES)
def test_logo_dans_le_pied_de_page_avec_alt_traduit(client, lang, chemin):
    html = client.get(f"/{lang}{chemin}").get_data(as_text=True)
    pied = html[html.index('<footer class="site-footer"'):html.index("</footer>")]
    balise = balise_img(pied, "logo-mwene.png")
    assert balise is not None
    assert alt(balise) == str(escape(t("logo_alt", lang)))


@pytest.mark.parametrize("lang", LANGUES)
def test_logo_sur_la_page_d_accueil(client, lang):
    html = client.get(f"/{lang}/").get_data(as_text=True)
    contenu = html[html.index('<main id="main-content"'):html.index("</main>")]
    balise = balise_img(contenu, "logo-mwene.png")
    assert balise is not None
    assert alt(balise) == str(escape(t("logo_alt", lang)))


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", PAGES)
def test_favicon_et_apple_touch_icon(client, lang, chemin):
    html = client.get(f"/{lang}{chemin}").get_data(as_text=True)
    tete = html[:html.index("</head>")]
    assert '<link href="/static/img/favicon-32.png" rel="icon" sizes="32x32" type="image/png"/>' in tete
    assert '<link href="/static/img/apple-touch-icon.png" rel="apple-touch-icon" sizes="180x180"/>' in tete
    # Plus l'ancien favicon (« M » sur fond bleu).
    assert "data:image/svg+xml" not in tete


@pytest.mark.parametrize("fichier", ["monogramme-mc.png", "logo-mwene.png", "favicon-32.png", "apple-touch-icon.png"])
def test_images_servies(client, fichier):
    reponse = client.get(f"/static/img/{fichier}")
    assert reponse.status_code == 200
    assert reponse.mimetype == "image/png"
    assert reponse.data[:8] == b"\x89PNG\r\n\x1a\n"


def test_logo_avec_slogan_pas_utilise(client):
    """Le slogan n'existe qu'en français : l'image n'est pas utilisée (voir QUESTIONS-v3)."""
    for lang in LANGUES:
        for chemin in PAGES:
            assert "logo-mwene-slogan" not in client.get(f"/{lang}{chemin}").get_data(as_text=True)


def test_aucune_ressource_externe(client):
    """Les polices sont hébergées par le site : plus aucun appel à Google Fonts."""
    for lang in LANGUES:
        for chemin in PAGES:
            html = client.get(f"/{lang}{chemin}").get_data(as_text=True)
            # http://localhost : les liens canonical et hreflang vers le site lui-même.
            externes = set(re.findall(r'(?:href|src)="(https?://[^"/]+)', html)) - {"http://localhost"}
            assert externes == set(), (chemin, externes)
            assert "googleapis" not in html and "gstatic" not in html
    for fichier in ("app/templates", "app/static/css", "app/static/js"):
        for chemin in (RACINE / fichier).rglob("*.*"):
            texte = chemin.read_text(encoding="utf-8")
            assert "fonts.googleapis.com" not in texte and "fonts.gstatic.com" not in texte, chemin


POLICES = {"poppins": (400, 600, 700, 800), "inter": (400, 500, 600)}


def test_polices_hebergees_en_woff2_avec_leur_licence(client):
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    assert "@import" not in css
    urls = set(re.findall(r"url\('\.\./fonts/([^']+)'\)", css))
    attendus = {f"{nom}-{sous}-{poids}.woff2" for nom, tous in POLICES.items()
                for poids in tous for sous in ("latin", "latin-ext")}
    assert urls == attendus
    for nom in attendus:
        fichier = RACINE / "app/static/fonts" / nom
        assert fichier.read_bytes()[:4] == b"wOF2", nom
        reponse = client.get(f"/static/fonts/{nom}")
        assert reponse.status_code == 200
        reponse.close()
    for famille in ("Poppins", "Inter"):
        licence = (RACINE / f"app/static/fonts/OFL-{famille}.txt").read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE Version 1.1" in licence
        assert f"font-family: '{famille}'" in css


# --- Couleurs (style.css) ---------------------------------------------------------------


def test_couleurs_du_logo_dans_les_variables():
    assert "--primaire:       #5C1828;" in CSS
    assert "--accent:         #C49660;" in CSS
    # Anciennes variables et anciennes couleurs supprimées.
    for ancien in ("--blue", "--gold", "#1B4F72", "#D4AC0D", "27,79,114", "212,172,13"):
        assert ancien not in CSS


# Règles où l'or est sur fond bordeaux (4,9:1) : seul cas où il peut colorer du texte.
SELECTEURS_SUR_BORDEAUX = (".espace-menu__sous-titre", ".espace-stat--fort .espace-stat__value", ".fiche-avatar",
                           ".hero .hero-slogan", ".mission-bloc__guillemet", ".mission-bloc__label",
                           ".page-hero .page-hero__surtitre", ".devis .devis__label")


def test_or_jamais_utilise_pour_du_texte_sur_fond_clair():
    """L'or sur blanc n'a qu'un contraste de 2,7:1 : jamais comme couleur de texte,
    sauf dans les quelques règles posées sur un fond bordeaux (liste ci-dessus)."""
    sans_commentaires = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    for selecteur, corps in re.findall(r"([^{}]+)\{([^{}]*)\}", sans_commentaires):
        if re.search(r"(?<![-\w])color:\s*var\(--accent\)", corps):
            assert selecteur.strip() in SELECTEURS_SUR_BORDEAUX, selecteur.strip()


def test_selecteurs_or_sur_bordeaux_ont_bien_un_fond_bordeaux():
    """Le menu de l'Espace, le chiffre clé mis en avant et les initiales sont sur fond bordeaux."""
    for bloc in (".espace-menu {", ".espace-stat--fort {", ".fiche-avatar {", ".mission-bloc {"):
        regle = CSS[CSS.index(bloc):]
        assert "background: var(--primaire);" in regle[:regle.index("}")]
    # Slogan et sur-titres : dans les bandeaux (dégradé bordeaux).
    for bloc in (".hero {", ".page-hero {"):
        regle = CSS[CSS.index(bloc):]
        assert "var(--primaire) 0%, var(--primaire-fonce) 100%" in regle[:regle.index("}")]
    # Le libellé du devis est dans une section bordeaux.
    regle = CSS[CSS.index(".section--primaire {"):]
    assert "background: var(--primaire);" in regle[:regle.index("}")]


def test_focus_visible_sur_fond_clair():
    """Le contour du focus est bordeaux (et non or) sur fond clair."""
    assert "--focus:       var(--primaire);" in CSS
    assert "outline: 3px solid var(--accent)" not in CSS


def luminance(hexa):
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lineaire = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lineaire[0] + 0.7152 * lineaire[1] + 0.0722 * lineaire[2]


def contraste(a, b):
    clair, fonce = sorted((luminance(a), luminance(b)), reverse=True)
    return (clair + 0.05) / (fonce + 0.05)


def variable(nom):
    return re.search(rf"--{nom}:\s*(#[0-9A-Fa-f]{{6}});", CSS).group(1)


@pytest.mark.parametrize("texte,fond,minimum", [
    ("primaire", "white", 4.5),
    ("primaire-fonce", "white", 4.5),
    ("accent-texte", "white", 4.5),
    ("accent", "primaire", 4.5),
    ("primaire-fonce", "accent", 4.5),        # texte des boutons or
    ("primaire-fonce", "accent-fonce", 4.5),  # bouton or survolé
    ("text", "white", 4.5),
    ("text-light", "white", 4.5),
    ("text-light", "gray-light", 4.5),
    ("error", "white", 4.5),
    ("success", "white", 4.5),
    ("primaire", "gray-light", 3.0),          # contour du focus
])
def test_contrastes_wcag_aa(texte, fond, minimum):
    assert contraste(variable(texte), variable(fond)) >= minimum


def test_or_sur_blanc_reste_sous_le_seuil():
    """Rappel : c'est pour cela que l'or est réservé aux décorations."""
    assert contraste(variable("accent"), variable("white")) < 3


def test_erreur_et_succes_distincts_du_bordeaux():
    for couleur in ("error", "success"):
        assert variable(couleur).upper() not in (variable("primaire").upper(), variable("primaire-fonce").upper())


def test_lisible_sur_telephone():
    """Sous 640 px, le logo du bandeau de l'accueil est masqué (titre et boutons visibles
    dès l'ouverture) et le monogramme de l'en-tête rétrécit."""
    for regle in (".hero-accueil__logo { display: none; }", ".logo-monogramme { width: 36px; height: 36px; }"):
        debut = CSS.index(regle)
        bloc = CSS[CSS.rindex("@media (max-width: 640px) {", 0, debut):debut]
        assert "}\n}" not in bloc, regle  # la règle est bien dans le bloc 640 px


# --- Photo de la fondatrice ------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGUES)
def test_photo_en_vignette_ronde_sur_l_accueil(client, lang):
    """Maquette Accueil.dc.html : pas de photo dans le bandeau, seulement une petite
    vignette ronde à côté de « Qui est Ritatelma ? »."""
    html = client.get(f"/{lang}/").get_data(as_text=True)
    contenu = html[html.index('<main id="main-content"'):html.index("</main>")]
    assert contenu.count("ritatelma-300.jpg") == 2  # src et srcset d'une seule image
    balise = balise_img(contenu, "ritatelma-300.jpg")
    assert alt(balise) == str(escape(t("photo_ritatelma_alt", lang)))
    for attribut in ('width="88"', 'height="88"', 'loading="lazy"', 'class="photo-vignette"'):
        assert attribut in balise
    assert "/static/img/ritatelma.jpg 600w" in balise
    bandeau = contenu[:contenu.index("</section>")]
    assert "ritatelma" not in bandeau
    titre = contenu[contenu.index('class="fondatrice__titre"'):]
    assert titre.index("ritatelma-300.jpg") < titre.index('id="about-teaser-title"') < titre.index("</div>")
    assert ">RFA<" not in contenu
    regle = CSS[CSS.index(".photo-vignette {"):]
    assert "border-radius: 50%;" in regle[:regle.index("}")]


@pytest.mark.parametrize("lang", LANGUES)
@pytest.mark.parametrize("chemin", ["/about"])
def test_photo_remplace_le_bloc_rfa(client, lang, chemin):
    html = client.get(f"/{lang}{chemin}").get_data(as_text=True)
    contenu = html[html.index('<main id="main-content"'):html.index("</main>")]
    balise = balise_img(contenu, "ritatelma-300.jpg")
    assert balise is not None
    assert alt(balise) == str(escape(t("photo_ritatelma_alt", lang)))
    for attribut in ('width="300"', 'height="300"', 'loading="lazy"', 'class="photo-portrait"'):
        assert attribut in balise
    # Version 600 px pour les écrans haute densité.
    assert "/static/img/ritatelma.jpg 600w" in balise
    # Plus de bloc d'initiales.
    assert ">RFA<" not in contenu


def test_photo_coins_arrondis():
    bloc = CSS[CSS.index(".photo-portrait {"):]
    bloc = bloc[:bloc.index("}")]
    assert "border-radius: var(--radius-lg);" in bloc


@pytest.mark.parametrize("fichier", ["ritatelma.jpg", "ritatelma-300.jpg"])
def test_photos_servies(client, fichier):
    reponse = client.get(f"/static/img/{fichier}")
    assert reponse.status_code == 200
    assert reponse.mimetype == "image/jpeg"
    assert reponse.data[:3] == b"\xff\xd8\xff"
    # Sans métadonnées EXIF (lieu, appareil…).
    assert b"Exif\x00\x00" not in reponse.data
