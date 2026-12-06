# Eyes V0.5 — candidat GAZE_X_V1

Copie distincte de la V0.4 ; **ne pas téléverser sans accord explicite**.

Les canaux actifs et toutes les calibrations de la V0.4 sont repris tels quels :
0, 1, 2, 4, 5. Le canal 3 ne reçoit aucune commande, y compris dans setup et STOP.
Le regard horizontal reste borné à 1300 / 1680 / 2200 µs, à l'intérieur des limites
mécaniques 1200..2320. Les expressions historiques UP/DOWN utilisent uniquement
les paupières, comme dans V0.4.

Ajouts :

- `CAPS` → `OK:CAPS:GAZE_X_V1`, lisible même en STOP.
- `MODE:TRACKING` → `OK:TRACKING`, après START.
- `GAZE:X:n` → `OK:GAZE:X:n`, entier canonique 0..1000, seulement en TRACKING.
- `STATUS` expose TRACKING ; `VERSION` expose la bannière V0.5 sans reset.
- Axe horizontal séparé des transitions des paupières pendant TRACKING.
- Vitesse limitée à 0,35 plage normalisée/s, accélération limitée côté Arduino.
- Clignements naturels maintenus en TRACKING ; une cible identique renouvelle
  le bail sans recommencer la transition.
- Sans GAZE valide pendant 1000 ms : retour progressif au centre puis IDLE.
- STOP annule suivi, mouvement et blink, désactive uniquement les cinq canaux
  actifs et reste verrouillé jusqu'à START explicite.

Les commandes EXPR et LOOK valides quittent TRACKING. Les noms invalides sont
rejetés sans changer de mode. Le Brain conserve l'arbitrage
STOP > MANUAL > INTERACTION > TRACKING > IDLE.

## Validation avant flashage

Le test `tests/test_eyes_firmware_v05.py` compile cette source avec des périphériques
inertes sur un hôte disposant de g++. Il vérifie les limites, le blink, les arguments,
le bail, l'arrêt et l'absence du canal 3. Il ne mesure pas les ressources AVR ou
le comportement mécanique. Une compilation Arduino Uno réelle est également
nécessaire, avec les bibliothèques Adafruit PWM Servo Driver et Adafruit BusIO.

```sh
arduino-cli compile --fqbn arduino:avr:uno --jobs 1 --warnings all firmware/volpe_eyes_v05
```

Cette commande compile uniquement. Aucune commande de flashage n'est incluse
dans les services ou scripts de déploiement du Brain.

## Séquence de mise en service après accord

1. Conserver source et binaire V0.4 pour retour arrière. Vérifier le port by-id et
   l'alimentation externe des servos ; dégager les mécanismes.
2. Arrêter proprement le propriétaire unique du port (Brain), puis flasher
   uniquement le binaire V0.5 précisément validé. Le flashage redémarre l'Uno.
3. Garder `eyes_start_on_boot=false` et GazeTracker en simulation lors de la
   première ouverture. Vérifier bannière, STATUS:STOP et CAPS avant mouvement.
4. Après accord mécanique, START puis MODE:TRACKING, cible 500 (centre),
   cibles 450 et 550 (amplitude réduite), puis STOP. Entretenir le bail pendant
   l'essai. Vérifier le sens face à la caméra sans changer de calibration.
5. Vérifier indépendance blink/regard, arrêt prioritaire et perte USB. Ne pas
   activer le suivi réel permanent avant ces validations.

Un redémarrage de l'Uno laisse le firmware en STOP. Un branchement USB ne doit
pas être traité comme une autorisation implicite de reprendre le suivi.
