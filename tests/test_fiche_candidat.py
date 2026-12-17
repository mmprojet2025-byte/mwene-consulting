"""Fiche d'un candidat (maquette docs/maquettes-v3/Candidat.dc.html)."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t
from app.models import (
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    CvAnalysis,
    JobOffer,
    SentLetter,
    User,
    ajouter_pays_initiaux,
    db,
)

RACINE = Path(__file__).resolve().parent.parent
RH = "rh@client.test"
RH_AUTRE = "rh@autre.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        autre = Company(nom="Autre SA", country=angola)
        rh = User(email=RH, company=entreprise)
        rh_autre = User(email=RH_AUTRE, company=autre)
        for compte in (rh, rh_autre):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")
        candidat = Candidate(offre=offre, nom="Ana Maria Neto", email="ana@exemple.test", cv_fichier="a" * 32 + ".pdf",
                             consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
                             consentement_langue="fr", statut="preselectionne")
        db.session.add_all([entreprise, autre, rh, rh_autre, offre, candidat])
        db.session.commit()
        return {"candidat": candidat.id, "offre": offre.id}


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email=RH, lang="pt"):
    adresse = f"/{lang}/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def fiche(client, donnees, lang="pt"):
    return client.get(f"/{lang}/espace/candidats/{donnees['candidat']}").get_data(as_text=True)


def section(html, debut):
    morceau = html[html.index(debut):]
    return morceau[:morceau.index("</section>")]


@pytest.mark.parametrize("lang", LANGUES)
def test_ordre_des_blocs_comme_la_maquette(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = fiche(client, donnees, lang)
    positions = [html.index(repere) for repere in (
        'class="card fiche-entete"',       # en-tête : nom, statut, CV
        'id="analyse"',                     # colonne principale : analyse…
        'id="entretiens"',                  # … puis entretiens
        'class="espace-colonnes__cote"',    # colonne de droite :
        'aria-labelledby="status-title"',   # statut,
        'id="courriers"',                   # courriers,
        'aria-labelledby="personal-title"', # données personnelles
        'class="card fiche-suppression"',   # suppression en bas
    )]
    assert positions == sorted(positions)
    assert html.count("<h1") == 1


@pytest.mark.parametrize("lang", LANGUES)
def test_en_tete(client, donnees, lang):
    se_connecter(client, lang=lang)
    entete = fiche(client, donnees, lang).split('class="card fiche-entete"', 1)[1].split("</div>\n</div>", 2)
    entete = "".join(entete[:2])
    assert '<h1 id="candidate-title">Ana Maria Neto</h1>' in entete
    assert '<span aria-hidden="true" class="fiche-avatar">AM</span>' in entete
    assert '<span lang="pt">Contabilista</span>' in entete
    assert texte("candidat_received", lang).replace("{date}", texte("date_today", lang)) in entete
    assert texte("candidat_language", lang).replace("{langue}", texte("language_fr", lang)) in entete
    assert f'<span aria-hidden="true" class="badge__symbole">◆</span> {texte("candidats_status_preselectionne", lang)}' in entete
    assert f'href="/{lang}/espace/candidats/{donnees["candidat"]}/cv"' in entete


def test_statut_en_colonne_de_droite_choisi_par_une_personne(client, donnees):
    se_connecter(client)
    statut = section(fiche(client, donnees), 'aria-labelledby="status-title"')
    assert f'<label class="form-label" for="candidate-status">{texte("candidat_status_step")}</label>' in statut
    assert 'method="post"' in statut and 'name="csrf_token"' in statut
    assert texte("candidat_status_hint") in statut
    assert '<option value="preselectionne" selected="">' in statut



@pytest.mark.parametrize("lang", LANGUES)
def test_un_seul_bouton_principal(client, donnees, lang):
    """Revue UI/UX, point 1 : « Mettre à jour le statut » est le seul bouton principal
    de la fiche (hors formulaire d'entretien replié, qu'on ouvre soi-même) ;
    « Télécharger le CV » est un bouton secondaire."""
    se_connecter(client, lang=lang)
    html = fiche(client, donnees, lang)
    contenu = html[html.index('<main id="main-content"'):html.index("</main>")]
    sans_entretien = re.sub(r'<details class="fiche-plier".*?</details>', "", contenu, flags=re.S)
    principaux = re.findall(r'<(?:a|button)[^>]*class="btn btn--primary"[^>]*>([^<]*)<', sans_entretien)
    assert principaux == [texte("candidats_status_save", lang)]
    cv = f'href="/{lang}/espace/candidats/{donnees["candidat"]}/cv"'
    assert f'<a class="btn btn--outline" {cv}>{texte("candidats_download_cv", lang)}</a>' in contenu


def test_statut_sous_l_en_tete_sur_telephone():
    """Sous 640 px, la carte Statut passe en premier (CSS), sans changer l'ordre du HTML."""
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    regle = css.index(".fiche-colonnes .fiche-statut-carte { order: -1; }")
    bloc = css[css.rindex("@media (max-width: 640px) {", 0, regle):regle]
    assert "}\n}" not in bloc
    assert ".fiche-colonnes > .espace-colonnes__principale, .fiche-colonnes > .espace-colonnes__cote { display: contents; }" in bloc

def test_statut_jamais_change_par_javascript():
    """Seul le formulaire (POST + CSRF) change le statut : aucun code JavaScript
    n'envoie de requête vers une adresse de l'Espace."""
    js = (RACINE / "app/static/js/main.js").read_text(encoding="utf-8")
    assert "statut" not in js
    assert "/espace/" not in js and "candidats/" not in js


def test_changer_de_statut(app, client, donnees):
    se_connecter(client)
    adresse = f"/pt/espace/candidats/{donnees['candidat']}"
    reponse = client.post(f"{adresse}/statut", data={"statut": "entretien", "csrf_token": jeton(client, adresse)})
    assert reponse.status_code == 302
    html = client.get(reponse.headers["Location"]).get_data(as_text=True)
    assert texte("candidats_status_updated") in html
    assert f'<span aria-hidden="true" class="badge__symbole">▲</span> {texte("candidats_status_entretien")}' in html


def test_formulaire_d_entretien_replie_puis_ouvert_apres_une_erreur(client, donnees):
    se_connecter(client)
    adresse = f"/pt/espace/candidats/{donnees['candidat']}"
    entretiens = section(fiche(client, donnees), 'id="entretiens"')
    assert '<details class="fiche-plier">' in entretiens
    assert f"<summary class=\"btn btn--outline\">+ {texte('entretien_new_title')}</summary>" in entretiens
    hier = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    reponse = client.post(f"{adresse}/entretiens", data={
        "date": hier, "heure": "10:00", "duree": "30", "mode": "visio", "lieu": "", "csrf_token": jeton(client, adresse),
    })
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert '<details class="fiche-plier" open="">' in html
    assert 'aria-invalid="true"' in section(html, 'id="entretiens"')


def test_autre_erreur_ne_deplie_pas_les_entretiens(client, donnees):
    se_connecter(client)
    adresse = f"/pt/espace/candidats/{donnees['candidat']}"
    reponse = client.post(f"{adresse}/statut", data={"statut": "inconnu", "csrf_token": jeton(client, adresse)})
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert '<details class="fiche-plier">' in html
    assert 'aria-invalid="true" aria-describedby="status-hint form-errors"' in section(html, 'aria-labelledby="status-title"')


def test_analyse_avec_mention_et_deux_blocs(app, client, donnees):
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["candidat"])
        candidat.analyse = CvAnalysis(resume="Resumo <b>gerado</b>", points_correspondants=["Excel"],
                                      points_manquants=["Inglês"], mode="ia", langue="pt")
        db.session.commit()
    se_connecter(client)
    analyse = section(fiche(client, donnees), 'id="analyse"')
    assert f'<span class="etiquette">{texte("analyse_label_ia")}</span>' in analyse
    assert "Resumo &lt;b&gt;gerado&lt;/b&gt;" in analyse          # jamais du HTML
    assert "analyse-points__bloc--oui" in analyse and "<li>Excel</li>" in analyse
    assert "analyse-points__bloc--verifier" in analyse and "<li>Inglês</li>" in analyse
    assert texte("analyse_human_decides") in analyse


@pytest.mark.parametrize("lang", LANGUES)
def test_courriers_et_historique(app, client, donnees, lang):
    se_connecter(client, lang=lang)
    assert texte("courrier_none", lang) in section(fiche(client, donnees, lang), 'id="courriers"')
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["candidat"])
        candidat.courriers.append(SentLetter(type="refus", langue="pt"))
        db.session.commit()
    courriers = section(fiche(client, donnees, lang), 'id="courriers"')
    assert texte("courrier_none", lang) not in courriers
    assert texte("courrier_history_title", lang) in courriers
    for type_courrier in ("convocation", "refus"):
        assert f'href="/{lang}/espace/candidats/{donnees["candidat"]}/courrier/{type_courrier}"' in courriers


def test_donnees_personnelles(client, donnees):
    se_connecter(client)
    donnees_perso = section(fiche(client, donnees), 'aria-labelledby="personal-title"')
    assert texte("candidat_personal_title") in donnees_perso
    assert 'href="mailto:ana@exemple.test"' in donnees_perso
    assert texte("candidats_consent_label") in donnees_perso
    assert texte("conservation_placeholder") in donnees_perso  # durée pas encore fixée


def test_suppression_en_bas_avec_confirmation(client, donnees):
    se_connecter(client)
    html = fiche(client, donnees)
    suppression = section(html, 'class="card fiche-suppression"')
    assert f'action="/pt/espace/candidats/{donnees["candidat"]}/supprimer"' in suppression
    assert f'data-confirm="{texte("candidats_delete_confirm")}"' in suppression
    assert 'name="csrf_token"' in suppression
    assert html.rindex("fiche-suppression") > html.rindex("espace-colonnes__cote")


def test_isolation(client, donnees):
    se_connecter(client, RH_AUTRE)
    assert client.get(f"/pt/espace/candidats/{donnees['candidat']}").status_code == 404


@pytest.mark.parametrize("lang", LANGUES)
def test_analyse_demo_mots_en_etiquettes_et_manquants_non_disponibles(app, client, donnees, lang):
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["candidat"])
        candidat.analyse = CvAnalysis(resume="Resumo", points_correspondants=["comptable", "<b>excel</b>"],
                                      points_manquants=[], mode="demo", langue="fr")
        db.session.commit()
    se_connecter(client, lang=lang)
    analyse = section(fiche(client, donnees, lang), 'id="analyse"')
    oui = analyse[analyse.index("analyse-points__bloc--oui"):analyse.index("analyse-points__bloc--verifier")]
    assert texte("analyse_demo_found", lang) in oui
    assert '<ul aria-labelledby="analysis-words" class="etiquettes" role="list"><li>comptable</li><li>&lt;b&gt;excel&lt;/b&gt;</li></ul>' in oui
    verifier = analyse[analyse.index("analyse-points__bloc--verifier"):]
    assert texte("analyse_demo_missing_unavailable", lang) in verifier
    assert texte("analyse_none", lang) not in verifier


def test_analyse_demo_sans_mot_trouve(app, client, donnees):
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["candidat"])
        candidat.analyse = CvAnalysis(resume="Resumo", points_correspondants=[], points_manquants=[],
                                      mode="demo", langue="pt")
        db.session.commit()
    se_connecter(client)
    analyse = section(fiche(client, donnees), 'id="analyse"')
    assert texte("analyse_demo_none_found") in analyse
    assert texte("analyse_demo_missing_unavailable") in analyse
    assert 'class="etiquettes"' not in analyse


def test_ancienne_analyse_demo_sans_l_extrait_du_cv(app, client, donnees):
    """Revue UI/UX, point 6 : une analyse démo d'avant la revue contient encore le
    début du CV après la première ligne ; la fiche ne l'affiche plus. En mode IA, le
    résumé reste affiché en entier."""
    with app.app_context():
        candidat = db.session.get(Candidate, donnees["candidat"])
        candidat.analyse = CvAnalysis(resume="CV de 1 page(s) et 120 mots. Début du texte :\nTEXTE-DU-CV Ana Maria",
                                      points_correspondants=[], points_manquants=[], mode="demo", langue="fr")
        db.session.commit()
    se_connecter(client)
    analyse = section(fiche(client, donnees), 'id="analyse"')
    assert '<p class="espace-text fiche-resume">CV de 1 page(s) et 120 mots. Début du texte :</p>' in analyse
    assert "TEXTE-DU-CV" not in analyse
    with app.app_context():
        analyse_ia = db.session.get(Candidate, donnees["candidat"]).analyse
        analyse_ia.mode, analyse_ia.resume = "ia", "Ligne 1\nLigne 2"
        db.session.commit()
    analyse = section(fiche(client, donnees), 'id="analyse"')
    assert '<p class="espace-text fiche-resume">Ligne 1\nLigne 2</p>' in analyse
