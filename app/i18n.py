"""Traductions côté serveur.

Les textes sont rangés dans translations/pt.json, fr.json et en.json,
avec exactement les mêmes clés dans les trois fichiers.
"""

import json
from pathlib import Path

from flask import abort, g, request, url_for

LANGUES = ("pt", "fr", "en")
# Langue par défaut du site : celle de « / » quand le navigateur n'en préfère
# aucune des trois, du x-default (hreflang) et des pages d'erreur sans langue.
LANGUE_PAR_DEFAUT = "fr"

DOSSIER_TRADUCTIONS = Path(__file__).resolve().parent.parent / "translations"


def charger_traductions():
    """Lit les trois fichiers JSON et renvoie {"pt": {...}, "fr": {...}, "en": {...}}."""
    traductions = {}
    for langue in LANGUES:
        chemin = DOSSIER_TRADUCTIONS / f"{langue}.json"
        traductions[langue] = json.loads(chemin.read_text(encoding="utf-8"))
    return traductions


# Lu une seule fois, au démarrage de l'application.
TRADUCTIONS = charger_traductions()


def t(cle, langue=LANGUE_PAR_DEFAUT):
    """Renvoie le texte de « cle » dans « langue ».

    Même comportement que t() dans la v1 (js/translations.js, branche main) :
    1. le texte dans la langue demandée ;
    2. sinon le texte dans la langue par défaut (français) ;
    3. sinon la clé elle-même (on voit tout de suite qu'il manque une traduction).
    """
    return (
        TRADUCTIONS.get(langue, {}).get(cle)
        or TRADUCTIONS[LANGUE_PAR_DEFAUT].get(cle)
        or cle
    )


def t_template(cle, langue=None):
    """Version de t() pour les templates.

    Sans langue précisée, on prend celle de la page en cours (g.lang,
    lue dans l'URL par le blueprint), sinon la langue par défaut (français).
    """
    return t(cle, langue or g.get("lang", LANGUE_PAR_DEFAUT))


def brancher_langue(blueprint):
    """Pour un blueprint dont les adresses commencent par /<lang>/ :

    - avant chaque page, la langue est retirée de l'URL et rangée dans g.lang
      (une langue inconnue comme /de/ donne une erreur 404) ;
    - url_for('<blueprint>.…') réutilise la langue de la page en cours
      si on ne la précise pas.
    Utilisé par la vitrine et par l'Espace Recrutement.
    """

    @blueprint.url_value_preprocessor
    def lire_langue(endpoint, values):
        g.lang = values.pop("lang")
        if g.lang not in LANGUES:
            abort(404)

    @blueprint.url_defaults
    def ajouter_langue(endpoint, values):
        if "lang" not in values and "lang" in g:
            values["lang"] = g.lang


def url_pour_langue(langue):
    """Adresse de la page en cours dans une autre langue (pour le sélecteur PT/FR/EN).

    /fr/contact?service=formacao -> /en/contact?service=formacao par exemple :
    les paramètres après « ? » sont gardés, comme dans la v1.
    Si la page en cours n'est pas connue (page d'erreur), on renvoie vers
    l'accueil de cette langue.

    Les paramètres qui commencent par « _ » sont ignorés : url_for() leur donne
    un sens spécial (_external, _scheme, _anchor…), et un visiteur pourrait
    sinon changer le lien produit avec ?_anchor=… ou ?_external=1.
    """
    if request.endpoint and request.view_args is not None:
        args = {cle: valeur for cle, valeur in request.args.to_dict().items() if not cle.startswith("_")}
        parametres = {**args, **request.view_args, "lang": langue}
        return url_for(request.endpoint, **parametres)
    return url_for("vitrine.accueil", lang=langue)


def url_canonique(langue):
    """Adresse complète et « propre » de la page en cours dans une langue.

    Sert aux balises canonical et hreflang : /pt/contact?service=formacao
    donne http://domaine/fr/contact pour langue="fr". Les paramètres après
    « ? » sont retirés, pour que les moteurs de recherche ne voient qu'une
    adresse par page et par langue. Le domaine est celui de la requête :
    rien n'est écrit en dur.
    """
    return url_for(request.endpoint, **request.view_args, lang=langue, _external=True)
