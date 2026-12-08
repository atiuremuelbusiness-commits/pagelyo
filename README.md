# Pagelyo — convertisseur PDF & image en ligne

Pagelyo est un SaaS de conversion de documents, disponible en 6 langues (FR, EN, ES, DE, IT, PT). Il propose 18 outils :

- **Conversions :** PDF → Word (avec OCR si le PDF est scanné), image → Word (OCR), Word → PDF, PDF → JPG/PNG, image → PDF.
- **Organisation :** fusionner, diviser, compresser, organiser les pages, pivoter.
- **OCR :** PDF ou image vers PDF cherchable ou texte.
- **Sécurité :** protéger par mot de passe, déverrouiller.
- **Édition :** numéros de page, filigrane, extraire le texte, extraire les images.

Le modèle est freemium : gratuit, Premium et Pro, avec paiement par Stripe. Le site comprend aussi un tableau de bord administrateur, un blog et le référencement multilingue (SEO).

| Document | Contenu |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Choix techniques et modules |
| [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md) | Mise en production (VPS + Docker + HTTPS) |
| [docs/API.md](docs/API.md) | API HTTP (upload, jobs, téléchargement) |
| [docs/ADMIN.md](docs/ADMIN.md) | Guide d'administration |
| [docs/MISE-EN-LIGNE.md](docs/MISE-EN-LIGNE.md) | Checklist, services externes, clés, coûts mensuels |
| [docs/RAPPORT.md](docs/RAPPORT.md) | Ce qui fonctionne et ce qui reste à faire (rapport honnête) |
| [docs/MARKETING.md](docs/MARKETING.md) | Concurrence, positionnement, kit marketing |

## Installation locale (développement)

Prérequis :

- Python 3.12 ou plus récent
- [LibreOffice](https://www.libreoffice.org/), pour Word → PDF
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) avec les langues fra, eng, spa, deu, ita et por

Les deux programmes sont détectés automatiquement. Sinon, renseignez `SOFFICE_PATH` et `TESSERACT_PATH`.

Si vous indiquez un dossier de langues séparé (`TESSDATA_DIR`), il doit contenir, en plus des fichiers `*.traineddata` :

- le dossier `configs/` ;
- le fichier `pdf.ttf`.

Sans eux, l'OCR vers PDF cherchable échoue.

> Windows : si l'installateur de Tesseract plante, installez-le sans installateur avec [micromamba](https://github.com/mamba-org/micromamba-releases) : `micromamba create -p <dossier> -c conda-forge tesseract`.

```bash
pip install -r requirements-dev.txt
cp .env.example .env            # en dev, laisser APP_ENV vide (= development)
alembic upgrade head            # crée la base (SQLite par défaut)
uvicorn app.main:app --reload --port 8000
```

- Le site est disponible sur http://localhost:8000.
- L'API interactive est sur http://localhost:8000/api/docs (en développement seulement).
- Le compte dont l'e-mail correspond à `ADMIN_EMAIL` devient administrateur à sa prochaine connexion. Le tableau de bord est sur `/admin`.

> Windows : si le dossier Documents est protégé (« accès contrôlé aux dossiers »), mettez `DATA_DIR` sur un dossier autorisé, par exemple `C:/Users/<vous>/AppData/Local/pagelyo-dev`.

## Tests

```bash
python -m pytest tests -q
```

- Les tests OCR et Word → PDF sont ignorés automatiquement si Tesseract ou LibreOffice sont absents.
- Les tests Stripe utilisent des webhooks signés localement : ils n'appellent jamais Stripe.

## Licence

Le code de Pagelyo est publié sous licence **GNU AGPL-3.0** (voir [LICENSE](LICENSE)), comme l'exige PyMuPDF. Toute version modifiée exploitée en ligne doit, elle aussi, publier son code source.

### Pourquoi cette licence

Deux dépendances imposent des conditions de licence :

- **PyMuPDF** est sous licence AGPL-3.0.
- **pdf2docx** est sous licence GPL-3.0.

Pour exploiter ce service en ligne, il faut **soit publier le code source complet** (et le lien `SOURCE_URL` apparaît dans les mentions), **soit acheter une licence commerciale** à Artifex pour PyMuPDF. Voir [docs/RAPPORT.md](docs/RAPPORT.md).
