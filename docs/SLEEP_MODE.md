# Mode veille — V0.14 déployée

Le bouton « Mode veille », dans Conversation, devient « Réveiller Volp-E » une
fois activé. La commande interrompt la réponse et la session vocale, coupe le
microphone, désactive les initiatives, suspend le suivi et ferme les paupières.
Les axes ne sont pas recentrés à l'endormissement lorsque les yeux fonctionnent
déjà. Le réveil retourne au neutre et restaure le suivi s'il était actif ; il
laisse le microphone et les initiatives coupés. Une conversation se relance
explicitement dans l'application.

Les servos restent alimentés pour maintenir les paupières. L'application,
le Brain et le Pi continuent de fonctionner. STOP reste disponible et coupe
les impulsions. La veille est bloquée pendant l'entretien/calibration ; le
réveil ne termine pas à lui seul un entretien déclenché séparément par STOP.
Quitter l'entretien si nécessaire puis choisir Réveiller Volp-E.

## Architecture

- Firmware V0.14 : MODE:SLEEP / MODE:WAKE, fermeture 900 ms et état SLEEP.
  Refus des animations, START, suivi et calibration pendant le sommeil.
- `SleepMode` Python : verrou et état privé persistants, annulation prioritaire,
  vérification de l'ACK puis du statut, sauvegarde atomique. Une erreur laisse
  la reprise automatique bloquée et affiche un message explicite.
- `/sleep/control` : uniquement `{"action":"sleep"}` ou `{"action":"wake"}`.
  Passerelle mobile inchangée dans son principe : association, cookie sécurisé,
  CSRF, origine et validation des paramètres. Aucun port ou service ajouté.
- `/conversation/state.sleep` : active, phase, supported, last_error.
- Gardes communes : conversation, microphone, initiatives, intentions mécaniques,
  entretien et calibration. La page de contrôle ne peut pas contourner le verrou.

L'état est stocké près de la mémoire SQLite dans `sleep-state.json`, hors Git.
Après redémarrage du Brain, la veille reste verrouillée. Si l'Uno a lui-même
redémarré, il reste en STOP ; son statut ne constitue pas une mesure des paupières.
Aucune reprise de microphone ou conversation cloud n'est déclenchée au réveil.

## Installation et retour arrière

V0.14 a été flashée et déployée le 6 décembre 2026, après autorisation explicite
du propriétaire de laisser les servos branchés. STOP a été confirmé avant le
reset ; firmware relu par avrdude, puis CAPS/STATUS:STOP/STOP vérifiés sans
mouvement. Les unités Core et mobile pointent vers la release
`53342f197ae40acb3e3b`. Les paramètres de démarrage et de suivi normaux sont
restaurés, maintenance terminée. Volp-E est laissé éveillé, microphone coupé.

Pour une installation ultérieure, compiler et tester V0.14, préparer
une release Core/mobile et un profil eyes_firmware 0.14 sans changer les clés,
budgets, réseaux ou calibrations. Sauvegarder les deux unités, le profil V0.13
et son HEX. Attendre l'accord explicite de flash et les servos hors tension.
Vérifier le firmware en STOP, puis installer ensemble Core et interface mobile.
Confirmer la remise sous tension avant un essai veille/réveil depuis l'application.

En retour arrière, garder les servos hors tension, sauvegarder le verrou de veille
et restaurer ensemble le firmware, le profil et les unités V0.13 après accord.
Un ancien Core ne comprend pas le verrou de veille : ne pas rétablir un ancien
autodémarrage sans d'abord confirmer la situation mécanique avec l'opérateur.

Aucune nouvelle dépendance Python. Tests sans microphone réel ni appels cloud ;
les essais et leurs limites sont détaillés ci-dessous.

## Vérifications et limites

- PC : 443 tests, 418 réussis, 25 ignorés, 43,017 s. JavaScript complet de
  l'application extrait et vérifié avec Node. Audit des sources sans candidat
  de secret ou erreur de syntaxe.
- Pi : quatre harness C++ du firmware réel à PWM inertes et onze tests Python
  de verrou/persistance/HTTP réussis. Les onze tests Python ont été rejoués
  après la dernière protection des intentions du suivi.
- Firmware : 19 104 octets flash (59 %), 960 octets RAM statique (46 %),
  1 088 disponibles hors pile. SHA-256 du HEX :
  `59ede064d08edf26401adedeb0b1393e5e34fc9ae0d449efbd32581811618f8d`.
- Deux heures de sommeil simulé : quatre paupières fermées, axes conservés,
  aucune nouvelle écriture PWM après stabilisation, clignements/START/suivi/
  calibration refusés, STOP et réveil explicite vérifiés. Anciennes animations
  et limites testées en régression.
- Verrou privé corrompu, redémarrage, stockage indisponible, ACK perdu,
  STOP pendant fermeture et pendant handshake de réveil testés sans matériel.
- Matériel : deux cycles via `/sleep/control`, maintien 8 s puis 4 s, état SLEEP
  confirmé, compteur de commandes du suivi immobile, réveil confirmé et suivi
  restauré. Microphone coupé, aucune session vocale ouverte. Les quatre services
  sont actifs, bouche fraîche et Coral à environ 6,23 images/s.
- HTTPS contrôlé avec la CA locale : bouton présent et page UTF-8 valide.
  La passerelle a aussi été testée avec association/CSRF et paramètres stricts.

Le retour visuel de l'opérateur dans l'application reste à recueillir. L'ACK
confirme le protocole, pas une mesure d'effort ou de position mécanique.
La persistance après redémarrage a été testée en simulation ; aucun reboot
matériel supplémentaire n'a été déclenché pour cette fonctionnalité.

Sauvegarde privée sur le Pi : `volpe-backups/pre-v014-20261206-043807` (HEX et
profil V0.13, unités Core/mobile et état antérieur). Les reçus d'essais restent
dans `volpe-v11-audit`, hors Git. La V0.13 validée reste le point de retour arrière.
