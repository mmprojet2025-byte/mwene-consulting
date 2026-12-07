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
| `Services.dc.html` | Page Nos services |
| `APropos.dc.html` | Page À propos |
| `Contact.dc.html` | Page Contact |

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

## Services, À propos, Contact

Communs : bandeau bordeaux court (petit sur-titre doré, titre, phrase), en-tête et
pied de page du site actuel (garder le pied de page complet du site, la maquette
l'a simplifié).

**Services (`Services.dc.html`)**
- Dans le bandeau, trois raccourcis vers les ancres existantes (#recrutamento,
  #organizacao-rh, #formacoes : garder ces ancres, le pied de page y renvoie).
- Chaque service en deux colonnes : numéro 01-03, titre, « Votre besoin » en grand,
  note de périmètre, bouton ; à droite les prestations, puis les livrables en
  étiquettes. Fonds alternés blanc / crème.
- Bloc « Des prestations sur devis » bordeaux : les facteurs du prix en étiquettes
  (découpés depuis le texte existant), devises euros et kwanzas, bouton or.
- Titre du bandeau « Trois façons de vous accompagner » : texte nouveau, à valider.

**À propos (`APropos.dc.html`)**
- La mission (about_mission_quote) devient la phrase du bandeau.
- Photo carrée de 300 px à côté de « La fondatrice » et des trois paragraphes,
  puis les 4 pays en étiquettes.
- Trois principes numérotés 01 à 03, puis appel final bordeaux.

**Contact (`Contact.dc.html`)**
- Formulaire : champs sur deux colonnes, service choisi par 4 boutons radio
  (même name et mêmes valeurs que le select actuel, ?service= doit toujours
  présélectionner), aide du message reliée par aria-describedby.
- Téléphone : « Indicatif du pays + numéro » au lieu de « +33 ... ».
- Phrase sur les données sous le formulaire, avec lien vers la politique de
  confidentialité : texte nouveau, à valider.
- Colonne de droite : « Après votre envoi » (3 étapes reprises de textes
  existants) et « Contact direct » avec les emplacements [à compléter].
- Les états du formulaire (envoi, succès, erreur, non configuré) et le champ
  honeypot #website restent tels quels.
