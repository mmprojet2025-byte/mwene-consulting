"""Fuseaux horaires : les dates sont enregistrées en UTC, et affichées (ou saisies)
dans le fuseau de l'entreprise (Company.fuseau_horaire, ex. « Africa/Luanda »).

On utilise le module standard zoneinfo (et le paquet tzdata, qui fournit la base
des fuseaux quand le système n'en a pas). Un nom de fuseau n'est accepté que s'il
fait partie de la liste officielle (available_timezones) : il n'est jamais utilisé
comme chemin de fichier.
"""

from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

FUSEAU_PAR_DEFAUT = "UTC"


@lru_cache(maxsize=1)
def fuseaux_disponibles():
    """Liste triée des noms de fuseaux connus (IANA), lue une seule fois."""
    return tuple(sorted(available_timezones()))


def fuseau_valide(nom):
    return isinstance(nom, str) and nom in fuseaux_disponibles()


# Régions de la liste déroulante des fuseaux (page Pays), dans cet ordre. Le nom de
# chaque région est traduit (pays_timezone_region_<région en minuscules>).
REGIONS_FUSEAUX = ("Africa", "America", "Antarctica", "Arctic", "Asia", "Atlantic",
                   "Australia", "Europe", "Indian", "Pacific")


def fuseaux_par_region(fuseau_actuel=None):
    """Liste de (région, [fuseaux]) pour une liste déroulante, puis ("other", …) avec
    UTC. Les anciens noms (« US/Eastern »…) ne sont pas proposés, sauf le fuseau
    actuel s'il en est un : il reste choisi et n'est jamais perdu en enregistrant.
    Seul l'affichage change : la validation reste fuseau_valide()."""
    groupes = {region: [] for region in REGIONS_FUSEAUX}
    for nom in fuseaux_disponibles():
        region = nom.split("/", 1)[0]
        if region in groupes and "/" in nom:
            groupes[region].append(nom)
    autres = ["UTC"]
    if fuseau_valide(fuseau_actuel) and fuseau_actuel != "UTC" and not any(
        fuseau_actuel in liste for liste in groupes.values()
    ):
        autres.append(fuseau_actuel)
    return [(region.lower(), groupes[region]) for region in REGIONS_FUSEAUX] + [("other", autres)]


def en_utc(moment):
    """Une date de la base (sans fuseau, en UTC) devient une date « avec fuseau » UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def heure_locale(moment, fuseau):
    """La même date, exprimée dans le fuseau donné (UTC si le fuseau est inconnu)."""
    if moment is None:
        return None
    zone = ZoneInfo(fuseau if fuseau_valide(fuseau) else FUSEAU_PAR_DEFAUT)
    return en_utc(moment).astimezone(zone)


class HeureInvalide(ValueError):
    """Heure locale impossible (« cle » : clé de traduction du message)."""

    def __init__(self, cle):
        super().__init__(cle)
        self.cle = cle


def locale_vers_utc(moment_local, fuseau):
    """Convertit une date et heure saisies dans le fuseau de l'entreprise en UTC.

    Refuse une heure qui n'existe pas (sautée au passage à l'heure d'été) ou qui
    existe deux fois (au retour à l'heure d'hiver) : on ne devine jamais.
    Renvoie une date « avec fuseau » en UTC.
    """
    zone = ZoneInfo(fuseau if fuseau_valide(fuseau) else FUSEAU_PAR_DEFAUT)
    naif = moment_local.replace(tzinfo=None)
    premier = naif.replace(tzinfo=zone, fold=0)
    second = naif.replace(tzinfo=zone, fold=1)
    if premier.utcoffset() != second.utcoffset():
        # Heure ambiguë (existe deux fois) ou inexistante (sautée).
        aller_retour = premier.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
        if aller_retour != naif:
            raise HeureInvalide("fuseau_error_nonexistent_time")
        raise HeureInvalide("fuseau_error_ambiguous_time")
    aller_retour = premier.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
    if aller_retour != naif:
        raise HeureInvalide("fuseau_error_nonexistent_time")
    return premier.astimezone(timezone.utc)


def maintenant_utc():
    return datetime.now(timezone.utc)


def nom_lisible_du_fuseau(fuseau, langue):
    """« heure de Luanda », « hora de Lisboa », « Brussels time » : nom d'un fuseau
    dans une langue donnée (pages de l'Espace, e-mails et courriers).

    La ville vient de la clé fuseau_ville_<fuseau> si elle existe (Bruxelles,
    Lisbonne…), sinon du nom IANA (Africa/Luanda -> Luanda). UTC reste « UTC ».
    """
    from app.i18n import LANGUE_PAR_DEFAUT, TRADUCTIONS, t

    if not fuseau or fuseau == "UTC":
        return "UTC"
    cle = "fuseau_ville_" + fuseau.lower().replace("/", "_").replace("-", "_")
    if cle in TRADUCTIONS[LANGUE_PAR_DEFAUT]:
        ville = t(cle, langue)
    else:
        ville = fuseau.rsplit("/", 1)[-1].replace("_", " ")
    # Une seule clé à remplacer, et la ville ne vient jamais d'une saisie.
    return t("fuseau_heure_de", langue).replace("{ville}", ville)


def parties_de_date(jour, langue):
    """Jour et mois traduits d'une date (ou date et heure) déjà locale : clés date_*,
    noms séparés par « | »."""
    from app.i18n import t

    def nom(cle, index):
        return t(cle, langue).split("|")[index]

    return {
        "jour": nom("date_jours", jour.weekday()),
        "jour_court": nom("date_jours_courts", jour.weekday()),
        "numero": jour.day,
        "mois": nom("date_mois", jour.month - 1),
        "mois_court": nom("date_mois_courts", jour.month - 1),
        "annee": jour.year,
    }


def date_en_toutes_lettres(jour, langue, cle_format="date_format_long", avec_annee=True):
    """« mardi 15 décembre 2026 », « terça-feira, 15 de dezembro de 2026 »… dans la
    langue donnée, avec les mêmes clés que les pages de l'Espace (date_format_*).
    « jour » est déjà dans le bon fuseau (heure_locale()). avec_annee=True ajoute
    l'année (clé <cle_format>_annee) : toujours dans un e-mail ou un courrier, qu'on
    relit plus tard. Une seule passe (remplir_modele)."""
    from app.i18n import t
    from app.notifications import remplir_modele

    if avec_annee:
        cle_format += "_annee"
    return remplir_modele(t(cle_format, langue), parties_de_date(jour, langue))
