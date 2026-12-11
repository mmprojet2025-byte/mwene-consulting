# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projet

Application web Flask de Mwene Consulting, cabinet de conseil en RH pour les PME en France, en Belgique, au Portugal et en Angola (branche `v3`, qui part de la v2 : `v2-flask`, tag `v2.0`). Elle comprend un site vitrine trilingue (PT, FR, EN ; français par défaut) et un Espace Recrutement pour les entreprises clientes. Le plan de la v2 (14 étapes, terminées) est dans `docs/PLAN-v2.md`, celui de la v3 (9 étapes) dans `docs/PLAN-v3.md`. Les questions ouvertes pour la propriétaire sont dans `docs/QUESTIONS-v3.md`. Le bilan de la v3 est dans `docs/RAPPORT-v3.md`, et le plan de sa finalisation dans `docs/PLAN-v3-finalisation.md`. Le détail de l'architecture est dans `docs/ARCHITECTURE.md` (voir « Architecture (résumé) » pour savoir quand le lire). `README.md` décrit le projet et son avancement.

## Commandes

- Activer l'environnement : `source .venv/bin/activate`
- Installer les dépendances : `pip install -r requirements.txt` (liste figée, produite par `pip freeze`)
- Lancer le site en développement : `flask --app app run --debug --port 5001`, puis ouvrir http://127.0.0.1:5001/. Sur Mac, il faut utiliser `--port 5001`, car le port 5000 (celui de Flask par défaut) est pris par AirPlay.
- Lancer tous les tests : `pytest` (moins d'une minute). La GitHub Action `.github/workflows/tests.yml` lance `pytest -q -W error::sqlalchemy.exc.SAWarning` à chaque push et pull request (Python 3.13, aucun secret).
- Lancer un seul fichier de tests : `pytest tests/test_app.py`
- Lister les routes : `flask --app app routes`
- Créer une migration après un changement de modèle : `flask --app app db migrate -m "…"` (à relire avant de commiter). Appliquer les migrations : `flask --app app db upgrade` (ou `init-db`). Claude ne lance **jamais** ces commandes sur la base de développement : il génère les migrations contre une base temporaire et laisse l'utilisateur les appliquer.
- Purge des candidatures trop anciennes : `flask --app app purger-cv --simulation` (compte seulement), puis `flask --app app purger-cv`. Claude ne la lance jamais sur la base de développement.
- Fermeture des offres dont la date limite est passée : `flask --app app fermer-offres-expirees`. Claude ne la lance jamais sur la base de développement.
- Production : `wsgi.py` (`app = create_app(ProductionConfig)`), chargé par le serveur WSGI choisi avec l'hébergeur (non choisi).

## Architecture (résumé)

**Lire `docs/ARCHITECTURE.md` avant** de modifier un module, d'ajouter une route, un modèle, une migration, une clé de traduction ou un e-mail, ou d'écrire un test : chaque module y a sa section (règles de sécurité, noms des fonctions, clés, tests existants). Ce résumé ne suffit pas pour modifier le code.

| Fichier | Rôle |
|---|---|
| `app/__init__.py` | `create_app()` : extensions, blueprints, redirection de `/` vers la langue, pages d'erreur traduites, en-têtes de sécurité et CSP, commandes `init-db`, `create-admin`, `purger-cv`, `fermer-offres-expirees` |
| `app/config.py` | `DevelopmentConfig`, `TestConfig`, `ProductionConfig` (variables d'environnement lues dans `create_app()`) |
| `app/models.py` | `Country`, `Company`, `User`, `JobOffer`, `Candidate`, `CvAnalysis`, `Interview`, `SentLetter`, `ActionLog` |
| `app/historique.py` | `noter_action()`, la seule façon d'écrire dans l'historique des actions |
| `app/i18n.py` + `translations/*.json` | Textes PT, FR, EN (mêmes clés), `t()`, `brancher_langue()` |
| `app/securite.py` | Connexion, CSRF, limites, `admin_requis`, `entreprise_requise`, `entreprise_courante()` (accès consultant) |
| `app/vitrine/` | Site vitrine (`/<lang>/…`) |
| `app/espace/routes.py` | Espace Recrutement : connexion, administration, offres, candidats, entretiens, courriers, IA |
| `app/candidature/` | Page publique d'une offre et envoi du CV |
| `app/suivi/` | Suivi de sa candidature par le candidat (lien secret) |
| `app/offres.py` | Date limite des offres et fermeture automatique |
| `app/cv.py`, `app/conservation.py` | Stockage des CV, suppression et purge des candidatures |
| `app/courriel.py`, `app/notifications.py`, `app/courriers.py` | Envoi des e-mails, e-mails automatiques, courriers types |
| `app/ai.py` | Brouillon d'offre et analyse de CV (mode démo sans clé) |
| `app/fuseaux.py` | Fuseaux horaires et dates lisibles |
| `app/templates/`, `app/static/` | Gabarits Jinja, CSS, JS, polices et images |
| `migrations/` | Migrations Alembic `0001`, `0002`… |
| `tests/` | Tests pytest (fixtures dans `conftest.py`) |

Invariants à ne jamais casser (détail dans `docs/ARCHITECTURE.md`) :

- **Une seule fonction décide de l'entreprise** : `entreprise_courante()` (`securite.py`) : celle du compte client (la session est ignorée), ou celle choisie par un administrateur Mwene en accès consultant. Jamais `current_user.company` / `company_id` dans les routes de l'Espace.
- **Isolation entre entreprises** : toute lecture passe par `_offres_de_mon_entreprise()`, `_candidats_de_mon_entreprise()`, `_entretiens_de_mon_entreprise()` et les `_mon_…_ou_404()` ; une donnée d'une autre entreprise répond 404. Jamais `db.session.get(…)` dans une route.
- Tout POST a un jeton CSRF ; toute route d'administration porte `@admin_requis` (403 pour un client, avec un test).
- Tout texte visible passe par `t()`, avec une clé dans les 3 fichiers JSON ; les `flash()` sont des clés.
- CSP stricte : aucun attribut `style`, `<style>`, `onclick` ni script sans nonce dans les gabarits ; couleurs seulement par les variables de `style.css`.
- Les CV ne sont jamais dans `static/`, passent par `chemin_cv()`, se téléchargent en pièce jointe ; une candidature se supprime seulement par `supprimer_candidature()`.
- Un e-mail part seulement par `envoyer_email()`, sans donnée saisie par un visiteur ; l'IA passe seulement par `appeler_ia()` et ne décide jamais (ni note, ni statut).
- L'historique des actions ne contient jamais de donnée personnelle (codes d'une liste fermée seulement) et s'écrit par `noter_action()`, dans la transaction de l'action.
- Tout changement de modèle demande une migration, générée contre une base temporaire.
- Aucun appel réel (IA, SMTP) dans les tests.

## Règles

- Tout texte visible existe en PT, FR et EN.
- Le site doit pouvoir fonctionner pour plusieurs pays (pays, langue, devise).
- L'IA aide mais ne décide jamais à la place d'un humain.
- Les CV sont des données personnelles : consentement obligatoire, et accès limité à l'entreprise concernée.
- Ne jamais lire, ouvrir ni inspecter la base de données ou les fichiers du dossier `instance/` (base SQLite, CV envoyés), par aucun moyen : outil de lecture, `cat`/`head`/`strings`, script ou commande Python (`python -c`, `flask shell`), `sqlite3`, copie du fichier… sans l'accord explicite de l'utilisateur, demandé à chaque fois. Les règles `deny` de `.claude/settings.json` et le hook `.claude/hooks/proteger_instance.py` (qui bloque toute commande Bash contenant `instance/` ou `.db`) ne bloquent qu'une partie de ces moyens : cette règle s'applique même quand aucun outil ne l'empêche. Conséquence pratique du hook : une commande qui mentionne seulement ces textes, par exemple un message de commit ou un `grep`, est bloquée elle aussi. Il faut alors la reformuler, sans chercher à contourner le hook. Reste permis : lancer l'application et ses commandes (`flask run`, `flask init-db`), qui utilisent la base sans en afficher le contenu, et les tests, qui utilisent une base en mémoire.
- N'inventez aucune information sur l'entreprise : ni témoignages, ni logos clients, ni statistiques, ni coordonnées, ni prix. Les textes provisoires comme `[E-mail professionnel à compléter]` (clés `contact_placeholder_*`, `.contact-placeholder` dans `vitrine/contact.html`) sont volontaires, en attendant les vraies informations de la propriétaire.
- Les traductions FR/EN nouvelles sont à faire valider par la propriétaire (voir la section du README « Textes à faire valider »).

## Façon de travailler

- L'utilisateur est étudiant : explique chaque changement simplement avant de le faire.
- Avance par petites étapes, chacune testable seule.
- Demande son accord avant de modifier un fichier, de faire un commit ou un push.
- N'invente jamais d'informations (coordonnées, témoignages, chiffres, prix).
- Réponds en français.
