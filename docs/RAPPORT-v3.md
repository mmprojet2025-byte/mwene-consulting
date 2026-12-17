# Rapport — Mwene Consulting v3

Branche `v3`, poussée sur `origin/v3`. `main` et le tag `v2.0` n'ont pas été touchés. Le plan est dans [PLAN-v3.md](PLAN-v3.md), et les questions pour la propriétaire dans [QUESTIONS-v3.md](QUESTIONS-v3.md).

Aucune commande n'a été lancée sur ta base de développement, et ni `instance/` ni `.env` n'ont été lus. Les migrations ont été générées contre une base temporaire.

## 1. Ce qui est fait

Les 9 étapes du plan sont terminées. Aucune n'a bloqué. Chacune a un commit `feat` (code + tests) et un commit `docs` (CLAUDE.md, README).

| Étape | Ce qu'on a construit | Migration |
|---|---|---|
| 1.1 | Migrations avec Flask-Migrate. `init-db` applique les migrations. | `0001` (schéma de la v2) |
| 1.2 | Production (`wsgi.py`) : secrets lus dans l'environnement, hôte de confiance, ProxyFix, compteurs Redis, HSTS, session de 8 h | — |
| 2 | « Mon compte » (changer de mot de passe), mot de passe oublié avec un lien valable 1 h et utilisable une seule fois. Les autres sessions sont déconnectées. | `0002` |
| 3 | Modifier et désactiver une entreprise ou un compte, envoyer un lien de mot de passe. Rouvrir une offre, et supprimer une offre sans candidature. | `0003` |
| 4 | Page « Pays » de l'administration, fuseau horaire par entreprise, durée de conservation par pays, commande `purger-cv` | `0004` |
| 5 | Interface : tableau de bord avec chiffres clés, listes vides qui guident, accessibilité (lien « Aller au contenu », champs en erreur annoncés aux lecteurs d'écran), boutons de 44 px sur téléphone | — |
| 6 | E-mails automatiques (confirmation au candidat, alerte à l'entreprise), envoi SMTP réel ou mode démo, langue des e-mails choisie dans « Mon compte » | `0005` |
| 7 | Planification des entretiens dans le fuseau de l'entreprise, e-mail au candidat, annulation | `0006` |
| 8 | Courriers types (convocation, réponse négative) dans les 3 langues, relus et modifiables avant l'envoi, avec un historique | `0007` |
| 9 | Suivi de sa candidature par le candidat avec un lien secret, et retrait de la candidature | `0008` |

### Choix faits en cours de route (à vérifier)

- **E-mails envoyés en arrière-plan** (dans un fil séparé), pour que la page réponde tout de suite et que « mot de passe oublié » mette le même temps à répondre, que le compte existe ou non. Limite : un e-mail en cours d'envoi est perdu si le serveur s'arrête à ce moment-là. Il n'y a pas de file d'attente.
- **Un échec d'envoi ne bloque jamais l'action** : la candidature ou l'entretien est enregistré quand même. Le journal ne note que le type d'erreur. En conséquence, le message « Courrier envoyé » s'affiche même si le serveur d'e-mail a refusé l'envoi.
- **Planifier un entretien envoie déjà un e-mail.** Le courrier de convocation de l'étape 8 vient en plus : c'est la question 7.
- **Les courriers** ont un `Reply-To` vers le compte qui les envoie : le candidat répond à l'entreprise, pas à l'adresse d'expédition de Mwene.
- **La page « merci » affiche le lien de suivi une seule fois** : il passe par la session, puis en est retiré.
- **Pendant le travail,** les tests des e-mails prenaient 15 s chacun, parce que `make_msgid()` interrogeait le DNS. C'est corrigé : le domaine lui est maintenant donné explicitement.

## 1 bis. Fait depuis la première version de ce rapport

Après les 9 étapes du plan, six demandes de plus, chacune avec ses commits `feat` (ou `fix`) et `docs`, poussées sur `origin/v3`. **Aucune nouvelle migration** : la dernière reste `0008`.

| Travail | Ce qui a changé | Commits |
|---|---|---|
| **Correction des migrations** | La migration `0003` échouait sur une base remplie (« FOREIGN KEY constraint failed » sur `DROP TABLE companies`). `migrations/env.py` désactive maintenant les clés étrangères pendant les migrations (hors transaction), lance `PRAGMA foreign_key_check` à la fin (erreur qui nomme la table et la ligne s'il reste une ligne cassée) et les réactive, même en cas d'erreur. | `e35bb12` |
| **Identité visuelle** | Tout le site aux couleurs du logo : bordeaux `#5C1828` et or `#C49660`, uniquement par les variables de `style.css` (`--primaire`, `--accent`, `--accent-texte`…). L'or n'est jamais du texte sur fond blanc. Monogramme dans l'en-tête, logo complet dans le pied de page, favicon et icône pour téléphone. Le logo avec slogan n'est pas utilisé. | `a62cce7`, `2262daa` |
| **Quatre pays, puis le Portugal** | Photo de la fondatrice. L'adresse `/` suit la langue du navigateur (français par défaut, `x-default`). Textes revus pour les pays visés. La RDC a ensuite été remplacée par le Portugal : le site vise **la France, la Belgique, le Portugal et l'Angola**. `init-db` ajoute la France, la Belgique et le Portugal (sans durée de conservation). Les devis se font en euros ou en kwanzas (AOA). | `ccf3560`, `ee6ab03`, `a444cad`, `25255ec` |
| **Maquettes de l'Espace Recrutement** (`docs/maquettes-v3/`) | 1. Menu latéral bordeaux sur ordinateur, barre de navigation en bas sur téléphone, nouveau tableau de bord (chiffres clés cliquables, candidatures récentes, prochains entretiens à l'heure de l'entreprise, lien public à copier). 2. Fiche d'un candidat réorganisée (en-tête avec statut et CV, analyse et entretiens à gauche, statut, courriers et données personnelles à droite, suppression en bas). 3. Candidats d'une offre en colonnes par statut, sans glisser-déposer ; les colonnes défilent horizontalement sur téléphone. | `2d2a428`, `c84c652`, `e0ae0ff`, `cf7a2d8`, `6784851`, `e6df263` |
| **Page d'accueil** (`Accueil.dc.html`) | Bandeau (texte à gauche, logo à droite), slogan en français seulement, bande des 4 pays, section Espace Recrutement avec 4 avantages et un aperçu décoratif, méthode 01 à 04, vignette ronde de la fondatrice, mission dans un bloc bordeaux. | `cfd9084`, `f130937` |
| **Pages Services, À propos et Contact** (`Services.dc.html`, `APropos.dc.html`, `Contact.dc.html`) | Un commit par page. Bandeau court bordeaux sur les trois. **Services** : raccourcis 01 à 03 vers les ancres (inchangées), chaque service sur deux colonnes avec des fonds alternés, livrables en étiquettes, devis dans un bloc bordeaux avec les facteurs du prix. **À propos** : la mission devient la phrase du bandeau, photo carrée de 300 px, les 4 pays en étiquettes, principes 01 à 03, appel final bordeaux. **Contact** : formulaire dans une carte, service choisi par 4 boutons radio (même `name`, mêmes valeurs ; `?service=` coche le bouton côté serveur, donc sans JavaScript), téléphone « Indicatif du pays + numéro », phrase sur les données avec lien vers la politique, colonne « Après votre envoi » et « Contact direct ». États du formulaire et honeypot inchangés. | `19efb21`, `db29162`, `0544625`, `aae7fb7` |

### Autres choix faits en cours de route (à vérifier)

- **Langue de secours** : le français remplace le portugais quand une traduction manque (sans effet aujourd'hui : les 3 fichiers ont les mêmes clés).
- **Colonnes de candidats** : l'e-mail du candidat n'y est plus affiché (il reste sur sa fiche).
- **Accueil** : la phrase de la bande des pays est « Pays où nous accompagnons les PME », au lieu de « Nous accompagnons les PME en … » de la maquette, qui donnerait « en Portugal » (question 21). L'aperçu décoratif de l'Espace Recrutement est masqué sur téléphone, où il était illisible.
- **Services** : les livrables et les facteurs du prix, qui étaient des phrases, sont découpés en étiquettes (même sens, dans les 3 langues) ; `services_quote_text` a perdu sa phrase sur le prix mais garde « selon les modalités convenues ».
- **Contact** : aucun service n'est coché par défaut (la maquette en coche un, à titre d'exemple). Les emplacements des coordonnées, écrits en dur en portugais, sont maintenant traduits ; la phrase fixe en français « Les coordonnées directes seront affichées ici… » est retirée. La phrase « Vos données servent uniquement à répondre à votre demande. » devra rester exacte avec la nouvelle politique de confidentialité (question 18).
- **Images** : logos et photos passés en droits `644`, pour qu'un serveur web puisse les lire.
- **Données d'exemple des maquettes** : aucune n'est dans le code (noms, chiffres, dates, textes) ; des tests le vérifient.
- Le rendu a été vérifié dans Chrome, sur ordinateur et à 360 px, avec un serveur jetable et une base en mémoire (jamais ta base).

## 1 ter. Finalisation

Le plan est dans [PLAN-v3-finalisation.md](PLAN-v3-finalisation.md). Les réponses de la propriétaire n'étant pas arrivées, **chaque choix est provisoire** : il est noté dans [QUESTIONS-v3.md](QUESTIONS-v3.md), avec l'endroit où il se change. Un commit par point, tests verts avant chacun, poussé sur `origin/v3`. **Trois nouvelles migrations** : `0009`, `0010` et `0011`, générées contre une base temporaire et jamais appliquées à ta base.

| Point | Ce qui a changé | Migration | Commit |
|---|---|---|---|
| 0 | `CLAUDE.md` allégé ; tout le détail est dans `docs/ARCHITECTURE.md`. | — | `257b0b2` |
| 1 | Pages légales et champ honeypot : plus aucun texte écrit en dur, tout est traduit dans les 3 langues. | — | `77ac18b` |
| 2 | **Historique des actions** sur les offres et les candidatures (qui, quoi, quand), sans aucune donnée personnelle, affiché sur la fiche du candidat et sur la page de l'offre. | `0009` | `96b1efd` |
| 3 | **Accès consultant** : un administrateur Mwene travaille dans l'Espace d'une entreprise cliente active (bandeau « Vous travaillez pour… », bouton « Quitter »). | — | `7748d77` |
| 4 | **Offres** : lieu, type de contrat, temps de travail et date limite ; fermeture automatique le lendemain de la date limite (commande `fermer-offres-expirees`). | `0010` | `648d776` |
| 5 | Statuts accordés avec « candidature », au féminin (« Présélectionnée », « Retenues »…). | — | `46b91c0` |
| 6 | E-mail à l'entreprise quand un candidat retire sa candidature (titre de l'offre seulement). | — | `4e5baea` |
| 7 | Case « Prévenir le candidat par e-mail », cochée par défaut, quand on planifie un entretien. | — | `f27d594` |
| 8 | **Purge à partir de la dernière action** sur la candidature (statut, entretien, courrier) ; une candidature avec un entretien à venir n'est jamais purgée ; le statut ne protège pas. | `0011` | `56fb614` |

Trois défauts relevés à l'audit, corrigés ensuite :

- **Dates des e-mails d'entretien et des courriers** : « mardi 14 janvier 2025 » dans la langue du candidat, comme dans l'Espace, au lieu de « 2025-01-14 » (`c132d0d`).
- **Déconnexion en mode consultant** : elle note « Fin de l'accès consultant » dans l'historique et vide toute la session (`f99cd1a`).
- **Tableau de bord en mode consultant** : plus de raccourcis de l'administration sous celui de l'entreprise ; le lien « Administration » du menu suffit (`4a82175`).

Et une nouvelle question (29, `16ae06c`) : le texte de consentement dit que les données vont « uniquement à l'entreprise qui publie cette offre », ce qui n'est plus exact avec l'accès consultant. Il est à reformuler avec le juriste ; il n'a pas été modifié.

### Choix provisoires (à valider)

Chacun est détaillé dans QUESTIONS-v3.md (questions 2, 4, 6, 7, 10, 20 et 22 à 28), avec l'endroit où il se change :

- **Historique** : l'auteur affiché est l'e-mail du collègue, « Consultant Mwene », « Le candidat » ou « Automatique » ; les lignes d'une candidature supprimée restent, sans lien vers elle.
- **Accès consultant** : les courriers ont pour `Reply-To` l'e-mail de l'administrateur ; la limite d'appels à l'IA est partagée avec l'entreprise.
- **Offres** : lieu, contrat et temps de travail obligatoires dans le formulaire ; types de contrat CDI, CDD, stage, alternance, indépendant, autre (notions françaises, traduites « sem termo / a termo » et « Permanent / Fixed-term ») ; la date limite est le dernier jour inclus, à l'heure de l'entreprise.
- **Statuts** au féminin en FR et PT ; « Interviewing » en anglais.
- **Retrait** : un e-mail à chaque compte actif de l'entreprise.
- **Entretien** : la case « Prévenir le candidat » est cochée par défaut ; l'annulation prévient toujours le candidat.
- **Purge** : la durée court à partir de la dernière action (changement de statut, entretien planifié ou annulé, courrier envoyé ; pas le téléchargement du CV ni l'analyse) ; seule exception, un entretien prévu dans le futur.
- **Dates dans les e-mails et les courriers** : toujours avec l'année (on les relit plus tard), alors que l'Espace ne l'affiche que pour une autre année que l'année en cours.

### Commandes à lancer sur ta base (finalisation)

Après celles de la section 3 (ou à leur place si ta base est déjà en `0008`), **après une copie de sauvegarde de la base** :

1. Appliquer les migrations `0009` à `0011` :

   ```bash
   flask --app app db upgrade               # 0009 (historique), 0010 (champs des offres), 0011 (dernière action)
   ```

2. Ajouter à la **tâche quotidienne** chez l'hébergeur (quand il sera choisi) :

   ```bash
   flask --app app fermer-offres-expirees   # ferme les offres dont la date limite est passée
   flask --app app purger-cv --simulation   # compte ce qui serait purgé ; puis purger-cv, une fois la durée fixée
   ```

## 1 quater. Page d'accueil : affichage sur téléphone et tablette

Améliorations inspirées d'une revue UI/UX, **sans changer aucun texte** (CSS et un gabarit seulement). Vérifiées dans Chrome à 1280, 1024 et 360 px, et entre 641 et 900 px pour l'en-tête.

| Ce qui a changé | Commit |
|---|---|
| **Bandeau** : sous 640 px, plus de logo ; le titre et les deux boutons sont visibles dès l'ouverture (à 360 px, ils commençaient sous le bas de l'écran). | `bb855bf` |
| **Pays** : grille de 4 colonnes sur ordinateur, 2 × 2 sur téléphone, avec le même losange or devant chaque pays (en CSS, ignoré des lecteurs d'écran). | `bb855bf` |
| **Cartes de services** : même hauteur, lien « En savoir plus » en bas ; à 360 px, elles ne dépassent plus de l'écran (8 px de trop avant). | `bb855bf` |
| **En-tête** : rien à changer à 1024 px ; mais entre 641 et ~880 px (tablette en portrait), les liens passaient sur deux lignes et la page débordait. Le menu est maintenant replié dès 900 px (choix validé), sur toutes les pages du site vitrine. | `bb855bf` |
| **Liens « En savoir plus → »** : l'espace avant la flèche est revenu. | `60f9e33` |

## 1 quinquies. Espace Recrutement : revue UI/UX

Sept améliorations d'après une revue de chef de projet. Un commit par point, tests verts avant chacun, poussé sur `origin/v3`. **Aucune migration.** L'isolation entre entreprises ne change pas. Chaque point a été vérifié dans Chrome à 1280 et 390 px, sur un serveur de démonstration séparé, avec une base temporaire remplie de données fictives : ta base de développement n'a été ni ouverte ni modifiée. Les nouveaux textes sont listés dans le README (« Textes à faire valider », rubrique « Revue UI/UX de l'Espace Recrutement »).

| Point | Ce qui a changé | Commit |
|---|---|---|
| 1 | **Fiche d'un candidat** : sur téléphone, le bloc Statut vient juste sous l'en-tête. « Télécharger le CV » devient un bouton secondaire : « Mettre à jour le statut » est le seul bouton principal de la fiche, sur ordinateur comme sur téléphone. | `8a97488` |
| 2 | **Candidats d'une offre**, sur téléphone : un onglet par statut avec le nombre, puis la liste verticale du statut choisi ; le lien public est replié (« Afficher le lien public de l'offre »). Partout : une colonne vide affiche un tiret au lieu de la phrase répétée (la phrase reste lue par les lecteurs d'écran). | `60a214b` |
| 3 | **Bandeau consultant**, sur téléphone : une barre fine de 44 px de haut, avec un bouton « Quitter » qui garde 44 px de zone tactile. | `7493bef` |
| 4 | **Liste des offres** : nombre de candidatures (« dont N à examiner »), lieu, contrat, date limite, et filtre Toutes / Ouvertes / Fermées. Les nombres sont comptés sur la liste des candidats de l'entreprise : une autre entreprise ne les change jamais (testé, y compris en accès consultant). | `d420834` |
| 5 | **Page d'une offre** : « Voir les candidats » devient le bouton principal, en haut, avec le nombre de candidats sous le titre. | `fbd72b4` |
| 6 | **Analyse en mode démo** : le début du texte du CV n'est plus enregistré ni affiché, seulement le nombre de pages et de mots. | `ce99afd` |
| 7 | **Administration** : lien « Accès consultant » dans le menu ; sur le tableau de bord de l'administrateur, pour chaque entreprise active, les candidatures à examiner et les offres ouvertes (nombres seulement, aucune donnée de candidat), avec le bouton « Travailler pour cette entreprise » ; page Pays : liste déroulante des fuseaux, groupée par région, avec une aide en mots simples. | `9af8faa` |

### Choix faits en cours de route (à vérifier)

- **Un seul bouton principal par page** : sur la page d'une offre fermée, « Rouvrir l'offre » est aussi devenu secondaire. Sur la fiche d'un candidat, « Planifier » reste principal, mais il est dans le formulaire d'entretien replié, qu'on ouvre soi-même.
- **Fiche sur téléphone** : le Statut remonte seulement à l'écran (CSS). Au clavier et pour un lecteur d'écran, l'ordre reste celui de la page sur ordinateur (analyse, entretiens, puis statut).
- **Onglets des candidats** : de simples liens (`?statut=…`), qui marchent sans JavaScript. Par défaut, l'onglet affiché est le premier statut qui a des candidats.
- **Barre du bas de l'administrateur** : 5 liens, donc des libellés courts « Admin », « Consultant » et « Compte » (« Administration » et « A minha conta » ne tenaient pas à 390 px). Le menu des entreprises garde ses 4 liens.
- **Anciennes analyses démo** : elles avaient enregistré le début du CV. La fiche n'en affiche plus que la première ligne, qui se termine encore par « Début du texte : ». L'extrait disparaît de la base quand on relance l'analyse.
- **Liste des fuseaux** : seules les régions principales sont proposées (Afrique, Amérique, Europe…, puis « Autres » avec UTC). Un ancien nom comme `US/Eastern` n'apparaît que s'il est déjà le fuseau du pays, pour ne jamais le perdre en enregistrant. Le serveur revérifie toujours la valeur. L'aide répète un peu l'exemple « Africa/Luanda » de la phrase qui existait déjà.
- **Texte existant modifié** : `analyse_demo_summary` perd « Début du texte : », dans les 3 langues.

## 2. Les tests

- **1318 tests passent** (1256 avant la revue UI/UX de l'Espace, 1038 avant la finalisation, 795 à la première version de ce rapport), y compris avec `pytest -W error::sqlalchemy.exc.SAWarning`. La suite complète dure environ 1 min 10 s.
- **Aucun appel réel** n'est possible pendant les tests :
  - **IA** : la création d'un client Anthropic fait échouer le test ;
  - **SMTP** : la fixture `aucun_envoi_reel` refuse toute connexion à un serveur d'e-mail ;
  - **Redis** : les compteurs sont en mémoire ;
  - **base de données** : les tests utilisent une base en mémoire.
- **Nouveaux fichiers de tests de la v3** :
  - `test_migrations.py` et `test_production.py` ;
  - `test_mot_de_passe.py` et `test_modifier_desactiver.py` ;
  - `test_pays.py`, `test_fuseaux.py` et `test_conservation.py` ;
  - `test_interface.py` et `test_courriels.py` ;
  - `test_entretiens.py`, `test_courriers.py` et `test_suivi.py` ;
  - finalisation : `test_historique.py`, `test_consultant.py`, `test_statuts_feminin.py`, `test_alerte_retrait.py` et `test_purge_derniere_action.py` (et de nouveaux tests dans les fichiers existants : champs des offres, case « Prévenir le candidat », dates en toutes lettres) ;
  - depuis : `test_identite_visuelle.py` (logo, favicon, contrastes WCAG calculés, or jamais en texte sur blanc), `test_tableau_de_bord.py`, `test_fiche_candidat.py` et `test_colonnes_candidats.py` (maquettes de l'Espace) ; `test_migrations.py` vérifie aussi la montée et la descente sur une base v2 remplie ; `test_vitrine.py` couvre les 4 pays, la langue du navigateur, la nouvelle page d'accueil et les pages Services, À propos et Contact (ancres, étiquettes, devis, boutons radio, `?service=` inconnu ou piégé qui ne coche rien, états du formulaire, honeypot, aucune donnée de la maquette dans les gabarits).
  - revue UI/UX de l'Espace : `test_liste_offres.py` (nombres de candidatures, isolation entre entreprises, filtre, valeurs piégées) et `test_administration_ux.py` (menu, chiffres par entreprise sans donnée personnelle, 403 pour un client, liste des fuseaux) ; nouveaux tests dans `test_fiche_candidat.py`, `test_colonnes_candidats.py` (onglets, `?statut=` piégé, isolation), `test_consultant.py`, `test_suivi_candidats.py` et `test_analyse_cv.py`.
- **Les tests que je n'ai pas pu faire** sont dans les sections 3 et 4 : un vrai serveur SMTP, un vrai Redis, un vrai navigateur et un lecteur d'écran.

Pour relancer les tests :

```bash
source .venv/bin/activate
pytest -W error::sqlalchemy.exc.SAWarning
```

## 3. Commandes à lancer sur ta base de développement

À lancer **toi-même**, dans cet ordre, depuis le dossier du projet :

```bash
source .venv/bin/activate
pip install -r requirements.txt          # nouveaux paquets : Flask-Migrate, alembic, redis, tzdata
```

**Avant tout, fais une copie de sauvegarde de ta base** (dans le Finder, copie le fichier de la base du dossier `instance/`).

**Si ton premier `db upgrade` a échoué sur la migration `0003`** (erreur « FOREIGN KEY constraint failed »), repars de ta copie de sauvegarde : c'est corrigé (`e35bb12`). Pour voir où en est ta base : `flask --app app db current`.

Ta base a été créée par la v2 (`create_all`), sans suivi des migrations. Il faut donc la marquer une fois comme étant au schéma de la v2, puis appliquer les migrations `0002` à `0011` :

```bash
flask --app app db stamp 0001            # une seule fois : « cette base est au schéma de la v2 »
flask --app app db upgrade               # applique 0002 → 0011 (0009 à 0011 : finalisation)
flask --app app init-db                  # ajoute la France, la Belgique et le Portugal (sans doublon)
```

Ensuite :

- **Si l'administrateur Mwene n'existe pas encore** : `flask --app app create-admin --email …`. Le mot de passe t'est demandé, et c'est toi qui le tapes.
- **Durée de conservation** : elle se fixe sur la page « Pays » de l'administration, une fois que la propriétaire l'a choisie. Ensuite seulement :

  ```bash
  flask --app app purger-cv --simulation   # compte ce qui serait supprimé, sans rien supprimer
  flask --app app purger-cv                # supprime vraiment (à planifier chaque jour chez l'hébergeur)
  ```

  Tant qu'aucune durée n'est fixée, la commande ne supprime rien.
- **Recevoir de vrais e-mails en développement** (facultatif) : définis `MAIL_SERVEUR`, `MAIL_EXPEDITEUR`, etc. dans ton `.env` (voir `.env.example`). Sinon, les e-mails s'affichent dans le terminal de `flask run`.

Puis redémarre le site (les traductions ne se rechargent qu'au démarrage) :

```bash
flask --app app run --debug --port 5001
```

## 4. Ce qu'il faut vérifier dans le navigateur

Vérifie dans les 3 langues (PT, FR, EN), puis en mode téléphone (outils de développement, 360 px de large).

1. **Connexion et mot de passe** :
   - « Mot de passe oublié ? » : l'e-mail s'affiche dans le terminal ; ouvre le lien et choisis un nouveau mot de passe ;
   - le même lien ne marche plus une deuxième fois ;
   - « Mon compte » : change le mot de passe, puis choisis la langue des e-mails.
2. **Administration** :
   - modifie une entreprise (fuseau `Africa/Luanda`), puis désactive-la : son compte ne peut plus se connecter, et ses offres publiques répondent 404 ;
   - réactive-la ;
   - envoie un lien de mot de passe à un compte.
3. **Page « Pays »** :
   - l'Angola a le fuseau `Africa/Luanda` et la durée « [durée de conservation à compléter] » ;
   - essaie un code ou une devise invalide.
4. **Tableau de bord d'une entreprise** :
   - sans offre, le bloc « Premiers pas » s'affiche ;
   - avec des candidatures, les chiffres clés et les candidatures récentes s'affichent.
5. **Offres** :
   - fermer puis rouvrir une offre ;
   - supprimer une offre sans candidature ;
   - une offre avec des candidatures doit être refusée.
6. **Candidature** (page publique d'une offre, dans une fenêtre de navigation privée) :
   - envoie un CV : dans le terminal, tu dois voir un e-mail au candidat (avec le lien de suivi) et un e-mail par compte de l'entreprise ;
   - sur la page « merci », le lien de suivi s'affiche une fois.
7. **Fiche d'un candidat** :
   - les dates affichées sont dans le fuseau de l'entreprise ;
   - planifie un entretien (l'e-mail affiche l'heure de Luanda), puis annule-le ;
   - un lien `https://…` est cliquable, un lien `http://…` ne l'est pas.
8. **Courriers** :
   - ouvre « Convocation » (il faut un entretien prévu) et « Réponse négative » ;
   - change de langue, modifie le texte, envoie : c'est ton texte modifié qui part ;
   - l'historique affiche le type, la langue et la date.
9. **Suivi par le candidat** :
   - ouvre le lien de suivi : l'état est simplifié, et l'analyse de l'IA n'apparaît pas ;
   - « Retirer ma candidature » : la candidature disparaît aussi de l'espace de l'entreprise, et le lien répond 404.
10. **Site vitrine** :
    - `/` mène à la langue de ton navigateur ;
    - l'accueil suit la maquette ; le slogan n'apparaît qu'en français ; la bande cite France, Belgique, Portugal et Angola ;
    - accueil sur téléphone (360 px) : pas de logo dans le bandeau, les deux boutons visibles sans faire défiler, les pays en 2 × 2 ; sur tablette (768 px), le menu est replié derrière le bouton ☰ ;
    - la RDC n'est plus citée nulle part, et les devis (page Services) sont en euros ou en kwanzas ;
    - couleurs bordeaux et or, monogramme dans l'en-tête, favicon dans l'onglet (recharge avec ⌘⇧R) ;
    - Services : les raccourcis 01 à 03 et les liens du pied de page mènent au bon service ;
    - À propos : la mission dans le bandeau, la photo de 300 px, les principes 01 à 03 ;
    - Contact : depuis un bouton de la page Services, le bon service est déjà coché ; sans formulaire configuré (Formspree), l'envoi affiche « non configuré » ; sur téléphone, les boutons radio sont l'un sous l'autre.
11. **Espace Recrutement (maquettes)** :
    - menu bordeaux à gauche sur ordinateur, barre en bas sur téléphone ;
    - tableau de bord : les chiffres clés mènent aux bonnes pages, le bouton « Copier le lien » fonctionne ;
    - fiche d'un candidat : le formulaire d'entretien est replié, et s'ouvre après une erreur ;
    - candidats d'une offre : une colonne par statut sur ordinateur (un tiret dans une colonne vide) ; sur téléphone, des onglets par statut avec le nombre, et le lien public replié ;
    - **revue UI/UX** (téléphone à 390 px et ordinateur) :
      - fiche d'un candidat : sur téléphone, le bloc Statut est juste sous l'en-tête ; « Télécharger le CV » est un bouton secondaire ;
      - accès consultant sur téléphone : le bandeau est une barre fine avec un bouton « Quitter » ;
      - liste des offres : les nombres (« dont N à examiner »), le lieu, le contrat, la date limite ; essaie les filtres Ouvertes et Fermées ;
      - page d'une offre : « Voir les candidats » est le bouton principal, en haut ;
      - analyse d'un CV sans clé d'IA : aucun extrait du CV, seulement le nombre de pages et de mots ;
      - administrateur : le lien « Accès consultant » dans le menu (5 liens dans la barre du bas sur téléphone), les nombres par entreprise sur le tableau de bord, et la liste déroulante des fuseaux sur la page Pays.
12. **Clavier seul** :
    - la touche Tab fait d'abord apparaître « Aller au contenu » ;
    - après une erreur de saisie, le focus est sur le bloc d'erreurs, et les champs en erreur ont une bordure rouge.

## 5. Questions pour toi (ou pour la propriétaire)

Le détail est dans [QUESTIONS-v3.md](QUESTIONS-v3.md).

1. **Durée de conservation des CV en Angola.** Rien n'est supprimé tant qu'elle n'est pas fixée. Elle est à faire valider aussi sur le plan juridique.
2. **Purge et candidatures en cours** : la purge des CV doit-elle épargner les candidatures encore en cours (par exemple avec un entretien prévu) ?
3. **Quelle durée appliquer** : celle qui a été annoncée au candidat, ou la durée actuelle du pays ?
4. **Point de départ de la durée** : la date de la candidature (choix actuel), ou la fin du recrutement ?
5. **Hébergeur** : nombre de proxys, service Redis, serveur WSGI.
6. **Textes des e-mails et des courriers types**, dans les 3 langues : à relire.
7. **Convocation en double** : l'e-mail automatique à la planification + le courrier de convocation. Faut-il garder les deux ?
8. **Adresse d'expédition et service d'envoi des e-mails.**
9. **États montrés au candidat** sur sa page de suivi : « Reçue », « En cours d'examen », « Examen terminé ».
10. **Retrait par le candidat** : faut-il prévenir l'entreprise ?

Ajoutées depuis la première version :

11. **Slogan dans les 3 langues** (et 17) : le slogan n'est affiché qu'en français tant que ses traductions ne sont pas validées.
12. **Fichier source du logo** et valeur exacte des couleurs.
13. **Durée de conservation des CV au Portugal**, et 14. **en France et en Belgique** (RGPD).
15. **Déplacements de la fondatrice** : dans quels pays peut-elle intervenir sur place ?
16. **Adresse e-mail professionnelle de contact** (nécessaire avant la mise en ligne).
18. **Politique de confidentialité à refaire** (RGPD, loi angolaise) avant la mise en ligne : elle ne parle ni des CV, ni de Formspree, ni du service d'e-mails, ni de l'IA.
19. **Colonnes ou tableau** pour les candidats d'une offre.
20. **Accord des statuts** au féminin ou au masculin (« Reçues » / « Présélectionnés »).
21. **Phrase de la bande des pays** sur l'accueil.

Depuis la finalisation, les questions 2, 4, 6, 7, 10 et 20 ont un **choix provisoire à valider** (section 1 ter), et de nouvelles questions sont ajoutées :

22. à 28. **Choix provisoires de la finalisation** (auteur affiché dans l'historique, lignes gardées après une suppression, `Reply-To` et limite de l'IA en accès consultant, champs obligatoires des offres, types de contrat, date limite).
29. **Texte de consentement** à reformuler avec le juriste : il dit « uniquement à l'entreprise qui publie cette offre », ce qui n'est plus exact avec l'accès consultant.

Les nouvelles traductions (PT, FR, EN) de chaque étape sont listées dans la section « Textes de la v3 à faire valider » du README.
