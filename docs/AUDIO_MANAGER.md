# AudioManager — écoute locale sans mot d'activation

Version du 15 novembre 2026. La nouvelle chaîne écoute en continu **lorsque
le microphone est activé**, détecte localement les prises de parole et transmet
uniquement les segments admissibles à un adaptateur de transcription. Aucun
modèle de langage, Whisper ou autre modèle neuronal lourd n'est chargé.

Le microphone est désactivé dans la configuration livrée, pour éviter de
démarrer une capture avant le choix du périphérique et du contexte. Avec
`microphone_enabled: true`, le service commence à écouter dès son lancement.
Il n'attend aucun mot d'activation, bouton de parole ou nom du robot.

## Chaîne et responsabilités

```text
USB micro / fichier WAV
        |
Capture PCM 16 kHz, mono, 16 bits, trames 20 ms
        |
WebRTC VAD local + segmentation bornée
        |
Filtre de contexte local avant transcription
        |
File bornée --> worker de transcription --> contrôle de fraîcheur/interlocuteur
                                             |
                         Décision conversationnelle conservatrice
                                             |
                         Brain Core --> texte / TTS local si autorisé
```

| Module | Responsabilité |
|---|---|
| `audio.py` | AudioManager, TTS, mode silencieux, cycle de vie et façade |
| `audio_sources.py` | Source ALSA Linux supervisée et source WAV en lecture progressive |
| `audio_segments.py` | WebRTC VAD, pré-roll, début/fin de parole, limites |
| `audio_interaction.py` | Contexte d'attention et session conversationnelle |
| `audio_listener.py` | Deux workers, file, annulation, reconnexion, dispatch |
| `audio_diagnostic.py` | Test d'un WAV avec le véritable WebRTC VAD |

La capture tourne sur son propre thread ; une transcription lente ou une
réponse du Brain ne bloque pas la lecture micro. Un seul worker traite les
transcriptions et les réponses, sans création d'un thread par segment.
Les anciennes méthodes `speak(text)` et `transcribe(path)` restent disponibles.
Leur API synchrone n'est pas utilisée sur le thread de capture.

## VAD, début et fin de parole

WebRTC VAD est un détecteur C léger, compatible avec une compilation ARM/Linux.
Le paquet optionnel est `webrtcvad-wheels==2.0.14`, conservé pour sa compatibilité
Python 3.9 et les corrections de fuite mémoire du wrapper. Un seul objet VAD est
réutilisé par listener. Aucun fallback assimilant l'énergie sonore à une
certitude de parole n'est installé silencieusement.

Valeurs par défaut :

- PCM mono S16_LE à 16 000 Hz, trames de 20 ms / 640 octets ;
- VAD mode 2, trois trames vocales consécutives pour le début de parole ;
- pré-roll de 200 ms pour conserver le début de la phrase ;
- au moins 200 ms réellement classées vocales ;
- fin après 600 ms de silence, dont 200 ms de queue conservées ;
- pauses plus courtes réunies dans une seule prise de parole ;
- segment de 12 secondes maximum ; au-delà, prise de parole abandonnée
  entièrement, puis attente d'un vrai silence avant une nouvelle segmentation.

À la fin d'un WAV, une prise de parole utile peut être finalisée sans attendre
600 ms de silence. Le reliquat final inférieur à une trame de 20 ms est ignoré.
Un VAD peut confondre télévision, musique ou bruit avec de la parole : il ne
détermine jamais à qui quelqu'un s'adresse.

## Décision : à qui s'adresse cette parole ?

Le contexte vient d'un **adaptateur local de confiance**, distinct du microphone
et de l'IA générative. `ListeningContext` contient :

- une observation monotone datant d'au plus 2,5 secondes ;
- exactement une personne visible ;
- une attention au robot confirmée ;
- une proximité confirmée ;
- l'absence de conversation tierce explicitement évaluée (`False`) ;
- un identifiant de suivi temporaire d'interlocuteur, non une identité reconnue.

Une simple détection de présence, une valeur inconnue ou plusieurs personnes
ne suffisent pas. En particulier, `other_conversation=None` reste inconnu et
n'autorise pas une interaction. Sans contexte admissible, le segment est
abandonné **avant transcription**, y compris avant un éventuel envoi cloud.
Ces conditions sont vérifiées au début et à la fin de la prise de parole,
puis avant et après la transcription. Un changement d'interlocuteur invalide
la réponse tardive.

Après transcription, hors session, seuls des indices directs simples comme
« Bonjour », « Salut », « Peux-tu… », « Tu peux… », « Dis-moi… » permettent
d'engager Volp-E, et toujours avec le contexte admissible. Il n'est pas nécessaire
de prononcer « Volp-E ». Une phrase générale ou probablement adressée à quelqu'un
d'autre reste ignorée en cas d'incertitude.

Après une interaction acceptée, une fenêtre de suivi de 20 secondes permet des
réponses naturelles telles que « Oui, en bleu ». Le contexte doit rester récent
et désigner le même interlocuteur. La session n'est pas renouvelée par un simple
bruit ou une transcription rejetée. Elle est réinitialisée à la coupure micro,
au redémarrage d'écoute ou après une rupture de capture.

Pendant `thinking` et `responding` du Brain, les trames sont ignorées. Une
nouvelle prise de parole pendant une transcription encore en attente annule
logiquement celle-ci et remplace son travail périmé. Un résultat ancien ne
déclenche pas une réponse après coup.

### Limite importante de cette décision

Il s'agit d'une politique conservatrice, pas d'une reconnaissance infaillible
du destinataire. Un micro mono et le VAD ne fournissent ni regard, ni diarisation,
ni identification du locuteur. Le suivi caméra historique ne fournit pas encore
tous ces signaux : **la présence historique n'est pas transformée artificiellement
en attention au robot**. Tant qu'aucun adaptateur fiable ne fournit le contexte,
le robot détecte les prises de parole mais ne les traite pas comme des demandes.
Une future estimation de regard/direction et la recette sur site devront valider
et ajuster cette politique. Les tests de contexte ne prouvent pas sa précision
sur de vraies conversations de groupe.

## Transcription : interface injectable, PCM en RAM

Le nouveau contrat est :

```python
class MonAdaptateurSTT:
    def transcribe_segment(self, segment, cancelled):
        if cancelled.is_set():
            return ""
        # Brancher ici le service de transcription choisi, avec délai borné
        # et vérification de cancelled avant tout envoi.
        # segment.pcm : PCM 16 bits mono ; segment.sample_rate : 16000.
        # segment.wav_bytes() fournit un WAV entièrement en mémoire.
        raise NotImplementedError("raccorder le fournisseur STT")
```

Actualisation : un adaptateur STT natif OpenAI est désormais livré dans
[AIProvider](AI_PROVIDER.md), avec activation et budget explicites. Le choix du
service cloud ou d'un moteur compact local reste indépendant. Sans adaptateur, les
segments admissibles sont éliminés avec le compteur `transcriber_unavailable`.
Ils ne sont pas accumulés ni sauvegardés pour une exécution ultérieure.

L'adaptateur doit borner sa durée de calcul/réseau, idéalement en dessous des
5 secondes de fraîcheur du segment, vérifier régulièrement `cancelled`, ne pas
persister les données et ne pas créer de workers non bornés. Python ne peut pas
tuer proprement une fonction tierce arbitrairement bloquée : un tel adaptateur
conserve au maximum le seul worker existant, et un redémarrage de l'écoute est
refusé jusqu'à sa sortie. `workers_alive` et `processing` exposent cette situation.

Raccordement au Brain, depuis le code d'intégration :

```python
from volpe.config import load_config
from volpe.core import BrainCore

core = BrainCore.from_config(load_config("config/pi-core.json"))
core.audio.attach_transcriber(mon_adaptateur_stt)
core.audio.start_listening()

# À chaque observation validée de l'adaptateur d'attention local :
core.observe_attention(
    person_count=observation.person_count,
    attention_to_robot=observation.attention_to_robot,
    nearby=observation.nearby,
    interlocutor_id=observation.tracking_id,
    other_conversation=observation.other_conversation,
)

# En fin d'exécution :
core.close()
```

`mon_adaptateur_stt` et `observation` désignent les composants à raccorder,
pas des capteurs ou services fictifs intégrés au dépôt. `attach_transcriber`
permet aussi de remplacer un adaptateur en annulant les travaux antérieurs.
Les tours acceptés utilisent le même Brain et son historique RAM borné ; les
commandes explicites de mémorisation conservent leur comportement existant.

## Silence, microphone coupé et propre voix du robot

| Commande | Capture/VAD | STT admissible | Sortie vocale |
|---|---|---|---|
| Écoute normale | Actifs si microphone autorisé | Selon contexte | Selon activation TTS |
| `audio.set_silent(True)` | Restent actifs | Reste possible | TTS supprimé ; synthèse en cours interrompue |
| `audio.disable_microphone()` | Arrêtés, source ALSA fermée | File vidée, résultat tardif invalidé | Ne coupe pas une réponse déjà livrée au Brain |
| `audio.enable_microphone()` | Relancés explicitement | Selon contexte | Selon mode silencieux |

Le mode silencieux **ne constitue pas une coupure du micro** et n'interdit pas
un éventuel envoi au STT. La coupure micro arrête réellement le sous-processus
de capture ; elle ne se limite pas à ignorer le son. Un envoi externe déjà
effectué ne peut pas être rappelé, et un tour déjà transmis au Brain peut finir.

Le TTS réel est supervisé afin que le mode silencieux puisse aussi interrompre
la lecture en cours, avec vérification toutes les 100 ms environ. Un runner
personnalisé injecté doit fournir lui-même cette capacité s'il remplace ce
sous-processus. L'écoute est neutralisée pendant la sortie audio, puis encore
700 ms pour laisser retomber son écho.

Cette version est **half-duplex** : elle ne permet pas d'interrompre oralement
Volp-E au milieu de sa propre phrase. L'absence d'annulation d'écho acoustique
rendrait le barge-in risqué avec le micro/haut-parleur du robot. Les commandes
locales de silence et de coupure restent disponibles pendant cette période.

Le serveur loopback :8766 expose :

```bash
curl http://127.0.0.1:8766/audio/state

# Mode silencieux :
curl -H 'Content-Type: application/json' -d '{"enabled":true}' \
  http://127.0.0.1:8766/audio/silent

# Coupure complète de l'acquisition :
curl -H 'Content-Type: application/json' -d '{"enabled":false}' \
  http://127.0.0.1:8766/audio/microphone

# Réactivation explicite :
curl -H 'Content-Type: application/json' -d '{"enabled":true}' \
  http://127.0.0.1:8766/audio/microphone
```

Ces réglages sont en mémoire. Pour conserver la coupure après redémarrage,
mettre `microphone_enabled` à `false` dans le JSON de configuration. Un champ
`enabled` absent ou non booléen est refusé. Ces routes restent locales, sans
exposition LAN supplémentaire. `/health` inclut aussi `listening`.

## Linux, périphériques USB et reconnexion

ALSA est acquis via `arecord`, sans fichier de capture : sortie raw sur pipe,
stderr jeté pour ne pas accumuler des diagnostics. Lecture des fragments avec
`selectors`, arrêt contrôlé, kill de secours, fermeture des pipes et attente du
processus pour ne pas laisser de zombie. Une source muette/bloquée pendant
3 secondes est considérée indisponible.

Après erreur ou retrait USB : fermeture, abandon du segment partiel et des
transcriptions périmées, puis tentative toutes les 2 secondes. Les échantillons
de part et d'autre de la coupure ne sont jamais réunis. Utiliser de préférence
un identifiant ALSA stable, par exemple `plughw:CARD=NomCarte,DEV=0`, après
inspection avec `arecord -L`. Un numéro `plughw:2,0` peut changer au rebranchement.
Le compte du service doit avoir accès à `audio`, déjà prévu par son unité.

Ne pas utiliser simultanément l'ancien `/api/talk/start` et cette écoute sur
un périphérique ALSA exclusif. La capture historique est conservée, mais un seul
propriétaire micro doit être activé lors du test matériel.

## Configuration et dépendances

```bash
sudo apt-get install alsa-utils python3-venv python3-dev build-essential
python3 -m venv .venv
.venv/bin/pip install -r requirements-audio.txt
```

Selon l'OS, la version Python et l'architecture ARM, pip peut utiliser une wheel
ou compiler l'extension C. Il n'y a aucun téléchargement automatique au démarrage.
Le service doit employer le Python du venv installé, par exemple via un override
systemd `ExecStart=/opt/volp-e/.venv/bin/python -m volpe --config /etc/volpe/pi-core.json`
(précédé d'une ligne `ExecStart=` pour remplacer l'ancienne). Installer aussi les
autres dépendances optionnelles si les yeux sont utilisés dans ce même venv.

Configuration centrale supplémentaire :

```json
{
  "microphone_enabled": true,
  "microphone_device": "plughw:CARD=NomCarte,DEV=0",
  "audio_silent": false,
  "listening": {
    "vad_mode": 2,
    "pre_roll_ms": 200,
    "onset_frames": 3,
    "minimum_speech_ms": 200,
    "end_silence_ms": 600,
    "max_segment_ms": 12000,
    "queue_size": 2,
    "segment_ttl_seconds": 5.0,
    "reconnect_seconds": 2.0,
    "echo_tail_seconds": 0.7
  }
}
```

Ce bloc complète le fichier existant, sans remplacer ses autres champs. Les
anciennes configurations restent acceptées avec microphone désactivé par défaut.
`audio_enabled` conserve son sens historique : activation de la **sortie TTS**,
indépendante de `microphone_enabled`. Les réglages sont validés et bornés.

## Test WAV avant le matériel

Préparer un fichier **PCM mono 16 bits à 16 kHz**. Aucun resampling implicite :
les formats incompatibles sont refusés. Conversion explicite possible :

```bash
ffmpeg -i entree.wav -ar 16000 -ac 1 -c:a pcm_s16le test-16k.wav
.venv/bin/python -m volpe.audio_diagnostic --wav test-16k.wav
```

Le fichier est lu progressivement, sans le charger entièrement en RAM. Par
défaut, le diagnostic utilise un contexte inconnu : il compte les segments mais
n'envoie rien à une transcription et ne prononce rien. La sortie est un résumé
JSON (compteurs, état, taille des buffers), jamais le son ni sa transcription.

Pour tester explicitement les étapes de décision avec une **fausse** transcription :

```bash
.venv/bin/python -m volpe.audio_diagnostic --wav test-16k.wav \
  --assume-attention --test-transcript 'Bonjour'
```

Ces deux options sont exclusivement des données synthétiques de diagnostic.
Elles ne fournissent ni perception réelle ni reconnaissance vocale. Le fichier
est traité plus vite que le temps réel : plusieurs prises de parole rapprochées
peuvent volontairement invalider les transcriptions précédentes selon la règle
de remplacement. Un watchdog de 120 secondes borne l'attente du diagnostic.

## Mémoire, durée et confidentialité

- Pré-roll de 6 400 octets par défaut ; un segment de 12 s représente au plus
  384 000 octets PCM, sans modèle neuronal.
- File de deux segments maximum, un segment en cours de transcription et un
  buffer de capture. Les copies WAV restent en mémoire et sont temporaires.
  Le stockage PCM par défaut est de l'ordre de quelques Mio au pic, sans
  préjuger des besoins du fournisseur STT injecté.
- Durée configurable plafonnée à 20 s et file plafonnée à quatre segments.
  Pas d'historique audio, de file infinie, de thread par segment ou de conservation
  des segments rejetés. Une file pleine abandonne le nouveau segment.
- Toute nouvelle prise de parole invalide les travaux périmés ; la coupure
  micro vide la file. Les objets audio et texte sont libérés en fin de travail.
- Les logs contiennent événements, durées, compteurs et classes d'erreur,
  sans son, transcription, contenu d'exception STT ou conversation.
- Le texte accepté rejoint l'historique RAM borné du Brain existant. Une commande
  explicite de mémorisation garde sa sémantique de stockage de fait ; aucune
  journalisation systématique des conversations n'est ajoutée.

À l'arrêt, la capture est fermée et les tâches sont annulées. Le Brain attend
la fin bornée du worker avant de fermer SQLite ; un adaptateur qui ne s'arrête
pas produit une erreur explicite, au lieu de fermer une mémoire encore utilisée.
Le délai `TimeoutStopSec` systemd doit couvrir les délais effectifs des adaptateurs.

## Validation et limites

Résultats du 15 novembre 2026 sous Python 3.12.14 : **87 tests réussis**, dont
**33 dédiés à l'audio**, avec le véritable WebRTC VAD installé. Les tests HTTP
de silence et de coupure micro passent sur loopback. La syntaxe des sources
est également vérifiée avec la grammaire Python 3.9, sans constituer une recette
d'exécution ARM/Bullseye. `git diff --check` ne signale aucune erreur.

Les tests couvrent début/fin, bruits courts, pauses, parole trop longue, EOF,
fraîcheur, destinataire incertain, tiers, session, changement d'interlocuteur,
annulation, file bornée, USB absent, fermeture ALSA, TTS silencieux, WAV et
commandes HTTP. Un test simule deux heures de silence (360 000 trames) en
vérifiant le stockage borné avec `tracemalloc` ; il ne constitue pas une recette
de deux heures sur Raspberry Pi.

Le vrai WebRTC VAD a aussi été exécuté sur WAV silencieux et signal synthétique
harmonique : le second produit un candidat vocal, mais aucune interaction sans
contexte admissible. Cela vérifie le pipeline, pas la précision sur la parole.
La capture physique USB/ALSA, le bruit des servos, l'écho, la qualité STT et
la consommation réelle du Pi restent à mesurer sur le robot.

```bash
python3 -m unittest discover -s tests -p test_audio.py -v
python3 -m unittest discover -s tests -v
```

Le test optionnel du véritable VAD nécessite `requirements-audio.txt` ; les
autres tests emploient des doublures explicites sans micro ni réseau STT.

Références primaires : [WebRTC VAD](https://webrtc.googlesource.com/src/+/refs/heads/main/common_audio/vad/include/vad.h),
[wrapper 2.0.14 et historique des corrections](https://pypi.org/project/webrtcvad-wheels/2.0.14/),
[interface PCM ALSA](https://www.alsa-project.org/alsa-doc/alsa-lib/pcm.html).

## Sortie jack et démarrage sans session graphique

`audio_output_device` vaut `default` pour conserver le comportement existant.
Sur le Pi réel, utiliser `plughw:CARD=Headphones,DEV=0` : le nom ALSA stable
évite de dépendre de l'ordre des cartes USB/HDMI et d'une session PulseAudio.
Aucune modification de `/boot/config.txt`, du routage HDMI ou de l'ALSA global
n'est nécessaire lorsque cette sortie répond déjà au test direct.

Pour une sortie explicite, le TTS français local est synthétisé par espeak-ng
vers un fichier WAV temporaire privé, contrôlé (mono 16 bits, 20 s / 1 Mio maximum),
puis joué par aplay sur cette sortie. Le fichier est supprimé à la fin, y compris
après interruption. Les niveaux PCM alimentent MouthEngine ; la préparation
reste en thinking, la lecture en speaking, puis la bouche revient au repos.
Les enregistrements locaux et le TTS distant utilisent la même sortie explicite.
Aucun enregistrement de conversation n'est conservé par cette voie.

`audio_enabled=true` et `audio_silent=false` autorisent les réponses demandées
avec `speak=true`. Cela n'active ni le microphone ni les initiatives spontanées.
Ne pas conclure à un haut-parleur fonctionnel sur le seul code retour d'aplay :
la confirmation d'une personne à proximité reste nécessaire.

### Correction de transmission PCM sous Python 3.9/Linux

Un lecteur lent peut provoquer un premier délai d'attente avant que tout le PCM
soit écrit dans stdin. Relancer communicate(input=None) ne reprend pas forcément
les écritures restantes sous Python 3.9/Linux ; la lecture attend alors une fin
de flux qui n'arrive pas. Le défaut a été reproduit sur le Pi avec un lecteur
retardé de 250 ms, indépendamment d'ALSA.
Le PCM et le texte sont maintenant fournis par un fichier temporaire privé sans
nom visible, fermé après usage. Le lecteur avance à son rythme ; l'annulation,
les délais et les niveaux Mouth restent surveillés, sans thread d'écriture.
Le test vérifie que tous les octets parviennent au lecteur lent.
