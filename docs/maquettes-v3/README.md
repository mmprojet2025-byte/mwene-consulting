# Maquettes de l'Espace Recrutement (v3)

Propositions de design faites sur un canevas Claude Design :
https://claude.ai/artifact/ANfkgATeQKyboFKLToukwU

Ces fichiers sont des **modèles à lire**, pas des pages du site. Ils ne
s'ouvrent pas tels quels dans un navigateur : `support.js` et l'image
`/_blob/...` n'existent que sur le canevas. Dans l'application, le
monogramme est `app/static/img/monogramme-mc.png`.

| Fichier | Écran |
|---|---|
| `Main.dc.html` | Tableau de bord (ordinateur) |
| `Candidats.dc.html` | Candidats d'une offre, en colonnes par statut |
| `Candidat.dc.html` | Fiche d'un candidat |
| `Mobile.dc.html` | Tableau de bord sur téléphone (390 px) |
| `Accueil.dc.html` | Page d'accueil du site vitrine |

Les noms, offres, dates et chiffres sont **fictifs** : ils montrent la mise
en page. Dans l'application, tout vient de la base et des traductions
(PT, FR, EN).

## Ce qu'il faut garder

- Couleurs : bordeaux `#5C1828`, or `#C49660` (jamais du texte sur blanc),
  or foncé `#7A5A2E` pour les petits textes dorés, fond `#FAF6F0`.
- Polices déjà utilisées par le site (Poppins pour les titres, Inter pour le texte).
- Menu latéral bordeaux sur ordinateur ; sur téléphone, il passe en barre en bas.
- Statuts reconnaissables par un symbole et un libellé, pas seulement par la
  couleur : ● Reçue, ◆ Présélectionné, ▲ Entretien, ✓ Retenu, ✕ Refusé.
- Boutons d'au moins 44 px, vrais `<button>`, `<a>`, `<label>`.
- « L'IA propose, vous décidez » : l'IA ne change jamais un statut.

## À décider avec la propriétaire

- Colonnes par statut (écran 2) ou tableau actuel ? Le glisser-déposer est
  facultatif : un choix de statut dans la fiche suffit au début.
- Accord des statuts (« Présélectionnée » / « Présélectionné ») : choisir une règle.
- Les textes nouveaux des maquettes sont à traduire et à faire valider.

## Page d'accueil (`Accueil.dc.html`)

- Bandeau : slogan, titre, sous-titre et deux boutons à gauche, logo complet à droite.
  La photo de la fondatrice n'est PAS dans le bandeau : seulement en petite vignette
  ronde à côté de « Qui est Ritatelma ? ».
- Le slogan « Votre stratégie humaine sur mesure. » n'existe qu'en français : ne
  l'afficher qu'en FR tant que ses traductions PT et EN ne sont pas validées.
- Bande des pays : France, Belgique, Portugal, Angola.
- Section Espace Recrutement avec 4 avantages réels et un aperçu décoratif
  (aria-hidden) de la vue en colonnes ; bouton « Demander un accès » vers Contact.
- Méthode en 4 étapes numérotées 01 à 04, mission dans un bloc bordeaux.
- Pas de témoignages, de logos clients ni de chiffres : rien n'est inventé.
- Le texte « [Titre de l'offre] » de l'aperçu et « [E-mail à compléter] » du pied
  de page sont des emplacements, pas du contenu.
