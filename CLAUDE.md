# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projet

Application web Flask de Mwene Consulting, cabinet de conseil en RH pour les PME en Angola (branche `v3`, qui part de la v2 : `v2-flask`, tag `v2.0`). Elle comprend un site vitrine trilingue (PT par défaut, FR, EN) et un Espace Recrutement pour les entreprises clientes. Le plan de la v2 (14 étapes, terminées) est dans `docs/PLAN-v2.md`, celui de la v3 (9 étapes) dans `docs/PLAN-v3.md`. Les questions ouvertes pour la propriétaire sont dans `docs/QUESTIONS-v3.md`. `README.md` décrit le projet et son avancement.

## Commandes

- Activer l'environnement : `source .venv/bin/activate`
- Installer les dépendances : `pip install -r requirements.txt` (liste figée, produite par `pip freeze`)
- Lancer le site en développement : `flask --app app run --debug --port 5001`, puis ouvrir http://127.0.0.1:5001/. Sur Mac, il faut utiliser `--port 5001`, car le port 5000 (celui de Flask par défaut) est pris par AirPlay.
- Lancer tous les tests : `pytest`
- Lancer un seul fichier de tests : `pytest tests/test_app.py`
- Lister les routes : `flask --app app routes`
- Créer une migration après un changement de modèle : `flask --app app db migrate -m "…"` (à relire avant de commiter). Appliquer les migrations : `flask --app app db upgrade` (ou `init-db`). Claude ne lance **jamais** ces commandes sur la base de développement : il génère les migrations contre une base temporaire et laisse l'utilisateur les appliquer.
- Production : `wsgi.py` (`app = create_app(ProductionConfig)`), chargé par le serveur WSGI choisi avec l'hébergeur (non choisi).

## Architecture

- `app/__init__.py` : `create_app(config_class)` est la fabrique de l'application. Elle relie `db`, `login_manager`, `csrf` et `limiter` à l'application, enregistre les blueprints `vitrine`, `espace`, `candidature` et `seo`, choisit le dossier des CV (`DOSSIER_CV`, par défaut `instance/uploads/`), crée la redirection `/` → `/pt/` et les commandes `init-db` et `create-admin`. Elle rend disponibles dans tous les templates `t()`, `url_pour_langue()`, `url_canonique()`, `lang`, `langues`, `langue_par_defaut` et `annee`. Pages d'erreur traduites : 404 (`404.html`), 403, 413, 429 et 400 CSRF (`espace/erreur.html`). Leur langue vient de `langue_de_la_page_d_erreur()`. Sur la page publique d'une offre, `retour_vers_l_offre()` remplace le lien « Retour à la connexion » des erreurs 413, 429 et CSRF par « Retour à l'offre » (`url_retour`), et la 429 y affiche `candidature_too_many_text`. Un `@app.after_request` (`entetes_de_securite`) ajoute à **toutes** les réponses (pages, erreurs, redirections, fichiers statiques) `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` et `Referrer-Policy: strict-origin-when-cross-origin`.
- `app/config.py` : `DevelopmentConfig`, `TestConfig` et `ProductionConfig`. `SECRET_KEY` se lit dans l'environnement, jamais en dur. `SESSION_COOKIE_SAMESITE = "Lax"`, et `RATELIMIT_STORAGE_URI = "memory://"` (compteurs de tentatives en mémoire), `MAX_CONTENT_LENGTH = 6 Mo` (au-delà, 413 avant même la fin de la réception), `DOSSIER_CV` et `ANTHROPIC_API_KEY`. Cette dernière vaut `None` par défaut : `create_app()` la lit alors dans l'environnement, et une valeur vide donne le mode démo. `TestConfig` la fixe à `""` : les tests ne lisent jamais la variable d'environnement.
- `ProductionConfig` (point d'entrée `wsgi.py`) : `DEBUG = False`, `SESSION_COOKIE_SECURE` et `REMEMBER_COOKIE_SECURE`, `PREFERRED_URL_SCHEME = "https"`, `HSTS` (en-tête `Strict-Transport-Security` ajouté par `entetes_de_securite`) et **pas de clé de repli**. Comme les classes de `config.py` sont lues à l'import, les variables d'environnement sont lues dans `create_app()` (`SECRET_KEY_OBLIGATOIRE`, puis `_regler_production()` si `PRODUCTION`), qui lève `RuntimeError` en nommant la variable (jamais une valeur) :
  - obligatoires : `SECRET_KEY`, `HOTES_AUTORISES` (→ `TRUSTED_HOSTS` : un autre hôte reçoit 400, ce qui protège les liens `_external=True`), `RATELIMIT_STORAGE_URI` (Redis ; `memory://` est refusé, sauf avec `AUTORISER_COMPTEURS_EN_MEMOIRE`, réservé aux tests) ;
  - facultatives : `NOMBRE_DE_PROXYS` (0 par défaut ; si > 0, `ProxyFix(x_for, x_proto, x_host)` avec ce nombre, qui doit être **exact**, sinon un visiteur peut falsifier son IP), `DATABASE_URL` (SQLite dans `instance/` par défaut), `ANTHROPIC_API_KEY`.
  - `PERMANENT_SESSION_LIFETIME = 8 h` (dans `Config`) : un cookie de session plus ancien n'est plus accepté.
  - `wsgi.py` ne lit pas `.env` : les variables se définissent chez l'hébergeur. `.env.example` liste leurs noms.
- `app/vitrine/routes.py` : blueprint avec le préfixe `/<lang>`, branché sur la langue par `brancher_langue(vitrine)` (voir i18n). Chaque route passe `page=` pour indiquer le lien actif du menu.
- `app/espace/routes.py` : blueprint `espace` avec le préfixe `/<lang>/espace`, lui aussi branché par `brancher_langue`. Routes `connexion` (GET/POST), `tableau_de_bord` (`@login_required`), `deconnexion` (POST uniquement), les routes d'administration `admin` (GET), `creer_entreprise` et `creer_compte` (POST), toutes protégées par `@admin_requis`, et les routes des offres d'emploi (`offres`, `creer_offre`, `voir_offre`, `modifier_offre`, `fermer_offre`), du suivi des candidats (`candidats`, `voir_candidat`, `changer_statut_candidat`, `telecharger_cv`, `supprimer_candidat`) et de l'IA (`brouillon_nouvelle_offre`, `brouillon_offre`, `analyser_candidat`), protégées par `@entreprise_requise` (voir « Offres d'emploi », « Suivi des candidats » et les sections IA). Ces pages passent `page="espace"` : le lien « Espace client » (`nav_espace`) de l'en-tête y est actif. Ce lien mène au tableau de bord si `current_user.is_authenticated`, sinon à la connexion.
- `app/candidature/routes.py` : blueprint `candidature`, préfixe `/<lang>/offres`, branché par `brancher_langue`. Pages publiques, sans connexion : `voir_offre` (GET/POST, `/<identifiant>`) et `merci` (`/<identifiant>/merci`). Voir « Candidatures et CV ».
- `app/cv.py` : contrôle et stockage des CV (`lire_cv`, `enregistrer_cv`, `chemin_cv`, `supprimer_cv`), et lecture du texte avec pypdf (`extraire_texte_cv`).
- `app/ai.py` : aide de l'IA pour rédiger une offre (`proposer_brouillon`) et analyser un CV (`analyser_cv`), `appeler_ia`, mode démo. Voir « IA : brouillon d'offre » et « IA : analyse du CV ».
- `app/courriel.py` : `envoyer_email(destinataire, sujet, texte)`, **la seule fonction qui envoie un e-mail** (texte brut, `EmailMessage`, retours à la ligne retirés du sujet). Sans `MAIL_SERVEUR` : mode démo, l'e-mail est affiché dans le terminal ; en production, le mode démo n'affiche jamais le contenu (lien secret possible), seulement un avertissement dans le journal. Si `COURRIELS_CAPTURES` est une liste (tests uniquement, fixture `courriels`), les messages y sont rangés.
- `app/securite.py` : `login_manager` (Flask-Login), `csrf` (`CSRFProtect` de Flask-WTF, pour tous les POST de l'application), `limiter` (Flask-Limiter, par adresse IP), `LIMITE_CONNEXION = "5 per minute"`, `verifier_identifiants()` et les décorateurs `admin_requis` et `entreprise_requise`.
- `app/seo.py` : `/sitemap.xml` (les pages de `PAGES_INDEXEES` × 3 langues, avec `hreflang`) et `/robots.txt`. Les adresses sont complètes (`_external=True`) : aucun domaine n'est écrit en dur.
- `app/templates/` : `base.html` (le `<head>`, avec `canonical` et `hreflang` sur les pages indexables), `partials/header.html` et `footer.html`, `vitrine/*.html`, `espace/*.html` (connexion, tableau de bord, administration, offres : `offres.html`, `offre.html`, `offre-formulaire.html`, candidats : `candidats.html`, `candidat.html`, erreur ; `_navigation.html` contient les macros du fil d'Ariane, du lien retour, des messages flash et des erreurs de saisie), `candidature/offre.html` et `merci.html` (pages publiques), `404.html`, `sitemap.xml`.
- `app/static/` : `css/style.css` (repris de la v1, avec une section « Espace Recrutement » : cartes, badges de statut, tableaux en fiches sur téléphone) et `js/main.js` (menu mobile, retour en haut, fondus `.fade-in` → `.visible`, formulaire de contact, et `initConfirmations()` : un formulaire avec `data-confirm="…"` demande une confirmation avant l'envoi). Il n'y a pas d'i18n côté client.

### i18n (côté serveur)

- Les textes sont dans `translations/pt.json`, `fr.json` et `en.json`, qui doivent avoir **exactement les mêmes clés** (un test le vérifie). Tout nouveau texte demande une clé dans les trois fichiers.
- `app/i18n.py` : `t(cle, langue)` se replie sur `pt`, puis sur la clé elle-même. Dans les templates, `{{ t('cle') }}` utilise la langue de la page.
- La langue est le premier morceau de l'URL : `/pt/`, `/fr/`, `/en/`. Le sélecteur de langue est fait de simples liens (`url_pour_langue()` garde la page et les paramètres `?…`, **sauf ceux qui commencent par `_`** : `url_for()` les prendrait pour ses options `_anchor`, `_external`, `_scheme`…, et un visiteur pourrait modifier les liens produits).
- `brancher_langue(blueprint)` (dans `i18n.py`) : tout blueprint dont les adresses commencent par `/<lang>/` l'appelle. Elle retire la langue de l'URL, la range dans `g.lang` (une langue inconnue donne une 404), et fait réutiliser `g.lang` par `url_for('<blueprint>.…')`.
- `<title>` (`{% block title %}`) et la description (`{% set description = t('meta_desc_…') %}`) sont traduits avec les clés `meta_title_*` et `meta_desc_*`. Une page définit `{% set robots = "noindex, follow" %}` pour ne pas être indexée : elle n'a alors ni `canonical` ni `hreflang`, et ne doit pas figurer dans le sitemap. Les pages de l'espace privé utilisent `noindex, nofollow`.
- Jinja échappe le HTML : les valeurs de traduction ne doivent pas contenir de balises.
- Les fichiers JSON sont lus **une seule fois, au démarrage** (`TRADUCTIONS` dans `i18n.py`). Après une modification des traductions, il faut redémarrer `flask run` : le mode `--debug` ne recharge que les fichiers Python, pas les JSON. Les tests, eux, relisent les fichiers à chaque lancement de `pytest`.

### Formulaire de contact (`vitrine/contact.html` + `initContactForm` dans `main.js`)

- Envoi vers Formspree. L'identifiant vient de `data-formspree-id`. Tant qu'il vaut `YOUR_FORMSPREE_ID`, le formulaire affiche l'état `not-configured` au lieu d'envoyer.
- Les messages traduits sont passés à `main.js` par des attributs `data-msg-*` du formulaire.
- Les états sont des éléments `.form-state` d'id `state-<nom>` (`form`, `success`, `error`, `not-configured`), basculés par `showState()`. `#website` est un champ honeypot.
- Les champs `name`, `company`, `email` et `message` sont obligatoires, et les erreurs s'affichent dans `#error-<id>`.
- `?service=<valeur>` présélectionne `#service`. Les valeurs `recrutamento`, `organizacao-rh` et `formacao` des liens de la page Services doivent correspondre aux `<option>` (un test le vérifie). Les ancres `#recrutamento`, `#organizacao-rh` et `#formacoes` de la page Services sont liées depuis le pied de page.

### Espace Recrutement : connexion

- Tout formulaire POST de l'application doit contenir `<input name="csrf_token" type="hidden" value="{{ csrf_token() }}"/>`. Sans ce champ, il est refusé avec une erreur 400, et une page traduite s'affiche. Le formulaire de contact n'est pas concerné : il envoie ses données à Formspree.
- Les messages `flash()` et `login_manager.login_message` sont des **clés de traduction**, traduites au moment de l'affichage avec `t()`. Ce ne sont jamais des phrases.
- Connexion : un échec affiche un message neutre (`espace_login_error`), sans dire si c'est l'e-mail ou le mot de passe qui est faux. `verifier_identifiants()` calcule une empreinte factice quand l'e-mail est inconnu, pour que le temps de réponse soit le même. Le mot de passe n'est jamais renvoyé dans la page. En cas de succès, la session est vidée (`session.clear()`) avant `login_user()`, et on redirige **toujours** vers le tableau de bord : `?next=` est ignoré exprès (redirection ouverte).
- Déconnexion : en POST avec jeton CSRF uniquement, jamais par un simple lien.
- Limite de tentatives : `@limiter.limit(LIMITE_CONNEXION, methods=["POST"])`. Seuls les envois du formulaire comptent, et une fois la limite dépassée, même le bon mot de passe est refusé (429). En développement et en test, les compteurs sont en mémoire (remis à zéro au redémarrage) ; en production, ils sont dans Redis (`RATELIMIT_STORAGE_URI`), et l'IP du visiteur vient de `ProxyFix` (`NOMBRE_DE_PROXYS`).
- `User` hérite de `UserMixin`. `current_user` est disponible dans les templates.

### Mots de passe (v3, étape 2)

- **Sessions** : `User.get_id()` renvoie `"<id>-<version_session>"`, et `charger_compte()` refuse une version dépassée (ou un ancien cookie sans version). Tout changement de mot de passe passe par `User.changer_mot_de_passe()`, qui augmente `version_session` : **toutes les autres sessions sont déconnectées**. La route fait ensuite `session.clear()` puis `login_user()` pour garder la session en cours.
- **Mon compte** (`/espace/mon-compte`, `@login_required`, pour tous les comptes) : mot de passe actuel + nouveau deux fois (clés `compte_error_*`, `{min}` remplacé), limite `LIMITE_CHANGEMENT_MOT_DE_PASSE`. Les mots de passe ne sont jamais réaffichés.
- **Mot de passe oublié** (`/espace/mot-de-passe-oublie`) : **toujours la même réponse** (`oubli_sent_text`), que le compte existe ou non. Limites : `LIMITE_MOT_DE_PASSE_OUBLIE` par IP et `LIMITE_MOT_DE_PASSE_OUBLIE_PAR_EMAIL` par e-mail visé (`_cle_limite_email_vise`). L'e-mail part dans la langue de la page (`email_reset_*`, `{lien}` et `{minutes}` remplacés par `str.replace`).
- **Lien** `/espace/reinitialiser/<jeton>` : jeton signé par `itsdangerous` (`SEL_REINITIALISATION`), valable `DUREE_LIEN_REINITIALISATION` (1 h), contenant l'id et une empreinte du `password_hash` : il ne sert plus dès que le mot de passe change (usage unique), sans table. Jamais enregistré ni journalisé. Les réponses de cette page ont `Cache-Control: no-store` et `Referrer-Policy: no-referrer` (`_sans_cache_ni_referer`). Lien invalide, expiré ou déjà utilisé : 400 avec un seul message (`reset_invalid_text`). Après réinitialisation : `session.clear()`, connexion, tableau de bord. Le lien est construit avec `_external=True`, sûr en production grâce à `TRUSTED_HOSTS`.
- Limite connue : quand l'envoi réel existera (étape 6), envoyer un e-mail prend du temps ; l'envoi de ce lien doit rester invisible dans le temps de réponse (voir l'étape 6).

### Administration Mwene

- `@admin_requis` (dans `securite.py`) protège **chaque** route d'administration. Une personne non connectée est redirigée vers la connexion, et un compte non administrateur reçoit 403 (`abort(403)`, page traduite avec un lien vers le tableau de bord). Toute nouvelle route d'administration doit porter ce décorateur, et un test doit vérifier qu'un compte client reçoit 403.
- La page d'administration crée uniquement des **comptes clients** (`is_admin=False`, rattachés à une entreprise). Le champ `is_admin` du formulaire est ignoré. Les administrateurs Mwene se créent seulement avec `flask --app app create-admin`.
- Formulaires : en cas d'erreur, la page est réaffichée avec le code 400 et des messages traduits (clés `admin_error_*`), rien n'est enregistré, et la saisie est gardée **sauf le mot de passe**. En cas de succès, on redirige vers la page d'administration avec un message flash (redirection après POST : un rafraîchissement ne renvoie pas le formulaire).
- Un identifiant venant d'un formulaire passe par `_trouver(modele, identifiant)`, qui renvoie `None` s'il est absent, invalide ou inexistant.
- Les textes qui citent la longueur minimale du mot de passe contiennent `{min}`, remplacé à l'affichage par `LONGUEUR_MIN_MOT_DE_PASSE` (filtre `replace` dans le template).
- **Modifier / désactiver (v3, étape 3)** : `modifier_entreprise` (nom, pays ; la devise des offres existantes ne change pas), `activer_entreprise`, `modifier_compte` (e-mail ; entreprise seulement pour un compte client ; `is_admin` jamais), `activer_compte`, `envoyer_lien_reinitialisation`. Toutes `@admin_requis`, objet introuvable → 404 (`_entreprise_ou_404`, `_compte_ou_404`). Les POST d'activation prennent `actif=oui|non` (autre valeur → 400).
  - **On ne supprime pas, on désactive** : `Company.active`, `User.actif`. `User.is_active` (lu par Flask-Login) est faux si le compte **ou** son entreprise est désactivé : `verifier_identifiants()` répond alors comme pour un mauvais mot de passe (après le même calcul), `charger_compte()` ne reconnaît plus la session, `compte_du_jeton()` refuse le lien de réinitialisation, et « mot de passe oublié » n'envoie rien.
  - Désactiver (compte ou entreprise) ou changer l'entreprise d'un compte appelle `couper_les_sessions()` (`version_session` + 1) : une réactivation ne ressuscite pas les anciennes sessions.
  - Entreprise désactivée : `_offre_publique_ou_404()` répond 404 pour toutes ses offres (page, envoi, « merci »).
  - Un administrateur ne peut pas se désactiver lui-même (400, `admin_error_self_deactivation`). L'administrateur ne choisit jamais un mot de passe : il envoie un lien au titulaire (jamais affiché à l'administrateur).
- Deux entreprises peuvent porter le même nom. Chacun change son mot de passe dans « Mon compte » (voir « Mots de passe »).

### Offres d'emploi (étape 10)

- Modèle `JobOffer` (`job_offers`) : `titre`, `description`, `langue` (une des `LANGUES`), `salaire` facultatif (entier positif), `devise` (copiée du pays de l'entreprise à la création), `statut` (`ouverte` / `fermee`), `cree_le`, et `identifiant_public` aléatoire (`secrets.token_urlsafe`) pour l'adresse publique de l'étape 11 : on n'utilise jamais l'id numérique dans une adresse publique, car il se devine.
- **Isolation entre entreprises** : toute lecture d'offre passe par `_offres_de_mon_entreprise()` (filtre sur `current_user.company_id`) et `_mon_offre_ou_404()`. Une offre d'une autre entreprise répond **404** (et non 403, pour ne pas révéler qu'elle existe). N'utilisez jamais `db.session.get(JobOffer, …)` dans une route.
- `@entreprise_requise` : une personne non connectée est redirigée vers la connexion, un compte sans entreprise (administrateur Mwene) reçoit 403 avec le texte `offres_company_only_text`.
- L'entreprise et la devise viennent du compte connecté, jamais du formulaire. Seuls `titre`, `description`, `langue` et `salaire` sont modifiables. Fermer (`fermer_offre`) et rouvrir (`rouvrir_offre`, même adresse publique) une offre se font en POST avec jeton CSRF. `supprimer_offre` (POST, `data-confirm`) n'est possible que **sans candidature** : sinon 409 avec `offres_error_delete_has_candidates` (il faut supprimer chaque candidature avec son CV, ce qui évite tout CV orphelin). La page de l'offre (`_afficher_offre`) n'affiche le bouton que si elle n'a aucun candidat.
- Erreurs de saisie : page réaffichée avec le code 400 et les clés `offres_error_*` (`{max}` remplacé par la longueur maximale). Succès : redirection vers la page de l'offre avec un message flash.
- La page d'une offre ouverte affiche à l'entreprise son lien public (`candidature.voir_offre`, dans la langue de l'offre, `_external=True`).
- Pas encore possible : supprimer une offre qui a des candidatures (choix validé).

### Candidatures et CV (étape 11)

- Page publique `/<lang>/offres/<identifiant_public>` : l'offre est retrouvée par son identifiant aléatoire, jamais par son id (`/pt/offres/1` donne 404). Page en `noindex, nofollow`. Le titre et la description portent `lang="{{ offre.langue }}"`.
- Formulaire `multipart/form-data` : `nom`, `email`, `cv`, `consentement` (valeur `oui`, case jamais pré-cochée, à recocher après une erreur), honeypot `website` (rempli : redirection vers « merci » sans rien enregistrer), jeton CSRF.
- **Toutes les vérifications passent avant toute écriture.** En cas d'erreur : code 400, clés `candidature_error_*` (`{max}` remplacé), nom et e-mail gardés, ni fichier ni ligne en base. En cas de succès : fichier écrit, puis `Candidate` enregistré. Si la base échoue, le fichier est supprimé (pas de CV orphelin), puis redirection vers `merci`.
- Offre fermée : plus de formulaire (GET 200), et un envoi reçoit 410 sans rien enregistrer.
- `@limiter.limit(LIMITE_CANDIDATURE = "10 per hour", methods=["POST"])` : chaque envoi peut écrire 5 Mo sur le disque.
- **Règles des CV (`app/cv.py`)** :
  - nom en `.pdf` **et** contenu qui commence par `%PDF-`. Le `Content-Type` du navigateur est ignoré, et `accept` dans le HTML n'est pas un contrôle ;
  - au maximum `TAILLE_MAX_CV` = 5 Mo, sans jamais lire plus de 5 Mo + 1 octet ;
  - nom aléatoire `secrets.token_hex(16) + ".pdf"`, jamais celui du candidat. Création avec `O_EXCL` (pas d'écrasement), droits `600`, dossier en `700` ;
  - stockage dans `DOSSIER_CV`, **jamais dans `static/`** : un CV n'a pas d'adresse publique ;
  - tout accès à un fichier passe par `chemin_cv(nom)`, qui refuse un nom ne correspondant pas à `[0-9a-f]{32}\.pdf` (pas de `../`).
- Modèle `Candidate` (`candidates`) : `job_offer_id`, `nom`, `email` (minuscules), `cv_fichier` (unique), `statut` (une des `STATUTS_CANDIDAT`, voir « Suivi des candidats »), et la preuve du consentement : `consentement_le`, `consentement_version` (`VERSION_CONSENTEMENT`) et `consentement_langue`. **Toute modification de `candidature_consent_text` demande d'augmenter `VERSION_CONSENTEMENT`.** `__repr__` n'affiche ni le nom ni l'e-mail.
- Le texte de consentement contient `[durée de conservation à compléter]` : la durée est à fixer par la propriétaire, ne l'inventez pas.
- Un même candidat peut postuler deux fois. Un jeton CSRF expire après une heure : au-delà, le candidat voit la page « Session expirée » avec un lien vers l'offre.

### Suivi des candidats (étape 12)

- **Isolation** : un candidat n'a pas de `company_id`. `_candidats_de_mon_entreprise()` relie la table des candidats à celle des offres (`join(Candidate.offre)`) et filtre sur `JobOffer.company_id == current_user.company_id`. C'est le seul endroit où ce filtre est écrit. Toute route passe par `_mon_candidat_ou_404()` : un candidat d'une autre entreprise répond **404**. N'utilisez jamais `db.session.get(Candidate, …)` dans une route.
- Routes (toutes `@entreprise_requise`) :
  - `GET /offres/<id>/candidats` : la liste ;
  - `GET /candidats/<id>` : la fiche, avec la preuve du consentement ;
  - `POST /candidats/<id>/statut` ;
  - `GET /candidats/<id>/cv` ;
  - `POST /candidats/<id>/supprimer`.

  Les POST demandent un jeton CSRF, et la suppression par un simple lien répond 405.
- Statuts `STATUTS_CANDIDAT` = `recu`, `preselectionne`, `entretien`, `retenu`, `refuse`, avec les libellés `candidats_status_<statut>` et une classe CSS `badge--<statut>`. **Tous restent possibles dans n'importe quel ordre** (choix validé) : la personne décide et peut corriger. Une valeur hors de la liste reçoit 400 (`candidats_error_status`), sans rien modifier. L'IA ne change jamais un statut.
- **Téléchargement du CV : toujours en pièce jointe, jamais affiché** :
  - `send_file(..., as_attachment=True, mimetype="application/octet-stream")` : avec `application/pdf`, Firefox l'ouvrirait dans son lecteur même en pièce jointe ;
  - en-têtes `Cache-Control: no-store` et `Content-Security-Policy: default-src 'none'; sandbox`, sans ETag ni requête conditionnelle ;
  - nom proposé `cv-<id>-<secure_filename(nom)>.pdf` ;
  - chemin obtenu par `chemin_cv()`, et 404 si le fichier manque.

  Ne passez jamais à `inline`.
- **Suppression (droit à l'effacement)** : `delete` + `flush`, puis `supprimer_cv()`, puis `commit`. Si l'effacement du fichier échoue, `rollback` : la candidature reste et on peut réessayer. On n'a jamais de CV sur le disque sans sa candidature. La confirmation passe par `data-confirm` (`main.js`), mais la protection réelle est côté serveur.
- La page d'une offre affiche `candidats_count` (`{n}` remplacé) et un lien vers la liste.
- Pas encore possible : chercher ou trier les candidats, supprimer automatiquement les CV après la durée de conservation, garder un historique des changements de statut.

### IA : brouillon d'offre (étape 13)

- Bouton « Proposer un brouillon » dans `offre-formulaire.html`. C'est un second bouton du même formulaire, avec `formaction` et `formnovalidate`, placé après « Enregistrer » pour que la touche Entrée enregistre. Il envoie le formulaire vers `brouillon_nouvelle_offre` (`POST /offres/nouvelle/brouillon`) ou `brouillon_offre` (`POST /offres/<id>/modifier/brouillon`, avec `_mon_offre_ou_404`). Les deux routes sont `@entreprise_requise`, demandent un jeton CSRF et réaffichent le formulaire avec la description remplie. **Rien n'est enregistré** : un message (`ia_draft_label` ou `ia_demo_label`, et `ia_draft_review`) rappelle de relire avant d'enregistrer. La description est facultative pour un brouillon : elle sert de notes.
- **Mode IA** (clé présente) : `appeler_ia(consignes, message, schema=None)` est **la seule fonction qui appelle l'API**. Elle utilise le modèle `claude-haiku-5-5` (choisi par l'utilisateur), `output_config={"effort": "low"}` (plus `format` en `json_schema` si un `schema` est donné), `max_tokens` 4000, un délai de 60 s, un seul nouvel essai et **aucun outil**. Elle rejette `stop_reason` ≠ `end_turn` (refus, texte coupé) et une réponse vide (`ErreurIA`). En cas d'erreur : code 502, `ia_error_failed`, saisie gardée. Le journal du serveur ne garde que le type d'erreur, jamais la clé ni le contenu. Un brouillon plus long que `LONGUEUR_MAX_DESCRIPTION` est refusé, jamais coupé.
- **Consignes (`CONSIGNES`)** : ne rien inventer sur l'entreprise (mettre `[to be completed]` dans la langue demandée), texte simple sans Markdown ni HTML, aucune discrimination. **Prompt injection** : les notes sont placées entre `<notes>…</notes>` dans le message utilisateur, et `</notes>` y est remplacé par `[/notes]`. Les consignes ne contiennent jamais de texte saisi.
- **Mode démo** (pas de clé) : `_brouillon_demo()` construit le texte avec les clés `ia_demo_*`, dans la langue de l'offre, avec des `[à compléter]`. La page affiche « Mode démo — texte généré sans IA » (`ia_demo_label`), et le formulaire l'annonce dès l'ouverture (`ia_draft_hint_demo`). Aucun appel, aucun compteur.
- **Limite** : `limiter.shared_limit(LIMITE_IA = "20 per hour", scope="ia-brouillon")`, avec `key_func` = l'entreprise (tous ses comptes et les trois routes de `ENDPOINTS_IA` ensemble : les deux brouillons et l'analyse de CV ; le `scope` garde son nom historique). `exempt_when` couvre le mode démo et les visiteurs sans entreprise. Avec `deduct_when` sur `g.ia_appelee`, seuls les vrais appels sont décomptés, une demande sans titre ne compte pas. Au-delà de la limite, le gestionnaire 429 de `create_app()` appelle `reponse_limite_ia()`, qui réaffiche le formulaire avec `ia_error_too_many` et la saisie (ou la fiche du candidat pour une analyse).
- **Clé** : `ANTHROPIC_API_KEY` dans `.env`. La commande `flask` charge `.env` grâce à `python-dotenv`, et il n'y a pas de `load_dotenv()` dans le code. Ne demandez jamais la clé et ne lisez pas `.env`. **À la mise en ligne**, le point d'entrée de production ne passe pas par la commande `flask` : il faudra définir `ANTHROPIC_API_KEY` dans l'environnement du serveur, ou appeler `load_dotenv()` dans ce point d'entrée. Sans clé, le site reste en mode démo.

### IA : analyse du CV (étape 14)

- Carte « Analyse du CV » (`id="analyse"`) dans `candidat.html`, avec un formulaire vers `analyser_candidat` (`POST /candidats/<id>/analyser`, `@entreprise_requise`, `@limite_ia`, jeton CSRF, `_mon_candidat_ou_404`). En GET : 405.
- **Lecture du PDF** : `extraire_texte_cv()` (`app/cv.py`, avec pypdf). Au plus `MAX_PAGES_ANALYSE` = 10 pages et `MAX_CARACTERES_ANALYSE` = 20 000 caractères : au-delà, refus (`analyse_error_too_long`, `{pages}` et `{caracteres}` remplacés), jamais de texte coupé. PDF protégé ou abîmé : `analyse_error_unreadable` ; sans texte (scanné) : `analyse_error_no_text`. Ces cas répondent **422**, sans appel à l'IA et sans être décomptés.
- **Mode IA** : `analyser_cv()` envoie `CONSIGNES_ANALYSE` (+ la langue de l'offre, seule partie variable, venue du serveur) et demande le format `SCHEMA_ANALYSE` : exactement `summary`, `matching_points`, `missing_points`. `verifier_reponse_analyse()` revérifie tout côté serveur (JSON, champs exacts, au plus `MAX_POINTS_ANALYSE` = 8 points de `MAX_LONGUEUR_POINT` = 300 caractères, résumé de `MAX_LONGUEUR_RESUME` = 2000 caractères au plus) : hors format, `ErreurIA` → 502 `analyse_error_failed`.
- **Ni note, ni classement, ni recommandation, ni changement de statut.** Les consignes l'interdisent, le schéma ne le permet pas, et la route ne touche jamais `candidat.statut` (un test le vérifie). Aucune caractéristique personnelle (âge, sexe, origine…) ne doit être mentionnée.
- **Prompt injection** : les consignes sont seulement dans le message système. Le message utilisateur contient l'offre entre `<offer>…</offer>` puis le CV entre `<cv>…</cv>`. `neutraliser_balises()` remplace toute balise `<cv>`, `</cv>`, `<offer>`, `</offer>` du texte (casse et espaces quelconques, par exemple `</ CV >`) par `[cv]`, `[/cv]`… L'IA n'a aucun outil.
- **Mode démo** (pas de clé) : `_analyse_demo()` cherche les mots de 5 lettres ou plus de l'offre dans le CV (clés `analyse_demo_*`) et affiche le début du texte. Aucun appel, aucun compteur.
- **Enregistrement** : modèle `CvAnalysis` (`cv_analyses`) : `candidate_id` (unique), `resume`, `points_correspondants` et `points_manquants` (JSON), `mode` (`ia` / `demo`), `langue`, `genere_le`. **Une seule analyse par candidat** : la nouvelle remplace l'ancienne. Supprimer le candidat supprime son analyse (`cascade="all, delete-orphan"`). `__repr__` n'affiche aucun contenu.
- **Affichage** : toujours la mention `analyse_label_ia` (« Généré par IA — à vérifier ») ou `analyse_label_demo`, et `analyse_human_decides`. Le contenu est échappé par Jinja (jamais `|safe`) et porte `lang="{{ analyse.langue }}"`. Succès : flash `analyse_done` et redirection vers la fiche (`#analyse`).
- Pas encore possible : garder l'historique des analyses, analyser un CV scanné (pas d'OCR).

### Tests

- `tests/conftest.py` fournit les fixtures `app` (`create_app(TestConfig)`), `client` et `courriels` (liste des `EmailMessage` « envoyés » : aucun e-mail réel ni affiché). `app` place `DOSSIER_CV` dans le `tmp_path` de pytest : les tests n'écrivent jamais dans le vrai `instance/`.
- `test_migrations.py` (migrations conformes aux modèles, `init-db`), `test_mot_de_passe.py` (changement, oubli, réponse neutre, lien expiré / falsifié / déjà utilisé, sessions déconnectées, limites, en-têtes), `test_modifier_desactiver.py` (403 client sur chaque route d'administration, modification et désactivation d'entreprise et de compte, sessions coupées, offres publiques en 404, lien de réinitialisation, rouvrir et supprimer une offre, isolation, CSRF), `test_production.py` (variables obligatoires, hôte de confiance, HSTS, ProxyFix et limite par IP, avec `ProductionDeTest` : compteurs en mémoire et `DATABASE_URL=sqlite://`, jamais Redis ni la vraie base), `test_i18n.py` (traductions), `test_vitrine.py` (chaque page × chaque langue, 404, menu, formulaire), `test_seo.py` (sitemap, robots, titres, hreflang), `test_models.py` (`Country`, `init-db`), `test_comptes.py` (`Company`, `User`, mots de passe, `create-admin`), `test_espace.py` (connexion, déconnexion, CSRF, limite de tentatives), `test_admin.py` (403 pour un compte client, création d'entreprise et de compte, erreurs de saisie, CSRF), `test_securite_http.py` (`ProductionConfig` et refus de démarrer sans `SECRET_KEY`, en-têtes de sécurité), `test_offres.py` (isolation entre entreprises en lecture et en modification, 403 pour un administrateur, saisie invalide, CSRF, modèle `JobOffer`), `test_candidature.py` (page publique, consentement, faux PDF, taille, 413, offre fermée, honeypot, CSRF, nom de fichier piégé, droits du fichier, pas de fichier orphelin, limite d'envois), `test_suivi_candidats.py` (isolation de la liste, de la fiche, du statut, du CV et de la suppression, 403 pour un administrateur, statut invalide, CSRF, en-têtes du téléchargement, nom piégé, effacement du fichier, échec d'effacement), `test_ia.py` (mode démo dans les 3 langues, message envoyé à l'IA, erreurs, isolation, CSRF, limite par entreprise, paramètres de `appeler_ia()` avec un faux client), `test_analyse_cv.py` (balises neutralisées, fausse instruction dans le CV, réponse hors format rejetée, HTML affiché comme du texte, statut jamais modifié, mode démo, PDF illisible / scanné / trop long, isolation, 403, CSRF, cascade à la suppression, limite partagée avec les brouillons).
- **Aucun appel réel à l'IA dans les tests** : la fixture automatique `interdire_appels_reels` de `test_ia.py` et de `test_analyse_cv.py` fait échouer toute création de `anthropic.Anthropic`. Le mode IA se teste avec `app.config["ANTHROPIC_API_KEY"] = "cle-factice"` et `monkeypatch.setattr(ai, "appeler_ia", …)`. Pour tester une variable d'environnement, utilisez `monkeypatch.setenv` / `monkeypatch.delenv`.
- La protection CSRF reste **activée** pendant les tests : un test qui envoie un formulaire récupère d'abord le jeton dans la page (voir `jeton()` dans `test_espace.py`). Les compteurs de Flask-Limiter repartent de zéro à chaque test, car chaque test crée sa propre application.
- Pour comparer un texte traduit au HTML, utilisez `markupsafe.escape(t(...))`, car Jinja échappe les apostrophes.
- Avec SQLAlchemy 2, rattacher un objet à une relation (`User(company=entreprise)`) ne l'ajoute **pas** à la session : il faut un `db.session.add()` explicite. On peut lancer `pytest -W error::sqlalchemy.exc.SAWarning` pour transformer les avertissements de SQLAlchemy en erreurs.

### Base de données

- Flask-SQLAlchemy, avec `db = SQLAlchemy()` défini dans `app/models.py` et relié à l'application par `db.init_app(app)` dans `create_app()`.
- Adresse de la base (`SQLALCHEMY_DATABASE_URI` dans `config.py`) : `sqlite:///mwene.db` en développement (Flask-SQLAlchemy place un chemin relatif dans `instance/`, donc `instance/mwene.db`), et `sqlite://` (en mémoire) pour les tests.
- Les clés étrangères sont vérifiées : SQLite ne le fait pas par défaut, donc un écouteur d'événement de `models.py` envoie `PRAGMA foreign_keys=ON` à chaque connexion. Ne le retirez pas : il empêche de rattacher un compte à une entreprise inexistante.
- **Migrations (Flask-Migrate / Alembic)** : dossier `migrations/` (chemin absolu `DOSSIER_MIGRATIONS` dans `app/__init__.py`), `render_as_batch=True` (SQLite recrée la table pour modifier une colonne). Identifiants courts et lisibles : `0001`, `0002`… (`rev_id`). La migration `0001` reproduit exactement le schéma de la v2. **Tout changement de modèle demande une migration**, générée contre une base temporaire (jamais la base de développement), puis relue. `tests/test_migrations.py` vérifie que `upgrade` donne exactement les tables des modèles (`compare_metadata`) : un modèle modifié sans migration fait échouer ce test. `migrations/env.py` appelle `fileConfig(..., disable_existing_loggers=False)` pour ne pas couper les journaux de l'application.
- `flask --app app init-db` applique les migrations (`upgrade`) et ajoute les pays de `PAYS_INITIAUX` (uniquement l'Angola). Elle peut être relancée sans risque. Une base créée avant les migrations (par `create_all()`, sans table `alembic_version`) est refusée avec un message : il faut d'abord lancer une fois `flask --app app db stamp 0001`. Les tests, eux, créent les tables avec `create_all()` (fixture `app`).
- `flask --app app create-admin --email …` crée un administrateur Mwene (`is_admin`, sans entreprise). Le mot de passe est demandé deux fois sans être affiché. Il n'est volontairement pas accepté en option, pour ne pas rester dans l'historique du terminal. C'est à l'utilisateur de lancer cette commande lui-même : Claude ne doit ni choisir ni connaître ce mot de passe.
- Modèle `Country` : `code` (ISO 3166-1, 2 majuscules, unique), `langue_par_defaut` (une des `LANGUES`) et `devise` (ISO 4217, 3 majuscules). Des `@validates` refusent les valeurs mal formées. Le nom du pays n'est pas stocké : `nom(langue)` lit la clé `country_<code en minuscules>` dans les traductions. Ajouter un pays demande donc une ligne en base et cette clé dans les 3 fichiers JSON, sans modifier le code.
- Modèles `JobOffer`, `Candidate` et `CvAnalysis` : voir « Offres d'emploi », « Candidatures et CV » et « IA : analyse du CV ». Les tables `job_offers` (étape 10), `candidates` (étape 11) et `cv_analyses` (étape 14) sont nouvelles : sur une base existante, relancez `flask --app app init-db` pour les créer.
- Modèles `Company` (`nom` obligatoire, `country` obligatoire) et `User` :
  - `email` est unique et toujours enregistré en minuscules et sans espaces (`@validates`), pour que `Ana@X.com` et `ana@x.com` soient le même compte ;
  - `password_hash` est une empreinte scrypt (`werkzeug.security`), jamais le mot de passe. Passez toujours par `set_password()` (minimum `LONGUEUR_MIN_MOT_DE_PASSE` = 12 caractères) et `check_password()` ;
  - `__repr__` n'affiche pas l'empreinte ;
  - une contrainte de la base (`compte_client_avec_entreprise`) impose qu'un compte non administrateur ait une `company_id` : pas de compte client sans entreprise.
- Tests : la fixture `app` crée les tables avant chaque test et les supprime après. Elle n'ouvre le contexte d'application que pour ces deux opérations : s'il restait ouvert, les requêtes du client de test le réutiliseraient et partageraient le même `g` (donc `g.lang`). Dans un test qui utilise `db.session`, ouvrez `with app.app_context():` (voir la fixture `contexte` de `test_models.py` et `test_comptes.py`). Les mots de passe des tests sont des valeurs factices.
- Le fichier `.db` et le dossier `instance/` ne doivent jamais être commités (ils sont dans `.gitignore`). Ne lisez pas les fichiers `.db` (règle de `.claude/settings.json`).

## Règles

- Tout texte visible existe en PT, FR et EN.
- Le site doit pouvoir fonctionner pour plusieurs pays (pays, langue, devise).
- L'IA aide mais ne décide jamais à la place d'un humain.
- Les CV sont des données personnelles : consentement obligatoire, et accès limité à l'entreprise concernée.
- Ne jamais lire, ouvrir ni inspecter la base de données ou les fichiers du dossier `instance/` (base SQLite, CV envoyés), par aucun moyen : outil de lecture, `cat`/`head`/`strings`, script ou commande Python (`python -c`, `flask shell`), `sqlite3`, copie du fichier… sans l'accord explicite de l'utilisateur, demandé à chaque fois. Les règles `deny` de `.claude/settings.json` et le hook `.claude/hooks/proteger_instance.py` (qui bloque toute commande Bash contenant `instance/` ou `.db`) ne bloquent qu'une partie de ces moyens : cette règle s'applique même quand aucun outil ne l'empêche. Conséquence pratique du hook : une commande qui mentionne seulement ces textes, par exemple un message de commit ou un `grep`, est bloquée elle aussi. Il faut alors la reformuler, sans chercher à contourner le hook. Reste permis : lancer l'application et ses commandes (`flask run`, `flask init-db`), qui utilisent la base sans en afficher le contenu, et les tests, qui utilisent une base en mémoire.
- N'inventez aucune information sur l'entreprise : ni témoignages, ni logos clients, ni statistiques, ni coordonnées, ni prix. Les textes provisoires comme `[E-mail profissional a completar]` (`.contact-placeholder` dans `vitrine/contact.html`) sont volontaires, en attendant les vraies informations de la propriétaire.
- Les traductions FR/EN nouvelles sont à faire valider par la propriétaire (voir la section du README « Textes à faire valider »).

## Façon de travailler

- L'utilisateur est étudiant : explique chaque changement simplement avant de le faire.
- Avance par petites étapes, chacune testable seule.
- Demande son accord avant de modifier un fichier, de faire un commit ou un push.
- N'invente jamais d'informations (coordonnées, témoignages, chiffres, prix).
- Réponds en français.
