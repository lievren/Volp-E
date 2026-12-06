# Eyes V0.9 — axe vertical calibré

Candidat pour Arduino Uno, jamais téléversé sans nouvel accord.
Les tableaux historiques conservent les cinq indices X/paupières ; le canal 3
dispose d'un moteur indépendant. Aucun décalage d'indice ou changement des
calibrations des paupières. X reste 1100 / 1680 / 2400 µs.

Calibration utilisateur Y : minimum 1050, neutre 1480, maximum 1730 µs.
Une impulsion croissante regarde vers le haut. Plage normale avec marge de
20 µs à chaque extrémité : 1070–1710 µs. Deux plages distinctes autour de 1480,
qui n'est pas le milieu arithmétique. Les valeurs normales sont bornées côté
Arduino ; la calibration explicite CAL3 reste un mode de diagnostic isolé.

## Protocole

- CAPS : `OK:CAPS:GAZE_X_V1,GAZE_XY_V1,CAL3_V1`.
- `GAZE:XY:x:y`, entiers canoniques 0..1000 : une cible atomique pour les deux
  axes. X=500 et Y=500 sont les neutres ; Y=1000 regarde vers le haut.
  ACK `OK:GAZE:XY:x:y`. Les deux arguments sont validés avant toute mutation.
- MODE:TRACKING et START requis ; aucune reprise après STOP/reset implicite.
- GAZE:X historique accepté ; ne modifie pas la cible Y.
- LOOK:UP / LOOK:DOWN ajoutés. EXPR:UP / EXPR:DOWN utilisent maintenant Y et
  les mêmes intentions de paupières. CAPS, STATUS, autres expressions conservés.

## Coordination

Moteur Y non bloquant à 50 Hz, vitesse au plus 0,20 course normalisée/s,
accélération limitée, pas de nouvelles écritures I²C à l'immobilité.
Les clignements ne changent jamais la cible Y. Les expressions normales ont
des poses verticales modestes ; IDLE réutilise les animations existantes.
LISTENING fige la position Y courante avant ouverture du microphone : pas de
recentrage vertical pendant l'écoute. NEUTRAL/CENTER recentrent X et Y.
La perte du bail de suivi (1 s) recentre les deux axes puis reprend IDLE.

START initiale centre Y à 1480 µs, comme X déjà centré par l'ancien firmware.
Cette première consigne peut déplacer le mécanisme ; elle reste explicite.
STOP annule les deux moteurs et coupe les six sorties. Setup est en STOP,
sorties coupées. CAL3:BEGIN reste réservé à STOP ; aucun mouvement normal ou
clignement n'est admis pendant la calibration. Bail CAL3 2 s et plafond 30 min
inchangés. Les repères enregistrés ne reconfigurent pas ce firmware en direct.

Compilation Uno : 16 654 octets flash (51 %), 885 octets RAM statique (43 %),
1 163 octets disponibles hors pile. Harness C++ inerte pour limites, atomisation,
deux axes, blink, écoute, recentrage, STOP et isolation calibration. Aucun essai
matériel de mouvement n'est réalisé par les tests automatiques.
