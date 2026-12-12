# Mise en ligne : checklist, services, clés et coûts

## Services externes

| Service | Rôle | Obligatoire | Coût |
|---|---|---|---|
| **VPS** (Hetzner, OVH, Scaleway…) | Héberge l'app, Postgres et Caddy | oui | environ 4 à 8 €/mois pour 2 vCPU / 4 Go (tarifs à vérifier chez l'hébergeur) |
| **Nom de domaine** | Adresse du site | oui | environ 10 à 15 €/an pour un .com (variable selon le registrar) |
| **Stripe** | Abonnements, factures, portail client | oui pour encaisser | pas d'abonnement ; frais par transaction (voir la grille sur stripe.com/fr/pricing) |
| **SMTP** (Brevo, Mailjet…) | E-mails de réinitialisation et de contact | recommandé | offres gratuites suffisantes au début |
| **Stockage de sauvegarde** (Storage Box, B2…) | Sauvegardes Postgres | recommandé | environ 1 à 4 €/mois |
| **Licence commerciale PyMuPDF** (Artifex) | Seulement si vous ne publiez **pas** le code source | voir la section Licence | sur devis |
| Let's Encrypt (via Caddy) | HTTPS | inclus | gratuit |
| LibreOffice, Tesseract, ClamAV | Moteurs, dans le conteneur | inclus | gratuit (open source) |

**Aucun service d'IA payant n'est utilisé.** L'OCR est local (Tesseract) et il n'y a pas de stockage cloud.

## Estimation du coût mensuel

Ce sont des ordres de grandeur, pas des devis.

| Phase | Infrastructure | Commentaire |
|---|---|---|
| Lancement (moins de 1 000 conversions/jour) | **environ 6 à 12 €/mois** : VPS, sauvegardes, domaine ramené au mois | Un seul VPS de 2 vCPU |
| Croissance (environ 5 000 à 10 000 conversions/jour) | environ 20 à 40 €/mois | VPS de 4 à 8 vCPU (`WORKERS` = nombre de vCPU) |
| Au-delà | variable | Séparer l'app et les workers (RQ + Redis), voir ARCHITECTURE.md |

À cela s'ajoutent les frais Stripe, environ 1,5 % + 0,25 € par paiement par carte européenne standard (à vérifier sur la grille Stripe actuelle). Sur un abonnement à 4,99 €, ils représentent environ 0,32 €.

## Clés et réglages à configurer (`.env`)

| Variable | Où l'obtenir |
|---|---|
| `SECRET_KEY` | À générer : `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `POSTGRES_PASSWORD` | À générer de la même façon |
| `BASE_URL`, `DOMAIN` | Votre nom de domaine |
| `ADMIN_EMAIL` | Votre adresse : ce compte devient administrateur |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY` | Stripe → Développeurs → Clés API (`sk_test_`/`pk_test_` d'abord) |
| `STRIPE_WEBHOOK_SECRET` | Stripe → Développeurs → Webhooks → l'endpoint `/stripe/webhook` → `whsec_…` |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Votre fournisseur SMTP |
| `CONTACT_EMAIL` | L'adresse qui reçoit les messages du formulaire |
| `COMPANY_NAME`, `COMPANY_ADDRESS`, `COMPANY_ID`, `HOSTING_PROVIDER` | Mentions légales (raison sociale, adresse, SIRET, hébergeur) |
| `SOURCE_URL` | Lien public vers le code source (obligation AGPL), sauf si vous achetez une licence commerciale |

## Checklist avant la mise en ligne

### Juridique (à faire valider par un professionnel, aucune conformité n'est garantie ici)

- [ ] Vérifier la disponibilité du nom « Papyfy » : recherche de marques INPI / EUIPO / WIPO dans les classes 9 et 42, et nom de domaine. **Rien n'a été vérifié juridiquement.** Le site s'appelait d'abord « Pagelyo ». Ce nom a été abandonné le 12/12/2026, car pagelyo.com appartient déjà à un SaaS en activité. Pour « Papyfy », au 12/12/2026 : papyfy.com et papyfy.fr sont libres, et une recherche web ne trouve aucun produit de ce nom. **À faire :** rechercher « Papyfy » sur data.inpi.fr et sur tmdn.org/tmview, puis réserver le domaine.
- [x] Identité légale remplie le 12/12/2026 dans le `.env` local : EI Tinirau ATIU, SIRET, adresse, téléphone, TVA non applicable (art. 293 B), directeur de la publication. Recopier ces lignes dans le `.env` du serveur. Reste `HOSTING_PROVIDER` (dépend du VPS choisi).
- [ ] Médiateur CM2C indiqué (variable `MEDIATOR`). **À confirmer auprès du CM2C** : l'adhésion du 18/11/2026 a été prise pour VisioClaira. Vérifier qu'elle couvre aussi le site Papyfy (même SIRET), sinon le déclarer.
- [ ] Relire les CGV, la politique de confidentialité, la politique de cookies et les mentions légales (FR et EN). Les versions ES, DE, IT et PT affichent le texte anglais.
- [x] Licence : code publié sous AGPL-3.0 sur https://github.com/atiuremuelbusiness-commits/papyfy. Mettre `SOURCE_URL` à ce lien dans le `.env` du serveur. pdf2docx est GPL-3.0, sans obligation de publication pour un service web, mais à garder en tête si le logiciel est distribué.
- [ ] Ajouter le registre des traitements RGPD et la liste des sous-traitants (hébergeur, Stripe, SMTP) dans la politique de confidentialité.
- [ ] Vérifier le régime de TVA : prix TTC, franchise en base ou TVA OSS pour les clients européens. Stripe Tax est en option (payant).

### Technique

- [ ] `.env` rempli, `APP_ENV=production`, `SECRET_KEY` de 32 caractères ou plus (l'app refuse de démarrer sinon).
- [ ] `docker compose up -d --build`, puis `/healthz` qui renvoie `"libreoffice": true, "tesseract": true`.
- [ ] Tester chaque outil avec de vrais fichiers sur le serveur, en particulier l'OCR (validé sur le PC de développement avec Tesseract 5.5.5 ; le serveur utilise la version de Debian).
- [ ] Stripe en mode test : abonnement mensuel, annuel, Pro, échec de paiement (carte `4000 0000 0000 0341`), annulation via le portail.
- [ ] Passage aux clés live et au webhook live, puis un vrai paiement de 4,99 € remboursé ensuite.
- [ ] SMTP : réinitialisation du mot de passe reçue, avec SPF et DKIM en place.
- [ ] Sauvegarde Postgres par cron, avec un test de restauration.
- [ ] Moniteur de disponibilité sur `/healthz`.
- [ ] Option : ClamAV, `ADMIN_ALLOWED_IPS`.

### Référencement

- [ ] Google Search Console et Bing Webmaster Tools : valider le domaine et soumettre `/sitemap.xml`.
- [ ] Vérifier les balises hreflang avec l'outil d'inspection d'URL.
- [ ] Publier les premiers articles de blog depuis l'admin (voir MARKETING.md).
