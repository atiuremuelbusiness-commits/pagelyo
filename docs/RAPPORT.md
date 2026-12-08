# Rapport honnête — état au 8 décembre 2026

## Tests automatisés

`python -m pytest tests` donne **56 réussis, 0 ignoré, 0 échec**, OCR compris. Le test a été fait avec Tesseract 5.5.5, installé hors installateur Windows via micromamba et conda-forge, car l'installateur officiel plante sur ce PC.

Ce que les tests OCR ont permis de corriger :

- Une page scannée presque blanche était effacée avant la lecture (réglage du contraste trop agressif).
- Les lignes d'un tableau à bordures étaient sautées par Tesseract. Les bordures sont maintenant effacées avant la lecture.
- Les grands titres en gras ne sont pas abîmés par cet effacement des bordures (vérifié de 48 à 110 px).
- Le chemin des langues était mal transmis sous Windows.

Vérifié aussi dans le navigateur : une facture en français, avec un titre en gras, des accents et un tableau à bordures, ressort en Word avec un texte exact et un vrai tableau de 3 colonnes.

## Ce qui fonctionne et a été testé

| Fonction | Tests | Vérifié dans le navigateur |
|---|---|---|
| PDF → Word (PDF avec texte) | ✅ | — |
| Word → PDF (vrai LibreOffice 26.8) | ✅ | — |
| PDF → JPG / PNG, image → PDF | ✅ | — |
| Fusionner (avec plages par fichier), diviser (3 modes), organiser, pivoter | ✅ | ✅ fusionner, organiser |
| Compresser (3 niveaux, jamais plus gros que l'original) | ✅ | — |
| Protéger (AES-256), déverrouiller (avec le mot de passe) | ✅ | — |
| Numéros de page, filigrane, extraction du texte et des images | ✅ | — |
| Traitement par lot (Premium) et ZIP | ✅ | — |
| Upload sécurisé : type détecté par le contenu, bombe zip, taille, isolement par session | ✅ | ✅ |
| Suppression automatique des fichiers (TTL) et reprise des jobs interrompus | ✅ | — |
| Quotas par formule, bonus de parrainage | ✅ | — |
| Comptes : inscription, connexion, mot de passe oublié, export et suppression RGPD | ✅ | ✅ inscription, tableau de bord |
| CSRF, limitation de débit, en-têtes de sécurité (CSP), admin invisible (404) | ✅ | — |
| Admin : statistiques, utilisateurs, prix modifiables, limites, blog, messages | ✅ | ✅ statistiques ; prix modifié et visible sur la page Tarifs |
| Webhooks Stripe signés (abonnement, échec de paiement, annulation, idempotence) | ✅ avec des événements signés localement | — |
| SEO 6 langues : slugs traduits, hreflang + x-default, sitemap, robots, JSON-LD | ✅ | ✅ |
| Migration Alembic : upgrade, check, downgrade, upgrade | ✅ | — |
| Message clair si un moteur (OCR ou LibreOffice) est absent | ✅ | ✅ |

## Implémenté mais NON validé

- **OCR sur de vrais scans et photos de téléphone** : il est validé sur des images générées (6 langues, flou, faible qualité, HEIC, TIFF multipage, PDF scanné, tableaux). Les vraies photos (perspective, ombres, papier froissé) n'ont pas été testées. La détection des tableaux sans bordures repose sur l'alignement des colonnes et pourra demander des ajustements.
- **Stripe en production (clés live)** : jamais testé, aucun paiement réel n'a été fait. **En mode test, tout a été validé de bout en bout le 08/12/2026** avec le vrai Stripe et la Stripe CLI pour les webhooks :
  - souscription Premium mensuelle avec la carte 4242 (création automatique du produit et du prix) ;
  - webhooks reçus et acceptés ;
  - compte passé en Premium ;
  - portail client puis résiliation : Premium maintenu jusqu'à la fin de la période, et le tableau de bord affiche « Se termine le… » ;
  - paiement refusé (`card_declined`) : statut `past_due`, Premium gardé pendant la période de grâce.

  Ces essais ont révélé un défaut, corrigé et couvert par un test : les versions récentes de Stripe signalent une résiliation par `cancel_at` et non plus par `cancel_at_period_end`.
- **Envoi d'e-mails** : sans SMTP, les e-mails sont écrits dans les logs. L'envoi réel n'a pas été testé.
- **Docker / Caddy / Postgres** : les fichiers sont écrits, mais Docker n'est pas installé sur ce PC. **Le build n'a pas été exécuté.** Les tests utilisent SQLite. Le code SQLAlchemy est portable, mais Postgres n'a pas été testé.
- **ClamAV** : le code est en place, mais il n'a pas été testé.

## Limites connues

- Un seul processus : la file des tâches est en mémoire. C'est adapté au lancement ; pour plusieurs serveurs, il faudra passer à Redis + RQ (ARCHITECTURE.md).
- PDF → Word : la mise en page complexe (colonnes, formulaires) peut être imparfaite. pdf2docx a ses limites.
- Les pages légales ES, DE, IT et PT s'affichent en anglais.
- Pas de clé d'API publique pour les développeurs : l'API sert l'interface web.
- Pas de connexion via Google ou Apple : seulement e-mail et mot de passe.

## Ce qui demande une intervention extérieure

1. **Licence AGPL (PyMuPDF)** : réglé le 08/12/2026. Le code est publié sous AGPL-3.0 sur https://github.com/atiuremuelbusiness-commits/pagelyo, avec un lien depuis le pied de page et les mentions légales (`SOURCE_URL`). À chaque mise à jour du site en ligne, il faut aussi pousser le code sur GitHub.
2. **Juridique** : identité de l'entreprise, médiateur de la consommation, relecture des CGV et de la politique de confidentialité, vérification de la marque et du domaine « Pagelyo ».
3. **Comptes à créer (par vous)** : VPS, domaine, Stripe, SMTP. Voir MISE-EN-LIGNE.md.
4. **OCR** : relancer `pytest` une fois sur le serveur Docker (autre version de Tesseract, celle de Debian), puis essayer quelques vraies photos de documents.
