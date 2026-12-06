# Pi Core V0.1 — guide d'utilisation

Cette version est un socle autonome à essayer en parallèle. Le robot complet
utilise encore ses services historiques ; aucune bascule n'est effectuée.
L'analyse et les étapes restantes figurent dans [le plan de migration](PI_CORE_MIGRATION.md).

## Structure

```text
volpe/
  __main__.py   CLI, journaux JSON, arrêt SIGTERM/SIGINT
  config.py     configuration centrale validée
  core.py       Brain Core, conversation exclusive et contexte
  eyes.py       Eyes Controller USB série Uno/PCA9685
  audio.py      Audio Manager espeak et interface SpeechRecognizer
  ai.py         AIProvider, passerelle cloud, réponse locale et reprise
  memory.py     Memory Manager SQLite et import JSON historique
  behavior.py   Behavior Engine, capteurs, mémoire explicite, phrases
config/pi-core.json
systemd/volpe-core.service
requirements-pi-core.txt
tests/test_pi_core.py
tests/test_legacy_contracts.py
```

Pas de dépendance Python supplémentaire pour le socle hors matériel.
Python 3.9+ est ciblé (Bullseye inclus), sans syntaxe nécessitant Python 3.10+.
Les tests de cette livraison sont exécutés avec le Python embarqué disponible
sur Windows ; la recette réelle Bullseye/systemd/ARM reste à effectuer.

## Essai depuis le dépôt

```bash
python3 -m unittest discover -s tests -v
python3 -m volpe --config config/pi-core.json --text Bonjour
python3 -m volpe --config config/pi-core.json
```

Le dernier appel lance l'API de fondation sur **127.0.0.1:8766**. Le serveur
historique :8765 reste indépendant. Un essai texte crée une mémoire SQLite
dans `var/pi-core/`, ignorée par Git. Aucun matériel n'est ouvert au démarrage.

```bash
curl http://127.0.0.1:8766/health
curl -H 'Content-Type: application/json' \
  -d '{"text":"Bonjour","speak":false}' http://127.0.0.1:8766/chat
```

Réponse chat : `{"ok":true,"text":"…","source":"offline","audio":"not_requested"}`.
Sources possibles : `offline`, `cloud`, `memory`, `sensor`.
Audio : `not_requested`, `disabled`, `spoken`, `error`. Un échec audio conserve
la réponse texte. `/health` indique la capacité STT, la configuration cloud,
le dernier mode IA utilisé, l'état de conversation et celui du port série.
`ai=offline` au démarrage ne signifie pas qu'une vérification Internet a échoué :
aucun appel cloud n'a encore été tenté.

Une seconde conversation pendant un traitement reçoit HTTP 409. Corps limité
à 16 Kio, texte à 2 000 caractères ; corps trop grand : 413, invalide : 400.
Quatre connexions sont traitées simultanément au maximum, puis HTTP 503.
Les lectures d'une connexion locale ont un délai de 3 s. La V0.1 est réservée
à loopback et ne fournit ni authentification LAN ni interface utilisateur.

## Configuration centralisée

`config/pi-core.json` est l'exemple de développement. Le fichier de production
est `/etc/volpe/pi-core.json`. Les chemins relatifs sont résolus par rapport
au fichier JSON, jamais au répertoire courant. Les champs inconnus, bornes
invalides, délais non positifs/non finis et URL non HTTPS sont refusés au démarrage.

| Clé | Valeur d'exemple et rôle |
|---|---|
| `memory_path` | `../var/pi-core/memory.sqlite3` ; base persistante locale |
| `phrases_path` | `../desktop-brain/phrases.json` ; banque personnelle locale |
| `host`, `port` | `127.0.0.1`, `8766` ; port distinct du service historique |
| `history_turns`, `memory_items` | 6 échanges en RAM, 50 entrées persistantes par défaut (configurable) |
| `cloud_url` | Vide : hors ligne sans appel réseau ; sinon URL HTTPS de passerelle |
| `cloud_key_env` | `VOLPE_CLOUD_API_KEY` ; nom de variable, jamais la clé elle-même |
| `cloud_timeout`, `cloud_retry_seconds` | 5 s par opération réseau, 30 s avant nouvelle tentative après échec |
| `audio_enabled`, `audio_timeout` | `false`, 12 s ; TTS local espeak optionnel |
| `serial_port`, `serial_baudrate`, `serial_timeout` | Vide, 9600, 0,5 s ; transport désactivé tant que le port est vide |

Les valeurs de délai sont configurables jusqu'à 120 s. Adapter aussi
`TimeoutStopSec` si l'on augmente les délais de production. Le timeout urllib
est un délai d'opération socket, pas une échéance globale contre un serveur
qui enverrait très lentement des données ; un adaptateur de production devra
ajouter une échéance totale si cette garantie est requise.

La personnalité complète historique reste dans `config/personality.json` et
son moteur existant. La V0.1 réutilise la banque de phrases mais n'en reproduit
pas encore toutes les pondérations, humeurs ou temporisations.

## IA cloud et fonctionnement hors ligne

L'interface `AIProvider.reply(messages)` sépare le fournisseur de Brain Core.
`CloudProvider` implémente un **contrat de passerelle générique**, pas l'API
native d'un fournisseur nommé. Configurer une passerelle qui accepte :

```http
POST /chat
Authorization: Bearer <clé fournie par l'environnement>
Content-Type: application/json

{"messages":[{"role":"system","content":"…"},{"role":"user","content":"Bonjour"}]}
```

Elle doit renvoyer `{"text":"réponse"}`. Le fournisseur natif choisi devra
disposer d'un adaptateur dédié si son schéma diffère. Le contrat est testé avec
une doublure ; aucun appel à un service payant n'a été effectué. Les redirections
HTTP sont refusées pour ne pas transmettre la clé à une autre destination.
La réponse est plafonnée à 64 Kio et son texte à 2 000 caractères.

Après échec DNS/TLS, timeout, authentification, limitation ou réponse invalide,
`ProviderRouter` répond localement puis temporise les nouvelles tentatives.
L'absence de configuration ou de clé ne bloque pas le démarrage. Le retour du
réseau permet un nouvel essai lors d'une demande après la temporisation.
La passerelle générique reprend à la demande. Le fournisseur OpenAI dispose
d'une vérification périodique de métadonnées via OfflineController, sans contenu
de conversation ni dépendance à une URL de PC ; voir [MEMORY_OFFLINE.md](MEMORY_OFFLINE.md).

Hors ligne, la V0.1 permet salutations et réponses simples, mémorisation
explicite persistante et questions capteur déterministes. La conversation
libre est limitée. La capture micro ALSA/WAV, le VAD et les adaptateurs STT sont
disponibles en option. Vosk peut traiter des commandes simples localement si son
petit modèle compatible est installé et configuré.
Les services historiques ne sont pas désactivés et gardent leur chaîne actuelle.

Le contexte envoyé à la passerelle inclut les souvenirs et l'historique bornés.
L'activation cloud autorise donc leur transmission à cette passerelle. Les
mesures absentes ou âgées de plus de 2,5 s sont `null`. Pour l'instant, seul
un appel Python local à `core.observe_presence(True|False)` peut les alimenter :
le raccordement à la vision réelle appartient à l'étape suivante. Aucun JSON
fourni par le chat n'est accepté comme une mesure réelle.

## Mémoire et import des souvenirs existants

```bash
python3 -m volpe --config config/pi-core.json \
  --text "Souviens-toi que mon projet est un robot compagnon"
python3 -m volpe --config config/pi-core.json \
  --import-memory /chemin/vers/une-copie-de-memory.json
```

Arrêter le nouveau service pendant un import de maintenance. L'import accepte
le format version 1 de l'ancien Desktop Brain, conserve `subject`, retire les
préfixes de présentation, valide tous les éléments avant écriture et évite les
doublons identiques. Il garde les 50 faits les plus récents par ordre d'import,
sans modifier le fichier source. Faire une copie préalable de la base et du
JSON, hors du dépôt. L'historique conversationnel RAM ne survit pas à un reboot ;
les faits SQLite, eux, survivent. Aucune mémoire personnelle n'est livrée.
L'extraction semi-automatique historique reste à porter.
La mémoire propose désormais préférences, projets, événements et résumés choisis,
avec correction, suppression et conservation configurable : voir
[MemoryManager et OfflineController](MEMORY_OFFLINE.md).

## Audio et yeux : activation explicite

Actualisation IA : [AIProvider](AI_PROVIDER.md) fournit désormais une conversation
texte native OpenAI et des interfaces STT/synthèse optionnelles, désactivées par
défaut. Il conserve le mode local et la passerelle historique. Le contexte
d'attention fiable et la recette physique du microphone restent nécessaires.

Actualisation audio du 15 novembre 2026 : une capture asynchrone ALSA/WAV,
WebRTC VAD, une segmentation en RAM et un filtre d'interaction sont maintenant
disponibles. Les adaptateurs OpenAI et Vosk sont optionnels ; l'adaptateur de
contexte d'attention reste à raccorder. Le microphone est désactivé par défaut. Voir le
[guide AudioManager](AUDIO_MANAGER.md), qui précise les nouveaux paramètres et
les commandes de silence/coupure sans modifier les routes historiques :8765.

Mise à jour du 15 novembre 2026 : le contrôleur des yeux dispose maintenant
d'une API d'expressions, de la découverte USB, de reconnexions bornées, d'une
simulation et d'un diagnostic interactif. Le profil cible est **Eyes V0.4**, le
canal 0 ayant été confirmé libre ; le canal 3 reste inutilisé. Le profil V0.3
reste sélectionnable avec `eyes_firmware`. Voir le [guide EyesController](EYES_CONTROLLER.md)
pour les nouveaux paramètres, les différences d'accusés et la procédure exacte.

Pour le TTS sur Pi, installer `espeak-ng`, mettre `audio_enabled` à `true`, puis
envoyer `{"text":"Bonjour","speak":true}` à `/chat`. Le texte passe sur stdin,
sans shell, avec prononciation Volpi et limite de durée du sous-processus.
Les périphériques ALSA, le gain logiciel historique et Piper seront raccordés
ultérieurement ; cette V0.1 utilise la sortie par défaut d'espeak.

Le port série nécessite `python3-serial` via apt ou `requirements-pi-core.txt`
dans un environnement dédié. Le service utilise le Python système ; installer
pySerial dans un autre venv ne le rend pas disponible pour cette unité.
Renseigner le chemin stable `/dev/serial/by-id/…` dans la configuration.
Les commandes se font depuis Python ou `python3 -m volpe.eyes_diagnostic`,
pas depuis HTTP :

```python
from volpe.config import load_config
from volpe.core import BrainCore

core = BrainCore.from_config(load_config("config/pi-core.json"))
try:
    print(core.eyes.command("STATUS"))
    # Après vérification mécanique : commandes START, EXPR:LISTENING, STOP.
finally:
    core.close()
```

Ne pas lancer deux contrôleurs sur le même port. Une ouverture peut réinitialiser
l'Uno. L'adaptateur ne lance pas START, ne rejoue pas un mouvement et n'envoie
pas STOP à la fermeture : les animations autonomes de l'Uno peuvent continuer
après déconnexion du Pi. L'arrêt matériel et le watchdog seront à valider avant
le raccordement automatique. La référence de protocole et ses accusés figurent
dans le plan de migration. Aucun firmware n'est flashé par ces commandes.

## Installation systemd parallèle sur la Pi

Procédure proposée, **non exécutée sur le robot**. Depuis un checkout distinct
de `/opt/volp-e`, avec le répertoire historique déjà présent :

```bash
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin volpe
sudo install -d -m 755 /opt/volp-e/volpe /opt/volp-e/desktop-brain
sudo rsync -a volpe/ /opt/volp-e/volpe/
sudo install -m 644 desktop-brain/phrases.json /opt/volp-e/desktop-brain/phrases.json
sudo install -d -m 750 -o root -g volpe /etc/volpe
sudo install -m 640 -o root -g volpe config/pi-core.json /etc/volpe/pi-core.json
```

Si l'utilisateur ou la configuration existe déjà, les conserver et adapter
ces étapes. Remplacer les deux chemins du JSON de production :

```json
"memory_path": "/var/lib/volpe-core/memory.sqlite3",
"phrases_path": "/opt/volp-e/desktop-brain/phrases.json"
```

Si le cloud est activé, créer `/etc/volpe/core.env` avec permissions root 600 :
`VOLPE_CLOUD_API_KEY=...`. Ce fichier ne doit pas être commité. Vérifier que
`volpe` peut lire le package et la banque de phrases dans `/opt/volp-e`.
Vérifier les groupes `audio` et `dialout` sur l'OS cible ; l'unité les ajoute
aux groupes supplémentaires du processus.

```bash
sudo install -m 644 systemd/volpe-core.service /etc/systemd/system/volpe-core.service
sudo systemd-analyze verify /etc/systemd/system/volpe-core.service
sudo systemctl daemon-reload
sudo systemctl enable --now volpe-core.service
systemctl status volpe-core.service --no-pager
curl http://127.0.0.1:8766/health
sudo journalctl -u volpe-core.service -n 80 --no-pager -o cat
```

`StateDirectory` crée le répertoire persistant avec le propriétaire du service.
Le service démarre sans attendre Internet. Il n'a pas de droits sudo ni d'accès
au framebuffer. Les journaux JSON contiennent heure UTC, niveau, module et
événement, source de réponse et durée, sans texte de conversation ni clé.
La rétention globale de journald se règle sur la Pi selon l'espace disponible.

Retour arrière V0.1 :

```bash
sudo systemctl disable --now volpe-core.service
```

La base est conservée. Les trois unités historiques continuent de fonctionner.
Ne pas employer `install.sh`/`update.sh` pour cet essai : ils modifient plusieurs
services et fichiers système et utilisent une synchronisation avec suppression.

## Vérifications et limites de validation

Résultats du 13 novembre 2026 : **25 tests réussis sous Python 3.12.14**,
essai CLI hors ligne réussi, `git diff --check` sans erreur. Les 107 fichiers
suivis ont été inventoriés, les 35 fichiers texte lus par le contrôle statique
(syntaxe Python et formats JSON vérifiés selon leur type). Les 12 nouveaux
fichiers Python du package et des tests passent aussi l'analyse syntaxique
avec la grammaire Python 3.9 ; cela ne remplace pas une exécution sous 3.9.

Les tests couvrent le chat local, HTTP réel sur loopback, les entrées invalides,
la persistance, l'import, la propriété des souvenirs, les bornes d'historique,
la fraîcheur capteur, la concurrence, la priorité manuelle, les erreurs audio,
le repli/reprise cloud et les accusés série avec déconnexion/reconnexion.
Les tests historiques caractérisent les réponses capteur, les sept états de
priorité Talk, le contrat d'intention et les assets/règles du visage.

Ils ne remplacent pas une recette de caméra, Coral, servos, micro, haut-parleur,
fournisseur cloud réel ou systemd sur ARM. Aucun résultat de consommation RAM
sur Pi n'est revendiqué. Les fichiers fonctionnels historiques restent intacts ;
les seules modifications de fichiers préexistants concernent README et gitignore.

Références : [pySerial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html),
[systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).
