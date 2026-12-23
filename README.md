<p align="center">
  <img src="assets/images/volpe-hero.jpg" alt="Volp-E" width="720">
</p>

<h1 align="center">Volp-E</h1>

<p align="center">
  <strong>Un petit compagnon robotique expressif, curieux et évolutif.</strong><br>
  Raspberry Pi 3A+ • Coral USB • Yeux mécaniques • Bouche LED Matrix • Voix
</p>

---

## À propos

### Brain Embedded — fonctionnement autonome

Le cerveau Python `volpe/` fonctionne directement sur le Raspberry, avec
mémoire SQLite, conversation cloud ou mode local, contrôle mobile HTTPS,
yeux Arduino et bouche LED Matrix. Le PC reste un outil de développement.
Les anciens composants sont conservés pour référence et retour arrière.

Le robot utilise Eyes V0.14, flashé après accord, avec suivi horizontal et
vertical calibré. Les ouvertures des quatre paupières validées sur le prototype
sont intégrées aux expressions et au suivi ; les poses autonomes sont plus
variées. Le contrôle mobile est rétabli, hors maintenance. Le microphone reste
coupé hors session demandée et les initiatives vocales restent désactivées.
Voir [la mise en service V0.13 et ses vérifications](docs/EYES_V013_DEPLOYMENT.md).
Le bouton [Mode veille / Réveiller Volp-E](docs/SLEEP_MODE.md), dans Conversation,
ferme les paupières et suspend les mouvements jusqu'au réveil explicite.

![Volp-E : yeux mécaniques, caméra et bouche LED Matrix, décembre 2026](assets/images/progress/2026-12-06-volpe-mechanical-eyes.jpg)

[Vue d'ensemble du prototype sur son établi](assets/images/progress/2026-12-06-volpe-workbench.jpg).
Copies photographiques sans métadonnées EXIF/XMP ; apparence du robot conservée.

La cible embarquée actuelle est le **Raspberry Pi 3A+ (512 Mo de RAM)**.
L'écran HDMI de 5 pouces est réservé à la bouche ; les yeux sont mécaniques.
Le Coral est destiné à la vision et n'est pas utilisé par le rendu de la bouche.

- [Analyse de l'existant et plan de migration](docs/PI_CORE_MIGRATION.md)
- [Utilisation, configuration, tests et systemd](docs/PI_CORE_V01.md)
- [EyesController : Arduino USB, profils V0.3/V0.4, simulation et diagnostic](docs/EYES_CONTROLLER.md)
- [AudioManager : écoute VAD, contexte conversationnel, WAV, silence et coupure micro](docs/AUDIO_MANAGER.md)
- [AIProvider : conversation OpenAI, faux fournisseur, budgets, interruptions et audio](docs/AI_PROVIDER.md)
- [BehaviorEngine : priorités, initiatives prudentes, modes nuit et simulation longue durée](docs/BEHAVIOR_ENGINE.md)
- [MemoryManager et OfflineController : mémoire SQLite, conservation et reprise réseau](docs/MEMORY_OFFLINE.md)
- [MouthEngine V0.1 : bouche LED Matrix, démonstration, intégration et mesure sur Pi 3A+](docs/MOUTH_ENGINE.md)
- [Déploiement progressif sur le Pi : audit, transfert isolé et tests matériels](docs/PI_DEPLOYMENT.md)
- [Rapport des vérifications réellement effectuées et restantes](docs/DEPLOYMENT_STATUS.md)
- [Intégration matérielle V1 : jack, Arduino, vision et démarrage autonome](docs/HARDWARE_INTEGRATION_V1.md)
- [GazeTracker V0.1 : suivi simulé, diagnostic et intégration vision](docs/GAZE_TRACKER.md)
- [Proposition de protocole horizontal Arduino, non appliquée](docs/GAZE_PROTOCOL_PROPOSAL.md)
- [Rapport GazeTracker : mesures réelles sur le Pi et limites de validation](docs/GAZE_REPORT_V01.md)
- [Interactions V1.1 : candidat Arduino, retour d'état bouche et validations restantes](docs/INTERACTIONS_V11.md)
- [Interactions V1.1 : résultats matériels, suivi réel et préparation cloud](docs/INTERACTIONS_V11_HARDWARE_REPORT.md)
- [Cloud et session vocale explicite avec coupure automatique du microphone](docs/CLOUD_VOICE_SESSIONS.md)
- [Page locale pour lancer et arrêter une conversation vocale](docs/CONVERSATION_CONTROL.md)
- [Companion V1.2 : mobile HTTPS, dialogue continu et mise en service du regard](docs/COMPANION_V12.md)
- [Correctifs V1.2 : voix longue et limites du service cloud](docs/VOICE_FIX_V12.md)
- [Consolidation : suivi périphérique, paupières dynamiques, audit et limites](docs/CONSOLIDATION_2026-12-06.md)
- [Eyes V0.10 : couplage des paupières et validation mécanique](firmware/volpe_eyes_v010/README.md)
- [Flash V0.10, nettoyage réversible, environnement isolé et restauration](docs/CLEANUP_2026-12-06.md)
- [Candidat V0.11 : essai temporaire d'ouverture des quatre paupières](docs/LID_GROUP_TEST_V011.md)

Utiliser le déploiement versionné décrit dans [PI_DEPLOYMENT](docs/PI_DEPLOYMENT.md).
`install.sh` et `update.sh` concernent la pile historique : ils refusent désormais
de s'exécuter lorsqu'une installation Brain Embedded est présente.
Les adresses `192.0.2.10`, `198.51.100.20`, le compte `volpe` et le nom
`Hotspot-Volpe` dans les exemples remplacent les paramètres privés du propriétaire.

Essai local sans matériel ni dépendance Python supplémentaire (Python 3.9+) :

```bash
python3 -m unittest discover -s tests -v
python3 -m volpe --config config/pi-core.json --text Bonjour
```

Les sections ci-dessous décrivent l'architecture historique conservée.

**Volp-E** (prononcé *Volpi*) est un projet de robot compagnon construit autour d'une Raspberry Pi, d'un écran 5 pouces, d'une caméra et d'un cerveau externe optionnel sur PC.

L'objectif est de lui donner progressivement une présence crédible : regarder les personnes autour de lui, réagir à leur proximité, exprimer différents états, parler, mémoriser des événements récents et, à terme, interagir physiquement avec son environnement.

Le projet est encore en développement et évolue au fil des prototypes.

## État actuel

La version actuelle sait notamment :

- afficher un visage expressif sur l'écran 5 pouces ;
- détecter et suivre une présence via la caméra ;
- utiliser Coral / PyCoral pour la vision ;
- adapter son état selon la proximité et la présence d'une personne ;
- maintenir une mémoire courte en RAM ;
- gérer plusieurs humeurs internes (`calm`, `curious`, `attentive`, `searching`, `sleepy`, `happy`, `dreaming`) ;
- envoyer son état et des images vers un **Desktop Brain** sur PC ;
- sélectionner des phrases selon le contexte dans `desktop-brain/phrases.json` ;
- produire une voix via Piper sur le PC, avec `espeak-ng` comme solution de secours sur la Raspberry Pi ;
- passer automatiquement en veille après une période sans présence.

## Architecture

```text
                         ┌─────────────────────────┐
                         │       Desktop PC        │
                         │                         │
                         │  volpe_desktop_brain.py │
                         │  phrases.json           │
                         │  Piper / TTS             │
                         │  HTTP :8787              │
                         └───────────▲─────────────┘
                                     │
                           réseau local / HTTP
                                     │
                                     ▼
┌────────────────────────────────────────────────────┐
│                  Raspberry Pi                     │
│                                                   │
│  volpe-brain :8765                                │
│  vision + Coral                                   │
│  mémoire courte                                   │
│  visage / framebuffer                             │
│  synthèse vocale locale de secours                │
└───────────────┬────────────────────────────────────┘
                │
                ▼
        Écran • Caméra • Audio
```

## Structure du dépôt

```text
Volp-E/
├── assets/
│   └── images/
│       ├── volpe-hero.jpg
│       └── progress/
├── bin/
├── brain/
├── config/
├── desktop-brain/
├── face/
├── hardware/
├── models/
├── systemd/
├── tools/
├── vision/
├── install.sh
├── update.sh
└── README.md
```

## Installation sur la Raspberry Pi

Après avoir copié le projet sur la Pi :

```bash
cd ~/volp-e-pi
sudo ./install.sh
sudo reboot
```

Pour une mise à jour lorsque les dépendances système sont déjà installées :

```bash
cd ~/volp-e-pi
sudo ./update.sh
```

### Services principaux

```bash
sudo systemctl status volpe-brain.service --no-pager
sudo systemctl status volpe-vision.service --no-pager
sudo systemctl status volpe-face-fb.service --no-pager
```

## API locale de la Pi

Le cerveau local écoute sur :

```text
http://127.0.0.1:8765
```

Quelques commandes utiles :

```bash
curl 'http://127.0.0.1:8765/api/mode?mode=normal'
curl 'http://127.0.0.1:8765/api/mode?mode=sleepy'
curl 'http://127.0.0.1:8765/api/mode?mode=alert'
curl 'http://127.0.0.1:8765/api/mode?mode=standby'
curl 'http://127.0.0.1:8765/api/state'
```

## Desktop Brain

Le cerveau PC se trouve dans :

```text
desktop-brain/
```

Depuis Windows PowerShell :

```powershell
cd desktop-brain
.\start-desktop-brain.ps1
```

Il écoute sur :

```text
http://0.0.0.0:8787
```

Sur la Pi, renseigner l'adresse du PC dans :

```text
/etc/default/volp-e
```

Exemple :

```bash
VOLPE_EXTERNAL_BRAIN_URL=http://IP_DU_PC:8787
```

Puis :

```bash
sudo systemctl restart volpe-brain.service
curl 'http://127.0.0.1:8765/api/external/check'
```

## Banque de phrases

Les phrases du Desktop Brain sont stockées dans :

```text
desktop-brain/phrases.json
```

Elles sont classées selon le contexte :

- personne très proche ;
- personne à distance normale ;
- personne éloignée ;
- aucune présence ;
- retour d'une présence ;
- présence continue ;
- perte d'une présence ;
- humeur joyeuse ;
- humeur fatiguée ;
- humeur curieuse.

Cette banque est volontairement personnelle : elle sert à construire progressivement la personnalité propre de Volp-E.

## Personnalité

La personnalité générale est configurée dans :

```text
config/personality.json
```

Elle pilote notamment :

- le nom et la prononciation ;
- la chaleur et la curiosité ;
- le niveau de bavardage ;
- la vitesse d'évolution de l'énergie, de la curiosité et de la familiarité ;
- certains seuils d'attention liés à la caméra.

## Voix

Le Desktop Brain tente d'abord d'utiliser **Piper** pour produire la voix.

Si le serveur PC n'est pas disponible, la Raspberry Pi peut utiliser **espeak-ng** comme solution de secours.

Test manuel :

```bash
curl 'http://127.0.0.1:8765/api/say?text=Bonjour%20je%20suis%20Volp-E'
```

## Matériel 3D

Les éléments mécaniques destinés au projet peuvent être conservés dans :

```text
hardware/3d/
```

Les STL peuvent ainsi évoluer avec le logiciel tout en restant séparés du code.

## Journal visuel du projet

Les photos d'avancement sont conservées dans :

```text
assets/images/progress/
```

Exemple de convention de nommage :

```text
2026-08-16-volpe-desktop-brain.jpg
2026-08-20-camera-mount-v2.jpg
2026-09-02-head-pan-tilt.jpg
```

Cela permet de garder une trace visuelle de l'évolution de Volp-E sans mélanger les photos avec le code.


## Journal de bord

### 16–17 août 2026 — Remise à plat et grosse évolution logicielle

Cette session marque une étape importante du projet : la version fonctionnelle réellement utilisée par Volp-E a été récupérée depuis la Raspberry Pi après qu'une copie locale du projet ait été altérée.

Principales évolutions :

- récupération de la version fonctionnelle présente dans `/opt/volp-e` sur la Raspberry Pi ;
- sauvegarde des services `systemd`, de la configuration et de l'environnement logiciel de la Pi ;
- reconstruction d'un dépôt GitHub propre à partir de cette version fonctionnelle ;
- conservation des STL, de la documentation et des éléments historiques du projet ;
- nettoyage des anciens fichiers temporaires, backups et assets devenus inutiles ;
- intégration du nouveau système de visage **Face V2** et de ses nouveaux assets ;
- ajout du modèle Coral / Edge TPU utilisé par la vision ;
- ajout d'une galerie et d'une photo du prototype actuel dans le dépôt ;
- remplacement de la banque de phrases de démonstration par une première banque de phrases entièrement personnelle ;
- modification du Desktop Brain pour varier davantage les catégories de phrases ;
- ajout d'une mémoire anti-répétition afin d'éviter que Volp-E répète les mêmes phrases trop souvent ;
- la familiarité n'impose plus systématiquement l'humeur `happy` : elle influence désormais le choix des réactions au lieu de le verrouiller ;
- test et adoption de la voix masculine **Piper Tom Medium** pour le Desktop Brain ;
- ajout d'un lanceur Windows `.cmd` permettant de démarrer facilement le Desktop Brain avec la bonne voix sans dépendre de la politique d'exécution PowerShell.

À la fin de cette session, Volp-E démarre correctement avec son visage actuel, sa vision, son Desktop Brain, sa banque de phrases personnelle et sa nouvelle voix masculine.

## Roadmap

Prochaines pistes de développement :

- enrichir la personnalité et la banque de phrases ;
- améliorer l'analyse d'image côté PC ;
- poursuivre le suivi pan/tilt de la tête ;
- intégrer les mouvements du bras robotique ;
- ajouter progressivement locomotion et interactions physiques ;
- faire évoluer la mémoire et les comportements autonomes ;
- documenter les versions mécaniques et électroniques.

## Galerie

### Prototype actuel — août 2026

<p align="center">
  <img src="assets/images/progress/2026-08-16-volpe-prototype.jpg" alt="Prototype Volp-E - août 2026" width="560">
</p>

---

<p align="center">
  <strong>Volp-E est un projet expérimental en développement continu.</strong>
</p>


## Audit embarqué du 23 décembre 2026

État matériel et limites de production : [HARDWARE-BASELINE](docs/HARDWARE-BASELINE.md).
Résultats, sauvegardes et architecture : [SYSTEM-AUDIT](docs/SYSTEM-AUDIT.md).
Mesures et limites : [CONVERSATION-PERFORMANCE](docs/CONVERSATION-PERFORMANCE.md).
Extinction confirmée depuis l'application : [POWER-MANAGEMENT](docs/POWER-MANAGEMENT.md).
Préparation audio future : [RESPEAKER-INTEGRATION](docs/RESPEAKER-INTEGRATION.md).
Suite : [ROADMAP](docs/ROADMAP.md).
Ces documents datés complètent les anciens rapports de déploiement ; leurs valeurs ne doivent pas être remplacées par les anciennes calibrations.
