"""Content-Security-Policy : sur toutes les réponses, sans ressource externe
(sauf formspree.io pour le formulaire de contact), script en ligne avec un nonce."""

import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
PAGES = ["/fr/", "/pt/services", "/en/about", "/fr/contact", "/pt/confidentialite",
         "/fr/mentions-legales", "/en/espace/connexion", "/fr/espace/mot-de-passe-oublie"]


def directives(reponse):
    csp = reponse.headers["Content-Security-Policy"]
    return {d.split()[0]: d.split()[1:] for d in (x.strip() for x in csp.split(";")) if d}


@pytest.mark.parametrize("chemin", PAGES)
def test_csp_sur_chaque_page(client, chemin):
    reponse = client.get(chemin)
    assert reponse.status_code == 200
    d = directives(reponse)
    assert d["default-src"] == ["'self'"]
    assert d["style-src"] == ["'self'"]
    assert d["img-src"] == ["'self'"] and d["font-src"] == ["'self'"]
    assert d["connect-src"] == ["'self'", "https://formspree.io"]
    assert d["frame-ancestors"] == ["'none'"] and d["object-src"] == ["'none'"]
    assert d["form-action"] == ["'self'"] and d["base-uri"] == ["'self'"]
    assert d["script-src"][0] == "'self'" and len(d["script-src"]) == 2
    csp = reponse.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp and "*" not in csp
    # Aucune autre adresse extérieure que Formspree.
    assert set(re.findall(r"https?://[^\s;]+", csp)) == {"https://formspree.io"}


@pytest.mark.parametrize("chemin", PAGES)
def test_script_en_ligne_porte_le_nonce_de_la_reponse(client, chemin):
    reponse = client.get(chemin)
    html = reponse.get_data(as_text=True)
    nonce = directives(reponse)["script-src"][1]
    assert re.fullmatch(r"'nonce-[A-Za-z0-9_-]{20,}'", nonce)
    scripts = re.findall(r"<script([^>]*)>", html)
    for attributs in scripts:
        if "src=" not in attributs:
            assert f'nonce="{nonce[7:-1]}"' in attributs
    assert any("src=" not in a for a in scripts)   # le script de la classe « js »


def test_nonce_different_a_chaque_reponse(client):
    n1 = directives(client.get("/fr/"))["script-src"][1]
    n2 = directives(client.get("/fr/"))["script-src"][1]
    assert n1 != n2


@pytest.mark.parametrize("chemin", ["/fr/page-inexistante", "/", "/static/css/style.css", "/sitemap.xml"])
def test_csp_aussi_sur_erreurs_redirections_et_fichiers(client, chemin):
    reponse = client.get(chemin)
    assert "default-src 'self'" in reponse.headers["Content-Security-Policy"]
    reponse.close()


def test_aucun_style_ni_script_en_ligne_dans_les_gabarits():
    """La CSP bloquerait les attributs style, les <style>, les onclick=… et les
    scripts en ligne sans nonce."""
    for gabarit in (RACINE / "app/templates").rglob("*.html"):
        texte = gabarit.read_text(encoding="utf-8")
        assert not re.search(r"\sstyle=", texte), gabarit
        assert "<style" not in texte, gabarit
        assert not re.search(r"\son[a-z]+=", texte), gabarit
        assert "javascript:" not in texte, gabarit
        for attributs in re.findall(r"<script([^>]*)>", texte):
            assert "src=" in attributs or 'nonce="{{ nonce_csp() }}"' in attributs, gabarit


def test_main_js_ne_cree_pas_d_attribut_style():
    js = (RACINE / "app/static/js/main.js").read_text(encoding="utf-8")
    assert "setAttribute('style'" not in js and 'setAttribute("style"' not in js
    assert "innerHTML" not in js and "eval(" not in js
    # La seule adresse extérieure de main.js est celle autorisée par la CSP.
    assert set(re.findall(r"https://[a-z0-9.-]+", js)) == {"https://formspree.io"}
