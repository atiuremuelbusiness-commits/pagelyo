# Déploiement en production

Cible recommandée : **un VPS Linux** (par exemple Hetzner CX22 : 2 vCPU, 4 Go de RAM) avec Docker Compose. Il fait tourner 3 conteneurs :

- `app` : l'application, avec LibreOffice et Tesseract inclus ;
- `postgres` : la base de données ;
- `caddy` : le HTTPS automatique avec Let's Encrypt.

## 1. Serveur

1. Créez le VPS (Debian 12 ou Ubuntu 24.04) et ajoutez votre clé SSH.
2. Installez Docker :

   ```bash
   curl -fsSL https://get.docker.com | sh
   ```

3. Ouvrez seulement les ports 22, 80 et 443 dans le pare-feu, par exemple `ufw allow 22,80,443/tcp && ufw enable`.
4. Faites pointer le DNS du domaine (enregistrement A, et AAAA si IPv6) vers l'IP du VPS.

## 2. Application

```bash
git clone <votre dépôt> pagelyo && cd pagelyo
cp .env.example .env && nano .env      # remplir TOUTES les valeurs « Required »
docker compose up -d --build
docker compose logs -f app             # vérifier « Application startup complete »
```

- Le conteneur `app` exécute `alembic upgrade head` à chaque démarrage, ce qui applique automatiquement les migrations.
- L'application tourne en **un seul processus** : la file de traitement est en mémoire. Pour monter en charge, augmentez `WORKERS` (environ 1 par vCPU) ou suivez le plan « Scalabilité » de [ARCHITECTURE.md](ARCHITECTURE.md).
- Vérifications après le démarrage :
  - `curl https://votre-domaine/healthz` doit renvoyer `{"ok": true}` ;
  - ouvrez `/fr/` puis faites une conversion de test.

## 3. Stripe

1. Dans le tableau de bord Stripe, **en mode test d'abord** :
   - Développeurs → Clés API : copiez `sk_test_…` et `pk_test_…` dans `.env`.
   - Développeurs → Webhooks → Ajouter un endpoint : `https://votre-domaine/stripe/webhook`. Sélectionnez ces événements :
     - `checkout.session.completed`
     - `customer.subscription.created`, `customer.subscription.updated` et `customer.subscription.deleted`
     - `invoice.paid` et `invoice.payment_failed`
   - Copiez le secret `whsec_…` dans `STRIPE_WEBHOOK_SECRET`.
2. Activez le portail client : Paramètres → Billing → Portail client.
3. Exécutez `docker compose up -d` pour recharger la configuration.
4. Testez un abonnement avec la carte de test `4242 4242 4242 4242`, puis un échec de paiement avec `4000 0000 0000 0341`.
5. Seulement ensuite, remplacez les clés test par les clés live et créez le webhook live.

Les produits et les prix Stripe sont créés automatiquement au premier paiement, à partir des prix réglés dans l'admin. Changer un prix dans l'admin crée un nouveau prix Stripe, et les abonnés existants gardent l'ancien.

## 4. E-mail (réinitialisation du mot de passe, formulaire de contact)

Il faut un fournisseur SMTP : Brevo (offre gratuite à 300 e-mails/jour), Mailjet, OVH, etc. Renseignez `SMTP_*` et `MAIL_FROM`, et configurez les enregistrements SPF et DKIM du domaine chez ce fournisseur. Sans SMTP, les e-mails sont seulement écrits dans les logs.

## 5. Sauvegardes

- **Base de données :** une sauvegarde quotidienne par cron, à conserver hors du serveur (Hetzner Storage Box, Backblaze B2…) :

  ```bash
  docker compose exec -T postgres pg_dump -U pagelyo pagelyo | gzip > /backup/pagelyo-$(date +%F).sql.gz
  ```

- **Fichiers des utilisateurs :** rien à sauvegarder. Ils sont temporaires et supprimés après `FILE_TTL_MINUTES`.

## 6. Mises à jour

```bash
git pull && docker compose up -d --build
```

Après un changement des modèles de données, générez une migration avec `alembic revision --autogenerate -m "…"`, relisez-la et commitez-la.

## 7. Optionnel

- **Antivirus :** ajoutez un service `clamav/clamav` dans le compose et `CLAMAV_HOST=clamav`. Prévoyez environ 1 Go de RAM en plus.
- **Restreindre l'admin à votre IP :** `ADMIN_ALLOWED_IPS=1.2.3.4`.
- **Supervision :** un moniteur gratuit sur `/healthz`, par exemple avec UptimeRobot ou Uptime Kuma.
