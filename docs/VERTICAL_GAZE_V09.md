# Canal 3 dans Brain Embedded — Eyes V0.9

Calibration lue sur le Pi : minimum 1050 µs, neutre 1480 µs, maximum 1730 µs.
L'utilisateur confirme qu'augmenter l'impulsion fait regarder vers le haut.
Les repères étaient complets dans le brouillon, mais le profil complet n'avait
pas été validé par le bouton d'enregistrement (`saved:null`). La demande explicite
de les utiliser autorise leur copie comme référence, sans démarrer un moteur.
Ne jamais inventer un minimum ou remplacer une mesure plus récente différente.

| Système | Intégration verticale |
| --- | --- |
| Brain / EyesController | Profil exact 0.9, intentions normalisées, bannière et CAPS vérifiés |
| GazeTracker | Même cible, filtrage Y, inversion, zone morte et vitesse distincts |
| Vision / Coral | Réutilisation des métadonnées existantes, aucune seconde inférence |
| Arduino IDLE | Poses verticales modestes dans les intentions autonomes existantes |
| BehaviorEngine / AIProvider | Expressions existantes traitées par le firmware, aucune commande PWM cloud |
| Écoute / AudioManager | LISTENING maintient Y immobile avant l'ouverture du micro |
| Entretien | Neutre Y à 1480, attente de centrage adaptée ; STOP coupe les six sorties |
| Calibration | Mode isolé conservé ; sauvegarder ne modifie pas le firmware actif |
| Interface | États et estimation Y, axes inclus dans le neutre, disponibilité normale/calibration |
| Hors ligne | Moteurs et expressions locaux, sans PC ni accès IA nécessaire |

## Limites et sens

Y utilise 1070–1710 µs en fonctionnement normal : marge de 20 µs à chaque
extrémité mesurée. Le neutre reste 1480 µs. X et les paupières sont inchangés.
La coordonnée caméra y augmente vers le bas ; `invert_y:true` la convertit en
consigne servo croissante vers le haut. Une inversion indépendante reste
configurable. Les conversions basse et haute sont asymétriques. Les valeurs
Python en microsecondes servent à la télémétrie ; l'Arduino reste propriétaire
du PWM, des vitesses et des limites.

`vertical_enabled` concerne le suivi ; le firmware 0.9 inclut aussi Y dans les
intentions normales après START. Pour arrêter tout mouvement, utiliser STOP,
pas seulement désactiver le suivi. Une ancienne version refuse le suivi X/Y
localement et n'ouvre pas son port pour une intention incompatible.

## Suivi et priorités

GAZE:XY envoie X et Y dans une seule commande, au débit maximal existant
(10 Hz sur le profil Pi). Le lissage Y, sa zone morte et sa vitesse sont
configurables ; aucune commande série par image. La sélection de la personne,
ses identifiants temporaires et les arbitrages existants sont conservés.
STOP > MANUAL > INTERACTION > TRACKING > IDLE. Un blink anime les paupières
sans restaurer une ancienne position Y. Une perte de personne provoque maintien
bref puis retour des deux axes au centre. Déconnexion, STOP ou reset ne réarment
jamais automatiquement START.

Le profil de mise en service prépare 25 % de course verticale, X inchangé.
L'amplitude Y pourra être élargie après observation, sans nouveau flash.
Avec le détecteur de personnes, une ancre configurable à 20 % de la hauteur
de la boîte favorise sa partie supérieure. C'est une approximation géométrique,
pas une détection du visage ni une estimation de distance. `null` réutilise
directement la coordonnée y fournie par le détecteur. Aucun modèle ajouté.

## Tests et mise en service

Tests purs : conversion, limites, filtrage, sens, perte de cible, débit,
priorités et simulation d'une heure à 20 Hz avec historique borné. Driver et
Core avec série simulée : commande atomique, rejet par anciens firmwares,
neutre à six canaux et préparation de l'écoute. Harness C++ : source réelle
contre PWM inertes pour les deux axes, blink, expressions, écoute, arrêt,
expiration du bail et calibration isolée. Compilation réelle Arduino Uno.

Simulateur existant :

```sh
python -m volpe.gaze_diagnostic --scenario vertical --vertical --seconds 30 --html /tmp/volpe-xy.html
```

Avant activation : conserver firmware/profil 0.8 et unités, figer les trois
repères confirmés, vérifier le paquet et obtenir l'accord de flashage. Le
premier contrôle après flashage est limité à bannière/CAPS/STATUS/STOP.
Pas de START ni de suivi matériel automatique. Après accord distinct et
mécanismes dégagés : petites cibles 450/550 autour de Y=500, STOP final,
vérification visuelle du sens, puis expressions et suivi à amplitude limitée.
Les tests inertes ne valident pas le mouvement réel ni sa latence mécanique.
MouthEngine, son orientation 180°, le système audio et les services existants
ne sont pas remplacés par un second pipeline.
