"""Point d'entrée du site en ligne (production).

Le serveur WSGI choisi avec l'hébergeur (par exemple gunicorn) charge l'objet
« app » de ce fichier : « gunicorn wsgi:app ».

Ce fichier ne lit pas .env : les variables (SECRET_KEY, HOTES_AUTORISES,
RATELIMIT_STORAGE_URI, NOMBRE_DE_PROXYS, DATABASE_URL, ANTHROPIC_API_KEY…)
se définissent dans l'environnement du serveur, chez l'hébergeur.
Sans les variables obligatoires, l'application refuse de démarrer.
"""

from app import create_app
from app.config import ProductionConfig

app = create_app(ProductionConfig)
