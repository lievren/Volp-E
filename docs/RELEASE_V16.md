# Volp-E v1.6.0 · Mémoire contextuelle et expressions spontanées

Volp-E suit mieux l’avancement d’un projet d’une phrase à l’autre. Ses expressions accompagnent désormais la conversation et Companion distingue le suivi demandé d’une liaison réellement disponible.

## Mémoire des projets

- Après avoir retrouvé une fiche, Volp-E comprend une précision comme « Il en est au montage maintenant ». Le contexte vaut pour le tour suivant de la même session, pendant 90 secondes au maximum.
- Volp-E propose la modification et attend un accord explicite. Un refus conserve la fiche. Une confirmation tardive ne doit pas écraser une correction plus récente.
- Dans **Mémoire**, choisis une fiche de référence et ajoute des variantes de prononciation. En cas d’ambiguïté, Volp-E demande une précision et conserve les autres fiches.
- Le diagnostic vocal facultatif indique si le robot a retrouvé une fiche ou proposé une mise à jour.

## Expressions et conversation

- Dans **Plus → Personnalité**, choisis **Douces** ou **Vives** pour activer les réactions spontanées. Elles sont désactivées par défaut sur une nouvelle installation et ne déclenchent aucune prise de parole.
- Volp-E peut manifester sa curiosité au retour d’un visage, observer brièvement les alentours ou détourner légèrement le regard pendant sa réflexion. Le regard revient vers la personne quand la réponse commence.
- La bouche et les yeux accompagnent les expressions. Le ton de la réponse précédente peut nuancer la suivante pendant 12 à 45 secondes. Cet état temporaire disparaît en veille. Companion affiche l’humeur simulée et les compteurs de gestes.

## Suivi, veille et reconnexion

- Le suivi suspend ses commandes pendant la veille, l’entretien et la préparation à l’arrêt. Il vérifie de nouveau les capacités du contrôleur à la reprise.
- Si la liaison des yeux se coupe, Companion signale l’interruption. Arrête l’écoute, dégage les mécanismes et utilise **Regard → Relancer les yeux**. La reprise demande une confirmation.
- Si Companion perd momentanément le contact avec le robot, il réessaie après 2,5 secondes. Fermer la page ne coupe pas forcément le microphone. Utilise **Arrêter l’écoute et la voix** pour interrompre la session.

## Installation et validation

La version conserve le Raspberry Pi 3A+, le firmware Eyes 0.14 et les calibrations mécaniques. Aucun flashage supplémentaire n’est nécessaire depuis la v1.5.0. Sauvegarde la base SQLite et la configuration avant la mise à jour. Le Brain ajoute une table pour les alias de projets.

La candidate a été utilisée pendant plus de 24 heures avec plusieurs redémarrages et changements de branchements USB. Les essais ont couvert la mémoire, les expressions, le dialogue, la veille et le réveil. Deux dépassements du délai de réponse de l’Arduino figurent dans les journaux disponibles. Leur cause reste indéterminée.

[Guide de la mémoire](https://github.com/lievren/Volp-E/blob/v1.6.0/docs/BASELINE_V16_ALPHA1.md) · [Expressions et essais](https://github.com/lievren/Volp-E/blob/v1.6.0/docs/EXPRESSIONS_V16.md) · [Toutes les modifications depuis la v1.5.0](https://github.com/lievren/Volp-E/compare/v1.5.0...v1.6.0)
