# Audit système — 23 décembre 2026

Audit via SSH du robot réel et inspection du dépôt ; branche `codex/volpe-audit-optimization`, base GitHub/main `43542b6`. Les valeurs historiques des documents de déploiement restent datées ; la présente baseline et HARDWARE-BASELINE.md décrivent l'état mesuré aujourd'hui.

## Résultats et priorités

| Niveau | Constat | Mesure / décision |
|---|---|---|
| Rouge | Vision Coral indisponible | Dernière image vieille d'environ 17 jours ; 56 808 redémarrages au premier relevé. `LibUsbDataOutCallback`, erreur USB 2, ABRT. L'USB est présent, l'inférence actuelle ne fonctionne pas. |
| Orange | OS et Python anciens | Debian 11/Python 3.9.2, contraintes PyCoral. Pas de migration sur la seule SD ; préparer carte de secours et restauration complète. |
| Orange | Pression mémoire/swap | 357,5 Mio visibles ; 155,2–201,8 Mio disponibles sur six relevés ; ~95 Mio de swap sur fichier. Ce n'est pas une preuve de fuite. |
| Jaune | Journaux volumineux | Environ 4 Gio persistants ; boucle de crash à contenir. Aucun journal supprimé. |
| Jaune | Thermique historique | 50,5–51,5 °C au relevé ; `get_throttled=0x80000` signale un ancien seuil thermique, pas une sous-tension active. |
| Vert | Core, bouche et mobile stables | NRestarts=0 au relevé, services actifs depuis le 6 décembre. Pas de PC Brain requis. |
| Vert | Calibration préservée | V0.14, six servos, deux axes. Aucun firmware ni essai mécanique pendant cet audit. |
| Vert | Sauvegarde préalable | Archive privée + neuf copies SQLite cohérentes, quick_check réussi. |

Interprétation des bits thermiques : [documentation Raspberry Pi](https://www.raspberrypi.com/documentation/computers/os.html). Aucun bit de sous-tension active observé, aucune erreur de système de fichiers dans la fenêtre kernel examinée ; cela ne prouve pas l'état physique de la SD ni un fsck complet. Pas de fsck sur système monté.

CPU global observé au repos : 6,4–19 %, médiane 10,2 %, avec vision en boucle. Bouche : **24,919 FPS mesurés sur une fenêtre récente de 60,035 s**, par différence des compteurs du renderer actif, sans le redémarrer. RSS ponctuels : Core ~25 Mio, bouche ~9 Mio, mobile ~13 Mio ; des pages sont swappées, ne pas comparer ces RSS aux mesures anciennes sans swap. Démarrage courant : 21,543 s selon systemd-analyze. Disque ~46 Gio libres sur 58 Gio. Une mesure ponctuelle sur 10 s donne **21,6 Kio/s** d'écritures SD ; elle ne représente pas une endurance de carte ni une journée de dialogue.

## Architecture réelle

```mermaid
flowchart LR
 Phone[PC ou téléphone HTTPS :9443] --> Mobile[Gateway Python authentifié]
 Mobile --> Core[Core Python :8766 loopback]
 Mobile --> Root[Relais système Unix privilégié limité]
 Core --> Memory[SQLite mémoire / budgets]
 Core --> AI[Cloud STT / conversation]
 Core --> Audio[ALSA USB + eSpeak / jack]
 Core --> Eyes[EyesController série unique]
 Eyes --> Uno[Uno V0.14 / PCA9685 / 6 servos]
 Core <-->|socket Unix privé| Mouth[Pygame SDL / HDMI 180°]
 Vision[Caméra + PyCoral existant] -->|intentions de personnes| Core
 Core --> Behavior[BehaviorEngine / priorités]
 Root --> Units[systemd unités autorisées]
```

Core/mobile : release `53342f197ae40acb3e3b`, manifeste intègre, export de travail basé sur `afc5c8d`. Bouche `c87e3d58705c9ec26eff`, vision `a4d938bce69100a8e495`. Les releases ne sont pas des checkouts ; pas de git pull exécuté sur production. La bouche garde son interpréteur existant (environnement situé dans une autre release référencée) : ne pas supprimer les releases en supposant qu'elles sont inutilisées.

Core isolé `environments/core-py39-20261206`, sans paquets système de vision. Dépendances : standard library/SQLite, pyserial, HTTPX et dépendances, WebRTC VAD ; Mouth possède Pygame/SDL ; vision conserve PyCoral/TFLite et son modèle EdgeTPU MobileNet SSD 300×300. Aucun modèle LLM local ni deuxième inférence ajouté. Le modèle est chargé au démarrage du processus vision ; les rechargements répétés proviennent actuellement de ses crashes.

Les anciennes unités Brain, Vision et framebuffer sont désactivées et inactives. Le code desktop et les anciens scripts restent conservés, car certains sont fixtures de tests et outils historiques. Ne pas utiliser l'ancien install/update avec rsync --delete. Pas de suppression automatique des imports suspects : l'audit AST est heuristique et signale surtout les tests. Les files audio/événements, l'historique, les traces et les niveaux de bouche sont bornés. Un relevé court ne certifie pas l'absence de fuite sur plusieurs jours.

## Corrections

- Indicateur de fraîcheur vision explicite ; FPS, détection et inférence anciennes ne sont plus présentées comme actuelles.
- Nombre de redémarrages et sous-état systemd visibles dans Composants.
- Drop-in vision `40-audit-backoff.conf` : 60 s entre reprises, trois départs maximum sur 300 s, core dumps désactivés, journaux du service limités. Un crash persistant devient un échec visible plutôt qu'une boucle permanente. Ce palliatif ne répare pas le Coral.
- Instrumentation conversationnelle et optimisation de sérialisation mémoire ; voir CONVERSATION-PERFORMANCE.md.
- Extinction confirmée/authentifiée avec arrêt sûr ; voir POWER-MANAGEMENT.md.

## Sauvegarde et retour arrière

Avant changements : `/home/renaud/volpe-backups/audit-20261223-191003`, archive Embedded privée de 58 162 889 octets, contrôle gzip/SHA-256 et neuf sauvegardes SQLite via API backup + quick_check. Archive séparée des configurations système et du relais. Dossiers 0700, fichiers 0600 ; ne pas publier ces archives : elles contiennent des secrets. Aucune mémoire utilisateur effacée.

Ces archives sur la même carte ne sont pas une image SD ni une protection contre sa panne physique. Une copie externe chiffrée et un essai de restauration complet restent recommandés avant migration OS.

Le déploiement utilise un bundle allowlisté/empreintes vérifiées et une nouvelle release. `tools/pi_audit_deploy.py --apply`, lancé explicitement en root dans cette release vérifiée, sauvegarde les drop-ins et le relais, conserve tous les profils et ne redémarre que Core/mobile. En cas d'échec de santé, il restaure automatiquement ses changements. Le rollback explicite est décrit dans POWER-MANAGEMENT.md. Le retour arrière du backoff consiste à conserver une copie puis retirer uniquement `volpe-embedded-vision.service.d/40-audit-backoff.conf` et faire daemon-reload ; ne pas supprimer tout le répertoire de drop-ins.

Diagnostic reproductible sans matériel commandé : `python3 tools/pi_runtime_audit.py --output /CHEMIN_PRIVE/audit.json --samples 6 --interval 5`. Aucun environnement, clé, texte mémoire ou transcription exporté. Inventaire matériel historique `tools/pi_audit.py` conservé. Audit des sources/historique `tools/project_audit.py --history` : zéro candidat secret dans le relevé, sans prétendre scanner les refs supprimées ou prouver l'absence absolue de secret.

## Viabilité et limites

Le Pi 3A+ reste utilisable pour le Core léger, le rendu et un dialogue cloud à la fois ; il a peu de réserve pour empiler des moteurs locaux. La vision ne peut pas être déclarée opérationnelle aujourd'hui. Priorité à son rétablissement USB contrôlé, puis mesure conjointe dialogue + vision + bouche. zram pourrait réduire les écritures swap, mais sa migration et son coût CPU nécessitent un essai séparé avec retour arrière ; aucune configuration swap modifiée ici. État de santé SD, consommation électrique du hub et latence physique des servos non certifiés.


## Surveillance légère

La télémétrie système existante, mise en cache cinq secondes, et le garde de ressources Gaze (48 Mio disponibles minimum) constituent une base adaptée à l'idée de surveillance d'ISTAR Guardian. Réutiliser ces métriques et les limites systemd plutôt qu'ajouter Prometheus, un navigateur ou un second agent résident sur 512 Mo. Les seuils ne garantissent pas à eux seuls la disponibilité USB. Une alerte locale temporisée, sans texte privé, pourra compléter cette base après mesure de faux positifs.


## Validation logicielle

Suite PC : 457 tests examinés, 25 ignorés, aucun échec dans le relevé final. Suite Python/Linux du candidat sur le Pi : 437 tests, 7 ignorés, aucun échec (164,986 s). Les 20 tests des modules de compilation firmware ont été exclus du passage ARM : aucun firmware ne change. Le premier essai global Linux a été interrompu pendant ces compilations ; il ne constitue pas une suite réussie. Les dernières petites protections de préparation sont revérifiées séparément avant déploiement.

Les tests utilisent série simulée, faux fournisseurs, faux systemctl, bases temporaires et sockets de test. Le test Unix et l'exclusivité série utilisent des périphériques virtuels, pas l'Arduino. Aucune extinction, aucun appel cloud, aucune ouverture du microphone ni trajectoire mécanique de test. Les relevés OS, FPS du renderer actif et benchmarks factices ont bien été réalisés sur le Pi.


## Après déploiement réel

Release Core/mobile **a56ad07d9505a787fd65**, retour arrière privé **/home/renaud/volpe-backups/audit-deploy-20261223-194808**. Core et mobile actifs, compteur de redémarrages automatique à zéro ; MouthEngine conservé sans redémarrage et accusé renderer récent. EyesController connecté, bannière V0.14 vérifiée, mode IDLE ; vertical actif. Profil de production comparé à l'archive préalable : empreinte identique. Le relais root est disponible ; l'extinction est seulement simulée (`simulate=true`), aucun poweroff programmé. Le bouton et le panneau de délais sont servis en HTTPS avec vérification du certificat ; états système et performances retournent 401 sans association.

| Indicateur réel | Avant | Après |
|---|---|---|
| CPU global, médiane de 6 relevés | 10,2 % | 8,75 % |
| RAM disponible, médiane | 197,45 Mio | 183,95 Mio |
| Swap utilisé, médiane | 95 Mio | 56 Mio |
| Température, médiane | 50,75 °C | 49,4 °C |
| Bouche, fenêtre récente | 24,919 FPS | 24,924 FPS, fenêtre de 60,022 s ; pas de second lancement |
| Vision | Erreur USB, reprises continues | Erreur USB toujours présente ; reprises arrêtées après limite, état failed explicite |

Les fenêtres ne représentent pas une comparaison de charge égale : la vision est maintenant en échec contenu, les processus Core/mobile viennent de redémarrer et certaines pages auparavant swappées sont résidentes. Le premier relevé après redémarrage comporte un pic CPU de 31,4 %. Ne pas attribuer la baisse de swap à une correction prouvée de fuite. Après : RSS Core ~31,4 Mio, mobile ~24,5 Mio, bouche ~9,4 Mio plus ~18,6 Mio swappés. Pas de mesure d'interaction audio réelle dans cette mission.

Le fichier versionné `systemd/volpe-vision-audit-backoff.conf` reproduit le drop-in posé sur le robot. Pour une autre installation déjà auditée : `sudo install -D -m 0644 systemd/volpe-vision-audit-backoff.conf /etc/systemd/system/volpe-embedded-vision.service.d/40-audit-backoff.conf`, puis `sudo systemctl daemon-reload`. Cela ne répare pas l'accélérateur et ne doit pas provoquer de reset USB global.

À valider physiquement : récupération du Coral, suivi conjoint X/Y après récupération, échanges vocaux instrumentés avec premier son réel, ReSpeaker absent et véritable extinction autorisée. La mission logicielle n'est pas une certification matérielle complète.


Vérifications finales : 67 fichiers de runtime publiés comparés au manifeste déployé, aucune différence ; helper root identique à la release ; aucune action système en attente. Les compteurs de mémoire par catégorie et le SHA-256 du firmware sont inchangés. Deux tests complémentaires vérifient la restauration des drop-ins/du helper et le refus d'écraser un fichier temporaire préexistant, avec systemctl simulé. Les sept tests du packager passent aussi après ajout du fichier de backoff au bundle.
