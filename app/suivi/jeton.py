"""Jeton secret du lien de suivi d'une candidature (étape 9 de la v3).

Le jeton (secrets.token_urlsafe(32) : 256 bits, impossible à deviner) n'est
montré qu'au candidat (page « merci » et e-mail de confirmation). La base ne
garde que son empreinte SHA-256 : même avec une copie de la base, on ne peut
pas reconstruire les liens.
"""

import hashlib
import secrets

LONGUEUR_MAX_JETON_SUIVI = 100


def nouveau_jeton_suivi():
    """Renvoie (jeton, empreinte)."""
    jeton = secrets.token_urlsafe(32)
    return jeton, empreinte_jeton(jeton)


def empreinte_jeton(jeton):
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()
