"""Liste des offres (revue UI/UX, point 4) : nombre de candidatures (dont à examiner),
lieu, contrat, date limite, et filtre Toutes / Ouvertes / Fermées.

Les nombres sont comptés sur _candidats_de_mon_entreprise() : une autre entreprise
ne doit jamais les changer (test d'isolation)."""

import re
from datetime import date, datetime, timezone

import pytest
from flask_login import login_user
from markupsafe import escape

from app.espace.routes import _nombres_de_candidatures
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

ADMIN = "admin@mwene.test"
RH = "rh@client.test"
RH_AUTRE = "rh@autre.test"
MOT_DE_PASSE = "mot-de-passe-de-test"  # valeur factice


def texte(cle, lang="pt"):
    return str(escape(t(cle, lang)))


def candidat(offre, numero, statut):
    return Candidate(offre=offre, nom=f"Pessoa {numero}", email=f"p{numero}@exemple.test",
                     cv_fichier=f"{numero:032x}.pdf", consentement_le=datetime.now(timezone.utc),
                     consentement_version=VERSION_CONSENTEMENT, consentement_langue="pt", statut=statut)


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
        ouverte = JobOffer(company=entreprise, titre="Contabilista", description="D", langue="pt", devise="AOA",
                           lieu="Luanda", type_contrat="cdi", temps_travail="plein", date_limite=date(2099, 1, 6))
        ancienne = JobOffer(company=entreprise, titre="Jurista", description="D", langue="pt", devise="AOA")
        fermee = JobOffer(company=entreprise, titre="Estagiario", description="D", langue="pt", devise="AOA",
                          statut="fermee", lieu="Benguela", type_contrat="stage", temps_travail="partiel")
        # L'autre entreprise a beaucoup de candidatures « reçues » : elles ne doivent
        # jamais compter chez Kianda.
        offre_autre = JobOffer(company=autre, titre="Outra oferta", description="D", langue="pt", devise="AOA")
        db.session.add_all([entreprise, autre, admin, rh, rh_autre, ouverte, ancienne, fermee, offre_autre])
        for numero, statut in enumerate(["recu", "recu", "preselectionne", "refuse"]):
            db.session.add(candidat(ouverte, numero, statut))
        db.session.add(candidat(fermee, 10, "retenu"))
        for numero in range(20, 27):
            db.session.add(candidat(offre_autre, numero, "recu"))
        db.session.commit()
        return {"ouverte": ouverte.id, "ancienne": ancienne.id, "fermee": fermee.id, "autre": offre_autre.id,
                "entreprise": entreprise.id, "rh": rh.id, "rh_autre": rh_autre.id}


def jeton(client, adresse):
    html = client.get(adresse).get_data(as_text=True)
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html).group(1)


def se_connecter(client, email=RH, lang="pt"):
    adresse = f"/{lang}/espace/connexion"
    client.post(adresse, data={"email": email, "mot_de_passe": MOT_DE_PASSE, "csrf_token": jeton(client, adresse)})


def liste(client, lang="pt", requete=""):
    return client.get(f"/{lang}/espace/offres{requete}").get_data(as_text=True)


def ligne(html, id_offre):
    """La ligne du tableau de l'offre donnée."""
    debut = re.search(rf'href="/[a-z]{{2}}/espace/offres/{id_offre}"', html).start()
    debut = html.rindex("<tr>", 0, debut)
    return html[debut:html.index("</tr>", debut)]


def nombres(html, id_offre):
    cellule = ligne(html, id_offre)
    total = re.search(r'<a class="offres-nombre" href="[^"]+"><strong>(\d+)</strong>', cellule).group(1)
    a_examiner = re.search(r'class="offres-nombre__examiner">([^<]+)<', cellule)
    return int(total), a_examiner.group(1) if a_examiner else None


@pytest.mark.parametrize("lang", LANGUES)
def test_colonnes_et_nombres(client, donnees, lang):
    se_connecter(client, lang=lang)
    html = liste(client, lang)
    for cle in ("offres_col_title", "offres_col_status", "offres_col_candidates", "offres_place_label",
                "offres_contract_label", "offres_deadline_label", "offres_col_created"):
        assert f'<th scope="col">{texte(cle, lang)}</th>' in html
    assert nombres(html, donnees["ouverte"]) == (4, texte("offres_to_review", lang).replace("{n}", "2"))
    assert nombres(html, donnees["fermee"]) == (1, None)  # rien à examiner : pas de mention
    assert nombres(html, donnees["ancienne"]) == (0, None)
    ouverte = ligne(html, donnees["ouverte"])
    assert "Luanda" in ouverte and texte("offres_contract_cdi", lang) in ouverte
    assert '<time datetime="2099-01-06">' in ouverte
    assert f'href="/{lang}/espace/offres/{donnees["ouverte"]}/candidats"' in ouverte
    # Offre d'avant le point 4 de la finalisation : « Non précisé », date limite « Aucune ».
    ancienne = ligne(html, donnees["ancienne"])
    assert ancienne.count(texte("offres_not_specified", lang)) == 2
    assert texte("offres_deadline_none", lang) in ancienne


def test_une_autre_entreprise_ne_change_jamais_les_nombres(client, donnees):
    """Les 7 candidatures « reçues » de l'autre entreprise ne comptent jamais chez Kianda,
    et inversement : chacune ne voit que ses offres et ses nombres."""
    se_connecter(client)
    html = liste(client)
    assert nombres(html, donnees["ouverte"]) == (4, texte("offres_to_review").replace("{n}", "2"))
    assert "Outra oferta" not in html and f'/espace/offres/{donnees["autre"]}' not in html
    client.post("/pt/espace/deconnexion", data={"csrf_token": jeton(client, "/pt/espace/offres")})
    se_connecter(client, RH_AUTRE)
    html = liste(client)
    assert nombres(html, donnees["autre"]) == (7, texte("offres_to_review").replace("{n}", "7"))
    assert "Contabilista" not in html


@pytest.mark.parametrize("compte", ["rh", "rh_autre"])
def test_nombres_comptes_sur_le_filtre_d_entreprise(app, donnees, compte):
    """_nombres_de_candidatures() ne renvoie que les offres de l'entreprise courante."""
    with app.test_request_context("/pt/espace/offres"):
        login_user(db.session.get(User, donnees[compte]))
        resultat = _nombres_de_candidatures()
    if compte == "rh":
        assert resultat == {donnees["ouverte"]: (4, 2), donnees["fermee"]: (1, 0)}
    else:
        assert resultat == {donnees["autre"]: (7, 7)}


def test_nombres_en_acces_consultant(client, donnees):
    """Un administrateur qui travaille pour Kianda voit les nombres de Kianda seulement."""
    se_connecter(client, ADMIN)
    client.post(f"/pt/espace/admin/consultant/{donnees['entreprise']}",
                data={"csrf_token": jeton(client, "/pt/espace/admin/consultant")})
    html = liste(client)
    assert nombres(html, donnees["ouverte"]) == (4, texte("offres_to_review").replace("{n}", "2"))
    assert "Outra oferta" not in html


@pytest.mark.parametrize("lang", LANGUES)
def test_filtre_toutes_ouvertes_fermees(client, donnees, lang):
    se_connecter(client, lang=lang)
    nav = liste(client, lang)
    nav = nav[nav.index('class="filtres-offres"') - 120:]
    nav = nav[nav.index("<nav"):nav.index("</nav>")]
    assert f'aria-label="{texte("offres_filter_label", lang)}"' in nav
    for cle in ("offres_filter_all", "offres_filter_open", "offres_filter_closed"):
        assert texte(cle, lang) in nav
    assert re.search(rf'aria-current="page" class="filtres-offres__lien" href="/{lang}/espace/offres">', nav)

    ouvertes = liste(client, lang, "?filtre=ouvertes")
    assert "Contabilista" in ouvertes and "Jurista" in ouvertes and "Estagiario" not in ouvertes
    assert re.search(r'aria-current="page" class="filtres-offres__lien" href="[^"]*filtre=ouvertes"', ouvertes)
    fermees = liste(client, lang, "?filtre=fermees")
    assert "Estagiario" in fermees and "Contabilista" not in fermees


@pytest.mark.parametrize("valeur", ["inconnu", "OUVERTES", "<script>x</script>", "fermees\"onmouseover"])
def test_filtre_inconnu_ou_piege(client, donnees, valeur):
    se_connecter(client)
    reponse = client.get("/pt/espace/offres", query_string={"filtre": valeur})
    assert reponse.status_code == 200
    html = reponse.get_data(as_text=True)
    assert "Contabilista" in html and "Estagiario" in html  # « Toutes »
    assert "<script>x" not in html and '"onmouseover' not in html


def test_filtre_sans_resultat(app, client, donnees):
    with app.app_context():
        db.session.get(JobOffer, donnees["fermee"]).statut = "ouverte"
        db.session.commit()
    se_connecter(client)
    html = liste(client, requete="?filtre=fermees")
    assert texte("offres_none_filtered") in html
    assert 'class="filtres-offres"' in html  # on peut revenir à « Toutes »
