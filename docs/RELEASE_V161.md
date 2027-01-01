# Volp-E v1.6.1 · Extinction depuis la veille

Cette mise à jour corrige le blocage de Companion sur « Préparation de l’extinction » après une absence de réponse de l’Arduino.

## Correctifs depuis la v1.6.0

- **Arrêt depuis la veille.** Quand les yeux sont en mode SLEEP, le Brain attend jusqu’à 1,5 seconde au lieu de 0,5 seconde avec les réglages par défaut pour recevoir la confirmation STOP. Il ne réveille pas les yeux, ne les recentre pas et ne répète pas automatiquement la commande.
- **État visible dans Companion.** Si la préparation échoue, l’application affiche « Extinction interrompue ». Elle précise si l’Arduino n’a pas confirmé l’arrêt des servos. Les commandes de réveil et d’expression restent bloquées pendant l’extinction.
- **Nouvelle tentative manuelle.** Après un STOP non confirmé, garde le Raspberry alimenté, vérifie la liaison USB et dégage les mécanismes. Dans **Contrôle**, choisis **Réessayer l’extinction** et confirme. Une demande déjà traitée ne relance pas la séquence.
- **Protection des servos.** Le relais attend toujours la confirmation de l’Arduino avant de demander l’arrêt de Linux. Une perte de connexion à Companion ne suffit pas à confirmer l’extinction.

## Validation

L’extinction depuis la veille a réussi sur Volp-E après le remontage. Les yeux sont restés fermés, l’écran s’est éteint et la LED verte d’activité du Raspberry a cessé de clignoter. Les tests en simulation couvrent la réponse tardive, la perte de confirmation et la reprise manuelle. La cause de la déconnexion USB initiale reste indéterminée.

Aucun changement de firmware, de calibration mécanique ou de schéma mémoire n’est nécessaire depuis la v1.6.0.

[Guide de récupération](https://github.com/lievren/Volp-E/blob/v1.6.1/docs/POWER-MANAGEMENT.md) · [Toutes les modifications depuis la v1.6.0](https://github.com/lievren/Volp-E/compare/v1.6.0...v1.6.1)
