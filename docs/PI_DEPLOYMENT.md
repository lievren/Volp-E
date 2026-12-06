# Déploiement progressif sur Raspberry Pi 3A+

Le déploiement vise le Pi 3A+ à 512 Mo, sans remplacer `/opt/volp-e` ni modifier
ses données, son réseau ou le firmware Eyes V0.4. Le premier lancement reste
manuel. Les nouvelles unités ne doivent être activées au démarrage qu'après
validation réelle de l'HDMI, de la mémoire et de la stabilité.

## État de la connexion et audit local

L'accès SSH à `volpe.local`, compte `renaud`, a été authentifié avec
vérification stricte de la clé hôte ; l'identité Pi 3A+ a été confirmée.
Aucune adresse IP n'a été supposée. L'audit réel
montre Bullseye ARM64, Python 3.9.2, 46 Go libres, environ 180 Mio de mémoire
disponible lors du relevé, et un framebuffer 720 × 576 sans session graphique.
Le mot de passe n'est pas stocké dans le code, les configurations ou l'archive.

Les modules actuels sont présents dans la copie de travail et ne sont pas encore
publiés dans Git. Un `git pull` sur le Pi ne suffirait donc pas à les installer.
L'archive de déploiement prend explicitement ces fichiers locaux, accompagnés
d'un manifeste d'empreintes. Une publication GitHub pourra ensuite servir de
source des mises à jour, après revue des changements.

**Ne pas utiliser `install.sh` ou `update.sh` pour cette migration.** Ils utilisent
notamment `rsync --delete`, remplacent des unités, activent les anciens services,
touchent au terminal et, pour l'installateur, à la cible de démarrage. Ils sont
conservés pour l'historique mais ne sont pas inclus dans la procédure nouvelle.

## Modules et compatibilité à vérifier

| Composant | Dépendances / communication | Premier essai |
| --- | --- | --- |
| Brain Core | Python 3.9+, API locale 127.0.0.1:8766 | Réponses texte locales |
| MemoryManager | SQLite standard, accès Python sous verrou | Base temporaire puis nouvelle base dédiée |
| OfflineController | Python standard, circuits texte/STT/TTS | Faux service, perte et retour simulés |
| AIProvider | Faux fournisseur ou HTTPX/WebSockets optionnels | Faux fournisseur, aucun appel payant |
| AudioManager | ALSA/espeak optionnels, VAD optionnel | Microphone et voix désactivés |
| BehaviorEngine | File et compteurs bornés, intentions Python | Événements simulés, initiatives désactivées |
| EyesController | PySerial, Uno USB, 9600 bauds | Simulation V0.4, aucun port réel ouvert |
| MouthEngine | Pygame 2/SDL2, socket Unix privé | Démo indépendante puis liaison au Brain |

Le code cible Python 3.9+. L'OS réel, son Python et son ABI ARM doivent être lus
sur le Pi. Il ne faut ni installer un nouveau Python par compilation ni migrer
l'OS pour contourner un échec sans examiner les conséquences sur le Coral et
les services existants.

PySerial 3.5, HTTPX 0.28.1 et WebSockets 15.0.1 possèdent des distributions
universelles Python, évitant une compilation ARM :
[PySerial](https://pypi.org/project/pyserial/3.5/#files),
[HTTPX](https://pypi.org/project/httpx/0.28.1/#files),
[WebSockets](https://pypi.org/project/websockets/15.0.1/#files).
Pygame sera pris en priorité dans le paquet natif de Raspberry Pi OS.
La version épinglée de [webrtcvad-wheels 2.0.14](https://pypi.org/project/webrtcvad-wheels/2.0.14/#files)
ne publie pas de roue Linux ARM dans ses fichiers de distribution : le microphone
reste coupé, et ce paquet n'est pas installé par le staging. Examiner un paquet
natif disponible ou une construction contrôlée seulement lors d'une étape audio
ultérieure. Ne pas laisser pip compiler automatiquement une dépendance.

Ne pas ajouter Vosk, Piper, OpenCV, PyCoral, TensorFlow, Chromium ou un LLM à cette
première installation. Les trois premiers moteurs vocaux/vision éventuels sont
facultatifs ; les paquets Coral déjà installés sont conservés sans modification.
Les nouvelles fonctions Brain/Mouth ne chargent aucun modèle de vision.

## 1. Inventaire distant en lecture seule

Depuis une session SSH authentifiée, transmettre ou exécuter `tools/pi_audit.py` :

```sh
python3 tools/pi_audit.py
```

Le rapport lit OS, architecture, version Python, disque, mémoire, USB, chemins
série stables, connecteurs HDMI, paquets natifs, sessions et états des unités
Volp-E. Il n'ouvre pas le port Arduino, ne lance pas d'inférence et ne lit pas
les valeurs des fichiers contenant les secrets. Les identifiants USB usuels du
Coral sont reconnus sans initialiser le périphérique ; leur présence ne prouve
pas à elle seule son fonctionnement en inférence.

Inspecter ensuite les unités effectives :

```sh
systemctl cat volpe-brain.service volpe-face-fb.service volpe-vision.service
systemctl cat volpe-core.service volpe-mouth.service
systemctl get-default
loginctl list-sessions
```

Ne pas copier publiquement les éventuels secrets présents dans des unités
personnalisées. Consigner les comptes, chemins, ports et dépendances, puis vérifier
la session graphique avec son propriétaire. Un SSH sans variable DISPLAY ne
prouve pas que le Pi n'a pas de session graphique.

Si Python est trop ancien, l'espace insuffisant, ou la mémoire trop faible avec
les services actifs, interrompre l'installation et présenter une proposition.
Ne pas désactiver la vision, changer les pilotes Coral ou installer un bureau
complet automatiquement.

## 2. Archive reproductible et transfert

Sur le PC, dans le dépôt :

```sh
python tools/package_embedded.py --output var/deployment/volpe-embedded-stage-01.tar.gz
```

Le fichier voisin `.sha256` et la sortie JSON identifient la livraison. L'archive
ne contient ni `.git`, secrets, bases utilisateur, environnements, caches, modèles
téléchargés ou fichiers CAD. Quelques anciens fichiers et 2,1 Mio de calques sont
gardés uniquement comme fixtures des tests de non-régression ; aucun ancien
installateur n'est exécuté. Les fins de ligne sont normalisées pour Linux.

Transférer avec `scp` vers un nouveau dossier appartenant au compte SSH confirmé.
Exemple PowerShell, en remplaçant la cible par les informations validées :

```powershell
$PiTarget = 'COMPTE@HOTE_CONFIRME'
ssh $PiTarget 'mkdir -p -m 700 ~/volpe-transfer'
scp .\var\deployment\volpe-embedded-stage-01.tar.gz "${PiTarget}:~/volpe-transfer/"
scp .\tools\pi_unpack.py "${PiTarget}:~/volpe-transfer/"
```

Sur le Pi, prendre le SHA-256 de confiance affiché sur le PC, puis :

```sh
install -d -m 700 "$HOME/volpe-embedded" "$HOME/volpe-embedded/releases"
python3 "$HOME/volpe-transfer/pi_unpack.py" \
  "$HOME/volpe-transfer/volpe-embedded-stage-01.tar.gz" \
  --destination "$HOME/volpe-embedded/releases/ID_LIVRAISON" \
  --sha256 SHA256_VALIDE_DU_PC
cd "$HOME/volpe-embedded/releases/ID_LIVRAISON"
python3 tools/package_embedded.py --verify .
```

L'extracteur refuse un dossier existant, un mauvais hash, les liens symboliques,
les chemins sortant du répertoire et les archives excessives. Il ne remplace
jamais `/opt/volp-e`. Le manifeste vérifie ensuite chaque fichier attendu.

## 3. Environnement isolé et configuration initiale

Vérifier les paquets déjà installés. Si nécessaire, examiner d'abord les effets :

```sh
sudo apt-get -s install --no-install-recommends python3-venv python3-pygame
```

Une installation additive minimale peut être réalisée après examen. Si apt
prévoit des suppressions, des changements de pilotes ou des mises à niveau
affectant les services existants, demander confirmation avant exécution.
Ne pas lancer `apt upgrade`, `autoremove` ou une migration d'OS.

Puis, comme utilisateur normal et depuis la livraison extraite :

```sh
python3 tools/pi_stage.py
```

Cet outil crée une `.venv` propre à cette livraison, avec accès contrôlé aux
paquets système pour réutiliser le Pygame/SDL natif. Les ajouts pip sont isolés
dans la venv et limités aux roues binaires. Il ne modifie pas le Python système.
Le partage des paquets natifs est volontaire ; la venv n'est pas hermétique aux
paquets apt. `--ai-dependencies` ajoute les transports HTTP/WebSocket, sans activer
le cloud ni transmettre de données.

Sur le Pi réellement audité, le paquet système fournit Pygame 1.9.6/SDL 1.2.
Il ne faut pas le remplacer. Utiliser la roue binaire ARM64 disponible dans la
nouvelle venv et sélectionner explicitement la sortie historique fbdev :

```sh
python3 tools/pi_stage.py --pygame-wheel --framebuffer --ai-dependencies
```

La [roue officielle Pygame 2.6.1 CPython 3.9 ARM64](https://pypi.org/project/pygame/2.6.1/#files)
évite de compiler SDL. Ces options ne démarrent aucun afficheur, n'activent
pas le cloud et ne changent pas la configuration de l'OS.

La configuration et les brouillons d'unités sont créés comme de nouveaux fichiers
privés sous `~/volpe-embedded`. Une configuration existante n'est pas écrasée.
La mémoire utilise une nouvelle base `state/brain.sqlite3`, distincte des données
historiques. Une migration/import de souvenirs existants restera une action
séparée, avec sauvegarde préalable.

Le profil de staging garde : IA locale, microphone coupé, sortie audio coupée,
mode silencieux, aucune initiative spontanée, aucune intention matérielle IA,
aucun port série configuré et aucun modèle local chargé. La publication Mouth
est préparée ; elle n'ouvre aucun écran ni aucun servo à elle seule.

Noter les chemins `python` et `configuration` de la sortie. Pour les étapes
suivantes, définir dans chaque terminal du Pi :

```sh
RELEASE="$HOME/volpe-embedded/releases/ID_LIVRAISON"
PY="$RELEASE/.venv/bin/python"
CFG="$HOME/volpe-embedded/config/pi-core-ID_LIVRAISON.json"
cd "$RELEASE"
```

## 4. Vérifications sans affichage ni matériel

```sh
"$PY" tools/pi_smoke.py --config "$CFG"
"$PY" -m unittest discover -s tests -p test_mouth.py -k real_unix_socket -v
"$PY" -m unittest discover -s tests -v
"$PY" -m volpe.eyes_diagnostic --config "$CFG" --simulate --firmware 0.4 --command STATUS
```

Le smoke test utilise une mémoire temporaire et un faux fournisseur. Toutes les
commandes des yeux, y compris START, sont alors **simulées**. Le vrai test Unix
exerce une liaison locale et un redémarrage de l'afficheur logique sans ouvrir
l'HDMI. La suite complète peut signaler des tests VAD manquants si ce composant
facultatif n'est pas installé : consigner ces skips, sans les appeler réussites.

## 5. Démo HDMI réelle

Depuis la session graphique autorisée sur le Pi :

```sh
"$PY" -m volpe.mouth_app --config "$CFG" --demo --windowed --size 800x480
```

Cette commande fenêtre n'est pas applicable au système réel actuellement sans
bureau. Après accord pour suspendre l'ancien affichage, utiliser plutôt :

```sh
"$PY" -m volpe.mouth_app --config "$CFG" --framebuffer --expressions --duration 24
```

Cette variante conserve le mode 720 × 576 existant. Elle ne nécessite ni X11,
ni Wayland, ni activation de KMS, ni modification du démarrage de l'OS.

Utiliser 1–8 pour les expressions, espace pour la conversation synthétique,
haut/bas pour l'ouverture et +/− pour la luminosité. Vérifier réellement sur
l'écran : cyan, noir, huit formes, transitions, centrage et absence d'autres
éléments du visage. Une capture sur PC ou un pilote SDL dummy ne valide pas l'HDMI.

Avant un essai plein écran, vérifier si `volpe-face-fb.service` est actif. S'il
l'est, présenter le remplacement temporaire et demander l'accord pour l'arrêter.
Le modèle Mouth refuse de le remplacer automatiquement. Si le Pi fonctionne
sans bureau, vérifier si son SDL natif supporte KMSDRM et les droits nécessaires.
Ne pas transformer l'OS en installation graphique pour contourner un échec sans
confirmation. Voir [le guide du rendu](MOUTH_ENGINE.md).

Mesurer pendant cinq minutes, puis avec les autres services autorisés actifs :

```sh
"$PY" -m volpe.mouth_app --config "$CFG" --demo --conversation \
  --size 800x480 --duration 300 --report "$HOME/volpe-embedded/mouth-pi.json"
```

Le rapport doit identifier le vrai modèle, la sortie effective et
`headless=false`. Pour fbdev, le pilote de rendu intermédiaire est `dummy`,
mais `output_backend` doit être `framebuffer`. Comparer 25, 20 et éventuellement 30 FPS. Ne pas retenir les
mesures Windows comme budget Raspberry.

## 6. Premier lancement intégré manuel

Après validation du rendu et des conflits, démarrer l'afficheur normal dans un
terminal du Pi, sans `--demo` :

```sh
"$PY" -m volpe.mouth_app --config "$CFG"
```

Dans un second terminal, mêmes variables et compte :

```sh
"$PY" -m volpe --config "$CFG"
```

Vérifier localement `/health`, `/network/state`, `/behavior/state` et un `/chat`
texte. Le port 8766 doit être libre ; sinon choisir un port de staging dans le
nouveau JSON, sans arrêter le service qui occupe déjà ce port.

```sh
curl http://127.0.0.1:8766/health
curl -H 'Content-Type: application/json' -d '{"text":"Bonjour","speak":false}' http://127.0.0.1:8766/chat
```

`mouth.connected` doit devenir vrai. Une réponse uniquement textuelle ne doit pas
simuler une voix : les états PROCESSING/THINKING utilisent thinking, et la phase
de lecture audio effective déclenche speaking. Les interruptions et la fin de
lecture reviennent à l'état standard. Les niveaux PCM et les émotions sont testés
sans servo ; l'audio matériel restera une étape ultérieure autorisée.

Fermer temporairement le Brain et vérifier le retour automatique de Mouth à
idle, puis relancer le Brain et vérifier le rétablissement du lien. Fermer puis
relancer l'afficheur pour le test inverse. Ne pas utiliser l'arrêt d'un ancien
service pour ces essais : seuls les nouveaux processus manuels sont concernés.

## 7. Arduino Uno, à brancher plus tard

Le port du profil reste vide tant que l'Uno est sur le PC. Sur le Pi, lister
sans ouvrir ni réinitialiser le périphérique :

```sh
"$PY" -m volpe.eyes_diagnostic --list
ls -l /dev/serial/by-id/
```

Après branchement, sélectionner le chemin réellement observé sous
`/dev/serial/by-id/`, et conserver 9600 bauds / firmware `0.4`. S'il n'existe pas,
utiliser VID/PID et numéro USB observés, avec refus d'une sélection ambiguë.
Ne pas coder `/dev/ttyACM0` en dur. L'ouverture USB peut réinitialiser l'Uno ; le
contrôleur attend son annonce de démarrage et ne transmet pas START implicitement.
Vérifier aussi les droits du périphérique et les groupes du compte. Un ajout au
groupe `dialout`, s'il est nécessaire, sera validé séparément ; ne pas rendre le
port accessible à tous avec un chmod global.

Premier test réel, après validation du branchement : STATUS uniquement. Puis
session interactive, avec validation manuelle avant tout mouvement :

```sh
"$PY" -m volpe.eyes_diagnostic --config "$CFG" \
  --port /dev/serial/by-id/CHEMIN_REEL --firmware 0.4 --interactive
```

Commandes disponibles à saisir séparément : STATUS, START, MODE:IDLE, EXPR:HAPPY,
LOOK:LEFT, LOOK:RIGHT, STOP. Ne pas envoyer cette séquence automatiquement.
Le firmware V0.4 conserve toutes les animations et limites mécaniques ; aucun
téléversement ni calibrage n'est nécessaire. Le mode simulé reste disponible.

## 8. Ressources et stabilité

Relever les PID des deux nouveaux processus, puis :

```sh
"$PY" tools/pi_monitor.py --pids PID_BRAIN PID_MOUTH --duration 300 \
  --output "$HOME/volpe-embedded/resources-pi.json"
```

Le collecteur agrège RSS début/fin/pic, CPU maximal par cœur, nombre de threads,
processus disparus et minimum de mémoire disponible système. Il ne conserve pas
les arguments ou l'historique de chaque échantillon. Faire ensuite un essai long
de quatre heures et inspecter aussi les erreurs et événements OOM du système.
Choisir la résolution/FPS d'après ces mesures et conserver de la marge pour l'OS.
Ne pas appliquer une limite mémoire arbitraire susceptible de tuer un service
avant d'avoir observé sa consommation.

Ne pas charger simultanément les moteurs vocaux locaux ou la vision pour le
premier essai. S'ils tournent déjà, mesurer leur contribution puis demander
confirmation avant de les suspendre. Le Coral reste connecté, sans nouveau
pilote ou inférence imposés par cette migration.

## 9. systemd après revue, sans activation automatique

`pi_stage.py` produit deux brouillons utilisant la venv, les chemins séparés et
le compte connecté : core après le réseau local et l'unité Mouth, Mouth après
le gestionnaire d'affichage et l'ouverture des sessions. Éviter une unité à la
fois `After=graphical.target` et voulue par cette cible, qui peut créer une boucle
d'ordonnancement. SDL doit encore vérifier la disponibilité effective de la session.
Un problème de bouche ne bloque pas le Brain grâce à l'IPC
reconnectable. Les services redémarrent sur erreur et journalisent leur activité.
Pour le backend framebuffer du Pi réel, la bouche dépend seulement de
`systemd-user-sessions.service` et pourra être rattachée à `multi-user.target` :
elle ne doit pas attendre une cible graphique qui n'est jamais démarrée sur ce Pi.

Examiner les brouillons, renseigner l'environnement graphique réel dans
`~/volpe-embedded/config/mouth.env` et lancer `systemd-analyze verify` avant de
les installer. Ils seront installés sous de **nouveaux noms**
`volpe-embedded-core.service` / `volpe-embedded-mouth.service`, sans remplacer
les anciens fichiers. Leur installation et le basculement de l'affichage seront
soumis à la revue des conséquences sur le Pi.

Ne pas exécuter `systemctl enable` à cette étape. Un `systemctl start` manuel
peut ensuite vérifier les unités installées, après accord sur le rendu existant.
Activer au démarrage et redémarrer le Pi sont des étapes séparées à confirmer
seulement après réussite du lancement complet, contrôle de la mémoire, et
préparation d'un retour aux anciennes unités.

## 10. Mises à jour depuis GitHub

Après publication approuvée de ces nouveaux fichiers, cloner une révision
précise de `https://github.com/lievren/Volp-E.git` dans un nouveau dossier source.
Générer une nouvelle archive avec `package_embedded.py`, transférer, vérifier et
stager sous un nouveau répertoire `releases/ID`. Ne pas faire un pull dans
`/opt/volp-e` ni lancer l'ancien `update.sh`.

La nouvelle livraison reçoit sa venv et un nouveau JSON de revue. Conserver la
configuration de production et les bases utilisateur séparées. Après test manuel,
les chemins des nouvelles unités peuvent être basculés vers la livraison validée.
Les anciennes livraisons restent disponibles pour revenir au code précédent ;
une base migrée exige aussi une sauvegarde compatible pour un retour en arrière.
Une mise à jour ne déclenche jamais de nouvelle requête IA ou commande servo
en attente.

## Critères de fin

Le déploiement ne sera déclaré terminé qu'après audit distant enregistré,
installation réelle, test Unix Linux réussi, validation visuelle des huit
expressions sur le HDMI, mesures CPU/RAM, lancement intégré sans PC Brain et
test de stabilité. Le firmware et les données historiques doivent rester intacts.
Le test Arduino réel restera explicitement « en attente de branchement » tant
que l'Uno n'est pas connecté et que les mouvements ne sont pas validés.
