"""Contrôle et stockage des CV envoyés par les candidats.

Un CV est une donnée personnelle, et un fichier envoyé par un inconnu peut être
dangereux. Les règles :

1. Seul un vrai PDF est accepté : le nom doit finir par .pdf ET le contenu doit
   commencer par « %PDF- » (la « signature » de tout fichier PDF). Le type annoncé
   par le navigateur (Content-Type) est ignoré : n'importe qui peut le falsifier.
2. 5 Mo maximum. On ne lit jamais plus de TAILLE_MAX_CV + 1 octets : un fichier
   plus gros est refusé sans être chargé en entier en mémoire.
3. Le fichier est enregistré sous un nom aléatoire choisi par le serveur, dans
   DOSSIER_CV (instance/uploads/ par défaut), JAMAIS dans static/ : il n'a donc
   aucune adresse publique. Le nom choisi par le candidat n'est jamais utilisé
   (il pourrait contenir « ../ » pour écrire en dehors du dossier).
4. Le fichier est lisible seulement par le compte qui fait tourner l'application
   (droits 600), et n'écrase jamais un fichier existant.
"""

import os
import re
import secrets

from flask import current_app

TAILLE_MAX_CV = 5 * 1024 * 1024  # 5 Mo
TAILLE_MAX_CV_MO = TAILLE_MAX_CV // (1024 * 1024)
SIGNATURE_PDF = b"%PDF-"

# Seule forme acceptée pour un nom de fichier de CV : 32 caractères hexadécimaux + .pdf.
MOTIF_NOM_CV = re.compile(r"[0-9a-f]{32}\.pdf")


def lire_cv(fichier):
    """Vérifie le fichier envoyé (objet FileStorage de Flask, ou None).

    Renvoie (contenu en octets, None) s'il est acceptable,
    sinon (None, clé de traduction de l'erreur).
    """
    if fichier is None or not fichier.filename:
        return None, "candidature_error_cv_missing"
    if not fichier.filename.lower().endswith(".pdf"):
        return None, "candidature_error_cv_type"

    contenu = fichier.read(TAILLE_MAX_CV + 1)
    if len(contenu) > TAILLE_MAX_CV:
        return None, "candidature_error_cv_size"
    # Un fichier vide, une image renommée en .pdf, un programme… ne commencent pas par %PDF-.
    if not contenu.startswith(SIGNATURE_PDF):
        return None, "candidature_error_cv_type"
    return contenu, None


def chemin_cv(nom):
    """Chemin complet d'un CV à partir de son nom.

    Refuse tout nom qui n'a pas exactement la forme produite par enregistrer_cv() :
    impossible de viser un autre fichier avec « ../ » ou un chemin absolu.
    """
    if not MOTIF_NOM_CV.fullmatch(nom or ""):
        raise ValueError("Nom de fichier de CV invalide.")
    return os.path.join(current_app.config["DOSSIER_CV"], nom)


def enregistrer_cv(contenu):
    """Écrit le CV sous un nouveau nom aléatoire et renvoie ce nom."""
    dossier = current_app.config["DOSSIER_CV"]
    # 700 : dossier accessible seulement au compte qui fait tourner l'application.
    os.makedirs(dossier, mode=0o700, exist_ok=True)

    # 16 octets aléatoires = 32 caractères : impossible à deviner.
    nom = secrets.token_hex(16) + ".pdf"
    # O_EXCL : erreur si le fichier existe déjà (jamais d'écrasement).
    # 0o600 : lisible et modifiable seulement par ce même compte.
    descripteur = os.open(chemin_cv(nom), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descripteur, "wb") as sortie:
        sortie.write(contenu)
    return nom


def supprimer_cv(nom):
    """Supprime le fichier d'un CV (sans erreur s'il n'existe déjà plus)."""
    try:
        os.remove(chemin_cv(nom))
    except FileNotFoundError:
        pass
