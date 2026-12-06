# MouthEngine V0.1 — LED Matrix Engine

La cible est le **Raspberry Pi 3A+ avec 512 Mo de RAM**. Son écran HDMI 5 pouces
affiche exclusivement la bouche. Les yeux restent animés par l'Arduino/PCA9685 ;
MouthEngine ne commande aucun servo et n'utilise pas le Coral.

La V0.1 fournit huit expressions cyan sur noir, une API Python, un affichage
Pygame/SDL2 indépendant et une démo sur ordinateur. La publication depuis le
Brain est désactivée par défaut. Aucun service n'est installé, activé ou arrêté
par cette livraison.

## Analyse de l'existant et choix du rendu

`face/fb_face.py` dessine un visage complet dans `/dev/fb0`, charge des images
d'yeux et de bouche et interroge l'ancien Brain par HTTP. Le service
`volpe-face-fb.service` s'exécute sans compte dédié et lance ce rendu historique.
Il est conservé, mais ne constitue pas le nouveau moteur de bouche : il
afficherait des yeux supplémentaires et imposerait des images plein écran.

Le Brain Embedded possède déjà les états conversationnels, les intentions
émotionnelles et les phases audio préparation/lecture/repos. Ces informations
sont réutilisées. Aucun nouveau serveur réseau, modèle, acquisition audio ou
gestionnaire de conversation n'est ajouté.

Pygame 2/SDL2 est choisi pour son affichage natif plein écran, sa disponibilité
sur Linux et son mode fenêtre sur ordinateur. Le rendu utilise une petite
surface logique et 32 sprites de LED créés au démarrage ; il ne charge aucune
image. Seul `pygame.display` est initialisé : pas de mixer audio, caméra ou
police dans le processus d'affichage. Les appels suivent les documentations
[display](https://www.pygame.org/docs/ref/display.html),
[Surface](https://www.pygame.org/docs/ref/surface.html) et
[Clock](https://www.pygame.org/docs/ref/time.html).

Le rythme utilise `Clock.tick`, pas une boucle d'attente active. 30 FPS est une
consigne configurable, pas une garantie matérielle. Le Brain n'importe jamais
Pygame ; seule l'application d'affichage en a besoin.

## Sortie framebuffer pour le Pi Bullseye réellement audité

Le Pi embarqué utilise un framebuffer historique 32 bits `/dev/fb0`, 720 × 576,
sans bureau X11/Wayland ni périphérique DRM. La sortie optionnelle
`--framebuffer` (ou `mouth.backend="framebuffer"`) garde cette configuration.
Elle dessine avec Pygame 2 hors écran, puis copie les pixels natifs vers fbdev
avec mmap, sans boucle Python par pixel et sans installer de bureau.

Le pilote SDL intermédiaire est alors `dummy`, mais le champ de mesure
`output_backend="framebuffer"` identifie la véritable sortie physique et
`headless=false`. Avec `--headless`, aucune sortie framebuffer n'est ouverte.
La géométrie, le stride et les masques couleur sont validés par ioctl avant
toute écriture ; seuls les formats 32 bits RGB/BGR reconnus sont acceptés.
La résolution physique existante n'est pas modifiée.

L'ancien service framebuffer doit être arrêté **après accord de l'utilisateur**
pour cet essai : le contrôle anti-conflit reste actif. `--expressions` fait
défiler les huit états à distance, sans clavier sur le Pi. `--snapshot FICHIER`
enregistre la dernière image rendue pour le contrôle logiciel.

```sh
python -m volpe.mouth_app --config PROFIL --framebuffer --expressions --duration 24
```

Pygame 1.9.6 fourni par ce Bullseye est conservé pour l'installation historique.
Une roue Pygame 2.6.1 CPython 3.9 ARM64 est installable uniquement dans la nouvelle
venv via `pi_stage.py --pygame-wheel --framebuffer`, sans changer les paquets
système ni compiler SDL. Les autres machines peuvent garder le rendu SDL natif.

## Moteur et expressions

`volpe.mouth.MouthEngine` est un modèle Python indépendant du matériel graphique.
La matrice par défaut contient 24 × 12 LED. Les motifs sont des masques calculés,
avec intensité interpolée, points circulaires et halo discret. Les pixels
éteints restent noirs ; aucune partie d'œil, menu, texte ou bouton n'est dessinée.
La matrice est centrée et conserve ses proportions, avec 12 % de marge minimale.

| État | Forme et mouvement |
| --- | --- |
| `idle` | Petit sourire, très faible variation de luminosité |
| `listening` | Ligne attentive presque immobile, légère activation initiale |
| `thinking` | Courbe calme, variation lumineuse lente |
| `speaking` | Neuf motifs d'ouverture interpolés, pilotés par le niveau |
| `happy` | Sourire ample, courte variation à l'activation |
| `surprised` | O accentué |
| `tired` | Ligne aplatie, respiration lumineuse lente |
| `curious` | Courbe asymétrique légèrement relevée |

Les quatre premiers états sont des états standard. Les quatre émotions sont
temporaires (1,5 seconde par défaut, jusqu'à 10 secondes sur demande). Leur
expiration ramène à l'état standard précédent. La parole reste prioritaire ;
une émotion ne maintient pas la bouche ouverte après la fin d'une réponse.
Les changements d'état standard annulent l'émotion en cours. Un heartbeat IPC
ne renouvelle ni son délai ni son animation.

## API Python directe

```python
from volpe.mouth import MouthEngine

mouth = MouthEngine()
mouth.set_state("listening")
mouth.set_state("thinking")
mouth.set_state("speaking")
mouth.set_level(0.7)
mouth.set_level(0.0)       # fermeture progressive, pas d'animation aléatoire
mouth.set_brightness(0.6)
mouth.set_state("idle")
mouth.set_state("happy", duration=1.2)

pixels = mouth.step()     # tuple d'intensités, ordre ligne par ligne
```

Les appels de contrôle sont protégés par un verrou et ne réalisent aucune
entrée/sortie. `step()` est appelé par la boucle graphique. Les noms d'état
acceptent les majuscules. Les niveaux et la luminosité doivent être des nombres
finis compris entre 0 et 1 ; une valeur invalide est refusée.

L'ouverture et la fermeture sont lissées par des constantes de temps distinctes,
indépendantes de la fréquence d'affichage. Un échantillon réel à zéro ferme la
bouche. Après 250 ms sans nouvel échantillon, le niveau cible revient à zéro.
Une fois des niveaux réels reçus dans une session de parole, l'animation de
secours ne reprend jamais à leur place.

Sans aucune valeur audio, `speaking_fallback=true` autorise une oscillation
déterministe modérée pendant la phase de lecture. Elle permet au TTS local
`espeak-ng` existant, qui ne fournit pas son PCM, d'animer la bouche. Elle
**n'identifie pas les silences internes du son**. Fixer `speaking_fallback=false`
pour rester fermé tant qu'aucun niveau réel n'est disponible. Il n'y a aucune
synchronisation phonétique dans cette version.

## Intégration au Brain Embedded

Les correspondances IDLE → idle, LISTENING → listening, PROCESSING/THINKING →
thinking et RESPONDING → speaking sont disponibles dans `brain_mouth_state()`.
Dans le Brain réel, la phase audio précise ce dernier cas : préparation TTS →
thinking, lecture effective → speaking, repos audio → état normal. Une réponse
purement textuelle ne déclenche pas de parole simulée. Le VAD existant fournit
une indication d'écoute ; aucun second microphone ni nouveau modèle n'est lancé.

AudioManager conserve son observateur BehaviorEngine et expose aussi un
observateur de niveau. Pour les extraits PCM déjà disponibles (TTS cloud et WAV
locaux), une enveloppe RMS bornée est calculée par fenêtres de 20 ms, puis
échantillonnée pendant la supervision du lecteur, environ toutes les 100 ms.
Les silences produisent zéro. La fin, l'interruption et le mode silencieux
ramènent la bouche à l'état normal.

Ce suivi est basé sur l'horloge du processus `aplay`, pas sur le retour matériel
du DAC : une latence audio système peut décaler légèrement le mouvement.
L'interface `set_level()` pourra recevoir plus tard une horloge de lecture plus
précise sans changer le moteur. Aucun PCM ni contenu de conversation n'est
envoyé au processus graphique : seulement état, niveau, luminosité et échéances.

Pour un usage personnalisé avec un autre lecteur :

```python
audio.set_level_observer(mouth.set_level)
# Appeler mouth.set_state("speaking") au début de la lecture effective,
# fournir les niveaux au fil de la lecture, puis mouth.set_state("idle").
```

Pour activer le client dans le service Brain, ajouter/ajuster la section `mouth`
du même `/etc/volpe/pi-core.json` que celle lue par l'afficheur :

```json
{
  "mouth": {
    "enabled": true,
    "socket_path": "/run/volpe-mouth/control.sock",
    "columns": 24,
    "rows": 12,
    "fps": 30,
    "width": 0,
    "height": 0,
    "brightness": 0.8,
    "speaking_fallback": true
  }
}
```

Ce fragment complète la configuration existante ; il ne la remplace pas.
`enabled` active seulement le client Brain, jamais le service d'affichage.
En Python, `BrainCore.from_config()` prépare le client ; `core.start_mouth()`
démarre sa publication. Le lancement serveur habituel `python3 -m volpe` le fait
automatiquement lorsque le client est configuré. `/health` indique si le client
est activé et lié à l'afficheur.

## IPC, reconnexion et panne

`MouthClient` possède la même API de contrôle et publie le dernier état dans un
socket Unix de type flux. Aucun port TCP/HTTP n'est ouvert. Un seul worker
regroupe les mises à jour, jusqu'à 30 envois par seconde, avec un heartbeat de
500 ms. Il n'y a pas de file d'animations ni de rejeu d'anciennes expressions.

Le répertoire du socket doit appartenir au même utilisateur que les deux
processus, être privé (0700), et le socket lui-même est créé en 0600. Un chemin
occupé par un fichier ordinaire ou un autre afficheur actif est refusé.
Le chemin explicite du JSON est utilisé ; sans chemin, l'API directe utilise
`$XDG_RUNTIME_DIR/volpe-mouth/control.sock` (ou `/run/user/UID/...`).

Les paquets sont limités à 1 Kio, validés et numérotés. Un ancien numéro est
ignoré ; une reconnexion rétablit seulement l'état courant, avec les échéances
originales des émotions et niveaux. Après 1,5 seconde sans état valide, ou à la
fermeture du lien, l'afficheur revient progressivement à idle. Le client retente
la liaison après une seconde, sans bloquer une conversation. Un crash de
l'afficheur n'annule pas le son, les yeux ou la mémoire.

Sous Windows, utiliser la démo directe : cette distribution Python ne possède
pas AF_UNIX. Les tests utilisent une connexion de boucle locale injectée pour
valider le protocole ; le vrai cycle de socket Unix dispose d'un test Linux dédié.

## Installation et démonstration

Sur Raspberry Pi OS, installer Pygame dans l'environnement utilisé par le
service. Le paquet système évite une compilation locale :

```sh
sudo apt install python3-pygame
cd /opt/volp-e
python3 -m volpe.mouth_app --demo --conversation
```

Sur ordinateur, dans un environnement Python :

```sh
python -m pip install -r requirements-mouth.txt
python -m volpe.mouth_app --demo --windowed --size 800x480
```

La démo est indépendante du Brain, du réseau, du Coral et des yeux. Elle ne
capture ni ne joue aucun son. Ses commandes ne sont affichées que dans les logs :

| Touche | Action |
| --- | --- |
| 1 / 2 / 3 / 4 | idle / listening / thinking / speaking |
| 5 / 6 / 7 / 8 | happy / surprised / tired / curious |
| Espace | Conversation synthétique, avec silences, répétée en boucle |
| Flèches haut / bas | Niveau d'ouverture de démonstration |
| + / − | Luminosité |
| Échap | Arrêt propre |

Le niveau choisi manuellement est entretenu par la démo pour être observable ;
en production, des niveaux manquants expirent réellement. Le plein écran est le
mode normal ; `--windowed` est réservé au développement. `--fps 20` réduit la
fréquence. `--size 800x480` fixe une résolution demandée ; sinon la résolution
courante du moniteur sélectionné est utilisée. `display_index` choisit l'écran.
Le système graphique doit également être configuré à la résolution HDMI voulue.

## Démarrage automatique, après vérification du Pi

Le modèle `systemd/volpe-mouth.service` est livré **non installé et non activé**.
Il ne contient aucune dépendance au PC et ne modifie pas les unités existantes.
L'afficheur refuse de démarrer en plein écran si `volpe-face-fb.service` est actif
(sortie 78, sans boucle de redémarrage). Il ne l'arrête jamais automatiquement.
Ce contrôle ne détecte pas un ancien rendu lancé manuellement hors systemd.

Avant toute activation sur le robot, vérifier les unités réellement utilisées :

```sh
systemctl cat volpe-face-fb.service volpe-core.service
systemctl status volpe-face-fb.service volpe-core.service
id
echo "$XDG_SESSION_TYPE $DISPLAY $WAYLAND_DISPLAY $XDG_RUNTIME_DIR"
getent group video render
```

Choisir explicitement quel afficheur utilise l'écran. Pour la bouche seule,
arrêter l'ancien rendu après cette vérification et conserver son unité pour
pouvoir revenir en arrière. Ne pas lancer deux afficheurs sur le même HDMI.

Le modèle s'exécute comme `volpe`, crée `/run/volpe-mouth` avec le bon propriétaire
et envoie ses journaux au journal systemd. Le compte du Brain et de l'afficheur
doit être identique. Avec X11/Wayland, il doit aussi avoir accès à la session
graphique. Adapter le compte et les droits des données si le bureau existant
utilise un autre utilisateur ; ne pas simplement ouvrir les permissions du socket.

Configurer `/etc/volpe/mouth.env` d'après cette session réelle, par exemple
`DISPLAY` et `XAUTHORITY` pour X11, ou `XDG_RUNTIME_DIR` et `WAYLAND_DISPLAY` pour
Wayland. Ne pas deviner les chemins d'authentification. SDL choisit son pilote ;
la disponibilité de `graphical.target` seule ne prouve pas qu'une session est
authentifiée ou qu'un écran est prêt.

Sur Raspberry Pi OS Lite, un pilote SDL2 KMSDRM peut éviter un bureau complet si
la construction SDL, les droits DRM et le terminal local le permettent. Le
service peut alors nécessiter un terminal dédié et une configuration de siège.
Ce chemin n'est pas présumé fonctionnel sur le Pi : le vérifier avant d'installer
l'unité. Le modèle n'impose ni X11 ni un nouveau bureau lourd.

Après essai manuel concluant et revue des conflits, installer le modèle puis
le démarrer pour un essai supervisé :

```sh
sudo install -m 644 systemd/volpe-mouth.service /etc/systemd/system/volpe-mouth.service
sudo systemctl daemon-reload
sudo systemctl start volpe-mouth.service
journalctl -u volpe-mouth.service -f
```

N'activer le démarrage automatique (`systemctl enable volpe-mouth.service`)
qu'après vérification de l'écran, de la session, du retour après crash et du
retour au fonctionnement normal. L'unité réessaie après trois secondes en cas
d'erreur SDL ou d'écran indisponible et libère ses ressources à SIGTERM.
Tester aussi un débranchement/rebranchement HDMI : selon le pilote, SDL peut
conserver une surface pendant la déconnexion et la réafficher au retour, ou
échouer et laisser systemd relancer le processus. Ce comportement reste à valider
sur l'écran réel. Les erreurs ne sont jamais dessinées sur la bouche.

## Mesure des performances sur le Pi 3A+

Le budget d'affichage est borné à 1 920 × 1 080 pixels. Préférer la résolution
native utile du petit écran, par exemple 800 × 480, plutôt qu'un bureau 4K.
Les 32 sprites, la grille logique et la surface mise à l'échelle sont réutilisés.
À 800 × 480 et 24 × 12 LED, leur cache représente environ 1,2 Mio, **hors** SDL,
interpréteur, surface de l'écran, buffers du pilote et autres services.

La mesure réelle du Pi n'a pas été effectuée depuis cet environnement Windows.
Un essai local de 20 s en SDL `dummy`, 800 × 480, a mesuré environ 29,8 FPS ;
il valide seulement le fonctionnement logiciel de cet ordinateur et ne permet
pas d'estimer les FPS ou la RAM du Pi.

Lancer sur le robot, d'abord seul puis avec le Brain, l'audio et la vision actifs :

```sh
python3 -m volpe.mouth_app --demo --conversation --size 800x480 --duration 300 --report /tmp/mouth-pi.json
python3 -m volpe.mouth_app --demo --conversation --fps 20 --duration 300 --report /tmp/mouth-pi-20fps.json
```

Les rapports contiennent modèle matériel, pilote SDL, résolution effective,
FPS mesurés, CPU en pourcentage d'un cœur, temps de rendu moyen/max/p95 approximé,
trames longues et RSS Linux de départ/fin/pic échantillonné. Aucun historique de
trames ou contenu audio n'est accumulé. Les fenêtres de mesure incluent le coût
des changements d'état ; le p95 est un histogramme fixe, avec une classe de
dépassement à 101 ms. Le RSS est celui de l'afficheur, pas celui du robot complet.

Pour plusieurs heures, utiliser `--duration 14400` et comparer les journaux
`mouth_metrics` émis chaque minute avec la mémoire totale disponible et le
comportement des autres services. `--headless` utilise le pilote fictif et ne
mesure pas l'HDMI. Il n'y a aucune adaptation automatique qui prétend garantir
30 FPS : réduire explicitement la fréquence ou la résolution d'après ces mesures.

## Tests et fichiers

```sh
python3 -m unittest discover -s tests -p 'test_mouth.py' -v
python3 -m unittest discover -s tests -v
```

Les tests couvrent états, transitions, zéro audio, expiration des niveaux,
émotions temporaires, luminosité, protocole borné, ordre des paquets, perte du
lien, reprise, intégration au Brain, rendu sans écran physique et huit heures
accélérées sans accumulation d'historique. L'essai accéléré ne constitue pas une
mesure de fuite native SDL pendant huit heures réelles : utiliser le suivi RSS
sur le Pi pour cette validation. Les tests graphiques sont facultatifs sans
Pygame ; le Brain continue à fonctionner sans cette dépendance.

| Fichiers | Rôle |
| --- | --- |
| `volpe/mouth.py`, `mouth_settings.py`, `mouth_patterns.py` | API, transitions, paramètres et motifs |
| `volpe/mouth_render.py` | Rendu LED Pygame/SDL2 |
| `volpe/mouth_ipc.py` | Client Python, socket Unix, heartbeat et récupération |
| `volpe/mouth_audio.py`, `mouth_metrics.py` | Enveloppe PCM et mesures bornées |
| `volpe/mouth_app.py` | Afficheur, démonstration et benchmark |
| `volpe/core.py`, `audio.py`, `config.py`, `__main__.py` | Réutilisation des états et phases existants |
| `config/pi-core.json` | Section de configuration centrale `mouth` |
| `systemd/volpe-mouth.service` | Modèle d'unité, non activé |
| `requirements-mouth.txt` | Pygame >= 2.1 et < 3, dépendance d'affichage optionnelle |
| `tests/test_mouth.py` | Tests sans robot et test Unix spécifique Linux |
| `README.md`, `PI_CORE_MIGRATION.md`, `MEMORY_OFFLINE.md` | Documentation et correction de la cible matérielle |

Le moteur ne remplace ni ne supprime `face/fb_face.py`. Aucun fichier Arduino,
calibrage PCA9685, composant ESP32 ou pilote Coral n'a été modifié.

## Orientation de l'écran

Le réglage mouth.rotation accepte 0 (défaut) ou 180 degrés pour un écran monté tête en bas. Il transforme uniquement les positions des LED dans le rendu, sans changer les expressions, le framebuffer système ou les autres modules. Redémarrer seulement l'afficheur après modification.
