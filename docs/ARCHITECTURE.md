# Pagelyo : architecture technique

## Décisions (prises de façon autonome, justifiées)

| Besoin | Choix | Pourquoi | Alternatives écartées |
|---|---|---|---|
| Langage serveur | **Python 3.13 + FastAPI** | Les meilleurs moteurs PDF/OCR libres sont en Python (pdf2docx, PyMuPDF, pypdf, Tesseract). Un seul langage = moins de maintenance. | Node/Next.js : il aurait fallu un second service Python pour les conversions. |
| Rendu des pages | **Jinja2 côté serveur + JS vanilla** | HTML complet servi à Google (SEO), pages très légères (Core Web Vitals), pas d'étape de build. | Next.js : plus lourd, deux runtimes à héberger. |
| PDF → Word | **pdf2docx** (+ OCR Tesseract si PDF scanné) | Reconstitue paragraphes, tableaux à bordures, images, multipage. Open source (GPL-3, usage serveur OK). | LibreOffice (importe le PDF en Draw, résultat non éditable proprement) ; APIs payantes (Adobe, ConvertAPI ≈ 0,01–0,05 €/doc). |
| Manipulation PDF | **PyMuPDF** (rendu, compression, rotation, numéros, filigrane, extraction) + **pypdf** (chiffrement AES-256) | Rapides, sans binaire externe. | Ghostscript (AGPL, plus lent pour nos besoins). |
| Word → PDF | **LibreOffice headless** | Seul moteur libre fidèle (tableaux, images, multipage). Un profil LibreOffice par tâche pour permettre le parallélisme. | docx2pdf (exige Microsoft Word), mammoth+Chromium (mise en page approximative). |
| OCR | **Tesseract 5** (via pytesseract) | 100+ langues dont FR/EN/ES/DE/IT/PT, très bon sur l'imprimé et les scans, léger en CPU. | PaddleOCR : meilleur sur l'écriture complexe, mais plus lourd (≈ 1 Go de dépendances, GPU conseillé) et modèles latins moins mûrs ; APIs cloud (Google Vision ≈ 1,50 $/1000 pages) : coût et données envoyées à un tiers. |
| Images | **Pillow + pillow-heif** | JPG, PNG, WEBP, TIFF (multipage), HEIC. | — |
| Base de données | **SQLAlchemy** : SQLite en dev, **PostgreSQL** en prod (même code) | Zéro installation en dev ; Postgres robuste en prod. | — |
| File d'attente | **File prioritaire en mémoire + pool de threads** | Une seule machine au lancement : pas besoin de Redis (0 € de plus). Les Premium passent devant. | Redis + Celery/RQ : à ajouter quand il faudra plusieurs serveurs de conversion (voir « Évolutivité »). |
| Paiement | **Stripe Checkout + Portail client + webhooks** | Abonnements, renouvellements, annulation, factures, échecs de paiement gérés par Stripe. | Paddle/Lemon Squeezy (marchand de référence, TVA gérée, mais commission ≈ 5 % + 0,50 $). |
| Auth | Sessions signées (cookie HttpOnly, SameSite=Lax), mots de passe **scrypt** (bibliothèque standard), CSRF par jeton | Pas de service tiers, pas de coût. | Auth0/Clerk : payants au-delà du gratuit, données chez un tiers. |
| Analytics | **Compteur de pages interne, sans cookie** | Pas de bannière de consentement nécessaire, pas de tiers. | Google Analytics (consentement obligatoire). |
| Hébergement | **VPS (ex. Hetzner CX22, 2 vCPU/4 Go, ≈ 5 €/mois) + Docker + Caddy (HTTPS auto)** | LibreOffice et Tesseract exigent un vrai serveur. | Vercel/Netlify : impossible d'y faire tourner LibreOffice/Tesseract. |

## Modules

```
app/
  config.py      configuration par variables d'environnement
  db.py          modèles SQLAlchemy (users, jobs, payments, settings, posts, messages, pageviews)
  engines.py     moteurs de conversion (purs : fichiers en entrée → fichiers en sortie)
  ocr.py         OCR Tesseract → texte, mise en page, tableaux, DOCX, PDF cherchable
  files.py       import : limites de taille, vérification réelle du type (signatures), anti-bombe, ClamAV optionnel
  jobs.py        file d'attente prioritaire, exécution, nettoyage automatique des fichiers
  tools.py       catalogue des outils (formats acceptés, options, offre requise)
  auth.py        inscription, connexion, sessions, CSRF, réinitialisation du mot de passe
  billing.py     offres, quotas, Stripe (Checkout, portail, webhooks)
  security.py    en-têtes de sécurité, limitation de débit
  i18n.py        6 langues, URLs localisées, hreflang
  seo.py         sitemap, robots, données structurées
  main.py        routes pages + API
  admin.py       espace administrateur
  templates/ static/ locales/
```

## Cycle de vie d'un fichier

1. `POST /api/upload` : le fichier est lu en flux, la taille est plafonnée selon l'offre, le type est vérifié **par son contenu** (pas son extension), il est stocké sous un nom aléatoire dans `TMP_DIR/uploads/`, lié à la session de l'utilisateur.
2. `POST /api/jobs` : la tâche est placée dans la file (priorité Premium), les quotas sont vérifiés.
3. Le worker convertit dans `TMP_DIR/jobs/<id>/`. **Les fichiers d'entrée sont supprimés dès la fin du traitement.**
4. Le résultat est téléchargeable par la même session jusqu'à expiration (`FILE_TTL_MINUTES`, 60 min par défaut), puis supprimé par le nettoyeur (toutes les minutes).
5. Au redémarrage, les tâches interrompues sont marquées « échouées » et les fichiers orphelins supprimés.

La base ne conserve que des métadonnées (outil, taille, durée, statut, nom de fichier pour l'historique des comptes connectés). Jamais le contenu.

## Évolutivité

- Plus de charge : augmenter `WORKERS` puis la taille du VPS.
- Plusieurs serveurs : remplacer `jobs.py` (interface `submit/status`) par RQ + Redis, stockage partagé (S3/R2) pour `TMP_DIR`. Les moteurs (`engines.py`, `ocr.py`) ne changent pas.
