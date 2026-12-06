# Eyes V0.7 — calibration isolée du canal 3

Candidat uniquement : aucun flash sans confirmation du propriétaire.
La V0.6 et son profil restent le retour arrière. Course horizontale conservée
1100 / 1680 / 2400 µs ; paupières, suivi horizontal et bail inchangés.
Le canal 3 n'est jamais intégré aux tableaux d'animation ou au suivi.
Contrairement à V0.6, setup et STOP lui envoient explicitement FULL_OFF.

CAPS renvoie `OK:CAPS:GAZE_X_V1,CAL3_V1`. Protocole additionnel :

- `CAL3:BEGIN:n` : uniquement depuis STOP, première impulsion explicitement choisie.
- `CAL3:SET:n` : uniquement en calibration, écart au plus 10 µs et intervalle
  d'au moins 100 ms ; aucune recherche de butée ni interpolation pleine course.
- `CAL3:KEEP` : renouvellement explicite de la présence de l'opérateur.
- `STATUS` : `STATUS:CALIBRATION` pendant ce mode ; STOP toujours prioritaire.

Entiers canoniques 500–2500 µs : enveloppe électrique de diagnostic, jamais
qualifiée de course mécanique sûre. Le premier positionnement est direct,
nécessitant un servo désaccouplé ou une position initiale déjà vérifiée.
Les autres commandes de mouvement sont refusées en calibration. Les cinq
autres sorties ont été coupées par STOP avant BEGIN.

Sans SET/KEEP valide pendant 2000 ms, ou après dix minutes maximum, le firmware
coupe le canal 3 et reste arrêté. BEGIN ne doit jamais être envoyé au démarrage,
par un GET, par la caméra ou par une reconnexion automatique. Le Raspberry ne
renouvelle pas le bail en arrière-plan : seuls les appels de la page active le font.
Le firmware ne conserve aucune position en EEPROM ; un reset reste sans mouvement.
Les positions enregistrées dans le Brain ne sont pas automatiquement utilisées.

Compilation Uno : 14 940 octets flash (46 %), 863 octets RAM statique (42 %).
Le test C++ inerte vérifie les délais, le watchdog, les arguments, STOP et
l'absence de PWM vertical dans les animations normales. Les tests ne mesurent
pas la position physique, le couple, les frottements ou les butées.
