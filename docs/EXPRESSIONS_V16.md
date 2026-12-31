# Volp-E v1.6.0 · Expressions et suivi

## Expressions spontanées

Dans **Plus → Personnalité**, choisir le niveau et enregistrer au repos. Le réglage local est désactivé sur une installation neuve. Les expressions manuelles restent disponibles séparément.

- **Douces** alterne curiosité et sourire avec un délai aléatoire de 35 à 65 secondes entre deux tentatives.
- **Vives** ajoute la surprise et réduit ce délai à 18 à 35 secondes.
- Les deux niveaux autorisent les expressions proposées pendant les réponses vocales. Les réactions silencieuses demandent trois secondes de suivi stable. Elles restent suspendues pendant une session vocale, une maintenance ou la veille. Le compteur se consulte en rouvrant Personnalité.

Le contrôleur reçoit les mêmes commandes que pour les expressions manuelles. Aucune commande START, aucune nouvelle valeur de calibration et aucun appel de transcription ne sont générés par le planificateur. Le suivi reprend après la pause habituelle des expressions.

Pour valider sur le robot, observer une première réaction puis la reprise du suivi. Passer en veille et vérifier que les yeux restent fermés. Après réveil, vérifier le suivi et la conversation. Le compteur porte sur les commandes acquittées, pas sur une mesure mécanique.

## Curiosité, observation et réflexion

- Après au moins 12 secondes sans cible avec des images récentes, trois secondes de suivi au retour favorisent une expression curieuse. Le délai minimal entre expressions reste actif.
- En dehors des sessions vocales, le regard glisse brièvement sur le côté puis revient au visage. En mode Vives, la première observation demande 8 à 13 secondes de suivi stable sans autre expression. Une cible mobile ou perdue réinitialise cette attente.
- Pour une réponse vocale avec filtrage des servos actif, le regard peut se décaler légèrement vers le haut et le côté après 350 ms de réflexion. La réponse parlée interrompt cet écart. Les réponses rapides peuvent ne produire aucun mouvement.
- Le réglage Expressions spontanées contrôle ces comportements. Les compteurs de Personnalité sont relus à l’ouverture de la rubrique. Curiosité compte les expressions curieuses silencieuses acquittées, observation et réflexion comptent les débuts de gestes calculés. Aucun capteur ne mesure ici le déplacement mécanique réel.

## V1.6.0-alpha.3 · Continuité du ton

Lors du relevé avant migration, le Brain en mode Vives cumulait 52 observations, 7 réflexions et 22 expressions silencieuses dont 10 curieuses. Le suivi était actif, avec une erreur de sortie cumulée. Les trois comportements ont été validés visuellement.

Après une réponse vocale terminée, Volp-E garde en RAM une étiquette de ton et une échéance. La joie et la curiosité durent 30 s, la surprise et le calme 12 s. Répéter le même ton avant expiration porte ces durées à 45 et 18 s. Une réponse neutre ou la veille réinitialise cet état. Personnalité affiche la valeur à l’ouverture. Expressivité sur Discret désactive cette continuité.

Le ton peut nuancer la réponse suivante si le sujet s’y prête. La joie et la curiosité peuvent orienter le choix de la prochaine expression silencieuse déjà autorisée, sans répétition immédiate. Les gestes et la bouche utilisent les commandes existantes. Aucun changement de voix, de fréquence des gestes ou de limites mécaniques.

## V1.6.0-alpha.4 · Reprise du regard

Après validation du ton en conversation, le suivi logique restait en TRACKING malgré la perte de la liaison série. Trois relevés sur 12 secondes montraient 1 423 commandes et une erreur de sortie. La cause de la coupure reste à établir.

Companion indique désormais quand le suivi nécessite une relance. Arrêter l’écoute, dégager les mécanismes et choisir « Relancer les yeux » dans Regard. Confirmer uniquement si les yeux peuvent bouger. Le bouton réutilise la commande explicite du Brain. Une actualisation de la page ne déclenche aucun mouvement. La veille, l’entretien et l’arrêt prioritaire gardent leurs commandes dédiées.

### Endurance du 29 décembre 2026

Essai utilisateur de 10 minutes sans immobilisation. Les compteurs couvrent environ 20 minutes depuis le lancement du Brain à 23 h 07, sans redémarrage. Sur les trois relevés espacés de 6 secondes, 2 601, 2 626 puis 2 649 commandes physiques, zéro erreur de sortie, liaison connectée et suivi actif. Le dernier contrôle après déploiement indiquait 126 commandes. Le journal du Brain compte 19 échanges terminés et aucune entrée audio_failed sur la période. Les 20 expressions silencieuses incluent 9 curiosités. Les autres compteurs indiquent 12 observations et 8 réflexions.

Température ponctuelle de 60,1 °C, indicateur 0x80008. La panne série ne s’est pas reproduite. La reprise après coupure reste validée en simulation uniquement pour cette version. Prochain contrôle en conditions réelles, mise en veille puis réveil depuis Companion et reprise du suivi sur les deux axes sans intervention supplémentaire.

## V1.6.0-rc.1 · Stabilisation de la veille

Sur l’alpha.4, l’utilisateur a confirmé la fermeture et l’immobilité des yeux, puis la reprise du suivi, des expressions et de la synchronisation labiale. Après le réveil, le compteur est passé de 4 477 à 4 518 commandes sur 12 secondes. Une protection des servos a bloqué une demande de suivi (ServoMaintenanceError). Aucun EyesTimeoutError dans le journal du Brain sur cette période.

La version candidate suspend les intentions de suivi quand la veille, l’entretien ou la préparation à l’arrêt réserve les servos. Elle abandonne la commande en attente si cette réservation commence avant l’accès série et renouvelle la négociation des capacités au retour. La protection du pilote reste en place. Les limites mécaniques et le firmware sont inchangés.

Pour valider sur le robot, relever les erreurs de sortie, mettre en veille pendant 30 secondes puis réveiller Volp-E. Vérifier la reprise des deux axes, les expressions et la synchronisation de la bouche pendant une réponse. Comparer ensuite les compteurs et le journal du Brain. Une panne série réelle reste distincte de ce blocage et nécessite une relance explicite.

### Retour d’utilisation du 31 décembre 2026

La RC1 a été utilisée pendant plus de 24 heures avec montage de la tête, changement de ports sur le hub USB et plusieurs redémarrages. L’utilisateur rapporte un fonctionnement satisfaisant et un avertissement passager à la réouverture de Companion pendant une conversation. La durée couvre plusieurs démarrages.

Les journaux disponibles depuis le déploiement contiennent 102 échanges terminés, aucune entrée audio_failed et deux dépassements du délai de réponse des yeux. Au dernier relevé, les quatre services étaient actifs, le micro coupé et la liaison Arduino connectée avec 2 371 commandes et zéro erreur de sortie depuis le démarrage du Brain. Ces compteurs sont remis à zéro à chaque lancement.

En cas de lecture impossible de l’état, Companion avertit que l’écoute peut rester active. Le test test_companion_reconnect simule une lecture en échec puis une lecture réussie. Il vérifie que le prochain contrôle est programmé après 2,5 secondes puis revient à une seconde, sans commande audio. Fermer la page ne garantit pas l’arrêt du microphone. Utiliser « Arrêter l’écoute et la voix » avant de quitter pour couper l’écoute.
