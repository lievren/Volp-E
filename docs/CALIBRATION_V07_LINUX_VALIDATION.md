# Calibration V0.7 — validation préparatoire Linux

Après retour de l'accès réseau, le paquet `3afaf114c5609f979c2c` a été transféré
et ses empreintes vérifiées dans une nouvelle release inactive du Raspberry.
Le 5 décembre 2026, 51 tests ciblés ont réussi sur le Pi : firmware C++ avec
PCA9685 inerte, calibration Python simulée, passerelle HTTPS réelle avec
certificat de test et association/CSRF, suivi et entretien.

Le test C++ exécute la source V0.7 et vérifie : première impulsion exclusivement
explicite, enveloppe électrique, pas limités, délai minimal, refus des mouvements
normaux en calibration, coupure après deux secondes sans commande, expiration
à dix minutes même avec KEEP réguliers, STOP et absence d'impulsions verticales
pendant les animations habituelles. Aucune commande mécanique n'est envoyée
par ces tests ; ils ne mesurent pas la mécanique du canal 3 réparé.

La liaison réelle du firmware V0.6 a confirmé l'arrêt via l'API existante.
Les binaires V0.6 et V0.7 ont été vérifiés par SHA-256. Un profil Eyes 0.7
avec START, suivi et micro au démarrage désactivés et deux unités Core/Mobile
sont préparés dans `/home/volpe/volpe-v11-audit/calibration-v07-prepared`.
Les unités précédentes, l'ancien profil et le binaire V0.6 restent conservés.
Le candidat V0.7 n'est pas encore flashé, les nouvelles unités ne sont pas actives.

Le déploiement nécessite un accord distinct pour flasher V0.7 et redémarrer
brièvement Core/Mobile. Après accord, ne tester que bannière/CAPS/STATUS/STOP et
lecture de l'onglet, sans CAL3:BEGIN ni START. Les essais physiques attendront
la préparation et la confirmation explicite de l'opérateur dans l'application.
