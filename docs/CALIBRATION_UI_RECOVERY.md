# Calibration — commandes grisées et reprise sans rechargement

Le statut de disponibilité des boutons dépendait de `online`, alimenté par
le polling Conversation. Un échec de ce polling grisait les commandes alors
que le canal de calibration pouvait encore fonctionner. Le test HTTP réel avec
Arduino simulé reproduit ce cas sur la version précédente : début, +50,
Conversation indisponible, KEEP de calibration encore réussi mais commandes
grisées. Le même scénario passe après correction, avec un -50 supplémentaire.
Ce test établit ce chemin de blocage ; il ne permet pas à lui seul d'affirmer
la cause réseau exacte observée sur le téléphone.

La calibration utilise désormais son propre statut de liaison, confirmé par
ses réponses. Les requêtes restent authentifiées et les conditions mécaniques
inchangées. Après arrêt ou perte de session, l'interface explique les prérequis
manquants, notamment la nouvelle confirmation mécanique. Un échec de lecture
ne supprime plus la boucle de vérification périodique.

La consigne, l'état, les erreurs et STOP restent visibles pendant le défilement.
« Arrêter et débloquer l'onglet » reste accessible même si une action manuelle
est bloquée : il invalide les anciennes réponses, relit l'authentification,
demande STOP et relit l'état. Il ne lance pas de session, ne reprend aucun
mouvement et impose une nouvelle confirmation avant de recommencer.

Tests : vrai script JavaScript avec DOM inerte, KEEP sans scintillement,
réponses tardives ignorées après STOP, récupération d'un état occupé et
nouvelle confirmation obligatoire ; serveur HTTP réel avec Arduino simulé,
suite +50 → KEEP → -50 sans actualisation. Syntaxe JavaScript vérifiée.
Cache PWA statique version calibration-3. Aucun changement de firmware,
de durée de session, de limite mécanique ou de protocole Arduino.

## Déploiement

31 tests ciblés réussis sur PC et 29 sur le Raspberry. La release
`6492da6841b3bf18db75` remplace uniquement le code Core/Mobile, avec les mêmes
profils Eyes V0.8 et trente minutes. Pas de flashage, ni START, ni commande de
position. La calibration était inactive avant l'intervention ; STOP a été
confirmé et Core/Mobile redémarrés. Les anciennes unités sont sauvegardées dans
`/home/volpe/volpe-v11-audit/calibration-ui-recovery/*.service.before`.

La validation déployée utilise HTTPS et une association temporaire ensuite
révoquée : livraison du bouton de récupération, des explications et du cache
calibration-3, route STOP, conservation des points et des compteurs API,
services actifs et bouche connectée. Aucun essai mécanique automatisé.
Rapport : `calibration-ui-recovery/live-validation.json` dans l'audit du Pi.
