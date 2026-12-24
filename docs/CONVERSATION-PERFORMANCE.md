# Performances conversationnelles — audit du 23 décembre 2026

## Comparaison après activation le 24 décembre

Deux sessions volontaires sur le Pi, premier groupe de huit réponses cloud terminées, deuxième groupe de sept. Un tour annulé exclu du premier groupe. Les questions et les délais réseau varient. Avec ces effectifs le p95 est le maximum. Les temps sont en millisecondes.

| Mesure | Avant médiane / p95 | Après médiane / p95 |
|---|---:|---:|
| Fin de parole détectée | 600 / 602 | 600 / 601 |
| Transcription | 874 / 1 589 | 890 / 1 858 |
| Contexte | 1,50 / 7,60 | 1,16 / 2,92 |
| Réponse cloud | 1 183 / 2 651 | 1 381 / 3 213 |
| Synthèse | 228 / 634 | 221 / 541 |
| Préparation du lecteur | non isolée | 31 / 36 |
| Délai résiduel, préparation du lecteur incluse | 246 / 306 | 65 / 73 |
| **Dernière trame vocale → lancement du lecteur** | **3 325 / 5 292** | **3 177 / 5 327** |
| Accusé de la bouche | 72 / 82 | 68 / 92 |
| Retour au VAD | 713 / 723 | 710 / 719 |

Le résidu est calculé pour chaque tour en retirant du délai avant lecture la détection de fin, la transcription, le contexte, la réponse cloud et la synthèse. Il inclut les transitions, les attentes entre étapes et la préparation du lecteur. Il ne mesure pas exclusivement le RMS. Les quantiles portent ensuite sur ces différences, pas sur la différence des quantiles.

Le gain médian observé de 148 ms sur le délai total n’établit pas une causalité sur deux petits groupes. Le p95 ne s’améliore pas. Pour réduire davantage la latence, étudier en priorité la réception progressive du texte avec annulation, validation des intentions et un seul lecteur. Cette refonte demande une validation séparée. Le retour en écoute reste conditionné par la protection anti-écho. Le micro est coupé et le suivi a repris après la seconde série.

## Dialogue réel du 24 décembre, avant optimisation audio

Sur le Pi avec Coral, huit tours audio cloud terminés et un tour annulé. Le tableau exclut le tour annulé. Les huit observations ne suffisent pas pour caractériser la longue traîne. Avec le rang supérieur utilisé ici, le p95 est le maximum. Aucun texte ni enregistrement dans ces mesures.

| Durée en ms | Médiane | p95 |
|---|---:|---:|
| Début de parole → confirmation | 176 | 400 |
| Dernière trame vocale → segment prêt | 600 | 602 |
| Capture avec silence final | 3 213 | 6 423 |
| Transcription | 874 | 1 589 |
| Contexte, dont mémoire | 1,50 | 7,60 |
| Mémoire seule | 1,09 | 6,75 |
| Appel conversationnel jusqu’au JSON complet | 1 183 | 2 651 |
| Synthèse locale avant préparation du lecteur | 228 | 634 |
| **Dernière trame vocale → lancement du lecteur** | **3 325** | **5 292** |
| Lancement → accusé SPEAKING | 72 | 82 |
| Fin de lecture → reprise VAD | 713 | 723 |

La cible de 2 s est dépassée avant même le premier son. La transcription et la génération cloud dominent. Les 700 ms de protection contre l’écho expliquent l’essentiel du délai de reprise. Les durées incluent des étapes imbriquées et les médianes ne s’additionnent pas. Le premier token et le son physique restent inconnus. L’API agrège toutes les traces, y compris les annulations. Pour reproduire ce tableau, filtrer `recent` sur audio, cloud et completed avant calcul, en relevant les compteurs avant et après. La liste récente contient dix entrées maximum.

## Optimisations locales du 24 décembre

- HTTPX 0.28.1 conserve un seul contexte TLS vérifié disponible par transport. Les requêtes concurrentes empruntent des contextes distincts. Chaque appel ferme son propre client et ses connexions. Aucune reprise de socket entre boucles asyncio. Redémarrer le Core après une mise à jour du magasin de certificats. Sur le Pi, 20 paires alternées après échauffement sans réseau donnent 54,3 → 1,6 ms de préparation médiane du client, p95 59,7 → 3,7 ms. Ce gain ne réduit ni le transit ni le temps serveur.
- Sur Python 3.9 little-endian, le calcul RMS de la bouche passe en code natif standard avec une vue sur le PCM. Pas de changement du son. Fenêtres de 20 ms et seuil de silence identiques, erreur d’ouverture inférieure à 1/7000. Repli Python si le module manque ou dès Python 3.11. La variante Python avec deux itérateurs était plus lente et a été écartée.
- La nouvelle durée `playback_setup` sépare la préparation du lecteur (lecture WAV, enveloppe et lancement du processus) de la synthèse. Comparer une nouvelle série de dialogues au tableau avant de conclure à un gain de bout en bout.

Mesure sur le Pi avec le code candidat, dix paires alternées sur les mêmes 440 832 octets de données de test à 22 050 Hz, sans lecture sonore. Calcul de l’enveloppe complète en **178,8 ms contre 5,5 ms** de médiane. Nombre de niveaux identique et écart maximal vérifié sous 1/7000. Ne pas extrapoler à des phrases de durée différente.

## Mesures reproductibles

`tools/pi_conversation_benchmark.py --samples 100 --output /CHEMIN_PRIVE/benchmark.json` utilise le vrai Core, une mémoire temporaire de 20 préférences synthétiques et un fournisseur factice. Aucun son, microphone, servo ou appel API. Employer le Python isolé du Core depuis la release testée. Ce benchmark ne mesure pas une conversation cloud.

| Pi 3A+, 100 tours synthétiques | Avant, médiane / p95 | Après |
|---|---|---|
| Préparation du contexte mémoire | 5,319 / 6,737 ms | 2,337 / 2,985 ms |
| Tour texte factice complet | 9,131 / 12,164 ms | 5,850 / 8,105 ms |
| Fin de parole → premier son réel | Non mesuré | Non mesuré |
| Premier token cloud | Non observable en réponse JSON complète | Non observable |

Relevés réels sur le Pi, avec fournisseur factice ; la charge USB variait entre les fenêtres. Ce ne sont pas des gains mesurés sur le cloud.

Comparaison appariée supplémentaire, dans le même processus et en alternant les ordres : ancien calcul 5,002 ms médiane / 6,243 ms p95 ; nouveau 2,274 / 3,375 ms. Cette mesure isole mieux la sérialisation, sans appel cloud.

Optimisation réalisée : le budget de caractères du contexte est calculé en sérialisant chaque souvenir une seule fois. Même ordre, mêmes souvenirs, même limite et mêmes caractères Unicode ; suppression des sérialisations répétées de la liste entière. Le gain attendu est modeste, sans prétendre résoudre à lui seul la latence vocale.

## Instrumentation sans conversations enregistrées

`volpe.performance` garde au plus 128 traces monotones en RAM, dix résumés récents et les médianes/p95. Aucune phrase, aucun PCM, aucun secret. Compteurs accessibles dans Composants et via `/performance/state` (authentifié en HTTPS ; API Core seulement sur loopback). Relevé : `tools/pi_conversation_benchmark.py --report-url http://127.0.0.1:8766/performance/state --output /CHEMIN_PRIVE/latences.json`.

Étapes : début VAD, confirmation, dernière trame vocale, segment prêt, STT, mémoire, contexte, requête/réponse complète, TTS, lancement du lecteur, accusé de rendu SPEAKING, retour effectif du lecteur VAD. Une valeur absente reste null. Le lancement d'aplay n'est pas la mesure acoustique du premier son ; l'accusé du renderer n'est pas un photodiagnostic. Les échantillons interrompus sont identifiés. Les mesures après rejeu synthétique et après vraies sessions ne doivent pas être agrégées pour annoncer une performance matérielle.

## Décisions

- Silence final 600 ms, écho 700 ms et seuils WebRTC conservés : baisser sans essai voix augmenterait les coupures et l'auto-déclenchement. La cible de retour en écoute sous 300 ms n'est donc pas actuellement garantie.
- Capture/traitement séparés ; file de deux segments et annulation des générations obsolètes déjà présentes. Un seul dialogue et un seul lecteur ; interface HTTP indépendante. Pas de modèle local volumineux ajouté.
- Le transport HTTP collecte actuellement une réponse JSON complète. Son `client.stream()` limite la mémoire, mais n'est pas un streaming de tokens. TTFT reste inconnu. Le traitement par phrases, la synthèse progressive et la réutilisation HTTP nécessitent une conception commune du budget, des expressions JSON et des annulations à travers la boucle asyncio ; pas de refonte spéculative dans cet audit.
- eSpeak est lancé par réponse ; son coût réel est désormais mesurable. Ne pas garder un second moteur résident sans mesure RAM/latence justifiant ce coût.
- Le pipeline reste demi-duplex avec le micro USB actuel, pour éviter l'écho et le bruit des servos. Arrêter depuis l'app annule la voix ; le barge-in acoustique fiable attend la validation AEC.
- Historique court borné et souvenirs choisis conservés ; personnalité française et budgets inchangés. Une reprise après extinction dispose d'un checkpoint explicite, voir POWER-MANAGEMENT.md.

Pour établir une vraie médiane/p95 : démarrer volontairement une session depuis l'app, faire au moins dix échanges courts et longs, avec pauses, interruption et perte réseau, puis exporter uniquement les statistiques. Aucun microphone n'est activé automatiquement par l'audit.
