"""Erreur 500 : page traduite, et journal sans donnée personnelle ni jeton."""

import logging

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t

EMAIL = "ana.secret@exemple.com"


@pytest.fixture
def app_qui_plante(app):
    # En test, Flask laisse remonter les exceptions : on veut la vraie réponse 500.
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def plante(lang, jeton):
        raise RuntimeError(f"Valeurs : {EMAIL}, jeton {jeton}")

    app.add_url_rule("/<lang>/test-plante/<jeton>", "test_plante", plante)
    return app


@pytest.mark.parametrize("lang", LANGUES)
def test_page_500_traduite(app_qui_plante, lang):
    reponse = app_qui_plante.test_client().get(f"/{lang}/test-plante/jeton-tres-secret")
    html = reponse.get_data(as_text=True)
    assert reponse.status_code == 500
    assert f'<html dir="ltr" lang="{lang}">' in html
    assert str(escape(t("erreur_500_title", lang))) in html
    assert str(escape(t("erreur_500_text", lang))) in html
    assert f'href="/{lang}/"' in html
    assert 'name="robots" content="noindex, nofollow"' in html or 'content="noindex, nofollow"' in html
    # Aucun détail technique dans la page.
    assert "RuntimeError" not in html and EMAIL not in html and "Traceback" not in html


def test_page_500_sans_langue_en_francais(app_qui_plante):
    reponse = app_qui_plante.test_client().get("/de/test-plante/x")
    assert reponse.status_code == 500
    assert str(escape(t("erreur_500_title", "fr"))) in reponse.get_data(as_text=True)


def test_journal_500_sans_donnee_personnelle(app_qui_plante, caplog):
    with caplog.at_level(logging.ERROR):
        app_qui_plante.test_client().get("/fr/test-plante/jeton-tres-secret")
    journal = "\n".join(r.getMessage() for r in caplog.records)
    assert "Erreur interne (500)" in journal
    assert "builtins.RuntimeError" in journal
    assert "GET /<lang>/test-plante/<jeton>" in journal   # le modèle, pas l'adresse
    assert "plante" in journal                              # la pile des appels reste
    assert EMAIL not in journal
    assert "jeton-tres-secret" not in journal
    assert all(r.exc_info is None for r in caplog.records)  # pas de message d'exception


def test_erreur_500_annule_la_session_de_la_base(app):
    from app.models import Company, Country, db

    app.config["PROPAGATE_EXCEPTIONS"] = False

    def ecrit_puis_plante(lang):
        pays = db.session.execute(db.select(Country)).scalars().first()
        db.session.add(Company(nom="Entreprise fantôme", country=pays))
        db.session.flush()
        raise RuntimeError("après une écriture")

    app.add_url_rule("/<lang>/test-ecrit", "test_ecrit", ecrit_puis_plante)
    with app.app_context():
        from app.models import ajouter_pays_initiaux
        ajouter_pays_initiaux()
        db.session.commit()
    assert app.test_client().get("/pt/test-ecrit").status_code == 500
    with app.app_context():
        assert db.session.execute(db.select(Company)).first() is None
