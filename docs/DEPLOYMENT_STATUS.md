# Rapport de déploiement sur le Raspberry Pi

**Brain Embedded et MouthEngine fonctionnent sur le Pi, démarrés manuellement sous systemd. La validation finale et le basculement au démarrage restent ouverts.**

## Installation réelle

- SSH sur `volpe.local`, compte `renaud`. Aucun mot de passe enregistré dans le dépôt, les archives ou la configuration.
- Raspberry Pi 3 Model A Plus Rev 1.1, Debian 11 Bullseye ARM64, Python 3.9.2. Linux dispose d'environ 357 Mio (128 Mio réservés au GPU) ; disque libre : 46 Go.
- Coral USB 18d1:9302, hub et audio PCM2902 présents. Aucun Arduino connecté, aucun firmware téléversé, aucune commande servo réelle.
- Livraison `f987955697e7f2858382`, sous `/home/volpe/volpe-embedded/releases/f987955697e7f2858382`.
- Archive SHA-256 : `6bc62e61bd00b6ce671b55571ff554b48d983d1cc56b776a14ce56a0b0c1413a`.
- Venv avec Pygame 2.6.1 / SDL 2.28.4, pyserial 3.5, httpx 0.28.1 et websockets 15.0.1. Paquets système et pilotes Coral conservés, sans modification OS/réseau/HDMI.
- Configuration privée : `/home/volpe/volpe-embedded/config/pi-core-f987955697e7f2858382.json`.
- Base distincte : `/home/volpe/volpe-embedded/state/brain.sqlite3` ; socket : `/home/volpe/volpe-embedded/run/mouth.sock`.
- Profil actif : IA hors ligne, aucune clé cloud, microphone et voix désactivés, initiatives spontanées désactivées, port des yeux vide.

Le Pi utilise un framebuffer 720 × 576 sans bureau ni DRM. Un backend framebuffer explicite a été ajouté, sans changer le système graphique. Pygame dessine hors écran puis copie vers `/dev/fb0`, accessible au compte par son groupe vidéo. Le pilote SDL interne « dummy » ne signifie pas que la sortie HDMI était simulée : les rapports indiquent `output_backend=framebuffer`, `headless=false`.

## Tests réellement effectués

| Contrôle | Résultat |
| --- | --- |
| Suite complète Pi | 235 tests : 234 réussites, 1 ignoré (VAD natif optionnel absent) |
| Suite complète Windows | 235 tests : 234 réussites, 1 ignoré (socket spécifique Linux) |
| Socket Unix réel Linux | Liaison, reprise après redémarrage et protection des fichiers existants réussies |
| Modules sur Pi | Mémoire CRUD, fausse IA, Eyes V0.4 simulé, audio désactivé, Behavior simulé, OfflineController : réussis |
| Nouveau Brain | `/chat` répond « Salut ! Je suis là. », source offline, sans audio ni PC Brain |
| Intégration | `/health` confirme `mouth.connected=true`, microphone et initiatives désactivés |
| Affichage HDMI | Framebuffer réel, huit expressions en cycle pendant 120 s ; captures du rendu vérifiées |
| Arrêt propre | Processus manuels arrêtés par SIGTERM, rapport final Mouth écrit |
| systemd | Nouvelles unités vérifiées, installées et démarrées manuellement, sans activation au démarrage |
| Panne Mouth | SIGKILL ciblé : redémarrage automatique, nouveau PID, reprise du socket ; Brain toujours actif |
| Redémarrage Brain | Réponse texte et liaison Mouth retrouvées, sans redémarrer Mouth |

La première suite Pi avait révélé un défaut audio masqué sur Windows : le contexte était horodaté après l'heure de référence puis rejeté comme futur. L'ordre a été corrigé sans relâcher le contrôle de fraîcheur. Un test avec horloge fine couvre ce cas ; la suite complète corrigée ci-dessus est réussie.

## Mesures réelles

| Essai | Résultat |
| --- | --- |
| Huit expressions HDMI, 120 s | 24,90 FPS pour 25 demandées ; compteur applicatif : aucune image manquée |
| CPU du rendu pendant cet essai | 23,45 % d'un cœur ; dessin moyen 9,17 ms, maximum 20,71 ms |
| RSS du rendu pendant cet essai | 43,52 → 43,80 Mio ; cache graphique environ 1,06 Mio |
| Bouche connectée, 259 s | 24,92 FPS, 23,70 % d'un cœur ; RSS 43,44 → 43,50 Mio |
| Brain + bouche, relevé 120 s | Brain 22,42 Mio stables, bouche 43,50 Mio stables ; mémoire disponible au minimum 173,29 Mio |

Ces essais courts ne démontrent pas l'absence de fuite sur plusieurs heures. L'ancien Brain et la vision étaient encore actifs pendant les mesures. La température a diminué après suspension de l'ancien rendu ; un historique de limitation thermique demeure présent. Aucun réglage thermique modifié.

## Services et retour arrière

`volpe-embedded-core.service` et `volpe-embedded-mouth.service` sont actifs mais **disabled** pour l'autodémarrage. Ils utilisent le compte `renaud`, la venv, une configuration séparée, `Restart=on-failure` et le journal systemd.

L'ancien `volpe-face-fb.service` a été arrêté temporairement après accord explicite pour libérer l'écran. Ses fichiers et son activation au démarrage sont conservés. Les anciens `volpe-brain.service` et `volpe-vision.service` n'ont pas été arrêtés ni désactivés.

**Un reboot à ce stade relancera l'ancien affichage, pas les nouvelles unités.** Ne pas démarrer simultanément les deux afficheurs sur le framebuffer.

Retour à l'ancien affichage :

```sh
sudo systemctl stop volpe-embedded-core.service volpe-embedded-mouth.service
sudo systemctl start volpe-face-fb.service
```

Journaux :

```sh
journalctl -u volpe-embedded-core.service -u volpe-embedded-mouth.service -n 100 --no-pager
```

Relevés et traces sur le Pi : `/home/volpe/volpe-transfer-audit-01/`. Copies locales : `var/deployment/` (hors versionnement).

## Validation restante

- Confirmation humaine de l'image physique, des huit expressions, transitions et luminosité. Captures et écritures framebuffer vérifiées ; observation de l'utilisateur encore en attente.
- Essai continu d'au moins quatre heures : RAM, swap, température, erreurs et éventuels arrêts par manque de mémoire.
- Arduino : brancher l'Uno, relever `/dev/serial/by-id/`, tester STATUS à 9600 bauds puis valider manuellement START, MODE:IDLE, EXPR:HAPPY, LOOK:LEFT/RIGHT et STOP. Outil prêt ; aucune séquence réelle automatisée.
- Audio matériel/VAD : non activés. Dépendance VAD native non installée ; installation et mesures à valider séparément, sans compilation lourde imposée.
- Cloud réel/TTS : non configurés et non facturés. Tests avec faux fournisseur ; clé API et limites à valider avant utilisation réelle.
- Basculement permanent et reboot complet : revue puis accord séparé avant activation.
- Publication GitHub non effectuée ; procédure reproductible prête, sans prétendre que ces fichiers sont déjà publiés.

Procédure détaillée : [PI_DEPLOYMENT.md](PI_DEPLOYMENT.md).

## Fichiers de cette étape

- `tools/pi_audit.py`, `package_embedded.py`, `pi_unpack.py`, `pi_stage.py` : audit,
  livraison déterministe, extraction contrôlée et installation isolée.
- `tools/pi_smoke.py`, `pi_monitor.py`, `tests/test_deployment.py` : validation
  des modules, suivi de ressources et protections du déploiement.
- `volpe/mouth_framebuffer.py`, `mouth_app.py`, `config.py` et tests Mouth :
  backend adapté à l'écran réel, démonstration des expressions et captures.
- `volpe/audio_listener.py`, `tests/test_audio.py` : correction Linux de
  l'horodatage et test de non-régression.
- `systemd/volpe-mouth.service` : ordre de démarrage graphique corrigé.
- `docs/PI_DEPLOYMENT.md`, `MOUTH_ENGINE.md`, ce rapport et README : procédures.

Les outils de déploiement utilisent la bibliothèque standard Python. Pygame 2
est la dépendance graphique ; HTTPX/WebSockets restent réservés au fournisseur
IA, et PySerial à l'interface des yeux. Aucun nouveau modèle lourd installé.

## Correction d'orientation après retour utilisateur

L'utilisateur a signalé les animations à l'envers. Un réglage `mouth.rotation`
(0 ou 180 degrés) a été ajouté au rendu, sans modifier les motifs ou le système
HDMI. La rotation de 180 degrés est l'hypothèse retenue en attendant la précision
visuelle demandée ; elle reste réversible.

Livraison Mouth : `2dc36c8731264ef4f541`, archive SHA-256
`5734121220ae9dbef0f9c652b8e9c15898a1f5c093b47e19465731220dab91e0`.
Le Brain conserve la livraison précédente ; seule l'unité Mouth est basculée,
avec sa configuration distincte `pi-core-2dc36c8731264ef4f541.json`.
Aucun changement d'autodémarrage ou de firmware.

Validation de la correction : 30 tests Mouth réussis sur le Pi (102,682 s), rotation active à 180 degrés, service Mouth actif et liaison Brain reconnectée. Confirmation visuelle de l'utilisateur encore attendue.


## Suite : intégration matérielle V1

Les essais jack et Arduino réels, le correctif audio Linux et la nouvelle unité
vision sont documentés dans [HARDWARE_INTEGRATION_V1.md](HARDWARE_INTEGRATION_V1.md).
Ce rapport plus récent fait foi pour l'état d'intégration ; le basculement au
démarrage et le reboot attendent encore l'autorisation utilisateur.

## État final du basculement autorisé

Le nouveau démarrage automatique est désormais activé et vérifié après reboot.
Les anciens services sont arrêtés et désactivés, sans suppression de leurs fichiers.
Un défaut de rétention des threads HTTP sous Python 3.9.2, révélé par le premier
fonctionnement prolongé, a été corrigé et validé sur 100 000 observations de test.
La suite réelle actuelle compte 245 tests : 244 réussites, 1 VAD optionnel ignoré.
Le contrôle final après reboot relève près de trois heures de fonctionnement sans
redémarrage des nouveaux services et une réponse vocale réussie sur jack.
Les détails, livraisons actives, mesures, limites et retour arrière figurent dans
[HARDWARE_INTEGRATION_V1.md](HARDWARE_INTEGRATION_V1.md).
Cette section remplace les anciens états « en attente d'autorisation/reboot ».
