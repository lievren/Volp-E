# Intégration matérielle Brain Embedded — V1.0

## Cause du silence et choix de sortie

Le diagnostic réel confirme `dtparam=audio=on`, une carte ALSA `Headphones`,
PulseAudio 14.2 avec sortie analogique par défaut non muette, et un signal direct
entendu par l'utilisateur. Le profil de staging avait `audio_enabled=false`
et `audio_silent=true`. Aucun changement de boot HDMI/ALSA global n'est requis.
La configuration du Brain utilisera `audio_output_device=plughw:CARD=Headphones,DEV=0`,
`audio_enabled=true`, `audio_silent=false`, avec microphone et initiatives désactivés.
Cette sélection est persistante pour les sorties du Brain, indépendante de la
session PulseAudio et de l'ordre des cartes. Les autres applications conservent
leur configuration audio ; le jack est déjà leur sortie PulseAudio par défaut.

## Arduino réel

L'utilisateur a branché l'Uno sur le hub du Pi puis autorisé l'essai mécanique.
Chemin observé :
`/dev/serial/by-id/usb-Arduino__www.arduino.cc__0043_0353637333235161A2C3-if00`.
VID/PID 2341:0043, numéro 0353637333235161A2C3, 9600 bauds, compte renaud déjà dialout.
STATUS a répondu STOP. START, LOOK:CENTER/LEFT/RIGHT/CENTER, BLINK, EXPR:HAPPY
et STOP ont reçu les réponses attendues ; l'utilisateur confirme les mouvements
corrects et le canal 3 immobile. Aucun firmware ou calibrage modifié.

EyesController attend le redémarrage USB, vérifie le firmware et ne rejoue pas
les intentions dont la réponse s'est perdue. PySerial exclusive et TIOCEXCL
empêchent les ouvertures concurrentes Linux. Ne pas lancer un diagnostic série
pendant que le Brain possède le port. Le profil par défaut n'envoie pas START.
L'utilisateur a ensuite autorisé le démarrage automatique des yeux en IDLE :
le profil intégré active `eyes_start_on_boot=true`, qui envoie START une fois au
lancement du service. Un redémarrage du service peut donc faire bouger les yeux.
Une simple reconnexion ou une réponse perdue ne rejoue pas cette commande.

## Vision et ancienne architecture

L'ancien détecteur transmet à 127.0.0.1:8765/api/vision et son unité dépend de
volpe-brain.service. Pour retirer cette dépendance sans supprimer la vision,
le détecteur reçoit deux paramètres d'environnement : VOLPE_BRAIN_URL et
VOLPE_MODELS_DIR. Ses valeurs par défaut conservent l'ancien comportement.
Le nouveau Brain accepte la présence sur /api/vision et l'expose sur
/sensors/state. Il ne convertit pas cette observation en attention, identité,
initiative, commande servo ou demande d'envoi audio.
Le modèle et les bibliothèques Coral restent ceux de l'installation existante.
Le basculement de l'unité vision et la désactivation des anciennes unités
Brain/affichage nécessitent une revue avant application.

## Configuration et mise à jour

Conserver les bases, configurations, modèles et versions existants. Construire
une nouvelle livraison avec tools/package_embedded.py ; vérifier son SHA-256,
extraire vers un nouveau releases/ID, puis utiliser tools/pi_stage.py. Copier
la configuration réellement active vers un nouveau fichier avant d'ajouter
le routage jack et le port Arduino ; ne pas remplacer les données par un profil
vierge. Conserver la rotation Mouth 180°, 25 FPS et la socket Unix existante.

## Validation et retour arrière

Avant le basculement permanent : tests automatisés sur le Pi, réponse parlée
avec bouche synchronisée, commandes Brain vers les yeux, contrôle de présence
vision et mesure CPU/RAM. Préparer les unités et leurs sauvegardes, puis obtenir
l'accord avant de modifier l'autodémarrage et de redémarrer le Pi.

Les sauvegardes de cette intervention sont dans ~/volpe-integration-v1 :
core-config-before.json, core-unit-before.service, mouth-unit-before.service,
services-before.txt et les relevés audio/essais. Les fichiers de configuration
et les journaux restent privés ; aucun secret n'est exporté dans l'archive.
Pour revenir aux nouveaux services précédents, arrêter les deux nouvelles unités,
restaurer leurs fichiers sauvegardés, faire daemon-reload puis les relancer.
Pour revenir à l'ancienne architecture, arrêter les nouveaux afficheur/Brain,
restaurer l'unité vision sans son nouveau drop-in et relancer les anciens services.
Ne jamais démarrer les deux afficheurs simultanément.

Après reboot : contrôler les unités et /health, bouche à 180°, jack avec une
courte réponse parlée, port stable et yeux démarrés en IDLE selon l'accord donné.
Un essai continu de quatre heures reste distinct des simulations de plusieurs
heures ; vérifier RAM/swap/température et journaux sans réenregistrer les dialogues.

## État de la livraison intégrée

Livraison exécutée : `d8208aeebb7caa9908e5` ; SHA-256 de l'archive :
`19f602a49b8f4a25a19576c23acd89e256174fe9835c2fbff97f39543fb302e3`.
Configuration :
`/home/volpe/volpe-embedded/config/pi-core-integrated-d8208aeebb7caa9908e5.json`.
Le Brain et Mouth utilisent cette livraison et la base SQLite antérieure.
La configuration active aussi `eyes_start_on_boot=true`, sur accord utilisateur.

Le défaut de transmission audio Linux a été reproduit avec un lecteur retardé,
puis corrigé. Suite réelle Pi : **244 tests, 243 réussites, 1 ignoré** (VAD natif).
Suite Windows : 244 tests, 242 réussites, 2 ignorés (Unix et exclusivité Linux).
Les sept tests du générateur de déploiement, dont la nouvelle unité vision,
ont ensuite réussi localement.

Le Brain a joué deux réponses, courte et longue, avec `audio=spoken`, et transmis
un clignement réel. La lecture directe jack avait auparavant été confirmée
oralement par l'utilisateur. La confirmation humaine de ces dernières réponses
et de leur animation Mouth reste distincte des codes retour logiciels.
Un second accès brut au port Arduino a été refusé avec EBUSY : le Brain seul
possède la liaison. L'Uno a démarré en IDLE au lancement du Brain.

La vision utilise désormais une unité séparée `volpe-embedded-vision.service`,
sans dépendance à l'ancien Brain. Le modèle Coral et la caméra existants sont
réutilisés. Une présence fraîche (false lors du relevé) est transmise au Brain ;
les observations périmées restent null. L'ancien fichier d'unité vision n'est
pas remplacé. Le complément essayé temporairement a été retiré et conservé dans
le dossier d'audit. Une unité distincte évite le cumul des anciennes dépendances,
que les compléments systemd ne peuvent pas retirer :
[documentation systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit).

Les trois nouveaux services sont actifs en lancement manuel et encore disabled.
L'ancien Brain demeure actif jusqu'à l'accord de basculement ; les anciens
services vision/affichage sont arrêtés et leurs activations conservées à ce stade.
L'accord demandé porte sur l'activation des nouvelles unités, la désactivation
des anciennes et un reboot de vérification, sans changement réseau/HDMI/firmware.
Retour arrière préparé : `~/volpe-integration-v1/rollback-integration-v1.sh`.

## Mesures avant basculement et validations en attente

Les trois nouveaux services sont actifs, avec NRestarts=0. Le rendu mesure
24,92 FPS pendant environ sept minutes (un retard compté sur plus de 10 000 images),
CPU moyen environ 23,1 % d'un cœur. Le relevé des trois services pendant 60 s
laisse au minimum 194 736 Kio, soit 190,17 Mio, disponibles pour Linux.
La RSS observée est influencée par les pages déjà échangées après les installations
et tests ; elle ne doit pas être présentée comme un nouveau budget mémoire garanti.
Le swap est très occupé ; ne pas le désactiver pour cette migration. Refaire le
relevé après reboot et sur une durée longue avant toute conclusion de stabilité.

Une sauvegarde SQLite cohérente via l'API backup est préparée sur le Pi dans
`~/volpe-integration-v1/memory-before-cutover.sqlite3`, sans export du contenu
vers le dépôt. Le retour arrière ne remplace pas automatiquement la mémoire,
afin de préserver les informations ajoutées entre-temps.

À ce stade, deux confirmations utilisateur sont attendues : observation de la
voix/bouche/clignement intégrés, puis autorisation du basculement permanent et
du reboot. Aucun reboot ni activation automatique n'a été effectué sans accord.
Le test prolongé et un débranchement/rebranchement USB réel restent à réaliser ;
les pertes et reprises série sont couvertes par les tests automatisés.

## Correctif après validation prolongée du nouveau démarrage

Le reboot autorisé a effectivement eu lieu (identifiant de boot changé).
Après plusieurs heures, le Pi est devenu lent : le processus Brain atteignait
environ 240 Mio de RSS, avec presque tout le swap utilisé. L'affichage et la
vision n'étaient pas la source de cette accumulation.
Le serveur HTTP de Python 3.9.2 conserve les objets des threads non daemon
terminés jusqu'à sa fermeture. Les observations de vision, répétées plusieurs
fois par seconde, révélaient cette rétention que les essais courts ne montraient
pas. Source primaire :
[CPython 3.9.2, ThreadingMixIn](https://github.com/python/cpython/blob/v3.9.2/Lib/socketserver.py#L582).

Le serveur réutilise maintenant un maximum de quatre workers, avec le même
contrôle d'admission borné et un arrêt attendant les requêtes en cours.
Aucune nouvelle dépendance ou nouveau service n'est ajouté. Le test de l'API
transmet 300 observations consécutives et vérifie la borne des workers et
l'absence d'accumulation de threads retenus.
Le correctif doit être validé sur le Pi avant de considérer le démarrage autonome
comme terminé. L'autorisation de basculement et de reboot a été reçue ; elle
remplace l'état « en attente d'accord » des notes précédentes.

## Livraison du correctif HTTP

Le correctif a été extrait et vérifié dans
`/home/volpe/volpe-embedded/releases/7993e27a998d3e6b0b5f`.
SHA-256 : `d4fe20e0d3128d8905b25ec0c0e71c38282f916c6bde0d5b02710cad4b1091db`.
Seul le WorkingDirectory du service Brain est basculé sur ce code. Le service
réutilise le Python et les dépendances de la livraison d8208aeebb7caa9908e5,
qui doit donc être conservée. Aucun pip, apt ou modèle supplémentaire installé.
Mouth et vision gardent leurs versions déjà validées. Les 17 tests Brain/API,
dont le flux de 300 observations et la borne des workers, ont réussi sur le Pi.
La suite complète et le test synthétique de 100 000 observations sont lancés.

La saturation avait momentanément bloqué SSH. Une intervention électrique a été
demandée puis retirée : l'arrêt du processus Brain et la suspension temporaire
de la vision ont finalement libéré environ 244 Mio ; la récupération et le
transfert ont pu se faire à distance. Ne pas effectuer de coupure forcée pour
cette récupération désormais terminée.

## Validation du correctif sur le Pi

La livraison 7993e27a998d3e6b0b5f a réussi **245 tests : 244 réussites,
1 ignoré (VAD natif optionnel)**, en 149,900 s. L'intégrité SQLite est `ok`.
Sur un relevé de 180 s avec vision et affichage réels, la RSS du Brain est restée
à 10 684 Kio et ses threads au maximum à quatre ; environ 10 600 Kio supplémentaires
étaient encore échangés depuis l'épisode précédent. Ne pas présenter la seule RSS
comme le budget mémoire complet. Le minimum système disponible était 158 192 Kio.
Les anciennes unités sont disabled, et les trois nouvelles unités enabled.

Pour les commandes de maintenance de cette livraison, réutiliser l'interpréteur
existant explicitement :

```sh
cd /home/volpe/volpe-embedded/releases/7993e27a998d3e6b0b5f
PY=/home/volpe/volpe-embedded/releases/d8208aeebb7caa9908e5/.venv/bin/python
CFG=/home/volpe/volpe-embedded/config/pi-core-integrated-d8208aeebb7caa9908e5.json
curl -fsS http://127.0.0.1:8766/health
"$PY" -m volpe.eyes_diagnostic --list
```

Le diagnostic série interactif nécessite d'arrêter d'abord le Brain pour libérer
le port ; sa relance réactive les yeux en IDLE selon le choix utilisateur.

## Résultat du test de charge HTTP

Test effectué réellement sur le Pi : 100 000 observations synthétiques après
1 000 requêtes d'échauffement, en 717,26 s. Le test utilisait une fausse API
privée ; aucun événement n'était envoyé au vrai robot. Résultat : `ok=true`,
trois workers utilisés, zéro thread de requête retenu, croissance RSS de seulement
260 Kio (21 364 → 21 624 Kio). Ce volume de requêtes ne doit pas être présenté
comme plusieurs heures de fonctionnement réel.
Pendant l'essai, les services matériels réels restaient actifs ; la température
observée était 54,8 °C, sans limitation thermique active (historique 0x80000).
Un second reboot logiciel est préparé pour valider le correctif au démarrage.

## Résultat final après redémarrage corrigé

L'utilisateur a autorisé le nouveau démarrage et le reboot. Le second identifiant
de boot est différent de celui du premier reboot : le redémarrage corrigé est
confirmé. Lors du contrôle distant, l'uptime était de 2 h 48 et la charge moyenne
environ 0,93 / 0,80 / 0,81. Les trois services étaient `active/running`, `enabled`,
avec `NRestarts=0` :

| Service | Code exécuté |
| --- | --- |
| volpe-embedded-core | 7993e27a998d3e6b0b5f, environnement Python partagé avec d8208aeebb7caa9908e5 |
| volpe-embedded-mouth | d8208aeebb7caa9908e5, rotation 180° |
| volpe-embedded-vision | d8208aeebb7caa9908e5, modèle Coral historique |

Les anciens volpe-brain, volpe-face-fb et volpe-vision sont `inactive` et `disabled`.
Leurs fichiers et données sont conservés. Les unités systemd des nouveaux services
ont été vérifiées sans erreur avant ce reboot.

`/health` confirme le Brain en IDLE hors ligne, les yeux connectés, la liaison
Mouth établie et la sortie audio activée. Le microphone et les initiatives sont
toujours désactivés. Une réponse française a été jouée **après reboot** avec
`audio=spoken`. La vision transmet une observation fraîche. Le chemin stable USB
de l'Uno est présent. Aucun flash ni changement de calibration effectué.

Le relevé système après reboot indique environ 172 Mio disponibles, 54 Mio de
swap utilisés, température 55,3 °C et indicateur thermique/sous-tension `0x0`.
Ce relevé complète le test synthétique et ne constitue pas une garantie de
stabilité illimitée. La validation visuelle/auditive humaine des tout derniers
essais reste distincte des contrôles logiciels ; les mouvements mécaniques et
le premier signal jack avaient été confirmés par l'utilisateur.

Le basculement automatique et son test réel sont donc effectués. Le PC Brain
n'est nécessaire à aucun de ces services. La conversation cloud et l'écoute
permanente restent hors de ce profil, comme prévu. Aucun nouveau paquet requis
pour le correctif HTTP : il utilise concurrent.futures de la bibliothèque standard.

### Dernier relevé de fonctionnement prolongé

Le journal Mouth affiche ensuite 12 664,765 s de fonctionnement depuis le reboot
(plus de 3 h 30), 315 637 images, 24,92 FPS, un retard compté et CPU moyen 22,66 %
d'un cœur. Le Brain conserve quatre threads : RSS 13 648 Kio et swap 6 972 Kio,
soit environ 20,14 Mio combinés. Le PCM analogique est non muet à 96 %.
Un résumé final est aussi enregistré sur le Pi dans
`~/volpe-integration-v1/FINAL_STATUS.md` ; aucune coupure forcée n'est nécessaire.
