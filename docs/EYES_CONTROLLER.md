# EyesController — USB, simulation et diagnostic

Mise à jour du 15 novembre 2026 : le développement cible **Eyes V0.4** après
confirmation que le canal 0 est libre mécaniquement. Le canal 3 reste inutilisé.
Le profil V0.3 est conservé explicitement pour les installations précédentes.
Le firmware Arduino n'a été ni modifié ni flashé.

## Responsabilités et protocole

Raspberry Pi → USB série 9600 bauds, 8N1 → Arduino Uno → I²C 0x40 → PCA9685.
Seuls des noms d'intentions et d'expressions sont envoyés, terminés par LF.
Le Pi ne transmet aucun canal, angle ou nombre de microsecondes. Le firmware
garde la responsabilité des limites, interpolations, clignements et animations.
En V0.4, les canaux actifs sont 0, 1, 2, 4, 5 ; aucun appel ne pilote le canal 3.
`EXPR:UP` et `EXPR:DOWN` expriment un regard avec les paupières, sans axe vertical.

| Intention | Réponse V0.3 | Réponse V0.4 |
|---|---|---|
| `START`, `MODE:IDLE` | `OK:IDLE` | `OK:IDLE` |
| `STOP` | `OK:STOP` | `OK:STOP` |
| `STATUS` | `STATUS:STOP`, `STATUS:IDLE` ou `STATUS:INTERACTION` | Identique |
| `MODE:INTERACTION` | `OK:INTERACTION` | Identique |
| `BLINK` | `OK:BLINK` | Identique |
| `EXPR:HAPPY` et autres expressions | `OK:EXPR:<nom>` | `OK:EXPR` |
| `LOOK:LEFT`, `LOOK:RIGHT`, `LOOK:CENTER` | Refusés côté Python | `OK:LOOK` |

Expressions : `HAPPY`, `CURIOUS`, `SURPRISED`, `TIRED`, `LISTENING`, `UP`,
`DOWN`, `NEUTRAL`. Les alias historiques de commandes ne sont pas nécessaires
à l'API et ne sont pas envoyés. Toute autre commande est refusée avant accès USB.
Un accusé confirme l'acceptation par le firmware, pas la fin d'un mouvement.

## Utilisation Python

Depuis le dépôt, ou avec son répertoire dans le chemin Python :

```python
from volpe.eyes import EyesController, EyesFirmwareError

with EyesController(
    port="/dev/serial/by-id/REMPLACER_PAR_LE_LIEN_REEL",
    firmware_version="0.4",
) as eyes:
    print(eyes.get_status())  # Ouverture, reset éventuel, puis STATUS.
    eyes.start()              # Activation explicite, position initiale du firmware.
    eyes.happy()
    eyes.surprised()
    eyes.blink()
    eyes.look_left()          # V0.4 uniquement.
    eyes.look_center()
    eyes.idle()
    eyes.stop()               # STOP est distinct de la fermeture USB.
```

Les méthodes attendent l'accusé, mais pas la durée de l'animation. Une suite
rapide peut interrompre les animations précédentes : c'est le comportement
du firmware. Prévoir des temporisations dans un scénario de démonstration si
l'on souhaite voir chaque expression jusqu'à son terme.

Autres méthodes : `curious()`, `tired()`, `listening()`, `neutral()`, `up()`,
`down()`, `interaction()`, `look_right()`, `connect()`, `close()`.
`command("BLINK")` conserve le retour texte de l'ancien adaptateur.
`send_command("BLINK")` retourne un `EyesResponse` avec `kind`, `value`, `raw`.

```python
response = eyes.send_command("STATUS")
print(response.kind, response.value)  # STATUS STOP, IDLE ou INTERACTION.
```

Un contrôleur désactivé (`port=""`, simulation désactivée) n'ouvre rien :
`command()` renvoie `"disabled"`, `send_command()` renvoie `None` et `connect()`
renvoie `False`. Les états de liaison sont `disabled`, `disconnected`,
`connecting`, `connected`, `simulated`. Ils sont accessibles dans `eyes.status`.
`firmware_mode` est le dernier mode confirmé, ou `None` si la liaison est perdue ;
ce n'est pas une télémétrie mécanique en temps réel. `last_response`,
`last_error` et `connected_port` permettent le diagnostic.

## Découverte et configuration centrale

Un chemin stable `/dev/serial/by-id/...` est préférable à `/dev/ttyACM0`, dont
le nom peut changer après rebranchement. Les clones Uno peuvent être exposés
en `ttyUSB...` ; aucun de ces noms n'est imposé par le module.

`port="auto"` énumère les périphériques USB série, sans les ouvrir tous. Il ne
sélectionne un port que s'il reste exactement un candidat après filtrage.
Sans candidat, il réessaie ; avec plusieurs candidats, il refuse de choisir.
VID/PID ne garantissent pas à eux seuls l'identité de l'Arduino ; une bannière
firmware correspondante et une réponse STATUS sont également exigées.

```python
eyes = EyesController(
    port="auto", usb_vid=0x2341, usb_pid=0x0043,
    usb_serial_number="REMPLACER_PAR_LE_NUMERO_REEL",
    firmware_version="0.4",
)
```

Les identifiants de cet exemple ne sont pas universels. Utiliser `--list` pour
lire les identifiants réels de la carte. Si plusieurs clones identiques n'ont
pas de numéro USB unique, fournir un chemin stable ou une règle udev adaptée.

Le Brain utilise `EyesController.from_config(config)`. Champs JSON :

| Champ | Défaut | Usage |
|---|---|---|
| `serial_port` | `""` | Désactivé, chemin explicite, ou `"auto"` |
| `serial_baudrate` | 9600 | Seule vitesse acceptée |
| `serial_timeout` | 0,5 s | Délai total de lecture d'une réponse et délai d'écriture |
| `eyes_firmware` | `"0.4"` | Profil `"0.3"` ou `"0.4"`, vérifié à l'ouverture |
| `eyes_simulation` | `false` | Aucun USB ni pySerial lorsque `true` |
| `serial_usb_vid`, `serial_usb_pid` | `null` | Filtres optionnels d'auto-détection, nombres entiers JSON |
| `serial_usb_number` | `""` | Numéro de série USB optionnel |
| `serial_connect_attempts` | 3 | Tentatives de découverte/ouverture/handshake, entre 1 et 10 |
| `serial_reconnect_delay` | 1 s | Pause entre tentatives |
| `serial_boot_delay` | 2 s | Attente du redémarrage de l'Uno après ouverture |

Les filtres USB s'appliquent seulement au mode `auto`. Le chemin explicite
reste prioritaire. Les réglages des anciennes configurations absents du JSON
prennent leurs valeurs par défaut. Choisir `eyes_firmware="0.3"` pour une
ancienne installation V0.3 : la V0.4 ne sera jamais acceptée silencieusement.

## Redémarrage, reconnexion et erreurs

1. L'instance est paresseuse : sa création n'ouvre pas le port.
2. Au premier appel, ou au suivant après perte de liaison, elle redécouvre le
   périphérique et ouvre le port avec délais de lecture/écriture ; accès exclusif
   sous Linux pour éviter deux contrôleurs simultanés.
3. Elle attend le reset automatique de l'Uno, garde les lignes de démarrage,
   puis envoie seulement `STATUS`. La bannière doit correspondre exactement au
   profil configuré. Si la bannière est absente, la connexion échoue : vérifier
   le firmware/reset ; augmenter `serial_boot_delay` si le démarrage est lent.
4. Une commande utilisateur n'est envoyée qu'après ce handshake. Aucun `START`
   implicite : après reset, demander `start()` explicitement pour réactiver.
5. Si un appel a pu écrire une intention mais n'a pas reçu son accusé, il échoue
   et ferme la liaison. Il ne réémet pas l'intention. La prochaine demande
   tentera automatiquement de se reconnecter avec les mêmes contrôles.

Il n'y a ni thread de surveillance, ni file de commandes retardées, ni rejeu
après redémarrage. Sans appel, aucun accès USB ou scan périodique n'est effectué.
Une carte absente est donc constatée au prochain appel. Les tentatives avant
émission d'une intention sont bornées, afin de ne pas bloquer indéfiniment le
Brain. Plusieurs appels Python sont sérialisés sur la même connexion ; fermer
le contrôleur attend la fin d'un appel en cours.

| Exception | Traitement |
|---|---|
| `EyesFirmwareError` | `ERR` complet, consulter `.code` et `.response` ; lien conservé |
| `EyesConnectionError` | Port absent, droits, déconnexion ou erreur E/S ; prochain appel reconnecte |
| `EyesTimeoutError` | Accusé absent/incomplet ; commande potentiellement exécutée, aucun rejeu |
| `EyesProtocolError` | Réponse inattendue, mauvaise version ou bannière absente ; lien fermé |
| `EyesResetError` | Bannière reçue pendant une commande : reset détecté, lien fermé |
| `EyesPortSelectionError` | Plusieurs ports candidats ; préciser la sélection |
| `EyesDependencyError` | Installer pySerial dans le bon environnement Python |
| `ValueError` | Commande ou configuration invalide ; pas d'accès matériel |

Les erreurs héritent de `EyesError` (`OSError`), sauf `ValueError`.
`EyesTimeoutError` est aussi un `TimeoutError`. Par exemple `ERR:NOT_STARTED`
demande un `start()` explicite ; ce n'est pas une preuve de déconnexion.
Une réponse est limitée à 64 octets et 16 lignes ; le lecteur reconstitue les
fragments avec une échéance monotone partagée sur toute la réponse.

`close()`, quitter un bloc `with`, Ctrl+C ou fermer le diagnostic **ne garantit
pas l'arrêt des animations**. Envoyer `stop()` et vérifier `OK:STOP` si l'on veut
désactiver les sorties. Une rupture USB peut rendre cet arrêt impossible ; aucun
watchdog matériel n'est ajouté par ce module. Même `STOP` n'est pas rejoué
automatiquement si son accusé est perdu.

## Simulation sans Arduino

```python
with EyesController(simulate=True, firmware_version="0.4") as eyes:
    assert eyes.get_status() == "STATUS:STOP"
    eyes.start()
    assert eyes.happy() == "OK:EXPR"
    eyes.blink()
    eyes.idle()
    eyes.stop()
```

Le même chemin de parsing et de validation utilise un transport mémoire.
La simulation couvre les modes, accusés et `ERR:NOT_STARTED` ; elle ne prétend
pas simuler la mécanique, les durées d'animation ou l'électronique. Une nouvelle
connexion simulée redémarre en STOP. pySerial n'est pas requis.

## Outil de diagnostic sur Raspberry Pi

Depuis le dépôt :

```bash
# Installer seulement pour le matériel, avec le Python système :
sudo apt-get install python3-serial

# Lister sans ouvrir :
python3 -m volpe.eyes_diagnostic --list

# Vérifier le lien et STATUS, sans START :
python3 -m volpe.eyes_diagnostic --port /dev/ttyACM0 --firmware 0.4

# Session manuelle conservant le même port :
python3 -m volpe.eyes_diagnostic --port /dev/ttyACM0 --firmware 0.4 --interactive

# Essai entièrement simulé :
python3 -m volpe.eyes_diagnostic --simulate --interactive

# Suite ordonnée sur une même connexion :
python3 -m volpe.eyes_diagnostic --simulate \
  --command START --command EXPR:HAPPY --command BLINK --command STOP
```

Dans la session : `STATUS`, `START`, `EXPR:HAPPY`, `BLINK`, `MODE:IDLE`, `STOP`,
`QUIT`. Les commandes saisies manuellement sont converties en majuscules et
validées. Une erreur est affichée sans fermer la session, permettant par exemple
de reconnecter le câble et retenter STATUS. `QUIT` n'envoie pas de STOP.
La procédure `START → expressions → STOP` n'est donc pas à remplacer par plusieurs
invocations isolées : chaque réouverture du port peut réinitialiser l'Uno.

Options supplémentaires : `--config /etc/volpe/pi-core.json`, `--port auto`,
`--vid 0x2341`, `--pid 0x0043`, `--serial-number ...`, `--boot-delay 3`,
`--timeout 1`, `--attempts 3`, `--verbose`. La ligne de commande surcharge
la configuration uniquement pour ce processus, sans écrire le JSON.
Sortie JSON par commande ; journaux sur stderr. Codes de sortie non interactifs :
0 succès, 2 configuration/transport/protocole, 3 ERR firmware, 130 interruption.
Une suite s'arrête à la première erreur ; la session interactive permet de corriger
et continuer, puis retourne 0 à QUIT/EOF.

Un seul processus doit détenir le port : fermer le moniteur série Arduino et
le diagnostic avant de confier le port au Brain. Sur Pi, le compte du service
doit appartenir au groupe `dialout` (déjà prévu dans l'unité `volpe-core`). Le
serveur HTTP du Brain ne reçoit aucune nouvelle route d'action matérielle.

## Tests et validation

Validation du 15 novembre 2026 sous Python 3.12.14 : **54 tests réussis**,
dont **33 dédiés aux yeux**, ainsi qu'un essai du diagnostic simulé
`START → EXPR:HAPPY → BLINK → STOP`. Analyse syntaxique Python 3.9 et
configuration JSON valides ; `git diff --check` sans erreur.

Référence du firmware V0.4 local examiné :
`yeux_meca/yeux_meca_volpe/yeux_meca_volpe.ino`, SHA-256
`5d4a5c673ce646bd32ed2d948e3b5b6f777f6af4e61d4277bee5267cfc8f3ef9`.
Ce fichier externe au clone GitHub n'est ni recopié ni modifié par ce module.

```bash
python3 -m unittest discover -s tests -p test_eyes.py -v
python3 -m unittest discover -s tests -v
```

Les tests injectent disparition/réapparition USB, changement de nom du port,
erreur d'ouverture/lecture/écriture, reset, perte d'accusé, fragments, réponses
invalides, profil incompatible, concurrence et erreurs firmware. Ils vérifient
l'absence de START implicite et de rejeu, la simulation, la configuration Brain
et les deux modes du diagnostic. Aucun matériel n'est activé par les tests.

La recette physique sur Pi/Uno reste à réaliser : validation des droits USB,
du délai de reset réel, du rebranchement et du mouvement des yeux. Les tests
logiciels ne constituent pas une validation mécanique.

Références : [API pySerial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html),
[découverte des ports USB](https://pyserial.readthedocs.io/en/latest/tools.html#serial.tools.list_ports).

## Exclusivité Linux

L'ouverture réelle utilise le verrou exclusif PySerial et `TIOCEXCL` sous Linux.
Le second interdit aussi une nouvelle ouverture par un programme qui ignore
le verrou coopératif, avant qu'il puisse changer DTR et redémarrer l'Uno.
Un processus privilégié peut contourner cette protection : ne pas lancer deux
contrôleurs root. Le diagnostic ne doit pas concurrencer le Brain ; arrêter le
nouveau Brain pour une session série indépendante, puis le relancer.
Un test avec pseudo-terminal Linux valide cette protection sans servo.
Le firmware conserve seul les canaux, limites et animations ; aucun réglage de
canal 3 n'est envoyé par le Raspberry.

## Démarrage des yeux autorisé

Après confirmation de l'utilisateur, le profil intégré utilise
`eyes_start_on_boot=true`. Le défaut distribué reste false : sans ce réglage,
aucun START n'est envoyé. Au lancement du service, le contrôleur vérifie le lien
puis envoie START une fois, ce qui entre en IDLE dans le firmware V0.4. Les yeux
bougeront donc aussi lors d'un redémarrage manuel du service Brain.
Un Arduino absent ou une erreur ne bloque pas le Brain. Aucune intention perdue
n'est rejouée, et une simple reconnexion ne renvoie pas START : après une
coupure USB, une commande explicite peut être nécessaire.
