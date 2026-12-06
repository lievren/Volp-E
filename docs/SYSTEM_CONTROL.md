# Panneau de contrôle — redémarrages

Quatrième onglet Companion. Commandes : Raspberry Pi, Brain Embedded,
MouthEngine, Vision/Coral et passerelle mobile. AudioManager, AIProvider,
MemoryManager, OfflineController, BehaviorEngine et contrôleurs des yeux partagent
Core : leur redémarrage est celui du Brain, sans processus artificiels ajoutés.

## Sécurité et confirmations

Les commandes ne sont accessibles que sur la passerelle HTTPS, après association,
vérification Origin et CSRF. L'API Core non authentifiée sur loopback n'expose
aucun POST de redémarrage. Son onglet renvoie vers l'interface HTTPS associée.
Chaque action exige une confirmation. Pi, Brain et Vision exigent aussi la
confirmation explicite que l'alimentation des servos est coupée : ces opérations
peuvent réinitialiser leurs liaisons USB. Le logiciel ne mesure pas cette coupure.
Mouth/Mobile ne nécessitent pas cette confirmation physique.

Redémarrer Core ou le Pi coupe la conversation et perd son contexte temporaire
en RAM ; mémoire SQLite et compteurs API sont conservés. Les profils déployés
gardent micro, initiatives, START et suivi au démarrage désactivés. La reprise
d'interaction reste explicite. Un écran noir bref est attendu au redémarrage
MouthEngine ; le téléphone se reconnecte après une coupure de passerelle/Pi.

Les contrôles restent accessibles quand Core est indisponible : la passerelle
gère directement `/system/state` et `/system/control`, sans relais vers Core.
Elle réserve des travailleurs aux contrôles/authentifications en limitant à trois
les requêtes Core simultanées (pool borné de six, sans fuite de threads).
L'onglet de contrôle a son propre polling, indépendant des lectures Core lentes.

## Relais système minimal

Une socket Unix systemd, réservée au compte du robot, active un processus court
uniquement à la demande. Aucun nouveau port réseau ou processus permanent.
Le code exécuté comme root est copié, après accord du propriétaire, dans
`/usr/local/lib/volpe-control/control.py`, root:root 0755, interpréteur Python isolé
`-I`. Il n'importe aucun code du dépôt modifiable par l'utilisateur.

`volpe-control.socket` : permissions 0660, groupe du robot, quatre connexions
maximum. `volpe-control@.service` : durée six secondes, mémoire 40 Mo, accès
domiciles interdit, système de fichiers en lecture seule sauf son état privé,
AF_UNIX seulement, aucun ajout de capacité. L'identité Unix du client est vérifiée
par SO_PEERCRED et `/etc/volpe-control.json`, root:root 0644 ; le client vérifie
que son interlocuteur est root. Aucun sudo général n'est accordé à l'application.

Le relais refuse les opérations/champs/cibles libres. Seuls cinq noms fixes sont
convertis en commandes `systemctl` fixes, exécutées sans shell. Aucun script,
chemin de fichier, commande série ou firmware ne peut être fourni par le client.
Le protocole est limité à 2048 octets ; la réponse à 32768 côté client.

L'action est programmée trois secondes après acceptation par un timer systemd
indépendant du service redémarré. SQLite privé `/var/lib/volpe-control` conserve
au plus 50 actions, sans texte de conversation ni secrets. Une demande identique
conserve son identifiant lors d'un nouvel essai et n'est pas exécutée deux fois
tant qu'elle reste dans cet historique. Une seule action en attente à la fois,
trois demandes par minute maximum. Aucun POST ambigu n'est automatiquement rejoué.
Les états expirent sans exécution tardive. Un reboot est déclaré terminé seulement
après changement du boot_id. « Commande terminée » ne garantit pas la santé du
module : consulter aussi État du robot.

## Installation explicitement approuvée

Depuis la release vérifiée :

```sh
sudo /usr/bin/python3 -I tools/pi_install_system_control.py --user renaud
```

L'installateur refuse de remplacer une installation différente et une arborescence
de helper non sûre. Il installe les deux unités et active seulement la socket.
Il ne redémarre ni Pi ni module. Les fichiers privés de l'IA, configurations
matérielles, données et services existants restent conservés. Désactivation :
`sudo systemctl disable --now volpe-control.socket` ; conserver l'état SQLite pour
audit. L'installation des droits système et tout essai réel attendent l'accord
du propriétaire. Les tests utilisent de faux runners, jamais les services réels.

Le cache PWA est versionné et rafraîchit uniquement les ressources statiques.
Les réponses d'authentification, commandes, états et historiques ne sont jamais
mis en cache par le service worker.
