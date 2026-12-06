# Analyse et migration vers un cerveau Raspberry Pi

Actualisation du 15 novembre 2026 : l'adaptateur des yeux prend désormais en
charge les profils V0.3 et V0.4, avec V0.4 comme cible après confirmation que le
canal 0 peut bouger. Le canal 3 reste inutilisé et aucun firmware n'a été modifié.
Voir [EyesController](EYES_CONTROLLER.md). L'analyse ci-dessous conserve la
référence matérielle et logicielle examinée le 13 novembre.

Analyse du 13 novembre 2026. Référence : dépôt `lievren/Volp-E`, commit
`b7e0314360d615f87ab8bdef3075edb56f5125d3` (107 fichiers suivis).
Le HEAD GitHub a été vérifié par `git ls-remote origin HEAD` : il correspond
au clone local. Aucun composant historique n'est supprimé. Les sauvegardes
et prototypes voisins ne sont pas assimilés à la version GitHub.

## Périmètre et architecture observée

L'inventaire couvre les sources Python, les pages HTML/JS, les configurations,
les lanceurs Linux/Windows, les unités systemd, la documentation, les modèles,
les assets du visage, les images et les STL. Les binaires ne sont pas du code
à porter ; les tailles des calques RGBA sont vérifiées contre leur manifeste.
La reconstruction CAD et la validation physique ne font pas partie de cet audit.

Le dépôt ne part pas d'un Pi passif. `brain/volpe_brain.py` assure déjà une
grande partie du cerveau embarqué. Le PC fournit principalement les traitements
conversationnels et vocaux lourds. Le README résume une version moins complète
que le code et le journal du 19 août : ce dernier décrit le chat texte,
les réponses capteur déterministes, la console Work et la mémoire persistante.
La cible matérielle est confirmée : **Raspberry Pi 3A+ avec 512 Mo de RAM**.
La précédente hypothèse de Pi 3B+ à 1 Go est remplacée par cette contrainte.

| Zone auditée | Responsabilités et dépendances | Réutilisation |
|---|---|---|
| `brain/volpe_brain.py` | Serveur HTTP multithread stdlib :8765, état global, présence, humeur, mémoire événementielle, veille, audio ALSA, prétraitement FFmpeg, relais PC, télémétrie et maintenance | Contrats à caractériser avant extraction ; règles capteur conservées |
| `desktop-brain/volpe_desktop_brain.py` | HTTP :8787, `/health`, `/state`, `/personality`, `/memory`, `/analyze`, `/chat`, `/transcribe`, `/speak` ; Faster-Whisper CPU int8, Ollama Qwen3 1.7B, Piper et secours Windows | Séparer règles légères et adaptateurs lourds ; ne pas lancer ce monolithe sur le Pi |
| `desktop-brain/phrases.json` | Banque personnelle, catégories de présence et d'humeur | Réutilisée directement comme donnée locale, sans serveur PC |
| `config/personality.json` | Identité, prononciation, voix, énergie, curiosité, familiarité, seuils de présence et expressions | Source de vérité historique ; raccordement au nouveau Behavior Engine à faire lors de la compatibilité |
| `face/index.html`, `camera.html`, `voice.html`, `talk.html`, `work.html` | Cockpit mobile, JPEG/MJPEG, texte à prononcer, maintien pour parler, chat, maintenance | Garder pages et schémas JSON ; le navigateur orchestre actuellement plusieurs requêtes |
| `face/manifest.webmanifest`, icônes | Installation du cockpit sur téléphone | Conserver ; le manifest seul n'apporte pas un cache hors ligne |
| `face/fb_face.py` | Rendu `/dev/fb0`, calques RGBA, clignements, regard, humeur et bouche animée ; scrute `/api/state` | Garder en processus séparé ; pas de navigateur requis sur le Pi |
| `vision/face_tracker.py` | OpenCV V4L2 puis Picamera2 ; Coral/PyCoral ; Haar CPU explicitement autorisé ; images 320×240, rotation 180°, JPEG partagé | Garder un seul propriétaire de caméra et son processus dédié |
| `vision/debug_snapshot.py` | Outil manuel OpenCV/Coral | Conserver ; ne pas lancer en concurrence avec la capture principale |
| `tools/build_face.py`, `build_face_v2_assets.py` | Génération historique SVG/HTML et calques PNG/RGBA (Pillow) | Outils de développement, pas de dépendance du nouveau socle |
| `install.sh`, `update.sh`, `bin/*` | Installation `/opt/volp-e`, configuration `/etc/default/volp-e`, services existants, logs du visage dans `/tmp` | Conservés ; ne pas les détourner pour une bascule V0.1 |
| `systemd/*` | Brain, vision et framebuffer ; utilisateur historique inscrit dans les unités puis remplacé par les scripts | Nouvelle unité opt-in distincte ; pas de remplacement automatique |
| Lanceurs Windows, config voix, `.env.example` | Piper Windows, modèle vocal local non suivi, URL PC facultative, réglages ALSA | Conserver pour le retour arrière et les installations actuelles |
| `models/*`, assets, `hardware/3d/head/*`, galerie | Modèle EdgeTPU, visage, mécanique, références visuelles | Conservés ; pas de chargement par le nouveau Brain Core |
| `README.md`, `docs/JOURNAL.md`, `SECURITY.md`, licence et attributs Git | Historique réel, règles de confidentialité, MIT et fins de ligne | Compléter par ces documents sans réécrire l'historique |

## Contrats et fonctionnalités à préserver

- État et diagnostic : `/api/state`, `/api/context`, `/api/status`, `/api/system`,
  `/api/personality`, `/api/external/check`.
- Vision : `/api/vision?face=…&x=…&y=…&size=…`, `/api/camera/frame`,
  `/api/camera/stream`, fichier partagé `/tmp/volpe-latest-frame.jpg`.
- Expression : `/api/mode` et états `normal`, `alert`, `sleepy`, `standby` ;
  humeurs `calm`, `curious`, `attentive`, `searching`, `sleepy`, `happy`, `dreaming`.
- Conversation : `/api/chat/text`, `/api/talk/start`, `/stop`, `/status`,
  `/process`, `/think`, puis `/api/say?force=1&sync=1`.
- Voix : `/api/say`, `/api/voice/test`, prononciation Volpi, gain logiciel,
  Piper distant et secours espeak local.
- Réactions : `/api/analyze_scene`, `/api/think`, sélection pondérée de phrases,
  historique anti-répétition, temporisations de parole spontanée.
- Maintenance : `/api/work/logs`, POST `/api/work/restart-brain`, `/reboot`,
  `/poweroff`, avec confirmation et règle sudoers déployée séparément.
- Priorité manuelle : `listening`, `recorded`, `processing`, `transcribed`,
  `thinking`, `ready_to_speak`, `responding` bloquent les paroles spontanées,
  puis cooldown de 20 secondes.
- Mémoire Pi : événements récents bornés (24 événements / 600 s par défaut).
  Mémoire PC : historique de 12 messages, JSON version 1, 50 souvenirs,
  propriétaires `user`/`volpe`/`general`, commandes explicites et extraction
  semi-automatique conservatrice en arrière-plan.
- Le navigateur garde aussi cinq échanges dans `localStorage` : cet affichage
  n'est pas la mémoire persistante du robot.

L'« analyse de scène » actuelle du PC enregistre le JPEG mais calcule ses
intentions depuis les données de présence, sans modèle vision-langage.
Ces règles sont donc portables. Qwen, Whisper et le secours TTS Windows ne
le sont pas tels quels pour cette cible mémoire.

## Points de vigilance identifiés

1. `STATE` et les historiques globaux sont modifiés par plusieurs threads.
   Les conversations peuvent se chevaucher ; le verrou d'enregistrement ne
   protège pas toute la chaîne conversationnelle.
2. La boucle framebuffer attend des réponses rapides ; les appels réseau
   longs ne doivent pas bloquer les lectures d'état du futur Brain Core.
3. Sans JPEG récent, le cerveau ouvre lui-même la caméra : concurrence
   possible avec le processus de vision. Le nouveau socle n'ouvre aucune caméra.
4. La fraîcheur des observations n'est pas utilisée uniformément : certains
   chemins lisent `vision.face`, d'autres `last_seen`. Une caméra indisponible
   doit devenir « inconnu », pas une absence certaine.
5. Les branches de veille testent le seuil standby de 300 s avant sleepy de
   600 s ; le second seuil est ainsi masqué dans certains chemins automatiques.
   Ce comportement existant n'est pas corrigé sans tests dédiés et décision.
6. Les scripts historiques utilisent `rsync --delete`, changent des unités,
   le getty et le profil shell. Ils ne conviennent pas à un essai isolé V0.1.
7. Work vise le service `volpe-brain`, pas `volpe-core`. L'API historique est
   sans authentification et accepte des origines larges ; garder le nouveau
   socle sur loopback jusqu'à la conception du raccordement LAN.
8. Des chemins Windows de génération sont présents dans les outils et le
   manifeste des assets. Ils ne constituent pas une dépendance d'exécution
   mais devront devenir portables lors d'un chantier ultérieur.
9. Les modèles ONNX de voix ne sont pas suivis ; la configuration d'une voix
   ne prouve pas la présence de son modèle. Aucun téléchargement implicite.

## Architecture cible

```text
Cockpit web / saisie texte / transcription
                     |
              API locale compatible (étape suivante)
                     |
   +---------------- Brain Core ----------------+
   | Conversation, priorité, cycle de vie        |
   |                                            |
   | Behavior Engine ---> Eyes Controller ------+-- USB série --> Uno
   |      |                                     |                 |
   |      +-----------> Audio Manager ----------+-- ALSA      I2C PCA9685
   |                      |                     |
   | Memory Manager <----+----> AI Provider -----+-- HTTPS --> IA cloud
   +--------------------------------------------+
            ^                      |
    vision locale séparée    réponses locales si indisponible
            |
   V4L2/Picamera2 + Coral ; JPEG partagé --> cockpit

Rendu framebuffer séparé <-- état du Brain Core (adaptateur à migrer)
ESP32 futur <-- transport distinct derrière une interface matérielle
```

Les six services sont des modules et objets injectables dans un seul processus,
pas six serveurs ni six unités systemd. Aucun Redis, broker, conteneur ou base
vectorielle. Les processus caméra/Coral et rendu demeurent séparés pour leur
cycle de vie et leurs contraintes matérielles. Un seul appel conversationnel
actif, un historique et des souvenirs bornés, quatre connexions API simultanées
au maximum, corps HTTP et réponses cloud plafonnés, délais réseau et série.

| Service | Responsabilité | Exclusion |
|---|---|---|
| Brain Core | Orchestration, états, priorité manuelle, contexte actuel | Pas de modèle ni accès PWM |
| Eyes Controller | Transport Uno, commandes autorisées, accusés de réception, reconnexion à la demande | Pas de START implicite, pas de calibrage servo côté Pi |
| Audio Manager | TTS local, interface STT interchangeable | Aucun Whisper chargé par défaut |
| AI Provider | Adaptateur HTTPS optionnel, repli et délai de nouvelle tentative | Aucune action matérielle issue directement du texte IA |
| Memory Manager | SQLite transactionnel, propriété des souvenirs, historique RAM | Aucun écrasement du JSON historique |
| Behavior Engine | Règles capteur, commandes mémoire, banque de phrases et anti-répétition | Pas de décision capteur déléguée au cloud |

Budget à mesurer sur le Pi 3A+ à 512 Mo : profiler séparément le socle,
le rendu MouthEngine, la vision et le système graphique, puis leur ensemble.
Les anciens objectifs de marge fondés sur 1 Go ne sont plus applicables.
Aucun LLM local sur cette cible ; le Coral n'accélère pas l'affichage.
STT cloud ou moteur local compact seront évalués séparément, un seul moteur
audio actif à la fois. Piper Linux sera optionnel après mesure réelle.

## USB Uno, PCA9685 et ESP32

Le dépôt GitHub n'inclut pas encore le firmware des yeux. Un firmware local a
été examiné dans `yeux_meca/yeux_meca_volpe/yeux_meca_volpe.ino` à la racine du
projet utilisateur : **Volp-E Eyes V0.3**, Uno, PCA9685 0x40, 50 Hz,
paupières sur canaux 1, 2, 4, 5, limites et interpolation appliquées par l'Uno.
Les canaux 0 et 3 ne sont pas pilotés par ce firmware.

L'adaptateur V0.1 respecte ce protocole existant : 9600 bauds, lignes ASCII
terminées par LF, `START` → `OK:IDLE`, `STOP` → `OK:STOP`, `STATUS` →
`STATUS:STOP|IDLE|INTERACTION`, `BLINK` → `OK:BLINK`, `MODE:IDLE`,
`MODE:INTERACTION`, `EXPR:NEUTRAL|HAPPY|SURPRISED|CURIOUS|TIRED|LISTENING|UP|DOWN`.
Un `ERR:…`, un accusé incomplet ou absent provoque un échec explicite et ferme
le port. Au prochain appel, réouverture sans rejeu du mouvement ni START.
Une ouverture de port Uno peut provoquer un reset ; l'adaptateur attend 2 s.
Le port doit idéalement être `/dev/serial/by-id/…`, accès via le groupe dialout.

Le firmware n'est ni copié ni modifié par cette migration. Une intégration
future devra le versionner et tester la correspondance exacte sur le robot.
L'ESP32 n'a pas encore de protocole identifié : réserver un nouvel adaptateur
derrière l'interface, sans inventer de compatibilité ni déplacer les timings
servos sur un réseau non déterministe.

## Plan de migration et critères d'acceptation

### Étape 1 — V0.1 livrée : fondation parallèle

- Nouveau package `volpe/`, Python 3.9+, stdlib ; pySerial seulement si activé.
- CLI et API de fondation :8766, sans URL PC, démarrage hors Internet.
- SQLite local, import explicite/idempotent du JSON, historique borné.
- Réponses locales simples, mémoire explicite et capteurs déterministes ;
  une mesure absente/périmée reste inconnue.
- Contrat de passerelle cloud HTTPS testé sur doublure, repli local et reprise.
- Audio espeak optionnel, interface STT, adaptateur série testé sur doublure.
- Configuration JSON, journaux JSON vers journald, unité systemd opt-in.
- Tests du socle et caractérisation des contrats historiques essentiels.

La V0.1 ne réimplémente pas les API historiques, le streaming caméra, la
capture micro, toutes les humeurs, l'analyse pondérée complète, la mémoire
semi-automatique, ni les actions Work. Ces fonctions restent dans les services
actuels. Elle ne constitue donc pas encore une migration fonctionnelle complète.

### Étape 2 — Compatibilité avant remplacement

1. Tests HTTP de toutes les routes et structures consommées par les cinq pages,
   y compris erreurs, priorité, double clic et déconnexion du navigateur.
2. Adaptateur vision : un seul propriétaire caméra ; expiration centralisée
   des mesures ; reconnecter framebuffer et cockpit au même état.
3. Déplacer personnalité, humeur, veille et réactions autonomes avec horloge
   injectable et tests de seuils. Conserver les pondérations et phrases.
4. Transférer capture ALSA, prétraitement, gain, sélection du périphérique et
   toutes les transitions Talk à Audio Manager ; borner les enregistrements.
5. Choisir et valider le fournisseur cloud natif ou la passerelle décrite dans
   le guide ; ajouter STT cloud puis évaluer une option locale compacte.
6. Migrer les souvenirs par import explicite, garder la sauvegarde originale ;
   rendre l'extraction semi-automatique optionnelle avec travail en file bornée.
7. Raccorder les yeux après confirmation de version firmware/calibration ;
   intégrer retour d'état, arrêt et reconnexion. Ne pas exécuter le texte IA.

### Étape 3 — Recette sur Pi et bascule réversible

- Mesurer démarrage, RSS, RAM disponible, température et latence avec caméra,
  écran et audio simultanés ; essai prolongé, coupure Internet et cloud lent.
- Tester micro/haut-parleur, USB absent/rebranché, redémarrage et arrêt propre.
- Valider chaque fonction du cockpit et les états du visage contre l'existant.
- Tester le démarrage systemd sans réseau, puis après reconnexion Internet.
- Seulement après cette recette, transférer le port :8765 au nouveau service,
  adapter Work et les dépendances des unités. Garder l'ancienne unité et sa
  configuration pour réactivation rapide.

Le rollback V0.1 consiste simplement à arrêter/désactiver `volpe-core` : le
service `volpe-brain`, la vision et le framebuffer n'ont pas été remplacés.
Ne pas lancer les scripts historiques de mise à jour pendant les essais.

## Références techniques vérifiées

- [pySerial API](https://pyserial.readthedocs.io/en/latest/pyserial_api.html) :
  délais de lecture/écriture, lecture bornée et ouverture exclusive POSIX.
- [systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) :
  utilisateur, répertoire d'état, environnement, accès et journaux du service.
