# Questions ouvertes — v3

Rien n'a été inventé : chaque information manquante est marquée `[à compléter]` dans le code ou les traductions, et la question correspondante est notée ici. Les réponses sont à donner par la propriétaire (ou à décider ensemble).

## Données personnelles et conservation des CV

1. **Durée de conservation des CV en Angola** : combien de mois garde-t-on une candidature (CV, analyse, entretiens) ? Tant qu'elle n'est pas fixée, aucune candidature n'est supprimée automatiquement, et le texte de consentement garde la mention provisoire. À faire valider aussi sur le plan juridique.
2. **La purge des CV doit-elle épargner les candidatures encore en cours** (par exemple avec un entretien prévu) ? Aujourd'hui, la purge ne regarde que la date de la candidature.
3. **Quelle durée appliquer si elle change ?** La durée annoncée au candidat est enregistrée avec son consentement, mais la purge applique la durée **actuelle** du pays. Faut-il plutôt appliquer celle que chaque candidat a acceptée ? (Les candidatures envoyées avant que la durée soit fixée n'en ont aucune.)
4. **Point de départ de la durée** : date de la candidature (choix actuel), ou date de la dernière action sur la candidature (fin du recrutement) ?

## Mise en ligne

5. **Hébergeur** : non choisi. Il faudra connaître le nombre de proxys devant l'application (`NOMBRE_DE_PROXYS`), le service Redis et le serveur WSGI (par exemple gunicorn).

## E-mails et courriers

6. **Textes des e-mails automatiques et des courriers types** (convocation, réponse négative), dans les 3 langues : à relire et valider. Ils ne contiennent aucune information juridique ni coordonnée.
7. **Convocation en double ?** Planifier un entretien envoie déjà un e-mail automatique au candidat ; le courrier de convocation (étape 8) est un message personnalisé en plus. Faut-il garder les deux, ou rendre l'e-mail automatique facultatif (case à cocher) ?
8. **Adresse d'expédition et service d'envoi** (`MAIL_SERVEUR`, `MAIL_EXPEDITEUR`) : à choisir avec l'hébergeur. Les réponses aux courriers vont au compte de l'entreprise qui les envoie (`Reply-To`).

## Suivi par le candidat

9. **États montrés au candidat** : « Reçue » (reçu), « En cours d'examen » (présélectionné, entretien), « Examen terminé » (retenu **et** refusé, pour qu'un refus ne s'apprenne pas sur cette page avant le courrier). Ces choix vous conviennent-ils ?
10. **Retrait par le candidat** : la candidature est supprimée tout de suite, sans prévenir l'entreprise. Faut-il envoyer une alerte à l'entreprise ?

## Identité visuelle

11. **Slogan du logo dans les 3 langues** : le logo avec slogan (`logo-mwene-slogan.png`) porte « Votre stratégie humaine sur mesure. », en français seulement. Il n'est donc pas utilisé sur le site. Il faut les traductions **portugaise et anglaise** du slogan, validées par la propriétaire (et, idéalement, une version du logo par langue).
12. **Fichier source du logo** : les images actuelles sont extraites d'une photo (bords un peu flous, couleur approximative). Il faudra le fichier d'origine (SVG ou PNG haute définition) pour les remplacer, ainsi que la valeur exacte des couleurs bordeaux et or.
