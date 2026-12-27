# GazeTracker V0.1 — suivi horizontal

## État et architecture

Le suivi réutilise l'unique inférence de `vision/face_tracker.py`. Le Coral produit
déjà les boîtes et scores ; le détecteur les expose désormais dans
`detect.latest_detections`, sans modifier sa valeur de retour historique.
Le choix historique score × surface reste réservé au flux ancien. GazeTracker
reçoit toutes les personnes, choisit selon centre/confiance et conserve sa cible.
Une grande boîte n'est jamais interprétée comme une mesure de distance.

`GazeTracker` est une logique pure, `GazeRuntime` ajoute un seul worker optionnel
à 20 Hz dans le Brain, puis les intentions passent par EyesController. Aucun
nouveau modèle, processus de vision, serveur réseau ou bibliothèque n'est ajouté.
Le serveur HTTP à quatre workers réutilisés est conservé (correctif Python 3.9.2).
MouthEngine et son affichage HDMI sont indépendants et ne sont pas modifiés.

**La V0.4 Arduino ne permet pas le suivi continu indépendant.** LOOK annule le
blink et appelle des poses complètes, et le mode INTERACTION supprime le
planificateur de blink naturel. Le suivi matériel est donc bloqué localement
avec ce firmware. Il n'y a pas de remplacement par des LOOK répétés.
La [proposition GAZE_X_V1](GAZE_PROTOCOL_PROPOSAL.md) est un contrat futur, pas
un firmware installé. Aucun fichier Arduino, calibration ou canal 3 n'est modifié.

## Données et orientation

La vision publie facultativement un POST JSON sur l'API existante `/api/vision` :

```json
{
  "version": 1,
  "stream_id": "session-camera-temporaire",
  "seq": 42,
  "captured_at": 12345.67,
  "detections": [
    {"x": 0.35, "y": 0.50, "bbox": [0.25, 0.20, 0.45, 0.80],
     "score": 0.91, "track_id": null, "kind": "person"}
  ],
  "metrics": {"source": "coral-person", "inference_ms": 25.0, "capture_ms": 5.0, "fps": 6.1}
}
```

L'exemple temporel doit être remplacé par `time.monotonic()` du Pi. Les horloges
monotones des processus locaux sont communes ; un timestamp Windows ou Unix UTC
n'est pas interchangeable. Le temps est pris avant la capture, pas après l'envoi.
Les frames trop anciennes, futures, répétées ou hors ordre sont refusées.
Chaque redémarrage caméra change stream_id et invalide les sélections temporaires.

Sur le nouveau châssis, la caméra V4L2 est droite. Le Coral reçoit directement
l'image redimensionnée. L'ancien montage se rétablit avec
`VOLPE_CAMERA_ROTATE_180=1` dans l'environnement du service vision.
Les positions et boîtes restent normalisées dans cette image. Les inversions
moteur des deux axes et la rotation HDMI de la bouche sont indépendantes.

Sur le nouveau châssis, les essais à 20 %, 30 % puis 35 % ont permis de valider
`gaze.vertical_anchor_fraction = 0.35`. Pour une personne, le point visé vaut
`haut + 0.35 × (bas − haut)` avant inversion verticale et lissage. Augmenter
cette fraction abaisse le regard. Ce point estime la hauteur des yeux à partir
de la silhouette. Le réglage ne change ni la position neutre ni les butées.
Pour un profil existant, mettre à jour uniquement cette clé dans la section
`gaze`. Le fichier d’exemple conserve ses protections de simulation.

Le Coral n'attribue pas d'identifiants de suivi dans ce pipeline : `track_id=null`
est normal. Une association géométrique conserve la cible ; les croisements
ambigus conduisent à un maintien bref puis au recentrage. Cela ne reconnaît pas
une personne et ne garantit pas sa conservation après occlusion. Un ID reçu
ultérieurement d'un tracker est prioritaire, temporaire et local à la session.
Les visages Haar n'ont pas de confiance calibrée : score=null, kind=face, exclus
du suivi de personne. Un modèle personnalisé inconnu ne fournit pas de cibles de
suivi par simple supposition ; il conserve seulement sa voie historique.

Le GET historique `/api/vision?face=...` est conservé. Il ne contient pas assez
de données pour le nouveau suivi. `VOLPE_VISION_STRUCTURED=1` active le POST ;
en cas d'échec, le détecteur préserve le flux historique. Le suivi expire alors
ses observations manquantes plutôt que d'inventer des boîtes.

## Sélection, mouvement et priorités

La première acquisition attend trois observations cohérentes et 250 ms au moins.
Une cible valide reste prioritaire sur une nouvelle personne plus centrale.
Un remplacement nécessite une confirmation de 650 ms et, hors sélection explicite,
la perte de la cible précédente. Une sélection par ID ou point normalisé est possible.
Le point sert à choisir une cible confirmée, puis ne la retient pas à une position
fixe quand elle se déplace. Une future priorité au locuteur passera par cette API ;
la présence seule n'est jamais une preuve que quelqu'un parle au robot.

Le filtre exponentiel utilise le temps réel entre observations. La consigne a une
zone morte, une vitesse maximale normalisée et une cadence série bornée. Sur perte,
le regard est tenu brièvement puis revient progressivement au centre avant IDLE.
La simulation calcule des estimations en microsecondes, jamais envoyées au PCA9685 :
0..0,5 utilise 1300..1680 et 0,5..1 utilise 1680..2200. Ces bornes reprennent la
V0.4, à l'intérieur des limites mécaniques 1200..2320. Les valeurs de calibration
sont en lecture seule en V0.1 ; leur modification exige une validation mécanique/firmware.

Priorité : **STOP > MANUAL > INTERACTION > TRACKING > IDLE**. Les commandes
normales d'EyesController préviennent le tracker avant de prendre le verrou série.
STOP est mémorisé : réactiver le suivi ne le lève pas. START explicite ou resume
logiciel explicite est requis ; resume logiciel n'envoie jamais Arduino START.
Les commandes manuelles réservent une période configurable. Une conversation
suspend par défaut le suivi tout en conservant la sélection en arrière-plan.
Le Brain peut sélectionner une cible, maintenir MANUAL, suspendre ou reprendre.

Un packet déjà écrit sur USB ne peut pas être retiré. STOP peut attendre au plus
la réponse bornée de cette intention en cours, mais aucune nouvelle intention de
suivi ne passe après la prise de priorité. Ce n'est pas un arrêt matériel de sécurité.
Le POST `/eyes/stop` contourne le verrou de conversation et demande réellement
STOP à EyesController. Le STOP du simulateur ne touche pas le matériel.
Le firmware futur doit maintenir le blink indépendamment du mode TRACKING et
ignorer un GAZE identique pour l'interpolation, tout en renouvelant son bail.
Le maintien périodique reste soumis au même plafond de fréquence.

## Configuration et API

La section `gaze` de `config/pi-core.json` centralise les paramètres. Principaux défauts :

| Paramètre | Défaut |
| --- | --- |
| enabled / simulation / hardware_authorized | false / true / false |
| min_confidence | 0,60 |
| confirmation_frames / confirmation_seconds | 3 / 0,25 s |
| switch_seconds / lost_hold_seconds | 0,65 / 0,8 s |
| frame_ttl_seconds | 0,7 s |
| filter_seconds / dead_zone | 0,20 s / 0,015 |
| max_speed | 0,35 traversée normalisée/s |
| command_hz / keepalive_seconds | 8 Hz max / 0,35 s |
| manual_hold_seconds | 3 s |
| min_available_mib / max_load_per_cpu | 48 Mio / 1,25 |

Un manque de mémoire ou une charge excessive suspend les intentions ; le bail
firmware futur assure ensuite le recentrage. Le garde-fou est vérifié toutes les
cinq secondes. La mémoire conserve au maximum 16 détections et 64 intentions
récentes, sans historique d'images ni journalisation de chaque détection.
Le profil de staging révoque toujours l'autorisation matérielle et reste simulé.

```sh
curl http://127.0.0.1:8766/gaze/state
curl -H 'Content-Type: application/json' -d '{"enabled":true,"simulation":true}' http://127.0.0.1:8766/gaze/control
curl -H 'Content-Type: application/json' -d '{"target_point":[0.3,0.5]}' http://127.0.0.1:8766/gaze/control
curl -H 'Content-Type: application/json' -d '{"mode":"MANUAL"}' http://127.0.0.1:8766/gaze/control
curl -H 'Content-Type: application/json' -d '{"mode":"STOP"}' http://127.0.0.1:8766/gaze/control
curl -H 'Content-Type: application/json' -d '{"mode":"TRACKING","resume":true}' http://127.0.0.1:8766/gaze/control
curl -H 'Content-Type: application/json' -d '{"enabled":false}' http://127.0.0.1:8766/gaze/control
```

`simulation=false` retourne 409 sous V0.4, sans ouvrir/reset le port série.
L'autorisation matérielle ne peut pas être changée par cette API. Même un profil
mal configuré est bloqué par le worker et le contrôleur. La V0.5 proposée exige
une bannière exacte et CAPS ; une vraie bannière V0.4 est refusée.

La page légère `/gaze` utilise ce serveur existant, sans navigateur sur le Pi.
Depuis le PC, si besoin : `ssh -L 8766:127.0.0.1:8766 volpe@volpe.local`, puis
ouvrir http://127.0.0.1:8766/gaze. Le bouton rouge est un vrai STOP des yeux ;
les autres boutons de simulation n'activent jamais de suivi matériel.

## Simulateur et diagnostic

```sh
python -m volpe.gaze_diagnostic --scenario multiple --seconds 20 --html gaze-demo.html
python -m volpe.gaze_diagnostic --scenario loss --seconds 20
python -m volpe.gaze_diagnostic --scenario priorities --seconds 20
python -m volpe.gaze_diagnostic --scenario outliers --seconds 20
python -m volpe.gaze_diagnostic --benchmark 288000 --scenario loss --report gaze-four-hours.json
python -m volpe.gaze_diagnostic --input detections.jsonl --seconds 30
python -m volpe.gaze_diagnostic --enable-shadow
python -m volpe.gaze_diagnostic --live --seconds 10
python -m volpe.gaze_diagnostic --disable
```

Le benchmark représente quatre heures virtuelles à 20 Hz, pas quatre heures réelles.
Il n'accède jamais au robot, au Coral ou à une caméra. Le replay JSONL ne garde
qu'une frame à l'avance ; timestamps rebasés, géométrie et ordre toujours validés.
Le HTML est limité à 60 s de simulation ; l'affichage console fonctionne sans SDL.
Les mesures de CPU/RAM du simulateur sont séparées de celles du pipeline réel.
La latence publiée est capture → intention, pas capture → mouvement mécanique.

## Installation et validation progressive

Aucune nouvelle dépendance Python requise. Livrer avec package_embedded.py,
vérifier SHA-256 et manifeste, puis exécuter la suite et le simulateur avec le
Python du Pi dans la nouvelle livraison. Réutiliser l'environnement existant si
ses dépendances sont inchangées. Sauvegarder unités/configuration actives.
Mettre à jour seulement Brain et vision, en mode simulé, avec le POST structuré ;
la bouche conserve son service et sa configuration. Les données SQLite et modèles
restent en place. Un redémarrage normal du Brain conserve son choix antérieur
START en IDLE ; cela n'autorise pas les mouvements du nouveau suivi.

Avant tout suivi réel : valider la spécification Arduino séparée, développer et
compiler une version distincte, obtenir l'autorisation du téléversement, puis
valider limites, orientation, blink, STOP et watchdog sur le matériel. Rien de
cela n'est implicitement autorisé par la livraison Python V0.1.
