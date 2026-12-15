"""Modèles de la base de données.

Un modèle est une classe Python qui correspond à une table :
chaque attribut est une colonne, chaque objet est une ligne.
"""

import re
import secrets
import sqlite3
from datetime import date, datetime, timezone

from flask import current_app, has_app_context
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, Text, event, true
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from werkzeug.security import check_password_hash, generate_password_hash

from app.fuseaux import FUSEAU_PAR_DEFAUT, fuseau_valide
from app.i18n import LANGUES, t

# Durée de conservation des candidatures : de 1 mois à 10 ans (bornes techniques
# contre les fautes de frappe, pas une recommandation : la durée est fixée par Mwene).
DUREE_CONSERVATION_MIN = 1
DUREE_CONSERVATION_MAX = 120

# Lien entre Flask et la base. Il est relié à l'application dans create_app().
db = SQLAlchemy()

# Longueur minimale d'un mot de passe.
LONGUEUR_MIN_MOT_DE_PASSE = 12

# Forme d'une adresse e-mail : quelque chose@domaine.extension (comptes et candidats).
MOTIF_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
LONGUEUR_MAX_EMAIL = 254


@event.listens_for(Engine, "connect")
def _activer_cles_etrangeres(connexion, _infos):
    """SQLite ne vérifie pas les clés étrangères par défaut : on l'active.

    Sans cela, on pourrait rattacher un utilisateur à une entreprise
    qui n'existe pas.
    """
    if isinstance(connexion, sqlite3.Connection):
        curseur = connexion.cursor()
        curseur.execute("PRAGMA foreign_keys=ON")
        curseur.close()


class Country(db.Model):
    """Un pays où l'application est utilisée.

    Ajouter un pays = ajouter une ligne dans cette table (aucun code à modifier)
    + son nom dans les 3 fichiers de traduction (clé « country_<code> »).
    """

    __tablename__ = "countries"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Code ISO 3166-1 alpha-2 : 2 lettres majuscules (AO = Angola).
    code: Mapped[str] = mapped_column(String(2), unique=True)
    # Langue proposée par défaut dans ce pays : une des langues du site.
    langue_par_defaut: Mapped[str] = mapped_column(String(2))
    # Code ISO 4217 de la devise : 3 lettres majuscules (AOA = kwanza).
    devise: Mapped[str] = mapped_column(String(3))
    # Fuseau horaire proposé aux nouvelles entreprises de ce pays (nom IANA).
    fuseau_par_defaut: Mapped[str] = mapped_column(String(64), default=FUSEAU_PAR_DEFAUT, server_default=FUSEAU_PAR_DEFAUT)
    # Durée de conservation des candidatures (CV compris), en mois. Vide = pas encore
    # fixée : le texte de consentement garde la mention provisoire, et la commande
    # « purger-cv » ne supprime rien dans ce pays. Jamais inventée : fixée par Mwene.
    duree_conservation_mois: Mapped[int | None] = mapped_column()

    @validates("fuseau_par_defaut")
    def _verifier_fuseau(self, cle, valeur):
        if not fuseau_valide(valeur):
            raise ValueError(f"Fuseau horaire inconnu : {valeur!r}")
        return valeur

    @validates("duree_conservation_mois")
    def _verifier_duree(self, cle, valeur):
        if valeur is not None and not (DUREE_CONSERVATION_MIN <= valeur <= DUREE_CONSERVATION_MAX):
            raise ValueError(f"Durée de conservation invalide : {valeur!r}")
        return valeur

    @validates("code")
    def _verifier_code(self, cle, valeur):
        if not re.fullmatch(r"[A-Z]{2}", valeur or ""):
            raise ValueError(f"Code pays invalide : {valeur!r} (2 lettres majuscules, ex. AO)")
        return valeur

    @validates("langue_par_defaut")
    def _verifier_langue(self, cle, valeur):
        if valeur not in LANGUES:
            raise ValueError(f"Langue invalide : {valeur!r} (attendu : {', '.join(LANGUES)})")
        return valeur

    @validates("devise")
    def _verifier_devise(self, cle, valeur):
        if not re.fullmatch(r"[A-Z]{3}", valeur or ""):
            raise ValueError(f"Devise invalide : {valeur!r} (3 lettres majuscules, ex. AOA)")
        return valeur

    @property
    def cle_traduction(self):
        """Clé du nom du pays dans translations/*.json : AO -> « country_ao »."""
        return f"country_{self.code.lower()}"

    def nom(self, langue):
        """Nom du pays dans la langue demandée, lu dans les traductions."""
        return t(self.cle_traduction, langue)

    @property
    def nom_traduit(self):
        """Vrai si le nom du pays existe dans les traductions (sinon t() renvoie la clé)."""
        return t(self.cle_traduction, "pt") != self.cle_traduction

    def __repr__(self):
        return f"<Country {self.code}>"


class Company(db.Model):
    """Une entreprise cliente de Mwene, rattachée à un pays."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(200))
    country_id: Mapped[int] = mapped_column(ForeignKey("countries.id"))
    # Désactivée : ses comptes ne peuvent plus se connecter, et la page publique
    # de ses offres répond 404. Rien n'est effacé : on peut la réactiver.
    active: Mapped[bool] = mapped_column(default=True, server_default=true())
    # Fuseau horaire de l'entreprise (nom IANA, ex. « Africa/Luanda ») : les dates
    # sont affichées et saisies dans ce fuseau, et enregistrées en UTC.
    fuseau_horaire: Mapped[str] = mapped_column(String(64), default=FUSEAU_PAR_DEFAUT, server_default=FUSEAU_PAR_DEFAUT)

    country: Mapped[Country] = relationship()
    users: Mapped[list["User"]] = relationship(back_populates="company")
    offres: Mapped[list["JobOffer"]] = relationship(back_populates="company")

    @validates("fuseau_horaire")
    def _verifier_fuseau(self, cle, valeur):
        if not fuseau_valide(valeur):
            raise ValueError(f"Fuseau horaire inconnu : {valeur!r}")
        return valeur

    @validates("nom")
    def _verifier_nom(self, cle, valeur):
        valeur = (valeur or "").strip()
        if not valeur:
            raise ValueError("Le nom de l'entreprise est obligatoire.")
        return valeur

    def __repr__(self):
        return f"<Company {self.id} {self.nom!r}>"


METHODE_HACHAGE_PAR_DEFAUT = "scrypt"


def methode_hachage():
    """Méthode de hachage des mots de passe : celle de la configuration (scrypt,
    sauf dans TestConfig), ou scrypt hors de toute application."""
    if has_app_context():
        return current_app.config.get("METHODE_HACHAGE_MOT_DE_PASSE", METHODE_HACHAGE_PAR_DEFAUT)
    return METHODE_HACHAGE_PAR_DEFAUT


class User(UserMixin, db.Model):
    """Un compte : un administrateur Mwene, ou une personne d'une entreprise cliente.

    UserMixin ajoute ce qu'attend Flask-Login (is_authenticated, get_id()…).
    """

    __tablename__ = "users"
    __table_args__ = (
        # Un compte qui n'est pas administrateur appartient forcément à une
        # entreprise : pas de compte client « flottant », sans entreprise.
        CheckConstraint(
            "is_admin = 1 OR company_id IS NOT NULL",
            name="compte_client_avec_entreprise",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Toujours enregistré en minuscules (voir _normaliser_email).
    email: Mapped[str] = mapped_column(String(LONGUEUR_MAX_EMAIL), unique=True)
    # Empreinte du mot de passe (scrypt, via werkzeug). Jamais le mot de passe lui-même.
    password_hash: Mapped[str] = mapped_column(String(255))
    # Vide pour un administrateur Mwene, qui n'appartient à aucune entreprise cliente.
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    is_admin: Mapped[bool] = mapped_column(default=False)
    # Augmentée à chaque changement de mot de passe : le cookie de session contient
    # « <id>-<version> » (voir get_id), donc toutes les sessions ouvertes avant le
    # changement ne sont plus reconnues (déconnectées).
    version_session: Mapped[int] = mapped_column(default=0, server_default="0")
    # Désactivé : ne peut plus se connecter ni réinitialiser son mot de passe.
    actif: Mapped[bool] = mapped_column(default=True, server_default=true())
    # Langue des e-mails envoyés à ce compte (une des LANGUES), choisie dans
    # « Mon compte ». Vide : langue du pays de l'entreprise (voir langue_emails).
    langue: Mapped[str | None] = mapped_column(String(2))

    company: Mapped[Company | None] = relationship(back_populates="users")

    @property
    def langue_emails(self):
        """Langue choisie, sinon celle du pays de l'entreprise, sinon le portugais."""
        if self.langue in LANGUES:
            return self.langue
        if self.company is not None and self.company.country is not None:
            return self.company.country.langue_par_defaut
        return LANGUES[0]

    @validates("langue")
    def _verifier_langue(self, cle, valeur):
        if valeur is not None and valeur not in LANGUES:
            raise ValueError(f"Langue inconnue : {valeur!r}")
        return valeur

    @property
    def is_active(self):
        """Lu par Flask-Login : un compte désactivé, ou d'une entreprise désactivée,
        ne peut pas se connecter (et sa session n'est plus reconnue)."""
        if not self.actif:
            return False
        return self.company is None or self.company.active

    def couper_les_sessions(self):
        """Toutes les sessions ouvertes de ce compte ne sont plus reconnues."""
        self.version_session = (self.version_session or 0) + 1

    def get_id(self):
        """Identifiant rangé dans le cookie de session par Flask-Login."""
        return f"{self.id}-{self.version_session}"

    def changer_mot_de_passe(self, mot_de_passe):
        """Nouveau mot de passe + déconnexion de toutes les autres sessions."""
        self.set_password(mot_de_passe)
        self.couper_les_sessions()

    @validates("email")
    def _normaliser_email(self, cle, valeur):
        """« Ana@Exemple.com » et « ana@exemple.com » sont le même compte."""
        valeur = (valeur or "").strip().lower()
        if not MOTIF_EMAIL.fullmatch(valeur):
            raise ValueError(f"Adresse e-mail invalide : {valeur!r}")
        return valeur

    def set_password(self, mot_de_passe):
        """Enregistre l'empreinte du mot de passe (le mot de passe n'est pas gardé).

        Le hachage est à sens unique : on ne peut pas retrouver le mot de passe
        à partir de l'empreinte. Un « sel » aléatoire est ajouté : deux comptes
        avec le même mot de passe ont des empreintes différentes.
        """
        if len(mot_de_passe or "") < LONGUEUR_MIN_MOT_DE_PASSE:
            raise ValueError(
                f"Le mot de passe doit contenir au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères."
            )
        self.password_hash = generate_password_hash(mot_de_passe, method=methode_hachage())

    def check_password(self, mot_de_passe):
        """Vrai si « mot_de_passe » correspond à l'empreinte enregistrée."""
        if not self.password_hash or mot_de_passe is None:
            return False
        return check_password_hash(self.password_hash, mot_de_passe)

    def __repr__(self):
        # Volontairement sans l'empreinte : elle ne doit pas finir dans les logs.
        role = "admin" if self.is_admin else f"entreprise {self.company_id}"
        return f"<User {self.email} ({role})>"


OFFRE_OUVERTE = "ouverte"
OFFRE_FERMEE = "fermee"
STATUTS_OFFRE = (OFFRE_OUVERTE, OFFRE_FERMEE)

# Longueurs maximales des champs d'une offre (aussi vérifiées dans le formulaire).
LONGUEUR_MAX_TITRE = 200
LONGUEUR_MAX_DESCRIPTION = 20000
LONGUEUR_MAX_LIEU_OFFRE = 200

# Finalisation de la v3, point 4. Libellés : « offres_contract_<type> » et
# « offres_time_<temps> » (choix provisoires, à valider par la propriétaire).
TYPES_CONTRAT = ("cdi", "cdd", "stage", "alternance", "independant", "autre")
TEMPS_TRAVAIL = ("plein", "partiel")


def _nouvel_identifiant_public():
    """Identifiant aléatoire, impossible à deviner, pour l'adresse publique de l'offre.

    On n'utilise pas l'id numérique (1, 2, 3…) : on pourrait deviner
    les offres des autres entreprises en essayant les nombres un par un.
    """
    return secrets.token_urlsafe(16)


def _maintenant():
    return datetime.now(timezone.utc)


class JobOffer(db.Model):
    """Une offre d'emploi, qui appartient toujours à une seule entreprise.

    Pour lire ou modifier des offres depuis une page, passez toujours par
    _offres_de_mon_entreprise() (app/espace/routes.py) : elle filtre par
    l'entreprise du compte connecté.
    """

    __tablename__ = "job_offers"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    identifiant_public: Mapped[str] = mapped_column(
        String(32), unique=True, default=_nouvel_identifiant_public
    )
    titre: Mapped[str] = mapped_column(String(LONGUEUR_MAX_TITRE))
    description: Mapped[str] = mapped_column(Text)
    # Langue dans laquelle l'offre est rédigée : une des langues du site.
    langue: Mapped[str] = mapped_column(String(2))
    # Facultatif. Nombre entier, dans la devise ci-dessous.
    salaire: Mapped[int | None] = mapped_column()
    # Copiée du pays de l'entreprise à la création (ISO 4217, ex. AOA).
    devise: Mapped[str] = mapped_column(String(3))
    statut: Mapped[str] = mapped_column(String(10), default=OFFRE_OUVERTE)
    cree_le: Mapped[datetime] = mapped_column(default=_maintenant)
    # Point 4 de la finalisation. Vides pour les offres créées avant : le
    # formulaire les demande à la prochaine modification.
    lieu: Mapped[str | None] = mapped_column(String(LONGUEUR_MAX_LIEU_OFFRE))
    type_contrat: Mapped[str | None] = mapped_column(String(20))
    temps_travail: Mapped[str | None] = mapped_column(String(10))
    # Dernier jour (inclus) pour postuler, dans le fuseau de l'entreprise. Le
    # lendemain, l'offre est fermée automatiquement (app/offres.py).
    date_limite: Mapped[date | None] = mapped_column()

    company: Mapped[Company] = relationship(back_populates="offres")
    candidats: Mapped[list["Candidate"]] = relationship(back_populates="offre")

    @validates("titre", "description")
    def _verifier_texte(self, cle, valeur):
        valeur = (valeur or "").strip()
        if not valeur:
            raise ValueError(f"Le champ {cle} est obligatoire.")
        return valeur

    @validates("langue")
    def _verifier_langue(self, cle, valeur):
        if valeur not in LANGUES:
            raise ValueError(f"Langue invalide : {valeur!r} (attendu : {', '.join(LANGUES)})")
        return valeur

    @validates("salaire")
    def _verifier_salaire(self, cle, valeur):
        if valeur is not None and valeur <= 0:
            raise ValueError("Le salaire doit être un nombre positif.")
        return valeur

    @validates("devise")
    def _verifier_devise(self, cle, valeur):
        if not re.fullmatch(r"[A-Z]{3}", valeur or ""):
            raise ValueError(f"Devise invalide : {valeur!r} (3 lettres majuscules, ex. AOA)")
        return valeur

    @validates("type_contrat")
    def _verifier_type_contrat(self, cle, valeur):
        if valeur is not None and valeur not in TYPES_CONTRAT:
            raise ValueError(f"Type de contrat invalide : {valeur!r}")
        return valeur

    @validates("temps_travail")
    def _verifier_temps_travail(self, cle, valeur):
        if valeur is not None and valeur not in TEMPS_TRAVAIL:
            raise ValueError(f"Temps de travail invalide : {valeur!r}")
        return valeur

    @validates("statut")
    def _verifier_statut(self, cle, valeur):
        if valeur not in STATUTS_OFFRE:
            raise ValueError(f"Statut invalide : {valeur!r} (attendu : {', '.join(STATUTS_OFFRE)})")
        return valeur

    @property
    def est_ouverte(self):
        return self.statut == OFFRE_OUVERTE

    def __repr__(self):
        return f"<JobOffer {self.id} {self.titre!r} ({self.statut}, entreprise {self.company_id})>"


CANDIDAT_RECU = "recu"
# Ordre habituel : reçu -> présélectionné -> entretien -> retenu ou refusé.
# Chaque statut a son libellé dans les traductions : « candidats_status_<statut> ».
# C'est toujours une personne de l'entreprise qui choisit le statut.
STATUTS_CANDIDAT = (CANDIDAT_RECU, "preselectionne", "entretien", "retenu", "refuse")

LONGUEUR_MAX_NOM_CANDIDAT = 200

# Version du texte de consentement (clé « candidature_consent_text » des traductions).
# À augmenter à CHAQUE modification de ce texte : on saura ainsi quel texte
# chaque candidat a accepté.
# Version 2 (v3, étape 4) : la durée de conservation est celle du pays de l'entreprise
# ({duree} dans le texte), enregistrée avec le consentement.
VERSION_CONSENTEMENT = "2"


class Candidate(db.Model):
    """Une candidature envoyée depuis la page publique d'une offre.

    Données personnelles : le candidat appartient à une offre, donc à une seule
    entreprise. Le CV n'est pas dans la base : seul le nom aléatoire du fichier
    (dans DOSSIER_CV, voir app/cv.py) y est gardé.

    Pour lire ou modifier des candidats depuis une page, passez toujours par
    _candidats_de_mon_entreprise() (app/espace/routes.py).
    """

    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_offer_id: Mapped[int] = mapped_column(ForeignKey("job_offers.id"))
    nom: Mapped[str] = mapped_column(String(LONGUEUR_MAX_NOM_CANDIDAT))
    email: Mapped[str] = mapped_column(String(LONGUEUR_MAX_EMAIL))
    # Nom aléatoire donné par le serveur (ex. 3f9a…c1.pdf), jamais celui du candidat.
    cv_fichier: Mapped[str] = mapped_column(String(40), unique=True)
    # Suivi par le candidat (étape 9 de la v3) : empreinte SHA-256 du jeton secret
    # de son lien /<lang>/suivi/<jeton>. Le jeton lui-même n'est jamais enregistré.
    # Vide pour les candidatures envoyées avant la v3.
    suivi_empreinte: Mapped[str | None] = mapped_column(String(64), unique=True)
    statut: Mapped[str] = mapped_column(String(20), default=CANDIDAT_RECU)
    # Preuve du consentement : quand, quelle version du texte, dans quelle langue.
    # Pas de valeur par défaut : la route doit les remplir elle-même.
    consentement_le: Mapped[datetime] = mapped_column()
    consentement_version: Mapped[str] = mapped_column(String(20))
    consentement_langue: Mapped[str] = mapped_column(String(2))
    # Durée de conservation (en mois) annoncée dans le texte accepté ; vide si
    # elle n'était pas encore fixée (le texte contenait alors la mention provisoire).
    consentement_conservation_mois: Mapped[int | None] = mapped_column()
    cree_le: Mapped[datetime] = mapped_column(default=_maintenant)
    # Date (UTC) de la dernière action sur la candidature (statut changé, entretien
    # planifié ou annulé, courrier envoyé), mise à jour par noter_action(). La durée
    # de conservation court à partir de cette date, sinon de cree_le (finalisation,
    # point 8). Vide pour les candidatures sans action depuis la migration 0011.
    derniere_action_le: Mapped[datetime | None] = mapped_column()

    offre: Mapped[JobOffer] = relationship(back_populates="candidats")
    # Dernière analyse du CV (étape 14). cascade : supprimer le candidat supprime
    # aussi son analyse (elle contient des données personnelles tirées du CV).
    analyse: Mapped["CvAnalysis | None"] = relationship(
        back_populates="candidat", cascade="all, delete-orphan"
    )
    # Entretiens planifiés (étape 7 de la v3), supprimés avec le candidat.
    entretiens: Mapped[list["Interview"]] = relationship(
        back_populates="candidat", cascade="all, delete-orphan", order_by="Interview.debut"
    )
    # Courriers envoyés (étape 8) : seulement le type, la langue et la date.
    courriers: Mapped[list["SentLetter"]] = relationship(
        back_populates="candidat", cascade="all, delete-orphan", order_by="SentLetter.envoye_le"
    )

    @validates("nom")
    def _verifier_nom(self, cle, valeur):
        valeur = (valeur or "").strip()
        if not valeur:
            raise ValueError("Le nom du candidat est obligatoire.")
        return valeur

    @validates("email")
    def _verifier_email(self, cle, valeur):
        valeur = (valeur or "").strip().lower()
        if not MOTIF_EMAIL.fullmatch(valeur):
            raise ValueError(f"Adresse e-mail invalide : {valeur!r}")
        return valeur

    @validates("statut")
    def _verifier_statut(self, cle, valeur):
        if valeur not in STATUTS_CANDIDAT:
            raise ValueError(f"Statut invalide : {valeur!r}")
        return valeur

    @validates("consentement_version")
    def _verifier_version(self, cle, valeur):
        if not valeur:
            raise ValueError("La version du texte de consentement est obligatoire.")
        return valeur

    @validates("consentement_langue")
    def _verifier_langue(self, cle, valeur):
        if valeur not in LANGUES:
            raise ValueError(f"Langue invalide : {valeur!r}")
        return valeur

    def __repr__(self):
        # Ni nom ni e-mail : ce sont des données personnelles, elles n'ont rien à faire dans les logs.
        return f"<Candidate {self.id} (offre {self.job_offer_id}, {self.statut})>"


MODES_ANALYSE = ("ia", "demo")


class CvAnalysis(db.Model):
    """Analyse du CV d'un candidat : un résumé, les points qui correspondent à l'offre
    et les points qui manquent. Une seule par candidat (la dernière).

    C'est une AIDE à la lecture : elle ne contient ni note, ni classement, ni
    décision, et ne modifie jamais le statut du candidat.
    """

    __tablename__ = "cv_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), unique=True)
    resume: Mapped[str] = mapped_column(Text)
    # Listes de phrases courtes, enregistrées en JSON.
    points_correspondants: Mapped[list] = mapped_column(JSON)
    points_manquants: Mapped[list] = mapped_column(JSON)
    # "ia" (résumé par l'IA) ou "demo" (mode démo, sans IA) : toujours affiché.
    mode: Mapped[str] = mapped_column(String(10))
    # Langue de l'analyse (celle de l'offre).
    langue: Mapped[str] = mapped_column(String(2))
    genere_le: Mapped[datetime] = mapped_column(default=_maintenant)

    candidat: Mapped[Candidate] = relationship(back_populates="analyse")

    @validates("mode")
    def _verifier_mode(self, cle, valeur):
        if valeur not in MODES_ANALYSE:
            raise ValueError(f"Mode d'analyse invalide : {valeur!r}")
        return valeur

    @validates("langue")
    def _verifier_langue(self, cle, valeur):
        if valeur not in LANGUES:
            raise ValueError(f"Langue invalide : {valeur!r}")
        return valeur

    def __repr__(self):
        # Pas de contenu : il vient du CV (données personnelles).
        return f"<CvAnalysis candidat {self.candidate_id} ({self.mode})>"


# Pays visés, ajoutés par « flask init-db », sans durée de conservation (à fixer
# par la propriétaire, docs/QUESTIONS-v3.md). Le nom de chaque pays est dans les
# traductions (country_<code>).
PAYS_INITIAUX = [
    {"code": "AO", "langue_par_defaut": "pt", "devise": "AOA", "fuseau_par_defaut": "Africa/Luanda"},
    {"code": "FR", "langue_par_defaut": "fr", "devise": "EUR", "fuseau_par_defaut": "Europe/Paris"},
    {"code": "BE", "langue_par_defaut": "fr", "devise": "EUR", "fuseau_par_defaut": "Europe/Brussels"},
    {"code": "PT", "langue_par_defaut": "pt", "devise": "EUR", "fuseau_par_defaut": "Europe/Lisbon"},
]


def ajouter_pays_initiaux():
    """Ajoute les pays de PAYS_INITIAUX qui ne sont pas encore dans la base.

    On peut relancer cette fonction sans risque : un pays déjà présent
    n'est pas ajouté une deuxième fois. Renvoie la liste des codes ajoutés.
    """
    ajoutes = []
    for donnees in PAYS_INITIAUX:
        deja_la = db.session.execute(
            db.select(Country).filter_by(code=donnees["code"])
        ).scalar_one_or_none()
        if deja_la is None:
            db.session.add(Country(**donnees))
            ajoutes.append(donnees["code"])
    db.session.commit()
    return ajoutes


# --- Entretiens (étape 7 de la v3) -------------------------------------------------------

MODES_ENTRETIEN = ("sur_place", "visio", "telephone")
ENTRETIEN_PREVU = "prevu"
ENTRETIEN_ANNULE = "annule"
STATUTS_ENTRETIEN = (ENTRETIEN_PREVU, ENTRETIEN_ANNULE)
DUREE_ENTRETIEN_MIN = 15
DUREE_ENTRETIEN_MAX = 480
LONGUEUR_MAX_LIEU = 500


class Interview(db.Model):
    """Un entretien avec un candidat. « debut » est en UTC (sans fuseau, comme
    toutes les dates de la base) ; il est saisi et affiché dans le fuseau de
    l'entreprise. Planifier un entretien ne change jamais le statut du candidat."""

    __tablename__ = "interviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), index=True)
    debut: Mapped[datetime] = mapped_column()
    duree_minutes: Mapped[int] = mapped_column()
    mode: Mapped[str] = mapped_column(String(20))
    # Adresse, lien de visio ou consigne. Texte libre, toujours affiché échappé.
    lieu_ou_lien: Mapped[str] = mapped_column(String(LONGUEUR_MAX_LIEU), default="")
    statut: Mapped[str] = mapped_column(String(10), default=ENTRETIEN_PREVU)
    cree_le: Mapped[datetime] = mapped_column(default=_maintenant)

    candidat: Mapped[Candidate] = relationship(back_populates="entretiens")

    @property
    def est_prevu(self):
        return self.statut == ENTRETIEN_PREVU

    @property
    def lien_cliquable(self):
        """Seul un lien https:// devient cliquable (jamais javascript:, http:…)."""
        valeur = (self.lieu_ou_lien or "").strip()
        return valeur.lower().startswith("https://") and " " not in valeur

    @validates("mode")
    def _verifier_mode(self, cle, valeur):
        if valeur not in MODES_ENTRETIEN:
            raise ValueError(f"Mode d'entretien invalide : {valeur!r}")
        return valeur

    @validates("statut")
    def _verifier_statut(self, cle, valeur):
        if valeur not in STATUTS_ENTRETIEN:
            raise ValueError(f"Statut d'entretien invalide : {valeur!r}")
        return valeur

    @validates("duree_minutes")
    def _verifier_duree(self, cle, valeur):
        if not DUREE_ENTRETIEN_MIN <= valeur <= DUREE_ENTRETIEN_MAX:
            raise ValueError(f"Durée d'entretien invalide : {valeur!r}")
        return valeur

    def __repr__(self):
        return f"<Interview {self.id} (candidat {self.candidate_id}, {self.statut})>"


# --- Courriers envoyés (étape 8 de la v3) ---------------------------------------------------

TYPES_COURRIER = ("convocation", "refus")


class SentLetter(db.Model):
    """Trace d'un courrier envoyé à un candidat : son type, sa langue et sa date.
    Le texte n'est PAS gardé (il contient des données personnelles, et l'e-mail
    envoyé en reste la seule copie). Supprimé avec le candidat."""

    __tablename__ = "sent_letters"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    langue: Mapped[str] = mapped_column(String(2))
    envoye_le: Mapped[datetime] = mapped_column(default=_maintenant)

    candidat: Mapped[Candidate] = relationship(back_populates="courriers")

    @validates("type")
    def _verifier_type(self, cle, valeur):
        if valeur not in TYPES_COURRIER:
            raise ValueError(f"Type de courrier invalide : {valeur!r}")
        return valeur

    @validates("langue")
    def _verifier_langue(self, cle, valeur):
        if valeur not in LANGUES:
            raise ValueError(f"Langue invalide : {valeur!r}")
        return valeur

    def __repr__(self):
        return f"<SentLetter {self.id} (candidat {self.candidate_id}, {self.type})>"


# --- Historique des actions (finalisation de la v3, point 2) ---------------------------------

# Chaque action possible, avec les détails qu'elle accepte (None : aucun détail).
# Liste FERMÉE : un détail n'est jamais un texte saisi, seulement un de ces codes.
# Le libellé affiché vient des traductions : « historique_action_<action> ».
ACTIONS_HISTORIQUE = {
    "offre_creee": (None,),
    "offre_modifiee": (None,),
    "offre_fermee": (None,),
    "offre_rouverte": (None,),
    "offre_supprimee": (None,),
    # Point 4 : date limite dépassée (auteur : le système).
    "offre_fermee_auto": (None,),
    "candidature_recue": (None,),
    "statut_change": STATUTS_CANDIDAT,
    "cv_telecharge": (None,),
    "analyse_faite": MODES_ANALYSE,
    # Point 7 : le candidat a-t-il été prévenu par e-mail ? (None : avant ce choix)
    "entretien_planifie": (None, "avec_email", "sans_email"),
    "entretien_annule": (None,),
    "courrier_envoye": TYPES_COURRIER,
    "candidature_supprimee": (None,),
    "candidature_retiree": (None,),
    "candidature_purgee": (None,),
    # Accès consultant (point 3) : un administrateur Mwene commence ou arrête de
    # travailler pour l'entreprise. Ligne de l'entreprise, sans offre ni candidature.
    "consultant_debut": (None,),
    "consultant_fin": (None,),
}
# Actions qui font disparaître la candidature : l'entrée est gardée sans lien vers elle.
ACTIONS_SUPPRESSION = ("candidature_supprimee", "candidature_retiree", "candidature_purgee")


class ActionLog(db.Model):
    """Une ligne de l'historique : qui (le compte réel), quoi, quand, sur quelle
    offre ou candidature.

    AUCUNE donnée personnelle : ni nom, ni e-mail, ni texte. Seulement des
    identifiants et des codes d'une liste fermée (ACTIONS_HISTORIQUE).
    Quand une candidature ou une offre est supprimée, ses lignes restent, sans
    lien (ON DELETE SET NULL). Pour lire l'historique depuis une page, passez par
    _historique_de_mon_entreprise() (app/espace/routes.py) ; pour écrire, par
    noter_action() (app/historique.py).
    """

    __tablename__ = "historique_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    quand: Mapped[datetime] = mapped_column(default=_maintenant, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    # Le compte qui a agi. Vide : le candidat (candidature, retrait) ou le système (purge).
    compte_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    job_offer_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_offers.id", ondelete="SET NULL"), index=True
    )
    candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(String(20))

    entreprise: Mapped["Company"] = relationship()
    compte: Mapped["User | None"] = relationship()
    offre: Mapped["JobOffer | None"] = relationship()
    candidat: Mapped["Candidate | None"] = relationship()

    @validates("action")
    def _verifier_action(self, cle, valeur):
        if valeur not in ACTIONS_HISTORIQUE:
            raise ValueError(f"Action inconnue : {valeur!r}")
        return valeur

    @validates("detail")
    def _verifier_detail(self, cle, valeur):
        # L'action est toujours donnée avant le détail (voir noter_action()).
        if valeur not in ACTIONS_HISTORIQUE.get(self.action, ()):
            raise ValueError(f"Détail invalide pour {self.action!r} : {valeur!r}")
        return valeur

    def __repr__(self):
        return f"<ActionLog {self.id} {self.action} (entreprise {self.company_id})>"
