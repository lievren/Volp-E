# Eyes V0.10 — couplage des paupières, validation mécanique restante

**Flashé après accord le 6 décembre 2026 ; non validé mécaniquement.**
Version, capacités X/Y et STOP confirmés sur l'Uno, sans START ni mouvement.
Le verrou d'entretien reste actif. V0.9 est conservé pour retour arrière.
Protocole X/Y identique, bannière V0.10 ; sélectionner le profil Python `0.10`
uniquement après flash explicitement autorisé et vérification de version.

Le canal 3 a été réparé puis calibré et activé avec l'accord du propriétaire.
Limites conservées : X 1100/1680/2400 µs ; Y 1070/1480/1710 µs (marges de
20 µs sur les repères opérateur 1050/1480/1730). Calibrations des paupières
inchangées, sens individuels `OUVRE_PLUS` conservés, ouverture bornée .15–.85.

En TRACKING, la position Y interpolée dans l'Uno sert de référence aux quatre
paupières : gains normalisés supérieures +.12, inférieures -.12. Au regard haut,
les supérieures s'ouvrent et les inférieures se ferment légèrement. Les gains
sont individuels et modifiables dans `LID_Y_GAIN` ; ce sont des valeurs initiales
prudentes, pas une mesure anatomique de l'espace iris/paupière. Il faut observer
et ajuster chaque gain sur la mécanique réelle, sans modifier les limites PWM.
Le couplage horizontal est nul : aucune géométrie mesurée ne le justifie.

Le déplacement de la référence est borné à .008/20 ms. L'ouverture de base reste
la pose d'expression existante ; le couplage s'efface à fermeture de clignement,
puis retrouve le Y actuel à la réouverture. Une expression explicite reprend la
priorité hors TRACKING. Entrée/sortie du couplage progressive. Les impulsions
arrondies inchangées ne sont plus réécrites sur I²C, le PCA9685 continue son PWM.
STOP coupe toujours les six sorties ; aucun START automatique.

Avant essai : servos hors tension pour flash, accord explicite, vérification
CAPS/STATUS/STOP. Ensuite accord de remise sous tension et essai faible amplitude
avant haut/bas complets, blink, expressions, perte de cible, écoute et arrêt.
L'arrêt logiciel n'est pas un interrupteur de puissance ni un retour de position.


Compilation de contrôle (sans upload) :

```sh
arduino-cli compile --fqbn arduino:avr:uno firmware/volpe_eyes_v010
```

Installer auparavant le cœur Arduino AVR et la bibliothèque Adafruit PWM Servo
Driver avec ses dépendances Wire/BusIO. Le binaire validé doit être recompilé
si les bibliothèques ou le sketch changent ; ne pas réutiliser un HEX non vérifié.
À la reprise du suivi, la pose d'expression revient progressivement vers REPOS,
avec le décalage du regard actuel ; un clignement déjà engagé est préservé.
