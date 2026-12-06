# Ouverture groupée des paupières — préparation V0.11

Le propriétaire demande un test des quatre paupières ensemble, jusqu'à 100 µs
d'ouverture supplémentaire. La V0.10 n'expose qu'une calibration du canal 3 :
un nouveau firmware est nécessaire. **V0.11 n'est ni flashée ni activée.**
Les yeux restent en STOP sur V0.10. Aucun mouvement de ce test n'a été exécuté.

Le maximum de référence est l'ouverture effective actuelle, marges comprises,
calculée par `valeurServo(i, 1-MARGE)`. Le sens PWM dépend de chaque moteur :

| Canal | Paupière | Maximum ouvert actuel, µs | Cible du test +100 d'ouverture, µs |
|---|---|---:|---:|
| 1 | Supérieure gauche | 2127 | 2227 |
| 2 | Inférieure gauche | 1385 | 1285 |
| 4 | Supérieure droite | 874 | 774 |
| 5 | Inférieure droite | 2300 | 2400 |

Valeurs calculées par le harness C++ de la source réelle, pas mesurées sur les
servos. Le microsecondage de référence inclut la troncature flottante existante.
Le test dépasse certains anciens repères : il ne constitue pas une nouvelle
calibration validée et ne doit pas être enregistré automatiquement.

Le nouveau mode n'active que 1/2/4/5, depuis STOP. Les axes 0/3 restent coupés.
Progression maximale 2 µs toutes les 20 ms ; incréments de cible de 10 µs,
100 ms minimum, enveloppe jusqu'à 100 µs au-delà de l'ouverture effective.
Bail de deux secondes sans KEEP, limite totale de 30 secondes, STOP prioritaire,
exclusion des animations et de CAL3. Aucun changement des limites ou gains normaux.

Le faible accompagnement observé provient aussi du gain vertical de .12 dans
V0.10 : à course verticale complète, les ouvertures normalisées de repos varient
environ de .53 à .77, avant clignements/expressions. Elles n'atteignent donc pas
systématiquement les bornes .15/.85. Le test demandé évalue la réserve mécanique ;
un réglage des gains pourra ensuite préserver les espaces autour de l'iris.

## Vérifications réalisées

- Compilation Uno : 18 596 octets flash (57 %), 1 024 octets RAM statique (50 %),
  1 024 octets disponibles hors pile. HEX SHA-256 :
  `8674f1c9b8cf1dfc8f143195c5de751321b0a4051763a94fd6b3f00ebdc17d4f`.
- Suite PC : 418 tests, 403 réussis, 15 ignorés, 40,992 s.
- Tests ciblés Pi : huit réussis en 26,704 s, dont trois harness C++ à PWM inertes
  de la source V0.11 : bornes, quatre canaux exclusivement, vitesse, requêtes
  invalides, durée/bail, STOP, ancien suivi vertical, expressions, clignements,
  écoute silencieuse et calibration 3. Driver/diagnostic testés en simulation,
  refus de l'ancien profil avant ouverture USB, interruption suivie de STOP.
- Profil et unité Core préparés dans l'audit privé du Pi, pas installés.
  Release candidate `e01eef69e39b2f8bfcab`, manifeste vérifié. V0.10 et son HEX
  sont conservés pour retour arrière. Aucun service actif remplacé.

## Suite matérielle soumise à accord

1. Couper uniquement l'alimentation des servos/PCA9685, conserver USB Uno et Pi.
2. Après accord de flash, STOP, arrêt du propriétaire série, sauvegarde, flash
   avec relecture, CAPS/STATUS/STOP sans mouvement ; activer le profil 0.11.
3. Après confirmation de remise sous tension et mécanismes dégagés, réserver le
   port au diagnostic : repos connu, maximum normal, ouverture supplémentaire
   commune par paliers jusqu'à 100, retour au repos puis STOP.
4. Recueillir l'observation de l'opérateur avant tout enregistrement de limites.

L'arrêt d'urgence matériel est la coupure d'alimentation ; aucun capteur ne
détecte une collision. L'application peut être temporairement indisponible
pendant le diagnostic qui réserve le port, puis Core reprend en STOP.
Voir [le protocole et le diagnostic](../firmware/volpe_eyes_v011/README.md).
