# Questions ouvertes — v3

Rien n'a été inventé : chaque information manquante est marquée `[à compléter]` dans le code ou les traductions, et la question correspondante est notée ici. Les réponses sont à donner par la propriétaire (ou à décider ensemble).

## Données personnelles et conservation des CV

1. **Durée de conservation des CV en Angola** : combien de mois garde-t-on une candidature (CV, analyse, entretiens) ? Tant qu'elle n'est pas fixée, aucune candidature n'est supprimée automatiquement, et le texte de consentement garde la mention provisoire. À faire valider aussi sur le plan juridique.
2. **La purge des CV doit-elle épargner les candidatures encore en cours** (par exemple avec un entretien prévu) ? **Choix provisoire à valider** : une seule exception, la candidature qui a un entretien prévu dans le futur n'est jamais purgée. Le statut (« Présélectionnée », « En entretien ») ne protège pas : une candidature oubliée dans une de ces colonnes serait sinon gardée pour toujours, ce qui est contraire au RGPD. La date de la dernière action (question 4) protège déjà les candidatures vraiment en cours. Se change dans `candidatures_a_purger()` (`app/conservation.py`).
3. **Quelle durée appliquer si elle change ?** La durée annoncée au candidat est enregistrée avec son consentement, mais la purge applique la durée **actuelle** du pays. Faut-il plutôt appliquer celle que chaque candidat a acceptée ? (Les candidatures envoyées avant que la durée soit fixée n'en ont aucune.)
4. **Point de départ de la durée** : date de la candidature, ou date de la dernière action sur la candidature (fin du recrutement) ? **Choix provisoire à valider** : la date de la dernière action (changement de statut, entretien planifié ou annulé, courrier envoyé), sinon la date de la candidature. Le téléchargement du CV et l'analyse ne comptent pas. Se change dans `ACTIONS_SUR_LA_CANDIDATURE` (`app/historique.py`) ; la date est dans `Candidate.derniere_action_le` (migration `0011`).

## Mise en ligne

5. **Hébergeur** : non choisi. Il faudra connaître le nombre de proxys devant l'application (`NOMBRE_DE_PROXYS`), le service Redis et le serveur WSGI (par exemple gunicorn).

## E-mails et courriers

6. **Textes des e-mails automatiques et des courriers types** (convocation, réponse négative), dans les 3 langues : à relire et valider. Ils ne contiennent aucune information juridique ni coordonnée. **Choix provisoire à valider** : la date d'un entretien y est écrite en toutes lettres dans la langue du candidat, comme dans l'Espace, mais **toujours avec l'année** (« mardi 15 décembre 2026 »), car on relit un e-mail plus tard. Se change par `avec_annee` de `date_en_toutes_lettres()` (`app/fuseaux.py`), appelée par `notifier_entretien()` et `valeurs_du_courrier()`.
7. **Convocation en double ?** Planifier un entretien envoie déjà un e-mail automatique au candidat ; le courrier de convocation (étape 8) est un message personnalisé en plus. Faut-il garder les deux, ou rendre l'e-mail automatique facultatif (case à cocher) ? **Choix provisoire à valider** : une case « Prévenir le candidat par e-mail », cochée par défaut, dans le formulaire d'entretien ; décochée, aucun e-mail n'est envoyé, et l'historique le note. L'annulation prévient toujours le candidat. Se change dans `planifier_entretien()` et `annuler_entretien()` (`app/espace/routes.py`).
8. **Adresse d'expédition et service d'envoi** (`MAIL_SERVEUR`, `MAIL_EXPEDITEUR`) : à choisir avec l'hébergeur. Les réponses aux courriers vont au compte de l'entreprise qui les envoie (`Reply-To`).

## Suivi par le candidat

9. **États montrés au candidat** : « Reçue » (reçu), « En cours d'examen » (présélectionné, entretien), « Examen terminé » (retenu **et** refusé, pour qu'un refus ne s'apprenne pas sur cette page avant le courrier). Ces choix vous conviennent-ils ?
10. **Retrait par le candidat** : la candidature est supprimée tout de suite. Faut-il envoyer une alerte à l'entreprise ? **Choix provisoire à valider** : oui, un e-mail à chaque compte actif de l'entreprise, avec le titre de l'offre seulement (ni nom ni e-mail du candidat). Textes `email_retrait_*` ; se change dans `notifier_retrait()` (`app/notifications.py`), appelé par `suivi.retirer`.

## Identité visuelle

11. **Slogan du logo dans les 3 langues** : le logo avec slogan (`logo-mwene-slogan.png`) porte « Votre stratégie humaine sur mesure. », en français seulement. Il n'est donc pas utilisé sur le site. Il faut les traductions **portugaise et anglaise** du slogan, validées par la propriétaire (et, idéalement, une version du logo par langue).
12. **Fichier source du logo** : les images actuelles sont extraites d'une photo (bords un peu flous, couleur approximative). Il faudra le fichier d'origine (SVG ou PNG haute définition) pour les remplacer, ainsi que la valeur exacte des couleurs bordeaux et or.

## Quatre pays (France, Belgique, Portugal, Angola)

13. **Durée de conservation des CV au Portugal** (RGPD, comme la France et la Belgique) : le Portugal remplace la RDC dans les pays visés et il est ajouté par `init-db` (`pt`, `EUR`, `Europe/Lisbon`), **sans durée de conservation** ; rien n'est supprimé tant qu'elle n'est pas fixée. (Les anciennes questions sur la devise et le fuseau de la RDC sont retirées : la RDC n'est plus visée.)
14. **Durée de conservation des CV en France et en Belgique** (RGPD) : comme pour l'Angola, aucune durée n'est fixée ; rien n'est supprimé tant qu'elle ne l'est pas.
15. **Déplacements de la fondatrice** : le site dit maintenant qu'elle « peut se déplacer selon les missions ». Dans quels pays peut-elle réellement intervenir sur place (Belgique ? Portugal ? Angola ?) ? Faut-il le préciser ?
16. **Adresse e-mail professionnelle de contact** : toujours `[E-mail professionnel à compléter]` (page Contact, mentions légales). Elle est nécessaire avant la mise en ligne.
17. **Traduction du slogan** « Votre stratégie humaine sur mesure. » en portugais et en anglais (voir la question 11). Depuis la nouvelle page d'accueil, le slogan s'affiche dans le bandeau **en français seulement** (clé `home_slogan`) ; dès que les traductions sont validées, il suffit de les mettre dans `pt.json` et `en.json` et de retirer la condition du gabarit.

## Politique de confidentialité et mentions légales (avant la mise en ligne)

18. **La politique de confidentialité est à refaire.** Elle ne parle que du formulaire de contact et dit que les données « ne sont pas transmises à des tiers », alors que :
    - le site reçoit des **CV** (candidatures, analyse par IA, entretiens, e-mails, lien de suivi) ;
    - les messages du formulaire de contact passent par **Formspree** (un service tiers) ;
    - les e-mails passeront par un service d'envoi, et l'analyse des CV par l'API d'Anthropic quand la clé est définie.

    Elle doit être réécrite selon le **RGPD** (France, Belgique, Portugal) et la **loi angolaise** sur la protection des données, puis validée, avant la mise en ligne. Les mentions légales (éditeur, hébergeur, contact) restent aussi `[à compléter]`. Elles n'ont pas été modifiées. La page Contact affiche maintenant sous le formulaire « Vos données servent uniquement à répondre à votre demande. » (clé `contact_privacy_note`), avec un lien vers la politique : cette phrase devra rester exacte une fois la politique réécrite.

## Espace Recrutement (maquettes)

19. **Colonnes ou tableau pour les candidats d'une offre ?** La page suit maintenant la maquette : une colonne par statut, sans glisser-déposer (le statut se change sur la fiche). C'est clair avec peu de candidats, mais avec beaucoup de candidatures un tableau (avec tri et recherche, pas encore faits) serait plus pratique. Faut-il garder les colonnes, revenir au tableau, ou proposer les deux (bouton pour changer de vue) ?
20. **Accord des statuts au féminin ou au masculin.** Les titres des colonnes mélangent les deux : « Reçues » (les candidatures) mais « Présélectionnés », « Retenus », « Refusés » (les candidats), comme dans la maquette ; les badges disent « Reçue », « Présélectionné »… Faut-il tout accorder avec « candidature » (féminin : « Présélectionnées », « Retenues »…), avec « candidat » (masculin), ou utiliser une forme inclusive ? Même question en portugais (« Recebidas » / « Pré-selecionados »). L'anglais n'est pas concerné. **Choix provisoire à valider** : tout est accordé avec « candidature », au féminin : badges « Reçue », « Présélectionnée », « En entretien », « Retenue », « Refusée » et colonnes « Reçues », « Présélectionnées », « En entretien », « Retenues », « Refusées » ; en portugais « Recebida », « Pré-selecionada », « Em entrevista », « Selecionada », « Recusada » (pluriels « Recebidas »…). En anglais, « Interview » devient « Interviewing ». Seules les traductions `candidats_status_*` et `candidats_column_*` changent.
21. **Phrase de la bande des pays (accueil)** : la maquette écrit « Nous accompagnons les PME en » suivi des noms des pays, ce qui donne « en Portugal » (au lieu de « au Portugal ») et ne se traduit pas bien. Le site affiche donc « Pays où nous accompagnons les PME » (PT « Países onde acompanhamos as PME », EN « Countries where we support SMEs »). Cette formulation vous convient-elle ?

## Choix provisoires à valider (finalisation de la v3)

Les réponses n'étant pas encore arrivées, ces choix ont été faits pour avancer. Chacun se change facilement, à l'endroit indiqué. Les questions 2 et 4 (purge), 6 (dates dans les e-mails), 7 (e-mail à la planification d'un entretien), 10 (retrait par le candidat) et 20 (statuts au féminin) ont aussi reçu un choix provisoire, noté directement sous elles avec l'endroit où il se change.

22. **Historique : qui est affiché comme auteur ?** Choix provisoire : l'e-mail du compte pour un collègue de l'entreprise, « Consultant Mwene » pour un administrateur Mwene, « Le candidat » (candidature reçue ou retirée) ou « Automatique » (purge). L'historique n'enregistre que l'identifiant du compte : l'affichage se change dans la macro `historique` de `espace/_navigation.html`, sans migration.
23. **Historique : que garder après la suppression d'une candidature ?** Choix provisoire : toutes ses lignes restent (statut changé, courrier envoyé…), sans lien vers elle, plus la ligne « Candidature supprimée ». Aucune ne contient de donnée personnelle. Se change dans `supprimer_candidature()` (`app/conservation.py`).
24. **Accès consultant : à qui répond le candidat ?** Choix provisoire : un courrier envoyé par un administrateur Mwene en accès consultant a pour `Reply-To` l'e-mail de l'administrateur (celui qui l'a écrit). On pourrait plutôt utiliser l'e-mail d'un compte de l'entreprise. Se change dans `courrier_candidat()` (`app/espace/routes.py`).
25. **Accès consultant : limite d'appels à l'IA.** Choix provisoire : l'administrateur partage la limite de l'entreprise (20 appels par heure). Se change dans `_cle_limite_ia()`.
26. **Offres : champs obligatoires.** Choix provisoire : le lieu, le type de contrat et le temps de travail sont obligatoires pour créer ou modifier une offre ; la date limite est facultative. Les offres créées avant restent valables (« Non précisé ») jusqu'à leur prochaine modification. Se change dans `_lire_formulaire_offre()`.
27. **Offres : types de contrat.** Choix provisoire : CDI, CDD, stage, alternance, indépendant, autre (`TYPES_CONTRAT`). Ces noms viennent du droit français : faut-il des libellés différents selon le pays (Portugal, Angola) ? Se change dans `TYPES_CONTRAT` (`app/models.py`) et les clés `offres_contract_*`.
28. **Offres : date limite.** Choix provisoire : c'est le dernier jour pour postuler, inclus, à l'heure de l'entreprise ; le lendemain à minuit, l'offre est fermée automatiquement. Pour la rouvrir, il faut d'abord changer ou retirer la date. Se change dans `date_limite_depassee()` (`app/offres.py`).

## Consentement et accès consultant

29. **Le texte de consentement n'est plus exact avec l'accès consultant (à reformuler avec le juriste).** Le candidat accepte que ses données (nom, e-mail, CV) soient « transmises **uniquement** à l'entreprise qui publie cette offre » (clé `candidature_consent_text`, PT « apenas à empresa que publica esta oferta », EN « shared only with the company that published this offer »). Or, depuis la finalisation (point 3), un administrateur Mwene en accès consultant peut voir la candidature, le CV et l'analyse, et agir dessus pour l'entreprise. Il faut reformuler ce texte avec le juriste (par exemple en citant Mwene Consulting comme prestataire de l'entreprise), en même temps que la politique de confidentialité (question 18). Le texte n'a pas été modifié. Quand il le sera, il faudra changer les 3 traductions **et** augmenter `VERSION_CONSENTEMENT` (`app/models.py`, aujourd'hui `"2"`), pour savoir quel texte chaque candidat a accepté.
