# Plan — finalisation de la v3

Branche `v3`. Les réponses de la propriétaire ne sont pas encore arrivées : chaque choix ci-dessous est **provisoire**. Il est fait pour être facile à changer (une constante, une clé de traduction ou une liste), et il est noté dans `docs/QUESTIONS-v3.md`, dans une nouvelle section « Choix provisoires à valider ».

## Règles pour chaque point

- Toutes les règles de `CLAUDE.md`. Il n'y a jamais de lecture de `instance/`, de la base ni de `.env`.
- Les migrations sont générées contre une base temporaire (dans le scratchpad), puis relues. Elles ne sont **jamais** appliquées à ta base.
- Chaque texte existe en 3 langues (PT, FR, EN), et chaque nouveau texte est ajouté à « Textes à faire valider » dans le README.
- Chaque point a ses tests, y compris l'isolation entre entreprises et le 403 quand ils s'appliquent.
- Avant chaque commit : `pytest -q -W error::sqlalchemy.exc.SAWarning` doit être vert.
- Un commit par point (code, tests et docs : `docs/ARCHITECTURE.md`, README, QUESTIONS), puis un push sur `origin/v3`.
- Les nouvelles migrations sont prévues dans cet ordre : `0009` (historique), `0010` (champs des offres), `0011` (date de la dernière action).

---

## Point 0 — Alléger CLAUDE.md

- Nouveau fichier `docs/ARCHITECTURE.md`, qui reprend **tout** le détail actuel de CLAUDE.md (architecture fichier par fichier, i18n, formulaire de contact, connexion, e-mails, mots de passe, administration, offres, candidatures, suivi, multi-pays, entretiens, courriers, IA, interface, tests, base de données), dans le même ordre et avec les mêmes titres.
- Le nouveau `CLAUDE.md` (environ 60 lignes) contient :
  - le projet, en 3 lignes ;
  - les commandes, inchangées ;
  - une architecture courte : un tableau « fichier → rôle » et les invariants à ne jamais casser (isolation par `_…_de_mon_entreprise()`, CSRF, `t()` et les 3 fichiers JSON, CSP sans style ni script en ligne, CV jamais dans `static/`, `supprimer_candidature()`, un seul envoi d'e-mail par `envoyer_email()`, l'IA ne décide jamais) ;
  - les règles et la façon de travailler, inchangées ;
  - **quand lire `docs/ARCHITECTURE.md`** : avant de modifier un module, d'ajouter une route, un modèle, une migration ou un texte, ou d'écrire un test (lire la section du module concerné).
- Vérification que rien n'est perdu : un petit script (dans le scratchpad, pas dans le projet) vérifie que chaque phrase de l'ancien CLAUDE.md se retrouve dans `CLAUDE.md` ou dans `docs/ARCHITECTURE.md`.
- Pas de test pytest : c'est de la documentation.

## Point 1 — Les deux défauts de l'audit

- **E-mails d'entretien et d'annulation** : déjà corrigés par `3e96603` (« 14:00 (heure de Luanda) »). Je vérifie que l'annulation et la convocation sont bien testées dans les 3 langues. Si un test manque, je l'ajoute.
- **Pages légales** : il reste une phrase en portugais écrite en dur dans `vitrine/confidentialite.html` (« O serviço de envio de formulário deve ser identificado antes da publicação. »). Elle devient la clé `privacy_form_service_pending`. Le PT reste identique, et le FR et l'EN sont traduits sans changer le sens.
- En plus (même défaut, texte en dur) : le libellé « Ne pas remplir » des champs honeypot (`contact.html`, `candidature/offre.html`) devient une clé `honeypot_label`. Ces champs sont invisibles, mais les lecteurs d'écran peuvent les lire.
- **Test** : les gabarits `confidentialite.html` et `mentions-legales.html` ne contiennent aucun texte hors de `t()`. Les deux pages × 3 langues ne contiennent plus la phrase portugaise en FR ni en EN.

## Point 2 — Historique des actions

**Modèle `ActionLog` (table `historique_actions`, migration `0009`)** :

| Colonne | Contenu |
|---|---|
| `id`, `quand` | Date en UTC |
| `company_id` | Obligatoire, sert à l'isolation |
| `compte_id` | Le compte **réel** qui a agi (un administrateur en mode consultant aussi). Vide pour le candidat (retrait) et pour le système (purge, fermeture automatique). |
| `job_offer_id` | Facultatif, `ON DELETE SET NULL` |
| `candidate_id` | Facultatif, `ON DELETE SET NULL` : quand la candidature est supprimée, l'entrée reste, sans lien. |
| `action` | Un code d'une **liste fermée** `ACTIONS_HISTORIQUE` |
| `detail` | Un code d'une liste fermée selon l'action (nouveau statut, type de courrier, `avec_email` / `sans_email`), **jamais un texte saisi** |

- Il n'y a **aucune donnée personnelle** : ni nom, ni e-mail, ni texte. Un `@validates` refuse toute valeur hors liste, et `__repr__` n'affiche que des codes.
- **Actions enregistrées** :
  - offre : créée, modifiée, fermée, rouverte, fermée automatiquement (point 4) ;
  - candidature : reçue, statut changé (+ nouveau statut), CV téléchargé, analyse lancée, entretien planifié / annulé, courrier envoyé (+ type), retirée par le candidat, supprimée, supprimée par la purge.
- **Fonction unique** : `noter_action(action, offre=…, candidat=…, detail=…)` (dans `app/historique.py`). Elle ajoute l'entrée à la session **dans la même transaction** que l'action : une action annulée (`rollback`) ne laisse pas d'entrée.
- `supprimer_candidature()` ajoute l'entrée « candidature supprimée » (auteur, offre, sans candidat). Les anciennes entrées de la candidature restent, sans lien vers elle.
- **Affichage** : une carte « Historique » (`id="historique"`) sur la fiche du candidat et sur la page de l'offre (les 50 dernières entrées, de la plus récente à la plus ancienne) : date (`date_heure`), auteur, action traduite (`historique_action_<code>`).
- **Auteur affiché (choix provisoire)** :
  - l'e-mail du compte de l'entreprise (c'est un collègue, pas un candidat) ;
  - « Consultant Mwene » pour un administrateur ;
  - « Le candidat » ou « Automatique » sinon.

  On n'enregistre que l'id du compte : l'affichage se change sans migration.
- **Isolation** : la lecture passe par `_historique_de_mon_entreprise()` (filtre sur `company_id`), seul endroit où ce filtre est écrit.
- **Tests** :
  - chaque action crée la bonne entrée ;
  - aucune entrée ne contient le nom, l'e-mail ni un texte du candidat (y compris un nom piégé) ;
  - l'entrée reste après la suppression, sans lien ;
  - un rollback ne laisse pas d'entrée ;
  - une autre entreprise ne voit pas l'historique (404 sur la fiche et l'offre) ;
  - un administrateur sans mode consultant reçoit 403 ;
  - l'affichage est vérifié dans les 3 langues ;
  - la migration est conforme aux modèles.

## Point 3 — Accès consultant pour les administrateurs Mwene

- **Une seule fonction décide de l'entreprise** : `entreprise_courante()` (dans `securite.py`) :
  - compte client : **toujours** son entreprise. La session est ignorée, donc l'isolation ne change pas ;
  - administrateur : l'entreprise dont l'id est dans `session["consultant_entreprise"]`, seulement si elle est **active**. Sinon `None`, et la clé est retirée.
- Tous les `current_user.company_id` / `current_user.company` des routes de l'Espace, de `__init__.py` (limite de l'IA, 429) et des filtres de date passent par `entreprise_courante()`. Après ce point, un `grep` doit montrer qu'il n'en reste aucun dans les routes de l'Espace (test).
- `@entreprise_requise` accepte un administrateur en mode consultant. Sans mode consultant, il reçoit toujours 403.
- **Routes** :
  - `GET /espace/admin/consultant` : liste des entreprises **actives**, avec un bouton « Travailler pour cette entreprise » ;
  - `POST /espace/admin/consultant/<id>` : entrer dans le mode consultant ;
  - `POST /espace/consultant/quitter` : quitter le mode, puis retour à l'administration.

  Toutes sont `@admin_requis` et demandent le CSRF. Une entreprise inexistante répond 404, une entreprise désactivée répond 400.
- **Bandeau** dans `espace/_app.html` sur toutes les pages privées en mode consultant : « Vous travaillez pour {entreprise} » + bouton « Quitter » (POST + CSRF). Le menu de l'entreprise s'affiche, avec un lien « Administration » en plus.
- **Historique** : chaque action garde `compte_id` = l'administrateur, et l'affichage dit « Consultant Mwene ». L'entrée et la sortie du mode sont enregistrées aussi (actions `consultant_debut` / `consultant_fin`, au niveau de l'entreprise).
- **Choix provisoires** :
  - le `Reply-To` des courriers envoyés en mode consultant est l'e-mail de l'administrateur ;
  - la limite d'appels à l'IA est partagée avec l'entreprise.
- **Tests** :
  - un compte client reçoit 403 sur les 3 routes ;
  - un compte client avec une clé `consultant_entreprise` falsifiée dans sa session voit toujours **sa** seule entreprise ;
  - un administrateur voit offres, candidats, entretiens, courriers et analyse de l'entreprise choisie, et rien d'une autre ;
  - le bandeau est présent × 3 langues ;
  - après « Quitter », il reçoit de nouveau 403 ;
  - si l'entreprise est désactivée pendant le mode, il est sorti du mode ;
  - les actions sont enregistrées avec le compte de l'administrateur ;
  - CSRF.

## Point 4 — Champs des offres et date limite

- `JobOffer` (migration `0010`, colonnes facultatives en base pour les offres existantes) :
  - `lieu` (200 caractères au plus) ;
  - `type_contrat` (`TYPES_CONTRAT` = `cdi`, `cdd`, `stage`, `alternance`, `independant`, `autre`) ;
  - `temps_travail` (`plein`, `partiel`) ;
  - `date_limite` (date, facultative).
- **Formulaire (choix provisoire)** : le lieu, le type de contrat et le temps de travail sont obligatoires pour une nouvelle offre ou une modification. La date limite est facultative. Pour une ancienne offre sans ces champs, l'affichage est « Non précisé ».
- **Date limite** : c'est le dernier jour inclus, dans le **fuseau de l'entreprise**. À l'enregistrement, elle ne peut pas être passée (`offres_error_deadline_past`). Rouvrir une offre dont la date est passée demande de la changer d'abord.
- **Fermeture automatique** : `fermer_offres_expirees()` passe le statut à `fermee` et note `offre_fermee_auto` dans l'historique. Elle est appelée :
  - avant d'afficher la page publique ou de recevoir une candidature (un envoi après la date reçoit 410, sans rien enregistrer) ;
  - avant d'afficher les offres de l'Espace ;
  - par une commande `flask --app app fermer-offres-expirees`, pour la tâche planifiée quotidienne.
- **Affichage** sur la page publique et dans l'Espace : lieu, contrat, temps de travail, « Candidatures jusqu'au {date} ».
- **Traductions à valider** : CDI / CDD sont des notions françaises. En PT, « Contrato sem termo / a termo », en EN, « Permanent / Fixed-term ».
- **Tests** :
  - saisies invalides (valeur hors liste, date passée, lieu trop long) ;
  - champs affichés × 3 langues ;
  - fermeture le lendemain de la date limite à l'heure de Luanda (et pas avant) ;
  - candidature refusée (410) après la date ;
  - commande ;
  - historique ;
  - isolation (modifier l'offre d'une autre entreprise donne 404) ;
  - 403 administrateur sans mode consultant ;
  - migration.

## Point 5 — Statuts au féminin

| Statut | FR badge | FR colonne | PT badge | PT colonne |
|---|---|---|---|---|
| `recu` | Reçue | Reçues | Recebida | Recebidas |
| `preselectionne` | Présélectionnée | Présélectionnées | Pré-selecionada | Pré-selecionadas |
| `entretien` | En entretien | En entretien | Em entrevista | Em entrevista |
| `retenu` | Retenue | Retenues | Selecionada | Selecionadas |
| `refuse` | Refusée | Refusées | Recusada | Recusadas |

- Seules les traductions changent : les codes en base ne changent pas, donc il n'y a pas de migration. L'anglais n'est pas concerné, sauf « Interview » qui devient « Interviewing » pour garder la même idée (« En entretien »). Ce changement est provisoire.
- Je cherche aussi les phrases qui reprennent ces mots (tableau de bord, aide du statut) pour les accorder.
- **Test** : les libellés attendus sont vérifiés × 3 langues sur la liste en colonnes et sur la fiche.

## Point 6 — Alerte quand un candidat retire sa candidature

- Dans `suivi.retirer`, **avant** la suppression, on garde le titre de l'offre et la liste des comptes **actifs** de l'entreprise. **Après** le commit, `notifier_retrait()` envoie en arrière-plan `email_retrait_subject` / `_body` avec `{offre}` seulement, dans `User.langue_emails`. Il n'y a ni nom, ni e-mail du candidat, ni lien.
- L'historique note `candidature_retiree` (auteur : le candidat).
- **Tests** :
  - un e-mail par compte actif, aucun pour un compte inactif ni pour une autre entreprise ;
  - le contenu ne contient ni le nom ni l'e-mail (nom piégé) ;
  - 3 langues ;
  - aucun e-mail si le retrait échoue (faux jeton, 404).

Ce point répond provisoirement à la question 10.

## Point 7 — Case « Prévenir le candidat par e-mail »

- Une case `prevenir_candidat` (valeur `oui`) dans le formulaire d'entretien, **cochée par défaut**. Après une erreur de saisie, son état est gardé (si elle a été décochée, elle reste décochée).
- Si elle est décochée, aucun e-mail n'est envoyé à la planification. L'historique note `entretien_planifie` avec le détail `avec_email` / `sans_email`.
- **Choix provisoire** : l'annulation prévient toujours le candidat (comme aujourd'hui).
- **Tests** : cochée → un e-mail ; décochée → aucun e-mail ; état gardé après une erreur ; libellé × 3 langues.

Ce point répond provisoirement à la question 7.

## Point 8 — Purge à partir de la dernière action

- Une colonne `Candidate.derniere_action_le` (migration `0011`, vide pour les anciennes candidatures, qui gardent alors `cree_le`) est mise à jour par un changement de statut, un entretien planifié ou annulé, ou un courrier envoyé. Le téléchargement du CV et l'analyse ne comptent pas : ce ne sont pas des actions sur la candidature.
- `candidatures_a_purger()` :
  - utilise la date `coalesce(derniere_action_le, cree_le)` ;
  - n'a qu'**une seule exception** : une candidature qui a un entretien **prévu dans le futur** n'est jamais purgée.
- **Le statut ne protège pas une candidature** : une candidature oubliée dans « Présélectionnées » ou « En entretien » serait sinon gardée pour toujours, ce qui est contraire au RGPD. La date de la dernière action protège déjà les candidatures vraiment en cours.
- Le texte de consentement ne dit pas à partir de quand la durée court (« conservées pendant {duree} ») : il ne change pas, et `VERSION_CONSENTEMENT` non plus. La politique de confidentialité à réécrire (question 18) devra le préciser.
- **Tests** :
  - ancienne candidature avec une action récente : gardée ;
  - ancienne sans action : purgée ;
  - présélectionnée (ou en entretien) sans action depuis plus que la durée : **purgée** ;
  - entretien futur : gardée, même sans autre action récente ;
  - entretien passé ou annulé : purgée ;
  - chaque action met la date à jour ;
  - simulation ;
  - la purge est notée dans l'historique ;
  - migration.

Ce point répond provisoirement aux questions 2 et 4.

---

## À la fin

- `docs/RAPPORT-v3.md` : une section « Finalisation » (ce qui est fait, choix provisoires), et la **liste des commandes à lancer sur ta base**, dans l'ordre :
  1. `flask --app app db upgrade` (migrations `0009` à `0011`) ;
  2. `flask --app app fermer-offres-expirees` et `flask --app app purger-cv --simulation`, à ajouter à la tâche quotidienne chez l'hébergeur.
- `docs/QUESTIONS-v3.md` : la section « Choix provisoires à valider » reprend chaque choix ci-dessus, avec l'endroit où il se change.
