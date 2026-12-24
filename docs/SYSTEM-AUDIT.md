# Audit système — 23 et 24 décembre 2026

## Situation actualisée le 24 décembre

La panne critique de vision du 23 est résolue sur les fenêtres observées. Aucun remplacement de matériel actif ni flash. Après le changement de port puis de câble, l’inférence échouait toujours, y compris en direct sur le Pi sans hub et sur une image synthétique sans caméra. Paquets inchangés selon dpkg et empreinte du modèle identique à la sauvegarde du 6 décembre. Un redémarrage autorisé du Pi, Coral seul, a rétabli l’inférence. La cause précise reste ouverte. Le premier essai réel en direct a reçu 750 images en 120,38 s. Après reconnexion du hub Vivanco, le flux a retrouvé 6,23 images/s. L’interface USB de l’Uno est sortie du mode DFU après débranchement puis rebranchement de son câble avec les moteurs hors tension. Le Brain a vérifié la bannière V0.14 et STOP. Après remise sous tension autorisée, réveil explicite depuis la veille, suivi XY et paupières confirmés par le propriétaire.

| 13 relevés par fenêtre, profil avant optimisation vocale | Suivi, 61,85 s | Dialogue, 62,90 s |
|---|---:|---:|
| Images supplémentaires reçues | 385 | 392 |
| Rejets supplémentaires / erreurs de commande | 0 / 0 | 0 / 0 |
| Commandes de suivi supplémentaires | 207 | 0, suspension pendant l’écoute |
| Inférence médiane échantillonnée | 70,6 ms | 79,3 ms |
| CPU global médian | 23,8 % | 29,1 % |
| RAM disponible médiane | 188,6 Mio | 178,4 Mio |
| Swap médian | 91,5 Mio | 95,5 Mio |
| Température médiane | 58,0 °C | 59,6 °C |
| Écritures SD globales sur la fenêtre | 3,09 Mio | 10,35 Mio |
| Bouche, fenêtres voisines du journal | 24,92 FPS | 24,68 FPS |

Le délai médian détection → intention échantillonné est de 127 ms en suivi. Aucune mesure optique du déplacement. Les 207 commandes incluent le maintien du mode. Les horodatages du rendu ne coïncident pas exactement avec la collecte CPU. Une réponse de télémétrie sur treize en dialogue indiquait un rendu non récent. Aucun redémarrage des quatre services. Les écritures concernent toute la carte, incluant swap et journaux. Ne pas les attribuer intégralement au son.

- 🔴 Aucune panne bloquante restante sur les quatre services au contrôle.
- 🟠 Seuil thermique logiciel atteint en conversation (`0x80008`), swap proche de sa capacité de 100 Mio et système ancien. Ventilation à vérifier avant ajout de charge. Aucune sous-tension signalée, aucune mesure électrique du hub.
- 🟡 Surveiller les rechutes USB, la taille des journaux et la durée de reprise du micro. Répéter les mesures sur plusieurs heures. Ne pas changer les seuils thermiques.
- 🟢 Vision, application, sortie vocale, suivi XY et coordination des paupières retrouvés. Le suivi reprend après la session vocale. La suspension pendant l’écoute évite les faux déclenchements dus aux moteurs.

## État initial du 23 décembre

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

Le Pi 3A+ reste viable pour un dialogue cloud, la vision Coral et le rendu simultané. La priorité sans achat est de dégager la ventilation, contrôler la température en charge et suivre les échanges swap sur la durée. Aucun achat de Coral ou de hub ne se justifie sur ces seuls relevés. Une seconde carte pour restauration et migration OS reste le premier investissement recommandé. Évaluer zram séparément avec retour arrière. État de santé SD, consommation électrique du hub et latence physique des servos non certifiés.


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

Le suivi XY et les échanges vocaux ont été vérifiés le 24. Restent à mesurer le premier son acoustique, l’endurance, le ReSpeaker lors de son branchement et l’extinction réelle sur autorisation séparée.


Vérifications finales : 67 fichiers de runtime publiés comparés au manifeste déployé, aucune différence ; helper root identique à la release ; aucune action système en attente. Les compteurs de mémoire par catégorie et le SHA-256 du firmware sont inchangés. Deux tests complémentaires vérifient la restauration des drop-ins/du helper et le refus d'écraser un fichier temporaire préexistant, avec systemctl simulé. Les sept tests du packager passent aussi après ajout du fichier de backoff au bundle.

## Déploiement voix du 24 décembre

Dans une nouvelle fenêtre de 62,38 s pendant une session vocale, 388 images reçues, aucun rejet ni erreur de sortie, bouche à 24,89 FPS sur la fenêtre voisine. Médianes CPU 29,9 %, température 60,1 °C, RAM disponible 173,7 Mio, swap 87,9 Mio. Le seuil thermique logiciel a été observé de nouveau. Sur 140 s englobant cet essai, les compteurs du noyau n’ont progressé que de trois pages lues et deux pages écrites (4 Kio par page). Le niveau élevé de swap utilisé ne signifie donc pas un va-et-vient permanent sur cette fenêtre. Refaire le relevé sur une plus longue durée avant de modifier la politique de swap.

Commit `6255ece`, release `5e0347c619314e80d9ce`, archive et manifeste vérifiés. PC 437 réussites et 25 tests ignorés. ARM 75 réussites et 5 tests ignorés sur les modules ciblés. Deux bases SQLite copiées par API backup et contrôlées dans `~/volpe-backups/voice-20261224-125344`. Le redémarrage autorisé du Core et de la passerelle remet à zéro le contexte de dialogue volatil et les statistiques. Les services de rendu et vision ont gardé leurs PID. HTTPS 200 avec vérification du certificat, quatre services actifs, micro coupé et suivi activé après déploiement. Retour à la release du 23 depuis la nouvelle release avec `sudo python3 tools/pi_audit_deploy.py --rollback /home/renaud/volpe-backups/audit-deploy-20261224-125401`. Cette commande redémarre Core et mobile.
