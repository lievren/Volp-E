# GazeTracker V0.1 — rapport de validation du 24 novembre 2026

## Résultat

Le suivi Python est installé sur le Raspberry Pi 3A+ en **simulation sur le flux
réel du Coral**. La présence de l'utilisateur et son déplacement ont permis de
valider sélection et suivi de cible. Aucune commande mécanique de suivi n'a été
envoyée. Les yeux conservent leur comportement autonome V0.4 existant.

Le suivi mécanique continu reste bloqué : le protocole et les poses complètes de
V0.4 ne permettent pas de préserver simultanément regard continu, clignements
naturels et expressions. Le contrat proposé est décrit dans
[GAZE_PROTOCOL_PROPOSAL.md](GAZE_PROTOCOL_PROPOSAL.md). Aucun firmware n'a été
modifié ou téléversé. Le canal 3 reste exclu, les calibrations sont conservées.

## Validation effectuée

- Suite exécutée sous Linux sur le Pi : **274 tests, 273 réussis, 1 ignoré**
  (dépendance native VAD optionnelle), durée 154,893 s.
- Tests de conversion asymétrique, marges, inversion, filtrage, vitesse, fréquence,
  perte de cible, sélection multiple, ambiguïtés, timestamps, priorités et arrêt.
- Faux fournisseur matériel et protocole futur : aucun accès série depuis la
  simulation ; profil V0.4 refusé pour le suivi continu avant ouverture du port.
- Le passage matériel demandé à l'API réelle est refusé avec HTTP 409.
- Interface de diagnostic locale disponible ; aucun navigateur ajouté au Pi.
- Conversation locale réelle : réponse hors ligne « Salut ! Je suis là. », résultat
  audio `spoken`, priorité INTERACTION observée pendant la réponse. L'audibilité
  de ce test particulier n'a pas fait l'objet d'une nouvelle confirmation physique.
- Services Brain, vision et bouche actifs, activés au démarrage, zéro redémarrage
  automatique constaté pendant cette vérification. Processus bouche inchangé.

## Mesures réelles sur le Pi

Fenêtre de suivi réel en simulation : 120,074 s, 235 échantillons de diagnostic.

| Mesure | Résultat |
| --- | --- |
| Frames reçues | 743, soit 6,19/s |
| Échantillons avec cible verrouillée | 176 |
| Position horizontale observée de la cible | 0,110 à 0,867 |
| Inférence échantillonnée : moyenne / maximum | 68,99 / 97,26 ms |
| Capture vers intention calculée : moyenne / maximum | 155,6 / 247,8 ms |
| Commandes de suivi physiques | **0** |
| Commandes simulées pendant la fenêtre | 536 |
| Frames rejetées depuis démarrage | 1, ancienne frame de démarrage |

La latence ci-dessus utilise le timestamp de capture de la dernière observation.
Elle ne mesure ni le délai initial de confirmation d'une nouvelle cible ni le
déplacement des servos. Les statistiques d'inférence sont échantillonnées par le
diagnostic, pas enregistrées pour chaque frame.

Mesure des ressources sur une fenêtre de 120,01 s, 61 échantillons :

| Processus | Pic RSS échantillonné | Pic CPU (% d'un cœur) |
| --- | --- | --- |
| Brain, incluant le suivi | 19 860 Kio | 7,47 % |
| MouthEngine | 10 616 Kio | 24,90 % |
| Vision existante et Coral | 106 776 Kio | 58,28 % |

Mémoire système disponible minimale : 168 036 Kio, environ 164 Mio. Le système
utilise déjà du swap ; les RSS dépendent des pages résidentes et ne constituent
pas une garantie de budget mémoire. Avant intégration, le pic CPU vision était
58,88 % sur une autre fenêtre : ces mesures ne constituent pas un essai comparatif
contrôlé, car le contenu caméra et la résidence mémoire ont changé.

Le dernier relevé de MouthEngine indique **24,92 FPS** pour une cible de 25 FPS,
sur 18 486,5 s de fonctionnement de ce processus. Cette durée ne correspond pas
à un essai du nouveau suivi pendant cinq heures : la bouche était déjà lancée.

Le modèle existant `mobilenet_ssd_v2_coco_quant_postprocess_edgetpu.tflite`, entrée
300 × 300, fonctionne avec le délégué Coral installé. Une seule inférence est
utilisée par frame. Capture, rotation et traitements Python restent à la charge
du CPU ; le Coral n'accélère pas arbitrairement tous les traitements.

## Simulation de longue durée

Quatre heures **virtuelles** à 20 Hz, soit 288 000 étapes, exécutées sur le Pi en
34,842 s : 59 840 commandes proposées, maximum observé 7 commandes dans une fenêtre
d'une seconde, historique borné à 64 entrées, zéro accès matériel. RSS du processus
17 128 → 17 744 Kio. CPU 99,4 % d'un cœur pendant cet essai accéléré sans attente :
ce chiffre n'est pas la consommation du suivi en temps réel. Cet essai valide les
bornes et transitions ; il ne remplace pas un essai continu matériel de quatre heures.

## Déploiement et retour arrière

Release Python : `a4d938bce69100a8e495`, archive SHA256
`2fb194cb4256deed7f7ecf7765dca8ac1cc61260ffb0367f24bab7c8d9cec0f3`.
Installation sous `/home/volpe/volpe-embedded/releases/`, environnement Python
existant réutilisé. Aucun paquet Python, modèle ou service supplémentaire installé.
Seuls Brain et vision ont été relancés ; MouthEngine est resté actif.

La configuration effectivement déployée est
`/home/volpe/volpe-embedded/config/pi-core-gaze-shadow-a4d938bce69100a8e495.json` :
`enabled=true`, `simulation=true`, `hardware_authorized=false`, firmware `0.4`.
Le fichier d'exemple et le préparateur de déploiement restent désactivés par défaut.
L'écoute permanente et les initiatives spontanées restent désactivées.

Sauvegardes des unités et mesures dans `/home/volpe/volpe-gaze-v01/`.
Retour arrière préparé :

```sh
bash /home/volpe/volpe-gaze-v01/rollback-gaze-v01.sh
```

Ce script restaure les anciennes unités Brain/vision et les relance, sans toucher
à la mémoire SQLite, aux configurations conservées, aux modèles ou à la bouche.
La relance du Brain reprend son comportement normal préexistant de démarrage des
yeux en IDLE. Aucun système d'exploitation, réseau ou réglage graphique modifié.

Empreinte du firmware V0.4 local vérifiée inchangée :
`5D4A5C673CE646BD32ED2D948E3B5B6F777F6AF4E61D4277BEE5267CFC8F3EF9`.

## Fichiers et responsabilités

- `volpe/gaze.py`, `gaze_models.py`, `gaze_settings.py` : logique, données,
  paramètres, sélection et conversion pure.
- `volpe/gaze_runtime.py` : arbitrage, ressources, simulation et pont EyesController.
- `volpe/gaze_diagnostic.py`, `gaze_ui.py` : simulateur, replay et diagnostic.
- `vision/face_tracker.py` : exposition des détections de l'inférence existante.
- `volpe/eyes.py`, `core.py`, `api.py`, `behavior.py`, `config.py`, `__main__.py` :
  intégration, priorité, interface locale et garde du protocole futur.
- `config/pi-core.json`, `tools/pi_stage.py` : valeurs sûres et staging.
- `tests/test_gaze.py`, `test_gaze_vision.py`, `test_eyes.py`,
  `test_deployment.py` : couverture ajoutée ou adaptée.
- `docs/GAZE_TRACKER.md`, `GAZE_PROTOCOL_PROPOSAL.md`, ce rapport et README :
  utilisation, contrat proposé et résultats.

**Dépendances ajoutées : aucune.** Les artefacts de diagnostic conservent des
métadonnées bornées, pas de vidéo ni de reconnaissance d'identité.

## Restant à valider

1. Faire approuver l'évolution du protocole, puis développer une copie distincte
   du firmware avec axe horizontal indépendant, clignements et bail de sécurité.
2. Compiler et vérifier la consommation Arduino ; aucun téléversement sans accord.
3. Après autorisation, valider sens caméra/mécanique, transitions, STOP prioritaire,
   débranchement USB et retour au centre. Le canal 3 doit rester absent.
4. Mesurer la latence physique et conduire un essai continu prolongé, avec impacts
   sur la bouche et les ressources. Le suivi mécanique final n'est pas déclaré validé.
