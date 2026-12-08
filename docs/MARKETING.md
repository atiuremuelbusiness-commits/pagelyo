# Kit marketing Pagelyo

> Aucun chiffre de volume de recherche ni de part de marché n'est inventé ici. Les volumes de mots-clés sont à mesurer avec Google Search Console après le lancement, ou avec un outil comme Google Keyword Planner. Les informations sur les concurrents viennent de connaissances générales et **doivent être revérifiées sur leurs sites** : prix et limites changent souvent.

## 1. Concurrence

| Concurrent | Forces | Faiblesses exploitables |
|---|---|---|
| **iLovePDF** | Marque très connue, gamme d'outils complète, applications | Interface chargée, offre gratuite limitée sur les gros fichiers et le traitement par lot |
| **Smallpdf** | Design soigné, notoriété | Offre gratuite très restreinte (quelques tâches), abonnement parmi les plus chers |
| **PDF24** | Gratuit, aussi en logiciel de bureau | Publicité, interface datée |
| **Adobe Acrobat en ligne** | Référence du PDF, confiance | Inscription poussée, gratuit très limité, cher |
| **Sejda / PDF2Go / Online-Convert** | Outils avancés | Limites horaires sur le gratuit, expérience moins fluide |

**Espace à prendre :**

1. **Image → Word avec un vrai OCR** qui reconstruit titres, paragraphes et **tableaux**, en 6 langues européennes. C'est souvent payant ou médiocre ailleurs.
2. **Prix bas et lisible** : 4,99 €/mois ou 19,99 €/an.
3. **Confidentialité concrète** : fichiers supprimés juste après le traitement pour les originaux, sous 60 minutes pour les résultats, sans IA externe et sans publicité, hébergement européen.
4. **Sans inscription** pour l'usage courant.

## 2. Positionnement

- **Promesse :** « Vos PDF et vos photos de documents, en Word modifiable, en quelques secondes. Sans pub, sans inscription, fichiers supprimés automatiquement. »
- **Cible principale :** étudiants, indépendants, assistants administratifs et petites entreprises qui reçoivent des scans ou des photos de documents à retravailler.
- **Ton :** simple, direct, rassurant. Pas de jargon. Vouvoiement en français.
- **Preuves à montrer :** une démonstration avant/après (photo d'un tableau devenue un tableau Word), un compteur de suppression des fichiers, l'hébergement dans l'UE.

## 3. Référencement (SEO)

Chaque outil a sa page dans 6 langues, avec titre, description, FAQ et données structurées. On se concentre sur les **intentions de recherche** suivantes, sans chiffres inventés : on les priorisera avec Search Console.

- FR : « convertir image en word », « photo en word », « pdf scanné en word », « jpg en word », « compresser pdf », « fusionner pdf », « pdf en word gratuit »
- EN : « image to word », « jpg to word », « scanned pdf to word », « compress pdf », « merge pdf »
- ES, DE, IT, PT : les équivalents sont déjà intégrés dans les titres et les URL traduits (`app/locales/*.json`).

**Calendrier éditorial** : 2 articles par semaine, publiés depuis l'admin, chacun relié à un outil.

1. Comment convertir une photo de document en Word modifiable (avec ou sans tableau)
2. PDF scanné ou PDF texte : comment savoir, et comment le convertir
3. Compresser un PDF pour l'envoyer par e-mail : quel niveau choisir
4. Fusionner des PDF dans le bon ordre, et seulement certaines pages
5. Protéger un PDF par mot de passe : ce que fait vraiment le chiffrement AES-256
6. OCR : pourquoi choisir la bonne langue change le résultat
7. Les 5 erreurs qui ruinent la conversion d'une photo en texte (lumière, angle, flou…)
8. Convertir un relevé ou une facture en tableau Word

Ensuite, traduire les articles qui marchent le mieux dans les 5 autres langues.

**Liens entrants (gratuits) :** répertoires d'outils (AlternativeTo, Product Hunt, Capterra en offre gratuite), réponses utiles sur des forums d'étudiants ou d'indépendants (sans spam), une page « outils » de blogs universitaires.

## 4. Plan de lancement (gratuit)

| Semaine | Action |
|---|---|
| S-1 | Search Console, Bing Webmaster, sitemap soumis. 6 articles publiés. Comptes sociaux créés. |
| S0 | Lancement sur Product Hunt (mardi à jeudi), publication sur LinkedIn, présentation sur Indie Hackers et sur Reddit (r/SideProject, en respectant les règles de chaque sous-forum). |
| S0 à S4 | 3 vidéos courtes par semaine (TikTok, Reels, Shorts) : démos avant/après de 15 à 30 secondes. |
| S2 | Inscription sur AlternativeTo comme alternative à iLovePDF, Smallpdf et PDF24. |
| S4 | Bilan : pages qui convertissent, outils les plus utilisés (admin), requêtes Search Console. Ajuster les pages et les articles. |

## 5. Réseaux sociaux

Formats de vidéos courtes, filmées en écran plus téléphone :

1. **« Ton prof t'a envoyé une photo de tableau ? »** Photo floue, puis Pagelyo, puis tableau Word propre. Texte à l'écran : « 10 secondes. Gratuit. »
2. **« Ce PDF fait 25 Mo, Gmail le refuse »**, puis compression, puis « 3,1 Mo », puis envoi.
3. **« Remets ces pages dans l'ordre »** : glisser-déposer dans l'éditeur de pages.
4. **« Où vont tes fichiers ? »** Pagelyo les supprime : montrer le message d'expiration.

Légendes types :

- FR : « Photo de document en Word modifiable, tableaux compris. Gratuit, sans inscription. Lien en bio. »
- EN : « Turn a photo of a document into an editable Word file — tables included. Free, no sign-up. »

## 6. Parrainage (déjà intégré)

- Chaque compte a un lien `/signup?ref=CODE`, visible dans son tableau de bord.
- Chaque ami inscrit offre **50 conversions bonus** au parrain (réglable dans l'admin).
- Message de partage suggéré : « J'utilise Pagelyo pour convertir mes PDF et photos en Word. Gratuit, sans pub : [lien] »

## 7. E-mails (modèles)

**Bienvenue** (à brancher sur votre SMTP ou outil d'e-mailing)

> Objet : Bienvenue sur Pagelyo
> Bonjour {{prénom}}, votre compte est prêt. Astuce : pour une photo de document, choisissez la langue du texte avant de convertir, le résultat est bien meilleur. Bonne conversion !

**Relance quota atteint**

> Objet : Vous avez atteint votre limite du jour
> Votre quota gratuit se recharge demain. Si vous avez besoin de plus, Premium débloque 300 tâches par jour, les lots et l'OCR jusqu'à 100 pages, pour 4,99 €/mois, sans engagement.

## 8. Publicités : MODÈLES SEULEMENT

> **Aucune campagne n'est lancée.** Ces textes sont prêts à l'emploi si vous décidez un jour d'un budget.

**Google Ads (recherche), FR**

- Titres : « Image en Word avec OCR » | « Photo → Word modifiable » | « Gratuit, sans inscription »
- Descriptions : « Convertissez photos et scans en Word, tableaux compris. Fichiers supprimés automatiquement. » | « 18 outils PDF. Sans publicité. Premium dès 4,99 €/mois. »

**Meta / TikTok (vidéo)**

- Accroche : « Arrête de retaper tes documents. »
- Texte : « Prends en photo, dépose sur Pagelyo, récupère un Word modifiable. »
- Bouton : « Essayer gratuitement »

**Suivi :** ajoutez des paramètres UTM (`?utm_source=…&utm_campaign=…`) aux liens. Les statistiques internes de l'admin comptent les pages vues sans cookie, mais n'attribuent pas les sources.
