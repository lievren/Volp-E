# Volp-E V1.1 — validation matérielle du 24 novembre 2026

## État actuel

**Suivi horizontal réel activé et sens confirmé par l'utilisateur.** Firmware
Eyes V0.5 flashé après accord, avec relecture des 14 144 octets réussie. Les yeux
redémarrent automatiquement selon la préférence existante et passent en suivi
lorsqu'une cible est confirmée. Les intentions de suivi restent volontairement
limitées à 450..550/1000 pour cette première mise en service ; les calibrations
ne sont pas changées. En IDLE, l'autonomie historique de l'Arduino continue.

La bouche réagit réellement à LISTENING, THINKING, SPEAKING puis IDLE, sur
l'unique écran/framebuffer, rotation **180° conservée**. Le microphone est
actuellement **désactivé**, ainsi que les initiatives spontanées.

Le son sort par le jack, avec PCM analogique à **0 dB, non muet**, TTS local à
100. L'utilisateur confirme une voix claire mais encore trop faible. Sa petite
enceinte ancienne, de puissance inconnue, est alimentée par USB et sa molette
est déjà au maximum. **Le volume acoustique souhaité n'est donc pas atteint.**

Le cloud est désormais **activé après autorisation** : une clé a été saisie
localement dans un fichier privé, son accès au modèle vérifié, puis un premier
appel texte réel validé. Aucun audio n'a encore été envoyé. L'écoute permanente
reste désactivée. Voir [les sessions vocales bornées](CLOUD_VOICE_SESSIONS.md).

## Déploiement préservé

- Brain : `/home/volpe/volpe-embedded/releases/459606bbfa31579d960e`.
- MouthEngine : release `c87e3d58705c9ec26eff`, même environnement Python existant.
- Vision : pipeline existant, une seule inférence Coral par frame ; aucun second
  modèle, processus de vision, navigateur ou service d'affichage ajouté.
- Configuration active :
  `/home/volpe/volpe-embedded/config/pi-core-v11-tracking-reduced.json`.
- VAD optionnel isolé sous `optional/audio-vad-2.0.14` ; aucune compilation lourde
  nécessaire au fonctionnement du robot.
- Mémoire SQLite conservée ; `PRAGMA quick_check` en lecture seule : **ok**.
- Les unités et configurations antérieures sont sauvegardées. Aucun réglage
  réseau, OS, HDMI, calibration ou câblage PCA9685 modifié.

Après le blocage précédent, l'utilisateur a autorisé et réalisé une remise sous
tension. SSH a repris sur l'adresse fournie par le routeur, sous contrôle de la
clé hôte connue. La cause du blocage n'est pas établie ; les premiers journaux
n'ont pas fourni de preuve d'OOM ou d'erreur d'alimentation. La compilation a
ensuite été faite sur le PC, pas dans les ressources permanentes du Pi.

## Arduino et suivi réel

La V0.4 originale est conservée. La V0.5 ajoute CAPS, MODE:TRACKING et GAZE:X:n,
un axe horizontal indépendant des paupières, une vitesse/accélération limitée,
et un bail d'une seconde. Des consignes identiques maintiennent le bail sans
recommencer l'interpolation. STOP annule les intentions jusqu'à START explicite.

Les canaux actifs restent **0, 1, 2, 4, 5** ; le canal 3 n'est adressé ni au
démarrage, ni en blink, ni dans STOP. Les limites horizontales de fonctionnement
restent 1300 / 1680 / 2200 µs, à l'intérieur des limites mécaniques 1200..2320.
RAM statique compilée : 810/2048 octets ; programme : 14 144/32 256 octets.

Contrôles matériels : bannière V0.5 vérifiée, STATUS:STOP et CAPS confirmés avant
mouvement. Petit essai centre, 450, 550, blink puis STOP : réponses reçues et
confirmation visuelle utilisateur, mécanisme vertical immobile.

| Essai réel | Résultat |
| --- | --- |
| Premier suivi, environ 60 s | 118 échantillons, 128 messages de protocole de suivi |
| Position caméra de la cible | 0,098..0,893 |
| Consigne horizontale observée | 0,461..0,539 |
| Capture vers consigne traitée, moyenne / maximum | 150,7 / 252,8 ms |
| Second suivi, 30 s | 85 messages de protocole, consignes 0,461..0,528 |
| Sens de suivi | Confirmé correct par l'utilisateur au second essai |
| Arrêts de fin d'essai | OK:STOP, mode STOP confirmé |

Les messages comptés incluent négociation et modes : ce n'est pas un nombre de
mouvements physiques distincts. La latence ne mesure pas le mouvement du servo.
Le retour IDLE après perte de cible et la reprise de suivi ont été observés.
Le pipeline Coral indiquait environ 6,23 frames/s ; aucune deuxième inférence.

Le premier démarrage du suivi comptait 49 refus locaux avant START. La version
finale attend désormais explicitement un contrôleur connecté et démarré, sans
ouvrir/resetter l'USB ni compter cette attente comme une erreur de transport.
Au relevé final : **960 messages physiques de suivi, zéro erreur de sortie**,
suivi réel actif, ressources suffisantes. Le compteur est propre à ce processus.

Réglages de mise en service : `horizontal_range_fraction=0.1`, commande 5 Hz,
vitesse normalisée maximale 0,12/s, zone morte 0,004, delta d'émission 0,002.
Ce sont des limites d'intention du Pi, pas une nouvelle calibration Arduino.
Le bouton logiciel de désactivation reprend IDLE ; le STOP réel reste prioritaire.
Après une déconnexion série, aucun START n'est rejoué implicitement.

## Bouche, microphone et interruption

L'essai microphone USB de 30 s a utilisé le vrai VAD WebRTC local, sans
transcripteur ni stockage audio : parole détectée, nombreux allers-retours
LISTENING/IDLE acquittés par le renderer. L'utilisateur confirme une réaction
visuelle immédiate. À la fin : zéro worker d'écoute actif, aucun PCM conservé.

La voix locale réelle a confirmé plusieurs cycles THINKING → SPEAKING → IDLE.
L'ouverture est calculée sur le PCM, et non par une animation aléatoire. Le
retour d'état provient du moteur après présentation de la frame ; la validation
visuelle utilisateur complète ce contrôle logiciel. Les tests unitaires vérifient
aussi fermeture sur zéros, niveaux périmés, expiration des émotions et reconnexion.

Interruption réelle pendant SPEAKING : priorité du regard INTERACTION observée,
réponse API d'interruption reçue, tour annulé avec HTTP 409 attendu, bouche IDLE
et ouverture 0,036 au premier relevé de fermeture, puis reprise TRACKING.
Le microphone était désactivé pendant la réponse : aucun renvoi de la propre voix.

## Audio et limite restante

Sortie nommée `plughw:CARD=Headphones,DEV=0`, indépendante des numéros ALSA.
PulseAudio a été aligné sur son volume de base, puis le mixer matériel à 0 dB.
L'état ALSA a été sauvegardé avec `alsactl store`. Le réglage est préparé pour
persister, mais **n'a pas encore été revérifié après un nouveau redémarrage**.
Le gain matériel supplémentaire +4 dB n'a pas été utilisé.

Mesure d'une phrase TTS fixe, 68 396 échantillons mono 22 050 Hz :

| Amplitude espeak | Crête PCM absolue | Échantillons écrêtés |
| --- | --- | --- |
| 70 | 12 807 | 0 |
| 85 | 15 523 | 0 |
| 100 | 18 499 | 0 |

Ces chiffres concernent la phrase de diagnostic, pas toutes les paroles futures.
L'utilisateur a entendu l'essai initial à −12 dB, puis autorisé les essais à
−6 et 0 dB avec amplitude 100. Le plus fort reste clair mais insuffisant. Il
faut encore distinguer une limite de l'enceinte, de son alimentation et du
niveau analogique attendu ; l'absence de distorsion numérique ne mesure pas
la puissance acoustique. Aucun gain excessif n'a été ajouté pour la masquer.

## Ressources réelles

Fenêtre finale de 60,01 s, 31 échantillons, après activation du suivi :

| Processus | Pic RSS échantillonné | Pic CPU (% d'un cœur) |
| --- | --- | --- |
| Brain | 24 648 Kio | 5,95 % |
| MouthEngine | 43 780 Kio | 25,83 % |
| Vision existante | 15 776 Kio | 59,60 % |

Mémoire disponible minimale : **185 668 Kio, environ 181 Mio**. Le système utilise
déjà du swap ; la vision avait environ 104 Mio résidents au début du démarrage.
La petite RSS relevée ensuite reflète des pages froides et n'est pas son budget
mémoire total. MouthEngine reste mesuré autour de **24,9 FPS**, cible 25 FPS.
Ces essais courts ne valident pas encore une journée complète de fonctionnement.

## Tests et retour arrière

- PC, suite principale finale : **280 tests, 277 réussis, 3 ignorés**, 25,063 s.
- Pi : 31 tests Gaze/API, 8 tests IPC/Core bouche, 3 tests d'interaction et
  banc C++ du firmware réussis ; 2 tests supplémentaires de saisie de clé réussis.
- La suite complète bouche sur Pi a été arrêtée par son garde-temps de 90 s ;
  elle n'est pas déclarée entièrement passée. Ses tests IPC/Core ont été rejoués
  séparément avec succès. Les simulations accélérées ne remplacent pas un soak matériel.
- Flashage, protocole réel, mouvements réduits, suivi, microphone, TTS et
  interruption sont des essais matériels ; les tests unitaires utilisent des faux.

Audit et preuves : `/home/volpe/volpe-v11-audit/`. Le script
`rollback-python-v11.sh` a été remplacé par un retour Python **compatible V0.5**,
avec suivi et START automatique désactivés. Il ne flashe rien et conserve la
bouche. L'ancien script pré-flash est marqué DO-NOT-RUN : restaurer un profil
V0.4 face au firmware V0.5 ne serait pas un retour complet valide.

Le binaire V0.4 de retour arrière est conservé, SHA256
`37235ea1dbca0a42a20bf15370af61f7a2dc562e5413d4a9a45041cb64e1f63d`.
Tout nouveau téléversement doit être autorisé séparément.

## Cloud préparé puis activé après autorisation

Le profil `pi-core-v11-cloud-prepared.json`, conservant son nom de préparation,
est maintenant utilisé par le service actif. Il réutilise AIProvider : Responses pour
le texte, fichiers audio utiles pour la transcription, TTS local au départ.
Les modèles existants `gpt-6-luna` et `gpt-transcribe` ont été revérifiés dans la
[documentation texte](https://developers.openai.com/api/docs/models/gpt-6-luna)
et [transcription](https://developers.openai.com/api/docs/guides/speech-to-text).
L'accès du compte au modèle texte a été vérifié par une requête de métadonnées,
puis par une réponse française réellement distante (`source=cloud`, intention
HAPPY), en 4,506 s. Réservation locale estimée : 0,0013772 USD, pas une facture.

Limites locales préparées : réservations 0,10 USD/jour, 1 USD/mois, 0,01 USD par
tentative, 5 requêtes/min, 40/jour et 60 s d'audio/jour. Ces plafonds locaux ne
sont pas un plafond de facturation OpenAI ; ils utilisent les estimations
prudentes existantes. Des limites côté projet API sont également à configurer.

Le helper `tools/pi_openai_key.py` utilise une saisie masquée, un fichier privé
0600 hors dépôt, publication atomique et remplacement uniquement explicite.
Il ne fait aucun appel réseau et n'active aucun service. Sur le Pi il est disponible
sous `/home/volpe/volpe-v11-audit/key-test/tools/pi_openai_key.py`.

La clé et le premier appel texte sont validés. Le premier essai vocal cloud
autorisé a déclenché sur les bruits des moteurs : aucune conversation vocale
complète n'est validée. Les réservations locales cumulées sont de 0,002153867 USD
pour six requêtes comptabilisées ; elles n'ont pas été remises à zéro.

Le correctif d'écoute prépare une pose LISTENING avant ouverture du microphone,
suspend temporairement les animations autonomes et attend une durée minimale de
parole avant d'afficher LISTENING. Le retour au comportement normal passe par
l'arbitrage existant ; STOP reste prioritaire, sans modification du firmware.

Le premier contrôle local n'a relevé aucun faux déclenchement pendant le silence,
mais la phrase annoncée à 40–50 cm n'a pas été détectée. Un contrôle indépendant
à environ 20 cm a confirmé un signal sans écrêtage et un VAD positif. La session
Brain locale suivante (45 secondes, signal de parole donné après ouverture
effective) a détecté sept prises de parole, avec transitions IDLE/LISTENING et
yeux en mode INTERACTION pendant toute la capture observée. En sortie : microphone
coupé, zéro worker d'écoute, zéro octet audio tamponné, profil cloud restauré,
réservations inchangées. Preuves : `input-signal-check.json` et
`local-near-voice-check.json` dans le répertoire d'audit du Pi.

Code déployé pour ce contrôle : `ab1de8f4de5f92d1ba53`. Suite PC avant le dernier
ajustement d'équilibrage des sessions : 290 tests, 286 réussis, 4 ignorés ; les
cinq tests de session ont ensuite réussi. Sur le Pi : 34 tests ciblés réussis.
Le contrôle suivant à 40–50 cm (45 secondes, même profil local sans transcription)
a détecté cinq prises de parole et cinq cycles LISTENING/IDLE. Le microphone
s'est coupé automatiquement, avec zéro worker, zéro octet tamponné et retour au
profil cloud sans dépense supplémentaire. Preuve : `local-distance-voice-check.json`.
La robustesse générale aux bruits et le parcours vocal cloud complet restent à
valider ; aucun seuil VAD n'a été abaissé à l'aveugle.

### Nouvel essai cloud après correction acoustique

Après autorisation distincte, une session de 30 secondes a confirmé trois appels
de transcription HTTP 200 (un résultat vide) et deux réponses distantes HTTP 200.
La sortie audio a été observée, avec deux séquences LISTENING → THINKING →
SPEAKING → IDLE. Le compteur `accepted` vaut un : une réponse peut terminer après
la fermeture de la session, sans incrémenter ce compteur final. Aucun contenu de
conversation n'est ajouté à ce rapport ni à l'artefact de diagnostic.

Fin de test : microphone coupé, zéro worker, zéro octet tamponné, yeux TRACKING,
Core/Mouth/Vision actifs. Réservations cumulées : 0,006290468 USD, 11 requêtes,
sans modification des plafonds. Preuve : `cloud-quiet-voice-check.json`.
La confirmation humaine de l'audibilité et de la pertinence, ainsi que l'origine
de la deuxième prise de parole, restent attendues. Le parcours logiciel fonctionne ;
ce contrôle ne suffit pas à valider l'absence de boucle acoustique.

Retour utilisateur reçu : deux questions volontairement posées après la réponse
précédente, toutes deux comprises, avec réponses rapides et cohérentes. Le cycle
vocal de cet essai est donc confirmé humainement. L'origine du second tour est
expliquée, sans prétendre démontrer l'absence de boucle dans toutes les conditions.
La voix étant jugée légèrement trop rapide, un paramètre `local_tts_rate` est ajouté
pour ajuster le débit sans toucher au volume ; valeur du profil visée : 160 au
lieu du défaut historique espeak 175 mots/min. L'écoute permanente reste coupée.

Réglage maintenant déployé dans `252e50a3b44a4a460470`, via le profil distinct
`pi-core-v11-cloud-rate160.json` : 160 mots/min. Tests PC : 291 exécutés,
287 réussis, 4 ignorés (27,339 s) ; sur Pi : 17 tests ciblés réussis (4,409 s).
Une phrase fixe synthétisée sans lecture audible dure 2,711 s à 175 et 3,023 s à
160. Cela mesure le ralentissement, pas sa préférence auditive. Après redémarrage
du seul Core : cloud configuré, microphone coupé, yeux connectés TRACKING,
retour du renderer bouche frais et trois services actifs. Ancien profil et
ancienne release conservés ; unité de retour `core-before-rate160.service` dans
l'audit. Aucun flash, aucun changement de calibration, de volume ou d'autodémarrage.

L'absence actuelle de contexte d'attention fiable ne doit pas être remplacée
par « une personne détectée = parole adressée au robot ». L'écoute permanente
et les initiatives restent désactivées tant que ces étapes ne sont pas validées.
