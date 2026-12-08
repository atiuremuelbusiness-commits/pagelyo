# Guide d'administration

## Accès

- L'adresse définie dans `ADMIN_EMAIL` devient administrateur **à sa prochaine connexion**. Créez d'abord le compte normalement, via la page d'inscription.
- Le tableau de bord se trouve sur `/admin`. Pour toute personne qui n'est pas administrateur, l'URL renvoie une page 404, ce qui ne révèle pas son existence.
- Option : `ADMIN_ALLOWED_IPS` limite l'accès à certaines adresses IP.

## Pages

| Page | Contenu |
|---|---|
| **Vue d'ensemble** (`/admin`) | Utilisateurs : inscriptions du jour, sur 7 jours et sur 30 jours, actifs sur 30 jours, abonnés, taux de conversion. Conversions : du jour, sur 7 jours, au total, taux d'échec, usage et échecs par outil. Revenus : sur 30 jours et au total. Pages vues : sur 14 jours (par jour) et top 20 des pages sur 30 jours (statistiques internes, sans cookie). Erreurs sur 7 jours, messages non traités |
| **Utilisateurs** | Recherche par e-mail. Pour un compte : changer la formule à la main (free / premium / pro), donner ou retirer le rôle admin, « déconnecter partout » (invalide toutes ses sessions), supprimer le compte |
| **Conversions** | 300 dernières conversions, filtrables par statut : outil, taille, durée, code d'erreur, et 50 dernières erreurs internes. **Le contenu des documents n'est jamais conservé.** |
| **Paiements** | Factures Stripe reçues par webhook : payées et échouées |
| **Offres, prix, limites** | Prix TTC en euros et identifiants de prix Stripe (facultatifs), limites par formule (conversions par jour, taille maximale en Mo, nombre de fichiers, lot, pages OCR, priorité), limites des visiteurs anonymes, bonus de parrainage |
| **Articles** | Blog : création, modification et suppression, par langue, en Markdown. Publié / brouillon |
| **Messages** | Formulaire de contact. Marquer comme traité |

## Changer un prix

1. Ouvrez « Offres, prix, limites » et modifiez le montant TTC en euros, par exemple `4.99`.
2. Au prochain paiement, l'application crée automatiquement un nouveau prix Stripe avec ce montant. Vous pouvez aussi coller l'identifiant `price_…` d'un prix créé vous-même dans Stripe.
3. Les abonnés existants gardent leur ancien prix. Pour les migrer, passez par le tableau de bord Stripe.
4. Le prix affiché sur la page Tarifs change immédiatement.

## Remboursement, litige, annulation

Ces opérations se font **dans le tableau de bord Stripe**. Le webhook met ensuite automatiquement à jour l'abonnement côté Pagelyo :

- une annulation laisse le Premium actif jusqu'à la fin de la période payée ;
- un échec de paiement fait passer l'abonnement en `past_due`, et le Premium est conservé pendant la période de relance de Stripe.

## Demandes RGPD

- **Accès / portabilité :** l'utilisateur télécharge lui-même ses données en JSON depuis son tableau de bord (« Exporter mes données »).
- **Effacement :** l'utilisateur le fait lui-même (« Supprimer mon compte »), ou vous depuis Admin → Utilisateurs. L'abonnement Stripe est annulé et l'historique des conversions est anonymisé.
- **Fichiers :** ils sont supprimés automatiquement, juste après le traitement pour les fichiers envoyés et après `FILE_TTL_MINUTES` pour les résultats.

## Erreurs

- Les erreurs internes des conversions sont enregistrées dans la table `errors`, sans contenu de document.
- Le plus utile pour diagnostiquer : `docker compose logs app --since 1h`.
