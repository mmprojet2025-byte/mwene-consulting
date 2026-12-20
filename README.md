# Mwene Consulting, version 3 (Flask)

Mwene Consulting est un cabinet de conseil en ressources humaines pour les PME en France, en Belgique, au Portugal et en Angola. La version 2 a transformé son site statique en application web Flask (tag `v2.0`). La version 3, sur la branche `v3`, la prépare pour la mise en ligne et complète l'Espace Recrutement (voir [docs/PLAN-v3.md](docs/PLAN-v3.md)). Elle comprend deux parties :

- **le site vitrine**, qui reprend à l'identique les pages de la v1 (accueil, services, à propos, contact, pages légales) ;
- **l'Espace Recrutement**, réservé aux entreprises clientes : offres d'emploi, candidatures avec consentement, suivi des candidats par statuts et aide de l'IA.

Tout le texte visible existe en **portugais, français et anglais**. L'adresse `/` mène à la langue préférée du navigateur, et au **français** par défaut. L'application est prévue pour **plusieurs pays**, chacun avec sa langue, sa devise et son fuseau horaire. `init-db` enregistre l'Angola, la France, la Belgique et le Portugal.

> Ce projet est en cours de développement (voir [Avancement](#avancement)). Les schémas ci-dessous décrivent l'architecture **visée**, pas encore l'état actuel du code.

---

## Architecture

```mermaid
flowchart LR
    N["Navigateur<br/>(visiteur, candidat,<br/>entreprise, admin Mwene)"]

    subgraph F["Application Flask"]
        V["vitrine<br/>pages publiques<br/>/pt/ /fr/ /en/"]
        E["espace<br/>Espace Recrutement<br/>connexion obligatoire"]
        C["candidature<br/>page publique d'une offre<br/>+ envoi du CV"]
        AI["ai.py<br/>seul module qui<br/>parle à l'IA"]
    end

    DB[("Base SQLite<br/>instance/mwene.db")]
    UP[["Dossier des CV<br/>instance/uploads/<br/>(hors de static/)"]]
    API["API de l'IA<br/>(Claude)"]

    N --> V
    N --> E
    N --> C
    E --> DB
    C --> DB
    C --> UP
    E --> UP
    E --> AI
    AI --> API
```

- Les trois parties (`vitrine`, `espace`, `candidature`) partagent les mêmes gabarits et les mêmes traductions (`translations/pt.json`, `fr.json`, `en.json`).
- Le dossier `instance/` contient la base et les CV. Il n'est **jamais** commité.
- Seul `app/ai.py` communique avec l'API de l'IA. La clé d'API se trouve dans `.env`, jamais dans le code.

## Parcours d'une candidature

```mermaid
flowchart TD
    A["Le candidat ouvre la page publique de l'offre"] --> B["Il remplit le formulaire et joint son CV (PDF, 5 Mo max)"]
    B --> K{"Case de consentement cochée ?"}
    K -- Non --> R1["Envoi refusé"]
    K -- Oui --> P{"Vrai PDF et taille correcte ?"}
    P -- Non --> R2["Envoi refusé"]
    P -- Oui --> S["CV stocké sous un nom aléatoire<br/>+ date et version du consentement enregistrées<br/>Statut : reçu"]
    S --> IA["Sur demande de l'entreprise, l'IA résume le CV<br/>et le compare à l'offre<br/>« Généré par IA — à vérifier »"]
    IA --> H["Une personne de l'entreprise lit le résumé<br/>et consulte le CV"]
    H --> D{"Décision humaine"}
    D --> ST["Changement de statut :<br/>présélectionné → entretien → retenu / refusé"]
```

L'IA ne fait que **proposer** un résumé. Elle ne change jamais un statut et ne classe pas les candidats. C'est toujours une personne qui décide.

---

## Technologies

| Rôle | Outil |
|---|---|
| Langage | Python 3 |
| Framework web | Flask 3.1 |
| Base de données | SQLite avec Flask-SQLAlchemy 3.1 |
| Connexion | Flask-Login |
| Protection CSRF | Flask-WTF |
| Limite des tentatives (connexion, candidatures, IA) | Flask-Limiter |
| IA (brouillons d'offres, analyse des CV) | SDK `anthropic`, modèle `claude-haiku-5-5` |
| Lecture du texte des CV (PDF) | pypdf |
| Lecture du fichier `.env` | python-dotenv (utilisé par la commande `flask`) |
| Migrations de la base | Flask-Migrate (Alembic) |
| Compteurs de limites partagés (production) | Redis (bibliothèque `redis`) |
| Tests | pytest |
| Gabarits HTML | Jinja (inclus dans Flask) |
| Styles | le `style.css` de la v1, aux couleurs du logo depuis la v3 (bordeaux et or) |

## Structure des dossiers

État actuel (après l'étape 14) :

```
app/
  __init__.py        ← create_app() : la « fabrique » qui construit l'application
  config.py          ← réglages (développement, test, production)
  i18n.py            ← t(clé, langue), adresses des pages dans chaque langue
  models.py          ← Country, Company, User, JobOffer, Candidate, CvAnalysis
  securite.py        ← connexion, CSRF, limite de tentatives, admin_requis, entreprise_requise
  cv.py              ← contrôle (vrai PDF, 5 Mo), stockage et lecture du texte des CV
  ai.py              ← brouillon d'offre et analyse de CV par l'IA (ou mode démo sans clé)
  seo.py             ← /sitemap.xml et /robots.txt, produits par Flask
  vitrine/routes.py  ← pages publiques : /pt/, /fr/, /en/ + services, about, contact…
  espace/routes.py   ← Espace Recrutement : connexion, tableau de bord, administration, offres, candidats
  candidature/routes.py ← page publique d'une offre + envoi de CV
  templates/         ← base.html, partials/ (en-tête, pied de page), vitrine/, espace/, candidature/, 404.html, sitemap.xml
  static/            ← css/style.css et js/main.js (repris de la v1)
translations/        ← pt.json, fr.json, en.json (mêmes clés dans les trois)
tests/
  conftest.py        ← fixtures pytest « app » et « client »
  test_app.py, test_i18n.py, test_vitrine.py, test_seo.py, test_models.py,
  test_comptes.py, test_espace.py, test_admin.py, test_securite_http.py,
  test_offres.py, test_candidature.py, test_suivi_candidats.py, test_ia.py,
  test_analyse_cv.py
docs/
  PLAN-v2.md         ← plan détaillé de la v2, en 14 étapes
  GUIDE-v1.md        ← guide de la v1 (site statique)
requirements.txt     ← dépendances Python
pytest.ini
.env.example         ← modèle du fichier .env (variables secrètes)
```

Les anciens fichiers de la v1 (`*.html`, `css/`, `js/`, `sitemap.xml`, `robots.txt`) ont été retirés de cette branche à l'étape 5. Ils restent intacts sur la branche `main`.

Structure visée à la fin du plan :

```
app/
  __init__.py, config.py
  i18n.py              ← t(clé, langue)
  models.py            ← Country, Company, User, JobOffer, Candidate
  vitrine/routes.py    ← pages publiques
  espace/routes.py     ← Espace Recrutement
  candidature/routes.py ← page publique d'une offre + envoi de CV
  ai.py                ← appels à l'IA
  templates/           ← base.html, partials/, pages…
  static/              ← css/style.css, js/main.js
translations/          ← pt.json, fr.json, en.json
tests/
instance/              ← base SQLite + CV (jamais commités)
```

## Commandes

Toutes les commandes se lancent depuis la racine du projet.

**Installer** (la première fois) :

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Ensuite, à chaque nouvelle session, il suffit d'activer l'environnement :

```bash
source .venv/bin/activate
```

**Lancer le site en développement** :

```bash
flask --app app run --debug --port 5001
```

Ouvrez ensuite http://127.0.0.1:5001/. Sur Mac, il faut utiliser le port 5001, car le port 5000 (celui de Flask par défaut) est pris par AirPlay.

**Après une modification des traductions** (`translations/*.json`), arrêtez le serveur (Ctrl+C) et relancez-le : les textes sont lus une seule fois, au démarrage, et le mode `--debug` ne recharge que les fichiers Python.

**Après une mise à jour qui modifie la base**, lancez `flask --app app db upgrade` (ou `flask --app app init-db`, qui fait la même chose puis ajoute les pays de départ). Les changements de la base sont décrits par des **migrations**, dans le dossier `migrations/versions/` (outil Flask-Migrate). Une migration n'efface rien sans que son nom le dise.

**Base créée avant la v3** (par l'ancienne commande `init-db`) : lancez **une seule fois** `flask --app app db stamp 0001`. Cette commande ne modifie aucune table : elle note dans la base qu'elle correspond déjà à la première migration. Ensuite, `flask --app app db upgrade` applique les migrations suivantes.

**IA : mode démo ou mode IA.** Le bouton « Proposer un brouillon » du formulaire d'une offre et le bouton « Analyser le CV » de la fiche d'un candidat fonctionnent de deux façons :

- **sans clé** (par défaut) : **mode démo**. Le brouillon est construit à partir des champs du formulaire, et l'analyse compare simplement les mots de l'offre à ceux du CV, sans aucun appel à l'IA. La page l'indique (« Mode démo — texte généré sans IA », « Mode démo — résumé généré sans IA ») ;
- **avec une clé** : ajoutez `ANTHROPIC_API_KEY=votre-clé` dans le fichier `.env` (jamais commité ; `.env.example` montre la ligne attendue), puis redémarrez `flask run`. Le brouillon et l'analyse sont alors faits par le modèle `claude-haiku-5-5`, dans la limite de 20 appels par heure et par entreprise (brouillons et analyses ensemble).

Le brouillon n'est jamais enregistré tout seul : on relit, on corrige, puis on clique sur « Enregistrer ». L'analyse est enregistrée et affichée sur la fiche, avec la mention « Généré par IA — à vérifier », mais elle ne change jamais le statut du candidat. Les tests n'appellent jamais l'IA : ils utilisent une fausse réponse, sans coût.

**À la mise en ligne**, le serveur charge `wsgi.py` (par exemple `gunicorn wsgi:app`), qui crée l'application avec `ProductionConfig`. Ce fichier ne lit pas `.env` : les variables se définissent dans l'environnement de l'hébergeur (`.env.example` donne leurs noms). L'application **refuse de démarrer** s'il manque une variable obligatoire :

| Variable | Obligatoire | Rôle |
|---|---|---|
| `SECRET_KEY` | oui | signe les cookies de session |
| `HOTES_AUTORISES` | oui | noms de domaine du site, séparés par des virgules ; une requête vers un autre nom reçoit 400 |
| `RATELIMIT_STORAGE_URI` | oui | adresse Redis des compteurs de limites (`redis://…`), partagés entre les processus du serveur ; `memory://` est refusé |
| `NOMBRE_DE_PROXYS` | non (0) | nombre **exact** de proxys devant l'application (souvent 1 chez un hébergeur) : l'adresse IP du visiteur est alors lue dans `X-Forwarded-For` |
| `DATABASE_URL` | non | adresse de la base (SQLite dans `instance/` par défaut) |
| `ANTHROPIC_API_KEY` | non | clé de l'IA ; sans elle, mode démo |

En production, le site n'est servi qu'en HTTPS (cookies sécurisés, en-tête `Strict-Transport-Security`), et une session dure au plus 8 heures.

**Lancer les tests** :

```bash
pytest                      # tous les tests
pytest tests/test_app.py    # un seul fichier
```

---

## Principes de sécurité

- **Les CV sont des données personnelles.** Aucune candidature n'est acceptée sans le consentement du candidat. La date et la version du texte accepté sont enregistrées. Les CV sont contrôlés (vrai PDF, 5 Mo maximum), puis stockés sous un nom aléatoire dans `instance/uploads/`, **jamais dans `static/`**. Ils ne sont donc pas accessibles par une simple adresse. Supprimer un candidat supprime aussi son fichier (droit à l'effacement).
- **Isolation entre entreprises.** Chaque entreprise ne voit que ses propres offres, candidats et CV. Toutes les requêtes filtrent par l'entreprise de l'utilisateur connecté, grâce à une seule fonction réutilisée partout. Des tests vérifient qu'une entreprise B reçoit une erreur 404 sur les données d'une entreprise A.
- **L'IA ne décide jamais.** Elle propose des brouillons d'offres et des résumés de CV, toujours relus par un humain. Elle n'a accès à aucune action : elle ne publie rien, ne change aucun statut et ne classe personne. Le texte d'un CV est traité comme une donnée, jamais comme une instruction (protection contre la *prompt injection*).
- **Comptes et connexion.** Il n'y a pas d'inscription publique : les comptes sont créés par un administrateur Mwene, qui ne choisit jamais le mot de passe (la personne reçoit une invitation par e-mail). Les mots de passe sont hachés (scrypt), les formulaires sont protégés contre le CSRF, et le nombre de tentatives de connexion est limité.
- **Secrets.** La clé `SECRET_KEY` et la clé de l'API de l'IA se trouvent dans `.env`, qui n'est jamais commité. `.env.example` montre les variables attendues, sans leurs valeurs.

## Avancement

**Étape 14 sur 14 terminée** :

- **Étapes 1 à 5** : le site vitrine est entièrement repris en Flask, dans les 3 langues. Les anciens fichiers de la v1 ont été retirés de cette branche, et le référencement est en place.
- **Étape 6** : base de données SQLite et modèle `Country` (seul l'Angola est ajouté, avec `flask --app app init-db`).
- **Étape 7** : entreprises et comptes (`Company`, `User`), mots de passe hachés, commande `flask --app app create-admin`.
- **Étape 8** : connexion et déconnexion à l'Espace Recrutement, protection CSRF, limite de 5 tentatives par minute. Un lien « Espace client » dans l'en-tête mène à la connexion, ou au tableau de bord si l'on est connecté.
- **Étape 9** : page d'administration Mwene pour créer les entreprises clientes et leurs comptes (réservée aux administrateurs, 403 pour un compte client).

Avant l'étape 10, un audit a ajouté une configuration de production (`ProductionConfig`), des en-têtes de sécurité sur toutes les réponses, et une correction du sélecteur de langue (paramètres `?_…` ignorés).

- **Étape 10** : offres d'emploi (sans IA). Chaque entreprise cliente crée, modifie et ferme ses offres (titre, description, langue, salaire facultatif dans la devise de son pays). Une entreprise ne voit jamais les offres d'une autre (404), et un administrateur Mwene n'a pas accès à ces pages (403). L'interface de l'Espace Recrutement a aussi été mise en forme (cartes, fil d'Ariane, badges de statut).

- **Étape 11** : page publique d'une offre (`/pt/offres/<identifiant>`) où un candidat, sans compte, envoie son nom, son e-mail et son CV en PDF, avec une case de consentement obligatoire. La date, la version et la langue du texte accepté sont enregistrées. Le CV est contrôlé (vrai PDF, 5 Mo maximum) puis rangé sous un nom aléatoire dans `instance/uploads/`, hors de `static/`. Une offre fermée n'accepte plus de candidatures. L'entreprise voit le lien public de chaque offre ouverte dans son Espace.

- **Étape 12** : suivi des candidats. Pour chaque offre, l'entreprise voit la liste de ses candidats, ouvre leur fiche (avec la preuve du consentement) et choisit leur statut : reçu, présélectionné, entretien, retenu ou refusé. Elle télécharge le CV, toujours en pièce jointe et jamais affiché dans le navigateur. Elle peut supprimer une candidature **et son fichier** (droit à l'effacement). Une entreprise n'a jamais accès aux candidats d'une autre (404).

- **Étape 13** : aide de l'IA pour rédiger une offre. Le bouton « Proposer un brouillon » remplit la description à partir du titre, du salaire et des notes. L'IA ne publie et n'enregistre rien : c'est la personne qui relit et enregistre. Sans clé d'API, l'application fonctionne en **mode démo** (brouillon construit sans IA, signalé comme tel). Les appels à l'IA sont limités à 20 par heure et par entreprise.

- **Étape 14** : analyse du CV par l'IA. Sur la fiche d'un candidat, le bouton « Analyser le CV » lit le texte du PDF (avec pypdf), puis affiche un résumé, les points qui correspondent à l'offre et les points qui manquent, avec la mention « Généré par IA — à vérifier ». L'IA ne donne ni note ni classement, et ne change jamais le statut : c'est une personne qui décide. Le texte du CV est traité comme une donnée, jamais comme une instruction (protection contre la *prompt injection*), et la réponse de l'IA doit avoir un format fixe, vérifié par le serveur. Un PDF scanné, protégé ou trop long est refusé avec un message clair. Sans clé d'API, l'analyse fonctionne en **mode démo**. Après la mise à jour, relancez `flask --app app init-db` pour créer la table `cv_analyses`.

Les 14 étapes du plan sont terminées. Restent notamment, avant la mise en ligne : le point d'entrée de production (`ProxyFix`, clés dans l'environnement de l'hébergeur), la durée de conservation des CV, et la validation des textes ci-dessous.

Le détail des 14 étapes, avec ce que chacune construit et comment la vérifier, se trouve dans [docs/PLAN-v2.md](docs/PLAN-v2.md).

## Référencement

- **`/sitemap.xml`** liste les 4 pages indexables (accueil, services, à propos, contact) dans les 3 langues, avec leurs liens `hreflang`. Les pages légales et la page 404 sont en `noindex` et n'y figurent pas.
- **`/robots.txt`** autorise tout le site et indique l'adresse du sitemap.
- Chaque page indexable a une balise `canonical` et des balises `hreflang` (pt, fr, en et `x-default` vers le français).
- Le domaine n'est écrit nulle part : Flask construit les adresses complètes à partir du domaine sur lequel le site tourne. Il n'y a donc plus de `VOTRE-DOMAINE.com` à remplacer avant la mise en ligne.
- `<title>` et `<meta name="description">` sont traduits : clés `meta_title_*` et `meta_desc_*` dans `translations/`.

## Textes à faire valider par la propriétaire

Rien n'est inventé, mais certains textes n'ont pas encore été relus :

- **Titres et descriptions des pages en français et en anglais** (clés `meta_title_*` et `meta_desc_*`). Le portugais reprend mot pour mot celui de la v1. Le français et l'anglais ont été traduits à partir de celui-ci et doivent être validés.
- **Lien « Espace client » du menu** (clé `nav_espace`) : « Área de Cliente » (PT), « Espace client » (FR), « Client area » (EN). En portugais, la page de connexion s'appelle « Área de Recrutamento » : il faut choisir si le lien garde son nom actuel ou reprend celui-ci.
- **Textes des offres d'emploi en français et en anglais** (étape 10) : clés `offres_*`, `meta_title_offers`, `language_pt`, `language_fr`, `language_en` et `espace_breadcrumb_label`. Le portugais aussi est à relire, car ces textes sont nouveaux et ne viennent pas de la v1.
- **Texte de consentement des candidats** (étape 11, clé `candidature_consent_text`, dans les 3 langues). C'est le texte que chaque candidat accepte. Il dit que les données (nom, e-mail, CV) sont transmises uniquement à l'entreprise qui publie l'offre, et que le CV peut être analysé avec l'aide d'une IA, la décision restant prise par une personne. **La durée de conservation des CV reste à fixer** : le texte contient `[durée de conservation à compléter]`. Après toute modification de ce texte, il faut augmenter `VERSION_CONSENTEMENT` dans `app/models.py`. La politique de confidentialité devra aussi mentionner les candidatures.
- **Autres textes des candidatures** (étape 11) : clés `candidature_*`, `offres_public_link_*` et `erreur_too_large_*`, dans les 3 langues.
- **Libellés des statuts des candidats** (étape 12, clés `candidats_status_*`) :

  | Statut | PT (badge / colonne) | FR (badge / colonne) | EN |
  |---|---|---|---|
  | `recu` | Recebida / Recebidas | Reçue / Reçues | Received |
  | `preselectionne` | Pré-selecionada / Pré-selecionadas | Présélectionnée / Présélectionnées | Shortlisted |
  | `entretien` | Em entrevista | En entretien | Interviewing |
  | `retenu` | Selecionada / Selecionadas | Retenue / Retenues | Hired |
  | `refuse` | Recusada / Recusadas | Refusée / Refusées | Rejected |

  Depuis la finalisation (point 5), tous les libellés sont accordés avec « candidature » (féminin), en badge et en titre de colonne (choix provisoire, question 20). En portugais, « Selecionada » (*retenue*) et « Pré-selecionada » se ressemblent : la propriétaire peut préférer un autre mot, comme « Contratada ». Les autres textes du suivi (clés `candidats_*`) sont aussi à relire dans les 3 langues.
- **Textes de l'aide de l'IA** (étape 13, clés `ia_*`, dans les 3 langues). Ils comprennent la mention « Mode démo — texte généré sans IA » et les intitulés du brouillon de démonstration (« Missions principales », « Profil recherché », « Conditions »…).
- **Finalisation de la v3** (voir `docs/PLAN-v3-finalisation.md`) :
  - point 7 : case « Prévenir le candidat par e-mail » du formulaire d'entretien, clés `entretien_notify_label`, `historique_detail_avec_email`, `historique_detail_sans_email` et texte modifié de `entretien_email_hint`, dans les 3 langues.
  - point 6 : e-mail à l'entreprise quand un candidat retire sa candidature, clés `email_retrait_subject` et `email_retrait_body`, dans les 3 langues.
  - point 5 : libellés des statuts au féminin (voir le tableau des statuts ci-dessus).
  - point 4 : champs des offres, clés `offres_place_*`, `offres_contract_*`, `offres_time_*`, `offres_deadline_*`, `offres_error_*` (lieu, contrat, temps, date limite), `offres_not_specified`, `offres_choose`. **Types de contrat** : CDI et CDD sont des notions françaises ; le portugais dit « Contrato sem termo / a termo » (Portugal) et l'anglais « Permanent / Fixed-term contract ». Pour l'Angola, on dit plutôt « contrato por tempo indeterminado / determinado » : à valider.
  - point 3 : accès consultant, clés `consultant_*` et `historique_action_consultant_*`, dans les 3 langues.
  - point 2 : historique des actions, clés `historique_*` (libellés des actions, « Consultant Mwene », « Automatique »…), dans les 3 langues.
  - point 1 : `privacy_form_service_pending` (la phrase portugaise de la page de confidentialité, traduite en FR et EN) et `honeypot_label` (« Ne pas remplir », lu seulement par les lecteurs d'écran).
- **Revue UI/UX de l'Espace Recrutement** (après la finalisation), nouveaux textes dans les 3 langues :
  - point 2 : onglets par statut sur téléphone et lien public replié, clés `candidats_tabs_label` et `candidats_public_link_show`.
  - point 3 : bouton court du bandeau consultant sur téléphone, clé `consultant_stop_short` (« Sair », « Quitter », « Leave »).
  - point 4 : liste des offres, clés `offres_col_candidates`, `offres_to_review` (« dont {n} à examiner », EN « including {n} to review »), `offres_filter_label`, `offres_filter_all`, `offres_filter_open`, `offres_filter_closed` et `offres_none_filtered`.
  - point 6 : texte **modifié** `analyse_demo_summary` (« CV de {pages} page(s) et {mots} mots. », sans « Début du texte : »), dans les 3 langues : l'analyse démo n'affiche plus d'extrait du CV.
  - point 7 : administration, clés `espace_nav_consultant_short`, `espace_nav_admin_short`, `espace_nav_account_short` (libellés courts de la barre du bas), `admin_dashboard_companies_title`, `admin_dashboard_col_to_review`, `admin_dashboard_col_open_offers`, `admin_dashboard_companies_hint` (« Cliquez sur le nom d'une entreprise pour travailler dans son Espace. »), `pays_timezone_help` (aide en mots simples sur le fuseau horaire) et `pays_timezone_region_*` (noms des régions de la liste des fuseaux).
  - tableau de bord de l'administrateur : la clé `compte_tile_text` a été retirée (les cartes de raccourcis ont disparu).
- **Textes de l'analyse des CV** (étape 14, clés `analyse_*`, dans les 3 langues). Ils comprennent les mentions « Généré par IA — à vérifier » et « Mode démo — résumé généré sans IA », la phrase qui rappelle que l'analyse ne change pas le statut et ne classe pas les candidats, et les messages d'erreur (PDF illisible, scanné ou trop long). Le message `ia_error_too_many` a aussi changé : il parle maintenant des brouillons **et** des analyses de CV.

## Avancement de la v3

Le plan est dans [docs/PLAN-v3.md](docs/PLAN-v3.md), les questions pour la propriétaire dans [docs/QUESTIONS-v3.md](docs/QUESTIONS-v3.md), et le bilan (commandes à lancer sur la base, vérifications dans le navigateur) dans [docs/RAPPORT-v3.md](docs/RAPPORT-v3.md). Les 9 étapes sont terminées.

- **Étape 1** : préparation de la mise en ligne. Migrations de la base avec Flask-Migrate (première migration `0001` identique au schéma de la v2), point d'entrée de production `wsgi.py`, variables d'environnement vérifiées au démarrage, hôte de confiance, `ProxyFix`, compteurs de limites dans Redis, HSTS.
- **Étape 2** : mots de passe. Page « Mon compte » pour changer son mot de passe, et lien « Mot de passe oublié ? » sur la page de connexion : un e-mail contient un lien valable une heure, utilisable une seule fois. La réponse est la même que le compte existe ou non. Changer de mot de passe déconnecte les autres sessions. Les e-mails sont pour l'instant en **mode démo** : affichés dans le terminal de `flask run`, pas envoyés. Après la mise à jour : `flask --app app db upgrade` (migration `0002`) ; les personnes connectées devront se reconnecter.
- **Étape 3** : l'administration Mwene peut modifier une entreprise (nom, pays) ou un compte (e-mail, entreprise), les **désactiver** puis les réactiver (rien n'est effacé : un compte désactivé ne peut plus se connecter, et les offres d'une entreprise désactivée ne sont plus visibles du public), et envoyer à un compte un lien pour choisir son mot de passe. Une entreprise peut **rouvrir** une offre fermée, et **supprimer** une offre qui n'a aucune candidature. Migration `0003`.
- **Étape 4** : multi-pays. Page « Pays » de l'administration (code, langue, devise, fuseau horaire, durée de conservation des CV). Chaque entreprise a son **fuseau horaire** : les dates de l'Espace Recrutement sont affichées dans ce fuseau. La **durée de conservation** se fixe par pays : elle apparaît dans le texte de consentement (version 2) et la commande `flask --app app purger-cv` supprime les candidatures plus anciennes (avec `--simulation` pour compter sans supprimer). **Aucune durée n'est remplie** : tant que la propriétaire ne l'a pas fixée, rien n'est supprimé et le texte garde la mention provisoire. Migration `0004`.
- **Étape 5** : finition de l'interface de l'Espace Recrutement. Tableau de bord avec chiffres clés (offres ouvertes, candidatures à examiner) et candidatures récentes ; listes vides qui guident (créer sa première offre, lien public à partager) ; accessibilité (lien « Aller au contenu », champs en erreur signalés aux lecteurs d'écran, focus sur les erreurs) ; boutons et champs plus grands sur téléphone. Aucune nouvelle bibliothèque, aucune migration.
- **Étape 6** : e-mails automatiques. Après une candidature, le candidat reçoit une confirmation dans sa langue (sans aucun texte qu'il a saisi), et chaque compte actif de l'entreprise reçoit une alerte dans sa langue (choisie dans « Mon compte »), avec un lien vers la liste des candidats. Envoi réel par SMTP chiffré si `MAIL_SERVEUR` est défini (voir `.env.example`), sinon **mode démo** : l'e-mail s'affiche dans le terminal de `flask run`. Migration `0005`.
- **Étape 7** : planification des entretiens sur la fiche d'un candidat. Date et heure saisies dans le fuseau de l'entreprise (refus d'une heure qui n'existe pas ou existe deux fois au changement d'heure, ou passée), e-mail au candidat dans sa langue avec l'heure et le fuseau, annulation avec e-mail. Le statut du candidat ne change pas tout seul. Migration `0006`.
- **Étape 8** : courriers types (convocation à un entretien, réponse négative) dans les 3 langues, depuis la fiche d'un candidat. Le texte pré-rempli se relit et se modifie avant l'envoi ; un historique garde le type, la langue et la date (jamais le texte). Le statut ne change pas tout seul. Migration `0007`.
- **Étape 9** (bonus) : le candidat suit sa candidature avec un **lien secret** (reçu par e-mail et affiché une fois après l'envoi) : offre, date, état simplifié (reçue, en cours d'examen, examen terminé), prochain entretien. Il peut **retirer sa candidature** : tout est supprimé, CV compris. Seule une empreinte du lien est enregistrée. Migration `0008`.
- **Maquettes de l'Espace Recrutement** ([docs/maquettes-v3/](docs/maquettes-v3/)), étape 1 : toutes les pages privées ont un **menu latéral bordeaux** (sur téléphone : une barre en haut et les liens dans une barre en bas de l'écran). Nouveau **tableau de bord** : date du jour, chiffres clés cliquables (offres ouvertes, candidatures à examiner, entretiens des 7 prochains jours), candidatures récentes, prochains entretiens à l'heure de l'entreprise, et lien public de l'offre la plus récente avec un bouton « Copier ». Les statuts s'affichent avec un symbole et un libellé (● ◆ ▲ ✓ ✕). Les noms et chiffres des maquettes ne sont pas dans le code : tout vient de la base. Aucune migration.
- **Maquettes, étape 2 : fiche d'un candidat** réorganisée comme la maquette : en-tête avec le statut et le bouton « Télécharger le CV », analyse de l'IA et entretiens dans la colonne principale (le formulaire de planification se déplie), statut, courriers et données personnelles à droite, suppression en bas de page.
- **Pages Services, À propos et Contact d'après les maquettes** : bandeau court bordeaux sur les trois pages ; Services avec des raccourcis vers chaque service, les livrables et les facteurs du prix en étiquettes, et le devis dans un bloc bordeaux ; À propos avec la mission dans le bandeau, la photo de 300 px, les 4 pays et les principes 01 à 03 ; Contact avec le service choisi par 4 boutons radio (présélection par `?service=` faite par le serveur), une phrase sur les données et la colonne « Après votre envoi ». Vérifiées à 360 px.
- **Page d'accueil d'après la maquette** (`docs/maquettes-v3/Accueil.dc.html`) : bandeau avec le texte à gauche et le logo complet à droite, slogan affiché seulement en français, bande des 4 pays, section Espace Recrutement avec 4 avantages et un aperçu décoratif, méthode numérotée 01 à 04, petite vignette ronde de la fondatrice, mission dans un bloc bordeaux. Vérifiée à 360 px.
- **Maquettes, étape 3 : candidats d'une offre en colonnes par statut** (Reçues, Présélectionnés, Entretien, Retenus, Refusés), avec le nombre par colonne et des cartes qui mènent à la fiche (date, langue, prochain entretien, courrier de refus envoyé). Pas de glisser-déposer : le statut se change sur la fiche. Sur téléphone, les colonnes défilent horizontalement. Le lien public de l'offre se copie en haut de la page.
- **Quatre pays et textes du site vitrine** : le site vise la France, la Belgique, l'Angola et la RDC. `init-db` ajoute la France (`EUR`, `Europe/Paris`) et la Belgique (`EUR`, `Europe/Brussels`), sans durée de conservation ; la RDC attend le choix de sa devise. L'adresse `/` suit la langue du navigateur (français par défaut, `x-default` vers le français). Photo de la fondatrice à la place des initiales « RFA », nouvelle section « Un espace en ligne pour vos recrutements » sur l'accueil, textes revus pour les 4 pays. Aucune migration : relancer `flask --app app init-db` ajoute les deux pays à une base existante.
- **Le Portugal remplace la RDC** : le site vise maintenant la France, la Belgique, le Portugal et l'Angola. `init-db` ajoute le Portugal (`pt`, `EUR`, `Europe/Lisbon`), sans durée de conservation ; les devis se font en euros ou en kwanzas (AOA). Aucune migration : relancer `flask --app app init-db` ajoute le Portugal à une base existante.
- **Corrections de l'audit** (un commit par point) :
  - **polices** Poppins et Inter hébergées par le site (`app/static/fonts/`, woff2, licence OFL) : plus aucun appel à Google Fonts ;
  - **page d'erreur 500** traduite, et journal de l'erreur sans donnée personnelle (type d'erreur, modèle de l'adresse et pile des appels, jamais le message ni l'adresse réelle) ;
  - **Content-Security-Policy** sur toutes les réponses : aucune ressource externe sauf l'envoi du formulaire de contact à Formspree, le petit script de la classe `js` porte un nonce, plus aucun attribut `style` dans les gabarits ;
  - **dates lisibles** : « lundi 7 décembre, 14:41 (heure de Luanda) » au lieu de « 2026-12-07 14:41 (Africa/Luanda) », dans les 3 langues (fiche d'un candidat, analyse, données personnelles, page de suivi, offres) ;
  - **analyse en mode démo** : mots de l'offre trouvés dans le CV en étiquettes, et « Non disponible en mode démo » pour les points manquants ;
  - **page publique d'une offre** : lien vers la politique de confidentialité sous la case de consentement ; **page « merci »** : bouton « Copier le lien » pour le lien de suivi ;
  - **invitation par e-mail** : l'administrateur ne choisit plus le mot de passe d'un nouveau compte client ; la personne reçoit un lien signé valable 72 heures et choisit elle-même son mot de passe ;
  - **GitHub Action** (`.github/workflows/tests.yml`) : `pytest` à chaque push et pull request ;
  - **tests plus rapides** (moins d'une minute) : hachage rapide des mots de passe uniquement dans `TestConfig`, la production refuse tout autre hachage que scrypt.
- **Identité visuelle** : tout le site (vitrine et Espace Recrutement) passe aux couleurs du logo, bordeaux `#5C1828` et or `#C49660`, avec beaucoup de blanc. Monogramme MC dans l'en-tête, logo complet dans le pied de page et sur l'accueil, favicon et icône pour l'écran d'accueil du téléphone. Contrastes WCAG AA vérifiés par les tests (l'or n'est jamais utilisé pour du texte sur fond blanc). Les images sont provisoires (extraites d'une photo) : à remplacer par le fichier source du logo.
- **Finalisation de la v3** ([docs/PLAN-v3-finalisation.md](docs/PLAN-v3-finalisation.md), points 0 à 8 terminés, bilan dans la section « Finalisation » de [docs/RAPPORT-v3.md](docs/RAPPORT-v3.md)) : historique des actions, accès consultant pour les administrateurs Mwene, lieu / contrat / temps de travail / date limite des offres (fermeture automatique), statuts au féminin, alerte au retrait d'une candidature, case « Prévenir le candidat par e-mail », purge à partir de la dernière action (migrations `0009` à `0011`). Corrections de l'audit : dates en toutes lettres dans les e-mails et les courriers, déconnexion en mode consultant, tableau de bord du mode consultant. Les choix provisoires sont dans `docs/QUESTIONS-v3.md`.

### Textes de la v3 à faire valider

Tous les nouveaux textes de la v3 sont nouveaux dans les 3 langues (PT compris) et doivent être relus :

- **Étape 2** : clés `compte_*`, `oubli_*`, `reset_*`, `meta_title_account`, `meta_title_forgot`, `meta_title_reset`, et l'e-mail de réinitialisation (`email_reset_subject`, `email_reset_body`).
- **Étape 3** : nouvelles clés `admin_*` (modifier, désactiver, réactiver, lien de mot de passe), `offres_reopen*`, `offres_delete*`, `offres_deleted`, `offres_error_delete_has_candidates`. Le texte `offres_close_hint` a changé (une offre fermée peut maintenant être rouverte).
- **Étape 4** : clés `pays_*`, `conservation_*`, `fuseau_error_*`, `admin_error_timezone`, `admin_timezone_hint`, `candidats_retention_label`. Le **texte de consentement** (`candidature_consent_text`) contient maintenant `{duree}` à la place de la mention provisoire, qui est devenue la clé `conservation_placeholder`.
- **Étape 5** : `skip_to_content`, `aria_main_nav`, `dashboard_*`, `offres_create_first`, `offres_none_hint`, `compte_tile_text`, `candidats_none_share`, `candidats_none_closed`. La clé `espace_dashboard_empty` a été retirée.
- **Étape 6** : `email_confirmation_*`, `email_alerte_*` (textes des e-mails), `compte_language_*`, `compte_error_language`.
- **Étape 7** : `entretien_*`, `email_entretien_*`, `email_entretien_annule_*`.
- **Étape 8** : `courrier_*`, dont les **modèles** `courrier_convocation_*` et `courrier_refus_*` (à relire attentivement : ce sont des lettres envoyées aux candidats).
- **Étape 9** : `suivi_*`, et `email_confirmation_body` (qui contient maintenant le lien de suivi).
- **Identité visuelle** : `logo_alt` et `logo_monogram_alt` (textes de remplacement du logo).
- **Maquettes, étape 1 (menu et tableau de bord)** : `espace_nav_label`, `espace_nav_dashboard_short`, `espace_nav_offers`, `espace_nav_offers_short`, `espace_nav_site`, `dashboard_greeting`, `dashboard_start_review`, `dashboard_interviews_week`, `dashboard_see_all`, `dashboard_upcoming_title`, `dashboard_no_interview`, `dashboard_share_title`, `dashboard_share_text`, `dashboard_link_label`, `dashboard_copy_link`, `dashboard_link_copied`, et les dates : `date_jours`, `date_jours_courts`, `date_mois`, `date_mois_courts`, `date_format_long`, `date_format_short`, `date_format_day`, `date_today`, `date_yesterday`. Les textes de la maquette (« Bonjour, voici vos recrutements »…) ont été repris en français et adaptés en PT et EN.
- **Maquettes, étape 2 (fiche d'un candidat)** : `candidat_received`, `candidat_language`, `candidat_status_step`, `candidat_status_hint`, `candidat_personal_title`, `courrier_none`.
- **Pages Services, À propos et Contact (maquettes)** :
  - nouveaux titres et phrases : `services_hero_title` (« Trois façons de vous accompagner », remplace « Nos services »), `services_jump_label`, `about_founder_heading` (« La fondatrice »), `contact_after_title` (« Après votre envoi »), `contact_after_step1` à `3`, `contact_privacy_note` (« Vos données servent uniquement à répondre à votre demande. » : à accorder avec la nouvelle politique de confidentialité, question 18), `contact_zone`, `contact_phone_placeholder` (« Indicatif du pays + numéro », remplace « +33 ... ») ;
  - découpés depuis les textes existants (même sens, à vérifier dans les 3 langues) : `services_rec_del1-3`, `services_hr_del1-4`, `services_del_note` (remplacent `services_rec_del_text` et `services_hr_del_text`), `services_quote_factors_label`, `services_quote_factor1-4` ; `services_quote_text` a perdu sa phrase sur le prix (devenue les étiquettes) ;
  - emplacements traduits (étaient écrits en dur en portugais) : `contact_placeholder_email`, `contact_placeholder_whatsapp`, `contact_placeholder_linkedin`. La phrase fixe en français « Les coordonnées directes seront affichées ici… » a été retirée, et `contact_service_default` n'est plus utilisée (supprimée).
- **Corrections de l'audit** :
  - bouton « retour en haut » : `aria_back_to_top` (remplace « Voltar ao topo » écrit en dur) ;
  - page d'erreur 500 : `erreur_500_title`, `erreur_500_text` ;
  - dates : `date_format_date_heure`, `date_format_long_annee`, `date_format_short_annee`, `fuseau_heure_de` (« heure de {ville} », « hora de {ville} », « {ville} time »), `fuseau_ville_africa_luanda`, `fuseau_ville_europe_paris`, `fuseau_ville_europe_brussels`, `fuseau_ville_europe_lisbon` ; modifié : `entretien_timezone_hint` ;
  - analyse en mode démo : `analyse_demo_found` (modifié), `analyse_demo_none_found`, `analyse_demo_missing_unavailable` ; `analyse_demo_absent` est supprimée ;
  - candidature : `candidature_privacy_intro`, `new_tab`, `suivi_link_label` ;
  - pages légales : `privacy_pending_note` et `legal_page_pending_note` (la note provisoire était écrite en dur en portugais ; le français et l'anglais sont des traductions à valider) ; e-mails d'entretien et convocation : `email_entretien_body`, `email_entretien_annule_body` et `courrier_convocation_body` écrivent maintenant « ({fuseau}) », remplacé par « heure de Luanda », « hora de Lisboa »…
  - invitation : `admin_invitation_hint`, `admin_user_invited`, `admin_create_user_submit` (modifié), `invitation_title`, `invitation_intro`, `invitation_invalid_text`, `invitation_done`, `meta_title_invitation`, et l'e-mail `email_invitation_subject`, `email_invitation_body` ; `admin_user_created`, `admin_password_hint` et `admin_error_password_short` sont supprimées.
- **Page d'accueil (maquette)** : `home_countries_intro` (« Pays où nous accompagnons les PME »), `home_platform_benefit1` à `home_platform_benefit4` (les 4 avantages de l'Espace Recrutement), `home_platform_preview_offer` (emplacement « [Titre de l'offre] » de l'aperçu) ; `home_slogan` : le français vient du logo, **le portugais et l'anglais sont des emplacements** à remplacer par les traductions validées (le slogan n'est affiché qu'en français en attendant).
- **Maquettes, étape 3 (candidats en colonnes)** : `candidats_offer_details`, `candidats_columns_label`, `candidats_columns_hint`, `candidats_columns_note`, `candidats_column_recu`, `candidats_column_preselectionne`, `candidats_column_entretien`, `candidats_column_retenu`, `candidats_column_refuse`, `candidats_column_empty`, `candidats_card_interview`, `candidats_card_refusal_sent`.
- **Le Portugal remplace la RDC** (textes repris des quatre pays ci-dessous, à valider dans les 3 langues) : `home_hero_subtitle`, `home_about_text` (« en Europe (France, Belgique, Portugal) et en Afrique (Angola) »), `footer_tagline`, `about_founder_p2`, `meta_desc_home`, `meta_desc_services`, `meta_desc_about`, `services_quote_text` (devis « en euros ou en kwanzas (AOA) » seulement, plus de devise à compléter), et la nouvelle clé `country_pt` (« Portugal »). La clé `country_cd` est retirée.
- **Quatre pays (textes du site vitrine)**, dans les 3 langues. Le français vient de la propriétaire ; le portugais et l'anglais sont des adaptations à valider :
  - modifiés : `home_hero_subtitle`, `home_about_text`, `home_final_cta_title`, `footer_tagline`, `about_founder_p2`, `about_founder_p3`, `services_quote_text`, `services_hero_subtitle` et `services_rec_deliverables` (formules « selon les modalités / la mission convenue(s) » allégées), `meta_title_home`, `meta_desc_home`, `meta_desc_services`, `meta_desc_about` (ne citaient que l'Angola) ;
  - nouveaux : `home_platform_title`, `home_platform_text`, `home_platform_btn` (section « Un espace en ligne pour vos recrutements »), `photo_ritatelma_alt`, `country_fr`, `country_be`.
  - Le bloc photo affiche maintenant `about_founder_subtitle` au lieu du texte fixe en portugais « Fundadora · Mwene Consulting ».

## Version 1

La v1 (site statique HTML/CSS/JS, toujours disponible sur la branche `main`) est documentée dans [docs/GUIDE-v1.md](docs/GUIDE-v1.md). Ce guide contient notamment la liste des tâches avant mise en ligne.
