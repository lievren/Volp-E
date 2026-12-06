# Interactions V1.1 — préparation et état de validation

**Mise à jour :** le redémarrage, le flashage autorisé V0.5 et les essais réels ont
depuis été réalisés. Lire le [rapport matériel actuel](INTERACTIONS_V11_HARDWARE_REPORT.md).
Le présent document conserve l'état de préparation avant cette reprise.

Date : 24 novembre 2026. **Activation matérielle non terminée.** La connexion SSH
à `volpe.local` a été perdue pendant les préparatifs, puis le nom n'était plus
résolu depuis le PC. La cause n'est pas établie. Ne pas déduire un arrêt du robot
ni un problème de mémoire de cette seule coupure.

Lors de la reprise, l'utilisateur confirme que la bouche est encore animée.
Le routeur domestique résout `volpe.home` en une adresse IPv4 et une adresse IPv6.
Les tentatives SSH vers ces deux adresses expirent avant réception de la bannière
du serveur, y compris avec un délai de 30 s. L'adresse n'est donc plus l'obstacle
principal ; la cause du blocage SSH reste inconnue. Aucun changement réseau ou
redémarrage forcé n'a été effectué. Une récupération locale par clavier est
proposée avant toute coupure d'alimentation. Les recherches SSH de diagnostic
sur le PC ont été arrêtées et ne restent pas ouvertes.

## Diagnostic réellement effectué

Au début de l'intervention, Brain, vision et MouthEngine étaient actifs, sans
redémarrage automatique signalé. L'API indiquait la bouche connectée et les yeux
connectés. Le port by-id de l'Uno était présent. Le profil de firmware déployé
restait V0.4, avec vérification de bannière au démarrage dans EyesController.
Aucune seconde connexion au port série n'a été ouverte pour ce diagnostic.

Le microphone était désactivé et aucune transcription n'était configurée.
Il ne pouvait donc pas déclencher LISTENING ni une conversation réelle. Le motif
IDLE existant est un sourire léger : sa présence au repos n'est pas en soi une
panne IPC. Le Brain produisait des réponses locales très rapides, dont l'état
THINKING peut être trop bref pour être perçu. L'affichage du cycle complet sur
le vrai écran reste à observer ; aucune cause graphique n'a été supposée.

L'unique service bouche utilise toujours le framebuffer et sa configuration
existante, avec rotation 180°. Aucun service concurrent n'a été ajouté ou activé.

## Modifications Python préparées, pas encore déployées

- Brain : publication directe des changements THINKING / RESPONDING / IDLE,
  en complément du fournisseur d'état périodique existant. Retour à l'état normal
  également en cas d'exception ou d'interruption.
- MouthEngine : retour d'état sur **le même socket Unix** après le dessin de
  chaque changement de forme et à 5 Hz pour l'ouverture. Réponses non bloquantes,
  tampon borné, aucun second moteur ou serveur réseau. Le retour confirme le
  calcul et la présentation d'une frame, pas la visibilité physique de l'écran.
- API locale `GET /mouth/state` : état demandé, dernier état rendu, ouverture,
  fraîcheur et historique borné des 32 derniers changements. Aucun texte ni PCM.
- API locale `GET /eyes/state` : connexion, profil, validation de bannière et mode
  déjà connus par le propriétaire du port. Ce GET n'ouvre pas un second port.
- Audio : lecture des niveaux PCM toutes les 20 ms au lieu de 100 ms lorsque
  disponibles. La bouche se ferme sur les zéros et les niveaux expirés. Les
  expressions temporaires conservent leur durée limitée existante.
- Nouveau paramètre central `local_tts_amplitude`, défaut 70, limité à 1..100.
  Il ne permet pas le domaine d'amplification 100..200 d'espeak. Son augmentation
  reste soumise aux essais acoustiques et à l'inspection des crêtes PCM.
- `tools/pi_interaction_check.py` observe l'instance existante, peut demander
  une réponse locale et un essai temporaire VAD explicites. Ce dernier refuse
  tout transcripteur/cloud configuré et désactive le microphone dans finally.

Exemples, après installation de la release validée, dans son répertoire :

```sh
python tools/pi_interaction_check.py --seconds 10
python tools/pi_interaction_check.py --seconds 12 --chat
# Seulement après confirmation d'un essai temporaire local :
python tools/pi_interaction_check.py --seconds 25 --microphone-seconds 20
```

L'utilisateur a autorisé ce dernier essai temporaire local. **Il n'a pas encore
été exécuté** : la connexion s'est coupée avant. Cela n'autorise pas l'écoute
permanente, la transcription cloud ou les initiatives spontanées.

## Firmware candidat V0.5, jamais téléversé

Source distincte : `firmware/volpe_eyes_v05/volpe_eyes_v05.ino`.
Lire son [guide de mise en service](../firmware/volpe_eyes_v05/README.md) et le
[contrat du protocole](GAZE_PROTOCOL_PROPOSAL.md).

Le candidat implémente GAZE_X_V1 : CAPS, MODE:TRACKING, GAZE:X:0..1000, axe
horizontal indépendant des transitions des paupières, clignements naturels,
limites de vitesse/accélération et bail de 1000 ms. Un GAZE identique renouvelle
le bail sans recommencer le mouvement. Les commandes invalides ne modifient pas
le mode. STOP désactive uniquement les sorties actives et nécessite START
explicite pour reprendre.

Les tableaux et conversions de calibration V0.4 sont conservés : axe horizontal
1300 / 1680 / 2200 µs, à l'intérieur des limites mécaniques 1200..2320. Les sorties
actives restent exclusivement 0, 1, 2, 4, 5. Le canal 3 n'est jamais adressé.

Compilation réelle pour **Arduino Uno, arduino:avr@1.8.6**, sur le PC :

| Élément | Résultat |
| --- | --- |
| Arduino CLI | 1.6.0 |
| Adafruit PWM Servo Driver | 3.0.3 |
| Adafruit BusIO | 1.17.4 |
| Programme V0.5 | 14 144 octets / 32 256 (43 %) |
| RAM statique V0.5 | 810 octets / 2 048 (39 %) |
| Programme V0.4 de retour arrière | 12 178 octets |
| RAM statique V0.4 | 757 octets |

La RAM statique ne mesure pas le maximum pile + tas en fonctionnement. Les
avertissements observés avec `--warnings all` concernent les paramètres inutilisés
du cœur Arduino `new.cpp` ; aucun changement de ce cœur n'a été effectué.

Empreintes SHA256 :

- Source V0.4 originale inchangée :
  `5D4A5C673CE646BD32ED2D948E3B5B6F777F6AF4E61D4277BEE5267CFC8F3EF9`.
- Source V0.5 :
  `ED6025BB0D3399CB8DBF998BD0F0DDFA60D5238ECDE62B9C0ACD89142DB3593F`.
- Binaire HEX V0.5 :
  `B2F4370B662EA2B7441E0E06926F0FB7430EB56B43606A11F1375CB9FFF1296E`.
- Binaire HEX V0.4 compilé pour retour arrière :
  `37235EA1DBCA0A42A20BF15370AF61F7A2DC562E5413D4A9A45041CB64E1F63D`.

Les binaires, outils et journaux se trouvent dans `var/deployment/` (ignoré par
Git). Le binaire V0.4 est reconstruit depuis la source conservée, pas lu depuis
la flash de l'Uno ; son identité avec le binaire actuellement installé n'est pas
présumée. Aucun outil n'a été lancé en mode upload, burn-bootloader ou effacement.

## Audio : mesures et réglages en attente

La sortie analogique est `Headphones`, carte ALSA 2 lors de l'audit, périphérique 0.
Le Brain utilise le nom stable `plughw:CARD=Headphones,DEV=0`, pas le numéro 2.
Le microphone USB C-Media apparaît sur la carte `Device`.

ALSA PCM : actif, non muet, **96 %, −0,24 dB**, plage matérielle −102,39 à +4 dB.
Ainsi 100 % introduirait +4 dB, sans démontrer un volume acoustique utilisable.
PulseAudio 14.2 est présent, avec le sink analogique sélectionné ; son volume
était 85 %, −4,24 dB, non muet. Le Brain utilise directement ALSA et ne suit donc
pas nécessairement le volume de ce sink PulseAudio. L'unité utilisateur PipeWire
était aussi signalée active ; son rôle exact reste à vérifier, sans arrêt arbitraire.

**Aucun volume n'a été modifié, aucun nouveau son d'essai n'a été joué et aucune
persistance audio n'a été changée pendant cette intervention.**

Suite prévue : sauvegarder l'état ALSA, analyser les crêtes et l'écrêtage d'un
court PCM TTS généré localement, commencer à faible niveau puis demander accord
pour les niveaux élevés. Tester séparément gain ALSA, amplitude espeak et réglage
physique du haut-parleur. Une absence de saturation numérique ne prouve pas
l'absence de distorsion acoustique. Persister uniquement le réglage validé.

## Tests exécutés

- PC : **278 tests, 275 réussis, 3 ignorés**, 25,895 s ; puis les 3 tests
  d'interaction repassés après le dernier ajustement de fraîcheur à la reconnexion.
  Les trois tests ignorés nécessitent Linux (socket Unix et exclusivité série)
  ou g++ pour le banc firmware hôte.
- Pi, avant la coupure : 3 tests V1.1 d'états/retour rendu/fermeture sur silence
  réussis, 3,164 s, avec moteurs graphiques et périphériques simulés.
- Pi : compilation et exécution du banc C++ du **vrai source V0.5** avec PWM
  inertes, réussies en 7,859 s. Vérification des limites, du blink pendant le
  mouvement, du renouvellement du bail, des erreurs et du STOP sans canal 3.
- Les derniers raffinements du retour d'état ont ensuite été vérifiés sur PC ;
  ils doivent encore être rejoués sous Linux.
- La suite Pi complète a été lancée dans le dossier candidat, mais son résultat
  final n'a pas pu être récupéré après la coupure : **résultat non validé**.
- Deux compilations AVR réussies sur PC : candidat V0.5 et retour arrière V0.4.

Les anciens résultats Gaze V0.1 sont documentés dans [GAZE_REPORT_V01.md](GAZE_REPORT_V01.md).
Ils ne sont pas présentés comme de nouvelles mesures V1.1. Aucune nouvelle mesure
CPU/RAM/FPS de la version modifiée ni de latence mécanique n'est disponible.

## Dépendances et état du déploiement

Aucune nouvelle bibliothèque de rendu, vision ou IA. La dépendance VAD
`webrtcvad-wheels==2.0.14` était déjà prévue dans `requirements-audio.txt` : sa wheel
CPython 3.9 ARM64 de 86 ko a été téléchargée et installée dans
`/home/volpe/volpe-v11-audit/vad-deps`, **hors de l'environnement des services**.
Ce dossier ne rend pas l'écoute active. La version est conservée pour Python 3.9 ;
la publication plus récente exige Python 3.10 ([informations du paquet](https://pypi.org/project/webrtcvad-wheels/)).

Des outils Arduino ont été préparés dans les dossiers d'audit (puis sur PC lorsque
SSH a cessé de répondre), sans installation globale. Ils ne font pas partie du
fonctionnement permanent du Brain. Installation isolée suivant la
[documentation Arduino CLI](https://arduino.github.io/arduino-cli/1.3/installation/).
L'état des éventuels téléchargements/outils encore en cours sur le Pi devra être
contrôlé à la reconnexion avant de poursuivre ; ne pas les laisser consommer des
ressources pendant les mesures du robot.

Le dossier candidat transféré sous `/home/volpe/volpe-v11-audit/candidate` sert
uniquement aux tests. Il a reçu une mise à jour de fichier après extraction : il
ne doit pas être promu comme une release immuable vérifiée. Déployer une archive
finale neuve avec son manifeste. **Les unités actives n'ont pas été remplacées**,
la bouche n'a pas été relancée et les autorisations Gaze restent désactivées.

## Reprise et validations encore nécessaires

1. Retrouver l'adresse réelle du Pi ; vérifier uptime, mémoire, journaux noyau
   et alimentation pour comprendre la coupure, sans supposer sa cause.
2. Vérifier et arrêter si nécessaire uniquement les préparatifs Arduino d'audit,
   préserver les services et données. Rejouer les tests Linux de la release finale.
3. Sauvegarder les unités Brain/bouche et la configuration réelle ; installer la
   nouvelle release, réutiliser l'environnement existant et conserver rotation,
   socket, mémoire SQLite et port série. Garder micro et initiatives désactivés.
4. Relancer successivement l'unique bouche puis le Brain, vérifier reconnexion
   et `renderer_fresh` via `/mouth/state`. Préparer la restauration des anciennes
   unités avant cette opération. Aucun service supplémentaire n'est nécessaire.
5. Réaliser l'essai VAD temporaire autorisé, confirmer LISTENING sur l'écran,
   puis désactiver le microphone. Aucune transcription externe pendant cet essai.
6. Réaliser plusieurs cycles et interruptions de réponse vocale ; vérifier fermeture
   pendant les silences et retour IDLE, ainsi que le TTS indisponible/hors ligne.
7. Régler le volume avec appréciation acoustique et accord pour les essais forts.
8. Demander accord pour le **binaire précis** V0.5 avant flashage. Préparer une
   configuration sans START automatique pour le premier redémarrage en STOP.
9. Après confirmation mécanique, tester centre puis 450/550 (amplitude réduite),
   STOP, perte USB, sens horizontal et clignements. Activer le vrai suivi seulement
   après validation. Ne jamais activer le canal 3.
10. Mesurer ressources, FPS et stabilité sur le matériel, puis valider séparément
    tout changement d'autodémarrage. L'écoute permanente reste une décision distincte.
