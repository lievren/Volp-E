# Calibration V0.8 — durée, ±50 et stabilité des commandes

La V0.7 impose dix minutes au firmware et 1,4 s de bail côté Python. La page
utilisait le même état « occupé » pour les commandes et les KEEP périodiques,
désactivant puis réactivant les boutons plusieurs fois par seconde.

La V0.8 change seulement la bannière et le plafond Arduino à trente minutes.
Le watchdog de perte de liaison reste exactement à deux secondes. Aucune
calibration mécanique, limite PWM, vitesse ou animation n'est changée.
Le nouveau driver reconnaît explicitement 0.8 et exige la bannière correspondante.

La page sépare requêtes de présence, lectures et actions manuelles. Les KEEP
ne désactivent plus les boutons ; les clics attendent un KEEP en cours sans
déclencher deux mouvements. STOP part sans attendre et invalide les réponses
tardives. Un délai court de transport KEEP permet de confirmer à nouveau la
présence après un retard ponctuel, jamais de rejouer un mouvement. La session
expire sans reprise si le firmware ou le serveur ne la confirme plus.
Le bail Python est 1,8 s, calculé avant l'envoi série, et reste inférieur au
watchdog Arduino même en cas d'acquittement lent. V0.7 reste limitée à dix
minutes ; l'interface affiche toujours la durée correspondant au firmware.

±50 µs : une action numérotée, cinq sous-pas de 10 µs, espacés de 120 ms.
La destination complète est vérifiée avant toute écriture. STOP interrompt
l'attente et le verrou série vérifie l'annulation avant chaque sous-pas.
Une séquence échouée n'est jamais rejouée automatiquement.

Les repères de travail sont sauvegardés atomiquement dans un brouillon privé,
distinct du profil complet. Ils sont conservés après arrêt, nouvelle session
et redémarrage, sans reprise de position ni de mouvement. Une confirmation
permet de vider le brouillon à l'arrêt ; le profil complet n'est pas supprimé.
Avant le déploiement, préserver les points encore en RAM de l'ancienne release,
notamment neutre 1480 µs et maximum 1730 µs observés ; relire les dernières
valeurs au moment de l'arrêt pour ne pas écraser des mesures plus récentes.

## Validation préparatoire

385 tests exécutés sur PC, 377 réussis et 8 ignorés ; 30 tests ciblés réussis
sur le Raspberry, notamment les harness C++ V0.7/V0.8 exécutant la source avec
PWM inertes. Le test JavaScript exécute le vrai script UI contre un DOM et
HTTP inertes : vingt KEEP sans changement d'état des boutons, un ±50 unique,
STOP prioritaire et réponse KEEP tardive incapable de réarmer la session.
Syntaxe JS vérifiée. Compilation Uno : 14 940 octets flash, 863 octets RAM statique.

Release préparée : `b67a3e7f695e6d4ab564` ; archive SHA-256
`aed99697f38538d91552f0aa97b26df5e6fd3ad74ce4ed1cdf3d4c0cfe11a58a`.
Binaire V0.8 SHA-256 :
`95514a97437ebe07b64e6a59023bcf23a0487105dd05084569f86e1c299e054f`.
Ancien firmware V0.7, unités, profil et release sont conservés.
La configuration 0.8 et les nouvelles unités sont préparées mais non activées.
Le flashage attend un nouvel accord ; aucune commande mécanique de test n'a
été envoyée pendant ce développement. Après accord, valider seulement protocole,
STOP, conservation des repères et livraison HTTPS des boutons, sans démarrer
la calibration à l'insu de l'opérateur.
