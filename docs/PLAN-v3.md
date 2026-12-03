# Plan — Mwene Consulting v3, branche `v3`

## Contexte

La v2 (branche `v2-flask`, 14 étapes, voir `docs/PLAN-v2.md`) a construit le site vitrine trilingue et l'Espace Recrutement : comptes créés par un administrateur, offres, candidatures avec consentement, suivi par statuts, aide de l'IA (brouillon d'offre, analyse de CV) avec mode démo. Plusieurs manques sont notés dans `CLAUDE.md` (« Pas encore possible ») et dans le README : point d'entrée de production, `ProxyFix`, compteurs en mémoire, mot de passe impossible à changer, entreprises et comptes impossibles à modifier, durée de conservation des CV non fixée, aucun e-mail.

La v3 garde les mêmes principes : **plusieurs pays** (langue, devise, et maintenant fuseau horaire et durée de conservation), **tout texte en PT, FR et EN**, **l'IA ne décide jamais**, **isolation entre entreprises** (404 sur les données d'une autre), **rien d'inventé** sur l'entreprise.

### Décisions prises

- **Migrations** : Flask-Migrate (Alembic), ajouté dès l'étape 1. Chaque changement de modèle a sa migration. `create_all()` ne sert plus qu'aux tests.
- **Compteurs partagés** : Redis en production, adresse lue dans `RATELIMIT_STORAGE_URI`. Aucun hébergeur n'est choisi.
- **Supprimer une offre** : refusé tant qu'elle a des candidatures.
- **E-mails** : bibliothèque standard de Python (`smtplib`, `email.message`), sans nouvelle dépendance. Texte brut uniquement, jamais de HTML.
- **Fuseaux horaires** : module standard `zoneinfo`. On enregistre en UTC, on saisit et on affiche dans le fuseau de l'entreprise.

### Règles communes à chaque étape

- Une étape = un commit `feat:` (code + tests), puis un commit `docs:` (CLAUDE.md et README à jour), comme en v2. Chaque commit se fait après ton accord, sans push.
- Avant de commiter : `pytest` (tout au vert) et vérification dans le navigateur dans les 3 langues (`flask --app app run --debug --port 5001`).
- Tout nouveau texte est une clé dans `pt.json`, `fr.json` et `en.json`, et s'ajoute à la section « Textes à faire valider » du README.
- Toute nouvelle route d'administration porte `@admin_requis` (test : 403 pour un compte client). Toute route d'entreprise porte `@entreprise_requise` et passe par `_offres_de_mon_entreprise()` / `_candidats_de_mon_entreprise()` (test : 404 pour une autre entreprise, 403 pour un administrateur).
- Tout POST contient le jeton CSRF (test : 400 sans jeton).
- Un changement de modèle = une migration (`flask --app app db migrate -m "…"`), relue avant d'être commitée.

---

## Étape 1 — Préparer la mise en ligne (dans le code)

Découpée en deux commits, chacun testable seul.

### 1.1 Migrations avec Flask-Migrate

- **On construit** : Flask-Migrate relié dans `create_app()`, avec `render_as_batch=True` (SQLite ne sait pas modifier une colonne sans recréer la table). Une première migration reproduit exactement le schéma actuel (`countries`, `companies`, `users`, `job_offers`, `candidates`, `cv_analyses`, contrainte `compte_client_avec_entreprise`). `init-db` devient : appliquer les migrations (`upgrade`), puis ajouter les pays de départ. Pour la base de développement existante : `flask --app app db stamp head` (une seule fois, documenté).
- **Fichiers** : `requirements.txt` (`Flask-Migrate`), `app/__init__.py`, `migrations/` (créé par `flask db init`), `tests/test_migrations.py`, `CLAUDE.md` (section « Base de données »).
- **Tests** : une base vide + `upgrade` donne exactement les tables des modèles (comparaison automatique d'Alembic : aucune différence) ; `init-db` lancé deux fois ne crée pas de doublon ; `downgrade` puis `upgrade` fonctionne.
- **Sécurité** : aucune migration n'efface de données sans que ce soit écrit dans son nom et relu ensemble. Claude ne lit jamais la base pour vérifier une migration : il s'appuie sur les tests (base en mémoire).

### 1.2 Configuration de production

- **On construit** :
  - un point d'entrée `wsgi.py` : `app = create_app(ProductionConfig)`, utilisé plus tard par le serveur WSGI choisi avec l'hébergeur ;
  - **toutes les clés lues dans l'environnement** et vérifiées par `create_app()` en production (`RuntimeError` si une clé obligatoire manque) : `SECRET_KEY`, `HOTES_AUTORISES`, `RATELIMIT_STORAGE_URI`, `DATABASE_URL` (facultative : SQLite dans `instance/` par défaut), `ANTHROPIC_API_KEY` (facultative : mode démo) ;
  - **hôte de confiance** : `TRUSTED_HOSTS` de Flask 3.1, rempli à partir de `HOTES_AUTORISES` (liste séparée par des virgules). Une requête vers un autre hôte reçoit 400. Indispensable, car les liens complets (`_external=True` : sitemap, lien public des offres, et bientôt e-mails) utilisent l'hôte de la requête ;
  - **ProxyFix** : appliqué seulement si `NOMBRE_DE_PROXYS` (entier, défaut 0) est supérieur à 0, avec `x_for`, `x_proto` et `x_host` égaux à ce nombre. Une valeur trop grande permettrait à un visiteur de falsifier son adresse IP : la documentation l'explique ;
  - **compteurs partagés** : `RATELIMIT_STORAGE_URI` lue dans l'environnement ; en production, `memory://` est refusé. Dépendance `redis` ajoutée ;
  - en-tête `Strict-Transport-Security` en production seulement, `REMEMBER_COOKIE_SECURE`, `PREFERRED_URL_SCHEME = "https"`, durée de session (`PERMANENT_SESSION_LIFETIME`) ;
  - `.env.example` complété (noms des variables, jamais de valeurs).
- **Fichiers** : `app/config.py`, `app/__init__.py`, `app/securite.py` (commentaire ProxyFix à jour), `wsgi.py`, `.env.example`, `requirements.txt`, `tests/test_securite_http.py`, `tests/test_production.py`.
- **Tests** : production sans `SECRET_KEY`, sans `HOTES_AUTORISES` ou avec `memory://` → `RuntimeError` ; hôte inconnu → 400 ; avec `NOMBRE_DE_PROXYS=1`, la limite de connexion compte bien l'IP de `X-Forwarded-For` (deux IP différentes ont chacune leurs 5 essais) ; avec 0, l'en-tête est ignoré ; HSTS présent en production, absent en développement ; `DEBUG` faux. Les tests utilisent `monkeypatch.setenv` et un stockage `memory://` autorisé par une option de test, jamais un vrai Redis.
- **Sécurité** : pas de valeur de repli pour les secrets en production ; aucun secret dans le code ni dans les messages d'erreur (le message dit quelle variable manque, jamais sa valeur).

---

## Étape 2 — Mot de passe oublié et changement de mot de passe

- **On construit** :
  - `app/courriel.py` : `envoyer_email(destinataire, sujet, texte)`, une seule fonction pour tout envoi. Pour l'instant **mode démo uniquement** : l'e-mail est affiché dans le terminal (l'envoi réel arrive à l'étape 6). En production, le mode démo n'affiche jamais le contenu (il contiendrait un lien secret), seulement « e-mail non envoyé » ;
  - **changement de mot de passe** (connecté) : page « Mon compte », mot de passe actuel + nouveau deux fois, minimum `LONGUEUR_MIN_MOT_DE_PASSE` ;
  - **mot de passe oublié** : formulaire e-mail → toujours le même message (« si un compte existe, un e-mail a été envoyé »), puis lien `/<lang>/espace/reinitialiser/<jeton>` valable 1 heure ;
  - le jeton est signé avec `itsdangerous` (déjà installé) et contient une empreinte du `password_hash` actuel : il devient invalide dès que le mot de passe change (usage unique), sans table supplémentaire ;
  - colonne `User.version_session` : `get_id()` renvoie `"<id>-<version>"`, et `charger_compte()` refuse une version dépassée. Changer ou réinitialiser le mot de passe augmente la version : **toutes les autres sessions sont déconnectées**.
- **Fichiers** : `app/courriel.py`, `app/models.py` (+ migration), `app/securite.py`, `app/espace/routes.py`, `espace/mon-compte.html`, `espace/mot-de-passe-oublie.html`, `espace/reinitialiser.html`, lien « Mot de passe oublié ? » dans `connexion.html`, traductions, `tests/test_mot_de_passe.py`, fixture `courriels` dans `conftest.py` (capture les e-mails au lieu de les afficher).
- **Tests** : mauvais mot de passe actuel → 400 sans changement ; nouveau trop court → 400 ; e-mail inconnu et e-mail connu → même page, même code ; un seul e-mail envoyé, dans la langue de la page ; jeton valide → mot de passe changé ; jeton expiré, falsifié, ou déjà utilisé → refusé ; ancienne session déconnectée après le changement ; limite de tentatives ; CSRF.
- **Sécurité** : réponse neutre (on ne révèle pas quels e-mails ont un compte, même temps de réponse) ; `@limiter.limit` sur « oublié » (par IP **et** par e-mail visé) et sur la réinitialisation ; le jeton n'est jamais enregistré ni écrit dans les journaux ; la page de réinitialisation a `Referrer-Policy: no-referrer` et `Cache-Control: no-store` (le jeton est dans l'adresse) ; le lien est construit avec `_external=True`, sûr grâce à l'hôte de confiance de l'étape 1 ; `session.clear()` puis connexion après réinitialisation ; un compte désactivé (étape 3) ne peut pas réinitialiser.

---

## Étape 3 — Modifier ou désactiver une entreprise ou un compte, rouvrir ou supprimer une offre

### 3.1 Administration : entreprises et comptes

- **On construit** : pages de modification d'une entreprise (nom, pays) et d'un compte (e-mail, entreprise). Colonnes `Company.active` et `User.actif`. Désactiver plutôt que supprimer : rien n'est effacé, on peut réactiver. L'administrateur peut aussi envoyer à un compte un lien de réinitialisation (étape 2), jamais choisir son mot de passe.
- **Effets d'une désactivation** : un compte désactivé ne peut plus se connecter (`is_active` de Flask-Login) et ses sessions ouvertes sont coupées (`version_session` augmentée). Une entreprise désactivée : tous ses comptes sont bloqués, et la page publique de ses offres répond 404.
- **Fichiers** : `app/models.py` (+ migration), `app/espace/routes.py`, `espace/admin.html`, `espace/admin-entreprise.html`, `espace/admin-compte.html`, traductions, `tests/test_admin.py`.
- **Tests** : 403 pour un compte client sur chaque nouvelle route ; e-mail déjà pris → 400 ; compte désactivé → connexion refusée avec le message neutre, session ouverte coupée ; entreprise désactivée → ses comptes bloqués, ses offres publiques en 404, plus de candidatures possibles ; un administrateur ne peut pas se désactiver lui-même ; CSRF.
- **Sécurité** : `is_admin` jamais modifiable depuis le formulaire ; un compte client reste rattaché à une entreprise (contrainte existante) ; message de connexion neutre aussi pour un compte désactivé (on ne révèle pas son état).

### 3.2 Offres : rouvrir et supprimer

- **On construit** : bouton « Rouvrir » sur une offre fermée (POST) ; bouton « Supprimer » (POST + `data-confirm`), **refusé tant que l'offre a des candidatures** (message qui explique de supprimer d'abord les candidatures). Après suppression : redirection vers la liste des offres avec un message.
- **Fichiers** : `app/espace/routes.py`, `espace/offre.html`, traductions, `tests/test_offres.py`.
- **Tests** : rouvrir → la page publique accepte de nouveau les candidatures ; supprimer une offre sans candidature → 404 ensuite, y compris sur son adresse publique ; avec candidatures → refus (400 ou 409), rien supprimé ; isolation (404 pour une autre entreprise) ; 403 administrateur ; GET → 405 ; CSRF.
- **Sécurité** : passage obligatoire par `_mon_offre_ou_404()` ; jamais de CV orphelin (cas impossible grâce au refus).

---

## Étape 4 — Multi-pays

### 4.1 Gestion des pays dans l'administration

- **On construit** : page `admin/pays` : liste, ajout (code ISO 3166-1, langue par défaut, devise ISO 4217, fuseau par défaut), modification (langue, devise, fuseau ; le code ne change pas). Les validations de `Country` existantes sont réutilisées. Le nom du pays vient toujours des traductions (`country_<code>`) : si la clé manque, la page l'affiche clairement (« nom à ajouter dans les traductions ») au lieu d'inventer un nom. Pas de suppression d'un pays utilisé par une entreprise.
- **Fichiers** : `app/models.py` (+ migration : `Country.fuseau_par_defaut`), `app/espace/routes.py`, `espace/admin-pays.html`, traductions, `tests/test_pays.py`.
- **Tests** : 403 client ; code, devise ou fuseau invalide → 400 ; code en double → 400 ; changer la devise d'un pays ne modifie pas les offres existantes (la devise est copiée à la création) ; CSRF.

### 4.2 Fuseau horaire par entreprise

- **On construit** : `Company.fuseau_horaire` (nom IANA, ex. `Africa/Luanda`), proposé à partir du fuseau du pays, modifiable par l'administrateur. Une fonction `heure_locale(dt_utc, entreprise)` et un filtre Jinja affichent les dates (création des offres, candidatures, consentement) dans ce fuseau, avec son nom.
- **Fichiers** : `app/models.py` (+ migration avec valeur par défaut pour les entreprises existantes), `app/fuseaux.py`, templates de l'espace, `tests/test_fuseaux.py`.
- **Tests** : fuseau inconnu → 400 ; une date UTC s'affiche à la bonne heure locale (cas Luanda UTC+1 et un fuseau avec heure d'été).
- **Sécurité** : le fuseau est validé par `zoneinfo.available_timezones()`, jamais utilisé comme chemin de fichier.

### 4.3 Durée de conservation des CV par pays

- **On construit** : `Country.duree_conservation_mois` (facultative). Le texte de consentement remplace `[durée de conservation à compléter]` par `{duree}`, rempli avec la durée du pays de l'entreprise ; **tant qu'elle n'est pas fixée, la page publique garde le texte provisoire**. `VERSION_CONSENTEMENT` augmente. Commande `flask --app app purger-cv [--simulation]` : supprime les candidatures (et leurs fichiers, analyses, entretiens) plus anciennes que la durée du pays, avec la même méthode sûre que `supprimer_candidat` ; affiche seulement des nombres. Elle sera lancée chaque jour par une tâche planifiée de l'hébergeur (à régler à la mise en ligne).
- **Fichiers** : `app/models.py` (+ migration), `app/cv.py` ou `app/conservation.py`, `app/__init__.py` (commande), `candidature/offre.html`, traductions, `tests/test_conservation.py`.
- **Tests** : durée non fixée → rien supprimé, texte provisoire affiché ; candidature plus ancienne que la durée → supprimée avec son fichier ; plus récente → gardée ; `--simulation` ne supprime rien ; un pays sans durée n'est jamais purgé ; un échec d'effacement de fichier laisse la candidature (on réessaiera).
- **Sécurité / règles** : **aucune durée n'est inventée** : celle de l'Angola est fixée par la propriétaire (à faire valider aussi juridiquement). La commande n'affiche aucun nom ni e-mail.

---

## Étape 5 — Finition UI/UX de l'Espace Recrutement

Sans nouvelle bibliothèque : uniquement `style.css`, les templates et `main.js`. Plusieurs petits commits possibles (par groupe de pages).

- **On construit** :
  - **téléphone d'abord** : chaque page vérifiée à 360 px de large (tableaux en fiches, boutons d'au moins 44 px, formulaires sur une colonne, pas de défilement horizontal) ;
  - **clarté** : un titre `<h1>` unique par page, une action principale visible, fil d'Ariane et lien retour partout (macros de `_navigation.html`) ;
  - **messages après chaque action** : chaque POST réussi redirige avec un `flash` (créé, modifié, fermé, rouvert, supprimé, statut changé, analyse faite, mot de passe changé…) ;
  - **listes vides qui guident** : aucune offre → bouton « Créer votre première offre » ; aucun candidat → lien public de l'offre à partager ; administration sans entreprise → formulaire mis en avant ;
  - **cohérence avec le site vitrine** : mêmes couleurs, polices et boutons ; tableau de bord avec des raccourcis utiles (offres ouvertes, candidatures récentes) ;
  - **accessibilité** : lien « Aller au contenu », chaque champ avec son `<label>`, erreurs reliées aux champs (`aria-describedby`, `aria-invalid`), messages flash en `role="status"` ou `role="alert"`, focus visible, contrastes suffisants, `aria-current="page"` dans le menu, statuts jamais signalés par la seule couleur.
- **Fichiers** : `app/static/css/style.css` (section « Espace Recrutement »), `app/static/js/main.js`, `app/templates/espace/*.html`, `_navigation.html`, `candidature/*.html`, traductions, `tests/test_interface.py`.
- **Tests** : chaque page de l'espace × 3 langues répond 200 avec un seul `<h1>` ; chaque `<input>` visible a un `<label for>` ; chaque action POST réussie affiche un message flash traduit ; les listes vides affichent leur texte d'aide ; le lien « Aller au contenu » est présent. Vérification manuelle : outils de développement du navigateur en mode téléphone, navigation au clavier seul.
- **Sécurité** : aucune donnée personnelle ajoutée dans les adresses ou le JavaScript ; pas de `|safe` ; les confirmations restent doublées d'une vérification côté serveur.

---

## Étape 6 — E-mails automatiques

- **On construit** :
  - **envoi réel** dans `app/courriel.py` : SMTP avec STARTTLS (ou SSL), délai de 10 s, réglages lus dans l'environnement (`MAIL_SERVEUR`, `MAIL_PORT`, `MAIL_UTILISATEUR`, `MAIL_MOT_DE_PASSE`, `MAIL_EXPEDITEUR`). Sans `MAIL_SERVEUR` : **mode démo**, l'e-mail est affiché dans le terminal (destinataire, sujet, texte) ;
  - **confirmation au candidat** après sa candidature, dans la langue de la page où il a postulé (`consentement_langue`) ;
  - **alerte à l'entreprise** : un e-mail à chaque compte actif de l'entreprise, dans la langue du compte (nouvelle colonne `User.langue`, choisie dans « Mon compte », par défaut celle du pays). Il contient le titre de l'offre et un lien vers l'espace, **sans le CV ni l'e-mail du candidat** ;
  - les textes viennent des traductions (clés `email_*`), avec des remplacements limités (`{offre}`, `{entreprise}`, `{lien}`) faits par `str.replace`, jamais par `str.format`.
- **Fichiers** : `app/courriel.py`, `app/models.py` (+ migration `User.langue`), `app/candidature/routes.py`, `app/espace/routes.py` (« Mon compte »), `.env.example`, traductions, `tests/test_courriels.py`.
- **Tests** (aucun envoi réel : une fixture remplace `smtplib.SMTP` et fait échouer toute vraie connexion) : une candidature → 1 e-mail au candidat dans sa langue + 1 par compte actif de l'entreprise, dans leur langue ; compte désactivé → pas d'e-mail ; honeypot ou erreur de saisie → aucun e-mail ; échec SMTP → la candidature est quand même enregistrée, le journal note seulement le type d'erreur ; un nom contenant un retour à la ligne ne crée pas d'en-tête supplémentaire ; mode démo dans les 3 langues.
- **Sécurité** :
  - **pas de relais de spam** : n'importe qui peut saisir n'importe quelle adresse dans le formulaire, donc l'e-mail au candidat ne contient **aucun texte saisi par le visiteur** (ni son nom) : seulement le titre de l'offre et le nom de l'entreprise ; la limite de 10 candidatures par heure reste en place ;
  - texte brut, en-têtes construits avec `email.message.EmailMessage` (pas d'injection d'en-tête), retours à la ligne retirés du sujet ;
  - mot de passe SMTP jamais affiché ni journalisé ; en production, le mode démo n'affiche pas le contenu ;
  - l'envoi ne bloque jamais l'enregistrement (envoi après `commit`, erreurs attrapées).

---

## Étape 7 — Planification des entretiens

- **On construit** : modèle `Interview` (`interviews`) : `candidate_id`, `debut` (UTC), `duree_minutes`, `mode` (sur place / visio / téléphone), `lieu_ou_lien` (texte), `statut` (`prevu` / `annule`), `cree_le`. Sur la fiche du candidat : formulaire « Planifier un entretien » (date et heure **dans le fuseau de l'entreprise**, affiché à côté du champ), liste des entretiens, annulation. À l'enregistrement, un e-mail est envoyé au candidat dans sa langue, avec la date dans le fuseau de l'entreprise et son nom (ex. « 14:00, heure de Luanda (Africa/Luanda) »). Le statut du candidat **n'est pas changé automatiquement** : la personne le choisit elle-même.
- **Fichiers** : `app/models.py` (+ migration ; cascade depuis `Candidate`), `app/fuseaux.py` (conversion locale → UTC), `app/espace/routes.py`, `espace/candidat.html`, traductions, `tests/test_entretiens.py`.
- **Tests** : 14:00 à Luanda est enregistré 13:00 UTC ; une heure qui n'existe pas (passage à l'heure d'été) ou qui existe deux fois est refusée avec un message clair ; date passée → 400 ; durée hors limites → 400 ; e-mail envoyé avec la bonne heure et la bonne langue ; annulation → e-mail d'annulation ; isolation (404) ; 403 administrateur ; CSRF ; supprimer le candidat supprime ses entretiens ; statut inchangé.
- **Sécurité** : passage par `_mon_candidat_ou_404()` ; `lieu_ou_lien` limité en longueur, affiché échappé, envoyé en texte brut ; un lien de visio n'est jamais rendu cliquable sans vérifier qu'il commence par `https://`.

---

## Étape 8 — Courriers types (convocation, refus)

- **On construit** : deux modèles de courrier, **convocation** et **refus**, dans les 3 langues (clés `courrier_*`). Depuis la fiche du candidat : choisir le modèle et la langue (par défaut celle du candidat), voir le texte pré-rempli (nom, poste, entreprise, et pour la convocation la date, l'heure et le lieu du dernier entretien prévu), **le relire et le modifier**, puis l'envoyer. L'e-mail de convocation de l'étape 7 devient ce courrier. Un historique minimal `SentLetter` (`sent_letters` : candidat, type, langue, date, sans le texte) est affiché sur la fiche. Envoyer un refus **ne change pas le statut** (et changer le statut n'envoie rien).
- **Fichiers** : `app/courriers.py` (remplissage des modèles), `app/models.py` (+ migration), `app/espace/routes.py`, `espace/courrier.html`, `espace/candidat.html`, traductions, `tests/test_courriers.py`.
- **Tests** : chaque modèle × 3 langues contient les bonnes valeurs ; un nom de candidat contenant `{entreprise}` ou `{0.__class__}` reste tel quel (remplacement par liste fermée de clés) ; convocation sans entretien prévu → message clair ; texte modifié → c'est lui qui est envoyé ; texte vide ou trop long → 400 ; isolation ; 403 ; CSRF ; statut inchangé ; historique sans contenu.
- **Sécurité / règles** : texte brut, échappé à l'affichage ; aucun contenu juridique inventé : les textes sont à valider par la propriétaire ; l'IA n'écrit pas ces courriers (elle pourrait être ajoutée plus tard comme simple brouillon, jamais envoyé seul).

---

## Étape 9 (bonus) — Suivi de sa candidature par le candidat

- **On construit** : à la candidature, un jeton aléatoire (`secrets.token_urlsafe(32)`) est créé ; **seule son empreinte SHA-256** est enregistrée (`Candidate.suivi_empreinte`, unique). Le lien `/<lang>/suivi/<jeton>` est envoyé dans l'e-mail de confirmation (étape 6) et affiché sur la page « merci ». La page montre le titre de l'offre, l'entreprise, la date d'envoi, un **statut simplifié pour le candidat** (proposition : « reçue », « en cours d'examen », « entretien prévu » avec la date, « terminée »), et un bouton « Retirer ma candidature » qui supprime la candidature, le CV, l'analyse et les entretiens (droit à l'effacement, même méthode sûre que `supprimer_candidat`).
- **Fichiers** : nouveau blueprint `app/suivi/routes.py` (branché par `brancher_langue`), `app/models.py` (+ migration), `app/candidature/routes.py`, `suivi/candidature.html`, `candidature/merci.html`, traductions, `tests/test_suivi.py`.
- **Tests** : bon jeton → page avec le statut simplifié (jamais les notes, l'analyse de l'IA ni le libellé interne) ; jeton faux ou d'une candidature supprimée → 404 ; le jeton n'apparaît pas en clair dans la base ; retrait → candidature et fichier supprimés, puis 404 ; limite de requêtes ; CSRF sur le retrait ; `noindex, nofollow`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
- **Sécurité** : le jeton donne accès à une seule candidature, ne se devine pas, n'est jamais journalisé ; la purge de l'étape 4.3 rend le lien invalide ; **le choix des statuts montrés au candidat est à valider par la propriétaire** (un « refusé » affiché avant le courrier de refus serait maladroit).

---

## Vérification générale (à chaque étape)

1. `source .venv/bin/activate && pytest` : tous les tests passent (aucun appel réel à l'IA, aucun e-mail réel, aucun Redis réel).
2. `flask --app app db upgrade` sur la base de développement quand une migration est ajoutée.
3. `flask --app app run --debug --port 5001` : vérification dans les 3 langues, sur ordinateur et en mode téléphone.
4. Commit après ton accord, sans push.

## Points à décider ou faire valider par la propriétaire (rien d'inventé)

- la durée de conservation des CV pour l'Angola (et la mention dans la politique de confidentialité) ;
- les textes de tous les e-mails et courriers types, dans les 3 langues ;
- les statuts montrés au candidat sur sa page de suivi ;
- l'adresse d'expédition des e-mails et le service SMTP, avec l'hébergeur ;
- toutes les nouvelles traductions FR et EN (et PT, pour les textes nouveaux).
