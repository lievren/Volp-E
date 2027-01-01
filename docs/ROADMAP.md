# Volp-E · Feuille de route

[Version stable v1.6.1](https://github.com/lievren/Volp-E/releases/tag/v1.6.1) · [Guide du robot](../README.md) · [Audit embarqué](SYSTEM-AUDIT.md)

## Version publiée · v1.6.1

La [v1.6.1](RELEASE_V161.md) fiabilise l’extinction depuis la veille. Companion signale un arrêt interrompu et permet une nouvelle tentative si le STOP des servos reste sans confirmation.

La [v1.6.0](RELEASE_V16.md) apporte la mémoire contextuelle des projets, les expressions spontanées, la continuité du ton et la reprise manuelle du suivi.

## Prochaine étape · Autonomie sur batterie

Volp-E conserve son Raspberry Pi 3A+, ses périphériques et son architecture logicielle. La prochaine évolution prévue est l’intégration de la batterie. Elle reste à réaliser après la v1.6.1.

- Identifier les caractéristiques de la batterie et mesurer la consommation au repos, en conversation et pendant les mouvements des yeux.
- Valider l’alimentation simultanée du Pi, du hub USB, de l’audio et des servos. Surveiller les sous-tensions, la température et les pertes de liaison.
- Vérifier l’arrêt propre avant épuisement, puis mesurer l’autonomie réelle sur un cycle représentatif.

Le Raspberry Pi 5 est réservé à un robot distinct. Sa conception repartira de zéro, avec des objectifs et des critères de fiabilité définis avant le choix de l’architecture.

## Historique · v1.5.0

[Companion 1.5](COMPANION_V15.md) réunit le tableau de bord mobile, la gestion de la mémoire, le diagnostic vocal, les réglages de personnalité et du regard, les expressions et la maintenance.

**Objectif initial de la v1.4.0** — Pouvoir discuter avec Volp-E pendant une longue session, comprendre immédiatement pourquoi une réponse manque et garder un regard naturel malgré les mouvements de la personne.

Les critères ci-dessous sont des cibles de validation à discuter. Les résultats déjà observés sont indiqués séparément.

## Point de départ · v1.3.0

- Le Brain tourne sur un Pi 3A+ de 512 Mo. Le Coral alimente le suivi sur deux axes et Eyes V0.14 coordonne les six servos.
- Le [ReSpeaker](RESPEAKER-INTEGRATION.md) filtre les déclenchements liés aux servos. Il diffuse aussi la [voix Obsidienne V4](VOIX-LOCALE.md). La première phrase peut démarrer pendant la génération de la suite.
- Companion gère les sessions, la veille, le diagnostic des composants, les commandes des servos, la calibration verticale et le contrôle des services.

Les [essais sur le Pi](USB-CORAL-RESPEAKER.md) ont révélé deux difficultés. Des erreurs réseau pendant la transcription ont laissé une session sans réponse. Deux alertes USB ont aussi été observées au redémarrage des services. Les essais suivants ont réussi, mais la vision avait été lancée manuellement après le démarrage.

## Priorités de la v1.4.0

### 1. Rendre chaque échange compréhensible, même en cas de panne

Dans Companion, afficher l’étape en cours et la cause du dernier échec. Distinguer une parole mal captée, une transcription vide, un service indisponible, un quota atteint et une sortie audio en erreur. Indiquer quoi faire et le délai de reprise lorsqu’il est connu.

- Proposer de reformuler après une transcription vide. En cas de panne réseau, conserver les commandes locales et signaler le retour du service.
- Tester les cinq situations avec des erreurs simulées, puis vérifier la reprise sur le Pi après une coupure réseau contrôlée.
- **Critère de réussite** — Chaque échec donne une indication utile. La prochaine question passe après rétablissement. Aucun ancien segment vocal n’est renvoyé et aucune réponse annulée ne démarre.

### 2. Valider le démarrage et l’endurance du robot complet

Tester le Coral, le ReSpeaker, l’Uno, la bouche et Companion ensemble, avec les services habituels au démarrage.

- Effectuer trois démarrages à froid et un essai de quatre heures alternant repos, suivi, conversations volontaires et veille. Vérifier aussi l’[extinction confirmée](POWER-MANAGEMENT.md), la conservation des données et le réveil après remise sous tension.
- Relever la fraîcheur des images, les erreurs USB et audio, la liaison série, les redémarrages des services, la RAM disponible, le swap et la température. Comparer la première et la dernière demi-heure à charge similaire.
- **Critère de réussite** — Les quatre services reviennent seuls à chaque démarrage. Aucune perte durable du suivi, du son ou des commandes, aucun redémarrage imprévu. Documenter chaque alerte et son effet avant de conclure. Éviter toute réinitialisation automatique du bus partagé.

### 3. Réduire l’attente et les pauses entre les phrases

Pendant le dernier essai, le lecteur a démarré 4,41 s puis 3,14 s après la fin de parole. Ces deux mesures ne suffisent pas pour évaluer la régularité des réponses.

1. Mesurer sur la v1.3.0 au moins 30 réponses achevées, réparties entre questions courtes, longues et relances. Répéter sur la version candidate avec les mêmes conditions et les plafonds habituels, sur plusieurs jours si nécessaire.
2. Comparer la médiane et le 95e percentile du délai de lancement, les pauses entre phrases et le taux d’échec. Compter séparément les interruptions. Mesurer le premier son audible à part si un essai acoustique est possible.
3. Optimiser l’étape la plus lente d’après les [mesures du dialogue](CONVERSATION-PERFORMANCE.md). Vérifier la synchronisation de la bouche et tester Arrêter pendant la génération puis pendant la lecture.

**Cible proposée** — Réduire la médiane de 15 % sans augmenter le 95e percentile ni le taux d’échec. Conserver un seul lecteur, les budgets existants et la possibilité de revenir au profil stable.

### 4. Faire viser le visage plus naturellement

Comparer le point de fixation actuel à un point calculé dans la partie haute de la boîte de la personne. Utiliser les détections existantes du Coral. Commencer en simulation, puis proposer un essai réversible sur le robot.

| Scène | Vérification |
| --- | --- |
| Personne assise puis debout | Le regard accompagne le changement de hauteur sans rester fixé sur le torse. |
| Déplacement latéral puis arrêt | Les yeux suivent dans le bon sens et se stabilisent sans corrections répétées. |
| Deux personnes qui se croisent | Compter les changements de cible involontaires et comparer au comportement actuel. |
| Cible partiellement masquée puis absente | Éviter les sauts vers une extrémité et vérifier le retour au centre. |

**Critère de réussite** — Meilleure fixation observée assis et debout, sans hausse des changements involontaires ni perte de fluidité. Garder les limites calibrées des six servos, la coordination des paupières et la priorité de STOP.

## Après assemblage du châssis

Ces essais dépendent de la position définitive des micros, des haut-parleurs et de l’isolation des servos. Ils peuvent avancer indépendamment de la publication de la v1.4.0.

- **Interrompre Volp-E à la voix** — Vérifier que l’annulation d’écho reçoit bien la référence du son diffusé. Comparer la voix du robot seule, les servos seuls et une personne parlant pendant la réponse. Garder le mode actuel et le bouton Arrêter tant que l’écho provoque de faux déclenchements.
- **Regarder la personne qui parle** — Refaire le [diagnostic des faisceaux](DIAGNOSTIC-XVF3800.md) et l’alignement caméra-micro. Tester deux personnes en alternance, le silence et les voix simultanées. Conserver le [suivi visuel seul](SPEAKER-GAZE.md) lorsque la direction est ambiguë. La sélection acoustique reste désactivée par défaut.

## Maintenance et conditions de publication

- Préparer la migration OS et Python sur une seconde microSD lorsqu’elle sera disponible. Vérifier une sauvegarde privée, la restauration et la compatibilité du Coral avant toute migration de la carte utilisée au quotidien.
- Conserver le microphone coupé hors session volontaire, les prises de parole autonomes désactivées et les statistiques sans audio ni texte des conversations.
- Avant publication, joindre les résultats simulés et matériels séparément, les régressions éventuelles et la procédure de retour à la v1.3.0 pour le code et la configuration. Toute modification des limites mécaniques nécessite une validation explicite.
