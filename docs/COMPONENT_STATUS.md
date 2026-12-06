# État du robot et refus de commande

L'onglet **État du robot** de Companion affiche les mesures disponibles sans
activer le microphone, les servos, une caméra ou une requête cloud payante.
Il ne lit ni les clés API, ni les conversations, ni le contenu mémorisé.

## Réparation du démarrage vocal

Après le redémarrage de Core pour relever les quotas, le pilote Eyes était
déconnecté, sans mode connu. La préparation silencieuse refusait l'écoute avec
`RuntimeError`, masqué par l'ancien message générique. Le 29 novembre 2026,
les trois erreurs HTTP observées correspondent à ce cas ; les sondes cloud
continuent de réussir et aucun plafond n'est alors signalé.

Sur une demande **explicite** de démarrage vocal, le pilote reconnecte maintenant
l'Arduino et vérifie son état. Ouvrir l'USB peut réinitialiser l'Uno. Aucun START,
GAZE, LOOK ou mouvement n'est envoyé si le firmware est en STOP. Si les yeux
sont déjà actifs, la pose attentive existante les met au calme avant l'écoute.
Si cette mise au calme ne peut être garantie, la capture reste fermée et une
erreur stable `eyes_unavailable` ou `quiet_eyes_unsupported` est renvoyée.
La réservation de comportement est libérée même si la préparation échoue.
Ni le polling ni l'ouverture de l'onglet ne reconnectent l'Arduino.

Les erreurs HTTP utilisent des catégories sûres : association, session occupée,
liaison Arduino, Brain indisponible, délai dépassé. La passerelle ne relaie aucun
texte d'exception privé du serveur. Elle transmet seulement des codes autorisés.
Le dernier refus observé par la page indique heure, route fixe, code et statut
HTTP ; aucun corps de requête ou code d'association n'y figure.

## Mesures exposées

`GET /components/state` est local au Core. La passerelle HTTPS ne le rend
accessible qu'aux appareils associés, comme l'état de conversation existant.

- Brain : état, phase, durée depuis démarrage et session explicite.
- Pi : CPU global, mémoire disponible/totale, swap, température, espace disque,
  durée depuis démarrage et adresse IPv4 Wi-Fi.
- Services : ActiveState/SubState, RAM résidente et CPU rapporté à un cœur.
- Microphone : capture, buffers, file bornée, VAD, refus contextuels, erreurs.
- Sortie : lecture, sortie ALSA configurée, débit et amplitude TTS configurés.
- Arduino : connexion, mode, profil et vérification de bannière, 9600 bauds,
  canal vertical toujours désactivé.
- Gaze : phase, consigne estimée, commandes envoyées, erreurs et latence d'intention.
- Vision/Coral : source du pipeline existant, fréquence, capture/inférence,
  fraîcheur, nombre de personnes et présence USB Coral (identifiants matériels).
- Bouche : liaison Unix et retour réel du moteur, état et ouverture affichés,
  luminosité demandée. Aucune seconde instance graphique.
- IA : états des canaux, raisons d'échec, quota courant de requêtes, compteurs et
  plafonds financiers/audio réellement chargés ; estimations, pas facturation.
- Behavior : initiatives, mode nuit et événements en attente.
- Memory : disponibilité SQLite, nombre d'entrées, taille et historique RAM borné.
- ESP32 : pas de télémétrie tant qu'aucun adaptateur n'est intégré.

Les valeurs manquantes restent **non mesurées**. Présence USB ne prouve pas à
elle seule l'accélération Coral ; la source et la fraîcheur du pipeline sont
affichées séparément. Le volume acoustique, les FPS graphiques actuels et la
latence mécanique ne sont pas mesurés par cette interface. La RAM résidente des
processus n'inclut pas les pages déplacées vers le swap. Les compteurs d'activité
du Core repartent au redémarrage ; les compteurs API sont persistants.

## Ressources et validation

L'onglet ne demande un état que lorsqu'il est visible, toutes les cinq secondes.
Les sondes système sont également mises en cache cinq secondes, avec un seul
échantillon conservé, aucune file historique ni travailleur supplémentaire.
Les deux commandes système de lecture ont chacune un délai maximal d'une seconde.
La fréquence CPU nécessite deux échantillons ; elle commence donc non mesurée.

Tests PC : 341 exécutés, 331 réussis, dix ignorés. Couverture du démarrage vocal
après redémarrage sans START, arrêt prioritaire, panne USB avec capture fermée,
libération des réservations, absence de contenu privé dans l'état, cache système,
route en lecture seule, authentification et propagation sûre des erreurs HTTPS.
La syntaxe JavaScript est vérifiée par Node. Les validations Raspberry et visuelle
seront consignées après le déploiement.

## Déploiement et contrôles réels

Release active `55a5a366188cfe754e20`, archive vérifiée SHA-256
`27ea7e505ba8c38ef5163b741f6d7730a60607b4a034d3d65403df8e91562f46`.
Le profil privé reste `pi-core-companion-v12-long-utterance.json` : 30 requêtes/min,
400/jour, 600 s audio/jour et les mêmes plafonds financiers. Anciennes unités
conservées dans l'audit sous `*-before-component-status.service` ; aucune donnée,
clé, calibration ou configuration Wi-Fi remplacée. Core et Mobile seuls redémarrés.

- 52 tests ciblés réussis sous le Python du Raspberry, dont la vraie frontière
  TLS et les erreurs de capture avec matériel simulé.
- Contrôle HTTPS réel de `/components/state` : 401 sans association, succès avec
  cookie temporaire ensuite révoqué, compteurs API inchangés et capture fermée.
  Les lectures n'ont pas ouvert le port série. Les quatre services sont actifs.
- PID du renderer MouthEngine inchangé : pas de seconde instance ni de redémarrage
  graphique. Firmware Arduino inchangé ; canal 3 exclu.
- Mesure réelle ponctuelle : 164,8 Mio de RAM disponible, Coral USB détecté,
  pipeline `coral-person` à 6,23 images/s. RSS Core 33,8 Mio, bouche 11,1 Mio,
  vision 18,0 Mio, passerelle 23,8 Mio (pages en swap non incluses).
- Interface PC actualisée : état connecté, 16 rubriques affichées et passage
  Conversation / État du robot vérifié. Contrôle de largeur mobile 390 px sans
  débordement horizontal (contenu principal 335 px) ; taille restaurée ensuite.
  Les données affichées proviennent du vrai Pi, pas d'une maquette.

Preuves sur Pi : `v12-component-status-deployment.json` et
`v12-component-status-smoke.json`. Le démarrage vocal après redémarrage est
couvert sans mouvement avec le pilote simulé ; la nouvelle conversation au micro
réel doit être relancée explicitement par l'utilisateur depuis la page actualisée.
