# API HTTP

L'interface web utilise elle-même cette API. En développement, la documentation interactive (OpenAPI) est sur `/api/docs`. Elle est désactivée en production.

L'API fonctionne **par session** : le cookie `pg_session` identifie le propriétaire des fichiers. Un fichier ou un job n'est visible que depuis la session qui l'a créé. Il n'y a pas de clé d'API publique dans cette version.

## Flux

1. `POST /api/upload?tool=<outil>` : envoi de chaque fichier.
2. `POST /api/jobs` : lancement du traitement.
3. `GET /api/jobs/{id}` : consultation de l'avancement (à interroger régulièrement, par exemple toutes les secondes).
4. `GET /api/jobs/{id}/download` : téléchargement du résultat.

## `POST /api/upload?tool=<outil>`

Le corps est en multipart, avec le champ `file`.

- Le type est détecté d'après le **contenu** du fichier, pas son extension.
- La taille maximale dépend de la formule (réglable dans l'admin).

Exemple de réponse `200` :

```json
{"id": "a1b2…", "name": "contrat.pdf", "kind": "pdf", "size": 182044, "pages": 4}
```

| Code d'erreur | Statut | Cause |
|---|---|---|
| `unknown_tool` | 404 | outil inconnu |
| `too_large` | 413 | dépasse la limite de la formule |
| `bad_type` | 400 | type non accepté par l'outil |
| `corrupt_file` | 400 | PDF illisible |
| `pdf_password` | 400 | PDF protégé (sauf pour l'outil `unlock`) |
| `empty_file` | 400 | fichier vide |
| `suspicious_file` / `malware` | 400 | contrôles de sécurité (bombe zip/image, ClamAV) |
| `rate` | 429 | trop de requêtes (120/min/IP) |

## `GET /api/files/{id}/thumb/{n}`

Renvoie la miniature PNG de la page `n` d'un PDF envoyé. Elle sert à l'éditeur de pages.

## `POST /api/jobs`

L'en-tête `X-CSRF-Token` est obligatoire. Sa valeur se trouve dans `<meta name="csrf-token">` de n'importe quelle page.

Exemple de corps :

```json
{"tool": "merge", "files": ["id1", "id2"], "options": {"ranges": ["1-3", ""]}}
```

La réponse est `{"id": "<job id>"}`.

Erreurs possibles :

| Code | Statut | Cause |
|---|---|---|
| `csrf` | 403 | jeton CSRF absent ou invalide |
| `expired` | 400 | fichier expiré ou d'une autre session |
| `too_many_files` | 403 | dépasse la limite de la formule |
| `batch_premium` | 403 | traitement par lot (Premium) |
| `quota` | 429 | quota du jour épuisé |
| `rate` | 429 | 30 jobs/min/IP |

## `GET /api/jobs/{id}`

Exemple de réponse :

```json
{"id": "…", "tool": "compress", "status": "queued|running|done|failed", "progress": 0.4,
 "error": null, "position": 2, "filename": "doc-compressed.pdf", "size": 90211,
 "before": 182044, "after": 90211, "text": "…", "count": 3, "ocr": true}
```

- `position` n'apparaît que lorsque le job est en file d'attente.
- `text` n'apparaît que pour `extract_text` (aperçu du texte).
- `before` et `after` n'apparaissent que pour `compress`.
- Les codes d'erreur des moteurs sont :
  - fichier : `corrupt_file`, `pdf_password`, `need_two_files` ;
  - pages : `bad_pages`, `bad_rotation`, `no_pages_left` ;
  - OCR : `ocr_page_limit`, `no_text_found` ;
  - mot de passe : `password_too_short`, `already_encrypted`, `not_encrypted` ;
  - contenu : `watermark_empty`, `no_images_found` ;
  - moteur : `engine_unavailable` (LibreOffice ou Tesseract absent), `timeout`, `conversion_failed`, `internal_error`.

## `GET /api/jobs/{id}/download`

Renvoie le fichier résultat. Si l'outil traite plusieurs fichiers séparément (lot) ou produit plusieurs images, c'est une archive ZIP. Au-delà de `FILE_TTL_MINUTES`, la réponse est `404 expired`.

## Outils et options

| `tool` | Entrées | Plusieurs fichiers | Options |
|---|---|---|---|
| `pdf_to_word` | pdf | lot | `lang` (OCR si scanné) |
| `image_to_word` | jpg png heic tiff webp | un seul .docx | `lang` |
| `word_to_pdf` | doc docx odt | lot | — |
| `pdf_to_jpg` / `pdf_to_png` | pdf | lot | `dpi` (50-600), `pages` |
| `image_to_pdf` | images | un seul PDF | `pagesize` a4/letter/fit, `orientation` |
| `merge` | pdf | un seul PDF | `ranges` (une plage par fichier) |
| `split` | pdf | lot | `mode` each/ranges/extract, `pages` |
| `compress` | pdf | lot | `level` low/medium/high |
| `organize` | pdf | — | `pages`: `[{"n":1,"rotate":90}, …]` |
| `rotate` | pdf | lot | `angle` 90/180/270, `pages` |
| `ocr` | pdf, images | lot | `lang`, `output` pdf/txt, `pages` |
| `protect` / `unlock` | pdf | lot | `password` |
| `page_numbers` | pdf | lot | `position`, `format` (ex. `{n}/{total}`), `start` |
| `watermark` | pdf | lot | `text`, `opacity` (0.05-1) |
| `extract_text` | pdf | lot | `lang` |
| `extract_images` | pdf | lot | — |

Précisions sur les options :

- `lang` : jusqu'à 3 codes parmi `fr en es de it pt`, séparés par des virgules.
- `pages` : par exemple `1-3,5`. Une valeur vide signifie toutes les pages.
- Le traitement par lot (« lot » dans le tableau) est réservé aux formules payantes.
