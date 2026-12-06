# Eyes V0.14 — veille verrouillée

Flashé et relu le 6 décembre 2026 après accord explicite du propriétaire,
qui a autorisé cette intervention avec les servos branchés. STOP confirmé avant
le reset. Pour les interventions futures, préparer les mécanismes et obtenir
à nouveau l'accord de flashage. Voir [le rapport](../../docs/SLEEP_MODE.md).
Les conversions, bornes, neutres et animations éveillées de V0.13 sont conservés.

`MODE:SLEEP` ferme les quatre paupières à leur fermeture de clignement existante
en 900 ms, en maintenant les axes de regard là où ils se trouvent. Il faut un
START préalable depuis STOP. Le firmware suspend ses clignements, regards
autonomes et suivi ; il conserve les impulsions de maintien des paupières.
`STATUS:SLEEP` indique le mode demandé, même pendant la transition de fermeture.
Le Brain attend la fin de transition avant d'afficher « En veille ».

Pendant le sommeil, seuls STATUS, CAPS, VERSION, STOP et MODE:WAKE sont acceptés,
avec MODE:SLEEP idempotent. Les autres intentions répondent ERR:SLEEPING,
y compris START et la calibration. MODE:WAKE rouvre progressivement au neutre
et reprend IDLE ; le Brain peut ensuite reprendre le suivi précédemment actif.
STOP garde la priorité, coupe les impulsions et efface le mode firmware ; le
Brain conserve son verrou de veille jusqu'au réveil explicite de l'opérateur.

Le fichier privé `sleep-state.json` bloque START automatique après redémarrage
du Brain. Un reset de l'Uno laisse ses sorties en STOP : il ne connaît pas la
position physique des paupières, à vérifier après une coupure d'alimentation.
Les servos restent alimentés pour maintenir les paupières pendant la veille.
