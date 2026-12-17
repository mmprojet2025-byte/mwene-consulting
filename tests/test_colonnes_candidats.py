"""Candidats d'une offre en colonnes par statut (maquette docs/maquettes-v3/Candidats.dc.html),
sans glisser-déposer : le statut se change sur la fiche du candidat."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from markupsafe import escape

from app.i18n import LANGUES, t
from app.models import (
    STATUTS_CANDIDAT,
    VERSION_CONSENTEMENT,
    Candidate,
    Company,
    Country,
    Interview,
    JobOffer,
    SentLetter,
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


@pytest.fixture
def donnees(app):
    with app.app_context():
        ajouter_pays_initiaux()
        angola = db.session.execute(db.select(Country).filter_by(code="AO")).scalar_one()
        entreprise = Company(nom="Kianda Lda", country=angola, fuseau_horaire="Africa/Luanda")
        autre = Company(nom="Autre SA", country=angola)
        admin = User(email=ADMIN, is_admin=True)
        rh = User(email=RH, company=entreprise)
        rh_autre = User(email=RH_AUTRE, company=autre)
        for compte in (admin, rh, rh_autre):
            compte.set_password(MOT_DE_PASSE)
        offre = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA")
        vide = JobOffer(company=entreprise, titre="Sem candidatos", description="D", langue="pt", devise="AOA")
        db.session.add_all([entreprise, autre, admin, rh, rh_autre, offre, vide])
        ids = {}
        for numero, statut in enumerate(["recu", "recu", "preselectionne", "entretien", "refuse"]):
            candidat = Candidate(offre=offre, nom=f"Pessoa {numero}", email=f"p{numero}@exemple.test",
                                 cv_fichier=f"{numero:032x}.pdf", consentement_le=datetime.now(timezone.utc),
                                 consentement_version=VERSION_CONSENTEMENT, consentement_langue="fr",
                                 statut=statut, cree_le=maintenant() - timedelta(days=numero))
            db.session.add(candidat)
            ids[f"pessoa{numero}"] = candidat
        demain = (maintenant() + timedelta(days=1)).replace(hour=13, minute=30, second=0)
        ids["pessoa3"].entretiens.append(Interview(debut=demain, duree_minutes=30, mode="visio"))
        ids["pessoa3"].entretiens.append(Interview(debut=demain + timedelta(days=3), duree_minutes=30, mode="visio"))
        ids["pessoa2"].entretiens.append(Interview(debut=demain, duree_minutes=30, mode="visio", statut="annule"))
        ids["pessoa4"].courriers.append(SentLetter(type="refus", langue="fr"))
        db.session.commit()
        return {"offre": offre.id, "vide": vide.id, "public": offre.identifiant_public,
                "public_vide": vide.identifiant_public, "demain": demain,
                **{cle: candidat.id for cle, candidat in ids.items()}}


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email=RH, lang="pt"):
    adresse = f"/{lang}/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def page(client, id_offre, lang="pt"):
    return client.get(f"/{lang}/espace/offres/{id_offre}/candidats").get_data(as_text=True)


def colonne(html, statut):
    morceau = html[html.index(f'aria-labelledby="colonne-{statut}"'):]
    return morceau[:morceau.index("</section>")]


@pytest.mark.parametrize("lang", LANGUES)
def test_une_colonne_par_statut_dans_l_ordre(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = page(client, donnees["offre"], lang)
    positions = [html.index(f'id="colonne-{statut}"') for statut in STATUTS_CANDIDAT]
    assert positions == sorted(positions)
    symboles = {"recu": "●", "preselectionne": "◆", "entretien": "▲", "retenu": "✓", "refuse": "✕"}
    nombres = {"recu": 2, "preselectionne": 1, "entretien": 1, "retenu": 0, "refuse": 1}
    for statut in STATUTS_CANDIDAT:
        titre = colonne(html, statut).split("</h2>")[0]
        # Symbole (décoratif) ET libellé : jamais la couleur seule.
        assert f'<span aria-hidden="true" class="badge__symbole">{symboles[statut]}</span>' in titre
        assert texte(f"candidats_column_{statut}", lang) in titre
        assert f'<span class="colonne-statut__nombre">{nombres[statut]}</span>' in titre
    assert html.count("<h1") == 1


def test_chaque_candidat_dans_sa_colonne(client, donnees):
    se_connecter(client)
    html = page(client, donnees["offre"])
    attendu = {"recu": ["Pessoa 0", "Pessoa 1"], "preselectionne": ["Pessoa 2"], "entretien": ["Pessoa 3"],
               "retenu": [], "refuse": ["Pessoa 4"]}
    for statut, noms in attendu.items():
        cartes = re.findall(r'<span class="carte-candidat__nom">([^<]+)</span>', colonne(html, statut))
        assert cartes == noms
    # Chaque carte mène à la fiche ; l'e-mail n'est pas affiché sur la vue d'ensemble.
    assert f'href="/pt/espace/candidats/{donnees["pessoa0"]}"' in colonne(html, "recu")
    assert "@exemple.test" not in html
    assert texte("candidats_column_empty") in colonne(html, "retenu")


def test_infos_des_cartes(client, donnees):
    se_connecter(client, lang="fr")
    html = page(client, donnees["offre"], "fr")
    # Prochain entretien prévu, à l'heure de Luanda (13:30 UTC = 14:30) ; pas l'annulé.
    entretien = colonne(html, "entretien")
    assert "14:30" in entretien and texte("candidats_card_interview", "fr").split("{")[0] in entretien
    assert entretien.count("carte-candidat__info") == 1
    assert "carte-candidat__info" not in colonne(html, "preselectionne")
    assert texte("candidats_card_refusal_sent", "fr") in colonne(html, "refuse")
    assert texte("candidat_received", "fr").replace("{date}", texte("date_today", "fr")) in colonne(html, "recu")
    assert '<abbr title="Français">FR</abbr>' in colonne(html, "recu")


def test_pas_de_glisser_deposer_ni_de_changement_de_statut_dans_la_liste(client, donnees):
    se_connecter(client)
    html = page(client, donnees["offre"])
    zone = html[html.index('class="colonnes-statut"'):html.index(texte("candidats_columns_note"))]
    assert "draggable" not in zone
    assert "<form" not in zone and "statut" not in re.sub(r'(id|aria-labelledby|class)="[^"]*"', "", zone)
    assert texte("candidats_columns_hint") in html and texte("candidats_columns_note") in html
    js = (RACINE / "app/static/js/main.js").read_text(encoding="utf-8")
    assert "dragstart" not in js and "drop" not in js


def test_zone_qui_defile_accessible_au_clavier(client, donnees):
    se_connecter(client)
    html = page(client, donnees["offre"])
    zone = re.search(r'<div [^>]*class="colonnes-statut"[^>]*>', html).group(0)
    assert 'role="region"' in zone and 'tabindex="0"' in zone
    assert f'aria-label="{texte("candidats_columns_label")}"' in zone
    assert 'aria-describedby="columns-hint"' in zone


def test_colonnes_sur_ordinateur_onglets_sur_telephone():
    """Revue UI/UX, point 2 : sous 640 px, les colonnes et la carte du lien public
    sont masquées ; les onglets, la liste du statut choisi et le lien replié s'affichent."""
    css = (RACINE / "app/static/css/style.css").read_text(encoding="utf-8")
    assert ".colonnes-statut {\n  overflow-x: auto;" in css
    assert "grid-template-columns: repeat(5, minmax(170px, 1fr));" in css  # 5 colonnes sur un écran de 1280 px
    assert ".onglets-statut, .liste-statut, .partage-telephone { display: none; }" in css
    regle = css.index("  .colonnes-statut, .partage-ordinateur { display: none; }")
    bloc = css[css.rindex("@media (max-width: 640px) {", 0, regle):regle]
    assert "}\n}" not in bloc


def test_lien_public_a_copier(client, donnees):
    se_connecter(client)
    html = page(client, donnees["offre"])
    assert f'value="http://localhost/pt/offres/{donnees["public"]}"' in html
    assert 'data-copier="lien-public-candidats"' in html


def test_offre_fermee_sans_lien_public(app, client, donnees):
    with app.app_context():
        db.session.get(JobOffer, donnees["offre"]).statut = "fermee"
        db.session.commit()
    se_connecter(client)
    html = page(client, donnees["offre"])
    assert donnees["public"] not in html
    assert texte("offres_status_fermee") in html


def test_offre_sans_candidat_guide(client, donnees):
    se_connecter(client)
    html = page(client, donnees["vide"])
    assert "colonnes-statut" not in html
    assert texte("candidats_none_share") in html
    assert f'value="http://localhost/pt/offres/{donnees["public_vide"]}"' in html


def test_isolation_et_administrateur(client, donnees):
    se_connecter(client, RH_AUTRE)
    assert client.get(f"/pt/espace/offres/{donnees['offre']}/candidats").status_code == 404
    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client, "/pt/espace/tableau-de-bord")})
    se_connecter(client, ADMIN)
    assert client.get(f"/pt/espace/offres/{donnees['offre']}/candidats").status_code == 403


# --- Téléphone : onglets par statut (revue UI/UX, point 2) --------------------------


def onglets(html):
    return html[html.index('<nav aria-label='):html.index("</nav>", html.index('class="onglets-statut"'))]


def liste_du_statut(html):
    morceau = html[html.index('class="liste-statut"'):]
    return morceau[:morceau.index("</section>")]


@pytest.mark.parametrize("lang", LANGUES)
def test_onglets_par_statut_avec_le_nombre(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = page(client, donnees["offre"], lang)
    nav = html[html.index('class="onglets-statut"') - 200:]
    nav = nav[nav.index("<nav"):nav.index("</nav>")]
    assert f'aria-label="{texte("candidats_tabs_label", lang)}"' in nav
    nombres = {"recu": 2, "preselectionne": 1, "entretien": 1, "retenu": 0, "refuse": 1}
    liens = re.findall(r'<a( aria-current="page")? class="onglets-statut__lien" href="([^"]+)">(.*?)</a>', nav)
    assert [lien[1] for lien in liens] == [
        f"/{lang}/espace/offres/{donnees['offre']}/candidats?statut={statut}#onglets-statut" for statut in STATUTS_CANDIDAT]
    for (courant, _, contenu), statut in zip(liens, STATUTS_CANDIDAT):
        assert texte(f"candidats_column_{statut}", lang) in contenu
        assert f'<span class="colonne-statut__nombre">{nombres[statut]}</span>' in contenu
        assert bool(courant) == (statut == "recu")  # par défaut : le premier statut qui a des candidats
    noms = re.findall(r'<span class="carte-candidat__nom">([^<]+)</span>', liste_du_statut(html))
    assert noms == ["Pessoa 0", "Pessoa 1"]


def test_onglet_choisi(client, donnees):
    se_connecter(client)
    html = client.get(f"/pt/espace/offres/{donnees['offre']}/candidats?statut=refuse").get_data(as_text=True)
    assert re.search(r'aria-current="page" class="onglets-statut__lien" href="[^"]*statut=refuse', html)
    assert html.count('aria-current="page" class="onglets-statut__lien"') == 1
    liste = liste_du_statut(html)
    assert re.findall(r'<span class="carte-candidat__nom">([^<]+)</span>', liste) == ["Pessoa 4"]
    assert texte("candidats_card_refusal_sent") in liste
    # Statut sans candidat : la phrase complète (une seule fois sur téléphone).
    vide = client.get(f"/pt/espace/offres/{donnees['offre']}/candidats?statut=retenu").get_data(as_text=True)
    assert texte("candidats_column_empty") in liste_du_statut(vide)
    assert "carte-candidat" not in liste_du_statut(vide)


@pytest.mark.parametrize("valeur", ["inconnu", "RECU", "<script>x</script>", "recu%22onmouseover", ""])
def test_onglet_inconnu_ou_piege(client, donnees, valeur):
    se_connecter(client)
    reponse = client.get(f"/pt/espace/offres/{donnees['offre']}/candidats", query_string={"statut": valeur})
    assert reponse.status_code == 200
    html = reponse.get_data(as_text=True)
    assert re.search(r'aria-current="page" class="onglets-statut__lien" href="[^"]*statut=recu#', html)
    # Jamais recopiée telle quelle (le sélecteur de langue la garde, encodée : %3Cscript%3E).
    assert "<script>x" not in html and '"onmouseover' not in html


def test_onglets_isoles_par_entreprise(app, client, donnees):
    """Une candidature d'une autre entreprise ne change ni les nombres ni la liste."""
    with app.app_context():
        autre = db.session.execute(db.select(Company).filter_by(nom="Autre SA")).scalar_one()
        offre_autre = JobOffer(company=autre, titre="Outra", description="D", langue="pt", devise="AOA")
        db.session.add(Candidate(offre=offre_autre, nom="Intrusa", email="x@exemple.test", cv_fichier="f" * 32 + ".pdf",
                                 consentement_le=datetime.now(timezone.utc), consentement_version=VERSION_CONSENTEMENT,
                                 consentement_langue="pt", statut="retenu"))
        db.session.commit()
    se_connecter(client)
    html = client.get(f"/pt/espace/offres/{donnees['offre']}/candidats?statut=retenu").get_data(as_text=True)
    assert "Intrusa" not in html
    assert re.search(r'statut=retenu#onglets-statut">.*?<span class="colonne-statut__nombre">0</span>', html)


def test_colonne_vide_un_tiret_et_la_phrase_pour_les_lecteurs_d_ecran(client, donnees):
    se_connecter(client)
    retenu = colonne(page(client, donnees["offre"]), "retenu")
    assert ('<p class="colonne-statut__vide colonne-statut__vide--tiret"><span aria-hidden="true">—</span>'
            f'<span class="sr-only">{texte("candidats_column_empty")}</span></p>') in retenu


def test_lien_public_replie_sur_telephone(client, donnees):
    se_connecter(client)
    html = page(client, donnees["offre"])
    replie = html[html.index('<details class="card partage-telephone">'):]
    replie = replie[:replie.index("</details>")]
    assert f"<summary>{texte('candidats_public_link_show')}</summary>" in replie
    assert f'value="http://localhost/pt/offres/{donnees["public"]}"' in replie
    assert 'data-copier="lien-public-candidats-telephone"' in replie
    assert '<div class="card espace-partage-ligne partage-ordinateur">' in html
